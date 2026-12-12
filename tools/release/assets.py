"""Enumerate only referenced assets from a single installation or an extracted package."""
import hashlib
import json
import re
import struct
import sys
from pathlib import Path
from PIL import Image

TT = Path(__file__).resolve().parents[2] / "packaging/TT"
sys.path.insert(0, str(TT))
from texture_index import summarize


def encode(doc):
    return (json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def texture_inputs(root):
    manifest = json.loads((root / "texture_manifest_r2.json").read_bytes())
    for role in manifest["roles"]:
        role.pop("source_png", None)
    manifest["summary"], dims = summarize(manifest["roles"])
    files = {"TT/texture_manifest_r2.json": encode(manifest)}
    for h in dims:
        files[f"TT/inject/{h}.dds"] = root / "inject" / (h + ".dds")

    recipes = (root / "rebase_bank/recipes.json").read_bytes()
    rules = json.loads(recipes)
    files["TT/rebase_bank/recipes.json"] = recipes
    sizes = {}

    def register(name, size):
        if not re.fullmatch(r"frames/[a-zA-Z0-9_.-]+\.png", name):
            raise ValueError(f"Unsafe frame path: {name}")
        rel = "TT/rebase_bank/" + name
        if sizes.setdefault(rel, tuple(size)) != tuple(size):
            raise ValueError(f"Inconsistent frame size: {rel}")
        files[rel] = root / "rebase_bank" / name

    for key, entry in rules["exact_bank"].items():
        if not re.fullmatch("[a-f0-9]{64}", key):
            raise ValueError(f"Bad vanilla hash: {key}")
        register(entry["png"], entry.get("size") or (entry["w"], entry["h"]))
    for rule in rules["partial_rules"]:
        register(rule["png"], rule["paste_rect"][2:])
        if "anchor_png" in rule:
            register(rule["anchor_png"], rule["anchor_rect"][2:])
    for name in ("bindings.json", "seed.index"):
        files["TT/rebase_bank/" + name] = (root / "rebase_bank" / name).read_bytes()
    if files["TT/rebase_bank/bindings.json"] != (TT / "bindings.json").read_bytes():
        raise ValueError("Unreviewed frame bindings")
    baseline = (TT / "baseline.json").read_bytes()
    seed = json.loads(baseline)
    if seed["recipes_sha256"] != hashlib.sha256(recipes).hexdigest():
        raise ValueError("Recipes changed. Recompute baseline.")
    ids = {a["atlas_id"] for a in rules["watch_atlases"]}
    known = {aid: name for mapping in seed["sources"].values() for aid, name in mapping.items()}
    if not ids or len(ids) != len(rules["watch_atlases"]) or not known.keys() <= ids:
        raise ValueError("Inconsistent atlas IDs")

    stats = dict(manifest["summary"], exact_keys=len(rules["exact_bank"]), frame_files=len(sizes),
                 partial_rules=len(rules["partial_rules"]), watched=len(ids), mapped=len(known),
                 missing_dds=sorted(k for k, v in known.items() if "TT/inject/" + v not in files))
    return files, dims, sizes, stats


def verify_image(rel, raw, dims, sizes):
    if rel.endswith(".dds"):
        w, h = dims[Path(rel).stem]
        if (raw[:4] != b"DDS " or len(raw) != 148 + w * h * 4
                or struct.unpack_from("<II", raw, 12) != (h, w)
                or raw[84:88] != b"DX10" or struct.unpack_from("<I", raw, 128)[0] != 87):
            raise ValueError(f"Invalid DDS header or payload: {rel}")
    elif rel in sizes:
        from io import BytesIO
        with Image.open(BytesIO(raw)) as im:
            if im.format != "PNG" or im.size != sizes[rel]:
                raise ValueError(f"Invalid frame {rel} {im.size} vs {sizes[rel]}")
            im.verify()
