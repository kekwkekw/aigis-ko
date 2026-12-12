#!/usr/bin/env python3
"""Standalone automatic texture rebaser for AigisKR.

Detects weekly game-patch hash drift in `.cache/` ALAR/ALTX archives, transplants
verified canonical Korean UI sprites from `TT/rebase_bank/` onto fresh vanilla
atlases by exact vanilla-frame SHA256 (plus safe partial-region rules), writes
DX10 BGRA8 DDS files into `TT/inject/`, syncs manifests, and records fast-stat
metadata in `TT/rebase_bank/watch_state.json` for `AigisKR.asi` startup checks.

Zero external repository dependencies beyond Python stdlib + lz4 + numpy + Pillow.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import struct
import sys
from pathlib import Path

import lz4.frame
import numpy as np
from PIL import Image
from texture_index import summarize

WINDOWS_EPOCH_OFFSET_100NS = 116444736000000000

DX10_FORMAT_B8G8R8A8_UNORM = 87
DDS_MAGIC = b"DDS "
DDSD_CAPS = 0x1
DDSD_HEIGHT = 0x2
DDSD_WIDTH = 0x4
DDSD_PIXELFORMAT = 0x1000
DDPF_FOURCC = 0x4
DDSCAPS_TEXTURE = 0x1000
D3D10_RESOURCE_DIMENSION_TEXTURE2D = 3


def read_cstr(buf: bytes, pos: int) -> tuple[str, int]:
    end = buf.find(b"\0", pos)
    if end < 0:
        raise ValueError("unterminated string")
    return buf[pos:end].decode("utf-8", "replace"), end + 1


def parse_alar(buf: bytes) -> list[tuple[str, int, int]]:
    if buf[:4] != b"ALAR":
        raise ValueError(f"not ALAR: {buf[:4]!r}")
    version = buf[4]
    count = struct.unpack_from("<H", buf, 6)[0]
    entries = []
    if version == 3:
        p = (0x12 + 2 * count + 3) & ~3
        for _ in range(count):
            _, _, addr, size = struct.unpack_from("<HHII", buf, p)
            p += 18
            name, p = read_cstr(buf, p)
            p = (p + 3) & ~3
            entries.append((name, addr, size))
    elif version == 2:
        p = 0x10
        for _ in range(count):
            _, _, addr, size = struct.unpack_from("<HHII", buf, p)
            p += 16
            name, _ = read_cstr(buf, addr - 0x22)
            entries.append((name, addr, size))
    else:
        raise ValueError(f"unsupported ALAR version {version}")
    return entries


def decode_frames(b: bytes) -> list[dict]:
    pos = 0
    result = []
    count = struct.unpack_from("<H", b, 6)[0]
    for delta in struct.unpack_from("<" + "H" * count, b, 12):
        pos = delta if b[4] == 0 else pos + delta
        tex, n, flags = struct.unpack_from("<IHH", b, pos)
        name = b[pos - 32:pos].split(b"\0")[0].decode("utf-8", "replace") if flags & 1 else ""
        if n == 0:
            result.append(dict(name=name, texture_id=tex, frame=0, rect=None))
            continue
        for j in range(n):
            r = struct.unpack_from("<HHHH", b, pos + 8 + 8 * j)
            result.append(dict(name=name, texture_id=tex, frame=j, rect=list(r)))
    return result


def decode_altx(b: bytes) -> dict:
    i = struct.unpack_from("<I", b, 8)[0]
    if b[i:i + 4] != b"ALIG":
        raise ValueError("ALIG header missing")
    fmt = b[i + 8:i + 12]
    w, h = struct.unpack_from("<II", b, i + 16)
    start = struct.unpack_from("<I", b, i + 28)[0]
    raw = b[i + start:]
    n = w * h
    if fmt == b"RGBA":
        rgba = raw[:n * 4]
    elif fmt.startswith(b"PAL"):
        count = struct.unpack_from("<H", b, i + 6)[0]
        palette = np.frombuffer(b[i + 32:i + 32 + count * 4], np.uint8).reshape(-1, 4)
        bits = {b"PAL8": 8, b"PAL6": 16, b"PAL4": 4, b"PAL1": 1}[fmt]
        if bits >= 8:
            idx = np.frombuffer(raw[:n * (bits // 8)], dtype="<u2" if bits == 16 else np.uint8)
        else:
            v = np.frombuffer(raw, np.uint8)
            idx = ((v[:, None] >> np.arange(0, 8, bits)) & ((1 << bits) - 1)).reshape(-1)[:n]
        rgba = palette[idx].tobytes()
    elif fmt == b"ABG4":
        v = np.frombuffer(raw[:n * 2], dtype="<u2")
        rgba = np.stack([(v >> s) & 15 for s in (12, 8, 4, 0)], axis=1).astype(np.uint8).__mul__(17).tobytes()
    else:
        raise ValueError(f"unsupported ALTX format {fmt!r}")
    if len(rgba) != n * 4:
        raise ValueError(f"RGBA length mismatch: {len(rgba)} != {n * 4}")
    return dict(width=w, height=h, rgba=rgba, format=fmt.decode())


def tex_hash(raw_bgra: bytes) -> str:
    h = 0x27D4EB2F165667C5
    mask = (1 << 64) - 1
    pad = (-len(raw_bgra)) % 8
    buf = raw_bgra if pad == 0 else (raw_bgra + b"\0" * pad)
    for (w,) in struct.iter_unpack("<Q", buf):
        h ^= (w * 0x9E3779B185EBCA87) & mask
        h = ((h << 31) | (h >> 33)) & mask
        h = (h * 0xC2B2AE3D27D4EB4F) & mask
    h ^= len(raw_bgra)
    h ^= h >> 33
    h = (h * 0xFF51AFD7ED558CCD) & mask
    h ^= h >> 33
    h = (h * 0xC4CEB9FE1A85EC53) & mask
    h ^= h >> 33
    return f"{h:016X}"


def image_to_bgra(im: Image.Image) -> bytes:
    r, g, b, a = im.split()
    return Image.merge("RGBA", (b, g, r, a)).tobytes()


def pad_pot(im: Image.Image) -> Image.Image:
    pw = 1 << (im.width - 1).bit_length()
    ph = 1 << (im.height - 1).bit_length()
    if (pw, ph) == im.size:
        return im
    out = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    out.paste(im, (0, 0))
    return out


def encode_dx10_bgra8(im: Image.Image) -> bytes:
    im = im.convert("RGBA")
    w, h = im.size
    bgra_pixels = image_to_bgra(im)
    flags = DDSD_CAPS | DDSD_HEIGHT | DDSD_WIDTH | DDSD_PIXELFORMAT
    hdr = struct.pack(
        "<18I",
        124,
        flags,
        h,
        w,
        0,
        1,
        1,
        *([0] * 11),
    )
    pf = struct.pack(
        "<8I",
        32,
        DDPF_FOURCC,
        int.from_bytes(b"DX10", "little"),
        0, 0, 0, 0, 0,
    )
    caps = struct.pack("<5I", DDSCAPS_TEXTURE, 0, 0, 0, 0)
    dx10 = struct.pack(
        "<5I",
        DX10_FORMAT_B8G8R8A8_UNORM,
        D3D10_RESOURCE_DIMENSION_TEXTURE2D,
        0,
        1,
        0,
    )
    return DDS_MAGIC + hdr + pf + caps + dx10 + bgra_pixels


def verify_dx10_bgra8(dds_path: Path, exp_w: int, exp_h: int) -> None:
    raw = dds_path.read_bytes()
    if len(raw) != 148 + exp_w * exp_h * 4 or raw[:4] != DDS_MAGIC:
        raise ValueError(f"{dds_path.name}: invalid DDS size/magic")
    hdr = struct.unpack("<18I", raw[4:76])
    dx10 = struct.unpack("<5I", raw[128:148])
    if hdr[3] != exp_w or hdr[2] != exp_h or dx10[0] != DX10_FORMAT_B8G8R8A8_UNORM:
        raise ValueError(f"{dds_path.name}: header mismatch ({hdr[3]}x{hdr[2]} fmt={dx10[0]})")


def sha_im(im: Image.Image) -> str:
    return hashlib.sha256(f"{im.width}x{im.height}:".encode() + im.tobytes()).hexdigest()


def extract_atx(cache_path: Path, member_path: list[str], archive_cache: dict[Path, bytes]) -> tuple[Image.Image, list[dict]]:
    b = archive_cache.get(cache_path)
    if b is None:
        b = cache_path.read_bytes()
        archive_cache[cache_path] = b
    for name in member_path:
        if b[:4] == b"ALL4":
            b = lz4.frame.decompress(b[12:])
        entries = parse_alar(b)
        match = next((x for x in entries if x[0] == name), None)
        if match is None:
            raise KeyError(f"member {name!r} not found in {cache_path.name}")
        _, o, n = match
        b = b[o:o + n]
    if b[:4] == b"ALL4":
        b = lz4.frame.decompress(b[12:])
    d = decode_altx(b)
    im = Image.frombytes("RGBA", (d["width"], d["height"]), d["rgba"])
    fs = decode_frames(b)
    for f in fs:
        if f["rect"] is None:
            f["rect"] = [0, 0, im.width, im.height]
    return im, fs


def stat_filetime(p: Path) -> tuple[int, int, int]:
    st = p.stat()
    ft = (st.st_mtime_ns // 100) + WINDOWS_EPOCH_OFFSET_100NS
    hi = (ft >> 32) & 0xFFFFFFFF
    lo = ft & 0xFFFFFFFF
    return st.st_size, hi, lo


def atomic_write_bytes(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def atomic_write_text(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def update_manifest_file(manifest_path: Path, updates: list[dict]) -> bool:
    if not manifest_path.is_file() or not updates:
        return False
    data = json.loads(manifest_path.read_text("utf-8"))
    roles = data.setdefault("roles", [])
    existing_hashes = {h.upper() for r in roles for h in r.get("all_hashes", [])}
    changed = False
    now_str = dt.datetime.now().strftime("%Y-%m-%d")

    for u in updates:
        h = u["new_hash"].upper()
        if h in existing_hashes:
            continue
        role_id = f"{u['role_prefix']}__auto_{h[:8].lower()}"
        roles.append({
            "role": role_id,
            "ui_owner": f"{u['ui_owner']} (auto-rebased {now_str})",
            "status": "CONFIRMED",
            "width": u["width"],
            "height": u["height"],
            "format": "DXGI_FORMAT_B8G8R8A8_UNORM",
            "canonical_dds": f"{h}.dds",
            "vanilla_hashes": [h],
            "legacy_hashes": [],
            "shared_hashes": [],
            "all_hashes": [h],
            "notes": (
                f"Auto-rebased on {now_str} from TT/rebase_bank: "
                f"{u['exact_hits']} exact + {u['partial_hits']} partial frames transplanted "
                f"(outside_diff=0, verified DX10 BGRA8)."
            ),
            "source_png": "",
        })
        existing_hashes.add(h)
        changed = True

    if changed:
        data["summary"], _ = summarize(roles)
        atomic_write_text(manifest_path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return changed


def append_log(log_path: Path, lines: list[str]) -> None:
    ts = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with log_path.open("a", encoding="utf-8") as f:
        for line in lines:
            f.write(f"[{ts}] {line}\n")


def main() -> int:
    ap = argparse.ArgumentParser(description="AigisKR automatic texture drift rebaser")
    ap.add_argument("--game-dir", default=None, help="Game root directory (defaults to parent of TT/)")
    ap.add_argument("--check", action="store_true", help="Dry-run: report drift without writing files")
    ap.add_argument("--force", action="store_true", help="Rebuild DDS even if hash already exists in TT/inject")
    ap.add_argument("--quiet", action="store_true", help="Minimal stdout output (log file still written)")
    ap.add_argument("--export-preview", default=None, help="Optional directory to save rebased PNG previews")
    args = ap.parse_args()

    script_dir = Path(__file__).resolve().parent
    game_dir = Path(args.game_dir).resolve() if args.game_dir else script_dir.parent
    tt_dir = game_dir / "TT"
    bank_dir = tt_dir / "rebase_bank"
    inject_dir = tt_dir / "inject"
    cache_dir = game_dir / ".cache"
    recipes_path = bank_dir / "recipes.json"
    state_path = bank_dir / "watch_state.json"
    log_path = tt_dir / "auto_rebase.log"

    if not recipes_path.is_file():
        msg = f"ERROR: recipes.json missing at {recipes_path}"
        append_log(log_path, [msg])
        if not args.quiet:
            print(msg, file=sys.stderr)
        return 2

    recipes = json.loads(recipes_path.read_text("utf-8"))
    watch_atlases = recipes.get("watch_atlases", [])
    exact_bank = recipes.get("exact_bank", {})
    partial_rules = recipes.get("partial_rules", [])

    preview_dir = Path(args.export_preview) if args.export_preview else None
    if preview_dir:
        preview_dir.mkdir(parents=True, exist_ok=True)

    # Cache loaded frame PNGs on demand
    frame_img_cache: dict[str, Image.Image] = {}

    def load_bank_img(rel_path: str) -> Image.Image:
        im = frame_img_cache.get(rel_path)
        if im is None:
            im = Image.open(bank_dir / rel_path).convert("RGBA")
            frame_img_cache[rel_path] = im
        return im

    # Group partial rules by frame_size
    partial_by_size: dict[tuple[int, int], list[dict]] = {}
    for pr in partial_rules:
        sz = (int(pr["frame_size"][0]), int(pr["frame_size"][1]))
        partial_by_size.setdefault(sz, []).append(pr)

    # Check if watch_state already matches every watched .cache file AND every expected DDS exists
    # (Skip full extraction unless drift detected, --force, or --check)
    prev_state = None
    if state_path.is_file() and not args.force:
        try:
            prev_state = json.loads(state_path.read_text("utf-8"))
        except Exception:
            prev_state = None

    def atlas_file_rel(atlas: dict) -> str:
        rp = atlas.get("rel_path")
        return rp if rp else f".cache/{atlas['cache_key']}"

    unique_rels = sorted({atlas_file_rel(a) for a in watch_atlases})
    current_files = []
    missing_keys = 0
    for rel in unique_rels:
        p = game_dir / rel
        if not p.is_file():
            missing_keys += 1
            continue
        sz, hi, lo = stat_filetime(p)
        entry = {"key": Path(rel).name, "size": sz, "ft_hi": hi, "ft_lo": lo}
        if not rel.startswith(".cache/"):
            entry["rel_path"] = rel
        current_files.append(entry)

    if prev_state and not args.force and not args.check and not preview_dir:
        prev_files = prev_state.get("files", [])
        expected_dds = prev_state.get("expected_dds", [])
        if prev_files == current_files and all((inject_dir / d).is_file() for d in expected_dds):
            status = f"UP_TO_DATE (unchanged files={len(current_files)}, DDS present={len(expected_dds)}, unresolved={len(prev_state.get('unresolved', []))})"
            append_log(log_path, [status])
            if not args.quiet:
                print(status)
            return 0

    # Determine which watched files changed vs previous state (if we have a valid previous state)
    prev_by_rel = {
        (f.get("rel_path") or f".cache/{f['key']}"): f
        for f in (prev_state.get("files", []) if prev_state else [])
    }
    prev_atlas_dds = prev_state.get("atlas_dds", {}) if prev_state else {}

    # A portable source digest replaces developer-specific paths and timestamps.
    # Only shortcut an installed DDS for a byte-identical source and recipe set.
    baseline = {}
    source_hashes = {}
    baseline_file = bank_dir / "baseline.json"
    if not (args.force or args.check or preview_dir) and baseline_file.is_file():
        seed = json.loads(baseline_file.read_bytes())
        if seed["recipes_sha256"] == hashlib.sha256(recipes_path.read_bytes()).hexdigest():
            baseline = seed["sources"]

    archive_cache: dict[Path, bytes] = {}
    manifest_updates: list[dict] = []
    atlas_dds: dict[str, str] = {}
    expected_dds_set: set[str] = set()
    log_lines: list[str] = []

    rebased_count = 0
    skipped_existing = 0
    unchanged_fast = 0
    no_hits_count = 0
    error_count = 0

    for atlas in watch_atlases:
        aid = atlas["atlas_id"]
        rel = atlas_file_rel(atlas)
        p = game_dir / rel
        if not p.is_file():
            continue

        # Fast-skip unchanged files if their previously recorded DDS still exists
        if not args.force and not args.check and not preview_dir and rel in prev_by_rel:
            sz, hi, lo = stat_filetime(p)
            pf = prev_by_rel[rel]
            prev_dds = prev_atlas_dds.get(aid)
            if (pf["size"] == sz and pf["ft_hi"] == hi and pf["ft_lo"] == lo
                    and prev_dds and (inject_dir / prev_dds).is_file()):
                atlas_dds[aid] = prev_dds
                expected_dds_set.add(prev_dds)
                unchanged_fast += 1
                continue

        try:
            known = None
            if baseline:
                if rel not in source_hashes:
                    source_hashes[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
                known = baseline.get(source_hashes[rel], {}).get(aid)
                if known and not re.fullmatch(r"[A-F0-9]{16}\.dds", known):
                    raise ValueError("Invalid baseline entry")
                if known and (inject_dir / known).is_file():
                    atlas_dds[aid] = known
                    expected_dds_set.add(known)
                    unchanged_fast += 1
                    continue
            van_im, frames = extract_atx(p, atlas["member_path"], archive_cache)
            if known:
                # Revalidate the actual bytes decoded above. Reuse only the GPU hash,
                # never an old match decision. The bank is still searched below.
                if hashlib.sha256(archive_cache[p]).hexdigest() != source_hashes[rel]:
                    raise ValueError("Source changed during extraction")
                cur_hash = known[:-4]
            else:
                gpu_van = pad_pot(van_im) if atlas.get("padded_pot") else van_im
                cur_hash = tex_hash(image_to_bgra(gpu_van))
            dds_name = f"{cur_hash}.dds"
            dds_path = inject_dir / dds_name

            if dds_path.is_file() and not args.force:
                skipped_existing += 1
                atlas_dds[aid] = dds_name
                expected_dds_set.add(dds_name)
                continue

            # Drift detected! Transplant banked Korean frames onto fresh vanilla atlas.
            out_im = van_im.copy()
            touched_mask = np.zeros((van_im.height, van_im.width), dtype=bool)
            exact_hits = 0
            partial_hits = 0

            for f in frames:
                x, y, w, h = f["rect"]
                if x + w > van_im.width or y + h > van_im.height:
                    continue
                vc = van_im.crop((x, y, x + w, y + h))
                vsha = sha_im(vc)
                entry = exact_bank.get(vsha)
                if entry is not None:
                    ko_crop = load_bank_img(entry["png"])
                    if ko_crop.size == (w, h):
                        out_im.paste(ko_crop, (x, y))
                        touched_mask[y:y + h, x:x + w] = True
                        exact_hits += 1
                        continue

                # Check partial-region fallback rules (e.g., campaign ribbon/badge toggle on Event History)
                for pr in partial_by_size.get((w, h), []):
                    ax, ay, aw, ah = pr["anchor_rect"]
                    matched_partial = False
                    if "anchor_png" in pr and "max_anchor_mad" in pr:
                        ref_anchor = load_bank_img(pr["anchor_png"])
                        cur_anchor = vc.crop((ax, ay, ax + aw, ay + ah))
                        if cur_anchor.size == ref_anchor.size:
                            mad = float(np.abs(np.asarray(cur_anchor, np.int16) - np.asarray(ref_anchor, np.int16)).mean())
                            if mad <= float(pr["max_anchor_mad"]):
                                matched_partial = True
                    elif "anchor_sha256" in pr and "trigger_sha256" in pr:
                        jx, jy, jw, jh = pr["trigger_rect"]
                        if (sha_im(vc.crop((ax, ay, ax + aw, ay + ah))) == pr["anchor_sha256"]
                                and sha_im(vc.crop((jx, jy, jx + jw, jy + jh))) == pr["trigger_sha256"]):
                            matched_partial = True

                    if matched_partial:
                        px, py, pw, ph = pr["paste_rect"]
                        patch = load_bank_img(pr["png"])
                        if patch.size == (pw, ph):
                            out_im.paste(patch, (x + px, y + py))
                            touched_mask[y + py:y + py + ph, x + px:x + px + pw] = True
                            partial_hits += 1
                            break

            if exact_hits == 0 and partial_hits == 0:
                no_hits_count += 1
                log_lines.append(f"SKIP_NO_MATCH {aid} hash={cur_hash} (0/{len(frames)} frames matched bank)")
                continue

            # Strict pixel preservation check outside transplanted regions
            van_arr = np.asarray(van_im, dtype=np.uint8)
            out_arr = np.asarray(out_im, dtype=np.uint8)
            outside_diff = int(np.abs(van_arr[~touched_mask].astype(np.int16) - out_arr[~touched_mask].astype(np.int16)).max()) if (~touched_mask).any() else 0
            if outside_diff != 0:
                raise RuntimeError(f"{aid}: outside_diff={outside_diff} != 0")

            gpu_out = pad_pot(out_im) if atlas.get("padded_pot") else out_im

            if args.check:
                log_lines.append(
                    f"DRY_RUN {aid} -> {dds_name} ({gpu_out.width}x{gpu_out.height}) "
                    f"exact={exact_hits} partial={partial_hits} total_frames={len(frames)}"
                )
                rebased_count += 1
                continue

            inject_dir.mkdir(parents=True, exist_ok=True)
            blob = encode_dx10_bgra8(gpu_out)
            atomic_write_bytes(dds_path, blob)
            verify_dx10_bgra8(dds_path, gpu_out.width, gpu_out.height)

            if preview_dir:
                out_im.save(preview_dir / f"rebased_{aid.split('__')[0]}_{cur_hash}.png")

            manifest_updates.append({
                "atlas_id": aid,
                "role_prefix": atlas["role_prefix"],
                "ui_owner": atlas["ui_owner"],
                "new_hash": cur_hash,
                "width": gpu_out.width,
                "height": gpu_out.height,
                "exact_hits": exact_hits,
                "partial_hits": partial_hits,
            })
            atlas_dds[aid] = dds_name
            expected_dds_set.add(dds_name)
            rebased_count += 1
            log_lines.append(
                f"REBASED {aid} -> {dds_name} ({gpu_out.width}x{gpu_out.height}) "
                f"exact={exact_hits} partial={partial_hits}/{len(frames)} outside_diff=0"
            )
        except Exception as exc:
            error_count += 1
            log_lines.append(f"ERROR {aid}: {exc}")

    if not args.check:
        if manifest_updates:
            update_manifest_file(tt_dir / "texture_manifest_r2.json", manifest_updates)

        state = {
            "schema_version": 1,
            "updated_at": dt.datetime.now().isoformat(timespec="seconds"),
            "python_exe": sys.executable,
            "files": current_files,
            "expected_dds": sorted(expected_dds_set),
            "atlas_dds": atlas_dds,
            "unresolved": sorted(a["atlas_id"] for a in watch_atlases if a["atlas_id"] not in atlas_dds),
        }
        if not error_count:
            atomic_write_text(state_path, json.dumps(state, ensure_ascii=False, indent=2) + "\n")

    summary = (
        f"SUMMARY mode={'check' if args.check else 'apply'} rebased={rebased_count} "
        f"existing={skipped_existing} fast_skip={unchanged_fast} no_match={no_hits_count} "
        f"errors={error_count} watched_files={len(current_files)} expected_dds={len(expected_dds_set)}"
    )
    log_lines.append(summary)
    append_log(log_path, log_lines)

    if not args.quiet:
        for line in log_lines:
            print(line)

    return 1 if error_count > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
