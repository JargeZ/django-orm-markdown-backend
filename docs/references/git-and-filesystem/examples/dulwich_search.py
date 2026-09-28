# /// script
# requires-python = ">=3.12"
# dependencies = ["dulwich==1.2.15"]
# ///
"""Search in a git repository with dulwich: what's native API vs hand-rolled.

1. porcelain.grep() -- a real, native API: regex content search over the
   working tree at a given revision (default HEAD). This is the equivalent
   of `git grep`, not history search.
2. porcelain.log(grep=...) -- also native: filters commits by *commit
   message* substring, equivalent to `git log --grep`.
3. Pickaxe (`git log -S<string>`, "which commits added/removed this exact
   string") has NO porcelain equivalent in dulwich 1.2.15 (grep confirms no
   `porcelain.py` function does this) -- it is hand-rolled below by walking
   commits with Repo.get_walker() and diffing each commit against its parent
   with dulwich.diff_tree.tree_changes(), inspecting added/removed blob
   content ourselves.
"""

from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
from pathlib import Path

from dulwich import porcelain
from dulwich.diff_tree import tree_changes
from dulwich.repo import Repo


def run_git(*args: str, cwd: Path) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def build_repo(path: Path) -> None:
    path.mkdir(parents=True)
    run_git("init", "--quiet", cwd=path)
    run_git("config", "user.email", "test@example.com", cwd=path)
    run_git("config", "user.name", "Test", cwd=path)

    (path / "borscht.md").write_text("---\ntitle: Борщ\n---\n\n## Ингредиенты\n\nсвёкла, капуста\n")
    run_git("add", "borscht.md", cwd=path)
    run_git("commit", "--quiet", "-m", "Add borscht recipe", cwd=path)

    (path / "soup.md").write_text("---\ntitle: Soup\n---\n\nplaceholder\n")
    run_git("add", "soup.md", cwd=path)
    run_git("commit", "--quiet", "-m", "Add empty soup stub", cwd=path)

    (path / "soup.md").write_text("---\ntitle: Soup\n---\n\n## Ингредиенты\n\nсвёкла, картофель\n")
    run_git("add", "soup.md", cwd=path)
    run_git("commit", "--quiet", "-m", "Fill in soup ingredients (свёкла)", cwd=path)


def native_content_grep(repo_path: Path) -> None:
    print("=== 1. porcelain.grep() -- native content search at HEAD ===")

    # A flat Cyrillic literal works fine.
    out = io.StringIO()
    porcelain.grep(str(repo_path), "свёкла", outstream=out, line_number=True)
    print("literal 'свёкла':")
    print(out.getvalue())

    # A character class over Cyrillic letters (a very ordinary regex,
    # "е or ё") silently finds nothing. porcelain.grep compiles the pattern
    # with `re.compile(pattern.encode("utf-8"), flags)` -- a *bytes* regex.
    # "е"/"ё" are each 2 UTF-8 bytes, so `[её]` as bytes is a character
    # class over 4 individual bytes, not "either 2-byte character" -- it
    # can never match a real UTF-8-encoded е or ё. This is a genuine,
    # reproducible gotcha for any non-ASCII (e.g. Russian) content, not a
    # hypothetical: see dulwich.md for the exact confirming permalink.
    out_broken = io.StringIO()
    porcelain.grep(str(repo_path), "св[её]кла", outstream=out_broken, line_number=True)
    print(f"character class 'св[её]кла' (broken on Cyrillic): {out_broken.getvalue()!r}")


def native_message_grep(repo_path: Path) -> None:
    print("=== 2. porcelain.log(grep=...) -- native commit-message search ===")
    out = io.StringIO()
    porcelain.log(str(repo_path), grep="свёкла", outstream=out, oneline=True)
    print(out.getvalue())


def handrolled_pickaxe(repo_path: Path, needle: bytes) -> None:
    print(f"=== 3. hand-rolled pickaxe -- commits whose diff introduces {needle!r} ===")
    with Repo(str(repo_path)) as r:
        matches = []
        for entry in r.get_walker():
            commit = entry.commit
            parent_tree = None
            if commit.parents:
                parent_commit = r[commit.parents[0]]
                parent_tree = parent_commit.tree
            changes = tree_changes(r.object_store, parent_tree, commit.tree)
            for change in changes:
                new_sha = change.new.sha if change.new else None
                if new_sha is None:
                    continue
                blob = r.object_store[new_sha]
                if needle in blob.data:
                    old_sha = change.old.sha if change.old else None
                    old_had_it = bool(
                        old_sha and needle in r.object_store[old_sha].data
                    )
                    if not old_had_it:
                        matches.append(commit)
                        break
        for commit in matches:
            print(f"{commit.id.decode()[:10]}  {commit.message.decode().splitlines()[0]}")


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="dulwich-search-"))
    try:
        repo_path = tmp / "repo"
        build_repo(repo_path)

        native_content_grep(repo_path)
        native_message_grep(repo_path)
        handrolled_pickaxe(repo_path, "картофель".encode())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
