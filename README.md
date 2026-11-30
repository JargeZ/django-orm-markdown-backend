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
  runs it for each supported Django version. It takes about half an hour per version and
  runs locally only; GitHub CI runs the other gates. The tests the backend cannot pass (mostly raw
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

## Installation

```sh
pip install git+https://github.com/JargeZ/django-orm-markdown-backend.git
```

The backend also needs the [iwe](https://github.com/iwe-org/iwe) binary, version 0.36.0 or
later: take it from the [iwe releases](https://github.com/iwe-org/iwe/releases) and put it on
`PATH`, or point `OPTIONS["IWE_BINARY"]` (or the `DJANGO_MARKDOWN_IWE` environment variable)
to it.

## Configuration

Add an alias for the content repository next to your primary database. Every option has a
default; the comments list the other values it takes.

```python
import os

INSTALLED_APPS = [
    # ...
    "django_markdown_backend",  # optional: the markdown_fetch and markdown_validate commands
    "content",  # your app with the models stored as Markdown
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        # ...
    },
    "content": {
        "ENGINE": "django_markdown_backend",
        # The git repository. Any form git understands:
        #   "/srv/git/content.git"                       local bare repository (or a local
        #                                                non-bare one with PUSH=False or
        #                                                another BRANCH than its checkout)
        #   "file:///srv/git/content.git"
        #   "git@github.com:org/content.git"             scp form, ssh with ~/.ssh/config
        #   "ssh://git@git.example.com:2222/org/content.git"
        #   "git+ssh://git@git.example.com/org/content.git"
        #   "https://git.example.com/org/content.git"    public, read-only (PUSH=False)
        #   f"https://x-access-token:{token}@github.com/org/content.git"
        #   f"https://{user}:{password}@git.example.com/org/content.git"
        # The password never appears in errors, logs or the cache directory name.
        "NAME": f"https://x-access-token:{os.environ['CONTENT_REPO_TOKEN']}@github.com/org/content.git",
        "OPTIONS": {
            # Working branch. Default: the branch HEAD of the remote points to (if HEAD points
            # nowhere: the only branch, else main or master); for an empty remote, its HEAD
            # branch if it is a local path, else "main". A branch missing from a non-empty
            # remote is an error; in an empty remote, the first push creates it.
            "BRANCH": "main",
            # Where the working clone lives: <CACHE_DIR>/<repo>-<hash of URL and branch>.
            # Default: <tempfile.gettempdir()>/django-markdown-backend. Use a persistent
            # directory to avoid a full clone after every restart.
            "CACHE_DIR": "/var/cache/content",
            # Seconds between fetches before reads. Writes always fetch first.
            #   600   default: reads go to the network at most every 10 minutes
            #   0     fetch before every read
            #   None  reads never fetch (only writes and django_markdown_backend.fetch())
            "FETCH_INTERVAL": 600,
            # Push every commit (default). False keeps commits in the local clone.
            "PUSH": True,
            # Author and committer of the backend's commits.
            "AUTHOR": "Site Bot <bot@example.com>",  # default: "Django <django@localhost>"
            # Clone depth: None (default) clones the history, 1 makes a shallow clone.
            "DEPTH": None,
            # The iwe binary. Default: $DJANGO_MARKDOWN_IWE, else "iwe" from PATH.
            "IWE_BINARY": "/usr/local/bin/iwe",
            # Seconds one iwe call may take (default 60).
            "TIMEOUT": 60,
        },
    },
}

# Sends the models marked with MarkdownModelMixin to their markdown database.
DATABASE_ROUTERS = ["django_markdown_backend.routers.MarkdownRouter"]
```

Credentials and transport settings are plain git settings, the backend has no options for
them:

- HTTPS: a user and password or token in the URL. The server certificate is verified; for a
  private CA, set `http.sslCAInfo` in the git config of the process (`~/.gitconfig`, or the
  file that `GIT_CONFIG_GLOBAL` names). `http.sslVerify` and `http.proxy` work the same way;
- SSH: the system `ssh` with keys, `known_hosts`, ports and host aliases from
  `~/.ssh/config`, or the command in `GIT_SSH_COMMAND`, e.g.
  `GIT_SSH_COMMAND="ssh -i /run/secrets/deploy_key -o UserKnownHostsFile=/etc/ssh/known_hosts"`.

Mark the models stored as Markdown with `MarkdownModelMixin`. Otherwise they are ordinary
Django models; `manage.py migrate --database content` creates their tables (directories) and
the iwe schemas the documents are validated against:

```python
from django.db import models

from django_markdown_backend.fields import MarkdownField, YAMLField
from django_markdown_backend.models import MarkdownModelMixin


class Prompt(MarkdownModelMixin, models.Model):
    slug = models.SlugField(primary_key=True)  # the file name: content_prompt/<slug>.md
    title = models.CharField(max_length=200)  # frontmatter
    template = MarkdownField()  # body section "# Field template", stored as Markdown
    parameters = YAMLField(default=dict)  # body section with a ```yaml block
    notes = models.TextField(blank=True)  # body section, plain text
    # A model of another database: stored as a plain id. Assign owner_id, not owner.
    owner = models.ForeignKey(
        "auth.User", models.DO_NOTHING, null=True, db_constraint=False, related_name="+"
    )
```

The mixin is an abstract model without fields, so adding it to existing models needs no
migration. A marked model lives in the only markdown database of `DATABASES`. With several
markdown databases, set the alias on the model or on an abstract base of the app:

```python
class ConfigModel(MarkdownModelMixin):
    markdown_database = "config"

    class Meta:
        abstract = True
```

`MarkdownRouter`:

- sends reads and writes of marked models to their database. It returns `None` for other
  models, so it works next to your other routers;
- refuses relations between a markdown database and another database (`ValueError` when
  you assign the object). Store such a reference as an id, as with `owner_id` above;
- migrates only the marked models into a markdown database, and keeps them out of the other
  databases. `RunPython` without hints runs where the models of its app live. In an app with
  models of both databases, pass `hints={"model_name": ...}` or `hints={"target_db": ...}`.

`manage.py check` reports a marked model whose database is unknown, ambiguous or not a
markdown database, and a model the routers send elsewhere (for example when the router is
missing).

Then use:

- one `transaction.atomic(using="content")` block = one commit; a push rejected because the
  remote moved on rolls the transaction back with `OperationalError`, retry it;
- `django_markdown_backend.fetch(using="content")` (or `manage.py markdown_fetch`) to fetch
  the remote branch right away;
- `manage.py markdown_validate --database content` to check every document against its
  schema, for example in the CI of the content repository.

Not supported: raw SQL (`raw()`, `extra()`, `RawSQL`, `cursor()`), window functions and
write-heavy workloads. Access to one working clone is serialized.

## Development

Requires [uv](https://docs.astral.sh/uv/), [Task](https://taskfile.dev/), Docker with
Compose (or Podman) for the test git host and, for the commit hooks,
[TruffleHog](https://github.com/trufflesecurity/trufflehog) on `PATH`.

```sh
uv sync
task hooks:install      # pre-commit hooks: secrets, private keys, ruff, Conventional Commits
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

## License

[MIT](LICENSE).
