"""brief 재주입 (F1, W3).

세션이 시작되거나(startup/resume/clear) 컨텍스트가 압축된 직후(compact) Claude Code 의
SessionStart hook 이 이 brief 를 additionalContext 로 넣는다.
MEMORY.md·compaction 요약은 한 도구 안에서만 이어지므로, 열린 C·최근 D·최신 E·미결 지적을
ledger 에서 다시 읽어 에이전트에게 돌려준다.
"""
from __future__ import annotations

import json
import time

from . import gitutil, store

DEFAULT_MAX_CHARS = 3000
BLOCK_HELP = (
    "답변 마지막에 ```ledger 블록을 남긴다. 한 줄에 JSON 하나: "
    '{"type":"D","what":"...","why":"...","alternatives":["..."]}. '
    "이번 턴에 커밋했다면 D 1개 이상. E(테스트 결과)는 `ledger run-test -- <명령>` 으로만 생긴다."
)


def _short(s: str | None, n: int = 160) -> str:
    s = (s or "").replace("\n", " ")
    return s if len(s) <= n else s[: n - 1] + "…"


def build_brief(max_chars: int = DEFAULT_MAX_CHARS) -> str:
    records = store.read_all()
    cs = store.contracts(records)
    active = store.active_contract()
    lines = ["# Ledger brief (ledger.jsonl 에서 다시 읽음)"]

    if active:
        lines.append(f"## 활성 Contract {store.cref(active)} — {_short(active.get('goal'))}")
        for k, label in (("done_when", "완료 조건"), ("not_allowed", "금지"), ("scope", "범위")):
            for v in active.get(k, []) or []:
                lines.append(f"- {label}: {_short(v)}")
    else:
        lines.append("## 활성 Contract 없음 — 커밋 전에 사람이 `ledger contract open` 해야 함")

    others = [c for c in cs.values() if c["status"] == "open" and (not active or c["id"] != active["id"])]
    if others:
        lines.append("## 그 밖의 열린 Contract")
        lines += [f"- {store.cref(c)} {_short(c.get('goal'), 80)}" for c in others]

    if active:
        ds = [r for r in records if r["type"] == "D" and any(x.split("@")[0] == active["id"] for x in r.get("refs", []))]
        if ds:
            lines.append("## 최근 Decision (이 Contract)")
            lines += [f"- {d['id']} [{d.get('decided_by')}] {_short(d['what'], 100)} — {_short(d['why'], 100)}" for d in ds[-5:]]
        es = [r for r in records if r["type"] == "E" and (r.get("validated_against") or "").split("@")[0] == active["id"]]
        if es:
            e = es[-1]
            lines.append(f"## 최신 Evidence {e['id']}: {e['result']} (exit {e['exit_code']}) `{' '.join(e['cmd'])}` "
                         f"commit {str(e.get('commit'))[:7]}{' (커밋 전 실행)' if e.get('dirty') else ''}")

    open_f = [f for f in store.findings(records).values() if f["status"] == "open"]
    if open_f:
        lines.append(f"## 사람 결정을 기다리는 지적 {len(open_f)}건 (에이전트가 결정하지 않음)")
        lines += [f"- {f['id']} [{f.get('severity')}] {_short(f.get('issue'), 100)}" for f in open_f[:5]]

    lines.append("## 규칙")
    lines.append(f"- {BLOCK_HELP}")
    text = "\n".join(lines)
    if len(text) > max_chars:
        text = text[: max_chars - 30] + "\n… (brief 상한으로 잘림)"
    return text


def session_start_hook(stdin_text: str) -> tuple[str, int]:
    t0 = time.perf_counter()
    data = json.loads(stdin_text or "{}")
    text = build_brief()
    store.append("R", {
        "kind": "session", "session_id": data.get("session_id"), "source": data.get("source"),
        "head": gitutil.head(), "brief_chars": len(text),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
    })
    out = {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}
    return json.dumps(out, ensure_ascii=False), 0
