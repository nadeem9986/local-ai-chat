#!/usr/bin/env bash
# ./run.sh            voice assistant with floating window
# ./run.sh terminal   voice assistant in the terminal
# ./run.sh web        text chat web page at http://127.0.0.1:5000
cd "$(dirname "$0")"
case "$1" in
  web) .venv/bin/python app.py ;;
  terminal) .venv/bin/python assistant.py --terminal ;;
  *) .venv/bin/python assistant.py ;;
esac
