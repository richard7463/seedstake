"""Built-in seeder (libtorrent) for miners who do not want a separate BT client."""

from __future__ import annotations

import time


def _lt():
    try:
        import libtorrent as lt  # type: ignore
    except ImportError as e:  # pragma: no cover
        raise SystemExit("libtorrent is required for `seed`: pip install libtorrent") from e
    return lt


class Seeder:
    def __init__(self, listen: str = "0.0.0.0:6881", public: bool = True, announce: bool = True):
        """public: DHT and port mapping. announce: contact the torrent's trackers. A sealed miner turns
        both off, so its address is never published to a swarm: only the committee it sealed to knows it."""
        lt = _lt()
        self.lt = lt
        settings = {
            "listen_interfaces": listen,
            "enable_dht": public,
            "enable_lsd": False,
            "enable_upnp": public,
            "enable_natpmp": public,
            "allow_multiple_connections_per_ip": True,
            "alert_mask": lt.alert.category_t.error_notification | lt.alert.category_t.status_notification,
            "unchoke_slots_limit": 64,
            "user_agent": "seedstake-seeder/0.1",
        }
        self.ses = lt.session(settings)
        self.handles = []
        self.announce = announce

    def add(self, torrent_path: str, save_path: str):
        lt = self.lt
        ti = lt.torrent_info(torrent_path)
        params = lt.add_torrent_params()
        params.ti = ti
        params.save_path = save_path
        if not self.announce:
            params.trackers = []
            # not auto-managed, so it must not start paused either, or nothing would ever resume it
            params.flags &= ~lt.torrent_flags.auto_managed
            params.flags &= ~lt.torrent_flags.paused
        h = self.ses.add_torrent(params)
        if not self.announce:
            for t in h.trackers():
                h.replace_trackers([])
                break
        h.force_recheck()
        self.handles.append(h)
        return h

    def wait_seeding(self, timeout: float = 120.0) -> bool:
        t0 = time.time()
        while time.time() - t0 < timeout:
            states = [h.status() for h in self.handles]
            if all(s.is_seeding for s in states):
                return True
            time.sleep(0.2)
        return False

    def status_lines(self) -> list[str]:
        out = []
        for h in self.handles:
            s = h.status()
            out.append(
                f"{s.name}: {'seeding' if s.is_seeding else s.state} "
                f"{s.progress * 100:.1f}% up {s.upload_rate / 1e6:.2f} MB/s peers {s.num_peers}"
            )
        return out

    @property
    def port(self) -> int:
        return self.ses.listen_port()

    def close(self) -> None:
        for h in self.handles:
            self.ses.remove_torrent(h)
        self.handles.clear()
        del self.ses
