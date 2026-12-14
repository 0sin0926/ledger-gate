"""Ledger Gate 기능 테스트 (W3~W6). 임시 git 저장소에서 `bin/ledger` 를 실제로 실행한다.

    python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = str(ROOT / "bin" / "ledger")
AGENT_ENV = ("CLAUDECODE", "AI_AGENT", "CODEX_SANDBOX", "GEMINI_CLI")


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

    def run(self, *args, stdin=None, env=None, check=True, agent=False):
        # 기본은 사람이 터미널에서 실행한 것으로 본다. agent=True 면 에이전트 도구 실행 환경을 흉내낸다.
        base = {k: v for k, v in os.environ.items() if k not in AGENT_ENV}
        if agent:
            base["CLAUDECODE"] = "1"
        r = subprocess.run(list(args), cwd=self.dir, input=stdin, capture_output=True, text=True,
                           env={**base, **(env or {})})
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
    maxDiff = None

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

    def test_finding_decision_attaches_to_fix_under_new_contract(self):
        self.open_contract()
        self.r.commit()
        self.r.ledger("inspect", "--adapter", "fake", env=self.fake([{"severity": "low", "location": "src/a.py:1",
                                                                       "issue": "i", "suggestion": "s"}]))
        self.r.ledger("finding", "decide", "F-01", "accept", "--why", "w")
        self.r.ledger("contract", "open", "--goal", "지적 반영", "--scope", "src/")
        self.r.commit(text="x = 4\n", msg="fix")
        trailers = self.r.git("log", "-1", "--format=%(trailers:key=Ledger-Decision,valueonly)").stdout
        self.assertIn("D-01", trailers)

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

    def test_inspector_subprocess_turns_off_ledger_hooks(self):
        import sys
        sys.path.insert(0, str(ROOT))
        from ledger.inspector import _run
        out = _run(["sh", "-c", "echo $LEDGER_HOOKS_OFF"], self.r.dir, 10).stdout.strip()
        self.assertEqual(out, "1")
        self.open_contract()
        r = self.r.ledger("hook", "stop", stdin=json.dumps({"session_id": "x", "last_assistant_message": "블록 없음"}),
                          env={"LEDGER_HOOKS_OFF": "1"})
        self.assertEqual(r.stdout, "")                      # 반송하지 않음
        self.assertFalse(any(x.get("kind") == "round" for x in self.r.records()))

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


class RoundTwoFixesTest(Base):
    def test_ci_base_is_pinned_to_first_config(self):
        self.open_contract()
        self.r.git("add", "-f", ".ledger-gate.json")
        self.r.git("commit", "-q", "-m", "ci 설정")
        self.r.commit(text="x = 7\n", msg="우회", extra=("--no-verify",))
        head = self.r.git("rev-parse", "HEAD").stdout.strip()
        (self.r.dir / ".ledger-gate.json").write_text(json.dumps({"base_commit": head}))   # 범위를 0개로 만들려는 시도
        self.r.git("add", "-f", ".ledger-gate.json")
        self.r.git("commit", "-q", "-m", "기준 옮김")
        out = self.r.ledger("gate", "--ci", check=False)
        self.assertEqual(out.returncode, 1)
        self.assertIn("base_commit 을 바꿈", out.stdout)
        self.assertIn("trailer 없음", out.stdout)              # 우회 커밋도 여전히 검사된다

    def test_missing_cli_is_recorded(self):
        import shutil
        if shutil.which("codex"):
            self.skipTest("codex 가 설치돼 있음")
        self.open_contract()
        self.r.commit()
        r = self.r.ledger("inspect", "--adapter", "codex", check=False)
        self.assertEqual(r.returncode, 1)
        f = [x for x in self.r.records() if x.get("kind") == "inspect_failed"][-1]
        self.assertIn("CLI 를 찾을 수 없음", f["error"])

    def test_hooks_off_only_silences_claude_hooks(self):
        self.open_contract()
        env = {"LEDGER_HOOKS_OFF": "1"}
        for which, payload in (("session-start", {"session_id": "s"}), ("prompt", {"session_id": "s"}),
                               ("stop", {"session_id": "s", "last_assistant_message": "블록 없음"})):
            r = self.r.ledger("hook", which, stdin=json.dumps(payload), env=env)
            self.assertEqual(r.stdout, "", which)
        self.assertFalse([x for x in self.r.records() if x["type"] == "R" and x.get("kind") != "install"])
        # git 의 commit-msg 는 LEDGER_HOOKS_OFF 여도 그대로 동작한다 (금지 조건)
        r = subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "e"], cwd=self.r.dir, capture_output=True,
                           text=True, env={**{k: v for k, v in os.environ.items() if k not in AGENT_ENV}, **env})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Ledger-Contract: C-01@v1", self.r.git("log", "-1", "--format=%(trailers)").stdout)

    def test_gate_g2_checks_test_command_of_evidence(self):
        self.r.ledger("contract", "open", "--goal", "g", "--test", "true")
        self.r.commit()
        self.r.ledger("run-test", "--", "true")
        self.r.ledger("contract", "close", "C-01")
        self.assertNotIn("✗ G2", self.r.ledger("gate", check=False).stdout)


class SelfInstallTest(unittest.TestCase):
    """도구 저장소 자신에 설치(dogfooding)할 때는 개인 경로 없이 상대 명령을 쓴다."""

    def test_relative_commands_and_prepush_chain(self):
        import shutil
        with tempfile.TemporaryDirectory() as t:
            repo = Path(t) / "lg"
            shutil.copytree(ROOT / "ledger", repo / "ledger", ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copytree(ROOT / "bin", repo / "bin")
            env = {k: v for k, v in os.environ.items() if k not in AGENT_ENV}
            run = lambda *a, **kw: subprocess.run(a, cwd=repo, capture_output=True, text=True, env=env, **kw)
            run("git", "init", "-q", "-b", "main")
            run("git", "config", "user.email", "t@example.invalid")
            run("git", "config", "user.name", "t")
            run("git", "add", ".")
            run("git", "commit", "-q", "-m", "init")
            seen = Path(t) / "seen.txt"
            hook = repo / ".git" / "hooks" / "pre-push"
            hook.write_text(f"#!/bin/sh\ncat > '{seen}'\n")
            hook.chmod(0o755)
            self.assertEqual(run("bin/ledger", "install-hooks").returncode, 0)
            settings = (repo / ".claude" / "settings.json").read_text()
            self.assertIn("$CLAUDE_PROJECT_DIR", settings)
            self.assertNotIn(str(Path.home()), settings)
            self.assertNotIn(str(Path.home()), hook.read_text())
            head = run("git", "rev-parse", "HEAD").stdout.strip()
            line = f"refs/heads/main {head} refs/heads/main {head}\n"
            r = run(str(hook), input=line)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(seen.read_text(), line)          # 기존 hook 도 같은 stdin 을 받았다


class ReinstallTest(Base):
    def test_old_ledger_hooks_are_not_chained(self):
        hooks = Path(self.r.git("rev-parse", "--path-format=absolute", "--git-path", "hooks").stdout.strip())
        legacy = "#!/bin/sh\n# ledger-gate commit-msg\nexit 0\n"
        (hooks / "commit-msg").write_text(legacy)                 # 예전 표식의 자기 hook
        (hooks / "pre-push.ledger-backup").write_text(legacy)     # 예전 재설치가 남긴 자기 백업
        self.r.ledger("install-hooks")
        self.assertFalse((hooks / "commit-msg.ledger-backup").exists())
        self.assertFalse((hooks / "pre-push.ledger-backup").exists())
        self.assertNotIn("ledger-backup", (hooks / "pre-push").read_text())


class AttributionTest(Base):
    def test_agent_decisions_are_marked(self):
        self.open_contract()
        self.r.ledger("decision", "add", "--what", "a", "--why", "b", agent=True)
        self.r.ledger("decision", "add", "--what", "c", "--why", "d")
        ds = [x for x in self.r.records() if x["type"] == "D"]
        self.assertEqual([d["decided_by"] for d in ds], ["agent", "human"])

    def test_agent_cannot_decide_findings_without_delegation(self):
        self.open_contract()
        self.r.commit()
        p = Path(self.r.tmp.name) / "f.json"
        p.write_text(json.dumps({"verdict": "FAIL", "findings": [{"severity": "low", "location": "src/a.py:1",
                                                                  "issue": "i", "suggestion": "s"}]}))
        self.r.ledger("inspect", "--adapter", "fake", env={"LEDGER_FAKE_INSPECTOR_FILE": str(p)})
        r = self.r.ledger("finding", "decide", "F-01", "accept", "--why", "w", agent=True, check=False)
        self.assertEqual(r.returncode, 1)
        self.r.ledger("finding", "decide", "F-01", "accept", "--why", "w", "--delegated", "사람이 맡김", agent=True)
        d = [x for x in self.r.records() if x["type"] == "D"][-1]
        self.assertEqual((d["decided_by"], d["delegated"]), ("agent", "사람이 맡김"))

    def test_attribution_fix_is_appended_not_rewritten(self):
        self.open_contract()
        self.r.ledger("decision", "add", "--what", "a", "--why", "b")
        r = self.r.ledger("decision", "attribute", "D-01", "--by", "human", agent=True, check=False)
        self.assertEqual(r.returncode, 1)                     # 에이전트는 human 으로 올릴 수 없다
        self.r.ledger("decision", "attribute", "D-01", "--by", "agent", "--note", "n")
        raw = [x for x in self.r.records() if x["type"] == "D"][0]
        self.assertEqual(raw["decided_by"], "human")          # 원래 줄은 그대로
        self.r.commit()
        t = json.loads(self.r.ledger("trace", "HEAD", "--json").stdout)
        d = t["decisions"][0]
        self.assertEqual((d["decided_by"], d["decided_by_recorded"]), ("agent", "human"))


class RoundOneFixesTest(Base):
    def fake_env(self, text):
        p = Path(self.r.tmp.name) / "fake.txt"
        p.write_text(text)
        return {"LEDGER_FAKE_INSPECTOR_FILE": str(p), "LEDGER_FAKE_PROMPT_OUT": str(Path(self.r.tmp.name) / "prompt.txt")}

    def test_adapter_and_parse_failures_are_recorded(self):
        self.open_contract()
        self.r.commit()
        env = self.fake_env("{}")
        r = self.r.ledger("inspect", "--adapter", "fake", env={**env, "LEDGER_FAKE_INSPECTOR_ERROR": "OAuth 만료"}, check=False)
        self.assertEqual(r.returncode, 1)
        r = self.r.ledger("inspect", "--adapter", "fake", env=self.fake_env("인증 실패"), check=False)
        self.assertEqual(r.returncode, 1)
        fails = [x for x in self.r.records() if x.get("kind") == "inspect_failed"]
        self.assertEqual([f["stage"] for f in fails], ["adapter", "parse"])
        self.assertIn("OAuth 만료", fails[0]["error"])
        self.assertEqual(fails[1]["raw"], "인증 실패")
        self.assertEqual(self.r.git("worktree", "list").stdout.count("\n"), 1)   # 실패해도 사본은 지운다
        # 실패는 라운드로 세지 않는다
        self.r.ledger("inspect", "--adapter", "fake", env=self.fake_env('{"verdict":"PASS","findings":[]}'))
        self.assertEqual([x["round"] for x in self.r.records() if x.get("kind") == "inspect"], [1])

    def test_prompt_has_not_allowed_and_scope(self):
        self.r.ledger("contract", "open", "--goal", "g", "--done-when", "d", "--not-allowed", "비밀번호를 로그에 남김",
                      "--scope", "src/")
        self.r.commit()
        env = self.fake_env('{"verdict":"PASS","findings":[]}')
        self.r.ledger("inspect", "--adapter", "fake", env=env)
        prompt = Path(env["LEDGER_FAKE_PROMPT_OUT"]).read_text()
        self.assertIn("금지 조건: 비밀번호를 로그에 남김", prompt)
        self.assertIn("scope): src/", prompt)

    def test_close_needs_contract_test_on_committed_code(self):
        self.r.ledger("contract", "open", "--goal", "g", "--done-when", "d", "--test", "true")
        self.r.commit()
        self.r.ledger("run-test", "--", "echo", "ok")          # 다른 명령의 PASS
        self.assertEqual(self.r.ledger("contract", "close", "C-01", check=False).returncode, 1)
        self.r.ledger("run-test", "--", "true")
        self.r.commit(text="x = 3\n", msg="그 뒤 코드 변경")    # E 이후 코드가 바뀜
        self.assertEqual(self.r.ledger("contract", "close", "C-01", check=False).returncode, 1)
        self.r.ledger("run-test", "--", "true")
        self.r.ledger("contract", "close", "C-01")
        self.assertNotIn("✗ G2", self.r.ledger("gate", check=False).stdout)

    def test_gate_fails_closed_on_bad_range(self):
        r = self.r.ledger("gate", "deadbeef..HEAD", check=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("G0", r.stdout)

    def test_ci_skips_merge_commits(self):
        self.open_contract()
        self.r.git("checkout", "-q", "-b", "feature")
        self.r.commit()
        self.r.git("checkout", "-q", "main")
        self.r.commit(path="src/b.py", text="y = 1\n", msg="main 쪽")
        self.r.git("-c", "core.hooksPath=/dev/null", "merge", "-q", "--no-ff", "-m", "Merge branch feature", "feature")
        r = self.r.ledger("gate", "--ci", check=False)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_unknown_contract_trailer_not_counted(self):
        self.open_contract()
        self.r.ledger("decision", "add", "--what", "w", "--why", "y")
        self.r.commit(msg="위조\n\nLedger-Contract: C-99@v1", extra=("--no-verify",))
        self.r.ledger("run-test", "--", "true")
        t = json.loads(self.r.ledger("trace", "HEAD", "--json").stdout)
        self.assertTrue(any("ledger 에 없는" in w for w in t["warnings"]))
        cov = json.loads(self.r.ledger("coverage", "--json").stdout)
        self.assertEqual((cov["with_C"], cov["fully_linked"]), (0, 0))


class VersionTest(unittest.TestCase):
    def test_version_flag_prints_package_version_matching_pyproject(self):
        r = subprocess.run([LEDGER, "--version"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        version = re.search(r'^version = "([^"]+)"', pyproject, re.M).group(1)
        self.assertEqual(r.stdout.strip(), f"ledger-gate {version}")


if __name__ == "__main__":
    unittest.main()
