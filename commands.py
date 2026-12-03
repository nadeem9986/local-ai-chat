"""Plain-language commands shared by the voice assistant and the chat page.

parse_command(text) understands "open youtube", "can u open youtube for rm", "play lofi on youtube",
"search cats on google" and similar, including small typos. run_command(text, br, model) also handles
page control (scroll, click, back, tabs, zoom) through the Chrome window that browser_control.py drives.
"""
import difflib
import re
from urllib.parse import quote_plus, urlparse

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
ALIASES = {
    "yt": "youtube", "you tube": "youtube", "utube": "youtube", "insta": "instagram", "ig": "instagram",
    "fb": "facebook", "mail": "gmail", "email": "gmail", "g mail": "gmail", "gh": "github", "git hub": "github",
    "wiki": "wikipedia", "gpt": "chatgpt", "chat gpt": "chatgpt", "so": "stackoverflow", "map": "maps",
    "gdrive": "drive", "whats app": "whatsapp", "insta gram": "instagram", "linked in": "linkedin",
}
SEARCH_URLS = {
    "youtube": "https://www.youtube.com/results?search_query=", "google": "https://www.google.com/search?q=",
    "amazon": "https://www.amazon.in/s?k=", "github": "https://github.com/search?q=",
    "wikipedia": "https://en.wikipedia.org/w/index.php?search=", "flipkart": "https://www.flipkart.com/search?q=",
    "maps": "https://www.google.com/maps/search/", "google maps": "https://www.google.com/maps/search/",
    "spotify": "https://open.spotify.com/search/", "reddit": "https://www.reddit.com/search/?q=",
    "linkedin": "https://www.linkedin.com/search/results/all/?keywords=",
    "twitter": "https://x.com/search?q=", "x": "https://x.com/search?q=",
    "stackoverflow": "https://stackoverflow.com/search?q=", "stack overflow": "https://stackoverflow.com/search?q=",
}

LEAD = (r"hey|hi|hello|ok|okay|yo|so|pls|plz|please|kindly|can|could|would|will|you|u|ya|just|go ahead and|"
        r"i want you to|i want to|i wanna|i need you to|i need to|i would like to|i'd like to|id like to|i d like to|"
        r"lets|let's|let us|computer|assistant|try to|try and|also|then|now")
TRAIL = (r"please|pls|plz|now|right now|for me|for rm|for mw|for ne|for us|4 me|fr me|fo me|real quick|quickly|"
         r"asap|again|thanks|thank you|thx|in chrome|in the browser|in browser|in a new tab|in new tab|in another tab")


def clean(text):
    t = re.sub(r"[^\w\s.'-]", " ", text.lower()).strip()
    t = re.sub(r"\s+", " ", t)
    for _ in range(8):
        n = re.sub(rf"^(?:{LEAD})\s+", "", t).strip()
        n = re.sub(rf"\s+(?:{TRAIL})$", "", n).strip(" .")
        if n == t:
            break
        t = n
    return t.strip(" .")


def _site(name):
    """Map a spoken site name (with typos) to a key of SITES, or None."""
    n = re.sub(r"^(the|google's)\s+", "", name.strip().lower())
    n = re.sub(r"\s+(website|site|app|page|tab|dot com|com)$", "", n).strip()
    if n in SITES:
        return n
    if n in ALIASES:
        return ALIASES[n]
    c = n.replace(" ", "")
    if c in SITES:
        return c
    if c in ALIASES:
        return ALIASES[c]
    if len(c) >= 5 and len(n.split()) <= 2:
        hit = difflib.get_close_matches(c, [k.replace(" ", "") for k in SITES if len(k) > 3], n=1, cutoff=0.8)
        if hit:
            return next(k for k in SITES if k.replace(" ", "") == hit[0])
    return None


def _search_url(site, q):
    if site in SEARCH_URLS:
        return SEARCH_URLS[site] + quote_plus(q)
    host = urlparse(SITES[site]).netloc
    return SEARCH_URLS["google"] + quote_plus(f"{q} site:{host}")


def _fix_verb(t):
    first, _, rest = t.partition(" ")
    if first in ("open", "launch", "search", "play", "visit", "find", "watch", "goto", "go", "take", "show"):
        return t
    hit = difflib.get_close_matches(first, ["open", "launch", "search", "play", "visit"], n=1, cutoff=0.74)
    return (hit[0] + " " + rest).strip() if hit and rest else t


SITE_NAMES = r"[a-z][a-z .]{1,24}?"
VERB_SEARCH = r"(?:search|find|look up|lookup|look for|play|watch|show me|show)"
OPEN_VERB = r"(?:open|launch|go to|goto|take me to|visit|start|bring up|pull up|head to|navigate to|load|show me)"


def parse_command(text):
    """Return (label, url) if the message is an open/search command, else None."""
    t = _fix_verb(clean(text))
    if not t or len(t.split()) > 14:
        return None
    # "play lofi on youtube", "search cats on google", "look up X in wikipedia"
    m = re.match(rf"^{VERB_SEARCH}\s+(?:for\s+)?(.+?)\s+(?:on|in|at|using|from|via|with)\s+(?:the\s+)?({SITE_NAMES})$", t)
    if m:
        site = _site(m.group(2))
        if site:
            q = m.group(1).strip()
            return f"{site.title()} search: {q}", _search_url(site, q)
    # "open youtube and search lofi", "youtube search lofi", "search youtube for lofi", "go to youtube and play lofi"
    m = (re.match(rf"^(?:{OPEN_VERB}\s+)?(?:the\s+)?({SITE_NAMES})\s+(?:and\s+|then\s+)?(?:search|search for|find|look up|play|watch)\s+(?:for\s+)?(.+)$", t)
         or re.match(rf"^(?:search|find|look up)\s+(?:the\s+)?({SITE_NAMES})\s+for\s+(.+)$", t))
    if m:
        site = _site(m.group(1))
        if site:
            q = m.group(2).strip()
            return f"{site.title()} search: {q}", _search_url(site, q)
    # "play lofi music" (no site) -> YouTube
    m = re.match(r"^(?:play|watch)\s+(.+)$", t)
    if m and len(t.split()) <= 9 and not _site(m.group(1)):
        q = m.group(1).strip()
        return f"YouTube search: {q}", _search_url("youtube", q)
    m = re.match(rf"^{OPEN_VERB}\s+(?:the\s+)?(.+?)$", t)
    if not m:
        return None
    target = m.group(1).strip()
    target = re.sub(r"\s+(?:and|then)\s+.*$", "", target) if _site(re.split(r"\s+(?:and|then)\s+", target)[0]) else target
    if len(target.split()) > 4:
        return None  # looks like a normal sentence, not a site name
    site = _site(target)
    if site:
        return site.title(), SITES[site]
    tt = re.sub(r"\s+(website|site|app|page)$", "", target)
    if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+(/\S*)?", tt):
        return tt, "https://" + tt
    return f"Google search: {tt}", SEARCH_URLS["google"] + quote_plus(tt)


# ------------------------------------------------------------ page control
from browser_control import ORD


def run_command(text, br, model, chat=False):
    """Returns (reply, handled_by_browser). chat=True (typed chat page) skips the loose voice-only commands
    (type, page search, select/choose, bare enter, zoom words) so normal questions are never mistaken for them."""
    t = clean(text)
    if not t:
        return "", True
    if chat and not re.match(r"^(scroll|page (down|up)|(go )?(to )?(the )?(top|bottom|end)\b|top of|bottom of|go back|go forward|back$|forward$|refresh|reload|new tab|close (this |the )?tab|next tab|switch tab|zoom (in|out)$|(click|tap)\b)", t):
        return None, False
    m = re.match(r"^scroll (down|up)(?: (a little|a bit|slightly|a lot|more|fully))?$", t) or re.match(r"^(?:page )(down|up)$", t)
    if m:
        amt = {"a little": 0.3, "a bit": 0.3, "slightly": 0.3, "a lot": 1.6, "more": 1.2, "fully": 1.6}.get(m.group(2) if m.lastindex and m.lastindex > 1 else None, 0.8)
        br.scroll(m.group(1), amt)
        return f"Scrolled {m.group(1)}.", True
    if re.match(r"^(scroll to (the )?top|go to (the )?top|top of (the )?page)$", t):
        br.scroll("top"); return "Scrolled to top.", True
    if re.match(r"^(scroll to (the )?(bottom|end)|go to (the )?(bottom|end)|bottom of (the )?page)$", t):
        br.scroll("bottom"); return "Scrolled to bottom.", True
    m = re.match(r"^(?:click|press|tap|select|hit|choose)(?: on)?(?: the)? (?:(first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th|one|two|three|four|five|\d) (?:result|video|link|one|item)|(.+?))(?: button| link| tab)?$", t)
    if m:
        if m.group(1):
            got = br.click_nth(ORD[m.group(1)])
            return (f"Clicked result {ORD[m.group(1)]}: {got}" if got else f"Couldn't find result {m.group(1)} on screen."), True
        target = re.sub(r"^(the )", "", m.group(2))
        if target in ("enter", "return"):
            br.key("Enter"); return "Pressed Enter.", True
        got = br.click_named(target)
        return (f"Clicked \"{got}\"." if got else f"Couldn't find a button or link called \"{target}\" on screen."), True
    m = re.match(r"^(?:type|write|enter) (.+)$", text.strip().lower().rstrip(".")) if re.match(r"^(type|write) ", t) else None
    if m:
        br.type_text(m.group(1)); return f"Typed: {m.group(1)}", True
    m = re.match(r"^search (?:for )?(.+?)(?: on (?:the )?(?:page|site|website))?$", t)
    if m and not re.search(r" on (youtube|google|amazon|github|wikipedia|flipkart|maps)$", t):
        where = br.search_box(m.group(1)); return f"Searched {where} for: {m.group(1)}", True
    if t in ("go back", "back"):
        br.back(); return "Went back.", True
    if t in ("go forward", "forward"):
        br.forward(); return "Went forward.", True
    if t in ("refresh", "reload", "refresh the page", "reload the page", "refresh page"):
        br.reload(); return "Reloaded.", True
    if t in ("new tab", "open new tab", "open a new tab"):
        br.new_tab(); return "Opened a new tab.", True
    if t in ("close tab", "close this tab", "close the tab"):
        br.close_tab(); return "Closed the tab.", True
    if t in ("next tab", "switch tab", "switch tab next"):
        br.next_tab(); return "Switched tab.", True
    if t in ("press enter", "enter", "submit"):
        br.key("Enter"); return "Pressed Enter.", True
    if t in ("zoom in", "bigger"):
        br.zoom(0.2); return "Zoomed in.", True
    if t in ("zoom out", "smaller"):
        br.zoom(-0.2); return "Zoomed out.", True
    cmd = None if chat else parse_command(text)
    if cmd:
        label, url = cmd
        br.goto(url)
        return f"Opened {label}.", True
    return None, False


