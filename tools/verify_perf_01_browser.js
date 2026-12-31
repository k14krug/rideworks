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
    return {ids:peak.segments.flat().map(v => points[v.index].activity_id), first:peak.segments[0][0].index, domain:peak.domain};
  });
  check(full.ids.length >= 4, 'synthetic peak fixture is missing');
  const historyVertex = page.locator('#performance-chart .performance-period-best').first();
  await historyVertex.hover();
  const historyTooltip = page.locator('#performance-tooltip');
  const expectedHover = await page.evaluate(index => {
    const p = JSON.parse(document.querySelector('#performance-points').textContent)[index];
    const date = new Intl.DateTimeFormat('en-US', {timeZone:'America/Los_Angeles', year:'2-digit', month:'2-digit', day:'2-digit'}).format(new Date(p.start_time));
    return `${p.rounded_watts} W · ${date}`;
  }, full.first);
  check(await historyTooltip.innerText() === expectedHover, 'history hover watts and date');
  check(await page.locator('.performance-selection').isHidden(), 'history hover must not show selected result below chart');
  const vertexBox = await historyVertex.boundingBox(), tooltipBox = await historyTooltip.boundingBox();
  check(Math.abs(tooltipBox.x - (vertexBox.x + vertexBox.width / 2)) <= 15, 'history tooltip follows cursor');
  await page.locator('#performance-chart-title').hover();
  check(await historyTooltip.isHidden(), 'history tooltip hides on leave');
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
  await page.goto(base + '/performance?view=peak&range=1yr');
  await page.locator('#performance-chart .performance-period-best').nth(1).click();
  check((await page.locator('h1').innerText()) === 'Synthetic peak 302', 'history click opens activity');
  await page.goto(base + '/');
  const home = await page.locator('#home-power-chart').evaluate(n => ({
    ids:[...n.querySelectorAll('.home-power-vertex')].map(a => a.getAttribute('href').split('/').pop()),
    low:+n.dataset.yMin, high:+n.dataset.yMax
  }));
  check(JSON.stringify(home.ids) === JSON.stringify(full.ids), 'Home/full vertices');
  check(home.low === full.domain.low && home.high === full.domain.high, 'Home/full scale');
  await page.locator('.home-performance .home-panel-heading a').focus();
  await page.keyboard.press('Tab');
  check((await page.locator('#home-power-chart .home-power-vertex').first().getAttribute('aria-label')).includes('Synthetic peak 301'), 'Home monthly provenance');
  check(await page.locator('#home-power-tooltip').innerText() === expectedHover, 'Home monthly keyboard tooltip');
  await page.keyboard.press('ArrowRight');
  check(await page.locator('#home-power-chart .home-power-vertex').nth(1).evaluate(n => n === document.activeElement), 'Home intermediate keyboard');
  check((await page.locator('#home-power-chart .home-power-vertex').nth(1).getAttribute('aria-label')).includes('Synthetic peak 302'), 'Home intermediate provenance');
  await page.keyboard.press('Enter');
  check((await page.locator('h1').innerText()) === 'Synthetic peak 302', 'Home Enter opens activity');
  await page.goto(base + '/');
  await page.locator('#home-power-chart .home-power-vertex').first().hover();
  check(await page.locator('#home-power-tooltip').innerText() === expectedHover, 'Home hover matches history');
  check(await page.locator('#home-power-chart .home-power-vertex title').count() === 0, 'Home hover has no extra native tooltip');
  await page.locator('#home-power-chart .home-power-vertex').nth(1).click();
  check((await page.locator('h1').innerText()) === 'Synthetic peak 302', 'Home click opens activity');
  await page.goto(base + '/');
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
      check(/^\d+ W · \d{2}\/\d{2}\/\d{2}$/.test(await historyTooltip.innerText()), 'mobile hover');
      const box = await historyTooltip.boundingBox();
      check(box.x >= 0 && box.x + box.width <= width, 'mobile tooltip stays visible');
    }
  }
  await page.route('**/performance?date-test=*', async route => {
    const response = await route.fetch();
    const html = (await response.text()).replace(/(<script id="performance-points" type="application\/json">)(.*?)(<\/script>)/, (_, start, json, end) => {
      const points = JSON.parse(json);
      points[full.first].absolute_time = new URL(route.request().url()).searchParams.get('date-test') === 'known';
      points[full.first].date_day = '2026-01-02';
      points[full.first].start_time = '2026-01-03T02:00:00+00:00';
      return start + JSON.stringify(points) + end;
    });
    await route.fulfill({response, body:html});
  });
  await page.goto(base + '/performance?date-test=known');
  await page.locator('#performance-chart .performance-period-best').first().hover();
  check((await historyTooltip.innerText()).endsWith(' · 01/02/26'), 'known instant uses Los Angeles date');
  await page.goto(base + '/performance?date-test=unknown');
  await page.locator('#performance-chart .performance-period-best').first().hover();
  check((await historyTooltip.innerText()).endsWith(' · 01/02/26'), 'date-only hover uses source date');
  await page.locator('#performance-chart').focus();
  await page.keyboard.press('Home');
  check((await page.locator('#performance-date').innerText()).includes('timezone unknown'), 'date-only keyboard provenance');
  await page.unroute('**/performance?date-test=*');
  check(errors.length === 0, 'browser errors: ' + errors.join(', '));
  return {results, parity:true, provenance:true, interactions:true, widths:[1440,390,320]};
}
