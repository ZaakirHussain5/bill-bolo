import { chromium } from "playwright";
import { mkdir } from "node:fs/promises";

const base = process.env.BASE_URL || "http://127.0.0.1:8080";
const out = process.env.OUT_DIR || "docs/screenshots";
await mkdir(out, { recursive: true });

const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
await page.goto(base, { waitUntil: "networkidle" });
await page.getByTestId("utterance").waitFor();

async function say(text) {
  const box = page.getByTestId("utterance");
  await box.fill(text);
  await box.press("Enter");
}

await say("two kilo atta, one Parle-G, three Amul milk");
const lines = page.getByTestId("bill-lines");
await lines.getByText("heard · two kilo atta").waitFor();
await lines.getByText("heard · one Parle-G").waitFor();
await lines.getByText("heard · three Amul milk").waitFor();
await page.getByTestId("payable").getByText("178").waitFor();
await page.screenshot({ path: `${out}/billing.png` });

await page.getByTestId("tab-catalogue").click();
await page.getByTestId("catalogue-list").getByRole("button", { name: /Aashirvaad Atta/ }).waitFor();
await page.screenshot({ path: `${out}/catalogue.png` });

await page.getByTestId("tab-history").click();
await page.getByTestId("history-list").getByText("Bill #1").waitFor();
await page.screenshot({ path: `${out}/history.png` });

await page.getByTestId("tab-billing").click();
await say("and one soap");
await page.getByTestId("disambiguation").waitFor();
await page.getByText("Which one?").waitFor();
await page.getByRole("button", { name: /Lifebuoy/ }).waitFor();
await page.getByRole("button", { name: /Santoor/ }).waitFor();
await page.screenshot({ path: `${out}/disambiguation.png` });

// Hindi mode: the switcher changes UI copy, voice locale and replies.
await page.getByTestId("lang-hi").click();
await page.getByText("कौन सा वाला?").waitFor();
await page.waitForTimeout(400);
await page.screenshot({ path: `${out}/hindi.png` });
await page.getByTestId("lang-en").click();

await browser.close();
console.log("wrote screenshots to", out);
