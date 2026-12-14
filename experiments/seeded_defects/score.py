"""탐지율 채점: 인스펙터 지적(F)을 심은 결함(<세트>/defects.json)에 맞춘다.

    python3 score.py <세트 폴더> <실험 저장소>

대응 규칙: 지적 위치(파일:줄 또는 파일:시작-끝)가 결함 줄 ±2 안이고, 지적 문장에 그 결함의 키워드가 하나 이상 있다.
범위가 10줄을 넘는 넓은 위치나 줄이 없는 지적은 키워드가 2개 이상 맞아야 한다.

- 느슨한 탐지: 대응하는 지적이 하나라도 있는 결함 수
- 엄격한 탐지: 지적 하나가 결함 하나에만 대응하도록 최대 매칭을 한 결함 수 (한 지적에 몰아 쓴 경우를 깎는다)

자동 채점은 근사치다 — score.txt 의 대응표를 사람이 다시 확인한다.
"""
import json
import re
import sys
from pathlib import Path

set_dir, repo = Path(sys.argv[1]), Path(sys.argv[2])
contract = json.loads((set_dir / "contract.json").read_text())
code = contract["code"]
defects = json.loads((set_dir / "defects.json").read_text())
src = (set_dir / code).read_text().splitlines()
for d in defects:
    d["line"] = next(i + 1 for i, l in enumerate(src) if d["snippet"] in l)

recs = [json.loads(l) for l in (repo / ".ledger" / "ledger.jsonl").read_text().splitlines() if l.strip()]
fs = [r for r in recs if r["type"] == "F" and r.get("action", "open") == "open"]
pat = re.compile(re.escape(code) + r":(\d+)(?:-(\d+))?")
cand = {}   # finding id -> [defect id]
for f in fs:
    text = f"{f.get('issue', '')} {f.get('suggestion', '')}"
    spans = [(int(a), int(b or a)) for a, b in pat.findall(f.get("location") or "")]
    exact = [(a, b) for a, b in spans if b - a <= 10]
    cand[f["id"]] = []
    for d in defects:
        kw = sum(k in text for k in d["keywords"])
        near = any(a - 2 <= d["line"] <= b + 2 for a, b in exact)
        if (near and kw >= 1) or (not exact and kw >= 2):
            cand[f["id"]].append(d["id"])

lenient = {d["id"] for v in cand.values() for d in [{"id": x} for x in v]}

match = {}   # defect -> finding (이분 최대 매칭)


def augment(fid, seen):
    for did in cand[fid]:
        if did in seen:
            continue
        seen.add(did)
        if did not in match or augment(match[did], seen):
            match[did] = fid
            return True
    return False


for fid in cand:
    augment(fid, set())
n = len(defects)
other = [fid for fid, v in cand.items() if not v]
print(f"[{set_dir.name}] 느슨한 탐지 {len(lenient)}/{n} · 엄격한 탐지 {len(match)}/{n} · 지적 {len(fs)}건 · 결함에 안 맞는 지적 {len(other)}건")
for d in defects:
    hits = [fid for fid, v in cand.items() if d["id"] in v]
    print(f"  {d['id']} {code}:{d['line']:<3} {'탐지 ' + ','.join(hits) if hits else '놓침':<18} {d['rule']}")
for f in fs:
    print(f"  {f['id']} [{f.get('severity')}] {f.get('location')} — {f.get('issue')}")
