'use strict';
// ---------- i modelli che il motore scelto supporta: il riquadro del Cruscotto. Strata li dice nel suo catalogo, Basalt nella versione installata ----------
let catOpen = false, catFamily = '', catWho = '', catFit = false; // catWho: '' tutti, 'mine' quelli che segui, altrimenti un autore
const QWEN38 = 'Qwen3.8 Flash Next';
const FAMILY = { qwen: QWEN38, swift: QWEN38, coder: QWEN38, unsloth: QWEN38, gyro: QWEN38, nvfp4: QWEN38, 'qwen4-35b-a3b': 'Qwen4 35B A3B', nemochonk: 'Mistral 5 Nano', glimmer: 'Muse Glimmer 1.5 30B', 'hy4-flash': 'Hy4 Flash', 'ling-3.2-air': 'Ling 3.2 Air' };
const onBasalt = () => sel.engine === 'basalt';
const catFamilyOf = m => m.engine === 'basalt' ? (m.model_id || m.name).replaceAll('-', ' ') : FAMILY[m.family] || (m.title || m.family || '').replaceAll('-', ' '); // una famiglia nuova si vede con il nome di Strata
const quantOf = m => m.pick ? ({ swift: 'Swift ', coder: 'Coder ' }[m.family] || '') + m.pick.model.replace('UkisAI-', '').replace('AD-Uncensored-', 'Uncensored ').replace('-abliterated', ' abliterated').replace(/^(GSQ-RCO-)?(CHiPS-)?/, (_, a, b) => (a ? 'GSQ-RCO ' : '') + (b ? 'CHiPS ' : '')) : m.engine === 'basalt' ? shortName(m) : m.name;
const strataRows = () => (S.engines.strata?.models || []).filter(m => m.pick || (m.path && m.family)); // quelle del catalogo, e i tuoi file già installati
const catModels = () => onBasalt() ? S.engines.basalt.models : strataRows();
const inList = m => m.engine === 'basalt' ? !!m.repo && !!m.version : !!m.pick; // gli altri sono file tuoi, o modelli senza un file pubblicato
const listedIn = l => l.filter(inList).length;
const fitsIn = l => l.filter(m => inList(m) && ['ok', 'limite'].includes(m.fit.v)).length;
const versionsText = n => n === 1 ? '1 versione' : `${n} versioni`;
const followed = () => new Set(profiles().map(p => low(p.name)));

const catAuthors = () => [...new Set(catModels().filter(m => m.repo).map(m => m.author))].sort((a, b) => a.localeCompare(b));
const whose = () => catWho === 'mine' || catAuthors().includes(catWho) ? catWho : ''; // un autore scelto per l'altro motore qui non c'è
function catRows() {
  const mine = followed(), who = whose();
  return catModels().filter(m => (!catFit || ['ok', 'limite'].includes(m.fit.v)) && (!who || (who === 'mine' ? mine.has(low(m.author)) : m.author === who)));
}
function catState() { // cosa manca, o cosa si può aggiornare
  const c = S.support, j = live?.job, card = (title, text, button = '') => `<div class="empty"><div><b>${title}</b><p class="muted">${text}</p></div>${button}</div>`;
  const get = text => `<button class="btn main" data-act="catalogue" data-k="a:catalogue">${text}</button>`;
  if (j?.running && j.name === 'Catalogo di Strata') return card('Scarico il catalogo di Strata', esc(j.text), '<button class="btn" data-cat="stop" data-k="cat:stop">Annulla</button>').replace('</p>', `</p><progress max="100" aria-label="Scarico il catalogo di Strata" ${j.pct == null ? '' : `value="${j.pct}"`}></progress>`);
  const broken = c.error ? `<div class="why" role="alert">${icon('no')}<p><b>Strata non ha dato l'elenco dei modelli. Premi «Aggiorna» per riprovare.</b> <span class="muted">${esc(c.error)}${c.version ? ". Qui sotto c'è l'ultimo letto." : ''}</span></p></div>` : '';
  if (c.waiting) return card('Chiedo a Strata cosa entra su questo PC', 'La prima volta può servire un minuto.');
  if (!c.version) return c.installed ? broken : broken + card("L'elenco dei modelli di Strata non c'è ancora", 'Per sapere quali modelli supporta, il launcher usa il componente ufficiale di Strata: 65 MB da GitHub, controllati con la loro impronta. Non installa Strata e non avvia niente.', get("Scarica l'elenco (65 MB)"));
  if (!catOpen) return broken;
  const now = esc(c.version), next = c.newer && esc(c.newer.replace(/^v/, ''));
  return broken + (c.installed ? '' : card('Puoi guardare e scegliere i modelli', "L'elenco vale per la scheda di questo PC. Per scaricare e avviare un modello serve Strata.", `<a class="btn" href="${GET.strata}" target="_blank" rel="noopener">Apri la pagina di Strata ↗</a>`))
    + (!next ? '' : c.installed ? card(`Il catalogo è quello della ${now}, ed è uscita la ${next}`, "Aggiorna Strata per avere anche i modelli nuovi. Fino ad allora l'elenco resta quello della versione installata, perché è quella che li carica.", S.engines.strata.update ? '<button class="btn main" data-act="update" data-on="strata" data-k="cat:update">Aggiorna Strata</button>' : '')
      : card(`Il catalogo è quello della ${now}, ed è uscita la ${next}`, "L'elenco nuovo prende il posto di questo.", get("Scarica l'elenco nuovo (65 MB)")));
}
function catNews() { // cosa hanno aggiunto o tolto le release di Strata
  const rows = S.support.news || [];
  if (!rows.length) return '';
  const known = new Map(strataRows().filter(m => m.pick).map(m => [`${m.repo}/${m.pick.model}`, m])), on = unfolded.has('news strata');
  const names = ids => [...Map.groupBy(ids, i => i.split('/').slice(0, 2).join('/'))].map(([repo, l]) => { const m = known.get(l[0]);
    return `${esc(m ? catFamilyOf(m) : familyName(repo))}, ${esc(repo.split('/')[0])}: <span translate="no">${l.map(i => esc(known.has(i) ? quantOf(known.get(i)) : shortName({ repo, version: i.split('/').slice(2).join('/') }))).join(', ')}</span>`; }).join('; ');
  const line = r => `${r.add.length ? `<span>Aggiunti: ${names(r.add)}</span>` : ''}${r.drop.length ? `<span>Tolti: ${names(r.drop)}</span>` : ''}`;
  return `<div class="what"><div class="line"><b>Cosa è cambiato nella ${esc(rows[0].tag.replace(/^v/, ''))}</b>${rows.length > 1 ? `<button class="link" data-cat="news" data-k="cat:news" aria-expanded="${on}">${on ? "Solo l'ultima" : 'Tutte le release'}</button>` : ''}</div><p class="small">${line(rows[0])}</p>
    ${on ? `<ul class="small">${rows.slice(1).map(r => `<li><b>${esc(r.tag.replace(/^v/, ''))}</b> <span class="muted">${shortDay(r.date)}</span>${line(r)}</li>`).join('')}</ul>` : ''}</div>`;
}
function catGrid() {
  const rows = catRows(), all = catModels(), who = whose(), mine = followed(), by = Map.groupBy(rows, catFamilyOf), names = [...by.keys()].sort((a, b) => listedIn(by.get(b)) - listedIn(by.get(a)) || a.localeCompare(b));
  const now = by.has(catFamily) ? catFamily : by.has(catFamilyOf(current() || {})) ? catFamilyOf(current()) : names[0], list = by.get(now) || [];
  const authors = catAuthors(), count = (l, vs, v) => { const n = l.filter(m => inList(m) && vs.includes(m.fit.v)).length; return n ? `<span title="${VERDICT[v][0]}">${icon(v)}${n}</span>` : ''; };
  const pickers = `<div class="pickers"><div class="seg" role="group" aria-label="Autori"><button data-catwho="" data-k="cat:all" aria-pressed="${!who}">Tutti gli autori · ${listedIn(all)}</button><button data-catwho="mine" data-k="cat:mine" aria-pressed="${who === 'mine'}">Solo quelli che segui · ${listedIn(all.filter(m => mine.has(low(m.author))))}</button></div>
    <select id="cat-author" data-k="cat:author" aria-label="Un autore solo"><option value="">Un autore…</option>${authors.map(a => `<option ${a === who ? 'selected' : ''} value="${esc(a)}">${esc(a)}</option>`).join('')}</select>
    <label class="chip"><input type="checkbox" id="cat-fit" data-k="cat:fit" ${catFit ? 'checked' : ''}>Solo quelli che entrano</label><span class="muted tot" role="status">${versionsText(listedIn(rows))}, ${fitsIn(rows) === 1 ? '1 entra' : `${fitsIn(rows)} entrano`}</span></div>`;
  if (!rows.length) return `${pickers}<p class="muted">Nessuna versione con questi filtri.</p>`;
  const fam = n => { const l = by.get(n), here = l.filter(m => m.path).length, stars = l.filter(m => !m.path && isChosen(m)).length;
    return `<button class="fam" data-family="${esc(n)}" data-k="fam:${esc(n)}" aria-pressed="${n === now}"><b translate="no">${esc(n)}</b><span class="n">${listedIn(l)}</span><span class="small muted">${count(l, ['ok', 'limite'], 'ok')}${count(l, ['lento'], 'lento')}${count(l, ['?'], '?')}${here ? `<span>${here} <span>sul PC</span></span>` : ''}${stars ? `<span>${star}${stars}</span>` : ''}</span></button>`; };
  const groups = [...Map.groupBy(list, m => m.author)].sort(([a, l], [b, k]) => mine.has(low(b)) - mine.has(low(a)) || k.length - l.length);
  return `${pickers}<div class="fgrid"><div class="fcol">${names.map(fam).join('')}</div><div class="fcol"><div class="line"><h3 translate="no">${esc(now)}</h3><span class="muted">${versionsText(listedIn(list))}, ${groups.length === 1 ? '1 autore' : `${groups.length} autori`}</span></div>
    ${groups.map(([a, l]) => `<div class="auth"><div class="line">${l[0].repo ? `<b translate="no">${esc(a)}</b>` : `<b>${l[0].version ? 'Autore sconosciuto' : 'Senza un file pubblicato'}</b>`}${mine.has(low(a)) ? '<span class="tag follows">lo segui</span>' : ''}</div>
      ${byRepo(l).map(r => `${r[0].repo ? `<span class="small">${hub(r[0].repo, `${esc(r[0].repo.split('/')[1])} ↗`)}</span>` : ''}<div class="vers">${r.map(m => m.version ? versionBox(m, quantOf(m)) : `<p class="small muted">${esc(m.fit.why)}</p>`).join('')}</div>`).join('')}</div>`).join('')}</div></div>`;
}
function catalogPanel() {
  const box = $('catalog'), basalt = onBasalt(), c = basalt ? S.engines.basalt : S.support, title = basalt ? 'Modelli di Basalt' : 'Modelli di Strata';
  box.hidden = sel.view !== 'cruscotto' || (basalt ? !c.models.length : !c);
  if (box.hidden) return;
  box.ariaLabel = title;
  const all = catModels(), show = basalt || c.version, chosen = all.filter(m => !m.path && isChosen(m)).length;
  const count = `${versionsText(listedIn(all))}, ${fitsIn(all) === 1 ? '1 entra' : `${fitsIn(all)} entrano`}${chosen ? `, ${chosen === 1 ? '1 scelta' : `${chosen} scelte`}` : ''}.`;
  const say = basalt ? catOpen ? 'I modelli che questa versione di Basalt sa caricare. Le versioni che scegli compaiono tra i modelli e nella Mappa.' : c.version ? `Basalt ${esc(c.version)}: ${count}` : count : !c.version ? '' : catOpen ? `Catalogo di Strata ${esc(c.version)}, letto il ${day(c.at)}. Le versioni che scegli compaiono tra i modelli e nella Mappa.`
    : `Catalogo di Strata ${esc(c.version)}: ${count}`;
  put(box, `<div class="top"><h2>${title}</h2><p class="muted">${say}</p>${catOpen ? '<button class="btn" data-scan="1" data-k="scan3">Cerca novità</button>' : ''}${show ? `<button class="btn" data-cat="panel" data-k="cat:panel" aria-expanded="${catOpen}">${catOpen ? 'Nascondi' : 'Mostra'}</button>` : ''}</div>${basalt ? '' : catState()}${catOpen && show ? catGrid() + (basalt ? '' : catNews()) : ''}`);
}
document.addEventListener('click', ev => {
  const d = ev.target.closest('button')?.dataset;
  if (!d) return;
  if (d.cat === 'stop') return $('job-stop').click();
  if (d.cat === 'panel') catOpen = !catOpen;
  else if (d.cat === 'news') unfolded.delete('news strata') || unfolded.add('news strata');
  else if (d.cat === 'author') { [catOpen, catWho, catFit] = [true, d.name, false]; if (onBasalt()) go({ engine: 'strata', id: '' }); }
  else if (d.catwho != null) catWho = d.catwho;
  else if (d.family) catFamily = d.family;
  else return;
  catalogPanel();
  if (d.cat === 'author') { $('catalog').scrollIntoView(); $('cat-author').focus({ preventScroll: true }); }
});
document.addEventListener('change', ev => {
  if (ev.target.id === 'cat-author') catWho = ev.target.value;
  else if (ev.target.id === 'cat-fit') catFit = ev.target.checked;
  else return;
  catalogPanel();
});
