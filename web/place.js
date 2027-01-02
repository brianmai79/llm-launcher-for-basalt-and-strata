'use strict';
// Dove salvare un modello: cartella, dischi prima e dopo, drafter.
let P = null, placeLate = false;

const canGet = m => m.downloadable && (!m.pick || S.support.installed) && (!m.path || m.newer) && m.fit.v !== 'no';

function openPlace(engine, id) {
  P = { engine, id, folder: '', keep: true };
  $('place').showModal();
  loadPlace(true);
}
async function loadPlace(both) {
  const p = P, asked = p.asked = (p.asked || 0) + 1, q = `engine=${p.engine}&id=${encodeURIComponent(p.id)}`;
  const fresh = () => P === p && p.asked === asked; // una risposta lenta non deve finire sotto un'altra scelta
  if (both) {
    p.inside = undefined;
    api(`format?${q}`).catch(() => ({ drafter: { how: '?' } })).then(r => { if (P === p && q.endsWith(encodeURIComponent(p.id))) { p.inside = r.drafter; renderPlace(); } });
  }
  p.busy = true;
  renderPlace();
  const got = await api(`place?${q}&folder=${encodeURIComponent(p.folder)}`).catch(e => ({ problem: e.message, folder: p.folder, drives: p.at?.drives || [], usual: p.at?.usual }));
  if (!fresh()) return;
  Object.assign(p, { at: got, folder: got.folder, busy: false });
  renderPlace();
}

// il drafter si scarica con il modello: qui si dice da dove arriva e quanto pesa
const partRow = (v, title, text, tag) => `<div class="part">${icon(v)}<span class="t"><b>${title}</b><span class="small muted">${text}</span></span><b>${tag}</b></div>`;
function toldParts(m, near) { // da dove arriva ogni file di una versione fuori dal catalogo di Strata
  const r = m.recipe, from = f => f.repo ? `Da ${hub(f.repo, `${esc(f.repo)} ↗`)}` : 'Lo usa già un altro Qwen4 di questo PC: non si scarica di nuovo.';
  const extra = (f, title) => f ? partRow('ok', title, from(f), f.bytes ? `+ ${num(f.bytes / 2 ** 30)} GiB` : 'Già qui') : '';
  return `<h3>Cosa scarico</h3><div class="parts" role="status">${partRow('ok', 'Modello già preparato per Strata', `Da ${hub(m.repo, `${esc(m.repo)} ↗`)}`, `${num(m.gib)} GiB`)}
    ${partRow('ok', 'Tokenizer e modello di chat', `Dal modello da cui nasce, ${hub(r.tokenizer.repo, `${esc(r.tokenizer.repo)} ↗`)}`, `+ ${num(r.tokenizer.files.reduce((s, f) => s + f.bytes, 0) / 1e6)} MB`)}
    ${near ? extra(near.table, 'Tabella n-gram') + extra(near.vision, 'Lettore di immagini') : partRow('?', 'Tabella n-gram e lettore di immagini', 'Controllo se sono già sul PC…', '')}
    ${m.ready?.dflash2 ? partRow('ok', 'Drafter: DFlash 2, già sul PC', 'È quello di Qwen4-35B-A3B. Parte spento: lo accendi nella voce Drafter.', 'Già qui')
    : partRow('?', 'Senza drafter', m.ready ? "L'autore non ne dà uno. Può usare DFlash 2 di Qwen4-35B-A3B, che però non è su questo PC." : "L'autore non ne dà uno.", '')}</div>
    <div class="why" role="note">${icon('limite')}<div><p><b>Strata non supporta ufficialmente questa versione.</b> <span class="muted">Potrebbe non caricarsi, o smettere di farlo dopo un aggiornamento.</span></p>${recipeBox(m)}</div></div>`;
}
function partsBox(m, d) {
  if (m.recipe) return toldParts(m, P.at?.near);
  const basalt = P.engine === 'basalt', gib = d?.bytes ? `+ ${num(d.bytes / 2 ** 30)} GiB` : '', last = 'Alla fine il launcher controlla che ci sia.';
  const [v, title, text, tag] = !d ? ['?', 'Drafter', basalt ? "Leggo l'inizio del file su Hugging Face…" : 'Chiedo a Strata…', '']
    : d.how === 'in' ? ['ok', `Drafter: ${esc(d.name)}, già dentro il file`, `${basalt ? "Letto dall'inizio del file su Hugging Face" : 'Strata lo prende dal file del modello'}: non c'è altro da scaricare.`, 'Incluso']
    : d.how === 'none' ? ['?', 'Senza drafter', basalt ? 'Questo file non ne ha uno.' : 'Su questa scheda Strata non lo usa.', '']
    : d.how === '?' ? ['?', 'Drafter da verificare', basalt ? "L'inizio del file non si è letto: lo controllo dopo il download." : "Strata non dice prima se c'è e quanto pesa. Se serve, lo scarica durante l'installazione.", '']
    : gib && d.included ? ['ok', `Drafter: ${esc(d.name)}, compreso nel totale`, d.how === 'make' ? `Strata lo scarica e lo prepara con il modello. ${last}` : `Strata lo scarica insieme al modello. ${last}`, 'Incluso']
    : !gib ? ['ok', `Drafter: ${esc(d.name)}, già sul PC`, 'Non si scarica di nuovo.', 'Già qui']
    : ['ok', `Drafter: ${esc(d.name)}, scaricato insieme al modello`, d.how === 'make' ? `Strata lo scarica e lo prepara. ${last}` : last, gib];
  const part = partRow;
  return `<h3>Cosa scarico</h3><div class="parts" role="status">${part('ok', 'Modello', esc(m.version), `${num(m.gib)} GiB`)}${part(v, title, text, tag)}</div>`;
}
function driveRow(d, fixed) {
  const w = n => pct(100 * n / d.total), size = `${num(Math.round(d.total))} GiB`;
  const note = [d.download && `${num(d.download)} GiB da scaricare qui`, d.copy && `${num(d.copy)} GiB preparati da Strata`, d.removable && 'se lo stacchi, il modello non si avvia'].filter(Boolean).join(' · ') || 'non cambia';
  return `<button class="drive" data-folder="${esc(d.folder)}" data-k="drive:${d.name}" aria-pressed="${d.here}" ${fixed ? 'disabled' : ''}>
    <span class="who"><b>${esc(d.name)}</b><span class="small muted">${d.label ? `<span translate="no">${esc(d.label)}</span> · ` : ''}${esc([d.removable && 'rimovibile', size].filter(Boolean).join(' · '))}</span></span>
    <span class="use"><span class="bar"><i class="table" style="width:${w(d.total - d.before)}"></i><i class="vram" style="width:${w(d.download)}"></i><i class="ram" style="width:${w(d.copy)}"></i></span><span class="small muted">${note}</span></span>
    <span class="left"><span class="muted">${num(d.before)} → </span><b class="${d.after < 5 ? 'bad' : ''}">${num(d.after)}</b><span class="small muted">GiB liberi, prima e dopo</span></span></button>`;
}

function renderPlace() {
  if (!P || !$('place').open) return;
  if (placeLate = pressed) return; // il clic in corso arriva al suo pulsante
  const all = S.engines[P.engine].models, m = all.find(x => x.id === P.id);
  if (!m) return $('place').close();
  const at = P.at || { drives: [] }, here = at.drives.find(d => d.here), copy = at.drives.find(d => d.copy), list = all.filter(x => x.group === m.group && canGet(x));
  const text = !here || at.problem ? '' :
    `${num(here.download)} GiB in ${esc(at.target)}${copy ? `, poi circa ${num(copy.copy)} GiB che Strata prepara su ${copy.name}` : ''}. Il download parte solo se dopo restano almeno 5 GiB liberi.
     ${m.pick && at.folder !== at.usual ? 'In una cartella nuova Strata può riscaricare anche i file che i suoi modelli hanno in comune.' : ''}`;
  const active = document.activeElement?.dataset?.k;
  $('place').innerHTML = `<div class="head"><div><h2 id="place-title">Scarica ${esc(m.name)}</h2><p class="muted">${ENGINES[P.engine]} · ${esc(m.author)} · ${repoLink(m, 'pagina del repository')}</p></div>
      ${list.length > 1 ? `<label class="version"><span class="muted">Versione</span><select id="place-version" data-k="place-version">${list.map(x => `<option value="${esc(x.id)}" ${x === m ? 'selected' : ''}>${esc(x.version)} · ${num(x.gib)} GiB</option>`).join('')}</select></label>` : `<p class="muted">${esc(m.version)} · ${num(m.gib)} GiB</p>`}</div>
    ${doubtBox(m)}
    ${partsBox(m, P.inside || at.drafter)}
    <h3>Dove lo salvo</h3>
    ${at.fixed ? '<p class="muted">Prende il posto della versione che hai già, nella stessa cartella.</p>' : `<div class="folder"><label><span class="muted">Cartella</span><input id="place-folder" data-k="place-folder" value="${esc(P.folder)}" autocomplete="off" spellcheck="false"></label>
      <button class="btn" id="place-browse" data-k="place-browse">Sfoglia…</button><button class="btn" id="place-usual" data-k="place-usual">Cartella solita</button></div>
    <label class="check"><input type="checkbox" id="place-keep" data-k="place-keep" ${P.keep ? 'checked' : ''}>Usa questa cartella anche per i prossimi modelli ${ENGINES[P.engine]}</label>`}
    ${at.problem ? `<div class="why" role="alert">${icon('no')}<p><b>${esc(at.problem[0].toUpperCase() + at.problem.slice(1))}.</b></p></div>` : ''}
    <div class="drives" role="group" aria-label="Dischi">${at.drives.map(d => driveRow(d, at.fixed)).join('')}</div>
    <div class="legend"><span><i class="table"></i>Già occupato</span><span><i class="vram"></i>File da scaricare</span>${copy ? `<span><i class="ram"></i>Copia che Strata prepara, sempre su ${copy.name}</span>` : ''}</div>
    <div class="line"><p class="muted">${text}</p><span class="actions"><button class="btn" id="place-no" data-k="place-no">Annulla</button>
      <button class="btn main" id="place-go" data-k="place-go" ${at.problem || !here || P.busy || P.inside === undefined ? 'disabled' : ''}>${here ? `Scarica ${num(here.download)} GiB su ${here.name}` : 'Scarica'}</button></span></div>`;
  [...$('place').querySelectorAll('[data-k]')].find(x => x.dataset.k === active)?.focus({ preventScroll: true });
}

async function browsePlace() {
  const p = P;
  try {
    const { folder } = await api('browse', { folder: p.folder });
    if (P === p && folder) { p.folder = folder; await loadPlace(); }
  } catch (e) { if (P === p) { p.at = { ...p.at, problem: e.message }; renderPlace(); } }
}
$('place').addEventListener('close', () => { P = null; });
$('place').addEventListener('click', ev => {
  const b = ev.target.closest('button');
  if (!b || !P) return;
  if (b.dataset.folder) { P.folder = b.dataset.folder; loadPlace(); }
  else if (b.id === 'place-usual') { P.folder = P.at?.usual || ''; loadPlace(); }
  else if (b.id === 'place-browse') browsePlace();
  else if (b.id === 'place-no') $('place').close();
  else if (b.id === 'place-go') { const { engine, id, folder, keep } = P; $('place').close(); act('download', engine, id, { folder, keep }); }
});
$('place').addEventListener('change', ev => {
  const t = ev.target;
  if (t.id === 'place-keep') P.keep = t.checked;
  else if (t.id === 'place-folder') { P.folder = t.value; loadPlace(); }
  else if (t.id === 'place-version') { P.id = t.value; if (!hiding()) go({ id: t.value }); loadPlace(true); }
});
