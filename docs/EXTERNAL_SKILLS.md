# 외부 스킬 출처와 수정 내역

`.claude/skills/`에 둔 외부 스킬의 출처, 해시, 원본 대비 변경을 기록한다. 도입 결정은 `DECISIONS.md` 41번, 사용 규칙은 `CLAUDE.md` 9절을 따른다.

## 출처와 라이선스

| 기호 | 저장소 | 고정 Commit SHA | 라이선스 · 저작권 |
|---|---|---|---|
| S | https://github.com/obra/superpowers | `522986dabe61efd8bee711a6ffe30df679cf6195` | MIT, Copyright (c) 2025 Jesse Vincent |
| M | https://github.com/mattpocock/skills | `dc4eb4d7e5e8c7a6720fb10d7823984ad11b49bf` | MIT, Copyright (c) 2026 Matt Pocock |

각 스킬 폴더의 `LICENSE`가 원문이다. 수정본은 MIT 조건에 따라 저작권 표시를 유지한다.

## 설치 파일

| 파일 (`.claude/skills/`) | 원본 경로 | 상태 |
|---|---|---|
| `systematic-debugging/SKILL.md` | S `skills/systematic-debugging/SKILL.md` | 수정 |
| `systematic-debugging/root-cause-tracing.md` | S `skills/systematic-debugging/root-cause-tracing.md` | 수정 |
| `systematic-debugging/defense-in-depth.md` | S `skills/systematic-debugging/defense-in-depth.md` | 수정 |
| `systematic-debugging/condition-based-waiting.md` | S `skills/systematic-debugging/condition-based-waiting.md` | 수정 |
| `systematic-debugging/LICENSE` | S `LICENSE` | 원본 그대로 |
| `test-driven-development/SKILL.md` | S `skills/test-driven-development/SKILL.md` | 수정 |
| `test-driven-development/writing-good-tests.md` | S `skills/test-driven-development/writing-good-tests.md` | 수정 |
| `test-driven-development/LICENSE` | S `LICENSE` | 원본 그대로 |
| `verification-before-completion/SKILL.md` | S `skills/verification-before-completion/SKILL.md` | 원본 그대로 |
| `verification-before-completion/LICENSE` | S `LICENSE` | 원본 그대로 |
| `handoff/SKILL.md` | M `skills/productivity/handoff/SKILL.md` | 수정 |
| `handoff/LICENSE` | M `LICENSE` | 원본 그대로 |

## 해시

| 파일 | 원본 Git blob SHA-1 | 원본 SHA-256 | 설치본 Git blob SHA-1 | 설치본 SHA-256 |
|---|---|---|---|---|
| `systematic-debugging/SKILL.md` | `49ac00f03e8d6cd4e5bcc231baab562530e0841d` | `4dde5f76c1be1fa303299b7396dfe628ea91ed46e77287886894192647ef7ea8` | `75c5a792b96fb33147029910341693ed43b54b3f` | `e2775916aad2476f3ed828428b335f187a15b95361a22c9aae7daaece7f656ed` |
| `systematic-debugging/root-cause-tracing.md` | `0e72e8f9566b7ef85e814633d1feacad9d0c5868` | `75b933b6a8c40bdb2031b10f21654395b56ec6ab6bc7b018c18d3fe57aeb7fb8` | `4291467d39a57a6e7b57c34a461d26f6b6e25437` | `810e6a88b4321409d5c130bb20ae2bd0962dd5d6ed52908b87469d5de51a99aa` |
| `systematic-debugging/defense-in-depth.md` | `3505fb0df769b4ae1a6b52687a4f04dfaefabb3e` | `09859b8ddde6fc68802c82565308403f9e19dbd8014c9760be6160dcf25f6f41` | `91af7c79793c0148fea22788d2adcded1c82ee99` | `b8b86f59c10d48f45bc93884bec452e8f2754b8c828b1f279a291275140f1edc` |
| `systematic-debugging/condition-based-waiting.md` | `8f08dfe34600651e502bf09e0546f987c6f250f9` | `e8318032f57e4c93727f426a4a54c7ece688b5e5303061f8bf987d0c926918bd` | `ad3cc58177b3eb65c7da5ee6838a7f750268f908` | `e81c458403f834ba7d4102cbf145fc4da39313decee797e90f4de9dd07287fbe` |
| `systematic-debugging/LICENSE` | `abf0390320aa14406af7a520b9b0739fdda9bf08` | `a37e0e9697144819e1d965176ac4ae5bc3fa02d11e7812036bbcadf6dafe2400` | `abf0390320aa14406af7a520b9b0739fdda9bf08` | `a37e0e9697144819e1d965176ac4ae5bc3fa02d11e7812036bbcadf6dafe2400` |
| `test-driven-development/SKILL.md` | `46838cc9e893c06259e3bdad0fc2425b36242f15` | `64b03fce4aee5a97a93160cea8111f3ba13a17b7c001db4bd5836d67fd10705d` | `599898de7fb8e8f4868bfc514706e3ff1c9d2af0` | `1a420cdb44c54b9aa54e4777e263630d409e0e25cac66d9641694228403c84ff` |
| `test-driven-development/writing-good-tests.md` | `d3c4482fd30b4f9084bb61545fe73939a7502c28` | `51471c853306ff92ca8bb41dcaea05f31c0e46b03651f8f3c99754b7172f4ae1` | `44f4680ec4f52afc3c4439c14b158ec2cc261e1a` | `f99bbfc43ea86bff776256f03e27316c7034119e03f981e5c7f220f022cb0b13` |
| `test-driven-development/LICENSE` | `abf0390320aa14406af7a520b9b0739fdda9bf08` | `a37e0e9697144819e1d965176ac4ae5bc3fa02d11e7812036bbcadf6dafe2400` | `abf0390320aa14406af7a520b9b0739fdda9bf08` | `a37e0e9697144819e1d965176ac4ae5bc3fa02d11e7812036bbcadf6dafe2400` |
| `verification-before-completion/SKILL.md` | `7d45333cc4a49c57a80df6c1fe2fa777a207afbc` | `2befe7fc55bcadaa3d97dd9e8efeb633d2561c0ebe74c5a8b17c4d9e7e4520b3` | `7d45333cc4a49c57a80df6c1fe2fa777a207afbc` | `2befe7fc55bcadaa3d97dd9e8efeb633d2561c0ebe74c5a8b17c4d9e7e4520b3` |
| `verification-before-completion/LICENSE` | `abf0390320aa14406af7a520b9b0739fdda9bf08` | `a37e0e9697144819e1d965176ac4ae5bc3fa02d11e7812036bbcadf6dafe2400` | `abf0390320aa14406af7a520b9b0739fdda9bf08` | `a37e0e9697144819e1d965176ac4ae5bc3fa02d11e7812036bbcadf6dafe2400` |
| `handoff/SKILL.md` | `d71825f2bcfb10e2f60ef00866952c9d28213584` | `b6976f8159ee2d55c4810f955bbf6e16183c80ffcaff6f9627c0d7b6fa96fb05` | `95f44581fd4c54db2430d3c368bad28ea0f75b0b` | `6938e605cf7b64400ddc1f4d3f520bfdca86bedf950329924f27c4a114a1d626` |
| `handoff/LICENSE` | `f1dd2c09108dde1a5f56097cee8461b3ea834499` | `0e7ac423bf2c6e223b7c5b156f8cf72da49d748e56a1641402c31f22ad07dbb5` | `f1dd2c09108dde1a5f56097cee8461b3ea834499` | `0e7ac423bf2c6e223b7c5b156f8cf72da49d748e56a1641402c31f22ad07dbb5` |

`.gitattributes`의 `.claude/skills/** -text` 때문에 Git이 줄바꿈을 바꾸지 않는다. 확인: `git hash-object <파일>`, `Get-FileHash <파일>`.

## 설치하지 않은 것

- 파일: `find-polluter.sh`(실행 스크립트), `condition-based-waiting-example.ts`, `agents/openai.yaml`
- 스킬: `research`(CLAUDE.md 8절·ai-researcher 지침과 중복), `code-review`(내장 `/code-review`와 이름 충돌, 서브에이전트 상시 실행)
- 전체 플러그인, Hook, Telemetry, 자동 업데이트

## 보안 검사 범위

- 설치 대상의 원문을 읽고 숨은 유니코드, URL, 네트워크 명령, 비밀값 관련 단어를 검색했다. API Key·인증 정보를 요구하는 문장은 발견하지 못했다.
- 설치본과 diff를 Gitleaks로 검사했다.
- [미검증] 두 저장소의 설치하지 않은 파일은 검사하지 않았다. 단어 검색은 우회 표현을 놓칠 수 있다.

## 갱신 절차

자동 업데이트하지 않는다. 새 Commit SHA를 쓰려면 원문 diff 검토, 보안 검사, 해시 기록, 사용자 승인을 다시 거친다.

## 원본 대비 diff

````diff
--- original/systematic-debugging/SKILL.md
+++ installed/systematic-debugging/SKILL.md
@@ -71,3 +71,3 @@
 
-   **WHEN system has multiple components (CI → build → signing, API → service → database):**
+   **WHEN system has multiple components (capture → VAD → STT → translation → overlay):**
 
@@ -76,6 +76,5 @@
    For EACH component boundary:
-     - Log what data enters component
-     - Log what data exits component
-     - Verify environment/config propagation
-     - Check state at each layer
+     - Log how much data enters and leaves (counts, sizes, durations)
+     - Log timestamps and queue depth
+     - Check non-sensitive settings (sample rate, model size, compute type)
 
@@ -86,22 +85,12 @@
 
-   **Example (multi-layer system):**
-   ```bash
-   # Layer 1: Workflow
-   echo "=== Secrets available in workflow: ==="
-   echo "IDENTITY: $([ -n "${IDENTITY:-}" ] && echo SET || echo UNSET)"
-
-   # Layer 2: Build script
-   echo "=== Env vars in build script: ==="
-   printenv IDENTITY >/dev/null 2>&1 && echo "IDENTITY in environment" || echo "IDENTITY not in environment"
-
-   # Layer 3: Signing script
-   echo "=== Keychain state: ==="
-   security list-keychains
-   security find-identity -v
-
-   # Layer 4: Actual signing
-   codesign --sign "$IDENTITY" --verbose=4 "$APP"
+   **Example (audio pipeline, metadata only):**
+   ```python
+   log.debug("capture: frames=%d rate=%d", len(frames), sample_rate)
+   log.debug("vad: segments=%d seconds=%.2f", segment_count, speech_seconds)
+   log.debug("stt: chars=%d elapsed=%.3f", len(text), stt_seconds)
+   log.debug("translation: chars=%d elapsed=%.3f", len(translated), mt_seconds)
    ```
 
-   **This reveals:** Which layer fails (secrets → workflow ✓, workflow → build ✗)
+   **Never** read or print credentials, key stores, certificates, `.env` files,
+   or environment variables. **Never** log audio, recognized text, or translations.
 
@@ -176,3 +165,3 @@
    - MUST have before fixing
-   - Use the `superpowers:test-driven-development` skill for writing proper failing tests
+   - Follow `.claude/skills/test-driven-development/SKILL.md` for writing proper failing tests
 
@@ -188,3 +177,3 @@
    - Issue actually resolved?
-   - Use the `superpowers:verification-before-completion` skill before claiming success
+   - Follow `.claude/skills/verification-before-completion/SKILL.md` before claiming success
 
--- original/systematic-debugging/root-cause-tracing.md
+++ installed/systematic-debugging/root-cause-tracing.md
@@ -76,3 +76,2 @@
     cwd: process.cwd(),
-    nodeEnv: process.env.NODE_ENV,
     stack,
@@ -96,14 +95,2 @@
 
-## Finding Which Test Causes Pollution
-
-If something appears during tests but you don't know which test:
-
-Use the bisection script `find-polluter.sh` in this directory:
-
-```bash
-bash ./find-polluter.sh '.git' 'src/**/*.test.ts'
-```
-
-Runs tests one-by-one, stops at first polluter. See script for usage.
-
 ## Real Example: Empty projectDir
@@ -126,3 +113,3 @@
 - Layer 2: WorkspaceManager validates not empty
-- Layer 3: NODE_ENV guard refuses git init outside tmpdir
+- Layer 3: test-mode guard refuses git init outside tmpdir
 - Layer 4: Stack trace logging before git init
@@ -159,3 +146,3 @@
 **Before operation:** Log before the dangerous operation, not after it fails
-**Include context:** Directory, cwd, environment variables, timestamps
+**Include context:** Directory, cwd, non-sensitive settings, timestamps. Never environment variables, credentials, audio, or recognized/translated text
 **Capture stack:** `new Error().stack` shows complete call chain
--- original/systematic-debugging/defense-in-depth.md
+++ installed/systematic-debugging/defense-in-depth.md
@@ -60,3 +60,3 @@
   // In tests, refuse git init outside temp directories
-  if (process.env.NODE_ENV === 'test') {
+  if (isTestRun()) {
     const normalized = normalize(resolve(directory));
--- original/systematic-debugging/condition-based-waiting.md
+++ installed/systematic-debugging/condition-based-waiting.md
@@ -81,4 +81,2 @@
 
-See `condition-based-waiting-example.ts` in this directory for complete implementation with domain-specific helpers (`waitForEvent`, `waitForEventCount`, `waitForEventMatch`) from actual debugging session.
-
 ## Common Mistakes
--- original/test-driven-development/SKILL.md
+++ installed/test-driven-development/SKILL.md
@@ -36,11 +36,8 @@
 
-Write code before the test? Delete it. Start over.
-
-**No exceptions:**
-- Don't keep it as "reference"
-- Don't "adapt" it while writing tests
-- Don't look at it
-- Delete means delete
-
-Implement fresh from tests. Period.
+Wrote code before the test? Do not delete it on your own.
+
+**In this repository:**
+- Never delete or revert existing code for the sake of TDD.
+- Code written in this task before its test: ask the user before removing it. Otherwise keep it, write the test, and report that it was not watched failing.
+- qa-engineer writes and runs tests under `tests/`; software-engineer implements under `src/`. Neither does the other's part; the CTO relays between them.
 
@@ -229,4 +226,4 @@
 | "Already manually tested" | Manual testing is ad-hoc: no record of what you covered, no way to re-run it when the code changes, easy to forget cases under pressure. "Worked when I tried it" ≠ comprehensive. Automated tests run the same way every time. |
-| "Deleting X hours is wasteful" | Sunk cost fallacy — that time is already spent either way. The real choice: rewrite with TDD (high confidence) vs. keep it and bolt tests on after (low confidence, likely bugs). Keeping code you can't trust is the waste. |
-| "Keep as reference, write tests first" | You'll adapt it. That's testing after. Delete means delete. |
+| "Deleting X hours is wasteful" | Removing code needs the user's approval. Without it, keep the code and report that its tests were written after. |
+| "Keep as reference, write tests first" | For new work, write the test before the code. |
 | "Need to explore first" | Fine. Throw away exploration, start with TDD. |
@@ -237,3 +234,3 @@
 
-## Red Flags - STOP and Start Over
+## Red Flags - STOP
 
@@ -253,3 +250,3 @@
 
-**All of these mean: Delete code. Start over with TDD.**
+**All of these mean: STOP. Report that the test was not written first. Do not delete code without the user's approval.**
 
@@ -305,3 +302,3 @@
 
-Can't check all boxes? You skipped TDD. Start over.
+Can't check all boxes? Report which ones and why. Do not delete code to restart without the user's approval.
 
--- original/test-driven-development/writing-good-tests.md
+++ installed/test-driven-development/writing-good-tests.md
@@ -50,3 +50,3 @@
 exit codes. Documents that instruct agents are tested by the consuming
-agent's behavior (superpowers:writing-skills); prose for humans earns no
+agent's behavior; prose for humans earns no
 test at all.
--- original/handoff/SKILL.md
+++ installed/handoff/SKILL.md
@@ -7,3 +7,5 @@
 
-Write a handoff document summarising the current conversation so a fresh agent can continue the work. Save to the temporary directory of the user's OS (`$TMPDIR`, else `/tmp`; `%TEMP%` on Windows) - not the current workspace.
+Write a handoff document summarising the current state of the work so a fresh agent can continue it. Save it to `docs/HANDOFF.md` in the workspace, replacing the previous one. Do not commit, push, or otherwise upload it without the user's approval.
+
+Record only: development progress, test results (command and outcome, marking what was not run), technical decisions, related PRs, and next tasks. Never include credentials, voice transcripts or translation records, the chat log itself, or personal information.
 
@@ -11,3 +13,3 @@
 
-Include a "suggested skills" section in the document, naming which skills the next agent should call the Skill tool for.
+Include a "suggested skills" section in the document, naming which of this repository's skills in `.claude/skills/` the next agent should use.
 
````
