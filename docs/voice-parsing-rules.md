# Voice parsing: rates, fractions, "tel", mixed add/remove, long rants

What the parser and the bill do with the phrases below, and the calls made where the phrasing is ambiguous.
Everything here works on the rules parser, which is what runs when LLM_PROVIDER is unset. With LLM_PROVIDER=openai
the LLM-first action parser (section 7) answers first and these rules are its fallback.

## 1. A rate said aloud

A rate sets that line's unit price for this bill only. The catalogue is not changed.

| Said | Means | Result |
|---|---|---|
| "doodh 30 rupaye", "milk at 30", "milk @30", "milk rate 31", "ek soap 40 wala" | rate per unit | qty 1 (or the quantity said) at that rate |
| "2 kilo atta 45 rupaye kilo", "atta 45 per kilo", "atta ₹45/kg", "45 rs/kg" | rate per kilo | 2 kg at 45 |
| "2 milk for 60 rupees", "2 kilo atta 90 ka" | line total with a quantity | rate = total / quantity (30, 45) |
| "100 rupees worth of atta", "100 ka atta" | rupees' worth of loose goods | quantity = rupees / rate (2.381 kg at 42 = 100) |
| "maggi 14 ka", "10 ka parle g" | pack price of packed goods | 1 packet at that price |

Calls:
- **"N ka" depends on the item.** For loose goods (catalogue unit kg or litre) it means rupees' worth. For packed
  goods (packet or piece) it means the pack price. "N wala" is always a rate. "for N rupees" and "worth" are always totals.
- **A bare "N rupaye" after an item is a rate**, not a total ("doodh 30 rupaye"). Use "for" or "ka" for a total.
- **No quantity said:** a rate on an item already on the bill changes only its rate (quantity untouched). If the
  item is not on the bill it is added once at that rate. Without a rate, "doodh" still asks "how many?".
- **Rate said again for an item already on the bill** merges into the same line and the latest rate wins for the
  whole line.
- **Rate per gram, per 100 gram or per dozen:** converted to the line's unit (5 rupaye per 100 gram on atta is 50 a kilo).
- **Sanity:** a rate of zero or above 1,00,000 is refused: the catalogue rate is kept and the reply says so.
- **Not in the catalogue:** "one kilo quinoa at 300 rupees" is a complete line, no rate to fill in.
- **Several matches and a rate** ("ek soap 40 wala"): if exactly one candidate costs the rate said, it is chosen.
  Otherwise the reply is "Which one?" and the rate is kept in what was heard, so picking a soap applies it.
- The rate is never part of the quantity, so "2 kilo atta 45 rupaye kilo" is 2 kg, not 45.

## 2. "tel" and "oil"

A bare category word is not a product. "tel", "oil", "cooking oil", "तेल" ask "Which one?" with every oil in the
catalogue. Named oils ("sarson tel", "mustard oil", "fortune oil", "sunflower oil") resolve as before.

## 3. Fractions

pav kilo 0.25 kg, aadha kilo 0.5, sawa kilo 1.25, dedh kilo 1.5, dhai kilo 2.5, paune kilo 0.75,
paune do kilo 1.75, saade teen kilo 3.5. A "pav" is a quarter only before kilo or litre ("pav bhaji" and a bread pav are left alone).
When the item is sold by the packet or piece (the catalogue's chai patti is a Tata Tea Gold packet), a fraction of a
packet is not a quantity, so the reply asks "How many Tata Tea Gold?" instead of billing 0.25 packet.

## 4. Add and remove in one sentence

"2 maggi daalo, atta hatao", "add 2 maggi and remove atta", "atta hatao aur 2 maggi daalo". The add half is added,
the remove half is removed, and the reply says both. If the item to remove is not on the bill, the reply says so
and the add still goes through. A plain remove list ("atta aur besan hatao") is unchanged. Only a remove verb
(hatao, nikaalo, remove, delete, ...) splits a sentence; "atta nahi, maggi" keeps its old swap meaning.

## 5. Long input

Input over 300 characters is a "long input". The reply is a summary, never an echo:
"Added 7 items, bill total 729 rupees: Aashirvaad Atta, Maggi, Amul Taaza Milk and 4 more". The first three
names are listed. The text of each bill line's "heard" is cut to 120 characters. The request limit is 4,000 characters.

What gets billed from a rant:
- Items that match the catalogue, with their quantity and unit.
- Items buried in chatter ("mehmaan aaye hain isliye do kilo atta") are rescued: the product is the longest run of up
  to three words that is exactly a catalogue name or alias.
- Words that are not in the catalogue are billed only if they have a unit or a rate said with them
  ("do kilo quinoa"). Anything else is dropped, so a rant does not leave junk lines waiting for a rate.
- A sentence of more than five words that matches nothing is not billed as an item, long input or not.
- If the rant names an oil, it asks which one, as above.


## 6. Set a quantity: "change the quantity of atta to 10"

These phrases set the quantity of a line that is already on the bill. They never create an item whose name starts with
"quantity of", "change", "set" or "update".

| Said | Means |
|---|---|
| "change / update / set / make the quantity of Aashirvaad Atta to 10", "quantity of atta 10" | atta line = 10 |
| "atta ki quantity 10 karo / kar do", "atta ka qty 10 karo", "atta ki matra 10 kar do" | atta line = 10 |
| "atta 10 kar do", "atta ko 10 karo", "atta ko 10 kilo kar do" | atta line = 10 |
| "set atta to 10", "make atta 10 kilo", "increase / reduce atta to 10" | atta line = 10 |
| "आटे की मात्रा 10 कर दो", "आशीर्वाद आटा की क्वांटिटी 10 करो", "आटे को दस किलो कर दो", "आटा 10 कर दो" | atta line = 10 |

Calls:
- **The line keeps its own unit.** "to 10" on a per-kilo line is 10 kg, not 10 pieces. A unit that converts (grams on a kilo
  line, ml on a litre line, dozens on a piece line) is converted: "set atta to 500 gram" is 0.5 kg. A unit that does not fit
  the item ("4 packet" of loose atta) is ignored and the line's unit stays.
- **Names are fuzzy** the same way as everywhere else: "Ashirwad", "Aashirvaad", "आटे"/"आटा" all find the atta line.
- **Not on the bill:** the item is added at that quantity with its catalogue rate ("set maggi to 5" adds 5 packets at the catalogue
  price). A product that is not in the catalogue is added like any unknown item and asks for its rate.
- **No number** ("change the quantity of atta") asks "How many kilos of Aashirvaad Atta?" and leaves the line as it is.
- **Zero** removes the line. **Negative** is refused. **Huge** quantities follow the usual guardrails: over the "ask first"
  limit (50 kg) waits for a yes, over the hard limit (1000 kg) is refused. A rate said with it ("set atta to 10 kilo at 45") sets that line's rate.
- **Several items** ("set atta to 7 and besan to 3") are all set. If a sentence mixes a set-quantity chunk with a plain add
  ("set atta to 10 and add 2 maggi"), the whole sentence is read as set-quantity, so an item already on the bill is set, not added to.
- **An add verb wins** over "kar do": "add parle g paanch kar do" is still an add.
- **Not covered:** relative changes ("2 aur badhao", "increase atta by 2") and swaps ("change atta to besan").
- **Model path:** with LLM_PROVIDER=openai or groq, a set-quantity phrase is still read by the rules (like customer and discount
  phrases), so the model is never asked and cannot turn it into an item. The model prompt also knows the phrases, and any name the
  model returns that starts with a command word is cleaned and switched to update. Production runs with LLM_PROVIDER unset, which is the rules parser.


## 7. LLM-first action parser (LLM_PROVIDER=openai)

Code: backend/app/llm_actions.py. One chat-completions call per utterance with a strict JSON schema
(structured outputs). The model gets the prompt, the catalogue (all of it up to 40 items, otherwise the best fuzzy
matches plus the items on the bill), the open bill lines (line_id, name, qty, unit, rate), the detected language and
the utterance. It returns an ordered list of actions:

add, set_qty, change_qty_by, remove, swap, set_rate, set_discount, set_gst, set_customer, query, share, clear_bill,
clarify, unknown_item.

Each action is checked before anything changes:
- line_id must be on the bill and item_id in the catalogue; an unknown id is dropped, never guessed.
- A rate, amount or discount must be a number that was actually said; otherwise it is dropped (the catalogue rate stays).
- An unknown item's name must be words that were said. Command words ("quantity of", "set", ...) are cut from names.
- Everything is then applied through apply_parsed, so the quantity caps and "are you sure" questions, the big-discount
  question, rate sanity and the long-input summary all apply to model output exactly as to the rules.
- clarify with catalogue names shows the usual pick-one choices; a free question is asked and its answer goes back to the
  model with the question attached. Answers to the app's own questions (how many, yes/no) stay on the rules.

Fallback: a timeout (LLM_TIMEOUT_S, default 2.5 s), an HTTP error, invalid JSON or any error while applying makes the
request roll back and the rules parser answer instead. The reply's "parser" field says which ran (llm-actions or
rules), and the server log has one line per utterance with the model, the milliseconds and the actions.

Model: gpt-4.1-mini (LLM_MODEL overrides it). Non-reasoning, temperature 0. Measured with eval/llm_actions_eval.py:
42/42 on the tuning set (p50 835 ms, p95 1417 ms) and 21/21 on a held-out set written after tuning (p50 857 ms,
p95 1292 ms). gpt-4o-mini scored 38/42 with similar latency; gpt-4.1-nano is not available to the key.
