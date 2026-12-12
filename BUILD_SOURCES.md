# AigisKR Corresponding Source Package (0.1.1)

This companion archive provides the complete corresponding source code and build scripts
for `AigisKR.asi`, `AigisKR.TextureUpdate.exe`, `AigisKR.HdTransHost.exe`, and the bundled `hdTrans v0.9.9` components
shipped with `AigisKR-0.1.1.zip` under `AGPL-3.0-only`, together with the MIT-licensed
Texture Toolkit patch series.

## 1. Contents
- `CMakeLists.txt`, `src/`, `tests/`, `packaging/`: Complete `AigisKR.asi` x86 plugin source, unit tests, and configs (`AGPL-3.0-only`).
- `tools/hdtrans_host/`: Standalone 32-bit x86 anonymous-pipe IPC bridge (`AigisKR.HdTransHost.exe`, `AGPL-3.0-only`).
- `third_party/safetyhook/`, `third_party/Hooking.Patterns/`: Pinned CMake build dependencies (`BSL-1.0`, `MIT`; Zydis fetched by SafetyHook during configure).
- `upstream/hdTrans-0.9.9/`: Complete upstream `sokcuri/hdTrans` `v0.9.9` source snapshot (commit `4bf1be6f801ff781b9038fd5aa2260adc4b5e350`, `dicts.txt` `0.9.9+aac1f842238f`, `AGPL-3.0-only`).
- `third_party/Texture-Toolkit/` contains the complete modified toolkit. The patch in `docs/patches/` documents the earlier changes.
- `LICENSE`, `LICENSES/`, `THIRD_PARTY_NOTICES.md`, `docs/`: License texts, notices, and provenance documentation.

## 2. Building `AigisKR.asi` and `AigisKR.HdTransHost.exe` (Windows x86, MSVC)
```powershell
cmake -S . -B build32 -A Win32
cmake --build build32 --config Release --target AigisKR AigisKR_HdTransHost AigisKR_TextureUpdate translation_core_tests
```
The build produces `build32/Release/AigisKR.asi`, `build32/Release/AigisKR.TextureUpdate.exe` and `build32/tools/hdtrans_host/Release/AigisKR.HdTransHost.exe`.

## 3. Standalone `AigisKR.HdTransHost.exe` Build
```powershell
cd tools/hdtrans_host
cmake -S . -B build32 -A Win32
cmake --build build32 --config Release
```

## 4. Building Upstream `hdTrans` (`J2KEngine.dll` + `dicts.hdsnap`)
Refer to `upstream/hdTrans-0.9.9/CMakeLists.txt` and `upstream/hdTrans-0.9.9/CMakePresets.json`.

## 5. Building the modified Texture Toolkit (MSVC x86)
```powershell
cmake -S third_party/Texture-Toolkit -B toolkit32 -A Win32
cmake --build toolkit32 --config Release
```
See [packaging instructions](tools/release/README.md) for dependencies, the frame bank and package verification.
