"""Voice assistant: press F5, talk, it opens Chrome and controls the page. Floating window shows status.

  python assistant.py            floating desktop window (F5 or the mic button toggles listening)
  python assistant.py --terminal terminal mode (press Enter to toggle listening)
  python assistant.py --say "scroll down"   run one text command (for testing, no microphone)
"""
import json
import os
import queue
import re
import socket
import sys
import threading
import time

import app as core
from browser_control import Browser
from commands import clean, run_command

SOCK = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "local-ai-chat.sock")
RATE = 16000
STOP_WORDS = {"stop listening", "stop", "exit", "quit", "goodbye", "sleep"}


# ------------------------------------------------------------ voice commands (shared with the chat page: commands.py)
def ask_model(text, model):
    sources = []
    if core.needs_search(text, model):
        sources = core.gather_sources(text)
    if sources:
        ctx = "\n\n".join(f"[{i+1}] {s['title']} ({s['url']})\n{s['text']}" for i, s in enumerate(sources))
        system = "Answer using the web results. Cite like [1]. Be very concise (2-3 sentences).\n\n" + ctx
    else:
        system = "You are a concise voice assistant. Answer in 1-3 sentences. You can open websites and control the browser for the user; never say you cannot."
    r = core.llm_chat([{"role": "system", "content": system}, {"role": "user", "content": text}], model, stream=False, num_predict=250)
    return r.strip() + ("\nSources: " + ", ".join(s["url"] for s in sources[:3]) if sources else "")


# ------------------------------------------------------------ audio
def record_utterance(is_active, level_cb=None):
    """Record from the default mic until ~1s of silence after speech. Returns float32 array or None."""
    import numpy as np
    import sounddevice as sd
    block = int(RATE * 0.1)
    frames, started, quiet, waited = [], False, 0, 0
    floor = None
    with sd.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=block) as st:
        while is_active():
            data, _ = st.read(block)
            x = data[:, 0]
            rms = float(np.sqrt(np.mean(x ** 2)))
            if floor is None:
                floor = rms
            thr = max(0.012, floor * 3)
            if level_cb:
                level_cb(rms)
            if rms > thr:
                started, quiet = True, 0
                frames.append(x)
            elif started:
                frames.append(x)
                quiet += 1
                if quiet >= 10:
                    break
            else:
                floor = 0.9 * floor + 0.1 * rms
                waited += 1
                if waited > 100:
                    return None  # nobody spoke for 10 s; caller loops again
            if len(frames) > 200:
                break
    return np.concatenate(frames) if started and frames else None


def transcribe(audio):
    import numpy as np
    samples = np.asarray(audio, dtype="float32")
    if core.PROVIDER == "openai":
        import tempfile
        import wave
        pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2")
        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        tmp.close()
        with wave.open(tmp.name, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(pcm.tobytes())
        try:
            return core.openai_transcribe_file(tmp.name, "audio.wav")
        finally:
            os.unlink(tmp.name)
    from faster_whisper import WhisperModel
    if not hasattr(transcribe, "m"):
        transcribe.m = WhisperModel(core.WHISPER_MODEL, device="cpu", compute_type="int8")
    segs, _ = transcribe.m.transcribe(samples, beam_size=1, language="en", vad_filter=True)
    return " ".join(s.text.strip() for s in segs).strip()


# ------------------------------------------------------------ engine
class Engine:
    def __init__(self, ui):
        self.ui = ui  # callable(status, heard=None, reply=None)
        self.active = False
        self.br = Browser()
        self.model = core.DEFAULT_MODEL
        self.cmds = queue.Queue()
        threading.Thread(target=self.loop, daemon=True).start()

    def toggle(self):
        self.cmds.put("toggle")

    def say(self, text):
        self.cmds.put(("text", text))

    def handle(self, text):
        self.ui("Working...", heard=text)
        try:
            reply, done = run_command(text, self.br, self.model)
            if not done:
                self.ui("Thinking...", heard=text)
                reply = ask_model(text, self.model)
        except Exception as e:
            reply = f"Error: {e.__class__.__name__}: {str(e)[:160]}"
        self.ui("Listening..." if self.active else "Idle (press F5)", heard=text, reply=reply)

    def loop(self):
        while True:
            try:
                item = self.cmds.get(timeout=0.05)
            except queue.Empty:
                item = None
            if item == "toggle":
                self.active = not self.active
                self.ui("Listening..." if self.active else "Idle (press F5)")
            elif isinstance(item, tuple):
                self.handle(item[1])
            if self.active and item is None:
                try:
                    audio = record_utterance(lambda: self.active)
                    if audio is None:
                        continue
                    self.ui("Transcribing...")
                    text = transcribe(audio)
                    if len(text) < 2 or re.fullmatch(r"[\W\d_]*", text):
                        self.ui("Listening...")
                        continue
                    if clean(text) in STOP_WORDS:
                        self.active = False
                        self.ui("Idle (press F5)", heard=text)
                        continue
                    self.handle(text)
                except Exception as e:
                    self.active = False
                    self.ui(f"Mic/STT error: {str(e)[:100]}")


def socket_server(engine):
    try:
        os.unlink(SOCK)
    except OSError:
        pass
    s = socket.socket(socket.AF_UNIX)
    s.bind(SOCK)
    s.listen(4)
    while True:
        c, _ = s.accept()
        if c.recv(64).strip() == b"toggle":
            engine.toggle()
        c.close()


# ------------------------------------------------------------ GUI
def gui(autolisten=False):
    import tkinter as tk
    G, G2, GL = "#2e7d32", "#1b5e20", "#e8f5e9"
    root = tk.Tk()
    root.title("Local AI Chat")
    root.geometry("360x190+40+40")
    root.attributes("-topmost", True)
    root.configure(bg=G)
    q = queue.Queue()
    state = {"status": "Idle (press F5)", "heard": "", "reply": ""}

    def ui(status, heard=None, reply=None):
        q.put((status, heard, reply))

    eng = Engine(ui)
    threading.Thread(target=socket_server, args=(eng,), daemon=True).start()
    top = tk.Frame(root, bg=G); top.pack(fill="x", padx=10, pady=(8, 2))
    st = tk.Label(top, text=state["status"], bg=G, fg="white", font=("Sans", 12, "bold"), anchor="w"); st.pack(side="left", fill="x", expand=True)
    mic = tk.Button(top, text="🎤", command=eng.toggle, bg="white", fg=G2, relief="flat", font=("Sans", 12)); mic.pack(side="right")
    body = tk.Frame(root, bg=GL); body.pack(fill="both", expand=True, padx=8, pady=(2, 8))
    heard = tk.Label(body, text="", bg=GL, fg=G2, font=("Sans", 10, "italic"), wraplength=330, justify="left", anchor="w"); heard.pack(fill="x", padx=6, pady=(6, 0))
    reply = tk.Label(body, text="Say: open youtube, scroll down, click subscribe, search for lofi...", bg=GL, fg="#1c2b1d", font=("Sans", 10), wraplength=330, justify="left", anchor="nw")
    reply.pack(fill="both", expand=True, padx=6, pady=4)
    root.bind("<F5>", lambda e: eng.toggle())

    def poll():
        try:
            while True:
                s, h, r = q.get_nowait()
                st.config(text=s)
                mic.config(bg="#c62828" if s.startswith("Listening") else "white")
                if h is not None:
                    heard.config(text="Heard: " + h)
                if r is not None:
                    reply.config(text=r)
        except queue.Empty:
            pass
        root.after(100, poll)

    poll()
    if autolisten:
        eng.toggle()
    root.mainloop()


def terminal():
    def ui(status, heard=None, reply=None):
        print(f"[{status}]" + (f" heard: {heard}" if heard else "") + (f"\n  -> {reply}" if reply else ""), flush=True)
    eng = Engine(ui)
    threading.Thread(target=socket_server, args=(eng,), daemon=True).start()
    print("Press Enter to start/stop listening. Type a command to run it as text. Ctrl+C quits.")
    while True:
        line = sys.stdin.readline()
        if not line:
            break
        line = line.strip()
        eng.toggle() if not line else eng.say(line)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["--say"]:
        done = threading.Event()
        def ui(status, heard=None, reply=None):
            if reply is not None:
                print("REPLY:", reply, flush=True); done.set()
        e = Engine(ui)
        for cmd in a[1:]:
            done.clear(); e.say(cmd); done.wait(60)
    elif "--terminal" in a:
        terminal()
    else:
        gui("--autolisten" in a)
