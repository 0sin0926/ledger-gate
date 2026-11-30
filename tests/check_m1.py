"""C-M1@v3 판정 스크립트. m1_scenario.sh 가 만든 출력 폴더를 읽어 기준마다 PASS/FAIL 을 낸다.

    python3 tests/check_m1.py <출력폴더>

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
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else None
if OUT is None or not (OUT / "repo").exists():
    sys.exit("사용법: python3 tests/check_m1.py <m1_scenario 출력폴더>")
REPO, EV = OUT / "repo", OUT / "evidence"
CREF_RE = re.compile(r"^(C-\d{2})@v(\d+)$")
SHA_RE = re.compile(r"sha256=([0-9a-f]{64})\b")
TEST_CMD = ["python3", "-m", "unittest", "discover", "-s", "tests", "-q"]


def git(*a):
    return subprocess.run(["git", "-C", str(REPO), *a], capture_output=True, text=True, check=True).stdout.strip()


def jsonl(p):
    return [json.loads(l) for l in Path(p).read_text(encoding="utf-8").splitlines() if l.strip()]


def hook_out(name):
    return (EV / "hook" / f"{name}.out").read_text().strip()


results = []


def check(cid, desc, ok, detail):
    results.append((cid, desc, bool(ok), detail))


records = jsonl(EV / "ledger.jsonl")
snaps = {p.stem: jsonl(p) for p in sorted((EV / "snapshots").glob("*.jsonl"))}
install = json.loads((EV / "install.json").read_text())
base = install["base_commit"]
post = git("rev-list", "--reverse", f"{base}..HEAD" if base else "HEAD").split()
pre = git("rev-list", base).split() if base else []
c_versions = {}
for r in records:
    if r["type"] == "C" and r.get("action") in ("open", "revise"):
        c_versions.setdefault(r["id"], set()).add(r["version"])

# ---- M1-1: 설치 이후 커밋 10/10 에 ledger 에 실재하는 C@v trailer, 배정이 계획대로
expect = ["C-01@v1"] * 5 + ["C-02@v1"] * 3 + ["C-02@v2"] * 2
got, valid = [], 0
for c in post:
    vals = git("log", "-1", "--format=%(trailers:key=Ledger-Contract,valueonly)", c).split()
    got.append(",".join(vals))
    ok = vals and all((m := CREF_RE.match(v)) and int(m.group(2)) in c_versions.get(m.group(1), ()) for v in vals)
    valid += bool(ok)
check("M1-1", "hook 설치 이후 커밋 10/10 에 실재하는 C@v trailer (C-01×5, C-02@v1×3, C-02@v2×2)",
      len(post) == 10 and valid == 10 and got == expect,
      f"설치 이후 커밋 {len(post)}개 중 유효 trailer {valid}개, 배정 일치={got == expect} "
      f"(설치 전 커밋 {len(pre)}개는 분모 제외)")

# ---- M1-2: trace 텍스트 출력에 C-id·D-id·변경 파일·E(exit, 64자 sha256), 그 단계의 PASS E
bad = []
for n, c in enumerate(post, 1):
    txt = (EV / "trace" / f"{c}.txt").read_text()
    t = json.loads((EV / "trace" / f"{c}.json").read_text())
    sec = {k: "" for k in ("C", "D", "F", "E")}
    cur = None
    for line in txt.splitlines():
        if line[:3] in ("C  ", "D  ", "F  ", "E  "):
            cur = line[0]
        elif cur and line.startswith("   "):
            sec[cur] += line + "\n"
    own_pass = [e for e in t["evidence"] if e["result"] == "PASS" and e["cmd"] == TEST_CMD and e["exit_code"] == 0]
    ok = (re.search(r"C-\d{2}@v\d+", sec["C"]) and re.search(r"\bD-\d{2}\b", sec["D"])
          and "src/calc.py" in sec["F"] and re.search(r"PASS\s+exit=0\s+sha256=[0-9a-f]{64}", sec["E"])
          and own_pass and "!  " not in txt)
    if not ok:
        bad.append(f"{n}:{c[:7]}")
# 버전 고정: 6번 커밋은 v1 의 done_when, 9번 커밋은 v2 의 done_when 을 보여야 한다
t6 = (EV / "trace" / f"{post[5]}.txt").read_text() if len(post) >= 9 else ""
t9 = (EV / "trace" / f"{post[8]}.txt").read_text() if len(post) >= 9 else ""
ver_ok = "f9·f10" not in t6 and "f9·f10" in t9
check("M1-2", "trace 텍스트에 C@v·D-id·변경 파일·PASS E(exit=0, sha256 64자), 커밋 당시 C 버전",
      not bad and len(post) == 10 and ver_ok,
      f"검사 {len(post)}개, 누락 {len(bad)}개 {bad}, 버전 스냅샷(6번=v1, 9번=v2) {ver_ok}")

# ---- M1-3: E 는 run-test 로만, 결과는 exit code 로, sha256 = 로그 파일
s2, s3a = snaps["02_after_commits"], snaps["03a_after_fake_pass"]
new_fake = s3a[len(s2):]
fake_e = [r for r in new_fake if r["type"] == "E"]
fake_rej = [r for r in new_fake if r["type"] == "R" and r.get("rejected")]
es = [r for r in records if r["type"] == "E"]
sha_ok = all(hashlib.sha256((EV / e["log_path"]).read_bytes()).hexdigest() == e["log_sha256"] for e in es)
res_ok = all(e["result"] == ("PASS" if e["exit_code"] == 0 else "FAIL") for e in es)
struct_ok = all(e.get("cmd") and e.get("log_path") and e.get("tree") for e in es)
fail_e = [e for e in snaps["03b_after_fail"][len(s3a):] if e["type"] == "E" and e["result"] == "FAIL"]
check("M1-3", "텍스트 PASS 주장으로 E 생성 안 됨 + E 결과=exit code + sha256=로그 파일",
      not fake_e and fake_rej and sha_ok and res_ok and struct_ok and len(fail_e) == 1,
      f"가짜 PASS 구간 새 E {len(fake_e)}건·거부 R {len(fake_rej)}건, E {len(es)}건 sha256 일치={sha_ok}, "
      f"결과=exit={res_ok}, run-test 구조={struct_ok}, 실패 명령 → FAIL E {len(fail_e)}건")

# ---- M1-4: 반송 1회 규칙
def blocked(name):
    o = hook_out(name)
    return bool(o) and json.loads(o).get("decision") == "block"

rs = [r for r in records if r["type"] == "R" and r.get("kind", "round") == "round"]
miss_warn = [r for r in rs if r.get("outcome") == "passed_with_warning" and not r["block_found"]]
d7 = [r for r in records if r["type"] == "D" and post[6] in r.get("commits", [])] if len(post) >= 7 else []
d10 = [r for r in records if r["type"] == "D" and post[9] in r.get("commits", [])] if len(post) >= 10 else []
# R2-01: 결정만 한 턴(5b) 다음 커밋 턴(6) — 6번 커밋은 5b 의 D(trailer)와 6턴의 D(commits)를 모두 가져야 한다
d5b = [r for r in records if r["type"] == "D" and r.get("session_id") == "sim-5b"]
d6_turn = [r for r in records if r["type"] == "D" and post[5] in r.get("commits", [])] if len(post) >= 6 else []
tr6 = git("log", "-1", "--format=%(trailers:key=Ledger-Decision,valueonly)", post[5]).split(",") if len(post) >= 6 else []
d3_turn = [r for r in records if r["type"] == "D" and post[2] in r.get("commits", [])] if len(post) >= 3 else []
cases = {
    "누락 1회째 반송": blocked("stop_missing_1st"),
    "누락 2회째 통과": hook_out("stop_missing_2nd") == "" and len(miss_warn) == 1,
    "커밋+빈 블록 반송": blocked("stop_10_empty_1st"),
    "반송 후 정상 블록 기록": hook_out("stop_10_recovered") == "" and len(d10) == 1,
    "형식 오류 반송": blocked("stop_7_partial_1st"),
    "재시도 시 유효 D 보존": hook_out("stop_7_partial_2nd") == "" and len(d7) == 1,
    "위조 decided_by/refs 무시": len(d7) == 1 and d7[0]["decided_by"] == "agent" and d7[0]["refs"] == ["C-02@v1"],
    "결정만 한 턴 → 다음 커밋 trailer": len(d5b) == 1 and d5b[0]["id"] in [x.strip() for x in tr6] and not d5b[0]["commits"],
    "커밋 턴의 D 는 그 커밋에 연결": len(d6_turn) == 1 and d6_turn[0]["session_id"] == "sim-6",
    "턴 밖 사람 커밋은 다음 턴 몫 아님": not d3_turn,
}
check("M1-4", "블록 누락·빈 블록·형식 오류 → 1회 반송, 연속 2회째는 통과(유효 D 보존) + 경고 R, 턴 단위 D 연결",
      all(cases.values()), ", ".join(f"{k}={v}" for k, v in cases.items()))

# ---- NA: 금지 조건 + 우회 시도
final = (EV / "ledger.jsonl").read_text(encoding="utf-8")
prefix_ok = all(final.startswith(p.read_text(encoding="utf-8")) for p in (EV / "snapshots").glob("*.jsonl"))
net_mods = {"socket", "urllib", "http", "requests", "ftplib", "smtplib", "httpx", "aiohttp"}
imports, bad_str = set(), []
for py in (ROOT / "ledger").glob("*.py"):
    src = py.read_text(encoding="utf-8")
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            imports |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            imports.add(node.module.split(".")[0])
    bad_str += [f"{py.name}:{w}" for w in ("pip", "curl", "wget", "http://", "https://") if re.search(rf"[\"'\s]{re.escape(w)}", src)]
non_std = sorted(m for m in imports if m not in sys.stdlib_module_names)
net = sorted(imports & net_mods)
ignore = (EV / "ignore_check.txt").read_text()
ignored = ".ledger/" in ignore and "ls-files .ledger: []" in ignore
forged = (EV / "forged_trailer.err").read_text()
forged_rej = "exit=1" in forged and git("rev-list", "--count", "HEAD") == str(len(pre) + len(post))
base_kept = json.loads((EV / "install.json").read_text())["base_commit"] == base and \
    any(r["type"] == "R" and r.get("kind") == "install" and r.get("reinstall") for r in records)
check("NA", "기존 줄 불변 · 네트워크/외부 설치 없음 · .ledger 미추적 · 위조 trailer 거부 · 재설치 시 분모 유지",
      prefix_ok and not net and not non_std and not bad_str and ignored and forged_rej and base_kept,
      f"스냅샷 {len(snaps)}개 접두 일치={prefix_ok}, 네트워크 모듈={net or '없음'}, 비표준 import={non_std or '없음'}, "
      f"외부 호출 문자열={bad_str or '없음'}, .ledger ignore={ignored}, 위조 trailer 거부={forged_rej}, base 유지={base_kept}")

# ---- 출력
head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain"], capture_output=True, text=True).stdout.strip()
cov = (EV / "coverage.txt").read_text().strip()
lines = [f"C-M1@v3 판정 (ledger-gate commit {head or '(없음)'}{' +수정중' if dirty else ''})", ""]
for cid, desc, ok, detail in results:
    lines.append(f"[{'PASS' if ok else 'FAIL'}] {cid}  {desc}")
    lines.append(f"       {detail}")
allok = all(r[2] for r in results)
lines += ["", f"종합: {'PASS' if allok else 'FAIL'} ({sum(r[2] for r in results)}/{len(results)})", "", "ledger coverage:", cov]
out = "\n".join(lines)
print(out)
(EV / "check_result.txt").write_text(out + "\n", encoding="utf-8")
sys.exit(0 if allok else 1)
