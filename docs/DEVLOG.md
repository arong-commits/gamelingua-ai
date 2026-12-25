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

## 2026-12-13 - 문맥 기반 번역 개선 (`feature/translation-optimization`)

### 변경 내용
- `translation/glossary.py`: 게임 신호가 있을 때만 모호한 용어(spike, peek, mid, rotate, low, save, ult, comms 등)를 바꾸고 규칙 태그를 반환. "The the" 중복 수정, 요원 이름 일부(7개)는 한글로 보호. 숫자·사이트 글자·부정어가 사라지면 원문을 사용
- `translation/postprocess.py`(신규): 발동한 규칙의 한국어 용어 보정과 조사 보정, 반복 출력 정리, "blah blah" 처리, 짧은 게임 콜아웃의 일부 어미(하세요/해요/합니다/입니다/있습니다 등)만 반말로 변환
- `config.py`: `translation_game_mode`(기본 true), `translation_repetition_penalty`(1.0, 끔), `translation_no_repeat_ngram_size`(0, 끔). beam 4 등 기존 기본값은 그대로. `backends.py`는 옵션이 켜졌을 때만 CTranslate2에 전달
- `benchmarks/translation_eval.json`(개발 28문장), `translation_validation.json`(검증 41문장), `translation_experiment.py`(`compare`, `decoding`), `docs/TRANSLATION_EVAL.md`(원문/기존/개선 비교표, 사람 평가 열)
- 테스트: `tests/test_translation_context.py` 신규, `test_translation.py`의 요원 이름 기대값만 변경 ("Jett"가 한글로 보호됨)

### 평가 (beam 4, 같은 모델, STT 없음)
| 세트 | 방식 | 누락 | 오역 | 부정 손실 | 반복 |
|---|---|---|---|---|---|
| dev 28 | 기존 | 0 | 4 | 0 | 0 |
| dev 28 | 개선 | 0 | 2 | 0 | 0 |
| validation 41 | 기존 | 7 | 2 | 0 | 1 |
| validation 41 | 개선 | 4 | 0 | 0 | 0 |

- dev는 규칙을 만들 때 본 문장이라 낙관적. validation은 규칙 작성 뒤에 처음 돌렸지만, 이후 버그(조사, 정규식, 반복 상한, v2 정답 목록의 "윗층" 누락)를 고치며 다시 돌렸으므로 완전한 보류 평가는 아님
- 자동 지표는 정해 둔 정답 표현·금지 표현·부정어·반복만 확인. 자연스러움과 의미는 `docs/TRANSLATION_EVAL.md`의 사람 평가 열로 판단
- 해결: "My ult's ready" 자궁→궁극기, "The spike is down" 폭탄→스파이크, "The spike in sales" 오염 없음, "Blah blah", "가"×24 반복→7, 요원 이름 누락
- 해결 못 함: "Run it down", "That's a walk", "play this"(신호 없음), "Defuse it"(무력화), "Peek mid"(중심), "low on A short"("낮습니다"), "two there"(두 가지)
- 반복 억제 옵션: 검증셋에서 지표 동일. 반복 입력 1개만 줄었고 의미가 빠짐 → 기본 끔 (DECISIONS 37)
- 지연: 이번 실행은 기존·개선 모두 평균 0.8~1.0초로 이전(0.27초)보다 느림(원인 미확인, 같은 실행 안에서 기존/개선 차이는 거의 없음). 최대 2.23초 사례는 재현하지 못함
- "기존 로그의 긴 문장 반복 사례": `logs/app.log`는 번역문을 기록하지 않아 원문 사례를 찾지 못함. 대신 반복을 유도하는 합성 문장 5개(r1~r5)를 추가함

### 문제 해결
- 요원 이름·신호 정규식을 `\b` 이스케이프가 깨진 채 저장해(파일에 제어 문자가 들어감) 신호가 감지되지 않음 → 제어 문자를 정규식 이스케이프로 복구하고 테스트로 확인
- `습니다→어` 규칙이 형용사("낮습니다"→"낮어")를 깨뜨림 → 있/없/했/였/됐/갔/왔/봤 뒤로 한정

### 대체 모델 사전 조사 (`Helsinki-NLP/opus-mt-tc-big-en-ko`, 다운로드·설치 안 함)
- 라이선스 `cc-by-4.0`, Marian transformer-big, 약 2.09억 파라미터, 커밋 `ae8606b7`(2023-10-10), flores101 eng-kor BLEU 13.7
- 변환 입력 최소 파일: `model.safetensors` 418MB + `source.spm`/`target.spm`/`vocab.json` 약 2.6MB ≈ 421MB. 전체 저장소는 1.69GB(TF 가중치 포함)
- 변환 명령(공식 문서의 Marian 예시 기반, 이 모델의 int8은 미검증): `ct2-transformers-converter --model Helsinki-NLP/opus-mt-tc-big-en-ko --quantization int8 --output_dir models/opus-mt-tc-big-en-ko-ct2-int8`
- 추가 의존성: 변환용 `transformers[torch]`(수 GB의 torch), 실행 시 `sentencepiece`(`.spm` 로딩). 지금의 `tokenizers`로는 대체 불가(추정)
- 불확실: 카드의 "목표 언어 토큰 `>>id<<` 필수" 문구와 예제가 서로 어긋남, 한국어 토큰 값 미확인, 최대 입력 길이 미기재, BLEU 13.7은 일반 문장 기준이라 게임 대화 품질은 모름

### 테스트
- `pytest -m "not slow"` 291개 통과, 실제 번역 모델 테스트(`test_translation_real.py`, `test_integration_real.py`) 11개 통과·1개 건너뜀

### 미검증
- 사람 평가 점수(비교표의 빈 열), 실제 음성에서 STT 오류와 결합한 결과, 실제 게임 대화 신호 목록의 적합성
- 신호 없는 콜아웃, 반복 입력 1개에서의 옵션 효과, 지연 악화 원인, 대체 모델의 변환·품질·지연

## 2026-12-13 - OPUS-MT 대체 모델 비교 (`feature/translation-optimization`)

### 환경 (기존 `.venv`는 변경하지 않음)
- 변환용 가상환경 `models/convert-venv`(Git 제외 폴더), 설치 목록은 `benchmarks/requirements-convert.txt`(43개: torch 2.15.0, transformers 5.27.1, sentencepiece 0.2.3, ctranslate2 4.9.3, psutil 7.2.2 등). 기존 `.venv`의 `pip freeze`는 작업 전과 동일함을 확인. 제품의 CT2는 4.9.1이고 이번 비교는 4.9.3에서 실행함
- 다운로드: 고정 커밋 `ae8606b7` 중 `model.safetensors`와 토크나이저·설정 파일만 402MB (`models/opus-mt-tc-big-en-ko-hf`)
- 변환: `ct2-transformers-converter --model models/opus-mt-tc-big-en-ko-hf --quantization int8 --output_dir models/opus-mt-tc-big-en-ko-ct2-int8` → 약 49초, 212MB. 변환은 실패하지 않았고 재시도하지 않음

### 변환 후 문제와 원인 (독립 번역 테스트)
- `transformers`의 `AutoTokenizer`로 입력하면 "enemies", "main", "even" 등이 `<unk>`가 되어 HF 원본 모델도 엉뚱한 번역("에픽 -4ll.")을 함 → 변환 오류가 아니라 입력 문제
- 원인: `vocab.json`(32001개)은 `target.spm`과만 일치하고 `source.spm`의 조각 25,330개가 없음. `source.spm`의 id를 그대로 모델 입력 id로 쓰고(문장 끝 `</s>`=2), CT2에는 `shared_vocabulary.json[id]`를 토큰으로 넣으면 모델 카드 예제("2, 4, 6 등은 짝수입니다.")가 재현됨. HF 원본·CT2 int8 둘 다 확인
- 모델 카드의 `>>id<<` 목표 언어 토큰은 쓰지 않아도 정상 번역됨(en-ko 단일 목표)

### 비교 방법 (`benchmarks/translation_compare.py`)
- 같은 105문장(dev 28 + validation 41 + 미사용 holdout 36), beam 4, int8, 4스레드, 모델당 별도 프로세스 1회. 방식은 `none`(용어 처리 없음), `old`(PR #13 이전), `new`(개선)
- holdout은 규칙과 비교 스크립트를 쓰기 전에 만든 문장이지만, 결과를 본 뒤 두 가지(plant 신호, 반복 정리)를 고치고 다시 한 번 돌림. 첫 실행의 NLLB 지연(평균 0.5~0.9초)은 같은 컴퓨터의 다른 부하로 크게 흔들려 폐기하고 두 번째 실행만 보고함
- `docs/TRANSLATION_COMPARE.md`: 원문, NLLB 3종, OPUS 3종 번역, 문장별 지연, 사람 평가 열

### 실측 결과
| 모델 | 평균 지연 (none/old/new) | P95 (new) | CPU 사용률 | RSS 로드 후 / 최대 |
|---|---|---|---|---|
| NLLB 600M int8 | 0.39 / 0.45 / 0.46초 | 1.05초 | 약 400% (4스레드) | 732MB / 1040MB |
| OPUS-MT big int8 | 0.09 / 0.09 / 0.10초 | 0.23초 | 약 400% | 263MB / 427MB |

- 자동 지표(문장 수, 누락/오역): holdout NLLB none 7/0 → new 2/0 (최종 코드 재실행), OPUS none 6/4 → new 2/4. validation NLLB 8/2 → 4/0, OPUS 9/0 → 6/0. OPUS의 old glossary는 validation에서 누락이 9 → 11로 더 나빠짐
- OPUS의 holdout 오역 4개는 모두 일반 문장의 "spike"를 모델이 "스파이크"로 번역한 것(모델 자체 동작)
- 문장 수가 적고 정답 표현을 내가 정한 자동 지표라 통계적 차이는 말할 수 없음. 의미·자연스러움은 사람 평가 필요

### 요청한 확인 사항
1. **"save next round"의 시간 의미**: 기존 개선안은 "next"를 "this"로 바꿔 "이번 라운드"로 번역되게 했음(버그). 한정어를 보존하도록 수정(`skip buying \1 round`)하고, 재작성이 next/last/tomorrow/later/again 등 시간어를 잃으면 원문을 쓰는 검사도 추가. 결과: "다음 라운드" 보존(NLLB·OPUS 모두). 다만 "have to save next round, ..."는 NLLB가 "구매를 건너뛰면 …"(조건문)으로 바꿔 의미가 달라짐 → 재작성 문구의 부작용이 남아 있음
2. **plant 오탐**: `plant`+`spike`를 게임 신호로 보면 "plant a spike of lavender", "Plant the spike on the roof to hold the vine"이 "폭탄/스파이크"로 번역됨(NLLB none은 "톱니"로 정상). `plant`는 단독 신호에서 제거(사이트 글자·enemy 등 다른 신호가 있을 때만 처리). 해결: 일반 문장 2개. 남은 오탐: "The enemy plant is hiding a spike…"(enemy 신호 + spike)는 여전히 "스파이크"로 번역됨. 대가: 신호 없는 "Plant the spike."는 더 이상 "폭탄"으로 바뀌지 않음(NLLB는 그대로도 "스파이크를 심지 마"로 번역)
3. **반복 제거의 정보 손실**: "One enemy at A, one enemy at A short, and one enemy at A main."의 NLLB 출력("A에서 한 적, A에서 한 적, A에서 한 적.")이 "A에서 한 적."으로 줄어 세 명이 한 명이 됨 → 쉼표로 이어진 반복은 합치지 않고, 공백으로만 이어진 반복만 합치도록 수정. 원문에 같은 절이 두 번 나오면("One shot. One shot.") 합치지 않음(`_source_repeats`). 남은 위험: 공백으로 이어진 의미 있는 반복("Go go go"의 개수 등)은 원문 반복 횟수+1까지만 남기므로 그 이상은 잘림. "가"×24는 7개로 잘림(원문 6개)
4. **기존 실시간 로그의 긴 문장 사례**: `logs/app.log`는 번역문을 기록하지 않아(개인정보 보호) 원문 사례를 얻지 못함. 합성 반복 문장 r1~r5와 holdout의 반복 문장 i1~i8로 대체. 실제 사례는 받으면 추가 필요. 관찰: NLLB는 "Go go go…"에서 "가"×24로 폭주하고, OPUS는 "이동 이동 이동 이동"처럼 개수는 줄이지만 폭주하지 않음(원문 6개 → 4개, 개수 손실)

### 추가 발견
- 요원 이름을 한글로 바꿔 넣는 전처리는 NLLB에서는 이름을 지키지만 OPUS에서는 3/3 이름이 사라짐(`protect_names=False` 옵션 추가, 비교에서 OPUS는 끔)
- OPUS는 "Defuse it"을 "그것을 거부하십시오", "enemies"를 "원수"로 번역하고, "~십시오" 문체와 띄어쓰기 오류가 보임. 후처리가 OPUS 출력을 바꾼 것은 의도한 용어·어미 변경뿐임(24/105문장)
- 후처리가 의도와 다르게 줄인 문장은 NLLB의 "가"×24뿐(의도한 동작)

### 테스트
- `pytest -m "not slow"` 303개 통과, 실제 NLLB 번역·통합 테스트 11개 통과·1개 건너뜀. 새 테스트: plant 단독 비신호, 시간어 보존, 쉼표 나열 보존, 절 반복 보존, `protect_names`

### 미검증
- 사람 평가(`docs/TRANSLATION_COMPARE.md`의 빈 열), 실제 음성+STT 오류 결합, 실제 게임 대화에서의 신호 목록 적합성
- NLLB·OPUS 지연의 장시간 안정성(이번 지연은 한 번 실행, 첫 실행은 부하로 흔들림), 제품 CT2 4.9.1에서의 OPUS 동작(비교는 4.9.3), Windows 전원 연결 상태
- OPUS의 소스 토크나이저 불일치가 저장소 문제인지 transformers 5.x 문제인지(5.x가 아닌 4.x에서는 확인하지 않음)
- OPUS 제품 통합(백엔드 클래스, `sentencepiece` 의존성, 모델별 전처리 설정)은 구현하지 않음

## 2026-12-13 - DAY 5 최종 검증과 정리 (`feature/translation-optimization`, PR #13)

### DAY 5 목표와 구현 요약
- 목표: 직역 중심의 번역을 게임 문맥에 맞게 개선하되 일반 대화는 오염시키지 않기
- 구조: 영어 입력 → `glossary.preprocess`(신호 검사, 규칙 태그) → NLLB(beam 4) → `postprocess`(발동한 규칙의 용어·조사 보정, 반복 정리, 일부 어미 반말화) → 출력. `translation_game_mode`로 문맥 처리를 끄고 `translation_use_glossary`로 전체를 끔
- 평가 도구: 개발·검증·미사용 문장 105개, `benchmarks/translation_experiment.py`(기존 대비), `translation_compare.py`(NLLB 대 OPUS-MT, 자원 측정), `docs/TRANSLATION_EVAL.md`, `docs/TRANSLATION_COMPARE.md`

### 사용자 직접 평가 (20문장)
| 평가 | 문장 수 | 비율 |
|---|---|---|
| NLLB 선택 | 1 | 5% |
| OPUS-MT 선택 | 4 | 20% |
| 둘 다 사용 가능 | 3 | 15% |
| 둘 다 부적합 | 12 | 60% |

- 두 모델 모두 게임 문맥 이해와 자연스러운 번역에 한계가 있고, 60%는 어느 쪽도 쓸 수 없었음. 후처리·용어 규칙만으로는 한계가 분명함
- 결정: NLLB를 기본 모델로 유지, OPUS-MT는 경량 실험 후보로만 기록, OPUS-MT 백엔드 통합은 이번 PR에서 제외, 반복 억제 옵션은 기본 끔 유지, 경량 LLM 기반 문맥 번역은 데스크톱 환경에서 별도로 검토 (DECISIONS 38)

### 최종 코드 검토에서 보수적으로 바꾼 규칙 (정보 손실 방지)
- 약한 신호(`enemy`, `rifle`, `flank`)는 일반 영어에도 흔하므로 약한 변환(rotate, mid, low 등)에만 허용하고, `spike`→`bomb`, `peek`, `heaven`은 강한 신호(site 글자, ult, defuse, 요원 이름 등)가 있을 때만 변환. 결과: "The enemy plant is hiding a spike in the garden."의 오탐 제거
- `save this/next round`는 게임 신호가 있을 때만 변환("Save the next round of funding."은 그대로). `comms`도 단독 신호에서 제거하고 다른 신호가 있을 때만 "voice chat"으로 변환("We lost comms with the ship."은 그대로)
- 반복 상한은 최소 3개(원문 반복 1회짜리 절 중복이 있어도 한국어의 정상적 3회 반복을 자르지 않음)
- 점검 항목: 숫자·사이트 글자·부정어·시간어는 재작성 전후 비교로 보존, 반복 정리는 공백으로만 이어진 반복에 한정하고 쉼표 나열과 원문 반복은 건드리지 않음, 반말 변환은 8단어 이하 게임 콜아웃의 일부 어미에만 적용(정중 표현이 있으면 제외)
- 설정 호환: 새 설정 3개(`translation_game_mode`, `translation_repetition_penalty`, `translation_no_repeat_ngram_size`)는 모두 기본값이 있어 기존 JSON 설정이 그대로 동작. 기본 beam 4, 반복 억제 끔

### 최종 실측 (최종 코드, 같은 105문장·beam 4·int8·4스레드, 1회)
- NLLB 평균 0.39(none) / 0.45(old) / 0.46(new)초, P95 0.80 / 0.88 / 1.05초, 최대 1.51초. OPUS 평균 0.09 / 0.09 / 0.10초, P95 0.16 / 0.15 / 0.23초. 이 컴퓨터의 다른 부하로 같은 코드도 실행마다 NLLB 평균이 0.31~0.46초로 흔들렸고, glossary 전후의 지연 차이는 그 오차 안임
- 메모리: NLLB 로드 후 732MB·최대 1040MB, OPUS 263MB·427MB
- 자동 지표(누락/오역): dev NLLB new 0/2, validation 4/0, holdout 2/0(none 7/0). 반복 지표 1건은 쉼표 나열("A에서 한 적, A에서 한 적, …")을 반복으로 센 지표의 오탐이며 출력은 정상적으로 유지됨

### 최종 테스트 (실제 실행한 것만 기록)
- `pytest -m "not slow"`: 307개 통과
- 실제 모델 테스트(`-m slow`, `GAMELINGUA_TEST_WAV=sample.wav`, NLLB 경로 지정): 18개 통과, 2개 건너뜀(장치 테스트, 아래에서 따로 실행)
- `integration.cli sample.wav`(STT → MT): 2개 발화 모두 번역 성공, 유실 0. 인식문 "2 Nm at A main"과 "Locate to be safe."는 STT 오인식으로 번역 품질과 무관(STT는 이번 PR에서 변경하지 않음)
- 실제 장치 `tests/test_live_real.py`(`GAMELINGUA_TEST_AUDIO=1`): 2개 통과. WASAPI 루프백 → VAD → STT → MT → 오버레이 경로에서 발화 2개 처리, 자막 2개 표시, 큐 유실 0, 캡처 드롭 0, 발화 종료 → 출력 평균 1.35초(최대 1.38초), CPU 64%(한 코어 기준), 메모리 최대 1238MB. 지연 목표(1초 미만)는 여전히 미달
- 실제 게임 위에서의 동작, 전원 연결 상태와 장시간 안정성은 검증하지 않음

### 남은 한계
- 신호가 없는 짧은 콜아웃("Run it down", "That's a walk")과 STT 오류는 해결하지 못함. 사용자 평가에서 둘 다 부적합이 60%
- 규칙의 신호 목록은 직접 고른 것이라 새 용어마다 갱신이 필요하고, 실제 게임 대화에서의 적합성은 미검증

## 2026-12-14 - Security Hardening: Gitleaks pre-commit hook (`chore/security-hardening`)

### 보안 감사 요약 (읽기 전용, 기존 git/gh 도구) [실측]
- 범위: 모든 ref 34커밋, 로컬 브랜치 2개, 원격 브랜치 12개, 태그 0개. GitHub PR ref 14개는 모두 로컬 이력에 포함. 이력 내 경로 90개, 삭제 파일 0, 바이너리 0
- 인증 정보: 14개 유형 정규식과 키워드로 검사해 현재·과거 모두 0건. 양성 대조 검사로 검색이 동작함을 확인했고 검사 오류는 0
- 개인정보: 파일 내용에서 0건. 공개 저장소의 과거 커밋 작성자 메타데이터에 개인 이메일이 있음(이력 재작성은 하지 않음). 커밋 메시지·PR 본문의 이메일 탐지는 Co-Authored-By 봇 주소로 인한 오탐
- `.gitignore` 미흡 항목: `.env` 변형, 인증 파일, 개인키·인증서, 음성 파일, `models/` 밖의 모델 가중치, 임시·백업, Hugging Face 인증 파일
- GitHub 설정: 공개 저장소, secret scanning·push protection 활성, non-provider patterns·validity checks 비활성, 경고 0건
- 사용자 후속 조치: GitHub 이메일 비공개, 로컬 Git에 noreply 이메일 적용, Gitleaks 8.30.1 설치(PowerShell·Git Bash에서 실행 확인)

### Gitleaks 전체 이력 검사 [실측, 사용자 실행]
- 명령: `gitleaks git --redact=100 --log-opts="--all --diff-merges=first-parent" .`
- 결과: 34커밋(일반 20, 병합 14), 1.13 MB, 517ms, no leaks found, 종료 코드 0

### 도입 내용
- `.githooks/pre-commit`(POSIX sh): gitleaks가 없으면 설치 안내와 함께 차단(fail-closed) → 저장소 루트로 이동 → `gitleaks git --pre-commit --staged --redact=100 --exit-code 2 -v` 실행. 종료 코드 0은 통과, 2는 "비밀정보 탐지"로 차단, 그 외는 "검사 실패"로 차단. 절대경로 없음
- `.gitattributes`: `.githooks/* text eol=lf`. `autocrlf` 환경에서 hook이 CRLF로 바뀌어 실행되지 않는 문제를 막음
- `.gitignore` 보안 섹션: `.env` 변형(`.env.example`은 예외), 인증 파일(`tokenizer.json`은 잡지 않도록 좁게), 개인키·인증서, 음성 파일, `transcripts/`·`translations/`, 모델 가중치, 임시·백업, HF 인증, 보안 검사 산출물
- 활성화: PC마다 저장소 로컬 범위로 1회 `git config core.hooksPath .githooks` (이 PC는 적용 완료). 절차는 README 20절
- 문제 해결: gitleaks를 설치한 뒤 재시작 전 세션에서는 PATH가 반영되지 않아 gitleaks를 찾지 못했음. 터미널과 Claude Code를 재시작해야 함

### 검증 결과 [실측, qa-engineer]
격리된 일회용 저장소에서 `git hook run pre-commit`의 종료 코드로 판정했다. 실제 커밋은 만들지 않았다.

| 항목 | 내용 | 결과 |
|---|---|---|
| T1 | 정상 파일(일반 코드 + `.gitignore`·hook·`.gitattributes` 사본) | 종료 코드 0, no leaks found, 통과 |
| T2 | 무작위로 만든 가짜 GitHub 토큰 | hook 종료 코드 1, RuleID `github-pat` 탐지, "Secrets detected" 차단, 통과 |
| T3 | 출력 마스킹 | 출력에 가짜 값 원문 0회, REDACTED 표기 확인, 통과 |
| T4 | gitleaks 단독 실행 종료 코드 | 2, 통과 |
| T5 | 검사 오류(존재하지 않는 설정 파일 지정) | 종료 코드 1, "scan failed" 차단, 통과 |
| T6 | AWS 문서 예시 키(`...EXAMPLE`) | 종료 코드 0, 기본 allowlist로 탐지 안 됨. 통과가 아니라 한계로 기록 |
| T7 | gitleaks 미설치(PATH에서 제외) | 종료 코드 1, "not found" 차단과 설치 안내, 통과 |

- `.gitignore`: 정상 파일 12개(`.env.example`, 소스, 테스트, `tokenizer.json`, README 등)는 ignore되지 않음. 민감 경로 32개는 ignore됨. 추적 중인 파일 중 새 규칙에 걸리는 파일 0. `git diff --check` 통과

### 한계와 미검증
- [한계] 정규식 기반이라 모든 비밀을 잡지 못함. 기본 allowlist 때문에 AWS 문서 예시 키 같은 값은 탐지되지 않음(T6)
- [한계] `--no-verify`로 hook을 우회할 수 있음. 기술적 차단이 아니라 `CLAUDE.md`의 운영 규칙으로 금지함
- [한계] PC마다 gitleaks 설치와 `core.hooksPath` 설정을 수동으로 해야 함
- [실측, 2026-12-14, 사용자가 Windows PowerShell 5.1에서 직접 실행, Gitleaks 8.30.1, 격리된 일회용 테스트 저장소에서 `git hook run pre-commit`] 정상 데이터: 종료 코드 0, 검사 시간 276ms. 가짜 GitHub 토큰: 종료 코드 1, 검사 시간 279ms, github-pat 탐지 1건, REDACTED 마스킹 정상. 테스트 staging 원복 및 테스트 폴더(`security-test/`) 삭제 완료, hook 실행 권한 100755 확인. 실제 `git commit` 경로는 아래 항목대로 [미검증]
- [미검증] 다른 PC(노트북)에서의 적용
- [미검증] 실제 `git commit` 경로와 한국어가 포함된 실제 경로에서의 동작(테스트는 `git hook run`으로 대체). 첫 실제 커밋 때 [실측]으로 갱신 예정
- [한계] pre-commit hook은 `git commit`으로 만드는 커밋만 검사함. 충돌 없는 자동 merge(별도 `pre-merge-commit` hook 영역), rebase, cherry-pick, `git am`으로 들어오는 커밋과 GitHub 웹에서 만든 커밋은 검사하지 않음. 서버 측 GitHub push protection(활성)이 보완하지만 지원 패턴만 막음
- [한계] `core.hooksPath` 변경·해제, hook 파일 수정 등으로도 우회 가능함. `CLAUDE.md`의 우회 금지 목록을 확대함(`-n`, `git -c core.hooksPath=...`, `.gitleaks.toml`, `GITLEAKS_CONFIG` 등). 설정·예외 변경은 사용자 승인 후에만 함
- 보강: 저장소 루트 경로를 확인하지 못하면 커밋을 차단하도록 hook을 보강함. [실측, 2026-12-14, qa-engineer 재검증, 격리된 일회용 저장소에서 `git hook run pre-commit` 종료 코드로 판정, 실제 커밋 없음] 루트를 찾을 수 없게 만든 상태에서 종료 코드 1, "Cannot resolve repository root" 메시지로 차단됨
- Linux/macOS: hook 파일의 실행 권한을 Git 인덱스에 100755로 기록 완료(`git add --chmod=+x`). 다른 OS에서의 실제 동작은 계속 [미검증]
- [실측] 수정 후 재검증 요약(같은 조건): 정상 데이터 0(통과), 가짜 GitHub 토큰 1(github-pat 탐지·차단, 출력에 원문 0회·REDACTED 표기), 검사 오류 1(scan failed), gitleaks 미설치 1(not found·설치 안내), 루트 확인 실패 1. 모두 기대와 일치
- [실측] 테스트 산출물 폴더 `security-test/`는 `.gitignore` 규칙으로 제외되며 추적·미추적 대상 0건(실제 인덱스 기준 `git check-ignore`, `git ls-files`)
- 운영 메모: 명령 출력 축약 도구(RTK)의 명령 변환으로 보조 확인 명령(grep/cat) 일부가 거부되어 공식 복구 경로(`rtk bypass`)로 재실행함. 보안 검사 결과 자체는 영향받지 않았으며 보안 검사 우회가 아님
- 과거 커밋 작성자 메타데이터의 개인 이메일은 이력 재작성을 하지 않아 그대로 남아 있음

### 결정
- DECISIONS 39

### 정정 (2026-12-14, DAY 6 사전 검증)
위 PR #22 절은 커밋 전에 작성되어, "34커밋" 검사는 PR #22 이전 상태 기준이다. 아래는 병합 후 확인 결과이다. [실측, CTO 실행, 2026-12-14]
- PR #22는 GitHub에서 2026-12-13 17:13:58 UTC(2026-12-14 02:13:58 KST)에 병합됨
- 커밋: `506793e`(로컬 커밋, 부모 1개, 파일 7개, +199줄, 작성자·커밋자 이메일은 GitHub noreply)와 병합 커밋 `7f7d6c2`(GitHub 웹 병합으로 생성, 커밋자가 GitHub이므로 로컬 pre-commit hook 대상 아님)
- 병합 후 전체 이력 검사: `gitleaks git --redact=100 --exit-code 2 --no-banner --log-opts="--all --diff-merges=first-parent" .` → 36커밋(일반 21, 병합 15), 약 1.16 MB, no leaks found, 종료 코드 0
- 설정 확인: `core.hooksPath=.githooks`, `.githooks/pre-commit` 추적 중, Gitleaks 8.30.1, 확인 시점에 작업 트리 깨끗, `main` = `origin/main`
- [실측, 사용자 확인, 2026-12-14] `506793e` 커밋 시 pre-commit hook이 자동 실행됨: Gitleaks no leaks found, 검사 시간 272ms, 커밋 성공. 이 확인은 커밋 당시 터미널 출력 기준이며 git 메타데이터에는 남지 않음
- 이에 따라 위 PR #22 절의 "[미검증] 실제 `git commit` 경로와 한국어가 포함된 실제 경로에서의 동작" 항목은 이 PC의 이 저장소 기준으로 확인됨. 다른 PC(노트북)와 다른 OS는 계속 [미검증]

## 2026-12-14 - DAY 6: 논문 기반 AI 개발팀 강화 (문서·설정만)

### 사전 검증 [실측, CTO 실행]
- PR #22 병합 완료, 작업 트리 깨끗, 전체 이력 gitleaks 종료 코드 0, `core.hooksPath` 정상 (위 정정 참고)
- 디렉터리 전체 검사(`gitleaks dir .`)는 사용자 지시에 따라 사용하지 않음

### 과정
1. ai-researcher가 논문 3편 분석
2. performance-engineer와 code-reviewer가 적용 가능성을 독립적으로 검토(읽기 전용)
3. CTO가 핵심 수치를 표본 확인(DEVLOG 단계 평균, config·vad 줄 번호)
4. 사용자 정정 반영: 데스크톱 2.65초와 노트북 1.39초는 비교 불가, 1.10초는 단순 추정, Whisper 표는 ICML Appendix A.1 Table 5 p.14, Whisper VAD는 Silero VAD와 다름

### 산출물
- `docs/RESEARCH_DAY6.md`, `docs/VAD_EXPERIMENT_PLAN.md`
- `CLAUDE.md` §7에 한 줄(직원 보고의 핵심 수치를 CTO가 표본 확인) 추가, §8 신설(팀 연구 윤리, 지연·측정값 비교, 의사결정 원칙)
- 에이전트 파일 6개에 각각 "## 전문 업무 지침" 절 추가. 역할, 모델, 도구·권한, 금지 목록은 변경 없음
- 줄 수(전 → 후, 코드 리뷰 반영 후): ai-researcher 42→49, code-reviewer 38→45, performance-engineer 51→58, qa-engineer 40→46, software-engineer 41→47, technical-writer 39→45, CLAUDE.md 131→161
- 코드 리뷰 반영: qa-engineer의 실행 위임 지침을 기존 Bash 범위 안으로 좁힘(권한 확대 없음), 중복 지침 정리(시간 기준 구분은 CLAUDE.md §8로 이동), §8에 태그 정의 추가, 문서의 지연 정의 (a) 목표/(a') 현재 측정 분리와 인용 위치 보강

### 범위 변경
- 실험 준비(벤치마크·제품 코드, 데이터 생성, 브랜치)는 승인됐다가 파일 변경 전에 사용자가 철회함. 코드 변경 없음

### 미승인·미실행
- VAD 구현, 벤치마크·제품 코드 변경, 데이터 생성, 실험, 설치·다운로드, commit/push/merge

### 결정
- DECISIONS 40

## 2026-12-14 - 외부 스킬 4종 도입 (설정·문서만)

### 작업 (`chore/external-skills`, 노트북)
- `.claude/skills/`에 12개 파일 설치: systematic-debugging, test-driven-development, verification-before-completion, handoff. 출처·해시·diff는 `docs/EXTERNAL_SKILLS.md`
- `CLAUDE.md` 9절(우선순위·배정), 직원 정의 3개(qa, software, performance)에 사용 지침 1줄씩, `.gitattributes`에 `.claude/skills/** -text`. 역할·모델·도구 권한과 제품 코드·테스트는 변경 없음

### 문제와 해결
- 계획서의 설치 스크립트를 화면에서 복사하면 깨짐: 내부의 코드 블록 표시가 바깥 블록을 닫음. 4중 백틱으로 바꾸고 파일에서 추출해 `ast`/`compile` 검사 후 실행
- PowerShell 5.1의 `>`는 인코딩을 바꿀 수 있어, Python이 `gh api` 출력을 바이트 그대로 저장

### 검증 [실측, CTO 실행]
- 해시: 설치 전 원본·설치본 48개 값, 설치 후 디스크 12개 파일의 SHA-1·SHA-256이 예상값과 일치
- `git check-attr`: 스킬 파일 `text: unset` 확인
- `pytest -m "not slow"`: 전후 모두 307 통과, 20 제외
- Hook(일회용 저장소, 실제 `git commit`): 정상 파일 종료 코드 0, 무작위 가짜 GitHub 토큰 종료 코드 1로 차단(github-pat, REDACTED, 원문 출력 없음). 저장소는 삭제
- 스킬 인식: 설치 직후 같은 세션의 스킬 목록에 3개 표시. handoff는 직접 호출 전용이라 목록에 없음

### 미검증
- 직원의 스킬 읽기: qa·software·performance를 1회씩 호출했으나 3명 모두 스킬을 읽지 않음. 받은 정의에 새 문장이 없었음(원인은 세션 시작 시 정의 로드로 추정). Claude Code 재시작 후 재확인 필요
- `/handoff` 직접 호출, 재시작 후 `/skills` 표시
- 이 프로젝트 저장소의 실제 `git commit` 때 hook 실행, 데스크톱에서의 동작
- 스킬 도입에 따른 품질·토큰 개선 효과

### 결정
- DECISIONS 41

## 2026-12-14 - 직원 3명의 스킬 연동 재검증 (위 "직원의 스킬 읽기" 미검증 항목의 후속)

### 이전 검증 기록 [사용자 제공, 이번 세션에서 재확인하지 않음]
이전 세션에서 실제 JSONL 호출 기록을 검사한 결과다.

| 직원 | 배정 스킬 Read 성공 | 권한 위반 |
|---|---|---|
| qa-engineer | 2개 | 0건 |
| software-engineer | 1개 | 0건 |
| performance-engineer (지침 수정 전) | 0/2 | 0건 |

### performance-engineer 지침 수정 후 [실측, 이번 세션, CTO 실행]
- 조건: 지연 병목 분석 과제로 1회 호출, 프롬프트에 스킬 이름·경로 없음. 이전 과제 원문이 없어 **이전과 완전히 동일한 조건은 아님**
- 방법: 해당 직원의 로그 1개만 사용자 승인 스크립트로 검사 (결과 PASS, 종료 코드 0)
- 스킬 Read 2/2 성공: `systematic-debugging` 1번째 호출(분석 전), `verification-before-completion` 21번째 호출(보고 전, 이후 Read 1회)
- 도구 호출 22/22 성공(완료 알림의 횟수와 일치), 허용 외 도구·프로젝트 외부·민감 경로 위반 0건, Opus가 아닌 메시지 0건
- 작업 트리 상태와 변경·미추적 파일 해시 20/20 일치 (호출 전과 검사 후 비교, 이 기록을 추가하기 전)

### 범위와 한계
- **스킬 읽기 검증과 업무 품질 개선 검증은 별개다.** 확인한 것은 Read 성공과 호출 순서, 권한 준수이며, 스킬 절차를 따랐는지와 품질·토큰 개선 효과는 `[미검증]`
- 직원 3명의 스킬 연동 검증은 여기서 종료

## 2026-12-14 - 프로젝트 스킬 4종 인식과 `/handoff` 호출 확인

- [실측, 이번 세션] 세션의 스킬 목록에 `systematic-debugging`, `test-driven-development`, `verification-before-completion` 표시
- [실측, 이번 세션] `handoff`는 목록에 없는 직접 호출 전용이며, 사용자의 `/handoff` 호출이 성공해 `docs/HANDOFF.md` 생성
- `docs/HANDOFF.md`는 로컬 인수인계용이며 Commit 대상에서 제외
- [사용자 제공 확인 기록] 이전 세션에서 사용자가 `/skills` 화면을 직접 확인: 프로젝트 스킬 4종 모두 표시, `handoff`는 `locked by author, user-only, project`로 표시. 위 "`/skills` 표시" 미검증 항목은 이 기록으로 정정
- [미검증] 데스크톱에서의 스킬·hook 동작, 품질·토큰 개선 효과

## 2026-12-15 - DAY 7: 지연 측정 편향 수정 (측정 v2) (`feature/vad-optimization`)

DAY 7 측정 개선 1단계. `docs/VAD_EXPERIMENT_PLAN.md` §2의 편향 3가지 중 오버레이 출력 시각을 뺀 나머지를 구현했다. 결정은 DECISIONS 42.

### 변경 내용
- `src/gamelingua/audio/vad.py`: `Utterance.release_stream_time` 추가. VAD가 발화를 내보낸 블록 끝의 스트림 위치이며 `StreamingSegmenter._emit_all`에서 설정
- `src/gamelingua/integration/stream.py`
  - `SegmentResult`에 `forced_split`, `speech_end_time`, `release_stream_time`, `emitted_at`(perf_counter), `ready_at`(perf_counter) 추가
  - `RunResult.releases`, `translate_stream(keep_release_log=False)` 추가. 기본은 꺼짐이며, 켜면 모든 VAD release의 메타데이터(오디오·텍스트 없음)를 기록
  - 기존 `vad_wait_seconds`의 `max(0.0)`와 live 출력은 바뀌지 않음
- `src/gamelingua/benchmark/wer.py`: `align_words`, `edge_errors` 추가 (첫/마지막 단어 손실 판정)
- `src/gamelingua/benchmark/run.py`: 측정 v2 (보고서 `measurement_version: 2`)
  - 정답 경계: manifest `segments`(생성기가 아는 발화 구간)를 먼저 쓰고, 없으면 소음 추가 전 깨끗한 원본의 에너지 경계(`speech_bounds`, 10ms 프레임, -40dB). 정답을 VAD 출력으로 만들지 않음. segment가 WAV 길이를 넘으면 `ValueError`. manifest `group`은 독립 표본 단위
  - 소음: `--noise-mode {legacy,stream}`, 기본 `legacy`(이전과 동일). `stream`은 음성 구간 RMS 기준 SNR, 항목별 seed(crc32), 꼬리 포함 전체에 소음
  - 시각: `paced_chunks(on_start)`로 t0를 얻음. 이상적 재생 시계는 t0 + 스트림 초. 스트림 위치(초)와 perf_counter 시각을 구분
  - 매칭: `match_outcomes`가 겹침 기준으로 매칭. 상태는 ok/missed/lost(큐 드롭·미완료)/empty/stt_failed/translation_failed/measurement_error이며 모두 평가 분모에 포함. 실패에는 지연값을 넣지 않음(None). 음수 지연은 클램프 없이 `measurement_error`
  - 지표: `end_to_result` = 결과 준비 − 실제 음성 종료(overlay 출력 미포함, 보고서와 `latency_definition`에 명시), `vad_wait_stream`(계산 미포함, 스트림 위치 기준), `vad_wait_wall`(perf_counter 기준 release 시각), `vad_wait_vad_judged`
  - 강제 분할(forced)과 merge 단위는 일반 지연 분포 통계(`outcome_latency`)에서 빼고 따로 보고
  - 달성률: `under_1s_rate`는 분모=전체 평가 단위, 분자=ok이면서 1초 미만인 모든 단위. `under_1s_success_rate`는 ok·forced 아님·merge 아님 단위 기준. `under_1s_by_kind`는 normal/forced/merged별 비율(forced이면서 merged인 단위는 양쪽에 모두 셈)
  - 통계: 항목별로 반복의 중앙값을 먼저 구한 뒤 집계. group 재표집 bootstrap 95% CI(B=1000, seed 0)와 `ci_groups` 보고
  - split: eff = ceil(min_silence_ms/32)*32 ms. 휴지가 eff−100 ms 이하이면 (i), eff−100 < 휴지 < eff이면 보호 구간(평가 제외, 별도 기록), eff 이상이면 (ii)이며 (ii)는 휴지 길이별 비율로 봄
  - 그 외 보고: merge, 놓친 발화, 오탐과 비음성 1분당 오탐, `no_truth_units`, VadStats·SilenceGate 통계, `effective_min_silence_ms`, `neg_threshold`, `block_frames`
  - v1 `summary["latency"]`는 보존. **v1 결과(과거 DEVLOG 수치)와 직접 비교하지 않는다**
  - realtime 레코드의 항목 배정이 구간 중점 방식에서 겹침 방식으로 바뀜(겹침이 없는 release는 기존 중점 방식). 항목별 WER 귀속이 과거와 다를 수 있음
- 테스트: `tests/test_vad_segmenter.py`, `tests/test_integration.py`, `tests/test_benchmark.py`

### 문제 해결 기록
- 방식: qa-engineer가 TDD로 실패 테스트를 먼저 작성하고, software-engineer가 구현. 스킬은 qa-engineer가 test-driven-development·verification-before-completion을 사용, software-engineer는 systematic-debugging 지침을 받았고 CTO는 verification-before-completion을 사용
- 독립 리뷰에서 높음 1건: v2 summary의 `"latency"` 키가 v1 키와 충돌해 `--realtime` 보고서 출력에서 `KeyError`가 발생. 수정함 (v1 `summary["latency"]`는 보존)
- 그 외 중간 3건, 낮음 다수가 있었고 모두 수정. 재리뷰 결과 병합 차단 사유 없음
- merged 단위: 음수 지연 분류에서 merged를 예외로 두는 처리를 넣었다가 철회. 현재는 merged 단위도 음수 지연이면 `measurement_error`이며 예외가 아님
- 테스트 설정 오류: 강제 분할 경계를 잘못 잡은 테스트 설정을 바로잡음
  - 설정: `max_speech_seconds=1.0`이면 31프레임(0.992초)마다 강제 분할되어 분할 지점이 0.992/1.984/2.976/3.968초가 됨
  - 원인: 3.5초에 끝나는 발화는 무음 480 ms 판정이 약 4.0초에 나옴. 그보다 먼저 3.968초에서 강제 분할되므로 마지막 조각도 기존 제품 로직대로 forced가 됨
  - 조치: 테스트의 발화 길이를 3.2초로 바꿈. 이때 무음 판정은 약 3.68초. 제품 코드는 변경하지 않음
  - 참고: 실제 발화가 강제 분할 직전에 끝나면 forced로 분류되는 경우가 있음

### 검증 상태
- [실측] 변경 전 307 passed, 20 skipped. 변경 후 381 passed, 20 skipped (새 테스트 74개)
- [미검증] 실모델 테스트는 실행하지 않음. 실모델 측정, 데스크톱 기준값 측정도 하지 않음
- [예상] 남은 낮음 항목: segment 길이 검사에 허용 오차가 없어 리샘플링된 WAV에서 오거부할 수 있음, 마지막 구간만 놓친 부분 누락을 구분하지 않음

### 사용자 결정 (2026-12-15)
- false split 5%는 (i)에 적용하고 100 ms 보호 구간을 둔다. 보호 구간 사례는 별도 기록. (ii)는 휴지 길이별 분할 비율과 번역 문맥 손실로 평가
- H1은 보조 지표로 바꾼다. 주 목표는 실제 음성 종료 기준 VAD 평균 대기 350 ms 이하
- E1은 A(VAD 단독) / B(A에서 실제 분할된 음성의 STT 정확도) / C(Baseline과 최종 후보 1~2개의 실시간 통합)로 진행. 실행은 미승인
- [예상] H1 근거: 500→512 ms, 250→256 ms로 둘 다 블록(32 ms) 배수라 깨끗한 조건에서 차이가 약 256 ms로 거의 결정적
- [예상] E1 비용: 기존 24회 방식 약 4.4~5.2시간, A/B/C 방식 약 2~2.5시간

### 다음 단계 (미승인·미구현, 2단계 이후)
- SilenceGate `lead_blocks` 고정 문제 (block 2/1 실험의 교란 변수), overlay 출력 시각 계측, Silero 워밍업
- 실모델 측정, 데스크톱 기준값 측정, E1 실행

## 2026-12-18 - DAY 7: 독립 검증 (실제 모델·장치 테스트, 측정 v2 Smoke Test)

위 항목의 `[미검증] 실모델 테스트`의 후속. 코드 변경 없이 검증만 했다.
기준 Commit: `2e401fe6e2aeb86705f4655bd8fd7b895a1a7327`

### 테스트 (✅)
- [실측] 일반 회귀 테스트: 381 passed, 20 skipped (병합 전 실행 기록, 이번 검증에서 재실행하지 않음)
- [실측] 위에서 skip된 실제 모델·장치 테스트: 20/20 passed, 총 실행 시간 60.36초 (단계별 pytest 시간의 합, 각 1회)
  - A: 번역 11개, 5.69초
  - B: STT·VAD·통합 7개, 11.42초
  - C: WASAPI 장치·오버레이 2개, 43.25초
- 조건: 기존 로컬 모델, 오프라인. 입력 음성은 Windows TTS로 생성

### 측정 v2 Smoke Test (✅ 합격)
- 목적: 측정 v2가 실제 모델로 정상 작동하는지 확인. 350 ms·1초 달성 여부는 합격 조건이 아님
- 조건: TTS 8문장, 반복 1회, `--realtime`, 제품 기본 설정, i5-8500 CPU. 발화 종료는 에너지 기반 추정(-40dB). 전체 실행 시간 29.2초

| 지표 | [실측] 결과 (n=8) |
|---|---|
| `vad_wait_stream` (추정 음성 종료 → release, 스트림 위치) | 평균 562 ms |
| `vad_wait_wall` (추정 음성 종료 → release, perf_counter) | 평균 580 ms |
| `end_to_result` (추정 음성 종료 → 번역 완료, 계산 시간 포함, overlay 미포함) | 평균 1.376초, P50 1.343초, P95 1.584초 |
| WER | 0% (36단어 기준) |
| 성공률 / 1초 미만 비율 | 100% (8/8) / 0% (0/8) |
| Queue Drop, 누락, 실패, `measurement_error` | 모두 0 |
| 평균 CPU / 최대 RAM | 1.34코어 / 1188 MB |

- 결과 파일: `logs/verify-day7/bench-smoke/20261218-041219-smoke.json` (Git 제외)
- 실제 모델 파일 변경 없음. Smoke Test 전후 WAV 8개와 manifest의 SHA256 일치

### 한계
- Smoke Test이며 정식 Baseline이 아니다. 표본이 작아 P95는 가장 느린 1~2개 문장에 좌우된다
- [미검증] 실제 게임 음성 정확도
- [미확인] 에너지 기반 발화 종료 추정치의 오차
- ⬜ `end_to_overlay`(음성 종료 → 자막 표시) 미구현
- 성능 목표: 이 조건에서 VAD 대기 350 ms 이하는 미달(562 ms), `end_to_result`도 1초 초과. 최종 목표인 음성 종료 → 자막 표시 1초 이내는 `end_to_overlay`가 없어 정식 판정 불가
- 강제 분할·merge 감지는 이 데이터로 검증되지 않았고, false split은 평가할 구간이 없었다
- ⬜ GitHub CI 미구축
- [미검증] OS 수준의 프로젝트 외부 파일 쓰기 제한 (환경변수로 경로를 지정했을 뿐, 파일 접근을 감시하지 않음)

### DAY 9 후속 개선 항목 (미착수)
- `spike` → "톱니" 오역: `I will watch the flank while you plant the spike.`에서 재현. 원인 [미확인]
- `Bye bye.` → "안녕하세요": 작별 인사 문맥 오류 가능성
- `Nice.` → "예쁘네요": 게임 문맥 오역
- 번역문 앞의 불필요한 하이픈 출력 (`- 예쁘네요`, `- 고마워요`)
- 게임 용어 보존 및 문체 일관성 개선 (예: rifle → "총", 존댓말·반말 혼용)

## 2026-12-18 - DAY 7-2 U1: 측정 무결성 (`feature/measurement-integrity`)

벤치마크 코드만 변경했다. 제품 코드, SilenceGate는 변경하지 않음. 결정은 DECISIONS 44.

### 변경 내용
- `src/gamelingua/benchmark/run.py`
  - false split 과다 집계 수정: 문장 안의 강제 분할과 문장 안에서 끝난 분할을 휴지 분할로 세지 않음. 후자는 `intra_segment_splits`로 따로 집계
  - 평가 단위별 진단 추가: 말끝 잘림, STT 입력 잘림, 조각 실패, 맞힌 구간 수, 정답 출처, 부등식 위반, `error_cause`
  - summary `integrity` 추가 (`ok_intact`, `under_1s_intact_rate` 등)
  - WER: `--repeat` 횟수를 분모 기준으로 사용. 결과가 하나도 없는 반복은 삭제 오류로 계산
  - manifest 정답 구간 길이 검사에 1 sample 허용 오차
  - `format_report`의 버전 검사를 `== 2`에서 2 이상으로 변경 (기록하는 값은 2 그대로)
- `tests/test_benchmark.py`: 테스트 63개 추가. 기존 테스트 변경 없음

### 호환성
- 변경하지 않음: status 판정, `status_counts`, `under_1s_rate`, `under_1s_success_rate`, `outcome_latency` 대상, v1 키, 음수 지연 원값
- 값이 달라질 수 있음: `split.splits`/`rate`(해당 분할이 있는 경우), WER(결과가 없는 반복이 있는 경우). 이 변경 이전 v2 보고서와 두 값을 직접 비교하지 않는다

### 문제 해결 기록
- 방식: qa-engineer RED → software-engineer GREEN → code-reviewer 독립 리뷰 → RED 추가 → 수정 → 재리뷰
- 1차 리뷰 Blocker: 1차 구현은 "무음이 이전 문장 안에서 끝난 release"를 무조건 건너뛰어, 다음 release가 휴지 뒤에 시작하는 **진짜 false split이 어느 통계에도 잡히지 않았다.** 당시 테스트는 모두 통과하고 있었음. 재현 테스트를 먼저 추가한 뒤 다음 release의 시작 위치를 조건에 넣어 수정
- 같은 리뷰 Minor: 다음 문장 안에서 잘린 강제 분할을 휴지 분할로 세던 문제 수정, VAD에서 나올 수 없는 시각을 쓰던 테스트 입력 교체

### 검증 상태
- [실측] 변경 전 381 passed, 20 skipped. 변경 후 444 passed, 20 skipped (전체 1회, 82.22초)
- [미검증] 실제 모델로 새 진단 필드를 실행하지 않음. 벤치마크 재실행 없음. manifest `segments`가 있는 실제 데이터로 false split 판정을 확인하지 않음

### 남은 항목 (미착수)
- U2 후보: 부등식 위반이 있는 `ok`의 status 처리, 정답 출처별 허용 오차와 집계 분리, `measurement_error` 판정의 float epsilon, merge 발화의 WER 이중 계상
- 진단 범위 밖: final release가 ok가 아닌 단위에는 부등식 검사를 하지 않음

## 2026-12-25 - DAY 7-2 U2a: 측정 판정 기준 (`feature/measurement-criteria`)

벤치마크 코드(`src/gamelingua/benchmark/run.py`)와 테스트만 변경했다. 제품 코드와 기본 설정은 변경하지 않음. 결정은 DECISIONS 45. U2a만 승인됨(U2b, U3~U5, 실모델 실행, 데이터 생성, commit·push 제외).

### 변경 내용
- `src/gamelingua/benchmark/run.py`
  - 보고서에 `measurement_revision: 2` 추가 (`measurement_version`은 2 유지)
  - `summary["judgment"]`: `run_validity`(`truth_complete`, `stream_valid`, `wall_valid`, `reasons`), `vad_wait_stream`(`official`, `non_early`, `vad_judged_mean`, 단위 카운트들, `official_share`, `negative_stream_units`, `pass`), `wall`(`record_only`), `false_split_i`(`independent_groups`, `split_groups`, `rate`, `upper95`, `unobserved_groups`, `unobserved_gaps`, `verdict`), `definition`, `scope_note`
  - `integrity` 신규 키: `ok_covered`, `ok_covered_rate`, `under_1s_covered_rate`, `merged_units`, `ok_merged`. merged 단위는 intact 계열에서 제외
  - `summary["stream_wer"]`, `wer_non_inferior`, `binomial_upper_95`, gap의 group·observed 키 추가
- `tests/test_benchmark.py`: U2a 테스트 추가. 옛 동작을 고정한 테스트 1건(`..._only_observed_gaps_of_a_mixed_group_are_the_sample`)은 새 규칙에 맞게 수정(미관측 split gap 케이스를 split=False로)
- `docs/DECISIONS.md` 45, `docs/VAD_EXPERIMENT_PLAN.md` §7·§8·§9 갱신

### 판정 규칙 요약
- 350 ms `pass`: 게이트 무효 또는 official 0건 → None, official 평균 > 0.35 → False, non_early 0건 → None, 음수 stream 단위가 있으면 None, 그 외 non_early 평균 ≤ 0.35이면 True. 음수 지연 원값은 보존
- false split verdict: invalid → no_data → fail(비율 > 5%) → pass(상한 ≤ 5%, `unobserved_gaps` 0) → inconclusive. group 단위 독립 표본
- 시간 오류 게이트: I1 또는 정답 없음 → stream·wall 무효, I2/I3 → wall만 무효. `status` 불변

### 문제 해결 기록
- 방식: TDD RED → GREEN → code-reviewer·performance-engineer 독립 검토 → 수정
- Code Reviewer Blocker 2건: 미검출 gap이 "분할 없음" 표본으로 집계됨, false split verdict가 run 게이트를 무시함. Major: 반복이 WER 참조 100단어를 부풀림 등 → 수정
- Performance Engineer Blocker 1건: STT 실패 뒤에 가려진 false split이 pass가 될 수 있었음. split은 VAD 사건이므로 STT 결과와 무관하게 세도록 수정. Major: wall 오류가 stream 모집단을 바꿈, isolated WER의 100단어 우회, 범위 표시 → 수정
- 두 번째 수정 라운드는 테스트로만 검증했고 리뷰어 재검토는 하지 않음 [미검증: 재검토 없음]

### 검증 상태
- [실측] 전체 일반 회귀 573 passed, 20 skipped (실모델 테스트 skip 20은 이전과 동일). 환경 변수 해제·오프라인. 이전 기준 444 passed, 20 skipped
- [미검증] 실모델·벤치마크·장치 미실행. 실제 데이터로 판정 블록을 확인하지 않음

### 알려진 한계·미해결
- A단계(VAD 단독) 경로 미구현(U2b): 이번 350 ms 판정은 realtime·STT/번역 성공 단위만 포함하며 E1-A 판정에 아직 쓸 수 없음
- 커버리지 하한 없음(예: ok 1건·missed 99건이어도 pass True 가능, 개수는 보고): PO 결정 필요
- group 수가 적으면 CI 의미가 약함(최소 group 수 미정). I1 검사는 최종 ok release에서만. 0.35 경계 비교에 epsilon 없음
- `end_to_overlay` 미구현이라 1초 판정은 기록용(결정 43)
- `ok_intact`, `ok_intact_rate`, `under_1s_intact_rate`는 version 2 안에서 값이 바뀜(merged 제외): revision 2 이전 보고서와 직접 비교 금지. 수정된 WER·false split 지표도 과거 v2 결과와 직접 비교하지 않음
- 합성 TTS 결과로 기본 설정을 바꾸지 않음. 합격은 "실제 음성 검증 단계 승격"이지 제품 설정 변경이 아님
- 이월: U2b(A단계 경로), U3~U5(U4에서 짧은 휴지·독립 표본 확대)

### 재리뷰 후 수정 (2026-12-25, 같은 브랜치)
- PO 추가 결정: 미관측 category i gap이 있으면 false split inconclusive 수용, 350 ms 모집단은 STT 성공과 독립적으로 구성(U2b), E1-A 측정 커버리지 ≥ 95%(baseline보다 낮아지면 안 되고 미검출 증가 금지, 분자·분모는 U2b 구현 전 확정), 독립 group 30개 미만 bootstrap CI는 탐색적 표시(`MIN_CI_GROUPS` 구현은 U2b), B단계 WER은 paired group bootstrap CI 검토(U2b 이후), U4 휴지 후보 60·100·150·250·350·500·600 ms(group 구성·반복 수·적격 표본 수는 U4 설계에서 확정, group 단위 분할 발생률과 휴지 단위 분할률을 혼동하지 않음)
- 독립 재리뷰 수정: `observed`를 padding이 아닌 speech 도달(`speech_end_time` > 구간 시작)로 판정(휴지가 padding 224 ms보다 짧은 U4 후보에서 미검출이 관측으로 집계되던 Major), `observed` 키 없으면 미관측, 보고서에 provisional (U2b)·`scope_note`·`e1_eligible=False` 표시, `official_share` 분자·분모를 항목 단위로 통일, 모든 release(조각·실패·false trigger)의 I1 검사를 `stream_valid`에 반영(`status`·`invariant_violations` 불변, 항목별 `release_i1_violations`), 350 ms 비교에 `FLOAT_EPSILON`, `unique_reference_words`는 WER 정규화 기준, 라벨("[wall invalid]", "stream invalid"), `split.i`는 legacy gap-level(`observed_gaps`·`unobserved_gaps` 추가)과 판정용 group-level(`level: "group"`) 구분, version ≥ 2이면 revision 줄 항상 출력, 음수 지연이 있으면 `pass` None 유지 + `raw_mean_incl_negative`·`raw_mean_over_target` 진단 표시
- 문서-코드 일치 정정: 350 ms 모집단은 status ok 또는 `measurement_error`, forced·merged 아님, `vad_wait_stream` ≥ 0(`ok_covered`와 다름). 판정 순서: 게이트 무효·official 0건 → None, 음수 stream 단위 → None, official 평균 > 0.35(+epsilon) → False, non_early 0건 → None, non_early 평균 ≤ 0.35 → True. DECISIONS 45에 "(재리뷰 정정)"으로 반영
- [실측] `tests/test_benchmark.py` 312 passed (software-engineer 보고, run-13, 이후 공백 1곳 수정). 위의 전체 회귀 573 passed·20 skipped는 이 수정 이전의 값이다. 수정 후 전체 일반 회귀는 아직 실행하지 않았다(재리뷰 후 1회 예정). 재리뷰 결과는 이 기록에 아직 없다
- 남은 한계: A단계(VAD 단독) 경로 없음(U2b), 커버리지 하한 구현 없음(U2b), merged 제외의 하방 편향 원값 평균 보고 미구현, CI 탐색적 표시 미구현, paired WER bootstrap 미구현, group당 휴지 수·반복 수 미확정(U4)

### 최종 재리뷰 후 수정 (2026-12-25, 같은 브랜치)
- 최종 재리뷰(Code Reviewer, Performance Engineer) Major: 앞쪽 preroll(최대 pad 224 ms)로 release의 `start_time`이 미검출된 앞 구간 안까지 내려와 `observed`·`segments_hit`·`ok_covered`가 과대평가됨 → `_reaches`에 `start_time + pad_seconds < 구간 끝` 조건 추가(`match_outcomes(pad_seconds=0.0)`, `run_realtime`이 `ceil(vad_pad_ms/프레임 ms)×프레임 초` 전달). 구간 길이가 pad보다 짧은 정상 도달을 놓칠 수 있는 보수적 방향
- 호환성: `segments_hit`·`with_missing_segments`·`ok_intact`·`ok_covered`가 U1/U2a 이전 대비 보수적 방향으로 바뀔 수 있음(speech 도달과 preroll 조건 추가)
- 같이 수정: `pass_reason`(gate_invalid/negative_stream_units/no_data/target_missed/no_non_early/target_met)과 `official_mean_over_target` 추가. `wer_non_inferior`는 baseline·candidate에 `unique_reference_words`가 없으면 pass None
- (최종 재리뷰 정정) 위 U2a 섹션의 "I1 검사는 최종 ok release에서만", "0.35 경계 epsilon 없음", "리뷰어 재검토 없음", "재리뷰 결과는 아직 없다"는 낡은 문구다. 현재는 모든 release의 I1 검사와 `FLOAT_EPSILON`이 적용되고, 재리뷰가 수행되어 위 Major를 수정했다. "커버리지 하한 없음"은 PO 결정(E1-A ≥ 95%, 구현은 U2b)으로 대체됨
- 추가 알려진 한계(미해결, 이번 범위 밖): ① 분할 경계가 다음 구간 안으로 넘어가면(speech_end > next_start) 어느 휴지에도 잡히지 않아 split False가 되는 경로 — U4 전에 분류 규칙 결정 필요(회귀 아님) ② `observed`가 status ok를 요구해 STT 실패 뒤의 비분할이 미관측이 되고 미관측 split은 표본에 포함되어 fail 과다 판정 가능(보수적) ③ `official_share`는 항목 단위(any-repeat)라 U2b 커버리지 ≥ 95% 판정에 재사용하면 부풀려짐 ④ `negative_stream_units`가 모집단 밖 forced·merged까지 세어 pass를 None으로 만들 수 있음(보수적) ⑤ release 수준 I1 위반 건수 집계 키 없음 ⑥ 60~150 ms 휴지의 "실제 분할" 테스트 입력은 VAD 최소 무음 512 ms보다 짧은 합성 입력이라 판정 코드의 경계 동작만 검증
- [실측] `tests/test_benchmark.py` 337 passed (software-engineer 보고, run-15, 이후 편집 없음). 전체 일반 회귀와 좁힌 재검토는 아직 없음 (좁힌 재검토는 아래에서 완료, 전체 회귀는 별도 기록)

### 좁힌 재검토 후 정정 (2026-12-25)
- 정정: 위 "구간 길이가 pad보다 짧은 정상 도달을 놓칠 수 있음"은 부정확하다. 실제 preroll이 잘린 경우(스트림 시작 직후, `_finish` 직후 deque 초기화 뒤 512~736 ms 휴지 뒤의 onset, forced 분할 뒤 조각)에 `start_time + pad`가 실제 speech 시작보다 늦게 잡혀 정상 도달을 놓칠 수 있다(보수적). 편향 크기가 min_silence·pad(E1 독립변인)에 따라 달라 U2b baseline 대비 커버리지 비교에 차등 편향 위험. 완화(코드 수정 아님): 파일 선행 무음 ≥ pad+1프레임, 첫 구간 ≥ 250 ms. 근본책은 release에 실제 onset 기록(`vad.py`/`stream.py`, 승인 파일 밖, U2b 후보)
- 정정: pass 판정 순서에서 코드는 음수 stream 단위를 official 0건(no_data)보다 먼저 검사한다(위 "판정 순서" 서술 옆 정정). 둘 다 pass None이라 의미는 같다
- 한계(미해결·PO 결정 필요): final release 선택(`start_time < last_end`)과 `_overlap`/false trigger 판정이 pad 없이 `start_time`을 써서, 정답 끝 뒤에 시작한 release가 preroll 겹침만으로 final이 되면 미검출 항목이 status ok가 되어 `missed_or_lost`에서 빠지고 다음 release가 휴지를 split=True로 센다. 350 ms 판정에 보수적. 수정하면 `status_counts`가 바뀌어 "status 의미 불변"과 충돌. Code Reviewer: Minor·U2b 이월, Performance Engineer: Major·한 줄 수정(`+ pad_seconds`). PO 결정 대기. `_overlap`이 preroll·뒤쪽 pad만 겹친 release를 false trigger에서 빼 오탐이 적게 집계되는 비보수적 방향도 있음
- 한계: `wer_non_inferior`는 unique 값 동일 여부를 비교하지 않고 `min_words`는 baseline에만 적용. gate_invalid일 때 over 플래그가 신뢰 불가 데이터 기준으로 출력됨("untrusted" 라벨 미구현). `official_share` any-repeat 경고는 보고서 라벨에 없고 문서에만 있음. `_reaches`는 status ok를 요구해 A단계 커버리지에 그대로 쓸 수 없음 → U2b 커버리지는 VAD 탐지(실제 onset 기준)와 STT 입력 포함(preroll 오디오 포함) 두 지표로 나누도록 권고(Performance Engineer)
- 검증 상태: 마지막 좁힌 재검토 완료(차단 사유 판단은 위 한계에서 갈림). 전체 일반 회귀는 실행 중이며 결과는 CTO가 별도로 기록한다

### final release 선택 수정 (2026-12-25, PO 결정 선택지 1)
- 위 "한계(미해결·PO 결정 필요): final release 선택…"은 PO 결정으로 수정 완료로 갱신한다(원문 유지). 문제: final 선택이 pad 없이 `start_time < last_end`로 판정해, 정답 끝 뒤에 시작한 release가 preroll(최대 224 ms) 겹침만으로 final이 되면 미검출 항목이 ok가 되어 `missed_or_lost`에서 빠짐(Performance Engineer Major, Code Reviewer Minor). 수정: `match_outcomes`의 `finals`에 `start_time + pad_seconds < last_end` 추가(`run_realtime`이 pad 전달, 기본 0.0). status 정의는 유지. `_overlap`과 split 판정에는 pad를 더하지 않음(`_finish`가 preroll을 비워 실제 분할의 둘째 release는 preroll이 잘려, pad를 더하면 실제 분할을 놓쳐 false split이 낙관적이 됨)
- status_counts 호환성: pad 0.0(기본값, isolated 경로·과거 호출)은 모든 값 불변. `run_realtime` 경로에서만 이전에 ok였던 일부 항목이 missed로 바뀔 수 있고, `status_counts`·350 ms 모집단(official.count)·`missed_or_lost`·`under_1s_*`·`outcome_latency`·`ok_intact`·`ok_covered`가 보수적 방향으로 함께 움직임. revision 2 실모델 결과 파일이 저장소에 없어(Performance Engineer가 Grep으로 확인) revision은 2 유지. 이 수정 이전 개발 중 revision 2 출력, U1·pre-U1 보고서와 직접 비교 금지
- 고정 pad 영향: preroll이 pad보다 짧게 잘린 정상 release(스트림 시작 직후, `_finish` 직후 512~736 ms 휴지 뒤 onset, forced 분할 뒤 조각)는 `start_time + pad`가 실제 onset보다 늦어, 마지막 구간이 약 224 ms보다 짧고 preroll이 잘린 정상 release가 final에서 탈락해 missed가 될 수 있음(보수적, missed로 보임). 은폐 방지: outcome `final_rejected_by_pad`, integrity `finals_rejected_by_pad`(진단 필드, 값 의미 불변). 영향 크기 [미검증]. U2b 이후 baseline·후보에서 이 값이 다른지(차등 편향) 확인
- 제품 코드 변경 계획(미수정, 별도 승인 필요): VAD가 release에 실제 speech 시작 시각을 기록(`Utterance` 필드 추가: `src/gamelingua/audio/vad.py`, release 메타 전달: `src/gamelingua/integration/stream.py`) → pad 추정 없이 final 선택·`observed`·`segments_hit` 판정, `finals_rejected_by_pad` 불필요. 범위: 필드 추가 + 메타 전달 + 벤치마크 소비 + 테스트. 위험: 제품 경로 변경, 지연 영향 없음 예상 [예상]
- 남은 한계: `_overlap`이 preroll·뒤쪽 pad만 겹친 release를 false trigger에서 빼는 비보수적 방향은 미수정
- [실측] `tests/test_benchmark.py` 358 passed (software-engineer 보고, run-18). 이 수정 후 독립 재리뷰와 전체 일반 회귀는 아직 없음

### final 선택 추가 수정 (2026-12-25, 재리뷰 Major)
- 문제: 후보 일부만 pad로 탈락하면 `max`가 이전 release를 final로 골라 항목이 조용히 `measurement_error`(`release_before_truth_unresolved`)로 바뀌고 350 ms pass가 None이 되는데 `final_rejected_by_pad`는 False (Code Reviewer, Performance Engineer가 독립적으로 지적). 수정: `final_changed_by_pad`(outcome)와 integrity `finals_changed_by_pad` 추가(`final_rejected_by_pad`는 전부 탈락한 경우, 둘은 동시에 True 불가). 직전 release가 forced이고 `end_time`이 이 release의 `start_time`과 같으면(`FLOAT_EPSILON` 이내) preroll이 0이므로 그 release의 pad는 0.0 (`match_outcomes`의 `pads`)
- (재리뷰 정정) 위 "forced 분할 뒤 조각은 missed가 되며 보수적이고 눈에 보임"은 부정확: 후보 일부 탈락 시 final이 이전 조각으로 바뀌어 `measurement_error`가 되며 `final_changed_by_pad`로 표시. status 변화가 ok→missed뿐이라는 서술도 불완전: measurement_error 경로와, 탈락한 release의 status가 stt_failed·empty·lost이면 항목이 missed가 되고 `fragment_failures`에 세어져 `with_fragment_failures`가 늘어나는 경로가 있음
- (재리뷰 정정) pad는 E1 독립변인이 아님(PLAN §5, `vad_pad_ms` 200 고정). 위 "min_silence·pad(E1 독립변인)"을 정정: 차등 편향의 원인은 min_silence이며 preroll이 잘리는 휴지 구간이 수준마다 다름(min_silence 500→512 ms 수준은 [512,736) ms, 200→224 ms 수준은 [224,448) ms 휴지 뒤). 완화안 "첫 구간 ≥ 250 ms"는 대상이 틀림: 휴지 뒤 마지막 구간을 300 ms 이상으로 설계. "긴 휴지 뒤"는 "eff를 갓 넘는 휴지 뒤". 탈락 조건 "마지막 구간 약 224 ms 이하"는 낙관적이며 정확히는 `last_end − start_time ≤ pad`(start_time = onset − 실제 preroll)
- 알려진 한계: forced가 아닌 일반 분할의 둘째 release는 preroll이 0인데도 pad로 탈락할 수 있음(segs [(0,1.7)], 둘째 release start 1.512 → `final_changed_by_pad` True, 보수적 오탐). `discarded_short` 뒤는 release로 기록되지 않아 관측 불가. "preroll이 잘렸을 수 있는" 모호 구간 별도 집계는 근거가 추측이라 넣지 않음. U2b에서는 arm별 항목 단위 paired 차이로 탈락·교체 수를 보고하고 둘이 다르면 커버리지 비교를 inconclusive로 두되 표본은 빼지 않음. 합성 입력 `U2A_FIN_SHORT`는 VAD 규칙과 어긋나는 합성 입력이며 비교식만 검증
- 제품 코드 변경 계획 보강(미수정, 별도 승인 필요): ① `Utterance`에 VAD가 판정한 speech 시작 시각 필드(`vad.py`) ② `stream.py` release_log에 onset 필드 ③ isolated 경로 기본값 ④ 벤치마크 final 선택·`_reaches`·`_overlap`·false trigger·split 판정에 적용 ⑤ 정답 onset이 아니라 VAD 판정값임을 명시 ⑥ `measurement_revision` 올림 ⑦ 이것 없이는 `discarded_short` 경로 미해결. 위험: 제품 경로 변경, 지연 영향 없음 예상 [예상]
- [실측] `tests/test_benchmark.py` 390 passed (software-engineer 보고, run-20, 이후 편집 없음). 독립 재리뷰와 전체 일반 회귀는 아직 없음

### 재검토 후 정정·수정 (2026-12-25, Performance Engineer Major + Code Reviewer Minor)
- 정정(틀린 서술): 위 "일반 분할의 둘째 release가 pad로 탈락하는 것은 보수적 오탐"은 틀렸다. 일반 분할에서 final이 이전 조각으로 교체되면 status ok·작은 양수 대기가 되어 350 ms 판정에 유리하게 작용할 수 있다(손추적 입력: 정답 [(0,1.01)], r0 start 0 end 0.704 speech_end 0.48, r1 start 0.992 end 1.4 speech_end 1.2, pad 0.224 → pad 적용 시 final r0, 대기 +0.014, `vad_end_early` True. pad 미적용 시 final r1, 대기 0.79. 합성 입력이며 실제 VAD 규칙과 다를 수 있음). 조건: VAD가 끝부분 speech를 512 ms 이상 놓치고 정답 끝이 r1 시작 뒤 약 96 ms 안, 빈도 [미검증], eff(min_silence)에 따라 크기가 달라 E1 수준별 차등 편향 가능. "preroll이 잘렸을 수 있는 구간의 집계는 근거가 추측"도 과함: `start ≈ 직전 release의 speech_end + eff/1000` 지표는 기존 필드로 계산 가능하나 `discarded_short` 경로 때문에 필요조건일 뿐이며 이번에 구현하지 않음
- 수정(표본 제외 아님, 판정 보류와 노출): `final_changed_by_pad`가 True인 단위가 하나라도 있으면 350 ms `pass`는 None, `pass_reason` "final_changed_by_pad". 우선순위: gate_invalid > final_changed_by_pad > negative_stream_units > no_data > target_missed > no_non_early > target_met. `judgment.vad_wait_stream`에 `final_changed_units` 추가, pass None일 때 보고서에 출력. 표본·official·non_early 카운트·평균은 기존대로. 이전에 "목표 미달"이던 입력이 "판정 불가"로 바뀔 수 있음(원칙과 일치). 호환성: pass 값이 바뀔 수 있는 revision 2 내부 변경
- 일관성 수정: forced 이어붙임 pad 0(`pad_by_release`)을 final 선택뿐 아니라 `_segments_hit`와 `observed`(`_pause_gaps`의 `_reaches`)에도 적용. `segments_hit`·`ok_covered`·`observed` 과소 집계 한 경로 해소. 범위: final 선택·`segments_hit`·`observed`, `_overlap`·split 판정에는 적용 안 함
- 테스트: 약한 테스트 이름 변경 1건(`forced_continuation_boundary_ignores_the_item_repeat_label`)
- 남은 한계: `final_changed_by_pad` 단위의 이전 조각은 `stt_input_truncated` True라 `ok_covered`에서 이미 제외(정의상). 일반(비forced) 분할의 둘째 release가 preroll 0인데 pad로 교체되는 한계는 남음(pass None으로 보류·노출, 표본 제외 안 함). 단위별 반사실 값(pad 미적용 final의 start·release·`vad_wait_stream`) 미저장 → U2b arm별 paired 비교에 추가 필요. 제품 코드 변경 계획(VAD 실제 onset 기록)의 필요성이 더 분명해짐
- [실측] `tests/test_benchmark.py` 406 passed (software-engineer 보고, run-22, 이후 편집 없음). 독립 재검토 후속과 전체 일반 회귀는 아직 없음

### 규칙 변경과 정정 (2026-12-25, 코드 확인)
- 규칙 변경: 위 "`final_changed_by_pad` 단위가 있으면 pass None"은 항상 None이 아니다. `final_changed_units` > 0이어도 `negative_stream_units` 0이고 official 또는 non_early 평균이 0.35초(+`FLOAT_EPSILON`)를 넘으면 pass False·`pass_reason` "target_missed"(교체 단위의 대기는 pad 때문에 작게 잡혀 평균이 커지기만 하므로 미달은 확정). 그 밖에는 None·"final_changed_by_pad". 우선순위: gate_invalid > [changed 분기] > negative_stream_units > no_data > target_missed > no_non_early > target_met. 보고서가 모든 판정에서 `finals_rejected_by_pad`를 출력(과거 summary엔 None)
- 정정: ① 위 "정답 끝이 r1 시작 뒤 약 96 ms 안"은 틀림. 코드 조건은 `last_end − r1.start_time ≤ pad`(pad 224 ms). ② 위 "교체 단위의 이전 조각은 `stt_input_truncated`가 정의상 True라 `ok_covered`에서 제외"는 틀림: 합성 기하(segs [(0,1.0)], r0=rel(0,0.97,0.95,1.0), r1=rel(0.98,1.3,1.2,1.7), pad 0.224)에서는 `stt_end_offset`이 허용오차(0.042) 안이라 `ok_covered`가 True일 수 있음. 실제 VAD 순서에서는 truncated 또는 measurement_error로 제외될 것으로 [추론](블록 단위 기록이라 r1 시작이 같은 블록 안일 수 있어 단정하지 않음). ③ 위 테스트 이름은 실제 `test_u2a_fsw_forced_continuation_ignores_the_item_repeat_label`. ④ "고정 pad의 영향"의 "방향은 보수적"은 "커버리지에는 보수적, 350 ms 판정에는 유리하게 작용할 수 있음"으로 정정(전부 탈락해 missed가 되면 지연 표본에서 빠짐. 예: `U2A_FIN_UNDETECTED`는 pad 없이 대기 1.012로 목표 미달인데 pad로 탈락하면 target_met이 될 수 있음. 미검출은 U2b 커버리지 규칙이 다루며 이번에 pass를 None으로 하지는 않음)
- 한계 추가: pass None 단위 1건만으로 arm 전체가 None이 될 수 있음(p=1%, N=300이면 약 95% [예상]). U2b는 pad 미적용 final(start·release·status·`vad_wait_stream`)을 단위별 저장하고 두 평균을 함께 보고해야 함. 테스트 주석 "실제 VAD는 r1이 r0 release 전에 시작할 수 없다"는 근거가 약함
- [실측] `tests/test_benchmark.py` 416 passed (software-engineer 보고, run-24, 이후 편집 없음). 마지막 좁은 재검토와 전체 일반 회귀는 아직 없음

### 마지막 재검토 정정: 되돌림 (2026-12-25)
- 위 "규칙 변경"(교체 단위가 있어도 평균이 0.35초를 넘으면 False/target_missed 확정)은 되돌렸다(Performance Engineer 확인). 현재: `final_changed_units` > 0이면 항상 pass None·"final_changed_by_pad"(목표 미달도 확정하지 않음, `_judgment` changed 분기). 이유: 교체 단위는 pad 적용 여부로 표본 포함이 달라짐. 반례 A: segs [(0,1.01)], r0=rel(0,0.704,0.48,1.024), r1=rel(0.992,1.31,1.01,1.31), 비교 단위 대기 0.36. pad 적용 시 교체 단위는 대기 0.014로 early라 non_early(0.36)에서 빠져 mean > 목표지만 pad 미적용이면 final r1 대기 0.30·early 아님으로 두 평균 0.33 → target_met. 반례 B: 같은 입력에서 r0만 status empty이면 교체 단위가 official에서도 빠짐(합성 입력, r1 release가 speech_end 직후라 실제 VAD가 만들 수 없음 [추론])
- 우선순위는 gate_invalid > final_changed_by_pad > negative_stream_units > no_data > target_missed > no_non_early > target_met 유지. 호환성(이전에 target_missed이던 입력이 교체 단위가 있으면 None이 될 수 있음) 유지. 해법은 U2b에서 단위별 pad 미적용 final(status·대기·early)을 저장하고 관측값·대체값 판정이 모두 False일 때만 False 확정(구현 안 함)
- 보고서는 과거 revision-2 judgment dict(`final_changed_units` 없음)에서도 undecidable 줄이 KeyError 없이 출력됨. 한계: population 줄의 일부 키는 여전히 직접 접근
- [실측] 전체 일반 회귀 721 passed·20 skipped는 되돌리기 전(run-25) 값이며 되돌린 뒤 값이 아님. `tests/test_benchmark.py` 419 passed (software-engineer 보고, run-27, 이후 편집 없음). 되돌린 뒤 전체 회귀는 아직 없음
