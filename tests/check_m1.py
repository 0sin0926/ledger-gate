"""C-M1@v3 판정 스크립트. m1_scenario.sh 가 만든 작업 폴더를 읽어 기준마다 PASS/FAIL 을 낸다.

    python3 tests/check_m1.py <작업폴더>

모든 기준이 PASS 면 exit 0, 하나라도 FAIL 이면 exit 1.
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = Path(sys.argv[1]) if len(sys.argv) > 1 else None
if WORK is None or not WORK.exists():
    sys.exit("사용법: python3 tests/check_m1.py <m1_scenario 작업폴더>")
EV = WORK / "evidence"
TRAILER_RE = re.compile(r"^C-\d{2}@v\d+$")


def git(*a):
    return subprocess.run(["git", "-C", str(WORK), *a], capture_output=True, text=True, check=True).stdout.strip()


def jsonl(p):
    return [json.loads(l) for l in Path(p).read_text(encoding="utf-8").splitlines() if l.strip()]


results = []


def check(cid, desc, ok, detail):
    results.append((cid, desc, ok, detail))


records = jsonl(EV / "ledger.jsonl")
install = json.loads((EV / "install.json").read_text())
base = install["base_commit"]
post = git("rev-list", f"{base}..HEAD" if base else "HEAD").split()

# ---- M1-1: 설치 이후 커밋 10/10 에 C trailer
with_trailer = 0
for c in post:
    vals = git("log", "-1", "--format=%(trailers:key=Ledger-Contract,valueonly)", c).split()
    if vals and all(TRAILER_RE.match(v) for v in vals):
        with_trailer += 1
pre = git("rev-list", base).split() if base else []
check("M1-1", "hook 설치 이후 커밋 10/10 에 Ledger-Contract trailer",
      len(post) == 10 and with_trailer == 10,
      f"설치 이후 커밋 {len(post)}개 중 {with_trailer}개 (설치 전 커밋 {len(pre)}개는 분모 제외)")

# ---- M1-2: trace 출력에 C, D, 변경 파일, E 4개 필드
bad = []
for c in post:
    t = json.loads((EV / "trace" / f"{c}.json").read_text())
    txt = (EV / "trace" / f"{c}.txt").read_text()
    ok = (t["contracts"] and t["contracts"][0].get("goal")
          and len(t["decisions"]) >= 1 and t["files"]
          and any("exit_code" in e and len(e.get("log_sha256", "")) == 64 for e in t["evidence"])
          and all(h in txt for h in ("C  Contract", "D  Decision", "F  변경 파일", "E  Evidence")))
    if not ok:
        bad.append(c[:7])
check("M1-2", "trace 출력에 C-id·D-id·변경 파일·E(exit, sha256) 모두 존재",
      not bad and len(post) == 10, f"검사 {len(post)}개, 누락 {len(bad)}개 {bad}")

# ---- M1-3: E 는 run-test 로만, 결과는 exit code 로, sha256 = 로그 파일
snap2 = jsonl(EV / "snapshots/02_after_commits.jsonl")
snap3 = jsonl(EV / "snapshots/03_after_negative.jsonl")
fake_r = [r for r in snap3[len(snap2):] if r["type"] == "R" and r.get("rejected")]
e_before = sum(r["type"] == "E" for r in snap2)
e_after_fake = sum(r["type"] == "E" for r in snap3) - 1  # 3b 의 실패 run-test 1건 제외
es = [r for r in records if r["type"] == "E"]
sha_ok = all(hashlib.sha256((EV / "logs" / f"{e['id']}.log").read_bytes()).hexdigest() == e["log_sha256"] for e in es)
res_ok = all(e["result"] == ("PASS" if e["exit_code"] == 0 else "FAIL") for e in es)
has_fail = any(e["result"] == "FAIL" and e["exit_code"] != 0 for e in es)
check("M1-3", "텍스트 PASS 주장으로 E 생성 안 됨 + E 결과=exit code + sha256 일치",
      e_after_fake == e_before and fake_r and sha_ok and res_ok and has_fail,
      f"가짜 PASS 전후 E {e_before}→{e_after_fake}, 거부 기록 {len(fake_r)}건, "
      f"E {len(es)}건 sha256 일치={sha_ok}, 결과=exit={res_ok}, FAIL E 존재={has_fail}")

# ---- M1-4: 블록 누락 → 1회 반송, 2회째 통과 + 경고
first = (EV / "stop_missing_1st.out").read_text().strip()
second = (EV / "stop_missing_2nd.out").read_text().strip()
first_block = bool(first) and json.loads(first).get("decision") == "block"
warn = [r for r in records if r["type"] == "R" and r.get("outcome") == "passed_with_warning"]
check("M1-4", "블록 누락 시 1회 반송, 연속 2회째는 통과 + 경고 R",
      first_block and second == "" and len(warn) == 1,
      f"1회째 decision=block: {first_block}, 2회째 출력 비어 있음: {second == ''}, 경고 R {len(warn)}건")

# ---- NA: 금지 조건
final = (EV / "ledger.jsonl").read_text(encoding="utf-8")
prefix_ok = all(final.startswith(p.read_text(encoding="utf-8")) for p in sorted((EV / "snapshots").glob("*.jsonl")))
net_mods = {"socket", "urllib", "http", "requests", "ftplib", "smtplib", "httpx", "aiohttp"}
imports = set()
for py in (ROOT / "ledger").glob("*.py"):
    for node in ast.walk(ast.parse(py.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            imports |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            imports.add(node.module.split(".")[0])
non_std = sorted(m for m in imports if m not in sys.stdlib_module_names)
net = sorted(imports & net_mods)
check("NA", "ledger.jsonl 기존 줄 불변 · 네트워크 모듈 없음 · 표준 라이브러리만 사용",
      prefix_ok and not net and not non_std,
      f"스냅샷 4개가 최종본의 앞부분과 일치={prefix_ok}, 네트워크 모듈={net or '없음'}, 비표준 import={non_std or '없음'}")

# ---- 출력
head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
lines = [f"C-M1@v3 판정 (ledger-gate commit {head or '(없음)'}, 작업폴더 {WORK})", ""]
for cid, desc, ok, detail in results:
    lines.append(f"[{'PASS' if ok else 'FAIL'}] {cid}  {desc}")
    lines.append(f"       {detail}")
allok = all(r[2] for r in results)
lines += ["", f"종합: {'PASS' if allok else 'FAIL'} ({sum(r[2] for r in results)}/{len(results)})"]
out = "\n".join(lines)
print(out)
(EV / "check_result.txt").write_text(out + "\n", encoding="utf-8")
sys.exit(0 if allok else 1)
