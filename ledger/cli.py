"""ledger CLI.

  ledger install-hooks
  ledger contract open --goal G --done-when X [--done-when Y] [--not-allowed Z] [--scope P]
  ledger contract use C-01 | revise C-01 [...] | close C-01 | list
  ledger decision add --what W --why Y [--alt A] [--file F] [--commit X]
  ledger run-test -- <command...>
  ledger trace <commit> [--json]
  ledger coverage [--json]
  ledger brief
  ledger inspect [A..B | commit] [--adapter claude|gemini|codex|fake] [--model M]
  ledger finding list | decide F-01 accept|reject --why Y
  ledger gate [A..B] [--ci]
  ledger report [-o FILE]
  ledger stats [--json]
  ledger hook session-start | prompt | stop   (Claude Code hooks, stdin JSON)
  ledger hook commit-msg FILE | pre-push      (git hooks)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
from pathlib import Path

from . import __version__, brief, gate, gitutil, hooks, inspector, report, store

PKG_ROOT = Path(__file__).resolve().parent.parent


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- contract

def cmd_contract(a) -> int:
    if a.action == "open":
        rec = store.append("C", {
            "action": "open", "version": 1, "goal": a.goal,
            "done_when": a.done_when or [], "not_allowed": a.not_allowed or [],
            "scope": a.scope or [], "test": a.test,
            "opened_by": store.actor(),
            # 사람 승인 절차는 MVP 범위 밖. 대화형 터미널에서 실행됐는지만 기록한다 (README 한계 참고)
            "opened_via": "tty" if sys.stdin.isatty() else "non-tty",
        })
        store.set_active(rec["id"])
        print(f"{rec['id']}@v1 열림 (활성)")
        return 0
    if a.action == "list":
        for c in store.contracts().values():
            print(f"{store.cref(c)}\t{c['status']}\t{c.get('goal', '')}")
        return 0
    cs = store.contracts()
    if not a.cid or a.cid not in cs:
        print(f"없는 Contract: {a.cid}", file=sys.stderr)
        return 1
    c = cs[a.cid]
    if a.action == "use":
        if c["status"] != "open":
            print(f"{a.cid} 는 닫혀 있습니다", file=sys.stderr)
            return 1
        store.set_active(a.cid)
        store.append("C", {"action": "use", "version": c["version"]}, record_id=a.cid)
        print(f"활성 Contract: {store.cref(c)}")
    elif a.action == "revise":
        if c["status"] != "open":
            print(f"{a.cid} 는 닫혀 있어 개정할 수 없습니다", file=sys.stderr)
            return 1
        fields = {"action": "revise", "version": c["version"] + 1}
        for k in ("goal", "done_when", "not_allowed", "scope", "test"):
            v = getattr(a, k)
            if v:
                fields[k] = v
        store.append("C", fields, record_id=a.cid)
        print(f"{a.cid}@v{fields['version']} 로 개정")
    elif a.action == "close":
        ref = store.cref(c)
        # G2: 현재 버전 + 지금 커밋된 코드(HEAD tree) + (정해져 있으면) Contract 의 테스트 명령에 대한 PASS E
        e = gate.closing_evidence(store.read_all(), c, gitutil.tree_of("HEAD"))
        if not e:
            need = f" 명령 `{c['test']}`" if c.get("test") else ""
            print(f"{ref} 을 닫을 수 없습니다 (G2): 현재 HEAD 내용에 대한{need} PASS E 가 없습니다. "
                  f"`ledger contract use {a.cid}` 후 커밋된 상태에서 `ledger run-test -- <테스트>` 를 먼저 실행하세요.",
                  file=sys.stderr)
            return 1
        store.append("C", {"action": "close", "version": c["version"], "evidence": e["id"], "tree": e["tree"],
                           "closed_by": store.actor()}, record_id=a.cid)
        print(f"{ref} 닫힘 (증빙 {e['id']})")
    return 0


# ---------------------------------------------------------------- run-test (E)

def cmd_run_test(a) -> int:
    cmd = a.command[1:] if a.command[:1] == ["--"] else a.command
    if not cmd:
        print("실행할 테스트 명령이 없습니다", file=sys.stderr)
        return 2
    logs = store.ledger_dir() / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    tree = gitutil.worktree_tree()   # 테스트가 돈 내용의 tree 해시 (커밋 전/후 모두 대응)
    tmp = logs / f"_running.{os.getpid()}.log"
    with open(tmp, "wb") as f:
        r = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT)
    sha = sha256_file(tmp)
    final = logs / f"{sha}.log"      # 로그는 내용 주소로 저장한 뒤에 E 를 남긴다
    tmp.replace(final)
    active = store.active_contract()
    rec = store.append("E", {
        "cmd": cmd, "exit_code": r.returncode,
        "result": "PASS" if r.returncode == 0 else "FAIL",
        "log_sha256": sha, "log_path": f"logs/{sha}.log",
        "tree": tree, "commit": gitutil.head(), "dirty": gitutil.is_dirty(),
        "validated_against": store.cref(active) if active else None,
        "env": {"python": platform.python_version(), "os": platform.platform()},
    })
    print(f"{rec['id']}: {rec['result']} (exit {r.returncode}) sha256={sha[:12]}… tree={tree[:7]} dirty={rec['dirty']}")
    return r.returncode


# ---------------------------------------------------------------- trace

def build_trace(commit: str) -> dict:
    full = gitutil.resolve(commit)
    records = store.read_all()
    cs = store.contracts(records)
    crefs = gitutil.trailer_values(full, "Ledger-Contract")
    d_ids = set(gitutil.trailer_values(full, "Ledger-Decision"))
    contracts = []
    for ref in crefs:
        cid, _, ver = ref.partition("@v")
        c = cs.get(cid, {})
        # 커밋 당시 버전의 내용: 해당 버전까지의 레코드만 반영
        snap = {}
        for r in records:
            if r["type"] == "C" and r["id"] == cid and r.get("action") in ("open", "revise") and r["version"] <= int(ver or 0):
                snap.update({k: v for k, v in r.items() if k not in ("action", "ts")})
        valid = bool(c) and ver.isdigit() and 1 <= int(ver) <= c.get("version", 0)
        contracts.append({"ref": ref, "goal": snap.get("goal"), "done_when": snap.get("done_when", []),
                          "not_allowed": snap.get("not_allowed", []), "scope": snap.get("scope", []),
                          "status_now": c.get("status"), "valid": valid})
    # D: Stop → 커밋 순서면 trailer 로, 커밋 → Stop 순서면 D.commits 로 연결된다
    decisions = [r for r in records if r["type"] == "D" and (r["id"] in d_ids or full in r.get("commits", []))]
    # E: 테스트가 돈 내용(tree)이 이 커밋의 tree 와 같으면 이 커밋의 증빙
    tree = gitutil.tree_of(full)
    evidence = [r for r in records if r["type"] == "E" and r.get("tree") == tree]
    warnings = []
    for c in contracts:
        if not c["valid"]:
            warnings.append(f"ledger 에 없는 Contract trailer: {c['ref']}")
    if not contracts:
        warnings.append("Contract trailer 없음")
    if not decisions:
        warnings.append("연결된 D 없음")
    if not any(e["result"] == "PASS" for e in evidence):
        warnings.append("이 커밋 내용에 대한 PASS E 없음")
    return {"commit": full, "tree": tree, "contracts": contracts, "decisions": decisions,
            "files": gitutil.changed_files(full), "evidence": evidence, "warnings": warnings}


def print_trace(t: dict) -> None:
    print(f"commit {t['commit']}")
    print("C  Contract")
    for c in t["contracts"] or [{"ref": "(없음)"}]:
        print(f"   {c['ref']}  {c.get('goal') or ''}" + ("" if c.get("valid", True) else "  [ledger 에 없음]"))
        for dw in c.get("done_when", []):
            print(f"      done_when: {dw}")
    print("D  Decision")
    for d in t["decisions"] or [{"id": "(없음)"}]:
        how = "" if "what" not in d else ("  [trailer]" if not d.get("commits") else "  [turn]")
        print(f"   {d['id']}  {d.get('what', '')}" + (f"  — why: {d['why']}" if d.get("why") else "") + how)
    print("F  변경 파일")
    for f in t["files"] or ["(없음)"]:
        print(f"   {f}")
    print("E  Evidence")
    for e in t["evidence"] or [{"id": "(없음)"}]:
        if "exit_code" in e:
            when = "커밋 전 실행" if e.get("dirty") or e.get("commit") != t["commit"] else "커밋 후 실행"
            print(f"   {e['id']}  {e['result']}  exit={e['exit_code']}  sha256={e['log_sha256']}")
            print(f"         cmd={' '.join(e['cmd'])}  against={e.get('validated_against')}  ({when})")
        else:
            print(f"   {e['id']}")
    for w in t.get("warnings", []):
        print(f"!  {w}")


def cmd_coverage(a) -> int:
    """최종 지표: hook 설치 이후 커밋 중 C·D·E(PASS) 가 모두 연결된 비율."""
    base = gate.base_commit()
    commits = gitutil.commits_between(base, gitutil.head())
    rows = [build_trace(c) for c in commits]
    n = len(rows)
    has_c = sum(any(c["valid"] for c in r["contracts"]) for r in rows)
    has_d = sum(bool(r["decisions"]) for r in rows)
    has_e = sum(any(e["result"] == "PASS" for e in r["evidence"]) for r in rows)
    full = sum(not r["warnings"] for r in rows)
    out = {"base_commit": base, "commits": n, "with_C": has_c, "with_D": has_d,
           "with_PASS_E": has_e, "fully_linked": full,
           "coverage": round(full / n, 4) if n else None}
    if a.json:
        print(json.dumps(out, ensure_ascii=False))
    else:
        print(f"설치 이후 커밋 {n}개 (base {str(base)[:7]})")
        print(f"  C {has_c}/{n} · D {has_d}/{n} · PASS E {has_e}/{n} · 모두 연결 {full}/{n}"
              + (f" = {full / n:.0%}" if n else ""))
    return 0


def cmd_trace(a) -> int:
    t = build_trace(a.commit)
    if a.json:
        print(json.dumps(t, ensure_ascii=False, indent=2))
    else:
        print_trace(t)
    return 0


# ---------------------------------------------------------------- decision / finding / inspect

def cmd_decision(a) -> int:
    if a.action == "attribute":
        # 이미 남긴 D 의 결정 주체를 정정한다 (기록은 그대로 두고 정정 R 을 덧붙임).
        # 에이전트는 human 으로 올릴 수 없다.
        if a.by == "human" and store.actor() == "agent":
            print("에이전트는 결정 주체를 human 으로 정정할 수 없습니다", file=sys.stderr)
            return 1
        ids = [i for i in (a.ids or [])]
        known = {r["id"] for r in store.read_all() if r["type"] == "D"}
        missing = [i for i in ids if i not in known]
        if not ids or missing:
            print(f"없는 D: {', '.join(missing) or '(지정 없음)'}", file=sys.stderr)
            return 1
        rec = store.append("R", {"kind": "attribution", "ids": ids, "decided_by": a.by,
                                 "note": a.note or "", "by": store.actor()})
        print(f"{rec['id']}: {', '.join(ids)} 의 결정 주체 → {a.by}")
        return 0
    if not a.what or not a.why:
        print("사용법: ledger decision add --what W --why Y", file=sys.stderr)
        return 2
    active = store.active_contract()
    commits = [gitutil.resolve(a.commit)] if a.commit else []
    rec = store.append("D", {
        "what": a.what, "why": a.why, "alternatives": a.alt or [], "files": a.file or [],
        "decided_by": store.actor(), "refs": [store.cref(active)] if active else [], "commits": commits,
    })
    where = f"커밋 {commits[0][:7]} 에 연결" if commits else "다음 커밋에 trailer 로 연결"
    print(f"{rec['id']} 기록 ({where})")
    return 0


def cmd_finding(a) -> int:
    if a.action == "list":
        for f in store.findings().values():
            if a.open and f["status"] != "open":
                continue
            print(f"{f['id']}\t{f['status']}\t[{f.get('severity')}] {f.get('issue')}  ({f.get('location')})")
        return 0
    if not a.fid or not a.decision or not a.why:
        print("사용법: ledger finding decide F-01 accept|reject --why '이유'", file=sys.stderr)
        return 2
    try:
        d = inspector.decide(a.fid, a.decision, a.why, delegated=a.delegated)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    print(f"{a.fid} → {a.decision} ({d['id']} [{d['decided_by']}] 로 기록, 다음 커밋에 연결)")
    return 0


def cmd_inspect(a) -> int:
    try:
        res = inspector.run(a.range, adapter=a.adapter, model=a.model, max_chars=a.max_chars,
                            max_rounds=a.max_rounds, max_turns=a.max_turns)
    except (RuntimeError, ValueError) as e:
        print(f"ledger inspect: {e}", file=sys.stderr)
        return 1
    print(f"{res['inspection']} 라운드 {res['round']} · 판정 {res['verdict']} · 지적 {len(res['findings'])}건"
          + (" · 입력이 상한으로 잘림" if res["truncated"] else "")
          + (" · 경고: 인스펙터가 사본을 바꿈" if res["worktree_changed"] else ""))
    fs = store.findings()
    for fid in res["findings"]:
        f = fs[fid]
        print(f"  {fid} [{f.get('severity')}] {f.get('issue')}  ({f.get('location')})")
    if res["findings"]:
        print("받을지 말지는 사람이 정합니다: ledger finding decide F-xx accept|reject --why '...'")
    return 0


def cmd_gate(a) -> int:
    res = gate.check(a.range, ci=a.ci)
    print(json.dumps(res, ensure_ascii=False, indent=2) if a.json else gate.format_result(res))
    return 0 if res["ok"] else 1


def cmd_report(a) -> int:
    Path(a.output).write_text(report.build(), encoding="utf-8")
    print(f"리포트: {a.output}")
    return 0


def cmd_stats(a) -> int:
    """오버헤드 지표: hook 실행 시간, brief 길이, 인스펙터 비용."""
    rs = [r for r in store.read_all() if r["type"] == "R"]

    def avg(xs):
        return round(sum(xs) / len(xs), 1) if xs else None
    out = {}
    for kind in ("session", "prompt", "round"):
        ms = [r["elapsed_ms"] for r in rs if r.get("kind", "round") == kind and "elapsed_ms" in r]
        out[f"{kind}_hook_ms_avg"] = avg(ms)
        out[f"{kind}_hook_calls"] = len(ms)
    briefs = [r["brief_chars"] for r in rs if r.get("kind") == "session"]
    out["brief_chars_avg"] = avg(briefs)
    rounds = [r for r in rs if r.get("kind", "round") == "round" and "outcome" in r]
    out["stop_returned"] = sum(r["outcome"] == "returned" for r in rounds)
    out["stop_rounds"] = len(rounds)
    ins = [r for r in rs if r.get("kind") == "inspect"]
    out["inspections"] = len(ins)
    out["inspect_cost_usd"] = round(sum(r.get("cost_usd") or 0 for r in ins), 3)
    out["inspect_seconds_avg"] = avg([r.get("elapsed_s") for r in ins if r.get("elapsed_s")])
    if a.json:
        print(json.dumps(out, ensure_ascii=False))
    else:
        for k, v in out.items():
            print(f"{k}\t{v}")
    return 0


# ---------------------------------------------------------------- main

def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="ledger")
    p.add_argument("--version", action="version", version=f"ledger-gate {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("install-hooks")

    c = sub.add_parser("contract")
    c.add_argument("action", choices=["open", "use", "revise", "close", "list"])
    c.add_argument("cid", nargs="?")
    c.add_argument("--goal")
    c.add_argument("--done-when", action="append")
    c.add_argument("--not-allowed", action="append")
    c.add_argument("--scope", action="append")
    c.add_argument("--test", help="이 Contract 의 완료를 판정하는 테스트 명령 (G2 는 이 명령의 PASS E 만 인정)")

    dc = sub.add_parser("decision")
    dc.add_argument("action", choices=["add", "attribute"])
    dc.add_argument("ids", nargs="*")
    dc.add_argument("--what")
    dc.add_argument("--why")
    dc.add_argument("--by", choices=["agent", "human"], default="agent")
    dc.add_argument("--note")
    dc.add_argument("--alt", action="append")
    dc.add_argument("--file", action="append")
    dc.add_argument("--commit")

    fd = sub.add_parser("finding")
    fd.add_argument("action", choices=["list", "decide"])
    fd.add_argument("fid", nargs="?")
    fd.add_argument("decision", nargs="?", choices=["accept", "reject"])
    fd.add_argument("--why")
    fd.add_argument("--open", action="store_true")
    fd.add_argument("--delegated", help="에이전트가 실행할 때: 사람이 결정을 맡긴 사유")

    ip = sub.add_parser("inspect")
    ip.add_argument("range", nargs="?")
    ip.add_argument("--adapter", default="claude", choices=list(inspector.ADAPTERS))
    ip.add_argument("--model")
    ip.add_argument("--max-chars", type=int, default=inspector.DEFAULT_MAX_CHARS)
    ip.add_argument("--max-rounds", type=int, default=inspector.DEFAULT_MAX_ROUNDS)
    ip.add_argument("--max-turns", type=int, default=12)

    gt = sub.add_parser("gate")
    gt.add_argument("range", nargs="?")
    gt.add_argument("--ci", action="store_true")
    gt.add_argument("--json", action="store_true")

    rp = sub.add_parser("report")
    rp.add_argument("-o", "--output", default="ledger-report.html")

    st = sub.add_parser("stats")
    st.add_argument("--json", action="store_true")

    sub.add_parser("brief")

    rt = sub.add_parser("run-test")
    rt.add_argument("command", nargs=argparse.REMAINDER)

    tr = sub.add_parser("trace")
    tr.add_argument("commit")
    tr.add_argument("--json", action="store_true")

    cv = sub.add_parser("coverage")
    cv.add_argument("--json", action="store_true")

    hk = sub.add_parser("hook")
    hk.add_argument("which", choices=["session-start", "prompt", "stop", "commit-msg", "pre-push"])
    hk.add_argument("file", nargs="?")

    a = p.parse_args(argv)
    if a.cmd == "install-hooks":
        info = hooks.install(sys.executable, PKG_ROOT)
        print(f"hooks 설치 완료 (base_commit={info['base_commit']})")
        return 0
    if a.cmd == "contract":
        if a.action == "open" and not a.goal:
            p.error("contract open 에는 --goal 이 필요합니다")
        return cmd_contract(a)
    if a.cmd == "run-test":
        return cmd_run_test(a)
    if a.cmd == "trace":
        return cmd_trace(a)
    if a.cmd == "coverage":
        return cmd_coverage(a)
    simple = {"decision": cmd_decision, "finding": cmd_finding, "inspect": cmd_inspect,
              "gate": cmd_gate, "report": cmd_report, "stats": cmd_stats}
    if a.cmd in simple:
        return simple[a.cmd](a)
    if a.cmd == "brief":
        print(brief.build_brief())
        return 0
    if a.cmd == "hook":
        if a.which in ("session-start", "prompt", "stop"):
            if os.environ.get("LEDGER_HOOKS_OFF"):   # 인스펙터 세션 등: 아무것도 기록·반송하지 않음
                return 0
            fn = {"session-start": brief.session_start_hook, "prompt": hooks.prompt_hook,
                  "stop": hooks.stop_hook}[a.which]
            out, code = fn(sys.stdin.read())
            if out:
                print(out)
            return code
        if a.which == "pre-push":
            return gate.pre_push_hook(sys.stdin.read())
        return hooks.commit_msg_hook(a.file)
    return 1
