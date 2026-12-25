# DAY 6 VAD 지연 최적화 실험 계획

> 상태: 계획 문서. 구현·데이터 생성·실행은 승인되지 않음 (2026-12-14). TTS 결과만으로 실제 게임 성능이나 기본 설정 변경을 결정하지 않는다.
>
> (DAY 7 갱신, 2026-12-15) 1단계(측정 편향 수정, 측정 v2) 구현·테스트 완료. 데이터 생성, 기준값 측정, E1 실행은 미승인. 아래 §2~§12에 진행 상태를 덧붙였다. 결과 수치는 여전히 없다.

이 실험의 결과 수치는 없다(기존 기록·사용자 제공·[예상] 값만 있음). 근거는 `docs/RESEARCH_DAY6.md`, 결정은 DECISIONS 40에 있다.

## 1. 배경과 기준값 주의

- [기존 기록] 노트북 TTS 실시간 테스트의 단계 평균: VAD 대기 0.58초 + STT 0.57초 + 번역 0.24초, 합계 1.39초 (`docs/DEVLOG.md:363`, CTO 원문 확인. 노트북, TTS 입력, VAD가 판정한 종료 기준).
- [사용자 제공] 현재 데스크톱 영상 테스트 평균 지연 2.65초 (세부 조건 [미확인]).
- 두 값은 하드웨어, 입력 데이터, 측정 방식이 달라 직접 비교할 수 없다. 측정 편향을 고친 뒤 데스크톱 기준값을 새로 측정한다.
- [예상] 무음 기준 500 → 200 ms로 줄이면 약 1.10초: 과거 노트북 측정값에서 낸 단순 계산이다(VAD 대기 ≈ ceil(무음/32 ms)×32 ms + 평균 블록 대기 약 64 ms, 여기에 과거 STT 0.57초 + 번역 0.24초). 측정값이 아니며 데스크톱에는 유효하지 않다.

## 2. 선행 조건: 측정 편향 수정 (별도 구현 승인 필요)

발견한 편향:
1. 발화 종료 시각이 실제 종료가 아니라 VAD가 판정한 종료이다 (`src/gamelingua/audio/vad.py:178`).
2. 벤치마크 꼬리 구간이 디지털 0이고 소음은 꼬리 앞에만 섞인다(`src/gamelingua/benchmark/run.py:77-79`). SilenceGate는 0 구간을 건너뛰므로 게임 배경음과 다르다.
3. 오버레이 표시 시간이 빠져 있다. 시간은 on_segment 호출 전에 측정된다(`src/gamelingua/integration/stream.py:111-117`).

필요한 사항:
- 시각 기록점: 실제 발화 종료, VAD 해제, STT 시작/종료, 번역 시작/종료, 결과 준비, 오버레이 출력. (오버레이 출력은 제품 오버레이 코드 변경이 필요하므로 별도 승인.)
- 시계 구분: 오디오 샘플 시각(스트림 위치, samples/16000)과 단조 시계(`time.perf_counter`)를 구분해 일관되게 쓴다.
- 정답 발화 경계는 VAD 출력에서 얻지 않는다. 생성기가 아는 오프셋과 깨끗한 원본 오디오의 에너지 기반 경계를 쓴다.
- 놓친·합쳐진·쪼개진 발화도 분모에 포함한다.

### 구현 결과 (DAY 7 갱신, 2026-12-15, 1단계)
- 구현됨 (DECISIONS 42, `docs/DEVLOG.md` DAY 7 항목): 정답 경계(manifest `segments` 우선, 없으면 깨끗한 원본 에너지 경계), `--noise-mode stream`(꼬리 포함 소음), 스트림 위치와 perf_counter 구분, `Utterance.release_stream_time`, `SegmentResult`의 `speech_end_time`·`emitted_at`·`ready_at`, 겹침 기준 매칭과 실패 포함 분모, `end_to_result`·VAD 대기 3종, group bootstrap 95% CI, 보고서 `measurement_version: 2`
- [실측] 테스트 변경 전 307 passed, 20 skipped → 변경 후 381 passed, 20 skipped. [미검증] 실모델 측정은 하지 않음
- 아직 남은 항목 (미승인·미구현, 2단계 이후)
  - SilenceGate(`src/gamelingua/integration/live.py`)의 `lead_blocks` 고정 문제: block 2/1 실험의 교란 변수
  - overlay 출력 시각 계측 (제품 오버레이 코드 변경 필요). 현재 `end_to_result`는 overlay 출력을 포함하지 않음
  - Silero 워밍업, 실모델 측정, 데스크톱 기준값 측정
- 알려진 한계: segment 길이 검사에 허용 오차가 없음(리샘플링 WAV에서 오거부 가능), 마지막 구간만 놓친 부분 누락을 구분하지 않음

## 3. 가설

- H1: 무음 기준을 500 → 250 ms로 줄이면 VAD 대기 p50(실제 종료 기준)이 200 ms 이상 줄어든다.
  - (DAY 7 갱신, 사용자 결정 2026-12-15) H1은 **보조 지표**로 바꾼다. **주 목표는 실제 음성 종료 기준 VAD 평균 대기 350 ms 이하**이다.
  - [예상] 이유: 500→512 ms, 250→256 ms로 둘 다 블록(32 ms) 배수라 깨끗한 조건에서 차이가 약 256 ms로 거의 결정적이다.
- H2: 잘못 쪼개짐(false split) 비율이 5% 이하이다.
- H3: WER, 잘린 단어, 오탐 트리거가 늘지 않는다.

## 4. 독립 변인

- `vad_min_silence_ms`: 500(기준) / 350 / 250 / 200 (block 4 고정)
- 이후 가장 좋은 무음 값에서 `vad_block_frames`: 4 / 2 / 1

## 5. 통제 변인

- 같은 데스크톱 PC, AC 전원, 전원 계획 기록, 백그라운드 앱 종료.
- base.en int8 beam 1, temperature fallback 기본값, prompt 끔, 번역 NLLB beam 4 고정.
- `vad_threshold` 0.5, `vad_pad_ms` 200 고정.
- (DAY 7 추가) `neg_threshold` 0.35 고정. 설정으로 바꿀 수 없는 값이라 누락돼 있었으며, 보고서에 `neg_threshold`를 기록한다.
- 워밍업 1회, 실행마다 새 프로세스, ABBA 순서.
- 게임은 실행하지 않는다. FPS는 별도 단계이며 외부 도구 설치는 승인이 필요하다.

## 6. 데이터 (생성은 아직 승인되지 않음)

- 재사용: `benchmarks/sentences.json`(8문장), `negative_sentences.json`, `make_tts_samples.ps1`.
- 제안: 구절 쌍을 150/250/350/450/600 ms 휴지로 이어 붙이고 정답은 생성기가 안다. 소음은 꼬리 구간에도 넣는다.
- 실제 게임 효과음·음악과 실제 사람 음성은 범위 밖이다(사용자 제공, 라이선스 확인 필요).
- 독립 표본(서로 다른 문장·구절 쌍)과 반복 실행을 구분한다. 독립 표본 수는 약 20개로 적으므로 결론에 한계가 있다.
- [예상] 규모 가정: 구절 쌍 12개 × 휴지 5종 = 60항목 + 기존 단문 8개 = 약 68항목. 같은 구절 쌍의 휴지 변형은 독립 표본이 아니므로 독립 표본은 구절 쌍 12개 + 단문 8개 = 약 20개다. 구절 쌍 수는 데이터 생성 승인 때 확정한다.

## 7. 지표 정의

| 지표 | 정의 |
|---|---|
| E2E 지연 | 실제 발화 종료 시점 → 결과 준비 (오버레이 출력은 별도) |
| `end_to_overlay` (2026-12-16 추가, **미구현**) | 실제 발화 종료 → 자막 표시. 최종 사용자 체감 목표(1초 이내)의 기준이다. 현재 구현된 `end_to_result`(결과 준비까지, overlay 미포함)와 구분하며, `end_to_result` 1초 미만만으로는 목표 달성으로 판단하지 않는다. overlay 계측은 미승인 |
| VAD 대기 | 실제 종료 → VAD 해제. VAD가 판정한 종료 기준 대기도 함께 기록 |
| 단계 시간 | STT, 번역, 큐 대기 |
| 계산 미포함 지연 | VAD 해제 스트림 위치 - 실제 종료 스트림 위치 ([3] 권고; Papi et al. 2025, arXiv v1 §5) |
| false split | 아래 두 종류 |
| false merge | 별개 발화가 하나로 합쳐짐 |
| 놓친 발화 | 인식되지 않은 발화 |
| 잘린 단어 | 첫/마지막 단어 손실 |
| WER | 인식 정확도 |
| 오탐 트리거 | 비음성 1분당 발생 횟수 |
| 환각 비율 | 비음성 구간에서의 환각 출력 |
| 큐 드롭 | 큐에서 버려진 항목 수 |
| CPU/RAM 변화 | 기준 대비 |
| p50/p95, 1초 미만 비율 | 놓친 발화는 실패로 계산 |

false split은 두 종류로 나눠 휴지 길이별로 모두 보고한다.
- (i) 설정된 최소 무음보다 짧은 휴지에서 쪼개짐: VAD 오류.
- (ii) 최소 무음 이상의 휴지에서 쪼개짐: 설계상 분할이며 번역 문맥 손실 위험이 있다.
- 5% 기준을 어느 쪽에 적용할지는 **사용자 확정이 필요하다.**
- (DAY 7 갱신, 사용자 결정 2026-12-15) 5%는 **(i)에 적용**하고 100 ms 보호 구간을 둔다. eff = ceil(min_silence_ms/32)*32 ms일 때, 휴지가 eff−100 ms 이하이면 (i), eff−100 < 휴지 < eff이면 보호 구간(평가 제외, 사례는 별도 기록), eff 이상이면 (ii)이다. (ii)는 휴지 길이별 분할 비율과 번역 문맥 손실(§10)로 평가한다. 측정 v2 코드가 이 분류를 구현했다.
- (DAY 7-2 U2a 갱신, 2026-12-25, DECISIONS 45) (i)의 짧은 휴지는 후보별 eff−100 ms 이하이며 200 ms 후보는 124 ms 이하다(후보별 상한 412/252/156/124 ms). false split 판정의 표본은 group 단위 독립 표본이다. 같은 group의 반복·휴지 변형은 독립으로 세지 않는다. split은 VAD 사건이므로 STT 결과와 무관하게 센다. 미관측 gap은 "분할 없음" 표본이 아니다(`unobserved_gaps`로 보고). merged 단위는 intact 계열에서 제외하고 별도 집계한다.

## 8. 통계

- 반복 실행은 항목별 중앙값을 먼저 구하고, 이후 독립 항목에 걸쳐 집계한다.
- 항목을 재표집(1000회)하는 bootstrap 95% 신뢰구간.
- 항목 기준 대응(paired) 비교.
- 같은 배치·같은 하드웨어 안에서만 비교한다.
- (DAY 7-2 U2a 갱신, 2026-12-25) false split 표본 설계: 독립 표본은 group 단위이며, 단측 95% Clopper-Pearson 상한이 5% 이하여야 pass다. 0건이어도 상한 ≤ 5%에는 59 group이 필요하다(n=58이면 0.0503, n=59면 0.0495). 짧은 휴지 표본과 독립 group 확대는 U4에서 하며 이번 U2a에서는 데이터를 생성하지 않는다. (PO 추가 결정, 2026-12-25) U4 휴지 후보는 60·100·150·250·350·500·600 ms이며 group 구성·반복 수·적격 표본 수는 U4 설계 단계에서 확정한다. group 단위 분할 발생률과 개별 휴지 단위 분할률을 혼동하지 않는다. `observed`는 padding이 아니라 speech 도달로 판정하며, 미관측 category i gap이 있으면 verdict는 inconclusive다. 350 ms 판정은 항목 중앙값 평균의 점추정이며 group bootstrap 평균 95% CI를 함께 보고한다. group 수가 적으면 CI 의미가 약하다(최소 group 수 미정).

## 9. 잠정 합격 기준 (사용자 정의, 잠정)

- VAD 대기 p50 감소 200 ms 이상, VAD 대기 평균 350 ms 이하.
  - (DAY 7 갱신) 350 ms 기준의 정의: **실제 음성 종료(정답 경계) 기준 VAD 대기의 평균**이며, 주 목표다. (2026-12-16 사용자 결정, DECISIONS 43) A단계(VAD 단독, 실시간 재생 없음)에서는 `vad_wait_stream`(계산 미포함, 스트림 위치 기준) 평균 350 ms 이하를 목표로 판정한다. C단계(실시간 통합)에서는 `vad_wait_stream`과 `vad_wait_wall`을 모두 보고하며, 두 값의 차이는 VAD 계산·청크 도착 지연이다. 근거: Papi et al. 2025 §5 권고 "계산 미포함 지연은 항상 보고"(`docs/RESEARCH_DAY6.md` 5절). p50 감소 200 ms 이상(H1)은 보조 지표다. 강제 분할·merge 단위는 일반 지연 분포에서 빼고 따로 보고한다.
  - false split 5%는 아래 항목대로 (i)에 적용한다 (§7).
- WER 증가 1 %p 이하. 단, 문장 수가 적으면 한 단어가 약 2 %p이므로 더 큰 집합이나 오류 개수 보고가 필요하다.
- false split 5% 이하, 큐 드롭 0.
- 잘린 단어와 오탐 트리거는 늘지 않는다.
- 총 지연 p50/p95와 1초 미만 비율, CPU/RAM 변화는 기록한다(합격 조건 아님).
- (DAY 7-2 U2a 갱신, 2026-12-25, DECISIONS 45) 판정 규칙(`summary["judgment"]`, measurement_revision 2):
  - 350 ms `pass`: 게이트 무효 또는 official 0건 → None, official 평균 > 0.35 → False, non_early 0건 → None, 음수 stream 단위가 있으면 None, 그 외 non_early 평균 ≤ 0.35이면 True. 조기 release가 유리하게 작용하지 못하도록 두 평균이 모두 필요하다. 음수 지연 원값은 보존한다. 이 판정은 기존 v1/v2 지표와 별개의 새 지표다.
  - 시간 오류 게이트: I1 위반 또는 정답 없는 단위 → stream·wall 무효, I2/I3 위반 → wall만 무효. 단위 `status`는 바꾸지 않는다.
  - 주 성공 지표는 `ok_covered`, 보수적 비교 지표는 `ok_intact`다.
  - false split `verdict`: invalid → no_data → fail(비율 > 5%) → pass(상한 ≤ 5%이고 `unobserved_gaps` 0) → inconclusive.
  - B단계 WER: baseline 대비 증가 1 %p 이내이며 참조 단어는 최소 100개다. 반복으로 부풀리지 않도록 한 repeat분 단어 수(`unique_reference_words`)로 비교한다.
  - (재리뷰 정정, 2026-12-25) 위 `pass` 규칙의 모집단과 순서는 코드 기준으로 다음이 맞다. 모집단은 `status`가 ok 또는 `measurement_error`, forced·merged 아님, `vad_wait_stream` ≥ 0인 항목 중앙값이다(`ok_covered`와 다름). 순서는 게이트 무효·official 0건 → None, 음수 stream 단위 → None, official 평균 > 0.35(+`FLOAT_EPSILON`) → False, non_early 0건 → None, non_early 평균 ≤ 0.35 → True다. 음수 지연이 있으면 None을 유지하되 원값 평균(`raw_mean_incl_negative`)을 진단으로 함께 표시한다. 보고서에는 provisional (U2b)·`scope_note`·`e1_eligible=False`를 표시하며 이 판정은 E1 합격으로 쓸 수 없다.
  - (PO 추가 결정, 2026-12-25) E1-A 측정 커버리지는 최소 95%이며 baseline보다 낮아져서는 안 되고 미검출 증가는 금지한다. 분자·분모 정의는 U2b에서 구현 전에 확정한다. 350 ms 모집단은 STT 성공과 독립적으로 구성한다(U2b). 독립 group 30개 미만의 bootstrap CI는 탐색적 결과로 표시한다(`MIN_CI_GROUPS` 구현은 U2b, false split의 통계 합격 조건은 별도 유지). B단계 WER은 동일 평가 항목의 baseline 대비 차이에 대한 paired group bootstrap CI를 검토한다(U2b 이후).
  - (최종 재리뷰 정정, 2026-12-25) 아래 "커버리지 하한은 없다(PO 결정 필요)"는 PO 결정(2026-12-25)으로 갱신한다. E1-A 커버리지 ≥ 95%, baseline 이상, 미검출 증가 금지이며 정의는 U2b에서 확정한다(현재 코드에는 구현되지 않음). `observed`·`segments_hit`는 speech 도달과 preroll(`start_time + pad_seconds < 구간 끝`) 조건을 쓰므로 U1/U2a 이전 대비 보수적으로 달라질 수 있다. `pass_reason`과 `official_mean_over_target`이 추가됐다. 미해결 한계는 DECISIONS 45와 DEVLOG의 "최종 재리뷰 후 수정"에 있다. (좁힌 재검토 정정, 2026-12-25) preroll 조건의 보수적 편향은 "구간이 pad보다 짧을 때"가 아니라 실제 preroll이 잘린 release(스트림 시작 직후, 긴 휴지 뒤 onset, forced 분할 뒤 조각)에서 생기며, min_silence·pad에 따라 크기가 달라 E1 baseline 대비 커버리지 비교에 차등 편향 위험이 있다(U2b에서 실제 onset 기록 검토). final release 선택이 pad 없는 `start_time`을 쓰는 문제는 PO 결정(2026-12-25, 선택지 1)으로 수정됐다(`finals`에 `start_time + pad_seconds < last_end` 추가). `run_realtime` 경로에서만 status_counts·350 ms 모집단 등이 보수적으로 달라질 수 있으므로 이 수정 이전의 개발 중 revision 2 출력과 직접 비교하지 않는다. 은폐 방지용 진단은 `final_rejected_by_pad`·`finals_rejected_by_pad`이며, E1 baseline과 후보에서 이 값이 다른지 확인한다(차등 편향). 근본 해결(VAD가 실제 speech 시작 시각을 기록)은 제품 코드 변경이라 별도 승인·계획이 필요하다(자세한 내용은 DECISIONS 45). (재리뷰 정정, 2026-12-25) 위 편향 서술의 "min_silence·pad"는 틀렸다. pad는 §5에서 `vad_pad_ms` 200 고정이라 독립변인이 아니며 차등 편향의 원인은 min_silence다(preroll이 잘리는 휴지 구간이 수준마다 다름). 위 "긴 휴지 뒤"는 "eff를 갓 넘는 휴지 뒤"이며, 완화는 휴지 뒤 마지막 구간을 300 ms 이상으로 설계하는 것이다. 후보 일부가 pad로 탈락해 final이 바뀌는 경우는 `final_changed_by_pad`·`finals_changed_by_pad`로 따로 센다(`measurement_error`가 될 수 있음). (재검토 정정, 2026-12-25) 위 서술 중 "forced 분할 뒤 조각"을 preroll 편향 대상으로 적은 문장은 forced 이어붙임 release의 pad를 0으로 두는 규칙(final 선택·`segments_hit`·`observed`에 적용, `_overlap`·split 판정에는 적용 안 함)으로 정정한다. 일반 분할에서 final이 이전 조각으로 교체되면 350 ms 판정에 유리하게 작용할 수 있으므로(합성 손추적, 빈도 [미검증]), `final_changed_by_pad`가 True인 단위가 하나라도 있으면 350 ms `pass`는 None(`pass_reason` "final_changed_by_pad", `final_changed_units` 표시)이다. 표본은 제외하지 않는다. `pass_reason` 우선순위는 gate_invalid > final_changed_by_pad > negative_stream_units > no_data > target_missed > no_non_early > target_met다. (규칙 변경, 2026-12-25) 위 "하나라도 있으면 pass None"은 항상 None이 아니다. `final_changed_units` > 0이어도 `negative_stream_units`가 0이고 official 또는 non_early 평균이 0.35초(+`FLOAT_EPSILON`)를 넘으면 pass False("target_missed")다(교체 단위의 대기는 실제보다 작게 잡혀 미달은 확정). 그 밖에는 None("final_changed_by_pad")이며, 우선순위는 gate_invalid > [changed 분기] > negative_stream_units > no_data > target_missed > no_non_early > target_met다. pad로 전부 탈락한 미검출은 지연 표본에서 빠져 350 ms 판정에 유리하게 작용할 수 있으므로 U2b 커버리지 규칙이 다뤄야 한다. 보고서는 `finals_rejected_by_pad`를 항상 출력한다. (마지막 재검토 정정: 되돌림, 2026-12-25) 바로 위 "(규칙 변경)"은 되돌렸다. 현재 `final_changed_units` > 0이면 항상 `pass` None("final_changed_by_pad")이며 목표 미달도 확정하지 않는다. 교체 단위는 pad 적용 여부로 official·non_early 표본 포함이 달라지기 때문이다(반례: pad 적용 시 평균 > 목표, 미적용 시 target_met; 합성 입력, DECISIONS 45 참조). 우선순위는 gate_invalid > final_changed_by_pad > negative_stream_units > no_data > target_missed > no_non_early > target_met다. U2b에서 단위별 pad 미적용 final(status·대기·early)을 저장하고 관측값·대체값 판정이 모두 False일 때만 False로 확정한다(구현 안 함). 코드의 `pass` 순서는 음수 stream 단위 검사가 official 0건 검사보다 먼저다(둘 다 None).
  - 한계: A단계(VAD 단독) 경로는 미구현(U2b)이라 이번 판정은 realtime·STT/번역 성공 단위만 포함하며 E1-A 판정에 아직 쓸 수 없다. 커버리지 하한은 없다(PO 결정 필요). 합성 TTS 합격은 "실제 음성 검증 단계 승격"이며 제품 기본 설정을 바꾸지 않는다.

## 10. 번역 문맥 손실·게임 용어 누락 평가 계획

- 쪼개진 조각의 번역과 같은 텍스트 전체 문장의 번역을 비교한다(번역만 따로 하는 항목).
- 게임 용어는 프로젝트 용어집(src/gamelingua/translation/glossary.py)으로 확인한다: 기대 한국어 용어가 출력에 있는지.
- 소규모 사람 검토 표본을 둔다.

## 11. 예상 실행 횟수와 비용 [예상]

- 설정 6개(무음 4 + block 2, 1) × 소음 조건 2개(SNR 2수준, 소음 꼬리 포함) × ABBA 2라운드 = 프로세스 실행 24회.
- 항목 약 68개 × 약 3.5초 ≈ 한 번 통과에 약 4분. 반복 2회 + 모델 로드 포함 실행당 약 8-9분 → 총 약 3.5시간.
- 세션을 나누거나 줄일 수 있다(예: block 단계는 SNR 한 수준만). 정확한 시간은 생성된 데이터 길이에 따라 달라진다.
- (DAY 7 갱신, 사용자 결정 2026-12-15) E1을 3단계로 나눈다. 실행은 미승인.
  - A: VAD 단독 (모델 STT·번역 없이 분할·대기 지표)
  - B: A에서 실제 분할된 음성의 STT 정확도
  - C: Baseline과 최종 후보 1~2개의 실시간 통합
- [예상] 비용 (근거: performance-engineer DAY 7 검토)
  - 24회 방식: realtime은 항목마다 꼬리 1초가 붙는다. 항목 약 68개 × (3.5~4.5초 + 1초)이므로 한 번 통과에 약 5~6분이 걸린다. 반복과 모델 로드를 포함하면 실행당 약 11~13분이고, 24회면 약 4.4~5.2시간이다. 위 3.5시간 추정에는 꼬리 1초가 반영되지 않았다.
  - A/B/C 방식: A는 VAD 단독 오프라인 실행으로 수 분(VAD 속도 미측정), B는 isolated STT+MT로 실행당 약 1.3분 × 12조건 = 약 16분, C는 기준 설정과 후보 1~2개를 ABBA로 돌려 약 1.5~2.2시간. 합계 약 2~2.5시간.

## 12. 승인 단계

각 단계마다 사용자 승인이 필요하다.
1. 측정 편향 수정 구현 + 테스트 (software-engineer, qa-engineer)
2. 로컬 TTS 데이터 생성
3. 데스크톱 기준값 측정
4. E1 실행
5. 분석 (performance-engineer) → 리뷰 → 문서화

진행 상태 (DAY 7 갱신, 2026-12-15): 1단계 구현 + 테스트 완료(승인된 범위, 독립 리뷰·재리뷰 후 병합 차단 사유 없음). 2~4단계(데이터 생성, 데스크톱 기준값 측정, E1 실행)는 미승인·미실행. E1은 A/B/C 단계로 진행하도록 사용자가 결정했다(§11).

현재 승인되지 않은 것: VAD 구현, 벤치마크 코드 변경, 제품 코드 변경, 데이터 생성, 실행, 설치·다운로드, commit/push/merge, LocalAgreement, GPU 추론, 모델 변경, 기본 설정 변경.

## 13. 위험과 미검증

- TTS 음성은 게임 음성 채팅과 다르다. TTS 음성은 한 가지뿐이다.
- 표본이 적다.
- 데스크톱 속도 편차가 있다.
- 오버레이 타이밍은 측정하지 않았다.
- (2026-12-16 추가) 조기 발화 종료(VAD가 실제 종료 전에 release해서 생기는 음수 지연)와 시계 오류를 구분하는 일은 후속 검증 항목이다. 현재 둘 다 `measurement_error`로 분류된다.
- [1]·[2] 수치는 공식본 대조 전이다(`docs/RESEARCH_DAY6.md`).
