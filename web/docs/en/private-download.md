# Private download

Who downloads which model is often more sensitive than who seeds it: it shows what a company is fine-tuning or what a researcher is studying. A normal BitTorrent client shows your IP to every tracker, DHT node and peer in the swarm, and model hubs often ask for your name and email before you can download. `seedstake get` downloads a model without telling anyone which model you are getting.

## Use it

```bash
# a bounty's model: the .torrent is fetched and checked against the chain, public miners are added as peers
python -m seedstake --nym socks5h://127.0.0.1:1080 get 3 --dir ./models

# any .torrent, by file or URL (https:// or BNB Greenfield gnfd://)
python -m seedstake --nym socks5h://127.0.0.1:1080 get gnfd://seedstake/Qwen2.5-0.5B-Instruct.torrent --dir ./models
```

Without `--nym` the command refuses to start. `--allow-clearnet` downloads in the open instead.

## What private mode does

| | |
|---|---|
| Finding the bounty, the `.torrent`, tracker announces | Through Nym |
| Every connection to a peer | Through Nym (`proxy_peer_connections`); seeders see a Nym exit |
| DHT, local discovery, UPnP, NAT-PMP, uTP | Off: they would leak around a SOCKS5 proxy |
| UDP trackers | Dropped: the mixnet's SOCKS5 path carries TCP only |
| Incoming connections | Not accepted |
| Client fingerprint | `anonymous_mode` strips identifying details |
| Data integrity | Every piece is checked against the torrent's hashes; for a bounty the torrent itself is checked against the chain |

If the Nym client is down, nothing downloads: the client does not fall back to direct connections. The automated tests check this.

## Speed

Large files over the five-hop mixnet are slow. Running the command inside NymVPN's fast mode trades some anonymity for speed. The routing report lists this flow and its latency.

## Who can see what

| Observer | Sees | Does not see |
|---|---|---|
| Trackers, peers, torrent host | A Nym exit asking for this model | Your IP |
| The RPC provider | Reads of a bounty, from a Nym exit | Your IP |
| Your network provider | That you use Nym | Which model you download |
