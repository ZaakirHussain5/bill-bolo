import assert from "node:assert/strict";
import test from "node:test";
import { interpretUtterance, reconcileSpots, type Spot } from "./src/provisional.ts";
import type { CatalogueItem } from "./src/types.ts";

const atta: CatalogueItem = {
  id: 1,
  slug: "atta",
  name: "Aashirvaad Atta",
  name_hi: "आटा",
  aliases: ["atta", "aata", "आटा"],
  unit: "kg",
  price: "42.00",
  gst_rate: "5",
  category: "staples",
};

const milk: CatalogueItem = {
  id: 2,
  slug: "milk",
  name: "Amul Taaza Milk",
  name_hi: "दूध",
  aliases: ["amul milk", "milk"],
  unit: "packet",
  price: "28.00",
  gst_rate: "5",
  category: "dairy",
};

const otherMilk: CatalogueItem = { ...milk, id: 3, slug: "md", name: "Mother Dairy Milk", aliases: ["mother dairy", "milk"] };

test("a spoken item shows before the sentence ends", () => {
  const spots = interpretUtterance("two kilo atta", [atta, milk]);
  assert.equal(spots.length, 1);
  assert.equal(spots[0].name, "Aashirvaad Atta");
  assert.equal(spots[0].qty, 2);
});

test("a later correction updates the same item instead of adding another", () => {
  const spots = interpretUtterance("do kilo atta nahi teen kilo", [atta]);
  assert.equal(spots.length, 1);
  assert.equal(spots[0].qty, 3);
});

test("an ambiguous name is not guessed", () => {
  assert.deepEqual(interpretUtterance("three milk", [milk, otherMilk]), []);
  const named = interpretUtterance("three amul milk", [milk, otherMilk]);
  assert.equal(named[0]?.itemId, 2);
});

test("provisional lines disappear once the server has the same item and quantity", () => {
  const spots = interpretUtterance("two kilo atta", [atta]);
  const pending = reconcileSpots(spots, []);
  assert.equal(pending.extras.length, 1);
  const firm = reconcileSpots(spots, [{ item_id: 1, qty: "2" }]);
  assert.deepEqual(firm.extras, []);
  assert.deepEqual(firm.edits, []);
  const corrected = reconcileSpots(
    spots.map((spot: Spot) => ({ ...spot, qty: 3 })),
    [{ item_id: 1, qty: "2" }],
  );
  assert.deepEqual(corrected.extras, []);
  assert.deepEqual(corrected.edits, [{ itemId: 1, qty: 3 }]);
});
