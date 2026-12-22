# Private inference

Use open models through an API without anyone being able to tie a prompt to you. What you ask an AI (health, legal questions, company code, trading ideas) is usually more sensitive than which model you downloaded, and a normal API provider sees both who you are and what you asked.

## Four layers

| Layer | Hides | How |
|---|---|---|
| Network | Who is asking (your IP) | Every request goes through Nym, fail-closed |
| Payment | Which wallet paid for which request | Deposit once, then spend anonymous tokens (blind signatures) |
| Profiling | Which requests come from the same person | No accounts; a fresh token and reply key per request, sent to a randomly chosen node |
| Transport | The prompt and answer on the way | ML-KEM-768 + HKDF-SHA256 + AES-256-GCM to the chosen node; safe against harvest-now, decrypt-later |

**Not hidden:** the node that answers sees that one prompt in the clear. Hiding it from the node too needs confidential-computing hardware with remote attestation. Nodes can register an attestation hash and `--require-tee` only uses those; this is the planned path, not part of the current version.

## How a token stays anonymous

1. You deposit stablecoin into the `CreditVault` (the web app does it through the relayer, so your wallet sends no transaction).
2. Your client makes random token serials, **blinds** them and asks the issuer to sign. The issuer checks your deposit and signs without seeing the serials.
3. Your client unblinds the signatures. Each token is now a valid signature on a serial the issuer has never seen.
4. Each request carries one token. The node checks the signature, refuses a serial it has seen, and later redeems the tokens on chain. The vault verifies the RSA signature with the modexp precompile and marks each serial spent.

The issuer knows who deposited and how many tokens they bought. It cannot tell which token was spent where, even with unlimited computing power, because blinding is information-theoretically hiding. A future quantum computer could forge tokens of an old key (keys are short-lived for that reason) but could not link spent tokens to buyers.

## Try it in the browser

The [try page](../try/) does everything in the browser: a proof of work of a few seconds buys three anonymous trial tokens (no wallet, no identity), the question is sealed with ML-KEM-768 to a random node, sent through Nym's mixFetch, and the answer is decrypted locally. The page shows who saw what for each request. Configure it with `issuer`, `registry`, `vault` and `models` in `config.json`.

Nodes publish their ML-KEM key at `GET /v1/key`; clients check it against the hash registered on chain, so no event-log scan is needed.

## Use it

```bash
export SEEDSTAKE_VAULT=0x… SEEDSTAKE_REGISTRY=0x…
N="--nym socks5h://127.0.0.1:1080"

python -m seedstake $N --key-file me.key api deposit 1                      # 1 USD of credit
python -m seedstake $N --key-file me.key api buy --issuer https://issuer.example --count 100
python -m seedstake $N api trial --issuer https://issuer.example                  # or: free trial tokens, no wallet
python -m seedstake $N api ask --model Qwen2.5-0.5B-Instruct "Explain BNB Greenfield in one paragraph"

# an OpenAI-compatible endpoint on your machine: point any app at http://127.0.0.1:8000/v1
python -m seedstake $N api proxy --model Qwen2.5-0.5B-Instruct
```

## Run a node

```bash
# serve a local model server (for example llama.cpp's OpenAI-compatible server) and register on chain
python -m seedstake $N --key-file node.key api register --model Qwen2.5-0.5B-Instruct --endpoint https://node.example
python -m seedstake $N --key-file node.key api node --model Qwen2.5-0.5B-Instruct \
  --backend http://127.0.0.1:8081/v1/chat/completions --host 0.0.0.0
```

Nodes stake 100 USDT in the `InferenceRegistry` and publish an ML-KEM key. Tokens are redeemed every hour by default (`--redeem-every`). Requests are not streamed, because the mixnet adds a few seconds per call.

## Who can see what

| Observer | Sees | Does not see |
|---|---|---|
| The chain | Deposits by wallet; total redeemed by each node | Which deposit paid for which request |
| The issuer | Who deposited and how many tokens they bought | Where tokens were spent; prompts |
| Nym exit, gateways | Ciphertext | Your IP and the content |
| The answering node | That one prompt | Who sent it; your other prompts |

## Run the issuer

```bash
python -m seedstake --key-file admin.key api issuer-init --value 0.01 --days 30   # registers a key on the vault
python -m seedstake $N api issuer --host 0.0.0.0 --port 8791 \
  --trial-account 0xSponsor --trial-count 3 --trial-bits 22     # optional anonymous trial, paid from 0xSponsor's deposit
```

The issuer keeps only totals per account, never blinded values or serials.
