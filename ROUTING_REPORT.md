# Seedstake routing report (Nym track)

Generated 2026-12-21 08:33 UTC · chain id 97 · RPC `data-seed-prebsc-1-s1.bnbchain.org:8545` · proxy `socks5h://127.0.0.1:1080`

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
| web app | Chain reads | RPC provider | **nym** | – | mixFetch; CSP blocks direct RPC; JS tripwire |
| web app | Writes (EIP-712 signed requests) | Relayer | **nym** | The wallet signs offline; the relayer pays gas, so your address sends no transaction. | mixFetch; CSP; JS tripwire |
| web app | The wallet extension's own traffic | Wallet provider | **clearnet** | Outside any page's control. The app only asks the wallet for offline signatures; run the browser in NymVPN to cover the extension too. | Documented |
| web app | Exit-IP check in the Nym panel | IP echo service | **both** | Asks once directly and once through Nym, to show the difference. | On request only |
| index | Probing public swarms | Public peers, trackers | **nym** | – | SOCKS5 + tripwire (run with --nym) |
| all CLI | Nym SOCKS5 client to the mixnet | Nym entry gateway | **clearnet** | The client's own connection into the mixnet. | By design |

Observed in real runs (run-ledger.json):

| Kind | Routes |
|---|---|
| http | nym: 1 |
| rpc | nym: 79 |

## 2. Source IP seen by an echo service

| Service | Without the mixnet | Through Nym | Different |
|---|---|---|---|
| api.ipify.org | `43.133.x.x` | `43.133.140.70` | **no** |
| icanhazip.com | `43.133.x.x` | `43.133.140.70` | **no** |

The direct address is masked; the Nym address is a public exit gateway.

## 3. Bypass detection

| Check | Result |
|---|---|
| Direct HTTP request that ignores the proxy (negative control) | **CAUGHT** |
| Local DNS lookup (would reveal the destination to the resolver) | **CAUGHT** |
| The same request through the proxy | **PASS** |
| Tripwire ledger: blocked attempts / direct connections | **2 / 0** |
| Proxy down: RPC call fails instead of going direct | **PASS** |

The tripwire (`seedstake.net.arm_tripwire`, on whenever `--nym` is set) refuses any TCP connect, UDP send or DNS lookup that is not addressed to the proxy. In the browser the same job is done by a Content Security Policy and a request guard in the app.

## 4. Latency with and without the mixnet

| Flow | Direct median / p90 (ms) | Through Nym median / p90 (ms) | Overhead |
|---|---|---|---|
| eth_blockNumber (RPC) | 322 / 358 | 4065 / 5283 | 12.6× |
| eth_getBlockByNumber latest (RPC) | 322 / 329 | 3454 / 3631 | 10.7× |
| Hub read: nextBountyId (eth_call) | 328 / 334 | 3876 / 3932 | 11.8× |
| Hub logs: Settled events (eth_getLogs) | – / – | – / – | – |
| IP echo (HTTPS) | 75 / 77 | 2487 / 2559 | 33.2× |

## 5. Transactions sent through Nym

- [0x9a07f6baf57c1c811242742bd81d59d5776f4ac73407d9d69a49c732a9f0ee49](https://testnet.bscscan.com/tx/0x9a07f6baf57c1c811242742bd81d59d5776f4ac73407d9d69a49c732a9f0ee49)
- [0x7de10c0afbf2d90de5b001cb28d455d7bbc53c4303aab7b326538f3a39d9824b](https://testnet.bscscan.com/tx/0x7de10c0afbf2d90de5b001cb28d455d7bbc53c4303aab7b326538f3a39d9824b)
- [0x392cebfdad3c6fb73f0aff586b952136f746fb14f189e7c21a72c1a7fcebaf42](https://testnet.bscscan.com/tx/0x392cebfdad3c6fb73f0aff586b952136f746fb14f189e7c21a72c1a7fcebaf42)
- [0x53f8b667a12ecd594a1e1341db3f05c6493b290629a6281b0af5bff3a4c4c127](https://testnet.bscscan.com/tx/0x53f8b667a12ecd594a1e1341db3f05c6493b290629a6281b0af5bff3a4c4c127)
