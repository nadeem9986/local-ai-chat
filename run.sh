#!/usr/bin/env bash
# ./run.sh            voice assistant with floating window
# ./run.sh terminal   voice assistant in the terminal
# ./run.sh web        text chat web page at http://127.0.0.1:5000
# First run sets everything up by itself (Python 3.12 venv, packages). No manual install needed.
set -e
cd "$(dirname "$0")"
PYVER=3.12
PY=.venv/bin/python

# 1. uv (small tool that can fetch Python 3.12 without sudo)
if ! command -v uv >/dev/null 2>&1; then
  export PATH="$HOME/.local/bin:$PATH"
  if ! command -v uv >/dev/null 2>&1; then
    echo "Installing uv (one time)..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
  fi
fi

# 2. venv must be Python 3.12 (3.13/3.14 crash with the speech libraries). Rebuild if it is not.
if [ ! -x "$PY" ] || [ "$($PY -c 'import sys;print("%d.%d"%sys.version_info[:2])' 2>/dev/null)" != "$PYVER" ]; then
  echo "Creating Python $PYVER environment (one time)..."
  rm -rf .venv
  uv venv --python "$PYVER" .venv
  rm -f .venv/.deps-ok
fi

# 3. packages (reinstalled only when requirements.txt changes)
if [ ! -f .venv/.deps-ok ] || [ requirements.txt -nt .venv/.deps-ok ]; then
  echo "Installing packages (one time)..."
  uv pip install --python "$PY" -r requirements.txt
  touch .venv/.deps-ok
fi

# 4. microphone library (only needed for voice modes)
if [ "$1" != "web" ] && ! "$PY" -c 'import sounddevice' >/dev/null 2>&1; then
  echo "Microphone library missing. Run once:  sudo apt install -y libportaudio2   then ./run.sh again"
  exit 1
fi

export PYTHONFAULTHANDLER=1
if grep -q '^OPENAI_API_KEY=.\+' .env 2>/dev/null; then
  echo "Fast mode: using the OpenAI key from .env"
fi
case "$1" in
  web) exec $PY app.py ;;
  terminal) exec $PY assistant.py --terminal ;;
  *) exec $PY assistant.py ;;
esac
