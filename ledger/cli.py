"""ledger CLI.

  ledger install-hooks
  ledger contract open --goal G --done-when X [--done-when Y] [--not-allowed Z] [--scope P]
  ledger contract use C-01 | revise C-01 [...] | close C-01 | list
  ledger run-test -- <command...>
  ledger trace <commit> [--json]
  ledger coverage [--json]
  ledger hook prompt          (Claude Code UserPromptSubmit hook, stdin JSON)
  ledger hook stop            (Claude Code Stop hook, stdin JSON)
  ledger hook commit-msg FILE (git commit-msg hook)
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

from . import gitutil, hooks, store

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
            "scope": a.scope or [],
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
        for k in ("goal", "done_when", "not_allowed", "scope"):
            v = getattr(a, k)
            if v:
                fields[k] = v
        store.append("C", fields, record_id=a.cid)
        print(f"{a.cid}@v{fields['version']} 로 개정")
    elif a.action == "close":
        store.append("C", {"action": "close", "version": c["version"]}, record_id=a.cid)
        print(f"{store.cref(c)} 닫힘")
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
        contracts.append({"ref": ref, "goal": snap.get("goal"), "done_when": snap.get("done_when", []),
                          "status_now": c.get("status")})
    # D: Stop → 커밋 순서면 trailer 로, 커밋 → Stop 순서면 D.commits 로 연결된다
    decisions = [r for r in records if r["type"] == "D" and (r["id"] in d_ids or full in r.get("commits", []))]
    # E: 테스트가 돈 내용(tree)이 이 커밋의 tree 와 같으면 이 커밋의 증빙
    tree = gitutil.tree_of(full)
    evidence = [r for r in records if r["type"] == "E" and r.get("tree") == tree]
    warnings = []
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
        print(f"   {c['ref']}  {c.get('goal') or ''}")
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
    base = store.install_info().get("base_commit")
    commits = gitutil.commits_between(base, gitutil.head())
    rows = [build_trace(c) for c in commits]
    n = len(rows)
    has_c = sum(bool(r["contracts"]) for r in rows)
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


# ---------------------------------------------------------------- main

def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="ledger")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("install-hooks")

    c = sub.add_parser("contract")
    c.add_argument("action", choices=["open", "use", "revise", "close", "list"])
    c.add_argument("cid", nargs="?")
    c.add_argument("--goal")
    c.add_argument("--done-when", action="append")
    c.add_argument("--not-allowed", action="append")
    c.add_argument("--scope", action="append")

    rt = sub.add_parser("run-test")
    rt.add_argument("command", nargs=argparse.REMAINDER)

    tr = sub.add_parser("trace")
    tr.add_argument("commit")
    tr.add_argument("--json", action="store_true")

    cv = sub.add_parser("coverage")
    cv.add_argument("--json", action="store_true")

    hk = sub.add_parser("hook")
    hk.add_argument("which", choices=["prompt", "stop", "commit-msg"])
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
    if a.cmd == "hook":
        if a.which in ("prompt", "stop"):
            fn = hooks.prompt_hook if a.which == "prompt" else hooks.stop_hook
            out, code = fn(sys.stdin.read())
            if out:
                print(out)
            return code
        return hooks.commit_msg_hook(a.file)
    return 1
