// Run against the disposable --mile-01-years Home preview.
async page => {
  const base = new URL(page.url()).origin, errors = [];
  const check = (condition, message) => { if (!condition) throw new Error(message); };
  page.on('pageerror', error => errors.push(error.message));
  await page.setViewportSize({width:1440,height:1000});
  await page.goto(base + '/');
  await page.evaluate(() => localStorage.removeItem('rideworks.mileageComparisonYears'));
  const home = await page.evaluate(() => JSON.parse(document.querySelector('#dashboard-data').textContent));
  const year = home.year;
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
  await page.locator(`input[name="years"][value="${year-1}"]`).uncheck();
  await page.getByRole('button', {name:'Update chart'}).click();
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
  await page.locator('#goal-year').fill(String(year+1));
  await page.getByRole('button', {name:'Choose year'}).click();
  check((await page.locator('#annual-goal-state').innerText()).includes('3000 mi'), 'next-year explicit goal');
  await page.locator('#target-miles').fill('3200');
  await page.getByRole('button', {name:'Save annual goal'}).click();
  check((await page.locator('#annual-goal-state').innerText()).includes('3200 mi'), 'next-year save');
  await page.locator('#goal-year').fill(String(year));
  await page.getByRole('button', {name:'Choose year'}).click();
  check((await page.locator('#annual-goal-state').innerText()).includes(`inherited from ${year-2}`), 'future save did not alter current goal');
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
  check(errors.length === 0, 'browser errors: ' + errors.join(', '));
  return {years:true, persistence:true, inheritance:true, editor:true, validation:true, widths:[1920,1440,390,320]};
}
