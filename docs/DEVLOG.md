# 개발 기록 (DEVLOG)

코드 변경 이력과 문제 해결 과정을 날짜순으로 기록한다.
검증 상태: ✅ 테스트 통과 / ⚠️ 미검증(Windows 필요) / ⬜ 미구현

## 2026-12-02 - DAY 1: 문서 작성

- `CLAUDE.md`, `docs/SRS.md`, `docs/ARCHITECTURE.md` 작성 (PR #1, #2)
- 자막 최대 줄 수 3줄 → 2줄, 유지 시간 5초

## 2026-12-02 - DAY 1: 프로젝트 초기 설정

### 변경 내용
- 요구사항: FR-05(JA/ZH 언어 감지)를 MVP 이후로 변경, SRS/ARCHITECTURE 일관성 정리
- 설계: ARCHITECTURE 5.4 추가 (큐 삭제 시 음성 손실 영향과 삭제 횟수 기록 방안)
- 코드: `src/gamelingua/` 폴더 구조, `config.py`, `main.py`, `pipeline.py`, `utils/logger.py`, `utils/queue_utils.py`
- 설정: `requirements.txt`, `requirements-dev.txt`, `pytest.ini`, `.gitignore`(models/, logs/)
- 테스트: `tests/test_config.py`, `tests/test_queue_utils.py`, `tests/test_shutdown.py`

### 문제 해결 기록
| 문제 | 원인 | 해결 |
|---|---|---|
| 큐가 가득 차면 `put()`이 대기하거나 예외 발생 | `queue.Queue`의 기본 동작 | `put_nowait` 실패 시 `get_nowait`로 oldest 삭제 후 재시도 (`BoundedQueue`) |
| 삭제 횟수가 스레드 동시 접근으로 틀릴 수 있음 | 여러 스레드가 동시에 put | `threading.Lock`으로 삭제·삽입·카운트를 한 단계로 처리 |
| `main()` 테스트 후 SIGINT 핸들러가 바뀜 | `signal.signal()`은 프로세스 전체에 적용 | 테스트에서 이전 핸들러를 저장·복원 |

### 검증 상태
| 항목 | 상태 | 비고 |
|---|---|---|
| 설정 로드/검증 | ✅ | pytest (Linux) |
| BoundedQueue 크기 제한·삭제·횟수 기록 | ✅ | pytest (Linux) |
| Worker 예외 처리, 정상 종료, SIGINT 종료 | ✅ | pytest (Linux, Python 3.13 — 목표 버전은 3.11) |
| Windows 환경 실행 (Python 3.11) | ⚠️ 미검증 | Windows에서 확인 필요 |
| WASAPI 캡처 / VAD / STT / 번역 / 오버레이 | ⬜ 미구현 | 다음 단계 |

### 다음 단계
1. `audio/preprocess.py` + 테스트 (16kHz 모노 변환)
2. `audio/vad.py` + 테스트
3. WASAPI 캡처 (Windows에서 수동 검증)

## 2026-12-02 - DAY 1: faster-whisper 영어 음성인식 MVP

### 변경 내용
- `stt/recognizer.py`: `Recognizer` (모델 지연 로드·재사용, 추론 시간 로그, 오류 3종 `AudioFileError`/`ModelLoadError`/`TranscriptionError`)
- `stt/cli.py`: WAV 입력 테스트용 CLI
- `config.py`: `stt_model`(base.en), `stt_device`(cpu), `stt_compute_type`(int8), `stt_beam_size`, `stt_model_dir` 추가 + 검증
- `requirements.txt`: `faster-whisper`, `av<17` 추가
- 테스트: `tests/test_stt.py`(Mock 18개), `tests/test_stt_real.py`(실제 모델, 환경변수 설정 시에만 실행)

### 문제 해결 기록
| 문제 | 원인 | 해결 |
|---|---|---|
| 모델 다운로드 403 | 클라우드 환경의 네트워크 허용 목록에 Hugging Face 호스트가 없었음 | 모델 다운로드에 필요한 호스트만 허용 목록에 추가 (huggingface.co 및 CDN 호스트 3개, 테스트 음성용 raw.githubusercontent.com) |
| `cas-server.xethub.hf.co` 접속 실패 | Hugging Face의 xet 전송 방식이 허용되지 않은 호스트 사용 | 환경변수 `HF_HUB_DISABLE_XET=1`로 일반 다운로드 사용 (이 환경 한정) |
| `open() got an unexpected keyword argument 'metadata_errors'` | 설치된 PyAV 19가 faster-whisper 1.2.1의 호출 방식과 호환되지 않음 | `av>=11,<17`로 제한 (16.1.0에서 정상 동작) |

위 오류들은 `ModelLoadError`/`TranscriptionError`로 감싸져 CLI가 비정상 종료 없이 `error: ...` 메시지를 출력함을 실제로 확인함. (예외 처리 구조 검증)

### 검증 상태
| 항목 | 방식 | 상태 |
|---|---|---|
| 기존 테스트 16개 | pytest | ✅ 통과 |
| STT 초기화·재사용·결과 처리·잘못된 파일·예외 처리·CLI (18개) | **Mock** 모델 | ✅ 통과 |
| 실제 `base.en` 모델 추론 (CPU, int8) | **실제 모델**, 공개 도메인 JFK 연설 11초 (faster-whisper 저장소 테스트 파일, 저장소에 미포함) | ✅ 통과 — 인식 결과 "...ask not what your country can do for you...", 추론 0.61초(11초 음성, 4코어 CPU, 1회 측정) |
| 실제 모델 정확도(WER) | - | ⬜ 미측정 (샘플 1개뿐, NFR-03 검증 아님) |
| Windows / Python 3.11 / GPU(CUDA) | - | ⚠️ 미검증 (이 환경은 Linux, Python 3.13) |

> 위 추론 시간은 단일 샘플의 참고값이며 SRS 성능 목표(지연 1초 이내)의 검증 결과가 아니다. 목표 지연은 VAD·번역·UI 포함 전체 파이프라인으로 측정해야 한다.

### 실행 방법
```
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -m "not slow"                       # Mock 테스트
PYTHONPATH=src python -m gamelingua.stt.cli sample.wav   # 실제 인식 (첫 실행 시 모델 다운로드)
```

### 다음 단계
1. `audio/preprocess.py` (16kHz 모노 변환) + 테스트
2. `audio/vad.py` + 테스트
3. WASAPI 캡처 (Windows 수동 검증)

## 2026-12-02 - DAY 1: 오디오 전처리 및 VAD

### 변경 내용
- `audio/preprocess.py`: WAV 읽기, 모노·16kHz 변환, 프레임 분할, WAV 기반 스트림 시뮬레이션(`iter_wav_chunks`)
- `audio/vad.py`: `SileroClassifier`(프레임별 음성 확률), `UtteranceDetector`(발화 시작·종료 상태 머신), `StreamingSegmenter`(청크 입력 → 발화 출력, BoundedQueue 연동), `VadStats`(처리 시간·누락 횟수)
- `stt/stream.py`: VAD → speech_queue → STT 워커 연결 (`transcribe_stream`)
- `stt/recognizer.py`: `transcribe_audio()` 추가 (numpy 배열 입력, 기존 동작은 유지)
- `audio/cli.py`: WAV 파일로 VAD/STT를 시험하는 CLI
- `config.py`: `vad_*` 설정 추가 + 검증
- 테스트: 신규 51개 (전처리 20, 발화 감지 13, 세그먼터 8, VAD+STT 통합 5, 설정 5) + 실제 모델 6개

### 문제 해결 기록
| 문제 | 원인 | 해결 |
|---|---|---|
| Silero VAD를 따로 설치해야 하나? | faster-whisper가 Silero VAD v6 ONNX 모델과 `get_vad_model()`(캐시됨)을 이미 포함 | 새 의존성·모델 다운로드 없이 재사용. 모델 중복 로딩 없음(테스트로 확인) |
| 프레임 단위로 호출하면 정확도가 떨어질 수 있음 | faster-whisper의 VAD 호출은 호출 사이에 상태(LSTM)를 기억하지 않음 | 4프레임씩 묶어 호출하고, 직전 8프레임을 문맥으로 함께 넣고 새 프레임 결과만 사용 |
| 강제 분할 후 남은 짧은 꼬리가 "짧은 잡음"으로 버려짐 (테스트 중 발견) | 최소 발화 길이 검사가 분할 조각에도 적용됨 | 강제 분할 이후 조각은 최소 길이 검사를 건너뜀. 무음만 남은 경우는 내보내지 않음 |
| 빈 배열 연결 오류 (테스트 중 발견) | 분할 직후 끝난 경우 발화가 비어 있음 | 비어 있는 조각은 내보내지 않음 |
| 파일을 빠르게 넣으면 STT가 느려 speech_queue에서 삭제 발생 | 파일 모드는 실시간보다 빠르게 공급됨 | CLI 기본(파일 모드)은 큐를 크게 하고, `--realtime`에서만 설정된 크기를 적용 |

### 검증 상태
| 항목 | 방식 | 상태 |
|---|---|---|
| 프레임 분할, 채널·샘플레이트 변환, WAV 읽기 오류 | 합성 신호 pytest | ✅ 통과 |
| 무음 처리, 발화 시작·종료, 최대 길이, 짧은 잡음, 큐 연동·삭제 기록 | **Mock** (가짜 확률/에너지 기반 VAD) | ✅ 통과 |
| VAD + STT 통합, STT 오류 후 계속 실행, 큐 삭제 시 정상 종료 | **Mock** (가짜 VAD + 가짜 Whisper 모델) | ✅ 통과 |
| 기존 테스트 (설정, 큐, 종료, STT) | pytest | ✅ 회귀 없음 |
| 전체 | `pytest -m "not slow"` | ✅ 85개 통과 |
| 실제 Silero VAD (무음·저잡음 무시, 음성 구간 검출, 최대 길이, 모델 1회 로딩) | **실제 모델**, 공개 도메인 JFK 연설 샘플 | ✅ 통과 |
| 실제 Silero VAD + 실제 Whisper(base.en) 통합 | **실제 모델**, 샘플 2개 + 무음 | ✅ 통과 (8개 발화 모두 올바른 문장으로 인식) |
| 실제 VAD 처리 속도 | 25초 오디오 | 참고값: VAD 0.18초 (실시간 대비 0.007배, 1회 측정) |
| Python 3.11 / Windows | - | ⚠️ 미검증 (이 환경은 Linux, Python 3.13) |
| WASAPI 실시간 캡처, 청크 단위 리샘플링 | - | ⬜ 미구현 (다음 단계) |
| 게임 음성·효과음 혼합 상황, 잡음 환경 정확도 | - | ⚠️ 미검증 (깨끗한 연설 1종만 사용, VAD 임계값 튜닝 전) |
| 여러 샘플 기반 VAD 정확도, 종료 감지 지연의 실시간 측정 | - | ⬜ 미측정 |

> 위 처리 시간은 단일 측정 참고값이며 SRS 성능 목표의 검증 결과가 아니다.

### 실행 방법
```
python -m pytest -m "not slow"                                     # Mock 테스트
PYTHONPATH=src python -m gamelingua.audio.cli sample.wav           # VAD만 (시간 구간 출력)
PYTHONPATH=src python -m gamelingua.audio.cli sample.wav --transcribe   # VAD + STT
# 실제 모델 테스트: GAMELINGUA_TEST_WAV=sample.wav python -m pytest -m slow
```

### 다음 단계
1. WASAPI 캡처 (Windows 수동 검증), 청크 단위 리샘플링
2. VAD 임계값·무음 시간 튜닝 (실제 게임 보이스챗 샘플 필요)
3. 번역 모듈

## 2026-12-03 - DAY 2: Windows 실제 모델 테스트 실패 수정

환경: Windows 11, Python 3.11.9, i5-1135G7, faster-whisper base.en (CPU, int8), 입력은 Windows TTS 영어 음성 `sample.wav`(4.49초, 저장소 미포함)

### 변경 내용
- `audio/vad.py`: forced split 이후 한 구간(최대 길이) 전체에 음성이 없으면 내보내지 않고 대기 상태로 복귀
- `tests/test_vad_real.py`: 최대 길이 테스트를 WAV 길이에 의존하지 않도록 수정 (음성을 8초 이상 반복 입력, 원본과 샘플 일치·중복 없음·음성 프레임 누락 없음 검사 추가)
- `tests/test_vad_segmenter.py`: 회귀 테스트 3개 추가
- `tests/test_shutdown.py`: SIGINT 전달 방식을 `signal.raise_signal`로 변경

### 문제 해결 기록
| 문제 | 원인 | 해결 |
|---|---|---|
| `test_real_vad_max_length_cuts_continuous_speech` 실패 (3개 이상 기대, 2개) | **음성 누락 아님.** 2초 제한은 62프레임(1.984초)이라 두 조각이 3.968초까지 담당. 남은 3.968~4.49초(17프레임)는 음성 확률 0.003 이하, 진폭 0인 무음이라 내보내지 않는 것이 정상. 테스트가 "WAV에 4초 넘게 음성이 있다"고 가정함 | 개수 기준(3개 이상)과 길이 제한은 유지하고, 입력을 반복해 전제를 보장. 누락 검사 추가 |
| forced split 뒤 무음만 담긴 발화가 계속 생성됨 (분석 중 발견) | `vad_min_silence_ms`가 최대 발화 길이보다 크면 분할 때마다 무음 카운터가 초기화되어 발화가 끝나지 않음. 기본 설정(500ms / 10초)에서는 발생하지 않음 | 음성 프레임이 0개인 구간은 버리고 상태 초기화, 마지막 프레임은 pre-roll로 보관 |
| Windows에서 일반 테스트가 중간에 종료 (종료 코드 2) | Windows의 `os.kill(pid, SIGINT)`는 시그널 전달이 아니라 프로세스 강제 종료 | `signal.raise_signal(SIGINT)` 사용 (같은 핸들러를 검증) |

### 검증 상태
| 항목 | 방식 | 상태 |
|---|---|---|
| 회귀 테스트 (수정 전) | 가짜 VAD | 3개 중 2개 실패 재현 (나머지 1개는 flush 동작 확인용) |
| 일반 테스트 | `pytest -m "not slow"` (Windows) | ✅ 88개 통과, 종료 코드 0 |
| 실제 모델 테스트 | `pytest -m slow`, 실제 Silero VAD + base.en | ✅ 6개 통과, 종료 코드 0 (`GAMELINGUA_TEST_WORDS` 미설정: 인식 단어는 검사하지 않음) |
| STT 인식 정확도 | `sample.wav` 전체 인식 | ⚠️ 결과 "2 Nm at A main rotate to P side" — 오인식으로 보임. VAD 분할 후에는 "2 Nm at A main" / "Locate to be safe." 정확도는 별도 과제 |

## 2026-12-03 - DAY 2: 영어 → 한국어 로컬 번역 엔진

브랜치 `feature/translation-engine`. 모델 비교와 선정 근거는 `DECISIONS.md` 18~20.

> ⚠️ 사용 모델 NLLB-200은 **CC-BY-NC-4.0**: 비상업적 프로토타입 용도로만 사용한다.

### 변경 내용
- `translation/translator.py`: `Translator` — 모델 1회 로딩·재사용, 입력 검증(빈 문자열, 문자열 아님, 영문자 없음, 500자 초과)
- `translation/backends.py`: 교체 가능한 백엔드, `NllbBackend` (CTranslate2 INT8, CPU 스레드 설정)
- `translation/glossary.py`: 발로란트 용어를 번역 전에 쉬운 영어로 치환
- `translation/errors.py`, `translation/cli.py`
- `config.py`: `translation_*` 설정 추가 + 검증
- 테스트: `test_translation.py` (Mock 35개), `test_translation_real.py` (실제 모델 11개)

### 실행 방법 (PowerShell)
```
# 모델 다운로드 (최초 1회, 약 640MB, models/는 git 제외)
.\.venv\Scripts\python.exe -c "from huggingface_hub import snapshot_download as d; d('JustFrederik/nllb-200-distilled-600M-ct2-int8', revision='302d78f00e6fdb50a1064059df7c392b735e9d05', local_dir='models/nllb-200-distilled-600M-ct2-int8')"
$env:PYTHONPATH="src"
.\.venv\Scripts\python.exe -m gamelingua.translation.cli "Spike down."
.\.venv\Scripts\python.exe -m gamelingua.translation.cli --threads 2     # 대화형 (빈 줄로 종료)
# 실제 모델 테스트
$env:GAMELINGUA_TEST_MT_MODEL="models/nllb-200-distilled-600M-ct2-int8"
.\.venv\Scripts\python.exe -m pytest -m slow
```

### 실제 번역 결과 (NLLB, beam 4)
| 영어 | 용어 처리 끔 | 용어 처리 켬 (기본) |
|---|---|---|
| Two enemies at A main. | A 메인에서 두 명의 적 | A 메인에서 두 명의 적 |
| Rotate to B site. | B 위치로 회전하세요. | B 구역으로 이동해 |
| Spike down. | 스파이크 내려 | 폭탄이 떨어졌습니다. |
| One enemy behind you. | 당신 뒤에 한 명의 적이 있습니다. | 당신 뒤에 한 명의 적이 있습니다. |
| Save your weapon. | 무기를 저장해 | 총을 챙겨 |
| Don't peek mid. | 중심을 쳐다보지 마 | 중앙을 보지 마 |
| Jett is holding heaven. | 제트는 천국을 지키고 있습니다. | 제트는 상층을 지키고 있습니다. |
| I'm low HP. | HP가 낮습니다. | HP가 낮습니다. |
| Plant the spike. | 스파이크를 심어요. | 폭탄을 설치해 |
| Let's rush B. | B를 서둘러 보자 | 빨리 B를 공격하자 |
| Sage, heal me please. | Sage, 제발 치유해줘 | Sage, 제발 치유해줘 |
| Enemy is lurking in B long. | 적은 B 롱에 숨어있다. | 적은 B 롱에 숨어있다. |

### 검증 상태
| 항목 | 방식 | 상태 |
|---|---|---|
| 일반 테스트 (기존 88 + 신규 35) | **Mock**, `pytest -m "not slow"` (Windows) | ✅ 123개 통과 |
| 실제 모델 테스트 (기존 6 + 신규 11) | **실제 모델**, `pytest -m slow` | ✅ 17개 통과. 번역 테스트는 한국어 출력 여부만 검사, 품질은 위 표를 사람이 확인 |
| CLI 단일 문장·대화형·모델 폴더 없음 | **실제 모델** | ✅ 확인 |
| 모델 로딩 / 추론 시간 | CLI 로그 (i5-1135G7) | 참고값: 로딩 1.7~1.8초, 문장당 0.16~0.43초. 상세 벤치마크 아님 |
| 스레드 1·2·4 비교, 메모리 사용량 | - | ⬜ 미측정 (보류) |
| STT → 번역 연결, 실시간 캡처, 오버레이 | - | ⬜ 미구현 |

### 남은 문제
- 상업 배포 시 모델 교체 필요
- "Sage" 등 일부 요원 이름이 영어로 남음, 말투(반말/존댓말)가 섞임
- 용어 규칙이 적고 시험 문장에 맞춰져 있음 → 새 문장으로 평가 필요
- STT 오인식(위 `sample.wav` 사례)은 번역 단계에서 복구되지 않음
- 용어 규칙 오작동: 문장 맨 앞의 관사 "A"도 사이트로 인식함 ("A site for games." → "Area A for games.", 실행으로 확인, 미수정)
- README.md에 번역 실행 방법과 NLLB 비상업적 라이선스 제한 추가 (섹션 10, 11)


## 2026-12-03 - DAY 2: VAD → STT → 번역 통합

브랜치 `feature/stt-translation-integration`. 기존 모듈과 로컬 모델을 재사용했고, 추가 다운로드·의존성은 없다.

### 변경 내용
- `integration/stream.py`: `translate_stream` — VAD → `speech_queue` → Worker(STT) → `text_queue` → Worker(번역)
  - STT·번역 모델은 스트림 시작 전에 1회 로딩 후 재사용
  - 발화별 상태(`ok`, `empty`, `stt_failed`, `translation_failed`)와 STT / 번역 / 전체 시간 기록
  - 번역 실패 시 영어 원문은 유지하고 다음 발화를 계속 처리
  - 로그에는 상태·시간·글자 수만 남김. 예외 메시지에 발화가 섞일 수 있어 예외 종류만 기록
- `integration/cli.py`: WAV 파일 처리, `--realtime` 실시간 입력 시뮬레이션
- 테스트: `test_integration.py` (Mock 19개), `test_integration_real.py` (실제 모델 1개)
- 기존 모듈 코드는 수정하지 않음

### 실행 방법 (PowerShell)
```
$env:PYTHONPATH="src"
$env:HF_HUB_OFFLINE="1"    # 로컬에 받아 둔 모델만 사용
.\.venv\Scripts\python.exe -m gamelingua.integration.cli sample.wav
.\.venv\Scripts\python.exe -m gamelingua.integration.cli sample.wav --realtime
# 실제 모델 통합 테스트
$env:GAMELINGUA_TEST_WAV="sample.wav"
$env:GAMELINGUA_TEST_MT_MODEL="models/nllb-200-distilled-600M-ct2-int8"
.\.venv\Scripts\python.exe -m pytest tests/test_integration_real.py -s
```

### 실제 실행 결과 (`sample.wav` 4.5초, base.en + NLLB, CPU)
| 구간 | 영어 (STT) | 한국어 | STT | 번역 | 전체 (파일 / 실시간) |
|---|---|---|---|---|---|
| 0.00~1.95s | 2 Nm at A main | A 메인에서 2 Nm | 1.90 / 1.78s | 0.63 / 0.64s | 2.53 / 2.43s |
| 2.34~3.94s | Locate to be safe. | 안전하기 위해 위치. | 1.78 / 1.91s | 0.66 / 0.51s | 4.26 / 2.42s |

- "전체"는 VAD가 발화를 내보낸 시점부터 번역 완료까지(큐 대기 포함). VAD의 무음 대기(500ms)와 모델 로딩은 제외
- 스트림 전체: 파일 4.43s, 실시간 6.90s (음성 재생 시간 포함). 모델 로딩: 3.09s / 2.81s
- 1회 실행 참고값이며 상세 벤치마크 아님

### 검증 상태
| 항목 | 방식 | 상태 |
|---|---|---|
| 일반 테스트 (기존 123 + 신규 19) | **Mock**, `pytest -m "not slow"` (Windows) | ✅ 142개 통과 |
| 실제 모델 테스트 (기존 17 + 신규 1) | **실제 모델**, `pytest -m slow`, `HF_HUB_OFFLINE=1` | ✅ 18개 통과 |
| CLI 파일 / `--realtime` | **실제 모델**, `sample.wav` | ✅ 종료 코드 0, 큐 drop 0 |
| 번역 품질 | 사람이 확인 | ⚠️ STT 오인식이 그대로 번역되어 의미가 틀림 |
| 지연시간 목표 (1초 미만) | 위 측정값 | ❌ 미달 (발화당 약 2.4초 이상) |
| 실시간 WASAPI 캡처, 오버레이 | - | ⬜ 미구현 |

### 남은 문제
- STT 오인식 ("2 Nm", "Locate to be safe.")이 번역 품질을 결정함 → 정확도 개선은 별도 과제
- 지연의 대부분은 STT (발화당 약 1.8~1.9초) → 상세 측정과 개선은 별도 과제

### 환경 오류 및 복구 (2026-12-03)
- 오류: Windows 앱 제어 정책이 DLL을 차단하여 통합 엔진 검증을 보류함
- 복구: 차단 문제 해결 후 CTranslate2 4.9.1, Git Bash 5.3.20 정상 실행 확인. 코드 수정, 패키지 재설치, 모델 추가 다운로드 없음
- 재검증 (`HF_HUB_OFFLINE=1`): 일반 테스트 142개 통과, 실제 모델 테스트 18개 통과, CLI 파일 / `--realtime` 종료 코드 0, 큐 drop 0
- 재실행 측정값 (`sample.wav`, 각 1회):

| 모드 | 발화별 STT | 발화별 번역 | 발화별 전체 | 모델 로딩 | 스트림 전체 |
|---|---|---|---|---|---|
| 파일 | 0.64 / 0.69s | 0.30 / 0.21s | 0.95 / 1.53s | 2.40s | 1.57s |
| `--realtime` | 0.58 / 0.51s | 0.24 / 0.22s | 0.82 / 0.73s | 2.51s | 5.11s |

- 위 실제 실행 결과보다 빠르게 측정됨. 차이의 원인은 확인하지 않음
- "전체"에는 VAD 무음 대기(500ms)가 빠져 있으므로, 이 값만으로 지연시간 목표(1초 미만) 달성으로 판단하지 않음

## 2026-12-03 - DAY 3: WASAPI Loopback 시스템 오디오 캡처

브랜치 `feature/wasapi-audio-capture`. 추가 의존성은 `PyAudioWPatch==0.2.12.9` 하나. AI 모델 다운로드·변경 없음.

### 변경 내용
- `audio/capture.py`: 장치 조회·선택, 콜백 캡처(`LoopbackCapture`), 무음 보충, `StreamResampler`, 유실·overflow 통계
  - 콜백은 `BoundedQueue`에 넣기만 하고, 콜백 안에서 로그를 남기지 않도록 drop 로그를 끈 하위 클래스 사용
  - 스트림이 비활성화되면 `CaptureError` (무음은 오류가 아님)
  - `pyaudiowpatch`는 사용할 때 import하므로, 없는 환경에서도 모듈 import는 가능
- `audio/capture_cli.py`: `--list`, `--device`, `--seconds`, `--save`(요청 시에만 저장), Ctrl+C 정상 종료
- `tests/test_capture.py`: Mock 테스트 27개 (가짜 PyAudio, 가짜 시계)

### 문제와 해결
- 업샘플링(8kHz) 테스트에서 마지막 1샘플이 전체 변환과 달랐음 → 종료 시 패딩을 업샘플링은 마지막 샘플 유지, 다운샘플링은 0으로 수정

### CPU / 메모리 측정 방법
- CPU: `time.process_time()` 증가량 / `time.monotonic()` 경과 시간 (프로세스 전체, 코어 1개 = 100%)
- 메모리: Windows `K32GetProcessMemoryInfo`의 Working Set (시작 / 종료 / 최대). Windows 외에서는 출력하지 않음
- 캡처 CLI만 실행한 값이며 STT·번역·게임 부하는 포함하지 않음

### 실제 Windows 검증 (출력 장치: Synaptics 스피커 1개, 48kHz 2ch)
| 시험 | 수신 블록 | drop / overflow | 무음 보충 | CPU | 메모리 (시작→종료, 최대) |
|---|---|---|---|---|---|
| 무음 6초 | 0 | 0 / 0 | 5.95s | 1.6% | 33.9→34.5, 34.5MB |
| 무음 60초 | 0 | 0 / 0 | 59.95s | 2.3% | 33.8→33.5, 34.2MB |
| `sample.wav` 재생 11초 | 163 | 0 / 0 | 6.09s | 1.8% | 33.8→34.5, 34.5MB |
| `sample.wav` 재생 8초 | 163 | 0 / 0 | 3.04s | 3.5% | 33.9→34.6, 34.6MB |

- 재생 캡처 2회를 `--save`로 저장해 원본(16kHz 변환)과 비교: 상관계수 1.0000, 1초 구간별 시간 어긋남 0.00ms, late overlap 0
- 11초 캡처 파일에 VAD 적용: 발화 길이 1.95s / 1.60s로 원본과 동일
- 무음 상태에서 별도 콘솔에 실제 Ctrl+C 이벤트 전송: 종료 코드 0, 요약 출력 (0.5초 대기 포함 0.59초 안에 종료)
- 이 PC에서는 무음 중 콜백이 한 번도 호출되지 않음

### 사용자 직접 실행 검증 (캡처 CLI)
| 항목 | 결과 |
|---|---|
| 실행 시간 / 수집 오디오 | 95.19초 / 95.24초 |
| 청크 / 수신 블록 | 3175개 / 1875개 |
| 데이터 유실 / Driver overflow / late overlap | 0 / 0 / 0 |
| 무음 보충 | 38.99초 |
| CPU (논리 코어 1개 = 100%) | 2.1% |
| 메모리 | 33.8MB → 34.5MB |

### 검증 상태
| 항목 | 상태 |
|---|---|
| 일반 테스트 (기존 142 + 신규 27) | ✅ 169개 통과 (Windows) |
| 실제 모델 회귀 테스트 (`HF_HUB_OFFLINE=1`) | ✅ 18개 통과 |
| 장치 조회, 기본 장치 / 이름 지정 캡처, 무음, Ctrl+C | ✅ 실제 실행 |
| 장치 분리, 실행 중 기본 장치 변경 | ⬜ 미검증 (Mock으로 비활성 스트림만 확인) |
| 두 개 이상의 출력 장치, 44.1kHz 장치, 장시간(수 시간) 실행 | ⬜ 미검증 |
| 실제 장치에서의 queue overflow | ⬜ 미발생 (Mock으로만 확인) |
| Windows 외 환경 | ⬜ 미검증 (라이브러리 import 실패는 Mock으로 확인) |
| AI 파이프라인 연결, 오버레이 | ⬜ 다음 작업 |

## 2026-12-03 - 실시간 번역 파이프라인 (WASAPI → VAD → STT → 번역)

### 변경 내용
- `integration/live.py`: `LoopbackCapture` 청크를 기존 `translate_stream()`에 연결. `SilenceGate`(디지털 무음은 VAD 모델도 생략), `ArrivalClock`(발화 종료 시각 추정)
- `integration/live_cli.py`: 장치 선택, 모델 로딩 후 캡처, 즉시 출력, 요약 통계, Ctrl+C 1회(마무리) / 2회(중단)
- 기존 코드의 작은 추가: `Utterance.speech_end_time`, `SegmentResult` 대기시간 필드, `translate_stream(speech_end_clock, abort_event)`, `BoundedQueue.peak_size`, `CaptureStats.queue_peak`
- 캡처 오류는 예외로 끝내지 않고, 이미 받은 발화를 번역한 뒤 오류를 보고
- 테스트: `tests/test_live.py` Mock 15개, `tests/test_live_real.py` 실제 장치 1개

### 문제와 해결
- 발화 종료 시각이 약 0.1초 늦게 추정됨 (멈추기 직전의 샘플은 다음 데이터가 올 때까지 버퍼에 남음) → 직전 청크들의 도착 시각에서 앞으로 계산해 가장 이른 값을 사용
- 실제 장치 E2E에서 Ctrl+C 후 프로세스가 끝나지 않음 → 원인은 검증 스크립트를 실행한 셸의 "Ctrl+C 무시" 속성이 자식 프로세스에 상속된 것. 스크립트에서 `SetConsoleCtrlHandler(None, False)`로 해제하자 같은 앱 코드가 정상 종료. 앱 코드는 수정하지 않음
- 무한 대기 방지: 실제 장치 테스트에 전체 60초 제한(초과 시 `taskkill /T`). venv의 `python.exe`는 자식 프로세스를 띄우므로 트리 전체를 종료해야 함

### 실제 Windows 검증 (Synaptics 스피커 48kHz, STT `base.en` int8, NLLB int8, CPU)
| 시험 | 발화 / 번역 | 유실 | 발화 종료 → 출력 (평균 / 최대) | CPU (코어 1개 = 100%) | 메모리 (로딩 후 → 종료, 최대) |
|---|---|---|---|---|---|
| `sample.wav` 1회 | 2 / 2 | 0 | 1.44 / 1.45s | 67% | 905→933, 1194MB |
| `sample.wav` 8회 연속 (36초) | 16 / 16 | 0 | 1.39 / 1.56s | 155% | 905→948, 1193MB |
| 60초 무음 | 0 / 0 | 0 | - | 2.7% | 905→906, 1194MB |
| 재생 중 Ctrl+C | 3 / 3 | 0 | 1.19 / 1.39s | 164% | 905→930, 1194MB |
| 재생 중 Ctrl+C 2회 | 3 / 2 | 미완료 1 (의도), 종료 코드 1 | 1.40 / 1.43s | 158% | 906→943, 1194MB |
| 과부하 (큐 크기 1, `max_speech_seconds` 0.35) | 88 / 14 | speech queue 67 | 3.33 / 7.10s | 381% | 905→944, 1194MB |
| `tests/test_live_real.py` | 2 / 2 | 0 | 1.45 / 1.52s | 63% | 905→932, 1194MB |

- 8회 연속 재생의 단계별 평균: VAD 대기 0.58s, 큐 대기 0.00s, STT 0.57s, 번역 0.24s
- 모든 시험에서 오디오 블록 drop / driver overflow 0. 모델 로딩 약 2.3~5.4초
- 60초 무음: VAD 모델 호출 2블록, 생략 475블록, STT·번역 호출 0
- 과부하 시험의 나머지 발화: 단어 없음 6, 번역 실패 1. 짧게 강제로 자른 조각이라 인식 품질은 평가 대상이 아님
- Ctrl+C 시험은 종료 코드와 요약 출력까지 확인 (신호 후 약 1초 안에 종료)
- 인식 품질: 같은 파일도 캡처 시점에 따라 인식 결과가 조금씩 달라지고 STT 오인식이 있음 (파일 모드에서도 발생)
- 번역 품질: 오인식이 그대로 번역에 전달되고 일부는 영어가 남거나 뜻이 달라짐. 실사용 수준이 아니며 WER·번역 품질 점수는 미측정

### 검증 상태
| 항목 | 상태 |
|---|---|
| 전체 테스트 (기존 187 + Mock 15), 실제 모델 테스트 포함 | ✅ 202개 통과 |
| 실제 장치 통합 테스트 (`test_live_real.py`) | ✅ 1개 통과 (17초) |
| 지연시간 목표 1초 미만 | ❌ 미달 (8회 연속 재생 평균 1.39초, 최대 1.56초) |
| STT 인식 정확도 / 번역 품질 | ❌ 오인식·번역 품질 문제 확인 |
| 사용자가 터미널에서 직접 누른 Ctrl+C (실시간 CLI) | ⬜ 미검증 (콘솔 이벤트를 프로그램으로 전송해 확인) |
| 장치 분리, 기본 장치 변경, 여러 출력 장치 | ⬜ 미검증 (장치 오류는 Mock) |
| 장시간 실행, 게임 실행 중 부하·FPS, 실제 게임 음성 | ⬜ 미검증 |
| 실제 STT·번역 추론 오류 | ⬜ 미발생 (Mock으로 확인) |

## 2026-12-03 - 자막 오버레이 UI (PySide6, Mock 데이터)

### 변경 내용
- `PySide6-Essentials==6.11.3` 설치 (승인 후, 의존성 `shiboken6==6.11.3`만 추가, 설치 약 205MB)
- `overlay/window.py`: 프레임 없는 반투명 창, 2줄 배치·말줄임, 왼쪽 하단 배치, 모니터 선택
- `overlay/subtitle_manager.py`: `SubtitleBuffer`(순수 로직) + `SubtitleManager`(스레드 안전 `submit()`, single-shot 만료 타이머)
- `overlay/demo.py`: Mock 자막을 작업 스레드에서 보내는 데모
- `config.py`: `overlay_*` 설정 7개와 범위 검사
- `tests/test_overlay.py`: 단위 테스트 28개 (Qt offscreen)

### UI 설계와 동작
- 흐름: 아무 스레드 `submit(text)` → queued Signal → UI 스레드 `SubtitleBuffer` → `changed(list)` → `OverlayWindow`
- 자막이 바뀔 때만 다시 그리고, 타이머는 다음 만료 시각에 한 번만 동작
- 향후 연결: `on_segment`에서 상태가 OK이면 `manager.submit(segment.translated_text)` 호출 (이번에는 연결하지 않음)

### 문제와 해결
- 창을 처음 표시할 때 paint가 두 번 발생해 "반복 렌더링 없음" 테스트가 실패 → 표시 직후 안정화 시간을 둔 뒤 횟수를 비교

### 자동화 테스트
| 항목 | 결과 |
|---|---|
| 오버레이 단위 테스트 (offscreen) | ✅ 28개 통과 |
| 전체 회귀 (기존 203 + 신규 28, 실제 모델·실제 오디오 테스트 포함) | ✅ 231개 통과 (85초) |

### 실제 Windows GUI 검증 (모니터 1개, 1536×864 논리, 배율 125%)
| 항목 | 결과 |
|---|---|
| 위치·크기 | 왼쪽 20 / 하단 120, 2줄 자막 235×52 (물리 294×65px) |
| 창 속성 (Win32 확장 스타일) | TOPMOST, TRANSPARENT, LAYERED, NOACTIVATE, TOOLWINDOW 설정 / APPWINDOW 없음 |
| 반투명 | 흰 창 위 배경 픽셀 (127,127,127), 글자 최대 밝기 255, 캡처 이미지 확인 |
| 클릭 통과 | 오버레이 중앙의 실제 클릭이 아래의 다른 프로그램 창에 전달됨 |
| 포커스 | 표시·클릭·연속 자막 후에도 다른 프로그램이 전면 창 유지 |
| 만료 | 5.02초 후 창 숨김 |
| 연속 자막 30개 | 최신 2개만 표시 |
| 긴 자막 | 266×52, 2줄, `…` 말줄임 |
| 배율 175% (`QT_SCALE_FACTOR` 추가) | 279×52, 여백 20 / 120 유지, 2줄 |
| 종료 | 데모 `--once` 종료 코드 0 (36.6초), 콘솔 Ctrl+C 이벤트 후 0.16초에 종료 코드 0 |

### CPU / 메모리 참고값 (오버레이만 실행한 검증 프로세스, AI 모델 없음)
| 상태 | CPU (코어 1개 = 100%) | 메모리 (Working Set, 최대) | paint 횟수 |
|---|---|---|---|
| 숨김 대기 10초 | 0.00% (측정 해상도 이하) | 59.3 (60.2) MB | 0 |
| 자막 1개 표시 4초 | 0.00% (측정 해상도 이하) | 59.2 (60.2) MB | 2 |
| 0.5초마다 새 자막 8초 | 0.38% | 59.3 (60.2) MB | 16 |

- 데모는 Ctrl+C 처리를 위해 0.2초 타이머를 추가로 사용함 (위 측정에는 미포함)
- 짧은 측정이며 DWM(화면 합성)의 GPU 사용량은 포함하지 않음

### 미검증 항목과 기술적 한계
- 실제 게임(창 모드·테두리 없는 창) 위 표시, 안티치트 환경, FPS 영향
- 독점 전체 화면: 지원을 보장하지 않음
- 실제 다중 모니터, 모니터별로 다른 배율, 실행 중 해상도·모니터 변경 (좌표 계산만 단위 테스트)
- 사용자가 직접 누른 Ctrl+C, 장시간 실행
- 다른 항상-위 창이 나중에 뜨면 가려질 수 있음 (숨김 → 표시될 때만 맨 위로 올림)
- 280px·2줄을 넘는 번역문은 뒷부분이 잘림. 밝은 장면에서는 50% 배경의 대비가 낮을 수 있음
- AI 파이프라인과 함께 실행한 부하·지연시간은 미측정 (미연결)

## 2026-12-03 - 실시간 번역 파이프라인과 오버레이 연결

### 변경 내용
- `integration/overlay_cli.py` (새 진입점): Qt는 메인 스레드, 파이프라인(모델 로딩·캡처·VAD)은 `pipeline` 스레드, STT·번역은 기존 Worker. 번역 성공 시 `SubtitleManager.submit()` 호출
- `integration/live_cli.py`: 재사용을 위해 `run_session()`(`on_translation`, `on_listening`), `build_parser()`, `load_session_config()`, `prepare_process()`, `stop_signals()`, `list_devices()`로 분리. 터미널 CLI의 옵션과 동작은 동일
- `overlay/subtitle_manager.py`: 대기 번역문을 최대 `max_subtitle_lines`개로 제한하고 대기 Signal은 1개만 유지. `close()` 이후의 `submit()`은 무시. 전달 지연 통계 추가
- 종료: Ctrl+C·오류는 즉시 닫고, `--seconds` 종료는 마지막 자막 만료 후 닫음. UI가 먼저 실패하면 stop/abort 후 파이프라인 스레드를 최대 40초 대기
- 창 디자인(`window.py`)은 변경 없음

### 문제와 해결
- UI 타이머 지연 최대값이 약 560ms로 측정됨 → 구간을 나누어 보니 모델 로딩 중에만 발생(약 550ms), 캡처 중에는 12~31ms. 로딩 중에는 자막이 없어 그대로 둠 (원인 분석·개선은 성능 단계로 보류)
- 실제 장치 관찰 스크립트에서 Ctrl+C 후 종료가 6초 이상으로 보임 → 스크립트가 자신의 소리 재생 종료를 기다린 뒤 시간을 잰 것. 측정 위치를 고쳐 다시 확인하니 신호 후 1.4초에 종료

### 테스트
| 항목 | 결과 |
|---|---|
| 신규 Mock 테스트 (`test_overlay_integration.py` 8개, `test_overlay.py` 2개 추가) | ✅ 통과 |
| 실제 장치 테스트 `test_live_real.py` (터미널 / 오버레이, 각 60초 제한) | ✅ 2개 통과 |
| 전체 회귀 (기존 231 + 신규 11, 실제 모델·실제 오디오 포함) | ✅ 242개 통과 (115초) |

- 기존 테스트 1개 수정: 대기 번역문을 합치도록 바뀌어 "submit 20회 → 갱신 20회" 대신 "UI 스레드에서만 갱신, 최신 2줄"을 확인

### 실제 Windows 검증 (`sample.wav` 스피커 재생, 1536×864 배율 125%, 흰 배경 창 위에서 Win32·화면 캡처로 관찰)
| 시험 | 번역 / 발화 | 유실 | 발화 종료 → 번역 출력 (평균 / 최대) | CPU (코어 1개 = 100%) | 메모리 (로딩 후 → 종료, 최대) |
|---|---|---|---|---|---|
| 1회 재생 (18초) | 2 / 2 | 0 | 1.38 / 1.39s | 49% | 948→978, 1237MB |
| 4회 연속 재생 (30초) | 8 / 8 | 0 | 1.36 / 1.41s | 115% | 948→978, 1238MB |
| 재생 중 Ctrl+C | 3 / 3 | 0 | 1.28 / 1.38s | 120% | 948→977, 1237MB |

- 재생 전 무음에는 창 없음. 터미널 출력 후 약 50ms 안에 창 표시 확인 (관찰 주기 50ms)
- 마지막 자막 약 5.0초 후 숨김. 캡처 이미지로 한국어 2줄 표시 확인
- `submit()` → UI 스레드 전달: 평균·최대 0.2ms. 대기 중 교체된 번역문 0
- 캡처 시작 후 전면 창 변경 0회, 종료 후 남은 창·프로세스 없음. Ctrl+C 후 약 1.4초에 종료 코드 0
- CPU·메모리는 파이프라인과 오버레이를 합친 프로세스 값. 터미널 CLI 측정(로딩 후 905MB, 최대 1194MB)보다 약 45MB 많음. CPU는 재생 비율이 달라 직접 비교하지 않음

### 미검증 항목과 한계
- 실제 게임(창 모드·테두리 없는 창) 위 표시, 안티치트 환경, FPS 영향. 독점 전체 화면은 보장하지 않음
- 실제 다중 모니터, 모니터별 배율, 장시간 실행, 실제 게임 음성
- 사용자가 직접 누른 Ctrl+C (콘솔 이벤트를 프로그램으로 전송해 확인), 실행 중 장치 분리 (Mock으로만 확인)
- 지연시간 목표(1초 미만) 미달, STT 오인식·번역 품질 문제는 그대로. 성능 최적화는 다음 PR

## 2026-12-03 - 성능 벤치마크와 원인 분석 (`feature/performance-benchmark`)

### 변경 내용
- `benchmark/run.py`(CLI), `benchmark/probe.py`(디코딩 진단), `benchmark/wer.py`
- `benchmarks/sentences.json`, `benchmarks/make_tts_samples.ps1` (음성과 결과는 git 제외)
- `tests/test_benchmark.py` (Mock). 제품 코드와 기본 설정은 변경하지 않음

### 실행 방법
```powershell
powershell -ExecutionPolicy Bypass -File benchmarks/make_tts_samples.ps1   # TTS 음성과 manifest 생성
$env:PYTHONPATH="src"
.\.venv\Scripts\python.exe -m gamelingua.benchmark.run benchmarks/data/manifest.json --repeat 3
```
- 옵션: `--realtime`(VAD·큐 대기), `--snr 5`, `--reverse`, `--temperature 0`, `--stt-threads 2`, `--hotwords`, `--initial-prompt`, `--no-speech-threshold`, `--condition-on-previous-text`, `--whole-file`, `--config`
- 실제 녹음은 manifest에 `wav`와 `reference`(들리는 영어 문장)를 적어 사용
- 진단 읽는 법: `decode_calls` > 1이면 temperature fallback 재시도, `encoder_calls` > 1이면 여러 window 처리, `cpu_cores`가 평소보다 크게 낮으면 CPU를 충분히 할당받지 못했을 가능성

### 현재 설정 (코드와 faster-whisper 1.2.1 기본값 확인)
| 항목 | 값 |
|---|---|
| STT 모델 / compute_type | base.en / int8, CPU |
| STT CPU 스레드 | 지정 안 함 (라이브러리 기본) |
| Beam size | 1 |
| Temperature fallback | 켜짐: 0.0~1.0 6단계 (`compression_ratio` > 2.4 또는 `avg_logprob` < -1.0이면 재시도, 재시도는 `best_of`=5 샘플링) |
| initial_prompt / hotwords | 없음 |
| condition_on_previous_text | True (발화마다 별도 호출이라 발화 사이에는 이어지지 않음) |
| no_speech_threshold | 0.6 |
| VAD threshold / 종료 무음 / Pre-roll | 0.5 (종료 판정 0.35) / 500ms(실제 16프레임 = 512ms) / 200ms(7프레임), 분류 단위 128ms |
| 번역 | NLLB-200 600M int8, 4스레드, beam 4, max_decoding_length 256, 용어 규칙 켜짐 |

### 측정 결과 (i5-1135G7 4코어, TTS 8문장 × 3회, 초)
| 조건 | WER | STT 평균 / 최대 | 번역 평균 / 최대 | 재시도 발화 |
|---|---|---|---|---|
| 깨끗한 음성 (순차) | 0.0% | 0.62 / 0.71 | - | 0 / 24 |
| 깨끗한 음성 (실시간) | 0.0% | 0.55 / 0.69 | 0.25 / 0.57 | 0 / 24 |
| SNR 20 / 10 / 5 / 0 dB | 5.6 / 8.3 / 13.9 / 27.8% | 평균 0.69 / 0.78 / 0.68 / 0.69 | 평균 0.25~0.31 | 모두 0 / 24 |

- 실시간 모드: VAD 대기 0.56 / 0.63, 큐 대기 0.00, 총 지연 1.36 / 1.72, 큐 drop 0, 메모리 로딩 후 875MB / 최대 1189MB
- STT 시간의 대부분은 인코더(약 0.5~0.6초)이며 0.8초 발화와 2.8초 발화가 비슷함 (Whisper는 입력을 30초 길이로 채워 처리)
- SNR 5·0dB에서 `--temperature 0`은 WER과 시간에 차이가 없었음 (재시도가 원래 없었음)

| 부하 없는 STT 스레드 | STT 평균 / 최대 | 번역 평균 |
|---|---|---|
| 2 | 0.74 / 0.81 | 0.23 |
| 4 | 0.67 / 0.75 | 0.26 |
| 8 | 0.80 / 0.95 | 0.32 |

### 원인 분석
| 현상 | 확인된 것 | 확인되지 않은 것 |
|---|---|---|
| STT 2~3초 급증 | **재시도로 재현 가능:** 거꾸로 재생한 음성(약 2.2초)은 디코딩 6회, 2.54초와 3.81초(임시 스크립트), `temperature 0`이면 1회 0.73초. `--reverse` 24발화 중 9개가 재시도, STT 평균 2.76초(재시도 없음 0.65초), 최대 3.58초. `--reverse --temperature 0`은 재시도 0, 최대 0.77초. 재시도 결과는 샘플링이라 실행마다 다름 | 실제 영상의 급증이 재시도 때문인지 (해당 음성을 측정하지 않음). 흰 잡음·단일 톤·겹친 음성·SNR 0~20dB에서는 재시도 없음 |
| CPU 경쟁 | 바쁜 프로세스 4개: STT 평균 1.05~1.24, 최대 1.38. 8개: 한 실행에서 STT 최대 15.4, 번역 최대 56.7, 재시도 0, 사용 코어 약 1개 | 8개 부하의 결과는 실행마다 크게 달랐음(다른 실행은 평소 수준). 원인 미확인, 수치를 일반화하지 않음 |
| VAD 대기 0.52~0.63초 | 설정 구조와 일치: 종료 무음 512ms + 128ms 단위 분류. 실시간 측정 0.56 / 0.63 | 무음 시간을 줄였을 때의 문장 분리 영향 |
| "Bye bye." → "안녕하세요" | **번역 모델의 문제:** STT 없이 텍스트만 입력해도 재현, beam 1·4·8 동일. "bye.", "Goodbye."도 같음 | 다른 모델에서의 결과 |
| STT 오인식 | 잡음이 커질수록 WER 증가 | 실제 영상·게임 음성의 WER, VAD 분할의 영향, hotwords·prompt·큰 모델의 효과 (옵션만 준비) |

### 테스트
- `tests/test_benchmark.py` (Mock) 12개 통과
- 전체 회귀 `pytest`: 234개 통과, 20개 건너뜀 (실제 모델·장치 테스트는 환경변수 미설정). `--reverse` 추가 후에는 벤치마크 테스트만 다시 실행
- 실제 모델 벤치마크: 순차·`--realtime`·`--snr`·`--reverse`·`--temperature`·`--stt-threads` 실행. `--hotwords`·`--initial-prompt`·`--no-speech-threshold`·`--condition-on-previous-text`는 1회 실행 확인만 (효과 비교 안 함)

### 미검증·다음 단계
- 실제 영상·게임 음성 (정답 문장이 있는 녹음 필요). `sample.wav`는 정답 기록이 없어 WER에 사용하지 않음
- 실제 장치 캡처와 함께 측정, 게임·영상 재생 중 부하, 전원·발열 상태의 영향
- 최적화(재시도 제한, 스레드, VAD 무음 시간, 번역 모델·상용구 처리)는 적용하지 않음

## 2026-12-04 - STT 정확도·추론 설정 실험과 적용 (`feature/stt-optimization`)

### 변경 내용
- `config.py`: `stt_temperature`(기본: 기존 fallback 6단계), `stt_use_initial_prompt`(기본 `false`), `stt_initial_prompt`(발로란트 용어) 추가와 값 검증
- `stt/recognizer.py`: `transcribe_options()`로 설정을 `transcribe()`에 전달. `benchmark/run.py`의 설정 기록도 같은 함수를 사용
- `benchmarks/stt_experiment.py`(compare / hallucination / sweep / paired / report), `benchmarks/negative_sentences.json`(비게임 문장), `make_tts_samples.ps1`에 입력·출력 인자
- `tests/test_stt.py`: 신규 설정 테스트. 모델(base.en INT8), CPU 스레드(자동), beam 1, 번역·VAD·UI는 변경 없음
- 제품 기본 동작은 이전과 같음. temperature 0은 JSON의 `"stt_temperature": [0.0]`로 선택 (처음에는 기본값으로 적용했다가 아래 환각 확인 후 되돌림)

### 1차: 변수 하나씩 비교 (TTS 8문장 × 깨끗함·SNR 20/10/5/0dB, 2라운드, 초)
| 설정 | WER | 용어 | 평균 (빠른 / 느린 구간) | P95 / 최대 (혼합) |
|---|---|---|---|---|
| baseline | 11.1% | 82/100 | 0.53 / 1.63 | 1.74 / 1.85 |
| temp 0.0,0.2,0.4 | 11.1% | 82/100 | 0.63 / 1.76 | 1.86 / 1.90 |
| temp 0 | 11.1% | 82/100 | 0.53 / 1.74 | 1.84 / 1.88 |
| 스레드 1 / 2 / 4 | 11.1% | 82/100 | 1.20·0.75·0.55 / 3.79·2.26·1.59 | 4.01·2.33·1.88 / 4.30·2.38·2.24 |
| beam 3 | 11.1% | 82/100 | 0.65 / 1.78 | 1.89 / 2.01 |
| beam 5 | 11.1% | 82/100 | - / 1.74 | 1.93 / 1.97 |
| hotwords | 6.7% | 92/100 | - / 1.66 | 1.84 / 1.93 |
| initial prompt | 5.6% | 92/100 | 0.57 / - (다른 라운드 혼합 0.83) | 1.74 / 1.87 |

- 일반 음성의 재시도는 모든 설정에서 0회. 메모리(STT만) 로딩 후 약 186MB, 최대 약 328MB. 사용 코어는 자동·4스레드 약 3.8~3.9
- 발화마다 설정을 번갈아 실행한 지연 비교(32발화): baseline 대비 중앙값 beam 3·5는 1.02, hotwords·prompt는 1.03
- 역재생(재시도 진단, 32발화): 추가 디코딩 60 / 24 / 0회(기존 / 제한 / temp 0), 최대 지연(느린 구간) 8.53 / 6.17 / 2.35초

### 2차: 적용 후보 비교 (`compare`, 시드 0, 1회, 배터리 사용)
| 입력 | 지표 | 기존 fallback | temp 0 | temp 0 + prompt |
|---|---|---|---|---|
| 게임 문장 40발화 | WER / 용어 | 11.1% / 41/50 | 11.1% / 41/50 | 5.6% / 46/50 |
| | STT 평균 / P95 / 최대 | 0.67 / 1.65 / 1.69 | 0.68 / 1.60 / 1.70 | 0.66 / 1.60 / 1.77 |
| | prompt 단어 오삽입 | 0 | 0 | 1 ("spike" → "site") |
| 비게임 문장 24발화 (깨끗함·SNR 10/0) | WER / 오삽입 | 2.4% / 0 | 2.4% / 0 | 2.4% / 0 |
| | STT 평균 / 최대 | 0.61 / 0.65 | 0.60 / 0.65 | 0.62 / 0.68 |
| 음성 아닌 입력 8개 (STT 직접) | 출력이 있는 입력 | 3 | 4 | 3 |
| | prompt 단어 오삽입 | 0 | 0 | 112 (반복 환각) |
| | STT 평균 / 최대 | 0.66 / 1.25 | 0.63 / 1.02 | 0.95 / 1.51 |

- 음성 아닌 입력: 디지털 무음 1·5초, 흰 잡음 RMS 0.001/0.01/0.1, brown 잡음, 440Hz 톤, 충격음형 잡음. **VAD는 8개 모두 발화 0개**
- 기존·temp 0은 무음 5초와 흰 잡음 2개에서 "you"를 출력. temp 0은 충격음형 입력에서 "Okay."를 반복했고, 기존 설정은 재시도 1회 후 출력하지 않음
- prompt를 켜면 흰 잡음·톤·충격음에서 "Vandal", "fire", "B site"가 반복됨 → 기본값은 끔

### 문제와 해결
- 같은 baseline의 STT 평균이 라운드에 따라 0.53초와 1.63초로 약 3배 차이. 배터리 사용 중이었으나 원인은 확인하지 못함 → 구간을 나눠 적고, 지연은 한 프로세스에서 설정 순서를 돌려 가며 비교
- 처음의 오삽입 지표는 평가 용어만 세어 "spike" → "site"를 놓침 → prompt의 단어 전체(`site` 등)를 세도록 변경
- 임시 폴더의 실험 스크립트 두 개를 `benchmarks/stt_experiment.py`로 합치고 경로를 저장소 기준으로 변경. 이전 sweep 결과를 `report`로 다시 계산해 같은 WER·지연을 확인

### 3차: 환각 조건, VAD 차단, 필터 가능성 (`hallucination`, 1회)
| 음성 아닌 입력 | VAD 최대 음성 확률 (임계값 0.5) | fallback 출력 | temp 0 출력 | no_speech_prob / avg_logprob / compression_ratio |
|---|---|---|---|---|
| 디지털 무음 1초 | 0.02 | 없음 | 없음 | - |
| 디지털 무음 5초 | 0.02 | "you" | "you" | 0.69 / -0.95 / 0.27 |
| 흰 잡음 RMS 0.001 | 0.07 | 없음 | 없음 | - |
| 흰 잡음 RMS 0.01 / 0.1 | 0.07 / 0.08 | "You" | "You" | 0.90·0.87 / -0.91·-0.86 / 0.27 |
| brown 잡음, 440Hz 톤 | 0.03 / 0.01 | 없음 | 없음 | - |
| 충격음형 잡음 | 0.02 | 없음 (시드 0~4 모두) | "Okay." 반복 | 0.74 / -0.21 / 10.18 |

- 실시간 경로(`SilenceGate` + `translate_stream`, 30ms 청크, STT·번역은 가짜 객체, 속도 조절 없음): 8개 모두 단독 입력에서 발화 0개. 실제 TTS 발화 바로 뒤에 붙여도 발화 구간(0.0~2.8초)만 전달됨
- fallback의 "you"는 이번 변경 전부터 있던 동작. faster-whisper의 기본 건너뛰기는 `no_speech_prob` > 0.6이면서 `avg_logprob` <= -1.0일 때라 적용되지 않음

| 필터 후보 (세그먼트 제거) | fallback 환각 제거 | temp 0 환각 제거 | 정상 발화 손상 (TTS 64발화) |
|---|---|---|---|
| `compression_ratio` > 2.4 | 0/3 | 1/4 | 0/64 |
| `no_speech_prob` > 0.6 | 3/3 | 4/4 | 0/64 |
| `avg_logprob` < -1.0 | 0/3 | 0/4 | 0/64 |

- 정상 발화의 범위(두 설정 동일): `no_speech_prob` 최대 0.14, `avg_logprob` 최소 -0.93, `compression_ratio` 최대 0.94
- 위험: `no_speech_prob` 기준값은 이 데이터를 본 뒤 평가한 것이라 낙관적. 총소리가 겹친 말이나 짧고 작은 콜아웃은 값이 높아 버려질 수 있음(미검증). 반복 콜아웃의 텍스트 압축비는 "Go"×8 2.07, "Push"×8 2.35로 2.4에 가까워, 더 긴 반복은 걸러질 수 있음
- 복구 확인: `load_config()` 기본값과 JSON의 6단계 지정이 모두 fallback으로 전달됨(단위 테스트)
- 결정: 필터는 구현하지 않음. 실제 게임 효과음에서 차단을 확인하지 못해 temperature 0을 기본값으로 하지 않음

### 테스트
- `pytest` 전체(실제 STT·VAD·번역 모델 포함, TTS WAV 사용): 266개 통과, 2개 건너뜀(실제 장치 테스트, `GAMELINGUA_TEST_AUDIO` 미설정)
- `stt_experiment.py`: `compare`, `hallucination`, `report`, `sweep --configs baseline --rounds 1` 실행 확인. 합친 뒤의 `paired`와 전체 `sweep`은 다시 실행하지 않음

### 미검증
- 실제 사람·게임·영상 음성의 WER와 prompt 효과, 실제 게임 효과음에서 VAD 오탐과 환각
- prompt에 없는 평가 용어·요원 이름, temperature 0의 반복 환각 빈도, `no_speech_prob` 필터의 실제 음성 손실률
- 말과 효과음이 겹친 입력, 실시간 장치 캡처에서의 VAD 차단
- 실제 장치 캡처·실시간 모드·게임 실행 중의 지연, 전원 연결 상태의 지연
