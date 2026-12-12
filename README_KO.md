# AigisKR 0.1.1

[게임 설치용 ZIP 다운로드](https://github.com/kekwkekw/aigis-ko/releases/download/v0.1.1/AigisKR-0.1.1.zip) · [전체 배포 파일과 체크섬](https://github.com/kekwkekw/aigis-ko/releases/tag/v0.1.1)

천년전쟁 아이기스 R Windows판의 한국어 패치입니다. 주요 UI 이미지, 수동 검수 텍스트, 한글 폰트와 오프라인 자동번역을 제공합니다. 게임 실행 파일과 `.cache`를 직접 수정하지 않습니다.

[변경 내역](RELEASE_NOTES_KO.md) · [알려진 제한 사항](KNOWN_LIMITATIONS.md)

## 지원 환경

- Windows 네이티브 x86 클라이언트 `Aigis_r.exe` 5.2.0을 기준으로 합니다. 로그인, 홈, 임무, 유닛 상세, 미션·퀘스트, 신전과 상점에서 대표 화면을 확인했습니다.
- 순정 게임 리소스를 기준으로 검수했습니다. 이전 유니코드 패치나 다른 모드와 섞인 환경의 완전 호환은 검증하지 않았습니다.
- 번역 엔진 `hdTrans v0.9.9`를 포함합니다. 기본 사용에 별도 번역 프로그램이나 API 키가 필요하지 않습니다.
- 오프라인 번역 엔진(`J2KEngine.dll`) 호환성을 위해 게임 설치 경로는 영문/ASCII 폴더 경로를 권장합니다.

## 설치

1. 게임을 완전히 종료합니다.
2. 설치용 `AigisKR-0.1.1.zip`을 준비합니다. 파일명 끝이 `-sources.zip`인 대응 소스는 게임 폴더에 설치하지 않습니다.
3. ZIP 내부의 파일·폴더를 **`Aigis_r.exe`가 있는 폴더**에 압축 해제합니다.
4. 평소 사용하는 DMM 공식 실행 경로로 게임을 시작합니다.

다른 모드가 설치한 `winmm.dll`이 있다면 먼저 백업하고 충돌 여부를 확인하세요. 기존 AigisKR의 파일을 업데이트하는 경우에는 새 배포본으로 교체할 수 있습니다.

```text
게임 폴더/
  Aigis_r.exe                  기존 게임 파일
  winmm.dll                    패치 로더
  AigisKR_Diagnostics.cmd      문제 확인용 도구
  LICENSE / README_KO.md / KNOWN_LIMITATIONS.md / RELEASE_NOTES_KO.md / THIRD_PARTY_NOTICES.md
  LICENSES/                    서드파티 및 AGPL 라이선스 고지
  scripts/
    global.ini
    AigisKR.asi
    AigisKR.ini
    TextureToolkit-x86.asi
    TextureToolkit.ini
    AigisKR/
      diagnostics.ps1
      bin/AigisKR.HdTransHost.exe
      bin/AigisKR.TextureUpdate.exe
      hdtrans/
      data/
  TT/
    texture_manifest_r2.json
    inject/*.dds
    rebase_bank/
```

## 기존 버전에서 업데이트

게임을 종료한 뒤 새 ZIP으로 패치 파일을 교체합니다. 직접 수정한 `scripts/AigisKR.ini`, `scripts/global.ini`, `scripts/TextureToolkit.ini`와 개인 번역 `scripts/AigisKR/data/overrides.json`은 먼저 백업하고 필요한 설정을 다시 적용하세요.

기존 자동번역 캐시 `scripts/AigisKR/cache/hdtrans_cache.jsonl`은 유지할 수 있습니다. 엔진·사전 버전이 맞지 않는 결과는 새로 번역합니다. 배포 ZIP은 사용자 번역 캐시, 원본 EXE와 `.cache`를 포함하지 않습니다.

## 번역 표시와 설정

기본 설정은 자동번역 및 번역 완료 후 현재 화면 갱신을 켭니다. 처음 보는 문장은 잠깐 일본어로 표시될 수 있으며, 번역이 끝나면 지원되는 UI·회상 본문·연습 안내가 한국어로 갱신됩니다. 일부 직접 그리기 경로는 다음 텍스트 갱신이나 화면 재진입이 필요할 수 있습니다.

설정은 게임 종료 후 `scripts/AigisKR.ini`에서 변경하고 재시작합니다.

```ini
[AutoTranslate]
Enabled=1
LiveTextRefresh=1
UseSessionContext=1
RetranslateStale=1
HdTransMode=Auto
HdTransPath=
```

- `Enabled=0`: 자동번역을 끕니다. 수동 검수 번역·폰트·이미지 패치는 유지합니다.
- `LiveTextRefresh=0`: 번역 결과를 다음 정상 텍스트 갱신에 적용합니다.
- 외부 hdTrans를 사용하려면 `HdTransPath`에 설치 폴더를 지정합니다. 기본 `Auto`는 유효한 외부 경로를 우선 사용하고 실패하면 번들을 사용합니다.
- 사용자 번역 수정은 `scripts/AigisKR/data/overrides.json` 파일을 만들어 관리할 수 있습니다(UTF-8 JSON):

```json
{
  "exact": {
    "原文テキスト": "원하는 한국어 번역"
  }
}
```

### 번역 순서와 진단

자동번역을 켜면 사용자 수정 → 문맥별 사전·일반 사전·템플릿 → 확정 용어와 단독 고유명사 → 캐시 → 오프라인 엔진 순으로 조회합니다. 문맥 조건이 있는 고유명사와 문장 안의 이름에는 기존 문장 처리 규칙을 사용합니다.

- 기본 설정에서 일반 UI, 시나리오 본문, 화자 및 식별된 화면은 캐시를 분리합니다. 과거에 화면 정보가 없거나 `Startup`으로 기록된 항목은 일반 UI에만 사용합니다. `UseSessionContext=0`은 별도 도메인 규칙이 없을 때 일반 화면의 캐시를 공유합니다.
- `RetranslateStale=1`이면 현재 지식 사전 버전과 다른 자동번역 기록을 건너뜁니다. 기존 파일은 지우지 않습니다.
- 엔진은 한 작업자에서 실행됩니다. 표시용 문장을 우선 처리하며 통신 장애가 반복된 문장은 세 번 시도한 뒤 30초 동안 재요청을 보류합니다.
- 실행 중 `AigisKR.log`의 `[RUNTIME]`과 `[LIVE_REFRESH_STATS]` 등에서 처리 건수를 확인할 수 있습니다. 약 30초마다 기록하며 필터로 제외한 입력과 실제 번역 실패를 구분합니다.

## 이미지와 자동 갱신

게임을 실행하면 `AigisKR.TextureUpdate.exe`가 백그라운드에서 원본 자료와 번역 은행을 확인합니다. Python 설치가 필요 없습니다. 패치에 포함된 DDS는 처음부터 사용할 수 있습니다. 게임 도중 다운로드한 자료는 쓰기가 끝난 뒤 다시 확인합니다.

- `TT/texture_update.json`에서 적용된 위치와 재검토 대상을 구분할 수 있습니다. PARTIAL은 일부 보류를 뜻합니다. 0.1.1 검수 환경에서는 빈 틀과 로고, 내부 더미 등 7개 위치를 의도적으로 유지해 PARTIAL이 표시됐습니다. WAITING은 원본 대기, RETRY는 다시 검사할 상태입니다. APPLIED도 실제 화면 검증을 뜻하지 않습니다.
- 게임 업데이트로 배너 날짜, 글자, 이벤트 장식이 달라지면 일부분이 일본어로 남을 수 있습니다. 이미 로드된 화면은 재진입이 필요할 수 있습니다.
- 게임 종료 후 수동 검사하려면 게임 폴더에서 `scripts\AigisKR\bin\AigisKR.TextureUpdate.exe --once`를 실행합니다. 전체 재생성은 `--rebuild`를 사용합니다. 구형 Python 갱신기는 실행하지 마세요.
- 자동 생성한 결과는 `TT/rebase_bank/objects`에 보관합니다. 새 게임 패치와 무관한 파일을 삭제하거나 다른 모드의 텍스처를 덮어쓰지 않습니다.

## 제거

게임을 종료한 뒤 배포 ZIP의 파일 목록에 해당하는 **AigisKR 추가 파일만** 제거합니다. `Aigis_r.exe`, `.cache`와 게임의 다른 파일은 유지하세요. 다른 모드와 `winmm.dll`·`scripts`를 공유한다면 그 모드의 파일을 구분해야 합니다.

자신의 번역과 설정을 보관하려면 `scripts/AigisKR/cache/hdtrans_cache.jsonl`, `scripts/AigisKR/data/overrides.json`, `scripts/AigisKR.ini`를 먼저 백업합니다.

## 문제 보고

게임 폴더의 `AigisKR_Diagnostics.cmd`를 실행하면 `AigisKR_Support_*.zip`이 생성됩니다. 공유하기 전에 압축 파일 안에 개인정보가 남아 있는지 확인한 뒤 [이슈](https://github.com/kekwkekw/aigis-ko/issues)에 증상과 진입 경로를 함께 첨부하세요.

지원 번들은 설정·파일 해시·상태·로그를 수집하며, 사용자 이름과 계정 식별자를 마스킹합니다. 게임 캐시·자동번역 캐시 본문·DMM 인증 정보·스크린샷은 수집하지 않습니다.

## 라이선스와 대응 소스

Copyright (c) 2026 kekwkekw. 이 저장소의 자체 코드·도구·독자 작성 번역 데이터는 **`AGPL-3.0-only`**로 제공합니다. [LICENSE](LICENSE)를 참고하세요. 게임 원문·고유 명칭 및 가공 UI 이미지의 원작 권리는 각 게임 권리자에게 있으며, 이 저장소의 오픈소스 라이선스로 재허가하지 않습니다.

`AigisKR.asi`, `AigisKR.HdTransHost`, `AigisKR.TextureUpdate`, 번들 `hdTrans v0.9.9`의 전체 대응 소스 및 CMake 빌드 안내는 이 저장소(`CMakeLists.txt`, `src/`, `tools/hdtrans_host/`)와 동반 배포한 **`AigisKR-0.1.1-sources.zip`**에서 함께 제공합니다. `-sources.zip`은 게임 설치용 파일이 아닙니다.

그 밖의 외부 구성요소는 각각의 고유 라이선스를 따릅니다. 라이선스·고지·출처는 `LICENSES/` 및 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)에 있습니다. 폰트 파일은 배포하지 않으며 실행 시 Windows 시스템 폰트를 사용합니다.

배포 버전과 포함된 사전·이미지 식별값은 `scripts/AigisKR/data/release.json`에 기록됩니다.
