"""ledger.jsonl append-only 저장소.

- 기존 줄은 절대 수정하지 않는다 (D-01). 정정도 새 레코드로 남긴다.
- 읽기+ID 할당+추가를 하나의 파일 잠금 안에서 처리한다.
"""
from __future__ import annotations

import datetime as _dt
import fcntl
import json
import os
from pathlib import Path

from . import gitutil

TYPES = ("C", "D", "E", "R", "F")


def ledger_dir() -> Path:
    env = os.environ.get("LEDGER_DIR")
    if env:
        return Path(env)
    return gitutil.toplevel() / ".ledger"


def ledger_file() -> Path:
    return ledger_dir() / "ledger.jsonl"


def now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


AGENT_ENV = ("CLAUDECODE", "AI_AGENT", "CODEX_SANDBOX", "GEMINI_CLI")


def actor() -> str:
    """이 명령을 실행한 주체. 에이전트(Claude Code 등)의 도구 실행 안이면 'agent'.

    에이전트가 환경 변수를 지우면 속일 수 있다 — 규칙 수준의 구분이다 (README 한계 참고).
    """
    return "agent" if any(os.environ.get(k) for k in AGENT_ENV) else "human"


def read_all(path: Path | None = None) -> list[dict]:
    path = path or ledger_file()
    if not path.exists():
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    # 기록은 고치지 않는다(append-only). 주체 정정 R 이 있으면 읽을 때 반영하고 원래 값을 남긴다.
    fixes = {}
    for r in out:
        if r["type"] == "R" and r.get("kind") == "attribution":
            for i in r.get("ids", []):
                fixes[i] = (r["decided_by"], r["id"])
    if fixes:
        for r in out:
            if r["type"] == "D" and r.get("id") in fixes and "what" in r:
                r["decided_by_recorded"] = r.get("decided_by")
                r["decided_by"], r["attribution_fix"] = fixes[r["id"]]
    return out


def _next_id(records: list[dict], rtype: str) -> str:
    n = sum(1 for r in records if r["type"] == rtype and r.get("action", "open") == "open")
    return f"{rtype}-{n + 1:02d}"


def append(rtype: str, fields: dict, *, record_id: str | None = None) -> dict:
    """레코드 하나를 추가하고 그 레코드를 돌려준다.

    record_id 를 주면 그 ID를 그대로 쓴다 (C의 revise/close 처럼 같은 ID의 새 레코드).
    """
    if rtype not in TYPES:
        raise ValueError(f"알 수 없는 레코드 종류: {rtype}")
    path = ledger_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.seek(0)
            records = [json.loads(l) for l in f.read().splitlines() if l.strip()]
            rec = {"id": record_id or _next_id(records, rtype), "type": rtype, "ts": now()}
            rec.update(fields)
            f.seek(0, os.SEEK_END)
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
    return rec


# ---- Contract 상태 계산 (레코드를 다시 읽어 매번 계산, 별도 가변 상태 없음) ----

def contracts(records: list[dict] | None = None) -> dict[str, dict]:
    """C-id -> 최신 상태 {id, version, status, goal, ...}"""
    records = read_all() if records is None else records
    state: dict[str, dict] = {}
    for r in records:
        if r["type"] != "C":
            continue
        action = r.get("action", "open")
        if action == "open":
            state[r["id"]] = {**r, "status": "open"}
        elif action == "revise" and r["id"] in state:
            state[r["id"]].update({k: v for k, v in r.items() if k not in ("action", "ts")})
            state[r["id"]]["status"] = "open"
        elif action == "close" and r["id"] in state:
            state[r["id"]]["status"] = "closed"
        # action == "use" 는 활성 전환 이력일 뿐 상태를 바꾸지 않는다
    return state


def install_info() -> dict:
    p = ledger_dir() / "install.json"
    return json.loads(p.read_text()) if p.exists() else {}


def findings(records: list[dict] | None = None) -> dict[str, dict]:
    """F-id -> 최신 상태 {..., status: open|accepted|rejected, decision_why}"""
    records = read_all() if records is None else records
    state: dict[str, dict] = {}
    for r in records:
        if r["type"] != "F":
            continue
        if r.get("action", "open") == "open":
            state[r["id"]] = {**r, "status": "open"}
        elif r.get("action") == "decide" and r["id"] in state:
            state[r["id"]]["status"] = "accepted" if r["decision"] == "accept" else "rejected"
            state[r["id"]]["decision_why"] = r.get("why")
            state[r["id"]]["decision_d"] = r.get("d_id")
    return state


def active_file() -> Path:
    return ledger_dir() / "active"


def active_contract() -> dict | None:
    p = active_file()
    if not p.exists():
        return None
    cid = p.read_text().strip()
    c = contracts().get(cid)
    if c and c["status"] == "open":
        return c
    return None


def set_active(cid: str) -> None:
    """활성 Contract 포인터. 전환 이력은 CLI 가 C(action=use) 레코드로 따로 남긴다."""
    active_file().parent.mkdir(parents=True, exist_ok=True)
    active_file().write_text(cid + "\n")


def cref(c: dict) -> str:
    return f"{c['id']}@v{c['version']}"
