"""교차 검사 인스펙터 (F3, W3).

만드는 모델과 보는 모델을 나눈다. 인스펙터는
  - 새 프로세스(새 세션)에서
  - 별도 git worktree(detached)에서, 읽기 전용 도구만으로
  - Contract 의 done_when 대비 diff·Decision·Evidence 를 읽고
  - 지적(Finding) 목록만 JSON 으로 돌려준다. 코드는 고치지 않는다.
돌려받은 지적은 F 레코드가 되고, 받을지 말지는 사람이 `ledger finding decide` 로 정한다(F5).

어댑터는 inspect(prompt, cwd) -> (텍스트, 메타) 하나로 감싼다 (D-05). CLI 마다 출력 형식이 달라서다.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import gitutil, store

DEFAULT_MAX_CHARS = 24000   # 인스펙터 1회 입력 상한(문자) — 토큰 상한 대신
DEFAULT_MAX_ROUNDS = 2      # 같은 Contract 에 대한 인스펙션 라운드 상한 (지적→수정→지적 루프 방지)
READ_ONLY_TOOLS = ["Read", "Grep", "Glob"]
DENIED_TOOLS = ["Bash", "Edit", "Write", "NotebookEdit", "WebFetch", "WebSearch"]

PROMPT = """당신은 독립 인스펙터다. 아래 Contract(정한 것)와 변경(만든 것)을 맞대어 읽고, 어긋나는 곳을 지적한다.
- 코드를 고치지 않는다. 파일을 만들거나 수정하지 않는다. 지적만 한다.
- 현재 폴더는 검사 대상 커밋의 읽기 전용 사본이다. 필요하면 파일을 직접 읽어 확인한다.
- 근거는 `파일:줄` 로 댄다. 추측이면 "추측" 이라고 적는다.
- Evidence 의 PASS 는 테스트가 통과했다는 뜻일 뿐이다. 테스트가 못 잡는 것(기준과 구현의 어긋남, 빠진 경우, 판정의 허점)을 찾는다.
- high 는 Contract 의 완료 조건이나 금지 조건이 실제로 깨지는 경우에만 쓴다.
- Contract 의 금지 조건(not_allowed)은 하나씩 따로 확인하고, 어긴 곳이 있으면 반드시 지적에 넣는다.
- 원인이 다른 문제는 지적을 나눈다. 한 지적에 여러 문제를 몰아 넣지 않는다.

다음 JSON 하나만 출력한다 (코드블록·설명문 없이). 지적은 0~12개, 한국어로 짧게.
{{"verdict": "PASS" | "FAIL" | "UNSURE",
  "findings": [{{"severity": "high|medium|low", "location": "파일:줄", "issue": "...", "suggestion": "..."}}]}}

## Contract
{contract}

## Decision (이 변경에 연결된 결정)
{decisions}

## Evidence (이 변경 내용에 대해 실행된 테스트)
{evidence}

## 변경 ({rng})
{diff}
"""


# ---------------------------------------------------------------- adapters

class AdapterError(RuntimeError):
    """어댑터 단계 실패. output 에 CLI 의 stdout/stderr 앞부분을 담아 R(inspect_failed)에 남긴다."""

    def __init__(self, msg: str, output: str = ""):
        super().__init__(msg)
        self.output = output


def _out(r: subprocess.CompletedProcess) -> str:
    return f"[stdout]\n{(r.stdout or '')[:2000]}\n[stderr]\n{(r.stderr or '')[:1000]}"


def _run(cmd: list[str], cwd: Path, timeout: int) -> subprocess.CompletedProcess:
    # 검사 대상 사본에도 .claude/settings.json 이 있으면 인스펙터 세션 안에서 Ledger hook 이 돈다
    # (Stop hook 이 ledger 블록 없는 답변을 반송해 JSON 대신 빈 블록이 최종 출력이 됨). 인스펙터에서는 끈다.
    env = {**os.environ, "LEDGER_HOOKS_OFF": "1"}
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env)


def adapter_claude(prompt: str, cwd: Path, model: str | None, max_turns: int, timeout: int) -> tuple[str, dict]:
    cmd = ["claude", "-p", prompt, "--model", model or "claude-sonnet-5-5",
           "--permission-mode", "dontAsk", "--allowedTools", *READ_ONLY_TOOLS,
           "--disallowedTools", *DENIED_TOOLS, "--max-turns", str(max_turns), "--output-format", "json"]
    r = _run(cmd, cwd, timeout)
    if r.returncode != 0 and not r.stdout.strip():
        raise AdapterError(f"claude 실행 실패: {r.stderr.strip()[:300]}", _out(r))
    try:
        d = json.loads(r.stdout)
    except json.JSONDecodeError as e:
        raise AdapterError(f"claude 출력이 JSON 이 아님: {e}", _out(r)) from e
    if d.get("is_error"):   # 인증 만료·한도 초과 등은 subtype=success 여도 is_error 로 온다
        raise AdapterError(f"claude 인스펙터 오류: {str(d.get('result'))[:300]}", _out(r))
    return d.get("result", ""), {"session_id": d.get("session_id"), "cost_usd": d.get("total_cost_usd"),
                                 "num_turns": d.get("num_turns"), "subtype": d.get("subtype"),
                                 "model": model or "claude-sonnet-5-5"}


def adapter_gemini(prompt: str, cwd: Path, model: str | None, max_turns: int, timeout: int) -> tuple[str, dict]:
    # 비대화형 -p 모드에서는 쓰기 도구가 승인 없이 실행되지 않는다(기본 승인 모드).
    cmd = ["gemini", "-p", prompt, "--output-format", "json"] + (["-m", model] if model else [])
    r = _run(cmd, cwd, timeout)
    if r.returncode != 0 and not r.stdout.strip().startswith("{"):
        raise RuntimeError(f"gemini 실행 실패: {(r.stderr or r.stdout).strip()[:300]}")
    d = json.loads(r.stdout)
    if d.get("error"):
        raise RuntimeError(f"gemini 인스펙터 오류: {str(d['error'].get('message'))[:200]}")
    return d.get("response", ""), {"model": model or "gemini-default", "stats": d.get("stats", {}).get("models")}


def adapter_codex(prompt: str, cwd: Path, model: str | None, max_turns: int, timeout: int) -> tuple[str, dict]:
    cmd = ["codex", "exec", "--json", "-s", "read-only"] + (["-m", model] if model else []) + [prompt]
    r = _run(cmd, cwd, timeout)
    if r.returncode != 0:
        raise AdapterError(f"codex 실행 실패: {(r.stderr or r.stdout).strip()[:300]}", _out(r))
    text = ""
    for line in r.stdout.splitlines():   # JSONL 이벤트 중 마지막 에이전트 메시지
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        item = ev.get("item") or ev.get("msg") or {}
        if item.get("type") in ("agent_message", "assistant_message"):
            text = item.get("text") or item.get("message") or text
    return text, {"model": model or "codex-default"}


def adapter_fake(prompt: str, cwd: Path, model: str | None, max_turns: int, timeout: int) -> tuple[str, dict]:
    """테스트용: LEDGER_FAKE_INSPECTOR_FILE 의 내용을 인스펙터 출력으로 돌려준다."""
    p = os.environ.get("LEDGER_FAKE_INSPECTOR_FILE")
    if not p:
        raise RuntimeError("fake 어댑터에는 LEDGER_FAKE_INSPECTOR_FILE 이 필요합니다")
    if os.environ.get("LEDGER_FAKE_INSPECTOR_ERROR"):
        raise RuntimeError(os.environ["LEDGER_FAKE_INSPECTOR_ERROR"])
    Path(os.environ.get("LEDGER_FAKE_PROMPT_OUT", os.devnull)).write_text(prompt)
    return Path(p).read_text(encoding="utf-8"), {"model": "fake"}


ADAPTERS = {"claude": adapter_claude, "gemini": adapter_gemini, "codex": adapter_codex, "fake": adapter_fake}


# ---------------------------------------------------------------- context

def _range(spec: str | None) -> tuple[str | None, str]:
    """'A..B' / 'B' / None(HEAD) -> (base 제외, tip)"""
    if spec and ".." in spec:
        a, b = spec.split("..", 1)
        return gitutil.resolve(a), gitutil.resolve(b or "HEAD")
    tip = gitutil.resolve(spec or "HEAD")
    parent = gitutil.git("rev-parse", "--verify", "-q", f"{tip}^", check=False) or None
    return parent, tip


def collect(spec: str | None) -> dict:
    from .cli import build_trace   # 순환 import 회피
    base, tip = _range(spec)
    commits = gitutil.commits_between(base, tip)
    traces = [build_trace(c) for c in commits]
    crefs = []
    for t in traces:
        for c in t["contracts"]:
            if c["ref"] not in [x["ref"] for x in crefs]:
                crefs.append(c)
    ds = {d["id"]: d for t in traces for d in t["decisions"]}
    es = {e["id"]: e for t in traces for e in t["evidence"]}
    diff = gitutil.git("diff", base, tip) if base else gitutil.git("show", "--format=", tip)
    return {"base": base, "tip": tip, "commits": commits, "contracts": crefs,
            "decisions": list(ds.values()), "evidence": list(es.values()), "diff": diff}


def build_prompt(ctx: dict, max_chars: int) -> tuple[str, bool]:
    contract = "\n".join(
        f"- {c['ref']}: {c.get('goal')}\n"
        + "".join(f"  - 완료 조건: {x}\n" for x in c.get("done_when", []))
        + "".join(f"  - 금지 조건: {x}\n" for x in c.get("not_allowed", []))
        + (f"  - 바꿔도 되는 범위(scope): {', '.join(c['scope'])}\n" if c.get("scope") else "")
        for c in ctx["contracts"]).rstrip() or "(없음)"
    decisions = "\n".join(f"- {d['id']} [{d.get('decided_by')}] {d.get('what')} — {d.get('why')}"
                          for d in ctx["decisions"]) or "(없음)"
    evidence = "\n".join(f"- {e['id']} {e['result']} exit={e['exit_code']} cmd=`{' '.join(e['cmd'])}`"
                         for e in ctx["evidence"]) or "(없음)"
    rng = f"{(ctx['base'] or '')[:7]}..{ctx['tip'][:7]}, 커밋 {len(ctx['commits'])}개"
    head = PROMPT.format(contract=contract, decisions=decisions, evidence=evidence, rng=rng, diff="")
    budget = max(0, max_chars - len(head))
    diff = ctx["diff"]
    truncated = len(diff) > budget
    if truncated:
        diff = diff[:budget] + "\n… (입력 상한으로 diff 가 잘림 — 나머지는 폴더의 파일을 직접 읽을 것)"
    return head + diff, truncated


def parse_findings(text: str) -> dict:
    """인스펙터 출력에서 {"verdict", "findings"} JSON 을 꺼낸다. 코드블록·앞뒤 설명을 견딘다."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.MULTILINE)
    starts = [m.start() for m in re.finditer(r"\{", text)]
    for s in starts:
        depth = 0
        for i in range(s, len(text)):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    try:
                        obj = json.loads(text[s:i + 1])
                    except json.JSONDecodeError:
                        break
                    if isinstance(obj, dict) and "findings" in obj:
                        return obj
                    break
    raise ValueError("인스펙터 출력에서 findings JSON 을 찾지 못했습니다")


# ---------------------------------------------------------------- run

def rounds_so_far(contract_refs: list[str], records: list[dict]) -> int:
    ids = {r.split("@")[0] for r in contract_refs}
    return sum(1 for r in records if r["type"] == "R" and r.get("kind") == "inspect"
               and ids & {x.split("@")[0] for x in r.get("contracts", [])})


def run(spec: str | None, adapter: str = "claude", model: str | None = None,
        max_chars: int = DEFAULT_MAX_CHARS, max_rounds: int = DEFAULT_MAX_ROUNDS,
        max_turns: int = 12, timeout: int = 600) -> dict:
    if adapter not in ADAPTERS:
        raise ValueError(f"알 수 없는 어댑터: {adapter} (가능: {', '.join(ADAPTERS)})")
    ctx = collect(spec)
    refs = [c["ref"] for c in ctx["contracts"]]
    rnd = rounds_so_far(refs, store.read_all()) + 1
    if refs and rnd > max_rounds:
        raise RuntimeError(f"라운드 상한 초과: {', '.join(refs)} 는 이미 {rnd - 1}회 검사했습니다 (상한 {max_rounds}). "
                           "남은 지적은 백로그로 두거나 --max-rounds 를 사람이 올리세요.")
    prompt, truncated = build_prompt(ctx, max_chars)

    wt = Path(tempfile.mkdtemp(prefix="ledger-inspect-")) / "wt"
    gitutil.git("worktree", "add", "--detach", "-q", str(wt), ctx["tip"])
    t0 = time.perf_counter()
    try:
        text, meta = ADAPTERS[adapter](prompt, wt, model, max_turns, timeout)
        changed = gitutil.git("-C", str(wt), "status", "--porcelain", check=False)
    except (RuntimeError, subprocess.TimeoutExpired, FileNotFoundError, json.JSONDecodeError) as e:
        # 어댑터 단계 실패(인증 만료·한도·타임아웃·CLI 없음·출력 형식)도 남긴다. 라운드로는 세지 않는다.
        kind = {"TimeoutExpired": "타임아웃", "FileNotFoundError": "CLI 를 찾을 수 없음",
                "JSONDecodeError": "CLI 출력이 JSON 이 아님"}.get(type(e).__name__, "어댑터 오류")
        store.append("R", {"kind": "inspect_failed", "adapter": adapter, "stage": "adapter", "contracts": refs,
                           "error": f"{kind}: {e}"[:2000], "output": getattr(e, "output", ""), "prompt_chars": len(prompt),
                           "elapsed_s": round(time.perf_counter() - t0, 1)})
        raise RuntimeError(f"{kind}: {str(e)[:300]}") from e
    finally:
        gitutil.git("worktree", "remove", "--force", str(wt), check=False)
        shutil.rmtree(wt.parent, ignore_errors=True)
    elapsed = round(time.perf_counter() - t0, 1)

    try:
        parsed = parse_findings(text)
    except ValueError:
        # 실패도 기록한다 (비용이 들었고, 왜 실패했는지 사람이 봐야 한다). 라운드로는 세지 않는다.
        store.append("R", {"kind": "inspect_failed", "adapter": adapter, "stage": "parse", **meta, "contracts": refs,
                           "prompt_chars": len(prompt), "elapsed_s": elapsed, "raw": text})
        raise ValueError(f"인스펙터 출력에서 findings JSON 을 찾지 못했습니다 "
                         f"(subtype={meta.get('subtype')}, 출력 {len(text)}자, 앞부분: {text[:200]!r})")
    r = store.append("R", {
        "kind": "inspect", "adapter": adapter, **meta, "round": rnd, "range": [ctx["base"], ctx["tip"]],
        "commits": ctx["commits"], "contracts": refs, "verdict": parsed.get("verdict"),
        "prompt_chars": len(prompt), "truncated": truncated, "elapsed_s": elapsed,
        "worktree_changed": bool(changed), "raw": text,
    })
    f_ids = []
    for f in parsed.get("findings", []):
        rec = store.append("F", {
            "action": "open", "severity": f.get("severity"), "location": f.get("location"),
            "issue": f.get("issue"), "suggestion": f.get("suggestion"),
            "contracts": refs, "commits": ctx["commits"], "inspection": r["id"], "adapter": adapter,
        })
        f_ids.append(rec["id"])
    return {"inspection": r["id"], "round": rnd, "verdict": parsed.get("verdict"), "findings": f_ids,
            "truncated": truncated, "worktree_changed": bool(changed), "meta": meta, "elapsed_s": elapsed}


def decide(fid: str, decision: str, why: str, delegated: str | None = None) -> dict:
    """사람이 지적 하나를 받거나(accept) 안 받는다(reject). 그 결정도 D 로 남는다 (F5, G3).

    에이전트 안에서 실행되면 거부한다. 사람이 결정을 맡겼다면 그 사유(delegated)를 남겨야 하고,
    그때 D 의 decided_by 는 'agent' 로, 위임 사유는 delegated 로 기록된다.
    """
    by = store.actor()
    if by == "agent" and not delegated:
        raise ValueError("지적 결정은 사람 몫입니다. 에이전트가 실행하려면 사람이 맡겼다는 사유를 "
                         "--delegated '...' 로 남기세요 (decided_by=agent 로 기록됨).")
    fs = store.findings()
    if fid not in fs:
        raise ValueError(f"없는 지적: {fid}")
    f = fs[fid]
    if f["status"] != "open":
        raise ValueError(f"{fid} 는 이미 결정됨: {f['status']}")
    if decision not in ("accept", "reject"):
        raise ValueError("decision 은 accept 또는 reject")
    word = "받음" if decision == "accept" else "안 받음"
    d = store.append("D", {
        "what": f"{fid} {word}: {f.get('issue')}", "why": why, "alternatives": [],
        "decided_by": by, "refs": f.get("contracts", []), "commits": [], "finding": fid,
        **({"delegated": delegated} if by == "agent" else {}),
    })
    store.append("F", {"action": "decide", "decision": decision, "why": why, "d_id": d["id"]}, record_id=fid)
    return d
