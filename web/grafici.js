'use strict';
// I grafici delle prove: risposte giuste e velocità di ogni modello, con e senza drafter, la scheda nel Cruscotto.
// RING è il colore del motore, TONES quello del modello (una tinta per famiglia, un tono per versione).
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
const choice = (list, on, attr, label, between = '') => `<div class="seg" role="group" aria-label="${label}">${list.map(([k, t, off]) => `<button data-${attr}="${esc(k)}" data-k="${attr}:${esc(k)}" aria-pressed="${String(k) === String(on)}"${off ? ' disabled' : ''}>${esc(t)}</button>`).join(between)}</div>`;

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
const useful = p => p.q >= ENOUGH - .5 && p.v >= FAST; // il segno è nella zona verde

// ---------- pezzi ----------
// [parola, icona, colore della barra]
const grade = n => n == null ? ['Risposte da misurare', '?', ''] : n >= 11 ? ['Affidabile', 'ok', 'ok'] : n >= 8 ? ['Qualche errore', 'limite', 'medio'] : ['Sbaglia troppo', 'no', 'no'];
const withDrafter = r => r.drafter === 'off' ? 'senza drafter' : r.name;
const watts = r => r.watt ? `${num(r.watt)} W` : 'watt da misurare';
const answers = s => s.right == null ? 'risposte da misurare' : `${s.right} su 12`;
const onDisk = s => S.engines[s.engine].models.find(x => x.version === s.model && x.path);
const measureBtn = (x, short, text) => `<button class="btn" data-common="${esc(x.engine)}|${esc(x.id)}" data-short="${short ? 1 : ''}" data-k="common:${esc(x.id)}">${text}</button>`;
// il modello scelto, scritto accanto al titolo
const idOf = m => `${m.engine}|${m.version}`;
const ofModel = m => { const s = standings(S.history).find(x => x.id === idOf(m)); return `<span class="of">${s ? `<i class="swatch" style="background:${s.color}"></i>` : ''}<b>${esc(m.name)}</b> <span class="muted">${ENGINES[m.engine]}</span></span>`; };

// ---------- precisione e velocità: un grafico solo, che si apre modello per modello ----------
// Basalt: segno pieno e riga continua. Strata: segno vuoto e riga tratteggiata. Così si distinguono anche senza i colori.
let shownLevel = 1, shownEngine = '', shownText = '', shownCtx = 0, tableOpen = false, resultsOpen = true; // testo vuoto: la media dei tre
const PAIRS = 'Con e senza drafter: precisione e velocità';
const solid = engine => engine === 'basalt';
const within = (rows, text, ctx) => rows.filter(r => r.common && (!text || r.common[text]) && (!ctx || r.context === ctx));
// un segno è la media di un gruppo di prove. tie: chi sta sulla stessa riga, key: chi ha lo stesso nome accanto
function pointOf(s, rows, text, more) {
  // una prova completa misura le risposte una volta per contesto e le copia sugli altri drafter: meglio quelle che la media del modello
  const got = rows.filter(r => r.quality?.right != null), own = got.filter(r => !r.copied), from = own.length ? own : got, at = rows.map(r => r.context).sort((a, b) => a - b), texts = [...new Set(rows.flatMap(r => Object.keys(r.common)))];
  return { s, r: rows.at(-1), n: rows.length, v: mean(rows.map(r => text ? r.common[text].mean : average(r))), by: Object.fromEntries(texts.map(t => [t, mean(rows.filter(r => r.common[t]).map(r => r.common[t].mean))])),
    soft: own.length ? '' : from.length ? 'copied' : 'rest', q: from.length ? mean(from.map(r => 12 * r.quality.right / r.quality.of)) : s.exact, // solo la velocità: valgono le risposte delle altre prove
    at: [...new Set([at[0], at.at(-1)])].map(size).join('-'), ...more };
}
// tutti i modelli: un segno per drafter, con la visione spenta. q manca se le risposte non sono mai state misurate
const overview = (m, text = '', ctx = 0) => standings(S.history).flatMap(s => [...Map.groupBy(within(s.rows, text, ctx).filter(r => !r.vision), r => r.drafter).values()]
  .map(rows => pointOf(s, rows, text, { tie: s.id, key: s.id, tag: calledAs(s), mine: s.id === idOf(m) })));
const duos = (...a) => overview(...a).filter(p => p.q != null);
const setup = r => `${r.name}, ${size(r.context)}${r.vision ? ', visione' : ''}`;
// solo questo: un segno per drafter, contesto e visione
const setups = (s, text, ctx) => [...Map.groupBy(within(s.rows, text, ctx), r => `${r.drafter}|${r.context}|${!!r.vision}`).entries()].map(([key, rows]) => pointOf(s, rows, text, { tie: key.slice(key.indexOf('|')), key, tag: setup(rows.at(-1)) }));
// ogni prova: il numero è quello della prova, e non cambia filtrando
const trialsOf = (s, text, ctx) => s.rows.filter(r => r.common).map((r, i) => ({ r, nth: i + 1 })).filter(x => within([x.r], text, ctx).length).map(({ r, nth }) => pointOf(s, [r], text, { tie: nth, key: nth, tag: String(nth), nth }));

const twelve = (n, tone) => `<div class="twelve ${tone}" aria-hidden="true">${Array.from({ length: 12 }, (_, i) => n > i && n < i + 1 ? `<i class="half" style="--part:${pct(100 * (n - i))}"></i>` : `<i class="${i < n ? 'yes' : ''}"></i>`).join('')}</div>`;
const ends = (a, b) => `<span class="ends"><span>${a}</span><span>${b}</span></span>`;
function resultTable(level, points, texts, s) {
  const deep = level > 1, list = [...points].sort((a, b) => level === 3 ? b.nth - a.nth : (b.q ?? -1) - (a.q ?? -1) || b.v - a.v), fastestEver = deep ? Math.max(...s.rows.filter(r => r.common).flatMap(r => Object.values(r.common).map(v => v.mean))) : 1;
  const step = 10 ** Math.floor(Math.log10(fastestEver)) / 2, top = Math.ceil(fastestEver / step) * step; // la stessa scala per i tre testi, e non cambia filtrando
  const right = p => p.q == null ? '<span class="muted">non misurate</span>' : `${deep ? `<div class="res ${p.soft ? 'soft' : ''}">${twelve(p.q, grade(Math.round(p.q))[2])}<b>${num(p.q)}</b></div>` : `<b>${num(p.q)}</b>`}${p.soft ? `<span class="small muted">${p.soft === 'copied' ? 'misurate con un altro drafter' : 'media delle altre prove'}</span>` : ''}`;
  const fast = v => v == null ? '<span class="muted">da misurare</span>' : deep ? `<div class="res"><span class="speed"><i style="width:${pct(100 * v / top)}"></i></span><b>${num(v)}</b></div>` : `<b>${num(v)}</b>`;
  const head = p => level === 1 ? [p.s.name, [ENGINES[p.s.engine], withDrafter(p.r), p.at, watts(p.r)]] : level === 2 ? [p.tag, [p.n === 1 ? '1 prova' : `${p.n} prove`]] : [day(p.r.date), [setup(p.r), watts(p.r)]];
  return `<details class="numbers ${deep ? 'bars' : ''}" data-deep="${deep ? 1 : ''}" ${(deep ? resultsOpen : tableOpen) ? 'open' : ''}><summary data-k="numbers">${deep ? 'Risultati' : 'Tutti i numeri'}</summary><div class="scroll" tabindex="0" role="region" aria-label="Tabella delle prove"><table><thead><tr><th scope="col">${['Modello', 'Impostazioni', 'Prova'][level - 1]}</th><th scope="col"><span>Risposte giuste</span>${deep ? ends(0, 12) : ''}</th>${texts.map(t => `<th scope="col"><span>${esc(t)}</span>${deep ? ends(0, `${num(top)} al secondo`) : ''}</th>`).join('')}</tr></thead>
    <tbody>${list.map(p => { const [name, more] = head(p); return `<tr><th scope="row">${p.nth ? `<b class="nth">${p.nth}</b>` : ''}<div>${esc(name)}<span class="small muted">${more.map(esc).join(', ')}</span></div></th><td>${right(p)}</td>${texts.map(t => `<td>${fast(p.by[t])}</td>`).join('')}</tr>`; }).join('')}</tbody></table></div></details>`;
}
function mapPanel(m) {
  const all = standings(S.history), s = all.find(x => x.id === idOf(m)), tried = s?.rows.filter(r => r.common) || [], level = tried.length ? shownLevel : 1;
  const every = all.flatMap(x => x.rows.filter(r => r.common)).sort((a, b) => a.date.localeCompare(b.date)), base = duos(m), good = [...new Set(base.filter(p => useful(p) && onDisk(p.s)).sort((a, b) => b.v - a.v).map(p => p.s))];
  const mine = Object.values(S.engines).flatMap(e => e.models).filter(x => x.path && x.fit.v !== 'no' && !x.needs_update);
  const todo = mine.map(x => ({ x, s: all.find(s => s.engine === x.engine && s.model === x.version) })).filter(({ s }) => !s || s.right == null || !runOf(s, true) && !runOf(s, false));
  const asks = todo.map(({ x, s }) => {
    const r = s && (runOf(s, true) || runOf(s, false)), known = s?.right != null;
    return `<div class="line"><p><b>${esc(s?.label || x.name)}</b> <span class="muted">su ${ENGINES[x.engine]}, fuori dal grafico: ${r ? `${num(Math.round(average(r)))} token al secondo, risposte da misurare` : known ? `${answers(s)}, velocità sui testi comuni da misurare` : s ? 'provato, ma risposte e velocità sui testi comuni da misurare' : 'mai provato'}.</span></p>${measureBtn(x, known, r ? 'Misura le risposte…' : known ? 'Misura la velocità…' : 'Prova…')}</div>`;
  }).join('');
  const own = base.filter(p => p.mine), off = own.find(p => p.r.drafter === 'off'), best = own.filter(p => p !== off).sort((a, b) => b.v - a.v)[0], tps = p => num(p.v < 20 ? p.v : Math.round(p.v));
  const hit = own.length ? `<p class="hit">${pill(s.engine)}<b>${esc(calledAs(s))}</b> <span>${s.right} risposte giuste su 12, ${off && best ? `da ${tps(off)} token al secondo senza drafter a ${tps(best)} con ${esc(best.r.name)}` : `${tps(off || best)} token al secondo`}</span></p>`
    : `<p class="hit">${icon('?')}<span><b>${esc(m.name)}</b> <span>${m.past ? 'non è nel grafico: le sue prove non hanno risposte o velocità sui testi comuni.' : tried.length && s.right != null ? 'è stato provato solo con la visione accesa: lo trovi in «Solo questo».' : tried.length ? 'non è ancora nel grafico: mancano le risposte.' : m.path ? 'non è ancora nel grafico: va provato.' : 'non è ancora nel grafico: va scaricato e provato.'}</span></span>${mine.includes(m) ? `<button class="btn" data-trial="${esc(m.id)}" data-k="hit:trial">Prova…</button>` : ''}</p>`;
  const title = `<div class="line"><h3>Precisione e velocità</h3><p class="useful">${good.length ? `Da usare: <b>${good.map(x => esc(x.label)).join(', ')}</b>` : base.length ? 'Nessun modello è ancora nella zona giusta' : ''}</p></div>${hit}`;
  if (!every.length) return `<section class="panel wide" aria-label="Precisione e velocità">${title}<p class="muted">Ancora niente da mostrare: una prova completa misura risposte e velocità.</p>${asks}</section>`;
  const texts = Object.keys(every.at(-1).common), text = texts.includes(shownText) ? shownText : '', contexts = [...new Set((level > 1 ? tried : every.filter(r => !r.vision)).map(r => r.context))].sort((a, b) => a - b), ctx = contexts.includes(shownCtx) ? shownCtx : 0;
  const both = level === 1 && new Set(base.map(p => p.s.engine)).size > 1, engine = both ? shownEngine : '';
  const rows = level === 1 ? overview(m, text, ctx).filter(p => !engine || p.s.engine === engine) : (level === 2 ? setups : trialsOf)(s, text, ctx), points = rows.filter(p => p.q != null);
  const out = level > 1 ? [] : all.filter(x => x.right == null && x.rows.some(r => r.common) && !todo.some(t => t.s === x));
  const pick = (label, buttons) => `<div><span aria-hidden="true">${label}</span>${buttons}</div>`;
  return `<section class="panel wide level${level}" aria-label="Precisione e velocità"${s ? ` style="--tone:${s.color}"` : ''}>${title}
    <div class="drill">${pick('Dettaglio', choice([[1, 'Tutti i modelli'], [2, 'Solo questo', !tried.length], [3, 'Ogni prova', !tried.length]], level, 'level', 'Dettaglio', '<i aria-hidden="true">›</i>'))}
      ${both ? pick('Motore', choice([['', 'Tutti'], ...Object.entries(ENGINES)], engine, 'only', 'Motore')) : ''}${pick('Testo', choice([['', 'Media'], ...texts.map(t => [t, t])], text, 'text', 'Testo di prova'))}
      ${contexts.length ? pick('Contesto', contexts.length > 1 ? choice([[0, 'Tutti'], ...contexts.map(c => [c, size(c)])], ctx, 'ctx', 'Contesto') : `<b>${size(contexts[0])}</b>`) : ''}</div>
    ${points.length ? `${duoLegend(points)}<div class="scroll" tabindex="0" role="region" aria-label="Grafico di precisione e velocità">${duoChart(points, false, level === 1)}</div>` : rows.length ? '' : '<p>Nessuna prova con questi filtri.</p>'}
    ${level > 1 && s.right == null ? '<p class="muted">Il grafico arriva con la prima prova completa: le risposte di questo modello non sono mai state misurate.</p>' : ''}
    <p class="small muted"><span>${['La riga unisce le prove dello stesso modello, con e senza drafter e con la visione spenta. Clicca un segno per vedere solo quel modello.', 'Un segno per ogni combinazione di drafter, contesto e visione. La riga unisce le prove con lo stesso contesto e la stessa visione.', 'Un segno per ogni prova: il numero è lo stesso della tabella. Chi non ha risposte proprie usa quelle misurate con un altro drafter o la media del modello.'][level - 1]}</span> <span>I segni troppo vicini sono un po' distanziati in verticale.</span> <span>Con 12 domande, una risposta in più o in meno può essere un caso.</span></p>
    ${out.length ? `<p class="small muted"><span>Fuori dal grafico, perché le risposte non sono mai state misurate:</span> <b>${out.map(x => esc(calledAs(x))).join(', ')}</b></p>` : ''}${level === 1 ? asks : ''}
    ${rows.length ? resultTable(level, rows, texts, s) : ''}</section>`;
}
// «GSQ-RCO-IQ3_S» da solo può essere di più famiglie, e qui il colore dice il motore
const calledAs = s => { const first = s.family.split(' ')[0]; return s.label.toLowerCase().startsWith(first.toLowerCase()) ? s.label : `${first} ${s.label}`; };
function duoChart(points, mini, opens) { // opens: un clic su un segno apre il suo modello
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
  const ties = [...Map.groupBy(all, p => p.tie).values()].filter(l => l.length > 1).map(l => l.sort((a, b) => a.v - b.v)).sort((a, b) => a[0].mine - b[0].mine);
  const taken = [...all.map(p => ({ x: p.x, y: p.y, w: p.mine ? 36 : 22, h: p.mine ? 36 : 22 })), { x: W - 190, y: 20, w: 380, h: 28 }];
  const SPOTS = [[0, -1], [0, 1], [0, -1.7], [0, 1.7], [.55, -1], [-.55, -1], [.55, 1], [-.55, 1], [.75, -1], [1, -1], [-.75, -1], [-1, -1], [0, -2.5], [0, 2.5], [.6, 1.8], [-.6, 1.8], [.62, 0], [-.62, 0], [.7, -1.8], [-.7, -1.8], [0, 3.3], [-.8, 2.6], [.8, 2.6], [-.6, 3.6], [.6, 3.6], [-.4, 4.6], [0, 5.5]];
  const tag = (p, w, h, html) => { // il primo posto libero attorno al segno
    for (const [dx, dy] of SPOTS) {
      const x = Math.min(W - w / 2 - 4, Math.max(w / 2 + 4, p.x + dx * w)), y = p.y + dy * (h / 2 + (p.mine ? 21 : 13));
      if (y < h / 2 || y > H - h / 2 || taken.some(b => Math.abs(b.x - x) < (b.w + w) / 2 + 4 && Math.abs(b.y - y) < (b.h + h) / 2 + 1)) continue;
      taken.push({ x, y, w, h });
      return `<span class="who ${p.mine ? 'mine' : ''}" aria-hidden="true" style="left:calc(${pct(100 * p.x / W)} + ${(x - p.x).toFixed(0)}px);top:${y.toFixed(1)}px;max-width:${w}px">${html}</span>`;
    }
    return ''; // shortcut: senza posto il nome si legge passando sul segno; spostare i nomi fuori dal grafico se i modelli provati superano una ventina
  };
  const names = mini ? '' : [...all.filter(p => p.mine).map(p => tag(p, 190, 46, `<b><span>${esc(p.r.name)}</span>, ${p.at}</b>${num(p.q)} su 12, ${num(Math.round(p.v))} al secondo`)),
    ...[...Map.groupBy(all.filter(p => !p.mine), p => p.key).values()].map(l => l.reduce((a, b) => b.v > a.v ? b : a)).map(p => tag(p, Math.min(230, 7.8 * p.tag.length + (p.nth ? 6 : 22)), 18, `${p.nth ? '' : `<i style="background:${RING[p.s.engine]}"></i>`}${esc(p.tag)}`))].join('');
  const what = p => `${calledAs(p.s)} su ${ENGINES[p.s.engine]}, ${withDrafter(p.r)}${p.r.vision ? ', visione accesa' : ''}, contesto ${p.at}: ${num(p.q)} risposte giuste su 12, ${num(p.v)} token al secondo${p.soft ? p.soft === 'copied' ? ', risposte misurate con un altro drafter' : ', risposte misurate in altre prove del modello' : ''}. Prove: ${p.n}, l'ultima il ${day(p.r.date)}`;
  const known = opens ? new Map(benched().map(x => [idOf(x), x.id])) : new Map(), kind = p => known.has(p.s.id) ? 'button' : 'span';
  return `<div class="field duo ${mini ? 'mini' : ''}" style="height:${H.toFixed(1)}px;--x:${pct(100 * FAST / max)};--y:${Y(ENOUGH - .5).toFixed(1)}px"><div class="zone">${mini ? '' : `<b><svg viewBox="0 0 16 16" aria-hidden="true"><path d="${VERDICT.ok[1]}"/></svg>Zona giusta: almeno ${ENOUGH} su 12 e ${FAST} token al secondo</b>`}</div>
    ${Array.from({ length: rows + 1 }, (_, i) => base + i).filter(n => n % 2 === 0 || (!mini && lane > 20)).map(n => `<i class="grid" style="top:${Y(n).toFixed(1)}px"></i><em class="y" style="top:${Y(n).toFixed(1)}px">${n === 12 && !mini ? '12 su 12' : n}</em>`).join('')}
    ${ticks.map(n => `<em class="x" style="left:${pct(100 * n / max)}">${num(n)}</em>`).join('')}<em class="unit">token al secondo</em>
    <svg class="ties" viewBox="0 0 ${W} ${H.toFixed(1)}" preserveAspectRatio="none" aria-hidden="true">${ties.map(l => `<polyline class="${l[0].mine ? 'mine' : ''}" points="${l.map(p => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ')}" stroke="${RING[l[0].s.engine]}" ${solid(l[0].s.engine) ? '' : `stroke-dasharray="${l[0].mine ? '11 9' : '6 6'}"`}/>`).join('')}</svg>
    ${all.map(p => `<${kind(p)} class="dot ${p.mine ? 'mine' : ''}${solid(p.s.engine) ? '' : ' hollow'}" data-into="${known.has(p.s.id) ? esc(`${p.s.engine}|${known.get(p.s.id)}`) : ''}" data-k="${known.has(p.s.id) ? esc(`into:${p.s.id}|${p.r.drafter}`) : ''}" ${kind(p) === 'span' ? 'role="img"' : ''} aria-label="${esc(what(p))}" title="${esc(what(p))}" style="left:${pct(100 * p.x / W)};top:${p.y.toFixed(1)}px">${mark(p.r, solid(p.s.engine) ? RING[p.s.engine] : 'var(--bg)', RING[p.s.engine], p.r.vision)}</${kind(p)}>`).join('')}${names}</div>`;
}
function duoLegend(points) {
  const used = [...new Map(points.map(p => [p.r.name, p.r])).values()].sort((a, b) => (a.drafter === 'off') - (b.drafter === 'off') || a.name.localeCompare(b.name));
  return `<div class="legend">${Object.entries(ENGINES).filter(([k]) => points.some(p => p.s.engine === k)).map(([k, t]) => `<span class="motor" style="--h:${RING[k]}"><svg viewBox="0 0 46 16" aria-hidden="true"><path d="M2 8h42" ${solid(k) ? '' : 'class="dash"'}/><circle cx="23" cy="8" r="6" fill="${solid(k) ? 'var(--h)' : 'var(--bg)'}"/></svg>${t}</span>`).join('')}
    ${used.map(r => `<span>${mark(r, 'var(--edge)', 'var(--muted)')}${esc(r.name)}</span>`).join('')}${points.some(p => p.r.vision) ? `<span>${mark(used[0], 'var(--edge)', 'var(--muted)', true)}punto al centro: visione accesa</span>` : ''}</div>`;
}

// ---------- la scheda del modello scelto, nel Cruscotto ----------
function scoreCard(m) {
  const all = standings(S.history), s = m.path && all.find(x => x.engine === m.engine && x.model === m.version), title = '<h3>Risposte e velocità misurate qui</h3>';
  if (!s) return `<section class="panel" aria-label="Risposte e velocità">${title}${noBench(m)}</section>`;
  const r = runOf(s, true) || runOf(s, false), [word, sign, tone] = grade(s.right), points = duos(m);
  const widest = Math.max(1, ...all.flatMap(x => x.rows).filter(x => x.common).flatMap(x => Object.values(x.common).map(v => v.mean))), can = m.fit.v !== 'no' && !m.needs_update;
  return `<section class="panel" aria-label="Risposte e velocità" style="--tone:${s.color}"><div>${title}<p class="small muted">${esc(s.label)}, ${ENGINES[s.engine]}${r ? `, ${esc(withDrafter(r))}, ${watts(r)}` : ''}</p></div>
    <div class="right"><b>${s.right ?? '?'}</b><div><p class="muted">risposte giuste su 12</p><p class="state ${tone}">${icon(sign)}<b>${word}</b></p></div></div>
    ${s.right == null ? (can ? `<div>${measureBtn(m, false, 'Misura le risposte…')}</div>` : '') : `<div>${twelve(s.right, tone)}<p class="small muted">${s.lo === s.hi ? 'uguale in ogni prova' : `da ${num(s.lo)} a ${num(s.hi)} secondo la prova`}</p></div>`}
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
  else if (d.level) shownLevel = +d.level;
  else if (d.only != null) shownEngine = d.only;
  else if (d.into) { shownLevel = 2; const i = d.into.indexOf('|'); return go({ engine: d.into.slice(0, i), id: d.into.slice(i + 1) }); }
  else if (d.common) { const i = d.common.indexOf('|'); return openTrial(d.common.slice(0, i), d.common.slice(i + 1), !!d.short); }
  else return;
  render();
});
document.addEventListener('toggle', ev => { const el = ev.target; if (el.matches?.('.numbers')) el.dataset.deep ? resultsOpen = el.open : tableOpen = el.open; }, true);
