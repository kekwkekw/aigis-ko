"""Compute content-based first-run shortcuts from original files, never from watch_state."""
import argparse
import hashlib
import json
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "packaging/TT"))
import auto_rebase as ar


def inspect_group(args):
    path, atlases = args
    original = hashlib.sha256(path.read_bytes()).hexdigest()
    cache = {}
    hashes = {}
    for atlas in atlases:
        im, _ = ar.extract_atx(path, atlas["member_path"], cache)
        if atlas.get("padded_pot"):
            im = ar.pad_pot(im)
        hashes[atlas["atlas_id"]] = ar.tex_hash(ar.image_to_bgra(im)) + ".dds"
    if hashlib.sha256(path.read_bytes()).hexdigest() != original:
        raise RuntimeError(f"Source changed during scan: {path.name}")
    return original, hashes


def generate(root, dest):
    recipes = (root / "TT/rebase_bank/recipes.json").read_bytes()
    groups = defaultdict(list)
    for atlas in json.loads(recipes)["watch_atlases"]:
        rel = atlas.get("rel_path") or ".cache/" + atlas["cache_key"]
        path = (root / rel).resolve()
        if not path.is_relative_to(root):
            raise ValueError(rel)
        if path.is_file():
            groups[path].append(atlas)
    baseline = {"recipes_sha256": hashlib.sha256(recipes).hexdigest(), "sources": {}}
    with ProcessPoolExecutor(max_workers=5) as pool:
        for digest, mapping in pool.map(inspect_group, groups.items()):
            baseline["sources"].setdefault(digest, {}).update(mapping)
    dest.write_text(json.dumps(baseline, sort_keys=True, indent=2) + "\n", encoding="utf8", newline="\n")
    print(len(groups), "source files;", sum(map(len, baseline["sources"].values())), "atlas variants")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("game", type=Path)
    ap.add_argument("dest", type=Path)
    args = ap.parse_args()
    generate(args.game.resolve(), args.dest)
