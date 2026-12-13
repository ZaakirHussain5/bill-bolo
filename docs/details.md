# Bill Bolo: details

The full reference that used to be in the README: voice flow, languages, every environment variable, demo shop, database, architecture, Vercel, WhatsApp, the AI action parser, matching, GST maths, eval results and roadmap. Back to the [README](../README.md).

Bill Bolo is voice billing for India's small merchants and retailers. A shopkeeper speaks a sale in Hindi, English or Hinglish and gets a correct, GST-itemised bill in seconds, fixes it by voice, and shares it on WhatsApp or as a UPI QR. Kirana shops are the first market. Pharmacies, hardware, stationery, small wholesalers, and dhabas and cafés come next.

The layout is responsive: on tablets and desktops, billing shows the catalogue as a horizontal strip of item cards beside the bill, with discount, GST and the bill actions across the bottom, and a bottom navigation bar (Billing, Catalogue, Customers, History, WhatsApp, Reports, Layout). Phones use a single column with bottom tabs.

| Desktop (1440 px) | Phone (390 px) |
| --- | --- |
| ![Billing on desktop](screenshots/billing-desktop.png) | ![Billing on phone](screenshots/billing-phone.png) |
| ![Unknown item with a required rate](screenshots/unknown-rate-desktop.png) | ![Unknown item on phone](screenshots/unknown-rate-phone.png) |
| ![Follow-up question](screenshots/followup-desktop.png) | ![Follow-up question on phone](screenshots/followup-phone.png) |

More: [tablet](screenshots/billing-tablet.png) · [“Which one?” disambiguation](screenshots/disambiguation-desktop.png) · [catalogue](screenshots/catalogue-desktop.png) · [history](screenshots/history-desktop.png) · [Hindi mode](screenshots/hindi-desktop.png) · [Reports talk-back](screenshots/reports-ask-desktop.png). Regenerate with `node scripts/shoot.mjs` (needs Playwright).

Reports talk-back: a Hinglish question, `pichle mahine kitni bikri hui?`, gets a Hinglish answer and spoken reply while the app is set to English, and the Ask panel sits beside the report instead of covering the date pills.

## How the voice flow works

- **Hands-free.** Tap the mic once. It keeps listening; when you pause for about 1.7 s (`SILENCE_MS` in `frontend/src/voice.ts`) the utterance is sent and listening resumes. Recognised text is not echoed on screen; a waveform and a one-line status (“Hearing you…”, “Working on it…”) show what is happening. The mic is muted while the app speaks so it does not hear itself. Tap again to stop. “Type instead” opens a small text box as a fallback.
- **Unknown items go on the bill.** An item that is not in the catalogue, said with a quantity (“one kilo quinoa”), is added as a line with an empty rate box outlined in red and marked **Rate required**. It is left out of the total, and WhatsApp, UPI and print stay disabled (with the reason shown, and spoken if you say “send the bill”) until every rate is filled. Enter the rate, pick GST, and keep **Save to catalogue** ticked to remember it.
- **Bill layout.** Layout (a tab on the phone, a section on a wider screen) sets the logo, business name, address, phone, GSTIN, footer and what to show. Paper is Thermal 58mm, Thermal 80mm or A4. The preview is the same receipt `window.print` uses: named pages set the size (`58mm`, `80mm` or A4) and the margins. The logo stays on the device. The other fields are also saved through `PUT /api/settings/layout`, which today is the same SQLite file as the bills.
- **Discount before tax.** A bill discount is either a percent or a flat rupee amount, and a line can take its own percent. Both come off before GST. Say `paanch percent discount`, `5% off`, `20 rupaye discount` or `bees rupees discount`; `discount hatao` clears it. GST stays inclusive unless you switch the bill to exclusive. CGST+SGST is the default; IGST is used when you choose it, or automatically when the customer's state and the shop's state are both set and they differ. The summary shows Subtotal, Discount, Taxable value, CGST, SGST or IGST, Round off and Grand total. The payable is still the grand total rounded half-up to the rupee.
- **If voice fails, tap.** A denied microphone, a browser without speech recognition, a network or transcription error, an empty result, or a low-confidence result (only when the browser reports a real score below 0.45; a reported 0 is treated as unknown) opens a touch fallback: search the catalogue, chips for atta, Parle-G, milk, sugar, rice and oil, **Try again**, and **Edit text**. The correction field is the only place a transcript is shown, and only after voice has failed. Each line has − / + quantity, a tap on the rate to edit it, and delete by × or by swiping left. If the network drops, an **Offline, saved on device** badge stays up and the open bill remains in `localStorage` until the edits can be sent.
- **Customer, when you have one.** On the bill, “Customer” opens an optional name, phone, GSTIN and state. It is stored with that bill and printed on the receipt and the WhatsApp text. You can type it, or say `customer name Ramesh Kumar`, `customer phone 9845012345`, `gstin 29ABCDE1234F1Z5`, or `customer state Karnataka` (Hindi `ग्राहक का नाम` / `ग्राहक का राज्य` works too). State is kept so a later bill can choose CGST+SGST or IGST. A normal sale such as `two kilo atta` is unchanged.
- **Follow-up questions.** If an utterance is not a billing request or is incomplete, the app asks instead of guessing. The question on screen is in the language selected in the header. The voice asks in the language of that utterance. The next answer is applied in context:
  - small talk or noise (“hello, what's the weather”) → “Sorry, I didn't catch an item. Which items should I add?”
  - an item with no quantity (“atta”) → “How many kilos of Aashirvaad Atta?” → answer “three”
  - a quantity with no item (“two”) → “Which item do you want 2 of?” → answer “Maggi”
  - an ambiguous name (“one soap”) still shows the **Which one?** chips.
- **Quantity corrections.** A set-quantity command changes the line already on the bill instead of adding a new item. `change the quantity of Ashirwad Atta to 10`, `atta ki quantity 10 karo`, `atta 10 kilo kar do`, `set atta to 10`, `make atta 10 kilo` and the Devanagari equivalents set that line to the new quantity. The line is matched even with a spelling variant (Ashirwad/Aashirvaad) and keeps its own unit. Command words such as “quantity”, “change” or “set” never become part of an item name, so “Quantity Of …” no longer appears as an item. Relative changes are understood too: `increase atta by 2`, `atta 2 kilo aur badhao` or `2 kilo aur atta` add to the line, and `ek kilo atta kam karo` takes away from it. Quantity guardrails still apply.
- **Catalogue strip on billing.** The catalogue sits on the billing screen as a horizontal strip of item cards that scrolls sideways, with a small “Catalogue” title, category chips and a search icon that expands on click. Each card has − / + and **Add**. On tablets and desktops the strip fills the left column so it lines up with the bill, and the discount, GST and action section stays across the bottom as before (#26).

**Live demo:** https://bill-bolo.vercel.app (Vercel; open in Chrome for the mic. Demo data resets on cold start.) The site opens on the billing screen. WhatsApp voice-note billing is a working MVP on this branch (see below); it is not on the live site until this branch is merged.

## Quickstart

```bash
docker compose up
```

Open http://localhost:8080. No API keys. The app opens in **English**; the switcher under the header changes it to **Hinglish** or **हिन्दी**. Tap the mic once and talk; the order is processed when you pause. “Type instead” opens a text box for typing or dictation.

Try, in order (English mode):

1. `two kilo atta, one Parle-G, three Amul milk` — three lines, ₹178.
2. `no, two milk` — milk quantity becomes 2 (₹150).
3. `and one soap` — “Which one?” chips (Lifebuoy, Santoor, Lux).
4. `what's the total` — the total is spoken in the language you used, “Total … rupees” for this English line.
5. `send the bill` — WhatsApp click-to-chat, UPI QR, and print.

`remove atta` removes a line. `new bill` starts a fresh one. An unknown item said with a quantity (`one kilo quinoa`) lands on the bill with a red **Rate required** box; it can be saved into the catalogue. A bare item (`atta`) or small talk (`hello`) gets a follow-up question.

The same flow works in Hinglish (`do kilo atta, ek Parle-G, teen Amul doodh` → `nahi, do doodh` → `aur ek soap` → `kitna hua?` → `bill bhejo`) and in Hindi (`दो किलो आटा, एक पारले-जी, तीन अमूल दूध` → `नहीं, दो दूध` → `और एक साबुन` → `कितना हुआ` → `बिल भेजो`).

## Languages

The header switcher (English, Hinglish, हिन्दी) changes **on-screen text only**: labels, the question on the bill, toasts, and the bill's share text. It is saved on the device and sent as `X-Bill-Lang` (or `?lang=`). It does not choose the microphone language or the voice that answers. `APP_LANGUAGE` (`en`, `hinglish` or `hi`; default `en`) is the on-screen default when the device has no saved choice, and is exposed in `GET /api/config`.

Speech is decided per utterance:

- **Listening.** OpenAI and Sarvam accept English, Hinglish and Hindi on every clip, including a switch mid-sentence. The request does not read `X-Bill-Lang`. OpenAI `gpt-transcribe` always sends `languages[]=en,hi`, one prompt that names all three, and the active catalogue names (up to 50) as `keywords[]`. Older models (`whisper-1`, `gpt-4o-transcribe`) are not given a single language code, so they auto-detect; the catalogue names go in the prompt. Sarvam Saaras v4 uses `language_code=unknown` and `mode=transcribe` (native script), with the same names as `keyterms`. `SARVAM_LANGUAGE` and `SARVAM_MODE` still override that. The browser microphone can only be given one language tag, so without a server key it stays on `hi-IN` and no longer follows the switcher.
- **Speaking.** The reply is said in the language of that utterance. Devanagari is Hindi, Roman Hindi words (`ek`, `do`, `doodh`, `bhejo`) are Hinglish, and English words are English. A bare number, `skip`, or a brand with no other cue keeps the on-screen language. The words on screen stay in the switcher's language, so the screen can say “Added 3 items” while the voice says “3 चीज़ें जोड़ दीं”.
- **Reports talk-back.** Answers in Reports (“Talk to your data”) follow the language of the question, English, Hinglish or Hindi, whatever language is selected in the header. The question language comes from the shared detector plus Reports Hinglish and English word lists; the selected language is used only when the question has no language of its own, such as a bare number or a product name. The reply carries `speech_lang`, and the panel speaks the answer with that language and its locale (#29).
- **WhatsApp.** The reply text and the PDF labels follow the customer's voice note or text message. A short follow-up such as `90` stays in the language of the previous message. `WHATSAPP_LANGUAGE`, or `APP_LANGUAGE` when that is unset, is only the fallback before any language has been detected.

Parsing does not depend on the switcher. The rule parser accepts English, Hinglish and Devanagari Hindi (number words, Devanagari digits, units, item names, corrections, removals and commands) in any mode. After transcription it fixes common spelling variants (`aata`→atta, `dudh`→doodh, `parley g`/`पारलेजी`→Parle-G, `मैगी`/`maigi`→Maggi, `aashirwad`→Aashirvaad) and splits run-on orders without commas (“two kilo atta one parle g three amul milk”). The transcript is not shown on screen. The correction box after a failed listen is the only place it appears.

## Environment

Docker Compose reads a `.env` file in this directory (see `.env.example`) and interpolates it. With no file, defaults below are used.

| Variable | Required | Default | What it does |
| --- | --- | --- | --- |
| `APP_LANGUAGE` | optional | `en` | Default on-screen language: `en`, `hinglish` or `hi`. The header switcher overrides it per device. It is also the fallback voice when an utterance has no detectable language. |
| `STT_PROVIDER` | optional | empty → `openai` if `OPENAI_API_KEY` is set, else `sarvam` if `SARVAM_API_KEY` is set, else `browser` | **Recommended: `openai`.** The page records each utterance (Opus, ≤20 s, ends after a 1.3 s pause) and the server transcribes it with OpenAI `gpt-transcribe`. `sarvam` uses Sarvam Saaras v4 instead. `browser` uses Chrome’s Web Speech API on the device (no key, noticeably weaker on Hinglish and brand names). An explicit provider with no key falls back to the browser. |
| `SARVAM_API_KEY` | optional | empty | Sarvam subscription key. Sent as `api-subscription-key`. Catalogue names are passed as Saaras v4 keyterms. |
| `OPENAI_API_KEY` | optional (recommended) | empty | Server speech-to-text (`gpt-transcribe`, the live demo uses this), and intent parsing when `LLM_PROVIDER=openai`. Kept server-side only; never sent to the browser. |
| `LLM_PROVIDER` | optional | empty → rules | `openai` or `groq`. Anything else, or a missing key, uses the deterministic rule parser (English, Hinglish and Hindi). With `openai` (and `OPENAI_API_KEY`) the AI action parser below is used. The model is never asked to compute money. |
| `GROQ_API_KEY` | optional | empty | Groq key for OpenAI-compatible chat completions when `LLM_PROVIDER=groq`. |
| `LLM_MODEL` | optional | `gpt-4.1-mini` (OpenAI) or `llama-3.3-70b-versatile` (Groq) | Overrides the chat model. |
| `LLM_TIMEOUT_S` | optional | `2.5` | Seconds to wait for the AI action parser before falling back to the rules parser (minimum 0.5). |
| `LLM_ACTIONS` | optional | `1` | Set `0` to keep the older item-only model path instead of the action parser. |
| `DATA_CHAT_MODEL` | optional | `gpt-6-luna` | Small OpenAI model for Talk to your data. Uses `OPENAI_API_KEY`. With no key, the listed sales questions still answer and anything else says so. |
| `DEMO_REPORTS` | optional | `1` | Sample bills for the shared shop. Set `0` to leave reports empty. |
| `STT_MODEL` | optional | `gpt-transcribe` or `saaras:v4` | Overrides the transcription model. `gpt-4o-transcribe`, `gpt-4o-mini-transcribe` and `whisper-1` still work (no single language code; item names in the prompt) but OpenAI deprecated them (shutdown 26 Feb 2027) and they scored lower in our audio check. |
| `SARVAM_MODE` / `SARVAM_LANGUAGE` | optional | `transcribe` / `unknown` | Override Saaras v4 `mode` (`transcribe`, `translit`, `codemix`, …) and `language_code` (`en-IN`, `hi-IN`, `unknown`). The default accepts English, Hinglish and Hindi. |
| `UPI_VPA` | optional | `billbolo@upi` | Payee VPA in `upi://pay`. Amount is the rounded payable. Replace with the shop’s VPA. |
| `UPI_PAYEE_NAME` | optional | `Bill Bolo` | Payee name (`pn`) on the UPI URI. |
| `DATABASE_PATH` | optional | `/data/billbolo.db` in Docker, `data/billbolo.db` locally | SQLite file, used when `DATABASE_URL` is unset. The Docker volume keeps it across restarts. On Vercel this is `/tmp/billbolo.db` and it is wiped on a cold start. |
| `DATABASE_URL` | optional | empty | Postgres URL. `postgres://` and `postgresql://` are loaded with psycopg (`postgresql+psycopg://`). When this is set, SQLite is not used. This repo does not provision a database. |
| `SESSION_SECRET` | optional | a fixed demo value | HMAC key for the session cookie. Set a long random string before a public deploy. The demo default is not a secret. |
| `STATIC_DIR` | optional | `/app/static` in Docker | Built frontend. FastAPI serves it on the same port as `/api`. |

## Demo shop

The site opens on the billing screen. There is no sign-in and no plan step. The first request starts a session for one shared shop, `demo@billbolo.local`. Catalogue edits, bills, the layout and WhatsApp orders stay on that shop, including across browsers, for as long as the database does. An old cookie from a previous per-visit shop is replaced with this one.

`SESSION_SECRET` signs the session cookie. Set a long random string on Vercel. If it is empty, the cookie is signed with a fixed demo value that anyone can read in this repository.

The catalogue is shared. Bills and layout text are kept on the demo shop. WhatsApp orders are scoped to `WHATSAPP_PHONE_NUMBER_ID`.

## Database

SQLite is the default. On Vercel the file is `/tmp/billbolo.db` and a cold start creates it again, so bills disappear. Set `DATABASE_URL` to a Postgres URL you already have (for example a Neon or Supabase free database) and the app uses that instead. `postgres://` and `postgresql://` are rewritten to `postgresql+psycopg://`. This change does not create the database.

## Architecture

```mermaid
flowchart LR
  shopkeeper[Shopkeeper]
  ui[React UI]
  api[FastAPI :8080]
  stt{STT}
  parse{Parser}
  match[Catalogue matcher]
  gst[Decimal GST]
  db[(SQLite)]
  wa[WhatsApp]
  upi[UPI QR]

  shopkeeper -->|hold mic or type| ui
  ui -->|browser hi-IN, or audio| stt
  stt -->|sarvam| sarvam[Saaras v4]
  stt -->|openai| oai[gpt-transcribe]
  stt -->|browser| ui
  ui -->|text| api
  api --> parse
  parse -->|LLM_PROVIDER set| llm[OpenAI or Groq JSON]
  parse -->|no key| rules[EN / Hinglish / Hindi rules]
  llm --> match
  rules --> match
  match --> gst
  gst --> db
  api --> ui
  ui -->|click to chat| wa
  ui -->|upi://pay| upi
```

`docker compose up` starts two services. `web` builds the Vite app and publishes the static files on a volume. `api` is the only published port (8080): it serves that build and the API, and keeps SQLite on a volume. The browser never needs a second origin.

## Deploying to Vercel

The repo also deploys to Vercel as-is (this does not change `docker compose up`). `vercel.json` builds the Vite app from `frontend/` as static files and routes `/api/*` to `api/index.py`, which loads the same FastAPI app on Vercel's Python runtime. Root `requirements.txt` mirrors `backend/requirements.txt` for the function. No env vars are needed for the counter (browser speech-to-text, rule parser). On Vercel, SQLite lives in `/tmp` and is re-seeded on each cold start, so saved bills and catalogue edits are temporary, unless `DATABASE_URL` points at Postgres. The first request after idle can take a few seconds. The Python function's `maxDuration` is 60 seconds so a WhatsApp voice note can be transcribed after the webhook has already returned 200 (see below).

## WhatsApp

A shopkeeper sends a voice note to the Bill Bolo WhatsApp number. The bot transcribes it, prices a bill with the same parser and GST code as the counter (discount before tax, inclusive GST unless a bill says otherwise), asks at most two short follow-ups if a quantity or a price is missing, and replies with a text summary and a PDF. A customer name, phone, GSTIN or state is used when the shopkeeper says it, and is not required. The reply and the PDF labels follow the language of that voice note or text message. `WHATSAPP_LANGUAGE`, or `APP_LANGUAGE` when that is unset (`en`, `hinglish`, `hi`), is only the fallback. The PDF header uses the shop name from the bill layout when one is saved.

```mermaid
flowchart LR
  shop[Shopkeeper]
  meta[WhatsApp Cloud API]
  hook["POST /api/whatsapp/webhook"]
  stt[gpt-transcribe]
  bill[Parser, catalogue, GST]
  pdf[PDF]

  shop -->|voice note or text| meta
  meta -->|signed webhook| hook
  hook -->|200, then background task| stt
  stt --> bill
  bill -->|missing qty or rate| shop
  bill --> pdf
  pdf -->|text, then PDF| shop
```

The webhook answers as soon as the signature checks out. Meta retries any non-200 for days and expects a fast acknowledgement, while Vercel freezes a Python function after the response unless the work is registered as a FastAPI background task. That task is the Python equivalent of `waitUntil`: it keeps running until it finishes or `maxDuration` (60s) is hit. The incoming message id is claimed first, so a retry during transcription does not bill twice. If the task fails, the id is marked failed and a later retry can run it again. `WHATSAPP_SYNC=1` does the work before returning, for a host that does not keep background tasks alive.

Conversation rows (`wa_conversations`, `wa_messages`) sit in the same database as the catalogue. That is Postgres when `DATABASE_URL` is set, via `app.db.database_url`, and the app's SQLite file otherwise. `WHATSAPP_STATE=memory` keeps the chats in the process. On Vercel, without `DATABASE_URL`, SQLite is under `/tmp` and does not survive a cold start. This repo does not provision a database.

Voice notes arrive as Ogg Opus and are passed straight to the existing OpenAI `gpt-transcribe` path (`OPENAI_API_KEY`, never sent to the browser and never written to the repo). Other audio types are converted with ffmpeg when it is installed. The Vercel Python image does not include ffmpeg; WhatsApp voice notes do not need it. The Hindi PDF embeds Noto Sans and Noto Sans Devanagari (SIL Open Font License, `backend/app/whatsapp/fonts/OFL.txt`) and shapes Devanagari with HarfBuzz, so matras and conjuncts such as बिल and पक्का render as Hindi.

Nothing here calls Meta unless `WHATSAPP_TOKEN` and `WHATSAPP_PHONE_NUMBER_ID` are set. Try the whole path locally:

```bash
PYTHONPATH=backend python scripts/whatsapp_sim.py
```

That posts signed voice-note and text webhooks, stubs transcription, and prints the replies. `POST /api/whatsapp/simulate` does the same over HTTP when `WHATSAPP_SIMULATOR=1`. Leave that off in production. The public privacy policy is `/privacy` and the terms are `/terms`. Meta asks for the privacy policy URL when the app is published. After this branch is on `main`, that URL is `https://bill-bolo.vercel.app/privacy`.

### WhatsApp orders view

Every bill priced from a WhatsApp message is saved as an order (`wa_orders`) before any reply goes out, so the web app can show it even while replies cannot reach phones. The counter's **WhatsApp** tab (in **More** on a phone) polls `GET /api/whatsapp/orders` every 3 seconds and highlights new orders.

- Stored per order: source, masked sender (`+91 98••• ••232`), voice or text, time, bill number, items with qty, rate and amount, total, and delivery state. The full phone number and the speech transcript are not stored.
- Delivery state: `sending` → `accepted` (Meta returned a message id) → `sent` / `delivered` / `read` from Meta's status webhooks, or `failed` with Meta's error code. A failed reply is recorded and not retried, so a bill is never sent twice.
- Logs: Meta's message id on every accepted send, and Meta's error body on a failed one, with the token and anything token-shaped redacted.
- Who can read it: the shared demo shop, which every visitor is signed into automatically. Orders are scoped to `WHATSAPP_PHONE_NUMBER_ID`. `WHATSAPP_ORDERS_VIEWERS` narrows it to a list of emails; if that list is set, include `demo@billbolo.local` or the orders tab will refuse the demo.
- Storage: the app database. **On Vercel this needs `DATABASE_URL` (Postgres).** Without it, the webhook's instance and the page's instance can each have their own `/tmp` SQLite file, so orders may not show up. `/api/whatsapp/health` reports `"durable": true` once Postgres is in use. `POSTGRES_URL` is accepted too.

| Variable | Required | Default | What it does |
| --- | --- | --- | --- |
| `WHATSAPP_DISPLAY_NUMBER` | optional | empty | The shop's WhatsApp number as customers dial it, shown in the empty state. Not a secret. |
| `WHATSAPP_REPLIES_LIVE` | optional | empty | Set to `1` once Meta business verification clears, to hide the "replies paused" note. |
| `WHATSAPP_ORDERS_VIEWERS` | optional | empty | Comma-separated emails allowed to read WhatsApp orders. Empty means the shared demo shop. If set, include `demo@billbolo.local`. |


| Variable | Required | Default | What it does |
| --- | --- | --- | --- |
| `WHATSAPP_VERIFY_TOKEN` | for the live webhook | empty | The verify token you type in the Meta dashboard. `GET /api/whatsapp/webhook` echoes `hub.challenge` only when this matches. |
| `WHATSAPP_APP_SECRET` | for the live webhook | empty | Meta app secret. `POST` bodies must carry `X-Hub-Signature-256` (HMAC-SHA256 of the raw body). |
| `WHATSAPP_TOKEN` | to send replies | empty | Permanent system-user token. Sent only as `Authorization: Bearer`. |
| `WHATSAPP_PHONE_NUMBER_ID` | to send replies | empty | Phone number ID from API setup, not the phone number itself. |
| `WHATSAPP_GRAPH_VERSION` | optional | `v26.0` | Graph API version in the URL. |
| `WHATSAPP_LANGUAGE` | optional | `APP_LANGUAGE` | Fallback reply language (`en`, `hinglish`, or `hi`) when a message has no detectable language and no earlier message set one. |
| `OPENAI_API_KEY` | for voice notes | empty | Existing server speech-to-text. Text messages still work without it. |
| `DATABASE_URL` | optional | empty | Same database as the rest of the app, including WhatsApp chats. |
| `WHATSAPP_STATE` | optional | the app database | `memory` to skip the database. |
| `WHATSAPP_SIMULATOR` | optional | off | `1` enables `POST /api/whatsapp/simulate`. Do not set this on Vercel. |
| `WHATSAPP_ALLOW_UNSIGNED` | optional | off | `1` accepts unsigned posts. Local debugging only. |
| `WHATSAPP_SYNC` | optional | off | `1` finishes the bill before the webhook returns 200. |

Callback URL, once this branch is on `main`: `https://bill-bolo.vercel.app/api/whatsapp/webhook`. This branch is not deployed.

### Setup for the test number

Meta's dashboard is the source of truth; these are the clicks as of their late-2026 docs.

1. Go to [developers.facebook.com](https://developers.facebook.com), register as a developer if needed, and create an app. Choose **Connect with customers through WhatsApp** (the WhatsApp use case). Do not put "WhatsApp" in the app's display name.
2. Open the app, start the WhatsApp use case, and create or select a WhatsApp Business Account. Meta assigns a **test business number**. You do not register your own SIM for the demo.
3. In **API setup**, copy three values: the test number's **phone number ID** (a long numeric id, not the phone number), a **temporary access token** from Generate token, and from **App settings → Basic** the **app secret**. The temporary token expires in about 24 hours, sometimes sooner. For 13 Dec, create a system user in **Business settings → System users**, assign it the app (Manage app) and the WhatsApp account (full control), and generate a token with `business_management`, `whatsapp_business_messaging`, and `whatsapp_business_management`. That token is `WHATSAPP_TOKEN`.
4. In API setup, **add your own WhatsApp number as a recipient** and enter the confirmation code WhatsApp sends you. A test number only delivers to numbers on this list, and the list holds **5 numbers**.
5. Choose a long random string and put it in `WHATSAPP_VERIFY_TOKEN`. Under the WhatsApp use case, open **Configuration** (webhook). Set the callback URL to `https://bill-bolo.vercel.app/api/whatsapp/webhook` and the verify token to the same string. Meta sends a GET; the app must already be deployed with that env var or verification fails. Set the privacy policy URL to `https://bill-bolo.vercel.app/privacy`.
6. Subscribe to the **`messages`** field. Status events can be ignored; the handler skips them.
7. Set the env vars on the Vercel project (Production), not in the repo:

```bash
WHATSAPP_VERIFY_TOKEN=...
WHATSAPP_APP_SECRET=...
WHATSAPP_TOKEN=...
WHATSAPP_PHONE_NUMBER_ID=...
WHATSAPP_GRAPH_VERSION=v26.0
WHATSAPP_LANGUAGE=hi
OPENAI_API_KEY=...
```

`APP_LANGUAGE` is the fallback when `WHATSAPP_LANGUAGE` is empty. A new deployment picks up env changes on the next cold start. Do not set `WHATSAPP_SIMULATOR` or `WHATSAPP_ALLOW_UNSIGNED`. The contact address on `/privacy` and `/terms` is `privacy@billbolo.example` until it is edited in `frontend/src/legal.ts`.

Send a voice note from the allow-listed phone to the test number, for example "दो किलो आटा, एक पारले-जी, तीन अमूल दूध". The reply is a text bill for ₹178.00 and a PDF. An unknown item ("एक किलो क्विनोआ") gets one rate question; answer `90` by text or another voice note. "Customer name Ramesh" or "10 percent discount", said on their own, are saved onto the next bill.

### Limits worth knowing before the demo

- **24-hour window.** A free-form reply is only allowed within 24 hours of the shopkeeper's last message, and each new message resets the window. Outside it, Meta returns error 131047. This build does not send template messages, so the shopkeeper has to message first.
- **Test-number recipients.** Only the numbers added and verified in API setup can text the bot or receive the PDF, and there are five slots. The chat shows that it came from a test number. The test number does not need a payment method.
- **Token lifetime.** A token from "Generate access token" on the API setup page will die before or during the finale. Use the system-user token.
- **Stay in development mode** for the test number. Live mode needs a display name, icon, and app review, and is not required to demo the test number.
- **Throughput.** Cloud API allows roughly one message every six seconds to the same person. A text bill followed by a PDF is within that. From 1 October 2026, service replies past 1,000 a month on a business number are billed; a demo will not get there, and the test number needs no card.
- **State on Vercel.** Without `DATABASE_URL`, an in-flight question can be forgotten if the instance goes cold between the voice note and the answer. For a single demo that is usually fine; answer promptly. Postgres is the same `DATABASE_URL` the rest of the app uses.
- **The PDF goes back to the shopkeeper**, in the same chat. Forwarding it to a customer is a normal WhatsApp forward.

![Hindi bill PDF from a voice note](screenshots/whatsapp-bill-hi.png)


## AI action parser

With `LLM_PROVIDER=openai` (and `OPENAI_API_KEY` set), each utterance goes through one OpenAI call, `gpt-4.1-mini` by default, that returns an ordered list of bill actions as strict JSON (`json_schema`, `strict: true`). **This is not on in production unless `LLM_PROVIDER=openai` is set there.** With the default (unset), the live site uses the rules parser, including the set-quantity fix above.

- **What the model sees:** the current bill lines, a trimmed catalogue, the language and the utterance.
- **Actions:** `add`, `set_qty`, `change_qty_by`, `remove`, `swap`, `set_rate`, `set_discount`, `set_gst`, `set_customer`, `query`, `share`, `clear_bill`, `clarify` and `unknown_item`.
- **Guardrails:** the model only reads; it never touches money. Every action is checked against the bill, the catalogue and the words actually said (line and item ids must exist, rates and discounts must have been said, unknown names must have been said), then applied through the same billing functions the rules parser uses, so quantity caps and confirmations, discount confirmation, rate sanity and the long-input summary still hold.
- **Fallback:** a timeout (`LLM_TIMEOUT_S`, default 2.5 s), an HTTP error, invalid JSON or an apply error falls back to the rules parser. Answers to the app's own follow-up questions stay on the rules.
- **Eval:** `eval/llm_actions_eval.py` runs the live model. With `gpt-4.1-mini` it passed 42/42 on the tuning set and 21/21 on the held-out set, with model-call latency p50 ~0.85 s and p95 ~1.4 s and no fallbacks. Results are in `eval/llm_actions_results.json` and `eval/llm_actions_results_holdout.json`.

### Reports panel

On Reports, opening the **Ask your bills** panel pushes the report over instead of covering it: the report column narrows, so the date range pills move left (and wrap on a tablet). This also applies to the fixed panel shown after the first question, which used to cover the pills. On tablet widths the panel is 340 px wide instead of 400 px. The panel closes with an icon-only **X** button (44 px tap target, with a label in the current language) instead of the old “Collapse” text button. The phone layout is unchanged (#27).

## Matching and disambiguation

The seeded catalogue is 45 kirana items. Each has a unit, a GST-inclusive price, a rate of 0, 5, 12 or 18 percent, and aliases in Roman and Devanagari.

A spoken name is normalised the same way as every alias: Devanagari digits and a small phrase dictionary (दो → do, आटा → atta, दूध → doodh), then a schwa-dropping transliteration, then lowercasing, with hyphens and punctuation removed.

Match order:

1. **Exact alias.** The normalised name equals an alias, or the spaceless forms match (`parleg` = `parle g`). One item wins. Two or more items sharing that alias — `soap` and `sabun` are on Lifebuoy, Santoor and Lux — return **Kaunsa wala?** and nothing is added.
2. **Fuzzy**, only if nothing was exact. Score is the best of `token_sort_ratio` and compact `ratio` against each alias (not token-set, which would score “soap” at 100 inside “lifebuoy soap”). Threshold is 86. If another item is within 6 points, the UI asks instead of guessing.
3. **Unknown.** Below the threshold, an item said with a quantity or unit is added as an unpriced line (rate box required, excluded from totals, sharing blocked). Without a quantity the app asks “How many …?”. Price and GST are typed in; they are never invented.

Corrections (`nahi, do doodh`, `atta hatao`) look at lines already on the open bill first, again by exact alias, so “doodh” updates Amul Taaza even though the printed name is longer.

## GST maths

Catalogue prices are what the customer pays per unit, **GST included**. All arithmetic uses `decimal.Decimal` with half-up rounding. The language model is not on this path.

For a line, `gross = qty × price` rounded to the paisa. At rate 0 the whole gross is taxable. Otherwise:

```
half    = round_half_up(gross × 100 / (100 + rate) × rate / 200, 0.01)
CGST    = SGST = half
tax     = 2 × half
taxable = gross − tax
```

So CGST and SGST are always equal, taxable + CGST + SGST = gross exactly, and an odd paisa sits in the taxable value. A 2 kg atta line at ₹42 and 5% is gross ₹84.00, taxable ₹80.00, CGST ₹2.00, SGST ₹2.00. A ₹10 Parle-G at 18% is taxable ₹8.48, CGST ₹0.76, SGST ₹0.76. IGST bills keep the whole tax in IGST (taxable = gross × 100 / (100 + rate)).

Spoken units convert before pricing: grams to kilograms, millilitres to litres, and a darjan to 12 pieces when the catalogue unit is a piece.

The bill gross is the sum of line grosses. **Payable** is that gross rounded half-up to the rupee. Round-off is payable − gross (negative when the paisa was under 50). Per-rate rows sum the lines at each rate. The demo after “nahi, do doodh” (2 kg atta, 1 Parle-G, 2 Amul Taaza) is payable **₹150**.

## Eval

`make eval` creates a virtualenv if needed and runs `eval/utterances.json` through the rule parser, the matcher and the GST code. It writes `eval/results.json` and the table below. It does not call an LLM, so the numbers reproduce without keys.

<!-- EVAL_START -->
| Metric | Result |
| --- | --- |
| Utterances (N) | 140 |
| Expected item rows | 162 |
| Item accuracy | 99.4% (161/162) |
| Quantity accuracy | 99.4% (161/162) |
| Totals correct | 99.3% (139/140) |
| Exact utterances | 99.3% (139/140) |

By language (English and Hindi cases are typed text, Hindi in Devanagari as hi-IN speech recognition returns it):

| Language | N | Item accuracy | Quantity accuracy | Totals correct |
| --- | --- | --- | --- | --- |
| Hinglish | 78 | 100.0% (87/87) | 100.0% (87/87) | 100.0% (78/78) |
| English | 35 | 97.7% (42/43) | 97.7% (42/43) | 97.1% (34/35) |
| Hindi (Devanagari) | 27 | 100.0% (32/32) | 100.0% (32/32) | 100.0% (27/27) |

Item accuracy is the share of labelled items that matched the right catalogue row. Quantity accuracy also requires the quantity. Totals correct is the share of utterances whose payable rupee (after round-off) equals the payable of the labelled items at catalogue prices. The run uses the rule-based parser, not an LLM.

Follow-up questions (separate set of non-billing or incomplete utterances: small talk, gibberish, an item with no quantity, a quantity with no item): 100.0% (22/22) asked the expected kind of question and added nothing to the bill.

Failures:

- `en21` “I want one Colgate toothpaste” expected [['colgate', '1']] got [['?', '1']]
<!-- EVAL_END -->

Item accuracy, quantity accuracy and totals-correct are defined in that block. Caveat: the labelled utterances were written by the same team that wrote the parser, and the English and Hindi cases are typed text rather than real speech-recognition output, so treat these as regression numbers, not field accuracy. The one known English failure is kept in the set on purpose. The 22 follow-up cases (`eval/clarify.json`) were also written by us; the first run missed 2 (“tell me a joke”, “five hundred grams”), which were then fixed, so their 100% is not an independent measure either. Time-to-bill against typing is not measured.

`make test` runs the pytest suite, including the demo script above. On 13 Dec 2026 (main at `7d328ac`) that is 449 backend tests passing, and `npm test` in `frontend/` passes 20 frontend tests.

### Speech-to-text audio check

`eval/stt_harness.py` sends real audio clips through `/api/stt` and the parser, then checks the bill. Clips are made by `eval/make_audio.py` with Microsoft neural voices (en-IN Neerja/Prabhat, hi-IN Swara/Madhur), 17 phrases × clean and noisy (pink noise + hum, about 10 dB SNR), Opus 32 kbps like the browser recorder. Run on 30 Nov 2026:

| STT | English (7 × 2) | Hinglish (5 × 2) | Hindi (5 × 2) | Overall | Median STT time |
| --- | --- | --- | --- | --- | --- |
| OpenAI `gpt-transcribe` (default) | 14/14 | 10/10 | 10/10 | **34/34** | ~0.5 s |
| OpenAI `gpt-4o-transcribe` (deprecated) | 14/14 | 10/10 | 7/10 | 31/34 | ~0.8 s |
| Local faster-whisper `small`, CPU (baseline only) | 11/14 | 0/10 | 3/10 | 14/34 | ~1.0 s |

A pass means the transcript produced the exact expected lines and payable (e.g. ₹178.00 for “two kilo atta, one Parle-G, three Amul milk”), or the expected action (“Which one?”, total, share). The gpt-4o misses were brand spellings (`पारलेजी`, `मैगी`), which the parser now also normalises. Caveats: synthetic voices are far cleaner than a real counter, the Hinglish clips are a Hindi voice reading mixed text, and the set is small, so this shows the pipeline works, not field accuracy. An end-to-end Chromium run with a fake microphone (recorder + pause detection → `/api/stt` → bill) produced the same ₹178.00 bill in English and ₹436.00 for two Hinglish utterances in a row.

```bash
python eval/make_audio.py                                  # needs edge-tts + ffmpeg
OPENAI_API_KEY=... STT_PROVIDER=openai python eval/stt_harness.py
python eval/stt_harness.py --base-url https://bill-bolo.vercel.app
```

## Built with Wispr Flow

Wispr Flow was the dictation tool used while building Bill Bolo: prompts, UI copy and this README. Its public API is exclusive-access, so it is not integrated. Dictation from Wispr Flow into the billing box is just text, and the app parses it like anything typed. Speech inside the product is the browser’s recogniser (en-IN or hi-IN, by language setting), or Sarvam Saaras v4 / OpenAI gpt-transcribe when a key is set.

## Roadmap

Not in this build:

- Offline mode and on-device speech recognition
- An Android app
- Tally or Khatabook export
- A voice udhaar ledger
- Inventory that decrements on each sale
- Tamil, Bengali and Marathi
- Wispr Flow’s API, if access is granted
- WhatsApp voice notes are built for the test number (`backend/app/whatsapp/`, see above). Not in this build: template messages outside the 24-hour window, and sending the PDF on to the customer's own number.
