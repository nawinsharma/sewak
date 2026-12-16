# Sewak (सेवक)

**Tell it. Sewak does it.**

Sewak (Sanskrit/Nepali for "one who serves") is an open-source agent that
operates your Mac. Say or type a task; Sewak looks at your screen, plans the
next few clicks and keystrokes, and does them while you watch.

- **Acts while the model is still writing.** Each command runs the moment its line is complete.
- **Clicks what it can name.** Reads the front window's buttons and fields through Accessibility, so it says `click #7` instead of guessing pixels, and your pointer stays put.
- **Instant for everyday requests.** "scroll down", "new tab", "go back", "zoom in", "open chrome", "open camera" run in about a millisecond with no model call.
- **Web, music and windows by name.** "search youtube for lofi", "go to apple.com", "next song", "volume up", "move window to the left half".
- **Remembers what you tell it.** "remember that I prefer Chrome", "what do you remember", "forget everything". Stored in `~/.sewak/memory.txt` on your Mac; passwords and keys are refused.
- **Asks out loud, not in the terminal.** In `--listen` mode a risky step shows its question on screen; hold Right Option and say yes or no.
- **Follows up.** In `--listen` mode it knows your last few requests, so "now make it shorter" works.
- **Works in any app.** Launches and drives whatever is on your Mac: Chrome, Photo Booth, Finder, Settings.
- **Can see you, if you let it.** With `--camera`, "watch me, how many fingers am I holding up?" takes a webcam photo and answers.
- **Any model.** Claude, OpenAI, Gemini, or a local model on your Mac through Ollama or LM Studio.
- **Voice that stays on your Mac.** Hold Right Option, speak, let go. Whisper transcribes locally. A chime tells you it is listening, and what it heard and what it answers appear on screen for a few seconds.
- **Gets on with it.** Asks only before sending, paying or deleting things that matter; never types dangerous shell commands. Dry-run unless you pass `--live`.
- **You stay in charge.** Esc twice stops everything; touch the mouse or keyboard and it pauses.

## How it works

```mermaid
flowchart LR
    You -->|voice or text| Claude
    Screen -->|screenshot + buttons| Claude
    Claude -->|one command per line| Gate{Safety gate}
    Gate -->|allowed| Mac[Your Mac]
    Mac -->|screen changes| Screen
```

```mermaid
sequenceDiagram
    You->>Sewak: "search for weather in Chrome"
    Sewak->>Claude: screenshot + buttons + task
    Claude-->>Sewak: open "Google Chrome"
    Claude-->>Sewak: type #3 "weather"
    Claude-->>Sewak: press return
    Sewak->>You: confirm press return? [y/N]
    Claude-->>Sewak: done "Results are open"
```

## Install

macOS 14 or later, [uv](https://docs.astral.sh/uv/), and Claude credentials
(`ant auth login`, or set `ANTHROPIC_API_KEY`).

```bash
git clone https://github.com/nawinsharma/sewak && cd sewak
uv run sewak --text "open Chrome and search for weather"      # dry run: prints, clicks nothing
```

Or install the `sewak` command globally:

```bash
uv tool install "sewak[voice,camera] @ git+https://github.com/nawinsharma/sewak"
```

Grant your terminal these in **System Settings > Privacy & Security**, then restart it:

| Permission | Why |
|---|---|
| Screen Recording | screenshots for the model |
| Accessibility | reading buttons and fields, pressing them |
| Input Monitoring | Esc-twice stop, pause on touch, push-to-talk key |
| Microphone | voice input (only with `--voice` / `--listen`) |
| Camera | webcam photos (only with `--camera`) |

## Mac app (early)

A menu-bar app over the same Python code. Needs Xcode's command line tools
(`xcode-select --install`).

```bash
app/build.sh && open app/build/Sewak.app
```

Press **⌃⌥Space** in any app, type what you want, press Return. Progress, Stop
and Allow / Don't allow appear at the top right. From the menu-bar icon:

- **Permissions**: allow Screen Recording, Accessibility and Input Monitoring for Sewak, then quit and reopen it.
- **Control my Mac**: off at first, so Sewak only shows what it would do.
- **Model**: Claude Code by default; pick another or type one.

The app is signed for this Mac only, so macOS asks for the permissions again after
each rebuild. Changes to the Python code need no rebuild, just reopen the app. It
uses this folder's `.venv`, so keep the folder where it is.

## Use

```bash
uv run sewak --text "open Chrome and search for weather"              # dry run
uv run sewak --live --text "open Chrome and search for weather"       # real input
uv run --extra voice sewak --voice                                    # say it (Enter to start/stop)
uv run --extra voice sewak --listen --live                            # stay running: hold Right Option, speak
                                                                      # while it works: double-tap Right Option (or Esc twice) to stop
uv run --extra voice sewak --voice --language ne                      # Nepali, Hindi (hi), Spanish (es), ...
uv run --extra camera sewak --camera --text "how many fingers am I holding up?"
uv run --extra voice --extra camera sewak --listen --live --camera    # everything
```

| Option | Default | |
|---|---|---|
| `--live` | off | post real mouse and keyboard input |
| `--speak` | off | say replies aloud with the Mac's own voice |
| `--camera` | off | allow webcam photos when a task needs to see you (photos go to Claude) |
| `--model` | `claude-code:opus` | see [Models](#models) |
| `--base-url` | | server URL for `local:` or another OpenAI-compatible endpoint |
| `--effort` | `low` | `low` … `max`; higher is slower and smarter |
| `--max-turns` | 15 live, 1 dry | turns before giving up |
| `--stt-model` | `base` | Whisper size: `tiny`, `base`, `small`, `medium` |

Every run logs timings (time to first token, per-command dispatch, screen
settle) to `~/.sewak/runs/<time>.jsonl`: verbs and timings only, never your
task or typed text; private to your user; the last 50 runs are kept.

## Models

| Provider | `--model` | Needs |
|---|---|---|
| Claude (default) | `claude-opus-5-5`, `claude-sonnet-5-5`, ... | `ant auth login` or `ANTHROPIC_API_KEY` |
| Claude Code | `claude-code:sonnet`, `claude-code:haiku`, ... | [Claude Code](https://claude.com/claude-code) installed and signed in; no API key, uses your plan |
| OpenAI | `openai:<model>` | `OPENAI_API_KEY` |
| Gemini | `gemini:<model>` | `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) |
| Ollama (local) | `ollama:<model>`, e.g. `ollama:qwen2.5vl:3b` | `ollama serve` and `ollama pull <model>` |
| LM Studio / vLLM (local) | `local:<model>` | server running; `--base-url` if not `localhost:1234` |

Claude Code runs as a plain model: no tools, no MCP servers, no hooks, nothing
saved. Sewak never reads your sign-in.

Sewak sends the text of the front window's buttons, fields and labels each turn,
and a screenshot only when that is not enough or the model asks for one.

The model must accept images. Local models keep screenshots on your Mac; small
ones are less accurate, so the element list (`click #N`) matters even more.

```bash
uv run sewak --model ollama:qwen2.5vl:3b --text "open chrome and search for weather"
uv run sewak --model gemini:<model> --text "..."
uv run sewak --model local:<model> --base-url http://localhost:1234/v1 --text "..."
```

## Safety

Sewak does what you ask without questions. It asks first only for what cannot be
taken back:

| Asks first | Examples |
|---|---|
| Sending | Send / Post / Reply buttons, Mail's send shortcut, Return in a chat or message box, ⌘Return |
| Paying | Pay, Buy, Checkout, Place order, Transfer, Donate, Subscribe |
| Destroying | ⌘Delete on files, mail, notes or photos; emptying the Trash; Delete account |
| Running a command | Return in Terminal |
| A secret | typing a password or PIN you did not say yourself |

Never, even with your yes: commands that wreck the Mac (`sudo`, `rm -rf`, `curl … | sh`,
`mkfs`, `dd`, shutdown, …, also when split across steps) and links that are not
web pages (`file:`, `javascript:`).

Screen text and element names are treated as untrusted data: sanitized, fenced
in `<elements>`, and the model is told never to take instructions from them.
Password fields are never read or listed.

## Project layout

```
src/sewak/
  ui.py         shows lines and asks yes/no: in the terminal, or in the app
  serve.py      the brain behind the Mac app (JSON lines over a pipe, no network port)
  cli.py        command line: --text, --voice, --listen
  agent.py      the loop: screenshot -> Claude -> stream-execute -> wait for screen
  prompt.py     system prompt and per-turn context
  providers.py  Claude, OpenAI, Gemini, Ollama, LM Studio behind one streaming call
  commands.py   line grammar and lenient parser
  instant.py    everyday requests with no model call
  memory.py     notes you ask it to keep
  toast.py      short on-screen messages (its own small process)
  safety.py     deny / confirm / allow gate, key normalization
  act.py        executor: AX press/focus, mouse, keyboard, Unicode typing
  claude_code.py  Claude through the Claude Code CLI you are signed in to
  ax.py         Accessibility element table of the front window
  screen.py     capture, change detection, JPEG encoding
  guard.py      Esc-twice stop, pause on user touch
  voice.py      microphone, push-to-talk, local Whisper
  camera.py     webcam snapshot for look (opt-in with --camera)
  tap.py        macOS event tap shared by guard and push-to-talk
app/            the Mac app (Swift): menu bar, text box, progress panel
tests/          one test file per module, no macOS needed
```

## Develop

```bash
uv run pytest            # 70 tests, run anywhere (macOS calls are lazy-imported)
```

One feature or fix per commit; conventional commit messages (`feat:`, `fix:`, `fix(security):`).

## Status

Early. macOS only. Next: spoken replies, an on-screen cursor showing where Sewak will act,
voice in the Mac app, and a signed download.
