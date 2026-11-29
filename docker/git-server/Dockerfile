# Minimal git host for the test suite (docs/spec/11-testing.md TST-008).
#
# SSH: OpenSSH with the `git` user whose login shell is git-shell; `create-repo` is a
# git-shell command. HTTP and HTTPS: lighttpd runs git-http-backend (smart HTTP) behind Basic
# auth. Keys, the TLS certificate and passwords are generated when the container starts; the
# client side of them is exported from /srv/git-server/export (see tests/git_server.py).
FROM docker.io/library/alpine:3.24

RUN apk add --no-cache git git-daemon openssh-server lighttpd lighttpd-mod_auth openssl \
    && adduser -D -h /srv/git -s /usr/bin/git-shell git \
    # adduser -D locks the account ("!"), and sshd refuses locked accounts; "*" only
    # disables password logins.
    && sed -i 's/^git:!:/git:*:/' /etc/shadow \
    && mkdir -p /srv/git/git-shell-commands /srv/git-server

COPY sshd_config /etc/ssh/sshd_config
COPY lighttpd.conf /etc/lighttpd/lighttpd.conf
COPY create-repo /srv/git/git-shell-commands/create-repo
COPY entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod 755 /srv/git/git-shell-commands/create-repo /usr/local/bin/entrypoint.sh \
    && chown -R git:git /srv/git

EXPOSE 22 80 443
HEALTHCHECK --interval=1s --timeout=3s --start-period=30s --retries=30 \
    CMD test -f /srv/git-server/export/credentials.json \
        && nc -z 127.0.0.1 22 && nc -z 127.0.0.1 80 && nc -z 127.0.0.1 443
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
