# Sewak (सेवक)

**Tell it. Sewak does it.**

Sewak (Sanskrit/Nepali for "one who serves") is an open-source agent that
operates your Mac. Describe a task; Sewak looks at your screen, plans the next
few clicks and keystrokes, and does them while you watch.

- Commands run the moment the model writes each line, not after the whole reply
- Dry-run by default: see exactly what it *would* do first
- Asks before sending, deleting, paying or pressing Return on typed text
- Never types dangerous shell commands (`sudo`, `rm -rf`, `curl | sh`, ...)
- Esc twice stops everything; touch the mouse or keyboard and it pauses

## Status

Early. macOS only (any language: non-ASCII text is typed as Unicode key events). Voice runs locally with Whisper.

## Run

Needs [uv](https://docs.astral.sh/uv/) and Claude credentials
(`ant auth login`, or set `ANTHROPIC_API_KEY`).

Grant your terminal **Screen Recording**, and for live mode **Accessibility**
and **Input Monitoring** (System Settings > Privacy & Security), then restart it.

```bash
uv run sewak.py --text "open Safari and search for weather"          # dry run
uv run sewak.py --live --text "open Safari and search for weather"   # real input
uv run sewak.py --voice                                              # talk instead of typing
uv run sewak.py --voice --language ne                                # Nepali, Hindi (hi), ...
uv run sewak.py --listen --live                                      # stay running: hold Right Option, speak, let go
```

Voice is transcribed on your Mac by [faster-whisper](https://github.com/SYSTRAN/faster-whisper);
the audio never leaves it. The first run downloads the model (~150 MB). Grant
your terminal **Microphone** access.

Options: `--model` (default `claude-opus-5-5`), `--effort low|medium|high`, `--max-turns N`.
Each run logs timings to `runs/<time>.jsonl`.

## How it works

```
screenshot ──> Claude ──> "click 412 88"   ──> safety gate ──> mouse/keyboard
     ^                    "type \"weather\""                         │
     └────────────── wait for the screen to change ◄─────────────────┘
```

The model writes one command per line (`click`, `type`, `press`, `scroll`,
`drag`, `wait`, `say`, `done`). Each line passes the safety gate
(deny / confirm / allow) and runs immediately.

## Element table

Each turn Sewak also reads the front window's accessibility tree and sends a
numbered list of its buttons, fields and links:

```
#3 textfield "Search" at 412,88
#7 button "Send" at 980,640
```

The model can then write `click #7` or `type #3 "weather"` instead of guessing
pixels. `click #N` presses the control through Accessibility, so your pointer
doesn't move. A click on an element whose name sounds risky ("Send", "Delete",
"Pay") asks first, whether it targets `#N` or a pixel. Password fields are
never read or listed.

## Test

```bash
uv run --with anthropic --with pyautogui --with pillow python test_sewak.py
```
