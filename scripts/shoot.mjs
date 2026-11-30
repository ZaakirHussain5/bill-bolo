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

await say("do kilo atta, ek Parle-G, teen Amul doodh");
const lines = page.getByTestId("bill-lines");
await lines.getByText("suna · do kilo atta").waitFor();
await lines.getByText("suna · ek Parle-G").waitFor();
await lines.getByText("suna · teen Amul doodh").waitFor();
await page.getByTestId("payable").getByText("178").waitFor();
await page.screenshot({ path: `${out}/billing.png` });

await page.getByTestId("tab-catalogue").click();
await page.getByTestId("catalogue-list").getByRole("button", { name: /Aashirvaad Atta/ }).waitFor();
await page.screenshot({ path: `${out}/catalogue.png` });

await page.getByTestId("tab-history").click();
await page.getByTestId("history-list").getByText("Bill #1").waitFor();
await page.screenshot({ path: `${out}/history.png` });

await page.getByTestId("tab-billing").click();
await say("aur ek soap");
await page.getByTestId("disambiguation").waitFor();
await page.getByText("Kaunsa wala?").waitFor();
await page.getByRole("button", { name: /Lifebuoy/ }).waitFor();
await page.getByRole("button", { name: /Santoor/ }).waitFor();
await page.screenshot({ path: `${out}/disambiguation.png` });

await browser.close();
console.log("wrote screenshots to", out);
