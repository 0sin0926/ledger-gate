"""Ledger Gate 기능 테스트 (W3~W6). 임시 git 저장소에서 `bin/ledger` 를 실제로 실행한다.

    python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = str(ROOT / "bin" / "ledger")


class Repo:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "repo"
        self.dir.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.invalid")
        self.git("config", "user.name", "t")
        (self.dir / "src").mkdir()
        (self.dir / "src" / "a.py").write_text("x = 1\n")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "init")

    def run(self, *args, stdin=None, env=None, check=True):
        r = subprocess.run(list(args), cwd=self.dir, input=stdin, capture_output=True, text=True,
                           env={**os.environ, **(env or {})})
        if check and r.returncode != 0:
            raise AssertionError(f"{args} 실패 ({r.returncode}): {r.stdout}\n{r.stderr}")
        return r

    def git(self, *args, check=True):
        return self.run("git", *args, check=check)

    def ledger(self, *args, **kw):
        return self.run(LEDGER, *args, **kw)

    def records(self):
        p = self.dir / ".ledger" / "ledger.jsonl"
        return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]

    def commit(self, path="src/a.py", text="x = 2\n", msg="change", extra=()):
        (self.dir / path).parent.mkdir(parents=True, exist_ok=True)
        (self.dir / path).write_text(text)
        self.git("add", path)
        return self.git("commit", "-q", "-m", msg, *extra, check=False)

    def close(self):
        self.tmp.cleanup()


class Base(unittest.TestCase):
    def setUp(self):
        self.r = Repo()
        self.r.ledger("install-hooks")
        # 설치 산출물은 이 테스트에서 커밋 대상이 아니다 (base = 설치 시점 커밋)
        with open(self.r.dir / ".git" / "info" / "exclude", "a") as f:
            f.write(".claude/\n.gitignore\n.ledger-gate.json\n*.html\n")

    def tearDown(self):
        self.r.close()

    def open_contract(self, scope="src/"):
        self.r.ledger("contract", "open", "--goal", "a 를 바꾼다", "--done-when", "테스트 통과", "--scope", scope)


class InstallTest(Base):
    def test_installs_all_hooks(self):
        s = json.loads((self.r.dir / ".claude" / "settings.json").read_text())
        self.assertEqual(set(s["hooks"]), {"SessionStart", "UserPromptSubmit", "Stop"})
        hooks = Path(self.r.git("rev-parse", "--path-format=absolute", "--git-path", "hooks").stdout.strip())
        self.assertTrue((hooks / "commit-msg").exists() and (hooks / "pre-push").exists())
        self.assertIn(".ledger/", (self.r.dir / ".gitignore").read_text())


class BriefTest(Base):
    def test_session_start_injects_brief(self):
        self.open_contract()
        self.r.ledger("decision", "add", "--what", "표준 라이브러리만 쓴다", "--why", "설치를 단순하게")
        out = self.r.ledger("hook", "session-start", stdin=json.dumps({"session_id": "s1", "source": "compact"})).stdout
        ctx = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("C-01@v1", ctx)
        self.assertIn("표준 라이브러리만 쓴다", ctx)
        self.assertIn("```ledger", ctx)
        sess = [x for x in self.r.records() if x.get("kind") == "session"]
        self.assertEqual(sess[-1]["source"], "compact")

    def test_brief_is_capped(self):
        self.r.ledger("contract", "open", "--goal", "g" * 5000)
        self.assertLessEqual(len(self.r.ledger("brief").stdout), 3100)


class InspectTest(Base):
    def fake(self, findings):
        p = Path(self.r.tmp.name) / "fake.json"
        p.write_text(json.dumps({"verdict": "FAIL", "findings": findings}))
        return {"LEDGER_FAKE_INSPECTOR_FILE": str(p), "LEDGER_FAKE_PROMPT_OUT": str(Path(self.r.tmp.name) / "prompt.txt")}

    def test_findings_recorded_and_decided(self):
        self.open_contract()
        self.r.ledger("decision", "add", "--what", "x 를 2 로", "--why", "요구")
        self.r.commit()
        self.r.ledger("run-test", "--", "true")
        env = self.fake([{"severity": "high", "location": "src/a.py:1", "issue": "음수 처리 없음", "suggestion": "검사 추가"},
                         {"severity": "low", "location": "src/a.py:1", "issue": "이름", "suggestion": "바꾸기"}])
        out = self.r.ledger("inspect", "--adapter", "fake", env=env).stdout
        self.assertIn("지적 2건", out)
        prompt = (Path(self.r.tmp.name) / "prompt.txt").read_text()
        self.assertIn("C-01@v1", prompt)
        self.assertIn("x = 2", prompt)          # diff 가 들어감
        self.assertIn("E-01 PASS", prompt)      # evidence 가 들어감
        self.assertNotEqual(self.r.ledger("gate", check=False).returncode, 0)   # G3: 결정 대기
        self.r.ledger("finding", "decide", "F-01", "accept", "--why", "맞는 지적")
        self.r.ledger("finding", "decide", "F-02", "reject", "--why", "취향 문제")
        ds = [x for x in self.r.records() if x["type"] == "D" and x.get("finding")]
        self.assertEqual([d["decided_by"] for d in ds], ["human", "human"])
        self.assertNotIn("✗ G3", self.r.ledger("gate", check=False).stdout)
        # 결정 D 는 다음 커밋에 trailer 로 붙는다
        self.r.commit(text="x = 3\n", msg="fix")
        trailers = self.r.git("log", "-1", "--format=%(trailers:key=Ledger-Decision,valueonly)").stdout
        self.assertIn(ds[0]["id"], trailers)

    def test_round_limit(self):
        self.open_contract()
        self.r.commit()
        env = self.fake([])
        for _ in range(2):
            self.r.ledger("inspect", "--adapter", "fake", env=env)
        r = self.r.ledger("inspect", "--adapter", "fake", env=env, check=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("라운드 상한", r.stderr)

    def test_inspector_runs_in_separate_worktree(self):
        self.open_contract()
        self.r.commit()
        self.r.ledger("inspect", "--adapter", "fake", env=self.fake([]))
        self.assertEqual(self.r.git("worktree", "list").stdout.count("\n"), 1)
        ins = [x for x in self.r.records() if x.get("kind") == "inspect"][0]
        self.assertFalse(ins["worktree_changed"])

    def test_parse_tolerates_code_fence(self):
        import sys
        sys.path.insert(0, str(ROOT))
        from ledger.inspector import parse_findings
        obj = parse_findings('설명\n```json\n{"verdict":"PASS","findings":[]}\n```\n끝')
        self.assertEqual(obj["verdict"], "PASS")


class GateTest(Base):
    def test_g1_blocks_no_verify_commit_in_ci(self):
        self.open_contract()
        self.r.commit()
        self.assertEqual(self.r.ledger("gate", "--ci", check=False).returncode, 0)
        self.r.commit(text="x = 9\n", msg="우회", extra=("--no-verify",))
        r = self.r.ledger("gate", "--ci", check=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("✗ G1", r.stdout)

    def test_g2_close_requires_pass_evidence(self):
        self.open_contract()
        self.r.commit()
        self.r.ledger("run-test", "--", "false", check=False)
        r = self.r.ledger("contract", "close", "C-01", check=False)
        self.assertEqual(r.returncode, 1)
        self.r.ledger("run-test", "--", "true")
        self.r.ledger("contract", "close", "C-01")

    def test_g4_scope(self):
        self.open_contract(scope="src/")
        self.r.ledger("decision", "add", "--what", "a 수정", "--why", "요구")
        self.r.commit(path="docs/x.md", text="hi\n", msg="scope 밖")
        r = self.r.ledger("gate", check=False)
        self.assertIn("✗ G4", r.stdout)
        head = self.r.git("rev-parse", "HEAD").stdout.strip()
        self.r.ledger("decision", "add", "--what", "문서 추가", "--why", "사용법 설명", "--file", "docs/x.md", "--commit", head)
        self.assertNotIn("✗ G4", self.r.ledger("gate", check=False).stdout)

    def test_pre_push_blocks(self):
        self.open_contract()
        self.r.commit()
        self.r.commit(text="x = 5\n", msg="우회", extra=("--no-verify",))
        head = self.r.git("rev-parse", "HEAD").stdout.strip()
        r = self.r.ledger("hook", "pre-push", stdin=f"refs/heads/main {head} refs/heads/main {'0' * 40}\n", check=False)
        self.assertEqual(r.returncode, 1)


class ReportTest(Base):
    def test_report_and_stats(self):
        self.open_contract()
        self.r.ledger("decision", "add", "--what", "w", "--why", "y")
        self.r.commit()
        self.r.ledger("run-test", "--", "true")
        self.r.ledger("report", "-o", "r.html")
        html = (self.r.dir / "r.html").read_text()
        self.assertIn("추적 매트릭스", html)
        self.assertIn("C-01@v1", html)
        st = json.loads(self.r.ledger("stats", "--json").stdout)
        self.assertIn("inspect_cost_usd", st)
        cov = json.loads(self.r.ledger("coverage", "--json").stdout)
        self.assertEqual((cov["commits"], cov["fully_linked"]), (1, 1))


if __name__ == "__main__":
    unittest.main()
