/* Playwright run-code check against a disposable synthetic RideWorks Store. */
async page => {
  const base = new URL(page.url()).origin, errors = [];
  let checks = 0;
  const check = (condition, message) => { checks++; if (!condition) throw Error(message); };
  const group = () => page.locator('#power-nav');
  const trigger = () => group().locator('summary');
  const menu = () => group().locator('.nav-power-menu');
  const link = name => group().getByRole('link', {name, exact:true});
  const open = async () => {
    if (!await group().evaluate(el => el.open)) {
      await trigger().focus(); await page.keyboard.press('Enter');
    }
    await menu().waitFor({state:'visible'});
    await page.waitForFunction(() => document.querySelector('.nav-power-menu').style.getPropertyValue('--power-menu-left'));
  };
  page.on('pageerror', error => errors.push(error.message));

  await page.goto(base + '/');
  check(await page.getByRole('navigation', {name:'Main'}).getByRole('link', {name:'Mileage', exact:true}).count() === 1, 'short sidebar label');
  check(await page.getByRole('heading', {name:'Mileage by Year'}).count() === 1, 'Home mileage title retained');
  check(await page.getByRole('heading', {name:'20-Minute Power'}).count() === 1, 'Home power title');
  await page.getByRole('link', {name:'View Power History'}).click();
  check(new URL(page.url()).pathname === '/performance', 'Home power history link');
  check(await page.title() === '20-Minute Power History · RideWorks' && await page.locator('main h1').innerText() === '20-Minute Power History', 'history title and heading');
  check(await page.locator('main a[href="/performance/ftp"]').count() === 0, 'old history FTP link removed');
  await page.goto(base + '/performance/ftp');
  check((await page.locator('.breadcrumb').innerText()).replace(/\s+/g,' ').trim() === 'Power / FTP', 'FTP breadcrumb');
  check(await page.title() === 'FTP · RideWorks' && await page.locator('main h1').innerText() === 'FTP', 'FTP title and heading');
  await page.goto(base + '/mileage');
  check(await page.locator('main h1').innerText() === 'Mileage by Year', 'mileage page title retained');

  for (const width of [1440,1024,768,390,320]) {
    await page.setViewportSize({width,height:900});
    for (const [path, name, title, shown, hidden] of [
      ['/performance','20-Minute History','20-Minute Power History','#performance-history-mode','#power-curve-panel'],
      ['/performance?curve=1','Power Curve','Power Curve','#power-curve-panel','#performance-history-mode'],
      ['/performance/ftp','FTP','FTP','#ftp-chart',null]]) {
      await page.mouse.move(width - 2, 2);
      await page.goto(base + path);
      check(!await group().evaluate(el => el.open), 'menu starts closed');
      check(await group().locator('[aria-current=page]').textContent() === name, 'direct URL current view');
      check(await page.locator(shown).isVisible() && (!hidden || await page.locator(hidden).isHidden()), 'requested view displayed');
      check(await page.locator('main h1').innerText() === title && await page.title() === `${title} · RideWorks`, 'direct URL heading and title');
      check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'no page overflow');
      const style = await page.evaluate(() => ({
        trigger:getComputedStyle(document.querySelector('#power-nav summary')).color,
        link:getComputedStyle(document.querySelector('nav[aria-label="Main"] a')).color
      }));
      check(style.trigger === style.link, 'Power uses normal link color');
      const before = await page.locator('a[href="/training-state"]').evaluate(el => el.getBoundingClientRect().top + scrollY);
      await trigger().hover();
      check(await group().evaluate(el => el.open), 'hover immediately opens menu');
      await menu().waitFor({state:'visible'});
      const after = await page.locator('a[href="/training-state"]').evaluate(el => el.getBoundingClientRect().top + scrollY);
      check(Math.abs(after-before) < 1, 'sidebar items stay stationary');
      const bounds = await menu().boundingBox(), anchor = await trigger().boundingBox();
      check(bounds.x >= 0 && bounds.x + bounds.width <= width + 1, 'menu fits viewport');
      if (width > 620) check(Math.abs(bounds.x - (anchor.x + anchor.width)) < 1, 'desktop menu opens to right');
      await page.mouse.move(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2, {steps:15});
      check(await group().evaluate(el => el.open), 'menu stays open while moving into it');
      check(await link('20-Minute History').isVisible() && await link('Power Curve').isVisible() && await link('FTP').isVisible(), 'all three links visible');
      await page.mouse.move(width - 2, 2);
      check(!await group().evaluate(el => el.open), 'leaving trigger and menu dismisses');
      await open();
      await page.locator('main h1').click();
      check(!await group().evaluate(el => el.open), 'outside click dismisses');
      await open();
      await trigger().click();
      check(!await group().evaluate(el => el.open), 'trigger toggles menu closed');
      await trigger().click();
      check(await group().evaluate(el => el.open), 'trigger click reopens menu');
      await trigger().click();
      check(!await group().evaluate(el => el.open), 'trigger click closes menu again');
    }
  }

  await page.setViewportSize({width:1440,height:900});
  await page.mouse.move(1438, 2);
  await page.goto(base + '/');
  await trigger().focus(); await page.keyboard.press('Enter');
  check(await group().evaluate(el => el.open), 'keyboard opens menu');
  await page.keyboard.press('Tab');
  check(await link('20-Minute History').evaluate(el => document.activeElement === el), 'keyboard reaches first link');
  await page.keyboard.press('Escape');
  check(!await group().evaluate(el => el.open) && await trigger().evaluate(el => document.activeElement === el), 'Escape dismisses and restores focus');

  await page.keyboard.press('Enter');
  await page.keyboard.press('Tab'); await page.keyboard.press('Tab'); await page.keyboard.press('Tab');
  check(await link('FTP').evaluate(el => document.activeElement === el), 'keyboard reaches FTP');
  await page.keyboard.press('Enter'); await page.waitForURL('**/performance/ftp');
  check(await page.locator('main h1').innerText() === 'FTP', 'keyboard opens FTP');
  await page.goto(base + '/');
  await open(); await link('Power Curve').click();
  check(new URL(page.url()).searchParams.get('curve') === '1' && await page.locator('#power-curve-panel').isVisible(), 'Power Curve link navigates');
  check(await page.title() === 'Power Curve · RideWorks' && await page.locator('main h1').innerText() === 'Power Curve', 'in-page curve heading and title');
  check(!await group().evaluate(el => el.open), 'selection closes menu');
  await open(); await link('20-Minute History').click();
  check(await page.locator('#performance-history-mode').isVisible() && !await group().evaluate(el => el.open), 'history view and closed menu');
  check(await page.title() === '20-Minute Power History · RideWorks' && await page.locator('main h1').innerText() === '20-Minute Power History', 'in-page history heading and title');
  await page.goBack();
  check(await page.locator('#power-curve-panel').isVisible() && await group().locator('[aria-current=page]').textContent() === 'Power Curve', 'browser back preserves selected view');
  check(await page.title() === 'Power Curve · RideWorks' && await page.locator('main h1').innerText() === 'Power Curve', 'browser back restores curve heading and title');
  await trigger().focus(); await page.keyboard.press('Enter'); await page.keyboard.press('Tab'); await page.keyboard.press('Enter');
  check(await page.locator('#performance-history-mode').isVisible() && !await group().evaluate(el => el.open) &&
    await trigger().evaluate(el => document.activeElement === el), 'keyboard selection closes menu and retains focus');
  await open(); await link('FTP').click();
  await page.waitForURL('**/performance/ftp');
  check(await page.locator('main h1').innerText() === 'FTP' && await group().locator('[aria-current=page]').textContent() === 'FTP', 'FTP link opens the FTP destination');
  await open(); await link('20-Minute History').click();
  check(new URL(page.url()).pathname === '/performance' && await page.locator('main h1').innerText() === '20-Minute Power History', 'FTP returns to history via flyout');

  await page.setViewportSize({width:1024,height:320});
  await page.goto(base + '/');
  await open();
  const shortMenu = await menu().boundingBox();
  check(shortMenu.y >= 0 && shortMenu.y + shortMenu.height <= 320, 'menu fits short viewport');
  await trigger().click();
  await page.getByRole('navigation', {name:'Main'}).getByRole('link', {name:'Settings'}).focus();
  check(await page.locator('.sidebar').evaluate(el => el.scrollHeight > el.clientHeight && el.scrollTop > 0), 'short sidebar stays scrollable');

  const touch = await page.context().browser().newContext({hasTouch:true, isMobile:true, viewport:{width:390,height:900}});
  const phone = await touch.newPage();
  await phone.goto(base + '/');
  await phone.locator('#power-nav summary').tap();
  check(await phone.locator('#power-nav').evaluate(el => el.open), 'touch opens and retains menu');
  await phone.locator('#power-nav summary').tap();
  check(!await phone.locator('#power-nav').evaluate(el => el.open), 'touch toggles menu closed');
  await phone.locator('#power-nav summary').tap();
  await phone.locator('main h1').tap();
  check(!await phone.locator('#power-nav').evaluate(el => el.open), 'touch outside dismisses menu');
  await phone.locator('#power-nav summary').tap();
  await phone.getByRole('link', {name:'Power Curve', exact:true}).tap();
  await phone.waitForURL(/curve=1/);
  check(new URL(phone.url()).searchParams.get('curve') === '1', 'touch selects view');
  await phone.locator('#power-nav summary').tap();
  await phone.getByRole('link', {name:'FTP', exact:true}).tap();
  await phone.waitForURL('**/performance/ftp');
  check(await phone.locator('main h1').innerText() === 'FTP', 'touch opens FTP');
  await touch.close();

  const noJs = await page.context().browser().newContext({javaScriptEnabled:false});
  const fallback = await noJs.newPage();
  await fallback.goto(base + '/');
  await fallback.locator('#power-nav summary').click();
  check(await fallback.getByRole('link', {name:'Power Curve', exact:true}).isVisible(), 'native fallback opens without JavaScript');
  await fallback.getByRole('link', {name:'Power Curve', exact:true}).click();
  await fallback.waitForURL(/curve=1/);
  check(new URL(fallback.url()).searchParams.get('curve') === '1', 'native fallback navigates');
  await fallback.locator('#power-nav summary').click();
  await fallback.getByRole('link', {name:'FTP', exact:true}).click();
  await fallback.waitForURL('**/performance/ftp');
  check(await fallback.locator('main h1').innerText() === 'FTP', 'native fallback opens FTP');
  await noJs.close();
  check(errors.length === 0, 'no browser script errors');
  return {checks, viewports:[1440,1024,768,390,320], keyboard:true, touch:true, noJs:true, errors};
}
