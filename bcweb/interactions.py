"""Visible table gestures carried by ordinary, interoperable BC CHAT messages."""
import json
from pathlib import Path

CATALOG = json.loads((Path(__file__).resolve().parents[1] / "web" / "assets" / "interactions.json").read_text(encoding="utf-8"))
COOLDOWN = 1.5


def message(action, target, players, me):
    if not isinstance(action, str) or action not in CATALOG:
        raise ValueError("不支援的角色動作")
    entry = CATALOG[action]
    if target is None:
        return entry["text"]
    if not isinstance(target, str) or target not in players or target == me:
        raise ValueError("請選擇房間內的其他玩家，或對全桌互動")
    return entry["targeted"].replace("{name}", players[target]["name"])
