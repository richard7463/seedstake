"""Private inference from LangChain: start the local endpoint first.

    python -m seedstake --nym socks5h://127.0.0.1:1080 --rpc $RPC api proxy \
        --model Qwen2.5-0.5B-Instruct --vault $VAULT --registry $REGISTRY --port 8000

Every call below goes out through Nym, paid with an anonymous token, sealed to a random node.
"""
from langchain_openai import ChatOpenAI

llm = ChatOpenAI(base_url="http://127.0.0.1:8000/v1", api_key="unused", model="Qwen2.5-0.5B-Instruct")
print(llm.invoke("What does a mixnet hide that TLS does not?").content)
