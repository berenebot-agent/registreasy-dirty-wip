#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

case "${PUSH_PASSWORD:-}" in
    "") echo "ERROR: PUSH_PASSWORD must be set and non-empty (use long random secrets)" >&2; exit 1 ;;
    change-me-*|your-long-*|replace-with-*)
        echo "ERROR: PUSH_PASSWORD is a published example password (use a long random secret)" >&2; exit 1 ;;
    *$'\n'*) echo "ERROR: passwords cannot contain newlines" >&2; exit 1 ;;
esac
PUSH_USERNAME="${PUSH_USERNAME:-push}"
PULL_USERNAME="${PULL_USERNAME:-pull}"
case "${REQUIRE_HTTPS:-0}" in
    1|true|yes) REQUIRE_HTTPS=1 ;;
    0|false|no|"") REQUIRE_HTTPS=0 ;;
    *) echo "ERROR: REQUIRE_HTTPS must be 0 or 1" >&2; exit 1 ;;
esac
# ANONYMOUS_PULL=1 lets anyone who can reach the port read images without
# credentials. The publisher account still guards every write, and the web
# page always requires a sign-in. The pull account is optional in that mode.
case "${ANONYMOUS_PULL:-0}" in
    1|true|yes) ANONYMOUS_PULL=1 ;;
    0|false|no|"") ANONYMOUS_PULL=0 ;;
    *) echo "ERROR: ANONYMOUS_PULL must be 0 or 1" >&2; exit 1 ;;
esac
if [[ -n "${PULL_PASSWORD:-}" ]]; then
    case "$PULL_PASSWORD" in
        change-me-*|your-long-*|replace-with-*)
            echo "ERROR: PULL_PASSWORD is a published example password (use a long random secret)" >&2; exit 1 ;;
        *$'\n'*) echo "ERROR: passwords cannot contain newlines" >&2; exit 1 ;;
    esac
    if [[ "$PUSH_PASSWORD" == "$PULL_PASSWORD" ]]; then
        echo "ERROR: PUSH_PASSWORD and PULL_PASSWORD must differ" >&2
        exit 1
    fi
elif [[ "$ANONYMOUS_PULL" == 0 ]]; then
    echo "ERROR: PULL_PASSWORD must be set and non-empty (use long random secrets)." >&2
    echo "       Set ANONYMOUS_PULL=1 to allow pulls without a password instead." >&2
    exit 1
fi

for username in "$PUSH_USERNAME" "$PULL_USERNAME"; do
    if [[ ! "$username" =~ ^[a-zA-Z0-9._-]+$ ]]; then
        echo "ERROR: usernames may contain only letters, digits, dot, hyphen and underscore" >&2
        exit 1
    fi
done
# Case-insensitive: nginx's map lowercases $remote_user before matching it.
if [[ -n "${PULL_PASSWORD:-}" && "${PUSH_USERNAME,,}" == "${PULL_USERNAME,,}" ]]; then
    echo "ERROR: PUSH_USERNAME and PULL_USERNAME must differ (ignoring case)" >&2
    exit 1
fi

mkdir -p /run/registreasy /data
chown root:nginx /run/registreasy
chmod 0750 /run/registreasy

# Use stdin to avoid leaking plaintext passwords through process arguments.
# push.htpasswd identifies the publisher; users.htpasswd (every account that
# may authenticate) guards /v2/ writes. With ANONYMOUS_PULL=1 and no pull
# password, users.htpasswd holds only the publisher: it is still consulted for
# writes and web sign-in, while /v2/ reads skip the challenge entirely.
printf '%s\n' "$PUSH_PASSWORD" | htpasswd -niB -C 10 "$PUSH_USERNAME" > /run/registreasy/push.htpasswd
: > /run/registreasy/users.htpasswd
if [[ -n "${PULL_PASSWORD:-}" ]]; then
    printf '%s\n' "$PULL_PASSWORD" | htpasswd -niB -C 10 "$PULL_USERNAME" >> /run/registreasy/users.htpasswd
fi
cat /run/registreasy/push.htpasswd >> /run/registreasy/users.htpasswd
chown root:nginx /run/registreasy/*.htpasswd
chmod 0640 /run/registreasy/*.htpasswd

# Usernames are validated above, so they are safe inside a quoted nginx string.
cat > /etc/nginx/registreasy-users.conf <<NGINX_USERS
map \$remote_user \$registreasy_role {
    default other;
    ""      anon;
    "$PUSH_USERNAME" push;
}
# REQUIRE_HTTPS=1 refuses plain HTTP even from private (LAN) addresses.
map \$server_port \$registreasy_require_https {
    default $REQUIRE_HTTPS;
}
# ANONYMOUS_PULL=1 accepts unauthenticated reads on /v2/ and skips the
# Basic-auth challenge for them; writes always challenge and check the publisher.
map \$server_port \$registreasy_anonymous_pull {
    default $ANONYMOUS_PULL;
}
NGINX_USERS
chmod 0644 /etc/nginx/registreasy-users.conf

# HTTPS deployments must explicitly identify the only trusted TCP peer.
: > /etc/nginx/registreasy-real-ip.conf
: > /etc/nginx/registreasy-forwarders.conf
if [[ -n "${TRUSTED_PROXY:-}" ]]; then
    trusted_proxy="$(python3 -c '
import ipaddress, os
peer = ipaddress.ip_address(os.environ["TRUSTED_PROXY"])
if "%" in str(peer):
    raise SystemExit("TRUSTED_PROXY must be an IP address without a scope")
print(peer)
')"
    printf 'set_real_ip_from %s;\n' "$trusted_proxy" > /etc/nginx/registreasy-real-ip.conf
    printf '%s 1;\n' "$trusted_proxy" > /etc/nginx/registreasy-forwarders.conf
elif [[ "$REQUIRE_HTTPS" == 0 ]]; then
    # Preserve LAN/VPN forwarding compatibility on private deployments.
    for peer in 127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 100.64.0.0/10 ::1/128 fc00::/7; do
        printf 'set_real_ip_from %s;\n' "$peer" >> /etc/nginx/registreasy-real-ip.conf
        printf '%s 1;\n' "$peer" >> /etc/nginx/registreasy-forwarders.conf
    done
fi

# The HTTP secret must remain stable across restarts for resumable uploads.
if [[ ! -s /data/.registry-http-secret ]]; then
    temp_secret="$(mktemp /data/.registry-http-secret.XXXXXX)"
    head -c 48 /dev/urandom | base64 | tr -d '\n' > "$temp_secret"
    chmod 0600 "$temp_secret"
    mv "$temp_secret" /data/.registry-http-secret
fi
export REGISTRY_HTTP_SECRET="$(cat /data/.registry-http-secret)"

# Child services need no plain-text password.
unset PUSH_PASSWORD PULL_PASSWORD

nginx -t
python3 /opt/registreasy/maintenance.py interrupted
registry serve /etc/distribution/config.yml &
registry_pid=$!
python3 /opt/registreasy/inventory.py &
inventory_pid=$!
nginx -g 'daemon off;' &
nginx_pid=$!

gc_log() {
    echo "registreasy-gc: $*" >&2
    # A host syslog socket is optional; container logs are always available.
    logger -t registreasy-gc -- "$*" 2>/dev/null || true
}

cleanup() {
    trap - EXIT INT TERM
    if [[ -n "${gc_pid:-}" ]]; then
        kill "$gc_pid" 2>/dev/null || true
        wait "$gc_pid" 2>/dev/null || true
    fi
    kill "$registry_pid" "$nginx_pid" "$inventory_pid" 2>/dev/null || true
    wait "$registry_pid" "$nginx_pid" "$inventory_pid" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# Nginx owns the only public listener. Graceful shutdown closes it immediately
# and waits for requests already being proxied, including delete confirmations.
while kill -0 "$registry_pid" "$nginx_pid" "$inventory_pid" 2>/dev/null; do
    if [[ -f /data/.registreasy-gc-job.json ]]; then
        gc_log 'maintenance requested; closing listener and draining requests'
        kill -QUIT "$nginx_pid"
        wait "$nginx_pid" || true
        # A disconnected client can leave its inventory handler running.
        exec 9>/run/registreasy/gc.lock
        flock -x 9
        gc_log 'requests drained; stopping registry'
        kill -TERM "$registry_pid"
        wait "$registry_pid" || true
        gc_log 'registry stopped; starting garbage collection'
        # Keep untagged manifests: multi-platform indexes can refer to them.
        # Distribution expects storage roots even on a fresh install.
        (
            mkdir -p /data/docker/registry/v2/{repositories,blobs} &&
                exec registry garbage-collect /etc/distribution/config.yml
        ) &
        gc_pid=$!
        if wait "$gc_pid"; then
            outcome=completed
        else
            outcome=failed
        fi
        unset gc_pid
        if ! python3 /opt/registreasy/maintenance.py "$outcome"; then
            # Recover through the entrypoint so a persistence failure never loops GC.
            exit 1
        fi
        gc_log "garbage collection $outcome; restarting registry and listener"
        registry serve /etc/distribution/config.yml &
        registry_pid=$!
        nginx -g 'daemon off;' &
        nginx_pid=$!
        flock -u 9
        exec 9>&-
    else
        sleep 1
    fi
done
echo 'ERROR: a service exited unexpectedly' >&2
exit 1
