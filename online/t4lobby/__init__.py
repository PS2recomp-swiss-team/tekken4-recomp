"""Tekken 4 Online client, based on T5DR Online."""
__version__ = "0.1.0"

from .proto import PROTO_VERSION, DEFAULT_PORT, LobbyError  # noqa: F401
from .buildid import BuildInfo  # noqa: F401


def __getattr__(name):
    # Lazy: importing the package for the server must not pull in client code and vice versa.
    if name == "LobbyClient":
        from .client import LobbyClient
        return LobbyClient
    if name == "MatchTicket":
        from .handover import MatchTicket
        return MatchTicket
    raise AttributeError(name)
