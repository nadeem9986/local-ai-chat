"""Tiny helper the F5 shortcut runs. Standard library only, starts instantly.
Tells the running assistant to start/stop listening. If it is not running, starts it."""
import os, socket, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SOCK = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "local-ai-chat.sock")

s = socket.socket(socket.AF_UNIX)
try:
    s.connect(SOCK)
    s.sendall(b"toggle\n")
except OSError:
    py = os.path.join(HERE, ".venv", "bin", "python")
    subprocess.Popen([py if os.path.exists(py) else sys.executable, os.path.join(HERE, "assistant.py"), "--autolisten"],
                     cwd=HERE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
