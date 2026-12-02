#!/usr/bin/env bash
# Use an immutable image reference in release CI. A local image tag also works.
set -Eeuo pipefail
image="${1:?Supply the release candidate image reference}"
root="$(cd "$(dirname "$0")/.." && pwd)"
work="$(mktemp -d)"
export DOCKER_CONFIG="$work/docker-config"
mkdir -p "$DOCKER_CONFIG" "$work/source/data" "$work/restore/data"
source_project="registreasy-source-${work##*.}"
restore_project="registreasy-restore-${work##*.}"
source_compose=(docker compose -p "${source_project,,}" -f "$work/source/compose.yaml")
restore_compose=(docker compose -p "${restore_project,,}" -f "$work/restore/compose.yaml")
references=()

cleanup() {
    set +e
    for directory in source restore; do
        if [[ "$directory" == source ]]; then compose=("${source_compose[@]}"); else compose=("${restore_compose[@]}"); fi
        [[ -s "$work/$directory/compose.yaml" ]] || continue
        if [[ "$1" != 0 ]]; then "${compose[@]}" logs --tail 50 >&2; fi
        "${compose[@]}" down -v
        "${compose[@]}" run --rm -T --no-deps --entrypoint sh registreasy -c 'find /data -mindepth 1 -delete'
        "${compose[@]}" down -v
    done
    if (( ${#references[@]} )); then docker image rm "${references[@]}" >/dev/null 2>&1; fi
    rm -rf "$work"
}
trap 'cleanup "$?"' EXIT

# Run the README's Compose quick start from an otherwise empty directory.
export PUSH_PASSWORD="$(openssl rand -hex 24)" PULL_PASSWORD="$(openssl rand -hex 24)"
sed -n '/^```yaml$/,/^```$/p' "$root/README.md" | sed '1d; /^```$/,$d' |
    sed -e "s|ghcr.io/dellarb/registreasy:latest|$image|" \
        -e 's|127.0.0.1:5000:5000|127.0.0.1::5000|' \
        -e "s|replace-with-a-long-random-push-password|$PUSH_PASSWORD|" \
        -e "s|replace-with-a-long-random-pull-password|$PULL_PASSWORD|" > "$work/source/compose.yaml"
cp "$work/source/compose.yaml" "$work/restore/compose.yaml"

wait_healthy() {
    for _ in {1..45}; do
        if curl --max-time 2 -fsS "$endpoint/healthz" >/dev/null 2>&1; then return; fi
        sleep 1
    done
    return 1
}

maintenance() {
    curl -fsS "${push[@]}" "$@" "$endpoint/api/maintenance"
}

run_gc() {
    local started
    started="$(maintenance -H 'Content-Type: application/json' -H 'X-Registreasy-Action: gc-run' -d '{}')"
    grep -q '"active":true' <<< "$started"
    for _ in {1..45}; do
        if maintenance 2>/dev/null | python3 -c '
import json, sys
state = json.load(sys.stdin)
assert not state["active"] and not state["cleanup_pending"] and state["last_run"]["outcome"] == "completed"
' 2>/dev/null; then return; fi
        sleep 1
    done
    return 1
}

"${source_compose[@]}" up -d --pull never
endpoint="http://$("${source_compose[@]}" port registreasy 5000)"
registry="localhost:${endpoint##*:}"
wait_healthy
push=(-u "push:$PUSH_PASSWORD")
pull=(-u "pull:$PULL_PASSWORD")
run_gc
empty_run="$(maintenance | python3 -c 'import json,sys; print(json.load(sys.stdin)["last_run"]["started_at"])')"
SMOKE_ENDPOINT="$endpoint" bash "$root/tests/run-tests.sh" smoke
printf '%s\n' "$PUSH_PASSWORD" | docker login "$registry" -u push --password-stdin
for name in retain remove; do
    ref="$registry/test/$name:one"
    references+=("$ref")
    printf '%s\n' "$name" > "$work/image.txt"
    tar -C "$work" -cf - image.txt | docker import - "$ref"
    docker push "$ref"
done
manifest() {
    curl -fsS "${push[@]}" -H 'Accept: application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json' "$endpoint/v2/test/$1/manifests/one"
}
retain="$(manifest retain)"
retain_digest="sha256:$(printf %s "$retain" | sha256sum | cut -d ' ' -f 1)"
remove="$(manifest remove)"
remove_digest="sha256:$(printf %s "$remove" | sha256sum | cut -d ' ' -f 1)"
retain_blob="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["layers"][0]["digest"])' <<< "$retain")"
remove_blob="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["layers"][0]["digest"])' <<< "$remove")"

# A retained OCI index protects its child. A second tag protects its shared digest.
alias_ref="$registry/test/remove:alias"
references+=("$alias_ref")
docker tag "$registry/test/remove:one" "$alias_ref"
docker push "$alias_ref"
index="$(printf '%s' "$retain" | python3 -c '
import json, sys
manifest = sys.stdin.read()
media_type = json.loads(manifest)["mediaType"]
print(json.dumps({"schemaVersion": 2, "mediaType": "application/vnd.oci.image.index.v1+json",
    "manifests": [{"digest": sys.argv[1], "mediaType": media_type, "size": len(manifest),
                   "platform": {"os": "linux", "architecture": sys.argv[2]}}]}))
' "$retain_digest" "$(docker info --format '{{.Architecture}}' | sed 's/x86_64/amd64/; s/aarch64/arm64/')")"
put_index() {
    curl -fsS "${push[@]}" -X PUT -H 'Content-Type: application/vnd.oci.image.index.v1+json' \
        -d "$index" "$endpoint/v2/test/retain/manifests/$1"
}
index_digest="sha256:$(printf %s "$index" | sha256sum | cut -d ' ' -f 1)"
put_index "$index_digest"

delete() {
    curl -sS "${push[@]}" -w '%{http_code}' -o "$work/delete.json" -H 'Content-Type: application/json' \
        -H 'X-Registreasy-Action: delete' -d "$1" "$endpoint/api/delete"
}
[[ "$(delete '{"repo":"test/retain","tag":"one","preview":true}')" == 400 ]]
grep -q 'referenced by retained manifest' "$work/delete.json"
put_index multi
[[ "$(delete '{"repo":"test/remove","tag":"one","preview":true}')" == 400 ]]
grep -q 'also has tags' "$work/delete.json"
for path in "manifests/$remove_digest" "blobs/$remove_blob"; do
    [[ "$(curl -sS "${push[@]}" -X DELETE -w '%{http_code}' -o /dev/null "$endpoint/v2/test/remove/$path")" == 403 ]]
done

[[ "$(delete '{"repo":"test/remove","preview":true}')" == 200 ]]
plan="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["plan_id"])' < "$work/delete.json")"
[[ "$(delete "{\"repo\":\"test/remove\",\"plan_id\":\"$plan\"}")" == 200 ]]
python3 -c 'import json,sys; assert json.load(sys.stdin)["outcome"] == "confirmed"' < "$work/delete.json"
sleep 2
wait_healthy
[[ "$(curl -sS "${push[@]}" -w '%{http_code}' -o /dev/null "$endpoint/v2/test/remove/manifests/one")" == 404 ]]

[[ "$(curl -sS "${pull[@]}" -w '%{http_code}' -o /dev/null "$endpoint/api/maintenance")" == 403 ]]
[[ "$(curl -sS "${push[@]}" -w '%{http_code}' -o /dev/null -d '{}' "$endpoint/api/maintenance")" == 403 ]]
maintenance | python3 -c '
import json, sys
s = json.load(sys.stdin)
assert s["cleanup_pending"] and not s["active"] and s["last_run"]["started_at"] == sys.argv[1]
' "$empty_run"
maintenance -H 'Content-Type: application/json' -H 'X-Registreasy-Action: gc-settings' -d '{"enabled":false,"time":"04:15"}' >/dev/null
run_gc
blob_path="/data/docker/registry/v2/blobs/sha256/${remove_blob:7:2}/${remove_blob:7}/data"
"${source_compose[@]}" exec -T registreasy test ! -e "$blob_path"

secret_hash="$("${source_compose[@]}" exec -T registreasy sha256sum /data/.registry-http-secret)"
"${source_compose[@]}" stop
"${source_compose[@]}" run --rm --no-deps -T --entrypoint tar registreasy -C /data -cf - . > "$work/backup.tar"
"${restore_compose[@]}" run --rm --no-deps -T --entrypoint tar registreasy -C /data -xf - < "$work/backup.tar"
"${restore_compose[@]}" up -d --pull never
endpoint="http://$("${restore_compose[@]}" port registreasy 5000)"
registry="localhost:${endpoint##*:}"
wait_healthy
printf '%s\n' "$PULL_PASSWORD" | docker login "$registry" -u pull --password-stdin
references+=("$registry/test/retain@$retain_digest" "$registry/test/retain:multi")
docker pull "$registry/test/retain@$retain_digest"
docker pull "$registry/test/retain:multi"
restored_blob="$(curl -fsS "${pull[@]}" "$endpoint/v2/test/retain/blobs/$retain_blob" | sha256sum | cut -d ' ' -f 1)"
[[ "sha256:$restored_blob" == "$retain_blob" ]]
[[ "$("${restore_compose[@]}" exec -T registreasy sha256sum /data/.registry-http-secret)" == "$secret_hash" ]]
[[ "$(curl -sS "${pull[@]}" -w '%{http_code}' -o /dev/null "$endpoint/v2/test/remove/manifests/one")" == 404 ]]
maintenance | python3 -c 'import json,sys; s=json.load(sys.stdin); assert not s["enabled"] and s["time"] == "04:15"'
echo "Passed the quick start, guarded deletes, offline GC and cold restore"
