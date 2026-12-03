"""Local AI Chat: LLM + free web search + speech-to-text + open-site commands.

By default everything runs on your machine (Ollama + faster-whisper); only web search
and page reading touch the internet. Put OPENAI_API_KEY in a local .env file and
answers + speech-to-text run on OpenAI instead, much faster on a slow laptop.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote_plus

import requests
from flask import Flask, Response, jsonify, request, send_from_directory

def load_env(path=".env"):
    """Read KEY=value lines from a local .env file (git-ignored, never committed)."""
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    except OSError:
        pass


load_env()

OLLAMA = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
OPENAI_KEY = os.environ.get("OPENAI_API_KEY", "")
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
PROVIDER = "openai" if OPENAI_KEY else "ollama"
DEFAULT_MODEL = os.environ.get("CHAT_MODEL") or (OPENAI_MODEL if PROVIDER == "openai" else "qwen2.5:3b")
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "base.en")
MAX_PAGES = 3
PAGE_CHARS = 1800

app = Flask(__name__, static_folder="static")

# ---------------------------------------------------------------- open sites
SITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com",
    "gmail": "https://mail.google.com", "github": "https://github.com",
    "linkedin": "https://www.linkedin.com", "whatsapp": "https://web.whatsapp.com",
    "chatgpt": "https://chatgpt.com", "twitter": "https://x.com", "x": "https://x.com",
    "facebook": "https://www.facebook.com", "instagram": "https://www.instagram.com",
    "reddit": "https://www.reddit.com", "netflix": "https://www.netflix.com",
    "amazon": "https://www.amazon.in", "flipkart": "https://www.flipkart.com",
    "maps": "https://maps.google.com", "google maps": "https://maps.google.com",
    "drive": "https://drive.google.com", "google drive": "https://drive.google.com",
    "stackoverflow": "https://stackoverflow.com", "stack overflow": "https://stackoverflow.com",
    "wikipedia": "https://www.wikipedia.org", "spotify": "https://open.spotify.com",
    "naukri": "https://www.naukri.com", "calendar": "https://calendar.google.com",
}
OPEN_RE = re.compile(r"^\s*(?:please\s+)?(?:open|launch|go to|goto|take me to|start)\s+(?:the\s+)?(.+?)\s*[.!?]*\s*$", re.I)
SEARCH_ON_RE = re.compile(r"^\s*(?:please\s+)?(?:search|find|look up|play)\s+(.+?)\s+(?:on|in)\s+(youtube|google|amazon|github|wikipedia|flipkart|maps)\s*[.!?]*\s*$", re.I)
SEARCH_URLS = {
    "youtube": "https://www.youtube.com/results?search_query=", "google": "https://www.google.com/search?q=",
    "amazon": "https://www.amazon.in/s?k=", "github": "https://github.com/search?q=",
    "wikipedia": "https://en.wikipedia.org/w/index.php?search=", "flipkart": "https://www.flipkart.com/search?q=",
    "maps": "https://www.google.com/maps/search/",
}


def parse_command(text):
    """Return (label, url) if the message is an open-site command, else None."""
    m = SEARCH_ON_RE.match(text)
    if m:
        q, site = m.group(1), m.group(2).lower()
        return f"{site.title()} search: {q}", SEARCH_URLS[site] + quote_plus(q)
    m = OPEN_RE.match(text)
    if not m:
        return None
    target = m.group(1).strip().lower()
    target = re.sub(r"\s+(please|now|for me)$", "", target)
    target = re.sub(r"\s+(website|site|app|page)$", "", target)
    if len(target.split()) > 4:
        return None  # looks like a normal sentence, not a site name
    if target in SITES:
        return target.title(), SITES[target]
    if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+(/\S*)?", target):
        return target, "https://" + target
    compact = target.replace(" ", "")
    if compact in SITES:
        return compact.title(), SITES[compact]
    return f"Google search: {target}", SEARCH_URLS["google"] + quote_plus(target)


def open_in_browser(url):
    if not url.startswith(("http://", "https://")):
        return False
    for exe in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        path = shutil.which(exe)
        if path:
            subprocess.Popen([path, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return True
    if shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    return webbrowser.open(url)


# ---------------------------------------------------------------- llm
def ollama_chat(messages, model, stream=True, num_predict=None, temperature=0.4):
    opts = {"temperature": temperature, "num_ctx": 4096}
    if num_predict:
        opts["num_predict"] = num_predict
    r = requests.post(f"{OLLAMA}/api/chat", json={"model": model, "messages": messages, "stream": stream, "options": opts},
                      stream=stream, timeout=600)
    r.raise_for_status()
    if not stream:
        return r.json()["message"]["content"]
    return r


def openai_chat(messages, model, stream=True, num_predict=None, temperature=0.4):
    body = {"model": model or OPENAI_MODEL, "messages": messages, "stream": stream, "temperature": temperature}
    if num_predict:
        body["max_tokens"] = num_predict
    r = requests.post("https://api.openai.com/v1/chat/completions",
                      headers={"Authorization": "Bearer " + OPENAI_KEY}, json=body, stream=stream, timeout=120)
    r.raise_for_status()
    if not stream:
        return r.json()["choices"][0]["message"]["content"]
    return r


def llm_chat(messages, model, stream=True, num_predict=None, temperature=0.4):
    if PROVIDER == "openai":
        return openai_chat(messages, model, stream, num_predict, temperature)
    return ollama_chat(messages, model, stream, num_predict, temperature)


def stream_tokens(r):
    """Yield text tokens from a streaming response: Ollama NDJSON or OpenAI SSE."""
    for line in r.iter_lines():
        if not line:
            continue
        if line.startswith(b"data:"):
            data = line[5:].strip()
            if data == b"[DONE]":
                break
            tok = json.loads(data).get("choices", [{}])[0].get("delta", {}).get("content", "")
        else:
            tok = json.loads(line).get("message", {}).get("content", "")
        if tok:
            yield tok


def openai_transcribe_file(path, filename="audio.wav"):
    with open(path, "rb") as fh:
        r = requests.post("https://api.openai.com/v1/audio/transcriptions",
                          headers={"Authorization": "Bearer " + OPENAI_KEY},
                          data={"model": "whisper-1"}, files={"file": (filename, fh)}, timeout=120)
    r.raise_for_status()
    return (r.json().get("text") or "").strip()


def llm_once(messages, model, num_predict=40):
    try:
        return llm_chat(messages, model, stream=False, num_predict=num_predict, temperature=0).strip()
    except Exception:
        return ""


CURRENT_WORDS = re.compile(r"\b(latest|today|tonight|now|current|currently|news|price|weather|score|who is|who won|released?|202\d|this (week|year|month)|stock|rate|how much|near me|vs)\b", re.I)


def needs_search(text, model):
    if len(text.split()) <= 2 and not CURRENT_WORDS.search(text):
        return False
    ans = llm_once([
        {"role": "system", "content": "Reply with only YES or NO."},
        {"role": "user", "content": "Does answering this need up-to-date or specific facts from the internet (news, prices, people, products, recent events, how-to lookups)? "
         "Casual chat, writing, simple math and coding help are NO.\n\nMessage: " + text},
    ], model, num_predict=3)
    if ans:
        return ans.upper().startswith("Y")
    return bool(CURRENT_WORDS.search(text))


def make_query(text, history, model):
    if not history:
        return text
    convo = "\n".join(f"{m['role']}: {m['content'][:300]}" for m in history[-4:])
    q = llm_once([
        {"role": "system", "content": "Rewrite the last user message as one standalone web search query. Reply with only the query."},
        {"role": "user", "content": convo + "\nuser: " + text},
    ], model, num_predict=24)
    return q.strip('"\' \n') or text


# ---------------------------------------------------------------- web search
def web_search(query, n=5):
    """Free search through the ddgs library. Backends are flaky, so try several, twice."""
    import time
    from ddgs import DDGS
    query = query.strip().rstrip("?")
    for attempt in range(2):
        for backend in ("auto", "bing", "duckduckgo", "google", "yahoo", "brave"):
            try:
                res = DDGS().text(query, max_results=n, backend=backend)
                if res:
                    return [{"title": r.get("title", ""), "url": r.get("href", ""), "snippet": r.get("body", "")[:500]} for r in res]
            except Exception:
                continue
        time.sleep(1)
    return []


def read_page(item):
    try:
        import trafilatura
        r = requests.get(item["url"], timeout=8, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) LocalAIChat/1.0"})
        text = trafilatura.extract(r.text, include_comments=False, include_tables=False) or ""
        return text[:PAGE_CHARS]
    except Exception:
        return ""


def gather_sources(query):
    results = web_search(query)
    if not results:
        return []
    with ThreadPoolExecutor(MAX_PAGES) as ex:
        texts = list(ex.map(read_page, results[:MAX_PAGES]))
    for i, r in enumerate(results):
        r["text"] = (texts[i] if i < len(texts) and texts[i] else r["snippet"])
    return results[:MAX_PAGES + 1]


# ---------------------------------------------------------------- routes
def ev(**kw):
    return json.dumps(kw) + "\n"


@app.get("/")
def index():
    return send_from_directory("static", "index.html")


@app.get("/api/models")
def models():
    if PROVIDER == "openai":
        opts = [OPENAI_MODEL] + [m for m in ("gpt-4o-mini", "gpt-4o") if m != OPENAI_MODEL]
        return jsonify(ok=True, models=opts, default=OPENAI_MODEL)
    try:
        names = [m["name"] for m in requests.get(f"{OLLAMA}/api/tags", timeout=3).json().get("models", [])]
        return jsonify(ok=True, models=names, default=DEFAULT_MODEL)
    except Exception:
        return jsonify(ok=False, models=[], default=DEFAULT_MODEL)


@app.post("/api/chat")
def chat():
    data = request.get_json(force=True)
    text = (data.get("message") or "").strip()
    history = data.get("history") or []
    mode = data.get("search", "auto")
    model = data.get("model") or DEFAULT_MODEL

    def run():
        if not text:
            return
        cmd = parse_command(text)
        if cmd:
            label, url = cmd
            ok = open_in_browser(url)
            yield ev(type="action", label=label, url=url, ok=ok)
            yield ev(type="token", text=(f"Opening {label} in Chrome." if ok else f"Couldn't start a browser. Open it yourself: {url}"))
            yield ev(type="done")
            return
        sources = []
        do_search = mode == "on" or (mode == "auto" and needs_search(text, model))
        if do_search:
            yield ev(type="status", text="Searching the web...")
            query = make_query(text, history, model)
            yield ev(type="query", text=query)
            sources = gather_sources(query)
            if sources:
                yield ev(type="sources", items=[{"n": i + 1, "title": s["title"], "url": s["url"]} for i, s in enumerate(sources)])
            else:
                yield ev(type="status", text="Web search returned nothing, answering from the model only.")
        if sources:
            ctx = "\n\n".join(f"[{i+1}] {s['title']} ({s['url']})\n{s['text']}" for i, s in enumerate(sources))
            system = ("You are a helpful assistant. Answer the user's question using the web results below. "
                      "Cite the results you use with their number like [1]. If the results do not contain the answer, say so. Be concise.\n\nWEB RESULTS:\n" + ctx)
        else:
            system = "You are a helpful, concise assistant running locally on the user's computer."
        msgs = [{"role": "system", "content": system}] + [{"role": m["role"], "content": m["content"]} for m in history[-8:]] + [{"role": "user", "content": text}]
        yield ev(type="status", text=f"Thinking ({model})...")
        try:
            for tok in stream_tokens(llm_chat(msgs, model)):
                yield ev(type="token", text=tok)
        except Exception as e:
            if PROVIDER == "openai":
                yield ev(type="error", text=f"OpenAI request failed ({e.__class__.__name__}). Check OPENAI_API_KEY in .env and your credit balance.")
            else:
                yield ev(type="error", text=f"Could not reach Ollama or the model '{model}'. Is `ollama serve` running and the model pulled? ({e.__class__.__name__})")
        yield ev(type="done")

    return Response(run(), mimetype="application/x-ndjson")


_whisper = None


@app.post("/api/stt")
def stt():
    global _whisper
    f = request.files.get("audio")
    if not f:
        return jsonify(error="no audio"), 400
    suffix = os.path.splitext(f.filename or "")[1] or ".webm"
    tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
    tmp.close()
    f.save(tmp.name)
    try:
        if PROVIDER == "openai":
            return jsonify(text=openai_transcribe_file(tmp.name, "audio" + suffix))
        if _whisper is None:
            from faster_whisper import WhisperModel
            _whisper = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
        segs, _ = _whisper.transcribe(tmp.name, beam_size=1, vad_filter=True)
        return jsonify(text=" ".join(s.text.strip() for s in segs).strip())
    finally:
        os.unlink(tmp.name)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    print(f"Local AI Chat: http://127.0.0.1:{port}  ({PROVIDER}, model {DEFAULT_MODEL})")
    app.run(host="127.0.0.1", port=port, threaded=True)
