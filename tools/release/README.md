# 이미지 갱신기 및 배포 후보 만들기

게임을 실행하는 사용자는 별도 개발 환경이 필요 없습니다. 0.1.1 동반 소스 ZIP에는 upstream 폴더가 포함됩니다. 공개 저장소에서 직접 빌드할 경우 번들 hdTrans 원본과 해시는 [출처 문서](../../docs/HDTRANS_BUNDLED_PROVENANCE.md)를 참고하세요. 빌드에는 MSVC Win32, CMake 3.28 이상, Python 3.11 이상과 Pillow, numpy, lz4가 필요합니다. 다음 경로는 저장소 기준입니다.

1. VERSION 파일을 정한 뒤 CMake Win32 Release로 AigisKR, AigisKR_TextureUpdate, AigisKR_HdTransHost, translation_core_tests를 빌드합니다.
2. third_party/Texture-Toolkit도 별도 Win32 Release로 빌드하고 TextureToolkit-x86.asi를 build32/Release에 배치합니다. 코드와 바이트 변경을 검토한 뒤 build_release.py의 EXPECTED_TT_SHA256을 해당 바이너리에 맞춥니다. MSVC의 빌드 시각도 바이트에 영향을 줍니다.
3. 게임 자료를 복사한 격리 폴더에 현재 TT/inject, texture_manifest_r2.json과 rebase_bank의 recipes.json 및 참조 PNG를 준비합니다. packaging/TT/bindings.json을 격리 폴더의 TT/rebase_bank 아래에 복사합니다. 실제 설치 폴더에서 후보를 만들지 않습니다.
4. 원본과 규칙을 변경했다면 prepare_baseline.py로 packaging/TT/baseline.json을 다시 계산합니다. 원본 키 변경을 승인할 때에는 실제 문구와 위치, 배지와 날짜를 검토하고 bindings.json에 기록합니다. 이전 번역을 그대로 사용해도 되는 근거가 없는 키는 추가하지 않습니다.

```powershell
$worker = (Resolve-Path build32/Release/AigisKR.TextureUpdate.exe).Path
Push-Location ../fixture
& $worker --rebuild
Pop-Location
# 0은 적용, 3은 부분 적용입니다. 변경된 영역을 검토합니다. 1은 오류, 2는 설치 또는 인수 오류, 4는 원본 대기, 5는 파일 잠금입니다.
python -B tools/release/prepare_texture_seed.py ../fixture ../approved
python -B tools/release/test_release.py
python -B tools/release/test_texture_update.py $worker ../fixture ..
python -B tools/release/build_release.py --tt ../approved --build build32 --lock candidate.json --freeze
# 변경 파일과 누락된 아틀라스, 사전, 소스와 바이너리를 검토합니다.
python -B tools/release/build_release.py --tt ../approved --build build32 --lock candidate.json --out-dir dist/candidate
python -B tools/release/verify_install.py dist/candidate .. previous.zip build32/Release/translation_core_tests.exe dist
```

test_texture_update.py는 2026-12-12에 확인한 Login 자료를 회귀 표본으로 사용합니다. verify_install.py에는 [공개 v0.1.0 설치 ZIP](https://github.com/kekwkekw/aigis-ko/releases/download/v0.1.0/AigisKR-0.1.0.zip) (SHA-256 `71cc51d2524d81343d09d7668071bd9eedbc8da94a966ad239458837a383e15e`)과 현재 기준 설치본을 사용합니다. prepare_texture_seed.py는 별도 목적지에 새 배포 입력을 만들며 기존 DDS가 변경되면 중단합니다. seed.index는 생성기, 규칙, 번역 PNG의 바이트에 종속됩니다. 입력이 바뀌면 다시 검토해 동결합니다. SHA256SUMS는 같은 폴더의 파일, RELEASE_MANIFEST는 설치 파일까지 검증합니다.

소스 ZIP에서 패키징을 재현할 때 로더와 hdtrans는 설치 ZIP의 winmm.dll, scripts/AigisKR/hdtrans를 packaging/vendor_bin에 배치합니다. third_party/downloads에는 고정된 hdTrans-v0.9.9-source.zip이 필요합니다. ZIP 재현성은 동일한 바이너리와 입력, Python 및 압축 환경 기준입니다.
