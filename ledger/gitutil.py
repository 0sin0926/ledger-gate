"""git 호출을 한곳에 모은다."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def git(*args: str, check: bool = True, env: dict | None = None) -> str:
    r = subprocess.run(["git", *args], capture_output=True, text=True,
                       env={**os.environ, **env} if env else None)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} 실패: {r.stderr.strip()}")
    return r.stdout.strip()


def toplevel() -> Path:
    return Path(git("rev-parse", "--show-toplevel"))


def head() -> str | None:
    out = git("rev-parse", "--verify", "-q", "HEAD", check=False)
    return out or None


def resolve(commit: str) -> str:
    return git("rev-parse", "--verify", f"{commit}^{{commit}}")


def trailer_values(commit: str, key: str) -> list[str]:
    out = git("log", "-1", f"--format=%(trailers:key={key},valueonly)", commit)
    vals = []
    for line in out.splitlines():
        vals += [v.strip() for v in line.split(",") if v.strip()]
    return vals


def all_trailer_values(key: str) -> list[str]:
    if head() is None:
        return []
    out = git("log", f"--format=%(trailers:key={key},valueonly)")
    vals = []
    for line in out.splitlines():
        vals += [v.strip() for v in line.split(",") if v.strip()]
    return vals


def changed_files(commit: str) -> list[str]:
    out = git("show", "--name-only", "--format=", commit)
    return [l for l in out.splitlines() if l.strip()]


def is_dirty() -> bool:
    """추적 중인 파일에 커밋되지 않은 변경이 있는가 (untracked 는 보지 않음)."""
    out = git("status", "--porcelain", "--untracked-files=no", check=False)
    return bool(out.strip())


def git_path(name: str) -> Path:
    return Path(git("rev-parse", "--path-format=absolute", "--git-path", name))


def tree_of(commit: str) -> str:
    return git("rev-parse", f"{commit}^{{tree}}")


def worktree_tree() -> str:
    """지금 작업 트리(인덱스 + 추적 파일의 수정분)를 커밋한다면 생길 tree 해시.

    실제 인덱스는 건드리지 않도록 임시 인덱스에서 계산한다.
    테스트를 커밋 전에 돌려도, 그 내용 그대로 커밋되면 tree 가 같아서 E 를 그 커밋에 연결할 수 있다.
    """
    real = git_path("index")
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d) / "index"
        env = {"GIT_INDEX_FILE": str(tmp)}
        if real.exists():
            shutil.copy(real, tmp)
        elif head():
            git("read-tree", "HEAD", env=env)
        git("add", "-u", env=env)
        return git("write-tree", env=env)


def commits_between(base: str | None, tip: str | None) -> list[str]:
    """base(제외)..tip(포함), 오래된 순."""
    if not tip:
        return []
    rng = f"{base}..{tip}" if base else tip
    out = git("rev-list", "--reverse", rng)   # 실패하면 예외 — 빈 범위로 넘기지 않는다
    return out.split()
