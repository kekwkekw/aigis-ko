# AigisKR Bundled hdTrans Provenance Record

> **Release** — `AigisKR 0.1.1`  
> **Verification Rule**: Every bundled binary, dictionary, and notice file below was extracted directly from the official upstream Windows release archive verified against the GitHub release asset digest (never copied from local developer directories).

---

## 1. Upstream Identification

| Field | Value |
| --- | --- |
| **Upstream Project** | [`sokcuri/hdTrans`](https://github.com/sokcuri/hdTrans) ("하드트랜스") |
| **Release Version / Tag** | `0.9.9` / `v0.9.9` (annotated tag `02e09bf7ed01ac23cfb8c9616f29e4dc0ea8b1d0`) |
| **Source Commit** | `4bf1be6f801ff781b9038fd5aa2260adc4b5e350` (`chore(main): release 0.9.9`, `2026-11-26 10:49:12 +0000`) |
| **Dictionary Version (`dicts.txt`)** | `0.9.9+aac1f842238f` (`aac1f842238f` verified as first 12 hex chars of SHA-256 across sorted `dicts/*.tsv` in commit `4bf1be6f...`) |
| **License Expression** | **`AGPL-3.0-only`** (`LICENSE` / `NOTICE` inside extracted official archive) |
| **Official Windows Archive** | [`hdTrans-0.9.9-windows.zip`](https://github.com/sokcuri/hdTrans/releases/download/v0.9.9/hdTrans-0.9.9-windows.zip) (`42,423,763` bytes) |
| **Official Archive SHA-256** | `c72465664a17a6ffa96ad4a980155fea2f5ec4c0806589ab9bfb1bb7b1a0ba48` (matches the GitHub release asset digest) |
| **Upstream Source Archive (`v0.9.9.zip`)** | [`v0.9.9.zip`](https://github.com/sokcuri/hdTrans/archive/refs/tags/v0.9.9.zip) (`30,951,848` bytes, SHA-256 `434c6e44379ca4c9b30b564b9c791f6ada0eb74af6fbbb9e47a1713d0a15998c`) |

---

## 2. Extracted Runtime Files & Cryptographic Verification

All files below were extracted cleanly from `hdTrans-0.9.9-windows.zip` and compared byte for byte with the digest-verified official Windows archive:

| Bundled Relative Path (`scripts/AigisKR/hdtrans/...`) | Size (bytes) | SHA-256 | Role / Notes |
| --- | ---: | --- | --- |
| `J2KEngine.dll` | `9,682,432` | `dda0c0c57aeb8e513d509b78ebccea91f27e5bbc728832d5cdaca5a8b042f73e` | 32-bit x86 (`PE 0x014c`) `J2K_*` DLL |
| `hdtrans-data/dicts.hdsnap` | `37,089,149` | `d22c60547eb66615a76989fa73464948ba29c37a49f178db2b0dade4bccecefa` | Compiled immutable snapshot dictionary |
| `hdtrans-data/dicts.txt` | `19` | `783e2aa6a3cb280cceb2cbd52144406185ce880c67a33ab0bd378030fddce621` | `0.9.9+aac1f842238f` |
| `LICENSE` | `34,523` | `0d96a4ff68ad6d4b6f1f30f713b18d5184912ba8dd389f86aa7710db079abcb0` | Full GNU AGPL v3.0 license text |
| `NOTICE` | `375` | `4825433c16f86e366900d62ea4463cd63478accbced52310086fcf318751566a` | Upstream copyright & `AGPL-3.0-only` notice (Sokcuri) |
| `README.txt` | `3,865` | `d7268061dc7dc0bcae80b42957e912c5354d381e0e95cbebbdeb28d99c2e8b19` | Upstream distribution README |
| `THIRD-PARTY-NOTICES.txt` | `15,823` | `89b623e11a33711d0ccc65e9a368e6bdd286629ae9140b988937a74f773dbcf4` | PCRE2 (`BSD-3-Clause WITH PCRE2-exception`), SLJIT (`BSD-2-Clause`), libyaml (`MIT`) |
| `hdtrans-data/ehnd/*` (`4` files) | `1,458` | Verified verbatim | Upstream `ehnd` filter examples & README |
| `hdtrans-data/user/*` (`3` files) | `3,291` | Verified verbatim | Upstream `user` config/dictionary examples |

*(Note: Unused standalone executables/x64 DLLs from the upstream zip — `hdTransGUI.exe`, `hdtrans.exe`, `hdtrans_x86.exe`, `hdTransEngine.dll`, `hdTransEngine_x86.dll` — are omitted from the runtime `hdtrans/` folder while keeping `J2KEngine.dll` + `hdtrans-data/` + license/notice files intact in exact upstream relative paths.)*

---

## 3. Binary String Sanitization Audit on `J2KEngine.dll`

Scanning `J2KEngine.dll` with `tools/release/build_release.py` confirmed:
- Zero developer workstation paths (`C:\Users\...` matches = `0`).
- Two harmless upstream internal artifacts present in the unmodified official PE image:
  1. `windows-x86\J2KEngine.pdb` (upstream GitHub Actions build PDB path).
  2. `conjugation family (OUT/senses_prefer.tsv of ...)` (uppercase `OUT/senses_prefer.tsv` linguistic rule diagnostic string inside `hdTrans`).
- Both are explicitly checked/exempted strictly when `J2KEngine.dll` matches its verified official SHA-256 (`dda0c0c5...`).
