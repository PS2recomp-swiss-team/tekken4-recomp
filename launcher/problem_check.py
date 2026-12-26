"""Local, read-only checks for a failed T4 build or play session."""
from pathlib import Path
import re

import t4core as core
from t4_i18n import N_


class Finding:
    """One known problem: `title` and `fix` are English templates (N_) filled with `values`; `found` says what
    was seen and where (a template too); `help` a local help file; `kind` 'problem' or 'hint'."""

    def __init__(self, key, title, fix, found="", values=None, help=None, kind="problem"):
        self.key, self.title, self.fix, self.found = key, title, fix, found
        self.values = dict(values or {})
        self.help = help
        self.kind = kind

    def text(self, translate=None):
        """(title, found, fix) filled in, through the translation function when given."""
        tr = translate or (lambda s, **v: s.format(**v) if v else s)
        return tuple(tr(s, **self.values) if s else "" for s in (self.title, self.found, self.fix))

    def __repr__(self):
        return f"Finding({self.key!r})"


def check(out_dir, facts=None, fw=None):
    root = Path(out_dir)
    facts = facts or {}
    build = core.tail_lines(root / "logs/build_game.log", 80)
    play = core.tail_lines(root / "logs/launcher/last_run.log", 1800)
    results = []
    if facts.get("iso") and not Path(facts["iso"]).is_file():
        results.append(Finding("disc", N_("Choose your Tekken 4 (USA) ISO"),
                               N_("Open Build and choose your Tekken 4 USA disc image.")))
    if any(line.startswith("FAILED at step") for line in build):
        fix = (N_("Free up space and try again.") if any(
            re.search(r"not enough space|No space left|WinError 112", row, re.I) for row in build)
               else N_("Check the build log, then press BUILD GAME again."))
        results.append(Finding("build", N_("The build stopped."), fix))
    state = core.online_state(play)
    if state in ("offline", "peer_lost", "timeout", "port_busy", "peer"):
        results.append(Finding("connection", N_("Connection lost"), N_("Check your network or VPN connection.")))
    if state in ("desync", "mismatch", "identity"):
        results.append(Finding("sync", N_("The game files do not match."),
                               N_("Both players need the same Tekken 4 version and the same USA disc image. Update both, build again.")))
    perf = core.fight_performance(play)
    if perf and perf["game_speed"] < 95:
        results.append(Finding("slow", N_("Fight speed {speed}%"), N_("Try Low under Settings > Internal resolution."),
                               values={"speed": perf["game_speed"]}, kind="hint"))
    return results
