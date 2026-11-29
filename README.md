# django-orm-markdown-backend

A Django ORM database backend that stores data as Markdown files in a Git-tracked repository.

It is not meant to be your primary database. Use it alongside one to keep configuration and
text content (descriptions, notes, prompts) as plain Markdown files. Both humans (e.g. in
Obsidian) and agents can read and edit these files directly, and Django still sees them as
ordinary models.

## Status

Working prototype. Supported: Django 5.2 LTS, 6.0 and 6.1 on the Python versions each of them
supports (Python 3.11–3.15). These test gates pass:

- `task test`: ruff, strict mypy and the backend's own pytest suite (CRUD, lookups,
  relations, aggregates, subqueries, transactions, constraints, migrations, git, the iwe
  layer, the demo admin). It includes clone, push, fetch, conflicts and transport errors
  against a real git host over HTTPS, HTTP and SSH, which `compose.yaml` starts in Docker;
- `task test:matrix`: the same pytest suite in every Python × Django environment of
  [`tox.ini`](tox.ini), plus Django's `main` branch as an early warning;
- `task test:django`: Django's own test suite for 80 ORM test apps (about 4,200 tests), run
  against the backend the way django-mongodb-backend does it. `task test:django:matrix`
  runs it for each supported Django version. The tests the backend cannot pass (mostly raw
  SQL, plus tests that inspect generated SQL) are listed with reasons in
  [`django_markdown_backend/django_tests.py`](django_markdown_backend/django_tests.py).

The specification lives in [`docs/spec/`](docs/spec/_index.md), written in Russian.

## How it works

- `NAME` is a local path or URL of a git repository. The backend clones it with
  [dulwich](https://www.dulwich.io/) into a cache directory, commits every write transaction
  and pushes it.
- Files are read and written through the [iwe](https://github.com/iwe-org/iwe) CLI in its
  JSON mode. iwe also validates every write against a schema generated from the model.
- Django queries are evaluated in Python with SQL semantics (three-valued logic, joins,
  grouping, subqueries). Simple conditions are passed to iwe as a filter first.

A row of `blog.Post` is the file `blog_post/1.md`:

````markdown
---
title: Hello, Markdown backend
status: published
published_at: 2026-11-25T10:41:54+00:00
rating: '4.5'
---

# Field author

[[blog_author/1]]

# Field meta

``` json
{
  "reading_minutes": 3
}
```

# Field body

## Why files

Every row of this blog is a Markdown file in a git repository.
````

Scalar columns go to the frontmatter. `TextField`, `MarkdownField`, `JSONField`, `YAMLField`
and `BinaryField` values go to `# Field <name>` sections. A foreign key to a model of the same
database is a wiki link.

## Usage

```python
DATABASES = {
    "default": {...},
    "content": {
        "ENGINE": "django_markdown_backend",
        "NAME": "https://x-access-token:TOKEN@github.com/org/content.git",
        "OPTIONS": {
            "BRANCH": "main",
            "CACHE_DIR": "/var/cache/content",  # default: <tmp>/django-markdown-backend
            "FETCH_INTERVAL": 600,  # reads fetch at most every 10 minutes; writes always fetch
            "AUTHOR": "Site Bot <bot@example.com>",
        },
    },
}
```

Credentials and transport settings are plain git settings:

- HTTPS: a user and password or token in the URL. For a private CA, set `http.sslCAInfo` in the
  git config of the process (`~/.gitconfig`, or the file `GIT_CONFIG_GLOBAL` names);
- SSH: the system `ssh` with `~/.ssh/config`, or the command in `GIT_SSH_COMMAND`.

Route your content apps to the alias with a database router. Then use:

- `django_markdown_backend.fields.MarkdownField` and `YAMLField`;
- `django_markdown_backend.fetch(using="content")` (or `manage.py markdown_fetch`) to fetch
  the remote branch right away;
- `manage.py markdown_validate --database content` to check every document against its
  schema, for example in the CI of the content repository.

## Development

Requires [uv](https://docs.astral.sh/uv/), [Task](https://taskfile.dev/) and Docker with
Compose (or Podman) for the test git host.

```sh
uv sync
task test               # ruff, strict mypy, pytest (installs iwe, starts the git host)
task test:matrix        # pytest on every Python × Django of tox.ini (-- -e py313-django52)
task test:django        # Django's own test suite against the backend (-- app ... for a subset)
task test:django:matrix # Django's own test suite on every supported Django version
task git-server:down    # stop the test git host
task run:demo           # demo project at http://127.0.0.1:8000/admin/ (admin / admin)
```

`uv run pytest` works without Docker: it skips only the tests of the remote repository.

## Documentation

- [`docs/references/`](docs/references/_index.md): research on existing projects and dependencies
- [`docs/spec/`](docs/spec/_index.md): library specification (requirements, interfaces, behavior)
- [`docs/tests/`](docs/tests/_index.md): test scenarios, written before implementation
