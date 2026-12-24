'use strict';
// La prova: cosa misurare, tempo stimato, e il confronto tra le combinazioni già misurate.
let T = null, trials = [], shownTest = '', shownVision = false, trialLate = false;

const size = n => n % 1024 ? num(n / 1000) + ' mila' : n >= 1048576 ? `${n / 1048576}M` : `${n / 1024}K`;
const lasts = min => min < 60 ? `circa ${min} ${min === 1 ? 'minuto' : 'minuti'}` : `circa ${Math.floor(min / 60)} h${min % 60 ? ` ${min % 60} min` : ''}`;
const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const lower = t => t[0].toLowerCase() + t.slice(1);

// ---------- cosa provo ----------
function preset(c) {
  const free = c.contexts.filter(x => !x.no);
  // per il confronto: tutti i drafter, e lo stesso contesto per ogni modello
  if (T.short) return { drafters: c.drafters.map(d => d.id), contexts: [(free.find(x => x.tokens === 131072) || free.at(-1)).tokens], visions: [false] };
  const wide = free.filter(x => x.gib != null && [32768, 131072, 262144].includes(x.tokens));
  const own = free.find(x => x.current) || free.find(x => x.default) || free[0], mine = T.engine === 'basalt' && wide.length ? wide : [own];
  return { drafters: c.drafters.filter(d => d.default || d.current || d.id === 'off').map(d => d.id), contexts: mine.filter(Boolean).map(x => x.tokens), visions: [false] };
}
function onlyDefaults(c) {
  const free = c.contexts.filter(x => !x.no);
  return { drafters: [(c.drafters.find(d => d.default) || c.drafters[0]).id], contexts: [(free.find(x => x.default) || free.find(x => x.current) || free[0]).tokens], visions: [false] };
}
async function openTrial(engine, id, short = false) {
  T = { engine, id, short };
  if (!$('trial').open) $('trial').showModal();
  renderTrial();
  const t = T;
  try { t.offer = await api(`choices?engine=${engine}&id=${encodeURIComponent(id)}`); if (T === t) t.pick = preset(t.offer); } catch (e) { t.error = e.message; }
  if (T === t) renderTrial();
}

function renderTrial() {
  if (!T || !$('trial').open) return;
  if (trialLate = pressed) return;
  const all = S.engines[T.engine].models, m = all.find(x => x.id === T.id), c = T.offer, p = T.pick, mine = all.filter(x => x.path && x.fit.v !== 'no' && !x.needs_update);
  if (!m) return $('trial').close();
  const active = document.activeElement?.dataset?.k;
  const tag = x => x.default && x.current ? 'default, in uso' : x.default ? (T.engine === 'strata' && x.name ? 'scelto da Strata' : 'default') : x.current ? (T.engine === 'strata' ? 'il tuo profilo' : 'in uso') : '';
  const tile = (kind, value, on, no, name, mark, text) => `<label class="opt ${no ? 'no' : ''}"><input type="checkbox" data-kind="${kind}" value="${value}" data-k="t:${kind}:${value}" ${on ? 'checked' : ''} ${no ? 'disabled' : ''}>
    <span><b>${esc(name)}</b> ${mark ? `<span class="def small">${mark}</span>` : ''}<span class="small muted">${esc(text)}</span></span></label>`;
  const body = () => {
    const nd = p.drafters.length, nc = p.contexts.length, nv = T.short ? 1 : p.visions.length, n = nd * nc * nv;
    return `<section class="box line"><h3>Cosa misura</h3><div class="seg" role="group" aria-label="Cosa misura">${[['', 'Prova completa'], [1, 'Solo confronto tra modelli']].map(([k, t]) => `<button data-short="${k}" data-k="short:${k}" aria-pressed="${!!k === T.short}">${t}</button>`).join('')}</div>
        <p class="muted">${T.short ? `Solo i tre testi uguali per tutti i modelli, ${lasts(c.quick)} per combinazione.` : `Velocità, qualità e i tre testi del confronto, ${lasts(c.minutes)} per combinazione.`}</p></section>
      <section class="box"><h3>Drafter</h3><p class="muted">Propone parole in anticipo e il modello le conferma: cambia la velocità, non le risposte.</p>
        <div class="opts">${c.drafters.map(d => tile('drafters', d.id, p.drafters.includes(d.id), false, d.name, tag(d), d.text)).join('')}</div></section>
      <section class="box"><h3>Contesto</h3><p class="muted">Più contesto riservato, meno scheda libera per il modello. I GiB sono quelli della cache piena, stimati.</p>
        <div class="opts small-ones">${c.contexts.map(x => tile('contexts', x.tokens, p.contexts.includes(x.tokens), x.no, size(x.tokens), tag(x), x.no || (x.gib == null ? 'scheda: da misurare' : `circa ${num(x.gib)} GiB di scheda`))).join('')}</div></section>
      ${T.short ? '' : `<section class="box line"><h3>Visione</h3>${c.vision.length > 1 ? [[false, 'Spenta'], [true, 'Accesa, con prova immagini']].map(([v, t]) => `<label class="check"><input type="checkbox" data-kind="visions" value="${v}" data-k="t:visions:${v}" ${p.visions.includes(v) ? 'checked' : ''}>${t}</label>`).join('') : '<p class="muted">Questo modello legge solo testo.</p>'}</section>`}
      <section class="box sum line"><div><p class="total" role="status">${n ? `${count(n, 'combinazione', 'combinazioni')}, ${lasts(n * (T.short ? c.quick : c.minutes))}` : 'Scegli almeno un drafter, un contesto e uno stato della visione'}</p>
        <p class="muted">${n ? `${nd} drafter × ${count(nc, 'contesto', 'contesti')}${nv > 1 ? ' × 2 stati della visione' : ''}. Ogni combinazione finita resta salvata: se annulli, tieni le altre.` : 'La prova esegue tutte le combinazioni di queste scelte.'}</p></div>
        <span class="actions"><button class="btn" id="trial-no" data-k="trial-no">Chiudi</button><button class="btn" id="trial-def" data-k="trial-def">Solo i default</button><button class="btn main" id="trial-go" data-k="trial-go" ${n ? '' : 'disabled'}>Avvia la prova</button></span></section>`;
  };
  $('trial').innerHTML = `<div class="head"><div><h2 id="trial-title">Cosa provo</h2><p class="muted">Ogni combinazione fa 3 giri di velocità. La qualità si controlla con domande a risposta nota.</p></div>
      <label class="version"><span class="muted">Modello</span><select id="trial-model" data-k="trial-model">${mine.map(x => `<option value="${esc(x.id)}" ${x === m ? 'selected' : ''}>${esc(x.name)}${x.name === x.version ? '' : ` · ${esc(x.version)}`}</option>`).join('')}</select></label></div>
    ${T.error ? `<p role="alert">Scelte non lette: ${esc(T.error)}</p><div class="actions"><button class="btn" id="trial-no">Chiudi</button></div>` : c ? body() : '<p class="muted">Leggo cosa accetta il modello…</p>'}`;
  [...$('trial').querySelectorAll('[data-k]')].find(x => x.dataset.k === active)?.focus({ preventScroll: true });
}
$('trial').addEventListener('close', () => { T = null; });
$('trial').addEventListener('change', ev => {
  const t = ev.target;
  if (t.id === 'trial-model') return openTrial(T.engine, t.value, T.short); // senza chiudere: l'evento close arriverebbe dopo e azzererebbe la scelta nuova
  const list = T.pick[t.dataset.kind], v = t.dataset.kind === 'drafters' ? t.value : JSON.parse(t.value);
  T.pick[t.dataset.kind] = t.checked ? [...list, v] : list.filter(x => x !== v);
  renderTrial();
});
$('trial').addEventListener('click', ev => {
  const b = ev.target.closest('button');
  if (!b || !T) return;
  if (b.id === 'trial-no') $('trial').close();
  else if (b.dataset.short != null) { T.short = !!b.dataset.short; T.pick = preset(T.offer); renderTrial(); }
  else if (b.id === 'trial-def') { T.pick = onlyDefaults(T.offer); renderTrial(); }
  else if (b.id === 'trial-go') { const { engine, id, short } = T, pick = { ...T.pick, short, ...(short && { visions: [false] }) }; $('trial').close(); if (engine === sel.engine) go({ id }); act('bench', engine, id, pick); }
});

// ---------- risultati ----------
async function loadTrials() {
  const { engine, id } = sel, m = current();
  const got = m?.path ? await api(`results?engine=${engine}&id=${encodeURIComponent(id)}`).then(r => r.visions, () => []) : [];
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
  const seg = (list, on, attr, label) => list.length > 1 ? `<div class="seg" role="group" aria-label="${label}">${list.map(([k, t]) => `<button data-${attr}="${esc(k)}" data-k="${attr}:${esc(k)}" aria-pressed="${String(k) === String(on)}">${esc(t)}</button>`).join('')}</div>` : '';
  return `<section class="panel results" aria-label="Drafter e contesti a confronto">${ofModel(m)}<div class="line"><div class="say"><h3>${title}</h3><p class="muted">${why}</p></div>
      ${r.best ? `<button class="btn main" id="use-best" data-k="use-best">Usa questa combinazione</button>` : ''}</div>
    <div class="line">${seg(names.map(n => [n, n]), test, 'test', 'Tipo di testo')}${seg(trials.map(x => [x.vision, x.vision ? 'Visione accesa' : 'Visione spenta']), v.vision, 'eyes', 'Visione')}
      <span class="small muted">Token al secondo: numero = media, tratto scuro = tra il giro più lento e il più veloce</span></div>
    <div class="scroll" tabindex="0" role="region" aria-label="Tabella delle combinazioni"><table><thead><tr><th scope="col">Drafter</th>${r.contexts.map(c => `<th scope="col">Contesto ${size(c)}</th>`).join('')}</tr></thead>
      <tbody>${r.drafters.map(d => `<tr><th scope="row">${nameOf(d)}</th>${r.contexts.map(c => cell(d, c)).join('')}</tr>`).join('')}</tbody></table></div>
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
