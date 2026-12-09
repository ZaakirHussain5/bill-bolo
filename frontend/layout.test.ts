import assert from "node:assert/strict";
import test from "node:test";
import { layoutFrom, layoutPayload, paperClass, paperWidth } from "./src/layout.ts";

test("layout text is trimmed to the fields the printer uses", () => {
  const layout = layoutFrom({
    businessName: "Sharma General Store",
    paper: "80",
    gstin: "29abcde1234f1z5",
    showPhone: false,
    logoDataUrl: "data:image/png;base64,abc",
    paperSize: "nope",
  });
  assert.equal(layout.paper, "80");
  assert.equal(layout.gstin, "29ABCDE1234F1Z5");
  assert.equal(layout.showPhone, false);
  assert.equal(layout.logoDataUrl, "data:image/png;base64,abc");
  assert.equal(paperClass(layout.paper), "paper-80");
  assert.equal(paperWidth("58"), "58mm");
  assert.equal(paperWidth("a4"), "210mm");
  assert.equal("logoDataUrl" in layoutPayload(layout), false);
  assert.equal(layoutFrom({ paper: "letter" }).paper, "a4");
});
