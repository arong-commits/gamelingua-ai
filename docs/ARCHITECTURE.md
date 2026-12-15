# GameLingua AI 시스템 아키텍처 설계서

- 문서 버전: v0.1 (초안)
- 작성일: 2026-12-02
- 참고 문서: `CLAUDE.md`, `docs/SRS.md`

> 이 문서의 성능 수치는 모두 **개발 목표**이며 검증된 결과가 아니다.
> MVP는 **영어 → 한국어** 번역만 구현한다. (일본어·중국어는 이후 단계)

---

## 0. 설계 원칙

| 원칙 | 설명 |
|---|---|
| 단순함 | 클래스 + `threading` + `queue.Queue`만 사용한다. asyncio, 멀티프로세스, 복잡한 디자인 패턴은 MVP에서 사용하지 않는다. |
| 독립성 | 게임 메모리 접근, 프로세스 후킹, DLL 주입, 화면 캡처를 하지 않는다. OS 오디오 출력(WASAPI loopback)만 사용한다. |
| 로컬 처리 | 모든 AI 추론은 로컬에서 실행한다. 유료 API를 사용하지 않는다. |
| UI 비블로킹 | 무거운 작업(STT, 번역)은 작업 스레드에서 실행하고, UI 스레드는 화면 갱신만 한다. |
| 메모리 상한 | 모든 큐와 버퍼에 최대 크기를 둔다. 가득 차면 **오래된 데이터를 버린다.** (실시간 자막은 최신 내용이 더 중요) |

---

## 1. 전체 시스템 아키텍처

```mermaid
flowchart LR
    subgraph OS["Windows"]
        GAME["VALORANT<br/>(접근하지 않음)"]
        SPK["기본 출력 장치<br/>(게임 소리 + 보이스챗)"]
        GAME -.소리 출력.-> SPK
    end

    subgraph APP["GameLingua AI (독립 프로세스)"]
        direction LR
        CAP["CaptureThread<br/>audio/capture.py"]
        VAD["VadThread<br/>audio/vad.py"]
        STT["SttThread<br/>stt/recognizer.py"]
        TR["TranslateThread<br/>translation/translator.py"]
        UI["Main(UI) Thread<br/>overlay/window.py"]

        CAP -- "audio_queue<br/>(오디오 청크)" --> VAD
        VAD -- "speech_queue<br/>(음성 구간)" --> STT
        STT -- "text_queue<br/>(영어 텍스트)" --> TR
        TR -- "Qt Signal<br/>(한국어 자막)" --> UI
    end

    SPK -- "WASAPI loopback" --> CAP
    LOG[("logs/latency.csv")]
    STT -.시간 기록.-> LOG
    TR -.시간 기록.-> LOG
```

- 게임과 프로그램은 **소리 출력 장치를 통해서만** 연결된다. 게임 프로세스와 직접 통신하지 않는다.
- 각 단계는 별도 스레드이며, 단계 사이는 **크기 제한이 있는 Queue**로 연결한다.
- 마지막 단계(번역 → UI)만 Qt Signal을 사용한다. Qt 위젯은 메인 스레드에서만 수정해야 하기 때문이다.

---

## 2. 기능별 모듈 구성 및 책임

| 모듈 | 파일 | 책임 | 관련 FR |
|---|---|---|---|
| 오디오 캡처 | `audio/capture.py` | WASAPI loopback으로 시스템 출력 오디오를 읽어 청크 단위로 전달 | FR-01 |
| 전처리 | `audio/preprocess.py` | 스테레오 → 모노, 리샘플링(→16kHz), float32 변환 | FR-02 |
| 음성 구간 검출 | `audio/vad.py` | 청크가 음성인지 판정하고, 음성 시작~끝을 하나의 구간으로 묶음 | FR-03 |
| 음성인식 | `stt/recognizer.py` | faster-whisper로 음성 구간 → 영어 텍스트 (`language="en"` 고정) | FR-04 |
| 번역 | `translation/translator.py` | 로컬 모델로 영어 → 한국어 번역 | FR-06 |
| 오버레이 | `overlay/window.py` | 투명·항상 위·클릭 통과 창에 자막 표시 | FR-07, FR-09 |
| 자막 관리 | `overlay/subtitle_buffer.py` | 최대 2줄 유지, 5초 후 삭제 (UI와 분리된 순수 로직) | FR-08 |
| 파이프라인 | `pipeline.py` | 큐·스레드 생성, 시작/종료 관리 | FR-09 |
| 설정 | `config.py` | 모델 크기, 큐 크기, 자막 시간 등 상수 관리 | - |
| 성능 측정 | `utils/latency.py` | 단계별 타임스탬프 기록, CSV 저장 | FR-13 |
| 진입점 | `main.py` | QApplication 생성, 파이프라인 시작 | - |

### 모듈 간 공통 데이터 형식

각 큐에는 간단한 `dataclass`를 넣는다. (딕셔너리보다 필드 이름이 명확하고 오타를 줄일 수 있음)

```python
@dataclass
class SpeechSegment:
    audio: np.ndarray      # 16kHz mono float32
    start_time: float      # 음성 시작 시각 (time.perf_counter)
    end_time: float        # 음성 종료 시각 → 지연시간 측정 기준점
    # (DAY 7 정정) 설계 초안이다. 실제 코드(`audio/vad.py`, `integration/stream.py`)의 시각은
    # time.perf_counter가 아니라 오디오 스트림 위치(초)이다. 지연 기준점은 `end_time`이 아니라
    # `speech_end_time`(패딩 제외, 스트림 위치)이며, VAD 해제 시점은 `Utterance.release_stream_time`이다.
    # 벤치마크 v2는 실제 음성 종료를 VAD가 아닌 정답 경계에서 얻는다 (DECISIONS 42).

@dataclass
class Transcript:
    text: str              # 인식된 영어 문장
    language: str          # "en"
    end_time: float        # SpeechSegment.end_time 그대로 전달

@dataclass
class Subtitle:
    source_text: str       # 원문
    translated_text: str   # 한국어 번역
    end_time: float
```

---

## 3. 모듈 간 데이터 흐름

```mermaid
sequenceDiagram
    participant C as Capture
    participant V as VAD
    participant S as STT
    participant T as Translate
    participant U as Overlay(UI)

    loop 약 30ms마다
        C->>V: 오디오 청크 (audio_queue)
    end
    Note over V: 음성 시작 감지 → 청크 누적<br/>무음 0.5초 지속 → 구간 종료
    V->>S: SpeechSegment (speech_queue)
    Note over S: faster-whisper 추론
    S->>T: Transcript (text_queue)
    Note over T: 영어 → 한국어
    T->>U: Subtitle (Qt Signal)
    Note over U: 화면 표시, 5초 후 삭제
```

### 단계별 데이터 변화

| 단계 | 입력 | 출력 | 예상 크기 |
|---|---|---|---|
| Capture | 장치 오디오 (예: 48kHz 스테레오) | 청크 `np.ndarray` | 30ms 단위 |
| Preprocess | 48kHz 스테레오 | 16kHz 모노 float32 | 30ms ≈ 480 샘플 |
| VAD | 청크 연속 | `SpeechSegment` | 보통 1~5초, 최대 10초 |
| STT | `SpeechSegment` | `Transcript` | 한 문장 |
| Translate | `Transcript` | `Subtitle` | 한 문장 |

### 지연시간 측정 기준

`SpeechSegment.end_time`(음성 종료 시점)부터 UI에 표시된 시점까지를 측정한다. (SRS NFR-01, 목표 1초 이내)

**(DAY 7 갱신) 벤치마크 측정 v2 정의** (`src/gamelingua/benchmark/run.py`, `measurement_version: 2`, DECISIONS 42)
- `end_to_result` = 결과 준비 시각 − 실제 음성 종료. 실제 음성 종료는 VAD 출력이 아니라 정답 경계(manifest `segments` 또는 깨끗한 원본의 에너지 경계)에서 얻는다
- **overlay 출력 시각은 포함하지 않는다.** 위 목표 정의(UI 표시까지)보다 짧은 값이며, overlay 출력 계측은 미구현이다. 보고서와 `latency_definition`에 이 점을 명시한다
- VAD 대기는 3가지로 나눈다. `vad_wait_stream`(계산 미포함, 스트림 위치 기준), `vad_wait_wall`(perf_counter 기준 release 시각), `vad_wait_vad_judged`(VAD가 판정한 종료 기준)
- 시각은 스트림 위치(초)와 perf_counter를 구분한다. 이상적 재생 시계는 t0 + 스트림 초
- v1 결과(과거 DEVLOG 수치)와 직접 비교하지 않는다

---

## 4. Python 프로젝트 폴더 구조

```
gamelingua-ai/
├── CLAUDE.md
├── README.md
├── requirements.txt            # 실행 의존성 (구현 단계에서 작성)
├── docs/
│   ├── SRS.md
│   ├── ARCHITECTURE.md
│   ├── DECISIONS.md            # 기술 의사결정 기록
│   └── DEVLOG.md               # 개발·문제 해결 기록
├── src/
│   └── gamelingua/
│       ├── __init__.py
│       ├── main.py             # 진입점
│       ├── config.py           # 설정 상수
│       ├── pipeline.py         # 스레드/큐 생성 및 종료
│       ├── models.py           # SpeechSegment, Transcript, Subtitle
│       ├── audio/
│       │   ├── capture.py
│       │   ├── preprocess.py
│       │   └── vad.py
│       ├── stt/
│       │   └── recognizer.py
│       ├── translation/
│       │   └── translator.py
│       ├── overlay/
│       │   ├── window.py
│       │   └── subtitle_buffer.py
│       └── utils/
│           ├── latency.py
│           └── queue_utils.py  # BoundedQueue (drop-oldest, 삭제 횟수 기록)
├── tests/
│   ├── test_preprocess.py
│   ├── test_vad.py
│   ├── test_subtitle_buffer.py
│   ├── test_queue_utils.py
│   ├── test_translator.py
│   └── samples/                # 짧은 테스트용 WAV (저작권 문제 없는 직접 녹음)
├── models/                     # 다운로드한 AI 모델 (git 제외)
└── logs/                       # 지연시간 로그 (git 제외)
```

- `src/` 레이아웃: 테스트가 설치된 패키지를 import하도록 해서 경로 문제를 줄인다.
- `models/`, `logs/`, `.env`는 `.gitignore`에 추가한다. (모델 파일은 용량이 크고, 로그는 개인 환경 정보)

---

## 5. Queue 기반 데이터 전달 방식

### 5.1 왜 Queue인가

- `queue.Queue`는 Python 표준 라이브러리이며 **스레드 안전(thread-safe)** 하다. 여러 스레드가 동시에 넣고 빼도 데이터가 깨지지 않는다.
- 생산자(앞 단계)와 소비자(뒤 단계)의 속도가 달라도 큐가 완충 역할을 한다.

### 5.2 큐 구성과 크기 제한

| 큐 | 생산자 → 소비자 | 최대 크기 (`maxsize`) | 가득 찼을 때 |
|---|---|---|---|
| `audio_queue` | Capture → VAD | 100 (≈3초) | 가장 오래된 청크 삭제 |
| `speech_queue` | VAD → STT | 3 | 가장 오래된 구간 삭제 |
| `text_queue` | STT → Translate | 5 | 가장 오래된 문장 삭제 |

### 5.3 오디오 버퍼 무한 증가 방지

1. **모든 큐에 `maxsize` 지정** — 무제한 큐(`Queue()`)는 사용하지 않는다.
2. **드롭 정책 (drop-oldest)** — 큐가 가득 차면 가장 오래된 항목을 버리고 새 항목을 넣는다. 늦게 나온 자막은 의미가 없기 때문이다.
3. **VAD 구간 최대 길이** — 음성이 10초 이상 이어지면 강제로 구간을 끊어 전달한다. (계속 말하거나 배경음이 음성으로 판정될 때 대비)
4. **드롭 횟수 기록** — 버린 개수를 로그에 남겨 STT가 처리 속도를 따라가지 못하는지 확인한다. (아래 5.4 참고)

### 5.4 데이터 삭제 시 음성 손실 가능성과 기록 방안

| 큐 | 삭제되면 | 손실 영향 |
|---|---|---|
| `audio_queue` | 약 30ms 오디오 조각이 사라짐 | 단어 일부가 끊겨 인식 오류 가능 (VAD가 처리를 못 따라갈 때만 발생) |
| `speech_queue` | **한 문장 전체**가 사라짐 | 해당 발화의 자막이 표시되지 않음 (가장 영향이 큼) |
| `text_queue` | 인식된 문장 하나가 번역되지 않음 | 해당 자막 누락 |

**기록 방안** (`utils/queue_utils.py`의 `BoundedQueue`가 담당)
- 큐마다 `dropped_count`(누적 삭제 횟수)를 가진다.
- 삭제가 일어날 때마다 `logging.warning`으로 큐 이름과 누적 횟수를 남긴다. (매번 남기면 로그가 폭증하므로 첫 삭제와 이후 10회마다 기록)
- 종료 시 큐별 총 삭제 횟수를 `logging.info`로 요약한다.
- 삭제가 반복되면 STT 모델을 작게 하거나 `speech_queue` 크기를 늘리는 등 대응 기준으로 사용한다. (측정 후 결정)
- 음성 손실을 완전히 막는 것은 목표가 아니다. 실시간 자막은 **지연된 자막보다 최신 자막이 우선**이라는 정책을 `docs/DECISIONS.md`에 기록한다.

```python
def put_drop_oldest(q: queue.Queue, item) -> bool:
    """큐가 가득 차면 가장 오래된 항목을 버리고 넣는다. 버렸으면 True."""
    dropped = False
    while True:
        try:
            q.put_nowait(item)
            return dropped
        except queue.Full:
            try:
                q.get_nowait()
                dropped = True
            except queue.Empty:
                pass
```

---

## 6. 스레드 및 비동기 처리 설계

### 6.1 스레드 구성

| 스레드 | 역할 | 블로킹 작업 | 비고 |
|---|---|---|---|
| Main (UI) | Qt 이벤트 루프, 오버레이 갱신, 타이머 | 없음 (반드시) | Qt 위젯은 이 스레드에서만 수정 |
| CaptureThread | WASAPI 읽기 + 전처리 | 장치 읽기 | 가장 가벼워야 함, 데이터 유실 방지 |
| VadThread | 음성 판정, 구간 묶기 | 없음 (빠름) | |
| SttThread | faster-whisper 추론 | 추론 (가장 무거움) | 모델은 스레드 안에서 1회 로드 |
| TranslateThread | 번역 추론 | 추론 | 모델은 스레드 안에서 1회 로드 |

- 모두 `threading.Thread(daemon=True)`로 생성한다.
- **asyncio를 사용하지 않는 이유**: 작업 대부분이 C/CUDA 라이브러리 내부 추론이라 async의 이점이 적고, 초급 개발자에게 디버깅이 어렵다.
- **GIL 영향**: faster-whisper(CTranslate2)와 번역 모델 추론은 C++ 내부에서 GIL을 해제하므로 스레드로도 병렬 효과가 있다. (구현 후 CPU 사용률로 확인 필요)

### 6.2 UI 블로킹 방지

```mermaid
flowchart LR
    TR["TranslateThread"] -- "signal.emit(subtitle)" --> SIG["SubtitleBridge(QObject)<br/>Signal"]
    SIG -- "QueuedConnection<br/>(자동)" --> SLOT["OverlayWindow.add_subtitle()<br/>메인 스레드에서 실행"]
    TIMER["QTimer (500ms)"] --> EXP["subtitle_buffer.remove_expired()"]
```

- 작업 스레드는 **UI 위젯을 직접 수정하지 않는다.** `Signal.emit()`만 호출한다.
- Qt가 다른 스레드에서 온 Signal을 메인 스레드 이벤트 큐에 넣어 안전하게 실행한다.
- 자막 만료(5초)는 `QTimer`로 주기적으로 확인한다. `time.sleep()`은 UI 스레드에서 사용하지 않는다.
- 모델 로딩(수 초 소요)도 작업 스레드에서 수행하고, 로딩 중에는 오버레이에 "모델 로딩 중" 상태를 표시한다.

### 6.3 오버레이 창 설정 (FPS 영향 최소화)

| 설정 | 목적 |
|---|---|
| `Qt.FramelessWindowHint` | 테두리 제거 |
| `Qt.WindowStaysOnTopHint` | 항상 위 |
| `Qt.Tool` | 작업 표시줄에 표시 안 함 |
| `Qt.WindowTransparentForInput` | 클릭 통과 (게임 조작 방해 방지) |
| `WA_TranslucentBackground` | 투명 배경 |
| `WA_ShowWithoutActivating` | 포커스를 빼앗지 않음 |

- 자막이 바뀔 때만 다시 그린다. 애니메이션·주기적 전체 리페인트를 하지 않는다.

---

## 7. 예외 처리 및 프로그램 종료 방식

### 7.1 예외 처리 원칙

| 상황 | 처리 |
|---|---|
| 한 구간의 STT/번역 실패 | 해당 항목만 건너뛰고 로그 기록, 스레드는 계속 실행 |
| 오디오 장치 변경/연결 끊김 | 로그 기록 후 1초 간격으로 재연결 시도 (최대 N회) |
| 모델 로드 실패 (파일 없음, GPU 메모리 부족) | 오버레이에 오류 표시 → CPU·작은 모델로 대체 시도 또는 종료 |
| 예상하지 못한 예외 | 스레드 루프 최상단에서 `except Exception`으로 잡아 `logging.exception()` 기록 |

```python
def run(self):
    while not self.stop_event.is_set():
        try:
            item = self.in_queue.get(timeout=0.2)
        except queue.Empty:
            continue                      # 종료 신호를 주기적으로 확인하기 위함
        try:
            result = self.process(item)
            put_drop_oldest(self.out_queue, result)
        except Exception:
            logging.exception("STT failed")  # 한 건 실패로 전체가 멈추지 않음
```

- 로깅은 표준 `logging` 모듈을 사용하고 `print()`는 사용하지 않는다.
- 로그에 음성 원문 전체를 기본 기록하지 않는다. (개인정보 보호, SRS NFR-06)

### 7.2 프로그램 종료 순서

공유 `threading.Event` 하나(`stop_event`)로 모든 스레드에 종료를 알린다.

```mermaid
flowchart TD
    A["사용자 종료 (트레이 메뉴/단축키)"] --> B["stop_event.set()"]
    B --> C["CaptureThread: 장치 닫기"]
    C --> D["각 스레드: get(timeout) 후 루프 탈출"]
    D --> E["pipeline.stop(): thread.join(timeout=2)"]
    E --> F["QApplication.quit()"]
```

- 모든 `queue.get()`에 `timeout`을 둬서 스레드가 영원히 대기하지 않게 한다.
- `join(timeout=2)` 후에도 남은 스레드는 `daemon=True`라서 프로세스 종료 시 함께 정리된다.
- 종료 후 프로세스가 남지 않는지 작업 관리자로 확인한다. (SRS FR-09 검증 기준)

---

## 8. 모듈별 테스트 전략

| 모듈 | 테스트 방식 | 테스트 내용 | 환경 |
|---|---|---|---|
| `preprocess` | pytest 단위 | 48kHz 스테레오 → 16kHz 모노, dtype/길이 확인 | 모든 OS |
| `vad` | pytest 단위 | 무음 배열 → 구간 0개, 샘플 음성 → 1개 이상, 10초 초과 시 분할 | 모든 OS |
| `queue_utils` | pytest 단위 | 가득 찬 큐에 넣으면 가장 오래된 항목 삭제 | 모든 OS |
| `subtitle_buffer` | pytest 단위 | 최대 2줄 유지, 5초 경과 후 삭제 (현재 시간을 인자로 받아 테스트) | 모든 OS |
| `recognizer` | pytest 통합 (느림 표시) | 샘플 WAV → 비어 있지 않은 영어 텍스트 | 모델 필요 |
| `translator` | pytest 통합 (느림 표시) | 고정 영어 문장 → 한글이 포함된 결과 | 모델 필요 |
| `capture` | 수동 | 재생 중인 소리를 WAV로 저장 후 확인 | Windows |
| `overlay/window` | 수동 | 게임 위 표시, 클릭 통과, 포커스 유지 | Windows |
| 전체 파이프라인 | 수동 + 로그 | 30분 연속 실행, 지연 로그 확인 | Windows |

- **테스트하기 쉬운 구조**: 시간·오디오 장치·모델에 의존하는 부분을 함수 인자로 받게 하여, 단위 테스트에서 가짜 값(배열, 고정 시간)을 넣을 수 있게 한다.
- 모델이 필요한 테스트는 `@pytest.mark.slow`로 표시해 평소에는 빠른 테스트만 실행한다.
- 수동 테스트 결과는 `docs/DEVLOG.md`에 기록한다. Linux에서 확인할 수 없는 기능은 "미검증"으로 표시한다.

---

## 9. 성능 측정 및 최적화 방안

### 9.1 측정 항목 (모두 개발 목표)

| 항목 | 측정 방법 | 목표 |
|---|---|---|
| 지연시간 (DAY 7 갱신: `utils/latency.py`는 미구현, 현재는 `benchmark/run.py` 측정 v2) | `utils/latency.py`가 단계별 시각을 `logs/latency.csv`에 기록, 20회 이상 평균·최대 | 음성 종료 후 1초 이내 |
| FPS 감소율 | 동일 장면(사격장)에서 프로그램 ON/OFF 각 3회, 게임 내 FPS 표시 또는 PresentMon | 3% 이내 |
| WER | 정답 텍스트가 있는 영어 샘플로 계산 | 15% 이하 |
| 자원 사용 | 작업 관리자 / `psutil`로 CPU·RAM, `nvidia-smi`로 VRAM | 측정 후 기준 수립 |
| 큐 드롭 수 | 큐별 드롭 카운터 로그 | 0에 가까울수록 좋음 |

### 9.2 최적화 방안 (측정 후 필요한 것만 적용)

| 방안 | 효과 | 적용 시점 |
|---|---|---|
| VAD로 무음 제거 | STT 호출 횟수 감소 → CPU/GPU 부하 감소 | MVP |
| faster-whisper `compute_type="int8_float16"`(GPU) / `"int8"`(CPU) | 메모리·속도 개선 (양자화) | MVP |
| 작은 모델부터 시작 (`base.en` → `small.en`) | 지연 vs 정확도 비교 후 선택 | MVP |
| `language="en"` 고정 | 언어 감지 시간 생략 (MVP는 영어만) | MVP |
| `beam_size=1` (greedy) | 추론 시간 단축, 정확도 약간 감소 | 측정 후 |
| 모델 1회 로드 후 재사용 | 매 요청 로딩 시간 제거 | MVP |
| STT/번역 스레드 우선순위 낮춤 | 게임에 CPU 양보 | 측정 후 |
| ONNX 변환, 추가 양자화 | 번역 모델 속도 개선 | MVP 이후 |

- 모든 최적화는 **적용 전후 측정값을 `docs/DEVLOG.md`에 기록**하고, 채택 이유를 `docs/DECISIONS.md`에 남긴다.

---

## 10. 기술적 위험 요소 및 대응 방안

| # | 위험 | 영향 | 대응 방안 |
|---|---|---|---|
| R1 | **게임 효과음과 보이스챗 음성이 섞임** (loopback은 전체 출력을 한 번에 캡처) | 총소리·발소리가 음성으로 오인, 인식 정확도 저하 | ① MVP: VAD 임계값 조정 + Whisper `no_speech_prob`·빈 결과 필터링 ② 사용자 안내: 보이스챗을 **별도 출력 장치**(가상 오디오 케이블 등)로 보내면 그 장치만 캡처 가능 → 설정에서 캡처 장치 선택 지원 ③ 이후: 프로세스별 오디오 캡처(Windows 10 2004+ Process Loopback API) 검토 — 단, 게임 프로세스가 아닌 **보이스챗 오디오 출력만** 대상으로 하는지 안티치트 정책 확인 후 결정 |
| R2 | 여러 명이 동시에 말함 | 문장이 섞여 인식 품질 저하 | MVP에서는 지원하지 않음을 명시 (화자 분리는 범위 밖) |
| R3 | 안티치트(Vanguard)와 충돌 | 계정 제재 위험 | 메모리 접근·후킹·DLL 주입 금지, 일반 창(Qt 오버레이)만 사용. 독점 전체화면 미지원 명시 |
| R4 | 독점 전체화면에서 오버레이 미표시 | 자막이 보이지 않음 | 창 모드 전체화면(Borderless) 사용 안내 |
| R5 | GPU 공유로 FPS 감소 | NFR-02 목표 미달 | 작은 모델·int8, 측정 후 STT를 CPU로 옮기는 옵션 비교 |
| R6 | STT 처리 속도 < 음성 유입 속도 | 큐 적체, 지연 증가 | 크기 제한 큐 + drop-oldest, 드롭 수 모니터링 |
| R7 | Whisper 환각(무음·잡음에서 엉뚱한 문장 생성) | 잘못된 자막 표시 | VAD 통과 구간만 인식, `no_speech_prob`·반복 문장 필터 |
| R8 | 게임 용어·은어 오인식 (요원명, 콜아웃) | 번역 품질 저하 | MVP 이후 게임 용어 사전(FR-12), Whisper `initial_prompt`에 용어 제공 검토 |
| R9 | 로컬 번역 모델 품질·속도 불확실 | 지연·정확도 목표 미달 | 후보 모델 2~3개를 같은 문장으로 비교 후 `docs/DECISIONS.md`에 기록 |
| R10 | 개발 환경(Linux)에서 Windows 기능 검증 불가 | 미검증 기능 발생 | 플랫폼 독립 로직을 분리해 단위 테스트, Windows 기능은 수동 테스트 후 기록 |

---

## 변경 이력

| 버전 | 날짜 | 내용 |
|---|---|---|
| v0.1 | 2026-12-02 | 초안 작성 |
| v0.2 | 2026-12-02 | FR-05 MVP 제외 반영, 큐 삭제 시 음성 손실·삭제 횟수 기록 방안(5.4) 추가 |
| (DAY 7) | 2026-12-15 | 지연시간 측정 기준에 측정 v2 정의 추가, SpeechSegment 시각 주석 정정, `utils/latency.py` 미구현 표시 (DECISIONS 42) |
