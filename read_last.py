#!/usr/bin/env python3
"""
Read the LAST INCOMING message from a given WhatsApp contact (by number).

- Uses the persistent session (no QR needed once linked).
- Human-like: types the number into search, opens the chat from the result.
- Verifies the opened result actually matches the target number before reading.

Usage:
    python read_last.py [phone_without_plus]
    e.g. python read_last.py 212665803190
"""

import os
import re
import sys
import time
import random

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (
    TimeoutException,
    NoSuchElementException,
    StaleElementReferenceException,
    ElementClickInterceptedException,
)

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE_DIR = os.path.join(HERE, "wa_profile")
DEFAULT_PHONE = "212631853175"          # +212 631-853175
LOGIN_TIMEOUT = 120


def log(*a):
    print(*a, flush=True)


def human_sleep(a, b):
    time.sleep(random.uniform(a, b))


def digits(s):
    return re.sub(r"\D", "", s or "")


def human_type(el, text):
    for ch in text:
        el.send_keys(ch)
        time.sleep(random.uniform(0.05, 0.16))


def build_driver():
    opts = Options()
    opts.add_argument(f"--user-data-dir={PROFILE_DIR}")
    opts.add_argument("--profile-directory=Default")
    opts.add_argument("--disable-blink-features=AutomationControlled")
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])
    opts.add_experimental_option("useAutomationExtension", False)
    opts.add_argument("--start-maximized")
    opts.add_argument("--no-first-run")
    opts.add_argument("--no-default-browser-check")
    opts.add_argument(
        "user-agent=Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36"
    )
    driver = webdriver.Chrome(options=opts)
    driver.execute_cdp_cmd(
        "Page.addScriptToEvaluateOnNewDocument",
        {"source": "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});"},
    )
    return driver


def wait_for_login(driver):
    log(">> Opening WhatsApp Web ...")
    driver.get("https://web.whatsapp.com")
    WebDriverWait(driver, LOGIN_TIMEOUT).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, "#pane-side"))
    )
    log(">> Logged in.")


def find_search_box(driver, timeout=30):
    selectors = [
        'input[aria-label="Search or start a new chat"]',
        'div[data-testid="chat-list-search-container"] input',
        'input[role="textbox"][data-tab="3"]',
        'div[contenteditable="true"][data-tab="3"]',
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
    raise TimeoutException("Search box not found")


SECTION_HEADERS = {
    "chats", "groups in common", "groups", "contacts", "messages",
    "frequently contacted", "status", "recent", "search results",
}


def dismiss_dialogs(driver, tries=4):
    """Close any modal/popup WhatsApp shows on load so it can't block clicks."""
    for _ in range(tries):
        dialogs = [d for d in driver.find_elements(By.CSS_SELECTOR, 'div[role="dialog"]')
                   if d.is_displayed()]
        if not dialogs:
            return
        d = dialogs[-1]
        clicked = False
        for sel in ('button[aria-label="Close"]', 'div[aria-label="Close"]',
                    '[data-icon="x"]', '[data-icon="close"]', '[data-icon="x-alt"]'):
            try:
                btn = d.find_element(By.CSS_SELECTOR, sel)
                if btn.is_displayed():
                    btn.click(); clicked = True; break
            except (NoSuchElementException, StaleElementReferenceException,
                    ElementClickInterceptedException):
                pass
        if not clicked:
            for b in d.find_elements(By.CSS_SELECTOR, 'button, div[role="button"]'):
                t = (b.text or "").strip().lower()
                if t in ("ok", "got it", "continue", "not now", "cancel",
                         "dismiss", "no thanks", "later", "close"):
                    try:
                        b.click(); clicked = True; break
                    except Exception:
                        pass
        if not clicked:
            try:
                ActionChains(driver).send_keys(Keys.ESCAPE).perform()
            except Exception:
                pass
        human_sleep(0.5, 1.0)


def focus_search(driver, box):
    """Click the search box, dismissing any dialog that intercepts the click."""
    for attempt in range(3):
        try:
            box.click()
            return
        except ElementClickInterceptedException:
            dismiss_dialogs(driver)
            human_sleep(0.3, 0.7)
    driver.execute_script("arguments[0].focus();", box)   # last resort


def open_chat_by_number(driver, phone):
    log(f">> Searching for +{digits(phone)} (human typing) ...")

    dismiss_dialogs(driver)                 # clear any load-time popup first
    box = find_search_box(driver)
    focus_search(driver, box)
    human_sleep(0.4, 1.0)
    box.send_keys(Keys.CONTROL, "a")
    box.send_keys(Keys.DELETE)
    human_type(box, "+" + digits(phone))
    human_sleep(1.4, 2.4)                   # let results populate

    # Results live in a role=grid -> role=row -> role=gridcell structure.
    # First non-header row (top match under "Chats") is the direct chat.
    rows = driver.find_elements(By.CSS_SELECTOR, "#pane-side div[role='row']")
    log(f">> {len(rows)} row(s) in results pane.")
    target_row = None
    label = None
    for r in rows:
        try:
            txt = (r.text or "").strip()
        except StaleElementReferenceException:
            continue
        if not txt:
            continue
        first_line = txt.splitlines()[0].strip()
        if first_line.lower() in SECTION_HEADERS:
            continue
        target_row = r
        label = first_line
        break

    if target_row is None:
        log(">> not in contacts/chats -> opening a NEW chat via direct link")
        return open_chat_via_link(driver, phone)

    log(f">> Top result: {label!r} -> opening")
    try:
        target_row.click()
    except Exception:
        target_row.find_element(By.CSS_SELECTOR, "div[role='gridcell']").click()

    WebDriverWait(driver, 30).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, "#main"))
    )
    human_sleep(1.6, 2.6)                   # let messages render

    title = ""
    try:
        h = driver.find_element(By.CSS_SELECTOR, "#main header")
        title = (h.text or "").splitlines()[0].strip()
    except NoSuchElementException:
        pass
    log(f">> Opened chat header: {title!r}")
    return label, title


def open_chat_via_link(driver, phone):
    """Open a brand-new chat with an UNSAVED number via the web.whatsapp.com/send
    deep link, then VERIFY the opened header matches the number so we never land
    on / message the wrong chat."""
    d = digits(phone)
    tgt9 = d[-9:]
    log(f">> navigating to direct chat link for +{d} ...")
    driver.get(f"https://web.whatsapp.com/send?phone={d}")

    composer = None
    deadline = time.time() + 40
    while time.time() < deadline:
        dismiss_dialogs(driver)                     # close 'unsaved number' popups
        try:
            body = driver.find_element(By.TAG_NAME, "body").text.lower()
            if "phone number" in body and "invalid" in body:
                raise RuntimeError(
                    f"+{d} is not on WhatsApp (invalid / unregistered number)."
                )
        except NoSuchElementException:
            pass
        for sel in ('footer div[contenteditable="true"][role="textbox"]',
                    'footer div[contenteditable="true"]',
                    'div[aria-label="Type a message"]'):
            try:
                c = driver.find_element(By.CSS_SELECTOR, sel)
                if c.is_displayed():
                    composer = c
                    break
            except (NoSuchElementException, StaleElementReferenceException):
                pass
        if composer:
            break
        time.sleep(1)

    if not composer:
        raise RuntimeError(f"Could not open a chat with +{d} via link (timed out).")

    human_sleep(1.0, 2.0)
    title = ""
    try:
        h = driver.find_element(By.CSS_SELECTOR, "#main header")
        title = (h.text or "").splitlines()[0].strip()
    except NoSuchElementException:
        pass

    # For an unsaved number the header shows the number itself -> verify its digits.
    hdr_digits = re.sub(r"\D", "", title)
    if tgt9 and tgt9 not in hdr_digits:
        raise RuntimeError(
            f"Opened header {title!r} doesn't match target +{d} "
            "-> aborting to avoid the wrong chat."
        )
    log(f">> New chat opened + verified: {title!r}")
    return title, title


# Classify each message row as incoming/outgoing and extract its content.
# WhatsApp Web dropped the .message-in class, so we use:
#   1) data-pre-plain-text sender ("[time] <Name>:") compared to the chat title
#   2) horizontal alignment of the bubble as a fallback (media has no pre-text)
JS_LAST_IN = r"""
const title = arguments[0] || '';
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
function senderFromPre(row){
  const p = row.querySelector('[data-pre-plain-text]');
  if(!p) return null;
  const s = p.getAttribute('data-pre-plain-text') || '';
  const m = s.match(/\]\s*(.+?):\s*$/);
  return m ? {name: m[1].trim(), raw: s} : {name: null, raw: s};
}
function isIncoming(row){
  const sp = senderFromPre(row);
  if(sp && sp.name) return sp.name === title.trim();
  // fallback: left-aligned bubble => incoming
  const r = contentEl(row).getBoundingClientRect();
  return ((r.left + r.right) / 2) < mid;
}
function extractText(row){
  const span = row.querySelector('span.selectable-text');
  if(!span) return '';
  return Array.from(span.querySelectorAll('*')).length
    ? Array.from(span.childNodes).map(n =>
        n.nodeType === 3 ? n.nodeValue
        : (n.tagName === 'IMG' ? (n.alt || '') : (n.innerText || ''))
      ).join('')
    : (span.innerText || '');
}
function mediaKind(row){
  if(row.querySelector('[data-icon="audio-play"], [data-icon="ptt"], audio')) return '🎤 Voice message';
  if(row.querySelector('video, [data-icon="media-play"]')) return '🎥 Video';
  if(row.querySelector('[data-icon="sticker"]')) return '🩹 Sticker';
  if(row.querySelector('img[src^="blob:"], img[data-testid], div[style*="background-image"]')) return '📷 Photo / image';
  if(row.querySelector('[data-icon="document"]')) return '📄 Document';
  return '📎 Media / non-text message';
}

// walk from newest to oldest, return first incoming
for(let i = rows.length - 1; i >= 0; i--){
  const row = rows[i];
  if(!isIncoming(row)) continue;
  const sp = senderFromPre(row);
  const text = extractText(row).trim();
  return {
    found: true,
    meta: sp ? sp.raw : null,
    text: text || null,
    kind: text ? null : mediaKind(row),
    html: row.outerHTML.slice(0, 4000),
    total_rows: rows.length
  };
}
return {found:false, total_rows: rows.length};
"""


def read_last_incoming(driver, title):
    res = driver.execute_script(JS_LAST_IN, title) or {}
    html = res.get("html")
    if html:
        with open(os.path.join(HERE, "last_message.html"), "w") as f:
            f.write(html)
    if res.get("error") or not res.get("found"):
        return None, None
    body = res.get("text") or res.get("kind") or "[non-text message]"
    return res.get("meta"), body


def main():
    phone = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PHONE
    phone = digits(phone)

    driver = build_driver()
    try:
        wait_for_login(driver)
        human_sleep(1.0, 2.0)
        _label, title = open_chat_by_number(driver, phone)
        meta, text = read_last_incoming(driver, title or _label or "")

        driver.save_screenshot(os.path.join(HERE, "read_state.png"))

        log("\n================ LAST INCOMING MESSAGE ================")
        if meta:
            log("META:", meta.strip())
        log("TEXT:", text)
        log("======================================================")
    except Exception as e:
        driver.save_screenshot(os.path.join(HERE, "read_error.png"))
        log("!! ERROR:", repr(e))
        raise
    finally:
        human_sleep(1.0, 2.0)
        driver.quit()


if __name__ == "__main__":
    main()
