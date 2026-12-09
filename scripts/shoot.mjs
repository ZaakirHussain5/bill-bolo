// Screenshots at phone, tablet and desktop sizes. Needs the app running and `playwright`.
// BASE_URL=http://127.0.0.1:8080 OUT_DIR=docs/screenshots node scripts/shoot.mjs
import { chromium } from "playwright";
import { mkdir } from "node:fs/promises";

const base = process.env.BASE_URL || "http://127.0.0.1:8080";
const out = process.env.OUT_DIR || "docs/screenshots";
await mkdir(out, { recursive: true });
const browser = await chromium.launch({ headless: true });

const sizes = {
  phone: { width: 390, height: 844 },
  tablet: { width: 820, height: 1180 },
  desktop: { width: 1440, height: 900 },
};

async function open(size) {
  const context = await browser.newContext({ viewport: sizes[size], deviceScaleFactor: 2 });
  const page = await context.newPage();
  await page.request.post(`${base}/api/bill/new`);
  await page.goto(`${base}/app`, { waitUntil: "networkidle" });
  await page.getByTestId("type-toggle").click();
  await page.getByTestId("utterance").waitFor();
  return { context, page };
}

async function say(page, text) {
  const box = page.getByTestId("utterance");
  await box.fill(text);
  await box.press("Enter");
  await page.waitForTimeout(500);
}

for (const size of ["desktop", "tablet", "phone"]) {
  const { context, page } = await open(size);
  await say(page, "two kilo atta, one Parle-G, three Amul milk");
  await page.getByTestId("payable").getByText("178").waitFor();
  await page.screenshot({ path: `${out}/billing-${size}.png` });

  if (size !== "tablet") {
    await say(page, size === "phone" ? "two packets of chia seeds" : "one kilo quinoa");
    await page.getByTestId("line-needs-rate").waitFor();
    await page.getByTestId("line-needs-rate").scrollIntoViewIfNeeded();
    await page.screenshot({ path: `${out}/unknown-rate-${size}.png` });
    await page.getByTestId("rate-input").fill("220");
    await page.getByTestId("rate-input").press("Enter");
    await page.getByTestId("line-needs-rate").waitFor({ state: "detached" });

    await say(page, "hello, what's the weather");
    await page.getByTestId("followup").waitFor();
    await page.screenshot({ path: `${out}/followup-${size}.png` });

    await say(page, "and one soap");
    await page.getByTestId("disambiguation").waitFor();
    await page.screenshot({ path: `${out}/disambiguation-${size}.png` });
  }

  if (size === "desktop") {
    await page.getByTestId("top-catalogue").click();
    await page.getByTestId("catalogue-list").getByRole("button", { name: /Aashirvaad Atta/ }).waitFor();
    await page.screenshot({ path: `${out}/catalogue-desktop.png` });
    await page.getByTestId("top-history").click();
    await page.getByTestId("history-list").waitFor();
    await page.screenshot({ path: `${out}/history-desktop.png` });
    await page.getByTestId("top-billing").click();
    await page.locator("[data-testid=lang-hi]:visible").click();
    await page.waitForTimeout(500);
    await page.screenshot({ path: `${out}/hindi-desktop.png` });
  }
  await context.close();
}

await browser.close();
console.log("wrote screenshots to", out);
