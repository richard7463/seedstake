"""Build the static website.

    python tools/build_site.py                          # pages, llms.txt, llms-full.txt, robots.txt
    python tools/build_site.py --base-url https://x.y   # also sitemap.xml and absolute share links
    python tools/build_site.py --pdf                    # also render the whitepaper PDFs (needs Chrome)

Sources live in site/:

    site/partials/    head, header and footer shared by every marketing page
    site/pages/*.html hand-written pages (landing, network, brand, 404); {{header}} etc. are filled in
    site/content/*.md bilingual content pages (<slug>.en.md + <slug>.zh.md) rendered to web/<slug>/
    site/site.json    social links; empty ones are left out

The app (web/app.html) and the docs viewer (web/docs/) are hand-written and not touched, except that
llms.txt and the sitemap list them. Everything under web/ is plain static files: no build step is
needed to serve it.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
SITE = ROOT / "site"

SUMMARY = ("Seedstake is the private access layer for open AI: call open models through an OpenAI-compatible API, download "
           "them, and keep them available, with every request routed through the Nym mixnet and paid with blind-signed "
           "anonymous tokens, so nobody can connect what you use to who you are. On the supply side it pays stablecoin "
           "(USDT) bounties on BNB Chain to people who keep seeding open-weight AI models "
           "over BitTorrent. Each epoch a random committee of five staked verifiers probes every copy (64 random 16 KiB "
           "blocks with BitTorrent v2 Merkle proofs, plus a timing test against relays) and only passing copies are paid. "
           "Miner addresses never go on chain: they are sealed each epoch with ML-KEM-768 to that epoch's committee, and "
           "miners, verifiers and the web app can send every request, transactions included, through the Nym mixnet.")

NOTES = """Key facts:

- Roles: sponsors lock USDT for N copies x M epochs; miners stake 2x one epoch's reward and seed; verifiers stake and vote; anyone reads the availability index.
- Money: each cell (one copy for one epoch) is worth budget / (copies x epochs); a passing cell pays the miner minus a 10% protocol fee, half of which goes to verifiers who revealed; failed or empty cells return to the sponsor.
- Verdict: commit-reveal voting, pass at 2/3 of reveals, epoch void below 3 reveals; 2 hard strikes slash a miner, 3 soft strikes (with a valid on-chain storage proof) evict with stake returned.
- Privacy limits: each epoch's five verifiers can open the miner's address, so sybil verifiers can collect addresses over time; wallets and payouts are public on chain; the relayer sees which addresses act, not their IPs.
- Status: working prototype for the BNB Chain Privacy Hackathon (Nym track); contracts unaudited; testnet only; no token."""

# Small line icons for the header menus (24px grid, drawn with currentColor).
_I = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{}</svg>'
ICONS = {
    "i_app": _I.format('<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>'),
    "i_net": _I.format('<path d="M3 12h4l3-7 4 14 3-7h4"/>'),
    "i_idx": _I.format('<path d="M5 20V10M12 20V4M19 20v-7"/>'),
    "i_doc": _I.format('<path d="M4 5a2 2 0 0 1 2-2h12v16H6a2 2 0 0 0-2 2z"/><path d="M4 19V5"/>'),
    "i_bolt": _I.format('<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>'),
    "i_code": _I.format('<path d="m8 6-6 6 6 6M16 6l6 6-6 6"/>'),
    "i_term": _I.format('<rect x="3" y="4" width="18" height="16" rx="2"/><path d="m7 9 3 3-3 3M13 15h4"/>'),
    "i_ai": _I.format('<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6"/>'),
    "i_paper": _I.format('<path d="M6 2h9l5 5v15H6z"/><path d="M14 2v6h6M9 13h8M9 17h6"/>'),
    "i_flow": _I.format('<circle cx="5" cy="12" r="2"/><circle cx="19" cy="5" r="2"/><circle cx="19" cy="19" r="2"/><path d="M7 12h4l6-6M11 12l6 6"/>'),
    "i_lock": _I.format('<rect x="4" y="10" width="16" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/>'),
    "i_q": _I.format('<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.7M12 17h.01"/>'),
    "i_flag": _I.format('<path d="M5 21V4M5 4h11l-2 4 2 4H5"/>'),
    "i_shield": _I.format('<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/><path d="m9 12 2 2 4-4"/>'),
    "i_list": _I.format('<path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01"/>'),
    "i_brand": _I.format('<rect x="3" y="3" width="8" height="8" rx="1"/><rect x="13" y="3" width="8" height="8" rx="1"/><rect x="3" y="13" width="8" height="8" rx="1"/><circle cx="17" cy="17" r="4"/>'),
}
SOCIAL = {  # key: (label, svg path)
    "github": ("GitHub", '<path d="M12 2a10 10 0 0 0-3.2 19.5c.5.1.7-.2.7-.5v-1.7c-2.8.6-3.4-1.3-3.4-1.3-.5-1.2-1.1-1.5-1.1-1.5-.9-.6.1-.6.1-.6 1 .1 1.5 1 1.5 1 .9 1.5 2.4 1.1 2.9.8.1-.7.4-1.1.6-1.3-2.2-.3-4.6-1.1-4.6-5 0-1.1.4-2 1-2.7-.1-.3-.4-1.3.1-2.7 0 0 .8-.3 2.8 1a9.6 9.6 0 0 1 5 0c1.9-1.3 2.8-1 2.8-1 .5 1.4.2 2.4.1 2.7.6.7 1 1.6 1 2.7 0 3.9-2.4 4.7-4.6 5 .4.3.7 1 .7 1.9V21c0 .3.2.6.7.5A10 10 0 0 0 12 2z" fill="currentColor" stroke="none"/>'),
    "x": ("X", '<path d="M4 4l16 16M20 4 4 20" />'),
    "discord": ("Discord", '<path d="M8 17c-3 0-5-1-5-1s0-7 3-11c2-1 4-1 4-1M16 17c3 0 5-1 5-1s0-7-3-11c-2-1-4-1-4-1M8 6c2.5-.7 5.5-.7 8 0"/><circle cx="9" cy="12" r="1.2"/><circle cx="15" cy="12" r="1.2"/>'),
    "telegram": ("Telegram", '<path d="m21 4-18 7 6 2 2 6 3-4 5 4z"/><path d="m9 13 8-6"/>'),
}

MD_EXT = ["tables", "fenced_code", "attr_list", "md_in_html", "sane_lists"]


def read_front(text: str) -> tuple[dict, str]:
    meta: dict = {}
    if text.startswith("---\n"):
        head, _, text = text[4:].partition("\n---\n")
        for line in head.splitlines():
            k, _, v = line.partition(":")
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] == '"':
                v = v[1:-1]
            meta[k.strip()] = v
    return meta, text


def slug_id(text: str, used: set, lang: str) -> str:
    m = re.match(r"\s*(\d+(?:\.\d+)*)\.?\s", text)
    base = "s" + m.group(1).replace(".", "-") if m else re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    if not base or (lang == "zh" and not m):
        base = f"h{len(used) + 1}"
    sid, n = base, 2
    while sid in used:
        sid, n = f"{base}-{n}", n + 1
    used.add(sid)
    return sid


def render_md(text: str, lang: str) -> str:
    html = markdown.markdown(text, extensions=MD_EXT, output_format="html")
    used: set = set()

    def add_id(m):
        tag, attrs, inner = m.group(1), m.group(2) or "", m.group(3)
        if "id=" in attrs:
            return m.group(0)
        plain = re.sub(r"<[^>]+>", "", inner)
        return f'<{tag} id="{slug_id(plain, used, lang)}"{attrs}>{inner}</{tag}>'

    html = re.sub(r"<(h[23])((?:\s[^>]*)?)>(.*?)</\1>", add_id, html, flags=re.S)
    html = html.replace("<table>", '<div class="tbl"><table>').replace("</table>", "</table></div>")
    if lang == "zh":  # keep ids unique when both languages sit in one page
        html = re.sub(r'id="([^"]+)"', r'id="\1-zh"', html)
        html = re.sub(r'href="#([^"/][^"]*)"', r'href="#\1-zh"', html)
    return html


class Site:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        p = SITE / "partials"
        self.head = (p / "head.html").read_text()
        self.header = (p / "header.html").read_text()
        self.footer = (p / "footer.html").read_text()
        self.page = (p / "page.html").read_text()
        cfg = SITE / "site.json"
        self.social = {k: v for k, v in json.loads(cfg.read_text()).items() if v} if cfg.exists() else {}

    def social_html(self, where: str) -> str:
        items = [(k, self.social[k]) for k in SOCIAL if k in self.social]
        if where == "header":
            items = [x for x in items if x[0] == "github"]
            cls = "sh-ico"
        else:
            cls = ""
        links = "".join(
            f'<a class="{cls}" href="{url}" aria-label="{SOCIAL[k][0]}" rel="noopener">{_I.format(SOCIAL[k][1])}</a>'
            for k, url in items)
        return links if where == "header" else (f'<div class="sf-social">{links}</div>' if links else "")

    def fill(self, html: str, root: str, abs_root: str) -> str:
        parts = {
            "head": self.head, "header": self.header, "footer": self.footer,
            "social_header": self.social_html("header"), "social_footer": self.social_html("footer"),
            **ICONS,
        }
        for _ in range(3):  # partials contain placeholders too
            for k, v in parts.items():
                html = html.replace("{{" + k + "}}", v)
        return html.replace("{{root}}", root).replace("{{abs}}", abs_root)

    def abs_for(self, path_to_root: str) -> str:
        return (self.base + "/") if self.base else path_to_root


def build_pages(site: Site) -> list[str]:
    written = []
    # hand-written pages
    # the flow inventory for the /routing/ page comes from the same source as the routing report
    sys.path.insert(0, str(ROOT / "py"))
    from seedstake.flows import as_dicts
    (WEB / "routing").mkdir(exist_ok=True)
    (WEB / "routing" / "flows.json").write_text(json.dumps(as_dicts(), ensure_ascii=False, indent=1) + "\n")
    targets = {"index.html": ("index.html", ""), "404.html": ("404.html", "/"), "routing.html": ("routing/index.html", "../"), "try.html": ("try/index.html", "../"),
               "network.html": ("network/index.html", "../"), "brand.html": ("brand/index.html", "../")}
    for src, (dst, root) in targets.items():
        f = SITE / "pages" / src
        if not f.exists():
            continue
        out = WEB / dst
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(site.fill(f.read_text(), root, site.abs_for(root if root != "/" else "/")))
        written.append(dst)

    # bilingual markdown pages
    for en in sorted((SITE / "content").glob("*.en.md")):
        slug = en.name[: -len(".en.md")]
        zh = en.with_name(f"{slug}.zh.md")
        me, be = read_front(en.read_text())
        mz, bz = read_front(zh.read_text()) if zh.exists() else (me, be)
        root = "../"

        def hero(m, lang):
            lead = f'<p class="lead">{m["lead"]}</p>' if m.get("lead") else ""
            meta = f'<p class="meta">{m["version"]}</p>' if m.get("version") else ""
            return (f'<div data-l="{lang}"><div class="kicker">{m.get("kicker", "")}</div>'
                    f'<h1>{m.get("h1", m["title"])}</h1>{lead}{meta}</div>')

        actions = ""
        if me.get("pdf"):
            actions = (f'<a class="btn" data-l="en" href="{me["pdf"]}" download>Download PDF</a>'
                       f'<a class="btn" data-l="zh" href="{mz.get("pdf", me["pdf"])}" download>下载 PDF</a>')
        if me.get("action_href"):
            actions += (f'<a class="btn line" data-l="en" href="{me["action_href"]}">{me["action"]}</a>'
                        f'<a class="btn line" data-l="zh" href="{mz.get("action_href", me["action_href"])}">{mz.get("action", me["action"])}</a>')
        html = site.page
        rep = {
            "title_en": me["title"], "title_zh": mz["title"], "desc_en": me.get("description", ""),
            "slug": slug, "hero": hero(me, "en") + hero(mz, "zh"),
            "actions": f'<div class="ph-actions">{actions}</div>' if actions else "",
            "body_en": render_md(be, "en"), "body_zh": render_md(bz, "zh"),
            "wide": "wide" if me.get("toc") == "no" else "",
            "toc": "" if me.get("toc") == "no" else '<nav class="toc" id="toc" aria-label="On this page"></nav>',
        }
        for k, v in rep.items():
            html = html.replace("{{" + k + "}}", v)
        out = WEB / slug / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(site.fill(html, root, site.abs_for(root)))
        # plain-text sources for agents
        (WEB / slug / "index.en.md").write_text(f"# {me['title']}\n\n{be.strip()}\n")
        (WEB / slug / "index.zh.md").write_text(f"# {mz['title']}\n\n{bz.strip()}\n")
        written.append(f"{slug}/index.html")
    return written


def build_llms(base: str):
    url = (lambda path: f"{base}/{path}") if base else (lambda path: path)
    nav = json.loads((WEB / "docs" / "nav.json").read_text())

    def first_line(md: str) -> str:
        body = [l for l in md.splitlines() if l.strip() and not l.startswith(("#", "|", "```", "-", ">", "<"))]
        s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", body[0]) if body else ""
        s = re.sub(r"[*`]", "", s)
        return s.split(". ")[0].rstrip(".") + "."

    pages = {}
    for f in sorted((SITE / "content").glob("*.en.md")):
        m, _ = read_front(f.read_text())
        pages[f.name[:-6]] = m
    out = ["# Seedstake", "", f"> {SUMMARY}", "", NOTES, ""]
    out += ["## Start here", "",
            f"- [Whitepaper]({url('whitepaper/index.en.md')}): {pages['whitepaper']['description']}",
            f"- [Roadmap]({url('roadmap/index.en.md')}): {pages['roadmap']['description']}",
            f"- [Security]({url('security/index.en.md')}): {pages['security']['description']}", ""]
    for g in nav:
        out.append(f"## {g['group']['en']}")
        out.append("")
        for pg in g["pages"]:
            md = (WEB / "docs" / "en" / f"{pg['slug']}.md").read_text()
            out.append(f"- [{pg['en']}]({url('docs/en/' + pg['slug'] + '.md')}): {pg.get('desc') or first_line(md)}")
        out.append("")
    out += ["## Optional", "",
            f"- [All English docs and the whitepaper in one file]({url('llms-full.txt')}): every page above, concatenated",
            f"- [Changelog]({url('changelog/index.en.md')}): {pages['changelog']['description']}",
            f"- [中文文档]({url('docs/zh/introduction.md')}): the documentation in Chinese",
            f"- [中文白皮书]({url('whitepaper/index.zh.md')}): the whitepaper in Chinese",
            f"- [Web app]({url('app.html')}): bounties, posting, mining and verifier screens (English and Chinese)", ""]
    (WEB / "llms.txt").write_text("\n".join(out))

    full = [f"# Seedstake (full)\n\n> {SUMMARY}\n"]
    for slug in ("whitepaper", "roadmap", "security"):
        full.append(f"\n---\nsource: {url(slug + '/index.en.md')}\n---\n\n{(WEB / slug / 'index.en.md').read_text().strip()}\n")
    for g in nav:
        for pg in g["pages"]:
            md = (WEB / "docs" / "en" / f"{pg['slug']}.md").read_text().strip()
            full.append(f"\n---\nsource: {url('docs/en/' + pg['slug'] + '.md')}\n---\n\n{md}\n")
    (WEB / "llms-full.txt").write_text("".join(full))

    robots = ["User-agent: *", "Allow: /", ""]
    if base:
        robots.append(f"Sitemap: {base}/sitemap.xml")
        today = time.strftime("%Y-%m-%d")
        paths = ["", "app.html", "network/", "docs/", *[f"{s}/" for s in pages]]
        paths += [f"docs/#/{pg['slug']}" for g in nav for pg in g["pages"]]
        sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
        sm += [f"  <url><loc>{base}/{pth}</loc><lastmod>{today}</lastmod></url>" for pth in paths]
        sm.append("</urlset>")
        (WEB / "sitemap.xml").write_text("\n".join(sm) + "\n")
    (WEB / "robots.txt").write_text("\n".join(robots) + "\n")


CSP_PAGES = ("app.html", "index.html", "network/index.html", "try/index.html")


def csp_for(cfg: dict) -> str:
    """A Content Security Policy that lets the pages reach only this deployment's RPC, relayer and issuer, plus
    the Nym network for mixFetch (its directory API and gateway WebSockets)."""
    from urllib.parse import urlparse
    origins = []
    for k in ["rpc", "relayer", "issuer", *[f"inference:{i}" for i in range(len(cfg.get("inferenceOrigins", [])))]]:
        u = urlparse(cfg["inferenceOrigins"][int(k.split(":")[1])] if k.startswith("inference:") else (cfg.get(k) or ""))
        if u.scheme in ("http", "https") and u.netloc:
            origins.append(f"{u.scheme}://{u.netloc}")
    # Nym (mix-fetch 3 / smolmix): the directory API, its domain-fronted fallbacks, and gateway WebSockets
    nym = ["https://validator.nymtech.net", "https://*.nymtech.net", "https://nym-frontdoor.global.ssl.fastly.net",
           "https://nym-frontdoor.vercel.app", "https://nymvpn-frontdoor.global.ssl.fastly.net", "wss:"]
    connect = " ".join(["'self'", *dict.fromkeys(origins), *nym])
    return ("default-src 'self'; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval' blob:; worker-src 'self' blob:; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; object-src 'none'; base-uri 'self'; "
            f"form-action 'none'; connect-src {connect}")


def apply_csp(web_dir, cfg: dict) -> None:
    """Write the deployment's CSP into the pages that talk to the chain (called by deploy.py and demo_chain.py)."""
    web_dir = Path(web_dir)
    meta = f'<meta http-equiv="Content-Security-Policy" content="{csp_for(cfg)}">'
    for rel in CSP_PAGES:
        f = web_dir / rel
        if not f.exists():
            continue
        html = f.read_text()
        if 'http-equiv="Content-Security-Policy"' in html:
            html = re.sub(r'<meta http-equiv="Content-Security-Policy" content="[^"]*">', meta, html, count=1)
        else:
            html = html.replace('<meta name="viewport" content="width=device-width,initial-scale=1">',
                                '<meta name="viewport" content="width=device-width,initial-scale=1">\n' + meta, 1)
        f.write_text(html)


def build_pdfs():
    """Print the whitepaper to PDF in both languages with headless Chrome (via web/tests/pdf.mjs)."""
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    if not chrome:
        raise SystemExit("--pdf needs google-chrome or chromium")
    subprocess.run(["node", str(WEB / "tests" / "pdf.mjs"), str(WEB)], check=True)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", default="", help="public URL of the site, e.g. https://seedstake.xyz")
    p.add_argument("--pdf", action="store_true", help="render the whitepaper PDFs")
    a = p.parse_args(argv)
    base = a.base_url.rstrip("/")
    site = Site(base)
    written = build_pages(site)
    cfgf = WEB / "config.json"
    if cfgf.exists():  # every page that talks to the chain gets this deployment's Content Security Policy
        apply_csp(WEB, json.loads(cfgf.read_text()))
    build_llms(base)
    if a.pdf:
        build_pdfs()
    print(f"wrote {len(written)} pages, llms.txt, llms-full.txt, robots.txt" + (", sitemap.xml" if base else "")
          + (", whitepaper PDFs" if a.pdf else ""))


if __name__ == "__main__":
    main()
