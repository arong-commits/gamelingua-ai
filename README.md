
# GameLingua AI

실시간 AI 음성인식 및 저지연 게임 번역 오버레이 시스템

## 1. 프로젝트 소개

GameLingua AI는 글로벌 게임 환경에서 발생하는
언어 장벽을 해결하기 위한 실시간 AI 음성 번역 프로그램입니다.

게임 내 외국인 사용자의 음성을 인식하고 한국어로 번역하여
게임 화면 위에 자막 형태로 제공하는 것을 목표로 합니다.

## 2. 개발 배경

글로벌 FPS 게임에서는 팀원 간 신속한 의사소통이 중요합니다.
그러나 서로 다른 언어를 사용하는 경우 원활한 소통이 어렵습니다.

이러한 문제를 해결하기 위해 실시간 음성인식, 다국어 번역,
오버레이 UI를 결합한 소프트웨어를 개발하고자 합니다.

## 3. 핵심 기능

- [ ] 실시간 오디오 데이터 수집
- [ ] AI 기반 음성인식(STT)
- [ ] 실시간 다국어 번역
- [ ] 게임 화면 오버레이
- [ ] 게임 특화 용어 인식
- [ ] 음성 전처리 및 소음 제거
- [ ] CPU 및 GPU 사용량 최적화
- [ ] 번역 지연시간 및 FPS 측정

## 4. 기술 스택 (예정)

| Category | Technology |
|---|---|
| Language | Python |
| Speech Recognition | faster-whisper |
| Audio Processing | WASAPI, VAD |
| Translation | AI Translation Model |
| GUI | PySide6 |
| Optimization | ONNX, Quantization |
| Version Control | Git, GitHub |

## 5. 시스템 아키텍처

Audio Capture
→ Audio Preprocessing
→ Speech Recognition
→ Translation
→ Overlay UI

## 6. 성능 목표

| Metric | Target |
|---|---|
| Translation Latency | Under 1 second |
| FPS Reduction | Under 3% |
| Word Error Rate | Under 15% |
| Supported Languages | EN, JA, ZH |

※ 목표 수치이며 실제 측정 결과는 개발 후 업데이트 예정입니다.

## 7. 개발 로드맵

- [x] 프로젝트 기획
- [ ] 개발 환경 구축
- [ ] 음성인식 기능 구현
- [ ] 번역 엔진 연동
- [ ] 오버레이 UI 구현
- [ ] 성능 최적화
- [ ] 테스트 및 검증
- [ ] 최종 배포

## 8. 개발 기록

### 2026.12.02 - DAY 1

- GitHub 저장소 생성
- 프로젝트 개발 방향 설정
- 핵심 기능 및 요구사항 정의
- README 작성

## 9. Project Status

Planning Phase

This project is currently under development.

## 10. 실행 방법 (번역 엔진)

Windows PowerShell, Python 3.11 기준입니다. 아래는 영어 문장을 입력하면 한국어로 번역하는 CLI입니다.
음성(WAV) 입력은 섹션 12, 시스템 오디오 캡처는 섹션 13, 실시간 번역은 섹션 14, 자막 오버레이 데모는 섹션 15, 실시간 번역 + 오버레이는 섹션 16을 참고하세요.

```powershell
# 가상환경 생성 및 패키지 설치 (최초 1회)
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt

# 번역 모델 다운로드 (최초 1회, 약 640MB, models/ 폴더는 Git에서 제외)
.\.venv\Scripts\python.exe -c "from huggingface_hub import snapshot_download as d; d('JustFrederik/nllb-200-distilled-600M-ct2-int8', revision='302d78f00e6fdb50a1064059df7c392b735e9d05', local_dir='models/nllb-200-distilled-600M-ct2-int8')"

# 번역 실행
$env:PYTHONPATH="src"
.\.venv\Scripts\python.exe -m gamelingua.translation.cli "Spike down."
.\.venv\Scripts\python.exe -m gamelingua.translation.cli                 # 대화형 (빈 줄로 종료)

# 테스트
.\.venv\Scripts\python.exe -m pytest -m "not slow"                       # Mock 테스트
$env:GAMELINGUA_TEST_MT_MODEL="models/nllb-200-distilled-600M-ct2-int8"
.\.venv\Scripts\python.exe -m pytest -m slow                             # 실제 모델 테스트
```

주요 옵션: `--threads 2` (CPU 스레드 수), `--no-glossary` (발로란트 용어 처리 끄기), `--model-dir <폴더>`

## 11. 라이선스 제한 (번역 모델)

> ⚠️ 현재 번역 모델인 **NLLB-200 distilled 600M**은 **CC-BY-NC-4.0** 라이선스입니다.
> **비상업적 프로토타입 용도로만** 사용할 수 있으며, 상업적 사용·판매에는 사용할 수 없습니다.
> 상업 배포 전에는 반드시 다른 번역 모델로 교체해야 합니다. (선정 근거: `docs/DECISIONS.md` 18)


## 12. 실행 방법 (음성 → 번역 통합)

영어 음성 WAV 파일을 입력하면 발화별로 영어 원문, 한국어 번역, 처리 시간(STT / 번역 / 전체)을 출력합니다.
섹션 10의 설치와 번역 모델 다운로드가 먼저 필요합니다. 음성인식 모델(`base.en`)은 `models/`에 없으면 최초 실행 시 다운로드됩니다.

```powershell
$env:PYTHONPATH="src"
.\.venv\Scripts\python.exe -m gamelingua.integration.cli sample.wav              # 파일 처리
.\.venv\Scripts\python.exe -m gamelingua.integration.cli sample.wav --realtime   # 실시간 입력 시뮬레이션
```

- 주요 옵션: `--model <STT 모델>`, `--model-dir <번역 모델 폴더>`, `--threads 2`, `--no-glossary`, `--config <JSON>`
- `--realtime`은 WAV를 실제 재생 속도로 입력하며, 처리가 밀리면 큐에서 오래된 발화를 버립니다.
- 인식·번역된 문장은 화면에만 출력하고 로그 파일(`logs/app.log`)에는 저장하지 않습니다.
- 현재 인식 정확도와 지연시간은 성능 목표에 미치지 못합니다. (측정값: `docs/DEVLOG.md`)

## 13. 실행 방법 (시스템 오디오 캡처, Windows 전용)

WASAPI loopback(스피커로 나가는 소리를 그대로 받는 기능)으로 시스템 출력음을 캡처해 16kHz mono로 변환합니다.
아래는 캡처만 확인하는 CLI입니다. (음성인식·번역까지 연결한 실행은 섹션 14)

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt           # PyAudioWPatch 포함
$env:PYTHONPATH="src"
.\.venv\Scripts\python.exe -m gamelingua.audio.capture_cli --list       # 출력 장치 목록 (* = 기본 장치)
.\.venv\Scripts\python.exe -m gamelingua.audio.capture_cli              # 기본 장치 10초 캡처
.\.venv\Scripts\python.exe -m gamelingua.audio.capture_cli --device 10 --seconds 0   # 지정 장치, Ctrl+C까지
.\.venv\Scripts\python.exe -m gamelingua.audio.capture_cli --save capture.wav        # 요청한 경우에만 저장
```

- `--device`에는 목록의 번호나 장치 이름 일부를 씁니다.
- 오디오는 `--save`를 줄 때만 파일로 저장하며, 기존 파일은 덮어쓰지 않습니다. 저장한 녹음 파일은 Git에 올리지 마세요.
- 게임 프로세스에 접근(Hook, 메모리 읽기)하지 않고 Windows 오디오 API만 사용합니다.
- 장치 분리, 실행 중 기본 장치 변경은 아직 검증하지 않았습니다. 장치를 바꿨다면 다시 실행하세요.

## 14. 실행 방법 (실시간 시스템 오디오 번역, Windows 전용)

Windows에서 재생되는 영어 음성을 캡처해 발화가 끝날 때마다 영어 원문과 한국어 번역을 터미널에 출력합니다.
섹션 10의 설치와 번역 모델이 필요하며, 음성인식 모델(`base.en`)도 `models/`에 미리 있어야 합니다.
(실시간 CLI는 기본적으로 오프라인 모드라 모델을 내려받지 않습니다. 없다면 섹션 12를 한 번 실행하세요.)

```powershell
$env:PYTHONPATH="src"
.\.venv\Scripts\python.exe -m gamelingua.integration.live_cli --list           # 출력 장치 목록 (* = 기본 장치)
.\.venv\Scripts\python.exe -m gamelingua.integration.live_cli                  # 기본 장치, Ctrl+C까지
.\.venv\Scripts\python.exe -m gamelingua.integration.live_cli --device 10 --seconds 30

# 실제 장치 통합 테스트 (스피커에서 소리가 납니다, 전체 60초 제한)
$env:GAMELINGUA_TEST_AUDIO="1"; $env:GAMELINGUA_TEST_WAV="sample.wav"
$env:GAMELINGUA_TEST_MT_MODEL="models/nllb-200-distilled-600M-ct2-int8"
.\.venv\Scripts\python.exe -m pytest tests/test_live_real.py -s
```

- `listening:` 줄이 나온 뒤에 영어 음성을 재생하세요. 모델 로딩이 끝나야 캡처를 시작합니다.
- Ctrl+C 한 번: 캡처를 멈추고 남은 발화를 처리한 뒤 요약(지연시간, 큐 유실, CPU·메모리)을 출력합니다. 두 번: 남은 발화를 건너뜁니다.
- 주요 옵션: `--model`, `--model-dir`, `--threads`, `--no-glossary`, `--config <JSON>`, `--verbose` (콘솔에 INFO 로그)
- 음성은 파일로 저장하지 않고, 인식문·번역문은 화면에만 출력합니다. 로그에는 상태와 처리 시간만 남습니다.
- 게임뿐 아니라 해당 출력 장치의 **모든 소리**가 입력됩니다. 게임 프로세스에는 접근하지 않습니다.
- 발화 종료 → 출력 평균 지연시간은 **1.39초**(8회 연속 재생, 최대 1.56초)로 **목표 1초 미만에 미달**합니다.
- **STT 오인식이 있고 번역 품질이 낮아** 뜻이 전달되지 않는 문장이 있습니다. WER은 아직 측정하지 않았습니다. (측정값: `docs/DEVLOG.md`)

## 15. 실행 방법 (자막 오버레이 UI 데모, Windows)

화면 왼쪽 하단에 한국어 자막을 표시하는 PySide6 오버레이입니다. 아래는 AI 모델 없이 UI만 확인하는 **Mock 자막 데모**입니다. (실시간 번역 연결은 섹션 16)

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt            # PySide6-Essentials 포함
$env:PYTHONPATH="src"
.\.venv\Scripts\python.exe -m gamelingua.overlay.demo                    # 반복 재생, Ctrl+C로 종료
.\.venv\Scripts\python.exe -m gamelingua.overlay.demo --once             # 한 번 재생 후 종료 (약 36초)
.\.venv\Scripts\python.exe -m gamelingua.overlay.demo --list-screens     # 모니터 목록 (* = 주 모니터)
.\.venv\Scripts\python.exe -m gamelingua.overlay.demo --screen 1 --seconds 30
.\.venv\Scripts\python.exe -m gamelingua.overlay.demo --config overlay.json
.\.venv\Scripts\python.exe -m pytest tests/test_overlay.py               # 화면에 표시하지 않는 단위 테스트
```

### 동작

- 왼쪽 20px, 하단 120px 위치. 글 길이에 맞춰 최대 280×56px까지 늘어나며, 자막이 없으면 창을 숨깁니다.
- 검은 배경(불투명도 50%)에 불투명한 흰 글자(16px). 최대 2줄, 자막마다 5초 유지, 새 자막이 오면 오래된 것부터 사라집니다.
- 2줄을 넘는 번역문은 둘째 줄 끝을 `…`로 줄입니다. (뒷부분은 보이지 않음)
- 항상 위, 클릭 통과, 포커스를 가져가지 않음, 작업 표시줄에 표시하지 않음
- 창을 클릭할 수 없으므로 **종료는 실행한 콘솔에서 Ctrl+C**(또는 `--seconds`)로 합니다.

### 설정 변경

바꿀 항목만 JSON 파일에 적고 `--config`로 전달합니다. 크기 값은 Windows 배율이 적용되기 전의 논리 픽셀입니다.

```json
{
  "overlay_screen": -1,
  "overlay_margin_left": 20,
  "overlay_margin_bottom": 120,
  "overlay_max_width": 280,
  "overlay_max_height": 56,
  "overlay_background_opacity": 0.5,
  "overlay_font_size": 16,
  "subtitle_seconds": 5.0,
  "max_subtitle_lines": 2
}
```

- `overlay_screen`: 모니터 번호, `-1`은 주 모니터. 없는 번호면 주 모니터를 사용합니다.
- 글자를 키우면 `overlay_max_height`도 늘려야 2줄이 유지됩니다. (예: 32px는 높이 100 이상)

### 한계

- 게임 프로세스에 접근하지 않는 일반 창입니다. 창 모드·테두리 없는 창 모드를 대상으로 하며 **독점 전체 화면에서의 표시는 보장하지 않습니다.**
- 실제 게임 위 표시, 안티치트 환경, FPS 영향, 다중 모니터는 아직 검증하지 않았습니다.
- 라이선스: PySide6는 LGPL-3.0(선택 라이선스)로 사용합니다. 배포 시 라이선스 고지와 라이브러리 교체 가능 조건을 지켜야 합니다.
- 측정값과 검증 범위: `docs/DEVLOG.md`, 선정 근거: `docs/DECISIONS.md` 28~30

## 16. 실행 방법 (실시간 번역 + 자막 오버레이, Windows 전용)

시스템 출력음의 영어 음성을 번역해 한국어 번역문만 오버레이에 표시합니다. 필요한 모델은 섹션 14와 같습니다.

```powershell
$env:PYTHONPATH="src"
.\.venv\Scripts\python.exe -m gamelingua.integration.overlay_cli                  # 기본 장치, Ctrl+C까지
.\.venv\Scripts\python.exe -m gamelingua.integration.overlay_cli --device 10 --screen 0 --seconds 30
.\.venv\Scripts\python.exe -m gamelingua.integration.overlay_cli --list           # 출력 장치 목록
.\.venv\Scripts\python.exe -m gamelingua.integration.overlay_cli --list-screens   # 모니터 목록
```

- 모델을 불러온 뒤 `listening:` 줄이 나오면 영어 음성을 재생하세요.
- 오버레이에는 한국어 번역문만, 터미널에는 섹션 14와 같은 원문·번역·지연시간이 출력됩니다. 인식·번역에 실패한 발화는 오버레이에 표시하지 않습니다.
- 무음이면 창이 숨겨집니다. 자막 위치·크기·시간은 섹션 15의 설정을 `--config`로 바꿉니다.
- 종료: 콘솔에서 Ctrl+C (남은 발화를 처리하고 바로 닫음, 두 번 누르면 건너뜀). `--seconds`로 끝난 경우에는 마지막 자막이 사라진 뒤 닫습니다.
- 기존 터미널 전용 실행(`live_cli`)은 그대로 사용할 수 있습니다.
- 발화 종료 → 번역 출력 평균 약 **1.36초**(4회 연속 재생)로 **목표 1초 미만에 미달**하며, STT 오인식과 낮은 번역 품질도 그대로입니다.
- 실제 게임 위 동작은 검증하지 않았고, 독점 전체 화면은 지원을 보장하지 않습니다.
- 실제 장치 테스트(섹션 14의 환경변수 필요): `.\.venv\Scripts\python.exe -m pytest tests/test_live_real.py -s` (터미널·오버레이 각 1개, 각 60초 제한)

## 17. 실행 방법 (성능 벤치마크, Windows)

VAD → STT → 번역의 단계별 시간, WER, Whisper 디코딩 재시도를 측정합니다. 필요한 모델은 섹션 14와 같으며 벤치마크 중에는 모델을 내려받지 않습니다.

```powershell
powershell -ExecutionPolicy Bypass -File benchmarks/make_tts_samples.ps1      # Windows 내장 영어 TTS로 음성과 manifest 생성
$env:PYTHONPATH="src"
.\.venv\Scripts\python.exe -m gamelingua.benchmark.run benchmarks/data/manifest.json --repeat 3
.\.venv\Scripts\python.exe -m pytest tests/test_benchmark.py                   # Mock 테스트
```

- `--realtime`을 붙이면 실제 속도로 입력해 VAD·큐 대기와 총 지연시간도 측정합니다.
- 실험 옵션: `--snr 5`(잡음), `--reverse`(재시도 유발), `--temperature 0`, `--stt-threads 2`, `--config`
- 직접 녹음한 WAV는 manifest에 `wav`와 `reference`(들리는 영어 문장)를 적어 사용합니다.
- 음성(`benchmarks/data/`)과 인식 문장이 담긴 결과(`benchmarks/results/`)는 git에서 제외합니다.
- TTS 음성의 결과는 실제 게임·영상 음성을 대표하지 않습니다. 측정값과 원인 분석: `docs/DEVLOG.md`, 설계 근거: `docs/DECISIONS.md` 33

## 18. STT 디코딩 설정

기본값은 `base.en` INT8, CPU 스레드 자동, beam 1, **temperature fallback 켜짐(기존 동작)**, **initial prompt 꺼짐**입니다.
temperature 0과 initial prompt는 선택 기능이며, 바꿀 항목만 JSON 파일에 적고 `--config`로 전달합니다.

```json
{
  "stt_temperature": [0.0],
  "stt_use_initial_prompt": true
}
```

- `stt_temperature`: 앞에서부터 시도하는 값입니다. `[0.0]`은 재시도를 끕니다. 항목을 지우거나 `[0.0, 0.2, 0.4, 0.6, 0.8, 1.0]`을 적으면 **기본(fallback) 설정으로 복구**됩니다.
- `stt_use_initial_prompt`: 발로란트 용어 목록(`stt_initial_prompt`, 직접 수정 가능)을 Whisper에 힌트로 줍니다. **실제 사람 음성에서 검증하지 않았습니다.**

| TTS 8문장 × 5개 잡음 조건 (40발화) | WER | 용어 인식 | STT 평균 / P95 (초) | 음성이 아닌 입력 8개를 STT에 직접 입력 |
|---|---|---|---|---|
| fallback (기본) | 11.1% | 41/50 | 0.67 / 1.65 | 3개에서 짧은 환각("you") |
| temperature 0 | 11.1% | 41/50 | 0.68 / 1.60 | 4개 ("Okay." 반복 환각 추가) |
| temperature 0 + prompt | 5.6% | 46/50 | 0.66 / 1.60 | 3개, **게임 용어 등이 반복되는 환각** |

- **Trade-off:** temperature 0은 어려운 음성에서 STT가 수 초까지 늘어나는 것을 막지만(역재생 진단: 최대 8.53초 → 2.35초), 반복 환각을 걸러내지 못합니다. 그래서 기본값으로 정하지 않았습니다.
- 합성한 음성 아닌 입력 8개(무음·잡음·톤·충격음)는 실시간 처리 경로의 VAD에서 모두 차단됐습니다. **실제 게임 효과음과 실제 장치 캡처에서는 확인하지 않았습니다.**
- 결과 필터(`no_speech_prob` 등)는 가능성만 확인했고 적용하지 않았습니다.
- **한계:** Windows TTS 한 종류와 합성 잡음의 소규모 결과입니다. prompt에 평가 문장의 용어가 들어 있어 개선 폭이 낙관적일 수 있습니다. 측정 PC(i5-1135G7, 배터리 사용)는 속도가 약 3배까지 흔들려 지연시간은 같은 실행 안에서만 비교했습니다.
- 재현: `$env:PYTHONPATH="src"` 후 `.\.venv\Scripts\python.exe benchmarks/stt_experiment.py compare` 또는 `hallucination` (비게임 문장 음성 생성: `benchmarks/make_tts_samples.ps1 -SentencesFile negative_sentences.json -OutDir data/negative`). 상세 결과: `docs/DEVLOG.md`

## 19. 번역 문맥 처리 (게임 용어)

- 문장에 게임 신호("B site", "enemies", "ult", 요원 이름 등)가 있을 때만 `spike`, `peek`, `mid`, `ult` 같은 모호한 용어를 처리합니다. 일반 대화는 건드리지 않습니다.
- 설정: `translation_game_mode`(기본 켬)로 문맥 처리를 끌 수 있고, `translation_use_glossary`는 전체 용어 처리 스위치입니다(`--no-glossary`). beam 4는 그대로입니다.
- `translation_repetition_penalty`(기본 1.0), `translation_no_repeat_ngram_size`(기본 0)는 끈 상태의 선택 설정입니다. 효과를 검증하지 못해 기본값을 바꾸지 않았습니다.
- 평가: `$env:PYTHONPATH="src"` 후 `.\.venv\Scripts\python.exe benchmarks/translation_experiment.py compare --old-glossary <이전 glossary.py> --md docs/TRANSLATION_EVAL.md`. 결과와 한계: `docs/DEVLOG.md`, 결정: `docs/DECISIONS.md` 36~37

### OPUS-MT 비교 실험 (선택, 제품 기본 모델 아님)
- 비교용 모델은 `models/`(Git 제외)에 있고, 변환·비교는 별도 가상환경 `models/convert-venv`에서만 실행합니다. 설치 목록: `benchmarks/requirements-convert.txt`. 기존 `.venv`는 바뀌지 않습니다.
- 재현: `models/convert-venv/Scripts/python.exe benchmarks/translation_compare.py run --model nllb|opus --out <json> --old-glossary <이전 glossary.py>` 후 `report`. 결과표와 사람 평가 열: `docs/TRANSLATION_COMPARE.md`, 해석: `docs/DEVLOG.md`, 결정: `docs/DECISIONS.md` 38
- 변환 방법과 주의(`vocab.json` 불일치 때문에 `source.spm` id를 직접 사용): `docs/DEVLOG.md` 2026-12-13 OPUS-MT 항목

### 번역 품질 현황과 모델 결정 (DAY 5, PR #13)
- 기본 번역 모델은 **NLLB-200 600M**을 유지합니다. 경량 후보 `opus-mt-tc-big-en-ko`(CC-BY-4.0)는 평균 약 0.1초, 메모리 약 263MB로 가볍지만 제품 백엔드에는 통합하지 않았습니다(실험 후보).
- 사용자 직접 평가(20문장): NLLB 5%, OPUS-MT 20%, 둘 다 사용 가능 15%, **둘 다 부적합 60%**. 두 모델 모두 게임 문맥 이해와 자연스러운 번역에 한계가 있습니다.
- 용어·후처리 규칙은 문맥 신호가 있을 때만 일부 용어와 어미를 고치며, 신호 없는 짧은 콜아웃과 STT 오류는 해결하지 못합니다. 경량 LLM 기반 문맥 번역은 데스크톱 환경에서 별도로 검토할 예정입니다.
- 근거 표와 실험 결과: `docs/TRANSLATION_COMPARE.md`, `docs/TRANSLATION_EVAL.md`, `docs/DEVLOG.md`, `docs/DECISIONS.md` 36~38
- 검증 상태: 일반 테스트 307개, 실제 NLLB 모델 테스트 18개, 실제 장치(WASAPI → VAD → STT → MT → 오버레이) 테스트 2개를 실행해 통과했습니다. 발화 종료 → 출력 지연은 평균 약 1.35초로 **목표(1초 미만)에 미달**이며, 번역 품질도 목표에 미치지 못합니다.

## 20. 보안: Gitleaks pre-commit hook

커밋 전에 비밀정보(API Key, 토큰 등)가 들어갔는지 검사합니다. 노트북·데스크톱 모두 PC마다 1회 설정합니다.

```powershell
# 1. 설치 (PowerShell)
winget install --id Gitleaks.Gitleaks -e --version 8.30.1
# 2. 확인
gitleaks version
# 3. 터미널과 Claude Code를 재시작합니다 (PATH 반영)
# 4. 저장소 루트에서 hook 활성화 (이 저장소에만 적용)
git config core.hooksPath .githooks
# 5. 확인 (.githooks 가 출력되어야 함)
git config --get core.hooksPath
# 선택: 전체 이력 검사 (값은 가려서 출력)
gitleaks git --redact=100 --log-opts="--all --diff-merges=first-parent" .
```

- gitleaks가 없거나 검사가 실패하면 커밋이 차단됩니다.
- 차단되면 해당 값을 코드에서 제거하고 환경변수나 `.env`(git 제외)로 옮깁니다. 오탐이면 사용자 승인 후에만 예외 처리합니다.
- 한계: hook은 `git commit`으로 만드는 커밋만 검사합니다. 자동 merge, rebase, cherry-pick, `git am`, GitHub 웹 커밋은 검사하지 않으며(서버 측 push protection이 지원 패턴만 보완), `--no-verify` 등으로 우회할 수 있어 운영 규칙으로 금지합니다.
- 정규식·엔트로피 기반이라 모든 비밀을 잡지 못합니다. 실제 `git commit` 경로, 한국어 경로, Linux/macOS에서의 동작은 [미검증]입니다.
- 한계와 결정 근거: `docs/DECISIONS.md` 39, 검증 결과: `docs/DEVLOG.md` 2026-12-14 항목. 규칙: `CLAUDE.md` "인증 정보 보호"
