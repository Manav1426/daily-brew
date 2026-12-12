# AI session logs

Raw Claude Code transcripts (JSON Lines, one event per line), exported from the Claude desktop app.

| File | What it is |
|---|---|
| `session-2026-12-12-main.jsonl` | The main session: planning, Part B, Part C, final audit (up to the export on 2026-12-12) |
| `session-2026-12-12-subagent.jsonl` | One helper agent started from that session |

Redacted before committing; nothing else was changed:
- personal email addresses → `[redacted-email]` (the `example.com` test values and the `anthropic.com` commit trailer are kept)
- the university's mail domain → `[redacted]`
- the Windows user folder (`C:\Users\<name>`) → `~`, and the username → `USER`

Scanned after redaction: no Groq API keys (`gsk_…`), no personal email addresses. Every line still parses as JSON.
