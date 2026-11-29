#!/bin/sh
# Generate the server's secrets on the first start, export the client side of them, then run
# sshd and lighttpd in the foreground.
set -eu

state=/srv/git-server
export_dir=$state/export
tls=$state/tls

if [ ! -f "$export_dir/credentials.json" ]; then
    mkdir -p "$export_dir" "$tls"

    # SSH: host key, and a client key pair whose public half is the only authorized key.
    ssh-keygen -q -t ed25519 -N '' -f /etc/ssh/ssh_host_ed25519_key
    cp /etc/ssh/ssh_host_ed25519_key.pub "$export_dir/ssh_host_ed25519_key.pub"
    ssh-keygen -q -t ed25519 -N '' -C markdown-backend-tests -f "$export_dir/client_key"
    install -d -o git -g git -m 700 /srv/git/.ssh
    printf 'restrict %s\n' "$(cat "$export_dir/client_key.pub")" > /srv/git/.ssh/authorized_keys
    chown git:git /srv/git/.ssh/authorized_keys
    chmod 600 /srv/git/.ssh/authorized_keys

    # TLS: a private CA and a server certificate for the names tests connect to.
    openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 3650 \
        -subj '/CN=django-markdown-backend test CA' \
        -addext 'basicConstraints=critical,CA:TRUE' \
        -addext 'keyUsage=critical,keyCertSign,cRLSign' \
        -keyout "$tls/ca.key" -out "$tls/ca.pem" 2>/dev/null
    openssl req -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes \
        -subj '/CN=localhost' -keyout "$tls/server.key" -out "$tls/server.csr" 2>/dev/null
    cat > "$tls/server.ext" <<EOF
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=serverAuth
subjectAltName=DNS:localhost,DNS:git-server,IP:127.0.0.1,IP:::1
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid,issuer
EOF
    openssl x509 -req -in "$tls/server.csr" -CA "$tls/ca.pem" -CAkey "$tls/ca.key" \
        -CAcreateserial -days 3650 -extfile "$tls/server.ext" -out "$tls/server.pem" 2>/dev/null
    cp "$tls/ca.pem" "$export_dir/ca.pem"

    # HTTP Basic auth: a user with a password and a GitHub-style token user.
    password=$(openssl rand -hex 16)
    token=$(openssl rand -hex 20)
    printf 'markdown:%s\nx-access-token:%s\n' "$password" "$token" > "$state/users"
    chmod 644 "$state/users"
    printf '{"user": "markdown", "password": "%s", "token": "%s"}\n' "$password" "$token" \
        > "$export_dir/credentials.json.tmp"
    mv "$export_dir/credentials.json.tmp" "$export_dir/credentials.json"
fi

/usr/sbin/sshd -D -e &
exec lighttpd -D -f /etc/lighttpd/lighttpd.conf
