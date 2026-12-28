// Rulesets (MODEL.md §5.1, EDITOR.md), run by tests/viewer.e2e.mjs: a host page sends the books of
// the adventure's rulesets (`scope: "rulesets"`); the Source field marks a source from another
// ruleset and says citing it only adds a note; "Show books from every ruleset" posts `books-scope`
// and the fuller list marks the other rulesets' books; the checks list the note as information.
// At 390 px in light and dark, then the labels in Italian. Every book is invented.
import { readFileSync } from "node:fs";

export async function run({ browser, expect, noHScroll, BASE, SHOTS }) {
  const fixture = readFileSync(new URL("./fixtures/rulesets-adventure.json", import.meta.url), "utf8");
  for (const [theme, lang] of [["light", "en"], ["dark", "it"]]) {
    const page = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.route("**/rulesets-host.html", (r) => r.fulfill({ contentType: "text/html", body: `<!doctype html><meta name="viewport" content="width=device-width"><title>host</title>
      <style>body{margin:0} iframe{width:390px;height:844px;border:0}</style>
      <iframe id="f" src="./?edit&embed&lock&lens=mystery&theme=${theme}"></iframe>
      <script type="module">
        const f = document.getElementById("f");
        const doc = ${fixture};
        const titles = { "dnd-5.2": "D&D 5e (2024)", "dnd-5e-2014": "D&D 5e (2014)", "gmc:savage-worlds": "Savage Worlds" };
        const mine = [{ productId: "drivethrurpg:100610", title: "The Brass Orrery", ruleset: "D&D 5e (2024)" },
                      { productId: "itchio:700701", title: "Nine Lamps Almanac" }];
        const others = [{ productId: "drivethrurpg:100402", title: "Gloomharbor Frontier Quickstart", ruleset: "Savage Worlds", other: true }];
        const books = (scope) => f.contentWindow.postMessage({ advgraph: "books", lang: "${lang}", scope, rulesetTitles: titles,
          books: scope === "all" ? [...mine, ...others] : mine }, location.origin);
        window.got = [];
        addEventListener("message", (e) => {
          if (e.origin !== location.origin || e.source !== f.contentWindow) return;
          const m = e.data; window.got.push(m);
          if (m.advgraph === "ready" && !window.loaded) { window.loaded = true; f.contentWindow.postMessage({ advgraph: "load", doc }, location.origin); books("rulesets"); }
          else if (m.advgraph === "books-scope") setTimeout(() => books(m.scope), 100);
        });
      </script>` }));
    await page.goto(BASE + "rulesets-host.html", { waitUntil: "load" });
    await page.waitForFunction(() => window.got && window.got.filter((m) => m.advgraph === "ready").length >= 2, null, { timeout: 60000 });
    const frame = page.frames().find((x) => x !== page.mainFrame());
    const tag = `rulesets ${theme} ${lang}`;
    const options = () => frame.evaluate(() => [...document.querySelectorAll("#ed-source option")].map((o) => [o.value, o.textContent, o.parentElement.tagName === "OPTGROUP" ? o.parentElement.label : ""]));
    // a card citing the Savage Worlds book, in a D&D 5.2 adventure
    await frame.evaluate(() => window.__advgraph.select("clue-ledger"));
    await frame.waitForSelector("#tab-node #ed-source", { timeout: 5000 });
    let opts = await options();
    const other = lang === "it" ? "altro regolamento: Savage Worlds" : "another ruleset: Savage Worlds";
    expect(`${tag}: the adventure's source from another ruleset is marked`, opts.some(([v, t]) => v === "src:book-frontier" && t === `Gloomharbor Frontier Core Rules (${other})`));
    expect(`${tag}: its own, compatible and unassigned sources are not`, opts.filter(([v]) => v.startsWith("src:") && v !== "src:book-frontier").every(([, t]) => !t.includes("(")));
    expect(`${tag}: the host's list holds only this adventure's rulesets' books`, opts.some(([v, t]) => v === "book:drivethrurpg:100610" && t === "The Brass Orrery (D&D 5e (2024))")
      && opts.some(([v]) => v === "book:itchio:700701") && !opts.some(([v]) => v === "book:drivethrurpg:100402"));
    const note = await frame.textContent("#tab-node [data-source-other]");
    expect(`${tag}: the card says its book is from another ruleset, and that citing it is fine`, note.includes("Savage Worlds") && (lang === "it" ? note.includes("Puoi citarlo comunque") : note.includes("You can cite it all the same")));
    const box = frame.locator("#tab-node input[data-books-scope]");
    expect(`${tag}: "Show books from every ruleset" is there, off`, (await box.count()) === 1 && !(await box.isChecked())
      && (await frame.textContent("#tab-node .ed-source-scope")).includes(lang === "it" ? "Mostra i libri di ogni regolamento" : "Show books from every ruleset"));
    await frame.locator("#tab-node .ed-source").scrollIntoViewIfNeeded();
    await page.screenshot({ path: `${SHOTS}/rulesets-source-${theme}-${lang}.png` });
    await box.check();
    await frame.waitForFunction(() => [...document.querySelectorAll("#ed-source option")].some((o) => o.value === "book:drivethrurpg:100402"), null, { timeout: 5000 });
    const asked = await page.evaluate(() => window.got.filter((m) => m.advgraph === "books-scope").map((m) => m.scope));
    expect(`${tag}: ticking it asks the host for every ruleset's books`, asked.join() === "all");
    opts = await options();
    const grp = lang === "it" ? "Libri di altri regolamenti" : "Books from other rulesets";
    expect(`${tag}: the other rulesets' books come in their own group, marked`, opts.some(([v, t, g]) => v === "book:drivethrurpg:100402" && t === `Gloomharbor Frontier Quickstart (${other})` && g.startsWith(grp)));
    expect(`${tag}: the box stays ticked`, await frame.locator("#tab-node input[data-books-scope]").isChecked());
    await page.screenshot({ path: `${SHOTS}/rulesets-source-all-${theme}-${lang}.png` });
    await frame.locator("#tab-node input[data-books-scope]").uncheck();
    await frame.waitForFunction(() => ![...document.querySelectorAll("#ed-source option")].some((o) => o.value === "book:drivethrurpg:100402"), null, { timeout: 5000 });
    expect(`${tag}: unticking goes back to the adventure's rulesets`, (await page.evaluate(() => window.got.filter((m) => m.advgraph === "books-scope").map((m) => m.scope))).join() === "all,rulesets");
    // a card citing a book of the adventure's own rulesets has no note
    await frame.evaluate(() => window.__advgraph.select("scene-office"));
    await frame.waitForFunction(() => document.querySelector("#tab-node")?.dataset.node === "scene-office", null, { timeout: 5000 });
    expect(`${tag}: a compatible ruleset's book has no note`, (await frame.locator("#tab-node [data-source-other]").count()) === 0);
    expect(`${tag}: no horizontal scroll at 390 px`, await noHScroll(frame));
    expect(`${tag}: no page error`, errors.length === 0);
    await page.close();
  }
  // the checks list it as information, in words
  {
    const page = await browser.newPage({ viewport: { width: 1366, height: 860 } });
    await page.route("**/data/rulesets-adventure.json", (r) => r.fulfill({ contentType: "application/json", body: fixture }));
    await page.goto(BASE + "?data=data/rulesets-adventure.json", { waitUntil: "load" });
    await page.waitForSelector("body[data-ready]", { timeout: 60000 });
    await page.click('[data-tab="checks"]');
    await page.waitForTimeout(200);
    const text = await page.textContent("#tab-checks");
    expect("rulesets: the checks name the note “A book from another ruleset”, as information", text.includes("A book from another ruleset") && text.includes("Gloomharbor Frontier Core Rules"));
    await page.screenshot({ path: `${SHOTS}/rulesets-checks.png` });
    await page.close();
  }
}
