import assert from "node:assert/strict";
import test from "node:test";
import { splitClauses, takeClauses } from "./src/clauses.ts";

const live = { flush: false, settled: false, hold: false };
const settled = { flush: false, settled: true, hold: false };
const flush = { flush: true, settled: true, hold: false };

test("commas and run-on orders split into items", () => {
  assert.deepEqual(splitClauses("two kilo atta, one parle g, three amul milk"), [
    "two kilo atta",
    "one parle g",
    "three amul milk",
  ]);
  assert.deepEqual(splitClauses("two kilo atta one parle g three amul milk"), [
    "two kilo atta",
    "one parle g",
    "three amul milk",
  ]);
});

test("one and a half stays a single quantity", () => {
  assert.deepEqual(splitClauses("one and a half kilo sugar"), ["one and a half kilo sugar"]);
  assert.deepEqual(splitClauses("one and a half kilo sugar and two milk"), [
    "one and a half kilo sugar",
    "two milk",
  ]);
});

test("live speech commits finished clauses and keeps the tail", () => {
  const first = takeClauses("two kilo atta one parle g", "", live);
  assert.equal(first?.say, "two kilo atta");
  const second = takeClauses("two kilo atta one parle g three milk", first?.applied || "", live);
  assert.equal(second?.say, "one parle g");
  const last = takeClauses("two kilo atta one parle g three milk", second?.applied || "", flush);
  assert.equal(last?.say, "three milk");
  assert.equal(takeClauses("two kilo atta one parle g three milk", last?.applied || "", flush), null);
});

test("a short pause can commit a single finished item", () => {
  const taken = takeClauses("two kilo atta", "", settled);
  assert.equal(taken?.say, "two kilo atta");
  assert.equal(takeClauses("two", "", settled), null);
});

test("a correction stays together until the phrase finishes", () => {
  assert.equal(takeClauses("no, two milk", "", settled), null);
  assert.equal(takeClauses("no, two milk", "", flush)?.say, "no, two milk");
});

test("a follow-up answer waits for the end of the session", () => {
  assert.equal(takeClauses("three", "", { flush: false, settled: true, hold: true }), null);
  assert.equal(takeClauses("three", "", { flush: true, settled: true, hold: true })?.say, "three");
});
