# django-orm-markdown-backend

A Django ORM database backend that stores data as Markdown files in a Git-tracked repository.

It is not meant to be your primary database. Use it alongside one to keep configuration and
text content (descriptions, notes, prompts) as plain Markdown files. Both humans (e.g. in
Obsidian) and agents can read and edit these files directly, and Django still sees them as
ordinary models.

## Status

Early design stage. Specifications live in [`docs/`](docs/) and are written in Russian.

## Design goals

- **Git is the source of truth.** Every record is a Markdown file that you can diff, review
  and edit by hand.
- **Read-mostly.** Reads are served from model-level and in-memory caches. Heavy write loads
  are not supported.
- **Performance matters, but it is not the main goal.** Caching comes before any other
  optimization.

## Development

Requires Python 3.12+, [uv](https://docs.astral.sh/uv/) and [Task](https://taskfile.dev/).

```sh
uv sync
task check   # lint, types, lock check, tests
```

## Documentation

- [`docs/references/`](docs/references/_index.md): research on existing projects and dependencies
- [`docs/spec/`](docs/spec/_index.md): library specification (requirements, interfaces, behavior)
- [`docs/tests/`](docs/tests/_index.md): test scenarios, written before implementation
