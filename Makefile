FOUNDRY ?= $(HOME)/.foundry/bin
export PATH := $(FOUNDRY):$(PATH)
# Extra forge flags, e.g. FORGE_FLAGS="--use /path/to/solc --offline" without network access
FORGE_FLAGS ?=

.PHONY: build abi test test-contracts test-py coverage fmt fmt-check snapshot slither site pdf demo clean

build:
	cd contracts && npm install --silent && forge build $(FORGE_FLAGS)

abi: build
	python3 tools/export_abi.py

test: test-contracts test-py

test-contracts:
	cd contracts && forge test $(FORGE_FLAGS)

test-py: abi
	cd py && python3 -m pytest -q

coverage:
	cd contracts && forge coverage $(FORGE_FLAGS) --ir-minimum --report summary

fmt:
	cd contracts && forge fmt

fmt-check:
	cd contracts && forge fmt --check

snapshot:
	cd contracts && forge snapshot $(FORGE_FLAGS) --no-match-contract Invariant

# needs: pip install slither-analyzer solc-select && solc-select install 0.8.24 && solc-select use 0.8.24
slither:
	cd contracts && slither src/SeedstakeHub.sol --config-file slither.config.json

# rebuild generated pages, llms.txt, llms-full.txt and robots.txt (add BASE_URL=https://... for sitemap.xml)
site:
	python3 tools/build_site.py $(if $(BASE_URL),--base-url $(BASE_URL),)

# also render the whitepaper PDFs (needs Chrome and web/tests/node_modules)
pdf:
	python3 tools/build_site.py --pdf $(if $(BASE_URL),--base-url $(BASE_URL),)

# local chain with demo data, served at http://127.0.0.1:8080
demo:
	anvil --port 8545 --silent & sleep 2 && python3 tools/demo_chain.py --rpc http://127.0.0.1:8545 --site /tmp/seedstake-demo && cd /tmp/seedstake-demo && python3 -m http.server 8080

clean:
	rm -rf contracts/out contracts/cache
