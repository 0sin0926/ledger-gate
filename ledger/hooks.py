"""Claude Code Stop hook 과 git commit-msg hook.

Stop hook (F1 Capture)
  - 입력: Claude Code 가 stdin 으로 주는 JSON {session_id, transcript_path, stop_hook_active, ...}
  - 마지막 답변에서 ```ledger ... ``` 블록을 찾아 D 레코드로 기록한다.
  - 블록이 없거나 형식이 틀리면 1회 반송({"decision":"block"}) 한다.
    반송 뒤에도(stop_hook_active=true) 없으면 통과시키고 R 레코드에 경고를 남긴다.
  - 블록 안에 E(증빙)나 PASS 판정이 있어도 기록하지 않는다. E 는 run-test 로만 생긴다.

commit-msg hook (F2 Link)
  - 활성 Contract 를 Ledger-Contract trailer 로, 아직 어느 커밋에도 연결되지 않은
    그 Contract 의 D 를 Ledger-Decision trailer 로 붙인다.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from . import gitutil, store

BLOCK_RE = re.compile(r"```ledger[ \t]*\n(.*?)```", re.DOTALL)
D_FIELDS = ("what", "why")

REASON_MISSING = (
    "Ledger: 답변 끝에 ```ledger 블록이 없습니다. 이번 답변에서 내린 결정을 "
    '한 줄에 하나씩 JSON 으로 적어 주세요. 예: {"type":"D","what":"...","why":"...",'
    '"alternatives":["..."]}  결정이 없으면 빈 블록을 남기면 됩니다.'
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
    """(블록 있음, 받은 D 목록, 거부한 항목, 형식 오류) 를 돌려준다. 마지막 블록만 본다."""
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

def stop_hook(stdin_text: str) -> tuple[str, int]:
    """(stdout 으로 낼 문자열, exit code)"""
    data = json.loads(stdin_text or "{}")
    retry = bool(data.get("stop_hook_active"))
    answer = last_answer(data["transcript_path"]) if data.get("transcript_path") else ""
    found, ds, rejected, errors = parse_block(answer)
    active = store.active_contract()
    refs = [store.cref(active)] if active else []

    if (not found or errors) and not retry:
        reason = REASON_MISSING if not found else "Ledger: 블록 형식 오류 — " + "; ".join(errors)
        store.append("R", {
            "session_id": data.get("session_id"), "block_found": found,
            "outcome": "returned", "errors": errors, "decisions": [], "rejected": rejected,
        })
        return json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False), 0

    d_ids = []
    if not errors:
        for d in ds:
            rec = store.append("D", {
                "what": d["what"], "why": d["why"],
                "alternatives": d.get("alternatives", []),
                "decided_by": d.get("decided_by", "agent"),
                "refs": d.get("refs") or refs,
                "session_id": data.get("session_id"),
            })
            d_ids.append(rec["id"])
    warning = None
    if not found:
        warning = "반송 후에도 ledger 블록 없음 — 통과시킴"
    elif errors:
        warning = "반송 후에도 형식 오류 — 통과시킴"
    store.append("R", {
        "session_id": data.get("session_id"), "block_found": found,
        "outcome": "passed_with_warning" if warning else "recorded",
        "warning": warning, "errors": errors, "decisions": d_ids, "rejected": rejected,
    })
    return "", 0


# ---------------------------------------------------------------- commit-msg

def commit_msg_hook(msg_path: str) -> int:
    msg = Path(msg_path).read_text(encoding="utf-8")
    if re.search(r"^Ledger-Contract:", msg, re.MULTILINE):
        return 0  # 이미 붙어 있으면 그대로 (amend 등)
    active = store.active_contract()
    if not active:
        sys.stderr.write("ledger: 열린 Contract 가 없습니다. `ledger contract open` 또는 `ledger contract use` 후 커밋하세요.\n")
        return 1
    ref = store.cref(active)
    linked = set(gitutil.all_trailer_values("Ledger-Decision"))
    pending = [
        r["id"] for r in store.read_all()
        if r["type"] == "D" and r["id"] not in linked
        and any(x.split("@")[0] == active["id"] for x in r.get("refs", []))
    ]
    args = ["interpret-trailers", "--in-place", "--trailer", f"Ledger-Contract: {ref}"]
    if pending:
        args += ["--trailer", f"Ledger-Decision: {', '.join(pending)}"]
    gitutil.git(*args, msg_path)
    return 0


# ---------------------------------------------------------------- install

def install(python: str, pkg_root: Path) -> dict:
    top = gitutil.toplevel()
    hooks_dir = Path(gitutil.git("rev-parse", "--git-path", "hooks"))
    if not hooks_dir.is_absolute():
        hooks_dir = top / hooks_dir
    hooks_dir.mkdir(parents=True, exist_ok=True)
    hook = hooks_dir / "commit-msg"
    hook.write_text(
        "#!/bin/sh\n"
        f'PYTHONPATH="{pkg_root}" exec "{python}" -m ledger hook commit-msg "$1"\n'
    )
    hook.chmod(0o755)

    settings_path = top / ".claude" / "settings.json"
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings = json.loads(settings_path.read_text()) if settings_path.exists() else {}
    cmd = f'PYTHONPATH="{pkg_root}" "{python}" -m ledger hook stop'
    stop = settings.setdefault("hooks", {}).setdefault("Stop", [])
    if not any(h.get("command") == cmd for g in stop for h in g.get("hooks", [])):
        stop.append({"hooks": [{"type": "command", "command": cmd}]})
    settings_path.write_text(json.dumps(settings, ensure_ascii=False, indent=2) + "\n")

    info = {"installed_at": store.now(), "base_commit": gitutil.head()}
    d = store.ledger_dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / "install.json").write_text(json.dumps(info, ensure_ascii=False) + "\n")
    gi = top / ".gitignore"
    lines = gi.read_text().splitlines() if gi.exists() else []
    if ".ledger/" not in lines:
        gi.write_text("\n".join(lines + [".ledger/"]) + "\n")
    return info
