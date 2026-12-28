// Optional integration smoke test. Use a local executable and a disposable study.
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { mkdtemp, rm } = require("node:fs/promises");
const { once } = require("node:events");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const { createInterface } = require("node:readline");
const { chromium } = require("playwright-core");

async function exercise(browser, link) {
  const p = await browser.newPage({ reducedMotion: "reduce" });
  p.setDefaultTimeout(8000);
  const errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  p.on("request", (r) => {
    if (/^https?:/.test(r.url()) && new URL(r.url()).origin !== link.origin)
      errors.push("Off-host request");
  });
  const ready = () =>
    p.waitForSelector("#workbench:not([aria-busy])", { state: "attached" });
  const click = async (id) => {
    await p.click("#" + id);
    await ready();
    assert.equal(await p.innerText("#labAlert"), "");
  };
  await p.goto(link.href);
  await ready();
  assert.equal(new URL(p.url()).hash, "");
  await click("startLab");
  await click("nightSample");
  await click("auditPreview");
  await p.selectOption("#clock", "unknown");
  assert.equal(await p.locator("#saveRevision").count(), 0);
  await click("auditPreview");
  await p.getByRole("button", { name: "Cancel preview" }).click();
  await click("refreshLab");
  assert.equal(await p.locator("#revisionChoice option").count(), 1);
  await click("nightSample");
  await click("auditPreview");
  await click("saveRevision");
  assert.match(await p.innerText("#task-intake"), /88 usable \/ 95 slots/);
  await click("station-baseline");
  await click("baseline-run");
  await click("inspect-baseline");
  await click("return");
  await click("station-reproduce");
  await click("replayRun");
  assert.match(await p.innerText("#task-reproduce"), /Exact scientific match/);
  await click("station-estimate");
  await click("simulateJob");
  await click("timePilot");
  await click("station-jobs");
  await click("oneTarget");
  await p.reload();
  await ready();
  await click("startLab");
  await click("station-jobs");
  await p.selectOption("#request-1", { index: 1 });
  await click("verifyJob");
  assert.match(await p.innerText("#task-jobs"), /1 of 2 verified/);
  await click("allTargets");
  assert.match(await p.innerText("#task-jobs"), /2 of 2 verified/);
  await click("station-search");
  await click("signal-example");
  await click("scanPeriods");
  await click("station-fold");
  const identity = p.locator("#task-fold .nativeReading strong");
  const exposure = async () =>
    (await identity.innerText()).split("Cadence ")[1];
  const before = await exposure();
  assert(before);
  await p.getByRole("button", { name: "Swap clocks" }).click();
  assert.equal(await exposure(), before);
  await p.selectOption("#primaryClock", "0");
  await p.selectOption("#foldScale", "transit");
  assert.equal(await exposure(), before);
  await p.selectOption("#epochChoice", "1");
  assert.match(await identity.innerText(), /No contribution/);
  await click("station-measure");
  await click("fitContacts");
  await p.selectOption("#measureEvent", "1");
  assert.match(await p.innerText("#task-measure"), /withheld/);
  await click("station-discrimination");
  await click("checkRivals");
  assert.match(
    await p.innerText("#task-discrimination"),
    /comparison unavailable/,
  );
  await click("station-field");
  await click("loadScene");
  await p.focus("#task-field canvas");
  await p.keyboard.press("ArrowRight");
  await p.keyboard.press("ArrowRight");
  assert.equal(await p.inputValue("#cellx"), "6");
  await click("editCell");
  await click("measureDraft");
  assert.match(await p.innerText("#task-field"), /19277/);
  await click("station-source");
  assert.equal(await p.inputValue("#lossx"), "6");
  assert.equal(await p.locator("#task-source canvas").count(), 3);
  await click("station-coincidences");
  await click("fieldSignals");
  assert.equal(await p.locator("#detectorChoice option").count(), 2);
  await click("station-challenge");
  assert.equal(await p.locator("#openTest").count(), 0);
  await click("freezeDemo");
  await click("openTest");
  assert.match(await p.innerText("#task-challenge"), /First recorded opening/);
  await click("station-uncertainty");
  await p.locator("#replicas").evaluate((el) => {
    el.closest("details").open = true;
  });
  await p.fill("#replicas", "2");
  await click("replayNoise");
  assert.match(
    await p.innerText("#task-uncertainty"),
    /How often did noise reach this peak/,
  );
  await click("station-reference");
  await click("splitTest");
  assert.match(await p.innerText("#task-reference"), /cannot be separated/);
  await click("fixSplit");
  assert.equal(await p.locator("#fixSplit").count(), 0);
  await click("station-trials");
  assert.equal(await p.locator("#scorePair").count(), 0);
  await click("freezePair");
  await click("scorePair");
  assert.equal(await p.locator("#pairTarget option").count(), 2);
  await click("station-recovery");
  await click("mapRecovery");
  await p.getByRole("button", { name: /0.9 days, radius ratio 0.28,/ }).click();
  assert.match(await p.innerText("#task-recovery"), /Untested coordinate/);
  await p.keyboard.press("ArrowDown");
  assert.match(await p.innerText("#task-recovery"), /Rate withheld/);
  await click("station-population");
  await click("surveyStress");
  await p.selectOption("#sizeClass", "3");
  assert.match(
    await p.innerText("#task-population"),
    /Rate withheld · No recoveries/,
  );
  await click("station-model");
  await click("pilotModel");
  assert.match(await p.innerText("#task-model"), /2 trees complete/);
  await click("station-queue");
  await click("queueDemo");
  await click("freezeQueue");
  const protectedDraft = () =>
    p.evaluate(() => {
      const event = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(event);
      return event.defaultPrevented;
    });
  assert.equal(await protectedDraft(), false);
  await p.fill("#caseDraft", "First case");
  await p.selectOption("#queueSelect", "2");
  assert.equal(await protectedDraft(), true);
  await p.fill("#caseDraft", "Another case");
  await click("saveCaseNote");
  assert.equal(await protectedDraft(), true);
  await p.selectOption("#queueSelect", "0");
  assert.equal(await p.inputValue("#caseDraft"), "First case");
  await click("saveCaseNote");
  assert.equal(await protectedDraft(), false);
  await p.fill("#caseDraft", "Reconsider");
  p.once("dialog", (dialog) => dialog.accept());
  await click("discardCaseEdit");
  assert.equal(await p.inputValue("#caseDraft"), "First case");
  assert.equal(await protectedDraft(), false);
  await click("station-monitor");
  await click("noticeDemo");
  assert.match(await p.innerText("#task-monitor"), /missing batches 2/);
  await click("backfill");
  await click("backfill");
  assert.match(await p.innerText("#task-monitor"), /0 new batches/);
  await click("station-practice");
  await click("practiceStart");
  assert.equal(await p.locator("#nextPractice").count(), 1);
  assert.doesNotMatch(await p.innerText("#task-practice"), /Revealed/);
  await click("station-forecast");
  await click("forecast-plan");
  const night = () => p.innerText("#task-forecast");
  assert.match(await night(), /15 min lost/);
  await p.selectOption("#whichSite", "1");
  assert.match(await night(), /Full envelope/);
  await click("station-campaign");
  await click("campaign-campaign");
  await click("record-partial");
  assert.match(await p.innerText("#task-campaign"), /Weights unchanged/);
  await click("station-instruments");
  await click("instruments-combined");
  assert.match(await p.innerText("#task-instruments"), /No exclusion/);
  await click("station-timing");
  await click("timing-offset");
  assert.match(await p.innerText("#task-timing"), /Clock revision withheld/);
  await click("station-orbital");
  await click("orbital-phase");
  await click("aliasLight");
  assert.match(await p.innerText("#task-orbital"), /Both orders · Occultation/);
  await click("station-forecast");
  assert.equal(await p.inputValue("#whichSite"), "1");
  await click("station-fold");
  await p.setViewportSize({ width: 320, height: 800 });
  assert.equal(
    await p.evaluate(() => document.documentElement.scrollWidth),
    320,
  );
  assert.deepEqual(
    await p.evaluate(() =>
      Array.from(document.querySelectorAll("[id]"))
        .filter((n) => document.getElementById(n.id) !== n)
        .map((n) => n.id),
    ),
    [],
  );
  assert.deepEqual(errors, []);
}

async function main() {
  const browser = await chromium.launch({
    executablePath: process.env.CHROME_PATH,
  });
  const folder = await mkdtemp(join(tmpdir(), "study-desk-"));
  try {
    const server = spawn(
      process.argv[2] || "missing-light",
      ["desk", folder, "--no-browser"],
      { stdio: ["ignore", "pipe", "inherit"] },
    );
    const stopped = once(server, "close");
    try {
      for await (const line of createInterface({ input: server.stdout })) {
        if (line.startsWith("http://127.0.0.1:")) {
          await exercise(browser, new URL(line));
          console.log("Local study checks passed");
          return;
        }
      }
      throw Error("Workspace stopped before startup");
    } finally {
      server.kill("SIGINT");
      await stopped;
    }
  } finally {
    await browser.close();
    await rm(folder, { recursive: true, force: true });
  }
}
main().catch(() => {
  console.error(
    "Workspace browser check failed. Check the local executable, browser and study flow.",
  );
  process.exitCode = 1;
});
