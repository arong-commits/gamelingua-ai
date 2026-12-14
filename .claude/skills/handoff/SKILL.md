---
name: handoff
description: Compact the current conversation into a handoff document for another agent to pick up.
argument-hint: "What will the next session be used for?"
disable-model-invocation: true
---

Write a handoff document summarising the current state of the work so a fresh agent can continue it. Save it to `docs/HANDOFF.md` in the workspace, replacing the previous one. Do not commit, push, or otherwise upload it without the user's approval.

Record only: development progress, test results (command and outcome, marking what was not run), technical decisions, related PRs, and next tasks. Never include credentials, voice transcripts or translation records, the chat log itself, or personal information.

Start the document with the date and time you wrote it, and tell the next agent that every claim was true then but may have moved on: check any state (branches, PRs, issues) before acting on it.

Include a "suggested skills" section in the document, naming which of this repository's skills in `.claude/skills/` the next agent should use.

Do not duplicate content already captured in other artifacts (specs, plans, ADRs, issues, commits, diffs). Reference them by path or URL instead.

Redact any sensitive information, such as API keys, passwords, or personally identifiable information.

If the user passed arguments, treat them as a description of what the next session will focus on and tailor the doc accordingly.
