# Reports and Talk to your data

Design for approval. This does not change the app. The pictures are a static mockup, `docs/design/reports-mockup.html`, with made-up sample figures so the screens agree with each other. They are not the output of the seed generator described below.

The hackathon demo is a voice feature. A shopkeeper asks a question, hears the answer, and sees a small chart or table. The report tabs stay light. Stock is not built.

## What the app stores today

Reports today is a placeholder (`frontend/src/Reports.tsx`): “Coming soon.”

| Already stored | Useful for |
| --- | --- |
| `bills` and `bill_lines`: time (`created_at`, Asia/Kolkata), qty, unit, price, GST rate, line and bill discounts, customer name / phone / GSTIN / state, status `open` or `closed` | Sales, customers, items, GST, busy day and hour |
| Catalogue `items`: name, unit, price, GST rate, category. No quantity | Naming items. Not stock |
| GST maths in `price_bill` (`backend/app/gst.py`). Totals are computed, not stored | The only GST formula reports may use |
| `POST /api/stt` and `speak()` → `POST /api/tts` | The question and the spoken reply |
| `bill_lines.heard` | The billing transcript. Reports must not show it or send it to a model |

There is no stock column, no purchase book, and no payment mode. Cash, UPI, udhaar and profit cannot be answered. WhatsApp orders live in `wa_orders` (and the related `wa_*` tables). The bill WhatsApp builds in memory is rolled back and is not a row in `bills`.

Bills are scoped with `owns(bill, acting_user_id)`. With sign-in removed, the shared demo shop is the anonymous shop: `user_id` is null. The catalogue is shared. Anything we add for stock later must not be a column on `items`, or a second shop would overwrite it.

## Sample shop

The demo needs a few months of bills or the chat has nothing to say. Seed them into the shared demo shop only.

- New column `bills.seed_tag` (`TEXT NOT NULL DEFAULT ''`), added the same way as the other late columns (`COLUMN_PATCHES`).
- Sample rows use `seed_tag = 'sample-v1'`, `user_id` null, `status = 'closed'`, and an empty `heard`.
- A setting `demo_reports_seed` holds the tag. If it already matches, the seed returns and writes nothing.
- A newer tag deletes only bills where `user_id` is null and `seed_tag` starts with `sample-`. Lines go with the bill (the existing cascade). Bills with an empty `seed_tag` are never updated or deleted. Bills with a real `user_id` are never touched.
- The seed never reads or writes `wa_orders`, `wa_messages`, `wa_meta`, or any other `wa_*` table.
- `DEMO_REPORTS` defaults on so a cold demo is full. `backend/tests/conftest.py` sets it to `0` so current tests keep an empty history. A focused test turns it on.
- Generator: `random.Random(20261211)`, 1 Sep 2026 through 11 Dec 2026, about 250 to 320 closed bills. Use catalogue price, unit and GST rate. Busier weekdays, quieter Sundays, hours between 8 and 20. Quantities such as 0.5, 1, 2, 3 and 5, with packets more common than tins of oil. About five named customers who return across the months, about thirty names used once, and roughly half the bills with no customer (walk-in). A few percent discounts so GST is not only the no-discount path.

The screenshots are one illustrative November (148 bills, ₹41,060 paid) so every tab adds up. The generator will not reproduce those exact rupees. Both are sample data, and the screen says so.

While this shop has any `sample-` bill, the reports header shows a small **Sample data** badge. The chat says the figures include sample bills.

Stock is not seeded. There is nowhere to put it. If a later change adds a per-shop count, the same function can fill tagged counts for `user_id` null only, still without touching `wa_*`.

## Tabs

Light, one date chip row: **Today**, **This week** (Monday through today, IST), **Last month** (the previous calendar month). Default **Last month**, so the demo is not a single empty day. The chip is the range for the tabs. A question can name a different range; the answer says which one it used.

Money is `price_bill`. Never a second GST formula, never binary floats. Sales KPIs sum each bill’s rounded payable. Item amounts are the priced line gross, before that round-off. The GST tab is the paisa split. Skip lines with no rate, and say how many were skipped. Include the open bill when it has priced lines, and say so.

| Tab | What it shows | Data |
| --- | --- | --- |
| Sales | Paid, bill count, average bill, GST. A bar per week inside the range, plus the same rows | Bills |
| Customers | Best repeat customer, count of names who came back, one-offs, walk-in total. A short table. Repeat means a non-empty name on at least two bills. Walk-in is not a person | Bills |
| Items | Highest amount, lowest amount among items that sold, and a catalogue item that sold none. A short ranked table | Bills joined to the catalogue |
| GST | Taxable, CGST, SGST, IGST, and a row per rate. Note that taxable + tax + round-off is the payable | `price_bill` |
| Stock | **Coming soon.** One sentence: shelf quantity is not stored. No fake counts | Not stored |

No payment-mode tab.

Desktop is the same wide column the counter already uses (max about 1180px), cards on cream, Jost, ink and marigold. Phone stacks the four numbers in a 2×2 grid, keeps the bars, and turns the GST grid into one card per rate. Reports stay under More on a phone and in the section pill on a wider screen.

## Talk to your data

This is the feature the finale should see. On a wide screen it is a column on the right, open from **Ask**, with the current tab still visible. On a phone it is the whole page above the bottom bar. Closing it returns to the same tab and chip.

Voice uses the billing recorder and `POST /api/stt`. While it listens, the panel shows a waveform and “Hearing you…”. It does not show a live transcript, partial words, or `bill_lines.heard`. The mic is muted while the reply is spoken, same as billing, so it does not hear itself. If speech-to-text fails: “Didn’t catch that. Type it instead.” No text from the failed audio.

**Decision.** The question, whether typed or spoken, appears as the user’s bubble. Billing never echoes recognised speech. This panel does, because otherwise the shopkeeper cannot see what was asked. If that should match billing instead, the bubble can say “Voice question” and the words still go to the API unshown.

The reply is a short sentence, a bar chart or a table of at most eight rows, and the same sentence spoken with the existing `speak()` (server voice when a key is set, browser voice otherwise). Under it, **How I got this** is collapsed by default and opens to the SQL that actually ran, the row count, and the date range. Sample bills are named there too.

Empty range: “No bills from 1 to 30 Nov 2026.” Errors use the existing red banner and do not invent a figure. Out of scope, said plainly and with no number:

- Stock or “what’s running low?”: “Stock isn’t counted yet, so I can’t say what’s low.”
- Cash, UPI, udhaar, profit: that fact is not on the bill.
- WhatsApp sender or another shop: those tables are not in the views.
- A question the checker cannot make safe: “I couldn’t read that from this shop’s bills.” The chips stay on screen.

Example chips, in the languages the demo will try:

- Show sales for last month
- Which item sold the most?
- Which sold the least?
- Top 3 repeat customers
- Aaj kitna bika?
- पिछले महीने की बिक्री दिखाओ

## Questions, and what answers them

The fast path runs first. It is a deterministic match, in English, Hinglish and Hindi, and it does not call a model. The range words are read separately from the intent. “Last month” is the previous calendar month. “Last N months” is that many full calendar months, not including the current partial month, N from 1 to 12. “This week” is Monday through today. “Today” is today. If the question names no range, the chip is used. The answer states the range.

Each fast path runs a real query over the shop frame below and shows that SQL.

| You can ask | Also understood as | Intent | What runs |
| --- | --- | --- | --- |
| Show sales for last month | pichle mahine ki sale, पिछले महीने की बिक्री दिखाओ | `sales_summary` | Sum of payable, count, average, for that month |
| Show sales for last 3 months | last N / pichle N mahine / पिछले N महीने | `sales_summary` | Same, over N full months |
| Show sales for this week | is hafte, इस हफ्ते | `sales_summary` | Monday through today |
| Show sales for today | aaj kitna bika, आज कितना बिका | `sales_summary` | Today |
| Which item sold the most? | sabse zyada kya bika, सबसे ज्यादा क्या बिका | `item_rank` | Highest line amount, top 5 for the chart |
| Which sold the least? | sabse kam, सबसे कम क्या बिका | `item_rank` | Lowest amount among items with a sale, top 5 from the bottom |
| Show me top 3 repeat customers | repeat customers, बार बार आने वाले | `top_customers` | Names on at least two bills, by payable, limit 3. Walk-in excluded |
| Revenue by day | din ke hisaab se, दिन के हिसाब से बिक्री | `sales_by_day` | Payable per `sale_date` |
| What’s the average bill? | average bill kitna, औसत बिल | `sales_summary` | The average field, spoken |
| Who is the best customer? | sabse bada customer, सबसे अच्छा ग्राहक | `top_customers` | Limit 1, any named customer |
| How much atta did we sell? | atta kitna bika, आटा कितना बिका | `item_sales` | Catalogue match on the name, then sum qty and amount. Unknown name: say it is not in the catalogue |
| Which items are slow? | dheere bikne wala, धीरे बिकने वाला | `item_rank` | Lowest quantity, and catalogue items with no sales in range. Say this is sales, not shelf stock |
| What’s running low? | stock kam hai kya, स्टॉक कम है क्या | `stock_low` | No query. The refusal above. Not a model call |

Anything else, such as “Which day in November did milk sell the most?”, falls through to text-to-SQL. The mockup’s open answer is that question. The chips are the fast path.

## Text-to-SQL

One small model, the existing `OPENAI_API_KEY`, never sent to the browser. Default model **`gpt-6-luna`** (cheap, high-volume, about $0.10 / $0.50 per million tokens). Override with **`DATA_CHAT_MODEL`**. Call Chat Completions the way `llm.py` already does, with a strict JSON schema, `reasoning_effort` set to `none` so Luna does not spend a reasoning pass on this, and temperature 0 when the API accepts it. This is separate from `LLM_MODEL`, which stays the billing parser.

The model does not get a code sandbox. The only generated program that runs is one `SELECT`. A chart spec is data our code applies. It is not executed.

No key: the fast path still answers the table above. Anything else gets the chips and no invented number. Tests run in that mode.

### Shop frame

For this request only, price this shop’s bills with `price_bill` and load three temporary tables. The model is told these names and these columns, and nothing else. Building them is our code, before the read-only transaction, because a read-only transaction cannot create tables and because GST must not be reimplemented in SQL.

`shop_bills`: `bill_id`, `sale_date` (`YYYY-MM-DD`), `hour`, `is_open`, `customer_name` (empty means walk-in), `customer_state`, `payable`, `discount`, `taxable`, `cgst`, `sgst`, `igst`, `round_off`.

`shop_lines`: `bill_id`, `sale_date`, `hour`, `name`, `name_hi`, `item_id`, `category`, `qty`, `unit`, `amount`, `gst_rate`.

`shop_items`: `item_id`, `name`, `name_hi`, `category`, `unit`, `price`, `gst_rate`, `active`.

Not copied, so they cannot be selected: `heard`, phone, GSTIN, `user_id`, `seed_tag`, sessions, settings, and every `wa_*` table. Other shops are absent because the frame is built with `owns`. `sale_date` is a plain date string so the same comparison works on SQLite and Postgres. The prompt says to compare it that way and not to use dialect functions.

### Checker

Parse with [sqlglot](https://github.com/tobymao/sqlglot), dialect matching the engine (`sqlite` or `postgres`). Add `sqlglot` next to the other backend dependencies.

Reject unless all of these hold:

- Exactly one statement, and it is a `SELECT`. No second statement, no `SELECT … INTO`, no `FOR UPDATE`.
- No DDL or DML, no pragma, no `ATTACH`, no copy, no transaction statement.
- Every table, view and table-function reference is one of `shop_bills`, `shop_lines`, `shop_items`. No schema prefix (`pg_catalog`, `information_schema`, `sqlite_master`, `main.bills`).
- None of these functions: `readfile`, `writefile`, `load_extension`, `pg_read_file`, `pg_read_binary_file`, `pg_ls_dir`, `pg_sleep`, `lo_import`, `lo_export`, `dblink`.

Execute sqlglot’s rendered `SELECT`, not the raw string. If there is no limit, or the limit is above 50, set `LIMIT 50`.

### Running it

Postgres: `BEGIN READ ONLY`, `SET LOCAL statement_timeout = '2s'`, the `SELECT`, then `ROLLBACK`.

SQLite (tests and the default file): create the temp tables, then `PRAGMA query_only = ON`, run the `SELECT`, and turn `query_only` off in a `finally`. A progress handler interrupts the query after about 2 seconds.

Then drop the temp tables. Our code’s writes are the temp tables only. The model’s statement cannot be a write, and the transaction mode rejects one anyway.

One retry total. If the checker or the engine rejects the statement, send that error back once and ask for a new `SELECT`. A second failure stops. The reply is the plain “couldn’t read that” line, with no partial numbers.

### Words and charts

The model returns JSON: `answerable`, `sql`, a `reason` when it is not answerable, a headline, and a chart spec `{kind: "bar" | "none", label, value}`. Our code builds the bars from the cells. If the named columns are missing, show the table and no chart. More than eight bars keeps the eight largest values; the disclosure still says how many rows came back (at most 50).

Every number in the headline and in the spoken sentence must appear in the result cells (commas ignored, so 1,848 and 1848 are the same). If one does not, drop the sentence and use a fixed line with no new figure, such as “Here are the rows.” The table stays. Fast-path sentences are filled from the cells, so they pass this check by construction. Fast-path lines exist in English, Hinglish and Hindi; the SQL path is asked to use the request language (`X-Bill-Lang`).

A refusal (`answerable: false`, stock, payment, empty range) is spoken only when the sentence contains no digit we did not put there.

## API

`GET /api/reports?preset=today|week|last_month`

One payload for the four live tabs: the KPI numbers, the week buckets, the customer rows, the item rows, the GST breakup, and `stock: {available: false}`. Shop scope is `owns`. Response includes `sample: true` when any row is tagged, so the badge can render.

`POST /api/reports/ask` with `{ "question": "..." }`. The server does not log the question or the audio.

```json
{
  "sample": true,
  "path": "sql",
  "range": { "from": "2026-11-01", "to": "2026-11-30" },
  "speech": "Saturday 14 November. Milk sold 1,848 rupees, from 66 packets.",
  "headline": "Saturday 14 November. Milk sold ₹1,848 that day, from 66 packets.",
  "table": { "columns": ["Day", "Packets", "Amount"], "rows": [["14 Nov", "66", "1848.00"]] },
  "chart": { "kind": "bar", "points": [{ "label": "Sat 14 Nov", "value": 1848 }] },
  "sql": "SELECT sale_date, SUM(qty) AS qty, SUM(amount) AS amount FROM shop_lines WHERE ...",
  "row_count": 5,
  "refused": null
}
```

`path` is `fast`, `sql`, or `refused`. `refused` is a short code such as `stock_not_tracked` or `not_safe`. No write, and this call does not commit shop data.

## Build, as estimates

About **8 hours**. The SQL checker is why it is longer than a quick tab pass. Do not turn on model SQL before the checker is in.

| Step | Estimate | Includes |
| --- | --- | --- |
| 1. Sample seed, `seed_tag`, tests that a normal bill and a `wa_orders` row survive a second run | 1.5 h | `DEMO_REPORTS=0` in the existing test setup |
| 2. Shop frame via `price_bill`, fast-path intents, `GET /api/reports` | 1.5 h | The question table above |
| 3. Light tabs, Sample data badge, stock coming-soon card | 1 h | Today / this week / last month |
| 4. Ask panel: mic, bubble, chart or table, `speak()`, How I got this | 1.5 h | Fast path only is already a demo |
| 5. sqlglot checker, read-only run, 2s cap, 50-row cap, one retry, number check | 2 h | `DATA_CHAT_MODEL`, default `gpt-6-luna` |

If the afternoon is gone after step 4: ship that. Open questions get the chip list and no query. That is still an honest voice demo of the scripted questions, in three languages, on the sample shop. Step 5 is the next block, not a shortcut around the checker.

Not in this build: a stock table, payment mode, an LLM that writes the fast-path numbers, persisting the chat, or a Python sandbox.

## Pictures

Static mockup only. Open `docs/design/reports-mockup.html`. `?tab=` is `sales`, `customers`, `items`, `gst` or `stock`. `?chat=1` opens the ask panel. Every figure on those screens is sample data.

| | Desktop | Phone |
| --- | --- | --- |
| Sales | [sales](screenshots/reports_sales_desktop.png) | [sales](screenshots/reports_sales_phone.png) |
| Customers | [customers](screenshots/reports_customers_desktop.png) | [customers](screenshots/reports_customers_phone.png) |
| Items | [items](screenshots/reports_items_desktop.png) | [items](screenshots/reports_items_phone.png) |
| GST | [gst](screenshots/reports_gst_desktop.png) | [gst](screenshots/reports_gst_phone.png) |
| Stock | [stock](screenshots/reports_stock_desktop.png) | [stock](screenshots/reports_stock_phone.png) |
| Ask, with a sample answer | [ask](screenshots/reports_chat_desktop.png) | [ask](screenshots/reports_chat_phone.png) |

## Decisions

1. The user’s bubble shows the typed or spoken question. Billing does not show a transcript. Say if the bubble should stay blank for voice.
2. Stock stays a coming-soon tab. “What’s running low?” is refused in words. Slow-moving items are answered from sales.
3. Model SQL is allowed only as one rendered `SELECT` on the three shop tables, after the fast path misses. No other program runs.
4. Sample bills are tagged, reseed deletes only those tags, and the badge stays up while they exist.
