# Voice parsing: rates, fractions, "tel", mixed add/remove, long rants

What the parser and the bill do with the phrases below, and the calls made where the phrasing is ambiguous.
Everything here works on the rules parser. The model path (LLM_PROVIDER=openai) has the same fields in its
schema and prompt, so both paths end in the same bill.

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
