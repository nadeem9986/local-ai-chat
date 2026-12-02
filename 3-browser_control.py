"""Voice-driven control of a Chrome window through the Chrome DevTools Protocol.

CDP works the same on Wayland and X11 because it talks to the browser itself, not to the
screen. We start Chrome with its own profile folder and a debugging port, then drive it.
"""
import difflib
import os
import re
import shutil
import subprocess
import time
from urllib.parse import quote_plus

PORT = int(os.environ.get("LAC_CDP_PORT", "9222"))
PROFILE = os.path.expanduser(os.environ.get("LAC_PROFILE", "~/local-ai-chat-browser"))  # not hidden: snap Chromium can't use dot-folders
CHROME_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")

CLICKABLES = """() => {
  const sel = 'a,button,[role=button],[role=link],[role=tab],[role=menuitem],input[type=submit],input[type=button],summary';
  const out = []; let i = 0;
  document.querySelectorAll(sel).forEach(el => {
    const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
    if (r.width < 4 || r.height < 4 || cs.visibility === 'hidden' || cs.display === 'none') return;
    const t = (el.innerText || el.value || '').trim().replace(/\\s+/g, ' ');
    const parts = [t, el.getAttribute('aria-label'), el.title].filter(Boolean);
    if (!parts.length) return;
    el.setAttribute('data-lac', i);
    out.push({i, parts: parts.map(p => p.slice(0, 200)), top: r.top, left: r.left, inview: r.bottom > 0 && r.top < innerHeight, link: el.tagName === 'A'});
    i++;
  });
  return out;
}"""

ORD = {"first": 1, "1st": 1, "one": 1, "1": 1, "second": 2, "2nd": 2, "two": 2, "2": 2, "third": 3, "3rd": 3, "three": 3, "3": 3,
       "fourth": 4, "4th": 4, "four": 4, "4": 4, "fifth": 5, "5th": 5, "five": 5, "5": 5}


def norm(s):
    return re.sub(r"[^a-z0-9 ]+", "", s.lower()).strip()


def score(target, part):
    t, p = norm(target), norm(part)
    if not t or not p:
        return 0
    if t == p:
        return 1.0
    if t in p:
        return 0.88 + 0.1 * len(t) / len(p)
    return difflib.SequenceMatcher(None, t, p).ratio() * 0.9


class Browser:
    def __init__(self):
        self.pw = None
        self.browser = None
        self.page = None

    # --- connection
    def _launch_chrome(self, url=None):
        exe = next((shutil.which(n) for n in CHROME_NAMES if shutil.which(n)), None)
        if not exe:
            raise RuntimeError("Chrome not found. Install google-chrome or chromium.")
        args = [exe, f"--remote-debugging-port={PORT}", f"--user-data-dir={PROFILE}", "--no-first-run", "--no-default-browser-check"]
        if os.environ.get("LAC_HEADLESS"):
            args += ["--headless=new", "--no-sandbox"]
        args.append(url or "about:blank")
        subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    def ensure(self, url=None):
        from playwright.sync_api import sync_playwright
        if self.pw is None:
            self.pw = sync_playwright().start()
        for attempt in range(2):
            if self.browser is None or not self.browser.is_connected():
                try:
                    self.browser = self.pw.chromium.connect_over_cdp(f"http://127.0.0.1:{PORT}")
                except Exception:
                    if attempt == 1:
                        raise
                    self._launch_chrome(url)
                    for _ in range(40):
                        time.sleep(0.25)
                        try:
                            self.browser = self.pw.chromium.connect_over_cdp(f"http://127.0.0.1:{PORT}")
                            break
                        except Exception:
                            pass
            if self.browser and self.browser.is_connected():
                break
        ctx = self.browser.contexts[0] if self.browser.contexts else self.browser.new_context()
        pages = [p for p in ctx.pages if not p.is_closed()]
        self.page = self.page if (self.page and not self.page.is_closed()) else (pages[-1] if pages else ctx.new_page())
        return self.page

    # --- actions
    def goto(self, url):
        p = self.ensure(url)
        if p.url in ("about:blank", "chrome://newtab/") or p.url.startswith("chrome://") or p.url != url:
            p.goto(url, wait_until="domcontentloaded")
        p.bring_to_front()

    def scroll(self, direction, amount=0.8):
        p = self.ensure()
        if direction == "top":
            p.evaluate("window.scrollTo({top:0,behavior:'smooth'})")
        elif direction == "bottom":
            p.evaluate("window.scrollTo({top:document.body.scrollHeight,behavior:'smooth'})")
        else:
            sign = 1 if direction == "down" else -1
            p.evaluate(f"window.scrollBy({{top:{sign}*innerHeight*{amount},behavior:'smooth'}})")

    def click_named(self, name):
        p = self.ensure()
        items = p.evaluate(CLICKABLES)
        best, best_s = None, 0
        for it in items:
            s = max(score(name, part) for part in it["parts"]) + (0.02 if it["inview"] else 0)
            if s > best_s:
                best, best_s = it, s
        if not best or best_s < 0.6:
            return None
        loc = p.locator(f'[data-lac="{best["i"]}"]').first
        loc.scroll_into_view_if_needed(timeout=3000)
        loc.click(timeout=4000)
        return best["parts"][0][:60]

    def click_nth(self, n):
        p = self.ensure()
        items = [i for i in p.evaluate(CLICKABLES) if i["link"] and i["inview"] and len(i["parts"][0]) >= 15]
        items.sort(key=lambda i: (round(i["top"] / 40), i["left"]))
        if n > len(items):
            return None
        it = items[n - 1]
        p.locator(f'[data-lac="{it["i"]}"]').first.click(timeout=4000)
        return it["parts"][0][:60]

    def type_text(self, text, enter=False):
        p = self.ensure()
        p.keyboard.type(text, delay=20)
        if enter:
            p.keyboard.press("Enter")

    def search_box(self, text):
        p = self.ensure()
        sel = 'input[type=search],input[name=q],input[name=search_query],input[aria-label*=Search i],input[placeholder*=Search i]'
        box = p.locator(sel).first
        if box.count() == 0:
            p.goto("https://www.google.com/search?q=" + quote_plus(text), wait_until="domcontentloaded")
            return "Google"
        box.click()
        box.fill(text)
        p.keyboard.press("Enter")
        return "the page's search box"

    def key(self, k):
        self.ensure().keyboard.press(k)

    def back(self):
        self.ensure().go_back()

    def forward(self):
        self.ensure().go_forward()

    def reload(self):
        self.ensure().reload()

    def new_tab(self, url=None):
        p = self.ensure()
        self.page = p.context.new_page()
        if url:
            self.page.goto(url, wait_until="domcontentloaded")
        self.page.bring_to_front()

    def close_tab(self):
        p = self.ensure()
        ctx = p.context
        p.close()
        rest = [x for x in ctx.pages if not x.is_closed()]
        self.page = rest[-1] if rest else None

    def next_tab(self):
        p = self.ensure()
        pages = [x for x in p.context.pages if not x.is_closed()]
        self.page = pages[(pages.index(p) + 1) % len(pages)]
        self.page.bring_to_front()

    def zoom(self, delta):
        p = self.ensure()
        p.evaluate(f"document.body.style.zoom=((parseFloat(document.body.style.zoom)||1)+({delta})).toString()")
