// Synthetic PERF-01 fixture: peaks 301–304, including intermediate peak 302.
async page => {
  const base = new URL(page.url()).origin, errors = [], results = {};
  const check = (condition, message) => { if (!condition) throw new Error(message); };
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(base + '/performance');
  await page.waitForSelector('#performance-chart[data-view="peak"]');
  const full = await page.evaluate(() => {
    const points = JSON.parse(document.querySelector('#performance-points').textContent);
    const peak = JSON.parse(document.querySelector('#performance-view').textContent).peak_ranges['1yr'];
    return {ids:peak.segments.flat().map(v => points[v.index].activity_id), domain:peak.domain};
  });
  check(full.ids.length >= 4, 'synthetic peak fixture is missing');
  for (const mode of ['peak','rolling','monthly','yearly']) {
    await page.locator(`button[data-view="${mode}"]`).click();
    const domain = () => page.locator('#performance-chart').evaluate(n => [+n.dataset.yMin,+n.dataset.yMax]);
    const tight = await domain();
    await page.locator('[data-evidence="rides"]').click();
    const wide = await domain();
    check(wide[0] === 0 && tight[0] > wide[0], mode + ' trend scale');
    await page.locator('[data-evidence="trend"]').click();
    check(JSON.stringify(await domain()) === JSON.stringify(tight), mode + ' scale restoration');
    results[mode] = {tight,wide};
  }
  await page.locator('button[data-view="peak"]').click();
  await page.locator('#performance-chart').focus();
  await page.keyboard.press('Home');
  check((await page.locator('#performance-readout').innerText()).includes('Synthetic peak 301'), 'history monthly keyboard');
  await page.keyboard.press('ArrowRight');
  check((await page.locator('#performance-readout').innerText()).includes('Synthetic peak 302'), 'history intermediate keyboard');
  await page.locator('#performance-point-details summary').click();
  check((await page.locator('#performance-point-context').innerText()).includes('Raw best-20 average'), 'history provenance');
  await page.locator('#performance-chart').focus();
  await page.keyboard.press('Enter');
  check((await page.locator('h1').innerText()) === 'Synthetic peak 302', 'history Enter opens activity');
  await page.goto(base + '/');
  const home = await page.locator('#home-power-chart').evaluate(n => ({
    ids:[...n.querySelectorAll('.home-power-vertex')].map(a => a.getAttribute('href').split('/').pop()),
    low:+n.dataset.yMin, high:+n.dataset.yMax
  }));
  check(JSON.stringify(home.ids) === JSON.stringify(full.ids), 'Home/full vertices');
  check(home.low === full.domain.low && home.high === full.domain.high, 'Home/full scale');
  await page.locator('.home-performance .home-panel-heading a').focus();
  await page.keyboard.press('Tab');
  check((await page.locator('#home-power-readout').innerText()).includes('Synthetic peak 301'), 'Home monthly keyboard');
  await page.keyboard.press('ArrowRight');
  check((await page.locator('#home-power-readout').innerText()).includes('Synthetic peak 302'), 'Home intermediate keyboard');
  await page.keyboard.press('Enter');
  check((await page.locator('h1').innerText()) === 'Synthetic peak 302', 'Home Enter opens activity');
  await page.goto(base + '/');
  await page.locator('#home-power-chart .home-power-vertex').first().hover();
  check((await page.locator('#home-power-readout').innerText()).includes('Synthetic peak 301'), 'Home hover');
  await page.locator('.home-performance .home-panel-heading a').click();
  check(page.url().includes('view=peak') && page.url().includes('range=1yr'), 'Home history link');
  for (const width of [1440,390,320]) {
    await page.setViewportSize({width,height:1000});
    for (const route of ['/','/performance?view=peak&range=1yr']) {
      await page.goto(base + route);
      check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), route + ' overflow at ' + width);
    }
    if (width === 320) {
      await page.locator('#performance-chart .performance-period-best').nth(1).hover();
      check((await page.locator('#performance-readout').innerText()).includes('Synthetic peak 302'), 'mobile pointer inspection');
    }
  }
  check(errors.length === 0, 'browser errors: ' + errors.join(', '));
  return {results, parity:true, provenance:true, interactions:true, widths:[1440,390,320]};
}
