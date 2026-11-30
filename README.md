# Bill Bolo

Bill Bolo is voice billing for India's small merchants and retailers. A shopkeeper speaks a sale in Hindi, English or Hinglish and gets a correct, GST-itemised bill in seconds, fixes it by voice, and shares it on WhatsApp or as a UPI QR. Kirana shops are the first market. Pharmacies, hardware, stationery, small wholesalers, and dhabas and cafés come next.

![Billing](docs/screenshots/billing.png)
![Kaunsa wala — soap disambiguation](docs/screenshots/disambiguation.png)
![Catalogue](docs/screenshots/catalogue.png)
![History](docs/screenshots/history.png)

**Live demo:** https://bill-bolo.vercel.app (Vercel; open in Chrome for the mic. Demo data resets on cold start.)

## Quickstart

```bash
docker compose up
```

Open http://localhost:8080. No API keys. The mic uses the browser (hi-IN). The text box (“bol ke ya likh ke”) takes typing or dictation.

Try, in order:

1. `do kilo atta, ek Parle-G, teen Amul doodh` — three lines, with what was heard under each.
2. `nahi, do doodh` — milk quantity becomes 2.
3. `aur ek soap` — “Kaunsa wala?” chips (Lifebuoy, Santoor, Lux).
4. `kitna hua?` — the total is spoken in hi-IN, “Kul … rupaye”.
5. `bill bhejo` — WhatsApp click-to-chat, UPI QR, and print.

`atta hatao` removes a line. `naya bill` starts a fresh one. An unknown item asks for a price and GST and is saved into the catalogue.

## Environment

Docker Compose reads a `.env` file in this directory (see `.env.example`) and interpolates it. With no file, defaults below are used.

| Variable | Required | Default | What it does |
| --- | --- | --- | --- |
| `STT_PROVIDER` | optional | `browser` (or `sarvam` / `openai` if that key is set and this is empty) | `browser` uses the Web Speech API in the page, language `hi-IN`, no key. `sarvam` sends the recording to Sarvam Saaras v4 (`mode=transcribe`). `openai` sends it to OpenAI `gpt-transcribe`. An explicit provider with no key falls back to the browser. |
| `SARVAM_API_KEY` | optional | empty | Sarvam subscription key. Sent as `api-subscription-key`. Catalogue names are passed as Saaras v4 keyterms. |
| `OPENAI_API_KEY` | optional | empty | Used for speech when `STT_PROVIDER=openai`, and for intent parsing when `LLM_PROVIDER=openai`. |
| `LLM_PROVIDER` | optional | empty → rules | `openai` or `groq`. Anything else, or a missing key, uses the deterministic Hinglish parser. The model is never asked to compute money. |
| `GROQ_API_KEY` | optional | empty | Groq key for OpenAI-compatible chat completions when `LLM_PROVIDER=groq`. |
| `LLM_MODEL` | optional | `gpt-4.1-mini` (OpenAI) or `llama-3.3-70b-versatile` (Groq) | Overrides the chat model. |
| `STT_MODEL` | optional | `saaras:v4` or `gpt-transcribe` | Overrides the transcription model. `whisper-1` and `gpt-4o-transcribe` are not the default; they shut down 26 Feb 2027. |
| `UPI_VPA` | optional | `billbolo@upi` | Payee VPA in `upi://pay`. Amount is the rounded payable. Replace with the shop’s VPA. |
| `UPI_PAYEE_NAME` | optional | `Bill Bolo` | Payee name (`pn`) on the UPI URI. |
| `DATABASE_PATH` | optional | `/data/billbolo.db` in Docker, `data/billbolo.db` locally | SQLite file. The Docker volume keeps it across restarts. |
| `STATIC_DIR` | optional | `/app/static` in Docker | Built frontend. FastAPI serves it on the same port as `/api`. |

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
  parse -->|no key| rules[Hinglish rules]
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

The repo also deploys to Vercel as-is (this does not change `docker compose up`). `vercel.json` builds the Vite app from `frontend/` as static files and routes `/api/*` to `api/index.py`, which loads the same FastAPI app on Vercel's Python runtime. Root `requirements.txt` mirrors `backend/requirements.txt` for the function. No env vars are needed (browser speech-to-text, rule parser). On Vercel, SQLite lives in `/tmp` and is re-seeded on each cold start, so saved bills and catalogue edits are temporary; the first request after idle can take a few seconds.

## Matching and disambiguation

The seeded catalogue is 45 kirana items. Each has a unit, a GST-inclusive price, a rate of 0, 5, 12 or 18 percent, and aliases in Roman and Devanagari.

A spoken name is normalised the same way as every alias: Devanagari digits and a small phrase dictionary (दो → do, आटा → atta, दूध → doodh), then a schwa-dropping transliteration, then lowercasing, with hyphens and punctuation removed.

Match order:

1. **Exact alias.** The normalised name equals an alias, or the spaceless forms match (`parleg` = `parle g`). One item wins. Two or more items sharing that alias — `soap` and `sabun` are on Lifebuoy, Santoor and Lux — return **Kaunsa wala?** and nothing is added.
2. **Fuzzy**, only if nothing was exact. Score is the best of `token_sort_ratio` and compact `ratio` against each alias (not token-set, which would score “soap” at 100 inside “lifebuoy soap”). Threshold is 86. If another item is within 6 points, the UI asks instead of guessing.
3. **Unknown.** Below the threshold, the bill offers to add the item. Price and GST are typed in. They are never invented.

Corrections (`nahi, do doodh`, `atta hatao`) look at lines already on the open bill first, again by exact alias, so “doodh” updates Amul Taaza even though the printed name is longer.

## GST maths

Catalogue prices are what the customer pays per unit, **GST included**. All arithmetic uses `decimal.Decimal` with half-up rounding. The language model is not on this path.

For a line, `gross = qty × price` rounded to the paisa. At rate 0 the whole gross is taxable. Otherwise:

```
taxable = round_half_up(gross × 100 / (100 + rate), 0.01)
tax     = gross − taxable
CGST    = round_half_up(tax / 2, 0.01)
SGST    = tax − CGST
```

So taxable + CGST + SGST = gross exactly, and CGST + SGST = tax. A 2 kg atta line at ₹42 and 5% is gross ₹84.00, taxable ₹80.00, CGST ₹2.00, SGST ₹2.00. A ₹10 Parle-G at 18% is taxable ₹8.47, CGST ₹0.77, SGST ₹0.76.

Spoken units convert before pricing: grams to kilograms, millilitres to litres, and a darjan to 12 pieces when the catalogue unit is a piece.

The bill gross is the sum of line grosses. **Payable** is that gross rounded half-up to the rupee. Round-off is payable − gross (negative when the paisa was under 50). Per-rate rows sum the lines at each rate. The demo after “nahi, do doodh” (2 kg atta, 1 Parle-G, 2 Amul Taaza) is payable **₹150**.

## Eval

`make eval` creates a virtualenv if needed and runs `eval/utterances.json` through the rule parser, the matcher and the GST code. It writes `eval/results.json` and the table below. It does not call an LLM, so the numbers reproduce without keys.

<!-- EVAL_START -->
| Metric | Result |
| --- | --- |
| Utterances (N) | 78 |
| Expected item rows | 87 |
| Item accuracy | 100.0% (87/87) |
| Quantity accuracy | 100.0% (87/87) |
| Totals correct | 100.0% (78/78) |
| Exact utterances | 100.0% (78/78) |

Item accuracy is the share of labelled items that matched the right catalogue row. Quantity accuracy also requires the quantity. Totals correct is the share of utterances whose payable rupee (after round-off) equals the payable of the labelled items at catalogue prices. The run uses the rule-based parser, not an LLM.

No failures on this set.
<!-- EVAL_END -->

Item accuracy, quantity accuracy and totals-correct are defined in that block. Time-to-bill against typing is not measured.

`make test` runs the pytest suite, including the demo script above.

## Built with Wispr Flow

Wispr Flow was the dictation tool used while building Bill Bolo: prompts, UI copy and this README. Its public API is exclusive-access, so it is not integrated. Dictation from Wispr Flow into the billing box is just text, and the app parses it like anything typed. Speech inside the product is the browser’s hi-IN recogniser, or Sarvam Saaras v4 / OpenAI gpt-transcribe when a key is set.

## Roadmap

Not in this build:

- Offline mode and on-device speech recognition
- An Android app
- Tally or Khatabook export
- A voice udhaar ledger
- Inventory that decrements on each sale
- Tamil, Bengali and Marathi
- Wispr Flow’s API, if access is granted
- WhatsApp voice-note ordering (planned, not built): a customer sends an order as a WhatsApp voice note; the shop forwards it to a Bill Bolo WhatsApp bot (WhatsApp Business Cloud API) that transcribes it and replies with a ready bill.
