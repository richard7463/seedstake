"""Private download: get a model without telling anyone which model you are getting.

Who downloads which model is often more sensitive than who seeds it: it reveals what a company is fine-tuning
or what a researcher is studying. A normal BitTorrent client shows your IP to every tracker, DHT node and peer
in the swarm. In private mode:

* finding the bounty, fetching the .torrent and announcing to trackers go through the Nym SOCKS5 client;
* every peer connection goes through it too (libtorrent ``proxy_peer_connections``), so seeders see a Nym exit;
* DHT, local peer discovery, UPnP, NAT-PMP and uTP are off (they would leak around a SOCKS5 proxy), incoming
  connections are not accepted, and ``anonymous_mode`` strips identifying client details;
* UDP trackers are dropped, because the mixnet's SOCKS5 path carries TCP only.

Large models are slow over the five-hop mixnet. Running inside NymVPN's fast mode trades some anonymity for
speed; the trade-off is stated in the docs rather than hidden.
"""

from __future__ import annotations

import time
from urllib.parse import urlparse

from . import net
from .seeder import _lt


class PrivateDownloader:
    def __init__(self, proxy: str | None, save_path: str):
        lt = _lt()
        self.lt = lt
        self.save_path = save_path
        settings = {
            "listen_interfaces": "127.0.0.1:0",  # nothing reachable from outside
            "enable_dht": False,
            "enable_lsd": False,
            "enable_upnp": False,
            "enable_natpmp": False,
            "enable_incoming_utp": False,
            "enable_outgoing_utp": False,
            "allow_multiple_connections_per_ip": True,
            "user_agent": "",
            "alert_mask": lt.alert.category_t.error_notification | lt.alert.category_t.status_notification,
        }
        if proxy:
            u = urlparse(proxy)
            settings.update({
                "proxy_type": int(lt.proxy_type_t.socks5),
                "proxy_hostname": u.hostname,
                "proxy_port": u.port,
                "proxy_hostnames": True,  # names are resolved by the proxy
                "proxy_peer_connections": True,
                "proxy_tracker_connections": True,
                "anonymous_mode": True,
            })
        self.proxy = proxy
        self.ses = lt.session(settings)
        self.handle = None

    def add(self, torrent_path: str, peers: list[tuple[str, int]] = ()):
        lt = self.lt
        params = lt.add_torrent_params()
        params.ti = lt.torrent_info(torrent_path)
        params.save_path = self.save_path
        if self.proxy:  # UDP trackers cannot go through the mixnet's SOCKS5 path: drop them, don't leak
            params.trackers = [t for t in params.trackers if t.startswith(("http://", "https://"))]
        self.handle = self.ses.add_torrent(params)
        if self.proxy:
            keep = [t for t in self.handle.trackers() if t["url"].startswith(("http://", "https://"))]
            self.handle.replace_trackers(keep)
        for t in self.handle.trackers():
            net.record("tracker", urlparse(t["url"]).netloc, "nym" if self.proxy else "direct")
        for host, port in peers:
            self.handle.connect_peer((host, port))
            net.record("peer", f"{host}:{port}", "nym" if self.proxy else "direct")
        return self.handle

    def wait(self, timeout: float, progress=None) -> bool:
        t0 = time.time()
        while time.time() - t0 < timeout:
            s = self.handle.status()
            if progress:
                progress(s)
            if s.is_finished or s.is_seeding:
                return True
            time.sleep(0.5)
        return False

    def close(self):
        if self.handle is not None:
            self.ses.remove_torrent(self.handle)
        del self.ses
