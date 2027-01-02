'use strict';
// La memoria del PC e la catena motore, modello, harness: a che punto è e cosa farà «Avvia».
let fileOpen = false, fileLines = null, fileFor = '', copied = false;

// ---------- memoria ----------
const meter = (name, used, total, cls, more = '') => total ? `<div class="meter"><p><b>${esc(name)}</b><span class="muted">${num(total)} GiB${more}</span></p>
  <span class="gauge" role="img" aria-label="${esc(name)}: ${num(used)} GiB usati, ${num(total - used)} liberi"><i class="${cls}" style="width:${pct(100 * used / total)}"></i><i class="free"></i></span>
  <p><span><i class="key ${cls}"></i>${num(used)} usati</span><b><i class="key free"></i>${num(total - used)} liberi</b></p></div>` : `<p><b>${esc(name)}</b> non rilevata</p>`;
const meters = h => meter((h.gpu || 'Scheda video').replace(/^NVIDIA GeForce /, '').replace(/ GPU$/, ''), h.vram_used_gib, h.vram_gib, 'vram', h.watt ? `, ${h.watt} W` : '') + meter('RAM', h.ram_used_gib, h.ram_gib, 'ram');

// ---------- percorso ----------
// ogni riga: [stato, titolo, spiegazione]; ok = fatto, busy = in corso, warn = tocca a te, wait = non ancora
function motorRow(k) {
  const on = live.on[k], job = live.job.running && live.job.engine === k ? live.job.name : '';
  if (job.startsWith('Prova di ')) return ['busy', live.job.plan?.runs.find(r => r.combos.some(c => c.state === 'run'))?.name || job.slice(9), 'Acceso solo per la prova'];
  if (job.startsWith('Avvio di ') && !(on && live.job.text.startsWith('Carico '))) return ['busy', job.slice(9), 'Si sta caricando'];
  if (!on) return ['wait', 'Nessun modello acceso', `${ENGINES[k]} è spento`];
  if (!on.slug) return ['wait', `${ENGINES[k]} è acceso`, on.mine ? 'Non è ancora pronto' : 'Il modello non si legge da qui'];
  return ['ok', on.slug, `Acceso su ${ENGINES[k]}${on.context ? `, contesto ${size(on.context)}` : ''}${on.mine ? '' : ', non avviato da qui'}`];
}
// l'harness scelto: hanno tutti lo stesso stato, ognuno con il suo file. Pi e Claude Code stanno solo nel terminale
const HARNESS = { codex: 'Codex Desktop', terminal: 'Codex nel terminale', opencode: 'OpenCode Desktop', opencode_terminal: 'OpenCode nel terminale', pi: 'Pi', claude: 'Claude Code' };
const TOOLS = { Codex: ['codex', 'terminal'], OpenCode: ['opencode', 'opencode_terminal'], Pi: ['pi'], 'Claude Code': ['claude'] };
let harness = 'codex', kept = false;
const isOc = () => TOOLS.OpenCode.includes(harness), tool = () => Object.keys(TOOLS).find(t => TOOLS[t].includes(harness)), solo = () => TOOLS[tool()].length === 1;
const has = t => TOOLS[t].some(id => live.harness[id]);
const conf = () => live[TOOLS[tool()][0]], fileName = () => conf().path.split(/[\\/]/).pop();
const slot = id => id === 'codex' || id === 'opencode' ? 'app' : 'terminal';
const starting = () => live.job.running && live.job.name.startsWith('Avvio di ') && !!live.job.harness;
function keepHarness() { // quella dell'ultima volta, se c'è ancora
  if (!kept && S?.settings) { kept = true; if (live.harness[S.settings.harness]) harness = S.settings.harness; }
  if (starting()) harness = live.job.harness; // durante l'avvio si vede quello che si sta avviando
  else if (!live.harness[harness]) harness = Object.keys(HARNESS).find(id => live.harness[id]) || 'codex';
}
const APP = { chiusa: ['wait', 'Chiusa'], aperta: ['wait', 'Aperta'], pronta: ['wait', 'Aperta'], vecchia: ['wait', 'Aperta'] };
const plainRows = () => { const c = conf(), male = t => t.replace(/a$/, 'o'), [app, shell = app] = TOOLS[tool()]; // aperto o chiuso, senza dire con quale modello
  return [[HARNESS[app], ...harness === 'codex' || harness === 'terminal' ? APP[c.app] : APP[c.app].map(male)], [HARNESS[shell], ...APP[c.terminal].map(male)]]; };
function route() {
  const c = conf(), on = live.on, job = live.job.running ? live.job.name : '', ready = Object.keys(ENGINES).filter(k => on[k]?.slug);
  const same = k => c.provider === k && c.model === on[k].slug, n = ready.find(same) || ready.find(k => k === sel.engine) || ready[0];
  const [app, shell] = plainRows();
  const out = (file, to = [], a = app, s = shell) => ({ file, to, app: a, shell: s, linked: file[0] });
  if (job.startsWith('Prova di ')) return out(['wait', 'Durante la prova resta com\'è']);
  if (job.startsWith('Avvio di ')) return out(['busy', 'Si aggiorna quando il modello è pronto']);
  if (!n) return out(['wait', ENGINES[c.provider] ? `Il modello scritto qui sta su ${ENGINES[c.provider]}, che è spento` : 'Avvia un modello: il launcher lo scrive qui']);
  const error = c.errors[n];
  const a = { pronta: ['ok', 'Aperta, usa questo modello'], chiusa: ['wait', 'Chiusa: aprila, parte con questo modello'], vecchia: ['warn', 'Da riaprire: usa ancora il modello di prima'],
    aperta: ['wait', 'Aperta. Se vedi un altro modello, riaprila'] };
  const s = { pronta: ['ok', 'Aperto, usa questo modello'], chiusa: ['wait', 'Chiuso'], vecchia: ['warn', 'Da riaprire: usa ancora il modello di prima'], aperta: ['wait', 'Aperto. Se vedi un altro modello, riaprilo'] };
  const session = { pronta: ['ok', 'Aperto: usa una sessione nuova'], chiusa: ['wait', 'Chiuso'] }; // OpenCode rilegge il file da solo
  const now = isOc() ? [[HARNESS.opencode, ...session[c.app]], [HARNESS.opencode_terminal, ...session[c.terminal]]] : solo() ? [app, app].map(x => [x[0], ...s[c.app]]) : [[HARNESS.codex, ...a[c.app]], [HARNESS.terminal, ...s[c.terminal]]];
  if (!same(n) || error) return out(['warn', error || `Indica un altro modello: premi «Allinea ${tool()}»`], ready, ...(same(n) && !failed(n) ? now : []));
  return out(['ok', `Allineato${c.at ? ` il ${day(c.at * 1000)}` : ''}`], ready, ...now);
}
const SIGN = { ok: '<circle cx="8" cy="8" r="8" fill="var(--ok)"/><path d="M4.5 8.4l2.4 2.4L11.6 5.6" stroke="var(--bg)" stroke-width="2"/>', warn: '<circle cx="8" cy="8" r="8" fill="var(--limite)"/><path d="M8 4v4.6M8 11.6v.1" stroke="var(--bg)" stroke-width="2.2"/>',
  wait: '<circle cx="8" cy="8" r="7" stroke="var(--edge)" stroke-width="1.6"/>', busy: '<circle cx="8" cy="8" r="6.8" stroke="var(--line)" stroke-width="2.4"/><path d="M8 1.2a6.8 6.8 0 0 1 6.8 6.8" stroke="var(--ink)" stroke-width="2.4"/>' };
const sign = s => `<svg class="sign ${s}" viewBox="0 0 16 16" fill="none" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${SIGN[s]}</svg>`;
const row = ([s, title, text], cls = '') => `<div class="row ${cls}">${sign(s)}<div><b>${esc(title)}</b><p class="muted">${esc(text)}</p></div></div>`;

const engineSeg = () => `<div class="seg" role="group" aria-label="Motore">${Object.entries(ENGINES).map(([n, t]) => { const k = news(n);
  return `<button data-engine="${n}" style="--h:${RING[n]}" data-k="engine:${n}" aria-pressed="${n === sel.engine}"${k ? ` class="${k}"` : ''}>${t}${S.engines[n].version ? ` <span class="v" translate="no">${esc(S.engines[n].version)}</span>` : ''}${k ? ` <span class="badge">${newsIcon(k)}${NEWS[k][0]}</span>` : ''}</button>`; }).join('')}</div>`;
const harnessRow = r => slot(harness) === 'app' ? r.app : r.shell;
// i quattro segni: cosa è già vero adesso per il modello scelto; mentre si avvia, a che punto è
const STEPS = ['engine', 'model', 'config', 'harness'];
const isOn = (on, m) => !!on?.slug && (on.id ? on.id === m.id : on.slug === m.version?.toLowerCase());
const sameModel = m => isOn(live.on[sel.engine], m);
function firstHash(on) { // si apre su ciò che è acceso
  const k = Object.keys(ENGINES).find(n => on[n]?.slug);
  return k ? '#' + [k, S.engines[k].models.find(m => isOn(on[k], m))?.id || '', 'cruscotto'].map(encodeURIComponent).join('/') : '';
}
const changed = () => { const was = live.on[sel.engine]?.values; return !!was && params.some(p => p.key in was && was[p.key] !== p.value); }; // valgono solo dal prossimo avvio
const loadedNow = m => sameModel(m) && !changed();
const failed = k => !!conf().errors[k] && !conf().errors[k].includes('Attenzione:'); // un avviso non ferma niente
const written = m => sameModel(m) && conf().provider === sel.engine && conf().model === live.on[sel.engine].slug;
function stages(m) {
  const k = sel.engine, on = live.on[k], r = route(), c = conf(), j = live.job, h = harnessRow(r), mine = sameModel(m), late = mine && changed(), match = written(m), error = mine && c.errors[k], trial = j.running && j.engine === k && j.name.startsWith('Prova di ');
  const file = match ? `${fileName()} allineato` : `${fileName()} da allineare`, blind = error && error.startsWith(`${tool()} non vede il modello`), step = j.running && j.engine === k && j.name === `Avvio di ${m.name}` ? STEPS.indexOf(j.step) : -1;
  const out = [[on ? 'ok' : 'wait', on ? `${ENGINES[k]} acceso` : `${ENGINES[k]} è spento`, trial ? 'Acceso solo per la prova' : on ? `${on.context ? `Contesto ${size(on.context)}` : 'Sta caricando'}${on.mine ? '' : ', non avviato da qui'}` : 'Si accende con «Avvia»'],
    [late ? 'warn' : mine ? 'ok' : on?.slug ? 'warn' : 'wait', late ? 'Parametri cambiati' : mine ? 'Modello caricato' : on?.slug ? 'È caricato un altro modello' : 'Modello da caricare', late ? 'Premi «Avvia» per ricaricare il modello' : mine || !on ? m.name : on.slug || (on.mine ? 'Non è ancora pronto' : 'Il modello non si legge da qui')],
    blind ? ['warn', `${tool()} non vede il modello`, 'Il file è scritto, ma il modello non è nel suo elenco'] : [error ? 'warn' : match ? 'ok' : 'wait', file, error || (match ? r.file[1] : c.model ? `Adesso indica ${c.model}` : 'Nessun modello scritto nel file.')],
    [match && !failed(k) ? h[1] : 'wait', h[0], !live.harness[harness] ? 'Non installato' : match && !failed(k) ? h[2] : blind ? 'Non aperto: userebbe un altro modello' : 'Si apre dopo il modello']];
  if (step < 0) return out;
  const done = [[`${ENGINES[k]} acceso`, ''], ['Modello caricato', m.name], [`${fileName()} allineato`, '']], now = [`Accendo ${ENGINES[k]}`, 'Carico il modello', `Scrivo ${fileName()}`, `Apro ${h[0]}`][step];
  return out.map((x, i) => i < step ? ['ok', ...done[i]] : i > step ? ['wait', x[1], i === 3 ? 'Si apre dopo il modello' : x[2]] : ['busy', now, i === 1 && j.pct != null ? `${Math.round(j.pct)}%` : i === 2 || !j.text || j.text === now ? 'Un momento' : j.text]);
}
// quanto va il modello acceso: la richiesta in corso o, a riposo, l'ultima
let speed = null;
const onTrial = () => live.job.running && live.job.name.startsWith('Prova di '); // la prova misura da sé: non la si disturba
function paceBox(k) {
  if (!speed || speed.of !== k || !live.on[k]?.slug || onTrial()) return '';
  const cell = (now, title, value, none, tip) => `<div class="pace${now ? ' now' : ''}" title="${tip}"><p><i aria-hidden="true"></i>${title}</p>${value ? `<b>${num(value < 10 ? value : Math.round(value))}</b> <span class="muted">token/s</span>` : `<span class="muted">${none}</span>`}</div>`;
  const r = speed.state === 'read', w = speed.state === 'write';
  return `<div class="paces">${cell(r, r ? 'Legge' : 'Lettura', speed.read, r ? 'misuro' : 'da misurare', 'Prefill: quanto in fretta il modello legge la richiesta. È la media della richiesta.')}${cell(w, w ? 'Scrive' : 'Scrittura', speed.write, r ? 'in attesa' : w ? 'misuro' : 'da misurare', 'Quanto in fretta il modello scrive la risposta, ragionamento compreso.')}</div>
    <p class="muted">${r ? 'Legge la richiesta' : w ? 'Scrive la risposta' : speed.read || speed.write ? 'Ultima richiesta' : 'Ancora nessuna richiesta'}</p>`;
}
const paintPace = () => $('pace') && put($('pace'), paceBox(sel.engine));
async function pulse() {
  const k = sel.engine;
  const got = !document.hidden && live?.on[k]?.slug && !onTrial() ? await api(`speed?engine=${k}`).catch(() => ({})) : {}; // se il launcher non risponde lo dice già tick
  speed = got.speed ? { of: k, ...got.speed } : null;
  if (live) paintPace();
  setTimeout(pulse, 1000);
}
function todo(m) { // cosa farà «Avvia»: soltanto quello che manca
  const loaded = loadedNow(m), h = harnessRow(route())[0], state = conf()[slot(harness)], out = [];
  if (!loaded) out.push(...Object.keys(ENGINES).filter(n => live.on[n]).map(n => `spegne ${ENGINES[n]}`), `carica ${m.name}`);
  if (!written(m) || failed(sel.engine)) out.push(`allinea ${fileName()}`);
  // i Codex già aperti nel terminale restano: se ne apre uno nuovo
  if (isOc()) { if (state === 'chiusa') out.push(`apre ${h}`); } // aperto basta una sessione nuova
  else if (live.harness[harness] && (!loaded || !written(m) || state !== 'pronta')) out.push(`${harness === 'codex' && state !== 'chiusa' ? 'chiude e riapre' : 'apre'} ${h}`);
  return out;
}
function harnessBox(m) {
  const [app, shell] = written(m) ? (r => [r.app, r.shell])(route()) : plainRows(); // «questo modello» è quello scelto
  const lost = Object.keys(TOOLS).filter(t => !has(t) && !(t === 'OpenCode' && live.opencode.old));
  return `<div class="seg" role="group" aria-label="Harness">${Object.keys(TOOLS).map(t => `<button data-tool="${TOOLS[t][0]}" data-k="tool:${t}" aria-pressed="${t === tool()}" ${has(t) ? '' : 'disabled'}>${t}</button>`).join('')}</div>
    ${lost.length ? `<p class="small muted">Non trovati su questo PC: ${lost.join(', ')}</p>` : ''}${live.opencode.old ? '<p class="small muted">Aggiorna OpenCode: serve la versione 2.</p>' : ''}
    <div role="group" aria-label="${tool()}">${TOOLS[tool()].map(id => {
    const x = slot(id) === 'app' ? app : shell, ready = live.harness[id];
    return `<button class="pick" data-harness="${id}" data-k="harness:${id}" aria-pressed="${id === harness}" ${ready ? '' : 'disabled'}><span class="radio" aria-hidden="true"></span><span class="t"><span class="n">${slot(id) === 'app' ? 'Desktop' : 'Nel terminale'}</span><span class="small muted">${ready ? esc(x[2]) : 'Non installato'}</span></span></button>`; }).join('')}</div>`;
}
function launchBox(m) {
  const k = sel.engine, plan = todo(m), busy = live.job.running && live.job.engine === k, stop = !m.path ? 'Prima scarica il modello.' : fitOf(m).v === 'no' ? m.fit.v === 'no' ? 'Questo modello è troppo grande per questo PC.' : 'Con questi parametri il modello non entra in questo PC.' : m.needs_update ? `Prima aggiorna ${ENGINES[k]}.` : '';
  const look = busy || stop ? '' : plan.length ? ' ready' : ' done'; // ready lampeggia: le tre scelte ci sono, manca solo il clic
  return `<button class="btn main${look}" data-act="start" data-on="${k}" data-id="${esc(m.id)}" data-off="${stop || !plan.length ? 1 : ''}" data-k="a:start">${look === ' done' ? 'Avviato' : 'Avvia'}</button>
    ${busy ? '<p class="small muted">In corso…</p>' : stop ? `<p class="small muted">${stop}</p>` : plan.length ? `<ul class="small">${plan.map(p => `<li>${esc(p[0].toUpperCase() + p.slice(1))}</li>`).join('')}</ul>` : '<p class="small muted">Tutto pronto.</p>'}`;
}
const OWN = { pi: 'Il launcher aggiunge qui il modello e apre Pi su quello. Il modello predefinito di Pi non cambia.', claude: 'Questo file è del launcher e vale solo per la finestra che apre lui. Le tue impostazioni di Claude Code non cambiano.' };
const cliNote = c => `<p class="small muted">${OWN[harness]}</p>${c.command ? `<p class="small">Per aprirlo in un'altra cartella, scrivi lì questo comando:</p><pre class="mono code" translate="no">${esc(c.command)}</pre>` : ''}`;
function closing() {
  if (!Object.values(live.on).some(o => o?.mine)) return '';
  const again = live.codex.app !== 'chiusa' && ENGINES[live.codex.provider] ? '<p class="small muted">Codex Desktop è aperto: poi riaprilo.</p>' : '';
  return `<p class="small muted">Se chiudi questa finestra, il modello si spegne e gli harness tornano alle tue impostazioni.</p>${again}`;
}
// colorato solo con un modello caricato: l'app di Strata tiene la porta anche senza
const stopBtn = n => live.on[n] ? `<button class="btn ${live.on[n].slug ? 'halt' : ''}" data-act="stop" data-on="${n}" data-k="off:${n}">Spegni ${ENGINES[n]}</button>` : '';
function routeBar() {
  if (!live?.codex) return;
  keepHarness();
  const m = S && current(), r = route(), c = conf(), k = sel.engine, others = Object.keys(ENGINES).filter(x => x !== k && live.on[x]);
  const aligned = r.linked === 'ok', values = harness === 'pi' ? [['"id"', c.model && `"${c.model}"`], ['"baseUrl"', c.url && `"${c.url}"`], ['"apiKey"', c.key && '***'], ['"contextWindow"', c.context]].filter(v => v[1])
    : harness === 'claude' ? [['"ANTHROPIC_MODEL"', c.model && `"${c.model}"`], ['"ANTHROPIC_BASE_URL"', c.url && `"${c.url}"`], ['"ANTHROPIC_AUTH_TOKEN"', c.key && '***'], ['"CLAUDE_CODE_MAX_CONTEXT_TOKENS"', c.context && `"${c.context}"`]].filter(v => v[1])
    : isOc() ? [['"model"', c.model && `"${c.provider}/${c.model}"`], ['"baseURL"', c.url && `"${c.url}"`], ['"apiKey"', c.key && '***'], ['"context"', c.context]].filter(v => v[1]) : [['model', c.model && `"${c.model}"`], ['model_provider', c.provider && `"${c.provider}"`], ['model_context_window', c.context]].filter(v => v[1]);
  const h = harnessRow(r), s = m ? stages(m).map(x => row(x)) : [row(motorRow(k)), '', row([r.file[0], `${fileName()} di ${tool()}`, r.file[1]]), row([h[1], h[0], h[2]])], buttons = `<div class="actions"><button class="btn" id="file-show" data-k="file-show" aria-expanded="${fileOpen}" aria-controls="file">${fileOpen ? 'Nascondi il file' : 'Mostra il file'}</button>${r.to.map(n => `<button class="btn ${aligned ? '' : 'main'}" data-act="align" data-on="${n}" data-k="align:${n}">Allinea ${tool()}${r.to.length > 1 ? ` a ${ENGINES[n]}` : ''}</button>`).join('')}</div>`;
  const lines = `<p class="mono" translate="no">${esc(c.path)}</p>${values.length ? `<pre class="mono code">${values.map(([n, v]) => esc(`${n}${n[0] === '"' ? ':' : ' ='} ${v}`)).join('\n')}</pre>` : '<p class="muted">Nessun modello scritto nel file.</p>'}`;
  const offs = `<div class="actions">${stopBtn(k)}${others.map(stopBtn).join('')}</div>${closing()}`, rest = [r.app, r.shell].filter(x => x[0] !== harnessRow(r)[0]).map(x => row([x[1], x[0], x[2]])).join('');
  // nel Cruscotto motore, harness e file hanno i loro riquadri; nelle altre viste stanno qui
  if (!$('g-engine')) { s[0] += others.map(n => row(motorRow(n))).join('') + offs; s[2] += lines + buttons; s[3] += rest; }
  s[1] += '<div id="pace"></div>';
  put($('steps'), s.map(x => `<div class="stage">${x}</div>`).join(''));
  paintPace();
  const now = `${c.path} ${c.changed}`;
  if (fileOpen && fileFor !== now) { if (!fileFor.startsWith(c.path)) fileLines = null; fileFor = now; readFile(); filePanel(); }
  if (!$('g-engine')) return;
  // la linea: ogni tratto è verde quando il passo sopra è fatto; tra modello e harness serve anche config.toml allineato
  const st = stages(m).map(x => x[0]);
  [[st[0], st[0]], [st[1], st[1] === 'ok' ? st[2] : st[1]], [st[3], st[3]]].forEach(([own, line], i) => put($(`g-rail${i}`), `${sign(own)}<i class="${line}"></i>`));
  put($('g-engine'), `${engineSeg()}${others.map(n => row(motorRow(n))).join('')}${offs}`);
  put($('g-harness'), harnessBox(m));
  put($('g-start'), launchBox(m));
  put($('config'), `<h3>File di configurazione</h3>${row([r.file[0], `${fileName()} di ${tool()}`, r.file[1]])}
      ${lines}${isOc() ? `<label class="only"><input type="checkbox" id="only-local" data-k="only-local" ${c.local ? 'checked' : ''}><span><b>Solo modelli locali</b><span class="small muted">Blocca i modelli cloud di OpenCode. Gli altri servizi che hai configurato restano.</span></span></label>` : ''}${solo() ? cliNote(c) : ''}${buttons}`);
}
document.addEventListener('click', ev => {
  const b = ev.target.closest('button');
  const picked = Object.values(TOOLS).find(ids => ids[0] === b?.dataset.tool);
  const to = b?.dataset.harness || picked && !picked.includes(harness) && picked.find(id => live.harness[id]);
  if (to && !starting()) { harness = to; paintLive(); api('pick', { harness }).catch(() => {}); } // se non si ricorda, si risceglie
  if (b?.id === 'tune-open') { $('tune').showModal(); render(); }
  if (b?.id === 'tune-no') $('tune').close();
});
document.addEventListener('change', async ev => {
  if (ev.target.id !== 'only-local') return;
  try { await api('pick', { local: ev.target.checked }); live = await api('live'); warning = ''; } catch (e) { ev.target.checked = !ev.target.checked; warning = `Non salvato: ${e.message}`; }
  paintLive();
});
$('tune').addEventListener('close', () => { render(); document.querySelector('[data-k="a:tune"]')?.focus(); });
const whichBox = m => m ? '' : engineSeg(); // Mappa e Banco prova mostrano i due motori insieme; senza modelli la colonna guidata non c'è
function tune(m) { // gli stessi parametri del Cruscotto, senza lasciare il Banco prova
  if (!$('tune').open) { $('tune').innerHTML = ''; return; }
  $('tune').innerHTML = `<div class="head"><div><h2 id="tune-title">${esc(m.name)}</h2><p class="muted">Valgono dal prossimo avvio e dalla prossima prova.</p></div><button class="btn" id="tune-no" data-k="tune-no">Chiudi</button></div>${paramPanel(m)}`;
}

// ---------- il file di configurazione ----------
async function readFile() {
  try { const got = await api(`config?harness=${harness}`); if (got.path !== conf().path) return; fileLines = got.lines; } catch (e) { fileLines = null; warning = `${fileName()} non letto: ${e.message}`; paintLive(); }
  filePanel();
}
function filePanel() {
  $('file').hidden = !fileOpen;
  if (!fileOpen) return;
  put($('file'), `<div class="line"><h2>${esc(conf().path)}</h2><span class="muted own-key"><i></i>righe del launcher, le altre sono tue</span>
      <span class="actions"><button class="btn" id="file-copy" data-k="file-copy">${copied ? 'Copiato' : 'Copia'}</button><button class="btn" id="file-edit" data-k="file-edit">Apri nel Blocco note</button></span></div>
    ${!fileLines ? '<p class="muted">Leggo il file…</p>' : fileLines.length ? `<div class="mono lines" translate="no" tabindex="0" role="region" aria-label="Contenuto di ${esc(fileName())}">${fileLines.map(l => `<div class="${l.own ? 'own' : ''}"><span aria-hidden="true">${l.n}</span><code>${esc(l.text) || ' '}</code></div>`).join('')}</div>
      <p class="small muted">Dove c'è *** il valore potrebbe contenere una chiave e non si mostra.</p>` : '<p class="muted">Il file non esiste ancora: lo crea il primo avvio di un modello.</p>'}`);
}
document.addEventListener('click', async ev => {
  const id = ev.target.closest('button')?.id;
  if (id === 'file-show') {
    fileOpen = !fileOpen;
    if (fileOpen) { fileFor = ''; fileLines = null; }
    routeBar();
    filePanel();
    if (fileOpen) $('file').scrollIntoView({ block: 'center' });
  } else if (id === 'file-copy') {
    try {
      await navigator.clipboard.writeText(fileLines.map(l => l.text).join('\n'));
      copied = true;
      filePanel();
      setTimeout(() => { copied = false; filePanel(); }, 2000);
    } catch (e) { warning = `Non copiato: ${e.message}`; paintLive(); }
  } else if (id === 'file-edit') {
    try { await api('edit', { harness }); warning = ''; } catch (e) { warning = `Non aperto: ${e.message}`; }
    paintLive();
  }
});
