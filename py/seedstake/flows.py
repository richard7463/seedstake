"""Every outbound network flow in Seedstake, and how it is routed.

This is the single source for the routing report (tools/nym_evidence.py) and the website's /routing/ page.
Routes: "nym" = through the Nym mixnet; "clearnet" = a declared exception, with the reason; "off" = the flow
is disabled in private mode; "inbound" = someone else connects to us (listed for completeness).
"""

FLOWS = [
    # component, flow, destination, route, reason (en, zh), enforced by
    ("miner", "Chain reads and transactions (JSON-RPC)", "RPC provider", "nym",
     "", "", "SOCKS5 + tripwire"),
    ("miner", ".torrent download", "Torrent host or BNB Greenfield", "nym",
     "", "", "SOCKS5 + tripwire"),
    ("miner", "HTTP tracker announce", "Tracker", "nym",
     "Sealed miners do not announce at all.", "加密做种的矿工根本不公告。", "SOCKS5 + tripwire"),
    ("miner", "UDP tracker, DHT, LSD, UPnP", "Trackers, DHT nodes, router", "off",
     "SOCKS5 through the mixnet carries TCP only, so these are skipped or switched off instead of leaking.",
     "混淆网络的 SOCKS5 只走 TCP，所以这些直接跳过或关闭，而不是漏到明网。", "Skipped in code; libtorrent settings"),
    ("miner", "Serving model data to the epoch's verifiers", "5 committee verifiers (they connect in)", "inbound",
     "Bulk data plane: hundreds of GB. Only the five verifiers who can open the sealed address ever connect.",
     "数据面：几百 GB。只有能解开加密地址的 5 个验证节点会连进来。", "Sealed endpoint"),
    ("verifier", "Chain reads, commits, reveals, settlement", "RPC provider", "nym",
     "", "", "SOCKS5 + tripwire"),
    ("verifier", ".torrent download", "Torrent host or BNB Greenfield", "nym",
     "", "", "SOCKS5 + tripwire"),
    ("verifier", "Timed probe of a miner (BitTorrent peer wire)", "The miner being checked", "clearnet",
     "The timing test against relaying measures real latency, which a mixnet hides on purpose. The probe reaches "
     "only an address the verifier already holds. --probe-via-nym routes it too, without the timing test.",
     "防转取的计时测试要测真实延迟，而混淆网络会故意打乱延迟。抽查只连验证节点本来就知道的地址。加 --probe-via-nym 也可以走 Nym，但不做计时。",
     "Declared exception (allow_direct), logged"),
    ("verifier", "Public report server", "Readers (they connect in)", "inbound",
     "Reports name sealed slots only by commitment.", "报告里加密席位只写承诺。", "Report format, tested"),
    ("relayer", "Submitting users' signed calls", "RPC provider", "nym",
     "", "", "SOCKS5 + tripwire (run with --nym)"),
    ("downloader", "Finding bounties and models", "RPC provider", "nym",
     "", "", "SOCKS5 + tripwire"),
    ("downloader", ".torrent download and tracker announces", "Torrent host, Greenfield, trackers", "nym",
     "", "", "SOCKS5 + tripwire"),
    ("downloader", "Model data from peers", "Public seeders", "nym",
     "Slow for large models over the 5-hop mixnet; run inside NymVPN's fast mode to trade some anonymity for speed.",
     "大模型走 5 跳混淆网络会很慢；想快可以在 NymVPN 快速模式里运行，用一部分匿名性换速度。",
     "libtorrent SOCKS5 proxy, proxy_peer_connections, anonymous mode, DHT off"),
    ("web app", "Page load (HTML, JS, fonts)", "Site host", "clearnet",
     "A page has to come from somewhere. No third-party CDN, fonts or analytics; open it from IPFS or a local copy "
     "if the host must not see you.",
     "页面总得从某处加载。没有第三方 CDN、字体或统计；如果不想让托管方看到你，从 IPFS 或本地副本打开。", "CSP: same-origin only"),
    ("web app", "Nym bootstrap (directory and entry gateway)", "Nym infrastructure", "clearnet",
     "This is how a browser enters the mixnet. It reveals only that you use Nym.", "这是浏览器进入混淆网络的方式，只暴露你在用 Nym。",
     "By design"),
    ("web app", "Chain reads", "RPC provider", "nym",
     "", "", "mixFetch; CSP blocks direct RPC; JS tripwire"),
    ("web app", "Writes (EIP-712 signed requests)", "Relayer", "nym",
     "The wallet signs offline; the relayer pays gas, so your address sends no transaction.",
     "钱包离线签名；中继付 gas，你的地址不发交易。", "mixFetch; CSP; JS tripwire"),
    ("web app", "The wallet extension's own traffic", "Wallet provider", "clearnet",
     "Outside any page's control. The app only asks the wallet for offline signatures; run the browser in NymVPN "
     "to cover the extension too.",
     "任何网页都管不到。应用只请求钱包离线签名；想连钱包插件一起保护，就在 NymVPN 里运行浏览器。", "Documented"),
    ("web app", "Exit-IP check in the Nym panel", "IP echo service", "both",
     "Asks once directly and once through Nym, to show the difference.", "直连问一次、经 Nym 问一次，用来对比。", "On request only"),
    ("index", "Probing public swarms", "Public peers, trackers", "nym",
     "", "", "SOCKS5 + tripwire (run with --nym)"),
    ("all CLI", "Nym SOCKS5 client to the mixnet", "Nym entry gateway", "clearnet",
     "The client's own connection into the mixnet.", "客户端自己进入混淆网络的连接。", "By design"),
]


def as_dicts():
    keys = ("component", "flow", "destination", "route", "reason_en", "reason_zh", "enforced")
    return [dict(zip(keys, f)) for f in FLOWS]
