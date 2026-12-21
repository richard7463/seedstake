// English for the dApp. The app renders Chinese; when English is on, every text node and the
// placeholder / aria-label / title attributes are translated in place, and a MutationObserver keeps
// translating whatever the app renders later (lists, the detail drawer, toasts, tooltips).
// Translation: exact phrase -> number patterns -> phrases inside the string -> punctuation.

const P = [
  // whole sentences and labels
  ["每个格子是一份副本保了一期：蓝色是验证通过、已经付钱，粉色是没通过。", "Each cell is one copy kept for one epoch: blue passed and was paid, pink failed."],
  ["个席位空着，任何人都可以押金接单。", " open slots: anyone can take one by posting a stake. "],
  ["所有席位都有人了。", "Every slot is taken."],
  ["还没有人挂保种悬赏", "No bounties yet"],
  ["挂出第一个：选一个开源模型的种子，定好要几份副本、保多久、出多少钱。", "Post the first one: pick an open model's torrent, choose how many copies, for how long, and for how much."],
  ["正在读取链上悬赏…", "Reading bounties from the chain…"],
  ["读取链上悬赏…", "Reading bounties from the chain…"],
  ["份副本正在保住", "copies are keeping"],
  ["个模型", "models alive"],
  ["锁定的悬赏（USDT）", "Bounties locked (USDT)"],
  ["保种格（席位 × 周期）", "Replica grid (slots × epochs)"],
  ["这个分类下没有悬赏。", "No bounties in this filter."],
  ["挂一个悬赏，开源模型就多了几份不依赖单一平台的副本。", "Each bounty gives an open model more copies that depend on no single platform."],
  ["挂第一个悬赏", "Post the first bounty"],
  ["读不到链上数据", "Can't read the chain"],
  ["连不上这条链", "Can't reach this chain"],
  ["检查网络，或者 config.json 里的 rpc 和 hub 地址。", "Check the network, or the rpc and hub addresses in config.json."],
  ["检查 config.json 里的 rpc 和 hub 地址。", "Check the rpc and hub addresses in config.json."],
  ["初始化失败", "Failed to start"],
  ["连接失败", "Connection failed"],
  ["连接中…", "Connecting…"],
  ["按状态筛选", "Filter by status"],
  ["悬赏列表", "Bounty list"],
  ["悬赏详情", "Bounty details"],
  ["悬赏预览", "Bounty preview"],
  ["主导航", "Main navigation"],
  ["Seedstake 首页", "Seedstake home"],
  ["Nym 隐私路由", "Nym privacy routing"],
  ["USDT 每席每期", "USDT / slot / epoch"],
  ["USDT 剩余", "USDT left"],
  ["v2，块级抽查", "v2, block-level checks"],
  ["v1，无存储证明", "v1, no storage proofs"],
  ["v1 种子只能整片抽查，没有链上存储证明", "v1 torrents can only be checked piece by piece and have no on-chain storage proofs"],
  ["委员会正在抽查各席位，", "The committee is probing the slots, "],
  ["。之后有 ", ". Then "],
  ["提交加密结果、", "to commit sealed results and "],
  ["提交加密结果，再 ", "to commit sealed results, then "],
  ["统一揭示。", "to reveal them."],
  [" 揭示", " to reveal"],
  ["抽查和揭示都结束了，点下面的“结算本期”就会按委员会结果付钱并抽下一期的委员会。", "Probing and reveals are over: Settle epoch pays out by the committee's results and draws the next committee."],
  ["你在这个悬赏里有一个席位，结果在“矿工”页。", "You hold a slot in this bounty; results are on the Miner page."],
  ["审核员确认许可证允许再分发后开放席位。", "Slots open once a curator confirms the license allows redistribution."],
  ["平摊到剩下的", "Spread over"],
  ["，给没人保的模型加价", ", to raise the price for a model nobody keeps"],
  ["地址已加密，只有本期委员会能解开", "Address sealed: only this epoch's committee can open it"],
  ["地址已加密", "Address sealed"],
  ["空席，可以接单", "Open slot, available"],
  ["随机抽出的 5 个验证节点", "5 randomly drawn verifiers"],
  ["本期委员会", "This epoch's committee"],
  ["本期进度", "This epoch"],
  ["本期作废（揭示人数不足）", "epoch void (too few reveals)"],
  ["本期在保", "live this epoch"],
  ["验证通过才付", "paid only if verified"],
  ["通过，已付", "passed, paid"],
  ["通过已付", "Passed, paid"],
  ["已排期", "Scheduled"],
  ["未通过", "Failed"],
  ["作废", "Void"],
  ["空席", "Open slot"],
  ["无人", "empty"],
  ["有证明的失败", "failed with proof"],
  ["退出中", "leaving"],
  ["单个文件：", "Single file: "],
  ["单个文件", "Single file"],
  ["进行中", "Active"],
  ["等审核", "Pending review"],
  ["已拒绝", "Rejected"],
  ["已结束", "Ended"],
  ["结算本期", "Settle epoch"],
  ["撤回悬赏", "Withdraw bounty"],
  ["席位已满", "All slots taken"],
  ["去矿工页", "Go to Miner page"],
  ["追加悬赏", "Top up"],
  ["追加金额", "Top-up amount"],
  ["追加", "Top up"],
  ["每席每期", "Per slot per epoch"],
  ["扣 10% 协议费", "minus the 10% protocol fee"],
  ["每席押金", "Stake per slot"],
  ["剩余资金", "Funds left"],
  ["每期长度", "Epoch length"],
  ["种子地址", "Torrent URL"],
  ["文件根", "File root"],
  ["发起人", "Sponsor"],
  ["条款", "Terms"],
  ["保种格", "Replica grid"],
  ["席有人", "slots taken"],
  ["关闭", "Close"],
  ["现在", "now"],
  ["抽查 ", "Probing "],
  ["提交结果 ", "Commit "],
  ["揭示 ", "Reveal "],
  ["开始", "started"],
  // create
  ["给一个模型挂保种悬赏", "Post a seeding bounty for a model"],
  ["你出钱，矿工押金接单、按期做种；每期结束由随机抽出的验证节点抽查数据，只有通过的副本拿钱，没花完的钱最后退给你。", "You fund it; miners post a stake and keep seeding; each epoch randomly drawn verifiers check the data. Only copies that pass get paid, and what is left comes back to you."],
  ["选择种子文件", "Choose the torrent file"],
  ["把 .torrent 拖到这里，或点这里选择", "Drop a .torrent here, or click to choose"],
  ["文件只在你的浏览器里读取，用来算出 infohash 和内容承诺，不会上传。", "The file is read only in your browser, to compute the infohash and content commitment. Nothing is uploaded."],
  ["点这里换一个文件", "Click to choose another file"],
  ["保护范围", "What to protect"],
  ["保整个种子，还是只保其中一个文件", "The whole torrent, or just one file in it"],
  ["整个种子（", "Whole torrent ("],
  ["整个种子", "Whole torrent"],
  ["只保：", "Only: "],
  ["只保一个文件时，矿工可以做任何包含这个文件的种子（原仓库、镜像都行），一份悬赏覆盖所有版本。", "When protecting one file, miners may seed any torrent that contains it (the original repo or any mirror), so one bounty covers every copy."],
  ["种子下载地址", "Torrent URL"],
  ["验证节点从这里下载 .torrent 再去抽查，地址要长期可访问。", "Verifiers download the .torrent from here before probing; keep it reachable."],
  ["副本和周期", "Copies and epochs"],
  ["副本数", "Copies"],
  ["周期数", "Epochs"],
  ["悬赏金额", "Bounty amount"],
  ["总额", "Total"],
  ["平均分到每份副本的每一期。之后随时可以追加，加的钱分到剩下的周期。", "Split evenly across every copy and epoch. You can top up any time; top-ups go to the remaining epochs."],
  ["你将锁定", "You will lock"],
  ["填好副本数、周期数和金额后这里显示预览。", "Fill in copies, epochs and amount to see a preview."],
  ["格。每格是一份副本保一期，验证通过才付：", " cells. Each cell is one copy kept for one epoch, paid only if verified: "],
  [" USDT，矿工到手 ", " USDT, miner nets "],
  ["（只画出前 60 期）", " (first 60 epochs shown)"],
  ["一共保 ", "Kept for "],
  ["。每期结束后另有提交和揭示窗口，结算会晚一点。", ". Each epoch ends with commit and reveal windows, so settlement comes a little later."],
  ["矿工每席每期到手", "Miner nets per slot per epoch"],
  ["协议费（全部通过时）", "Protocol fee (if all pass)"],
  ["没通过的格子", "Cells that fail"],
  ["退给你", "Refunded to you"],
  ["授权并挂出悬赏", "Approve and post bounty"],
  ["先在第 1 步选择种子文件。挂出后等审核员确认许可证允许再分发，席位才开放。", "Choose a torrent in step 1 first. After posting, slots open once a curator confirms the license allows redistribution."],
  ["先在第 1 步选择种子文件。", "Choose a torrent in step 1 first."],
  ["点按钮会先连接钱包，再依次确认授权 USDT 和挂悬赏两笔交易。挂出后等审核员确认许可证，席位才开放。", "The button connects your wallet, then asks you to confirm the USDT approval and the bounty. Slots open once a curator confirms the license."],
  ["钱包会依次弹出授权 USDT 和挂悬赏两笔交易。挂出后等审核员确认许可证，席位才开放。", "Your wallet will ask for the USDT approval and then the bounty. Slots open once a curator confirms the license."],
  ["支持按块抽查和链上存储证明：矿工能自证在存数据，验证节点也没法冤枉人。", "Supports block-level checks and on-chain storage proofs: miners can prove they hold the data, and verifiers cannot frame them."],
  ["v1 种子只能整片抽查，没有链上存储证明。能用 v2 / 混合种子的话，保护会强得多。", "v1 torrents can only be checked piece by piece and have no on-chain storage proofs. A v2 or hybrid torrent protects far better."],
  ["读不了这个文件：", "Can't read this file: "],
  ["。确认它是一个 .torrent 文件。", ". Make sure it is a .torrent file."],
  ["个文件", " files"],
  ["名称", "Name"],
  ["大小", "Size"],
  ["类型", "Type"],
  ["v2 / 混合", "v2 / hybrid"],
  // miner
  ["做种，按期拿 USDT", "Seed, and get paid in USDT every epoch"],
  ["接一个席位要交押金。每期验证节点会随机抽你几个数据块，通过就拿这一期的钱；交了链上存储证明的席位，即使被误判也不会被罚押金。", "Taking a slot needs a stake. Each epoch verifiers request random blocks from you; pass and you're paid for the epoch. A slot with an on-chain storage proof is never slashed, even if misjudged."],
  ["可提取（做种收入和验证分成合计）", "Claimable (seeding income plus verifier share)"],
  ["提取到钱包", "Claim to wallet"],
  ["我的席位", "My slots"],
  ["连接钱包后，这里会列出你占的席位和每期结果。", "Connect a wallet to see your slots and each epoch's result."],
  ["每期提交存储证明", "Submit a storage proof each epoch"],
  ["证明要读你本地的模型文件，所以用命令行提交。在验证窗口结束前提交即可，矿工工具的守护模式会自动做。", "The proof reads your local model files, so it is submitted from the command line before the verification window closes; the miner daemon does it automatically."],
  ["选一个悬赏", "Pick a bounty"],
  ["悬赏编号", "Bounty ID"],
  ["席位", "Slot"],
  ["自动", "auto"],
  ["不知道选哪个？去", "Not sure which? Go to the "],
  ["点开一个，按“接这个单”会自动填好。", ", open one and press Take this slot to fill this in."],
  ["先自测", "Self-check first"],
  ["你的公网地址", "Your public address"],
  ["验证节点直接连这个 host:port 抽查，必须外网可达。", "Verifiers connect to this host:port to probe; it must be reachable from the internet."],
  ["你做种的种子地址", "URL of the torrent you seed"],
  ["这是按文件悬赏：任何包含该文件的种子都可以。", "This is a per-file bounty: any torrent containing the file works."],
  ["这一步检查外网能否连上、数据是否完整、随机读是否够快，浏览器做不了，用命令行跑一次。", "This checks reachability, data integrity and random-read speed. A browser can't do it; run it once from the command line."],
  ["押金接单", "Stake and take the slot"],
  ["加密我的地址（推荐）", "Seal my address (recommended)"],
  ["链上只留一个承诺。每期用抗量子算法 ML-KEM 把地址单独加密给抽中的委员会，别人查不到这个模型是谁在保。", "Only a commitment goes on chain. Each epoch your address is encrypted with post-quantum ML-KEM to each drawn committee member, so nobody else can find who keeps this model."],
  ["交押金并接单", "Post stake and take slot"],
  ["押金在你退出且当期结算后全额退回；连续两次没通过又没交存储证明，押金会被罚进悬赏池。", "Your stake comes back in full after you leave and the epoch settles. Fail twice without a storage proof and it is slashed into the bounty pool."],
  ["保存好这份文件。", "Keep this file safe."],
  ["里面是你的地址和盐，每期给新委员会加密地址都要用；丢了就没法证明这个席位的地址。", "It holds your address and salt, needed to seal your address for each new committee; lose it and you cannot prove this slot's address."],
  ["下载 seedstake-miner-state.json", "Download seedstake-miner-state.json"],
  ["然后在做种的机器上常驻运行：", "Then keep this running on the seeding machine:"],
  ["还没有席位。在右边选一个悬赏接单，或者去", "No slots yet. Pick a bounty on the right, or go to the "],
  ["挑一个空席。", " and pick an open slot."],
  ["每期结果", "Results per epoch"],
  ["状态", "Status"],
  ["席位已满。", "All slots taken."],
  ["，现在不能接单。", ", so it can't be joined now."],
  ["这个悬赏", "This bounty is "],
  ["没有 #", "No bounty #"],
  ["，做种", ", seeding"],
  ["每期到手", "nets per epoch"],
  // verifier
  ["押一笔 USDT 成为验证节点。每期每个悬赏随机抽 5 个节点去抽查矿工，先交加密的结果，再统一揭示；揭示的节点平分协议费的一半。", "Stake USDT to become a verifier. Each epoch, 5 nodes are drawn per bounty to probe the miners; they commit sealed results, then reveal together, and revealers share half the protocol fee."],
  ["我的节点", "My node"],
  ["未注册", "Not registered"],
  ["已注册", "Registered"],
  ["已退出", "Exited"],
  ["未连接", "Not connected"],
  ["账户可提取", "Claimable"],
  ["可提取分成", "Claimable share"],
  ["全网节点", "Verifiers"],
  ["押金注册", "Stake and register"],
  ["取回押金", "Withdraw stake"],
  ["注册后常驻运行", "After registering, keep it running"],
  ["节点会自己发现被抽中的悬赏，完成抽查、承诺、揭示和结算。被抽中却不揭示会扣押金，所以请放在稳定的机器上跑。", "The node finds the bounties it was drawn for and handles probing, commits, reveals and settlement. Missing a reveal costs stake, so run it on a stable machine."],
  ["第一次运行会生成抗量子密钥（ML-KEM-768）并把公钥发到链上，用来解开矿工加密给你的地址。", "The first run creates a post-quantum key pair (ML-KEM-768) and publishes the public key, so miners can seal their addresses to you."],
  ["让所有链上请求和种子下载都走 Nym。", "sends every chain request and torrent download through Nym."],
  ["规则", "Rules"],
  ["读取中…", "Loading…"],
  ["委员会", "Committee"],
  ["每个悬赏每期随机抽 5 个节点；少于 3 个揭示，这一期作废、不付钱也不罚矿工", "5 nodes drawn per bounty each epoch; with fewer than 3 reveals the epoch is void: no pay, no penalty"],
  ["判定", "Verdict"],
  ["揭示的节点里 67% 以上判通过，这个席位才算通过", "A slot passes when more than 67% of revealers pass it"],
  ["时间", "Timing"],
  ["每期结束后 10 分钟 提交加密结果，再 10 分钟 揭示", "After each epoch: 10 min to commit sealed results, then 10 min to reveal"],
  ["报酬", "Reward"],
  ["协议费（10%）的 50% 平分给按时揭示的节点", "50% of the protocol fee (10%) is shared by verifiers who reveal on time"],
  ["惩罚", "Penalty"],
  ["被抽中却不揭示，扣押金的 10%", "Drawn but no reveal: lose 10% of stake"],
  ["退出", "Exit"],
  ["，覆盖可能还在进行的周期", ", covering any epoch still running"],
  ["退出后押金锁 ", "After exiting, stake is locked for "],
  ["押金已解锁，可以取回", "Stake unlocked, ready to withdraw"],
  ["抗量子密钥已发布", "Post-quantum key published"],
  ["抗量子密钥未发布：运行一次 verifier run 会自动发布", "Post-quantum key not published: running verifier run publishes it"],
  ["。分成和矿工收入合并，在“矿工”页提取。", ". Your share is claimed together with miner income on the Miner page."],
  // index
  ["如果 Hugging Face 今天关掉，这些模型还剩几份？", "If Hugging Face shut down today, how many copies of these models would be left?"],
  ["数的是独立于 HF 的完整副本：每个副本都被随机抽块核对过，同一网段只算一份。少于 3 份的标红。", "Counts full copies independent of HF: every copy was checked with random blocks, and one network counts once. Fewer than 3 is marked red."],
  ["。少于 3 份的标红。", ". Fewer than 3 copies is marked red."],
  ["向每个 peer 随机要 4 个 16 KiB 块并核对 v2 证明；同一 /24 网段只算一份。", "Each peer is asked for 4 random 16 KiB blocks, checked against v2 proofs; one /24 network counts once."],
  ["载入 index.json", "Load index.json"],
  ["生成的 index.json 放在本页旁边会自动显示，也可以点右上角载入。", "(index.json) next to this page to show it automatically, or load it with the button above."],
  ["把", "Put the output of"],
  ["每期结束后 ", "After each epoch: "],
  ["独立完整副本", "Independent full copies"],
  ["抽查的 peer", "Peers checked"],
  ["不足 3 份", "Under 3 copies"],
  ["暂无", "None"],
  ["生成于", "Generated"],
  // nym panel
  ["链上读取和交易都经 Nym 混淆网络", "Chain reads and transactions through the Nym mixnet"],
  ["开启后本页所有链上读取都走 Nym：RPC 服务商看到的是 Nym 出口网关，看不到你的 IP。连不上 Nym 时页面会停止读取，不会偷偷直连。", "When on, every chain read from this page goes through Nym: the RPC provider sees a Nym exit gateway, never your IP. If Nym is unreachable the page stops reading instead of falling back to a direct connection."],
  ["现在是直连：RPC 服务商能看到你的 IP。", "Direct connection: the RPC provider can see your IP."],
  ["正在加入 Nym 混淆网络，第一次可能要半分钟。", "Joining the Nym mixnet; the first time can take half a minute."],
  ["已连上。读取和交易都经 Nym：交易由钱包离线签名后经 Nym 发给中继上链，你的地址不直接发交易。", "Connected. Reads and transactions go through Nym: your wallet signs offline and the signed call travels through Nym to a relayer; your address never sends a transaction itself."],
  ["已连上。每个请求经过 5 跳混淆网络，会比直连慢几秒。", "Connected. Each request crosses a 5-hop mixnet, a few seconds slower than direct."],
  ["。页面已停止读取，不会改用直连。", ". The page stopped reading and will not fall back to a direct connection."],
  ["没连上：", "Not connected: "],
  ["本页连接记录", "This page's connections"],
  ["链上读取，经 Nym", "Chain reads via Nym"],
  ["链上读取，直连", "Chain reads, direct"],
  ["拦下的绕过请求", "Bypass attempts blocked"],
  ["交易，经 Nym 中继", "Transactions via Nym relayer"],
  ["交易，经钱包发出", "Transactions sent by wallet"],
  ["失败", "Failed"],
  ["出口 IP 对照", "Exit IP check"],
  ["对比直连和经 Nym 时，外部服务看到的 IP 是否不同。直连那次是对照，会暴露一次你的 IP。", "Compares the IP an outside service sees directly and through Nym. The direct request is the control and reveals your IP once."],
  ["查询中…", "Checking…"],
  ["检查", "Check"],
  ["直连", "Direct"],
  ["经 Nym", "via Nym"],
  ["Nym 未开启", "Nym is off"],
  ["不同：外部看到的是 Nym 出口网关", "Different: the outside sees a Nym exit gateway"],
  ["交易：钱包只在本地签名（不联网），签好的请求经 Nym 发给中继，由中继付 gas 上链；你的地址自己不发任何交易，授权也用离线签名（permit）。没配置中继时交易由钱包直接发出。", "Transactions: your wallet only signs locally (no network). The signed request goes through Nym to a relayer, which pays the gas; your address sends no transaction, and approvals are offline signatures too (permit). Without a relayer configured, the wallet sends transactions itself."],
  ["Nym 关", "Nym off"],
  ["连接 Nym…", "Connecting Nym…"],
  ["Nym 未连上", "Nym not connected"],
  ["Nym 没连上，已停止读取", "Nym not connected, reading stopped"],
  ["为了不暴露你的 IP，页面没有改用直连", "To keep your IP hidden, the page did not fall back to direct"],
  ["正在连接 Nym…", "Connecting to Nym…"],
  ["可以稍后重试，或者在右上角关掉 Nym 改为直连。", "Try again later, or turn Nym off at the top right to connect directly."],
  ["打开 Nym 设置", "Open Nym settings"],
  // header, toasts, errors
  ["领 2 万测试 USDT", "Get 20k test USDT"],
  ["领测试币", "Test tokens"],
  ["连接钱包", "Connect wallet"],
  ["本地演示链", "Local demo chain"],
  ["网络", "Network"],
  ["悬赏", "Bounties"],
  ["挂悬赏", "Post bounty"],
  ["矿工", "Miner"],
  ["验证节点", "Verifiers"],
  ["可用性指数", "Availability index"],
  ["全部", "All"],
  ["刷新", "Refresh"],
  ["模型", "Model"],
  ["本期", "This epoch"],
  ["复制", "Copy"],
  ["已复制", "Copied"],
  ["复制失败，请手动选中复制", "Copy failed; select and copy by hand"],
  ["我", "me"],
  ["没有检测到钱包。装一个 MetaMask 或其他 EVM 钱包后刷新页面。", "No wallet found. Install MetaMask or another EVM wallet and reload."],
  ["请在钱包里切换到 ", "Switch your wallet to "],
  ["：请在钱包里确认", ": confirm in your wallet"],
  ["：已发出，等待上链", ": sent, waiting for the block"],
  ["：请在钱包里签名授权（离线签名，不发交易）", ": sign the approval in your wallet (offline, no transaction)"],
  ["：请在钱包里签名（离线签名，经 Nym 发给中继）", ": sign in your wallet (offline; goes through Nym to the relayer)"],
  ["：经 Nym 发给中继", ": sending through Nym to the relayer"],
  ["：已上链，等待确认", ": on chain, confirming"],
  ["完成（经 Nym 中继，你的地址没发任何交易）", " done (via Nym relayer; your address sent no transaction)"],
  ["没成功：", " failed: "],
  ["完成", " done"],
  ["先授权合约使用你的 USDT：请在钱包里确认", "First approve the contract to use your USDT: confirm in your wallet"],
  ["取不到这个种子（可能被浏览器的跨域限制挡住）：", "Can't fetch this torrent (the browser's cross-origin rules may block it): "],
  ["这个种子里没有悬赏保护的文件", "This torrent does not contain the protected file"],
  ["没有这个悬赏", "No such bounty"],
  ["这个悬赏还没开放席位", "This bounty's slots are not open yet"],
  ["没有空席了", "No open slots left"],
  ["你在钱包里取消了", "You cancelled in the wallet"],
  ["这个席位已被占用", "This slot is taken"],
  ["你已经在这个悬赏里有席位", "You already hold a slot in this bounty"],
  ["这个地址已被别的席位登记", "This address is already registered by another slot"],
  ["已到最后一期，不能再加入", "This is the last epoch; joining is closed"],
  ["悬赏当前状态不允许这个操作", "The bounty's status does not allow this"],
  ["参数不合法", "Invalid parameters"],
  ["没有可提取的金额", "Nothing to claim"],
  ["验证节点当前状态不允许这个操作", "The verifier's status does not allow this"],
  ["这个席位不是你的", "This slot is not yours"],
  ["只有发起人能这样做", "Only the sponsor can do this"],
  ["现在不在这个操作的时间窗口内", "Outside this action's time window"],
  ["抽查中", "Probing"],
  ["委员会提交结果", "Committee committing"],
  ["委员会揭示结果", "Committee revealing"],
  ["等待结算", "Awaiting settlement"],
  ["任何人都可以点结算", "anyone can settle"],
  ["接单", "Join"],
  ["提取", "Claim"],
  ["结算", "Settle"],
  ["注册验证节点", "Register verifier"],
  ["退出验证节点", "Exit verifier"],
  ["退出席位", "Leave slot"],
  ["取回剩余资金", "Withdraw remaining funds"],
  ["平摊到", "Spread over "],
  ["押金", "Stake"],
  ["金额", "Amount"],
  ["空", "empty"],
  ["<悬赏编号>", "<bounty id>"],
  ["<种子地址>", "<torrent url>"],
];

const PATTERNS = [
  [/还剩 ([\d.]+) 分钟/g, "$1 min left"],
  [/还剩 ([\d.]+) 小时/g, "$1 h left"],
  [/还剩 ([\d.]+) 天/g, "$1 days left"],
  [/(\d+)\/(\d+) 席有人，(\d+) 期/g, "$1/$2 slots taken, $3 epochs"],
  [/席 (\d+)，第 (\d+) 期：/g, "Slot $1, epoch $2: "],
  [/#(\d+)，席 (\d+)，/g, "#$1, slot $2, "],
  [/#(\d+)，(\d+)\/(\d+) 席/g, "#$1, $2/$3 slots"],
  [/第 (\d+)\/(\d+) 期/g, "Epoch $1/$2"],
  [/第 (\d+) 期起计/g, "earning from epoch $1"],
  [/第 (\d+) 期，(.+?) 开始/g, "Epoch $1, started $2"],
  [/第 (\d+) 期/g, "epoch $1"],
  [/剩下的 (\d+) 期/g, "the remaining $1 epochs"],
  [/(\d+)\/(\d+) 席/g, "$1/$2 slots"],
  [/(\d+) 个席位 × (\d+) 期/g, "$1 slots × $2 epochs"],
  [/(\d+) 份副本 × (\d+) 期 = (\d+)/g, "$1 copies × $2 epochs = $3"],
  [/(\d+) 期 × /g, "$1 epochs × "],
  [/保种格：/g, "Replica grid: "],
  [/押 ([\d,.]+) USDT 注册/g, "Stake $1 USDT to register"],
  [/接这个单，押金 ([\d,.]+) USDT/g, "Take this slot, stake $1 USDT"],
  [/取回剩余 ([\d,.]+) USDT/g, "Withdraw remaining $1 USDT"],
  [/预计 (.+?) 结束/g, "ends around $1"],
  [/押金 (.+?) 解锁/g, "stake unlocks $1"],
  [/未通过 (\d+) 次/g, "failed $1×"],
  [/有证明的失败 (\d+) 次/g, "failed with proof $1×"],
  [/^悬赏 (\d+) /g, "Bounty $1 "],
  [/席 (\d+)/g, "Slot $1"],
  [/少于 (\d+) 份的标红/g, "Fewer than $1 copies is marked red"],
  [/矿工 (0x[0-9a-fA-F…]+)/g, "miner $1"],
  [/承诺 (0x[0-9a-f]+)/g, "commitment $1"],
  [/生成于 ([^。]+)。/g, "Generated $1. "],
  [/([\d.]+) 小时/g, "$1 h"],
  [/([\d.]+) 分钟/g, "$1 min"],
  [/([\d.]+) 天/g, "$1 days"],
  [/(\d+) 份/g, "$1 copies"],
  [/(\d+) 期/g, "$1 epochs"],
  [/(\d+) 个揭示/g, "$1 reveals"],
  [/，押金 /g, ", stake "],
  [/^份$/g, "copies"],
  [/^期$/g, "epochs"],
  [/^天$/g, "days"],
];

const PUNCT = [["，", ", "], ["。", ". "], ["：", ": "], ["；", "; "], ["（", " ("], ["）", ") "], ["“", "\""], ["”", "\""], ["、", ", "], ["？", "? "], ["！", "! "], ["×", "×"]];
const EXACT = new Map(P);
const PHRASES = [...P].sort((a, b) => b[0].length - a[0].length);
const CJK = /[\u3400-\u9fff\uff00-\uffef\u3000-\u303f]/;
const cache = new Map();

export function tr(s) {
  if (!s || !CJK.test(s)) return s;
  if (cache.has(s)) return cache.get(s);
  const lead = s.match(/^\s*/)[0], tail = s.match(/\s*$/)[0];
  let t = s.trim();
  if (EXACT.has(t)) t = EXACT.get(t);
  else {
    for (const [re, rep] of PATTERNS) t = t.replace(re, rep);
    for (const [zh, en] of PHRASES) if (t.includes(zh)) t = t.split(zh).join(en);
    for (const [zh, en] of PUNCT) t = t.split(zh).join(en);
    t = t.replace(/中$/, "…");  // busy buttons: "<action>中" = "<action>…"
    t = t.replace(/\s+([,.;:)])/g, "$1").replace(/\(\s+/g, "(").replace(/\s{2,}/g, " ").trim();
  }
  const out = lead + t + tail;
  cache.set(s, out);
  return out;
}

// ---------------------------------------------------------------------- runtime

const ATTRS = ["placeholder", "aria-label", "title"];
const orig = new WeakMap(); // text node -> original Chinese
let lang = "zh";
let busy = false;

function doNode(n) {
  if (n.nodeType === 3) {
    const host = n.parentElement;
    if (host?.id === "langBtn") return;
    if (host?.dataset.en !== undefined) {  // a short English label chosen for tight spots
      if (!orig.has(n)) orig.set(n, n.nodeValue);
      const want = lang === "en" ? host.dataset.en : orig.get(n);
      if (n.nodeValue !== want) n.nodeValue = want;
      return;
    }
    const v = n.nodeValue;
    if (!orig.has(n) || (v !== orig.get(n) && v !== tr(orig.get(n)))) orig.set(n, v);
    const want = lang === "en" ? tr(orig.get(n)) : orig.get(n);
    if (v !== want) n.nodeValue = want;
    return;
  }
  if (n.nodeType !== 1 || n.tagName === "SCRIPT" || n.tagName === "STYLE") return;
  for (const a of ATTRS) {
    if (!n.hasAttribute(a)) continue;
    const key = `data-zh-${a}`, v = n.getAttribute(a);
    if (!n.hasAttribute(key) || (v !== n.getAttribute(key) && v !== tr(n.getAttribute(key)))) n.setAttribute(key, v);
    const want = lang === "en" ? tr(n.getAttribute(key)) : n.getAttribute(key);
    if (v !== want) n.setAttribute(a, want);
  }
  for (const c of n.childNodes) doNode(c);
}

function apply(root = document.body) {
  busy = true;
  try { doNode(root); } finally { busy = false; }
}

export function setLang(l) {
  lang = l === "en" ? "en" : "zh";
  try { localStorage.setItem("seedstake.lang", lang); } catch {}
  document.documentElement.lang = lang === "en" ? "en" : "zh-CN";
  document.title = lang === "en" ? "Seedstake · seeding bounties for open models" : "Seedstake 保种悬赏";
  const b = document.getElementById("langBtn");
  if (b) { b.textContent = lang === "en" ? "中文" : "EN"; b.setAttribute("aria-label", lang === "en" ? "切换到中文" : "Switch to English"); b.setAttribute("data-zh-aria-label", b.getAttribute("aria-label")); }
  apply();
}

export const getLang = () => lang;

export function setupI18n() {
  let l = null;
  try { l = localStorage.getItem("seedstake.lang"); } catch {}
  if (!l) l = (navigator.language || "en").toLowerCase().startsWith("zh") ? "zh" : "en";
  new MutationObserver((muts) => {
    if (busy || lang !== "en") return;
    busy = true;
    try {
      for (const m of muts) {
        if (m.type === "characterData") doNode(m.target);
        else if (m.type === "attributes") doNode(m.target);
        else m.addedNodes.forEach(doNode);
      }
    } finally { busy = false; }
  }).observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  document.getElementById("langBtn")?.addEventListener("click", () => setLang(lang === "en" ? "zh" : "en"));
  setLang(l);
}
