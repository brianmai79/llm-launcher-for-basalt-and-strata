'use strict';
// La lingua della pagina. Il codice, il programma e i file salvati restano in italiano: in inglese si traduce qui, quando il testo entra nella pagina.
// Le frasi stanno in en.js; {} è un pezzo variabile, tradotto a sua volta.
const LANG = document.documentElement.lang === 'en' ? 'en' : 'it';
const LOCALE = LANG === 'en' ? 'en-GB' : 'it-IT';

const phrases = new Map(Object.entries(EN));
const asRule = ([it, en]) => {
  const [first, ...rest] = it.split('{}'), safe = x => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  return { test: new RegExp(`^${[first, ...rest].map(safe).join('(.*?)')}$`), en,
    open: rest.map((next, i) => (next === '' && i === rest.length - 1) || /^( [A-ZÈ]|»)/.test(next)), // qui può stare anche più di una frase
    quote: rest.map(next => next[0] === '»' && it.includes('segnalazione')) }; // il titolo di una segnalazione non si traduce
};
// prima le frasi con più parole proprie: «{} acceso in {} secondi» vince su «{} acceso»
const own = it => it.replaceAll('{}', '').trim().length, every = Object.entries(EN).filter(([it]) => it.includes('{}')).sort((a, b) => own(b[0]) - own(a[0]));
const rules = every.filter(([it]) => own(it) > 3).map(asRule), loose = every.filter(([it]) => own(it) <= 3).map(asRule); // «{} su {}» sta anche dentro frasi intere: vale per ultima
const whole = every.filter(([it]) => own(it) > 12).map(asRule); // le uniche che valgono per un testo che comincia con un percorso
// elenchi e frasi di fila: valgono solo se almeno un pezzo si traduce
const joints = ['. ', '; ', ' · ', ': ', ', ', ' → '];
const swapCase = s => s[0] === s[0].toLowerCase() ? s[0].toUpperCase() + s.slice(1) : s[0].toLowerCase() + s.slice(1);

const PATH = /^"?[A-Z]:\\/i; // un percorso, con quello che lo segue, resta com'è: «D:\Modelli e prove» è un nome
function apply(list, s) {
  for (const { test, en, open, quote } of list) {
    const found = test.exec(s);
    // un pezzo in mezzo alla frase non può contenerne un'altra
    if (!found || found.some((x, i) => i && !open[i - 1] && /\. [A-ZÈ]/.test(x))) continue;
    let n = 0;
    return en.replace(/\{\}/g, () => { const x = found[++n]; return quote[n - 1] ? x : /^\d+,\d{1,2}$/.test(x) ? x.replace(',', '.') : piece(x); });
  }
}
const phrase = s => phrases.has(s) ? phrases.get(s) : apply(rules, s);
const known = new Map();
function piece(s) {
  if (!/[a-zà-ù]/i.test(s)) return s;
  if (PATH.test(s)) return apply(whole, s) ?? s;
  if (known.size > 5000) known.clear(); // l'avanzamento di un download è un testo nuovo ogni secondo
  if (!known.has(s)) known.set(s, look(s));
  return known.get(s);
}
function look(s) {
  const bare = s.trim(), at = s.indexOf(bare), around = t => s.slice(0, at) + t + s.slice(at + bare.length);
  // la stessa frase può arrivare con o senza punto, e con l'iniziale maiuscola o minuscola
  for (const [t, back] of [[bare, x => x], [`${bare}.`, x => x.replace(/\.$/, '')], ...(bare.endsWith('.') ? [[bare.slice(0, -1), x => `${x}.`]] : [])]) {
    const same = phrase(t);
    if (same != null) return around(back(same));
    const other = phrase(swapCase(t));
    if (other != null) return around(back(other && t[0] === t[0].toLowerCase() === (other[0] !== other[0].toLowerCase()) ? swapCase(other) : other));
  }
  for (const j of joints) {
    const parts = bare.split(j);
    if (parts.length < 2) continue;
    const done = parts.map(piece);
    if (done.some((x, i) => x !== parts[i])) return around(done.join(j));
  }
  return around((!/[A-Z]:\\/i.test(bare) && apply(loose, bare)) || bare);
}
// gli spazi e gli a capo del codice non contano, ma un testo che non si traduce resta com'era
const tr = text => { const flat = text.replace(/\s+/g, ' '), en = piece(flat); return en === flat ? text : en; };

// ---------- la pagina ----------
const SPOKEN = ['aria-label', 'title', 'placeholder'];
function translate(node) {
  if (node.nodeType === 3) {
    if (node.parentElement?.closest('[translate=no], script, style')) return;
    // nei messaggi del lavoro ogni riga è una frase
    const now = node.parentElement?.tagName === 'PRE' ? node.data.split('\n').map(tr).join('\n') : tr(node.data);
    if (now !== node.data) node.data = now;
  } else if (node.nodeType === 1) {
    for (const a of SPOKEN) if (node.hasAttribute(a)) { const was = node.getAttribute(a), now = tr(was); if (now !== was) node.setAttribute(a, now); }
    node.childNodes.forEach(translate);
  }
}
if (LANG === 'en') {
  const watch = new MutationObserver(list => {
    for (const m of list) {
      if (m.type === 'childList') m.addedNodes.forEach(translate);
      else if (m.type === 'attributes') { const el = m.target, was = el.getAttribute(m.attributeName), now = was && tr(was); if (now !== was) el.setAttribute(m.attributeName, now); }
      else translate(m.target);
    }
    watch.takeRecords(); // le modifiche appena fatte qui non si traducono due volte
  });
  translate(document.body);
  watch.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: SPOKEN });
}

for (const b of document.querySelectorAll('[data-lang]')) b.setAttribute('aria-pressed', b.dataset.lang === LANG);
document.addEventListener('click', async ev => {
  const lang = ev.target.closest('[data-lang]')?.dataset.lang;
  if (!lang || lang === LANG) return;
  try { await api('settings', { lang }); location.reload(); } catch (e) { warning = `Non salvato: ${e.message}`; paintLive(); }
});
