// Honours (MODEL.md §2.3), run by tests/viewer.e2e.mjs: The Crooked Milestone's two honours under the
// Cast lens for the GM (with their icons) and not in the players' view until given; in the editor, a
// new honour from the Cast lens's tools, its criteria and its icon changed in the details panel, at
// 390 px in light and dark.
export async function run({ browser, open, expect, lens, noHScroll, SHOTS }) {
  {
    const { page, errors } = await open({ width: 1366, height: 860 }, false, "light");
    await lens(page, "cast");
    const shown = await page.evaluate(() => [...document.querySelectorAll(".honours [data-id]")].map((e) => e.dataset.id));
    expect("honours: the GM's Cast lens lists both honours", shown.includes("honour-low-road") && shown.includes("honour-bedside"));
    expect("honours: each has its icon", (await page.locator('.honours img[src="icons/honours/boot.svg"]').count()) === 1
      && (await page.locator('.honours img[src="icons/honours/candle.svg"]').count()) === 1);
    const ok = await page.evaluate(async () => (await fetch("icons/honours/candle.svg")).ok);
    expect("honours: the icon files are served", ok);
    await page.locator(".honours").scrollIntoViewIfNeeded();
    await page.screenshot({ path: `${SHOTS}/honours-gm-cast.png` });
    expect("honours: no page error (GM)", errors.length === 0);
    await page.close();
  }
  {
    const { page, errors } = await open({ width: 390, height: 844 }, true, "light", "?players");
    await lens(page, "cast");
    expect("honours: not in the players' view until given", (await page.locator(".honours [data-id]").count()) === 0);
    expect("honours: no page error (players)", errors.length === 0);
    await page.close();
  }
  for (const theme of ["light", "dark"]) {
    const { page, errors } = await open({ width: 390, height: 844 }, true, theme, "?edit&new");
    await page.click('.lenses [data-lens="cast"]');
    await page.waitForTimeout(150);
    await page.click('#view [data-new="honour"]');
    await page.waitForTimeout(80);
    await page.fill('#ed-dialog [name="name"]', "Kept the lamp lit");
    await page.fill('#ed-dialog [name="criteria"]', "Stayed awake all night");
    await page.selectOption('#ed-dialog [name="icon"]', "lantern");
    await page.screenshot({ path: `${SHOTS}/honours-new-${theme}.png` });
    await page.click("#ed-dialog button[type=submit]");
    await page.waitForTimeout(200);
    const node = await page.evaluate(() => {
      const el = document.querySelector('.honours [data-id]');
      return el ? el.dataset.id : null;
    });
    expect(`honours ${theme}: the new honour is in the Cast lens`, node === "kept-the-lamp-lit");
    expect(`honours ${theme}: with its icon`, (await page.locator('.honours img[src="icons/honours/lantern.svg"]').count()) === 1);
    await page.click('.honours [data-sel="kept-the-lamp-lit"]');
    await page.waitForTimeout(150);
    const panel = page.locator("#tab-node");
    expect(`honours ${theme}: the details offer criteria and icons`, (await panel.locator('[data-field="criteria"]').count()) === 1
      && (await panel.locator('[data-field="icon"]').count()) === 12);
    await panel.locator('label:has([data-field="icon"][value="star"])').click();
    await page.waitForTimeout(200);
    expect(`honours ${theme}: picking an icon changes it`, (await page.locator('.honours img[src="icons/honours/star.svg"]').count()) === 1);
    expect(`honours ${theme}: no horizontal scroll at 390 px`, await noHScroll(page));
    await page.screenshot({ path: `${SHOTS}/honours-details-${theme}.png`, fullPage: false });
    expect(`honours ${theme}: no page error`, errors.length === 0);
    await page.close();
  }
}
