#!/usr/bin/env bash
# Run the private-inference service on a server: a token issuer that gives anonymous trial tokens, and one
# inference node registered on BNB Chain. Testnet only. Keys come from files, never from the command line.
#
#   RPC=https://data-seed-prebsc-1-s1.bnbchain.org:8545 \
#   VAULT=0x... REGISTRY=0x... \
#   ISSUER_KEY=~/keys/deployer.key  NODE_KEY=~/keys/node.key \
#   PUBLIC=http://YOUR.SERVER.IP \
#   BACKEND=http://127.0.0.1:11434/v1   # an OpenAI-compatible model server (Ollama, vLLM, llama.cpp), or "echo"
#   BACKEND_MODEL=qwen2.5:0.5b           # Ollama's name for it (ollama pull qwen2.5:0.5b)
#   bash deploy/private_api.sh
#
# ISSUER_KEY must hold the vault's ISSUER_ROLE (the deployer has it). NODE_KEY needs a little test BNB for gas.
# Afterwards add the printed "issuer" and "models" lines to web/config.json and rebuild the site.
set -euo pipefail
: "${RPC:?}" "${VAULT:?}" "${REGISTRY:?}" "${ISSUER_KEY:?}" "${NODE_KEY:?}" "${PUBLIC:?public base URL of this server}"
MODEL=${MODEL:-Qwen2.5-0.5B-Instruct}
BACKEND=${BACKEND:-echo}
BACKEND_MODEL=${BACKEND_MODEL:-}       # the backend's own model name, e.g. qwen2.5:0.5b for Ollama
TRIAL_USD=${TRIAL_USD:-5}            # sponsor deposit that pays for trial tokens
ISSUER_PORT=${ISSUER_PORT:-8791}
NODE_PORT=${NODE_PORT:-8792}
STATE=${STATE:-$HOME/.seedstake}
cd "$(dirname "$0")/../py"
mkdir -p "$STATE"
S=(python3 -m seedstake --rpc "$RPC")
C=(--vault "$VAULT" --registry "$REGISTRY")
SPONSOR=$(python3 -c "import sys;from eth_account import Account;print(Account.from_key(open(sys.argv[1]).read().strip()).address)" "$ISSUER_KEY")

if [ ! -s "$STATE/issuer-keys.json" ]; then
  echo "== 1. issuer key (blind-signature RSA key registered in the vault)"
  "${S[@]}" --key-file "$ISSUER_KEY" api issuer-init "${C[@]}" --keys "$STATE/issuer-keys.json" --value 0.01
fi
echo "== 2. sponsor deposit for anonymous trials: $TRIAL_USD test USD from $SPONSOR"
"${S[@]}" --key-file "$ISSUER_KEY" api deposit "$TRIAL_USD" --mint "${C[@]}" --wallet "$STATE/sponsor-credits.json"

if [ ! -s "$STATE/node-registered" ]; then
  echo "== 3. register the inference node for $MODEL at $PUBLIC:$NODE_PORT"
  "${S[@]}" --key-file "$NODE_KEY" api register "${C[@]}" --model "$MODEL" --endpoint "$PUBLIC:$NODE_PORT" \
    --kem-file "$STATE/node-kem.json"
  date > "$STATE/node-registered"
fi

echo "== 4. start the issuer and the node (logs in $STATE/*.log)"
nohup "${S[@]}" api issuer "${C[@]}" --keys "$STATE/issuer-keys.json" --ledger "$STATE/issuer-ledger.json" \
  --host 0.0.0.0 --port "$ISSUER_PORT" --trial-account "$SPONSOR" > "$STATE/issuer.log" 2>&1 &
nohup "${S[@]}" --key-file "$NODE_KEY" api node "${C[@]}" --model "$MODEL" --backend "$BACKEND" \
  ${BACKEND_MODEL:+--backend-model "$BACKEND_MODEL"} \
  --kem-file "$STATE/node-kem.json" --spent "$STATE/node-spent.json" --host 0.0.0.0 --port "$NODE_PORT" \
  > "$STATE/node.log" 2>&1 &
sleep 4
curl -fsS "http://127.0.0.1:$ISSUER_PORT/keys" > /dev/null && echo "issuer up"
curl -fsS "http://127.0.0.1:$NODE_PORT/health" && echo
cat <<EOF

Add to web/config.json, then run python3 tools/build_site.py and publish:
  "issuer": "$PUBLIC:$ISSUER_PORT",
  "models": ["$MODEL"],
  "inferenceOrigins": ["$PUBLIC:$NODE_PORT"]

Browsers need these served over HTTPS if the site is on HTTPS (GitHub Pages is): put both ports behind a TLS
reverse proxy (Caddy: "reverse_proxy 127.0.0.1:$ISSUER_PORT") and use the https:// URLs above.
EOF
