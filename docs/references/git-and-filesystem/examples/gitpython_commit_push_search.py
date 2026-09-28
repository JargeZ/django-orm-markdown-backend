# /// script
# requires-python = ">=3.12"
# dependencies = ["GitPython==3.1.62"]
# ///
"""Commit + push, and search demo for GitPython.

1. Commit and push: create a bare "remote" repo, clone it, commit a file
   through ``repo.index``, push through ``repo.remote().push()``, verify the
   bare remote actually received the commit.
2. Search: GitPython does not wrap ``git log --grep``/``git log -S``/
   ``git grep`` in dedicated Python methods -- instead, ``Repo.git`` is a
   dynamic proxy (``git/cmd.py``: ``Git.__getattr__``) that turns any
   attribute access into a subprocess call to the matching git subcommand.
   So "search" is just calling the real git subcommand through that proxy,
   with its real semantics -- including the gotcha that ``git grep``/``git
   log --grep`` exit with status 1 (not 0) when there is no match, which
   GitPython turns into a raised ``GitCommandError`` unless you pass
   ``with_exceptions=False``.

Run with ``uv run gitpython_commit_push_search.py``.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from git import Repo
from git.exc import GitCommandError


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="gitpython-commit-push-") as tmp:
        base = Path(tmp)
        remote_path = base / "remote.git"
        subprocess.run(["git", "init", "--bare", str(remote_path)], check=True, capture_output=True)

        wc_path = base / "wc"
        repo = Repo.clone_from(f"file://{remote_path}", wc_path)

        # --- commit + push ---
        readme = wc_path / "README.md"
        readme.write_text("# hello\n")
        repo.index.add(["README.md"])
        commit = repo.index.commit("Initial commit via GitPython")
        print("committed:", commit.hexsha[:10], commit.message.strip())

        push_infos = repo.remote(name="origin").push()
        for info in push_infos:
            print("push summary:", info.summary.strip())

        bare_log = subprocess.run(
            ["git", "--git-dir", str(remote_path), "log", "--oneline"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        print("bare remote log (proves the push landed):", bare_log)

        # --- more commits for the search demo ---
        config_path = wc_path / "config.yaml"
        for msg, content in [
            ("Add config section", "database:\n  engine: markdown\n"),
            ("Fix typo in config", "database:\n  engine: markdown-fixed\n"),
            ("Unrelated commit", "unrelated change\n"),
        ]:
            config_path.write_text(content)
            repo.index.add(["config.yaml"])
            repo.index.commit(msg)

        print("\n=== search: commit message (`git log --grep`) ===")
        print(repo.git.log("--oneline", "--grep=config"))

        print("\n=== search: content history / pickaxe (`git log -p -S`) ===")
        pickaxe = repo.git.log("--oneline", "-S", "markdown-fixed")
        print(pickaxe)

        print("\n=== search: working tree content (`git grep`) ===")
        print(repo.git.grep("unrelated"))

        print("\n=== gotcha: `git grep` with no match raises GitCommandError (exit 1) ===")
        try:
            repo.git.grep("engine")  # not present in the *current* working tree
        except GitCommandError as exc:
            print(f"raised GitCommandError, status={exc.status}")
        status, out, _err = repo.git.grep(
            "engine", with_exceptions=False, with_extended_output=True
        )
        print("with with_exceptions=False instead: status =", status, "stdout =", repr(out))

        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
