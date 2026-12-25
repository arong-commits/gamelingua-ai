# 기술 의사결정 기록

기술 면접에서 "왜 이렇게 했나요?"에 답할 수 있도록 핵심 결정만 간결하게 기록한다.

### 1. 스레드 + Queue 파이프라인 (2026-12-02)
- 문제: 캡처·인식·번역·UI가 서로 다른 속도로 동작해 한 단계가 느리면 전체가 멈출 수 있음
- 선택: 단계별 `threading.Thread` + 단계 사이 `queue.Queue`
- 대안: asyncio, multiprocessing
- 이유: 추론은 C/CUDA 내부에서 실행되어 async 이점이 적고, 스레드+큐가 초급자가 이해·디버깅하기 쉬움
- 트레이드오프: 파이썬 GIL 영향은 구현 후 CPU 사용률로 확인해야 함

### 2. 크기 제한 큐 + 가장 오래된 데이터 삭제 (2026-12-02)
- 문제: 처리가 느릴 때 큐가 무한히 커지면 메모리가 늘고 자막이 점점 늦어짐
- 선택: `BoundedQueue` — 가득 차면 oldest 삭제, 삭제 횟수 기록(첫 삭제 + 10회마다 경고 로그, 종료 시 요약)
- 대안: 무제한 큐, 새 데이터를 버리기, 생산자를 막고 기다리기(blocking put)
- 이유: 실시간 자막은 지연된 자막보다 최신 자막이 중요. 생산자를 막으면 오디오 캡처가 끊김
- 트레이드오프: 과부하 시 일부 음성(문장 단위 포함)이 번역되지 않음 → 삭제 횟수로 감지하고 모델 크기 조정으로 대응 (ARCHITECTURE 5.4)

### 3. 설정은 dataclass + 선택적 JSON (2026-12-02)
- 문제: 큐 크기, 자막 시간 등 값이 코드에 흩어지는 것을 방지
- 선택: `Config` dataclass(frozen) 기본값 + JSON 덮어쓰기 + 값 검증, 알 수 없는 키는 오류
- 대안: 전역 상수, YAML/TOML, pydantic
- 이유: 표준 라이브러리만 사용(추가 설치 불필요), 오타를 조기에 발견
- 트레이드오프: 복잡한 검증·타입 변환은 직접 작성해야 함

### 4. 종료는 `threading.Event` 하나로 (2026-12-02)
- 문제: 종료 시 스레드가 영원히 대기하거나 프로세스가 남을 수 있음
- 선택: 공유 `stop_event` + 모든 `queue.get(timeout=0.2)` + `join(timeout)` + daemon 스레드, Ctrl+C/SIGTERM에서 event 설정
- 대안: 스레드 강제 종료, 종료용 특수 데이터(sentinel) 삽입
- 이유: 파이썬은 스레드 강제 종료가 안전하지 않음. timeout 방식은 구조가 단순
- 트레이드오프: 종료까지 최대 약 0.2초 지연

### 5. 한 항목의 오류는 건너뛰고 계속 실행 (2026-12-02)
- 선택: `Worker`가 항목 단위로 예외를 잡아 `logging.exception` 후 다음 항목 처리
- 이유: 오인식·모델 오류 한 건으로 프로그램 전체가 멈추면 게임 중 사용 불가 (SRS NFR-08)
- 트레이드오프: 같은 오류가 반복돼도 계속 실행됨 → 오류 횟수(`error_count`)로 이후 감지

### 6. MVP는 영어 → 한국어만 (2026-12-02)
- 선택: FR-05(JA/ZH 언어 감지)를 MVP 이후로 이동, STT는 `language="en"` 고정
- 이유: 개발 범위 축소, 언어 감지 시간 생략으로 지연 감소, 번역 모델도 한 방향만 비교
- 트레이드오프: 일본어·중국어 팀원은 MVP에서 지원되지 않음

### 7. 프로젝트 구조는 `src/` 레이아웃 + pytest `pythonpath` (2026-12-02)
- 이유: 테스트가 패키지를 설치된 것처럼 import해 경로 문제를 줄임
- 트레이드오프: `pytest.ini`에 `pythonpath = src` 설정 필요

### 8. 로그는 `logging` 모듈, 음성 원문은 기본 기록 안 함 (2026-12-02)
- 이유: 레벨·파일 저장·스레드 이름 기록이 가능, 개인정보 보호(SRS NFR-06)
- 트레이드오프: 디버깅 시 원문이 필요하면 별도 옵션을 추가해야 함

### 9. STT 모델 재사용: 지연 로드 후 한 번만 생성 (2026-12-02)
- 문제: 모델 로딩은 수 초가 걸려, 매 요청마다 만들면 지연 목표(1초)를 지킬 수 없음
- 선택: `Recognizer.load_model()`이 첫 사용 때 한 번만 로드하고 같은 객체를 재사용. 로드 실패 시 저장하지 않아 다음 호출에서 재시도
- 대안: 생성자에서 즉시 로드, 전역 변수 싱글톤
- 이유: 생성만으로 무거운 작업이 일어나지 않아 테스트·설정 검증이 가볍고, 전역 상태가 없어 초급자가 이해하기 쉬움
- 트레이드오프: 첫 인식 요청이 모델 로딩만큼 느림 → 실제 앱에서는 시작 시 `load_model()`을 미리 호출

### 10. 기본값 base.en + CPU + int8 (2026-12-02)
- 선택: `stt_model="base.en"`, `stt_device="cpu"`, `stt_compute_type="int8"`, `beam_size=1`. 모두 JSON 설정으로 변경 가능
- 이유: GPU 없이도 동작하는 가장 안전한 기본값. 영어 전용(`.en`) 모델은 같은 크기의 다국어 모델보다 영어 정확도가 높고, int8 양자화는 메모리·속도에 유리. `beam_size=1`은 가장 빠름
- 측정: 11초 영어 샘플에서 추론 0.61초 (4코어 CPU, 1회 측정, 참고값)
- 트레이드오프: 정확도는 `small.en` 이상이 높을 수 있음 → WER 측정 후 모델 크기 결정

### 11. 모델 의존성을 주입해 Mock으로 테스트 (2026-12-02)
- 선택: `Recognizer(config, model_factory=...)`. 기본값은 `WhisperModel` 생성, 테스트는 가짜 모델 전달. `faster_whisper`는 함수 안에서 import
- 대안: `unittest.mock.patch`로 모듈 교체
- 이유: 구조가 단순하고 패키지·모델 없이도 단위 테스트 가능. 실제 모델 테스트(`test_stt_real.py`)는 환경변수가 있을 때만 실행해 Mock 결과와 구분
- 트레이드오프: 생성자 인자가 하나 늘어남

### 12. STT 오류는 전용 예외 3종으로 구분 (2026-12-02)
- 선택: `AudioFileError`(파일 없음) / `ModelLoadError` / `TranscriptionError`, 공통 부모 `SttError`. 추론은 지연 평가(generator)이므로 결과 순회까지 `try`로 감쌈
- 이유: 호출 측(CLI, 이후 파이프라인)이 원인별로 처리하고 사용자에게 알기 쉬운 메시지를 줄 수 있음. 파일이 없으면 모델을 로드하지 않아 시간 낭비 방지
- 트레이드오프: 예외 클래스가 늘어남

### 13. 의존성 버전 제한 `av<17` (2026-12-02)
- 문제: 최신 PyAV(19)가 faster-whisper 1.2.1과 호환되지 않아 `metadata_errors` 오류 발생
- 선택: `requirements.txt`에 `av>=11,<17`을 명시 (faster-whisper가 쓰는 디코더의 버전 제한이며 새 기능용 의존성이 아님)
- 트레이드오프: faster-whisper가 최신 PyAV를 지원하면 제한을 해제해야 함

### 14. VAD는 faster-whisper에 포함된 Silero VAD 재사용 (2026-12-02)
- 문제: Silero VAD 기반 음성 구간 감지가 필요하지만 의존성은 늘리고 싶지 않음
- 선택: `faster_whisper.vad.get_vad_model()` 재사용. onnxruntime과 ONNX 모델 파일이 이미 설치·포함되어 있음
- 대안: `silero-vad` 패키지(torch 필요, 매우 큼), webrtcvad(정확도 낮음)
- 이유: 새 패키지·모델 다운로드·네트워크 권한이 필요 없고, `get_vad_model()`이 캐시되어 모델이 한 번만 로드됨
- 트레이드오프: faster-whisper 내부 모듈 API라 버전이 바뀌면 깨질 수 있음 → 접근을 `SileroClassifier` 한 곳으로 제한. 호출 간 상태가 없으므로 직전 프레임을 문맥으로 다시 넣어 보완(블록 4프레임 + 문맥 8프레임)

### 15. 확률 계산과 발화 판단을 분리 (2026-12-02)
- 선택: `SileroClassifier`(확률) / `UtteranceDetector`(상태 머신) / `StreamingSegmenter`(연결)
- 이유: 상태 머신은 순수 Python이라 AI 모델 없이 가짜 확률로 시작·종료·최대 길이를 정확히 테스트 가능. 모델이 필요한 테스트는 별도 파일로 분리해 Mock/실제 결과를 구분
- 트레이드오프: 클래스가 3개로 늘어남 (각각 역할은 하나)

### 15-1. 발화 판단 규칙 (2026-12-02)
- 시작: 확률 ≥ 0.5. 종료: 확률 < 0.35(히스테리시스)가 500ms 지속. 시작 전·종료 후 200ms를 함께 보존해 단어 첫소리·끝소리가 잘리지 않게 함
- 250ms 미만 소리(클릭, 기침)는 버리고 `discarded_short`로 기록
- 10초를 넘는 발화는 강제 분할 (`forced_split`, 기록). 분할 뒤 남은 짧은 조각은 버리지 않음 (음성 손실 방지)
- 모든 값은 설정 파일(`vad_*`, `max_speech_seconds`)에서 변경 가능. 현재 값은 초기값이며 실제 보이스챗 샘플로 튜닝 필요
- 트레이드오프: 무음 500ms를 기다리므로 발화 종료 감지에 최소 약 0.5초가 소요됨 → SRS 지연 목표(종료 후 1초)에서 큰 비중. 측정 후 `vad_min_silence_ms`를 줄이는 방안 검토

### 16. 리샘플링은 numpy만 사용 (2026-12-02)
- 선택: 저역통과 필터(윈도우드 싱크) + 선형 보간. 합성 신호로 검증(대역 내 톤 유지, 8kHz 초과 톤 제거)
- 대안: scipy(`resample_poly`), PyAV 리샘플러
- 이유: 새 의존성 없음. 음성 용도로는 충분. 코드가 짧아 면접에서 원리(앨리어싱, 저역통과)를 설명하기 쉬움
- 트레이드오프: 필터 경계 효과가 있어 청크마다 변환하면 이음새 오차 가능 → 실시간 캡처 단계에서 장치 샘플레이트·청크 단위 변환을 다시 검토

### 17. 데이터 누락 기록과 파일 모드 큐 크기 (2026-12-02)
- 선택: `VadStats`에 `discarded_short`, `forced_splits`, `queue_dropped`, VAD 처리 시간을 기록하고 종료 시 요약 로그 한 줄 출력. 큐 삭제는 `BoundedQueue`가 별도로 경고 로그를 남김
- 이유: 어느 단계에서 음성이 사라졌는지 구분 가능 (ARCHITECTURE 5.4 구현)
- 파일 시뮬레이션은 실시간보다 빠르므로, CLI 파일 모드는 큐를 크게 하고 `--realtime`에서만 실제 크기를 적용 (삭제 동작을 왜곡하지 않기 위함)

### 18. 번역 모델: 프로토타입은 NLLB-200 distilled 600M (CT2 INT8) (2026-12-03)
- 문제: 유료·외부 API 없이 CPU(i5-1135G7)에서 동작하는 영어→한국어 번역 모델이 필요
- 선택: `JustFrederik/nllb-200-distilled-600M-ct2-int8` (revision `302d78f00e6fdb50a1064059df7c392b735e9d05`). **비상업적 프로토타입 용도로만 사용**
- 대안:

| 후보 | 크기 (모델 파일) | CPU 속도 | 번역 품질 | 라이선스 | 배포 가능성 | 추가 의존성 |
|---|---|---|---|---|---|---|
| NLLB-200 distilled 600M (CT2 INT8) | 약 594MB + 토크나이저 17MB | 문장당 약 0.16~0.43초 (참고값) | 시험 문장에서 가장 나음. 전문 용어는 직역 | **CC-BY-NC-4.0** | **상업적 사용·판매 불가** | 없음 (`ctranslate2`, `tokenizers`는 이미 설치됨) |
| M2M100 418M (`gn64/M2M100_418M_CTranslate2`, INT8) | 약 468MB + 토크나이저 | 미측정 | 오역 많음 ("Two enemies at A main." → "두 개의 원수는 주로"), `⁇` 깨짐 | MIT | 상업적 배포 가능 | `sentencepiece` 필요 |
| OPUS-MT tc-big-en-ko (Helsinki-NLP) | 약 399MB (변환 전 safetensors), INT8 크기 미측정 | 미측정 | 직접 시험 안 함 (다운로드 중단). 공개 점수: Tatoeba BLEU 13.2, flores101 BLEU 13.7 | CC-BY-4.0 | 출처 표시 시 상업적 배포 가능 | `sentencepiece` 필요, CT2 변환 필요 |

- 이유: 직접 비교한 두 모델 중 NLLB의 번역이 뚜렷하게 나았고, 새 패키지 없이 CTranslate2 INT8로 실행됨
- 트레이드오프: 라이선스 때문에 상업 배포 전에는 반드시 모델을 교체해야 함. 변환본은 제3자 업로드라 revision을 고정함. 속도는 상세 벤치마크가 아님

### 19. 번역 백엔드를 교체 가능한 구조로 분리 (2026-12-03)
- 문제: NLLB는 라이선스 제한이 있어 나중에 다른 모델로 바꿀 가능성이 큼
- 선택: `TranslationBackend`(`translate(text) -> str`) 구현체를 `BACKENDS`에 등록하고 `translation_backend` 설정으로 선택. 입력 검증·1회 로딩·예외 변환·용어 처리는 `Translator`가 담당. STT 모듈은 import하지 않음 (문자열 입력)
- 대안: `Translator`에 NLLB 코드를 직접 작성
- 이유: 모델별 토큰 형식(언어 코드 등)만 백엔드에 가두면 나머지 코드와 테스트를 그대로 사용 가능
- 트레이드오프: 파일이 늘어남. 현재 구현된 백엔드는 `nllb` 하나

### 20. 발로란트 용어는 번역 전에 영어를 바꿔서 처리 (2026-12-03)
- 문제: 일반 번역 모델은 게임 용어를 직역함 ("Spike down." → "스파이크 내려")
- 선택: `glossary.py`의 정규식 규칙으로 쉬운 영어로 바꾼 뒤 번역 ("Spike down." → "The bomb has been dropped."). `--no-glossary`로 끌 수 있음
- 대안: 콜아웃 문장 → 한국어 고정 사전, 모델 파인튜닝, 번역 결과(한국어) 치환
- 이유: 구현이 단순하고 어떤 백엔드에도 적용 가능
- 트레이드오프: 규칙에 없는 용어는 처리 못 함. "spike"가 "폭탄"으로 표시됨. 게임 밖 문장의 peek/mid/heaven도 바뀔 수 있음. 규칙은 시험 문장 10개에 맞춰 만들었으므로 그 문장의 결과는 일반 성능의 근거가 아님

### 21. STT와 번역을 별도 Worker로 연결 (2026-12-03)
- 문제: VAD → STT → 번역을 연결할 때 번역 시간 동안 다음 음성인식이 멈추지 않아야 함
- 선택: 기존 `Pipeline`/`Worker`/`BoundedQueue`를 재사용해 STT Worker와 번역 Worker를 `text_queue`로 연결. 모델은 스트림 시작 전에 로딩
- 대안: STT Worker 안에서 번역까지 순서대로 처리, 첫 발화에서 모델 지연 로딩
- 이유: 단계가 분리되어 시간 측정과 실패 처리가 단순하고, 로딩 중 큐가 넘치지 않음
- 트레이드오프: 두 모델이 동시에 CPU를 써서 서로 느려질 수 있음 (미측정). 과부하 시 두 큐 모두에서 발화가 버려질 수 있음 (횟수는 기록)

### 22. WASAPI 캡처 라이브러리: PyAudioWPatch 0.2.12.9 (2026-12-03)
- 문제: Windows 시스템 출력음을 Python 3.11에서 캡처해야 함
- 선택: PyAudioWPatch 0.2.12.9 (Apache-2.0, 내부 PortAudio), 콜백 방식
- 대안: SoundCard 0.4.6 (BSD-3-Clause, `cffi` 추가 필요)
- 이유: 추가 패키지 1개, cp311 wheel 제공, 기본 출력의 loopback 장치를 찾는 API, 콜백 지원
- 트레이드오프: 무음 중에는 데이터가 오지 않아 직접 채워야 함 (SoundCard는 자체 처리 코드가 있음). Windows 전용. PyAudio 객체는 한 스레드에서 생성·종료해야 함. 새로 연결한 장치는 객체를 다시 만들어야 보임

### 23. 콜백은 복사만, 무음은 monotonic clock으로 보충 (2026-12-03)
- 문제: 콜백이 느리면 오디오가 유실되고, 무음 중 데이터가 없으면 VAD가 발화 끝을 알 수 없음
- 선택: 콜백은 원본 바이트를 `BoundedQueue`에 넣기만 함. 호출 스레드가 0.2초 이상 데이터가 없으면 0을 채우되 최근 0.1초는 남겨 둠. 유실 블록은 프레임 위치 차이로 계산해 같은 길이의 0으로 대체
- 대안: 블로킹 `read()` (무음에서 멈춤), 무음 파일을 계속 재생 (시스템 출력에 개입)
- 이유: 종료가 막히지 않고, 큐 크기가 제한되며, 시간축이 유지됨
- 트레이드오프: 무음 중 출력이 약 0.1~0.15초 늦음. 0.1초보다 늦게 처리된 실제 블록은 버리지 않으므로 그만큼 시간축이 늘어남 (`late overlap`으로 측정). 0.2초 미만의 끊김은 채우지 않을 수 있음. 한 번에 채우는 0은 최대 2초. 무음과 "장치는 살아 있지만 소리가 안 오는 상태"는 구분하지 못하고, 스트림이 비활성화된 경우만 오류로 판단

### 24. 청크 리샘플링은 기존 `resample()`에 앞뒤 문맥을 붙여 사용 (2026-12-03)
- 문제: `resample()`을 청크마다 그대로 호출하면 경계에서 필터 왜곡과 반올림 누적 오차가 생김
- 선택: `StreamResampler`가 앞뒤 문맥 샘플을 붙이고, 블록 길이를 변환 비율의 배수(예: 44100Hz는 441)로 맞춤. `preprocess.py`는 수정하지 않음
- 대안: `soxr` 등 스트리밍 리샘플러 추가
- 이유: 의존성 없이 전체를 한 번에 변환한 결과와 일치 (Mock 테스트로 확인)
- 트레이드오프: 뒤 문맥만큼 수 ms 지연, 문맥 부분을 매번 다시 계산

### 25. 실시간 연결은 기존 `translate_stream()` 재사용 (2026-12-03)
- 문제: 캡처를 VAD → STT → 번역에 연결해야 함
- 선택: 캡처를 청크 generator로 감싸 기존 함수에 전달. VAD는 호출 스레드, STT·번역은 기존 Worker와 `BoundedQueue`. generator는 모델 로딩 뒤에 처음 실행되므로 장치도 그때 열림
- 대안: 실시간 전용 파이프라인 새로 작성, VAD를 별도 스레드로 분리
- 이유: 코드 중복이 없고 파일 모드와 같은 경로를 사용. VAD가 가벼워 별도 스레드가 필요 없었음 (실측 audio queue 최대 2블록)
- 트레이드오프: VAD가 느려지면 audio queue가 밀림. 종료 시 남은 발화는 최대 30초까지만 대기. 진행 중인 추론은 중간에 취소할 수 없음

### 26. 지연시간은 "마지막 음성 프레임이 도착한 시각"부터 측정 (2026-12-03)
- 문제: 발화가 끝난 시점은 VAD가 무음 0.5초를 본 뒤에야 알 수 있음
- 선택: 청크 도착 시각을 기록해 `speech_end_time`(패딩 제외)을 실제 시각으로 환산
- 대안: 캡처 시작 시각 + 스트림 위치 (장시간 실행 시 오차 누적), VAD가 발화를 내보낸 시각부터 측정 (VAD 대기 누락)
- 이유: 사용자가 체감하는 지연에 가깝고 시간축 오차가 누적되지 않음
- 트레이드오프: 장치 버퍼(약 30ms 블록)는 포함되지 않는 추정값
- (DAY 7) 벤치마크 측정은 측정 v2로 보완됨 (결정 42). 라이브 경로의 위 정의는 바뀌지 않음

### 27. 디지털 무음은 VAD 모델도 생략 (2026-12-03)
- 문제: 재생이 없을 때도 채워 넣은 0에 VAD 추론이 계속 실행됨
- 선택: 샘플이 모두 0인 블록은 확률 0 처리. 처음 2블록은 모델에 보내 문맥을 0으로 만듦
- 대안: 음량 임계값 기반 게이트, 항상 추론
- 이유: 정확히 0인 경우만 생략하므로 작은 음성을 놓치지 않음
- 트레이드오프: 미세한 잡음이 있는 무음에는 효과가 없음

### 28. 오버레이 UI: PySide6-Essentials 6.11.3 (2026-12-03)
- 문제: 투명·항상 위·클릭 통과 자막 창이 필요함
- 선택: `PySide6-Essentials==6.11.3` (+ `shiboken6`), QtWidgets 일반 창
- 대안: 전체 `PySide6`(Addons·WebEngine·Pdf 포함, 훨씬 큼), 6.12.1(확인 시점에 배포 2일째), PyQt(GPL/상용), tkinter(클릭 통과를 Win32로 직접 처리해야 함), 게임 렌더링 Hook(안티치트 위험, 금지)
- 이유: Qt 공식 바인딩(LGPL-3.0 선택 가능), 필요한 창 속성을 플래그로 지원, Signal/Slot으로 스레드 간 전달
- 트레이드오프: 설치 약 205MB, 실행 메모리 약 60MB. 독점 전체 화면 위 표시는 보장 못 함

### 29. 자막 전달과 만료: queued Signal + single-shot 타이머 (2026-12-03)
- 문제: 작업 스레드의 결과를 UI에 안전하게 표시하고, 불필요한 CPU 사용을 피해야 함
- 선택: `SubtitleManager.submit()`은 Signal만 발생시키고 UI 스레드가 처리. 만료는 다음 만료 시각에 맞춘 타이머 하나
- 대안: 500ms 주기 타이머(`ARCHITECTURE.md` 초안), 작업 스레드에서 위젯 직접 수정(불가)
- 이유: 자막이 없으면 아무 작업도 하지 않고 5초 만료가 정확함
- 트레이드오프: Qt 이벤트 루프가 필요함. 파일 이름은 초안의 `subtitle_buffer.py` 대신 `subtitle_manager.py`

### 30. 2줄 제한과 긴 번역문 처리 (2026-12-03)
- 문제: 280×56px 안에 자막을 표시해야 함
- 선택: 최신 자막부터 줄을 채우고, 들어가지 않는 이전 자막은 통째로 제외. 자막 하나가 2줄을 넘으면 말줄임
- 대안: 창 확대(화면 가림), 스크롤·애니메이션(방해), 글자 축소(가독성 저하)
- 이유: 크기가 고정 범위를 넘지 않고 최신 내용이 우선
- 트레이드오프: 긴 문장의 뒷부분과 이전 자막이 보이지 않을 수 있음

### 31. 통합 실행: Qt는 메인 스레드, 파이프라인은 별도 스레드 (2026-12-03)
- 문제: 모델 로딩·캡처·추론이 UI를 멈추지 않아야 하고, Qt 위젯은 메인 스레드에서만 다뤄야 함
- 선택: 기존 `live_cli.run_session()`을 `pipeline` 스레드에서 실행하고 번역 결과만 `SubtitleManager.submit()`으로 전달. 진입점은 `integration/overlay_cli.py`
- 대안: 파이프라인을 QThread로 재작성, AI를 별도 프로세스로 분리, `live_cli`에 `--overlay` 옵션 추가
- 이유: 기존 파이프라인과 CLI를 그대로 재사용하고, 터미널 CLI는 PySide6 없이 동작
- 트레이드오프: 같은 프로세스라 GIL의 영향을 받음 (모델 로딩 중 UI 타이머 지연 약 550ms, 캡처 중 31ms 이하). 네이티브 추론은 중간에 취소할 수 없음

### 32. UI 대기 번역문은 최대 2개로 합침 (2026-12-03)
- 문제: Qt의 queued Signal은 UI가 멈추면 끝없이 쌓임
- 선택: 대기 목록은 `max_subtitle_lines` 크기의 deque, 깨우기 Signal은 동시에 1개. 교체된 수를 기록
- 대안: 번역문마다 Signal 전달, `BoundedQueue` + 주기 타이머로 확인
- 이유: 화면에는 최신 2줄만 보이므로 더 보관할 필요가 없고, 주기 확인이 필요 없음
- 트레이드오프: UI가 바쁘면 오래된 번역문은 화면에 나타나지 않음 (터미널에는 출력됨)

### 33. 벤치마크: 제품 코드를 바꾸지 않는 진단 도구 (2026-12-03)
- 문제: STT 지연 급증·오인식·번역 오류의 원인을 재현 가능한 방법으로 확인해야 함
- 선택: `benchmark/` 모듈. CTranslate2 모델 객체를 감싸 `encode`/`generate` 호출을 기록, WER은 직접 구현, 음성은 Windows 내장 TTS + 시드 고정 잡음
- 대안: `jiwer` 등 새 라이브러리, faster-whisper DEBUG 로그 파싱, `Recognizer`에 진단 코드 추가
- 이유: 새 의존성이 없고, 재시도 횟수·온도·시간을 발화별로 얻으며, 실행 중인 제품 동작에 영향이 없음
- 트레이드오프: faster-whisper 내부 구조(`WhisperModel.model`)에 의존함. TTS 음성은 실제 게임·영상 음성을 대표하지 않음

### 34. STT temperature는 기존 fallback 유지, 0은 선택 설정 (2026-12-04)
- 문제: 어려운 음성에서 재시도(최대 6회 디코딩)로 STT가 수 초까지 늘어남. 재시도를 끄면 반복 환각이 걸러지지 않음
- 선택: 기본값은 6단계 fallback 유지. `stt_temperature=[0.0]`을 JSON으로 선택 가능
- 대안: temperature 0을 기본값으로, 제한적 재시도 `[0.0, 0.2, 0.4]`, temperature 0 + `no_speech_prob`/`compression_ratio` 필터
- 이유: temperature 0은 TTS 인식 지표가 같고 역재생 최대 지연이 8.53초 → 2.35초였지만, 충격음형 입력에서 "Okay." 반복이 새로 발생함. 합성 입력은 VAD가 차단했으나 실제 게임 효과음에서는 확인하지 못함. 필터는 실제 음성의 손실 위험을 검증하지 못함
- 트레이드오프: 기본 설정에서는 STT 지연 급증이 남음. 짧은 "you" 환각은 두 설정 모두에 있음
### 35. 발로란트 initial prompt는 선택 기능, 기본 끔 (2026-12-04)
- 문제: 게임 용어("A main", "B site") 오인식
- 선택: `stt_use_initial_prompt`(기본 `false`)와 `stt_initial_prompt`를 설정으로 분리. CPU 스레드는 자동, beam 1 유지
- 대안: 기본으로 켜기, hotwords, beam 3·5
- 이유: TTS에서 WER 11.1% → 5.6%, 용어 41/50 → 46/50이었지만 평가 문장의 용어가 prompt에 포함되어 낙관적이고, 음성이 아닌 입력에서 용어 반복 환각이 발생. hotwords는 마침표가 사라졌고, beam은 전체 WER 이득이 없음. 1·2 스레드는 느림
- 트레이드오프: 기본 상태에서는 용어 인식 개선이 없음. 실제 사람 음성 검증 후 다시 결정

### 36. 게임 용어는 문맥 신호가 있을 때만 처리, 번역 전후 양쪽에서 (2026-12-13)
- 문제: 기존 glossary는 "spike in the graph"를 "폭탄"으로 바꾸고 "The the bomb" 중복을 만들었으며, "My ult's ready"가 "자궁"으로 번역됨
- 선택: 문장에 게임 신호(site 글자, enemy, flank, ult, 요원 이름, plant+spike 등)가 있을 때만 모호한 단어를 바꿈. 발동한 규칙의 태그를 기억해 번역 후 한국어를 그 규칙에 한해서만 수정(폭탄→스파이크, 최고의 능력→궁극기, 조사 은/는·이/가 보정). 숫자·사이트 글자·부정어가 사라진 재작성은 폐기하고 원문 사용. `translation_game_mode`(기본 켬)로 끌 수 있고 `translation_use_glossary`는 전체 스위치로 유지
- 대안: 무조건 치환(기존), 번역 후 치환만, 한국어 용어집을 영어 입력에 삽입, LLM 문맥 번역
- 이유: 번역 전 치환만으로는 "스파이크" 같은 게임 용어가 사라지고, 후처리만으로는 원인 단어를 알 수 없음. 신호 조건과 태그 조건이 일반 대화 오염을 막음. 문장별 하드코딩 없이 규칙(정규식) 단위
- 트레이드오프: 신호가 없는 짧은 콜아웃("Run it down", "That's a walk")은 해결 못 함. 신호 목록은 직접 고른 것이라 새 용어마다 갱신 필요. 요원 이름은 일부(7개)만 한글 표기로 보호. 반말 변환은 8단어 이하 게임 콜아웃의 일부 어미에만 적용

### 37. 반복 억제 옵션은 선택 설정(기본 끔), 대체 모델은 보류 (2026-12-13)
- 문제: "Go go go..." 같은 입력에서 "가"가 24번 반복되고, "Blah blah"가 "글래스 글래스"로 번역됨
- 선택: `translation_repetition_penalty`(1.0)·`translation_no_repeat_ngram_size`(0)를 설정으로만 추가(기본 끔). 기본 대응은 후처리로, 원문이 반복하지 않는데 출력이 반복하면 한 번만 남기고 원문 반복 횟수보다 길게 늘어난 반복은 잘라냄. beam 4 유지
- 대안: 기본으로 켜기, beam 1~2로 낮추기, 출력 길이 제한
- 이유: 41문장 검증셋에서 옵션을 켜도 지표가 동일했고, 반복 입력 1개에서는 반복이 줄지만(24→3~17개) 뒤의 "push"·"rotate" 의미가 빠짐. 효과와 안전성을 검증하지 못해 기본값으로 바꾸지 않음. 길이 제한은 이득 없음
- 트레이드오프: 기본 상태의 디코더 반복은 후처리에 의존. 후처리는 같은 단어 반복만 잡고 의미 있는 긴 반복은 못 잡음
- 대체 모델(opus-mt-tc-big-en-ko): 라이선스·변환 정보만 확인(DEVLOG 참고). 다운로드·품질·지연 비교는 승인 후 진행
### 38. NLLB 유지, OPUS-MT는 경량 실험 후보로만 기록 (2026-12-13)
- 문제: NLLB는 CC-BY-NC-4.0(비상업)이고, 지연과 메모리가 큼
- 선택: `Helsinki-NLP/opus-mt-tc-big-en-ko`(CC-BY-4.0)를 별도 가상환경에서 CT2 int8로 변환해 NLLB와 같은 문장으로 비교. 제품 코드·기본 모델은 그대로. 사용자가 20문장을 직접 평가: NLLB 선택 1(5%), OPUS-MT 선택 4(20%), 둘 다 사용 가능 3(15%), 둘 다 부적합 12(60%). 결정: NLLB를 기본 유지, OPUS-MT는 후보로만 기록하고 제품 백엔드 통합은 이번 PR에서 제외, 반복 억제 옵션은 기본 끔 유지, 경량 LLM 기반 문맥 번역은 향후 데스크톱 환경에서 별도 검토
- 대안: M2M100·mBART-50·NLLB 1.3B(미설치, 조사만), 소형 LLM
- 이유(실측): 같은 105문장·beam 4·int8·4스레드에서 OPUS 평균 0.09~0.10초 / P95 0.16~0.23초, NLLB 평균 0.39~0.46초 / P95 0.80~1.05초(실행마다 흔들림). 메모리는 OPUS 263MB(최대 427MB), NLLB 734MB(최대 1041MB). 디스크는 212MB 대 약 600MB. 품질은 자동 지표로 우열이 없고 사람 평가에서도 60%가 둘 다 부적합이라, 지연·메모리 이득만으로 기본 모델을 바꾸지 않음. OPUS-MT는 호환 라이선스(CC-BY-4.0)와 경량성 때문에 후보로 남김
- 트레이드오프: OPUS는 요원 이름을 한글로 바꿔 넣으면 이름을 빼먹음(전처리를 모델별로 달리해야 함). 공식 토크나이저(`vocab.json`)가 소스 문장에 `<unk>`를 만들어 `source.spm` id를 직접 써야 함(추정: 저장소 파일 불일치). 출력은 "~십시오" 문체와 띄어쓰기 오류가 NLLB보다 많음. 추가 의존성(`sentencepiece`, 변환 시 torch)이 필요

### 39. Gitleaks pre-commit hook (저장소 관리 `.githooks`, fail-closed) (2026-12-14)
- 문제: 공개 저장소에 비밀정보·개인정보가 커밋되는 것을 커밋 전에 막을 장치가 없음
- 선택: Gitleaks(MIT, 단일 실행 파일) + 저장소에서 관리하는 Git 기본 hook(`.githooks/pre-commit`, `git config core.hooksPath .githooks`). gitleaks가 없거나 검사가 실패하면 커밋을 차단(fail-closed)
- 대안: pre-commit 프레임워크(pip 추가 의존성, gitleaks hook은 Go 빌드가 필요할 수 있음), GitHub Action `gitleaks-action`(공식 저장소 gitleaks/gitleaks-action README 기준: 개인 계정 저장소는 라이선스 키 불필요, 조직 계정 저장소는 `GITLEAKS_LICENSE` 키 필요(gitleaks.io에서 무료 발급). v2부터 Action 자체 라이선스가 MIT가 아닌 별도 라이선스로 바뀌었고 상업 이용 조건은 [미검증]. CI 신규 구축 필요), GitHub push protection 단독(서버 측이라 로컬 커밋 이력에는 이미 남음)
- 이유: 추가 패키지 없음, 노트북·데스크톱에 동일 적용, hook을 저장소에서 버전 관리
- 트레이드오프: PC마다 gitleaks 설치와 `core.hooksPath` 설정을 수동으로 1회 해야 함. `--no-verify`, `core.hooksPath` 변경 등으로 로컬에서 우회 가능(운영 규칙으로 금지, `CLAUDE.md` 참고). pre-commit hook은 `git commit`으로 만드는 커밋만 검사하므로 자동 merge(`pre-merge-commit` hook 영역), rebase, cherry-pick, `git am`, GitHub 웹 커밋은 검사하지 않음(서버 측 push protection이 보완하나 지원 패턴만 막음). 정규식·엔트로피 기반이라 모든 비밀을 잡지 못하며, AWS 문서 예시 키처럼 기본 allowlist로 제외되는 값이 있음. Linux/macOS는 실행 권한을 Git 인덱스에 100755로 기록 완료했으나 실제 동작은 [미검증]. 실제 `git commit`·한국어 경로 동작도 [미검증]

### 40. VAD 지연 최적화 진행 순서: 측정 편향 수정 → 설정 실험, LocalAgreement 보류 (2026-12-14)
- 문제: 지연이 1초 목표를 넘음([기존 기록] 노트북 TTS 1.39초, 데스크톱 영상 테스트 평균 2.65초 [사용자 제공, 지연 정의·조건 미확인]. 조건이 달라 직접 비교 불가). 현재 측정에 편향이 있음(VAD가 판정한 종료 기준, 디지털 무음 꼬리, 오버레이 시간 제외)
- 선택: 측정 편향을 먼저 고치고 데스크톱 기준값을 새로 측정한 뒤, STT·번역을 고정하고 VAD 설정(최소 무음 500/350/250/200 ms, block 4/2/1프레임)을 비교. 근거와 승인이 있기 전까지 제품 기본값은 바꾸지 않음. 세부 계획은 `docs/VAD_EXPERIMENT_PLAN.md`
- 대안: LocalAgreement-2 스트리밍 부분 출력(Macháček et al. 2023), 2단계 종료 판정, temperature fallback 끄기, GPU 추론·모델 변경
- 이유: 과거 노트북 기록에서 VAD 대기가 가장 큰 단계였고, 설정 변경은 코드 변경이 가장 작음. LocalAgreement는 Macháček et al. 2023(RESEARCH_DAY6 [1])에서 48GB GPU와 large-v2로 평가됐으나 여기서는 CPU base.en에서 호출당 인코더 비용이 약 0.5-0.6초([기존 기록], `docs/DEVLOG.md:519`), code-reviewer가 구조 변경이 필요함을 코드로 확인
- 트레이드오프: 무음을 줄이면 문장 중간 분할과 번역 문맥 손실 위험이 있음. 부분 자막이 없어 체감 지연은 개선되지 않음. VAD 조정만으로 1초에 도달하기는 어려울 것으로 [예상] (근거: 노트북 기록 기반 단순 계산 약 1.10초(VAD_EXPERIMENT_PLAN §1), 데스크톱은 미측정)

### 41. 외부 스킬 4종만 프로젝트 범위에 고정 버전으로 도입 (2026-12-14)
- 문제: 디버깅·테스트·검증·인수인계 절차를 보강하고, 노트북과 데스크톱이 같은 지침을 써야 함. 외부 지침은 신뢰할 수 없는 입력임
- 선택: `systematic-debugging`, `test-driven-development`, `verification-before-completion`(obra/superpowers), `handoff`(mattpocock/skills)를 Commit SHA에 고정해 `.claude/skills/`에 복사. 프로젝트 규칙과 충돌하는 부분은 수정하고 diff를 기록. `CLAUDE.md`와 직원 정의가 스킬보다 우선
- 대안: 전체 플러그인 설치(Hook·다른 스킬까지 들어옴), 전역 설치(기기마다 달라짐), `research`(기존 지침과 중복), `code-review`(내장 `/code-review`와 이름 충돌, 서브에이전트 상시 실행)
- 이유: 필요한 파일만 두면 검사 범위가 작고, Git으로 두 PC에 같은 바이트가 전달됨. 직원은 기존 Read 권한으로 필요할 때만 읽어 권한 확대와 상시 토큰 사용을 피함
- 트레이드오프: 원본 개선이 자동 반영되지 않고 갱신 때마다 다시 검토해야 함. TDD 스킬의 엄격함이 줄어듦(승인 없는 코드 삭제 금지). 원본의 TypeScript 예제가 남아 있어 Python 프로젝트에는 일부 토큰 낭비. 개선 효과는 측정하지 않음

### 42. 측정 방식 v2: 정답 기반 발화 종료와 실패 포함 분모 (2026-12-15)
- 문제: 기존 측정은 발화 종료를 VAD가 판정한 시각으로 잡고, 소음이 꼬리 앞에만 섞임 (결정 40의 편향). 놓친·합쳐진·쪼개진 발화를 분모에 넣는 규칙이 필요함 (`VAD_EXPERIMENT_PLAN` §2)
- 선택: 정답 경계는 manifest `segments`를 우선하고 없으면 깨끗한 원본의 에너지 경계를 사용(VAD 출력 사용 안 함). 모든 평가 단위를 분모에 넣고 실패(missed/lost/empty/stt_failed/translation_failed/measurement_error)에는 지연값을 넣지 않음(None). 음수 지연은 클램프하지 않고 `measurement_error`로 분류. `end_to_result`(결과 준비 − 실제 음성 종료, overlay 출력 미포함)와 VAD 대기 3종(`vad_wait_stream`, `vad_wait_wall`, `vad_wait_vad_judged`)을 분리해 보고. 강제 분할·merge 단위는 일반 분포에서 빼고 따로 보고. 항목별 반복 중앙값 → group 재표집 bootstrap 95% CI. false split 5%는 (i)에만 적용하고 100 ms 보호 구간을 둠(사용자 결정). 보고서 `measurement_version: 2`, 소음은 `--noise-mode`(기본 `legacy`)로 선택
- 대안: v1 지표를 그대로 두고 보고만 추가, VAD 출력 기반 정답, 음수 지연 클램프, 성공 항목만 집계
- 이유: 정답을 측정 대상(VAD)에서 얻지 않아야 VAD 대기가 과소평가되지 않고, 실패를 분모에 두어야 놓친 발화가 달성률을 부풀리지 않음 (설계 근거이며 효과는 실모델로 [미검증]). 스트림 위치와 perf_counter를 구분해 계산 시간 포함 여부를 분리. 기본 `legacy`와 v1 키 보존으로 기존 코드 호환
- 트레이드오프: v1 결과와 직접 비교 불가(과거 수치는 보존만). overlay 출력 시각은 아직 미포함이라 `end_to_result`는 1초 목표 정의(UI 표시까지)보다 짧음. realtime 레코드의 항목 배정이 겹침 방식으로 바뀌어 과거와 WER 귀속이 다를 수 있음. segment 길이 검사에 허용 오차가 없음. 실모델·데스크톱 측정은 [미검증]. 테스트는 단위 테스트(381 passed, 20 skipped [실측])까지만 확인
- → 판정 지표는 43

### 43. 350 ms 판정 지표와 end_to_result/end_to_overlay 구분 (2026-12-16)
- 문제: A단계(오프라인 VAD)에서는 실제 시각 기준 지연을 낼 수 없어 350 ms 목표를 어떤 지표로 판정할지 정해야 함
- 선택: 사용자 결정. A단계는 `vad_wait_stream` 평균 350 ms 이하로 판정, C단계는 `vad_wait_stream`과 `vad_wait_wall`을 모두 보고. `end_to_result`(결과 준비까지, overlay 미포함)와 `end_to_overlay`(자막 표시까지, 미구현·overlay 계측 미승인)를 구분하며, 최종 목표(발화 종료~자막 표시 1초 이내)는 `end_to_overlay` 기준이다. `end_to_result` 1초 미만만으로 달성을 판단하지 않음. 조기 종료로 인한 음수 지연과 시계 오류의 구분은 후속 검증(현재 둘 다 `measurement_error`)
- 대안: `vad_wait_wall` 단일 지표, 또는 두 지표 중 큰 값
- 이유: Papi et al. 2025 §5 권고 "계산 미포함 지연은 항상 보고"(`docs/RESEARCH_DAY6.md` 5절). 단계마다 측정 가능한 값이 다름
- 트레이드오프: A단계 판정에는 VAD 계산과 청크 도착 지연이 빠짐. 그래서 C단계 `vad_wait_wall`로 확인함

### 44. 측정 무결성: 상태와 진단의 분리 (2026-12-18)
- 문제: `status: ok`는 마지막 release가 처리됐다는 뜻일 뿐이라 말끝 잘림·앞 조각 실패가 성공으로 보임. 음수 지연은 시계 오류와 조기 release가 `measurement_error` 하나에 섞임. false split은 문장 안의 강제 분할까지 세어 5% 판정(결정 42)을 왜곡할 수 있음
- 선택: 기존 status와 주요 지표는 그대로 두고 진단 필드와 `integrity` 요약을 추가
  - `vad_end_early`(VAD 추정 종료가 정답보다 이름)와 `stt_input_truncated`(STT에 넣은 오디오가 정답 종료 전에 끝남)를 따로 기록. 허용 오차 42 ms = VAD 1프레임 32 ms + 에너지 정답 1프레임 10 ms. 부호 있는 원값(`vad_end_offset`, `stt_end_offset`)도 저장
  - `ok_intact`는 ok이면서 위 두 플래그, 조각 실패, 누락 구간, 부등식 위반이 모두 없는 단위. `vad_end_early`는 오디오 손실의 증거는 아니지만(padding이 살릴 수 있음) 말끝 잘림 의심을 정상 성공으로 세지 않기 위해 보수적으로 제외
  - 부등식: I1 `vad_wait_vad_judged >= 0`, I2 `emitted_at - t0 >= release_stream_time`(허용 33 ms = flush zero-padding 최대 1프레임 + 시계·sleep 지터 1 ms. 전제: 청크를 t0부터 실시간 속도로, deadline 이전에 내보내지 않음), I3 `ready_at >= emitted_at`. I1 위반 → `code_bug`, I2·I3 위반 → `timing_mapping`, 위반 없이 `vad_wait_stream < 0` → `release_before_truth_unresolved`
  - false split: 문장 안의 분할은 휴지 분할로 세지 않음. 단, 무음이 문장 안에서 끝났더라도 다음 release가 휴지 이후에 시작하면 경계가 휴지에 있으므로 계속 셈
  - 정답 길이 허용 오차 1 sample(62.5 µs). 리샘플 길이 반올림 오차(0.5 sample 이하)만 흡수
- 대안: 의심 단위를 실패 status로 변경, 음수 지연 클램프·제외, 허용 오차 1 ms
- 이유: status 의미를 바꾸면 과거 v2 달성률과 정의가 달라짐(별도 승인 사항). 정답이 늦은 것과 VAD가 이른 것은 같은 관측값을 만들므로 원인을 단정하지 않음. 큰 허용 오차는 manifest 오류를 숨김
- 트레이드오프: I2 위반이 있어도 지연이 모두 양수면 status는 `ok`로 남음(`integrity`에서만 보임). `measurement_version`은 2 그대로지만 `split.splits/rate`와 결과가 없는 반복의 WER 분모가 달라짐. `summary.integrity` 키가 있으면 이 변경 이후의 보고서임
- → 결정 43의 "조기 종료로 인한 음수 지연과 시계 오류의 구분"에 대한 후속

### 45. 측정 판정 기준 확정 (U2a, measurement_revision 2) (2026-12-25)
- 문제: U1(결정 44)이 진단 필드를 만들었지만 합격·불합격을 정하는 규칙은 없었음. U1 이월 결정 두 가지가 있었음. ① `vad_end_early`의 보수적 진단은 U1에서 유지하고 실제 음성 손상의 확정으로 해석하지 않는다. ② STT 입력 보존(`stt_input_truncated`)과 VAD 종료 추정 오차(`vad_end_early`)의 분리 평가는 U2 항목이다. 또 U2 판정 기준은 E1 실험 전에 확정해야 함
- 선택: 사용자(PO) 결정 7개를 반영해 `summary["judgment"]`를 추가함 (벤치마크 코드만 변경, 제품 코드·기본 설정 변경 없음)
  1. 버전: `measurement_version`은 2 유지, `measurement_revision: 2` 추가. 키 없음+`integrity` 없음 = U1 이전, 키 없음+`integrity` 있음 = U1, 2 = U2a
  2. 성공 지표: `ok_covered`(ok이고 잘림·조각 실패·누락 구간·부등식 위반이 없고 merged가 아님)가 주 지표, `ok_intact`는 보수적 비교 지표로 유지. `ok_covered_rate`, `under_1s_covered_rate` 추가
  3. 시간 오류는 실행 게이트(`run_validity`): I1 위반 또는 정답 없는 단위 → stream·wall 모두 무효, I2/I3 위반 → wall만 무효. 단위 `status`는 바꾸지 않음. stream 판정 모집단은 stream 필드만으로 정함(wall 오류로 `measurement_error`가 된 단위도 stream 값이 유효하면 포함)
  4. 350 ms: 항목 중앙값 평균의 점추정으로 판정, group bootstrap 평균 95% CI 병기. `pass` 규칙: 게이트 무효 또는 official 0건 → None, official 평균 > 0.35 → False, non_early 0건 → None, 음수 stream 단위가 있으면 None, 그 외 non_early 평균 ≤ 0.35이면 True. 조기 release가 유리하게 작용하지 못하도록 두 평균(official, non_early)이 모두 필요. 음수 지연 원값은 보존하고 표본에는 넣지 않음. 미검출 단위는 `missed_or_lost`로, 정답 없는 단위는 `run_validity.reasons`로 숨기지 않고 보고
  5. false split: group 단위 독립 표본, 단측 95% Clopper-Pearson 상한 ≤ 5%. 0건이면 59 group 필요(n=58이면 0.0503, 59면 0.0495). split은 VAD 사건이므로 STT 결과와 무관하게 셈. 미관측 gap은 "분할 없음" 표본이 아님(`unobserved_gaps`). verdict 순서: invalid(stream 무효) → no_data → fail(비율 > 5%) → pass(상한 ≤ 5%이고 `unobserved_gaps` 0) → inconclusive. 짧은 휴지(후보별 eff−100 ms 이하, 200 ms 후보는 ≤ 124 ms)와 독립 표본 확대는 U4에서 하며, 이번에 데이터를 생성하지 않음
  6. merged 단위는 intact 계열에서 제외하고 `merged_units`, `ok_merged`로 따로 집계
  7. B단계 WER: baseline 대비 증가 ≤ 1 %p, 참조 단어 ≥ 100. 반복으로 단어 수를 부풀리지 않도록 한 repeat분 `unique_reference_words`로 비교 (`stream_wer`, `wer_non_inferior`)
- 대안: `status`를 바꿔 시간 오류 단위를 실패로 처리, 음수 지연 클램프·제외, 신뢰구간 하한·상한으로 350 ms 판정, 반복 측정을 독립 표본으로 계산, `measurement_version`을 3으로 올림
- 이유: 상태 의미를 유지해야 과거 보고서와 정의가 갈라지지 않음. 조기 release로 평균이 낮아지는 편향을 막으려면 non_early 평균도 요구해야 함. 반복·같은 group의 변형은 독립이 아니므로 group 단위로 세어야 신뢰상한이 과소평가되지 않음. 게이트를 I1/I2/I3별로 나누면 영향 범위(wall 기반 대 stream 기반)만 무효화함
- 트레이드오프: 독립 검토(Code Reviewer, Performance Engineer)에서 Blocker 3건·Major 다수를 수정했고, 두 번째 수정 라운드는 테스트로만 검증했으며 리뷰어 재검토는 하지 않음 [미검증]. 알려진 한계: (a) A단계(VAD 단독) 경로가 없음(U2b) → 이번 350 ms 판정은 realtime·STT/번역 성공 단위만 포함하며 E1-A 판정에 아직 쓸 수 없음 (b) 커버리지 하한 없음(예: ok 1건·missed 99건이어도 pass True 가능, 개수는 보고) — PO 결정 필요 (c) group 수가 적으면 CI 의미가 약함(최소 group 수 미정) (d) I1 검사는 최종 ok release에서만 (e) 0.35 경계 비교에 epsilon 없음 (f) `end_to_overlay` 미구현이라 1초 판정은 기록용(결정 43) (g) `ok_intact`·`ok_intact_rate`·`under_1s_intact_rate`는 version 2 안에서 값이 바뀜(merged 제외) → revision 2 이전 보고서와 직접 비교 금지, 수정된 WER·false split 지표도 과거 v2 결과와 직접 비교하지 않음 (h) 합성 TTS 결과로 기본 설정을 바꾸지 않음. 합격은 "실제 음성 검증 단계 승격"이지 제품 설정 변경이 아님 (i) 이월: U2b, U3~U5
- 주의: 350 ms 판정의 모집단은 `ok_covered`가 아니다. status가 ok 또는 `measurement_error`이고 forced·merged가 아니며 `vad_wait_stream`이 0 이상인 단위의 항목 중앙값이다(잘림·조각 실패·누락 구간·I2/I3 단위도 포함). 표본을 빼지 않기 위한 선택이며, 제외 규모는 `official_share`, `forced_units`, `merged_units`, `early_units`로 보고한다. `ok_intact`·`ok_intact_rate`·`under_1s_intact_rate`는 version 2 안에서 값이 바뀌었으므로(merged 제외) revision 2 이전 보고서와 직접 비교하지 않는다
- → 결정 44의 U2 후보에 대한 후속
- (재리뷰 정정, 2026-12-25) 위 4번의 `pass` 순서와 350 ms 모집단 문구를 코드에 맞게 정정한다. 모집단은 `status`가 ok 또는 `measurement_error`이고 forced·merged가 아니며 `vad_wait_stream` ≥ 0인 단위의 항목 중앙값이다(`ok_covered`와 다름). 판정 순서는 ① 게이트 무효 또는 official 0건 → None ② 음수 stream 단위가 있으면 None ③ official 평균 > 0.35(+`FLOAT_EPSILON`) → False ④ non_early 0건 → None ⑤ non_early 평균 ≤ 0.35(+`FLOAT_EPSILON`) → True(아니면 False). 위 4번에 쓴 순서는 이 정정이 우선한다.
- (독립 재리뷰 수정, 2026-12-25) `observed`는 padding이 아니라 speech 도달(`speech_end_time` > 구간 시작)로 판정한다(휴지가 padding 224 ms보다 짧은 후보에서 미검출이 관측으로 집계되던 Major). `observed` 키가 없으면 미관측으로 본다. 보고서에 `e1_eligible: False`, "provisional (U2b)", `scope_note`를 표시한다. `official_share`는 분자·분모를 항목 단위로 통일했다. 모든 release(조각·실패·false trigger)의 I1 검사를 `stream_valid`에 반영하며 `status`·`invariant_violations` 의미는 바꾸지 않는다(항목별 `release_i1_violations`). 350 ms 비교에 `FLOAT_EPSILON`을 쓴다. `unique_reference_words`는 WER와 같은 정규화 기준이다. 음수 지연이 있으면 `pass`는 None을 유지하되 `raw_mean_incl_negative`·`raw_mean_over_target`을 진단으로 표시해 측정 판정 불가와 목표 미달을 구분한다. 기존 `split.i`는 legacy "gap-level"(`observed_gaps`·`unobserved_gaps` 추가), 판정용은 "group-level"(`level: "group"`)이다. version ≥ 2 보고에는 revision 줄을 항상 출력한다(없으면 "none (not comparable ...)"). wall 무효면 "[wall invalid]", stream 무효면 "stream invalid" 라벨을 붙인다.
- (PO 추가 결정, 2026-12-25) 미관측 category i gap이 있으면 false split은 inconclusive로 처리한다. 350 ms 모집단은 STT 성공과 독립적으로 구성한다(U2b). E1-A 측정 커버리지는 최소 95%이고 baseline보다 낮아지면 안 되며 미검출 증가를 금지한다. 분자·분모 정의는 U2b에서 구현 전에 확정한다. 독립 group 30개 미만의 bootstrap CI는 탐색적 결과로 표시한다(`MIN_CI_GROUPS` 구현은 U2b, false split의 통계 합격 조건은 별도 유지). B단계 WER은 동일 평가 항목의 baseline 대비 차이에 대한 paired group bootstrap CI를 검토한다(U2b 이후). U4 휴지 후보는 60·100·150·250·350·500·600 ms이며 group 구성·반복 수·적격 표본 수는 U4 설계에서 확정한다. group 단위 분할 발생률과 개별 휴지 단위 분할률을 혼동하지 않는다.
- (최종 재리뷰 정정, 2026-12-25) 최종 재리뷰(Code Reviewer, Performance Engineer)의 Major: 앞쪽 preroll(최대 pad 224 ms)로 release의 `start_time`이 미검출된 앞 구간 안까지 내려와 `observed`·`segments_hit`·`ok_covered`가 과대평가되던 문제를 수정했다. `_reaches`에 `start_time + pad_seconds < 구간 끝` 조건을 추가했다(`match_outcomes(pad_seconds=0.0)`, `run_realtime`이 `ceil(vad_pad_ms/프레임 ms)×프레임 초`를 전달). 구간 길이가 pad보다 짧은 정상 도달을 놓칠 수 있는 보수적 방향이다. 호환성: `segments_hit`·`with_missing_segments`·`ok_intact`·`ok_covered`가 U1/U2a 이전 대비 보수적 방향으로 바뀔 수 있다(speech 도달과 preroll 조건 추가). 함께 `pass_reason`(gate_invalid/negative_stream_units/no_data/target_missed/no_non_early/target_met)과 `official_mean_over_target`을 추가했다(`raw_mean_over_target`은 음수가 평균을 낮추는 방향이라 official 기준 초과 여부를 함께 본다). `wer_non_inferior`는 baseline·candidate에 `unique_reference_words`가 없으면 pass None이다(과거 보고서의 반복 부풀림 방지).
- (최종 재리뷰 정정, 낡은 문구) 위 트레이드오프의 한계 (d) "I1 검사는 최종 ok release에서만"과 (e) "0.35 경계에 epsilon 없음"은 더 이상 맞지 않는다. 지금은 모든 release(조각·실패·false trigger)에 I1을 검사하고 350 ms 비교에 `FLOAT_EPSILON`을 쓴다. "커버리지 하한 없음"은 PO 결정(E1-A ≥ 95%)으로 대체되며 구현은 U2b다. "두 번째 수정 라운드는 리뷰어 재검토를 하지 않음"은 이후 재리뷰가 수행되어 낡았다. 4번 본문의 옛 판정 순서는 위 "(재리뷰 정정)"이 우선한다.
- 알려진 한계(미해결, 이번 수정 범위 밖): ① 분할 경계가 다음 구간 안으로 넘어가면(speech_end > next_start) 그 분할이 어느 휴지에도 잡히지 않아 split False가 되는 경로가 있다. U4 전에 분류 규칙을 정해야 한다(이번 수정이 만든 회귀 아님). ② `observed`가 status ok를 요구해 STT 실패 뒤의 비분할이 미관측이 되고, 미관측 split은 표본에 들어가 fail이 과다 판정될 수 있다(보수적). ③ `official_share`는 항목 단위(any-repeat) 값이라 U2b의 커버리지 ≥ 95% 판정에 재사용하면 값이 부풀려진다. U2b에서 단위 기준 정의를 따로 둔다. ④ `negative_stream_units`가 모집단 밖 forced·merged까지 세어 pass를 None으로 만들 수 있다(보수적). ⑤ release 수준 I1 위반 건수의 집계 키가 없다(false trigger는 `reasons` 문자열만). ⑥ 60~150 ms 휴지의 "실제 분할" 테스트 입력은 VAD 최소 무음 512 ms보다 짧아 실제 VAD에서는 자연 발생하지 않는 합성 입력이며 판정 코드의 경계 동작만 검증한다.
- (좁힌 재검토 정정, 2026-12-25) ⓐ 위 "(최종 재리뷰 정정)"의 "구간 길이가 pad보다 짧은 정상 도달을 놓칠 수 있다"는 부정확하다. 정확히는 실제 preroll이 잘린 경우(스트림 시작 직후, `_finish` 직후 deque 초기화 뒤 512~736 ms 휴지 뒤의 onset, forced 분할 뒤 조각)에 `start_time + pad`가 실제 speech 시작보다 늦게 잡혀 정상 도달을 놓칠 수 있다(보수적). 편향 크기가 min_silence·pad(E1의 독립변인)에 따라 달라 U2b에서 baseline 대비 커버리지 비교에 차등 편향 위험이 있다. 완화(코드 수정 아님): 파일 선행 무음을 pad+1프레임 이상, 첫 구간 ≥ 250 ms로 둔다. 근본책은 release에 실제 onset을 기록하는 것(`vad.py`/`stream.py`, 승인 파일 밖 → U2b 후보). ⓑ 위 4번·"(재리뷰 정정)"의 판정 순서에서 코드는 음수 stream 단위를 official 0건(no_data)보다 먼저 검사한다(`pass_reason` negative_stream_units가 no_data보다 우선). 둘 다 pass None이라 판정 의미는 같다.
- 알려진 한계(미해결, PO 결정 필요): final release 선택(`run_realtime`/`match_outcomes`의 finals, `start_time < last_end`)과 `_overlap`/false trigger 판정이 pad 없이 `start_time`을 써서, 정답 끝 뒤에 시작한 release가 preroll 겹침만으로 final이 되면 미검출 항목이 status ok가 되어 `missed_or_lost`에서 빠진다(예: segs [(0,1.0),(1.1,2.1)], release (0,1.224,speech_end 1.0,1.512)와 (2.0,2.824,2.6,3.112), pad 0.224 → 항목 ok, `vad_wait_stream` 1.012). 같은 입력에서 다음 release의 pad 없는 start가 휴지를 split=True로 센다. 350 ms 판정에는 보수적 방향이다. 수정하면 `run_realtime` 경로의 `status_counts`가 바뀌어 "기존 status 의미 불변" 조건과 충돌한다. 의견이 갈렸다. Code Reviewer는 Minor·U2b 이월, Performance Engineer는 Major·한 줄 수정(`+ pad_seconds`). PO 결정 대기. 또 `_overlap`이 preroll·뒤쪽 pad만 겹친 release를 false trigger에서 빼 오탐이 적게 집계되는 비보수적 방향도 있다.
- (final release 선택 수정, 2026-12-25, PO 결정 선택지 1) 위 "알려진 한계(미해결, PO 결정 필요): final release 선택…" 문단은 PO 결정(2026-12-25)으로 수정 완료로 갱신한다(원문은 그대로 둔다). 문제: final 선택이 pad 없이 `start_time < last_end`로 판정해, 정답 끝 뒤에 시작한 release가 앞쪽 preroll(최대 pad 224 ms) 겹침만으로 final이 되면 미검출 항목이 status ok가 되어 `missed_or_lost`에서 빠졌다(Performance Engineer Major, Code Reviewer Minor로 의견이 갈렸고 PO가 수정 승인). 수정: `match_outcomes`의 `finals`에 `start_time + pad_seconds < last_end`를 추가했다(`pad_seconds`는 `run_realtime`이 전달, 기본 0.0). 기존 status 정의는 유지하고 잘못된 final 선택 로직만 고쳤다. `_overlap`과 split 판정(다음 release start 비교)에는 pad를 더하지 않았다. `_finish`가 preroll을 비워 실제 분할의 둘째 release는 preroll이 잘리므로, pad를 더하면 실제 분할을 놓쳐 false split이 낙관적으로 나오기 때문이다(현재 pad 없는 비교가 보수적).
  - status_counts 호환성: pad 0.0(기본값, isolated 경로·과거 호출)에서는 모든 값이 불변이다. `run_realtime` 경로(실효 pad 전달)에서만, 이전에 ok였던 일부 항목이 missed로 바뀔 수 있고 `status_counts`의 ok가 줄고 missed가 늘며, 350 ms 모집단(official.count)·`missed_or_lost`·`under_1s_*`·`outcome_latency`·`ok_intact`·`ok_covered`도 보수적 방향으로 움직인다. 저장소에 revision 2 실모델 결과 파일은 없으므로(Performance Engineer가 Grep으로 확인) revision은 2로 유지한다. 이 수정 이전의 개발 중 revision 2 출력과는 직접 비교하지 않는다. U1·pre-U1 보고서와도 비교 금지(위에 기록됨).
  - 고정 pad의 영향: preroll이 pad보다 짧게 잘린 정상 release(스트림 시작 직후, `_finish` 직후 deque 초기화 뒤 512~736 ms 휴지 뒤 onset, forced 분할 뒤 조각)는 `start_time + pad`가 실제 onset보다 늦게 잡힌다. 마지막 구간이 약 224 ms보다 짧고 preroll이 잘린 정상 release는 final에서 탈락해 missed가 될 수 있다. 방향은 보수적이며 missed로 집계되어 눈에 보인다. 은폐 방지용 진단 필드: outcome `final_rejected_by_pad`(pad 조건 없이는 final이 있었으나 적용 후 없어진 경우), integrity `finals_rejected_by_pad`(합계). 영향 크기는 측정하지 못했다 [미검증]. U2b 이후 실측 시 baseline과 후보에서 이 값이 다른지(차등 편향) 확인한다.
  - 제품 코드 변경 계획(이번에 수정하지 않음, 별도 승인 필요): 근본 해결은 VAD가 release에 실제 speech 시작 시각(`(start_index + len(preroll)) × FRAME_SECONDS`에 해당)을 기록하는 것이다. `Utterance`에 필드를 추가하고(`src/gamelingua/audio/vad.py`) release 메타를 전달하는 `src/gamelingua/integration/stream.py` 경로를 바꾼다. 그러면 pad 추정 없이 final 선택·`observed`·`segments_hit`를 정확히 판정할 수 있고 `finals_rejected_by_pad`는 불필요해진다. 범위: `Utterance` 필드 추가 + release 메타 전달 + 벤치마크 소비 + 테스트(SilenceGate/U3와 별개). 위험: 제품 경로 변경, 지연 영향은 없을 것으로 예상 [예상].
  - 남은 한계: `_overlap`이 preroll·뒤쪽 pad만 겹친 release를 false trigger에서 빼는 비보수적 방향은 미수정이다(이번 승인 범위는 final 선택만).
- (final 선택 추가 수정, 2026-12-25) 재리뷰(Code Reviewer, Performance Engineer가 독립적으로 같은 Major 지적): 후보 일부만 pad로 탈락하면 `max`가 이전 release를 final로 골라 항목이 조용히 `measurement_error`(`release_before_truth_unresolved`)로 바뀌고 실행 전체의 350 ms pass가 None이 되는데 `final_rejected_by_pad`는 False였다. `final_changed_by_pad`(outcome, pad 없이 고른 final과 pad 적용 후 final이 다름)와 integrity `finals_changed_by_pad`를 추가했다. `final_rejected_by_pad`는 전부 탈락한 경우이며 둘은 동시에 True가 될 수 없다. 또 forced 컷 뒤 이어지는 조각은 preroll이 정확히 0이므로(`vad.py` `_emit` 후 `_frames=[]`·`_start_index=index+1`), 직전 release가 forced이고 그 `end_time`이 이 release의 `start_time`과 같으면(`FLOAT_EPSILON` 이내) 이 release의 pad는 0.0이다(`match_outcomes`의 `pads`).
- (재리뷰 정정, 2026-12-25, 위 서술이 틀린 부분) ① "forced 분할 뒤 조각은 missed가 되며 보수적이고 눈에 보인다"는 부정확하다. 후보 일부가 탈락하면 final이 이전 조각으로 바뀌어 `measurement_error`가 되며, 이 경우는 `final_changed_by_pad`로 표시한다(forced 컷 뒤 조각 자체는 pad 0.0 처리로 탈락 대상이 아니다). ② status 변화가 ok→missed뿐이라는 서술은 불완전하다. measurement_error로 바뀌는 경로가 있고, 탈락한 release의 status가 stt_failed·empty·lost이면 항목 status가 missed가 되며 `fragment_failures`에 세어져 `with_fragment_failures`가 늘어난다. ③ pad는 E1 독립변인이 아니다(`VAD_EXPERIMENT_PLAN` §5에서 `vad_pad_ms` 200 고정). 위 "min_silence·pad(E1의 독립변인)" 서술을 정정한다. 차등 편향의 원인은 min_silence이며 preroll이 잘리는 휴지 구간이 수준마다 다르다(예: min_silence 500→512 ms 수준은 [512,736) ms, 200→224 ms 수준은 [224,448) ms 휴지 뒤). ④ 완화안 "첫 구간 ≥ 250 ms"는 대상이 틀렸다. 문제는 휴지 뒤 마지막 구간이므로 "휴지 뒤 마지막 구간을 300 ms 이상으로 설계"가 맞고, "긴 휴지 뒤"는 "eff를 갓 넘는 휴지 뒤"로 읽는다. ⑤ 탈락 조건 "마지막 구간 약 224 ms 이하"는 VAD onset 지연을 빼서 낙관적이다. 정확히는 `last_end − start_time ≤ pad`이다(start_time = onset − 실제 preroll).
- 알려진 한계(이 수정으로 남음): forced가 아닌 일반 분할의 둘째 release는 preroll이 0인데도 pad로 탈락할 수 있다(정답이 단일 구간인데 VAD가 내부 휴지에서 분할한 경우: segs [(0,1.7)], 둘째 release start 1.512 → final이 이전 조각으로 바뀌어 `final_changed_by_pad` True, 보수적 오탐). `discarded_short` 뒤는 release로 기록되지 않아 관측할 수 없다. "preroll이 잘렸을 수 있는" 모호 구간의 별도 집계는 근거가 추측이라 이번에 넣지 않았다. U2b에서는 arm별 항목 단위 paired 차이로 탈락·교체 수를 보고하고, 둘이 다르면 커버리지 비교를 inconclusive로 두며 표본은 빼지 않는다. 합성 테스트 입력 `U2A_FIN_SHORT`(둘째 release start 1.1이 첫 release의 release_stream_time 1.512보다 이름)는 VAD 규칙과 어긋나는 합성 입력이며 비교식만 검증한다.
- 제품 코드 변경 계획 보강(이번에 수정하지 않음, 별도 보고·승인 필요): 범위를 다음으로 확장한다. ① `Utterance`에 VAD가 판정한 실제 speech 시작 시각 필드 추가(`vad.py`) ② `stream.py`의 release_log(약 91행)에 onset 필드 추가 ③ isolated 경로 Utterance의 기본값 ④ 벤치마크의 final 선택·`_reaches`·`_overlap`·false trigger·split 판정에 같은 필드 적용(그러면 pad 추정과 `*_by_pad` 진단 불필요) ⑤ 이 onset은 정답 onset이 아니라 VAD가 판정한 값임을 명시 ⑥ `measurement_revision`을 올림 ⑦ 이것 없이는 `discarded_short` 경로가 해결되지 않음. 위험: 제품 경로 변경(지연 영향 없음 예상 [예상]).
- 검증 상태: [실측] `tests/test_benchmark.py` 390 passed (software-engineer 보고, run-20, 이후 편집 없음). 독립 재리뷰와 전체 일반 회귀는 이 시점에 아직 없다.
- (재검토 정정, 2026-12-25, Performance Engineer Major + Code Reviewer Minor) ① 위 "일반 분할의 둘째 release가 pad로 탈락하는 것은 보수적 오탐"은 틀렸다. 일반 분할에서 final이 이전 조각으로 교체되면 status ok·작은 양수 대기가 되어 350 ms 판정에 유리하게 작용할 수 있다(손추적 입력: 정답 [(0,1.01)], r0 start 0 end 0.704 speech_end 0.48, r1 start 0.992 end 1.4 speech_end 1.2, pad 0.224 → pad 적용 시 final r0, 대기 +0.014, `vad_end_early` True. pad 미적용 시 final r1, 대기 0.79. 합성 입력이며 실제 VAD 규칙과 다를 수 있음). 발생 조건은 VAD가 끝부분 speech를 512 ms 이상 놓치고 정답 끝이 r1 시작 뒤 약 96 ms 안인 경우이며 빈도는 [미검증]이다. eff(min_silence)에 따라 크기가 달라 E1 수준별 차등 편향이 가능하다. 같은 라운드에서 "preroll이 잘렸을 수 있는 구간의 집계는 근거가 추측"도 과하다. `start ≈ 직전 release의 speech_end + eff/1000`이면 `_finish`가 preroll을 비워 잘렸을 수 있다는 지표는 기존 필드로 계산할 수 있으나, `discarded_short` 경로 때문에 필요조건일 뿐이며 이번에 구현하지 않는다.
- (재검토 수정, 2026-12-25) 표본 제외가 아니라 판정 보류와 노출이다. `final_changed_by_pad`가 True인 단위가 하나라도 있으면 350 ms `pass`는 None이고 `pass_reason`은 "final_changed_by_pad"다. `pass_reason` 우선순위: gate_invalid > final_changed_by_pad > negative_stream_units > no_data > target_missed > no_non_early > target_met. `judgment.vad_wait_stream`에 `final_changed_units`를 추가했고 보고서는 pass None일 때 이를 출력한다. 표본은 모집단에 그대로 남고 official·non_early 카운트·평균은 기존대로 보고한다. 이전에 "목표 미달"로 나오던 입력이 final 교체가 있으면 "판정 불가"로 바뀔 수 있으며, 측정 판정 불가와 목표 미달을 구분하는 원칙과 일치한다. 호환성: pass 값이 바뀔 수 있는 revision 2 내부 변경이다.
- (재검토 일관성 수정, 2026-12-25) forced 이어붙임 pad 0(`match_outcomes`의 release별 `pad_by_release`, 직전 release가 forced이고 end_time≈start_time)을 final 선택뿐 아니라 `_segments_hit`와 `observed`(`_pause_gaps`의 `_reaches`)에도 같은 release별 pad로 적용했다(Code Reviewer Minor). `segments_hit`·`ok_covered`·`observed`의 과소 집계 한 경로가 해소됐다. 위 "(재리뷰 정정) ①"의 "forced 컷 뒤 조각은 탈락 대상이 아니다"는 이 규칙의 범위(final 선택·`segments_hit`·`observed`에 적용, `_overlap`·split 판정에는 적용 안 함)로 읽는다.
- 남은 한계(재검토): `final_changed_by_pad`가 켜진 단위의 이전 조각은 `stt_input_truncated`가 True라 `ok_covered`에서 이미 제외된다(정의상). 일반(비forced) 분할의 둘째 release가 preroll 0인데 pad로 탈락·교체되는 한계는 남지만, 이제 pass None으로 보류·노출되고 표본은 제외하지 않는다. 단위별 반사실 값(pad 미적용 final의 start·release·`vad_wait_stream`)은 저장하지 않아 U2b의 arm별 paired 비교를 하려면 추가가 필요하다(Performance Engineer). 반복되는 경계 조건들로 제품 코드 변경 계획(VAD의 실제 onset 기록)의 필요성이 더 분명해졌다.
- 검증 상태(재검토 후): [실측] `tests/test_benchmark.py` 406 passed (software-engineer 보고, run-22, 이후 편집 없음). 독립 재검토 후속과 전체 일반 회귀는 이 시점에 아직 없다.
- (규칙 변경, 2026-12-25) 위 "`final_changed_by_pad`가 True인 단위가 하나라도 있으면 `pass`는 None"은 "항상 None"이 아니다. `final_changed_units` > 0이어도 `negative_stream_units`가 0이고 official 평균 또는 non_early 평균이 0.35초(+`FLOAT_EPSILON`)를 넘으면 `pass` False, `pass_reason` "target_missed"다(교체 단위의 대기는 pad 때문에 실제보다 작게 잡혀 평균이 커지기만 하므로 미달은 확정). 그 밖에는 None, "final_changed_by_pad"(통과는 확정할 수 없음). 우선순위: gate_invalid > [changed 분기] > negative_stream_units > no_data > target_missed > no_non_early > target_met. 보고서는 모든 판정에서 `finals_rejected_by_pad`도 출력한다(과거 summary에는 None).
- (재검토 정정, 2026-12-25, 코드로 확인된 오류) ① 위 "발생 조건: 정답 끝이 r1 시작 뒤 약 96 ms 안"은 틀렸다. 코드 조건은 `last_end − r1.start_time ≤ pad`(pad 224 ms, `match_outcomes`의 finals 판정)다. ② 위 "교체 단위의 이전 조각은 `stt_input_truncated`가 정의상 True라 `ok_covered`에서 제외"는 틀렸다. 합성 기하(둘째 release가 첫 release 종료 전에 시작; 예 segs [(0,1.0)], r0=rel(0,0.97,0.95,1.0), r1=rel(0.98,1.3,1.2,1.7), pad 0.224)에서는 `stt_end_offset`이 허용오차(0.042) 안이라 `ok_covered`가 True일 수 있다. 실제 VAD 순서에서는 truncated 또는 measurement_error로 제외될 것으로 [추론]하나, release가 블록 단위로 기록되어 r1 시작이 같은 블록 안일 수 있어 단정하지 않는다. ③ 위 "고정 pad의 영향"의 "방향은 보수적이며 missed로 집계되어 눈에 보인다"는 "커버리지에는 보수적이나 350 ms 판정에는 유리하게 작용할 수 있다"로 정정한다. 전부 탈락해 missed가 되면 그 단위가 지연 표본에서 빠진다(예: 입력 `U2A_FIN_UNDETECTED`는 pad 없이 대기 1.012로 목표 미달인데, pad로 탈락하면 표본에서 빠져 target_met이 될 수 있다). 미검출은 커버리지 규칙(U2b)이 다뤄야 하며 이번에 `pass`를 None으로 하지는 않는다.
- 알려진 한계(추가): `pass`가 None이 되는 단위 1건만으로 arm 전체가 None이 될 수 있다(p=1%, N=300이면 약 95% [예상], 1−0.99^300 계산). U2b는 pad 미적용 final(start·release·status·`vad_wait_stream`)을 단위별로 저장하고 두 평균을 함께 보고해야 한다. 테스트 주석 "실제 VAD는 r1이 r0 release 전에 시작할 수 없다"는 근거가 약하다(release는 블록 끝에 기록되어 같은 블록 안일 수 있음).
- 검증 상태(최신): [실측] `tests/test_benchmark.py` 416 passed (software-engineer 보고, run-24, 이후 편집 없음). 마지막 좁은 재검토와 전체 일반 회귀는 이 시점에 아직 없다.
- (마지막 재검토 정정: 되돌림, 2026-12-25) 바로 위 "(규칙 변경)"의 "`final_changed_units` > 0이어도 평균이 0.35초를 넘으면 False/target_missed 확정"은 되돌렸다(Performance Engineer 확인). 현재 규칙: `final_changed_units` > 0이면 항상 `pass` None, `pass_reason` "final_changed_by_pad"이며 목표 미달도 확정하지 않는다(`_judgment`의 changed 분기). 이유: 교체 단위는 pad 적용 여부로 표본 포함이 달라진다. 반례 A: segs [(0,1.01)], r0=rel(0,0.704,0.48,1.024), r1=rel(0.992,1.31,1.01,1.31), 비교 단위 대기 0.36. pad 적용 시 교체 단위는 대기 0.014로 early라 non_early(0.36)에서 빠져 mean > 목표지만, pad 미적용이면 final r1 대기 0.30·early 아님으로 두 평균 0.33 → target_met. 반례 B: 같은 입력에서 r0만 status empty이면 교체 단위가 official에서도 빠진다(합성 입력이며 r1 release가 speech_end 직후라 실제 VAD가 만들 수 없음 [추론]). 우선순위는 gate_invalid > final_changed_by_pad > negative_stream_units > no_data > target_missed > no_non_early > target_met로 유지한다. 호환성 서술(이전에 target_missed이던 입력이 교체 단위가 있으면 None이 될 수 있음)은 유지한다. 해법은 U2b에서 단위별 pad 미적용 final(status·대기·early)을 저장하고 관측값 판정과 대체값 판정이 모두 False일 때만 False로 확정하는 것이다(구현 안 함). 보고서는 과거 revision-2 judgment dict(`final_changed_units` 없음)에서도 undecidable 줄이 KeyError 없이 출력된다. 한계: population 줄의 일부 키는 여전히 직접 접근한다.
- 검증 상태(되돌린 뒤): [실측] 전체 일반 회귀 721 passed·20 skipped는 되돌리기 전(run-25) 값이며 되돌린 뒤 값이 아니다. `tests/test_benchmark.py` 419 passed (software-engineer 보고, run-27, 이후 편집 없음). 되돌린 뒤 전체 회귀는 아직 없다.
- 알려진 한계(미해결, 이번 범위 밖): `wer_non_inferior`는 baseline·candidate의 `unique_reference_words`가 같은지 비교하지 않고 `min_words`도 baseline에만 적용한다. gate_invalid일 때 over 플래그가 신뢰 불가 데이터 기준으로 출력된다("untrusted" 라벨 미구현). `official_share`의 any-repeat 경고가 보고서 라벨에는 없고 문서에만 있다. `_reaches`는 status ok를 요구해 A단계(VAD 단독) 커버리지에 그대로 쓸 수 없다. Performance Engineer 권고: U2b 커버리지는 VAD 탐지(실제 onset 기준)와 STT 입력 포함(preroll 오디오 포함) 두 지표로 나눈다.

### 미정 (측정·비교 후 기록 예정)
- 상업 배포용 번역 모델 (M2M100 등, `sentencepiece` 추가 여부). 프로토타입용 모델은 결정 18에서 선정 완료
- VAD 임계값·무음 시간 최종값 (실제 게임 음성 샘플로 튜닝)
- Whisper 모델 크기 최종 선택 (WER·지연 측정 후; 현재 기본값은 결정 10)
