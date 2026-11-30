"""git 호출을 한곳에 모은다."""
from __future__ import annotations

import subprocess
from pathlib import Path


def git(*args: str, check: bool = True) -> str:
    r = subprocess.run(["git", *args], capture_output=True, text=True)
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


def is_dirty(exclude: str = ".ledger") -> bool:
    out = git("status", "--porcelain", check=False)
    return any(l for l in out.splitlines() if exclude not in l)
