# Quick start

Pick the path that fits you.

## Ask a model privately in one minute

Open the [try page](../try/), type a question and press **Seal and send**. The first time, your browser solves a proof of work of a few seconds for free anonymous tokens. No wallet, no account.

From the command line, with a [Nym SOCKS5 client](#/nym) running:

```bash
python -m seedstake --nym socks5h://127.0.0.1:1080 --rpc $RPC api trial --issuer $ISSUER --vault $VAULT --registry $REGISTRY
python -m seedstake --nym socks5h://127.0.0.1:1080 --rpc $RPC api ask "What does a mixnet hide?" \
  --model Qwen2.5-0.5B-Instruct --vault $VAULT --registry $REGISTRY
```

For agents, see [For AI agents (MCP)](#/agents).

## Try the seeding demo locally in 5 minutes

You need Python 3.11+, [Foundry](https://book.getfoundry.sh/) (for `anvil`) and a browser.

```bash
pip install -r py/requirements.txt
anvil --port 8545 &
python tools/demo_chain.py --rpc http://127.0.0.1:8545 --site /tmp/seedstake-demo
cd /tmp/seedstake-demo && python3 -m http.server 8080
```

Open `http://127.0.0.1:8080/app.html`. The demo chain has six model bounties, sealed and public slots, five verifiers and four settled epochs. Connect any EVM wallet pointed at `http://127.0.0.1:8545` (chain ID 31337), or just browse.

## Use the app on testnet

1. Add BNB Smart Chain Testnet (chain ID 97) to your wallet.
2. Get test BNB from the [BNB Chain faucet](https://testnet.bnbchain.org/faucet-smart).
3. Open the app and press **Test USDT** for test stablecoins.
4. Browse bounties, post one, or take a slot.

The testnet deployment is pending; its addresses will be listed in [Contracts](#/contracts).

## Run a miner or a verifier

- Miners: [Miner guide](#/miners), from picking a job to claiming payouts.
- Verifiers: [Verifier guide](#/verifiers), from staking to running the daemon.

To keep your network address private, start a Nym SOCKS5 client first and add `--nym socks5h://127.0.0.1:1080` to every command. See [Privacy](#/privacy).

## Deploy your own

```bash
python deploy/deploy.py --rpc <RPC> --key-file admin.key --profile testnet --relayer <relayer URL>
```

This deploys the stablecoin (testnet only), the forwarder and the hub, sets testnet parameters, grants the curator role and writes `web/config.json`. `deploy/docker-compose.yml` then runs three verifiers, the relayer, the availability index and the website. Full steps: `deploy/README.md`.
