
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
음성(WAV) 입력은 섹션 12, 시스템 오디오 캡처는 섹션 13, 실시간 번역은 섹션 14를 참고하세요. 오버레이는 아직 구현되지 않았습니다.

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
