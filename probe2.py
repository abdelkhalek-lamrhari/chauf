#!/usr/bin/env python3
import os, time, json
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE_DIR = os.path.join(HERE, "wa_profile")
SECTION = {"chats","groups in common","groups","contacts","messages"}

opts = Options()
opts.add_argument(f"--user-data-dir={PROFILE_DIR}")
opts.add_argument("--profile-directory=Default")
opts.add_argument("--disable-blink-features=AutomationControlled")
opts.add_experimental_option("excludeSwitches", ["enable-automation"])
opts.add_argument("--start-maximized")
d = webdriver.Chrome(options=opts)
d.get("https://web.whatsapp.com")
WebDriverWait(d, 120).until(EC.presence_of_element_located((By.CSS_SELECTOR, "#pane-side")))
time.sleep(2)

box = d.find_element(By.CSS_SELECTOR, 'input[aria-label="Search or start a new chat"]')
box.click(); time.sleep(0.4)
for ch in "+212665803190":
    box.send_keys(ch); time.sleep(0.05)
time.sleep(2)
for r in d.find_elements(By.CSS_SELECTOR, "#pane-side div[role='row']"):
    t=(r.text or '').strip()
    if t and t.splitlines()[0].strip().lower() not in SECTION:
        r.click(); break
WebDriverWait(d, 30).until(EC.presence_of_element_located((By.CSS_SELECTOR, "#main")))
time.sleep(3)

info = d.execute_script(r"""
const main=document.querySelector('#main');
let out={};
// class-name frequency for elements whose class mentions 'message'
let msgEls=Array.from(main.querySelectorAll('[class*="message"]'));
out.message_class_samples = msgEls.slice(0,6).map(e=>e.className.slice(0,120));
out.counts = {
  message_in: main.querySelectorAll('.message-in').length,
  message_out: main.querySelectorAll('.message-out').length,
  star_in: main.querySelectorAll('[class*="message-in"]').length,
  copyable: main.querySelectorAll('[data-pre-plain-text]').length,
  row: main.querySelectorAll('[role="row"]').length,
};
// data-pre-plain-text samples (these mark real messages with sender+time)
out.pre = Array.from(main.querySelectorAll('[data-pre-plain-text]')).slice(-6).map(e=>({
  pre: e.getAttribute('data-pre-plain-text'),
  text: (e.innerText||'').slice(0,60)
}));
// role=row samples in the conversation
out.rows = Array.from(main.querySelectorAll('[role="row"]')).slice(-6).map(e=>({
  cls: e.className.slice(0,80),
  text: (e.innerText||'').replace(/\n/g,' | ').slice(0,70)
}));
return out;
""")
print(json.dumps(info, indent=2, ensure_ascii=False)[:6000], flush=True)

# Save last data-pre-plain-text element's outerHTML for structure
html = d.execute_script(r"""
const main=document.querySelector('#main');
const els=main.querySelectorAll('[data-pre-plain-text]');
return els.length? els[els.length-1].outerHTML : (main.querySelector('[role="row"]:last-of-type')||main).outerHTML;
""")
open(os.path.join(HERE,"probe_msg.html"),"w").write(html or "")
print("saved probe_msg.html", len(html or ""), flush=True)
d.save_screenshot(os.path.join(HERE,"probe_msg.png"))
d.quit()
