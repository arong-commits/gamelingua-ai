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
