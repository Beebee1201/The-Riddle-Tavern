"""Shared walk-map geometry. Coordinates describe a character's feet."""
import json
import math
from pathlib import Path

MAP = json.loads((Path(__file__).resolve().parents[1] / "web/assets/tavern-map.json").read_text(encoding="utf-8"))
DIRECTIONS = ("up", "left", "down", "right")


def walkable(x, y):
    b, radius = MAP["bounds"], MAP["radius"]
    return (b["left"] <= x <= b["right"] and b["top"] <= y <= b["bottom"]
            and not any(o["x"] - radius < x < o["x"] + o["w"] + radius
                        and o["y"] - radius < y < o["y"] + o["h"] + radius
                        for o in MAP["obstacles"]))


def clear_path(a, b):
    """Sample the whole segment so a legal endpoint cannot jump through furniture."""
    steps = max(1, math.ceil(math.hypot(b["x"] - a["x"], b["y"] - a["y"]) / 5))
    return all(walkable(a["x"] + (b["x"] - a["x"]) * i / steps,
                        a["y"] + (b["y"] - a["y"]) * i / steps) for i in range(steps + 1))


def spawn(index):
    return {**MAP["spawns"][index % len(MAP["spawns"])] , "direction": "down", "moving": False}


def valid_move(data, previous, elapsed):
    """Validate decorative movement using server time and shared pixel geometry.

    Capping elapsed time prevents a long pause from granting an instant dash;
    the small distance allowance tolerates normal network batching. Coordinates
    are the character's feet and never participate in BC/1.0 game adjudication.
    """
    if not isinstance(data, dict):
        return None
    x, y = data.get("x"), data.get("y")
    if (type(x) not in (int, float) or type(y) not in (int, float)
            or not math.isfinite(x) or not math.isfinite(y)
            or data.get("direction") not in DIRECTIONS or type(data.get("moving")) is not bool):
        return None
    point = {"x": round(x, 1), "y": round(y, 1), "direction": data["direction"], "moving": data["moving"]}
    distance = math.hypot(point["x"] - previous["x"], point["y"] - previous["y"])
    if distance > MAP["speed"] * min(max(elapsed, 0), .5) + 10 or not clear_path(previous, point):
        return None
    return point
