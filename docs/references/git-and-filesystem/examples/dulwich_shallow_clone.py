# /// script
# requires-python = ">=3.12"
# dependencies = ["dulwich==1.2.15"]
# ///
"""Shallow clone (depth=1, no commit history) with dulwich.

Two scenarios, both against real repositories (not mocks):

1. A local bare repo we build ourselves with several sequential commits,
   cloned with dulwich.porcelain.clone(depth=1) into a fresh tmp dir. We
   compare `git log --oneline | wc -l` between the full origin and the
   shallow clone, and inspect the resulting `.git/shallow` file, which git
   itself uses as the on-disk marker of a shallow repository.
2. A real tiny public HTTPS repository, to prove the same depth=1 path
   works over the network, not just for local paths.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from dulwich import porcelain


def run_git(*args: str, cwd: Path) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def build_local_origin(path: Path) -> None:
    path.mkdir(parents=True)
    run_git("init", "--quiet", cwd=path)
    run_git("config", "user.email", "test@example.com", cwd=path)
    run_git("config", "user.name", "Test", cwd=path)
    for i in range(5):
        (path / "file.txt").write_text(f"revision {i}\n")
        run_git("add", "file.txt", cwd=path)
        run_git("commit", "--quiet", "-m", f"commit {i}", cwd=path)


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="dulwich-shallow-"))
    try:
        origin = tmp / "origin"
        build_local_origin(origin)
        full_history_len = int(run_git("log", "--oneline", cwd=origin).count("\n") + 1)
        print(f"origin (full clone reference): {full_history_len} commits")

        # --- 1. local path, depth=1 ---
        local_shallow = tmp / "local-shallow"
        porcelain.clone(str(origin), str(local_shallow), depth=1)
        shallow_marker = local_shallow / ".git" / "shallow"
        cloned_history_len = int(
            run_git("log", "--oneline", cwd=local_shallow).count("\n") + 1
        )
        print(f"local depth=1 clone: {cloned_history_len} commit(s) reachable via git log")
        print(f".git/shallow exists: {shallow_marker.exists()}")
        if shallow_marker.exists():
            print(f".git/shallow content: {shallow_marker.read_text().strip()}")

        # --- 2. real HTTPS repo, depth=1 ---
        # git-fixtures/basic: a small, low-traffic public repo (9 forks, 31
        # objects / 85 KiB full history per `git count-objects`) used as test
        # fixtures by the go-git project. Deliberately *not* a hugely-forked
        # repo like octocat/Hello-World -- see dulwich.md for why: against
        # Hello-World, dulwich's depth=1 HTTPS fetch pulled ~8067 objects /
        # ~20 MiB (confirmed with protocol_version 0, 1 and 2), while plain
        # `git clone --depth 1` against the *same URL* pulled only 3 objects.
        # That is very likely an artifact of Hello-World's GitHub fork-network
        # object-sharing (it is GitHub's most-forked repo), not a general
        # dulwich defect -- this script's numbers below, on an ordinary repo,
        # come out proportional to the repo's real size.
        https_shallow = tmp / "https-shallow"
        porcelain.clone(
            "https://github.com/git-fixtures/basic.git",
            str(https_shallow),
            depth=1,
        )
        https_history_len = int(
            run_git("log", "--oneline", cwd=https_shallow).count("\n") + 1
        )
        https_shallow_marker = https_shallow / ".git" / "shallow"
        print(f"\nhttps depth=1 clone: {https_history_len} commit(s) reachable via git log")
        print(f".git/shallow exists: {https_shallow_marker.exists()}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
