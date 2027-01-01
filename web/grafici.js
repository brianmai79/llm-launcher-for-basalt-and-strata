'use strict';
// I grafici delle prove: risposte giuste e velocità di ogni modello, con e senza drafter, la scheda nel Cruscotto.
// Nella mappa dei modelli: bordo = motore, riempimento = modello (una tinta per famiglia, un tono per versione).
const RING = { basalt: '#d55181', strata: '#c98500' };
const TONES = [['#4f9bf0', '#8cc0fa', '#2a74d0', '#c9e1ff'], ['#2fb597', '#7fd9c3', '#0b8570', '#c4f0e5'], ['#ee7434', '#ffab80', '#b9501c', '#ffd9c2'], ['#9180e6', '#bdb0fb', '#6a57c4', '#e3dcff']];
const SHAPE = { dflash2: 'M8 1.4l6.6 6.6-6.6 6.6-6.6-6.6z', off: 'M8 2l6.4 11.4h-12.8z', mtp: 'M2.8 2.8h10.4v10.4h-10.4z' }, ROUND = 'M8 2.2a5.8 5.8 0 1 1 0 11.6a5.8 5.8 0 1 1 0-11.6z';
const ENOUGH = 10, FAST = 100; // la zona giusta: almeno 10 risposte su 12 e 100 token al secondo
// dove il drafter è uno solo Basalt lo chiama «on»: allora decide il nome
const shapeOf = r => SHAPE[r.drafter] || { MTP: SHAPE.mtp, 'DFlash 2': SHAPE.dflash2 }[r.name] || ROUND;
const mark = (r, fill, ring, eyes) => `<svg class="mark" viewBox="0 0 16 16" aria-hidden="true"><path d="${shapeOf(r)}" fill="${fill}" stroke="${ring}"/>${eyes ? '<circle cx="8" cy="8.4" r="2.7"/>' : ''}</svg>`;
function scale(top) { // tacche tonde, al massimo cinque
  const p = 10 ** Math.floor(Math.log10(top / 4)), step = [1, 2, 2.5, 5, 10].map(x => x * p).find(x => top / x <= 4), n = Math.ceil(top / step);
  return { max: n * step, ticks: Array.from({ length: n + 1 }, (_, i) => i * step) };
}
const choice = (list, on, attr, label) => `<div class="seg" role="group" aria-label="${label}">${list.map(([k, t]) => `<button data-${attr}="${esc(k)}" data-k="${attr}:${esc(k)}" aria-pressed="${String(k) === String(on)}">${esc(t)}</button>`).join('')}</div>`;

// ---------- conti ----------
// anche dopo averlo cancellato, finché il repository è in elenco: così famiglia e colore restano
const nameOf = (engine, version) => { const l = S.engines[engine].models.filter(x => x.version === version); return (l.find(x => x.path) || l[0])?.name || version; };
const words = s => s.replace(/[-_\s]+/g, ' ').trim();
const familyOf = name => (words(name).match(/^.*?\b\d+B\b( A\d+B\b)?/i)?.[0] || words(name)).replace(/ Preview.*$/i, '');
const mean = a => a.reduce((x, y) => x + y, 0) / a.length;
const average = r => { const v = Object.values(r.common); return v.reduce((a, s) => a + s.mean, 0) / v.length; };
// Per ogni modello provato: risposte giuste (media delle prove dello stesso file) e colore. L'ordine è quello della prima prova: un modello nuovo non cambia i colori degli altri.
// shortcut: quattro tinte da quattro toni, poi si ripetono; i nomi sono sempre scritti accanto. Aggiungerne se le famiglie provate superano quattro.
function standings(history) {
  const by = new Map(), families = [];
  for (const r of [...history].sort((a, b) => a.date.localeCompare(b.date))) {
    const id = `${r.engine}|${r.model}`;
    by.has(id) || by.set(id, { id, engine: r.engine, model: r.model, rows: [] });
    by.get(id).rows.push(r);
  }
  for (const s of by.values()) {
    s.name = nameOf(s.engine, s.model);
    s.family = familyOf(s.name);
    const f = families.find(x => x.key === s.family.toLowerCase()) || families[families.push({ key: s.family.toLowerCase(), n: 0 }) - 1];
    s.color = TONES[families.indexOf(f) % 4][f.n++ % 4];
    // Basalt chiama tutte le versioni come il modello: la quantizzazione è in fondo al nome del file
    const rest = s.name.slice(s.family.length).replace(/^[-_\s]+/, '');
    s.label = rest && !/^preview/i.test(rest) ? rest : /\d+B\b/i.test(s.family) ? `${s.family.split(' ')[0]} ${s.model.split('-').at(-1)}` : s.family;
    s.rows = s.rows.filter(r => r.bytes === s.rows.at(-1).bytes);
    const right = s.rows.filter(r => !r.copied).map(r => r.quality).filter(q => q?.right != null).map(q => 12 * q.right / q.of);
    Object.assign(s, right.length ? { right: Math.round(mean(right)), exact: mean(right), lo: Math.min(...right), hi: Math.max(...right) } : { right: null });
    s.state = s.right == null ? 'nd' : s.right >= ENOUGH ? 'ok' : 'no';
  }
  const all = [...by.values()], names = all.map(s => `${s.engine}|${s.label}`);
  all.forEach((s, i) => { if (names.indexOf(names[i]) !== names.lastIndexOf(names[i])) s.label += ` ${s.model.split('-').at(-1)}`; });
  return all;
}
// la prova che dà la velocità: testi comuni, visione spenta, 128K se c'è (il contesto uguale per tutti), l'ultima di ogni drafter
function runOf(s, fast) {
  const all = s.rows.filter(r => r.common && !r.vision), last = [...Map.groupBy(all, r => r.drafter).values()].map(rows => rows.findLast(r => r.context === 131072) || rows.at(-1)); // drafter per drafter: uno provato solo a 256K non sparisce
  const on = last.filter(r => r.drafter !== 'off');
  return (fast && on.length ? on : last.filter(r => r.drafter === 'off')).sort((a, b) => average(b) - average(a))[0];
}
const useful = (s, r) => s.state === 'ok' && !!r && average(r) >= FAST;

// ---------- pezzi ----------
// [parola, icona, colore della barra]
const grade = n => n == null ? ['Risposte da misurare', '?', ''] : n >= 11 ? ['Affidabile', 'ok', 'ok'] : n >= 8 ? ['Qualche errore', 'limite', 'medio'] : ['Sbaglia troppo', 'no', 'no'];
const withDrafter = r => r.drafter === 'off' ? 'senza drafter' : r.name;
const watts = r => r.watt ? `${num(r.watt)} W` : 'watt da misurare';
const answers = s => s.right == null ? 'risposte da misurare' : `${s.right} su 12`;
const onDisk = s => S.engines[s.engine].models.find(x => x.version === s.model && x.path);
const measureBtn = (x, short, text) => `<button class="btn" data-common="${esc(x.engine)}|${esc(x.id)}" data-short="${short ? 1 : ''}" data-k="common:${esc(x.id)}">${text}</button>`;
// il modello scelto, scritto accanto al titolo di ogni grafico
const idOf = m => `${m.engine}|${m.version}`;
const ofModel = m => { const s = standings(S.history).find(x => x.id === idOf(m)); return `<span class="of">${s ? `<i class="swatch" style="background:${s.color}"></i>` : ''}<b>${esc(m.name)}</b> <span class="muted">${ENGINES[m.engine]}</span></span>`; };

// ---------- mappa: risposte giuste e velocità ----------
let fastest = true, numbersOpen = false;
function mapPanel(m) {
  const all = standings(S.history), runs = all.map(s => ({ s, r: runOf(s, fastest) })), spots = runs.filter(x => x.r && x.s.right != null), good = spots.filter(x => useful(x.s, x.r) && onDisk(x.s)).sort((a, b) => average(b.r) - average(a.r));
  const mine = Object.values(S.engines).flatMap(e => e.models).filter(x => x.path && x.fit.v !== 'no' && !x.needs_update);
  const todo = mine.map(x => ({ x, s: all.find(s => s.engine === x.engine && s.model === x.version) })).filter(({ s }) => !s || s.right == null || !runOf(s, true)).map(({ x, s }) => {
    const r = s && runOf(s, true), known = s?.right != null;
    return `<div class="line"><p><b>${esc(s?.label || x.name)}</b> <span class="muted">su ${ENGINES[x.engine]}, fuori dalla mappa: ${r ? `${num(Math.round(average(r)))} token al secondo, risposte da misurare` : known ? `${answers(s)}, velocità sui testi comuni da misurare` : s ? 'provato, ma risposte e velocità sui testi comuni da misurare' : 'mai provato'}.</span></p>${measureBtn(x, known, r ? 'Misura le risposte…' : known ? 'Misura la velocità…' : 'Prova…')}</div>`;
  }).join('');
  const late = fastest ? [] : runs.filter(x => !x.r && x.s.right != null && runOf(x.s, true)).map(x => esc(x.s.label)), missing = `Senza drafter, da misurare: ${late.join(', ')}.`;
  const own = spots.find(x => x.s.id === idOf(m)); // il modello scelto: in evidenza, gli altri si attenuano
  const hit = own ? `<p class="hit"><i class="swatch" style="background:${own.s.color}"></i><b>${esc(own.s.label)}</b> <span>${ENGINES[own.s.engine]}: ${own.s.right} risposte giuste su 12, ${num(Math.round(average(own.r)))} token al secondo</span></p>`
    : `<p class="hit">${icon('?')}<span><b>${esc(m.name)}</b> <span>${m.past ? 'non è nel grafico: le sue prove non hanno risposte o velocità sui testi comuni.' : m.path ? 'non è ancora nel grafico: va provato.' : 'non è ancora nel grafico: va scaricato e provato.'}</span></span>${mine.includes(m) ? `<button class="btn" data-trial="${esc(m.id)}" data-k="hit:trial">Prova…</button>` : ''}</p>`;
  const role = s => !own ? '' : s === own.s ? 'mine' : 'other';
  const head = `<div class="line"><h3>Risposte giuste e velocità</h3>${ofModel(m)}${all.some(s => runOf(s, true)) ? choice([[1, 'Drafter più veloce'], ['', 'Senza drafter']], fastest ? 1 : '', 'fast', 'Drafter') : ''}
    <p class="useful">${good.length ? `Da usare: <b>${good.map(x => esc(x.s.label)).join(', ')}</b>` : spots.length ? 'Nessun modello è ancora nella zona giusta' : ''}</p></div>${hit}`;
  if (!spots.length) return `<section class="panel wide map2" aria-label="Risposte giuste e velocità">${head}<p class="muted">${late.length ? missing : 'Ancora niente da mostrare: una prova completa misura risposte e velocità.'}</p>${todo}</section>`;
  // la scala non cambia passando a «Senza drafter»
  const max = Math.max(1.5 * FAST, Math.ceil(1.4 * Math.max(...all.flatMap(s => [runOf(s, true), runOf(s, false)]).filter(Boolean).map(average)) / 50) * 50), X = v => 100 * v / max;
  // l'asse parte poco sotto il modello con meno risposte: così un punto di differenza si vede
  const base = Math.max(0, Math.min(5, ...spots.map(x => Math.floor(x.s.lo) - 1))), Y = v => 100 - 100 * (v - base) / (13 - base), near = base > 3 ? 1 : 2, edge = Y(ENOUGH - .5);
  const spot = ({ s, r }) => {
    const v = average(r), x = X(v), close = spots.filter(o => o.s !== s && average(o.r) >= v && X(average(o.r)) < x + 25 && Math.abs(o.s.right - s.right) < near).length, left = x > 76 || (x > 24 && close), up = close % 2 && !left; // a sinistra non c'è posto: i nomi vicini si alternano
    // la barretta di un altro modello subito a destra: il nome comincia dopo
    const bar = left ? 0 : Math.max(0, ...spots.filter(o => o.s !== s && o.s.lo <= s.right && o.s.hi > o.s.lo && o.s.hi >= s.right).map(o => X(average(o.r))).filter(b => b > x && b < x + 6));
    const what = `${s.label} su ${ENGINES[s.engine]}: ${s.right} risposte giuste su 12${s.lo === s.hi ? '' : `, da ${num(s.lo)} a ${num(s.hi)} secondo la prova`}, ${num(v)} token al secondo ${withDrafter(r) === 'senza drafter' ? 'senza drafter' : `con ${withDrafter(r)}`}, contesto ${size(r.context)}, ${watts(r)}`;
    return `<i class="range" style="left:${pct(x)};top:${pct(Y(s.hi))};height:${pct(100 * (s.hi - s.lo) / (13 - base))}"></i><span class="spot ${useful(s, r) ? 'in' : ''} ${role(s)}" role="img" aria-label="${esc(what)}" title="${esc(what)}" style="left:${pct(x)};top:${pct(Y(s.right))};background:${s.color};border-color:${RING[s.engine]}"></span>
      <span class="tell ${useful(s, r) ? 'in' : ''} ${role(s)} ${left ? 'left' : up ? 'up' : ''}" aria-hidden="true" style="${left ? `right:${pct(100 - x)}` : `left:${pct(bar || x)}${bar ? ';margin-left:10px' : ''}`};top:${pct(Y(s.right))}"><b>${esc(s.label)}</b>${role(s) === 'other' ? '' : `${s.right} su 12, ${num(v < 20 ? v : Math.round(v))} al secondo`}</span>`;
  };
  const texts = Object.keys(spots[0].r.common);
  return `<section class="panel wide map2" aria-label="Risposte giuste e velocità">${head}
    <div class="legend">${Object.entries(ENGINES).map(([k, t]) => `<span><i class="ring" style="border-color:${RING[k]}"></i>${t}</span>`).join('')}<span>Bordo: motore. Riempimento: modello, un tono per versione.</span></div>
    <div class="scroll" tabindex="0" role="region" aria-label="Mappa di risposte e velocità"><div class="field" style="--x:${pct(X(FAST))};--y:${pct(edge)}">
      <div class="zone"><b><svg viewBox="0 0 16 16" aria-hidden="true"><path d="${VERDICT.ok[1]}"/></svg>Zona giusta: almeno ${ENOUGH} su 12 e ${FAST} token al secondo</b></div><i class="slow"></i><i class="floor"></i>
      <em class="tl">Rispondono bene, ma lenti</em><em class="bl">Lenti e sbagliano</em><em class="br">Veloci, ma sbagliano</em>
      ${Array.from({ length: 13 - base }, (_, i) => base + i).filter(n => n % 2 === 0).map(n => `<i class="grid" style="top:${pct(Y(n))}"></i><em class="y" style="top:${pct(Y(n))}">${n === 12 ? '12 su 12' : n}</em>`).join('')}
      ${Array.from({ length: Math.floor(max / 100) + 1 }, (_, i) => i * 100).map(n => `<em class="x" style="left:${pct(X(n))}">${n}</em>`).join('')}<em class="unit">token al secondo, media dei tre testi</em>
      ${spots.map(spot).join('')}</div></div>
    ${late.length ? `<p class="muted">${missing}</p>` : ''}${todo}
    <details class="numbers" ${numbersOpen ? 'open' : ''}><summary data-k="numbers">Tutti i numeri</summary><div class="scroll" tabindex="0" role="region" aria-label="Tabella dei modelli provati"><table><thead><tr><th scope="col">Modello</th><th scope="col">Risposte giuste</th>${texts.map(t => `<th scope="col">${esc(t)}</th>`).join('')}</tr></thead>
      <tbody>${runs.filter(x => x.r).sort((a, b) => (b.s.right ?? -1) - (a.s.right ?? -1) || average(b.r) - average(a.r)).map(({ s, r }) => `<tr><th scope="row">${esc(s.name)}<span class="small muted">${[ENGINES[s.engine], withDrafter(r), size(r.context), watts(r)].map(esc).join(', ')}</span></th><td><b>${s.right ?? '?'}</b></td>${texts.map(t => `<td><b>${num(r.common[t]?.mean)}</b></td>`).join('')}</tr>`).join('')}</tbody></table></div></details>
    <p class="small muted">Risposte: media delle prove complete sullo stesso file, la barretta grigia va dalla prova con meno risposte giuste a quella con più. Velocità: tre testi uguali per tutti, contesto 128K se provato, visione spenta. Con 12 domande, una in più o in meno può essere un caso.</p></section>`;
}

// ---------- con e senza drafter: un segno per modello e drafter, una riga per modello ----------
// Basalt: segno pieno e riga continua. Strata: segno vuoto e riga tratteggiata. Così si distinguono anche senza i colori.
let shownText = '', shownCtx = 0; // testo vuoto: la media dei tre
const PAIRS = 'Con e senza drafter: precisione e velocità';
const solid = engine => engine === 'basalt';
function duos(m, text = '', ctx = 0) { // le prove con la visione accesa solo per il modello scelto: una riga in più per ognuno non si leggerebbe
  const tests = standings(S.history).filter(s => s.right != null).flatMap(s => s.rows.filter(r => r.common && (!text || r.common[text]) && (!ctx || r.context === ctx) && (!r.vision || s.id === idOf(m))).map(r => ({ s, r })));
  return [...Map.groupBy(tests, t => `${t.s.id}|${t.r.drafter}|${!!t.r.vision}`).values()].map(l => {
    const s = l[0].s, own = l.filter(t => t.r.quality?.right != null && !t.r.copied).map(t => 12 * t.r.quality.right / t.r.quality.of), at = l.map(t => t.r.context).sort((a, b) => a - b);
    return { s, r: l.at(-1).r, n: l.length, v: mean(l.map(t => text ? t.r.common[text].mean : average(t.r))), soft: !own.length, q: own.length ? mean(own) : s.exact, // solo la velocità: valgono le risposte delle altre prove
      at: [...new Set([at[0], at.at(-1)])].map(size).join('-'), mine: s.id === idOf(m) };
  });
}
// «GSQ-RCO-IQ3_S» da solo può essere di più famiglie, e qui il colore dice il motore
const calledAs = s => { const first = s.family.split(' ')[0]; return s.label.toLowerCase().startsWith(first.toLowerCase()) ? s.label : `${first} ${s.label}`; };
function duoChart(points, mini) {
  const { max, ticks } = scale(Math.max(1.5 * FAST, 1.05 * Math.max(...points.map(p => p.v)))), base = Math.max(0, Math.min(8, Math.floor(Math.min(...points.map(p => p.q))))), rows = 12 - base;
  const W = mini ? 360 : 900, lane = Math.min(mini ? 30 : 62, (mini ? 190 : 480) / rows), top = mini ? 24 : 78, H = top + (rows + .6) * lane; // W: la larghezza minima, più largo i nomi hanno solo più posto
  const X = v => W * v / max, Y = q => top + (12 - q) * lane, all = points.map(p => ({ ...p, x: X(p.v), y: Y(p.q) }));
  // segni uno sull'altro: si aprono in verticale, sempre dentro la loro riga
  for (const line of Map.groupBy(all, p => Math.round(p.q * 4)).values()) {
    let near = [];
    const open = () => { const gap = Math.min(mini ? 9 : 17, lane * .6 / Math.max(1, near.length - 1)); near.sort((a, b) => (a.r.drafter === 'off') - (b.r.drafter === 'off')).forEach((p, i) => { p.y += (i - (near.length - 1) / 2) * gap; }); near = []; };
    for (const p of line.sort((a, b) => a.x - b.x)) { if (near.length && p.x - near.last > (mini ? 8 : 18)) open(); near.push(p); near.last = p.x; }
    open();
  }
  const ties = [...Map.groupBy(all, p => `${p.s.id}|${!!p.r.vision}`).values()].filter(l => l.length > 1).map(l => l.sort((a, b) => a.v - b.v)).sort((a, b) => a[0].mine - b[0].mine);
  const taken = [...all.map(p => ({ x: p.x, y: p.y, w: p.mine ? 36 : 22, h: p.mine ? 36 : 22 })), { x: W - 190, y: 20, w: 380, h: 28 }];
  const SPOTS = [[0, -1], [0, 1], [0, -1.7], [0, 1.7], [.55, -1], [-.55, -1], [.55, 1], [-.55, 1], [0, -2.5], [0, 2.5], [.6, 1.8], [-.6, 1.8], [.62, 0], [-.62, 0], [.7, -1.8], [-.7, -1.8], [0, 3.3], [-.8, 2.6], [.8, 2.6], [-.6, 3.6], [.6, 3.6], [-.4, 4.6], [0, 5.5]];
  const tag = (p, w, h, html) => { // il primo posto libero attorno al segno
    for (const [dx, dy] of SPOTS) {
      const x = Math.min(W - w / 2 - 4, Math.max(w / 2 + 4, p.x + dx * w)), y = p.y + dy * (h / 2 + (p.mine ? 21 : 13));
      if (y < h / 2 || y > H - h / 2 || taken.some(b => Math.abs(b.x - x) < (b.w + w) / 2 + 4 && Math.abs(b.y - y) < (b.h + h) / 2 + 1)) continue;
      taken.push({ x, y, w, h });
      return `<span class="who ${p.mine ? 'mine' : ''}" aria-hidden="true" style="left:calc(${pct(100 * p.x / W)} + ${(x - p.x).toFixed(0)}px);top:${y.toFixed(1)}px;max-width:${w}px">${html}</span>`;
    }
    return ''; // shortcut: senza posto il nome si legge passando sul segno; spostare i nomi fuori dal grafico se i modelli provati superano una ventina
  };
  const names = mini ? '' : [...all.filter(p => p.mine).map(p => tag(p, p.r.vision ? 250 : 190, 46, `<b><span>${esc(p.r.name)}</span>${p.r.vision ? ', <span>visione accesa</span>' : ''}, ${p.at}</b>${num(p.q)} su 12, ${num(Math.round(p.v))} al secondo`)),
    ...[...Map.groupBy(all.filter(p => !p.mine), p => p.s).entries()].map(([s, l]) => tag(l.reduce((a, b) => b.v > a.v ? b : a), Math.min(230, 7.8 * calledAs(s).length + 22), 18, `<i style="background:${RING[s.engine]}"></i>${esc(calledAs(s))}`))].join('');
  const what = p => `${calledAs(p.s)} su ${ENGINES[p.s.engine]}, ${withDrafter(p.r)}${p.r.vision ? ', visione accesa' : ''}, contesto ${p.at}: ${num(p.q)} risposte giuste su 12, ${num(p.v)} token al secondo${p.soft ? ', risposte misurate in altre prove del modello' : ''}. Prove: ${p.n}, l'ultima il ${day(p.r.date)}`;
  return `<div class="field duo ${mini ? 'mini' : ''}" style="height:${H.toFixed(1)}px;--x:${pct(100 * FAST / max)};--y:${Y(ENOUGH - .5).toFixed(1)}px"><div class="zone">${mini ? '' : `<b><svg viewBox="0 0 16 16" aria-hidden="true"><path d="${VERDICT.ok[1]}"/></svg>Zona giusta: almeno ${ENOUGH} su 12 e ${FAST} token al secondo</b>`}</div>
    ${Array.from({ length: rows + 1 }, (_, i) => base + i).filter(n => n % 2 === 0 || (!mini && lane > 20)).map(n => `<i class="grid" style="top:${Y(n).toFixed(1)}px"></i><em class="y" style="top:${Y(n).toFixed(1)}px">${n === 12 && !mini ? '12 su 12' : n}</em>`).join('')}
    ${ticks.map(n => `<em class="x" style="left:${pct(100 * n / max)}">${num(n)}</em>`).join('')}<em class="unit">token al secondo</em>
    <svg class="ties" viewBox="0 0 ${W} ${H.toFixed(1)}" preserveAspectRatio="none" aria-hidden="true">${ties.map(l => `<polyline class="${l[0].mine ? 'mine' : ''}" points="${l.map(p => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ')}" stroke="${RING[l[0].s.engine]}" ${solid(l[0].s.engine) ? '' : `stroke-dasharray="${l[0].mine ? '11 9' : '6 6'}"`}/>`).join('')}</svg>
    ${all.map(p => `<span class="dot ${p.mine ? 'mine' : ''}${solid(p.s.engine) ? '' : ' hollow'}" role="img" aria-label="${esc(what(p))}" title="${esc(what(p))}" style="left:${pct(100 * p.x / W)};top:${p.y.toFixed(1)}px">${mark(p.r, solid(p.s.engine) ? RING[p.s.engine] : 'var(--bg)', RING[p.s.engine], p.r.vision)}</span>`).join('')}${names}</div>`;
}
function duoLegend(points) {
  const used = [...new Map(points.map(p => [p.r.name, p.r])).values()].sort((a, b) => (a.drafter === 'off') - (b.drafter === 'off') || a.name.localeCompare(b.name));
  return `<div class="legend">${Object.entries(ENGINES).filter(([k]) => points.some(p => p.s.engine === k)).map(([k, t]) => `<span class="motor" style="--h:${RING[k]}"><svg viewBox="0 0 46 16" aria-hidden="true"><path d="M2 8h42" ${solid(k) ? '' : 'class="dash"'}/><circle cx="23" cy="8" r="6" fill="${solid(k) ? 'var(--h)' : 'var(--bg)'}"/></svg>${t}</span>`).join('')}
    ${used.map(r => `<span>${mark(r, 'var(--edge)', 'var(--muted)')}${esc(r.name)}</span>`).join('')}${points.some(p => p.r.vision) ? `<span>${mark(used[0], 'var(--edge)', 'var(--muted)', true)}punto al centro: visione accesa</span>` : ''}</div>`;
}
function drafterPanel(m) {
  const all = standings(S.history), every = all.flatMap(s => s.rows.filter(r => r.common)).sort((a, b) => a.date.localeCompare(b.date));
  if (!every.length) return '';
  const texts = Object.keys(every.at(-1).common), text = texts.includes(shownText) ? shownText : '', contexts = [...new Set(every.map(r => r.context))].sort((a, b) => a - b), ctx = contexts.includes(shownCtx) ? shownCtx : 0;
  const points = duos(m, text, ctx), out = all.filter(s => s.right == null && s.rows.some(r => r.common));
  return `<section class="panel wide" aria-label="${PAIRS}"><div class="line"><h3>${PAIRS}</h3>${ofModel(m)}</div>
    <div class="line">${choice([['', 'Media dei tre testi'], ...texts.map(t => [t, t])], text, 'text', 'Testo di prova')}${contexts.length > 1 ? choice([[0, 'Tutti i contesti'], ...contexts.map(c => [c, size(c)])], ctx, 'ctx', 'Contesto') : `<span class="muted">Contesto ${size(contexts[0])}</span>`}</div>
    ${points.length ? `${duoLegend(points)}<div class="scroll" tabindex="0" role="region" aria-label="Grafico con e senza drafter">${duoChart(points)}</div>` : all.some(s => s.right != null && s.rows.some(r => r.common)) ? '<p>Nessuna prova con questi filtri.</p>' : ''}
    <p class="small muted">Più in alto risponde meglio, più a destra va più veloce. Ogni segno è la media delle prove di un modello con lo stesso drafter, la riga unisce i segni dello stesso modello. Basalt ha segni pieni e riga continua, Strata segni vuoti e riga tratteggiata. I segni troppo vicini sono un po' distanziati in verticale.</p>
    ${out.length ? `<p class="small muted"><span>Fuori dal grafico, perché le risposte non sono mai state misurate:</span> <b>${out.map(s => esc(calledAs(s))).join(', ')}</b></p>` : ''}</section>`;
}

// ---------- la scheda del modello scelto, nel Cruscotto ----------
function scoreCard(m) {
  const all = standings(S.history), s = m.path && all.find(x => x.engine === m.engine && x.model === m.version), title = '<h3>Risposte e velocità misurate qui</h3>';
  if (!s) return `<section class="panel" aria-label="Risposte e velocità">${title}${noBench(m)}</section>`;
  const r = runOf(s, true) || runOf(s, false), [word, sign, tone] = grade(s.right), points = duos(m);
  const widest = Math.max(1, ...all.flatMap(x => x.rows).filter(x => x.common).flatMap(x => Object.values(x.common).map(v => v.mean))), can = m.fit.v !== 'no' && !m.needs_update;
  return `<section class="panel" aria-label="Risposte e velocità" style="--tone:${s.color}"><div>${title}<p class="small muted">${esc(s.label)}, ${ENGINES[s.engine]}${r ? `, ${esc(withDrafter(r))}, ${watts(r)}` : ''}</p></div>
    <div class="right"><b>${s.right ?? '?'}</b><div><p class="muted">risposte giuste su 12</p><p class="state ${tone}">${icon(sign)}<b>${word}</b></p></div></div>
    ${s.right == null ? (can ? `<div>${measureBtn(m, false, 'Misura le risposte…')}</div>` : '') : `<div><div class="twelve ${tone}" aria-hidden="true">${Array.from({ length: 12 }, (_, i) => `<i class="${i < s.right ? 'yes' : ''}"></i>`).join('')}</div><p class="small muted">${s.lo === s.hi ? 'uguale in ogni prova' : `da ${num(s.lo)} a ${num(s.hi)} secondo la prova`}</p></div>`}
    ${r ? `<div class="texts">${Object.entries(r.common).map(([t, v]) => `<div title="da ${num(v.min)} a ${num(v.max)}"><span>${esc(t)}</span><span class="bar"><i style="width:${pct(100 * v.mean / widest)}"></i></span><b>${num(v.mean)}</b></div>`).join('')}<p class="small muted">Token al secondo, contesto ${size(r.context)}, visione spenta</p></div>`
      : `<p class="muted">Velocità sui testi comuni da misurare.</p>${can && s.right != null ? `<div>${measureBtn(m, true, 'Misura la velocità…')}</div>` : ''}`}
    ${points.some(p => p.mine) ? `<div><h4>${PAIRS}</h4>${duoChart(points, true)}${duoLegend(points)}</div>` : ''}
    <button class="link" data-view="banco" data-k="to:banco">Confronta con gli altri nel Banco prova</button></section>`;
}
// al posto della tabella dei parametri nel Banco prova: si cambiano nel Cruscotto
function usedLine(m) {
  const r = S.history.filter(x => x.drafter && x.engine === m.engine && x.model === m.version).sort((a, b) => a.date.localeCompare(b.date)).at(-1);
  const values = r && [`contesto ${size(r.context)}`, lower(seen(r)), withDrafter(r), ...Object.entries(r.params).filter(([, v]) => !v.startsWith('deciso')).map(([k, v]) => `${k} ${v}`)];
  return `<section class="panel wide used" aria-label="Valori dell'ultima prova"><div class="line"><h3>Valori dell'ultima prova</h3><p class="muted">${r ? `${values.map(esc).join(', ')}.` : 'Mai provato su questo PC.'}</p></div></section>`;
}

document.addEventListener('click', ev => {
  const d = ev.target.closest('button')?.dataset;
  if (!d) return;
  if (d.ctx) shownCtx = +d.ctx;
  else if (d.text != null) shownText = d.text;
  else if (d.fast != null) fastest = !!d.fast;
  else if (d.common) { const i = d.common.indexOf('|'); return openTrial(d.common.slice(0, i), d.common.slice(i + 1), !!d.short); }
  else return;
  render();
});
document.addEventListener('toggle', ev => { if (ev.target.className === 'numbers') numbersOpen = ev.target.open; }, true);
