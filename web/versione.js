'use strict';
// La versione del launcher: l'etichetta accanto al titolo, l'avviso quando ne esce una nuova, la finestra delle novità.
const UPGRADE = 'Aggiornamento del launcher';
const after = (a, b) => a.localeCompare(b, 'en', { numeric: true }) > 0;
// mentre si installa il launcher è chiuso: resta valido l'ultimo stato letto, e quando torna la pagina si ricarica da sola
const told = () => !!live?.job.running && live.job.name === UPGRADE;
const upgrading = () => told() || (lost && Date.now() - asked < 240000); // con Git si chiude prima che la pagina lo sappia
let goneAt = 0, asked = 0;

function launcherNote() {
  const r = S.release, j = live?.job, title = r.list[0]?.[LANG][0];
  goneAt = lost ? goneAt || Date.now() : 0;
  if (upgrading()) {
    if (goneAt && Date.now() - goneAt > 180000) return `<div class="line note new">${newsIcon('new')}<p><b>Il launcher non si è riaperto.</b> Aprilo tu come fai di solito. Se è ancora la ${esc(r.number)}, installa la versione nuova dalla sua pagina.</p><a class="btn" href="${esc(r.page)}" target="_blank" rel="noreferrer">Apri la pagina</a></div>`;
    const { pct, text } = told() ? j : { pct: null, text: 'Il launcher si riapre da solo' };
    const bar = `<progress max="100" ${pct == null ? '' : `value="${pct}"`} aria-label="Avanzamento dell'aggiornamento"></progress>`;
    return `<div class="line note work">${newsIcon('work')}<div class="grow"><p>${esc(text || UPGRADE)}</p>${bar}<p class="small muted">I motori accesi restano accesi.</p></div>${pct == null ? '' : '<button class="btn" data-stop-upgrade="1" data-k="stop-upgrade">Annulla</button>'}</div>`;
  }
  if (!r.next) return '';
  return `<div class="line note new">${newsIcon('new')}<p><b>È uscita la versione ${esc(r.next)} del launcher.</b> ${title ? `<span translate="no">${esc(title)}</span>` : ''}${j?.running ? '<br><span class="small muted">Si può aggiornare quando finisce il lavoro in corso.</span>' : ''}</p>
    <button class="btn" data-news="new" data-k="news">Leggi le novità</button>${upgradeButton('strip')}</div>`;
}
const upgradeButton = k => S.release.way ? `<button class="btn main" data-act="upgrade" data-k="upgrade:${k}">Aggiorna il launcher</button>` : `<a class="btn main" href="${esc(S.release.page)}" target="_blank" rel="noreferrer">Scaricala da GitHub</a>`;

function versionTag() {
  $('ver').textContent = S.release.number;
  $('ver').hidden = false;
  // aggiornato da poco: le novità si aprono da sole, una volta
  if (after(S.release.number, S.release.seen) && S.release.list.some(v => v.version === S.release.number) && !document.querySelector('dialog[open]')) showNews('seen');
}

const NEWS_OF = {
  new: v => after(v, S.release.number),
  seen: v => after(v, S.release.seen) && !after(v, S.release.number),
  this: v => v === S.release.number,
  all: () => true,
};
function showNews(which) {
  const r = S.release, list = r.list.filter(v => NEWS_OF[which](v.version)), d = $('news');
  const text = v => `<h3>${esc(v.version)} <span class="small muted">${v.date ? shortDay(v.date) : ''}</span></h3>${v[LANG].length ? `<ul translate="no">${v[LANG].map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : '<p class="muted">Nessuna nota per questa versione.</p>'}`;
  const big = which === 'new' ? r.next : r.number;
  d.innerHTML = `<div class="cover"><img src="${document.querySelector('link[rel=icon]').href}" alt=""><b>${esc(big)}</b><span>${{ new: 'Da installare', seen: 'Aggiornato' }[which] || 'Versione in uso'}</span></div>
    <div class="body"><h2 id="news-title">${which === 'all' ? 'Tutte le versioni' : "Cosa c'è di nuovo"}</h2>
    <div class="list" tabindex="0" role="region" aria-labelledby="news-title">${list.map(text).join('') || '<p class="muted">Le novità di questa versione non sono ancora state lette. Premi «Cerca novità» in fondo alla pagina.</p>'}</div>
    <div class="actions">${which !== 'all' && r.list.length > list.length ? '<button class="btn" data-news="all">Tutte le versioni</button>' : ''}<button class="btn ${which === 'new' ? '' : 'main'}" data-news="" autofocus>${which === 'new' ? 'Più tardi' : 'Chiudi'}</button>${which === 'new' ? upgradeButton('news') : ''}</div></div>`;
  if (!d.open) d.showModal();
  paintLive();
}
$('news').addEventListener('close', () => {
  if (S.release.seen === S.release.number) return;
  S.release.seen = S.release.number;
  api('seen', {}).catch(() => {}); // non salvato: si riapre la prossima volta
});
document.addEventListener('click', ev => {
  const b = ev.target.closest('button');
  if (!b) return;
  if (b.dataset.act === 'upgrade') asked = Date.now();
  if (b.id === 'ver') showNews('this');
  else if (b.dataset.news) showNews(b.dataset.news);
  else if (b.dataset.news === '' || (b.dataset.act === 'upgrade' && $('news').open)) $('news').close();
  else if (b.dataset.stopUpgrade) { b.disabled = true; api('cancel', {}).catch(() => {}); }
});
