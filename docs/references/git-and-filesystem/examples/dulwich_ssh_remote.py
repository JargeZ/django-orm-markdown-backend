# /// script
# requires-python = ">=3.12"
# dependencies = ["dulwich==1.2.15"]
# ///
"""Clone and push over a real ssh:// remote with dulwich.

This is not a mock: it was developed and verified against a real local
OpenSSH `sshd` (key-based auth, no password) started for this research --
see dulwich.md, section "SSH", for the exact `sshd_config` used and the
captured output of a real `ssh://` clone + push against it. This script
itself takes the SSH URL and identity file as arguments so it can be re-run
against any real SSH-reachable bare repo, local or not.

Usage:
    uv run dulwich_ssh_remote.py ssh://user@host:port/path/to/repo.git /path/to/identity_key
"""

from __future__ import annotations

import sys
from pathlib import Path

from dulwich import porcelain


def main() -> None:
    if len(sys.argv) != 3:
        print(__doc__)
        raise SystemExit(1)
    url, key_path = sys.argv[1], sys.argv[2]

    # dulwich's default SSHVendor (SubprocessSSHVendor, see dulwich.md) shells
    # out to the local `ssh` binary, so all the usual `ssh` options apply --
    # including disabling host-key prompts, which we need for a throwaway
    # test host but would NOT set for a real remote.
    ssh_command = (
        f"ssh -i {key_path} "
        "-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o BatchMode=yes"
    )

    dest = Path("./ssh-clone")
    porcelain.clone(url, str(dest), ssh_command=ssh_command)
    print(f"cloned {url} -> {dest}")

    marker = dest / "dulwich_ssh_probe.txt"
    marker.write_text("written by dulwich_ssh_remote.py\n")
    porcelain.add(str(dest), paths=[str(marker.name)])
    porcelain.commit(
        str(dest),
        message=b"probe commit via ssh",
        author=b"Probe <probe@example.com>",
        committer=b"Probe <probe@example.com>",
    )
    porcelain.push(str(dest), url, "master", ssh_command=ssh_command)
    print("pushed back over ssh://")


if __name__ == "__main__":
    main()
