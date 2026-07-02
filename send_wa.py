#!/usr/bin/env python3
"""
Send a WhatsApp message via WhatsApp Web using Selenium.

Features:
  - Persistent session (Chrome user-data-dir) -> scan the QR only once.
  - Human-like behaviour: variable typing speed, natural pauses, occasional
    "thinking" delays, small random mouse movements.
  - Waits for you to scan the QR / connect before sending.

Usage:
    python send_wa.py "<message text>"
    python send_wa.py "<message text>" <phone_without_plus>

Examples:
    python send_wa.py "Hey, how are you?"
    python send_wa.py "Hello there" 212649454288
"""

import os
import sys
import time
import random

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (
    TimeoutException,
    NoSuchElementException,
    StaleElementReferenceException,
)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE_DIR = os.path.join(HERE, "wa_profile")   # session lives here -> persists
DEFAULT_PHONE = "212649454288"                   # +212 649 454 288 (no +, no leading 0)
LOGIN_TIMEOUT = 300                              # up to 5 min to scan the QR
CHAT_TIMEOUT = 60                                # wait for chat/message box


# ---------------------------------------------------------------------------
# Human-like helpers
# ---------------------------------------------------------------------------
def human_sleep(a, b):
    time.sleep(random.uniform(a, b))


def human_type(element, text):
    """Type char-by-char with variable speed, natural bursts and pauses."""
    for i, ch in enumerate(text):
        element.send_keys(ch)
        # base per-key delay
        time.sleep(random.uniform(0.04, 0.18))
        # a slightly longer pause after spaces / punctuation (word boundaries)
        if ch in " ,.!?":
            time.sleep(random.uniform(0.08, 0.35))
        # occasional "thinking" pause
        if random.random() < 0.06:
            time.sleep(random.uniform(0.4, 1.2))


def wiggle_mouse(driver):
    """Tiny random mouse movements so activity looks organic."""
    try:
        body = driver.find_element(By.TAG_NAME, "body")
        actions = ActionChains(driver)
        for _ in range(random.randint(1, 3)):
            actions.move_to_element_with_offset(
                body,
                random.randint(50, 400),
                random.randint(50, 400),
            )
        actions.perform()
    except Exception:
        pass  # cosmetic only


# ---------------------------------------------------------------------------
# Driver setup
# ---------------------------------------------------------------------------
def build_driver():
    opts = Options()
    opts.add_argument(f"--user-data-dir={PROFILE_DIR}")
    opts.add_argument("--profile-directory=Default")
    # Reduce automation fingerprints
    opts.add_argument("--disable-blink-features=AutomationControlled")
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])
    opts.add_experimental_option("useAutomationExtension", False)
    opts.add_argument("--start-maximized")
    opts.add_argument("--disable-infobars")
    opts.add_argument("--no-first-run")
    opts.add_argument("--no-default-browser-check")
    # A normal, current desktop UA
    opts.add_argument(
        "user-agent=Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36"
    )

    driver = webdriver.Chrome(options=opts)

    # Hide navigator.webdriver
    driver.execute_cdp_cmd(
        "Page.addScriptToEvaluateOnNewDocument",
        {
            "source": "Object.defineProperty(navigator, 'webdriver', "
                      "{get: () => undefined});"
        },
    )
    return driver


# ---------------------------------------------------------------------------
# WhatsApp Web flow
# ---------------------------------------------------------------------------
def wait_for_login(driver):
    """Block until the chat list is present (i.e. QR scanned / session live)."""
    print(">> Opening WhatsApp Web. If you see a QR code, scan it with your phone.")
    driver.get("https://web.whatsapp.com")

    # Any of these means we're inside the app (logged in).
    logged_in = (
        By.CSS_SELECTOR,
        '#pane-side, div[aria-label="Chat list"], '
        'div[data-testid="chat-list"], header [data-testid="menu"]',
    )
    WebDriverWait(driver, LOGIN_TIMEOUT).until(
        EC.presence_of_element_located(logged_in)
    )
    print(">> Connected. Session saved to:", PROFILE_DIR)


def find_message_box(driver, timeout):
    """Return the footer message input (contenteditable)."""
    selectors = [
        'footer div[contenteditable="true"][role="textbox"]',
        'footer div[contenteditable="true"]',
        'div[aria-label="Type a message"]',
        'div[data-tab="10"][contenteditable="true"]',
    ]
    end = time.time() + timeout
    last_err = None
    while time.time() < end:
        for sel in selectors:
            try:
                el = driver.find_element(By.CSS_SELECTOR, sel)
                if el.is_displayed():
                    return el
            except (NoSuchElementException, StaleElementReferenceException) as e:
                last_err = e
        time.sleep(0.5)
    raise TimeoutException(f"Message box not found. last={last_err}")


def check_invalid_number(driver):
    """Detect WhatsApp's 'phone number is invalid / not on WhatsApp' popup."""
    try:
        body = driver.find_element(By.TAG_NAME, "body").text.lower()
        for phrase in ("url is invalid", "phone number shared via", "isn't on whatsapp",
                       "is not on whatsapp"):
            if phrase in body:
                return True
    except Exception:
        pass
    return False


def send_message(driver, phone, message):
    print(f">> Opening chat with +{phone} ...")
    driver.get(f"https://web.whatsapp.com/send?phone={phone}")

    # Give WhatsApp a moment to route to the chat or show an error.
    human_sleep(2.5, 4.5)
    if check_invalid_number(driver):
        raise RuntimeError(
            f"WhatsApp says +{phone} is not reachable "
            "(invalid number or not on WhatsApp)."
        )

    box = find_message_box(driver, CHAT_TIMEOUT)

    # Human touches: look around, focus, small pause before typing.
    wiggle_mouse(driver)
    box.click()
    human_sleep(0.6, 1.6)

    human_type(box, message)

    # Pause as if re-reading before hitting send.
    human_sleep(0.5, 1.4)
    box.send_keys(Keys.ENTER)

    # Let the message actually flush to the network.
    human_sleep(2.0, 3.5)
    print(">> Message sent.")


def main():
    if len(sys.argv) < 2 or not sys.argv[1].strip():
        print('Usage: python send_wa.py "<message text>" [phone_without_plus]')
        sys.exit(1)

    message = sys.argv[1]
    phone = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_PHONE
    phone = phone.lstrip("+").replace(" ", "")

    driver = build_driver()
    try:
        wait_for_login(driver)
        human_sleep(1.5, 3.0)     # settle after login
        send_message(driver, phone, message)
        # Keep the window open briefly so you can see it went through.
        human_sleep(3, 5)
    finally:
        driver.quit()


if __name__ == "__main__":
    main()
