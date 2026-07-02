# chauf — WhatsApp Web automation (Selenium + Mistral)

Selenium-driven WhatsApp Web tooling with a persistent session:

- **`send_wa.py`** — send a single message, typed human-style.
- **`read_last.py`** — open a chat (by number) and read the last incoming message.
- **`wa_bot.py`** — always-on AI auto-reply bot: watches a chat and replies via the
  Mistral API in a short, casual, human-sounding style.
- **`probe*.py`** — DOM probes used while building/maintaining the selectors.

## Setup

```bash
python3 -m venv venv
./venv/bin/pip install selenium
export MISTRAL_API_KEY=your_key_here      # required for wa_bot.py
```

Google Chrome must be installed (Selenium Manager fetches the matching driver).

## Run

```bash
# one-time: a Chrome window opens -> scan the QR once (session persists in wa_profile/)
DISPLAY=:0 ./venv/bin/python -u wa_bot.py <number_without_plus>
# e.g. 212600000000
```

Stop it with `pkill -f wa_bot.py`.

## Notes / behaviour
- Session is stored in `wa_profile/` (git-ignored — it holds auth tokens, never commit it).
- The bot: varied human reply timing, safety filter, timestamped conversation context,
  optional daily sleep window, morning greeting, and auto-recovery if Chrome dies.
- `MISTRAL_API_KEY` is read from the environment; there is no key in the source.
