"""Test clean/overlay installs under a temporary path. Does not run the game."""
import argparse
import time
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import shutil
import re
import zipfile
import os
import build_release as builder
import assets


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def extract(archive, root):
    with zipfile.ZipFile(archive) as zf:
        used = set()
        for name in zf.namelist():
            require(not Path(name).drive and not name.startswith("/") and "\\" not in name
                    and ".." not in name.split("/") and name.lower() not in used, name)
            used.add(name.lower())
        zf.extractall(root)


def run(args):
    bundle = args.package.resolve()
    meta = json.loads((bundle / "RELEASE_MANIFEST.json").read_bytes())
    lock = json.loads((bundle / "release.lock.json").read_bytes())
    require(meta["input_sha256"] == builder.sha256_bytes(assets.encode(lock)), "wrong lock")
    for k in ("archive", "sources_archive"):
        require(builder.sha256_file(bundle / meta[k]) == meta[k + "_sha256"], k)
    files = {f["path"]: f["sha256"] for f in meta["files"]}
    require(files == {**{k: v["sha256"] for k, v in lock["files"].items()},
                      builder.RECEIPT: files[builder.RECEIPT]}, "manifest differs from lock")
    expected = {p.name: builder.sha256_file(p) for p in (args.game / "TT/inject").glob("*.dds")}
    vendor = builder.REPO_ROOT / "packaging/vendor_bin/TT/inject"
    conflicts = [name for name, digest in expected.items()
                 if (vendor / name).exists() and builder.sha256_file(vendor / name) != digest]
    results = {}
    for mode in ("clean", "upgrade"):
        with tempfile.TemporaryDirectory(dir=args.scratch, prefix=mode + "-") as folder:
            root = Path(folder).resolve()
            base = root / "scripts/AigisKR"
            protected = ("data/overrides.json", "cache/hdtrans_cache.jsonl",
                         "hdtrans/hdtrans-data/user/userdict.txt")
            if mode == "upgrade":
                extract(args.previous, root)
                require((base / "data/knowledge/manifest_v0_1.json").exists(), "no prior KL")
                for rel in protected:
                    p = base / rel
                    p.parent.mkdir(exist_ok=True, parents=True)
                    p.write_bytes(b"{}\n")
            extract(bundle / meta["archive"], root)
            for rel, digest in files.items():
                require(builder.sha256_file(root / rel) == digest, rel)
            if mode == "clean":
                require({p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} == set(files),
                        "unexpected files")
            else:
                require(all((base / p).read_bytes() == b"{}\n" for p in protected), "user data lost")
            receipt = json.loads((root / builder.RECEIPT).read_bytes())
            require(receipt["generations"] == lock["generations"] and receipt["version"] == lock["version"], "receipt")
            dds = {p.name: builder.sha256_file(p) for p in (root / "TT/inject").glob("*.dds")}
            require(expected.items() <= dds.items(), "DDS differs from reference installation")
            index = json.loads((root / "TT/texture_manifest_r2.json").read_bytes())
            summary, dims = assets.summarize(index["roles"])
            require(summary == index["summary"] and {h+".dds" for h in dims} == set(dds), "summary")
            for name in ("translations.json", "templates.json", "notices.json"):
                require((base / "data" / name).read_bytes() ==
                        (args.game / "scripts/AigisKR/data" / name).read_bytes(), name)
            for p in (base / "data/knowledge").glob("*.json"):
                if "v0_1" not in p.name:
                    require(p.read_bytes() == (args.game / "scripts/AigisKR/data/knowledge" / p.name).read_bytes(), p)
            for rel in files:
                if rel.endswith(".png") or rel.endswith("/recipes.json"):
                    require(builder.sha256_file(args.game / rel) == files[rel], rel)
            require(not (root / "TT/rebase_bank/watch_state.json").exists(), "developer state shipped")
            # Only copied resource archives are visible to the updater.
            rules = json.loads((root / "TT/rebase_bank/recipes.json").read_bytes())
            rels = {a.get("rel_path") or ".cache/" + a["cache_key"] for a in rules["watch_atlases"]}
            # Exercise automatic discovery too. A test limited to watch_atlases
            # silently omitted 1,203 inputs including new rotating banners.
            for folder in (args.game, args.game / ".cache"):
                if folder.is_dir():
                    rels.update(p.relative_to(args.game).as_posix() for p in folder.iterdir()
                                if re.fullmatch("[0-9a-fA-F]{64}", p.name)
                                and p.is_file() and not p.is_symlink())
            for rel in rels:
                p = (root / rel).resolve()
                require(p.is_relative_to(root), rel)
                if (args.game / rel).is_file():
                    p.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(args.game / rel, p)
            log = args.scratch / (mode + ".log")
            with log.open("wb") as out:
                timings = []
                for _ in range(2):
                    start = time.perf_counter()
                    proc = subprocess.run([base / "bin/AigisKR.TextureUpdate.exe", "--once"], cwd=root,
                                          timeout=180, stdout=out, stderr=subprocess.STDOUT)
                    require(proc.returncode in (0,3), "updater failed")
                    state = json.loads((root / "TT/texture_update.json").read_bytes())
                    require(state["generation"] == receipt["textures"]["worker_generation"], "seed mismatch")
                    require(state["cached"] == state["examined"] and not state["written"], "seed not reused")
                    timings.append(round(time.perf_counter() - start, 3))
                env = dict(os.environ, TEMP=str(root), TMP=str(root))
                subprocess.run([args.tests.resolve(), "data/translations_test/r0_sample.json", base],
                               cwd=builder.REPO_ROOT, env=env, stdout=out, stderr=subprocess.STDOUT,
                               timeout=100, check=True)
            text = log.read_text("utf8", errors="replace")
            require("v0.3 KnowledgeLayer loads manifest.json" in text and "Real Host Initialize" in text, log)
            require(state["status"] in ("PARTIAL", "APPLIED") and not state["missing"] and
                    not state.get("waiting") and state["examined"] > 0, "unexpected status")
            require(not state["overlays"], "unexpected post-install DDS repair")
            unresolved = state["review"]
            require(all(builder.sha256_file(root / rel) == digest for rel, digest in files.items()),
                    "runtime modified released files")
            results[mode] = dict(files=len(files), dds=len(expected), new_dds=len(dds.keys()-expected.keys()),
                                 vendor_conflicts_resolved=len(conflicts), protected=len(protected) if mode=="upgrade" else 0,
                                 rebase_seconds=timings, rebase_unresolved=unresolved, log=log.name,
                                 examined=state["examined"], matched=state["matched"], regions=state["regions"],
                                 core_passes=text.count("PASS:"), core_and_host="passed")
            print(mode, results[mode], flush=True)
    (args.scratch / "verification.json").write_bytes(assets.encode(results))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for arg in ("package", "game", "previous", "tests", "scratch"):
        ap.add_argument(arg, type=Path)
    run(ap.parse_args())
