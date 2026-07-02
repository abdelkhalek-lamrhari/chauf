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
box.click()
time.sleep(0.5)
for ch in "665803190":
    box.send_keys(ch); time.sleep(0.08)
time.sleep(2.5)
print("INPUT VALUE:", repr(box.get_attribute("value")), flush=True)

info = d.execute_script(r"""
function desc(el){
  const t=(el.innerText||'').replace(/\n/g,' | ').slice(0,80);
  return {tag:el.tagName, role:el.getAttribute('role'),
          testid:el.getAttribute('data-testid'),
          aria:el.getAttribute('aria-label'), text:t};
}
let out={};
out.pane_listitems = Array.from(document.querySelectorAll("#pane-side div[role='listitem']")).map(desc);
out.any_listitems  = Array.from(document.querySelectorAll("div[role='listitem']")).slice(0,12).map(desc);
out.gridcells      = Array.from(document.querySelectorAll("#pane-side [role='gridcell'], #pane-side [role='button']")).slice(0,12).map(desc);
out.pane_children  = (document.querySelector('#pane-side') ? Array.from(document.querySelector('#pane-side').querySelectorAll('*')).filter(e=>e.getAttribute('role')).slice(0,20).map(e=>({role:e.getAttribute('role'), text:(e.innerText||'').replace(/\n/g,' | ').slice(0,60)})) : null);
return out;
""")
print(json.dumps(info, indent=2, ensure_ascii=False)[:6000], flush=True)
d.save_screenshot(os.path.join(HERE, "probe_search.png"))
d.quit()
