"""Claude Code Stop hook 과 git commit-msg hook.

Stop hook (F1 Capture)
  - 입력: Claude Code 가 stdin 으로 주는 JSON {session_id, transcript_path, stop_hook_active, ...}
  - 답변의 마지막 ```ledger ... ``` 블록을 찾아 D 레코드로 기록한다.
  - 이번 턴(UserPromptSubmit 이후)에 만들어진 커밋을 D 에 직접 연결한다 (커밋 → Stop 순서 대응).
  - 다음 경우 1회 반송({"decision":"block"}) 한다.
      블록 없음 / 형식 오류 / 이번 턴에 커밋이 있는데 D 가 0개
    반송 뒤(stop_hook_active=true)에는 다시 반송하지 않는다. 유효한 D 는 기록하고 R 에 경고를 남긴다.
  - 블록 안의 E(증빙)·PASS 판정은 기록하지 않는다. E 는 run-test 로만 생긴다.
  - decided_by, refs 는 에이전트 값을 쓰지 않고 hook 이 채운다.

commit-msg hook (F2 Link)
  - 활성 Contract 를 Ledger-Contract trailer 로 붙인다.
    이미 trailer 가 있으면 ledger 에 존재하는 C@v 인지 검사한다.
  - 아직 어느 커밋에도 연결되지 않은 그 Contract 의 D 를 Ledger-Decision trailer 로 붙인다
    (Stop → 커밋 순서 대응).
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

from . import gitutil, store

BLOCK_RE = re.compile(r"```ledger[ \t]*\n(.*?)```", re.DOTALL)
CREF_RE = re.compile(r"^(C-\d{2,})@v(\d+)$")
D_FIELDS = ("what", "why")
HOOK_MARK = "# ledger-gate hook"
# 예전 버전이 쓰던 표식도 '우리 hook' 으로 본다 (다른 도구의 hook 으로 오인해 백업·체이닝하면 두 번 실행된다)
OWN_MARKS = (HOOK_MARK, "# ledger-gate commit-msg")


def _is_own(p: Path) -> bool:
    return p.exists() and any(m in p.read_text(errors="ignore") for m in OWN_MARKS)

REASON_MISSING = (
    "Ledger: 답변 마지막에 ```ledger 블록이 없습니다. 이번 답변에서 내린 결정을 "
    '한 줄에 하나씩 JSON 으로 적어 주세요. 예: {"type":"D","what":"...","why":"...",'
    '"alternatives":["..."]}  이번 턴에 커밋을 만들었다면 D 가 1개 이상 있어야 합니다. '
    "커밋도 결정도 없을 때만 빈 블록을 남깁니다."
)


# ---------------------------------------------------------------- transcript

def _texts(content) -> list[str]:
    if isinstance(content, str):
        return [content]
    out = []
    for c in content or []:
        if isinstance(c, dict) and c.get("type") == "text":
            out.append(c.get("text", ""))
    return out


def _is_real_user(entry: dict) -> bool:
    if entry.get("type") != "user":
        return False
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        return True
    return any(isinstance(c, dict) and c.get("type") == "text" for c in content or [])


def last_answer(transcript_path: str) -> str:
    """마지막 사람 입력 이후 assistant 가 쓴 텍스트를 이어 붙인다."""
    entries = []
    with open(transcript_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    start = 0
    for i, e in enumerate(entries):
        if _is_real_user(e):
            start = i + 1
    texts = []
    for e in entries[start:]:
        if e.get("type") == "assistant":
            texts += _texts((e.get("message") or {}).get("content"))
    return "\n".join(texts)


def parse_block(text: str) -> tuple[bool, list[dict], list[dict], list[str]]:
    """(블록 있음, 받은 D 목록, 거부한 항목, 형식 오류). 답변의 마지막 ledger 블록만 본다."""
    blocks = BLOCK_RE.findall(text)
    if not blocks:
        return False, [], [], []
    accepted, rejected, errors = [], [], []
    for n, line in enumerate(blocks[-1].splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            errors.append(f"{n}번째 줄이 JSON 이 아닙니다")
            continue
        if not isinstance(obj, dict):
            errors.append(f"{n}번째 줄이 객체가 아닙니다")
            continue
        t = obj.get("type")
        if t == "D":
            missing = [k for k in D_FIELDS if not obj.get(k)]
            if missing:
                errors.append(f"{n}번째 D 에 {', '.join(missing)} 가 없습니다")
            else:
                accepted.append(obj)
        else:
            # E/PASS 를 에이전트 텍스트로 만들 수 없다 (M1-3)
            rejected.append({"line": n, "type": t, "reason": "에이전트 블록에는 D 만 허용 (E 는 run-test 로만 생성)"})
    return True, accepted, rejected, errors


# ---------------------------------------------------------------- stop hook

def _turn_commits(records: list[dict], session_id: str | None) -> list[str]:
    """이번 턴에 생긴 커밋.

    턴 시작은 UserPromptSubmit hook 이 남긴 R(kind=prompt).head 로 안다.
    그래서 턴과 턴 사이에 사람이 만든 커밋은 이번 턴 몫이 아니다.
    prompt 기록이 없으면(구버전 설치 등) 직전 Stop 의 head, 그것도 없으면 설치 시점 base 를 쓴다.
    """
    start = None
    for r in reversed(records):
        if r["type"] != "R":
            continue
        if r.get("kind") == "prompt" and r.get("session_id") == session_id:
            start = r.get("head")
            break
        if r.get("kind", "round") == "round" and "head" in r:
            start = r["head"]
            break
    else:
        start = store.install_info().get("base_commit")
    return gitutil.commits_between(start, gitutil.head())


def prompt_hook(stdin_text: str) -> tuple[str, int]:
    """UserPromptSubmit hook: 턴 시작 시점의 HEAD 를 남긴다."""
    t0 = time.perf_counter()
    data = json.loads(stdin_text or "{}")
    store.append("R", {"kind": "prompt", "session_id": data.get("session_id"), "head": gitutil.head(),
                       "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1)})
    return "", 0


def stop_hook(stdin_text: str) -> tuple[str, int]:
    """(stdout 으로 낼 문자열, exit code)"""
    t0 = time.perf_counter()
    data = json.loads(stdin_text or "{}")
    retry = bool(data.get("stop_hook_active"))
    answer = last_answer(data["transcript_path"]) if data.get("transcript_path") else ""
    found, ds, rejected, errors = parse_block(answer)
    active = store.active_contract()
    refs = [store.cref(active)] if active else []
    head = gitutil.head()
    commits = _turn_commits(store.read_all(), data.get("session_id"))

    problem = None
    if not found:
        problem = REASON_MISSING
    elif errors:
        problem = "Ledger: 블록 형식 오류 — " + "; ".join(errors)
    elif commits and not ds:
        problem = (f"Ledger: 이번 턴에 커밋 {len(commits)}개가 생겼는데 D 가 없습니다. "
                   "그 커밋에서 내린 결정을 ledger 블록에 D 로 적어 주세요.")
    base = {"kind": "round", "session_id": data.get("session_id"), "block_found": found,
            "head": head, "turn_commits": commits, "errors": errors, "rejected": rejected}

    if problem and not retry:
        # 반송: head 를 남기지 않아 다음 Stop 에서 같은 커밋을 다시 이번 턴으로 본다
        rec = {k: v for k, v in base.items() if k != "head"}
        store.append("R", {**rec, "outcome": "returned", "decisions": [],
                           "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1)})
        return json.dumps({"decision": "block", "reason": problem}, ensure_ascii=False), 0

    d_ids = []
    for d in ds:  # 형식 오류가 있어도 유효한 D 는 기록한다
        rec = store.append("D", {
            "what": d["what"], "why": d["why"],
            "alternatives": d.get("alternatives", []),
            "decided_by": "agent",          # 에이전트 입력값은 쓰지 않음
            "refs": refs,                   # 활성 Contract 로 hook 이 채움
            "commits": commits,             # 이번 턴의 커밋에 직접 연결
            "session_id": data.get("session_id"),
        })
        d_ids.append(rec["id"])
    if problem:
        outcome, warning = "passed_with_warning", "반송 후에도 해결 안 됨 — 통과시킴: " + problem
    elif not ds:
        outcome, warning = "recorded_empty", None
    else:
        outcome, warning = "recorded", None
    store.append("R", {**base, "outcome": outcome, "warning": warning, "decisions": d_ids,
                       "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1)})
    return "", 0


# ---------------------------------------------------------------- commit-msg

def commit_msg_hook(msg_path: str) -> int:
    msg = Path(msg_path).read_text(encoding="utf-8")
    records = store.read_all()
    cs = store.contracts(records)
    existing = re.findall(r"^Ledger-Contract:\s*(.+)$", msg, re.MULTILINE)
    if existing:
        # amend 등으로 이미 붙어 있으면, ledger 에 있는 C@v 인지만 확인
        for line in existing:
            for ref in [x.strip() for x in line.split(",") if x.strip()]:
                m = CREF_RE.match(ref)
                if not m or m.group(1) not in cs or int(m.group(2)) > cs[m.group(1)]["version"]:
                    sys.stderr.write(f"ledger: ledger 에 없는 Contract trailer 입니다: {ref}\n")
                    return 1
        return 0
    active = store.active_contract()
    if not active:
        sys.stderr.write("ledger: 열린 Contract 가 없습니다. `ledger contract open` 또는 `ledger contract use` 후 커밋하세요.\n")
        return 1
    ref = store.cref(active)
    linked = set(gitutil.all_trailer_values("Ledger-Decision"))
    # 활성 Contract 의 결정 + 지적에 대한 결정(지적 반영은 보통 새 Contract 에서 하므로 Contract 와 무관하게 붙인다)
    pending = [
        r["id"] for r in records
        if r["type"] == "D" and r["id"] not in linked and not r.get("commits")
        and (r.get("finding") or any(x.split("@")[0] == active["id"] for x in r.get("refs", [])))
    ]
    args = ["interpret-trailers", "--in-place", "--trailer", f"Ledger-Contract: {ref}"]
    if pending:
        args += ["--trailer", f"Ledger-Decision: {', '.join(pending)}"]
    gitutil.git(*args, msg_path)
    return 0


# ---------------------------------------------------------------- install

GIT_HOOKS = {"commit-msg": "commit-msg \"$1\"", "pre-push": "pre-push"}
CLAUDE_HOOKS = (("SessionStart", "session-start"), ("UserPromptSubmit", "prompt"), ("Stop", "stop"))


def _commands(python: str, pkg_root: Path, top: Path) -> tuple[str, str]:
    """(git hook 에서 쓸 명령, Claude Code settings.json 에 쓸 명령).

    ledger-gate 저장소 자신에 설치할 때(pkg_root == top)는 절대 경로 대신 저장소 기준 경로를 써서
    settings.json 을 그대로 커밋·공유할 수 있게 한다.
    """
    if pkg_root.resolve() == top.resolve():
        return '"$(git rev-parse --show-toplevel)/bin/ledger"', '"$CLAUDE_PROJECT_DIR"/bin/ledger'
    run = f'env PYTHONPATH="{pkg_root}" "{python}" -m ledger'
    return run, run


def install(python: str, pkg_root: Path) -> dict:
    top = gitutil.toplevel()
    git_cmd, claude_cmd = _commands(python, pkg_root, top)
    hooks_dir = gitutil.git_path("hooks")
    hooks_dir.mkdir(parents=True, exist_ok=True)
    for name, args in GIT_HOOKS.items():
        hook = hooks_dir / name
        backup = hooks_dir / f"{name}.ledger-backup"
        if hook.exists() and not _is_own(hook):
            hook.rename(backup)  # 기존 hook 은 지우지 않고 먼저 실행되도록 체이닝
        if _is_own(backup):      # 예전 설치가 남긴 '자기 자신의 백업' 은 체이닝하지 않는다
            backup.unlink()
        if name == "pre-push":   # pre-push 는 stdin 을 두 번 읽어야 하므로 임시 파일에 받아 둔다
            chain = (f'IN=$(mktemp); cat > "$IN"\n[ -x "{backup}" ] && {{ "{backup}" "$@" < "$IN" || exit $?; }}\n'
                     if backup.exists() else 'IN=$(mktemp); cat > "$IN"\n')
            body = f'{git_cmd} hook pre-push < "$IN"; s=$?; rm -f "$IN"; exit $s\n'
        else:
            chain = f'[ -x "{backup}" ] && {{ "{backup}" "$@" || exit $?; }}\n' if backup.exists() else ""
            body = f"exec {git_cmd} hook {args}\n"
        hook.write_text("#!/bin/sh\n" + HOOK_MARK + "\n" + chain + body)
        hook.chmod(0o755)

    settings_path = top / ".claude" / "settings.json"
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings = json.loads(settings_path.read_text()) if settings_path.exists() else {}
    for event, which in CLAUDE_HOOKS:
        cmd = f"{claude_cmd} hook {which}"
        groups = settings.setdefault("hooks", {}).setdefault(event, [])
        if not any(h.get("command") == cmd for g in groups for h in g.get("hooks", [])):
            groups.append({"hooks": [{"type": "command", "command": cmd}]})
    settings_path.write_text(json.dumps(settings, ensure_ascii=False, indent=2) + "\n")

    d = store.ledger_dir()
    d.mkdir(parents=True, exist_ok=True)
    prev = store.install_info()
    if prev:   # 재설치해도 분모의 기준(base_commit)은 처음 값을 유지
        info = prev
        store.append("R", {"kind": "install", "reinstall": True, "base_commit": prev.get("base_commit"), "head": gitutil.head()})
    else:
        info = {"installed_at": store.now(), "base_commit": gitutil.head()}
        (d / "install.json").write_text(json.dumps(info, ensure_ascii=False) + "\n")
        store.append("R", {"kind": "install", "reinstall": False, "base_commit": info["base_commit"]})
    # CI 는 .ledger/ 를 못 보므로 기준 커밋을 저장소에 커밋되는 설정 파일에도 남긴다
    cfg = top / ".ledger-gate.json"
    if not cfg.exists():
        cfg.write_text(json.dumps({"base_commit": info["base_commit"]}, indent=2) + "\n")
    gi = top / ".gitignore"
    lines = gi.read_text().splitlines() if gi.exists() else []
    if ".ledger/" not in lines:
        gi.write_text("\n".join(lines + [".ledger/"]) + "\n")
    return info
