# DAY 6 연구 근거: 논문 3편과 출처

- 조사 일자: 2026-12-14
- 분석: ai-researcher(원문 분석), 독립 검토: performance-engineer, code-reviewer
- 태그 규칙: `[논문 사실]` / `[적용 가설]` / `[미확인]` / `[기존 기록]` / `[예상]` / `[사용자 제공]`
- 이 문서는 조사 기록이다. 구현·실험은 `docs/VAD_EXPERIMENT_PLAN.md`의 승인 단계를 따른다.

## 1. 출처 (공식 출판본 vs 팀이 실제로 읽은 판)

| # | 논문 | 공식 출처 | 팀이 읽은 판 |
|---|---|---|---|
| 1 | Dominik Macháček, Raj Dabre, Ondřej Bojar. "Turning Whisper into Real-Time Transcription System". IJCNLP-AACL 2023 System Demonstrations | https://aclanthology.org/2023.ijcnlp-demo.3.pdf | arXiv 2307.14743 HTML v2 (https://arxiv.org/html/2307.14743v2). 공식 PDF와 대조하지 않음 → 표 수치는 "arXiv v2 기준, 공식본 대조 [미확인]" |
| 2 | Alec Radford, Jong Wook Kim, Tao Xu, Greg Brockman, Christine McLeavey, Ilya Sutskever. "Robust Speech Recognition via Large-Scale Weak Supervision". ICML 2023, PMLR 202:28492-28518 | https://proceedings.mlr.press/v202/radford23a/radford23a.pdf | arXiv 2212.04356의 ar5iv HTML (전체 약 123k자 중 앞 약 100k자만 읽음) |
| 3 | Sara Papi, Peter Polák, Dominik Macháček, Ondřej Bojar. "How 'Real' is Your Real-Time Simultaneous Speech-to-Text Translation System?". TACL vol.13, pp.281-313, 2025, DOI 10.1162/tacl_a_00740 | https://aclanthology.org/2025.tacl-1.14.pdf | arXiv 2412.18495 HTML v1 |

- 팀의 웹 도구가 공식 PDF를 파싱하지 못해 arXiv 판을 읽었다.
- 웹 도구는 요약 모델을 거치므로 핵심 수치는 사람이 공식 PDF로 다시 확인해야 한다. (이 문서의 수치는 모두 이 한계를 가진다.)

## 2. 정정 (2026-12-14, 사용자 확인 기준)

- Whisper 장문 전사 휴리스틱 WER 표: 팀 보고서는 arXiv 판의 "Table 7"로 인용했다. ICML 공식본에서는 **Appendix A.1, Table 5, PDF p.14**이다 [사용자 제공]. 이 문서와 후속 문서는 "ICML 공식본 Appendix A.1 Table 5 (p.14); arXiv 판에서는 Table 7"로 적는다. 팀이 공식 PDF를 직접 다시 열어 확인하지는 않았다.
- 이 표의 VAD는 Whisper 자체의 장문 휴리스틱(no-speech 확률 > 0.6이고 평균 log-prob < -1이면 무음 처리, arXiv §4.5)이다. GameLingua가 쓰는 **Silero VAD(faster-whisper 번들)와 같은 구현이 아니다.** 이 표의 WER 효과를 Silero VAD의 효과로 읽지 않는다. [1]이 말하는 VAD 옵션도 "Whisper의 기본 VAD 필터"로만 서술되어 있고 구체 구현은 [미확인]이다.

## 3. [1] Macháček et al. 2023 (arXiv v2 기준)

### 방법 (§2-3) [논문 사실]
(아래 "결과"도 [논문 사실]이다.)
- LocalAgreement-2: 연속한 두 Whisper 출력의 최장 공통 접두부를 확정한다.
- 갱신마다 버퍼 전체를 다시 디코딩한다. 문장 끝에서 버퍼를 자르고(Moses 문장 분리기) 최대 약 30초로 제한한다.
- 확정된 이전 텍스트 최대 200단어를 prompt로 쓴다. 새 오디오가 MinChunkSize만큼 쌓이면 갱신한다.
- 백엔드: faster-whisper large-v2 fp16.

### 실험 설정 (§4)
- ESIC dev(문서 179개, 영어 원문 약 5시간 + 독일어·체코어 통역). NVIDIA A40(재현 확인용 L40), 48GB GPU.
- 지연 정의: 단어별 (출력 시각 - 정답 단어 시각)의 문서 평균. 계산 시간 포함(aware)과 미포함(unaware)을 모두 보고한다. 즉 발화 진행 중의 **동시통역 지연**이며 발화 종료 후 지연이 아니다.

### 결과 [논문 사실]
- Table 3(aware), 영어, MinChunkSize 0.5/1.0/2.0초: WER 8.5/8.1/8.0%(오프라인 7.9%), 지연 3.27/3.62/5.45초.
- 독일어: 오프라인 9.2%, 9.5/9.4/9.3%, 지연 4.11/4.37/5.94초. 체코어: 오프라인 12.3%, 13.3/12.9/12.8%, 지연 4.69/4.76/6.29초.
- unaware 영어 지연: 1.02/1.91/3.73초.
- Table 2(VAD 켬): 독일어 chunk 0.1초에서 WER 12.8 → 9.7%, 지연 +0.10초. 영어는 WER 변화 -0.2~+0.1, 지연 +0.23~+0.41초 (지연의 계산 시간 포함 여부 원문 재확인 필요). 저자들은 영어 원문은 VAD 끔, 휴지가 많은 통역은 VAD 켬을 권한다.
- Table 1: 같은 설정 10회 실행에서 A40 2.85±0.45초, L40 3.58±0.62초 (하드웨어·클러스터 부하에 따른 편차; 계산 시간 포함 여부 원문 재확인 필요).
- 내부 불일치: §5는 "영어 MinChunkSize 1초에서 평균 지연 3.3초"라 하나 Table 3의 1.0초 행은 3.62초이다.
- 코드: github.com/ufal/whisper_streaming (라이선스, Windows 지원 [미확인]).
- 저자가 밝힌 한계(§8): ESIC가 Whisper 학습에 포함됐을 가능성, 저사양 하드웨어 미시험, 다른 언어 불확실, 평균 지연만 보고, SOTA 비교 없음.

## 4. [2] Radford et al. 2023 (arXiv 판 기준, 별도 표기 제외) [논문 사실]

- 학습 데이터 680k시간(비영어 117k, 96개 언어, X→en 번역 125k; arXiv §1, §3.4). 모델 크기 tiny 39M ~ large 1550M(Table 1). 30초 창, 16 kHz, 80채널 log-Mel. 타임스탬프는 30초 창 기준 상대값, 20 ms 양자화.
- 장문 휴리스틱(arXiv §4.5): beam 5, temperature fallback(0 → 1.0, 0.2 간격; gzip 비율 > 2.4 또는 평균 logprob < -1), no-speech > 0.6 & logprob < -1이면 무음, temperature < 0.5일 때 이전 텍스트 조건화, 첫 타임스탬프 0-1초 제한.
- 7개 장문 데이터셋 누적 평균 WER (ICML Appendix A.1 Table 5 p.14 / arXiv Table 7): greedy 11.0 → +beam 10.6 → +temperature fallback 10.6(변화 없음) → +VAD 10.2 → +이전 텍스트 10.0 → +초기 타임스탬프 제한 10.0. 여기서 VAD는 2절의 Whisper 자체 휴리스틱이다.
- §3.7: 펍 소음에서 SNR 약 10 dB 미만이면 다른 모델이 Whisper보다 뒤처진다. §6 한계: 반복 루프, 세그먼트 앞뒤 단어 누락, 완전한 환각.
- 한국어는 Fleurs에서 이상치로 언급(§3.4). 한국어·일본어 부록 수치는 [미확인]. 스트리밍 지연 연구는 없다. 모델 라이선스는 논문 본문에서 확인하지 못했다 [미확인].

## 5. [3] Papi et al. 2025 (arXiv v1 기준) [논문 사실]

- SimulST 논문 110편 조사(Semantic Scholar, 질의 8개, 2024-07-06 접속). 분류 축: 유한/무한 입력, direct/cascade, incremental/re-translation.
- 최대 81.8%가 사전 분할된 오디오를 쓰고 그중 97.7%는 정답 분할을 쓴다. 91.8%는 이를 밝히지 않는다. 무한 입력은 20/110, SimulEval은 61/110. (110편, 위 비율 모두 arXiv v1 §4 / 부록 A)
- 부록 A 분류 합계가 111로 110과 맞지 않는다(내부 불일치로 보임).
- §5 권고 7개(제목): Use (at least) Automatic Pre-Segmentation / Be Clear about the Type of Speech Input / Always Report Computationally Unaware Latency (and Optionally Aware) / Create an Evaluation Framework for Unbounded Speech / Bear in Mind the Context when Translating / Pay Attention to Output Visualization / Quantify Quality-Latency Differences in User Experience.
- 언급된 지표: AL, DAL, LAAL, ATD, StreamLAAL (수식 [미확인]).
- 범위(§3.1): 깨끗하고 겹치지 않는 단일 언어·단일 화자 음성을 가정한다. 소음, 화자 분리, 겹침, 코드 스위칭은 범위 밖이다.

## 6. 지연 정의 비교

| 구분 | 정의 | 출처 |
|---|---|---|
| (a) 목표 정의 | 실제 음성 종료 → 오버레이 표시 | GameLingua (ARCHITECTURE.md:136) |
| (a') 현재 측정 | VAD가 판정한 마지막 음성 프레임 도착 → 결과 준비 (on_segment 호출 전, 오버레이 제외) | GameLingua (DECISIONS 26, `src/gamelingua/integration/stream.py:111`) |
| (b) 동시통역 지연 | 발화 진행 중 단어별 출력 지연 | [1], [3] |

[1]의 3.3초와 GameLingua의 "발화 종료 후 1초 미만" 목표는 **비교할 수 없다.**

## 7. 현재 구조와의 차이 (code-reviewer가 코드로 확인)

- 발화 종료: 음성 확률이 neg 임계값 0.35(= vad_threshold 0.5 - 0.15) 미만인 상태가 500 ms(16프레임 = 512 ms) 지속되면 종료 (`src/gamelingua/config.py:26-27`, `src/gamelingua/audio/vad.py:91`). 10초에서 겹침 없이 강제 분할.
- 발화당 `transcribe` 1회 (`src/gamelingua/integration/stream.py:134`). base.en CPU int8 beam 1 (`src/gamelingua/config.py:48-51`).
- faster-whisper `vad_filter`는 설정하지 않음(기본 꺼짐) → VAD 이중 적용 없음. temperature는 기본 6단계 fallback.
- VAD 대기에는 최대 128 ms의 블록 대기(vad_block_frames=4)가 포함된다.

## 8. 적용 가능성 (모두 [적용 가설], 검증 방법 포함)

1. 발화 종료 무음 단축(`vad_min_silence_ms`): DAY 6의 주 후보. `docs/VAD_EXPERIMENT_PLAN.md`로 검증.
2. VAD 블록 크기(`vad_block_frames`): 지연 대비 CPU 사용량으로 검증.
3. temperature fallback 끄기: 별도 실험. p95 지연과 환각 비율을 비교(DECISIONS 34).
4. 이전 텍스트 prompt: 현재 구조(발화당 `transcribe` 1회, `condition_on_previous_text` 기본 True이나 창이 하나)에서는 효과가 없다. 상태를 가진 인식기가 필요해 별도 설계 사항이다.
5. LocalAgreement 부분 자막: **보류.** performance-engineer와 code-reviewer가 독립적으로 "지금은 부적합"으로 판단했다. 근거: CPU base.en int8에서 발화 길이와 무관하게 호출당 인코더 약 0.5-0.6초 [기존 기록, `docs/DEVLOG.md:519`]. 구조 변경(완료 카운팅, 큐 드롭 정책이 최종 결과를 보호하지 않음, 자막 버퍼가 append-only)이 필요함을 code-reviewer가 코드로 확인했다.
6. [3]의 평가 프로토콜 반영: 입력 유형(무한 입력, VAD 분할, cascade, incremental)을 명시하고, 발화 종료 기준 지연과 함께 계산 미포함 지연을 보고한다. 부분 자막을 도입하면 깜빡임(flicker)도 추적한다.

## 9. 위험과 제약

- GPU·FPS 예산: [1]은 48GB GPU 전제이다. 게임과 GPU를 공유하는 환경의 영향은 어떤 논문도 다루지 않는다.
- 게임 오디오(음악, 효과음, 다화자)는 세 논문 어디에서도 다루지 않는다.
- 한국어·일본어는 단어 경계 문제로 [1]의 n-gram 일치 방식을 그대로 적용하기 어렵다.
- Windows는 세 논문에서 논의되지 않는다.

## 10. 재현 조건

- [1] 재현에는 ESIC dev, large-v2 fp16, 48GB GPU, 10회 반복이 필요하다. 프로젝트의 노트북 CPU에서는 충실히 재현할 수 없다.

## 11. [미확인] 목록

- [1]·[2] 표 수치의 공식 출판본 대조 (특히 Table 번호, 2절 정정 포함)
- [1]의 VAD 옵션이 faster-whisper `vad_filter`(Silero)인지 여부 [미확인] — 맞다면 [1] Table 2가 GameLingua와 더 관련됨
- whisper_streaming의 라이선스와 Windows 지원
- [2]의 한국어·일본어 부록 수치, 모델 라이선스, 읽지 못한 뒷부분 약 23k자
- [3]의 지표 수식, 부록 A 합계 불일치 원인
