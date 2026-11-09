"""Fetch the curated LPC expansion and maintain per-file source/credit hashes.

Run only when updating the bundled art; normal users never need this script.
Downloads are PNG data from the official upstream, not executable code.
"""
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://raw.githubusercontent.com/LiberatedPixelCup/Universal-LPC-Spritesheet-Character-Generator/master/spritesheets/"

SOURCES = {"body-female": "body/bodies/female/walk.png"}
SOURCES.update({"hair-long-left": "hair/extensions/bangs/xlong_bangl/adult/walk.png",
                "hair-long-right": "hair/extensions/bangs/xlong_bangr/adult/walk.png"})
COLORED = {"shirt-female-blouse", "shirt-female-robe", "shirt-female-dress", "hat-wizard", "hat-pirate"}
for name, upstream in {
    "pixie": "pixie", "bob": "bob", "pigtails": "pigtails", "pigtails-bangs": "pigtails_bangs",
    "bangslong": "bangslong", "long-straight": "long_straight", "curly-long": "curly_long",
    "curly-short": "curly_short", "half-up": "half_up", "bangs-bun": "bangs_bun", "loose": "loose", "afro": "afro",
}.items():
    SOURCES[f"hair-{name}"] = f"hair/{upstream}/adult/walk.png"
TOPS = {
    "tshirt": "shortsleeve/tshirt", "longsleeve": "longsleeve/longsleeve",
    "cardigan": "longsleeve/longsleeve2_cardigan", "polo": "shortsleeve/shortsleeve_polo",
    "vneck": "shortsleeve/tshirt_vneck", "buttoned": "longsleeve/longsleeve2_buttoned",
    "scoop": "shortsleeve/tshirt_scoop", "tank": "sleeveless/sleeveless2",
}
for body in ("male", "female"):
    for name, path in TOPS.items():
        if body == "male" and name in ("tshirt", "longsleeve", "cardigan"):
            continue
        SOURCES[f"shirt-{body}-{name}"] = f"torso/clothes/{path}/{body}/walk.png"
    thin = "thin" if body == "female" else "male"
    for name, path in {"shorts": "shorts/shorts", "skirt": "skirts/plain"}.items():
        SOURCES[f"bottom-{body}-{name}"] = f"legs/{path}/{thin}/walk.png"
    if body == "female":
        SOURCES["bottom-female-pants"] = "legs/pants/thin/walk.png"
        for name, path in {"boots": "basic", "shoes": "revised"}.items():
            SOURCES[f"shoes-female-{name}"] = f"feet/shoes/{path}/thin/walk.png"
for name, path in {"blouse": "torso/clothes/blouse/female", "robe": "torso/clothes/robe/female",
                   "dress": "dress/bodice/female"}.items():
    SOURCES[f"shirt-female-{name}"] = path + "/walk.png"
SOURCES["dress-skirt"] = "legs/skirts/belle/thin/walk.png"
for name, path in {"headband": "headband/thick", "tiara": "formal/tiara", "crown": "formal/crown",
                   "wizard": "magic/wizard/base", "pirate": "pirate/tricorne/basic"}.items():
    SOURCES[f"hat-{name}"] = f"hat/{path}/adult/walk.png"


def main():
    credit_path = ROOT / "assets" / "SELECTED-CREDITS.csv"
    existing = list(csv.DictReader(credit_path.open(encoding="utf-8")))
    known = {r["local_file"]: r for r in existing}
    credit_by_path = {r["filename"].strip(): r for r in csv.DictReader(
        (ROOT / "assets" / "LPC-CREDITS.csv").open(encoding="utf-8-sig"))}
    for source in SOURCES.values():
        if source not in credit_by_path:
            raise ValueError(f"Missing upstream credit: {source}")

    def fetch(item):
        name, source = item
        download = source.removesuffix(".png") + "/white.png" if name in COLORED else source
        path = ROOT / "web" / "assets" / "lpc" / (name + ".png")
        relative = path.relative_to(ROOT).as_posix()
        if not path.exists() or known.get(relative, {}).get("source_file") != download:
            data = urllib.request.urlopen(BASE + download, timeout=35).read()
            if not data.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError(f"Not a PNG: {source}")
            path.write_bytes(data)
        r = credit_by_path[source]
        choices = [s.strip() for s in r["licenses"].split(",")]
        selected = next(x for x in ("OGA-BY 3.0", "OGA-BY 3.0+", "CC-BY-SA 3.0", "CC-BY-SA 4.0", "CC-BY 4.0", "CC0") if x in choices)
        return {"local_file": path.relative_to(ROOT).as_posix(), "source_file": download,
                "authors": r["authors"].strip(), "licenses": r["licenses"].strip(), "selected_license": selected,
                "urls": r["urls"].strip(), "notes": r["notes"].strip(),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

    with ThreadPoolExecutor(max_workers=6) as pool:
        new = list(pool.map(fetch, SOURCES.items()))
    combined = {r["local_file"]: r for r in existing + new}
    with credit_path.open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(existing[0]))
        writer.writeheader()
        writer.writerows(combined[k] for k in sorted(combined))
    print(f"Bundled {len(combined)} PNG layers with source credits; added/verified {len(new)} expansion layers.")


if __name__ == "__main__":
    main()
