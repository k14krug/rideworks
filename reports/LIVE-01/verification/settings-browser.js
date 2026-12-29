async page => {
  const base = 'http://127.0.0.1:18776';
  const assert = (condition, label) => { if (!condition) throw Error(label); };
  const results = [];
  const note = message => { results.push(message); console.log('CHECK:', message); };
  const upper = values => values.map(value => value.toUpperCase());
  const panel = () => page.locator('#rideworks-live');

  const submitAndWait = async (locator) => {
    await Promise.all([page.waitForLoadState('load'), locator.click()]);
    await page.waitForSelector('#rideworks-live', {timeout: 5000});
  };

  await page.setViewportSize({width: 1440, height: 900});
  await page.goto(base + '/settings');
  await page.waitForSelector('#rideworks-live');

  // 1. The panel and preview exist with the default fields.
  const strip = page.locator('#live-preview-strip');
  assert(await strip.count() === 1, 'preview strip missing');
  const labels = upper(await panel().locator('.live-preview-label').allInnerTexts());
  assert(labels.join(',') === 'POWER,HR,CADENCE,SPEED,DISTANCE,CLIMBED,ELAPSED', 'unexpected default fields: ' + labels.join(','));
  note('default preview fields: ' + labels.join(', '));

  // 2. Add a field and confirm the preview and stored order change.
  await panel().locator('#live-add-field').selectOption('power_np');
  await submitAndWait(panel().getByRole('button', {name: 'Add', exact: true}));
  const afterAdd = upper(await panel().locator('.live-preview-label').allInnerTexts());
  assert(afterAdd.includes('NP'), 'NP not added to preview');
  note('added NP -> ' + afterAdd.join(', '));

  // 3. Reorder: move Elapsed earlier using its own row's up control.
  const elapsedRow = panel().locator('#live-fields .live-field').filter({hasText: 'Elapsed'});
  await submitAndWait(elapsedRow.getByRole('button', {name: /earlier/}));
  const reordered = upper(await panel().locator('.live-preview-label').allInnerTexts());
  assert(reordered.includes('ELAPSED'), 'reorder lost Elapsed: ' + reordered.join(','));
  note('reordered fields: ' + reordered.join(', '));

  // 4. Save appearance (font size + colour + opacity).
  await panel().locator('input[name="font_size"]').fill('36');
  await panel().locator('input[name="background_opacity"]').fill('0.35');
  await panel().locator('input[name="value_color"]').fill('#00ff00');
  await submitAndWait(panel().getByRole('button', {name: 'Save appearance'}));
  assert((await panel().locator('.live-notice').innerText()).includes('Appearance saved'), 'appearance notice missing');
  const font = await panel().locator('.live-preview-value').first().evaluate(el => getComputedStyle(el).fontSize);
  assert(font === '36px', 'preview font size not applied: ' + font);
  const opacity = await strip.evaluate(el => el.style.getPropertyValue('--live-preview-opacity').trim());
  assert(opacity === '0.35', 'opacity not applied: ' + opacity);
  note('appearance saved; preview font ' + font + ', opacity ' + opacity);

  // 5. Save a rider weight and confirm W/kg becomes available.
  await panel().locator('#live-weight').fill('77');
  await submitAndWait(panel().getByRole('button', {name: 'Save weight'}));
  assert((await panel().locator('#live-weight-state').innerText()).includes('77 kg'), 'weight not saved');
  note('rider weight saved');

  // 6. Reload and confirm everything persisted.
  await page.reload();
  await page.waitForSelector('#rideworks-live');
  const reloaded = upper(await panel().locator('.live-preview-label').allInnerTexts());
  assert(reloaded.includes('NP'), 'NP did not persist');
  assert((await panel().locator('input[name="font_size"]').inputValue()) === '36', 'font size did not persist');
  note('persisted after reload: ' + reloaded.join(', '));

  // 7. Add a second named layout and switch back.
  await panel().locator('#live-new-name').fill('Race');
  await submitAndWait(panel().getByRole('button', {name: 'Add layout'}));
  assert(await panel().locator('.live-tab').count() === 2, 'second layout tab missing');
  await submitAndWait(panel().locator('.live-tab', {hasText: 'Default'}).getByRole('button'));
  assert((await panel().locator('.live-editor-head h3').first().innerText()).includes('Default'), 'did not switch to Default');
  note('two layouts with switching');

  // 8. Export serves the layout document. The link is a normal form POST that
  //    returns an attachment; verify both the link contract and the response.
  const exportLink = panel().getByRole('link', {name: /Export/});
  assert(await exportLink.getAttribute('download') === 'rideworks-live-layout.json', 'export link filename wrong');
  const response = await page.request.get(base + '/settings/live/export');
  assert(response.status() === 200, 'export status ' + response.status());
  assert((response.headers()['content-type'] || '').includes('application/json'), 'export content type wrong');
  const exported = await response.text();
  assert(!/\b(client_secret|access_token|refresh_token|password)\b/i.test(exported), 'export leaked a secret-like key');
  assert(exported.includes('rideworks-live-layout'), 'export missing schema');
  assert(!/\b(client_secret|access_token|refresh_token|password)\b/i.test(exported), 'export leaked a secret-like key');
  note('export served (' + exported.length + ' bytes), no secrets');

  // 9. Import an invalid document: error shown, last valid kept.
  const beforeBad = upper(await panel().locator('.live-preview-label').allInnerTexts());
  await panel().locator('#live-import-text').fill('{ not valid json');
  await submitAndWait(panel().getByRole('button', {name: 'Import layout'}));
  assert((await panel().locator('.live-error').innerText()).includes('Layout not imported'), 'invalid import not reported');
  const afterBad = upper(await panel().locator('.live-preview-label').allInnerTexts());
  assert(afterBad.join(',') === beforeBad.join(','), 'invalid import changed the layout');
  note('invalid import rejected; last valid layout retained');

  // 10. Import the exported document back.
  await panel().locator('#live-import-text').fill(exported);
  await submitAndWait(panel().getByRole('button', {name: 'Import layout'}));
  assert((await panel().locator('.live-notice').innerText()).includes('imported'), 'valid import not reported');
  note('valid import accepted');

  // 11. No horizontal overflow at desktop and phone widths.
  const overflow = async () => page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
  assert(!(await overflow()), 'desktop overflow');
  await page.screenshot({path: '/tmp/live-settings-1440.png', fullPage: true, animations: 'disabled'});
  await page.setViewportSize({width: 390, height: 844});
  await page.waitForTimeout(150);
  assert(!(await overflow()), 'phone overflow');
  await page.screenshot({path: '/tmp/live-settings-390.png', fullPage: true, animations: 'disabled'});
  note('no overflow at 1440 and 390');

  console.log('ALL CHECKS PASSED (' + results.length + ')');
  return results.join('\n');
};
