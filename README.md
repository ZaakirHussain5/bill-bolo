# Bill Bolo

Bill Bolo is voice billing for India's small merchants and retailers. A shopkeeper speaks a sale in Hindi, English or Hinglish and gets a correct, GST-itemised bill in seconds, fixes it by voice, and shares it on WhatsApp or as a UPI QR. Kirana shops are the first market. Pharmacies, hardware, stationery, small wholesalers, and dhabas and cafés come next.

**Live demo:** https://bill-bolo.vercel.app (open in Chrome for the mic).

The layout is responsive: on tablets and desktops, billing shows the catalogue as a horizontal strip of item cards beside the bill, with discount, GST and the bill actions across the bottom, and a bottom navigation bar (Billing, Catalogue, Customers, History, WhatsApp, Reports, Layout). Phones use a single column with bottom tabs.

| Desktop (1440 px) | Phone (390 px) |
| --- | --- |
| ![Billing on desktop](docs/screenshots/billing-desktop.png) | ![Billing on phone](docs/screenshots/billing-phone.png) |
| ![Unknown item with a required rate](docs/screenshots/unknown-rate-desktop.png) | ![Unknown item on phone](docs/screenshots/unknown-rate-phone.png) |
| ![Follow-up question](docs/screenshots/followup-desktop.png) | ![Follow-up question on phone](docs/screenshots/followup-phone.png) |

More: [tablet](docs/screenshots/billing-tablet.png) · [“Which one?” disambiguation](docs/screenshots/disambiguation-desktop.png) · [catalogue](docs/screenshots/catalogue-desktop.png) · [history](docs/screenshots/history-desktop.png) · [Hindi mode](docs/screenshots/hindi-desktop.png) · [Reports talk-back](docs/screenshots/reports-ask-desktop.png). Regenerate with `node scripts/shoot.mjs` (needs Playwright).

Reports talk-back: a Hinglish question, `pichle mahine kitni bikri hui?`, gets a Hinglish answer and spoken reply while the app is set to English, and the Ask panel sits beside the report instead of covering the date pills.

## What it does

- **Voice billing** in English, Hinglish and Hindi. Tap the mic once; it keeps listening and bills when you pause. The transcript is not shown on screen.
- **Corrections by voice:** `no, two milk`, `atta 10 kilo kar do`, `increase atta by 2`, `remove atta`.
- **Asks instead of guessing:** follow-up questions for unclear or incomplete orders, and “Which one?” chips for ambiguous names like `one soap`.
- **Unknown items** go on the bill with a red **Rate required** box and can be saved to the catalogue.
- **AI action parser** (optional): one OpenAI call turns an utterance into bill actions, with guardrails and the rules parser as fallback.
- **Reports talk-back:** ask about sales by voice or text; the answer and spoken reply follow the question's language, whatever the app language.
- **WhatsApp:** voice-note billing on the WhatsApp test number, with a text bill and PDF, and a WhatsApp orders tab in the app.
- **Share the bill** on WhatsApp, as a UPI QR, or printed (Thermal 58/80 mm or A4), with discount before GST.

## How it works

FastAPI backend and a React/Vite/Tailwind frontend, deployed on Vercel. SQLite by default, or Postgres (for example Neon) through `DATABASE_URL`. Speech-to-text is OpenAI `gpt-transcribe`, Sarvam, or the browser.

With `LLM_PROVIDER=openai`, one `gpt-4.1-mini` call returns bill actions as strict JSON; guardrails check them, and a timeout (2.5 s) or error falls back to the rules parser. Eval: 42/42 on the tuning set, 21/21 held-out, p50 ~0.85 s. **It is off unless `LLM_PROVIDER=openai` is set**; otherwise the rules parser is used.

## Run locally

```bash
docker compose up
```

Open http://localhost:8080. No API keys needed. Try `two kilo atta, one Parle-G, three Amul milk` (₹178).

## Environment

| Variable | Default | What it does |
| --- | --- | --- |
| `OPENAI_API_KEY` | empty | Server speech-to-text, and the AI parser when `LLM_PROVIDER=openai`. |
| `STT_PROVIDER` | key-based, else `browser` | `openai`, `sarvam` or `browser`. |
| `LLM_PROVIDER` | empty → rules | `openai` turns on the AI action parser. |
| `LLM_MODEL` / `LLM_TIMEOUT_S` | `gpt-4.1-mini` / `2.5` | Parser model and timeout. |
| `APP_LANGUAGE` | `en` | Default on-screen language: `en`, `hinglish` or `hi`. |
| `DATABASE_URL` | empty → SQLite | Postgres URL. Needed on Vercel to keep data. |

All variables, including WhatsApp: [docs/details.md](docs/details.md#environment).

## Tests

`make test`: 449 backend tests passing; `npm test` in `frontend/`: 20 passing. `make eval`: rule parser 99.3% of utterances exact (139/140).

## More detail

- [Full details](docs/details.md): voice flow, languages, all env vars, WhatsApp setup, AI parser, matching, GST maths, eval, roadmap.
- [Voice parsing rules](docs/voice-parsing-rules.md)
