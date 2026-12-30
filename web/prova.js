'use strict';
// La prova: cosa misurare, tempo stimato, e il confronto tra le combinazioni già misurate.
let T = null, trials = [], shownTest = '', shownVision = false, trialLate = false;

const size = n => n % 1024 ? num(n / 1000) + ' mila' : n >= 1048576 ? `${n / 1048576}M` : `${n / 1024}K`;
const lasts = min => min < 60 ? `circa ${min} ${min === 1 ? 'minuto' : 'minuti'}` : `circa ${Math.floor(min / 60)} h${min % 60 ? ` ${min % 60} min` : ''}`;
const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const lower = t => t[0].toLowerCase() + t.slice(1);

// ---------- cosa provo ----------
// T = { short, on: modelli scelti, offers: cosa accetta ognuno, pick: { drafters: nomi, contexts, visions }, touched }
const keyOf = m => `${m.engine}|${m.id}`;
const triable = () => Object.values(S.engines).flatMap(e => e.models).filter(x => x.path && x.fit.v !== 'no' && !x.needs_update);
const named = d => d.name;
function preset(engine, c) {
  const free = c.contexts.filter(x => !x.no);
  // per il confronto: tutti i drafter, e lo stesso contesto per ogni modello
  if (T.short) return { drafters: c.drafters.map(named), contexts: [(free.find(x => x.tokens === 131072) || free.at(-1)).tokens], visions: [false] };
  const wide = free.filter(x => x.gib != null && [32768, 131072, 262144].includes(x.tokens));
  const own = free.find(x => x.current) || free.find(x => x.default) || free[0], mine = engine === 'basalt' && wide.length ? wide : [own];
  return { drafters: c.drafters.filter(d => d.default || d.current || d.id === 'off').map(named), contexts: mine.filter(Boolean).map(x => x.tokens), visions: [false] };
}
function onlyDefaults(c) {
  const free = c.contexts.filter(x => !x.no);
  return { drafters: [(c.drafters.find(d => d.default) || c.drafters[0]).name], contexts: [(free.find(x => x.default) || free.find(x => x.current) || free[0]).tokens], visions: [false] };
}
// le scelte iniziali seguono i modelli, finché non tocchi un drafter o un contesto
function choose() {
  const keys = [...T.on], ready = keys.map(k => T.offers[k]).filter(Boolean);
  if (T.touched && T.pick || !ready.length) return;
  T.pick = keys.length === 1 ? preset(keys[0].split('|')[0], ready[0]) : { drafters: [...new Set(ready.flatMap(c => c.drafters.filter(d => d.id !== 'off').map(named)))], contexts: [131072], visions: [false] };
}
// cosa si prova di un modello: solo ciò che ha. Chi ha una scelta sola prova quella, se i modelli sono più d'uno
function runsOf(key) {
  const c = T.offers[key], p = T.pick;
  if (!c || !p) return null;
  const drafters = c.drafters.filter(d => p.drafters.includes(d.name) || (T.on.size > 1 && c.drafters.length === 1));
  const contexts = c.contexts.filter(x => !x.no && p.contexts.includes(x.tokens)), visions = T.short ? [false] : c.vision.filter(v => p.visions.includes(v));
  const n = drafters.length * contexts.length * visions.length;
  return { drafters, contexts: contexts.map(x => x.tokens), visions, n, minutes: n * (T.short ? c.quick : c.minutes) };
}
function openTrial(engine, id, short = false) {
  const t = T = { short, on: new Set([`${engine}|${id}`]), offers: {}, errors: {}, touched: false };
  if (!$('trial').open) $('trial').showModal();
  renderTrial();
  return Promise.all(triable().map(async m => {
    const k = keyOf(m);
    try { t.offers[k] = await api(`choices?engine=${m.engine}&id=${encodeURIComponent(m.id)}`); } catch (e) { t.errors[k] = e.message; t.on.delete(k); }
    if (T === t) { choose(); renderTrial(); }
  }));
}

function renderTrial() {
  if (!T || !$('trial').open) return;
  if (trialLate = pressed) return;
  const all = triable(), on = all.filter(m => T.on.has(keyOf(m))), many = on.length > 1, p = T.pick, runs = on.map(m => [m, runsOf(keyOf(m))]);
  const waiting = runs.some(([, r]) => !r), c = !many && on.length && T.offers[keyOf(on[0])], engine = on[0]?.engine;
  const offers = on.map(m => T.offers[keyOf(m)]).filter(Boolean), active = document.activeElement?.dataset?.k;
  const tag = x => many ? '' : x.default && x.current ? 'default, in uso' : x.default ? (engine === 'strata' && x.name ? 'scelto da Strata' : 'default') : x.current ? (engine === 'strata' ? 'il tuo profilo' : 'in uso') : '';
  const tile = (kind, value, on, no, name, mark, text) => `<label class="opt ${no ? 'no' : ''}"><input type="checkbox" data-kind="${kind}" value="${esc(value)}" data-k="t:${kind}:${esc(value)}" ${on ? 'checked' : ''} ${no ? 'disabled' : ''}>
    <span><b>${esc(name)}</b> ${mark ? `<span class="def small">${mark}</span>` : ''}<span class="small muted">${esc(text)}</span></span></label>`;
  const some = n => `${n} dei ${on.length} modelli scelti`, minutes = m => { const o = T.offers[keyOf(m)]; return T.errors[keyOf(m)] ? `Scelte non lette: ${T.errors[keyOf(m)]}` : o ? `${m.fit.v === 'lento' ? "Lento: legge dall'SSD · " : ''}${lasts(T.short ? o.quick : o.minutes)} per combinazione` : 'Leggo cosa accetta il modello…'; };
  const body = () => {
    const drafters = [...new Map(offers.flatMap(o => o.drafters).map(d => [d.name, d])).values()].sort((a, b) => (a.id === 'off') - (b.id === 'off'));
    const contexts = [...new Map(offers.flatMap(o => o.contexts).sort((a, b) => !!b.no - !!a.no).map(x => [x.tokens, x])).values()].sort((a, b) => a.tokens - b.tokens); // se un modello lo accetta si può scegliere
    const has = f => offers.filter(f).length, eyes = has(o => o.vision.length > 1);
    return `<section class="box"><h3>Drafter</h3><p class="muted">Propone parole in anticipo e il modello le conferma: cambia la velocità, non le risposte. ${many ? 'Ogni modello prova solo quelli che ha.' : ''}</p>
        <div class="opts">${drafters.map(d => tile('drafters', d.name, p.drafters.includes(d.name), false, d.name, tag(d), many ? some(has(o => o.drafters.some(x => x.name === d.name))) : d.text)).join('')}</div></section>
      <section class="box"><h3>Contesto</h3><p class="muted">${many ? 'Lo stesso per tutti, così il confronto è alla pari.' : 'Più contesto riservato, meno scheda libera per il modello. I GiB sono quelli della cache piena, stimati.'}</p>
        <div class="opts small-ones">${contexts.map(x => tile('contexts', x.tokens, p.contexts.includes(x.tokens), x.no, size(x.tokens), tag(x), x.no || (many ? some(has(o => o.contexts.some(y => y.tokens === x.tokens && !y.no))) : x.gib == null ? 'scheda: da misurare' : `circa ${num(x.gib)} GiB di scheda`))).join('')}</div></section>
      ${T.short ? '' : `<section class="box line"><h3>Visione</h3>${eyes ? [[false, 'Spenta'], [true, 'Accesa, con prova immagini']].map(([v, t]) => `<label class="check"><input type="checkbox" data-kind="visions" value="${v}" data-k="t:visions:${v}" ${p.visions.includes(v) ? 'checked' : ''}>${t}</label>`).join('') + (many ? `<p class="muted">La hanno ${some(eyes)}.</p>` : '') : `<p class="muted">${many ? 'Questi modelli leggono solo testo.' : 'Questo modello legge solo testo.'}</p>`}</section>`}`;
  };
  const n = runs.reduce((a, [, r]) => a + (r?.n || 0), 0), min = runs.reduce((a, [, r]) => a + (r?.minutes || 0), 0), go = runs.filter(([, r]) => r?.n).length;
  const recap = many && !waiting ? `<div class="recap">${runs.map(([m, r]) => `<div><span><b>${esc(m.name)}</b> <span class="muted">${ENGINES[m.engine]} · ${r.n ? r.drafters.map(d => esc(lower(d.name) === 'senza drafter' ? 'senza drafter' : d.name)).join(', ') : !r.drafters.length ? 'nessuno dei drafter scelti' : !r.contexts.length ? 'nessuno dei contesti scelti' : 'legge solo testo'}</span></span><b>${r.n ? count(r.n, 'combinazione', 'combinazioni') : 'non si prova'}</b><span class="muted">${r.n ? lasts(r.minutes) : ''}</span></div>`).join('')}</div>` : '';
  const error = Object.values(T.errors)[0], short = offers.length === 1 && on.length === 1 ? lasts(T.short ? c.quick : c.minutes) : '';
  $('trial').innerHTML = `<div class="head"><div><h2 id="trial-title">Cosa provo</h2><p class="muted">Ogni combinazione fa 3 giri di velocità. La qualità si controlla con domande a risposta nota. I modelli si provano uno alla volta.</p></div></div>
    <section class="box"><div class="line"><h3>Modelli</h3><p class="muted">${on.length === 1 ? `1 scelto su ${all.length} scaricati` : `${on.length} scelti su ${all.length} scaricati`}</p>${on.length < all.length ? '<button class="link" id="trial-all" data-k="trial-all">Scegli tutti</button>' : ''}</div>
      <div class="opts models">${all.map(m => tile('on', keyOf(m), T.on.has(keyOf(m)), !!T.errors[keyOf(m)], m.name, '', all.some(x => x !== m && x.engine === m.engine && x.name === m.name) ? `${m.version} · ${minutes(m)}` : minutes(m)).replace('</b> ', `</b> ${pill(m.engine)}`)).join('')}</div></section>
    <section class="box line"><h3>Cosa misura</h3><div class="seg" role="group" aria-label="Cosa misura">${[['', 'Prova completa'], [1, 'Solo confronto tra modelli']].map(([k, t]) => `<button data-short="${k}" data-k="short:${k}" aria-pressed="${!!k === T.short}">${t}</button>`).join('')}</div>
      <p class="muted">${T.short ? 'Solo i tre testi uguali per tutti i modelli' : 'Velocità, qualità e i tre testi del confronto'}${short && `, ${short} per combinazione`}.</p></section>
    ${error && !on.length ? `<p role="alert">Scelte non lette: ${esc(error)}</p>` : !on.length ? '' : p && offers.length ? body() : '<p class="muted">Leggo cosa accetta il modello…</p>'}
    <section class="box sum">${recap}<div class="line"><div><p class="total" role="status">${n ? `${count(n, 'combinazione', 'combinazioni')}, ${lasts(min)}` : !on.length ? 'Scegli almeno un modello' : waiting ? 'Leggo cosa accetta il modello…' : 'Scegli almeno un drafter, un contesto e uno stato della visione'}</p>
      <p class="muted">${n ? "Quando parte si apre il Banco prova con l'avanzamento. Ogni combinazione finita resta salvata: se annulli, tieni le altre." : 'La prova esegue tutte le combinazioni di queste scelte.'}</p></div>
      <span class="actions"><button class="btn" id="trial-no" data-k="trial-no">Chiudi</button>${many || !c ? '' : '<button class="btn" id="trial-def" data-k="trial-def">Solo i default</button>'}<button class="btn main" id="trial-go" data-k="trial-go" ${n && !waiting ? '' : 'disabled'}>${go > 1 ? `Prova ${go} modelli` : 'Avvia la prova'}</button></span></div></section>`;
  [...$('trial').querySelectorAll('[data-k]')].find(x => x.dataset.k === active)?.focus({ preventScroll: true });
}
$('trial').addEventListener('close', () => { T = null; });
$('trial').addEventListener('change', ev => {
  const t = ev.target, kind = t.dataset.kind;
  if (kind === 'on') { t.checked ? T.on.add(t.value) : T.on.delete(t.value); choose(); return renderTrial(); }
  const list = T.pick[kind], v = kind === 'drafters' ? t.value : JSON.parse(t.value);
  T.pick[kind] = t.checked ? [...list, v] : list.filter(x => x !== v);
  T.touched = true;
  renderTrial();
});
$('trial').addEventListener('click', ev => {
  const b = ev.target.closest('button');
  if (!b || !T) return;
  if (b.id === 'trial-no') $('trial').close();
  else if (b.id === 'trial-all') { for (const m of triable()) if (!T.errors[keyOf(m)]) T.on.add(keyOf(m)); choose(); renderTrial(); }
  else if (b.dataset.short != null) { T.short = !!b.dataset.short; T.touched = false; choose(); renderTrial(); }
  else if (b.id === 'trial-def') { T.pick = onlyDefaults(T.offers[[...T.on][0]]); T.touched = true; renderTrial(); }
  else if (b.id === 'trial-go') startTrial();
});
async function startTrial() {
  const models = triable().filter(m => T.on.has(keyOf(m))).map(m => [m, runsOf(keyOf(m))]).filter(([, r]) => r?.n)
    .map(([m, r]) => ({ engine: m.engine, id: m.id, drafters: r.drafters.map(d => d.id), contexts: r.contexts, visions: r.visions })), { short } = T, { engine, id } = models.find(m => m.engine === sel.engine && m.id === sel.id) || models[0]; // la pagina resta sul modello scelto, se e' tra questi
  $('trial').close();
  if (await act('bench', engine, id, { models, short })) { go({ engine, id, view: 'banco' }); scrollTo(0, 0); }
}

// ---------- avanzamento ----------
const ENDED = { ok: 1, no: 1, skip: 1 }, clock = s => new Date(s * 1000).toLocaleTimeString(LOCALE, { hour: '2-digit', minute: '2-digit' });
// quanto manca: i minuti stimati delle combinazioni non finite. shortcut: la stima non si corregge durante la prova
function advance(plan, now) {
  const each = plan.runs.flatMap((r, i) => r.combos.map(c => ({ ...c, run: i, minutes: r.minutes }))), total = each.reduce((a, c) => a + c.minutes, 0), begun = plan.begun ? (now - plan.begun) / 60 : 0;
  const share = c => ENDED[c.state] ? 1 : c.state === 'run' ? Math.min(.95, begun / c.minutes) : 0, left = each.reduce((a, c) => a + c.minutes * (1 - share(c)), 0);
  return { each, share, pct: Math.floor(100 * (total - left) / total), end: now + 60 * left, at: each.findIndex(c => c.state === 'run') };
}
const stateSign = s => sign({ ok: 'ok', no: 'warn', run: 'busy' }[s] || 'wait');
function planPanel(j) {
  const { runs, phases } = j.plan, a = advance(j.plan, Date.now() / 1000), now = a.each[a.at], run = now && runs[now.run];
  const said = c => c.state === 'ok' ? `<b>${num(c.speed)}</b> token/s · ${c.right == null ? 'risposte non misurate' : `${c.right} su 12`}` : { run: 'in corso', no: 'non riuscita', skip: 'non provata' }[c.state] || 'in attesa';
  const whole = r => r.combos.some(c => c.state === 'run') ? 'run' : r.combos.every(c => c.state === 'skip') ? 'skip' : r.combos.every(c => ENDED[c.state]) ? (r.combos.some(c => c.state === 'ok') ? 'ok' : 'no') : r.combos.some(c => ENDED[c.state]) ? 'run' : 'wait';
  return `<div class="allbar"><span class="cells" role="img" aria-label="Avanzamento: ${a.pct}%">${a.each.map(c => `<i class="${c.state}" style="--p:${pct(Math.round(100 * a.share(c)))}"></i>`).join('')}</span><b>${a.pct}%</b></div>
    <div class="twoc ${run ? '' : 'one'}"><div class="queue" role="group" aria-label="Modelli da provare">${runs.map(r => { const w = whole(r); return `<div class="q ${w}"><div class="qh">${stateSign(w)}<b>${esc(r.name)}</b>${pill(r.engine)}</div>
      ${r.combos.map(c => `<div class="qc"><span>${stateSign(c.state)}<span>${esc(c.label)}</span></span><span class="${c.state === 'ok' ? '' : 'muted'}">${said(c)}</span></div>${c.why ? `<p class="small muted why2">${esc(c.why)}</p>` : ''}`).join('')}</div>`; }).join('')}</div>
    ${run ? `<div class="nowbox"><p class="muted">Adesso</p><h3>${esc(run.name)}</h3><p><span>${ENGINES[run.engine]}</span>, <span>${esc(now.label)}</span></p><ol class="phases">${phases.map(f => `<li>${stateSign(f.state)}<span><b>${esc(f.name)}</b><span class="small muted">${f.state === 'ok' ? 'fatto' : f.state === 'run' ? esc(f.text || 'in corso') : 'in attesa'}</span></span></li>`).join('')}</ol></div>` : ''}</div>`;
}
const trialHead = (j, a) => a.at < 0 ? 'Preparo la prova' : `Combinazione ${a.at + 1} di ${a.each.length}. Partita alle ${clock(j.plan.started)}, finisce verso le ${clock(a.end)}.`;
let skipping = ''; // il modello di cui è già stato chiesto il salto
function paintPlan(j) { // nel Banco prova, al posto della riga e della barra del lavoro
  const show = !!j?.plan && sel.view === 'banco', a = show && advance(j.plan, Date.now() / 1000), run = show && j.running && a.at >= 0 ? a.each[a.at].run : -1;
  $('job').classList.toggle('prog', show);
  $('job-title').hidden = $('job-plan').hidden = !show;
  const skip = $('job-skip');
  skip.hidden = run < 0 || j.plan.runs.length < 2;
  skip.dataset.run = run;
  skip.disabled = skipping === `${j?.plan?.started}|${run}`;
  if (!show) return;
  $('job-title').textContent = j.running ? 'Prova in corso' : j.error === 'annullato' ? 'Prova annullata' : j.error ? 'Prova non riuscita' : 'Prova finita';
  $('job-text').textContent = j.running ? trialHead(j, a) : j.error && j.error !== 'annullato' ? j.error : j.text;
  $('job-bar').hidden = true;
  put($('job-plan'), planPanel(j));
}
$('job-skip').addEventListener('click', async ev => {
  const run = +ev.currentTarget.dataset.run;
  skipping = `${live.job.plan.started}|${run}`;
  paintLive();
  try { await api('skip', { run }); } catch (e) { skipping = ''; warning = `Non riuscito: ${e.message}`; paintLive(); }
});

// ---------- risultati ----------
async function loadTrials() {
  const { engine, id } = sel, m = current();
  const got = m?.path || m && sel.view === 'banco' ? await api(`results?engine=${engine}&id=${encodeURIComponent(id)}`).then(r => r.visions, () => []) : [];
  if (engine === sel.engine && id === sel.id) trials = got;
}
const combo = c => `${esc(c.name)} con ${size(c.context)}`;
function verdict(r, test) {
  const b = r.best, cell = (d, c) => r.cells[`${d}|${c}`];
  if (b) {
    const off = b.drafter !== 'off' && cell('off', b.context), wide = r.contexts.filter(c => c > b.context).map(c => cell(b.drafter, c)).filter(Boolean).pop();
    const even = r.even.length ? `Con ${r.even.map(size).join(' e ')} va alla pari: con ${size(b.context)} puoi usare testi più lunghi.` : '';
    return [`Per «${esc(lower(test))}» conviene ${combo(b)}`, `${num(b.mean)} token al secondo${off ? `, ${num(b.mean / off.mean)} volte la velocità senza drafter` : ''}. ${wide ? `Con ${size(wide.context)} scendi a ${num(wide.mean)}, ma puoi usare testi più lunghi.` : even}`];
  }
  if (r.tie.length) return ['Nessuna combinazione è chiaramente più veloce', `${r.tie.map(combo).join(', ')}: i giri si sovrappongono, quindi la differenza può essere un caso.`];
  return ['Serve almeno un\'altra combinazione per confrontare', 'Aggiungi un drafter o un contesto con «Prova…».'];
}
function resultPanel(m) {
  if (!trials.length) return '';
  const v = trials.find(x => x.vision === shownVision) || trials[0], names = Object.keys(v.tests), test = names.includes(shownTest) ? shownTest : names[0], r = v.tests[test];
  const max = Math.max(...Object.values(r.cells).map(c => c.max)), [title, why] = verdict(r, test), used = measures(m);
  const cell = (d, c) => {
    const x = r.cells[`${d}|${c}`], top = x && r.best && x.drafter === r.best.drafter && x.context === r.best.context;
    if (!x) return '<td class="muted small">non provato</td>';
    const q = x.quality?.right == null ? '' : `${x.quality.right} risposte giuste su ${x.quality.of}`, wrong = r.wrong.some(w => w.drafter === d && w.context === c);
    return `<td class="${top ? 'top' : ''}"><b>${num(x.mean)}</b> <span class="small muted">da ${num(x.min)} a ${num(x.max)}</span>
      <span class="ranged" aria-hidden="true"><i style="width:${pct(100 * x.mean / max)}"></i><u style="left:${pct(100 * x.min / max)};width:${pct(100 * (x.max - x.min) / max)}"></u></span>
      <span class="small ${wrong ? 'bad' : ''}">${top ? (r.even.length ? 'Consigliata' : 'La più veloce') : wrong ? `Non consigliata: ${q}` : ''}</span>${q && !wrong ? `<span class="small muted">${q}</span>` : ''}</td>`;
  };
  const nameOf = d => esc(Object.values(r.cells).find(c => c.drafter === d).name);
  // il guadagno di ogni drafter testo per testo: su uno solo può sembrare che non faccia niente
  const gains = r.drafters.filter(d => d !== 'off').flatMap(d => {
    const at = r.contexts.filter(c => r.cells[`${d}|${c}`] && r.cells[`off|${c}`]).pop();
    const all = c => ({ ...Object.fromEntries(names.map(n => [n, v.tests[n].cells[`${c}|${at}`]])), ...S.history.find(h => h.engine === m.engine && h.model === m.version && h.date === r.cells[`${c}|${at}`]?.date)?.common }), on = all(d), off = all('off');
    const each = Object.keys(on).flatMap(n => { const p = on[n] && off[n] && Math.round(100 * (on[n].mean / off[n].mean - 1)); return on[n] && off[n] ? [`${n} ${p > 0 ? '+' : ''}${p}%`] : []; });
    return each.length > 1 ? [`<p class="small muted">Quanto aggiunge ${nameOf(d)} con contesto ${size(at)}: ${each.map(esc).join(', ')}.</p>`] : [];
  }).join('');
  const seg = (list, on, attr, label) => list.length > 1 ? `<div class="seg" role="group" aria-label="${label}">${list.map(([k, t]) => `<button data-${attr}="${esc(k)}" data-k="${attr}:${esc(k)}" aria-pressed="${String(k) === String(on)}">${esc(t)}</button>`).join('')}</div>` : '';
  return `<section class="panel results" aria-label="Drafter e contesti a confronto">${ofModel(m)}<div class="line"><div class="say"><h3>${title}</h3><p class="muted">${why}</p></div>
      ${r.best && m.path ? `<button class="btn main" id="use-best" data-k="use-best">Usa questa combinazione</button>` : ''}</div>
    <div class="line">${seg(names.map(n => [n, n]), test, 'test', 'Tipo di testo')}${seg(trials.map(x => [x.vision, x.vision ? 'Visione accesa' : 'Visione spenta']), v.vision, 'eyes', 'Visione')}
      <span class="small muted">Token al secondo: numero = media, tratto scuro = tra il giro più lento e il più veloce</span></div>
    <div class="scroll" tabindex="0" role="region" aria-label="Tabella delle combinazioni"><table><thead><tr><th scope="col">Drafter</th>${r.contexts.map(c => `<th scope="col">Contesto ${size(c)}</th>`).join('')}</tr></thead>
      <tbody>${r.drafters.map(d => `<tr><th scope="row">${nameOf(d)}</th>${r.contexts.map(c => cell(d, c)).join('')}</tr>`).join('')}</tbody></table></div>${gains}
    <p class="small muted">${ENGINES[m.engine]} ${esc(r.version)}, ${r.watt ? `${num(r.watt)} W` : 'watt da misurare'}, ultima prova ${day(r.date)}. Si confrontano solo prove con la stessa versione, gli stessi altri parametri e watt simili. Se gli intervalli di due drafter si sovrappongono, il launcher non consiglia niente.</p>${used.off ? benchWhen(used) : ''}</section>`;
}
document.addEventListener('click', async ev => {
  const b = ev.target.closest('button');
  if (!b) return;
  if (b.dataset.trial != null) return openTrial(sel.engine, b.dataset.trial);
  if (b.dataset.test) { shownTest = b.dataset.test; return render(); }
  if (b.dataset.eyes) { shownVision = b.dataset.eyes === 'true'; return render(); }
  if (b.id !== 'use-best') return;
  const { engine, id } = sel, v = trials.find(x => x.vision === shownVision) || trials[0], best = (v.tests[shownTest] || Object.values(v.tests)[0]).best;
  try {
    const got = (await api('use', { engine, id, drafter: best.drafter, context: best.context, vision: v.vision })).params;
    if (engine === sel.engine && id === sel.id) params = got;
    warning = `Salvato: ${combo(best)}. Vale dal prossimo avvio.`;
  } catch (e) { warning = `Non salvato: ${e.message}`; }
  render();
  paintLive();
});
