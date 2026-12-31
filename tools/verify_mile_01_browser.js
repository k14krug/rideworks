// Run against the disposable --mile-01-years Home preview.
async page => {
  const base = new URL(page.url()).origin, errors = [];
  const check = (condition, message) => { if (!condition) throw new Error(message); };
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', message => {
    if (message.type() === 'error' && message.text().includes('Content Security Policy')) errors.push('Content Security Policy violation');
  });
  await page.setViewportSize({width:1440,height:1000});
  await page.goto(base + '/');
  await page.evaluate(() => localStorage.removeItem('rideworks.mileageComparisonYears'));
  const home = await page.evaluate(() => JSON.parse(document.querySelector('#dashboard-data').textContent));
  const year = home.year;
  const chartStyle = () => page.locator('#home-annual-chart').evaluate(svg => {
    const lines = [...svg.querySelectorAll('path[data-year]')];
    const legend = [...document.querySelectorAll('.home-annual-legend > span[data-year]')];
    return {
      min:Number(svg.dataset.yMin), max:Number(svg.dataset.yMax),
      colors:Object.fromEntries(lines.map(line => [line.dataset.year, getComputedStyle(line).stroke])),
      legends:Object.fromEntries(legend.map(item => [item.dataset.year, getComputedStyle(item.querySelector('rect')).fill])),
      totals:legend.map(item => Number.parseFloat(item.querySelector('span').textContent.replaceAll(',', ''))).filter(Number.isFinite),
      widths:Object.fromEntries(lines.map(line => [line.dataset.year, parseFloat(getComputedStyle(line).strokeWidth)])),
      ticks:[...svg.querySelectorAll('text[x="72"]')].map(tick => Number(tick.textContent.replaceAll(',', ''))),
      rounded:lines.every(line => getComputedStyle(line).strokeLinecap === 'round' &&
        getComputedStyle(line).strokeLinejoin === 'round'),
      straight:lines.every(line => !/[HVQC]/.test(line.getAttribute('d')))
    };
  });
  const checkTooltip = async item => {
    const endpoint = page.locator(`#home-annual-chart [data-annual-value^="${item.year}:"]`);
    const last = item.points.at(-1);
    const expected = `${item.year}: ${last.miles.toLocaleString('en-US', {minimumFractionDigits:1, maximumFractionDigits:1})} mi recorded through ${last.day}`;
    await endpoint.hover();
    check(await page.locator('#annual-tooltip').innerText() === expected, 'hover reports recorded cumulative value and date');
    await endpoint.focus();
    check(await page.locator('#annual-tooltip').innerText() === expected, 'keyboard tooltip matches hover');
  };
  const homeStyle = await chartStyle();
  check(homeStyle.straight && homeStyle.rounded, 'Home connects points with rounded straight lines');
  for (const [y, color] of Object.entries(homeStyle.colors)) {
    check(color === homeStyle.legends[y], 'Home legend matches line color');
  }
  await checkTooltip(home.annual_series.find(item => item.year === year));
  check(home.effective_goal.inherited && home.effective_goal.year === year-2, 'Home inherits earlier goal');
  check(home.target_miles === '2200', 'future goal must not override current goal');
  const dimensions = await page.evaluate(() => ({
    mileage:document.querySelector('.home-mileage').getBoundingClientRect().height,
    annual:document.querySelector('.home-goal-progress').getBoundingClientRect().height
  }));
  check(dimensions.annual <= dimensions.mileage + 1, 'Home annual card exceeds adjacent card');
  await page.getByRole('link', {name:'View Mileage'}).click();
  check(page.url().includes('/mileage'), 'Home mileage navigation');
  check((await page.locator('.mileage-summary').innerText()).includes(`inherited from ${year-2}`), 'inherited current goal');
  check((await page.locator('.mileage-summary').innerText()).includes(`${home.ytd.miles.toFixed(1)} mi`), 'Home/page YTD parity');
  const labels = await page.locator('.home-annual-month').allTextContents();
  check(labels.join(',') === 'Jan,Feb,Mar,Apr,May,Jun,Jul,Aug,Sep,Oct,Nov,Dec', 'full calendar axis');
  const paths = () => page.locator('.mileage-chart path[data-year]').evaluateAll(nodes => nodes.map(n => Number(n.dataset.year)));
  const initial = await paths();
  check([year,year-1,year-2].every(y => initial.includes(y)), 'default comparison years');
  check(!initial.includes(year-4), 'older comparison starts unselected');
  await page.locator(`input[name="years"][value="${year-4}"]`).check();
  await page.getByRole('button', {name:'Update chart'}).click();
  const fullStyle = await chartStyle();
  check(fullStyle.min === 0 && fullStyle.max > Math.max(...fullStyle.totals),
    'full-year axis has zero baseline and headroom');
  const tickStep = fullStyle.ticks[1]-fullStyle.ticks[0];
  const tickUnit = tickStep / 10 ** Math.floor(Math.log10(tickStep));
  check(fullStyle.ticks.length >= 3 && fullStyle.ticks[0] === 0 &&
    fullStyle.ticks.every((value, i) => Math.abs(value-i*tickStep) < 1e-8) &&
    [1,2,2.5,5,10].some(unit => Math.abs(unit-tickUnit) < 1e-8), 'rounded, evenly spaced axis ticks');
  check(fullStyle.straight && fullStyle.rounded, 'full-year chart uses rounded straight lines');
  check(Object.keys(fullStyle.colors).length === 4 && new Set(Object.values(fullStyle.colors)).size === 4, 'four distinct year colors');
  check(fullStyle.widths[year] > fullStyle.widths[year-1], 'current year has stronger stroke');
  for (const [y, color] of Object.entries(fullStyle.colors)) {
    check(color === fullStyle.legends[y], 'full-year legend matches line color');
    if (homeStyle.colors[y]) check(color === homeStyle.colors[y], 'same year color on Home and full chart');
  }
  await checkTooltip(home.annual_series.find(item => item.year === year-1));
  await page.locator(`input[name="years"][value="${year-1}"]`).uncheck();
  await page.getByRole('button', {name:'Update chart'}).click();
  const reducedStyle = await chartStyle();
  for (const [y, color] of Object.entries(reducedStyle.colors)) {
    check(color === fullStyle.colors[y], 'year color survives comparison changes');
  }
  check((await paths()).includes(year-4), 'historical comparison selection');
  check(!(await paths()).includes(year-1), 'unselected comparison removed');
  await page.reload();
  check((await paths()).includes(year-4) && !(await paths()).includes(year-1), 'selection survives reload');
  await page.goto(base + '/');
  await page.getByRole('link', {name:'View Mileage'}).click();
  await page.waitForURL(/compare=1/);
  check((await paths()).includes(year-4) && !(await paths()).includes(year-1), 'selection survives leaving page');
  const second = await page.context().newPage();
  await second.goto(base + '/mileage');
  await second.waitForURL(/compare=1/);
  check(await second.locator(`input[name="years"][value="${year-4}"]`).isChecked(), 'selection persists in another tab');
  await second.close();
  await page.goto(base + `/mileage?compare=1&years=${year-1}`);
  check((await paths()).includes(year-1) && !(await paths()).includes(year-4), 'explicit comparison URL wins');
  await page.goto(base + '/mileage');
  await page.waitForURL(/compare=1/);
  check((await paths()).includes(year-4) && !(await paths()).includes(year-1), 'explicit URL does not overwrite preference');
  while (await page.locator('input[name="years"]:checked').count()) {
    await page.locator('input[name="years"]:checked').first().uncheck();
  }
  await page.getByRole('button', {name:'Update chart'}).click();
  await page.goto(base + '/mileage');
  await page.waitForURL(/compare=1/);
  check((await paths()).length === 0, 'empty selection persists');
  await page.evaluate(y => localStorage.setItem('rideworks.mileageComparisonYears', JSON.stringify([String(y-4),'1900'])), year);
  await page.goto(base + '/mileage');
  await page.waitForURL(/compare=1/);
  check((await page.locator('#mileage-selection-notice').innerText()).includes('no longer available'), 'unavailable saved years reported');
  check((await paths()).includes(year-4), 'available saved years retained');
  await page.evaluate(() => localStorage.setItem('rideworks.mileageComparisonYears', 'invalid'));
  await page.goto(base + '/mileage');
  check((await page.locator('#mileage-selection-notice').innerText()).includes('could not be read'), 'invalid saved selection reported');
  await page.locator(`input[name="years"][value="${year-4}"]`).check();
  await page.getByRole('button', {name:'Update chart'}).click();
  check((await page.locator('.mileage-history').innerText()).includes(String(year-4)), 'all recorded years in table');
  const historyRow = y => page.locator('.mileage-history tr').filter({has:page.getByRole('rowheader', {name:String(y), exact:true})});
  check((await historyRow(year+1).locator('td').allTextContents()).join('|') === '—|3000 mi|—', 'saved future goal shown without mileage');
  check(await historyRow(year+2).count() === 0, 'arbitrary future year omitted');
  await page.locator('#goal-year').fill(String(year+1));
  check((await page.locator('#annual-goal-state').innerText()).includes('3000 mi'), 'next-year explicit goal');
  check(await page.locator('#target-miles').inputValue() === '3000', 'loaded explicit target');
  await page.locator('#target-miles').fill('3200');
  await page.getByRole('button', {name:'Save annual goal'}).click();
  await page.reload();
  check((await page.locator('#annual-goal-state').innerText()).includes('3200 mi'), 'next-year save');
  check((await historyRow(year+1).locator('td').allTextContents()).join('|') === '—|3200 mi|—', 'next-year save persists in history');
  await page.locator('#goal-year').fill(String(year-4));
  check((await page.locator('#annual-goal-state').innerText()).includes('No annual target set'), 'historical unset state');
  check(await page.locator('#target-miles').inputValue() === '', 'changing years does not reuse an old target');
  await page.locator('#target-miles').fill('1750');
  await page.getByRole('button', {name:'Save annual goal'}).click();
  await page.reload();
  check((await historyRow(year-4).locator('td').allTextContents())[1] === '1750 mi', 'historical save persists in history');
  await page.locator('#goal-year').fill(String(year-5));
  check((await page.locator('#annual-goal-state').innerText()).includes('No annual target set'), 'historical save did not affect earlier year');
  await page.locator('#goal-year').fill(String(year));
  check((await page.locator('#annual-goal-state').innerText()).includes(`inherited from ${year-2}`), 'future save did not alter current goal');
  await page.locator('#goal-year').fill(String(year-4));
  check((await page.getByRole('button', {name:`Clear explicit goal for ${year-4}`}).count()) === 1, 'clear follows visible year');
  await page.getByRole('button', {name:`Clear explicit goal for ${year-4}`}).click();
  check((await page.locator('#annual-goal-state').innerText()).includes('No annual target set'), 'clear applies to selected year');
  check((await historyRow(year+1).locator('td').allTextContents())[1] === '3200 mi', 'clearing historical year preserves future goal');
  await page.locator('#goal-year').fill(String(year));
  await page.locator('#target-miles').fill('0');
  await Promise.all([
    page.waitForResponse(response => response.url().endsWith('/mileage/goal') && response.status() === 400),
    page.getByRole('button', {name:'Save annual goal'}).click()
  ]);
  check((await page.locator('body').innerText()).includes('greater than zero'), 'goal validation');
  await page.goto(base + '/mileage');
  await page.locator('#target-miles').fill('2500');
  await page.getByRole('button', {name:'Save annual goal'}).click();
  check((await page.locator('#annual-goal-state').innerText()).includes('2500 mi · explicitly saved'), 'current explicit override');
  await page.goto(base + '/settings');
  check(await page.locator('#annual-goal').count() === 0, 'Settings editor removed');
  for (const width of [1920,1440,390,320]) {
    await page.setViewportSize({width,height:1000});
    for (const route of ['/','/mileage']) {
      await page.goto(base + route);
      check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), `${route} overflows at ${width}`);
    }
    const chart = await page.locator('.mileage-chart-scroll').evaluate(n => {
      const svg = n.querySelector('svg');
      const grid = svg.querySelector('.chart-grid');
      return {container:n.clientWidth, width:svg.getBoundingClientRect().width, plot:grid.getBoundingClientRect().width,
              scroll:n.scrollWidth};
    });
    if (width >= 1440) {
      check(Math.abs(chart.width-chart.container) <= 1, `chart fills card at ${width}`);
      check(chart.plot >= chart.container * .9, `plot fills card at ${width}`);
    } else {
      check(chart.scroll > chart.container && chart.width >= 1080, `readable scrollable chart at ${width}`);
    }
  }
  const blocked = await page.context().newPage();
  await blocked.addInitScript(() => {
    Object.defineProperty(window, 'localStorage', {get() { throw new DOMException('Blocked', 'SecurityError'); }});
  });
  await blocked.goto(base + `/mileage?compare=1&years=${year}`);
  await blocked.getByRole('button', {name:'Update chart'}).click();
  check((await blocked.locator('#mileage-selection-notice').innerText()).includes('could not be saved'), 'storage failure reported');
  await blocked.close();
  const noJs = await page.context().browser().newContext({javaScriptEnabled:false});
  const fallback = await noJs.newPage();
  await fallback.goto(base + `/mileage?tz=UTC&goal_year=${year-2}`);
  check((await fallback.locator('#annual-goal-state').innerText()).includes(`Goal for ${year-2}:`), 'no-JavaScript state names loaded year');
  check(await fallback.locator('#target-miles').inputValue() === '', 'no-JavaScript form does not reuse loaded target');
  await fallback.locator('#goal-year').fill(String(year+1));
  await fallback.locator('#target-miles').fill('3250');
  await fallback.getByRole('button', {name:'Save annual goal'}).click();
  check((await fallback.locator('#annual-goal-state').innerText()).includes(`Goal for ${year+1}: Target: 3250 mi`), 'no-JavaScript save uses visible year');
  await fallback.getByRole('button', {name:`Clear explicit goal for ${year+1}`}).click();
  check((await fallback.locator('#annual-goal-state').innerText()).includes(`inherited from ${year}`), 'no-JavaScript clear applies to its labeled year');
  await noJs.close();
  check(errors.length === 0, 'browser errors: ' + errors.join(', '));
  return {years:true, persistence:true, inheritance:true, editor:true, validation:true, widths:[1920,1440,390,320]};
}
