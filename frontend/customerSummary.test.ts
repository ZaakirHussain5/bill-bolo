import assert from "node:assert/strict";
import test from "node:test";
import { customerFilled, customerPanelOpen, customerSummary } from "./src/customerSummary.ts";
import type { Customer } from "./src/types.ts";

const blank: Customer = { name: "", phone: "", gstin: "", state: "" };

test("empty customer has no summary", () => {
  assert.equal(customerFilled(blank), false);
  assert.equal(customerSummary(blank), "");
});

test("summary is name and phone, with GSTIN kept out of the line", () => {
  const customer: Customer = { name: "Rekha Stores", phone: "9845067890", gstin: "29ABCDE1234F1Z5", state: "Karnataka" };
  assert.equal(customerFilled(customer), true);
  assert.equal(customerSummary(customer), "Rekha Stores · 98450 67890");
});

test("accordion opens only for a toggle or a missing phone", () => {
  assert.equal(customerPanelOpen(false, "toggle"), true);
  assert.equal(customerPanelOpen(true, "toggle"), false);
  assert.equal(customerPanelOpen(true, "pick"), false);
  assert.equal(customerPanelOpen(true, "new-bill"), false);
  assert.equal(customerPanelOpen(false, "voice"), false);
  assert.equal(customerPanelOpen(true, "voice"), true);
  assert.equal(customerPanelOpen(false, "need-phone"), true);
});
