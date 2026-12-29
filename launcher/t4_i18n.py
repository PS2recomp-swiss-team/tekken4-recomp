"""Use one locale for the game launcher, controls and lobby."""
import json
from pathlib import Path

from t4lobby import i18n
from t4lobby.i18n import N_

_here = Path(__file__).resolve().parent
_catalog = {}


def catalogs():
    for filename in ("dialog_languages.json", "languages.json", "control_languages.json", "update_languages.json"):
        yield json.loads((_here / filename).read_text(encoding="utf-8-sig"))


def init(choice):
    lang = i18n.init(choice)
    _catalog.clear()
    for catalog in catalogs():
        _catalog.update(catalog.get(lang, {}))
    return lang


def t(text, /, **values):
    if text in _catalog:
        result = _catalog[text]
        return result.format(**values) if values else result
    return i18n.t(text, **values)
