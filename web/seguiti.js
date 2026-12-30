'use strict';
// ---------- i repository che segui: il riquadro del Cruscotto e gli elenchi che ne dipendono ----------
const CATALOG = { jesdga: 'catalogo di Basalt', 'strata-engine': 'catalogo di Strata' };
const SHOWN = 9; // versioni mostrate prima di «altre»
let followOpen = false, profile = '', restOpen = false, onlyPicked = true;
const unfolded = new Set(); // repository aperti, elenchi completi e gruppi di quelli che non girano

const everyModel = () => Object.values(S.engines).flatMap(e => e.models);
const isChosen = m => S.settings.chosen.includes(m.id);
const byRepo = list => [...Map.groupBy(list, m => m.repo).values()];
const low = s => s.toLowerCase();
const familyName = (repo, base = S.bases?.[repo]) => (base || repo).split('/').pop().replace(/[-_](gguf|basalt|strata)$/i, '').replaceAll('-', ' ');
function shortName(m) { // della versione resta solo quello che il nome del repository non dice già
  if (!m.repo || !m.version) return m.version || '';
  const said = new Set(low(m.repo.split('/')[1]).split('-')), words = m.version.split('-');
  let i = 0;
  while (i < words.length && said.has(low(words[i]))) i++;
  return words.slice(i).join('-') || m.version;
}
function shelves() { // ogni modello sta in un posto solo: sul PC, scelto, o nel gruppo del suo repository
  const all = everyModel(), mine = all.filter(m => m.path), chosen = all.filter(m => !m.path && isChosen(m));
  const taken = new Set([...mine, ...chosen].map(m => m.engine + m.group));
  return { mine, chosen, rest: groupsOf(all.filter(m => !taken.has(m.engine + m.group))) };
}
// i modelli del Banco prova: quelli sul PC, poi quelli provati che non ci sono più. Chi non è più in nessun elenco si ricostruisce dallo storico
function benched() {
  const all = everyModel(), tried = [...new Set(S.history.map(r => `${r.engine}|${r.model}`))], seen = new Set();
  const gone = tried.filter(k => !all.some(m => idOf(m) === k)).map(k => { const [engine, version] = k.split('|'), id = `storico/${version}`; return { engine, version, id, group: id, name: version, author: '', path: null, past: true, fit: { v: '?' } }; });
  return [...all.filter(m => m.path), ...[...all, ...gone].filter(m => !m.path && tried.includes(idOf(m)))].filter(m => m.path ? seen.add(idOf(m)) : !seen.has(idOf(m)) && seen.add(idOf(m)));
}
function profiles() {
  const { follow, mute } = S.settings, found = new Map(), gone = new Set(mute.map(low)), asked = new Set(follow.map(low));
  const add = name => { const k = low(name); if (!found.has(k)) found.set(k, { name, runs: [], hidden: [], left: [] }); return found.get(k); };
  const seen = m => m.repo && (!gone.has(low(m.author)) || asked.has(low(m.repo)));
  // prima i nomi come li scrive Hugging Face, poi quelli scritti a mano
  for (const l of byRepo(everyModel().filter(m => !m.pick && seen(m)))) add(l[0].author).runs.push(l);
  for (const h of (S.hidden || []).filter(seen)) add(h.author).hidden.push(h);
  for (const [repo, versions] of Object.entries(S.support?.left || {})) add(repo.split('/')[0]).left.push({ repo, versions });
  for (const n of [...S.authors.filter(a => !gone.has(low(a))), ...follow]) add(n.split('/')[0]);
  const read = new Set(S.authors.map(low)), strata = Map.groupBy(everyModel().filter(m => m.pick && m.repo), m => low(m.author)); // i modelli del catalogo di Strata non fanno seguire nessuno
  return [...found].map(([k, p]) => [k, { ...p, strata: strata.get(k) || [] }]).map(([k, p]) => ({ ...p, total: new Set([...p.runs.map(l => l[0].repo), ...p.strata.map(m => m.repo), ...p.hidden.map(h => h.repo), ...p.left.map(l => l.repo)]).size, fixed: !!CATALOG[k],
    from: CATALOG[k] || (asked.has(k) ? 'aggiunto qui' : read.has(k) ? 'da Hugging Face' : 'solo alcuni repository') })).sort((a, b) => a.fixed - b.fixed);
}

// ---------- pezzi ----------
const pill = k => `<span class="eng" style="--h:${RING[k]}">${ENGINES[k]}</span>`;
const star = '<svg class="star" viewBox="0 0 16 16" role="img" aria-label="scelto"><path d="M8 1.8l1.9 4 4.3.5-3.2 3 .9 4.3L8 11.5l-3.9 2.1.9-4.3-3.2-3 4.3-.5z"/></svg>';
const hub = (path, text) => `<a href="https://huggingface.co/${esc(encodeURI(path))}" target="_blank" rel="noreferrer">${text}</a>`;
const NEW = '<span class="tag new">Nuovo</span>';
const unofficial = m => m.unofficial && m.recipe ? '<span class="tag warn">Non ufficiale</span>' : '';
const marks = m => unofficial(m) + (doubtful(m) ? '<span class="tag warn">Segnalato</span>' : '') + (everyModel().some(x => x.is_new && x.engine === m.engine && x.group === m.group) ? NEW : '');
const about = m => `${m.repo && m.version ? `${esc(shortName(m))} · ` : ''}${esc(m.author)}`;
// la riga accesa: il modello scelto, o quella del suo stesso repository se la versione non è in elenco
const lit = rows => (rows.find(m => m.id === sel.id && m.engine === sel.engine) || rows.find(m => m.engine === sel.engine && m.group === current()?.group))?.id;
const target = m => `data-go="${esc(m.id)}" data-on="${m.engine}" data-k="m:${m.engine}:${esc(m.id)}"`;

function pickModel(m, on) {
  return `<li><button class="pick ${m.fit.v}" ${target(m)} aria-pressed="${on}">${icon(m.fit.v)}
    <span class="t"><span class="n">${esc(m.name)}</span><span class="small muted">${about(m)}</span><span class="small muted">${VERDICT[m.fit.v][0]}${m.gib ? ` · ${num(m.gib)} GiB` : ''}</span></span><span class="ends">${marks(m)}${!m.path && isChosen(m) ? star : ''}</span></button></li>`;
}
function sideList() { // solo i modelli del motore scelto; di quelli scaricati per l'altro resta la strada per vederli
  const own = m => m.engine === sel.engine, s = shelves(), mine = s.mine.filter(own), chosen = s.chosen.filter(own), rest = s.rest.filter(g => own(g.best));
  const on = lit([...mine, ...chosen]), some = mine.length || chosen.length, all = restOpen || !on || !some, other = Object.keys(ENGINES).find(k => k !== sel.engine), n = s.mine.length - mine.length;
  const part = (title, rows, lit) => rows.length ? `<h3>${title}</h3><ul>${rows.map(m => pickModel(m, m.id === lit)).join('')}</ul>` : '';
  return part(`Scaricati · ${mine.length}`, mine, on)
    + (n ? `<button class="pick otherside" data-engine="${other}" data-k="otherside"><span class="t"><b>${n === 1 ? `1 modello scaricato per ${ENGINES[other]}` : `${n} modelli scaricati per ${ENGINES[other]}`}</b><span class="small muted">${n === 1 ? `Passa a ${ENGINES[other]} per vederlo` : `Passa a ${ENGINES[other]} per vederli`}</span></span>${pill(other)}</button>` : '')
    + part(`Scelti · ${chosen.length}`, chosen, on)
    + (rest.length && some && on ? `<button class="link" data-rest="1" data-k="rest" aria-expanded="${all}">${all ? 'Nascondi il resto' : `Tutto il resto per ${ENGINES[sel.engine]} (${rest.length})`}</button>` : '')
    + (all ? sectioned(rest).map(([t, l]) => part(t, l.map(g => g.list.find(m => m.id === sel.id) || g.best), sel.id)).join('') : '');
}

// ---------- riquadro ----------
const fold = (k, on, label) => `<button class="fold" data-fold="${esc(k)}" data-k="fold:${esc(k)}" aria-expanded="${on}" aria-label="${esc(label)}"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="${on ? 'M3 6l5 5 5-5' : 'M6 3l5 5-5 5'}"/></svg></button>`;
function fitLine(list) {
  const n = list.filter(m => ['ok', 'limite'].includes(m.fit.v)).length, has = v => list.some(m => m.fit.v === v);
  return n ? n === 1 ? `1 di ${list.length} entra` : `${n} di ${list.length} entrano` : has('lento') ? "Lento: legge dall'SSD" : has('?') ? 'Da misurare' : 'Nessuna entra';
}
function versionBox(m, name = shortName(m)) {
  const text = `${icon(m.fit.v)}<span class="t"><b>${esc(name)} ${m.is_new ? NEW : ''}${unofficial(m)}</b><span class="small muted">${VERDICT[m.fit.v][0]} · ${num(m.gib)} GiB${m.needs_update ? ` · <span>serve l'aggiornamento</span>` : ''}</span></span>`;
  return m.path ? `<div class="ver">${text}<span class="tag">${m.unofficial && !m.recipe ? 'tuo file' : 'sul PC'}</span></div>`
    : `<label class="ver"><input type="checkbox" data-choose="${esc(m.id)}" data-k="choose:${esc(m.id)}" ${isChosen(m) ? 'checked' : ''}>${text}</label>`;
}
function repoRow(list) {
  const repo = list[0].repo, on = unfolded.has(repo), full = unfolded.has(`+${repo}`), best = bestOf(list), name = familyName(repo), n = list.filter(isChosen).length;
  const rows = [...list].sort((a, b) => !!b.path - !!a.path || isChosen(b) - isChosen(a) || VERDICT[b.fit.v][2] - VERDICT[a.fit.v][2] || b.gib - a.gib), more = rows.length - SHOWN;
  return `<div class="repo">${fold(repo, on, `Versioni di ${name}`)}<div class="who"><b>${esc(name)} ${list.some(m => m.is_new) ? NEW : ''}</b><span class="small">${hub(repo, `${esc(repo.split('/')[1])} ↗`)}</span></div>${pill(list[0].engine)}
      <div class="sum">${icon(best.fit.v)}<span>${fitLine(list)}</span></div><div class="cnt">${n ? `${star}<span>${n === 1 ? '1 scelta' : `${n} scelte`}</span>` : `<span class="muted">${list.length === 1 ? '1 versione' : `${list.length} versioni`}</span>`}</div>
      ${on ? `<div class="vers">${(full ? rows : rows.slice(0, SHOWN)).map(m => versionBox(m)).join('')}${more > 0 ? `<button class="link" data-fold="${esc(`+${repo}`)}" data-k="more:${esc(repo)}">${full ? 'Mostra meno versioni' : more === 1 ? "Un'altra versione" : `Altre ${more} versioni`}</button>` : ''}</div>` : ''}</div>`;
}
function notOfficial(p) { // versioni che i due motori forse aprono, ma che Strata non ha tra i suoi modelli
  const n = p.left.reduce((s, l) => s + l.versions.length, 0);
  if (!n) return '';
  return `<div class="cannot"><p><b>${n === 1 ? '1 versione non è supportata ufficialmente da Strata' : `${n} versioni non sono supportate ufficialmente da Strata`}</b> <span class="muted">Strata ${esc(S.support.version)} non le ha nel suo catalogo: qui si vedono, ma non si possono scaricare.</span></p>
    <div class="nots">${[...p.left].sort((a, b) => b.versions.length - a.versions.length).map(l => { const k = `left ${l.repo}`, on = unfolded.has(k), name = familyName(l.repo), mine = l.versions.filter(v => S.settings.chosen.includes(`${l.repo}/${v}`)).length;
    return `<div>${fold(k, on, `Versioni di ${name} non supportate`)}<div><b>${esc(name)}</b><span class="small muted">${l.versions.length === 1 ? '1 versione' : `${l.versions.length} versioni`}${mine ? ` · ${mine === 1 ? "1 l'avevi scelta" : `${mine} le avevi scelte`}` : ''}</span>${on ? `<p class="small">${hub(l.repo, `${esc(l.repo.split('/')[1])} ↗`)}</p><ul class="small">${l.versions.map(v => `<li>${esc(shortName({ repo: l.repo, version: v }))}${S.support.why?.[`${l.repo}/${v}`] ? ` <span class="muted" translate="yes">${esc(S.support.why[`${l.repo}/${v}`])}</span>` : ''}</li>`).join('')}</ul>` : ''}</div></div>`; }).join('')}</div></div>`;
}
function strataLine(p) { // i modelli per Strata stanno nel suo catalogo: qui la strada per vederli
  if (!p.strata.length) return '';
  const n = p.strata.length, r = byRepo(p.strata).length;
  return `<div class="repo strata"><div class="who"><b>${n === 1 ? '1 versione nel catalogo di Strata' : `${n} versioni nel catalogo di Strata`}</b><span class="small muted">${r === 1 ? 'In 1 repository' : `In ${r} repository`}</span></div>${pill('strata')}<button class="btn" data-cat="author" data-name="${esc(p.strata[0].author)}" data-k="cat:author:${esc(p.name)}">Mostra in «Modelli di Strata»</button></div>`;
}
function cannotRun(p) {
  if (!p.hidden.length) return '';
  const by = [...Map.groupBy(p.hidden, h => familyName(h.repo, h.base)).entries()].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
  return `<div class="cannot"><p><b>${p.hidden.length === 1 ? '1 repository non si può usare da qui' : `${p.hidden.length} repository non si possono usare da qui`}</b> <span class="muted">Hanno un altro formato, o un modello che nessuno dei due motori carica in quel formato.</span></p>
    <div class="nots">${by.map(([name, l]) => { const k = `no ${p.name} ${name}`, on = unfolded.has(k);
    return `<div>${fold(k, on, `Repository di ${name}`)}<div><b>${esc(name)}</b><span class="small muted">${l.length === 1 ? `1 repository: ${esc(l[0].kind)}` : `${l.length} repository: ${[...new Set(l.map(h => esc(h.kind)))].join(', ')}`}</span>${on ? `<ul class="small">${l.map(h => `<li>${hub(h.repo, `${esc(h.repo.split('/')[1])} ↗`)} <span class="muted">${esc(h.kind)}</span></li>`).join('')}</ul>` : ''}</div></div>`; }).join('')}</div></div>`;
}
function followPanel() {
  const box = $('follow');
  box.hidden = sel.view !== 'cruscotto';
  if (box.hidden || editing()) return; // il nome che stai scrivendo resta
  const list = profiles(), p = list.find(x => low(x.name) === low(profile)) || list[0], { chosen } = shelves(), busy = live?.job.running && live.job.name === 'Cerca novità', typed = $('follow-name')?.value;
  const rank = l => VERDICT[bestOf(l).fit.v][2], some = l => l.some(isChosen);
  const top = `<div class="top"><h2>Repository che segui</h2><p class="muted">${list.length === 1 ? '1 profilo' : `${list.length} profili`}, ${chosen.length === 1 ? '1 versione scelta' : `${chosen.length} versioni scelte`}.${followOpen ? ' Le versioni che scegli compaiono tra i modelli e nella Mappa.' : ''}</p>
      ${followOpen ? '<button class="btn" data-scan="1" data-k="scan2">Cerca novità</button>' : ''}<button class="btn" data-follow="panel" data-k="follow:panel" aria-expanded="${followOpen}">${followOpen ? 'Nascondi' : 'Mostra'}</button></div>`;
  put(box, !followOpen ? top : `${top}<div class="fgrid"><div class="fcol">${list.map(x => { const n = [...x.runs.flat(), ...x.strata].filter(m => !m.path && isChosen(m)).length;
    return `<button class="prof" data-profile="${esc(x.name)}" data-k="prof:${esc(x.name)}" aria-pressed="${x === p}"><span><b translate="no">${esc(x.name)}</b><span class="small muted">${x.from}</span></span><span class="r"><b>${new Set([...x.runs.map(l => l[0].repo), ...x.strata.map(m => m.repo)]).size}</b><span class="small muted">di ${x.total} compatibili</span></span><span class="c">${n ? star + n : ''}</span></button>`; }).join('')}
      <form id="follow-form" class="add"><label for="follow-name">Segui un profilo o un repository</label><span><input id="follow-name" data-k="follow-name" placeholder="per esempio ukisai" maxlength="200" autocomplete="off" spellcheck="false" translate="no"><button class="btn" data-k="follow:add">Segui</button></span></form>
      <p class="small muted">Vale solo nel launcher: sul tuo profilo Hugging Face non cambia niente.</p>
      ${S.settings.mute.length ? `<div class="gone"><span class="small muted">Non segui più:</span>${S.settings.mute.map(n => `<button class="link" data-follow="on" data-name="${esc(n)}" data-k="back:${esc(n)}">Segui di nuovo ${esc(n)}</button>`).join('')}</div>` : ''}</div>
    <div class="fcol">${!p ? '<p class="muted">Ancora nessun elenco da Hugging Face. Premi «Cerca novità».</p>' : `<div class="line"><h3 translate="no">${esc(p.name)}</h3>${hub(p.name, 'Apri il profilo ↗')}${p.fixed ? '<span class="small muted">Il launcher lo legge sempre.</span>' : `<button class="link" data-follow="off" data-name="${esc(p.name)}" data-k="off:${esc(p.name)}">Smetti di seguire</button>`}</div>
      ${p.runs.sort((a, b) => some(b) - some(a) || rank(b) - rank(a) || familyName(a[0].repo).localeCompare(familyName(b[0].repo))).map(repoRow).join('')}
      ${strataLine(p)}
      ${p.total ? '' : `<p class="muted">${busy ? 'Leggo i repository…' : live?.waiting ? 'I repository si leggono appena finisce il lavoro in corso.' : 'Nessun repository trovato. Controlla il nome, poi premi «Cerca novità».'}</p>`}${notOfficial(p)}${cannotRun(p)}`}</div></div>`);
  if (typed && $('follow-name')) $('follow-name').value = typed;
}
async function followSave(path, body) {
  let saved = true;
  warning = '';
  try {
    S.settings = (await api(path, body)).settings;
    if (path === 'follow') { followPanel(); await reload(); live = await api('live'); }
  } catch (e) { warning = `Non salvato: ${e.message}`; saved = false; $('follow').shown = $('catalog').shown = null; } // la spunta torna com'era
  render();
  return saved;
}
document.addEventListener('click', async ev => {
  const d = ev.target.closest('button')?.dataset;
  if (!d) return;
  if (d.follow === 'panel') { followOpen = !followOpen; followPanel(); }
  else if (d.follow) {
    const on = d.follow === 'on', { name } = d;
    profile = on ? name : '';
    if (await followSave('follow', { name, on }) && document.activeElement === document.body) // il pulsante premuto non c'è più: il fuoco va al suo contrario
      [...$('follow').querySelectorAll('[data-follow]')].find(b => b.dataset.name === name)?.focus({ preventScroll: true });
  }
  else if (d.profile) { profile = d.profile; followPanel(); }
  else if (d.fold) { unfolded.delete(d.fold) || unfolded.add(d.fold); followPanel(); }
  else if (d.rest) { restOpen = !restOpen; render(); }
  else if (d.picked != null) { onlyPicked = !!d.picked; render(); }
});
document.addEventListener('change', ev => { const id = ev.target.dataset.choose; if (id) followSave('choose', { id, on: ev.target.checked }); });
document.addEventListener('submit', async ev => {
  if (ev.target.id !== 'follow-form') return;
  ev.preventDefault();
  const name = $('follow-name').value.trim(), before = profile;
  if (!name) return;
  profile = name.replace(/^(https?:\/\/)?(www\.)?huggingface\.co\//, '').split('/')[0];
  $('follow-name').value = '';
  if (await followSave('follow', { name, on: true })) return;
  profile = before;
  followPanel();
  $('follow-name').value = name;
});

// ---------- Mappa: i due motori in un elenco solo ----------
function mapList() {
  const { mine, chosen, rest } = shelves(), n = mine.length + chosen.length, few = onlyPicked && n > 0, w = x => pct(100 * x / AXIS), cap = w(S.hw.vram_gib || 0), on = lit([...mine, ...chosen]);
  const row = x => {
    const f = fitOf(x); // con i parametri scelti adesso, come nel Cruscotto
    let used = 0, cut = false;
    const bars = (f.vram == null ? [['table', x.gib || 0]] : parts(f)).map(([k, v]) => {
      const fits = Math.min(v, Math.max(0, AXIS - used)); used += v; cut ||= used > AXIS;
      return `<i class="${k}" style="width:${w(fits)}"></i>`;
    }).join('');
    return `<li><button class="maprow" ${target(x)} aria-pressed="${x.id === (on || sel.id)}" title="${esc(tip({ fit: f }))}">
      <span class="name">${icon(f.v)}<span>${esc(x.name)}<span class="small muted sub">${VERDICT[f.v][0]} · ${about(x)}</span></span></span>${pill(x.engine)}<span class="ends">${marks(x)}${x.path ? '<span class="tag">sul PC</span>' : isChosen(x) ? star : ''}</span>
      <span class="track">${bars}${cut ? '<svg class="cut" viewBox="0 0 22 28" aria-hidden="true"><path d="M4 28L12 0h7L11 28z" fill="var(--panel)"/></svg>' : ''}<span class="cap" style="left:${cap}"></span></span><b>${num(x.gib)}</b></button></li>`;
  };
  const part = (t, l) => l.length ? `<div><h3>${t}</h3><ul>${l.map(row).join('')}</ul></div>` : '';
  return `<section class="panel" aria-label="Mappa della memoria"><div class="line"><h2>Cosa gira su questo PC</h2><div class="seg" role="group" aria-label="Quali modelli mostrare">
      <button data-picked="1" data-k="picked:1" aria-pressed="${few}" ${n ? '' : 'disabled'}>Sul PC e scelti · ${n}</button><button data-picked="" data-k="picked:0" aria-pressed="${!few}">Tutti · ${n + rest.length}</button></div></div>${legend()}
    <p class="small muted">Valori in GiB. Con Basalt circa 3 GiB della scheda restano al contesto; nei conti di Strata entrano anche contesto e tabella n-gram. Le barre oltre ${AXIS} GiB sono tagliate. Per il modello scelto, con Strata, la memoria segue i parametri di adesso; per gli altri, quelli del profilo.</p>
    ${part('Sul PC', mine)}${part('Scelti', chosen)}${few ? '' : sectioned(rest).map(([t, l]) => part(t, l.map(g => g.list.find(x => x.id === sel.id) || g.best))).join('')}
    ${S.hw.vram_gib ? `<div class="maprow foot" aria-hidden="true"><span></span><span></span><span></span><span class="track"><span style="left:${cap}">La tua scheda: ${num(S.hw.vram_gib)}</span></span><span></span></div>` : ''}</section>`;
}
