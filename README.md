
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

