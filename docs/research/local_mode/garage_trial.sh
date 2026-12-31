#!/usr/bin/env bash
# Runs vault_trial.mjs (docs/local_mode.md) against a throwaway Garage server in a container, and removes it again.
# Needs docker and Node 22. Garage is an S3 server small enough for a NAS.
#
#   docs/research/local_mode/garage_trial.sh                          # the checks, in Node
#   docs/research/local_mode/garage_trial.sh http://localhost:8099    # also allows that page to use the bucket (CORS),
#       prints the settings for trial() and keeps the server until Enter is pressed, to repeat the checks in a browser
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
page=${1:-}
name=vault-trial-garage-$$
port=${PORT:-3900}
tmp=$(mktemp -d)
trap 'docker rm -f "$name" >/dev/null 2>&1 || true; rm -rf "$tmp"' EXIT

cat > "$tmp/garage.toml" <<EOF
metadata_dir = "/tmp/meta"
data_dir = "/tmp/data"
db_engine = "sqlite"
replication_factor = 1
rpc_bind_addr = "[::]:3901"
rpc_public_addr = "127.0.0.1:3901"
rpc_secret = "$(openssl rand -hex 32)"
[s3_api]
s3_region = "garage"
api_bind_addr = "[::]:3900"
EOF
docker run -d --name "$name" -p "127.0.0.1:$port:3900" -v "$tmp/garage.toml:/etc/garage.toml:ro,Z" \
  dxflrs/garage:v2.6.0 >/dev/null
garage() { docker exec "$name" /garage "$@" 2>/dev/null; }
for _ in $(seq 30); do node_id=$(garage node id -q | cut -d@ -f1) && [ -n "$node_id" ] && break; sleep 0.5; done

# A new server has no layout: it stores nothing until its one node has a zone and a size
garage layout assign -z home -c 1G "$node_id" >/dev/null
garage layout apply --version 1 >/dev/null
sleep 1
# What somebody who offers storage would do for each person: a bucket, a key of its own, a size limit
garage bucket create vault >/dev/null
garage key create person > "$tmp/key"
garage bucket allow --read --write --owner vault --key person >/dev/null
garage bucket set-quotas vault --max-size 50MiB >/dev/null
export S3="{\"endpoint\":\"http://localhost:$port\",\"region\":\"garage\",\"bucket\":\"vault\",\"id\":\"$(awk '/Key ID/{print $NF}' "$tmp/key")\",\"secret\":\"$(awk '/Secret key/{print $NF}' "$tmp/key")\"}"

node "$here/vault_trial.mjs"

if [ -n "$page" ]; then
  # The trial's files in Node were made with another secret, and its pull() stops at them: start empty
  # (without S3 in the environment, or the import would run the checks again)
  env -u S3 node --input-type=module -e '
    const {S3, empty, allowPage} = await import(process.argv[1]);
    const s3 = new S3(JSON.parse(process.argv[3]));
    console.log("files removed:", await empty(s3), "- CORS rule:", await allowPage(s3, process.argv[2]));
  ' "$here/vault_trial.mjs" "$page" "$S3"
  echo "$S3"
  read -rp "Enter removes the server " _
fi
