"""Every outbound network flow in Seedstake, and how it is routed.

This is the single source for the routing report (tools/nym_evidence.py) and the website's /routing/ page.
Routes: "nym" = through the Nym mixnet; "clearnet" = a declared exception, with the reason; "off" = the flow
is disabled in private mode; "inbound" = someone else connects to us (listed for completeness); "local" = loopback only.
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
     "", "", "mix-fetch 3; CSP blocks direct RPC; JS request guard"),
    ("web app", "Writes (EIP-712 signed requests)", "Relayer", "nym",
     "The wallet signs offline; the relayer pays gas, so your address sends no transaction.",
     "钱包离线签名；中继付 gas，你的地址不发交易。", "mix-fetch 3; CSP; JS request guard"),
    ("web app", "The wallet extension's own traffic", "Wallet provider", "clearnet",
     "Outside any page's control. The app only asks the wallet for offline signatures; run the browser in NymVPN "
     "to cover the extension too.",
     "任何网页都管不到。应用只请求钱包离线签名；想连钱包插件一起保护，就在 NymVPN 里运行浏览器。", "Documented"),
    ("web app", "Exit-IP check in the Nym panel", "IP echo service", "both",
     "Asks once directly and once through Nym, to show the difference.", "直连问一次、经 Nym 问一次，用来对比。", "On request only"),
    ("private API client", "Token key and trial challenge (issuer GET /keys, GET /trial)", "Token issuer", "nym",
     "", "", "SOCKS5 + tripwire (run with --nym)"),
    ("private API client", "Blinded tokens: trial (proof of work) or purchase (POST /trial, /issue)", "Token issuer", "nym",
     "The issuer signs blinded serials, so it cannot link a token to the request it later pays for.",
     "签发方签的是盲化序列号，之后认不出哪张券付了哪次请求。", "SOCKS5 + tripwire (run with --nym)"),
    ("private API client", "Node list and key hashes (registry reads)", "RPC provider", "nym",
     "", "", "SOCKS5 + tripwire (run with --nym)"),
    ("private API client", "Node ML-KEM key (GET /v1/key), checked against the on-chain hash", "Inference node", "nym",
     "", "", "SOCKS5 + tripwire (run with --nym)"),
    ("private API client", "Sealed request and reply (POST /v1/private)", "Inference node", "nym",
     "Sealed to the node with ML-KEM-768; the reply comes back under a one-time key.",
     "用 ML-KEM-768 只加密给这个节点；回答用一次性密钥返回。", "SOCKS5 + tripwire (run with --nym)"),
    ("try page", "Trial tokens, node keys and sealed requests", "Issuer, RPC, inference node", "nym",
     "", "", "mix-fetch 3 (smolmix); CSP; JS request guard"),
    ("inference node", "Local model backend", "127.0.0.1 model server", "local",
     "Loopback only: the prompt is opened on the node and handed to a model on the same machine.",
     "只走本机回环：问题在节点上解开，交给同一台机器上的模型。", "Backend URL must be loopback in production"),
    ("index", "Probing public swarms", "Public peers, trackers", "nym",
     "", "", "SOCKS5 + tripwire (run with --nym)"),
    ("all CLI", "Nym SOCKS5 client to the mixnet", "Nym entry gateway", "clearnet",
     "The client's own connection into the mixnet.", "客户端自己进入混淆网络的连接。", "By design"),
]


# Chinese names for the website's routing page (the report itself stays in English)
ZH = {
    # components
    "all CLI": "所有命令行", "downloader": "下载器", "index": "可用性指数", "inference node": "推理节点", "miner": "矿工",
    "private API client": "私密调用客户端", "relayer": "中继", "try page": "试用页", "verifier": "验证节点", "web app": "网页应用",
    # flows
    "Chain reads and transactions (JSON-RPC)": "链上读取和交易（JSON-RPC）", ".torrent download": "下载 .torrent 文件",
    "HTTP tracker announce": "HTTP tracker 通告", "UDP tracker, DHT, LSD, UPnP": "UDP tracker、DHT、LSD、UPnP",
    "Serving model data to the epoch's verifiers": "向当期验证节点提供模型数据",
    "Chain reads, commits, reveals, settlement": "链上读取、提交、揭示、结算",
    "Timed probe of a miner (BitTorrent peer wire)": "对矿工的计时抽查（BitTorrent 协议）",
    "Public report server": "公开报告服务", "Submitting users' signed calls": "提交用户签好的请求",
    "Finding bounties and models": "查找悬赏和模型", ".torrent download and tracker announces": "下载 .torrent 和 tracker 通告",
    "Model data from peers": "从节点下载模型数据", "Page load (HTML, JS, fonts)": "页面加载（HTML、JS、字体）",
    "Nym bootstrap (directory and entry gateway)": "进入 Nym（目录和入口网关）", "Chain reads": "链上读取",
    "Writes (EIP-712 signed requests)": "写入（EIP-712 签名请求）", "The wallet extension's own traffic": "钱包插件自己的流量",
    "Exit-IP check in the Nym panel": "Nym 面板里的出口 IP 检查",
    "Token key and trial challenge (issuer GET /keys, GET /trial)": "券公钥和试用题目（签发方 GET /keys、GET /trial）",
    "Blinded tokens: trial (proof of work) or purchase (POST /trial, /issue)": "盲化券：试用（工作量证明）或购买（POST /trial、/issue）",
    "Node list and key hashes (registry reads)": "节点列表和公钥哈希（读取登记合约）",
    "Node ML-KEM key (GET /v1/key), checked against the on-chain hash": "节点 ML-KEM 公钥（GET /v1/key），对照链上哈希核对",
    "Sealed request and reply (POST /v1/private)": "加密请求和回答（POST /v1/private）",
    "Trial tokens, node keys and sealed requests": "试用券、节点公钥和加密请求", "Local model backend": "本机模型后端",
    "Probing public swarms": "探测公开种子群", "Nym SOCKS5 client to the mixnet": "Nym SOCKS5 客户端进入混淆网络",
    # destinations
    "RPC provider": "RPC 服务商", "Torrent host or BNB Greenfield": "种子托管方或 BNB Greenfield", "Tracker": "Tracker",
    "Trackers, DHT nodes, router": "Tracker、DHT 节点、路由器", "5 committee verifiers (they connect in)": "5 个委员会验证节点（对方连进来）",
    "The miner being checked": "被抽查的矿工", "Readers (they connect in)": "读者（对方连进来）",
    "Torrent host, Greenfield, trackers": "种子托管方、Greenfield、tracker", "Public seeders": "公开做种者", "Site host": "网站托管方",
    "Nym infrastructure": "Nym 基础设施", "Relayer": "中继", "Wallet provider": "钱包服务商", "IP echo service": "IP 回显服务",
    "Token issuer": "券签发方", "Inference node": "推理节点", "Issuer, RPC, inference node": "签发方、RPC、推理节点",
    "127.0.0.1 model server": "127.0.0.1 上的模型服务", "Public peers, trackers": "公开节点、tracker", "Nym entry gateway": "Nym 入口网关",
}


def as_dicts():
    keys = ("component", "flow", "destination", "route", "reason_en", "reason_zh", "enforced")
    out = []
    for f in FLOWS:
        d = dict(zip(keys, f))
        d.update(component_zh=ZH.get(f[0], f[0]), flow_zh=ZH.get(f[1], f[1]), destination_zh=ZH.get(f[2], f[2]))
        out.append(d)
    return out
