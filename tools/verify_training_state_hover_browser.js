/* Run against a disposable synthetic Home preview. */
async page => {
  const base=new URL(page.url()).origin, errors=[];
  let checks=0;
  const check=(condition,message)=>{checks++;if(!condition)throw new Error(message);};
  page.on('pageerror',error=>errors.push(error.message));
  await page.setViewportSize({width:1440,height:1000});
  await page.goto(base+'/training-state?tz=UTC');
  await page.locator('#training-chart').scrollIntoViewIfNeeded();
  const targets=await page.evaluate(()=>{
    const days=JSON.parse(document.querySelector('#training-state-data').textContent).days;
    const first=document.querySelector('#training-date').min;
    const visible=days.filter(day=>day.day>=first);
    return {
      none:visible.findLast(day=>day.rides.length===0),
      single:visible.findLast(day=>day.rides.length===1),
      multi:visible.findLast(day=>day.rides.length>1),
    };
  });
  check(Object.values(targets).every(Boolean),'zero-, one- and multi-ride dates exist');
  const paths=()=>page.locator('#training-chart path[data-series]').evaluateAll(nodes=>nodes.map(node=>[node.dataset.series,node.getAttribute('d')]));
  const originalPaths=await paths();
  await page.getByRole('checkbox',{name:'Fatigue',exact:true}).uncheck();
  check((await paths()).map(path=>path[0]).join(',')==='fitness','line toggles still control the chart');
  await page.getByRole('checkbox',{name:'Form',exact:true}).check();
  check((await paths()).map(path=>path[0]).join(',')==='fitness,form','another series can be enabled');
  await page.getByRole('checkbox',{name:'Form',exact:true}).uncheck();
  await page.getByRole('checkbox',{name:'Fatigue',exact:true}).check();
  check(JSON.stringify(await paths())===JSON.stringify(originalPaths),'restoring the lines preserves their paths');
  for(const name of ['6 weeks','12 months','3 months']) {
    await page.getByRole('button',{name,exact:true}).click();
    check(await page.getByRole('button',{name,exact:true}).getAttribute('aria-pressed')==='true','history range control remains responsive');
  }
  check(JSON.stringify(await paths())===JSON.stringify(originalPaths),'restoring the range preserves the chart paths');
  const point=async (p,day,region='trend')=>{
    await p.locator('#training-chart').scrollIntoViewIfNeeded();
    return p.locator('#training-chart').evaluate((chart,{day,region})=>{
      const days=JSON.parse(document.querySelector('#training-state-data').textContent).days;
      const first=days.findIndex(d=>d.day===document.querySelector('#training-date').min);
      const index=days.findIndex(d=>d.day===day), svg=chart.createSVGPoint();
      svg.x=45+(chart.viewBox.baseVal.width-60)*(index-first)/Math.max(1,days.length-1-first);
      svg.y=region==='strip'?+chart.dataset.stripBottom-25:(+chart.dataset.plotTop+ +chart.dataset.plotBottom)/2;
      const screen=svg.matrixTransform(chart.getScreenCTM());
      return {x:screen.x,y:screen.y};
    },{day,region});
  };
  const inspect=async day=>{
    const p=await point(page,day.day);
    const selected=await page.locator('#training-date').inputValue();
    await page.mouse.move(p.x,p.y);
    const tip=page.locator('#training-tooltip');
    await tip.waitFor({state:'visible'});
    const lines=await tip.locator(':scope > *').allTextContents();
    const expected=[`Fitness ${day.fitness.toLocaleString(undefined,{minimumFractionDigits:1,maximumFractionDigits:1})}`,
      ...day.rides.map(ride=>ride.title)];
    check(await tip.getAttribute('data-day')===day.day,'tooltip tracks the exact day');
    check(JSON.stringify(lines)===JSON.stringify(expected),'tooltip contains only Fitness and the recorded ride names');
    const bounds=await tip.boundingBox();
    check(bounds.x>=8 && bounds.y>=8 && bounds.x+bounds.width<=1440-8 && bounds.y+bounds.height<=1000-8,'tooltip fits the viewport');
    check(await page.locator('#training-date').inputValue()===selected,'hover does not change the selected date');
    check(await page.locator('#training-chart').evaluate(el=>getComputedStyle(el).cursor)===(day.rides.length?'pointer':'auto'),'cursor reflects whether the date is actionable');
    return p;
  };
  for(const day of Object.values(targets)) await inspect(day);
  await page.locator('#training-date').fill(targets.single.day);
  await page.locator('#training-date').dispatchEvent('change');
  const before=await page.locator('#training-day-heading').innerText();
  let p=await inspect(targets.none);
  await page.mouse.click(p.x,p.y);
  check(new URL(page.url()).pathname==='/training-state','no-ride click does not navigate');
  check(await page.locator('#training-date').inputValue()===targets.single.day,'no-ride click does not select a date');
  check(await page.locator('#training-day-heading').innerText()===before,'no-ride click leaves details unchanged');
  check(await page.locator('#training-tooltip').getAttribute('data-day')===targets.none.day,'no-ride click retains the hovered readout');

  p=await point(page,targets.none.day,'strip');
  await page.mouse.move(p.x-10,p.y);await page.mouse.down();
  await page.mouse.move(p.x,p.y,{steps:5});await page.mouse.up();
  check(new URL(page.url()).pathname==='/training-state','dragging does not navigate');
  check(await page.locator('#training-date').inputValue()===targets.none.day,'dragging still selects a day');
  await page.locator('#training-chart').focus();
  await page.keyboard.press('Enter');
  check(new URL(page.url()).pathname==='/training-state' && await page.getByRole('dialog',{name:'Choose an activity'}).isHidden(),'keyboard activation on an empty day does nothing');
  await page.keyboard.press(targets.none.day===await page.locator('#training-date').getAttribute('max')?'ArrowLeft':'ArrowRight');
  check(await page.locator('#training-date').inputValue()!==targets.none.day,'keyboard date selection remains available');

  p=await point(page,targets.single.day);
  await page.mouse.move(p.x,p.y);await page.mouse.down();
  await page.mouse.move(2,2);await page.mouse.move(p.x,p.y);await page.mouse.up();
  check(new URL(page.url()).pathname==='/training-state','dragging out and back does not open a ride');
  await page.mouse.click(p.x,p.y);
  await page.waitForURL('**/activities/'+encodeURIComponent(targets.single.rides[0].activity_id));
  check(new URL(page.url()).pathname==='/activities/'+encodeURIComponent(targets.single.rides[0].activity_id),'single ride opens its activity');
  await page.goBack();

  await page.locator('#training-date').fill(targets.multi.day);
  await page.locator('#training-date').dispatchEvent('change');
  await page.locator('#training-chart').focus();await page.keyboard.press('Enter');
  let dialog=page.getByRole('dialog',{name:'Choose an activity'});
  check(await dialog.isVisible(),'keyboard activation offers multiple rides');
  check(await dialog.locator('a').first().evaluate(el=>document.activeElement===el),'choice is keyboard focused');
  await page.keyboard.press('Escape');
  check(await dialog.isHidden() && await page.locator('#training-chart').evaluate(el=>document.activeElement===el),'Escape closes choice and returns focus');
  p=await inspect(targets.multi);
  await page.mouse.click(p.x,p.y);
  check(await dialog.isVisible(),'multi-ride click offers a choice');
  check(JSON.stringify(await dialog.locator('a').allTextContents())===JSON.stringify(targets.multi.rides.map(r=>r.title)),'choice lists all ride names');
  const links=await dialog.locator('a').evaluateAll(nodes=>nodes.map(node=>node.getAttribute('href')));
  check(JSON.stringify(links)===JSON.stringify(targets.multi.rides.map(r=>'/activities/'+encodeURIComponent(r.activity_id))),'choice links use the matching activity identifiers');
  await page.evaluate(()=>window.scrollBy(0,20));
  check(await dialog.isVisible(),'choice remains usable when its chart anchor is still visible after scrolling');
  await page.locator('#training-day-heading').click();
  check(await dialog.isHidden(),'outside click dismisses the choice');
  p=await point(page,targets.multi.day);
  await page.mouse.click(p.x,p.y);
  await dialog.locator('a').last().click();
  await page.waitForURL('**'+links.at(-1));
  check(new URL(page.url()).pathname===links.at(-1),'chosen ride opens its activity');

  const touch=await page.context().browser().newContext({hasTouch:true,isMobile:true,viewport:{width:390,height:844}});
  const phone=await touch.newPage();
  await phone.goto(base+'/training-state?tz=UTC');
  const initial=await phone.locator('#training-date').inputValue();
  p=await point(phone,targets.none.day);
  await phone.touchscreen.tap(p.x,p.y);
  check(await phone.locator('#training-date').inputValue()===initial && new URL(phone.url()).pathname==='/training-state','touch on an empty day does nothing');
  p=await point(phone,targets.single.day);
  await phone.touchscreen.tap(p.x,p.y);
  await phone.waitForURL('**/activities/'+encodeURIComponent(targets.single.rides[0].activity_id));
  check(new URL(phone.url()).pathname==='/activities/'+encodeURIComponent(targets.single.rides[0].activity_id),'touch opens a single activity');
  await phone.goBack();
  p=await point(phone,targets.multi.day);
  await phone.touchscreen.tap(p.x,p.y);
  dialog=phone.getByRole('dialog',{name:'Choose an activity'});
  check(await dialog.isVisible() && await dialog.locator('a').count()===targets.multi.rides.length,'touch offers the multi-ride choice');
  await dialog.locator('a').first().tap();
  await phone.waitForURL('**/activities/'+encodeURIComponent(targets.multi.rides[0].activity_id));
  check(new URL(phone.url()).pathname==='/activities/'+encodeURIComponent(targets.multi.rides[0].activity_id),'touch opens the chosen activity');
  await touch.close();
  check(errors.length===0,'no browser errors: '+errors.join(', '));
  return {checks,zero:true,single:true,multiple:true,drag:true,keyboard:true,touch:true};
}
