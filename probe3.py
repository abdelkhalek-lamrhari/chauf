#!/usr/bin/env python3
import os, time, json
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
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
const nodes=[...main.querySelectorAll('[data-id]')];
function classify(el){
  // text (incl emoji via img alt)
  const span=el.querySelector('span.selectable-text');
  let text='';
  if(span){
    text = Array.from(span.childNodes).map(n=>n.nodeType===3?n.nodeValue:(n.tagName==='IMG'?(n.alt||''):n.innerText||'')).join('');
  }
  let kind='text';
  if(!text){
    if(el.querySelector('img[src^="blob:"], img[data-testid], div[style*="background-image"]')) kind='image/photo';
    else if(el.querySelector('audio, [data-testid="audio-play"], span[data-icon="audio-play"]')) kind='voice/audio';
    else if(el.querySelector('video, span[data-icon="media-play"]')) kind='video';
    else if(el.querySelector('[data-icon="sticker"]')) kind='sticker';
    else kind='other/media';
  }
  const pre=el.querySelector('[data-pre-plain-text]');
  return {text:text, kind:kind, pre: pre?pre.getAttribute('data-pre-plain-text'):null};
}
return nodes.slice(-10).map(n=>{
  const id=n.getAttribute('data-id')||'';
  const c=classify(n);
  return {fromMe: id.split('_')[0], id_tail: id.slice(-16), kind:c.kind, pre:c.pre, text:(c.text||'').slice(0,80)};
});
""")
print(json.dumps(info, indent=2, ensure_ascii=False), flush=True)

# last incoming (fromMe false)
last_in = d.execute_script(r"""
const main=document.querySelector('#main');
const nodes=[...main.querySelectorAll('[data-id]')].filter(n=>/^false_/.test(n.getAttribute('data-id')||''));
if(!nodes.length) return null;
const el=nodes[nodes.length-1];
return el.outerHTML;
""")
open(os.path.join(HERE,"last_incoming.html"),"w").write(last_in or "NONE")
print("\nsaved last_incoming.html bytes:", len(last_in or ""), flush=True)
d.quit()
