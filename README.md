# Local AI Chat

A free, local AI assistant for Ubuntu. Two ways to use it:

1. **Voice assistant (floating window).** Press **F5**, speak, and it opens Chrome and controls the page: "open youtube", "search for lofi music", "scroll down", "click subscribe", "click the second video", "go back".
2. **Chat web page** (green Material UI). Type or use the mic. Questions that need current facts search the web, read the top pages, and answer with numbered sources.

By default everything is free and runs on your machine: Ollama (LLM), faster-whisper (speech to text, offline), ddgs (web search, no key). On a slow laptop this is the slow part. With an OpenAI API key in a local `.env` file, answers and speech-to-text run on OpenAI's servers instead and feel instant (see **Fast mode** below).

## How it works

```
F5 -> mic -> faster-whisper (offline) -> text
text -> command? (scroll / click / open / search / tabs)  -> Chrome via DevTools Protocol
     -> otherwise a question -> (web search + read pages if needed) -> Ollama model -> answer in the window
```

(With an OpenAI key in `.env`, OpenAI replaces faster-whisper and the Ollama model in that diagram.), not by faking mouse clicks on the screen. That is why scroll and click work the same on Wayland and X11. The assistant starts its own Chrome window with a separate profile folder (`~/local-ai-chat-browser`), so you log in to sites once inside that window.

## Install (Ubuntu)

```bash
sudo apt update && sudo apt install -y python3-venv python3-tk libportaudio2 curl git

# local LLM (uses the GTX 1650 automatically if the NVIDIA driver is installed)
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:3b

git clone https://github.com/nadeem9986/local-ai-chat.git
cd local-ai-chat
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Google Chrome must be installed (Chromium also works).

## Run

```bash
./run.sh            # voice assistant, floating window
./run.sh terminal   # voice assistant in the terminal (Enter toggles listening)
./run.sh web        # chat web page on http://127.0.0.1:5000
```

`run.sh` sets itself up on first run: it creates a Python 3.12 environment (Python 3.13/3.14 crash with the speech libraries) and installs the packages. If you get `Permission denied`, the script is not marked runnable yet. Fix it once, then run:

```bash
chmod +x run.sh && ./run.sh
```

### Fast mode with your OpenAI key (recommended)

The local model is what makes answers slow on a small laptop. With an OpenAI API key, answers and speech-to-text run on OpenAI's servers instead, so they come back in a second or two. The key stays on your machine, in a git-ignored `.env` file:

```bash
cp .env.example .env
nano .env     # paste your key after OPENAI_API_KEY= then save (Ctrl+O, Enter, Ctrl+X)
./run.sh      # says "Fast mode: using the OpenAI key from .env"
```

Get a key at https://platform.openai.com/api-keys. Costs with the default `gpt-4o-mini` are tiny (a question is a fraction of a cent). Ollama is not needed in this mode. Delete `.env` to go back to fully local mode.

### First run takes a while

The first run installs packages, then downloads the speech model (about 150 MB, once). You may see "Warning: You are sending unauthenticated requests to the HF Hub". That warning is harmless. Just wait until it finishes. Later runs start fast.

### Coffee break

While the model downloads: make a coffee, stretch, look out of the window, or watch one lofi video. By the time the cup is half empty, the assistant is ready. Then press **F5** and say "open youtube".

### F5 from anywhere

The floating window reacts to F5 when it is focused. To make F5 work from any window (including Chrome), run once:

```bash
./install_hotkey.sh F5
```

This adds a GNOME keyboard shortcut. It works on Wayland, which blocks normal apps from reading global keys. If the assistant is closed, F5 starts it. **Side effect:** F5 will stop refreshing pages in other apps. Use another key if that bothers you: `./install_hotkey.sh F9`.

Press F5 once: it keeps listening (the mic button turns red). Say a command, wait for it to finish, say the next one. Say "stop listening" or press F5 again to stop.

## Voice commands

| Say | Does |
|---|---|
| open youtube / open github.com | opens the site in the controlled Chrome |
| search lofi music on youtube | site search |
| search for rust | uses the page's own search box |
| scroll down / scroll up / scroll down a lot | scrolls |
| scroll to the bottom / scroll to top | jumps |
| click subscribe / click the sign in button | clicks the visible button or link with the closest matching text |
| click the second video / click third result | clicks the Nth link on screen |
| type hello world, press enter | types into the focused field |
| go back / refresh / new tab / close tab / next tab / zoom in | browser controls |
| anything else | treated as a question to the model |

## Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `CHAT_MODEL` | `qwen2.5:3b` (local) / `gpt-4o-mini` (fast mode) | model used for answers |
| `OPENAI_API_KEY` | _(empty)_ | put it in `.env`, not here. Enables fast mode |
| `OPENAI_MODEL` | `gpt-4o-mini` | OpenAI model in fast mode. `gpt-4o` is smarter, costs more |
| `WHISPER_MODEL` | `base.en` | `tiny.en` is faster, `small.en` is more accurate |
| `LAC_PROFILE` | `~/local-ai-chat-browser` | Chrome profile folder |

## Known limits

- Clicking finds buttons and links by their visible text or label. Icon-only buttons with no label cannot be clicked by name. Elements inside iframes and some custom widgets are not seen.
- Control only works in the Chrome window the assistant started, not in other browser windows.
- A 3B model is weaker than ChatGPT. Web search is what keeps its answers accurate.
- The floating window asks for "always on top". If GNOME ignores it, right-click the window title bar and choose "Always on Top".
- Speech recognition is tuned for English.
