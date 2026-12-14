"""탐지율 채점: 인스펙터 지적(F)을 심은 결함(defects.json)에 맞춘다.

지적의 위치(cart.py:줄 또는 cart.py:시작-끝)가 결함 줄 ±3 안이고 키워드가 맞거나, 지적 문장에 그 결함의 키워드가 있으면 탐지로 본다.
지적 하나가 결함 여러 개를 함께 말하면 모두 탐지로 센다. 어느 결함에도 안 맞는 지적은 '기타 지적'.
자동 채점은 근사치다 — score.txt 의 대응표를 사람이 다시 확인한다.
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
repo = Path(sys.argv[1])
defects = json.loads((HERE / "defects.json").read_text())
src = (HERE / "cart.py").read_text().splitlines()
for d in defects:
    d["line"] = next(i + 1 for i, l in enumerate(src) if d["snippet"] in l)

recs = [json.loads(l) for l in (repo / ".ledger" / "ledger.jsonl").read_text().splitlines() if l.strip()]
fs = [r for r in recs if r["type"] == "F" and r.get("action", "open") == "open"]
hit = {d["id"]: [] for d in defects}
other = []
for f in fs:
    text = f"{f.get('issue', '')} {f.get('suggestion', '')}"
    spans = [(int(a), int(b or a)) for a, b in re.findall(r"cart\.py:(\d+)(?:-(\d+))?", f.get("location") or "")]
    lines = spans
    matched = False
    for d in defects:
        near = any(a - 3 <= d["line"] <= b + 3 for a, b in spans)
        kw = sum(k in text for k in d["keywords"]) >= 1
        if (near and kw) or (not lines and kw):
            hit[d["id"]].append(f["id"])
            matched = True
    if not matched:
        other.append(f["id"])

n = sum(1 for v in hit.values() if v)
print(f"탐지 {n}/{len(defects)} = {n / len(defects):.0%} · 지적 {len(fs)}건 · 결함에 안 맞는 지적 {len(other)}건")
for d in defects:
    print(f"  {d['id']} cart.py:{d['line']:<3} {'탐지 ' + ','.join(hit[d['id']]) if hit[d['id']] else '놓침':<16} {d['rule']}")
for f in fs:
    print(f"  {f['id']} [{f.get('severity')}] {f.get('location')} — {f.get('issue')}")
