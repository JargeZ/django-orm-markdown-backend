# /// script
# requires-python = ">=3.12"
# dependencies = ["GitPython==3.1.62"]
# ///
"""Shallow-clone demo for GitPython, plus the local-path shallow-clone gotcha.

Demonstrates two things end to end, against a throwaway bare repo created in
a tmp directory:

1. ``Repo.clone_from(url, path, depth=1)`` really does produce a shallow
   clone (a ``.git/shallow`` file, one commit in ``git log``) -- but *only*
   if the URL is a real transport URL. Plain ``git`` silently ignores
   ``--depth`` for a bare filesystem path and falls back to its fast
   hardlink-based local-clone optimization instead (this is a ``git``
   behavior, not a GitPython bug -- see the printed warning). Passing a
   ``file://`` URL (or ``ssh://``/``https://``) forces the real transport and
   makes ``--depth`` take effect.
2. The same shallow clone works against a real public HTTPS repository.

Run with ``uv run gitpython_shallow_clone.py``. Creates everything under a
tmp directory and cleans up after itself.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from git import Repo


def build_origin_with_history(base: Path) -> Path:
    origin_path = base / "origin"
    origin = Repo.init(origin_path)
    file_path = origin_path / "file.txt"
    for i in range(5):
        file_path.write_text(f"line {i}\n" * (i + 1))
        origin.index.add(["file.txt"])
        origin.index.commit(f"commit {i}")
    return origin_path


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="gitpython-shallow-") as tmp:
        base = Path(tmp)
        origin_path = build_origin_with_history(base)
        origin = Repo(origin_path)
        print("origin history length:", len(list(origin.iter_commits())))

        # --- gotcha: --depth is ignored for a plain local filesystem path ---
        naive_path = base / "naive_local_clone"
        Repo.clone_from(str(origin_path), naive_path, depth=1)
        naive = Repo(naive_path)
        print(
            "clone_from(plain/local/path, depth=1) -> commit count:",
            len(list(naive.iter_commits())),
            "(git silently ignores --depth for local paths; use file:// to force real transport)",
        )

        # --- real shallow clone via file:// URL ---
        shallow_path = base / "shallow_via_file_url"
        shallow = Repo.clone_from(f"file://{origin_path}", shallow_path, depth=1)
        print(
            "clone_from(file://..., depth=1) -> commit count:",
            len(list(shallow.iter_commits())),
        )
        shallow_marker = shallow_path / ".git" / "shallow"
        print(".git/shallow exists:", shallow_marker.exists())
        if shallow_marker.exists():
            print(".git/shallow content:", shallow_marker.read_text().strip())
        rev_list_count = subprocess.run(
            ["git", "-C", str(shallow_path), "rev-list", "--count", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        print("plain `git rev-list --count HEAD` confirms:", rev_list_count)

        # --- real shallow clone over HTTPS against a small public repo ---
        https_path = base / "https_shallow"
        https_repo = Repo.clone_from(
            "https://github.com/octocat/Hello-World.git", https_path, depth=1
        )
        print(
            "HTTPS shallow clone -> commit count:",
            len(list(https_repo.iter_commits())),
            "shallow marker present:",
            (https_path / ".git" / "shallow").exists(),
        )

        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
