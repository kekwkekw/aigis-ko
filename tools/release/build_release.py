"""AigisKR locked release and corresponding source builder."""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import tempfile
import re
import assets
import zipfile

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
VERSION = (REPO_ROOT / "VERSION").read_text("ascii").strip()
TEXTURE_VERSION = (REPO_ROOT / "TEXTURE_VERSION").read_text("ascii").strip()
if not re.fullmatch(r"\d+\.\d+\.\d+(?:-rc\.\d+)?", TEXTURE_VERSION):
    raise ValueError("Invalid TEXTURE_VERSION")
if not re.fullmatch(r"\d+\.\d+\.\d+(?:-rc\.\d+)?", VERSION):
    raise ValueError("Invalid VERSION")

EXPECTED_WINMM_SHA256 = "63b465dbc1bf9c5ab4e33c3ccad099d9edb702f2c51587ac8d4f196497396437"
EXPECTED_TT_SHA256 = "a42c6849cb3feab7b8ff3ff3ca1618160506b66f7faf1dae7ae8d45849bf3ad9"
EXPECTED_J2K_SHA256 = "dda0c0c57aeb8e513d509b78ebccea91f27e5bbc728832d5cdaca5a8b042f73e"
EXPECTED_DICTS_SNAP_SHA256 = "d22c60547eb66615a76989fa73464948ba29c37a49f178db2b0dade4bccecefa"
EXPECTED_DICTS_TXT_SHA256 = "783e2aa6a3cb280cceb2cbd52144406185ce880c67a33ab0bd378030fddce621"
EXPECTED_HDTRANS_SRC_ZIP_SHA256 = "434c6e44379ca4c9b30b564b9c791f6ada0eb74af6fbbb9e47a1713d0a15998c"

FORBIDDEN_PATH_SUBSTRINGS = (
    "aigis_r.exe",
    ".cache",
    "aigiskr_probe",
    "internal_placeholders.json",
    "r0_sample",
    "aigiskr_text_capture.tsv",
    "aigiskr.log",
    "texturetoolkit.log",
    "tt_profile_status.json",
    "healthcheck_latest.json",
    "tt/dump",
    "aigiskr_snaps",
    "snapshots/",
    "coverage/",
    "third_party/",
    "build32/",
    "scratch/",
    ".pdb",
    ".ttf",
    ".otf",
    ".ttc",
)

FORBIDDEN_CONTENT_NEEDLES = (
    b"users\\user",
    b"aigiskr-native",
    b"antigravity",
    b"scratch\\",
    b"scratch/",
    b"legacy_immutable",
    b"brain\\",
    b"r0_sample.json",
    b"out\\",
    b"out/",
)

UPSTREAM_WINMM_CI_PDB = b"d:\\a\\ultimate-asi-loader\\ultimate-asi-loader\\bin\\win32\\release\\dinput8.pdb"
FIXED_ZIP_DT = (2026, 11, 15, 0, 0, 0)

HOST_SOURCE_FILES = (
    "CMakeLists.txt",
    "LICENSE",
    "README.md",
    "host_protocol.hpp",
    "dictionary_version.hpp",
    "hdtrans_engine.hpp",
    "hdtrans_engine.cpp",
    "main.cpp",
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: pathlib.Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def scan_binary_and_text(rel_posix: str, data: bytes) -> list[str]:
    issues: list[str] = []
    check_data = data
    if rel_posix == "scripts/AigisKR/hdtrans/J2KEngine.dll" and sha256_bytes(data) == EXPECTED_J2K_SHA256:
        # Upstream v0.9.9 official PE image contains one internal dict lint string and CI pdb path.
        check_data = data.replace(b"OUT/senses_prefer.tsv", b"MOD_SENSES_PREFER_TSV")
        check_data = check_data.replace(b"windows-x86\\J2KEngine.pdb", b"windows-x86\\J2KEngine_rel")

    low = check_data.lower()
    for needle in FORBIDDEN_CONTENT_NEEDLES:
        if needle in low:
            issues.append(f"{rel_posix}: matched ASCII needle {needle!r}")
        u16 = needle.decode("ascii").encode("utf-16le")
        if u16 in low:
            issues.append(f"{rel_posix}: matched UTF-16LE needle {needle!r}")

    for normalized in (low, low.replace(b"\x00", b"")):
        if re.search(rb"[a-z]:[\\/]+users[\\/]+(?![\\/]|<redacted_user>)", normalized):
            issues.append(f"{rel_posix}: contains non-redacted Windows profile path")
            break

    pdb_check = low.replace(UPSTREAM_WINMM_CI_PDB, b"") if rel_posix == "winmm.dll" else low
    if b".pdb" in pdb_check or ".pdb".encode("utf-16le") in check_data or ".PDB".encode("utf-16le") in check_data:
        issues.append(f"{rel_posix}: contains unexpected .pdb reference")

    if rel_posix.endswith((".ini", ".json", ".md", ".cmd", ".ps1", ".txt")):
        if b"aigiskr_probe" in low:
            issues.append(f"{rel_posix}: contains 'AigisKR_probe'")
    return issues


def collect_payload_map(asi_path, host_path):
    vendor_bin = REPO_ROOT / "packaging/vendor_bin"
    winmm_src = vendor_bin / "winmm.dll"
    tt_src = asi_path.parent / "TextureToolkit-x86.asi"
    if sha256_file(winmm_src) != EXPECTED_WINMM_SHA256 or sha256_file(tt_src) != EXPECTED_TT_SHA256:
        raise RuntimeError("Unexpected loader or Texture Toolkit digest")

    hdt_dir = vendor_bin / "hdtrans"
    j2k_src = hdt_dir / "J2KEngine.dll"
    snap_src = hdt_dir / "hdtrans-data" / "dicts.hdsnap"
    txt_src = hdt_dir / "hdtrans-data" / "dicts.txt"
    for p, expected, lbl in (
        (j2k_src, EXPECTED_J2K_SHA256, "hdtrans/J2KEngine.dll"),
        (snap_src, EXPECTED_DICTS_SNAP_SHA256, "hdtrans/hdtrans-data/dicts.hdsnap"),
        (txt_src, EXPECTED_DICTS_TXT_SHA256, "hdtrans/hdtrans-data/dicts.txt"),
    ):
        if not p.is_file():
            raise FileNotFoundError(f"Missing official bundled hdTrans artifact {lbl}: {p}")
        if sha256_file(p) != expected:
            raise RuntimeError(f"Unexpected {lbl} SHA-256: {sha256_file(p)} (expected {expected})")

    translations_src = REPO_ROOT / "data/runtime/translations_v0_2.json"
    templates_src = REPO_ROOT / "data/runtime/templates_rc2.json"
    payload: dict[str, pathlib.Path] = {
        "winmm.dll": winmm_src,
        "AigisKR_Diagnostics.cmd": REPO_ROOT / "packaging" / "AigisKR_Diagnostics.cmd",
        "LICENSE": REPO_ROOT / "LICENSE",
        "README_KO.md": REPO_ROOT / "README_KO.md",
        "KNOWN_LIMITATIONS.md": REPO_ROOT / "KNOWN_LIMITATIONS.md",
        "RELEASE_NOTES_KO.md": REPO_ROOT / "RELEASE_NOTES_KO.md",
        "THIRD_PARTY_NOTICES.md": REPO_ROOT / "THIRD_PARTY_NOTICES.md",
        "scripts/global.ini": REPO_ROOT / "packaging" / "scripts" / "global.ini",
        "scripts/AigisKR.asi": asi_path,
        "scripts/AigisKR/bin/AigisKR.TextureUpdate.exe": asi_path.parent / "AigisKR.TextureUpdate.exe",
        "scripts/AigisKR.ini": REPO_ROOT / "packaging" / "scripts" / "AigisKR.ini",
        "scripts/TextureToolkit-x86.asi": tt_src,
        "scripts/TextureToolkit.ini": REPO_ROOT / "packaging" / "scripts" / "TextureToolkit.ini",
        "scripts/AigisKR/diagnostics.ps1": REPO_ROOT / "packaging" / "scripts" / "AigisKR" / "diagnostics.ps1",
        "scripts/AigisKR/bin/AigisKR.HdTransHost.exe": host_path,
        "scripts/AigisKR/data/translations.json": translations_src,
        "scripts/AigisKR/data/templates.json": templates_src,
        "scripts/AigisKR/data/notices.json": REPO_ROOT / "data" / "notices" / "runtime_delta" / "notices_r2.json",
    }
    kl_dir = REPO_ROOT / "data/knowledge_v0_3"
    manifest = json.loads((kl_dir / "manifest.json").read_bytes())
    if manifest["knowledge_version"] != "aigis-v0.3":
        raise ValueError("Unexpected knowledge layer")
    for field in ("exact_overrides", "proper_nouns", "pre_rules", "post_rules"):
        name = manifest[field + "_file"]
        if name != field + "_v0_3.json":
            raise ValueError(f"Unexpected knowledge input: {name}")
        payload["scripts/AigisKR/data/knowledge/" + name] = kl_dir / name
    payload["scripts/AigisKR/data/knowledge/manifest.json"] = kl_dir / "manifest.json"

    for name in ("J2KEngine.dll", "LICENSE", "NOTICE", "README.txt", "THIRD-PARTY-NOTICES.txt",
                 "hdtrans-data/dicts.hdsnap", "hdtrans-data/dicts.txt",
                 "hdtrans-data/ehnd/PostFilter_example.txt", "hdtrans-data/ehnd/PreFilter_example.txt",
                 "hdtrans-data/ehnd/README.txt", "hdtrans-data/ehnd/UserDict_example.txt",
                 "hdtrans-data/user/hdtrans.config.example.yaml", "hdtrans-data/user/names.example.txt",
                 "hdtrans-data/user/userdict.example.txt"):
        payload["scripts/AigisKR/hdtrans/" + name] = hdt_dir / name

    lic_dir = REPO_ROOT / "LICENSES"
    lic_files = sorted(p for p in lic_dir.rglob("*") if p.is_file())
    if not lic_files:
        raise RuntimeError(f"No license files found under {lic_dir}")
    for p in lic_files:
        payload[f"LICENSES/{p.relative_to(lic_dir).as_posix()}"] = p

    for rel, src in payload.items():
        if not src.is_file():
            raise FileNotFoundError(f"Missing payload source for {rel}: {src}")
        rel_low = rel.lower()
        for bad in FORBIDDEN_PATH_SUBSTRINGS:
            if bad in rel_low:
                raise RuntimeError(f"Forbidden staged path '{rel}' matched rule '{bad}'")

    return dict(sorted(payload.items(), key=lambda kv: kv[0]))


def write_deterministic_zip(zip_path: pathlib.Path, entries: list[tuple[str, bytes]]) -> str:
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel, raw in entries:
            zi = zipfile.ZipInfo(filename=rel, date_time=FIXED_ZIP_DT)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = (0o644 & 0xFFFF) << 16
            zf.writestr(zi, raw)
    return sha256_file(zip_path)


def build_sources_archive(version: str, out_dir: pathlib.Path) -> tuple[pathlib.Path, str, int]:
    src_zip_input = REPO_ROOT / "third_party" / "downloads" / "hdTrans-v0.9.9-source.zip"
    if not src_zip_input.is_file():
        raise FileNotFoundError(f"Missing pinned hdTrans upstream source archive: {src_zip_input}")
    if sha256_file(src_zip_input) != EXPECTED_HDTRANS_SRC_ZIP_SHA256:
        raise RuntimeError(f"Unexpected hdTrans source zip SHA-256: {sha256_file(src_zip_input)}")

    entries_map: dict[str, bytes] = {}

    # 1) Root build & license/notice files
    for root_fn in ("VERSION", "TEXTURE_VERSION", "CMakeLists.txt", "LICENSE", "README_KO.md", "KNOWN_LIMITATIONS.md", "RELEASE_NOTES_KO.md", "THIRD_PARTY_NOTICES.md"):
        rp = REPO_ROOT / root_fn
        if not rp.is_file():
            raise FileNotFoundError(f"Missing root source file: {rp}")
        entries_map[root_fn] = rp.read_bytes()
    entries_map["README.md"] = (REPO_ROOT / "README_KO.md").read_bytes()

    # 2) Full AigisKR.asi C++ source (src/), unit tests (tests/), and packaging configs/scripts (packaging/ excluding vendor_bin)
    for sub in ("src", "tests"):
        sub_dir = REPO_ROOT / sub
        for p in sorted(sub_dir.rglob("*")):
            if p.is_file() and p.suffix in {".cpp", ".c", ".hpp", ".h", ".inl", ".inc", ".def", ".rc"}:
                entries_map[p.relative_to(REPO_ROOT).as_posix()] = p.read_bytes()

    pkg_dir = REPO_ROOT / "packaging"
    for p in sorted(pkg_dir.rglob("*")):
        if p.is_file() and "vendor_bin" not in p.parts and p.relative_to(pkg_dir).as_posix() in {
                "AigisKR_Diagnostics.cmd", "scripts/AigisKR.ini", "scripts/TextureToolkit.ini",
                "scripts/global.ini", "scripts/AigisKR/diagnostics.ps1", "TT/texture_index.py",
                "TT/auto_rebase.py", "TT/baseline.json", "TT/bindings.json"}:
            entries_map[p.relative_to(REPO_ROOT).as_posix()] = p.read_bytes()

    for p in (REPO_ROOT / "tools/release").glob("*.py"):
        entries_map[p.relative_to(REPO_ROOT).as_posix()] = p.read_bytes()
    for folder in ("knowledge", "knowledge_v0_1", "knowledge_v0_2", "knowledge_v0_3", "translations_test"):
        for p in (REPO_ROOT / "data" / folder).glob("*.json"):
            if p.name != "corpus_inventory.json":
                entries_map[p.relative_to(REPO_ROOT).as_posix()] = p.read_bytes()
    for name in ("data/runtime/translations_v0_2.json", "data/runtime/templates_rc2.json",
                 "data/notices/runtime_delta/notices_r2.json", "tools/release/README.md"):
        entries_map[name] = (REPO_ROOT / name).read_bytes()

    # 3) AigisKR.HdTransHost standalone C++ source under tools/hdtrans_host/ (exact path expected by root CMakeLists.txt)
    host_dir = REPO_ROOT / "tools" / "hdtrans_host"
    for fn in HOST_SOURCE_FILES:
        p = host_dir / fn
        if not p.is_file():
            raise FileNotFoundError(f"Missing Host source file: {p}")
        entries_map[f"tools/hdtrans_host/{fn}"] = p.read_bytes()

    # 4) Lightweight build dependencies required by root CMakeLists.txt (safetyhook + Hooking.Patterns, excluding .git)
    for dep in ("Hooking.Patterns", "safetyhook"):
        dep_dir = REPO_ROOT / "third_party" / dep
        if not dep_dir.is_dir():
            raise FileNotFoundError(f"Missing CMake build dependency directory: {dep_dir}")
        for p in sorted(dep_dir.rglob("*")):
            if not p.is_file():
                continue
            rel_parts = p.relative_to(dep_dir).parts
            if ".git" in rel_parts or "build" in rel_parts:
                continue
            entries_map[p.relative_to(REPO_ROOT).as_posix()] = p.read_bytes()

    toolkit = REPO_ROOT / "third_party/Texture-Toolkit"
    for item in ("CMakeLists.txt", "LICENSE", "src", "deps"):
        entry = toolkit / item
        for path in ([entry] if entry.is_file() else entry.rglob("*")):
            if path.is_file():
                entries_map[path.relative_to(REPO_ROOT).as_posix()] = path.read_bytes()

    # 5) All LICENSES/ files
    lic_dir = REPO_ROOT / "LICENSES"
    for p in sorted(lic_dir.rglob("*")):
        if p.is_file():
            entries_map[f"LICENSES/{p.relative_to(lic_dir).as_posix()}"] = p.read_bytes()

    # 6) Consolidated Texture Toolkit patch & compliance docs
    tt_patch = REPO_ROOT / "docs" / "patches" / "texture_toolkit_partial_patch_r3_2.patch"
    if not tt_patch.is_file():
        raise FileNotFoundError(f"Missing Texture Toolkit patch: {tt_patch}")
    entries_map[f"docs/patches/{tt_patch.name}"] = tt_patch.read_bytes()

    for doc_name in ("HDTRANS_BUNDLED_PROVENANCE.md", "HDTRANS_DISTRIBUTION_BOUNDARY.md"):
        dp = REPO_ROOT / "docs" / doc_name
        if dp.is_file():
            entries_map[f"docs/{doc_name}"] = dp.read_bytes()

    entries_map["BUILD_SOURCES.md"] = (
        "# AigisKR Corresponding Source Package (" + version + ")\n\n"
        "This companion archive provides the complete corresponding source code and build scripts\n"
        "for `AigisKR.asi`, `AigisKR.TextureUpdate.exe`, `AigisKR.HdTransHost.exe`, and the bundled `hdTrans v0.9.9` components\n"
        "shipped with `AigisKR-" + version + ".zip` under `AGPL-3.0-only`, together with the MIT-licensed\n"
        "Texture Toolkit patch series.\n\n"
        "## 1. Contents\n"
        "- `CMakeLists.txt`, `src/`, `tests/`, `packaging/`: Complete `AigisKR.asi` x86 plugin source, unit tests, and configs (`AGPL-3.0-only`).\n"
        "- `tools/hdtrans_host/`: Standalone 32-bit x86 anonymous-pipe IPC bridge (`AigisKR.HdTransHost.exe`, `AGPL-3.0-only`).\n"
        "- `third_party/safetyhook/`, `third_party/Hooking.Patterns/`: Pinned CMake build dependencies (`BSL-1.0`, `MIT`; Zydis fetched by SafetyHook during configure).\n"
        "- `upstream/hdTrans-0.9.9/`: Complete upstream `sokcuri/hdTrans` `v0.9.9` source snapshot "
        "(commit `4bf1be6f801ff781b9038fd5aa2260adc4b5e350`, `dicts.txt` `0.9.9+aac1f842238f`, `AGPL-3.0-only`).\n"
        "- `third_party/Texture-Toolkit/` contains the complete modified toolkit. The patch in `docs/patches/` documents the earlier changes.\n"
        "- `LICENSE`, `LICENSES/`, `THIRD_PARTY_NOTICES.md`, `docs/`: License texts, notices, and provenance documentation.\n\n"
        "## 2. Building `AigisKR.asi` and `AigisKR.HdTransHost.exe` (Windows x86, MSVC)\n"
        "```powershell\n"
        "cmake -S . -B build32 -A Win32\n"
        "cmake --build build32 --config Release --target AigisKR AigisKR_HdTransHost AigisKR_TextureUpdate translation_core_tests\n"
        "```\n"
        "The build produces `build32/Release/AigisKR.asi`, `build32/Release/AigisKR.TextureUpdate.exe` and `build32/tools/hdtrans_host/Release/AigisKR.HdTransHost.exe`.\n\n"
        "## 3. Standalone `AigisKR.HdTransHost.exe` Build\n"
        "```powershell\n"
        "cd tools/hdtrans_host\n"
        "cmake -S . -B build32 -A Win32\n"
        "cmake --build build32 --config Release\n"
        "```\n\n"
        "## 4. Building Upstream `hdTrans` (`J2KEngine.dll` + `dicts.hdsnap`)\n"
        "Refer to `upstream/hdTrans-0.9.9/CMakeLists.txt` and `upstream/hdTrans-0.9.9/CMakePresets.json`.\n"
        "\n## 5. Building the modified Texture Toolkit (MSVC x86)\n"
        "```powershell\ncmake -S third_party/Texture-Toolkit -B toolkit32 -A Win32\ncmake --build toolkit32 --config Release\n```\n"
        "See [packaging instructions](tools/release/README.md) for dependencies, the frame bank and package verification.\n"
    ).encode("utf-8")

    with zipfile.ZipFile(src_zip_input, "r") as uzf:
        for info in uzf.infolist():
            if info.is_dir():
                continue
            entries_map[f"upstream/{info.filename}"] = uzf.read(info.filename)

    for name, data in entries_map.items():
        if re.search(rb"[a-z]:[\\/]+users[\\/]+user[\\/]", data, re.I):
            raise ValueError(f"Personal path in corresponding sources: {name}")
    sorted_entries = sorted(entries_map.items(), key=lambda kv: kv[0])
    out_zip = out_dir / f"AigisKR-{version}-sources.zip"
    zsha = write_deterministic_zip(out_zip, sorted_entries)
    return out_zip, zsha, out_zip.stat().st_size



RECEIPT = "scripts/AigisKR/data/release.json"


def inputs(tt, build):
    payload = collect_payload_map(build / "Release/AigisKR.asi",
                                  build / "tools/hdtrans_host/Release/AigisKR.HdTransHost.exe")
    textures, dims, sizes, stats = assets.texture_inputs(tt)
    if "TT/rebase_bank/seed.index" in textures:
        seed = textures["TT/rebase_bank/seed.index"]
        prefix = (sha256_file(payload["scripts/AigisKR/bin/AigisKR.TextureUpdate.exe"])
                  + sha256_bytes(textures["TT/rebase_bank/recipes.json"])
                  + sha256_bytes(textures["TT/rebase_bank/bindings.json"]))
        for path in sorted(sizes):
            prefix += path.removeprefix("TT/rebase_bank/") + ":" + sha256_file(textures[path]) + "\n"
        stats["worker_generation"] = sha256_bytes(prefix.encode())
        if seed[:64] != sha256_bytes(stats["worker_generation"].encode() + seed[64:]).encode():
            raise ValueError("Seed does not match worker, recipes or frame bank")
    payload.update(textures)
    for rel, src in sorted(payload.items()):
        raw = src if isinstance(src, bytes) else src.read_bytes()
        if rel.endswith((".png", ".dds")):
            assets.verify_image(rel, raw, dims, sizes)
        else:
            issues = scan_binary_and_text(rel, raw)
            if issues:
                raise ValueError(issues)
        if rel in ("scripts/AigisKR.asi", "scripts/AigisKR/bin/AigisKR.HdTransHost.exe", "scripts/AigisKR/bin/AigisKR.TextureUpdate.exe"):
            expected_version = TEXTURE_VERSION if rel.endswith("TextureUpdate.exe") else VERSION
            if raw[:2] != b"MZ" or expected_version.encode() + b"\0" not in raw:
                raise ValueError(f"Expected build {expected_version} in {rel}")
        yield rel, raw, stats


def inspect_inputs(tt, build, archive=None, expected=None):
    files = {}
    generations = {}
    recipe_stats = {}
    knowledge = ""
    for rel, raw, recipe_stats in inputs(tt, build):
        if rel.endswith("/translations.json"):
            db = json.loads(raw)
            counts = {"exact": len(db["exact"]), "context_groups": len(db["exact_context"]),
                      "exact_context": sum(len(group) for group in db["exact_context"].values())}
        if rel.endswith("/knowledge/manifest.json"):
            knowledge = json.loads(raw)["knowledge_version"]
        digest = sha256_bytes(raw)
        files[rel] = {"bytes": len(raw), "sha256": digest}
        if expected is not None and expected["files"].get(rel) != files[rel]:
            raise ValueError(f"Unapproved input: {rel}")
        group = "textures" if rel.startswith("TT/") else (
            "dictionary" if rel.startswith("scripts/AigisKR/data/") else "runtime")
        generations.setdefault(group, hashlib.sha256()).update((rel + "\0" + digest).encode())
        if archive:
            info = zipfile.ZipInfo(rel, FIXED_ZIP_DT)
            info.create_system = 0
            info.external_attr = 0o644 << 16
            archive.writestr(info, raw, compress_type=zipfile.ZIP_DEFLATED, compresslevel=3)
    return dict(schema=2, version=VERSION, texture_version=TEXTURE_VERSION, knowledge=knowledge, translations=counts,
                textures=recipe_stats, generations={k: v.hexdigest() for k, v in generations.items()},
                files=files)


def verify_zip(path, files):
    with zipfile.ZipFile(path) as zf:
        if zf.namelist() != list(files):
            raise ValueError("ZIP member mismatch")
        for name, meta in files.items():
            if zf.getinfo(name).file_size != meta["bytes"] or sha256_bytes(zf.read(name)) != meta["sha256"]:
                raise ValueError(f"Invalid ZIP member: {name}")


def release(tt, build, lock, output=None):
    frozen = None if output is None else json.loads(lock.read_bytes())
    if output is not None and output.exists():
        raise FileExistsError(f"Choose a new release directory: {output}")
    dest = output or lock
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".candidate-") as temp:
        package = pathlib.Path(temp) / "package"
        package.mkdir()
        src, src_sha, src_size = build_sources_archive(VERSION, package)
        with zipfile.ZipFile(src) as zf:
            if zf.testzip() is not None:
                raise ValueError("Bad source ZIP")
        if output is None:
            snapshot = inspect_inputs(tt, build)
            snapshot["sources_sha256"] = src_sha
            with lock.open("xb") as f:
                f.write(assets.encode(snapshot))
            print(f"Frozen {len(snapshot['files'])} inputs in {lock}")
            return
        if frozen["version"] != VERSION or src_sha != frozen["sources_sha256"]:
            raise ValueError("Version or source archive changed since freeze")
        path = package / f"AigisKR-{VERSION}.zip"
        with zipfile.ZipFile(path, "x") as zf:
            current = inspect_inputs(tt, build, zf, frozen)
            current["sources_sha256"] = src_sha
            if current != frozen:
                raise ValueError("Release input set changed since freeze")
            receipt = {k: v for k, v in current.items() if k != "files"}
            receipt["input_sha256"] = sha256_bytes(assets.encode(frozen))
            data = assets.encode(receipt)
            zf.writestr(zipfile.ZipInfo(RECEIPT, FIXED_ZIP_DT), data, compress_type=zipfile.ZIP_DEFLATED)
        files = current["files"]
        files[RECEIPT] = dict(bytes=len(data), sha256=sha256_bytes(data))
        verify_zip(path, files)
        manifest = dict(receipt, archive=path.name, archive_bytes=path.stat().st_size,
                        archive_sha256=sha256_file(path), sources_archive=src.name,
                        sources_archive_bytes=src_size, sources_archive_sha256=src_sha,
                        file_count=len(files), files=[dict(path=k, **v) for k, v in files.items()])
        (package / "RELEASE_MANIFEST.json").write_bytes(assets.encode(manifest))
        (package / "release.lock.json").write_bytes(assets.encode(frozen))
        sums = "".join(f"{sha256_file(p)} *{p.name}\n" for p in sorted(package.iterdir()))
        (package / "SHA256SUMS.txt").write_bytes(sums.encode())
        package.rename(output)
        print(f"Verified {len(files)} entries in {output / path.name} ({manifest['archive_sha256']})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tt", type=pathlib.Path, required=True)
    ap.add_argument("--build", type=pathlib.Path, required=True)
    ap.add_argument("--lock", type=pathlib.Path, required=True)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--freeze", action="store_true", help="Write a new input lock for review")
    mode.add_argument("--out-dir", type=pathlib.Path, help="New directory, created only after verification")
    args = ap.parse_args()
    release(args.tt, args.build, args.lock, args.out_dir)
