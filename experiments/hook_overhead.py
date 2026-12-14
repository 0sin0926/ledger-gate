"""오버헤드 지표: hook 한 번이 Claude Code 턴에 더하는 지연(프로세스 시작 포함 wall time)과 brief 길이.

    python3 experiments/hook_overhead.py [반복 수]

임시 저장소에 설치하고 Contract·D 를 채운 뒤 각 hook 을 N 번 실행해 중앙값·최댓값을 낸다.
"""
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

N = int(sys.argv[1]) if len(sys.argv) > 1 else 20
LEDGER = str(Path(__file__).resolve().parent.parent / "bin" / "ledger")
tmp = Path(tempfile.mkdtemp()) / "repo"
tmp.mkdir()


def sh(*a, stdin=None):
    return subprocess.run(a, cwd=tmp, input=stdin, capture_output=True, text=True, check=True)


sh("git", "init", "-q", "-b", "main")
sh("git", "config", "user.email", "b@example.invalid")
sh("git", "config", "user.name", "b")
(tmp / "a.txt").write_text("a\n")
sh("git", "add", ".")
sh("git", "commit", "-q", "-m", "init")
sh(LEDGER, "install-hooks")
sh(LEDGER, "contract", "open", "--goal", "벤치마크", "--done-when", "x", "--scope", "a.txt")
for i in range(30):   # 기록이 쌓인 상태에서 잰다
    sh(LEDGER, "decision", "add", "--what", f"결정 {i}", "--why", "이유 " * 20)

answer = '작업 완료\n```ledger\n{"type":"D","what":"w","why":"y"}\n```'
transcript = tmp / "t.jsonl"
transcript.write_text(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": answer}]}}) + "\n")
cases = {
    "SessionStart": ("session-start", {"session_id": "b", "source": "startup"}),
    "UserPromptSubmit": ("prompt", {"session_id": "b", "prompt": "hi"}),
    "Stop": ("stop", {"session_id": "b", "transcript_path": str(transcript), "stop_hook_active": False,
                      "last_assistant_message": answer}),
}
out = {}
for name, (which, payload) in cases.items():
    ts = []
    for _ in range(N):
        t0 = time.perf_counter()
        r = sh(LEDGER, "hook", which, stdin=json.dumps(payload))
        ts.append((time.perf_counter() - t0) * 1000)
    out[name] = {"median_ms": round(statistics.median(ts), 1), "max_ms": round(max(ts), 1)}
    if which == "session-start":
        out[name]["brief_chars"] = len(json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"])
print(json.dumps({"runs": N, "python": sys.version.split()[0], "hooks": out}, ensure_ascii=False, indent=2))
