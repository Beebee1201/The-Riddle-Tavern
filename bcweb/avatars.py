"""Only catalog IDs cross the cosmetic channel; never arbitrary asset URLs."""

import json
from pathlib import Path

CATALOG = json.loads((Path(__file__).resolve().parent.parent / "web" / "assets" /
                      "avatar-catalog.json").read_text(encoding="utf-8"))
DEFAULT = CATALOG["default"]
OPTIONS = CATALOG["options"]


def normalize(value):
    if (not isinstance(value, dict) or type(value.get("version")) is not int
            or value["version"] not in (1, DEFAULT["version"])):
        return dict(DEFAULT)
    result = {"version": DEFAULT["version"], **{
        k: value.get(k) if value.get(k) in choices else DEFAULT[k]
        for k, choices in OPTIONS.items()}}
    if result["shirt"] not in CATALOG["layers"]["shirt"][result["body"]]:
        result["shirt"] = DEFAULT["shirt"]
    return result
