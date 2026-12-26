# The game environment is defined in t4game.
from dataclasses import dataclass, field

from .i18n import N_, t


def match_unlocks(msg):
    """The match kind's unlocks for both games (T5_NET_UNLOCKS), from the lobby's match_start event -- the same
    on both PCs, never one player's setting. Competitive matches (ranked, a tournament set's games) stay as a
    fresh save: "closed" -- change it here to offer Jinpachi and the random cell there too. Everything else
    (casual quick matches, rooms, friend invites, their rematches): "open"."""
    if not isinstance(msg, dict) or msg.get("ranked") or ((msg.get("set") or {}).get("tournament")):
        return "closed"
    return "open"


def match_casual(msg):
    """Is this a casual match, where "Always see me on the left" counts (T5_NET_CASUAL, docs/NETPLAY.md "Always
    left")? The matches the players chose each other for -- the server marks them with match_start "casual" (a
    challenge, a friend's invite, a room that is not ranked, and their rematches; server/casual.py _casual_match).
    Never ranked, the Quick queue or a tournament set's game: there the sides stay the server's coin and both
    players see the game's own picture (the owner's rule, 1.1.9)."""
    if not isinstance(msg, dict) or msg.get("ranked") or ((msg.get("set") or {}).get("tournament")):
        return False
    return bool(msg.get("casual"))


@dataclass
class MatchTicket:
    match_id: str
    role: str                 # host | join
    slot: int                 # 0 = P1, 1 = P2
    local_port: int
    peer: tuple               # (ip, port) the game sends to
    path: str                 # direct | lan | relay
    rtt_ms: float
    jitter_ms: float
    delay: int
    rounds: int = 3
    ranked: bool = False
    opponent: dict = field(default_factory=dict)
    build: str = ""
    seed: int = 0
    result_file: str = ""
    timeout: int = 20
    key: str = field(default="", repr=False)
    input_delay: object = None   # ranked: the server's fixed rollback input delay (frames); None = the player's setting
    relay_name: str = ""         # path relay through a regional relay node: its name (the lobby server's own relay: "")
    unlocks: str = "closed"      # T5_NET_UNLOCKS: match_unlocks() of the match_start event
    casual: bool = False         # T5_NET_CASUAL: match_casual() of the match_start event
    _dup_socket: object = field(default=None, repr=False)

    def game_env(self, result_file=None):
        from .t4game import game_env
        return game_env(self, result_file=result_file)

    def release_socket(self):
        if self._dup_socket is not None:
            self._dup_socket.close()
            self._dup_socket = None

    def summary(self):
        how = {"direct": N_("direct connection"), "lan": N_("local network"), "relay": N_("through the lobby server")}
        if self.path == "relay" and self.relay_name:
            way = t("through the relay server {name}", name=self.relay_name)
        else:
            way = t(how[self.path]) if self.path in how else self.path
        return t("{name} -- {how}, ping {ms} ms, input delay {delay}", name=self.opponent.get("name", "?"),
                 how=way, ms=f"{self.rtt_ms:.0f}", delay=self.delay)

