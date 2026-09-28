# /// script
# requires-python = ">=3.12"
# dependencies = ["dulwich==1.2.15"]
# ///
"""Commit a change and push it to a remote with dulwich.porcelain.

Sets up a local bare repo as a stand-in "remote", clones it non-bare,
writes/modifies a file, commits via porcelain.commit(), pushes via
porcelain.push(), then verifies -- with plain `git log` run against the bare
repo, not dulwich itself -- that the remote genuinely received the commit.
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


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="dulwich-push-"))
    try:
        bare_remote = tmp / "remote.git"
        run_git("init", "--quiet", "--bare", "--initial-branch=master", str(bare_remote), cwd=tmp)

        work = tmp / "work"
        porcelain.clone(str(bare_remote), str(work))

        (work / "note.md").write_text("---\ntitle: probe\n---\n\nHello from dulwich.\n")
        porcelain.add(str(work), paths=["note.md"])
        commit_sha = porcelain.commit(
            str(work),
            message=b"Add note.md via dulwich porcelain",
            author=b"Test Author <test@example.com>",
            committer=b"Test Author <test@example.com>",
        )
        print(f"local commit sha: {commit_sha.decode()}")

        porcelain.push(str(work), "origin", "master")

        remote_log = run_git("log", "--oneline", "-1", cwd=bare_remote)
        remote_show = run_git("show", "--stat", "HEAD", cwd=bare_remote)
        print(f"\n`git log` on the bare remote after push:\n{remote_log}")
        print(f"\n`git show --stat HEAD` on the bare remote:\n{remote_show}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
