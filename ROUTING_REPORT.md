# Seedstake routing report (Nym track)

Generated 2026-12-22 11:46 UTC · chain id 97 · RPC `data-seed-prebsc-1-s1.bnbchain.org:8545` · proxy `socks5h://127.0.0.1:1080`

## 1. Every outbound flow

| Component | Flow | Destination | Route | Clearnet exception: why | Enforced by |
|---|---|---|---|---|---|
| miner | Chain reads and transactions (JSON-RPC) | RPC provider | **nym** | – | SOCKS5 + tripwire |
| miner | .torrent download | Torrent host or BNB Greenfield | **nym** | – | SOCKS5 + tripwire |
| miner | HTTP tracker announce | Tracker | **nym** | Sealed miners do not announce at all. | SOCKS5 + tripwire |
| miner | UDP tracker, DHT, LSD, UPnP | Trackers, DHT nodes, router | **off** | SOCKS5 through the mixnet carries TCP only, so these are skipped or switched off instead of leaking. | Skipped in code; libtorrent settings |
| miner | Serving model data to the epoch's verifiers | 5 committee verifiers (they connect in) | **inbound** | Bulk data plane: hundreds of GB. Only the five verifiers who can open the sealed address ever connect. | Sealed endpoint |
| verifier | Chain reads, commits, reveals, settlement | RPC provider | **nym** | – | SOCKS5 + tripwire |
| verifier | .torrent download | Torrent host or BNB Greenfield | **nym** | – | SOCKS5 + tripwire |
| verifier | Timed probe of a miner (BitTorrent peer wire) | The miner being checked | **clearnet** | The timing test against relaying measures real latency, which a mixnet hides on purpose. The probe reaches only an address the verifier already holds. --probe-via-nym routes it too, without the timing test. | Declared exception (allow_direct), logged |
| verifier | Public report server | Readers (they connect in) | **inbound** | Reports name sealed slots only by commitment. | Report format, tested |
| relayer | Submitting users' signed calls | RPC provider | **nym** | – | SOCKS5 + tripwire (run with --nym) |
| downloader | Finding bounties and models | RPC provider | **nym** | – | SOCKS5 + tripwire |
| downloader | .torrent download and tracker announces | Torrent host, Greenfield, trackers | **nym** | – | SOCKS5 + tripwire |
| downloader | Model data from peers | Public seeders | **nym** | Slow for large models over the 5-hop mixnet; run inside NymVPN's fast mode to trade some anonymity for speed. | libtorrent SOCKS5 proxy, proxy_peer_connections, anonymous mode, DHT off |
| web app | Page load (HTML, JS, fonts) | Site host | **clearnet** | A page has to come from somewhere. No third-party CDN, fonts or analytics; open it from IPFS or a local copy if the host must not see you. | CSP: same-origin only |
| web app | Nym bootstrap (directory and entry gateway) | Nym infrastructure | **clearnet** | This is how a browser enters the mixnet. It reveals only that you use Nym. | By design |
| web app | Chain reads | RPC provider | **nym** | – | mix-fetch 3; CSP blocks direct RPC; JS request guard |
| web app | Writes (EIP-712 signed requests) | Relayer | **nym** | The wallet signs offline; the relayer pays gas, so your address sends no transaction. | mix-fetch 3; CSP; JS request guard |
| web app | The wallet extension's own traffic | Wallet provider | **clearnet** | Outside any page's control. The app only asks the wallet for offline signatures; run the browser in NymVPN to cover the extension too. | Documented |
| web app | Exit-IP check in the Nym panel | IP echo service | **both** | Asks once directly and once through Nym, to show the difference. | On request only |
| private API client | Token key and trial challenge (issuer GET /keys, GET /trial) | Token issuer | **nym** | – | SOCKS5 + tripwire (run with --nym) |
| private API client | Blinded tokens: trial (proof of work) or purchase (POST /trial, /issue) | Token issuer | **nym** | The issuer signs blinded serials, so it cannot link a token to the request it later pays for. | SOCKS5 + tripwire (run with --nym) |
| private API client | Node list and key hashes (registry reads) | RPC provider | **nym** | – | SOCKS5 + tripwire (run with --nym) |
| private API client | Node ML-KEM key (GET /v1/key), checked against the on-chain hash | Inference node | **nym** | – | SOCKS5 + tripwire (run with --nym) |
| private API client | Sealed request and reply (POST /v1/private) | Inference node | **nym** | Sealed to the node with ML-KEM-768; the reply comes back under a one-time key. | SOCKS5 + tripwire (run with --nym) |
| try page | Trial tokens, node keys and sealed requests | Issuer, RPC, inference node | **nym** | – | mix-fetch 3 (smolmix); CSP; JS request guard |
| inference node | Local model backend | 127.0.0.1 model server | **local** | Loopback only: the prompt is opened on the node and handed to a model on the same machine. | Backend URL must be loopback in production |
| index | Probing public swarms | Public peers, trackers | **nym** | – | SOCKS5 + tripwire (run with --nym) |
| all CLI | Nym SOCKS5 client to the mixnet | Nym entry gateway | **clearnet** | The client's own connection into the mixnet. | By design |

Observed in real runs (run-ledger.json):

| Kind | Routes |
|---|---|
| http | nym: 3 |
| rpc | nym: 82 |

## 2. Source IP seen by an echo service

| Service | Without the mixnet | Through Nym | Different |
|---|---|---|---|
| api.ipify.org | `43.133.x.x` | `185.100.84.205` | yes |
| icanhazip.com | `43.133.x.x` | `2a06:1700:0:4d::18` | yes |

The direct address is masked; the Nym address is a public exit gateway.

## 3. Bypass detection

| Check | Result |
|---|---|
| Direct HTTP request that ignores the proxy (negative control) | **CAUGHT** |
| Local DNS lookup (would reveal the destination to the resolver) | **CAUGHT** |
| Raw TCP connect to 1.1.1.1:443 | **CAUGHT** |
| UDP datagram to 8.8.8.8:53 | **CAUGHT** |
| The same request through the proxy | **PASS** |
| Tripwire ledger: blocked attempts / direct connections | **4 / 0** |
| Proxy down: RPC call fails instead of going direct | **PASS** |

The tripwire (`seedstake.net.arm_tripwire`, on whenever `--nym` is set) refuses any TCP connect, UDP send or DNS lookup that is not addressed to the proxy. In the browser the same job is done by a Content Security Policy and a request guard in the app.

## 4. Latency with and without the mixnet

| Flow | Direct median / p90 (ms) | Through Nym median / p90 (ms) | Overhead |
|---|---|---|---|
| eth_blockNumber (RPC) | 330 / 349 | 4597 / 5149 | 13.9× |
| eth_getBlockByNumber latest (RPC) | 335 / 388 | 3852 / 4251 | 11.5× |
| Hub read: nextBountyId (eth_call) | 337 / 363 | 4039 / 6294 | 12.0× |
| IP echo (HTTPS) | 84 / 90 | 1862 / 2023 | 22.2× |
| Issuer: token key (GET /keys) | 310 / 547 | 4746 / 4803 | 15.3× |
| Inference node: ML-KEM key (GET /v1/key) | 4 / 7 | 1622 / 3528 | 405.5× |

## 5. Transactions sent through Nym

- [0x7e34098c717a8309bff5708abcb798cec5a0e5e74d2fe192e937354841e30d3f](https://testnet.bscscan.com/tx/0x7e34098c717a8309bff5708abcb798cec5a0e5e74d2fe192e937354841e30d3f)
- [0x3c10990884e5e67d2a2cd84aa45b4fa3e42a1f0ada411ef81391fb8f6756fd93](https://testnet.bscscan.com/tx/0x3c10990884e5e67d2a2cd84aa45b4fa3e42a1f0ada411ef81391fb8f6756fd93)
- [0xec5503ee4964aceed3c1bbce16f2926928a55343025f01e58a627a845d0059df](https://testnet.bscscan.com/tx/0xec5503ee4964aceed3c1bbce16f2926928a55343025f01e58a627a845d0059df)
- [0x795eb8c2c11090efa38755875c9c207d84fa59d62f8b8d837d028f46d4d55e02](https://testnet.bscscan.com/tx/0x795eb8c2c11090efa38755875c9c207d84fa59d62f8b8d837d028f46d4d55e02)

## 6. Private inference, end to end through Nym

Issuer `issuer.43.133.140.70.nip.io`, model `Qwen2.5-0.5B-Instruct`. The tripwire was armed for the whole flow.

| Step | Result |
|---|---|
| Anonymous trial tokens (proof of work, blind signatures) | 3 in 10471 ms |
| Nodes whose ML-KEM key matched the on-chain hash | 1 |
| Sealed question answered | yes, 204 characters in 32232 ms |
| Connections through Nym / direct / blocked | 30 / 0 / 0 |
| Verdict | **PASS** |

> A mixnet is a complex architecture with many interconnected layers, which can hide its design and functionality behind a series of layers, making it difficult t
