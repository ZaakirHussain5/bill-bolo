import assert from "node:assert/strict";
import test from "node:test";
import { suggestItems, quickPicks } from "./src/cataloguePick.ts";
import { payableRupees, planSync, withItem, withPrice, withQty, withoutLine } from "./src/offline.ts";
import type { Bill, CatalogueItem, Customer } from "./src/types.ts";

const customer: Customer = { name: "", phone: "", gstin: "", state: "" };

function line(partial: Partial<Bill["lines"][number]>): Bill["lines"][number] {
  return {
    id: 1,
    item_id: 1,
    name: "Aashirvaad Atta",
    name_hi: "आटा",
    qty: "2",
    unit: "kg",
    unit_price: "42.00",
    gst_rate: "5",
    heard: "atta",
    needs_rate: false,
    discount_kind: "",
    discount_value: "0",
    gross: "84.00",
    ...partial,
  };
}

function bill(lines: Bill["lines"], extra?: Partial<Bill>): Bill {
  return {
    id: 3,
    created_at: "2026-12-09T10:00:00+05:30",
    day_label: "9 Dec 2026",
    time_label: "10:00 AM",
    status: "open",
    customer,
    lines,
    subtotal: "0.00",
    discount_total: "0.00",
    discount_kind: "",
    discount_value: "0",
    gst_mode: "inclusive",
    tax_split: "auto",
    tax_split_applied: "cgst_sgst",
    shop_state: "",
    igst_total: "0.00",
    taxable_total: "0.00",
    cgst_total: "0.00",
    sgst_total: "0.00",
    gross_total: "0.00",
    round_off: "0.00",
    payable: "0.00",
    payable_rupees: 0,
    breakup: [],
    upi_uri: null,
    qr_svg: null,
    whatsapp_url: null,
    missing_rates: 0,
    missing_names: [],
    ready: true,
    whatsapp_text: "",
    speech_total: "",
    ...extra,
  };
}

const atta: CatalogueItem = {
  id: 10,
  slug: "aashirvaad-atta",
  name: "Aashirvaad Atta",
  name_hi: "आटा",
  aliases: ["atta", "aata"],
  unit: "kg",
  price: "42.00",
  gst_rate: "5",
  category: "staples",
};

test("payable rounds half up to the rupee", () => {
  assert.equal(payableRupees([{ qty: "2", unit_price: "42.00" }, { qty: "1", unit_price: "10.40" }]), 94);
  assert.equal(payableRupees([{ qty: "1", unit_price: "10.50" }]), 11);
  assert.equal(payableRupees([{ qty: "1", unit_price: "10.49" }]), 10);
});

test("offline edits become a sync plan", () => {
  const server = bill([
    line({ id: 1, qty: "2", unit_price: "42.00" }),
    line({ id: 2, name: "Parle-G", qty: "1", unit_price: "10.00", item_id: 11 }),
  ]);
  let local = withQty(server, 1, "3");
  local = withPrice(local, 2, "12");
  local = withoutLine(local, 2);
  local = withItem(local, atta, "1");
  local = { ...local, customer: { ...customer, name: "Asha", state: "Karnataka" } };
  const ops = planSync(server, local);
  assert.deepEqual(
    ops.map((op) => op.op),
    ["customer", "patch", "delete", "choose"],
  );
  const patch = ops.find((op) => op.op === "patch");
  assert.ok(patch && patch.op === "patch" && patch.id === 1 && patch.qty === "3");
  const choose = ops.find((op) => op.op === "choose");
  assert.ok(choose && choose.op === "choose" && choose.item_id === 10 && choose.qty === "1");
  assert.equal(local.lines.find((row) => row.id < 0)?.gross, "42.00");
  assert.equal(local.payable_rupees, payableRupees(local.lines));
});

test("quick picks and suggestions use the catalogue, not the transcript", () => {
  const milk: CatalogueItem = { ...atta, id: 12, slug: "amul-taaza", name: "Amul Taaza Milk", aliases: ["milk", "doodh"], category: "dairy", price: "28.00" };
  const sugar: CatalogueItem = { ...atta, id: 13, slug: "sugar", name: "Sugar", aliases: ["chini", "sugar"], price: "42.00" };
  const items = [atta, milk, sugar];
  assert.deepEqual(quickPicks(items).map((pick) => pick.label), ["Atta", "Milk", "Sugar"]);
  const meant = suggestItems("aata doodh chini", items);
  assert.deepEqual(meant.map((item) => item.name), ["Aashirvaad Atta", "Amul Taaza Milk", "Sugar"]);
  assert.equal(suggestItems("hmm", items).length, 0);
});
