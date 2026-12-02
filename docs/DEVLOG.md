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
