# AGENTS.md

## Project

A Django ORM database backend that stores data as Markdown files in a Git repository. It is a
**secondary** backend for configuration and text content. It gives agents and humans (Obsidian
and similar tools) a native file-based interface, while Django sees ordinary models.

Constraints to keep in mind for every design decision:

- Git-tracked Markdown files are the source of truth.
- The workload is **read-mostly**. Write-heavy workloads are not supported.
- Performance comes from model-level and in-memory caches. Do not optimize prematurely.

## Workflow: docs first

Work moves in this order: **references → spec → tests → code**.

1. `docs/references/`: research on prior art and dependencies, with short principles, doc
   excerpts and links to source code.
2. `docs/spec/`: requirements, desired interfaces and behavior. Each spec item has a code and
   cross-references. Read `docs/spec/_index.md` for the coding scheme.
3. `docs/tests/`: Gherkin-style test scenarios written **before** you implement them. Each
   scenario links to the spec codes it covers.
4. Code and tests implement the scenarios.

When you change behavior, update the matching spec and test docs in the same change.

Write all files under `docs/` **in Russian**. Write code, comments, commit messages and the
root-level README/AGENTS files in English.

## Commands

- `uv sync` installs dependencies.
- `task check` runs the local gate: ruff format and fix, mypy, `uv lock --check`, pytest.
- `task test -- -k <expr>` runs a subset of the tests. The gate starts the test git host
  (`task git-server:up`, Docker); `task test:matrix` runs pytest on every Python × Django.
- `task hooks:install` installs the commit hooks (secret scanners, ruff, Conventional
  Commits); TruffleHog must be on `PATH`.

Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/)
(`feat:`, `fix:`, `docs:`, `test:`, ...); the `commit-msg` hook checks them. Write example
credentials as `https://<user>:<password>@<host>/...`, never as real-looking values.
