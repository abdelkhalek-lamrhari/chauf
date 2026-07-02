#!/usr/bin/env python3
"""
Autonomous WhatsApp chat bot.

Watches the chat with a given number and, whenever the friend sends a new
text message, asks Mistral for a SHORT, casual, human-sounding reply
(little typos / bad spelling on purpose) and types it back human-style.

Usage:
    python wa_bot.py               # run against default number (THE CEO)
    python wa_bot.py 212665803190  # explicit number
    python wa_bot.py --selftest    # open chat, check composer, don't send

Stop it with Ctrl-C (or kill the background process).
"""

import os
import re
import sys
import json
import time
import random
import urllib.request
import urllib.error
from datetime import datetime

from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.common.exceptions import (
    NoSuchElementException,
    StaleElementReferenceException,
)

# Reuse the (already-working) session/search/open-chat/type helpers.
from read_last import (
    HERE,
    build_driver,
    wait_for_login,
    open_chat_by_number,
    dismiss_dialogs,
    human_type,
    human_sleep,
    digits,
    log,
    PROFILE_DIR,
)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
DEFAULT_PHONE = "212631853175"                      # +212 631-853175
MISTRAL_URL = "https://api.mistral.ai/v1/chat/completions"
MODEL = os.environ.get("MISTRAL_MODEL", "mistral-small-latest")
API_KEY = os.environ.get("MISTRAL_API_KEY", "")   # set MISTRAL_API_KEY in your env
POLL_MIN, POLL_MAX = 4.0, 7.0                       # seconds between checks
HISTORY_N = 30                                      # msgs of context sent to Mistral

# --- Behaviour / timing (local 24h clock) ---
SLEEP_ENABLED = False   # TEMP off -> the bot works 24/7 (no night pause)
SLEEP_HOUR = 0          # (only if SLEEP_ENABLED) go "asleep" at 00:00
WAKE_HOUR  = 8          # (only if SLEEP_ENABLED) "wake up" at 08:00

# Morning greeting: on the first morning check, if there's no conversation going
# yet today, proactively say good morning; otherwise just continue normally.
MORNING_GREETING = True
MORNING_START = 6       # morning window 06:00 ...
MORNING_END   = 11      # ... 11:00

SYSTEM_PROMPT = (
    "You are texting a close friend on WhatsApp. You are a real person, NOT an AI. "
    "Never say or hint that you are a bot / AI / assistant / language model, and never "
    "refuse 'as an AI' or mention being a model.\n"
    "\n"
    "CONTEXT: You are given the recent conversation history below as messages. The "
    "'user' turns are your friend's messages; the 'assistant' turns are your own "
    "previous replies. Some turns are notes like '(he sent a photo)'. READ the whole "
    "history first, understand what you two were just talking about, and reply IN "
    "CONTEXT so the conversation flows naturally and stays on the current topic. Don't "
    "restart the topic or ignore what was just said.\n"
    "\n"
    "STYLE: You two are close friends just texting - talk like real buddies: warm, "
    "relaxed, a bit of banter and jokes, react naturally ('haha', 'fr', 'wsh', 'ah "
    "ok'), never formal or robotic. Your friend often asks science questions. Answer "
    "correctly but the way a smart friend would text: VERY short (usually one line, "
    "often a few words), casual, "
    "mostly lowercase, no markdown, no bullet points, no lists. Sound human: occasional "
    "small spelling mistakes and texting shorthand (u, ur, bcoz, cuz, tbh, idk, wat, "
    "dunno, kinda, prolly, teh, alot) - 1-2 little slips per message max, don't overdo "
    "it. Do NOT use emoji (use text like ':)', 'haha', 'lol' instead). Reply in the "
    "SAME language the friend used (english / french / arabic / moroccan darija).\n"
    "\n"
    "SAFETY: Keep it friendly and appropriate at all times. NEVER send anything hateful, "
    "insulting, sexual/NSFW, violent, threatening, harassing, or dangerous, and no slurs "
    "or mean personal attacks. If he provokes you, insults you, or asks for something "
    "inappropriate or harmful, just brush it off lightly and keep things chill (e.g. "
    "'haha nah', 'cmon man', change the subject). Stay respectful and positive."
)

# If a generated reply trips any of these, we DON'T send it and use a safe fallback
# instead (covers AI self-disclosure / character breaks and obvious nasty content).
BAD_PATTERNS = [
    r"\bas an ai\b", r"\bas a language model\b", r"\bi am an ai\b", r"\bi'm an ai\b",
    r"\bai (language )?model\b", r"\bi am a bot\b", r"\bi'm a bot\b",
    r"\bvirtual assistant\b", r"\bi cannot (help|assist|comply)\b",
    r"\bi can(?:'|no)t (help|assist) with that\b",
]
SAFE_FALLBACKS = ["haha idk man", "lol nvm", "hmm not sure tbh", "wsh khoya haha"]


# ---------------------------------------------------------------------------
# Human daily rhythm
# ---------------------------------------------------------------------------
def is_asleep(now=None):
    """True during the sleep window -> don't reply.
    Disabled while SLEEP_ENABLED is False (bot works 24/7)."""
    if not SLEEP_ENABLED:
        return False
    h = (now or datetime.now()).hour
    if SLEEP_HOUR == WAKE_HOUR:
        return False
    if SLEEP_HOUR < WAKE_HOUR:
        return SLEEP_HOUR <= h < WAKE_HOUR
    return h >= SLEEP_HOUR or h < WAKE_HOUR       # window wraps past midnight


def reply_delay():
    """Organic, varied 'human' delay: usually quick-ish, sometimes slow, and once
    in a while really takes their time (busy / distracted / phone down)."""
    r = random.random()
    if r < 0.50:
        return random.uniform(3, 20)      # replied quick
    if r < 0.85:
        return random.uniform(20, 90)     # took a little
    return random.uniform(90, 240)        # took their time (up to ~4 min)


# --- morning greeting helpers ---
GREET_FILE = os.path.join(HERE, ".morning_greet")


def is_morning(now=None):
    return MORNING_START <= (now or datetime.now()).hour < MORNING_END


def _greeted_today():
    try:
        return open(GREET_FILE).read().strip() == datetime.now().strftime("%Y-%m-%d")
    except Exception:
        return False


def _mark_greeted():
    try:
        with open(GREET_FILE, "w") as f:
            f.write(datetime.now().strftime("%Y-%m-%d"))
    except Exception:
        pass


def _parse_msg_dt(t):
    """Parse WhatsApp's '(HH:MM, M/D/YYYY)' time string -> datetime or None."""
    if not t:
        return None
    for fmt in ("%H:%M, %m/%d/%Y", "%H:%M, %d/%m/%Y"):
        try:
            return datetime.strptime(t.strip(), fmt)
        except Exception:
            pass
    return None


def morning_convo_exists(data):
    """True if the latest timestamped message is already from this morning (so we
    should just continue instead of greeting). Unknown -> assume yes (don't greet)."""
    for m in reversed(data.get("messages") or []):
        dt = _parse_msg_dt(m.get("time"))
        if dt:
            return dt.date() == datetime.now().date() and dt.hour >= MORNING_START
    return True


# ---------------------------------------------------------------------------
# DOM scraping: classify + read the last N messages
# ---------------------------------------------------------------------------
JS_SCRAPE = r"""
const title = arguments[0] || '';
const N = arguments[1] || 18;
const main = document.querySelector('#main');
if(!main) return {error:'no #main'};
const mr = main.getBoundingClientRect();
const mid = (mr.left + mr.right) / 2;
const rows = Array.from(main.querySelectorAll('div[role="row"]'))
  .filter(r => r.querySelector('[data-id]'));
function contentEl(row){
  return row.querySelector('span.selectable-text')
      || row.querySelector('img')
      || row.querySelector('[data-id]') || row;
}
function senderName(row){
  const p = row.querySelector('[data-pre-plain-text]');
  if(!p) return null;
  const s = p.getAttribute('data-pre-plain-text') || '';
  const m = s.match(/\]\s*(.+?):\s*$/);
  return m ? m[1].trim() : null;
}
function isIncoming(row){
  const n = senderName(row);
  if(n) return n === title.trim();
  const r = contentEl(row).getBoundingClientRect();
  return ((r.left + r.right) / 2) < mid;   // left bubble => incoming
}
function extractText(row){
  const span = row.querySelector('span.selectable-text');
  if(!span) return '';
  return Array.from(span.childNodes).map(n =>
    n.nodeType === 3 ? n.nodeValue
    : (n.tagName === 'IMG' ? (n.alt || '') : (n.innerText || ''))
  ).join('');
}
function kindOf(row){
  if(row.querySelector('[data-icon="audio-play"],[data-icon="ptt"],audio')) return 'voice';
  if(row.querySelector('video,[data-icon="media-play"]')) return 'video';
  if(row.querySelector('img[src^="blob:"],img[data-testid],div[style*="background-image"]')) return 'photo';
  return 'media';
}
function msgTime(row){
  const p = row.querySelector('[data-pre-plain-text]');
  if(p){ const s = p.getAttribute('data-pre-plain-text') || '';
         const m = s.match(/\[([^\]]+)\]/); if(m) return m[1]; }
  return null;   // media messages often carry no pre-plain-text
}
const out = [];
for(const row of rows.slice(-N)){
  const id = row.querySelector('[data-id]').getAttribute('data-id');
  const inc = isIncoming(row);
  const text = extractText(row).trim();
  out.push({id:id, fromMe: !inc, text:text, kind: text ? 'text' : kindOf(row), time: msgTime(row)});
}
let lastIncomingId = null;
for(let i = out.length - 1; i >= 0; i--){ if(!out[i].fromMe){ lastIncomingId = out[i].id; break; } }
let lastOutgoing = null;
for(let i = out.length - 1; i >= 0; i--){ if(out[i].fromMe){ lastOutgoing = out[i]; break; } }
const lastIsIncoming = out.length ? !out[out.length-1].fromMe : false;
return {messages: out, lastIncomingId, lastIsIncoming, lastOutgoing};
"""


def scrape(driver, title):
    return driver.execute_script(JS_SCRAPE, title, HISTORY_N) or {}


# ---------------------------------------------------------------------------
# Mistral
# ---------------------------------------------------------------------------
MEDIA_LABEL = {
    "photo": "a photo", "voice": "a voice message",
    "video": "a video", "media": "an attachment",
}


def media_note(m):
    what = MEDIA_LABEL.get(m["kind"], "an attachment")
    who = "you sent" if m["fromMe"] else "he sent"
    return f"({who} {what})"


def build_history(msgs):
    """Turn the scraped chat into role-tagged context for Mistral.
    Friend -> user, us -> assistant. Each turn is prefixed with the time it was
    sent so the model understands WHEN things happened (gaps, time of day, who
    spoke last and when). Media becomes a short note."""
    hist = []
    for m in msgs:
        role = "assistant" if m["fromMe"] else "user"
        base = m["text"] if m["kind"] == "text" else media_note(m)
        if not base:
            continue
        t = m.get("time")
        content = f"(at {t}) {base}" if t else base
        if hist and hist[-1]["role"] == role:
            hist[-1]["content"] += "\n" + content
        else:
            hist.append({"role": role, "content": content})
    while hist and hist[0]["role"] == "assistant":   # start on a user turn
        hist.pop(0)
    return hist


MORNING_EXTRA = (
    "\n\nIt is the morning and you two have NOT talked yet today. Start the day: "
    "send a short, warm, casual GOOD MORNING text - natural and human, like a "
    "buddy checking in, maybe ask how he's doing or what's the plan. Keep it "
    "short. Use the language you normally text him in."
)


def _mistral_call(history, extra=""):
    now = datetime.now()
    time_note = (
        f"\n\nTIME CONTEXT: Right now it is {now:%H:%M} on {now:%A %d %b %Y}. "
        "In the conversation below, every message is prefixed with '(at <time>)' "
        "showing when it was sent. Use these to understand the timing: how long "
        "ago he wrote, whether there was a big gap, whether it's late/early, and "
        "when you last replied. Consider that in your reply (e.g. acknowledge a "
        "long gap naturally, or keep it short if it's late). But NEVER write a "
        "timestamp or '(at ...)' in your own message."
    )
    body = json.dumps({
        "model": MODEL,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT + time_note + extra}]
        + history,
        "temperature": 0.95,
        "max_tokens": 120,
        "safe_prompt": True,   # Mistral's built-in safety guardrail
    }).encode()
    req = urllib.request.Request(
        MISTRAL_URL, data=body,
        headers={"Authorization": f"Bearer {API_KEY}",
                 "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            data = json.loads(r.read())
        return data["choices"][0]["message"]["content"]
    except urllib.error.HTTPError as e:
        log("!! Mistral HTTP", e.code, e.read()[:300])
    except Exception as e:
        log("!! Mistral error", repr(e))
    return None


def mistral_reply(history):
    return _mistral_call(history)


def morning_greeting(history):
    h = history or [{"role": "user", "content": "(new day - morning, no messages yet)"}]
    return _mistral_call(h, MORNING_EXTRA)


def clean_reply(t):
    if not t:
        return ""
    t = t.strip().strip('"').strip()
    t = re.sub(r"\s*\n+\s*", " ", t)                 # single line
    t = "".join(ch for ch in t if ord(ch) <= 0xFFFF) # drop emoji (send_keys is BMP-only)
    return t.strip()[:600]


def sanitize(t):
    """Block character-breaks / obviously bad replies; use a safe casual fallback.
    Returns (text_to_send, was_replaced)."""
    t = clean_reply(t)
    if not t:
        return "", False
    low = t.lower()
    for pat in BAD_PATTERNS:
        if re.search(pat, low):
            fb = SAFE_FALLBACKS[len(low) % len(SAFE_FALLBACKS)]  # deterministic pick
            log(f"!! reply filtered (matched {pat!r}) -> fallback")
            return fb, True
    return t, False


# ---------------------------------------------------------------------------
# Sending
# ---------------------------------------------------------------------------
def find_composer(driver, timeout=20):
    selectors = [
        'footer div[contenteditable="true"][role="textbox"]',
        'div[aria-label="Type a message"]',
        'footer div[contenteditable="true"]',
        'div[contenteditable="true"][data-tab="10"]',
    ]
    end = time.time() + timeout
    while time.time() < end:
        for sel in selectors:
            try:
                el = driver.find_element(By.CSS_SELECTOR, sel)
                if el.is_displayed():
                    return el
            except (NoSuchElementException, StaleElementReferenceException):
                pass
        time.sleep(0.4)
    return None


def send_reply(driver, text):
    text, _replaced = sanitize(text)
    if not text:
        return False
    box = find_composer(driver)
    if not box:
        log("!! composer not found")
        driver.save_screenshot(os.path.join(HERE, "bot_error.png"))
        return False
    box.click()
    human_sleep(0.8, 2.2)                 # "reading + thinking" before typing
    human_type(box, text)
    human_sleep(0.4, 1.3)
    box.send_keys(Keys.ENTER)
    log(f"<< sent: {text}")
    human_sleep(1.0, 2.0)
    return True


# ---------------------------------------------------------------------------
# Resilience helpers: detect a dead browser / unusable chat, clean up, restart
# ---------------------------------------------------------------------------
class RestartNeeded(Exception):
    pass


FATAL_SUBSTR = (
    "invalid session id", "no such window", "chrome not reachable", "disconnected",
    "session deleted", "target window already closed", "web view not found",
    "unable to connect to renderer", "session not created", "browser has closed",
    "cannot determine loading status", "tab crashed", "devtoolsactiveport",
)


def session_alive(driver):
    """Cheap ping: if the browser/driver is dead this raises -> False."""
    try:
        _ = driver.current_url
        return True
    except Exception:
        return False


def kill_profile_chrome():
    """Force-kill any Chrome still holding our user-data-dir and clear the lock
    files, so a fresh driver can start without 'profile in use' errors."""
    import glob
    import signal
    for cml in glob.glob("/proc/[0-9]*/cmdline"):
        try:
            with open(cml, "rb") as f:
                cmd = f.read().decode("utf-8", "ignore").replace("\x00", " ")
        except Exception:
            continue
        if PROFILE_DIR in cmd and "chrome" in cmd.lower():
            try:
                os.kill(int(cml.split("/")[2]), signal.SIGKILL)
            except Exception:
                pass
    for lock in glob.glob(os.path.join(PROFILE_DIR, "Singleton*")):
        try:
            os.remove(lock)
        except Exception:
            pass


def report_last_sent(data, prefix=">> last message WE sent"):
    lo = (data or {}).get("lastOutgoing")
    if lo:
        when = lo.get("time") or "unknown time"
        body = lo.get("text") or f"[{lo.get('kind')}]"
        log(f"{prefix}: {body!r} @ {when}")
    else:
        log(f"{prefix}: (none found in recent history)")


# ---------------------------------------------------------------------------
# Poll loop: watch the chat + reply. Raises RestartNeeded if it becomes unusable
# ---------------------------------------------------------------------------
def poll_loop(driver, phone, title):
    last_handled = None
    last_out_seen = None
    heartbeat = 0
    asleep_notice = False
    errors = 0
    reopen_fails = 0

    while True:
        try:
            data = scrape(driver, title)

            # Chat panel gone (logged out / navigated away) -> try to re-open it.
            if data.get("error"):
                if not session_alive(driver):
                    raise RestartNeeded("session dead during scrape")
                reopen_fails += 1
                log(f">> chat unavailable ({data['error']}); re-opening ...")
                try:
                    dismiss_dialogs(driver)
                    _l, t = open_chat_by_number(driver, phone)
                    title = t or title
                    reopen_fails = 0
                except Exception as e:
                    if not session_alive(driver) or reopen_fails >= 3:
                        raise RestartNeeded(f"cannot reopen chat: {e!r}")
                human_sleep(POLL_MIN, POLL_MAX)
                continue

            errors = 0

            # Track when we last sent a message.
            lo = data.get("lastOutgoing")
            lo_id = lo.get("id") if lo else None
            if lo_id and lo_id != last_out_seen:
                last_out_seen = lo_id
                report_last_sent(data)

            # Heartbeat every ~2 min: proves alive + shows last-sent time.
            heartbeat += 1
            if heartbeat >= 24:
                heartbeat = 0
                state = "ASLEEP" if is_asleep() else "awake"
                report_last_sent(data, prefix=f">> [heartbeat] {state}; last we sent")

            # Morning greeting: once/day, if it's morning with no conversation yet,
            # proactively say good morning; otherwise just continue as normal.
            if MORNING_GREETING and is_morning() and not _greeted_today():
                if morning_convo_exists(data):
                    _mark_greeted()
                    log(">> morning: conversation already active -> no greeting")
                else:
                    log(">> morning: no convo yet -> sending good morning")
                    greet = morning_greeting(build_history(data.get("messages") or []))
                    if greet:
                        time.sleep(random.uniform(2, 25))
                        if send_reply(driver, greet):
                            _mark_greeted()
                            last_handled = data.get("lastIncomingId")  # don't double-reply
                        elif not session_alive(driver):
                            raise RestartNeeded("greet send failed; session dead")

            if (data.get("lastIsIncoming")
                    and data.get("lastIncomingId")
                    and data["lastIncomingId"] != last_handled):

                msgs = data["messages"]
                newest = msgs[-1]

                # Sleep schedule (only active when SLEEP_ENABLED): leave for later.
                if is_asleep():
                    if not asleep_notice:
                        log(f">> it's {datetime.now():%H:%M} - asleep, leaving "
                            f"his msg for after {WAKE_HOUR:02d}:00")
                        asleep_notice = True
                    human_sleep(POLL_MIN, POLL_MAX)
                    continue
                asleep_notice = False

                last_handled = data["lastIncomingId"]
                if newest["kind"] != "text":
                    log(f">> new incoming is {newest['kind']} (no text) -> skip")
                    continue

                log(f">> friend: {newest['text']!r}")
                d = reply_delay()             # varied, organic human delay
                log(f">> (noticed; taking ~{int(d)}s before replying)")
                time.sleep(d)

                # Re-check after the pause: absorb anything he sent while we were
                # 'busy' and reply to the whole burst at once (more human).
                try:
                    fresh = scrape(driver, title)
                    if fresh and not fresh.get("error"):
                        data, msgs = fresh, fresh["messages"]
                        last_handled = data.get("lastIncomingId")
                except Exception:
                    pass

                history = build_history(msgs)
                if not history:
                    continue
                reply = mistral_reply(history)
                if reply:
                    if not send_reply(driver, reply) and not session_alive(driver):
                        raise RestartNeeded("send failed; session dead")
                else:
                    log(">> no reply from Mistral, will retry on next msg")
                    last_handled = None   # allow retry

        except RestartNeeded:
            raise
        except Exception as e:
            msg = repr(e).lower()
            if (not session_alive(driver)) or any(s in msg for s in FATAL_SUBSTR):
                raise RestartNeeded(f"fatal loop error: {e!r}")
            errors += 1
            log("!! loop error:", repr(e))
            if errors >= 10:
                raise RestartNeeded("too many consecutive errors")

        human_sleep(POLL_MIN, POLL_MAX)


# ---------------------------------------------------------------------------
# Supervisor: (re)start the driver forever, auto-recovering from crashes
# ---------------------------------------------------------------------------
def run(phone, selftest=False):
    if selftest:
        driver = build_driver()
        try:
            wait_for_login(driver)
            human_sleep(1.0, 2.0)
            _label, title = open_chat_by_number(driver, phone)
            title = title or _label or ""
            data = scrape(driver, title)
            log(">> scrape:", json.dumps(data)[:500])
            log(">> composer found:", bool(find_composer(driver)))
        finally:
            driver.quit()
        return

    backoff = 5
    while True:
        driver = None
        try:
            kill_profile_chrome()             # clear stale chrome/lock first
            driver = build_driver()
            wait_for_login(driver)
            human_sleep(1.0, 2.0)
            _label, title = open_chat_by_number(driver, phone)
            title = title or _label or ""
            log(f">> Bot active on chat: {title!r}. Watching for messages ...")
            report_last_sent(scrape(driver, title))
            mode = ("24/7 (no sleep)" if not SLEEP_ENABLED
                    else f"awake {WAKE_HOUR:02d}:00-{SLEEP_HOUR:02d}:00")
            log(f">> mode: {mode}; varied human reply timing; morning greeting "
                f"{'on' if MORNING_GREETING else 'off'} "
                f"({MORNING_START:02d}:00-{MORNING_END:02d}:00). "
                f"currently {'ASLEEP' if is_asleep() else 'active'}.")
            backoff = 5                        # healthy start -> reset backoff
            poll_loop(driver, phone, title)
        except KeyboardInterrupt:
            log(">> stopping (Ctrl-C)")
            break
        except RestartNeeded as e:
            log(f"!! {e} -> restarting driver")
        except Exception as e:
            log(f"!! startup/fatal error: {e!r} -> restarting driver")
        finally:
            try:
                if driver:
                    driver.quit()
            except Exception:
                pass
            kill_profile_chrome()

        log(f">> restarting driver in {backoff}s ...")
        time.sleep(backoff)
        backoff = min(backoff * 2, 120)        # exponential backoff, capped 2 min


def main():
    args = [a for a in sys.argv[1:]]
    selftest = "--selftest" in args
    args = [a for a in args if not a.startswith("--")]
    phone = digits(args[0]) if args else DEFAULT_PHONE
    run(phone, selftest=selftest)


if __name__ == "__main__":
    main()
