import csv
import hashlib
from pathlib import Path
import struct
import unittest

from bcweb.avatars import CATALOG, DEFAULT, normalize

ROOT = Path(__file__).resolve().parent.parent


class AvatarCatalogTests(unittest.TestCase):
    def test_legacy_profile_keeps_appearance_and_gets_new_defaults(self):
        old = {"version": 1, "skin": "dark", "face": "female", "hair": "bangs",
               "hairColor": "gold", "shirt": "cardigan", "shirtColor": "blue",
               "pantsColor": "brown", "shoes": "shoes"}
        result = normalize(old)
        self.assertEqual(result["version"], 2)
        for key, value in old.items():
            if key != "version":
                self.assertEqual(result[key], value)
        self.assertEqual(result["body"], "male")  # Old profiles used this body.
        self.assertEqual(result["bottom"], "pants")
        self.assertEqual(result["hat"], "none")

    def test_female_outfits_survive_normalization_and_require_matching_body(self):
        for outfit in ("blouse", "robe", "dress"):
            with self.subTest(outfit=outfit):
                female = {**DEFAULT, "body": "female", "face": "female", "shirt": outfit,
                          "hair": "pigtails", "hat": "tiara"}
                self.assertEqual(normalize(female), female)
                self.assertEqual(normalize({**female, "body": "male"})["shirt"], "tshirt")

    def test_unknown_schema_and_untrusted_asset_paths_fall_back(self):
        self.assertEqual(normalize({"version": True, "body": "female"}), DEFAULT)
        self.assertEqual(normalize({"version": 3, "body": "female"}), DEFAULT)
        result = normalize({**DEFAULT, "body": "../../secret", "hair": "https://untrusted/x.png", "hat": ["crown"]})
        self.assertEqual(result, DEFAULT)

    def test_all_render_layers_exist_have_frames_and_attribution_hashes(self):
        def strings(value):
            if isinstance(value, str):
                yield value
            elif isinstance(value, dict):
                for item in value.values():
                    yield from strings(item)
            elif isinstance(value, list):
                for item in value:
                    yield from strings(item)
        referenced = set(strings(CATALOG["layers"])) | set(strings(CATALOG["fullOutfits"]))
        with (ROOT / "assets" / "SELECTED-CREDITS.csv").open(encoding="utf-8") as f:
            credits = {r["local_file"]: r for r in csv.DictReader(f)}
        for name in referenced:
            with self.subTest(layer=name):
                relative = f"web/assets/lpc/{name}.png"
                data = (ROOT / relative).read_bytes()
                self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
                width, height = struct.unpack(">II", data[16:24])
                self.assertGreaterEqual(width, 576)  # Nine walk frames.
                self.assertGreaterEqual(height, 256)  # Four directions.
                self.assertEqual(credits[relative]["sha256"], hashlib.sha256(data).hexdigest())
                self.assertTrue(credits[relative]["authors"])
                self.assertTrue(credits[relative]["selected_license"])


if __name__ == "__main__":
    unittest.main()
