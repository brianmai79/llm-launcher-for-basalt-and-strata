'use strict';
const TOKEN = document.querySelector('meta[name=token]').content;
const $ = id => document.getElementById(id);
const ENGINES = { basalt: 'Basalt', strata: 'Strata' };
const VIEWS = { cruscotto: 'Cruscotto', mappa: 'Mappa', banco: 'Banco prova' };
const VERDICT = {
  ok: ['Entra', 'M3 8.5l3.2 3.2L13 5', 4], limite: ['Al limite', 'M8 3v6M8 12v1', 3], lento: ['Lento', 'M8 4v4.5l3 2', 2],
  '?': ['Da misurare', 'M4 8h8', 1], no: ['Non entra', 'M4 4l8 8M12 4l-8 8', 0],
};
const PARTS = [['vram', 'Scheda video'], ['missing', 'Memoria che manca'], ['ram', 'RAM'], ['ssd', 'SSD a ogni token'], ['table', 'Tabella su SSD']];
const AXIS = 70; // GiB mostrati nella mappa; oltre, la barra è tagliata
let S = null, params = [], onlyMine = true, open = '', sel = { engine: 'basalt', id: '', view: 'cruscotto' };

// i nomi arrivano da Hugging Face: mai nella pagina senza questo
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const num = n => n == null ? '?' : (Math.round(n * 10) / 10).toLocaleString(LOCALE);
const pct = n => Math.max(0, Math.min(100, n)).toFixed(2) + '%';
const day = iso => new Date(iso).toLocaleString(LOCALE, { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' });

async function api(path, body) {
  const r = await fetch('/api/' + path, { method: body ? 'POST' : 'GET', headers: { 'X-Launcher-Token': TOKEN }, body: body && JSON.stringify(body) })
    .catch(() => { lost = true; throw new Error('il launcher non risponde'); });
  lost = false;
  if (r.status === 403) location.reload(); // il launcher è stato riavviato e ha un codice nuovo
  const j = await r.json();
  if (!r.ok) throw new Error(j.error);
  return j;
}

// ---------- scelta: motore, modello e vista stanno nell'indirizzo ----------
function groups() {
  const by = new Map();
  for (const m of S.engines[sel.engine].models) by.has(m.group) ? by.get(m.group).push(m) : by.set(m.group, [m]);
  return [...by.values()].map(list => {
    const rank = m => VERDICT[m.fit.v][2];
    // prima quella sul PC, poi la più adatta: tra quelle che entrano la più grande, altrimenti la più leggera
    const best = [...list].sort((a, b) => !!b.path - !!a.path || rank(b) - rank(a) || (rank(a) > 2 ? b.gib - a.gib : a.gib - b.gib))[0];
    return { list, best, installed: list.some(m => m.path), fresh: list.some(m => m.is_new) };
  }).sort((a, b) => b.installed - a.installed || VERDICT[b.best.fit.v][2] - VERDICT[a.best.fit.v][2] || a.best.name.localeCompare(b.best.name));
}
const current = () => S.engines[sel.engine].models.find(m => m.id === sel.id);

function readHash() {
  const [engine, id, view] = location.hash.slice(1).split('/').map(decodeURIComponent);
  sel = { engine: ENGINES[engine] ? engine : 'basalt', id: id || '', view: VIEWS[view] ? view : 'cruscotto' };
}
function go(change) {
  const n = { ...sel, ...change };
  const to = '#' + [n.engine, n.id, n.view].map(encodeURIComponent).join('/');
  if (location.hash === to) follow(); // l'indirizzo può essere rimasto su un modello che "Solo installati" nascondeva
  else location.hash = to;
}
const hiding = () => sel.view === 'banco' && onlyMine && S.engines[sel.engine].models.some(m => m.path); // senza nessun modello sul PC si mostrano tutti
function settle() { // groups() mette prima quelli sul PC
  if (!current() || (hiding() && !current().path)) sel.id = groups()[0]?.best.id || '';
}
async function follow() {
  readHash();
  settle();
  open = warning = '';
  const asked = sel.id;
  await loadParams();
  if (asked === sel.id) render(); // nel frattempo può essere stato scelto un altro modello
}
async function loadParams() {
  const asked = sel.id;
  const got = !asked ? [] : await api(`params?engine=${sel.engine}&id=${encodeURIComponent(asked)}`).then(r => r.params, e => {
    if (asked === sel.id) warning = `Parametri non letti: ${e.message}`;
    return [];
  });
  if (asked !== sel.id) return; // una risposta lenta non deve finire sotto un altro modello
  params = got;
  await loadTrials();
}

// ---------- pezzi ----------
const icon = v => `<svg class="icon ${v === '?' ? 'q' : v}" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="7.2"/><path d="${VERDICT[v][1]}"/></svg>`;
const doubtful = m => !!m.reports?.stop.length && !m.reports.works;
const tags = g => (doubtful(g.list.find(m => m.id === sel.id) || g.best) ? '<span class="tag warn">Segnalato</span>' : '') + (g.fresh ? '<span class="tag new">Nuovo</span>' : '') + (g.installed ? '<span class="tag">sul PC</span>' : '');
const parts = f => PARTS.map(([k]) => [k, f[k] || 0]).filter(p => p[1] > 0);
const legend = () => `<div class="legend">${PARTS.map(([k, t]) => `<span><i class="${k}"></i>${t}</span>`).join('')}</div>`;
const tip = m => m.fit.vram == null ? 'ripartizione non calcolata' : parts(m.fit).map(([k, n]) => `${PARTS.find(p => p[0] === k)[1]} ${num(n)}`).join(', ') + ' GiB';
const byLine = m => `${VERDICT[m.fit.v][0]} · ${esc(m.author)}`;

function pick(g) {
  const m = g.best, on = g.list.some(x => x.id === sel.id);
  return `<li><button class="pick ${m.fit.v}" data-go="${esc(m.id)}" data-k="m:${esc(m.group)}" aria-pressed="${on}">${icon(m.fit.v)}
    <span class="t"><span class="n">${esc(m.name)}</span><span class="small muted">${byLine(m)}</span></span>${tags(g)}</button></li>`;
}

const repoLink = (m, text) => `<a href="${m.repo ? `https://huggingface.co/${esc(encodeURI(m.repo))}` : `https://huggingface.co/models?search=${esc(encodeURIComponent(m.version || m.name))}`}" target="_blank" rel="noreferrer">${esc(m.repo ? text || m.repo : 'Cerca il repository su Hugging Face')}</a>`;

function versions(m) {
  const list = S.engines[sel.engine].models.filter(x => x.group === m.group && (!hiding() || x.path));
  if (list.length < 2) return `<p class="muted">${esc(m.version || 'nessun file pubblicato')}${m.gib ? ` · ${num(m.gib)} GiB` : ''} · ${esc(m.author)}</p>`;
  const opts = list.map(x => `<option value="${esc(x.id)}" ${x.id === m.id ? 'selected' : ''}>${esc(x.version)} · ${num(x.gib)} GiB · ${VERDICT[x.fit.v][0]}${x.path ? ' · sul PC' : ''}</option>`);
  return `<label class="version"><span class="muted">Versione</span><select id="version" data-k="version">${opts.join('')}</select></label>`;
}

function where(m) {
  const disk = S.engines[sel.engine].disk, free = S.hw.disks[disk]?.free_gib;
  if (m.path) return 'Sul PC';
  if (m.fit.v === 'no') return 'Non adatto a questo PC';
  if (!m.gib) return 'Nessun file da scaricare';
  return `Da scaricare: ${num(m.gib)} GiB<br>${free == null ? '' : free > m.gib ? `Su ${disk} resterebbero ${num(free - m.gib)} GiB` : `Su ${disk} non c'è posto: ${num(free)} GiB liberi`}`;
}

const source = { misurato: 'Misurato qui.', motore: 'Calcolato da Strata.', stima: 'Stima.' };
function whyLine(m) {
  const f = m.fit;
  return `<div class="why">${icon(f.v)}<p><b>${VERDICT[f.v][0]}.</b> ${esc(f.why)} <span class="muted">${f.v === '?' ? '' : source[f.source]}
    ${f.table ? `Altri ${num(f.table)} GiB sono una tabella che il motore tiene sull'SSD e che non rallenta.` : ''}
    ${m.needs_update ? 'La Basalt installata non lo conosce ancora: serve aggiornarla.' : ''} ${esc(m.note)}</span></p></div>${reportBox(m)}`;
}

// ---------- segnalazioni aperte ----------
let reportsOpen = false;
const shortDay = iso => iso.slice(0, 10).split('-').reverse().join('/');
const reportList = rows => `<ul>${rows.map(r => `<li><a href="${esc(r.url)}" target="_blank" rel="noreferrer">${esc(r.title)}</a> <span class="muted">${shortDay(r.date)}</span></li>`).join('')}</ul>`;
const doubtBox = m => doubtful(m) ? `<div class="why" role="note">${icon('limite')}<div><p><b>Potrebbe non caricarsi: altri lo hanno segnalato.</b></p>${reportList(m.reports.stop)}</div></div>` : '';
document.addEventListener('toggle', ev => { if (ev.target.className === 'reports') reportsOpen = ev.target.open; }, true);
function reportBox(m) {
  const r = m.reports, all = S.engines[sel.engine].reports, sure = doubtful(m), e = ENGINES[sel.engine];
  if (!r.at) return `${doubtBox(m)}<p class="small muted">Segnalazioni aperte non ancora lette: premi «Cerca novità».</p>`;
  const rest = [...(sure ? [] : r.stop), ...r.more], n = rest.length + all.length;
  return `${doubtBox(m)}
    ${r.works && r.stop.length ? `<p class="small muted">Altri hanno segnalato che non si carica, ma qui con questa versione di ${e} si è già caricato.</p>` : ''}
    ${n ? `<details class="reports" ${reportsOpen ? 'open' : ''}><summary data-k="reports">${sure ? 'Altri problemi segnalati' : r.stop.length ? 'Problemi segnalati' : 'Nessuno segnala che non si carica. Altri problemi segnalati'} (${n})</summary>
      ${rest.length ? `<p>Su questo modello</p>${reportList(rest)}` : ''}${all.length ? `<p>Su ${e} in generale</p>${reportList(all)}` : ''}</details>` : sure ? '' : '<p class="small muted">Nessun problema segnalato per questo modello.</p>'}
    <p class="small muted">Segnalazioni aperte lette il ${shortDay(r.at)} nei repository di ${e}${m.repo ? ' e del modello' : ''}${r.unread ? `; ${r.unread} più vecchie non lette` : ''}.</p>`;
}

// ---------- azioni ----------
function actions(m) {
  // il pulsante porta con sé il suo modello: la scelta può cambiare prima che la pagina si ridisegni
  const btn = (act, text, more = '') => `<button class="btn ${more}" data-act="${act}" data-on="${sel.engine}" data-id="${esc(m.id)}" data-k="a:${act}">${text}</button>`;
  const on = live?.on[sel.engine], out = [];
  if (m.path && on?.mine && on.id === m.id) out.push(btn('stop', 'Spegni', 'main'));
  else if (m.path && m.fit.v !== 'no' && !m.needs_update) { if (sel.view !== 'cruscotto') out.push(btn('start', 'Avvia', 'main')); }
  if (canGet(m)) {
    out.push(btn('download', m.partial ? `Riprendi il download (${m.partial}%)…` : m.newer ? 'Scarica la nuova versione…' : `Scarica ${num(m.gib)} GiB…`, m.path ? '' : 'main'));
  }
  if (sel.view === 'banco' && m.path) out.push('<button class="btn" id="tune-open" data-k="a:tune">Parametri del motore</button>');
  if (m.path && m.fit.v !== 'no' && !m.needs_update) out.push(`<button class="btn" data-trial="${esc(m.id)}" data-k="a:trial">Prova…</button>`);
  if (m.path || m.rest) out.push(btn('delete', m.path ? 'Elimina dal PC' : 'Elimina la parte scaricata'));
  return out.length ? `<div class="actions">${out.join('')}</div>` : '';
}
const ASK = { download: 'Scarica lo stesso', start: 'Avvia lo stesso', bench: 'Prova lo stesso', stop: 'Spegni', delete: 'Elimina', update: 'Aggiorna il motore' };
function confirmed(text, yes) {
  const d = $('ask');
  $('ask-text').textContent = text;
  $('ask-yes').textContent = yes;
  d.returnValue = '';
  d.showModal();
  return new Promise(done => d.addEventListener('close', () => done(d.returnValue === 'yes'), { once: true }));
}
let acting = false; // una domanda alla volta: un solo «sì» non deve confermarne due
async function act(name, engine, id, more) {
  if (acting) return;
  acting = true;
  warning = '';
  paintLive();
  try {
    let got = await api(name, { engine, id, ...more });
    // la situazione può cambiare mentre si legge la domanda: allora il launcher la rifà
    while (got.confirm) {
      if (!await confirmed(got.confirm, ASK[name])) return;
      got = await api(name, { engine, id, ...more, confirm: got.key });
    }
    if (got.started === false) warning = "C'è già un altro lavoro in corso: aspetta che finisca.";
    if (got.text) warning = got.text;
    live = await api('live');
    jobSeen = name === 'stop' ? jobId(live.job) : ''; // spento: «acceso in 50 secondi» non vale più
    if (live.revision !== S.revision) await reload();
  } catch (e) { warning = `Non riuscito: ${e.message}`; } finally {
    acting = false;
    render(); // anche dopo un «Annulla»: i pulsanti si riaccendono
  }
}

function detail(m) {
  const f = m.fit, known = f.vram != null, over = f.missing && !f.ram;
  const tank = (cls, name, val, cap, share, miss) => `<div class="tank"><div class="box"><div class="fill ${cls}" style="height:${pct(share)}"></div>
    ${miss ? `<div class="miss">mancano ${num(miss)}</div>` : ''}<div class="val">${val}</div></div><b>${name}</b><div class="small muted">${cap}</div></div>`;
  return `<section class="panel" aria-label="Modello scelto"><div class="head"><div><h2>${esc(m.name)}</h2></div><p class="where muted">${where(m)}</p></div>${versions(m)}${actions(m)}
    <h3>Entra nella memoria di questo PC?</h3><div class="tanks">
      ${tank('vram', 'Scheda video', known ? num(over ? f.vram + f.missing : f.vram) : '?', `su ${num(S.hw.vram_gib)} GiB`, known ? 100 * f.vram / S.hw.vram_gib : 0, over && f.missing)}
      ${tank('ram', 'RAM', num(f.ram), `su ${num(S.hw.ram_gib)} GiB`, known ? 100 * f.ram / S.hw.ram_gib : 0, !over && f.missing)}
      ${tank('ssd', 'SSD a ogni token', num(f.ssd), !known || f.ssd == null ? 'da misurare' : f.ssd ? 'rallenta' : over ? 'non conta' : 'niente: veloce', known && m.gib ? 100 * f.ssd / m.gib : 0)}
    </div>${whyLine(m)}</section>`;
}

function paramPanel(m) {
  const engine = ENGINES[sel.engine], isB = sel.engine === 'basalt';
  if (!params.length) {
    const why = m.path || isB ? 'Nessun parametro noto per questo modello.' : 'I parametri arrivano dal profilo che Strata crea quando installa il modello.';
    return `<section class="panel params" aria-label="Parametri del motore"><h3>Parametri del motore</h3><p class="muted">${why}</p></section>`;
  }
  const row = p => {
    const isDef = p.value === p.default, shown = open === p.key, id = `p-${p.key}`;
    const known = [...new Set([...p.options, ...(p.options.length ? [p.default, p.value] : [])])];
    // il valore scelto resta corto: se è cambiato, il default è scritto sotto
    const label = o => o === p.value ? o : o + (o === p.default ? ' (default)' : o === p.recommended ? isB ? ' (consigliato)' : ' (tuo)' : '');
    const control = known.length
      ? `<select id="${id}" aria-label="${esc(p.key)}" data-param="${p.key}" data-k="${id}">${known.map(o => `<option value="${esc(o)}" ${o === p.value ? 'selected' : ''}>${esc(label(o))}</option>`).join('')}</select>`
      : `<input id="${id}" aria-label="${esc(p.key)}" data-param="${p.key}" data-k="${id}" value="${/^[\d.]+$/.test(p.value) ? esc(p.value) : p.value === p.default ? '' : esc(p.value)}" placeholder="${esc(p.default)}" autocomplete="off" spellcheck="false">`;
    return `<div class="param ${isDef ? 'is-default' : ''}"><button class="k" data-help="${p.key}" data-k="h:${p.key}" aria-expanded="${shown}" aria-label="${p.key}: spiegazione">${esc(p.key)}</button>${control}
      ${isDef ? '' : `<button class="back" data-default="${p.key}" data-k="d:${p.key}" aria-label="${p.key}: torna al default ${esc(p.default)}">default ${esc(p.default)}</button>`}
      ${shown ? `<div class="help"><p>${esc(p.help)}</p>${p.why ? `<p><b>${isB ? `Consigliato qui: ${esc(p.recommended || p.default)}.` : ''}</b> ${esc(p.why)}</p>` : ''}<p class="muted small">Default letto da: ${esc(p.default_source)}.</p></div>` : ''}</div>`;
  };
  return `<section class="panel params" aria-label="Parametri del motore"><h3>Parametri del motore</h3>
    <div class="presets"><button class="btn" id="use-rec" data-k="use-rec">${isB ? 'Usa i consigliati' : 'Usa il mio profilo'}</button><button class="btn" id="use-def" data-k="use-def">Usa i default</button></div>
    <p class="small muted"><b class="def">Viola</b> = ${isB ? `default di ${engine}` : 'valore del profilo, o deciso da Strata'}. <b style="color:var(--ink)">Bianco</b> = cambiato. Il nome di un parametro apre la spiegazione.</p>
    <div>${params.map(row).join('')}${isB ? '' : keyForm(m)}</div></section>`;
}

const KEY_FROM = {
  profilo: 'Presa dal profilo di Strata Desktop e riletta a ogni avvio.',
  windows: 'Presa dalla variabile STRATA_API_KEY di Windows.',
  launcher: 'Scritta qui: vale al posto di quella di Strata Desktop. È salvata cifrata su questo PC.',
};
const keyForm = m => `<form class="param" id="key-form"><label for="api-key" class="muted">Chiave API</label>
  <input id="api-key" data-k="api-key" type="password" autocomplete="off" spellcheck="false" placeholder="${m.key ? 'impostata' : 'nessuna'}" aria-describedby="key-help">
  <div class="help"><p id="key-help">${KEY_FROM[m.key] || 'Non serve: Strata la chiede solo se ne imposti una, qui o in Strata Desktop.'} Vale dal prossimo avvio, e il launcher la passa anche a Codex.</p>
  <div class="actions"><button class="btn" data-k="key-save">Salva chiave</button>${m.key === 'launcher' ? '<button class="btn" type="button" id="key-off" data-k="key-off">Togli</button>' : ''}</div></div></form>`;
async function saveKey(value) {
  try {
    await api('key', { engine: 'strata', value });
    warning = '';
    $('api-key').value = '';
    await reload();
  } catch (e) { warning = `Non salvata: ${e.message}`; }
  render();
  paintLive();
}

// ---------- prove ----------
function measures(m) {
  const all = S.history.filter(r => m.path && r.engine === m.engine && r.model === m.version && Object.keys(r.speeds).length).sort((a, b) => b.date.localeCompare(a.date));
  // prima la combinazione scelta adesso nei parametri, altrimenti l'ultima provata
  const chosen = r => r.values && Object.entries(r.values).every(([k, v]) => k === 'vision' || params.find(p => p.key === k)?.value === v), alike = (a, b) => a.drafter === b.drafter && a.context === b.context;
  const dark = all.filter(r => !r.vision), plain = dark.length ? dark : all, off = plain.find(chosen) || plain[0], on = !off || off.vision ? null : all.find(r => r.vision && r.watt === off.watt && r.version === off.version && alike(r, off));
  return { off, on };
}
const seen = r => r.vision ? 'Visione accesa' : 'Visione spenta'; // off = la riga principale: accesa solo se spenta non è mai stata provata
const benchWhen = b => `<p class="small muted">${new Date(b.off.date).toLocaleDateString(LOCALE, { day: 'numeric', month: 'long' })}, ${b.off.watt ? `${b.off.watt} W` : 'watt da misurare'}, ${ENGINES[b.off.engine]} ${esc(b.off.version)}, ${b.off.drafter ? `${esc(b.off.name)}, contesto ${size(b.off.context)}, ` : ''}${b.off.params.kv ? `kv ${esc(b.off.params.kv)}` : ''}. Controllo di qualità: ${quality(b.off.quality)}.${(b.on || b.off).images ? ` Lettura di un'immagine: ${Object.entries((b.on || b.off).images).map(([k, s]) => `${s.mean.toLocaleString(LOCALE)} s a ${esc(k.replace('x', '×'))}`).join(', ')}.` : ''}</p>`;
const quality = q => !q ? 'da eseguire' : [q.right != null && `${q.right} risposte giuste su ${q.of}`, q.top1 != null && `${num(q.top1)}% di scelte uguali al modello originale`].filter(Boolean).join(', ');
const noBench = m => `<p class="muted">${m.path ? 'Mai misurato su questo PC.' : m.fit.v === 'no' ? 'Non misurabile: non entra.' : 'Si misura dopo averlo scaricato.'}</p>`;

function diskTable(m, tag = '') {
  const disk = m.drive || S.engines[sel.engine].disk, r = S.ssd[disk], go = m.drive ? `<div class="actions"><button class="btn" data-act="disk" data-on="${m.engine}" data-id="${esc(m.id)}" data-k="a:disk">${r ? 'Misura di nuovo il disco' : 'Misura il disco'}</button></div>` : '';
  if (!r) return `<div class="line"><h3>Disco dei modelli</h3>${tag}</div><p class="muted">${m.drive ? 'Questo modello sta' : `I modelli ${ENGINES[sel.engine]} stanno`} su ${disk}, mai misurato.</p>${go}`;
  const rows = Object.entries(r).filter(([k]) => k !== 'date'), max = Math.max(...rows.map(([, v]) => v));
  return `<div class="line"><h3>Disco dei modelli ${disk}, GB al secondo</h3>${tag}</div>${rows.map(([t, v]) => `<div class="disk"><span>${t}</span><span><i style="width:${pct(100 * v / max)}"></i></span><b>${v < 0.1 ? `&lt; ${num(0.1)}` : num(v)}</b></div>`).join('')}<p class="small muted">Letture senza la memoria di Windows, ${new Date(r.date).toLocaleDateString(LOCALE, { day: 'numeric', month: 'long' })}.</p>${go}`;
}

// ---------- viste ----------
const SECTIONS = [['Sul PC', g => g.installed], ['Entrano', g => ['ok', 'limite'].includes(g.best.fit.v)], ["Lenti: leggono dall'SSD", g => g.best.fit.v === 'lento'],
  ['Da misurare', g => g.best.fit.v === '?'], ['Non entrano', () => true]];
function sectioned(all) {
  const left = new Set(all);
  return SECTIONS.map(([t, test]) => { const l = [...left].filter(test); l.forEach(g => left.delete(g)); return [t, l]; }).filter(s => s[1].length);
}

const VIEW = {
  cruscotto: (gs, m) => `<section class="panel guide" aria-label="Tre passi e avvio">
      <div class="step"><div class="rail" id="g-rail0"></div><div><h2>1. Motore</h2><div id="g-engine"></div></div></div>
      <div class="step"><div class="rail" id="g-rail1"></div><div><h2>2. Modello</h2><div class="list" id="g-list" tabindex="0" role="region" aria-label="Modelli">${sectioned(gs).map(([t, l]) => `<h3>${t}</h3><ul>${l.map(pick).join('')}</ul>`).join('')}</div></div></div>
      <div class="step"><div class="rail" id="g-rail2"></div><div><h2>3. Harness</h2><div id="g-harness"></div></div></div>
      <div class="launch" id="g-start"></div></section>
    <div class="mid">${detail(m)}${scoreCard(m)}</div><div class="side">${paramPanel(m)}<section class="panel" id="config" aria-label="File di configurazione"></section></div>`,

  mappa(gs, m) {
    const w = n => pct(100 * n / AXIS), cap = w(S.hw.vram_gib || 0);
    const row = g => {
      const x = g.list.find(v => v.id === sel.id) || g.best, f = x.fit;
      let used = 0, cut = false;
      const bars = (f.vram == null ? [['table', x.gib || 0]] : parts(f)).map(([k, n]) => {
        const fits = Math.min(n, Math.max(0, AXIS - used)); used += n; cut ||= used > AXIS;
        return `<i class="${k}" style="width:${w(fits)}"></i>`;
      }).join('');
      return `<li><button class="maprow" data-go="${esc(x.id)}" data-k="m:${esc(x.group)}" aria-pressed="${x.id === sel.id}" title="${esc(tip(x))}">
        <span class="name">${icon(f.v)}<span>${esc(x.name)}</span>${tags(g)}</span>
        <span class="track">${bars}${cut ? '<svg class="cut" viewBox="0 0 22 28" aria-hidden="true"><path d="M4 28L12 0h7L11 28z" fill="var(--panel)"/></svg>' : ''}<span class="cap" style="left:${cap}"></span></span><b>${num(x.gib)}</b></button></li>`;
    };
    return `<section class="panel" aria-label="Mappa della memoria"><h2>Cosa gira su questo PC</h2>${legend()}
      <p class="small muted">Valori in GiB. ${sel.engine === 'basalt' ? 'Circa 3 GiB della scheda restano al contesto.' : 'Nei conti di Strata entrano anche contesto e tabella n-gram.'} Le barre oltre ${AXIS} GiB sono tagliate.</p>
      ${sectioned(gs).map(([t, l]) => `<div><h3>${t}</h3><ul>${l.map(row).join('')}</ul></div>`).join('')}
      ${S.hw.vram_gib ? `<div class="maprow foot" aria-hidden="true"><span></span><span class="track"><span style="left:${cap}">La tua scheda: ${num(S.hw.vram_gib)}</span></span><span></span></div>` : ''}</section>
      <section class="panel" aria-label="Modello scelto"><div class="head"><div><h2>${esc(m.name)}</h2></div><p class="where muted">${where(m)}</p></div>${versions(m)}${actions(m)}${whyLine(m)}
      ${params.length ? `<dl class="tiles">${params.map(p => `<div class="tile ${p.value === p.default ? 'is-default' : ''}"><dt>${esc(p.key)}</dt><dd>${esc(p.value)}<small>${p.value === p.default ? 'default' : `default ${esc(p.default)}`}</small></dd></div>`).join('')}</dl>
        <p class="small muted">Si cambiano nel Cruscotto.</p>` : ''}</section>`;
  },

  banco(gs, m) {
    const s = m.path && standings(S.history).find(x => x.engine === m.engine && x.model === m.version), r = s && (runOf(s, true) || runOf(s, false));
    const card = g => {
      const x = g.list.find(v => v.id === sel.id) || g.best, f = x.fit, ps = f.vram == null ? [['table', 1]] : parts(f), tot = ps.reduce((a, p) => a + p[1], 0);
      return `<article class="card ${f.v}"><button data-go="${esc(x.id)}" data-k="m:${esc(x.group)}" aria-pressed="${x.id === sel.id}" title="${esc(tip(x))}"><span class="top">${icon(f.v)}<b>${VERDICT[f.v][0]}</b>${tags(g)}</span>
        <span class="n">${esc(x.name)}</span><span class="mini">${ps.map(([k, n]) => `<i class="${k}" style="width:${pct(100 * n / tot)}"></i>`).join('')}</span><span class="small muted">${num(x.gib)} GiB · ${esc(x.author)}</span></button>${repoLink(x)}</article>`;
    };
    const mine = gs.filter(g => g.installed), seen = hiding() ? mine : gs;
    return `<section class="panel hero" aria-label="Modello scelto"><div><h2>${esc(m.name)}</h2>${versions(m)}<p>${repoLink(m)}</p>${actions(m)}${whyLine(m)}</div>
      <div><div class="big">${s ? s.right ?? '?' : num(m.gib)}</div><p class="muted">${s ? `risposte giuste su 12${r ? `, ${num(Math.round(average(r)))} token al secondo` : ''}` : 'GiB di pesi'}</p></div></section>
      <div class="line filter"><h3>Modelli</h3><div class="seg" role="group" aria-label="Quali modelli mostrare">
        <button data-mine="1" data-k="mine:1" aria-pressed="${hiding()}" ${mine.length ? '' : 'disabled'}>Solo installati · ${mine.length}</button><button data-mine="" data-k="mine:0" aria-pressed="${!hiding()}">Tutti · ${gs.length}</button></div></div>
      <div class="cards" role="group" aria-label="Modelli">${sectioned(seen).flatMap(([, l]) => l).map(card).join('')}</div>${mapPanel(m)}${timePanel(m)}${resultPanel(m)}${usedLine(m)}<section class="panel wide" aria-label="Disco">${diskTable(m, ofModel(m))}</section>`;
  },
};

// ridisegnare toglie gli elementi: si aspetta che il clic sia finito e che il campo in modifica sia confermato
let pressed = false, late = false, putLate = false, shown = '';
const editing = () => { const a = document.activeElement; return a?.tagName === 'INPUT' && a.type !== 'checkbox' && a.value !== a.defaultValue; }; // una casella ha già cambiato: il suo value non dice niente
const catchUp = () => setTimeout(() => { if (putLate) { putLate = false; paintLive(); if (live?.codex) filePanel(); } if (late) render(); if (placeLate) renderPlace(); if (trialLate) renderTrial(); });
addEventListener('pointerdown', () => { pressed = true; }, true);
for (const e of ['pointerup', 'pointercancel', 'blur']) addEventListener(e, () => { pressed = false; catchUp(); });
addEventListener('focusout', catchUp);

function render() {
  late = pressed || editing();
  if (late) return;
  shown = sel.id;
  const list = $('g-list')?.scrollTop;
  const active = document.activeElement, key = active?.dataset?.k, caret = active?.tagName === 'INPUT' ? active.selectionStart : null, m = S && current();
  const seg = (map, on, attr) => Object.entries(map).map(([k, t]) => `<button data-${attr}="${k}" data-k="${attr}:${k}" aria-current="${k === on}">${t}</button>`).join('');
  $('views').innerHTML = seg(VIEWS, sel.view, 'view');
  put($('which'), whichBox(m));
  document.documentElement.dataset.section = sel.view;
  tune(m);
  const e = S.engines[sel.engine];
  $('main').className = m ? { cruscotto: 'dash', mappa: 'map', banco: 'bench' }[sel.view] : '';
  $('main').innerHTML = m ? VIEW[sel.view](groups(), m) : `<section class="panel"><h2>Nessun modello ${ENGINES[sel.engine]}</h2><p class="muted">${esc(e.error || 'Nessun file sul PC e nessun elenco salvato. Prova con Cerca novità.')}</p></section>`;
  if (list && $('g-list')) $('g-list').scrollTop = list;
  foot();
  paintLive();
  (sel.view === 'cruscotto' ? $('main') : $('steps')).after($('file'));
  // la pagina si ridisegna: chi usa la tastiera resta dov'era
  const find = k => [...document.querySelectorAll('[data-k]')].find(x => x.dataset.k === k), same = key && (find(key) || (key.startsWith('to:') && find(`view:${key.slice(3)}`))); // to: porta a un'altra vista
  same?.focus({ preventScroll: true });
  if (caret != null && same) same.setSelectionRange(caret, caret);
}

const EVERY = { 0: 'mai, solo a mano', 1: 'ogni giorno', 7: 'ogni settimana', 14: 'ogni 2 settimane', 30: 'ogni mese' };
let changesOpen = false;
let homeTry = null; // la cartella rifiutata, con il motivo: resta scritta per correggerla
function homeBox(h) { // dove il launcher cerca il motore scelto
  if (!h) return '';
  const title = `<b>Cartella di ${ENGINES[sel.engine]}</b>`, bad = homeTry?.engine === sel.engine ? homeTry : null, problem = bad ? `Cartella non cambiata: ${bad.error}` : h.problem;
  return `<div class="home">${h.fixed ? title : `<label for="home">${title}</label>`}${h.fixed ? `<span class="mono" translate="no">${esc(h.path)}</span><span class="muted">Trovata da sola: è quella dell'installazione.</span>`
    : `<span class="folder"><input id="home" data-k="home" value="${esc(bad ? bad.folder : h.path)}" autocomplete="off" spellcheck="false"><button class="btn" id="home-browse" data-k="home-browse">Sfoglia…</button></span>`}
    ${problem ? `<p class="state" role="alert">${icon('no')}<b>${esc(problem[0].toUpperCase() + problem.slice(1))}.</b></p>` : ''}</div>`;
}
async function moveHome(folder) {
  const engine = sel.engine;
  try {
    folder ??= (await api('browse', { folder: S.engines[engine].home.path, engine: true })).folder;
    if (folder) await api('home', { engine, folder });
    homeTry = null;
  } catch (e) { homeTry = { engine, folder: folder || S.engines[engine].home.path, error: e.message }; }
  await reload();
  render();
}
function foot() {
  const e = S.engines[sel.engine], n = a => new Set(e.models.filter(m => m.repo && m.author === a).map(m => m.repo)).size;
  $('foot').innerHTML = `<div class="grow"><b>${S.settings.hf_user ? 'Profili che segui' : 'Profili letti'}</b> <span class="muted">${S.authors.length ? S.authors.map(a => `${esc(a)} (${n(a)})`).join(', ') : 'mai letti'}. Tra parentesi i repository per ${ENGINES[sel.engine]}.</span></div>
    ${homeBox(e.home)}
    <label class="version" title="Il launcher legge i profili che segui e i tuoi «mi piace», che sono pubblici. Vuoto: solo gli autori dei motori."><span class="muted">Utente Hugging Face</span><input id="hf-user" data-k="hf-user" value="${esc(S.settings.hf_user)}" maxlength="96" autocomplete="off" spellcheck="false" translate="no"></label>
    <label class="version"><span class="muted">Controlla da solo</span><select id="days" data-k="days">${[...new Set([1, 7, 14, 30, 0, S.settings.check_days])].map(d => `<option value="${d}" ${d === S.settings.check_days ? 'selected' : ''}>${EVERY[d] || `ogni ${d} giorni`}</option>`).join('')}</select></label>
    <span class="muted small" id="checked">${S.checked_at ? `Ultimo controllo: ${day(S.checked_at)}` : 'Nessun controllo riuscito'}</span><button class="btn" id="scan" title="Controlla su Internet nuovi modelli, versioni di Basalt e Strata e segnalazioni aperte. Non scarica modelli e non installa niente." data-k="scan">Cerca novità</button>
    <details class="changes" ${changesOpen ? 'open' : ''}><summary data-k="changes">Cosa è cambiato${S.changes.length ? ` (${S.changes.length})` : ''}</summary>
      ${S.changes.length ? `<ul>${S.changes.slice(0, 40).map(c => `<li><span class="muted">${day(c.date)}</span> ${esc(c.text)}</li>`).join('')}</ul>${S.changes.length > 40 ? `<p class="small muted">Le prime 40 di ${S.changes.length}.</p>` : ''}` : '<p class="muted">Ancora niente. Qui compaiono versioni, default, modelli, file, profili e scheda che cambiano.</p>'}</details>`;
  document.querySelector('.changes').addEventListener('toggle', ev => { changesOpen = ev.target.open; });
}

// ---------- dati in tempo reale ----------
let live = null, lost = false, warning = '', trouble = '', jobSeen = '';
function put(el, html) { // non tocca ciò che non cambia: il fuoco resta dov'è
  if (el.shown === html) return;
  if (pressed) { putLate = true; return; } // sostituire un pulsante mentre lo si preme perde il clic
  const key = el.contains(document.activeElement) && document.activeElement.dataset.k;
  el.innerHTML = el.shown = html;
  if (key) [...el.querySelectorAll('[data-k]')].find(x => x.dataset.k === key)?.focus({ preventScroll: true });
}

// un motore: c'è un aggiornamento, si sta aggiornando, aggiornato da quando il launcher è aperto
const NEWS = { new: ['Da aggiornare', 'M8 13V3M3.5 7.5L8 3l4.5 4.5'], work: ['Aggiorno…', 'M13.5 8a5.5 5.5 0 1 1-2-4.2'], done: ['Aggiornato', 'M3 8.5l3.2 3.2L13 5'] };
const hushed = new Set(); // avvisi di fine aggiornamento già chiusi
function news(n) {
  const e = S.engines[n], j = live?.job;
  return j?.running && j.name === `Aggiornamento di ${ENGINES[n]}` ? 'work' : e.update ? 'new' : e.updated ? 'done' : '';
}
const newsIcon = k => `<svg viewBox="0 0 16 16" aria-hidden="true"><path d="${NEWS[k][1]}"/></svg>`;
const notes = () => Object.entries(ENGINES).map(([n, title]) => {
  const e = S.engines[n], u = e.update, k = news(n), id = n + e.version;
  if (!k || (k === 'done' && hushed.has(id))) return '';
  const to = !u ? '' : u.latest ? `${esc(e.version)} → ${esc(u.latest)}` : u.parts.map(esc).join(', ');
  const text = { new: `<b>${title}: c'è un aggiornamento.</b> ${to}`, work: `<b>Aggiorno ${title}</b> ${to}`, done: `<b>${title} aggiornato</b> ${esc(e.version)}` }[k];
  return `<div class="line note ${k}">${newsIcon(k)}<p>${text}</p>${k === 'new' ? `<button class="btn" data-act="update" data-on="${n}" data-k="update:${n}">Aggiorna ${title}</button>` : k === 'done' ? `<button class="btn" data-hush="${esc(id)}" data-k="hush:${n}">Chiudi</button>` : ''}</div>`;
});
function updateBar() {
  put($('updates'), notes().join(''));
  put($('which'), whichBox(current()));
}
const jobId = j => j.name + j.log.length + j.text;
// un lavoro finito ha qualcosa da leggere? L'aggiornamento riuscito lo dice già l'avviso verde
const tells = j => !!j.error || (!/^Aggiornamento /.test(j.name) && (j.log.length > 0 || j.pct === 100));
function jobPanel() {
  const j = live?.job, over = j && !j.running, id = j && jobId(j);
  // finito: resta finché non lo chiudi, se ha lasciato qualcosa da leggere
  $('job').hidden = !j || (over && (jobSeen === id || !tells(j)));
  if ($('job').hidden) return;
  $('job-text').textContent = over ? (j.error ? `${j.name}: ${j.error === 'annullato' ? `annullato${j.name.startsWith('Prova di') ? `. ${j.text}` : ''}` : `non riuscito. ${j.error}`}` : j.text || `${j.name}: finito`) : j.text || j.name;
  $('job-stop').textContent = over ? 'Chiudi' : 'Annulla';
  $('job-stop').hidden = !over && j.name === 'Cerca novità'; // dura pochi secondi e non si interrompe
  const bar = $('job-bar');
  bar.hidden = over;
  if (j.pct == null) bar.removeAttribute('value'); else bar.value = j.pct;
  const log = $('job-log'), text = j.log.join('\n'), end = log.scrollTop + log.clientHeight >= log.scrollHeight - 8;
  if (log.shown !== text) { log.textContent = log.shown = text; if (end) queueMicrotask(() => { log.scrollTop = log.scrollHeight; }); } // dopo la traduzione, che può cambiare le righe
  log.parentElement.hidden = !text;
}
function paintLive() {
  const h = live?.hw || S?.hw;
  if (S && h) put($('hw'), meters(h));
  const run = live?.job.running, lines = [];
  if (lost) lines.push('Il launcher si è chiuso. Riaprilo per continuare.');
  else if (trouble) lines.push(`Stato non letto: ${esc(trouble)}`);
  if (warning) lines.push(esc(warning));
  if (S?.errors.length) lines.push(`Non hanno risposto: ${S.errors.map(esc).join('; ')}. Per questi vedi l'elenco dell'ultimo controllo riuscito.`);
  put($('notice'), lines.map(l => `<p>${l}</p>`).join(''));
  if (S) {
    routeBar();
    updateBar();
    const n = Object.values(S.engines).flatMap(e => e.models).filter(x => x.path).length, on = Object.keys(ENGINES).filter(k => live?.on[k]).map(k => ENGINES[k]);
    const text = S.read_at === reread ? `Riletto adesso: ${n === 1 ? '1 modello' : `${n} modelli`} sul PC, ${on.length ? `${on.join(' e ')} acceso` : 'nessun motore acceso'}` : `Letto alle ${new Date(S.read_at).toLocaleTimeString(LOCALE, { hour: '2-digit', minute: '2-digit' })}`;
    put($('read'), text);
  }
  jobPanel();
  if ($('scan')) $('scan').disabled = !!run;
  // durante un download un motore si può spegnere; durante il suo avvio c'è Annulla
  const free = { align: true, stop: !/^(Avvio|Aggiornamento|Prova) /.test(live?.job.name) };
  for (const b of document.querySelectorAll('[data-act]')) b.disabled = lost || acting || b.dataset.off === '1' || (!!run && !free[b.dataset.act]);
}
async function reload() {
  S = await api('state');
  settle();
  await loadParams();
}
let reread = '';
async function refresh() {
  $('refresh').disabled = true;
  try {
    await api('refresh', {});
    await reload();
    live = await api('live');
    reread = S.read_at;
    warning = '';
  } catch (e) { warning = `Non riletto: ${e.message}`; }
  $('refresh').disabled = false;
  render();
  paintLive();
}
async function tick() {
  try {
    const was = live;
    live = await api('live');
    trouble = '';
    if (!was && !live.job.running && !live.job.error) jobSeen = jobId(live.job); // finito prima di aprire la pagina
    const changed = (was?.job.running && !live.job.running) || live.revision !== S?.revision;
    if (changed) await reload();
    // i pulsanti del modello scelto dipendono da cosa è acceso
    if (changed || JSON.stringify(was?.on) !== JSON.stringify(live.on)) render();
  } catch (e) { trouble = e.message; }
  if (S) paintLive();
  setTimeout(tick, live?.job.running ? 1000 : 5000);
}

async function save(values) {
  const { engine, id } = sel;
  warning = '';
  try {
    const got = (await api('save', { engine, id, values })).params;
    if (engine === sel.engine && id === sel.id) params = got;
  } catch (e) {
    warning = `Non salvato: ${e.message}`;
  }
  render();
  paintLive();
}

document.addEventListener('click', async ev => {
  const b = ev.target.closest('button');
  if (!b) return;
  const d = b.dataset;
  if (d.act === 'download') openPlace(d.on, d.id);
  else if (d.act) act(d.act, d.on, d.id, d.act === 'start' ? { harness: live?.harness[harness] ? harness : null } : undefined);
  else if (b.id === 'refresh') refresh();
  else if (d.mine != null) { onlyMine = !!d.mine; settle(); await loadParams(); render(); }
  else if (b.id === 'ask-yes' || b.id === 'ask-no') $('ask').close(b.id === 'ask-yes' ? 'yes' : '');
  else if (b.id === 'job-stop') {
    if (live.job.running) { b.disabled = true; await api('cancel', {}).catch(() => {}); b.disabled = false; } else jobSeen = jobId(live.job);
    paintLive();
  } else if (d.engine) go({ engine: d.engine, id: '' });
  else if (d.view) go({ view: d.view });
  else if (d.go) go({ id: d.go });
  else if (d.help) { open = open === d.help ? '' : d.help; render(); }
  else if (d.default) save({ [d.default]: 'default' });
  else if (b.id === 'key-off') saveKey('');
  else if (b.id === 'use-rec') save(Object.fromEntries(params.map(p => [p.key, null])));
  else if (b.id === 'use-def') save(Object.fromEntries(params.map(p => [p.key, 'default'])));
  else if (b.id === 'home-browse') moveHome();
  else if (b.dataset.hush) { hushed.add(b.dataset.hush); paintLive(); }
  else if (b.id === 'scan') { await api('scan', {}); live = await api('live'); paintLive(); }
});
document.addEventListener('submit', ev => {
  if (ev.target.id !== 'key-form') return;
  ev.preventDefault();
  if ($('api-key').value.trim()) saveKey($('api-key').value);
});
document.addEventListener('change', ev => {
  const t = ev.target;
  if (t.id === 'version') return go({ id: t.value });
  if (t.id === 'days') return api('settings', { check_days: +t.value }).then(r => { S.settings = r.settings; }, e => { warning = `Non salvato: ${e.message}`; paintLive(); });
  if (t.id === 'hf-user') return api('settings', { hf_user: t.value }).then(async r => { t.defaultValue = t.value; S.settings = r.settings; live = await api('live'); paintLive(); }, e => { warning = `Non salvato: ${e.message}`; paintLive(); });
  if (t.id === 'home') { t.defaultValue = t.value; return moveHome(t.value); }
  if (!t.dataset.param || shown !== sel.id) return;
  t.defaultValue = t.value; // confermato: non è più in modifica
  const p = params.find(x => x.key === t.dataset.param), v = t.value.trim();
  save({ [p.key]: !v || v === p.default ? 'default' : v });
});
window.addEventListener('hashchange', follow);

(async () => {
  try {
    S = await api('state');
    if (!location.hash) history.replaceState(null, '', firstHash((await api('live')).on) || '#');
    await follow();
  } catch (e) { $('main').innerHTML = `<section class="panel"><h2>Il launcher non risponde</h2><p class="muted">${esc(e.message)}</p></section>`; }
  tick();
})();
