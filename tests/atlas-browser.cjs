// Optional end-to-end smoke test. Supply a freshly generated atlas as argv[2].
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const { pathToFileURL } = require("node:url");
const fs = require("node:fs/promises");

async function check(browser) {
  const p = await browser.newPage({
    reducedMotion: "reduce",
    acceptDownloads: true,
  });
  p.setDefaultTimeout(5000);
  const errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  p.on("request", (r) => {
    if (/^https?:/.test(r.url())) errors.push(r.url());
  });
  await p.goto(pathToFileURL(process.argv[2]).href);
  const click = (id) => p.locator("#" + id).click();
  const text = (id) => p.locator("#" + id).innerText();
  const button = (name) => p.getByRole("button", { name, exact: true }).click();
  const upload = (id, name, buffer) =>
    p.setInputFiles("#" + id, {
      name,
      mimeType: name.endsWith(".json") ? "application/json" : "text/html",
      buffer,
    });
  async function download(fn) {
    const [download] = await Promise.all([p.waitForEvent("download"), fn()]);
    return fs.readFile(await download.path());
  }
  assert(await p.isVisible("#library"));
  assert(!(await p.isVisible("#study")));
  assert(!(await p.isVisible("#pause")));
  await click("trySeries");
  assert.equal(await text("loss"), "2,500 ppm");
  assert.match(await text("reading"), /1\.000000000000000001/);
  await p.focus("#cadence-105");
  await p.keyboard.press("ArrowRight");
  await p.keyboard.press("ArrowRight");
  assert.match(await text("contribution"), /Flag 8/);
  assert.match(await text("reading"), /10.0 electron/);
  await p.keyboard.press("ArrowRight");
  assert.match(await text("reading"), /Missing/);
  assert.equal(await p.locator("#profile .hit").count(), 9);
  assert.equal(await p.locator("#records tr").count(), 11);
  await click("inspectSeries");
  await p.waitForSelector("#return");
  const inspector = p.frameLocator("iframe:not([inert])");
  const checkProbe = async (val) => {
    await inspector.locator("#lookup").waitFor({ state: "attached" });
    const frame = await (
      await p.locator("iframe:not([inert])").elementHandle()
    ).contentFrame();
    await frame.waitForFunction(
      (v) => document.getElementById("lookup")?.value === v,
      val,
    );
  };
  await checkProbe("108");
  await inspector.locator("#prev").click();
  await checkProbe("107");
  await click("return");
  assert.match(await text("probeTitle"), /107/);
  await p.locator("#ledger summary").click();
  const saved = await download(() => click("saveStudy"));
  await p.reload();
  await upload("bookmarkFile", "study.json", saved);
  await p.waitForSelector("#study");
  assert.match(await text("probeTitle"), /107/);
  assert(await p.isVisible("#records"));
  await click("methods");
  await click("page-curve");
  assert.equal(await p.locator("#content .item").count(), 3);
  for (const [term, id] of [
    ["RV", "K11"],
    ["TTV", "C09"],
    ["F06", "F06"],
    ["BLS", "C01"],
    ["why did we miss a signal", "M01"],
  ]) {
    await p.fill("#query", term);
    assert.equal(
      await p.locator("#content .item").first().getAttribute("id"),
      "tool-" + id,
    );
  }
  await click("tool-M01");
  await click("tool-I09");
  await click("tool-A08");
  for (const id of ["I09", "M01", "Search"]) {
    await click("back");
    await p.waitForFunction(
      (id) => document.getElementById("location").textContent.includes(id),
      id,
    );
  }
  assert.equal(await p.inputValue("#query"), "why did we miss a signal");
  await p.fill("#query", "tranist");
  assert.equal(await p.inputValue("#query"), "tranist");
  await button("Search for “transit”");
  assert.equal(await p.inputValue("#query"), "transit");
  await p.fill("#query", "zxqwkj");
  assert.equal(await text("heading"), "No matching tools");
  await click("home");
  const file = Buffer.from(
    await p.evaluate(() => {
      const s = book.shells.inspect;
      return s.head + JSON.stringify(book.example) + s.tail;
    }),
  );
  await click("trySeries");
  await click("related-J12");
  const [picker] = await Promise.all([
    p.waitForEvent("filechooser"),
    click("choose"),
  ]);
  await picker.setFiles({
    name: "private-test.html",
    mimeType: "text/html",
    buffer: file,
  });
  await p.waitForSelector("#return");
  await checkProbe("105");
  await inspector.locator("#table:focus").waitFor();
  assert.equal(await text("issue"), "");
  await inspector.locator("#next").click();
  await checkProbe("106");
  await click("return");
  await click("home");
  await click("showEntries");
  const place = await download(() => button("Save bookmark"));
  assert(!place.includes("private-test") && !place.includes("Simulated star"));
  assert.equal(JSON.parse(place).row, 5);
  async function relink() {
    await upload("bookmarkFile", "saved.json", place);
    await click("locateFile");
  }
  await upload("bookmarkFile", "saved.json", place);
  await p.locator("#relink [data-close]").click();
  assert.equal(await p.locator("iframe").count(), 1);
  await relink();
  await upload("file", "changed.html", Buffer.concat([file, Buffer.from(" ")]));
  await p.waitForSelector("#issue");
  assert.match(await text("issue"), /does not match/);
  assert.equal(await p.locator("iframe").count(), 1);
  await relink();
  await upload("file", "moved.html", file);
  await p.waitForSelector("#return");
  await checkProbe("106");
  await inspector.locator("#table:focus").waitFor();
  await click("return");
  await click("loadReport");
  await upload(
    "file",
    "fake.html",
    Buffer.from("<script>window.bad=true</script>"),
  );
  await p.waitForSelector("#issue");
  assert.equal(await p.locator("iframe").count(), 2);
  assert.equal(await p.evaluate(() => window.bad), undefined);
  await click("display");
  await p.selectOption("#theme", "mono");
  await p.check("#still");
  await p.focus("#reset");
  await p.keyboard.press("Enter");
  assert.equal(await p.inputValue("#theme"), "night");
  await p.keyboard.press("Escape");
  assert.equal(await p.evaluate(() => document.activeElement.id), "display");
  assert.deepEqual(errors, []);
  console.log(
    "Passed linked exposures, search, keyboard, reader isolation and revision recovery.",
  );
}
(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.CHROME_PATH,
    args: ["--disable-webgl"],
  });
  try {
    await check(browser);
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
