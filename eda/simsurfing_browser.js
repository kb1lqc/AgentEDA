// The hands of `python -m eda.simsurfing fetch`: one browser page on Murata SimSurfing, driven as a person would.
// One JSON command per stdin line, one JSON answer per stdout line. It clicks and saves the page's own CSV export;
// every decision (what to ask for, whether a file is good, when to stop) is made in eda/simsurfing.py.
//   {"cmd":"select","pn":"GCM..."}                          -> {"listed":true} | {"listed":false}
//   {"cmd":"export","graph":"dc_bias","ac":null|"lowest","dc":<V, temp only>,"out":"<file>"} -> {"levels":[..],"shown":"0.5"} (ac null: as preset)
//   any trouble                                             -> {"error":"...","refused":"HTTP 429 ..."?}
const { chromium } = require('playwright');
const URL = 'https://ds.murata.com/simsurfing/mlcc.html?lcid=en-us';
const GRAPHS = {
  dc_bias: { button: 'C-DC bias', ac: 'detail_cDCbias_ac_vrms', menu: 'Capacitance' },
  temp: { button: 'C-Temp.', ac: 'detail_ctemp_ac_vrms', dc: '#detail_ctemp_dc_bias', menu: 'Capacitance' },
  temp_rise: { button: 'Temp. rise' },
};
let page, current = '', refused = null, said = null;

const shown = (sel) => page.locator(sel).locator('visible=true');

async function open() {
  const browser = await chromium.launch();
  page = await (await browser.newContext({ viewport: { width: 1600, height: 1000 }, acceptDownloads: true })).newPage();
  page.on('response', (r) => {
    if (r.url().startsWith('https://ds.murata.com/') && ([401, 403, 429].includes(r.status()) || r.status() >= 500)) refused = `HTTP ${r.status()}`;
  });
  page.on('dialog', async (d) => { said = d.message(); await d.dismiss(); });
  await page.goto(URL, { waitUntil: 'load', timeout: 90000 });
  // The cookie bar covers the page, so it goes first. The licence was accepted on the engineer's word.
  await page.locator('#onetrust-reject-all-handler').click({ timeout: 30000 });
  await page.locator('#simsurfing_btn_agree').click();
  await page.waitForTimeout(2000);
  return {};
}

async function closeWindows() {
  const x = shown('[id^=graph_window] .jqx-window-close-button');
  for (let i = 0; i < 12 && await x.count(); i++) { await x.last().click(); await page.waitForTimeout(250); }
}

async function select({ pn }) {
  await closeWindows();
  await page.locator('#filter_part_number_input').fill(pn);
  await page.keyboard.press('Enter');
  const row = shown('.jqx-grid-cell').getByText(pn, { exact: true }), none = shown('text="No data to display"');
  // An empty table counts as "not listed" only after it stayed empty, and never right after typing.
  await page.waitForTimeout(700);
  for (let empty = 0, i = 0; ; i++) {
    if (await row.count()) break;
    empty = await none.count() ? empty + 1 : 0;
    if (empty >= 6) return { listed: false };
    if (i > 60) throw new Error('the search gave no answer in 30 s');
    await page.waitForTimeout(500);
  }
  await row.first().click();
  await page.waitForFunction((v) => document.querySelector('#last_selected_partnumber').textContent.trim() === v, pn, { timeout: 15000 });
  current = pn;
  await page.waitForTimeout(1200);  // the AC lists are refilled just after the name changes
  return { listed: true };
}

async function exportCsv({ graph, ac, dc, out }) {
  const g = GRAPHS[graph], answer = {};
  await closeWindows();
  said = null;
  if (g.ac) {
    const value = page.locator(`#dropdownlistContent${g.ac}`), list = page.locator(`#listBox${g.ac}`);
    const items = list.locator('.jqx-listitem-element').locator('visible=true');
    await page.locator(`#dropdownlistArrow${g.ac}`).click();
    await items.first().waitFor({ timeout: 10000 });
    await page.waitForTimeout(300);
    answer.levels = (await items.allTextContents()).map((s) => s.trim()).filter((s) => s);
    if (ac === 'lowest') {
      const want = [...answer.levels].sort((a, b) => a - b)[0];
      await list.getByText(want, { exact: true }).click();
    } else await page.locator(`#dropdownlistArrow${g.ac}`).click();
    await page.waitForTimeout(400);
    answer.shown = (await value.textContent()).trim();
  }
  if (g.dc) {
    await page.locator(g.dc).fill(String(dc || 0));
    await page.keyboard.press('Tab');
    await page.waitForTimeout(400);
  }
  const open = shown(`text="${g.button}"`).first();
  if (await open.isDisabled()) return { ...answer, none: 'the graph button is greyed out' };
  await open.click();
  if (g.menu) await page.locator('#popmenu').getByText(g.menu, { exact: true }).click({ timeout: 8000 });
  const button = shown('.csv_download_btn');
  const asked = Date.now();
  try {
    // The window opens empty and an export then has no lines: wait until its legend names the part.
    await shown('[id^=graph_window]').getByText(current).first().waitFor({ timeout: 15000 });
    await button.first().waitFor({ timeout: 5000 });
    answer.wait = (Date.now() - asked) / 1000;
  } catch (e) {
    return { ...answer, none: said || 'no graph opened' };
  }
  await page.waitForTimeout(500);
  const [d] = await Promise.all([page.waitForEvent('download', { timeout: 15000 }), button.last().click()]);
  await d.saveAs(out);
  return answer;
}

const DO = { open, select, export: exportCsv };
(async () => {
  for await (const line of require('readline').createInterface({ input: process.stdin })) {
    let a;
    try {
      const c = JSON.parse(line);
      a = await DO[c.cmd](c);
    } catch (e) { a = { error: String(e.message).split('\n')[0] }; }
    if (refused) a.refused = refused;
    process.stdout.write(JSON.stringify(a) + '\n');
  }
  process.exit(0);
})();
