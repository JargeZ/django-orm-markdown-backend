"""The remote git host of the test suite: service ``git-server`` of compose.yaml (TST-008).

    python -m tests.git_server up     # start (or reuse) the host and export its client files
    python -m tests.git_server down   # stop and remove the host
    python -m tests.git_server env    # print the exported server.json

The client side of the host's secrets is exported to ``.tools/git-server/``
(``$MARKDOWN_GIT_SERVER_DIR``). Only the standard library is used, so CI can run this before
the project's dependencies are installed (docs/spec/11-testing.md).
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVICE = "git-server"
HOST_ALIAS = "markdown-git-server"
EXPORT = "/srv/git-server/export"
DIR_ENV = "MARKDOWN_GIT_SERVER_DIR"
# "required": tests that need the host fail instead of being skipped when it is not running.
MODE_ENV = "MARKDOWN_GIT_SERVER"
READY_TIMEOUT = 120.0


def state_dir() -> Path:
    return Path(os.environ.get(DIR_ENV) or ROOT / ".tools" / "git-server")


@dataclass(frozen=True)
class GitServer:
    """A running git host as seen from the tests."""

    directory: Path
    host: str
    ssh_port: int
    http_port: int
    https_port: int
    user: str
    password: str
    token: str

    @property
    def ssh_config(self) -> Path:
        return self.directory / "ssh_config"

    @property
    def gitconfig(self) -> Path:
        """A git config that trusts the host's CA (``GIT_CONFIG_GLOBAL``)."""
        return self.directory / "gitconfig"

    @property
    def ssh_command(self) -> str:
        """``GIT_SSH_COMMAND`` with the host's key, known_hosts and alias."""
        return f"ssh -F {shlex.quote(str(self.ssh_config))}"

    def url(self, transport: str, name: str, *, userinfo: str | None = None) -> str:
        """URL of repository ``name``: transport https, https-token, http, ssh, git+ssh or scp.

        ``userinfo`` replaces the credentials of an http(s) URL; ``""`` leaves them out.
        """
        if transport in ("https", "https-token", "http"):
            if userinfo is None:
                token = transport == "https-token"
                userinfo = (
                    f"x-access-token:{self.token}" if token else f"{self.user}:{self.password}"
                )
            scheme = "http" if transport == "http" else "https"
            port = self.http_port if transport == "http" else self.https_port
            at = f"{userinfo}@" if userinfo else ""
            return f"{scheme}://{at}{self.host}:{port}/git/{name}.git"
        if transport in ("ssh", "git+ssh"):
            return f"{transport}://git@{self.host}:{self.ssh_port}/srv/git/{name}.git"
        if transport == "scp":
            return f"{HOST_ALIAS}:{name}.git"
        raise ValueError(f"Unknown transport {transport!r}")

    def create_repository(self, name: str, branch: str = "main") -> None:
        """An empty bare repository ``name`` whose HEAD points to ``branch``."""
        command = ["ssh", "-F", str(self.ssh_config), HOST_ALIAS, "create-repo", name, branch]
        result = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)
        if result.returncode != 0:
            raise RuntimeError(f"create-repo {name} failed: {result.stderr.strip()}")

    def reachable(self) -> bool:
        return all(
            _port_open(self.host, port) for port in (self.ssh_port, self.http_port, self.https_port)
        )


def load() -> GitServer | None:
    """The exported host, or ``None`` when ``up`` has not run."""
    path = state_dir() / "server.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return GitServer(directory=state_dir(), **data)


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=2):
            return True
    except OSError:
        return False


def _image_tag() -> str:
    """Hash of the image's build context: a changed file means a new image."""
    digest = hashlib.sha256()
    context = ROOT / "docker" / "git-server"
    for path in sorted(p for p in context.rglob("*") if p.is_file()):
        digest.update(path.relative_to(context).as_posix().encode() + b"\0")
        digest.update(path.read_bytes() + b"\0")
    return digest.hexdigest()[:12]


def _compose(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    command = ["docker", "compose", "--file", str(ROOT / "compose.yaml"), *args]
    env = {**os.environ, "GIT_SERVER_TAG": _image_tag()}
    result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, check=False)
    if check and result.returncode != 0:
        output = (result.stderr or result.stdout).strip()
        raise SystemExit(f"{shlex.join(command)} failed (exit {result.returncode}):\n{output}")
    return result


def _published(port: int) -> tuple[str, int]:
    address = _compose("port", SERVICE, str(port)).stdout.strip().splitlines()[0]
    host, _, number = address.rpartition(":")
    return host.strip("[]") or "127.0.0.1", int(number)


def up() -> GitServer:
    """Start the host (or reuse the running one) and export its client files."""
    running = _compose("ps", "--status", "running", "--format", "{{.Image}}", SERVICE).stdout
    if not any(image.endswith(":" + _image_tag()) for image in running.split()):
        # `up` restarts a running container under Podman, which changes its ports: run it
        # only when the host is missing or was built from other files.
        _compose("up", "--detach", "--build", SERVICE)
    deadline = time.monotonic() + READY_TIMEOUT
    # Not `up --wait`: rootless Podman does not run healthchecks (TST-008).
    while _compose(
        "exec", "-T", SERVICE, "test", "-f", f"{EXPORT}/credentials.json", check=False
    ).returncode:
        if time.monotonic() > deadline:
            raise SystemExit(f"{SERVICE} did not get ready in {READY_TIMEOUT:.0f} s")
        time.sleep(0.5)
    (host, ssh_port), (_, http_port), (_, https_port) = (_published(p) for p in (22, 80, 443))
    while not all(_port_open(host, port) for port in (ssh_port, http_port, https_port)):
        if time.monotonic() > deadline:
            raise SystemExit(f"{SERVICE} ports did not open in {READY_TIMEOUT:.0f} s")
        time.sleep(0.5)
    return _export(host, ssh_port, http_port, https_port)


def _export(host: str, ssh_port: int, http_port: int, https_port: int) -> GitServer:
    target = state_dir()
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=target.name + ".", dir=target.parent))
    try:
        _compose("cp", f"{SERVICE}:{EXPORT}/.", str(staging))
        (staging / "client_key").chmod(0o600)
        credentials = json.loads((staging / "credentials.json").read_text(encoding="utf-8"))
        key_type, key = (staging / "ssh_host_ed25519_key.pub").read_text().split()[:2]
        (staging / "known_hosts").write_text(f"[{host}]:{ssh_port} {key_type} {key}\n")
        (staging / "ssh_config").write_text(
            f"Host {HOST_ALIAS}\n"
            f"    HostName {host}\n"
            f"    Port {ssh_port}\n"
            "    User git\n"
            "\n"
            "Host *\n"
            f'    IdentityFile "{target / "client_key"}"\n'
            "    IdentitiesOnly yes\n"
            f'    UserKnownHostsFile "{target / "known_hosts"}"\n'
            "    StrictHostKeyChecking yes\n"
            "    BatchMode yes\n"
            "    LogLevel ERROR\n"
        )
        (staging / "gitconfig").write_text(f'[http]\n\tsslCAInfo = "{target / "ca.pem"}"\n')
        server = GitServer(
            directory=target,
            host=host,
            ssh_port=ssh_port,
            http_port=http_port,
            https_port=https_port,
            user=credentials["user"],
            password=credentials["password"],
            token=credentials["token"],
        )
        data = {k: v for k, v in asdict(server).items() if k != "directory"}
        (staging / "server.json").write_text(json.dumps(data, indent=2) + "\n")
        shutil.rmtree(target, ignore_errors=True)
        staging.rename(target)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return server


def down() -> None:
    _compose("down", "--volumes", "--remove-orphans")
    shutil.rmtree(state_dir(), ignore_errors=True)


def main(argv: list[str]) -> int:
    command = argv[0] if argv else ""
    if command == "up":
        server = up()
        print(
            f"{SERVICE}: ssh {server.host}:{server.ssh_port}, http :{server.http_port}, "
            f"https :{server.https_port}; client files in {server.directory}"
        )
    elif command == "down":
        down()
    elif command == "env":
        server_json = state_dir() / "server.json"
        if not server_json.exists():
            print(f"{server_json} does not exist; run `task git-server:up`", file=sys.stderr)
            return 1
        print(server_json.read_text(), end="")
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
