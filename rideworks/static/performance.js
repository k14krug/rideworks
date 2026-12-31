(() => {
  const payload = document.getElementById('performance-points');
  const svg = document.getElementById('performance-chart');
  if (!svg || !payload) return;
  const points = JSON.parse(payload.textContent);
  const view = JSON.parse(document.getElementById('performance-view').textContent);
  if (!points.length) return;
  const $ = id => document.getElementById(id), ns = 'http://www.w3.org/2000/svg';
  const asOf = Date.parse(view.as_of);
  // Date-only coordinates are for plotting, not inferred ride instants.
  const coordinates = view.peak_ranges.all.coordinates;
  const dates = points.map((p, i) => coordinates[i] ?? Date.parse(p.absolute_time ? p.start_time : p.date_key + 'Z'));
  const localDate = (p, clock = true) => p.absolute_time
    ? new Intl.DateTimeFormat(undefined, {year:'numeric', month:'short', day:'numeric',
      ...(clock ? {hour:'numeric', minute:'2-digit'} : {})}).format(new Date(p.start_time))
    : p.date_day + ' · timezone unknown';
  const hoverDate = p => p.absolute_time
    ? new Intl.DateTimeFormat('en-US', {timeZone:'America/Los_Angeles', year:'2-digit', month:'2-digit', day:'2-digit'}).format(new Date(p.start_time))
    : p.date_day.slice(5, 7) + '/' + p.date_day.slice(8, 10) + '/' + p.date_day.slice(2, 4);
  function period(p) {
    const date = p.absolute_time ? new Date(p.start_time) : null;
    const year = date ? date.getFullYear() : Number(p.date_day.slice(0, 4));
    const month = date ? date.getMonth() + 1 : Number(p.date_day.slice(5, 7));
    return aggregation === 'monthly' ? year + '-' + String(month).padStart(2, '0') : String(year);
  }
  const periodLabel = key => key.length === 4 ? key : new Intl.DateTimeFormat(undefined, {month:'short', year:'numeric'}).format(new Date(Number(key.slice(0,4)), Number(key.slice(5,7))-1, 15));
  const query = new URLSearchParams(location.search);
  let aggregation = ['peak','rolling','monthly','yearly'].includes(query.get('view')) ? query.get('view') : 'peak';
  let range = ['3mo','6mo','1yr','3yr','all'].includes(query.get('range')) ? query.get('range') : '1yr';
  let rides = query.get('rides') === '1', pageNumber = 0;
  let visible = [], series = [], peaks = [], peakSegments = [], primaryTargets = [], targets = [], selected = null, geometry, marker;
  const make = (tag, attrs, text) => {
    const node = document.createElementNS(ns, tag);
    Object.entries(attrs).forEach(([key, value]) => node.setAttribute(key, value));
    if (text !== undefined) node.textContent = text;
    svg.appendChild(node); return node;
  };
  const best = indexes => indexes.reduce((winner, i) => winner === null || points[i].average_watts > points[winner].average_watts
    || (points[i].average_watts === points[winner].average_watts &&
      (points[i].date_key < points[winner].date_key || (points[i].date_key === points[winner].date_key && points[i].activity_id < points[winner].activity_id))) ? i : winner, null);
  const saveState = () => {
    const url = new URL(location.href);
    url.searchParams.delete('mode'); url.searchParams.set('view', aggregation); url.searchParams.set('range', range); url.searchParams.set('rides', rides ? '1' : '0');
    history.replaceState(null, '', url);
  };
  function positionMarker(target) {
    if (!marker || !geometry) return;
    if (target?.index === null || target?.index === undefined) {
      marker.setAttribute('visibility', 'hidden'); return;
    }
    marker.setAttribute('visibility', 'visible');
    marker.setAttribute('cx', geometry.x(target.time));
    marker.setAttribute('cy', geometry.y(points[target.index].average_watts));
  }
  function inspect(target) {
    selected = target;
    const index = target?.index, p = index === null || index === undefined ? null : points[index];
    $('performance-readout').dataset.pointIndex = p ? index : '';
    $('performance-selection-label').textContent = target?.kind === 'trend'
      ? '42-day best at ' + new Intl.DateTimeFormat(undefined, {year:'numeric',month:'short',day:'numeric'}).format(target.time)
      : target?.kind === 'peak' ? (aggregation === 'monthly' ? 'Monthly' : 'Yearly') + ' best · ' + periodLabel(target.label) + ' · within range'
      : target?.kind === 'ceiling' ? (target.monthly ? 'Monthly best' : 'Intermediate peak') + ' · ' + periodLabel(target.label) : 'Eligible ride result';
    $('performance-point-context').replaceChildren();
    if (!p) {
      $('performance-date').textContent = '';
      $('performance-activity').textContent = aggregation === 'rolling' ? 'No qualifying result in this 42-day window' : 'No qualifying result in this range';
      $('performance-activity').removeAttribute('href'); $('performance-watts').textContent = 'Unavailable';
      positionMarker(null); return;
    }
    $('performance-date').dateTime = p.absolute_time ? p.start_time : p.date_day; $('performance-date').textContent = localDate(p);
    $('performance-activity').textContent = p.title; $('performance-activity').href = '/activities/' + p.activity_id;
    $('performance-watts').textContent = p.rounded_watts + ' W';
    const sourceValues = p.api_evidence
      ? [['Evidence kind',p.api_evidence.evidence_kind],['API stream Source ID',p.api_evidence.stream_source_id],
         ['API summary Source ID',p.api_evidence.summary_source_id],['Stream mapping',p.api_evidence.mapping_version],
         ['Stream digest',p.api_evidence.observation_sha256],['Device watts',p.api_evidence.device_watts],
         ['Returned-offset start (seconds)',p.start_offset],['Returned-offset end, exclusive (seconds)',p.end_exclusive_offset]]
      : [['File Source ID',p.source_id],['Extraction ID',p.extraction_id],
         ['Window start',p.start_timestamp],['Window end (exclusive)',p.end_exclusive_timestamp]];
    const values = [['Source format', p.content_format],...sourceValues,['Classification basis', p.classification.basis],
      ['Classification Sources', p.classification.source_ids.join(', ')],
      ['Raw best-20 average (W)', p.average_watts]];
    values.forEach(([label, value]) => {
      const div = document.createElement('div'), dt = document.createElement('dt'), dd = document.createElement('dd');
      dt.textContent = label; dd.textContent = value; div.append(dt, dd); $('performance-point-context').append(div);
    });
    positionMarker(target);
  }
  function evidenceTable() {
    const ordered = [...visible].reverse(), pages = Math.max(1, Math.ceil(ordered.length / 30));
    pageNumber = Math.max(0, Math.min(pageNumber, pages - 1));
    const body = $('performance-rides'); body.replaceChildren();
    ordered.slice(pageNumber * 30, (pageNumber + 1) * 30).forEach(i => {
      const p = points[i], tr = document.createElement('tr'); tr.dataset.pointIndex = i;
      const dateCell = document.createElement('td'), titleCell = document.createElement('td'), wattCell = document.createElement('td');
      const time = document.createElement('time'); time.dateTime = p.absolute_time ? p.start_time : p.date_day; time.textContent = localDate(p, false); dateCell.append(time);
      const a = document.createElement('a'); a.href = '/activities/' + p.activity_id; a.textContent = p.title; titleCell.append(a);
      wattCell.textContent = p.rounded_watts + ' W'; tr.append(dateCell, titleCell, wattCell); body.append(tr);
    });
    $('performance-evidence-count').textContent = '(' + visible.length.toLocaleString() + ')';
    $('performance-rides-page').textContent = 'Page ' + (pageNumber + 1) + ' of ' + pages;
    $('performance-rides-prev').disabled = pageNumber === 0; $('performance-rides-next').disabled = pageNumber === pages - 1;
  }
  function prepare() {
    const peak = view.peak_ranges[range];
    const minimum = range === 'all' ? peak.minimum : Date.parse(view.range_starts[range]);
    visible = peak.visible;
    const before = view.rolling.filter(s => Date.parse(s.at) <= minimum).at(-1);
    series = [{time:minimum, index:before?.index ?? null, kind:'trend'}];
    view.rolling.forEach(s => {const time = Date.parse(s.at); if (time > minimum && time <= asOf) series.push({time, index:s.index, kind:'trend'});});
    series.push({time:asOf, index:series.at(-1).index, kind:'trend'});
    const groups = new Map();
    if (aggregation === 'monthly' || aggregation === 'yearly') {
      visible.forEach(i => {
        const key = period(points[i]);
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(i);
      });
    }
    peaks = [...groups].sort(([a], [b]) => a.localeCompare(b)).map(([label, indexes]) => {
      const index = best(indexes);
      return {index, label, time:dates[index], kind:'peak'};
    });
    peakSegments = peak.segments.map(segment => segment.map(vertex => ({
      index:vertex.index, label:vertex.month, time:vertex.coordinate, monthly:!!vertex.monthly, kind:'ceiling'
    })));
    if (aggregation === 'peak') peaks = peakSegments.flat();
    primaryTargets = aggregation === 'rolling' ? series.filter(s => s.index !== null) : peaks;
    targets = rides ? visible.map(i => ({index:i, time:dates[i], kind:'ride'})) : primaryTargets;
    svg.dataset.view = aggregation; svg.dataset.range = range; svg.dataset.visibleRides = visible.length;
    $('performance-chart-title').textContent = {peak:'Peak trend', rolling:'Rolling 42-day best', monthly:'Monthly best', yearly:'Yearly best'}[aggregation];
    $('performance-chart-caption').textContent = aggregation === 'rolling'
      ? 'Strongest qualifying ride in each trailing 42-day window'
      : aggregation === 'peak' ? 'Monthly bests and stronger intermediate efforts'
      : 'Strongest qualifying ride in each displayed calendar ' + (aggregation === 'monthly' ? 'month' : 'year') + ' within this range';
    document.querySelectorAll('[data-view]').forEach(b => {
      if (b.tagName === 'BUTTON') b.setAttribute('aria-pressed', b.dataset.view === aggregation);
    });
    document.querySelectorAll('.performance-ranges [data-range]').forEach(b => b.setAttribute('aria-pressed', b.dataset.range === range));
    document.querySelectorAll('[data-evidence]').forEach(b => b.setAttribute('aria-pressed', (b.dataset.evidence === 'rides') === rides));
    $('performance-visible-count').textContent = visible.length.toLocaleString() + ' eligible rides in range';
    evidenceTable(); return {minimum:peak.minimum, maximum:peak.maximum};
  }
  function draw(reset = false) {
    const bounds = prepare(); svg.replaceChildren(); marker = null;
    const width = Math.max(260, svg.clientWidth), height = 310, left = 44, right = width - 18, top = 18, bottom = height - 34;
    const chartIndexes = [...primaryTargets.map(p => p.index), ...(rides ? visible : [])];
    const values = chartIndexes.map(i => points[i].average_watts);
    const maxPower = Math.max(0, ...values);
    let low, high, step;
    if (rides) {
      low = 0; step = Math.max(10, Math.ceil(maxPower / 50) * 10); high = Math.max(step, Math.ceil(maxPower / step) * step);
    } else if (aggregation === 'peak') {
      ({low, high, step} = view.peak_ranges[range].domain);
    } else if (values.length) {
      const minPower = Math.min(...values), padding = Math.max(5, (maxPower - minPower) * .1);
      step = Math.max(5, Math.ceil((maxPower - minPower + 2 * padding) / 25) * 5);
      low = Math.max(0, Math.floor((minPower - padding) / step) * step);
      high = Math.max(low + step, Math.ceil((maxPower + padding) / step) * step);
    } else {
      low = 0; high = 10; step = 5;
    }
    svg.dataset.yMin = low; svg.dataset.yMax = high;
    geometry = {x:time => left + (time - bounds.minimum) / Math.max(86400000,bounds.maximum - bounds.minimum) * (right - left),
      y:power => bottom - (power - low) / (high - low) * (bottom - top)};
    svg.setAttribute('viewBox', `0 0 ${width} ${height}`); make('text', {x:4,y:14}, 'W');
    for (let power = low; power <= high; power += step) {
      const y = geometry.y(power); make('line', {x1:left,x2:right,y1:y,y2:y,class:'chart-grid'});
      make('text', {x:left - 8,y:y + 4,'text-anchor':'end'}, power);
    }
    const ticks = width < 500 ? 3 : 6;
    for (let i = 0; i < ticks; i++) {
      const time = bounds.minimum + (bounds.maximum - bounds.minimum) * i / (ticks - 1);
      make('text', {x:geometry.x(time), y:height-10, 'text-anchor':i===0?'start':i===ticks-1?'end':'middle'},
        new Intl.DateTimeFormat(undefined, {month:'short', year:range==='all'||range==='3yr'?'numeric':undefined}).format(time));
    }
    if (rides) visible.forEach(i => make('circle', {cx:geometry.x(dates[i]), cy:geometry.y(points[i].average_watts), r:2, class:'performance-point', 'data-point-index':i}));
    if (aggregation === 'peak') {
      let path = '';
      peakSegments.forEach(segment => segment.forEach((p, i) => {
        path += ` ${i ? 'L' : 'M'}${geometry.x(p.time)},${geometry.y(points[p.index].average_watts)}`;
      }));
      if (path) make('path', {d:path, class:'performance-period-line'});
      peaks.forEach(p => make('circle', {cx:geometry.x(p.time), cy:geometry.y(points[p.index].average_watts), r:4,
        class:'performance-period-best', 'data-point-index':p.index, 'data-period':p.label, 'data-monthly':p.monthly}));
    } else if (aggregation !== 'rolling') {
      let path = '', previousPeriod = null;
      peaks.forEach(p => {
        const ordinal = aggregation === 'monthly'
          ? Number(p.label.slice(0, 4)) * 12 + Number(p.label.slice(5, 7)) - 1
          : Number(p.label);
        // Connect adjacent calendar periods only, at their contributing ride dates.
        const command = previousPeriod !== null && ordinal === previousPeriod + 1 ? 'L' : 'M';
        path += ` ${command}${geometry.x(p.time)},${geometry.y(points[p.index].average_watts)}`;
        previousPeriod = ordinal;
      });
      if (path) make('path', {d:path, class:'performance-period-line'});
      peaks.forEach(p => make('circle', {cx:geometry.x(p.time), cy:geometry.y(points[p.index].average_watts), r:4,
        class:'performance-period-best', 'data-point-index':p.index, 'data-period':p.label}));
    } else {
      let path = '', active = false;
      series.forEach(s => {
        const x = geometry.x(s.time);
        if (s.index === null) {if (active) path += ` H${x}`; active=false; return;}
        const y=geometry.y(points[s.index].average_watts); path += active ? ` H${x} V${y}` : ` M${x},${y}`; active=true;
      });
      if (path) make('path',{d:path,class:'performance-trend'});
    }
    marker=make('circle',{r:4,class:'performance-selected','pointer-events':'none'});
    $('performance-chart-empty').hidden=targets.length!==0;
    $('performance-chart-empty').textContent = aggregation === 'rolling' && visible.length
      ? 'No timed trend evidence in this period.'
      : 'No eligible evidence in this period. Choose a longer range.';
    const previous=selected&&targets.find(t=>t.index===selected.index&&t.kind===selected.kind&&t.time===selected.time);
    inspect(!reset && previous ? previous : primaryTargets.at(-1) ?? targets.at(-1) ?? null);
  }
  function pointerTarget(event) {
    const pointer=svg.createSVGPoint(); pointer.x=event.clientX; pointer.y=event.clientY;
    const {x,y}=pointer.matrixTransform(svg.getScreenCTM().inverse());
    if(rides) {
      let nearest=null,distance=64;
      visible.forEach(i=>{const d=(geometry.x(dates[i])-x)**2+(geometry.y(points[i].average_watts)-y)**2;
        if(d<distance){distance=d;nearest={index:i,time:dates[i],kind:'ride'};}});
      if(nearest)return nearest;
    }
    if (aggregation !== 'rolling') return peaks.reduce((best, p) => !best || Math.abs(geometry.x(p.time)-x) < Math.abs(geometry.x(best.time)-x) ? p : best, null);
    return series.filter(s=>geometry.x(s.time)<=x).at(-1)??series[0];
  }
  document.querySelectorAll('.performance-views [data-view]').forEach(b=>b.addEventListener('click',()=>{aggregation=b.dataset.view;saveState();draw(true);}));
  document.querySelectorAll('.performance-ranges [data-range]').forEach(b=>b.addEventListener('click',()=>{range=b.dataset.range;pageNumber=0;saveState();draw(true);}));
  document.querySelectorAll('[data-evidence]').forEach(b=>b.addEventListener('click',()=>{rides=b.dataset.evidence==='rides';saveState();draw(true);}));
  $('performance-rides-prev').addEventListener('click',()=>{pageNumber--;evidenceTable();});
  $('performance-rides-next').addEventListener('click',()=>{pageNumber++;evidenceTable();});
  const tooltip = $('performance-tooltip');
  const hideTooltip = () => { tooltip.hidden = true; positionMarker(selected); };
  svg.addEventListener('pointermove',event=>{
    const target = pointerTarget(event), point = points[target?.index];
    if (!point) { hideTooltip(); return; }
    positionMarker(target);
    tooltip.textContent = point.rounded_watts + ' W · ' + hoverDate(point);
    tooltip.hidden = false;
    tooltip.style.left = Math.max(4, Math.min(event.clientX + 10, document.documentElement.clientWidth - tooltip.offsetWidth - 4)) + 'px';
    tooltip.style.top = Math.max(4, Math.min(event.clientY - tooltip.offsetHeight - 10, innerHeight - tooltip.offsetHeight - 4)) + 'px';
  });
  svg.addEventListener('pointerleave',hideTooltip);
  svg.addEventListener('pointercancel',hideTooltip);
  svg.addEventListener('focus',()=>{document.querySelector('.performance-selection').hidden=false;});
  svg.addEventListener('click',event=>{inspect(pointerTarget(event));if($('performance-activity').hasAttribute('href'))location.href=$('performance-activity').href;});
  svg.addEventListener('keydown',event=>{
    if(event.key==='Enter'){event.preventDefault();if($('performance-activity').hasAttribute('href'))location.href=$('performance-activity').href;return;}
    const index=targets.findIndex(t=>t.index===selected?.index && (rides || (t.time===selected?.time && t.kind===selected?.kind)));
    const choices={ArrowLeft:index-1,ArrowRight:index+1,Home:0,End:targets.length-1};
    if(event.key in choices){event.preventDefault();inspect(targets[Math.max(0,Math.min(targets.length-1,choices[event.key]))]??null);}
  });
  draw(true);new ResizeObserver(()=>draw()).observe(svg);
})();
