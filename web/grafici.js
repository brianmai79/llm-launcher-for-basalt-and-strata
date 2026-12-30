'use strict';
// I grafici delle prove: risposte giuste e velocità di ogni modello, le prove nel tempo, la scheda nel Cruscotto.
// Bordo = motore, riempimento = modello (una tinta per famiglia, un tono per versione), forma = drafter.
const RING = { basalt: '#d55181', strata: '#c98500' };
const TONES = [['#4f9bf0', '#8cc0fa', '#2a74d0', '#c9e1ff'], ['#2fb597', '#7fd9c3', '#0b8570', '#c4f0e5'], ['#ee7434', '#ffab80', '#b9501c', '#ffd9c2'], ['#9180e6', '#bdb0fb', '#6a57c4', '#e3dcff']];
const SHAPE = { dflash2: 'M8 1.4l6.6 6.6-6.6 6.6-6.6-6.6z', off: 'M8 2l6.4 11.4h-12.8z', mtp: 'M2.8 2.8h10.4v10.4h-10.4z' }, ROUND = 'M8 2.2a5.8 5.8 0 1 1 0 11.6a5.8 5.8 0 1 1 0-11.6z';
const ENOUGH = 10, FAST = 100; // la zona giusta: almeno 10 risposte su 12 e 100 token al secondo
// dove il drafter è uno solo Basalt lo chiama «on»: allora decide il nome
const shapeOf = r => SHAPE[r.drafter] || { MTP: SHAPE.mtp, 'DFlash 2': SHAPE.dflash2 }[r.name] || ROUND;
const mark = (r, fill, ring, eyes) => `<svg class="mark" viewBox="0 0 16 16" aria-hidden="true"><path d="${shapeOf(r)}" fill="${fill}" stroke="${ring}"/>${eyes ? '<circle cx="8" cy="8.4" r="2.7"/>' : ''}</svg>`;
const date = iso => new Date(iso).toLocaleDateString(LOCALE, { day: 'numeric', month: 'long' });
const hour = iso => new Date(iso).toLocaleTimeString(LOCALE, { hour: '2-digit', minute: '2-digit' });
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
    Object.assign(s, right.length ? { right: Math.round(right.reduce((a, b) => a + b) / right.length), lo: Math.min(...right), hi: Math.max(...right) } : { right: null });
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
function timeline(tests, text, { names, ring, mine }) { // un segno per prova, in ordine di data
  const n = tests.length, X = i => 100 * (i + .5) / n, at = t => t.r.common[text], { max, ticks } = scale(Math.max(...tests.map(t => at(t).max))), Y = v => 100 - 100 * v / max;
  const lines = Map.groupBy(tests.map((t, i) => ({ ...t, i })), t => `${t.s.id}|${t.r.drafter}`), days = tests.map((t, i) => [date(t.r.date), i]).filter(([d], i, a) => !i || a[i - 1][0] !== d);
  const xs = days.length > 1 ? days : tests.map((t, i) => [hour(t.r.date), i]), every = Math.ceil(xs.length / (names ? 8 : 4));
  const label = s => { // sopra il giro più veloce tra le ultime prove del modello; sotto, se lì c'è già un altro modello
    const own = tests.map((t, i) => ({ ...t, i })).filter(t => t.s === s).slice(-6), top = own.reduce((a, b) => at(b).max > at(a).max ? b : a), x = X(top.i), v = at(top).mean;
    const low = v > max / 6 && tests.some((t, i) => t.s !== s && Math.abs(i - top.i) < 3 && at(t).mean > v && at(t).mean < v + max / 5);
    return `<span class="name ${!mine ? '' : s.id === mine ? 'mine' : 'other'} ${low ? 'low' : ''} ${x < 8 ? 'start' : x > 90 ? 'end' : ''}" style="left:${pct(x)};top:${pct(Y(low ? at(top).min : at(top).max))}"><b>${esc(s.label)}</b>${ENGINES[s.engine]}</span>`;
  };
  return `<div class="chart ${names ? 'tall' : ''}" ${names ? `style="min-width:${Math.max(760, n * 30)}px"` : ''}>${ticks.map(t => `<i class="grid" style="top:${pct(Y(t))}"></i><em class="y" style="top:${pct(Y(t))}">${num(t)}</em>`).join('')}
    ${xs.filter((_, i) => i % every === 0).map(([d, i]) => `<em class="x" style="left:${pct(X(i))}">${d}</em>`).join('')}
    ${[...lines.values()].map(l => `<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><path d="${l.map((t, j) => `${j ? 'L' : 'M'}${X(t.i).toFixed(2)} ${Y(at(t).mean).toFixed(2)}`).join(' ')}" stroke="${l[0].s.color}" ${mine && l[0].s.id !== mine ? 'opacity=".18"' : ''}/></svg>`).join('')}
    ${tests.map((t, i) => { const s = at(t), what = `${t.s.label} su ${ENGINES[t.s.engine]}, ${withDrafter(t.r)}, ${lower(seen(t.r))}: ${num(s.mean)} token al secondo, da ${num(s.min)} a ${num(s.max)}. Contesto ${size(t.r.context)}, ${watts(t.r)}, ${day(t.r.date)}`;
      return `<i class="range" style="left:${pct(X(i))};top:${pct(Y(s.max))};height:${pct(100 * (s.max - s.min) / max)}"></i><span class="at ${!mine ? '' : t.s.id === mine ? 'mine' : 'other'}" role="img" aria-label="${esc(what)}" title="${esc(what)}" style="left:${pct(X(i))};top:${pct(Y(s.mean))}">${mark(t.r, t.s.color, ring ? RING[t.s.engine] : t.s.color, t.r.vision)}</span>`; }).join('')}
    ${names ? [...new Set(tests.map(t => t.s))].map(label).join('') : ''}</div>`;
}
function shapes(tests) {
  const used = [...new Map(tests.map(t => [t.r.name, t.r])).values()].sort((a, b) => (a.drafter === 'off') - (b.drafter === 'off') || a.name.localeCompare(b.name));
  return `<div class="legend">${used.map(r => `<span>${mark(r, 'var(--edge)', 'var(--muted)')}${esc(r.name)}</span>`).join('')}${tests.some(t => t.r.vision) ? `<span>${mark(used[0], 'var(--edge)', 'var(--muted)', true)}punto al centro: visione accesa</span>` : ''}</div>`;
}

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

// ---------- prove nel tempo: tutti i modelli, tutti i motori ----------
let shownText = '', shownCtx = 0;
const hidden = new Set();
function timePanel(m) {
  const all = standings(S.history), every = all.flatMap(s => s.rows.filter(r => r.common).map(r => ({ s, r }))).sort((a, b) => a.r.date.localeCompare(b.r.date));
  if (!every.length) return '';
  const texts = Object.keys(every.at(-1).r.common), text = texts.includes(shownText) ? shownText : texts[0], contexts = [...new Set(every.map(t => t.r.context))].sort((a, b) => a - b), ctx = contexts.includes(shownCtx) ? shownCtx : 0;
  const tried = all.filter(s => s.rows.some(r => r.common)), tests = every.filter(t => t.r.common[text] && (!ctx || t.r.context === ctx) && !hidden.has(t.s.engine) && !hidden.has(t.s.id));
  const chip = (id, name, swatch) => `<label class="chip"><input type="checkbox" data-shown="${esc(id)}" data-k="shown:${esc(id)}" ${hidden.has(id) ? '' : 'checked'}>${swatch}${esc(name)}</label>`;
  return `<section class="panel wide" aria-label="Prove nel tempo"><div class="line"><h3>Prove nel tempo</h3>${ofModel(m)}${choice(texts.map(t => [t, t]), text, 'text', 'Testo di prova')}${contexts.length > 1 ? choice([[0, 'Tutti i contesti'], ...contexts.map(c => [c, size(c)])], ctx, 'ctx', 'Contesto') : `<span class="muted">Contesto ${size(contexts[0])}</span>`}</div>
    <div class="beside"><div class="filters"><div class="chips" role="group" aria-label="Motori da mostrare"><b>Motore</b>${Object.entries(ENGINES).filter(([k]) => tried.some(s => s.engine === k)).map(([k, t]) => chip(k, t, `<i class="ring" style="border-color:${RING[k]}"></i>`)).join('')}</div><b class="cap">Modelli</b>
      ${[...Map.groupBy(tried, s => s.family.toLowerCase()).values()].map(f => `<div class="chips" role="group" aria-label="Versioni di ${esc(f[0].family)}"><b>${esc(f[0].family)}</b>${f.map(s => chip(s.id, s.label, `<i class="swatch" style="background:${s.color}"></i>`)).join('')}</div>`).join('')}</div>
    <div class="plot">${tests.length ? `${shapes(tests)}<div class="scroll" tabindex="0" role="region" aria-label="Grafico delle prove nel tempo">${timeline(tests, text, { names: true, ring: true, mine: tests.some(t => t.s.id === idOf(m)) && idOf(m) })}</div>` : '<p>Nessuna prova con questi filtri.</p>'}</div></div>
    <p class="small muted">Token al secondo, dalla prova più vecchia alla più recente. La linea unisce le prove dello stesso modello con lo stesso drafter, la barretta grigia va dal giro più lento al più veloce. Contano solo le prove con i tre testi uguali per tutti.</p></section>`;
}

// ---------- la scheda del modello scelto, nel Cruscotto ----------
function scoreCard(m) {
  const all = standings(S.history), s = m.path && all.find(x => x.engine === m.engine && x.model === m.version), title = '<h3>Risposte e velocità misurate qui</h3>';
  if (!s) return `<section class="panel" aria-label="Risposte e velocità">${title}${noBench(m)}</section>`;
  const r = runOf(s, true) || runOf(s, false), [word, sign, tone] = grade(s.right), own = s.rows.filter(x => x.common), text = own.length && Object.keys(own.at(-1).common)[0], tests = own.filter(x => x.common[text]).map(x => ({ s, r: x }));
  const widest = Math.max(1, ...all.flatMap(x => x.rows).filter(x => x.common).flatMap(x => Object.values(x.common).map(v => v.mean))), can = m.fit.v !== 'no' && !m.needs_update;
  return `<section class="panel" aria-label="Risposte e velocità" style="--tone:${s.color}"><div>${title}<p class="small muted">${esc(s.label)}, ${ENGINES[s.engine]}${r ? `, ${esc(withDrafter(r))}, ${watts(r)}` : ''}</p></div>
    <div class="right"><b>${s.right ?? '?'}</b><div><p class="muted">risposte giuste su 12</p><p class="state ${tone}">${icon(sign)}<b>${word}</b></p></div></div>
    ${s.right == null ? (can ? `<div>${measureBtn(m, false, 'Misura le risposte…')}</div>` : '') : `<div><div class="twelve ${tone}" aria-hidden="true">${Array.from({ length: 12 }, (_, i) => `<i class="${i < s.right ? 'yes' : ''}"></i>`).join('')}</div><p class="small muted">${s.lo === s.hi ? 'uguale in ogni prova' : `da ${num(s.lo)} a ${num(s.hi)} secondo la prova`}</p></div>`}
    ${r ? `<div class="texts">${Object.entries(r.common).map(([t, v]) => `<div title="da ${num(v.min)} a ${num(v.max)}"><span>${esc(t)}</span><span class="bar"><i style="width:${pct(100 * v.mean / widest)}"></i></span><b>${num(v.mean)}</b></div>`).join('')}<p class="small muted">Token al secondo, contesto ${size(r.context)}, visione spenta</p></div>`
      : `<p class="muted">Velocità sui testi comuni da misurare.</p>${can && s.right != null ? `<div>${measureBtn(m, true, 'Misura la velocità…')}</div>` : ''}`}
    ${tests.length ? `<div><h4>Prove nel tempo, testo «${esc(lower(text))}»</h4>${timeline(tests, text, {})}${shapes(tests)}</div>` : ''}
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
  else if (d.text) shownText = d.text;
  else if (d.fast != null) fastest = !!d.fast;
  else if (d.common) { const i = d.common.indexOf('|'); return openTrial(d.common.slice(0, i), d.common.slice(i + 1), !!d.short); }
  else return;
  render();
});
document.addEventListener('change', ev => {
  const id = ev.target.dataset.shown;
  if (!id) return;
  ev.target.checked ? hidden.delete(id) : hidden.add(id);
  render();
});
document.addEventListener('toggle', ev => { if (ev.target.className === 'numbers') numbersOpen = ev.target.open; }, true);
