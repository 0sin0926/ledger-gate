"""Gate (F4, W4) — 연결이 끊긴 변경은 push·CI 단계에서 막는다.

  G1  모든 커밋은 Contract 를 1개 이상 참조한다 (Ledger-Contract trailer, ledger 에 실재)
  G2  닫힌 Contract 는 닫을 때의 버전에 대한 PASS E 가 있어야 한다
  G3  인스펙터 지적은 모두 사람이 받음/안 받음을 결정해야 한다
  G4  커밋이 Contract 의 scope 밖 파일을 바꾸면, 그 커밋에 연결된 D 가 그 파일을 언급해야 한다

로컬(pre-push)은 ledger.jsonl 이 있으므로 G1~G4 를 모두 본다.
CI(GitHub Actions)에는 ledger.jsonl 이 없다(.ledger/ 는 git 에 올리지 않음). 그래서 CI 는
커밋 메시지만으로 판정할 수 있는 G1(trailer 존재·형식)만 본다 — `git commit --no-verify`
로 commit-msg hook 을 건너뛴 커밋은 trailer 가 없으므로 여기서 걸린다.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import gitutil, store

CREF_RE = re.compile(r"^(C-\d{2,})@v(\d+)$")
ZERO = "0" * 40
CONFIG = ".ledger-gate.json"


def repo_config() -> dict:
    p = gitutil.toplevel() / CONFIG
    return json.loads(p.read_text()) if p.exists() else {}


def base_commit() -> str | None:
    return store.install_info().get("base_commit") or repo_config().get("base_commit")


def pinned_base() -> tuple[str | None, list[str]]:
    """CI 용 기준 커밋: .ledger-gate.json 이 처음 커밋된 버전의 값으로 고정한다.

    PR 이 이 파일의 base_commit 을 HEAD 로 바꿔 검사 범위를 0개로 만드는 것을 막는다.
    (첫 값, 그 뒤 값을 바꾼 커밋 목록)
    """
    try:
        adds = gitutil.git("log", "--diff-filter=A", "--format=%H", "--", CONFIG).split()
    except RuntimeError:
        adds = []
    if not adds:
        return repo_config().get("base_commit"), []
    first = adds[-1]
    try:
        base = json.loads(gitutil.git("show", f"{first}:{CONFIG}")).get("base_commit")
    except (RuntimeError, ValueError):
        return repo_config().get("base_commit"), []
    changed = []
    for c in gitutil.git("log", "--format=%H", f"{first}..HEAD", "--", CONFIG).split():
        try:
            v = json.loads(gitutil.git("show", f"{c}:{CONFIG}")).get("base_commit")
        except (RuntimeError, ValueError):
            v = None
        if v != base:
            changed.append(c)
    return base, changed


def commits_for(spec: str | None, base: str | None = None) -> list[str]:
    if spec and ".." in spec:
        a, b = spec.split("..", 1)
        return gitutil.commits_between(a or None, b or "HEAD")
    return gitutil.commits_between(base or base_commit(), spec or gitutil.head())


def _in_scope(path: str, scope: list[str]) -> bool:
    if not scope:
        return True
    return any(path == s.rstrip("/") or path.startswith(s.rstrip("/") + "/") or s in ("", ".", "./")
               for s in scope)


def closing_evidence(records: list[dict], c: dict, tree: str | None) -> dict | None:
    """Contract c 를 닫을 근거가 되는 PASS E: 현재 버전 대상, 주어진 tree(커밋된 코드), Contract 의 test 명령."""
    ref = store.cref(c)
    for r in reversed(records):
        if (r["type"] == "E" and r["result"] == "PASS" and r.get("validated_against") == ref
                and r.get("tree") == tree
                and (not c.get("test") or " ".join(r.get("cmd", [])) == c["test"])):
            return r
    return None


_TREES: set | None = None


def _tree_in_history(tree: str | None) -> bool:
    global _TREES
    if _TREES is None:
        _TREES = set(gitutil.git("log", "--all", "--format=%T").split())
    return tree in _TREES


def check(spec: str | None = None, ci: bool = False) -> dict:
    violations: list[dict] = []

    def bad(rule, target, msg):
        violations.append({"rule": rule, "target": target, "message": msg})

    moved = []
    try:
        if ci:
            base, moved = pinned_base()
            commits = commits_for(spec, base)
        else:
            commits = commits_for(spec)
    except Exception as e:   # 범위를 못 구하면 '0개 통과' 가 아니라 막는다 (fail closed)
        bad("G0", spec or "(기본 범위)", f"검사 범위를 계산할 수 없음: {str(e)[:200]}")
        return {"commits": 0, "rules": ["G0"], "violations": violations, "ok": False}

    for c in moved:
        bad("G1", c[:7], f"{CONFIG} 의 base_commit 을 바꿈 — CI 는 처음 값으로 검사한다 (기준 변경은 사람이 직접 판단)")

    records = [] if ci else store.read_all()
    cs = store.contracts(records) if not ci else {}

    # G1 (병합 커밋은 사람이 만든 변경이 아니므로 건너뛴다 — 병합된 쪽 커밋들이 각각 검사된다)
    for c in commits:
        if len(gitutil.git("rev-list", "--parents", "-n", "1", c).split()) > 2:
            continue
        refs = gitutil.trailer_values(c, "Ledger-Contract")
        if not refs:
            bad("G1", c[:7], "Ledger-Contract trailer 없음 (commit-msg hook 을 건너뛴 커밋?)")
            continue
        for ref in refs:
            m = CREF_RE.match(ref)
            if not m:
                bad("G1", c[:7], f"trailer 형식 오류: {ref}")
            elif not ci and (m.group(1) not in cs or int(m.group(2)) > cs[m.group(1)]["version"]):
                bad("G1", c[:7], f"ledger 에 없는 Contract: {ref}")

    if not ci:
        # G2
        for c in cs.values():
            if c["status"] != "closed":
                continue
            ref = store.cref(c)
            close = next((r for r in reversed(records)
                          if r["type"] == "C" and r["id"] == c["id"] and r.get("action") == "close"), {})
            if "evidence" not in close:
                # 이전 형식(증빙을 기록하지 않던 close): 예전 규칙 — 현재 버전에 대한 PASS E 가 있는가
                if not any(r["type"] == "E" and r["result"] == "PASS" and r.get("validated_against") == ref
                           for r in records):
                    bad("G2", ref, "닫혔지만 현재 버전에 대한 PASS E 가 없음 (이전 형식 close)")
                continue
            e = next((r for r in records if r["type"] == "E" and r["id"] == close.get("evidence")), None)
            if not e or e["result"] != "PASS" or e.get("validated_against") != ref or e.get("tree") != close.get("tree"):
                bad("G2", ref, "닫을 때 근거로 남긴 E 가 PASS·현재 버전·같은 tree 가 아님")
            elif c.get("test") and " ".join(e.get("cmd", [])) != c["test"]:
                bad("G2", ref, f"근거 E 의 명령이 Contract 의 테스트 명령 `{c['test']}` 와 다름")
            elif not _tree_in_history(e.get("tree")):
                bad("G2", ref, f"근거 E 의 tree {str(e.get('tree'))[:7]} 가 어떤 커밋의 내용과도 같지 않음")
        # G3
        for f in store.findings(records).values():
            if f["status"] == "open":
                bad("G3", f["id"], f"사람 결정이 없는 지적 [{f.get('severity')}] {str(f.get('issue'))[:60]}")
        # G4
        from .cli import build_trace
        for c in commits:
            t = build_trace(c)
            scope = []
            for ref in t["contracts"]:
                cid = ref["ref"].split("@")[0]
                scope += _contract_scope_at(records, cid, int(ref["ref"].split("@v")[1]))
            text = " ".join(f"{d.get('what', '')} {d.get('why', '')} {' '.join(d.get('files', []))}" for d in t["decisions"])
            for path in t["files"]:
                if not _in_scope(path, scope) and path not in text:
                    bad("G4", c[:7], f"scope 밖 파일 {path} 를 바꿨는데 이유(D)가 없음 (scope: {', '.join(scope)})")

    rules = ["G1"] if ci else ["G1", "G2", "G3", "G4"]
    return {"commits": len(commits), "rules": rules, "violations": violations, "ok": not violations}


def _contract_scope_at(records: list[dict], cid: str, version: int) -> list[str]:
    scope: list[str] = []
    for r in records:
        if r["type"] == "C" and r["id"] == cid and r.get("action") in ("open", "revise") and r["version"] <= version:
            if "scope" in r:
                scope = r["scope"] or []
    return scope


def format_result(res: dict) -> str:
    lines = [f"Ledger Gate {'/'.join(res['rules'])} — 커밋 {res['commits']}개 검사: "
             + ("통과" if res["ok"] else f"위반 {len(res['violations'])}건")]
    for v in res["violations"]:
        lines.append(f"  ✗ {v['rule']} {v['target']}: {v['message']}")
    return "\n".join(lines)


def _has_commit(sha: str) -> bool:
    try:
        gitutil.git("cat-file", "-e", f"{sha}^{{commit}}")
        return True
    except RuntimeError:
        return False


def pre_push_hook(stdin_text: str) -> int:
    """git pre-push: stdin 의 각 줄 '<local ref> <local sha> <remote ref> <remote sha>'."""
    status = 0
    for line in stdin_text.splitlines():
        parts = line.split()
        if len(parts) != 4 or parts[1] == ZERO:
            continue
        local, remote = parts[1], parts[3]
        known = remote != ZERO and _has_commit(remote)
        if remote != ZERO and not known:
            # 원격 sha 가 로컬에 없으면(fetch 전) 범위를 모른다 → 기준 커밋부터 전부 검사
            print(f"ledger: 원격 커밋 {remote[:7]} 이 로컬에 없어 기준 커밋부터 검사합니다")
        spec = f"{remote}..{local}" if known else f"{base_commit() or ''}..{local}"
        res = check(spec)
        print(format_result(res))
        if not res["ok"]:
            status = 1
    if status:
        print("ledger: push 를 막았습니다. 위반을 고치거나 사람이 Contract/결정을 남기세요.")
    return status
