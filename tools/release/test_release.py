"""Small offline regression suite for the freeze/build boundary."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch
import assets
import build_release as builder
import auto_rebase


class ReleaseTests(unittest.TestCase):
    def test_drift_rejected(self):
        with patch.object(builder, "inputs", return_value=iter([("TT/inject/a.dds", b"changed", {})])):
            with self.assertRaisesRegex(ValueError, "Unapproved input"):
                builder.inspect_inputs(None, None, expected={"files": {"TT/inject/a.dds": {}}})

    def test_missing_approved_image_does_not_use_vendor(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / "lost.dds"
            with patch.object(builder, "collect_payload_map", return_value={}), patch.object(
                    assets, "texture_inputs", return_value=({"TT/inject/lost.dds": target}, {}, {}, {})):
                with self.assertRaises(FileNotFoundError):
                    list(builder.inputs(None, Path(temp)))

    def test_dds_size(self):
        with self.assertRaises(ValueError):
            assets.verify_image("TT/inject/test.dds", b"DDS ", {"test": (4, 5)}, {})

    def test_profile_paths(self):
        for path in ("D:/Users/test/Downloads", r"C:\Users\test\Desktop"):
            for encoding in ("utf8", "utf-16le"):
                self.assertTrue(builder.scan_binary_and_text("file.json", path.encode(encoding)))

    def test_version_rejected(self):
        with patch.object(builder, "collect_payload_map", return_value={"scripts/AigisKR.asi": b"MZold"}), patch.object(
                assets, "texture_inputs", return_value=({}, {}, {}, {})):
            with self.assertRaisesRegex(ValueError, "Expected build"):
                list(builder.inputs(None, Path(".")))

    def test_updater_summary_and_duplicate(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "m.json"
            path.write_text('{"summary":{"unique_hashes":999},"roles":[]}', encoding="utf8")
            row = dict(new_hash="A"*16, role_prefix="a", ui_owner="a", width=23, height=24,
                       exact_hits=1, partial_hits=0)
            self.assertTrue(auto_rebase.update_manifest_file(path, [row, row]))
            doc = json.loads(path.read_bytes())
            self.assertEqual(doc["summary"]["unique_hashes"], 1)
            self.assertEqual(doc["summary"]["roles_total"], 1)
            with self.assertRaises(ValueError):
                assets.summarize(doc["roles"] + [dict(doc["roles"][0], width=22)])

    def test_bad_frame_ref(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            h = "A"*16
            role = dict(role="a", status="CONFIRMED", all_hashes=[h], canonical_dds=h + ".dds",
                        shared_hashes=[], vanilla_hashes=[h], legacy_hashes=[], width=1, height=1)
            (root / "texture_manifest_r2.json").write_bytes(assets.encode({"roles":[role]}))
            (root / "rebase_bank").mkdir()
            recipes = {"exact_bank":{"a"*64:{"png":"../personal.png", "size":[1,1]}}}
            (root / "rebase_bank/recipes.json").write_bytes(assets.encode(recipes))
            with self.assertRaisesRegex(ValueError, "Unsafe frame path"):
                assets.texture_inputs(root)


if __name__ == "__main__":
    unittest.main()
