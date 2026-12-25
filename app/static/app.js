{
// ---------------------------------------------------------------- helpers
const $ = s => document.querySelector(s);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
// every navigation gets a number; an answer that arrives after the user moved on is dropped, so a slow
// page can never draw over the one now shown
let routeSeq = 0;
class Stale extends Error {}
// views start some loads without waiting for them (a search, a list): a dropped answer is not an error
addEventListener('unhandledrejection', e => { if (e.reason instanceof Stale) e.preventDefault(); });
const api = (p, o = {}) => {
  const seq = routeSeq;
  return fetch('/api/' + p + (Object.keys(o).length ? '?' + new URLSearchParams(Object.entries(o).filter(([, v]) => v !== '' && v != null)) : ''))
    .then(async r => {
      const d = r.ok ? await r.json() : await r.json().catch(() => ({}));
      if (seq !== routeSeq) throw new Stale();
      if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : L`the server answered ${r.status}`);
      return d;
    });
};
// the parties in the order they are listed, each with its colour (style.css, --p-…): the party's own, from its logo
const PARTY = {'AS':'as','NA':'na','JV':'jv','PRO':'pro','LPV':'lpv','SV/AJ':'sv','ZZS':'zzs','ST!':'st',
  'SASKAŅA':'sask','AP!':'ap','JK':'jk','JKP':'jk','Konservatīvie':'jk','KPV LV':'kpv','Neatkarīgie':'kpv','V':'v','VIENOTĪBA':'v','VL–TB/LNNK':'na','LRA':'lra','NSL':'nsl'};
const RANK = Object.fromEntries(Object.keys(PARTY).map((f, i) => [f, i + 1]));
// "Stepanenko" finds Stepaņenko: compare without Latvian diacritics
const fold = s => String(s ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const ord = t => LANG === 'lv' ? t + '.' : t + 'th';
const yrs = y => y == null ? '–' : y < 1 ? Math.round(y * 12) + (LANG === 'lv' ? ' mēn.' : ' mo') : dec(y.toFixed(1)) + (LANG === 'lv' ? ' g.' : ' y');
const fc = f => PARTY[f] ? `var(--p-${PARTY[f]})` : 'var(--axis)';
const sw = f => `<i class="sw" style="background:${fc(f)}"></i>`;
const FNAME = {IND: L`Independent`, 'ST!': 'Stabilitātei!', AS: 'Apvienotais saraksts', NA: 'Nacionālā apvienība', JV: 'Jaunā Vienotība', PRO: 'Progresīvie', LPV: 'Latvija pirmajā vietā', 'SV/AJ': 'Suverēnā vara / Apvienība Jaunlatvieši', ZZS: 'Zaļo un Zemnieku savienība',
  'AP!': 'Attīstībai/Par!', JK: 'Jaunā konservatīvā partija', 'Konservatīvie': L`Konservatīvie (the later name of JK)`, 'VIENOTĪBA': 'Vienotība', 'SASKAŅA': 'Saskaņa', LRA: 'Latvijas Reģionu apvienība', NSL: 'No sirds Latvijai', 'VL–TB/LNNK': 'Nacionālā apvienība VL–TB/LNNK'};
const pct = (x, d = 0) => x == null ? '–' : dec((x * 100).toFixed(d)) + '%';
const num = x => x == null ? '–' : Math.round(x).toLocaleString(LANG === 'lv' ? 'lv' : 'en');
const seq = v => `color-mix(in oklab, var(--seq) ${Math.round(Math.min(1, Math.max(0, v)) * 100)}%, var(--mid))`;
const heatInk = v => v > .75 ? '#120f10' : 'inherit';  // readable on the darkest cells of both colour schemes
const div = v => `color-mix(in oklab, ${v < 0 ? 'var(--neg)' : 'var(--pos)'} ${Math.round(Math.min(1, Math.abs(v)) * 100)}%, var(--mid))`;
const tip = $('#tip');
// tooltip text comes back decoded from the attribute: escape it all, then allow only <b>, <i>, <br>
const safeTip = raw => esc(raw).replace(/&lt;(\/?)(b|i|br)&gt;/g, '<$1$2>');
function showTip(e, html) { tip.innerHTML = safeTip(html); tip.style.opacity = 1; const w = tip.offsetWidth, h = tip.offsetHeight; let x = e.clientX + 14, y = e.clientY + 14; if (x + w > innerWidth - 8) x = e.clientX - w - 14; if (y + h > innerHeight - 8) y = e.clientY - h - 14; tip.style.left = Math.max(8, x) + 'px'; tip.style.top = Math.max(8, y) + 'px'; }
const hideTip = () => tip.style.opacity = 0;
// any element with data-tip shows it on hover
document.addEventListener('mousemove', e => { const t = e.target.closest('[data-tip]'); t ? showTip(e, t.dataset.tip) : hideTip(); });
// and on keyboard focus
document.addEventListener('focusin', e => { const t = e.target.closest?.('[data-tip]'); if (t && e.target.matches(':focus-visible')) { const b = t.getBoundingClientRect(); showTip({clientX: b.left, clientY: b.bottom - 8}, t.dataset.tip); } });
document.addEventListener('focusout', hideTip);
const T = k => tr((M.topics || {})[k] || k || '–');
// the key quote, highlighted where it stands in the text
const qmark = (q, src) => `<mark class="q" ${src === 'ai' ? `data-tip="${L`The sentence the AI chose, word for word from the speech`}"` : src === 'rules' ? `data-tip="${L`Picked automatically: the sentence with the call to vote, or the most on-topic one`}"` : `data-tip="${L`Picked by hand`}"`}>${esc(q)}</mark>`;
function markQuote(text, quote, src) {
  if (!quote) return esc(text);
  const words = quote.split(/\s+/).filter(Boolean).map(w => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  const m = new RegExp(words.join('\\s+')).exec(text);
  return m ? esc(text.slice(0, m.index)) + qmark(m[0], src) + esc(text.slice(m.index + m[0].length)) : esc(text);
}
const badge = d => d.new ? `<span class="badge">${L`new`}</span>` : d.new === 0 ? `<span class="badge ret">${L`returning`}</span>` : '';
const srcBadge = s => s && s !== 'hand' ? `<span class="badge src" data-tip="${esc(s === 'rules' ? L`Automatic keyword/phrase rules – see Methods for accuracy` : s)}">${esc(tr(s))}</span>` : '';
// a topic name that opens its analysis (for the selected term)
// votes and sitting results as Titania writes them, in English (the original on hover)
const VOTE = LANG === 'lv' ? {Par: 'par', Pret: 'pret', Atturas: 'atturas', Nebalsoja: 'nebalsoja'} : {Par: 'for', Pret: 'against', Atturas: 'abstained', Nebalsoja: 'did not vote'};
const voteWord = v => VOTE[v] || v || '';
const VOTED = {Par: L`voted for`, Pret: L`voted against`, Atturas: L`abstained`, Nebalsoja: L`did not vote`};
const voted = v => VOTED[v] || v;
const RESULT = {'Pieņemts': 'adopted', 'Likums': 'passed as law', 'Noraidīts': 'rejected', 'Paziņojums': 'adopted, published as a notice', 'Nod. kom.': 'sent to committee',
  'Nodots komisijai': 'sent to committee', 'Nodots Pieprasījumu komisijai': 'sent to the Requests Committee', 'Iekļauts darba kārtības beigās': 'put at the end of the agenda',
  'Izskatīts': 'dealt with', 'Izslēgts no DK': 'taken off the agenda', 'Izslēgts no DK līdz turpmākajam komisijas lēmumam': 'taken off the agenda until the committee decides',
  'Atsaukts': 'withdrawn', 'Iekļauts nākamās sēdes darba kārtībā': 'moved to the next sitting', 'Iekļauts Saeimas sēdes darba kārtībā': 'put on the agenda',
  'Nav izskatāms': 'not to be considered', 'Atdots kom': 'returned to committee', 'Atbildēts': 'answered'};
// Titania's abbreviations in full
const RESULT_LV = {'Likums': 'pieņemts kā likums', 'Paziņojums': 'pieņemts, publicē kā paziņojumu', 'Nod. kom.': 'nodots komisijai', 'Izslēgts no DK': 'izslēgts no darba kārtības',
  'Izslēgts no DK līdz turpmākajam komisijas lēmumam': 'izslēgts no darba kārtības līdz turpmākajam komisijas lēmumam', 'Atdots kom': 'atdots komisijai'};
function result(r) {
  if (!r) return '';
  const m = /^par (\d*), pret (\d*)(?:, atturas (\d*))?\s*(.*)$/.exec(r), word = (m ? m[4] : r).trim();
  const en = LANG === 'lv' ? (!m && word === 'Paziņojums' ? 'paziņojums' : RESULT_LV[word] || word) : !m && word === 'Paziņojums' ? 'notice' : RESULT[word] || word;
  return `<span data-tip="${esc(r)}">${m ? `<span class="nb">${m[1] || 0}–${m[2] || 0}–${m[3] || 0}</span>${en ? ' ' : ''}` : ''}${esc(en)}</span>`;
}
const stageName = x => LANG === 'lv' ? (x === 'Nodošana komis.' ? 'Nodošana komisijai' : x) : ({'Iesniegts': 'Submitted', 'Prezidijs': 'Presidium', 'Nodošana komis.': 'To committee', 'Izsludināts': 'Promulgated'})[x] || x.replace(/^(\d)\. lasījums$/, (_, n) => ({1: '1st', 2: '2nd', 3: '3rd'})[n] + ' reading');
// what became of a bill (saeimaread/outcomes.py), in words; the result Titania gives is on hover
const STATE = {
  law: () => ['good', L`Became law`], adopted: () => ['good', L`Adopted`], returned: () => ['warn', L`Sent back by the President`],
  passed: n => ['info', n ? L`Passed the ${readingName(n)}` : L`Passed a reading`],
  rejected: n => ['bad', n ? L`Rejected in the ${readingName(n)}` : n === 0 ? L`Rejected before the 1st reading` : L`Rejected`],
  committee: () => ['none', L`Sent to committee`], withdrawn: () => ['none', L`Withdrawn`], dropped: () => ['none', L`Not considered`],
  dealt: () => ['none', L`Dealt with`], none: () => ['none', L`No result yet`]};
const readingName = n => LANG === 'lv' ? `${n}. lasījumā` : ['1st', '2nd', '3rd'][n - 1] + ' reading';
const unfinished = (now, t) => t !== M.terms[0].term && ['none', 'committee', 'passed', 'returned'].includes(now.state);
const stateTag = (now, r) => stat(STATE[now.state](now.reading), [now.date, r].filter(Boolean).join(' · '));
// under the state: the count of votes, or the news of a day that decided nothing
const lately = (r, now) => { const m = /^par (\d*), pret (\d*)(?:, atturas (\d*))?/.exec(r || '');
  return m ? `<span class="nb" data-tip="${esc(r)}">${m[1] || 0}–${m[2] || 0}–${m[3] || 0}</span>` : /^(Izslēgts|Iekļauts|Atdots)/.test(r || '') ? result(r) : ''; };
const when = iso => { const d = new Date(iso); return isNaN(d) ? String(iso || '–') : d.toLocaleString(LANG === 'lv' ? 'lv' : 'en-GB', {day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit'}); };
// the individual votes of earlier terms are a long download: say when only part of a term is in
const partly = t => { const c = (M.vote_coverage || {})[t]; return c && c.have < c.total ? ` <span class="small">${L`(${Math.floor(c.have / c.total * 100)}% of the term's votes are downloaded so far)`}</span>` : ''; };
const topicLink = (t, tm) => `<a class="tlink" href="#topics/${tm ? tm + '/' : ''}${encodeURIComponent(t)}">${esc(T(t))}</a>`;  // tm: in that term, whatever term is selected
const hbars = (rows, max, fmt = num) => rows.map(r => `<div class="hbar" ${r.tip ? `data-tip="${esc(r.tip)}"` : ''}><span>${r.label}</span><span class="track"><i style="width:${Math.max(1, r.v / (max || 1) * 100)}%;background:${r.color || 'var(--seq)'}"></i>${r.b != null ? `<i class="b" style="width:${Math.max(0.5, r.b / (max || 1) * 100)}%"></i>` : ''}</span><em>${fmt(r.v)}</em></div>`).join('');

let M = {}, term = 15;
const view = $('#view');

// ---- tables: one way to sort and one way to click, everywhere
// <table data-sort="name">: every heading gets a sort button (not one with data-nosort). A cell sorts by its data-s
// (empty = unknown, always last) or else by its text; data-init marks the column the rows arrive sorted by.
// data-first="15" shows only the first 15 rows of the current order. Call it again after the rows changed.
const collate = new Intl.Collator('lv', {numeric: true, sensitivity: 'base'}).compare;
const SORT_TIP = L`Sort by this column; click again to reverse`;
const sortValue = (tr, i) => { const td = tr.cells[i]; return td.dataset.s ?? td.textContent.trim().replace(/^–$/, ''); };
function sortables(root = view) {
  root.querySelectorAll('table[data-sort]').forEach(table => {
    const store = 'ts:' + table.dataset.sort, heads = [...table.tHead.rows[0].cells];
    const apply = () => {
      const [k, dir] = JSON.parse(table.dataset.by || '[]'), at = heads.findIndex(h => h.dataset.k === k), down = dir === 'descending';
      heads.forEach((h, i) => { if (h.dataset.k == null) return; h.setAttribute('aria-sort', i === at ? dir : 'none'); h.querySelector('.sort span').textContent = i === at ? (down ? '▼' : '▲') : '↕'; });
      const body = table.tBodies[0], rows = [...body.rows].filter(r => r.cells.length === heads.length);
      if (at >= 0 && rows.length > 1) body.append(...rows.map(r => [sortValue(r, at), r]).sort(([x], [y]) => {
        if (x === '' || y === '') return (x === '') - (y === '');
        const c = isFinite(x) && isFinite(y) ? x - y : collate(x, y);
        return down ? -c : c; }).map(x => x[1]));
      const first = +table.dataset.first || Infinity;
      [...body.rows].forEach((r, i) => { r.hidden = i >= first; });
    };
    if (!table.dataset.by) {
      heads.forEach(h => {
        if ('nosort' in h.dataset) return;
        const name = h.textContent.trim(), link = h.querySelector('a');
        h.dataset.k = name;
        const b = document.createElement('button');
        b.className = 'sort'; b.type = 'button';
        if (!h.dataset.tip) b.dataset.tip = SORT_TIP;
        if (link) b.setAttribute('aria-label', L`Sort by ${name}`); else b.append(...h.childNodes);  // a heading that is a link keeps it, the arrow sorts
        b.insertAdjacentHTML('beforeend', '<span aria-hidden="true">↕</span>');
        h.append(b);
        b.onclick = () => {
          const now = h.getAttribute('aria-sort'), largest = h.classList.contains('num') || 'desc' in h.dataset;
          const dir = now === 'none' ? (largest ? 'descending' : 'ascending') : now === 'descending' ? 'ascending' : 'descending';
          table.dataset.by = JSON.stringify([name, dir]); sessionStorage.setItem(store, table.dataset.by); apply();
        };
      });
      const init = heads.find(h => 'init' in h.dataset), kept = sessionStorage.getItem(store);
      table.dataset.by = kept && heads.some(h => h.dataset.k === JSON.parse(kept)[0]) ? kept : JSON.stringify(init ? [init.dataset.k, init.dataset.init || 'descending'] : []);
    }
    apply();
  });
}
// a row or card with data-go opens that page wherever it is clicked; links and buttons in it do their own thing, and
// marking text in it is not a click. Links that leave the app open in a new tab
const inner = e => e.target.closest('a,button,summary,input,select,label') || String(getSelection());
document.addEventListener('click', e => {
  const tab = e.target.closest?.('#tabs a, #foot a, .brand');
  if (tab && !e.ctrlKey && !e.metaKey && !e.shiftKey && !place()[1] && tab.hash.split('?')[0] === '#' + place()[0]) { e.preventDefault(); keep({y: 0}); route(); return; }  // the tab already open: load it anew
  const out = e.target.closest?.('a[href^="http"]');
  if (out) { out.target = '_blank'; out.rel = 'noopener noreferrer'; return; }
  const row = e.target.closest?.('[data-go]');
  if (!row || inner(e)) return;
  if (e.ctrlKey || e.metaKey) open(withTerm(row.dataset.go)); else location.hash = row.dataset.go;
});
// "AI" next to a bill that an AI has analysed already
const aiBadge = r => r.llm ? `<span class="badge ai" data-tip="${L`${r.llm} AI answer${r.llm > 1 ? L`s – open the bill to compare them` : ''}`}">${L`AI`}${r.llm > 1 ? ' ×' + r.llm : ''}</span>` : '';
const billHref = b => '#bills/' + encodeURIComponent(b);
const personLink = (p, name) => p ? `<a class="tlink" href="#members/${encodeURIComponent(p)}">${esc(name)}</a>` : esc(name);
// the search page with these filters filled in: a real address, so it also opens in a new tab
const promisesHref = (t, party) => address('promises', party, {term: t});
const findHref = o => address('search', '', {term, ...o});  // term: 'all' for every term

// ---------------------------------------------------------------- routing
const ROUTES = {overview, research, trending, topics, members, parties, seats, bills, votes, promises, ask, search, sessions, methods};
// An address says all that a page shows, so it can be copied and sent: "#members/janis berzins?term=14", "#bills?term=15&q=ostas".
// "#bills/19/Lp15" typed by hand works like the encoded link: everything after the first slash is the argument
function place(hash = location.hash) {
  const [h, query = ''] = (hash.slice(1) || 'overview').split(/\?(.*)/s), i = h.indexOf('/');
  const name = i < 0 ? h : h.slice(0, i);
  let arg = i < 0 ? '' : h.slice(i + 1);
  try { arg = decodeURIComponent(arg); } catch { /* a stray % in a typed address */ }
  return [Object.hasOwn(ROUTES, name) ? name : 'overview', arg, Object.fromEntries(new URLSearchParams(query))];
}
function address(name, arg, o = {}) {
  const p = new URLSearchParams(Object.entries(o).filter(([, v]) => v !== '' && v != null)).toString();
  return `#${name}${arg ? '/' + encodeURIComponent(arg) : ''}${p ? '?' + p : ''}`;
}
// change what the address says without a new step in the history
function say(o) { const [name, arg, p] = place(); history.replaceState(history.state, '', address(name, arg, {...p, ...o})); }
// the pages that show one term; a bill has its term in its number, and the search has a term of its own
const ofTerm = (name, arg) => !['research', 'ask', 'search', 'methods'].includes(name) && !(name === 'bills' && arg) && !(/^\d+\//.test(arg));
function withTerm(href) { const [name, arg, p] = place(href); return ofTerm(name, arg) && !p.term ? address(name, arg, {term, ...p}) : href; }
// so that a link opened in a new tab, or copied, shows the same term as here
document.addEventListener('pointerdown', e => {
  const a = e.target.closest?.('a[href^="#"]'); if (!a) return;
  const href = a.getAttribute('href');
  a.setAttribute('href', withTerm(href));
}, true);
// The choices of a page (its filters, the order): what the address says. A page opened by its bare name starts with those of
// the last visit, if it has a memory. Each step of the history keeps its own, so Back finds a page as it was left.
function choices(standard, memory) {
  const p = place()[2], own = kept().said || Object.keys(standard).some(k => k in p);
  const from = own ? p : JSON.parse(memory && sessionStorage.getItem('c:' + memory) || '{}');
  return Object.fromEntries(Object.entries(standard).map(([k, v]) => [k, from[k] ?? v]));
}
function choose(st, standard, memory) {
  if (memory) sessionStorage.setItem('c:' + memory, JSON.stringify(st));
  keep({said: true});
  say(Object.fromEntries(Object.entries(standard).map(([k, v]) => [k, st[k] === v ? '' : st[k]])));
}
// a page opens at its top; going back returns to where it was left (the position is kept per history entry)
history.scrollRestoration = 'manual';
// and so are the choices a page would otherwise forget: how much of a list is shown, its filters
let scrollTimer;
const kept = () => history.state || {}, keep = o => history.replaceState({...history.state, ...o}, '');
const keepY = () => { clearTimeout(scrollTimer); keep({y: Math.round(scrollY)}); };
addEventListener('scroll', () => { clearTimeout(scrollTimer); scrollTimer = setTimeout(keepY, 200); }, {passive: true});
document.addEventListener('click', keepY, true);  // a click may leave the page before that
// the same page with another choice in it: a slower answer to the choice before is dropped, like one to another page
const redraw = page => { ++routeSeq; page(); };
let first = true;
async function route() {
  const mine = ++routeSeq;
  clearTimeout(scrollTimer);
  const y = history.state?.y || 0;
  const [name, arg, p] = place();
  if (ofTerm(name, arg)) { setTerm(+p.term); say({term}); }
  document.querySelectorAll('#tabs a, #foot a').forEach(a => place(a.hash)[0] === name ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'));
  const tab = $('#tabs a[aria-current], #foot a[aria-current]'), bar = $('#tabs');
  if (tab && bar.contains(tab)) bar.scrollTo({left: tab.offsetLeft - (bar.clientWidth - tab.offsetWidth) / 2});  // on a phone the tabs scroll sideways
  hideTip();
  view.innerHTML = `<p class="muted">${L`Loading…`}</p>`;
  scrollTo(0, 0);
  document.title = `${tab?.firstChild.textContent.trim() || L`Overview`} – SaeimaRead`;
  try { await ROUTES[name](arg); }
  catch (err) { if (!(err instanceof Stale) && mine === routeSeq) view.innerHTML = `<div class="head"><h1>${L`Could not load this page`}</h1><p>${esc(trMsg(err.message))}</p></div><div class="row"><button class="chip" onclick="location.reload()">${L`Try again`}</button>${arg && tab ? `<a class="chip" href="#${name}">← ${esc(tab.firstChild.textContent.trim())}</a>` : ''}</div>`; }
  if (mine !== routeSeq) return;
  if (ofTerm(...place())) say({term});  // a person's or party's page can bring its own
  if (document.activeElement === document.body && !first) view.focus({preventScroll: true});  // what was clicked is gone: go on from the page, not from the top
  first = false;
  const h = arg && view.querySelector('h1');
  if (h) document.title = `${h.firstChild.textContent.trim()} – SaeimaRead`;
  if (y && scrollY < 5) scrollTo(0, y);
}
// the selected term, kept for this browser tab; pages about one bill or person bring their own term along
function setTerm(t) {
  if (!M.terms.some(x => x.term === t)) return;
  term = t; $('#term').value = t; sessionStorage.setItem('term', t);
  document.querySelectorAll('#tabs a, #foot a, .brand').forEach(a => a.setAttribute('href', a.getAttribute('href').split('?')[0]));  // they outlive a change of the term
}
$('#term').addEventListener('change', async e => {
  setTerm(+e.target.value);
  const [name, arg] = place();
  // a bill belongs to one term, and a person may not have sat in the new one: show that term's list instead
  if (arg && name === 'bills') { location.hash = 'bills'; return; }
  if (arg && name === 'trending' && arg !== 'last') { location.hash = 'trending/last'; return; }  // a day of the other term
  if (arg && name === 'parties' && !hasPage(arg)) { location.hash = 'parties'; return; }
  if (arg && name === 'members') {
    const mine = routeSeq, deps = await deputies().catch(() => []);
    if (mine !== routeSeq) return;  // another page was opened meanwhile
    if (!deps.some(d => d.person === arg)) { location.hash = 'members'; return; }
  }
  if (name === 'search' || ofTerm(name, arg)) say({term, ...(name === 'votes' || name === 'members' ? {year: ''} : {})});  // the years are those of the other term
  route();
});

// static texts of the page, and the language button (the page reloads in the other language, on the same view)
document.querySelectorAll('[data-l]').forEach(el => { el.textContent = tr(el.textContent); });
$('#lang').textContent = LANG === 'lv' ? 'English' : 'Latviski';
$('#lang').lang = LANG === 'lv' ? 'en' : 'lv';
$('#lang').onclick = () => { localStorage.setItem('lang', LANG === 'lv' ? 'en' : 'lv'); location.reload(); };

// ---- the box at the top: members, parties, topics and bills while typing; Enter searches the speeches
{
  const box = $('#find'), list = $('#found');
  let at = -1, asked = 0, timer;
  const options = () => [...list.querySelectorAll('a')];
  const close = () => { list.hidden = true; at = -1; box.setAttribute('aria-expanded', 'false'); box.removeAttribute('aria-activedescendant'); };
  const mark = (i, none) => { const all = options(); at = all.length && !none ? (i + all.length) % all.length : -1;
    if (none) box.removeAttribute('aria-activedescendant');
    all.forEach((a, k) => { a.setAttribute('aria-selected', k === at); if (k === at) { box.setAttribute('aria-activedescendant', a.id); a.scrollIntoView({block: 'nearest'}); } }); };
  const go = href => { close(); box.value = ''; box.blur(); if (location.hash === href) route(); else location.hash = href; };
  const speeches = text => address('search', '', {text, term: 'all'});
  const show = (text, d) => {
    const f = fold(text), words = f.split(/\s+/), has = name => { const own = fold(name).split(/[^\p{L}\d!]+/u); return words.every(w => own.some(o => o.startsWith(w))); };
    const party = [...new Set(M.factions.filter(x => x.page).map(x => x.faction))].filter(x => has(x) || has(fname(x)) || fold(x) === f).slice(0, 3);
    const topic = Object.entries(M.topics).filter(([k, name]) => k !== 'other' && (has(name) || has(tr(name)))).slice(0, 3);
    const group = (name, rows) => rows.length ? `<li role="presentation"><b>${name}</b>${rows.map(([href, main, more = '']) => `<a role="option" tabindex="-1" aria-selected="false" href="${href}"><span>${main}</span>${more ? ` <span class="small">${more}</span>` : ''}</a>`).join('')}</li>` : '';
    list.innerHTML = group(L`Members`, d.people.map(p => [address('members', p.person, {term: p.terms.includes(term) ? term : p.terms.at(-1)}), esc(p.name), `${sw(p.faction)}${esc(p.faction || '')} · ${p.terms.map(ord).join(', ')} Saeima`]))
      + group(L`Parties`, party.map(x => [address('parties', x, {term}), sw(x) + esc(fname(x)), esc(x)]))
      + group(L`Topics`, topic.map(([k, name]) => [address('topics', k, {term}), esc(tr(name))]))
      + group(L`Bills and decisions`, [...d.bills.map(b => [billHref(b.bill), esc(shortTitle(b.title)), `${esc(b.bill)} · ${b.speeches ? L`${b.speeches} speeches` : L`not debated`}${b.last_date ? ' · ' + esc(b.last_date) : ''}`]),
        ...(d.more_bills ? [[address('bills', '', {term, q: text}), L`Filter the debated bills of the ${ord(term)} Saeima by “${esc(text)}”`]] : [])])
      + group(L`Speeches`, [[speeches(text), L`Search all speeches for “${esc(text)}”`], ...(words.length > 2 ? [[address('ask', '?' + text), L`Ask the archive: “${esc(text)}”`]] : [])]);
    options().forEach((a, i) => { a.id = 'opt' + i; });
    list.hidden = false; at = -1; box.setAttribute('aria-expanded', 'true'); box.removeAttribute('aria-activedescendant');
    $('#foundn').textContent = L`${options().length} suggestions`;
  };
  const look = async () => {
    const text = box.value.trim(), mine = ++asked;
    if (text.length < 2 || !M.terms) return close();
    const d = await fetch('/api/find?' + new URLSearchParams({text, term})).then(r => r.ok ? r.json() : Promise.reject()).catch(() => ({people: [], bills: []}));
    if (mine === asked && document.activeElement === box) show(text, d);  // a slower answer to fewer letters
  };
  box.oninput = () => { mark(-1, true); asked++; clearTimeout(timer); timer = setTimeout(look, 120); };  // what was chosen belonged to the earlier words
  box.onfocus = () => { if (box.value.trim()) look(); };
  box.onkeydown = e => {
    if (e.isComposing) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { if (!list.hidden) { e.preventDefault(); mark(at < 0 && e.key === 'ArrowUp' ? -1 : at + (e.key === 'ArrowDown' ? 1 : -1)); } }
    else if (e.key === 'Escape') { if (!list.hidden) { e.preventDefault(); close(); } }
    else if (e.key === 'Enter') { e.preventDefault(); const a = options()[at]; if (a) go(a.getAttribute('href')); else if (box.value.trim()) go(speeches(box.value.trim())); }
  };
  list.onpointerdown = e => { if (e.button === 0) e.preventDefault(); };  // the box keeps the focus until the click has landed
  list.onclick = e => { const a = e.target.closest('a'); if (a && !e.ctrlKey && !e.metaKey && !e.shiftKey) { e.preventDefault(); go(a.getAttribute('href')); } };
  box.onblur = () => { asked++; close(); };
  box.placeholder = L`Member, party, bill or words`;
  box.setAttribute('aria-label', L`Search everything: members, parties, topics, bills and speeches`);
  document.addEventListener('keydown', e => { if (e.key === '/' && !e.ctrlKey && !e.metaKey && !e.altKey && !e.target.closest('input,textarea,select,dialog')) { e.preventDefault(); box.focus(); } });
}
$('#skip').onclick = () => { view.focus({preventScroll: true}); view.scrollIntoView(); };
document.querySelectorAll('[data-la]').forEach(el => el.setAttribute('aria-label', tr(el.getAttribute('aria-label'))));

api('meta').then(m => {
  M = m;
  $('#term').innerHTML = m.terms.map(t => `<option value="${t.term}">${ord(t.term)} Saeima (${t.first.slice(0, 4)}–${t.term === m.terms[0].term ? '' : t.last.slice(0, 4)})</option>`).join('');
  term = m.terms[0].term;
  setTerm(+sessionStorage.getItem('term'));
  researchCount();
  watchRuns();
  addEventListener('hashchange', () => document.querySelectorAll('dialog.dlg').forEach(d => d.close()));  // Back with a dialog open
  addEventListener('hashchange', route);  // only now: a page drawn before the topics and terms are known would fail
  route();
}).catch(err => {
  view.innerHTML = `<div class="head"><h1>${L`The app did not answer`}</h1><p>${L`${esc(trMsg(err.message))}. Is its launcher window still open? Start it with <code>launch.cmd</code>.`}</p></div><button class="chip" onclick="location.reload()">${L`Try again`}</button>`;
});

// ---------------------------------------------------------------- AI research: the newest first, like a newsletter
// "new" = came in after the last visit to this page; the visit before is kept for this browser tab, so going back still shows it
const seenAt = () => localStorage.getItem('researchSeen');
function researchCount() {
  const tab = $('#tabs a[href="#research"]'), all = M.researched || [];
  if (seenAt() == null) localStorage.setItem('researchSeen', all[0] || '');  // the first visit ever: nothing to catch up with
  const n = all.filter(at => at > seenAt()).length;
  tab.querySelector('.count')?.remove();
  if (n) tab.insertAdjacentHTML('beforeend', ` <span class="count" data-tip="${L`${n} new since your last visit`}">${n}</span>`);
}
// answers came or went: count anew
const recount = () => fetch('/api/meta').then(r => r.json()).then(m => { M.researched = m.researched; researchCount(); }).catch(() => {});
// while Claude works, whatever page is open: when a run ends, its answer is counted on the tab
let watching = false;
async function watchRuns() {
  if (watching) return;
  watching = true;
  for (let before = [], lost = 0; lost < 10;) {
    const s = await fetch('/api/claude').then(r => r.json()).catch(() => null);
    if (s) {
      const now = s.jobs.filter(j => j.status === 'running').map(j => j.id);
      if (before.some(id => !now.includes(id))) recount();
      if (!now.length) break;
      before = now; lost = 0;
    } else lost++;  // the app is restarting, or closed
    await new Promise(r => setTimeout(r, 5000));
  }
  watching = false;
}
const dayOf = d => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
function dayName(iso) {
  const d = new Date(iso), y = new Date(); y.setDate(y.getDate() - 1);
  if (isNaN(d)) return L`Date unknown`;
  const date = d.toLocaleDateString(LANG === 'lv' ? 'lv' : 'en-GB', {day: 'numeric', month: 'long', year: 'numeric'});
  const near = dayOf(d) === dayOf(new Date()) ? L`Today` : dayOf(d) === dayOf(y) ? L`Yesterday` : '';
  return near ? `${near}<span>${date}</span>` : `${date}<span>${d.toLocaleDateString(LANG === 'lv' ? 'lv' : 'en-GB', {weekday: 'long'})}</span>`;
}
const dayLong = day => new Date(day + 'T12:00').toLocaleDateString(LANG === 'lv' ? 'lv' : 'en-GB', {day: 'numeric', month: 'long', year: 'numeric'});
const clock = iso => { const d = new Date(iso); return isNaN(d) ? '' : d.toLocaleTimeString('en-GB', {hour: '2-digit', minute: '2-digit'}); };
const byApp = e => e.source === 'code' || e.source === 'api';  // asked from here, so the time is that of the research
const RKIND = {bill: L`Bills and decisions`, promises: L`Election promises`, archive: L`Questions to the archive`};
function researchCard(e, isNew) {
  const go = e.kind === 'bill' ? billHref(e.bill) : e.kind === 'promises' ? promisesHref(e.term, e.party) : '#ask/' + encodeURIComponent(e.key);
  const title = e.kind === 'bill' ? shortTitle(e.title) || e.bill : e.kind === 'promises' ? L`Election promises: ${fname(e.party)}` : e.question;
  const kind = e.kind === 'bill' ? `<span class="nb">${esc(e.bill)}</span>${e.topic ? topicLink(e.topic, e.term) : ''}${e.last_date ? `<span>${L`last sitting ${esc(e.last_date)}`}</span>` : ''}`
    : e.kind === 'promises' ? `<span>${sw(e.party)}${esc(e.party)}</span><span>${ord(e.term)} Saeima</span>` : `<span>${L`Question to the archive`}</span>`;
  const st = ORDER.filter(k => e.status?.[k]), n = st.reduce((a, k) => a + e.status[k], 0);
  const body = e.kind === 'promises' ? `${vbar(st.flatMap(k => Array(e.status[k]).fill({status: k})))}<p>${L`${n} promises judged:`} ${st.map(k => `${stat(STATUS[k])} ${e.status[k]}`).join(' · ')}</p>`
    : `${e.answered === 'no' ? `<p>${stat(['none', L`Not answered by these speeches`])}</p>` : e.answered === 'partly' ? `<p>${stat(['warn', L`Answered in part`])}</p>` : ''}${e.text ? `<p class="clamp">${esc(e.text)}</p>` : ''}`;
  const facts = [e.claims?.n && L`${e.claims.n} claim${e.claims.n > 1 ? 's' : ''} checked`, e.passages && L`${e.passages} passages read`, e.sources && L`${e.sources} web source${e.sources > 1 ? 's' : ''}`].filter(Boolean);
  return `<article class="card rcard" data-go="${go}"><div class="meta">${isNew ? `<span class="badge">${L`unread`}</span>` : ''}${kind}${langTag(e)}</div>
   <h3><a class="rowlink" href="${go}">${esc(title)}</a></h3>${body}
   ${e.claims?.n ? factBar(e.claims) : ''}
   <div class="meta"><time datetime="${esc(e.at)}" data-tip="${esc(when(e.at))}">${byApp(e) ? L`Researched at ${clock(e.at)}` : L`Added at ${clock(e.at)}`}</time><span data-tip="${esc(SRC[e.source]?.[1] || '')}">${esc(byModel(e))}</span>${facts.map(x => `<span>${x}</span>`).join('')}</div>
   ${e.earlier.length ? `<details><summary>${L`${e.earlier.length} earlier answer${e.earlier.length > 1 ? 's' : ''}`}</summary><ul class="small">${e.earlier.map(x => `<li>${esc(when(x.at))} · ${esc(byModel(x))}</li>`).join('')}</ul></details>` : ''}</article>`;
}
async function research() {
  const items = (await api('research')).items;
  const since = sessionStorage.getItem('researchSince') ?? seenAt() ?? '';
  sessionStorage.setItem('researchSince', since);
  const fresh = items.filter(e => e.at > since).length;
  if (items.length) localStorage.setItem('researchSeen', items[0].at);
  M.researched = items.map(e => e.at); researchCount();
  const kinds = Object.keys(RKIND).filter(k => items.some(e => e.kind === k));
  let {kind} = choices({kind: ''}, 'research'), shown = kept().shown || 20;
  if (!kinds.includes(kind)) kind = '';
  view.innerHTML = `<div class="head"><h1>${L`AI research`}</h1><p>${L`What the AIs looked into last, from every term, newest first. Each entry opens the full answer with its sources. The texts are written by AI and can be wrong.`}</p>
   ${items.length ? `<div class="chips" id="rk">${['', ...kinds].map(k => `<button class="chip" data-k="${k}">${k ? RKIND[k] : L`All`} <span class="small">${k ? items.filter(e => e.kind === k).length : items.length}</span></button>`).join('')}</div>
   ${fresh ? `<p class="small">${L`${fresh} new since your last visit`}</p>` : ''}` : ''}</div><div id="rlist"></div>`;
  if (!items.length) { $('#rlist').innerHTML = `<div class="card"><p>${L`Nothing researched yet. Open a <a href="#bills">bill</a> or a party's <a href="#promises">promises</a> and press Ask Claude, or <a href="#ask">ask the archive</a> a question.`}</p></div>`; return; }
  const draw = () => {
    const rows = items.filter(e => !kind || e.kind === kind), days = [];
    keep({shown});
    for (const e of rows.slice(0, shown)) { const k = dayOf(new Date(e.at)); if (days.at(-1)?.k !== k) days.push({k, at: e.at, rows: []}); days.at(-1).rows.push(e); }
    view.querySelectorAll('#rk [data-k]').forEach(b => b.setAttribute('aria-pressed', b.dataset.k === kind));
    $('#rlist').innerHTML = days.map(d => `<section class="day"><h2>${dayName(d.at)}</h2><div>${d.rows.map(e => researchCard(e, e.at > since)).join('')}</div></section>`).join('')
      + (rows.length > shown ? `<p><button class="chip" id="rmore">${L`Show ${Math.min(20, rows.length - shown)} more`}</button></p>` : '');
    if ($('#rmore')) $('#rmore').onclick = () => { shown += 20; draw(); };
  };
  view.querySelectorAll('#rk [data-k]').forEach(b => b.onclick = () => { kind = b.dataset.k; shown = 20; choose({kind}, {kind: ''}, 'research'); draw(); });
  draw();
}

// ---------------------------------------------------------------- overview
async function overview() {
  const [d, tt, day] = await Promise.all([api('overview', {term}), api('terms_topics'), api('sitting_day', {term}).catch(e => { if (e instanceof Stale) throw e; return {}; })]);
  const k = d.kpi, prev = d.other_term;
  const newRow = d.new.find(r => r.new === 1) || {}, oldRow = d.new.find(r => r.new === 0) || {};
  const newSeats = (d.new_total.find(r => r.new === 1) || {}).n || 0, seats = d.new_total.reduce((a, r) => a + r.n, 0);
  const tw = Object.values(d.topics).reduce((a, b) => a + b, 0) || 1, ow = Object.values(d.topics_other).reduce((a, b) => a + b, 0) || 1;
  const topics = Object.keys(d.topics).filter(t => t !== 'other').sort((a, b) => d.topics[b] - d.topics[a]);
  const facs = [...new Set(d.faction_topic.map(r => r.faction))].sort((a, b) => (RANK[a] || 99) - (RANK[b] || 99));
  const fw = {}; d.faction_topic.forEach(r => fw[r.faction] = (fw[r.faction] || 0) + r.w);
  const ft = {}; d.faction_topic.forEach(r => ft[r.faction + '|' + r.topic] = r.w / fw[r.faction]);
  const maxShare = Math.max(...Object.values(ft));
  const sitIds = [...new Set(d.by_sitting.map(r => r.sitting_id))];
  view.innerHTML = `
  <div class="head"><h1>${L`What the Saeima says, and how it votes`}</h1>
   <p>${L`Every speech and vote of the Latvian parliament's public sittings since 2014, sorted by topic, member, party and bill. Type a name, a bill or a word in the box at the top, or start here:`}</p></div>
  <div class="starts">${[
    ['#trending/last', day.day ? L`The last sitting, ${dayLong(day.day)}` : L`The last sitting`, day.day ? L`${day.decided.length} bills and decisions, ${num(day.speeches)} debate speeches: what was decided and debated` : L`What was decided and debated`],
    ['#members', L`Your deputy`, L`What each member said, how they voted, and how often they voted against their party`],
    ['#bills', L`A bill`, L`How far it got, who argued for and against, how the parties voted`],
    ['#promises', L`Election promises`, L`What the parties promised, what they said about it, and what an AI found out`],
    ['#ask', L`A question of your own`, L`Claude answers from the speeches, with a quote and a link for every statement`],
  ].map(([href, name, text]) => `<a class="card start" href="${href}"><b>${name}</b><span>${text}</span></a>`).join('')}</div>
  <div class="head"><h2>${L`${term}th Saeima: what is being discussed`}</h2>
   <p>${L`Debate speeches by deputies only (no chair, rapporteur reports or procedure). Topics come from hand labels where available and automatic rules elsewhere (see Methods).`}</p></div>
  <div class="kpis">
   <div class="kpi"><b>${k.sittings}</b><span>${L`sittings analysed`}</span></div>
   <div class="kpi"><b>${num(k.speeches)}</b><span>${L`debate speeches`}</span></div>
   <div class="kpi"><b>${num(k.words)}</b><span>${L`words spoken`}</span></div>
   <div class="kpi"><b>${k.speakers}</b><span>${L`deputies took part in debates`}</span></div>
   ${term === 15 ? `<div class="kpi"><b>${L`${newSeats} of ${seats}`}</b><span>${L`deputies newly elected (first term)`}</span></div>
   <div class="kpi"><b>${pct((newRow.words || 0) / ((newRow.words || 0) + (oldRow.words || 0) || 1))}</b><span>${L`of debate words came from new members`}</span></div>` : (k.votes ? `<div class="kpi"><b>${num(k.votes)}</b><span>${L`votes with every deputy's choice`}${partly(term)}</span></div>` : `<div class="kpi"><b>–</b><span>${L`individual votes not loaded for this term yet`}</span></div>`)}
  </div>
  <div class="grid">
   <div class="card"><h3>${L`Topics by share of debate words`}</h3><p class="small">${L`Bar: ${term}th Saeima · thin grey line: ${prev}th Saeima, for comparison. Click a topic for its analysis.`}</p>
    <div class="legend"><span>${sw('AS').replace(fc('AS'), 'var(--seq)')}${L`${term}th`}</span><span><i class="sw" style="background:var(--axis)"></i>${L`${prev}th`}</span></div>
    ${hbars(topics.map(t => ({label: topicLink(t), v: d.topics[t] / tw, b: (d.topics_other[t] || 0) / ow, tip: `${esc(T(t))}<br>${L`${term}th: ${pct(d.topics[t] / tw, 1)}`}<br>${L`${prev}th: ${pct((d.topics_other[t] || 0) / ow, 1)}`}`})), Math.max(...topics.map(t => Math.max(d.topics[t] / tw, (d.topics_other[t] || 0) / ow))), v => pct(v, 1))}</div>
   <div class="card"><h3>${L`Who talks most`}</h3><p class="small">${L`Debate words, ${term}th Saeima. Click a name for the member's profile.`}</p>
    <div class="hbars wide">${hbars(d.top_speakers.map(s => ({label: `<a href="#members/${encodeURIComponent(s.person)}">${esc(s.speaker)}</a> ${term === 15 ? badge(s) : ''}`, v: s.words, color: fc(s.faction), tip: `${esc(s.speaker)} (${esc(s.faction)})<br>${L`${s.speeches} speeches, ${num(s.words)} words`}`})), d.top_speakers[0]?.words)}</div>
    <div class="legend">${facs.map(f => `<span>${partyTag(f)}</span>`).join('')}</div></div>
  </div>
  <div class="card" style="margin-top:16px"><h3>${L`Each party's agenda`}</h3><p class="small">${L`Share of each faction's debate words that went to each topic. Darker = bigger share of that party's speaking time.`} ${L`Click a number to read those speeches.`}</p>
   <div class="scroll"><table class="heat" data-sort="agenda"><thead><tr><th>${L`Topic`}</th>${facs.map(f => `<th class="num">${partyTag(f)}</th>`).join('')}</tr></thead><tbody>
   ${topics.map(t => `<tr><td>${topicLink(t)}</td>${facs.map(f => { const v = ft[f + '|' + t] || 0; return `<td class="c" data-s="${v}" style="background:${v ? seq(v / maxShare) : 'transparent'};color:${heatInk(v / maxShare)}" data-tip="${esc(f)} · ${esc(T(t))}: ${L`${pct(v, 1)} of the party's words`}">${v ? `<a href="${findHref({faction: f, topic: t})}">${pct(v)}</a>` : ''}</td>`; }).join('')}</tr>`).join('')}
   </tbody></table></div></div>
  ${term === 15 ? `<div class="card" style="margin-top:16px"><h3>${L`New members vs returning members`}</h3><p class="small">${L`Share of seats compared with share of debate speeches and words.`}</p>
   ${hbars([{label: L`New: seats`, v: newSeats / (seats || 1), color: 'var(--new)'}, {label: L`New: speeches`, v: (newRow.speeches || 0) / ((newRow.speeches || 0) + (oldRow.speeches || 0) || 1), color: 'var(--new)'}, {label: L`New: words`, v: (newRow.words || 0) / ((newRow.words || 0) + (oldRow.words || 0) || 1), color: 'var(--new)'}], 1, v => pct(v))}</div>` : ''}
  <div class="card" style="margin-top:16px"><h3>${L`Topics across terms`}</h3><p class="small">${L`Share of each Saeima's debate words. Darker = bigger share. Automatic labels (see Methods).`} ${L`Click a number to read those speeches.`}</p>
   ${termsHeat(tt)}</div>
  <div class="card" style="margin-top:16px"><h3>${L`Topic mix, sitting by sitting`}</h3><p class="small">${L`One small chart per topic; each bar is a sitting (oldest left), height = topic's share of that sitting's debate words.`}</p>
   <div class="smalls">${topics.slice(0, 12).map(t => spark(t, d.by_sitting, sitIds)).join('')}</div></div>`;
  sortables();
}

function termsHeat(tt) {
  const terms = [...new Set(tt.map(r => r.term))].sort((a, b) => a - b);
  const share = {}; tt.forEach(r => share[r.term + '|' + r.topic] = r.share);
  const topics = Object.keys(M.topics).filter(t => t !== 'other').sort((a, b) => (share[terms.at(-1) + '|' + b] || 0) - (share[terms.at(-1) + '|' + a] || 0));
  const mx = Math.max(...tt.filter(r => r.topic !== 'other').map(r => r.share));
  return `<div class="scroll"><table class="heat" data-sort="terms"><thead><tr><th>${L`Topic`}</th>${terms.map(t => `<th class="num">${ord(t)}</th>`).join('')}</tr></thead><tbody>${topics.map(t => `<tr><td>${topicLink(t)}</td>${terms.map(x => { const v = share[x + '|' + t] || 0; return `<td class="c" data-s="${v}" style="background:${seq(v / mx)};color:${heatInk(v / mx)}" data-tip="${ord(x)} Saeima · ${esc(T(t))}: ${pct(v, 1)}"><a href="${findHref({topic: t, term: x})}">${pct(v)}</a></td>`; }).join('')}</tr>`).join('')}</tbody></table></div>`;
}

function spark(t, rows, sits, highlight = []) {
  const tot = {}, date = {}, said = {};
  rows.forEach(r => { tot[r.sitting_id] = (tot[r.sitting_id] || 0) + r.w; date[r.sitting_id] = r.date; if (r.topic === t) said[r.sitting_id] = r.w; });
  const v = sits.map(s => ({s, d: date[s], v: said[s] ? said[s] / tot[s] : 0}));
  const mx = Math.max(.05, ...v.map(x => x.v)), W = 170, H = 46, bw = W / Math.max(v.length, 1);
  return `<div class="card"><div class="small" style="color:var(--ink)">${topicLink(t)}</div><svg class="fill" viewBox="0 0 ${W} ${H}" height="${H}" preserveAspectRatio="none">${v.map((x, i) => `<rect x="${i * bw + 1}" y="${H - x.v / mx * H}" width="${Math.max(1, bw - 2)}" height="${x.v / mx * H}" rx="1" fill="${highlight.includes(x.s) ? 'var(--hi)' : 'var(--seq)'}" data-tip="${esc(x.d)}: ${pct(x.v, 1)}"/>`).join('')}<line x1="0" x2="${W}" y1="${H}" y2="${H}" stroke="var(--axis)"/></svg></div>`;
}

// ---------------------------------------------------------------- trending
const trendTabs = on => `<div class="chips">${[['#trending', L`Latest sittings compared`], ['#trending/last', L`Last sitting`]].map(([href, name], i) => `<a class="chip" href="${href}" ${i === on ? 'aria-current="page"' : ''}>${name}</a>`).join('')}</div>`;
const wordRows = words => words.map(w => `<tr class="click" data-go="${findHref({text: w.form})}"><td><a href="${findHref({text: w.form})}">${esc(w.form)}</a></td><td class="num" data-s="${w.recent}">${num(w.recent)}</td><td class="num" data-s="${w.before}">${num(w.before)}</td><td class="num" data-s="${w.z}">${dec(w.z.toFixed(1))}</td></tr>`).join('');
async function trending(arg) {
  if (arg) return sittingDay(arg);
  const n = Math.min(20, Math.max(1, +choices({latest: '3'}, 'trending').latest || 3));
  const d = await api('trending', {term, latest: n});
  const mx = Math.max(...d.topics.map(t => Math.abs(t.delta)), .01);
  const sits = [...new Set(d.series.map(r => r.sitting_id))];
  view.innerHTML = `
  <div class="head"><h1>${L`Trending in the latest sittings`}</h1>
   <p>${L`The latest <select id="latest">${[...new Set([2, 3, 5, 8, n])].sort((a, b) => a - b).map(x => `<option ${x === n ? 'selected' : ''}>${x}</option>`).join('')}</select> sittings
   (${d.recent.map(r => esc(r.date)).join(', ')}) compared with ${esc(tr(d.baseline))}.`}</p>${trendTabs(0)}</div>
  <div class="grid">
   <div class="card"><h3>${L`Rising and falling topics`}</h3><p class="small">${L`Change in share of debate words, percentage points. Blue: more talked about lately; red: less. Click a topic for its analysis.`}</p>
    ${d.topics.filter(t => t.topic !== 'other').map(t => `<div class="hbar" data-tip="${esc(T(t.topic))}<br>${L`latest: ${pct(t.recent, 1)} · before: ${pct(t.before, 1)}`}"><span>${topicLink(t.topic)}</span>
     <span class="track" style="display:grid;grid-template-columns:1fr 1fr"><span style="position:relative">${t.delta < 0 ? `<i style="left:auto;right:0;width:${Math.abs(t.delta) / mx * 100}%;background:var(--neg);border-radius:4px 0 0 4px"></i>` : ''}</span><span style="position:relative;border-left:1px solid var(--axis)">${t.delta > 0 ? `<i style="width:${t.delta / mx * 100}%;background:var(--pos)"></i>` : ''}</span></span>
     <em>${t.delta > 0 ? '+' : ''}${dec((t.delta * 100).toFixed(1))}</em></div>`).join('')}</div>
   <div class="card"><h3>${L`Words on the rise`}</h3><p class="small">${L`Words used far more in the latest sittings than before (log-odds z-score). Click to search.`}</p>
    <div class="scroll"><table data-sort="words"><thead><tr><th>${L`Word`}</th><th class="num">${L`Latest`}</th><th class="num">${L`Before`}</th><th class="num" data-init>z</th></tr></thead><tbody>
    ${wordRows(d.words.slice(0, 20))}
    </tbody></table></div></div>
  </div>
  <div class="card" style="margin-top:16px"><h3>${L`Every topic over the term`}</h3><p class="small">${L`Orange bars are the latest sittings.`}</p>
   <div class="smalls">${Object.keys(M.topics).filter(t => t !== 'other').map(t => spark(t, d.series, sits, d.recent.map(r => r.sitting_id))).join('')}</div></div>`;
  $('#latest').onchange = e => { choose({latest: e.target.value}, {latest: '3'}, 'trending'); redraw(trending); };
  sortables();
}
// what one day's sittings debated: "#trending/last", or "#trending/2026-12-17"
async function sittingDay(arg) {
  const date = /^\d{4}-\d\d-\d\d$/.test(arg) ? arg : '';
  const own = date && M.terms.find(t => t.first <= date && date <= t.last);  // a day brings its own term, as a bill does
  if (own) setTerm(own.term);
  const d = await api('sitting_day', {term, date});
  if (!d.day) { view.innerHTML = `<div class="head"><h1>${L`Last sitting`}</h1>${trendTabs(1)}<p>${L`No debate speeches yet.`}</p></div>`; return; }
  const at = d.days.indexOf(d.day), href = x => '#trending/' + x;  // the days run from the newest to the oldest
  const long = dayLong(d.day);
  const step = (x, name) => x ? `<a class="chip" href="${href(x)}">${name}</a>` : `<button class="chip" disabled>${name}</button>`;
  const known = d.topics.filter(t => t.topic && t.topic !== 'other'), rest = d.topics.filter(t => !known.includes(t));
  const mx = Math.max(...known.flatMap(t => [t.share, t.usual]), ...rest.map(t => t.share), .01);
  const RANKS = ['law', 'adopted', 'returned', 'passed', 'rejected', 'committee', 'withdrawn', 'dropped', 'dealt', 'none'];
  const rank = b => RANKS.indexOf(b.now.state) * 10 - (b.now.reading || 0), done = [...d.decided].sort((a, b) => rank(a) - rank(b));
  const tally = [...Map.groupBy(done, rank).values()].map(g => `${esc(STATE[g[0].now.state](g[0].now.reading)[1])}: <b>${g.length}</b>`).join(' · ');
  const parts = d.sittings.map(s => { const name = esc((s.title || d.day).replace(/^Stenogramma:\s*/, '').replace(/^Latvijas Republikas\s+/, '')); return s.transcript ? `<a href="${esc(s.transcript)}" target="_blank" rel="noopener">${name}</a>` : name; });
  view.innerHTML = `
  <div class="head"><h1>${at ? L`Sitting day: ${long}` : L`Last sitting: ${long}`}</h1>
   <p>${L`${num(d.speeches)} debate speeches by ${d.speakers} members, ${num(d.words_total)} words. Counted by day: last week's sitting is often finished on the day of the next one.`}</p>
   ${trendTabs(at ? -1 : 1)}
   <div class="row">${step(d.days[at + 1], L`← Earlier`)}<select id="tday" aria-label="${L`Sitting day`}">${d.days.map(x => `<option ${x === d.day ? 'selected' : ''}>${x}</option>`).join('')}</select>${step(d.days[at - 1], L`Later →`)}</div>
   <p class="small">${L`Transcripts:`} ${parts.join(' · ')}</p></div>
  <div class="grid">
   <div class="card span-all"><h3>${L`What was decided`}</h3>${done.length ? `<p class="small">${tally}. ${L`Click a bill for its votes and debate.`}</p>
    <div class="scroll tall"><table data-sort="decided"><thead><tr><th>${L`Bill or decision`}</th><th data-init="ascending">${L`Decision`}</th><th class="num" data-tip="${esc(L`Sort by how clearly it passed: votes for minus against and abstained`)}">${L`For–against–abst.`}</th><th class="num">${L`Debate speeches`}</th></tr></thead><tbody>
    ${done.map(b => { const m = /^par (\d*), pret (\d*)(?:, atturas (\d*))?/.exec(b.result || ''); return `<tr class="click" data-go="${billHref(b.bill)}"><td data-tip="${esc(cut(b.title || '', 400))}"><a class="rowlink clamp" href="${billHref(b.bill)}">${esc(shortTitle(b.title) || b.bill)}</a><span class="small nb">${esc(b.bill)}</span> ${aiBadge(b)}</td><td data-s="${rank(b)}">${stateTag(b.now, b.result)}</td><td class="num" data-s="${m ? m[1] - (m[2] || 0) - (m[3] || 0) : ''}">${m ? lately(b.result) : '–'}</td><td class="num">${b.speeches}</td></tr>`; }).join('')}</tbody></table></div>` : `<p class="small">${L`No results are recorded for this day.`}</p>`}</div>
   <div class="card"><h3>${L`Topics discussed`}</h3><p class="small">${L`Share of the day's debate words. Thin grey line: the share in ${esc(tr(d.baseline))}. Click a topic for its analysis.`}</p>
    ${hbars([...known, ...rest].map(t => ({label: known.includes(t) ? topicLink(t.topic) : esc(T(t.topic)), v: t.share, b: t.usual, tip: `<b>${esc(T(t.topic))}</b><br>${L`that day: ${pct(t.share, 1)} · otherwise: ${pct(t.usual, 1)}`}`})), mx, v => pct(v, 1))}</div>
   <div class="card"><h3>${L`What was debated`}</h3><p class="small">${L`Bills and agenda items with at least one debate speech: ${d.items.length}. The topic is the one most of the words were about.`}</p>
    <div class="scroll"><table data-sort="dayitems"><thead><tr><th>${L`Item`}</th><th>${L`Topic`}</th><th class="num">${L`Speeches`}</th><th class="num" data-init>${L`Words`}</th></tr></thead><tbody>
    ${d.items.map(i => `<tr ${i.page ? `class="click" data-go="${billHref(i.bill)}"` : ''}><td data-tip="${esc(cut(i.agenda || '', 400))}">${i.page ? `<a href="${billHref(i.bill)}">${esc(shortTitle(i.agenda) || i.bill)}</a>` : esc(shortTitle(i.agenda) || '–')}${i.bill ? ` <span class="small nb">${esc(i.bill)}</span> ${aiBadge(i)}` : ''}</td><td>${i.topic && i.topic !== 'other' ? topicLink(i.topic) : esc(T(i.topic))}</td><td class="num">${i.n}</td><td class="num" data-s="${i.w}">${num(i.w)}</td></tr>`).join('')}</tbody></table></div></div>
   <div class="card span-all"><h3>${L`Words that stood out`}</h3><p class="small">${L`Words used far more that day than in ${esc(tr(d.baseline))} (log-odds z-score). Click to search.`}</p>
    ${d.words.length ? `<div class="scroll"><table data-sort="daywords"><thead><tr><th>${L`Word`}</th><th class="num">${L`That day`}</th><th class="num">${L`Otherwise`}</th><th class="num" data-init>z</th></tr></thead><tbody>${wordRows(d.words)}</tbody></table></div>` : `<p class="small">${L`Too few words that day.`}</p>`}</div>
  </div>`;
  $('#tday').onchange = e => location.hash = href(e.target.value);
  sortables();
}

// ---------------------------------------------------------------- topics
async function topics(arg) {
  const own = /^(\d+)\/(.+)$/.exec(arg || '');  // "#topics/14/tax" brings its own term, like the promises
  if (own) { arg = own[2]; setTerm(+own[1]); history.replaceState(history.state, '', address('topics', arg, {term})); }
  // a topic named in the address is asked for together with the list of topics
  const [ov, named] = await Promise.all([api('overview', {term}), M.topics[arg] ? api('topic/' + arg, {term}) : null]);
  const list = Object.keys(ov.topics).filter(t => t !== 'other').sort((a, b) => ov.topics[b] - ov.topics[a]);
  const t = arg && M.topics[arg] ? arg : list[0];
  const d = named || await api('topic/' + t, {term});
  const facs = d.by_faction.filter(r => r.faction);
  const pos = {}; d.positions.forEach(r => { pos[r.faction] = pos[r.faction] || {}; pos[r.faction][r.position] = r.n; });
  const top = d.over_time.reduce((a, r) => r.share > a.share ? r : a, {share: 0}), mxT = Math.max(top.share, .01);
  view.innerHTML = `
  <div class="head"><h1>${esc(T(t))}</h1><p>${L`Pick a topic to see which parties and members carry it, and which side they argue.`}</p>
   <div class="chips">${list.map(x => `<a class="chip" href="#topics/${x}" ${x === t ? 'aria-current="page"' : ''}>${esc(T(x))}</a>`).join('')}</div></div>
  <div class="grid">
   <div class="card"><h3>${L`Words by party`}</h3>${hbars(facs.map(r => ({label: partyTag(r.faction), v: r.w, color: fc(r.faction), tip: L`${esc(r.faction)}: ${r.n} speeches`})), facs[0]?.w)}</div>
   <div class="card"><h3>${L`Which side parties argued`}</h3><p class="small">${L`Speeches with a clear call to vote for or against (hand labels or phrase rules). Grey: no clear call.`}</p>
    ${facs.map(r => { const p = pos[r.faction] || {}, s = p.support || 0, o = p.oppose || 0, u = (p.unclear || 0) + (p.mixed || 0), n = s + o + u || 1;
      return `<div class="hbar" data-tip="${L`${esc(r.faction)}: ${s} for, ${o} against, ${u} unclear`}"><span>${partyTag(r.faction)}</span><span class="track" style="display:flex;gap:2px">
      <i style="position:static;width:${s / n * 100}%;background:var(--pos);border-radius:3px"></i><i style="position:static;width:${o / n * 100}%;background:var(--neg);border-radius:3px"></i><i style="position:static;width:${u / n * 100}%;background:var(--line);border-radius:3px"></i></span><em>${s}/${o}</em></div>`; }).join('')}
    <div class="legend"><span><i class="sw" style="background:var(--pos)"></i>${L`for`}</span><span><i class="sw" style="background:var(--neg)"></i>${L`against`}</span><span><i class="sw" style="background:var(--line)"></i>${L`unclear`}</span></div></div>
   <div class="card"><h3>${L`Over time`}</h3><p class="small">${L`Share of all debate words, by ${tr(term === 15 ? 'sitting' : 'month')}.`}</p>
    <svg class="fill" viewBox="0 0 400 120" height="120" preserveAspectRatio="none">${d.over_time.map((r, i, a) => { const bw = 400 / a.length; return `<rect x="${i * bw + 1}" y="${110 - r.share / mxT * 100}" width="${Math.max(1, bw - 2)}" height="${r.share / mxT * 100}" rx="2" fill="var(--seq)" data-tip="${esc(r.period)}: ${pct(r.share, 1)}"/>`; }).join('')}<line x1="0" x2="400" y1="110" y2="110" stroke="var(--axis)"/></svg>
    <div class="small">${esc(d.over_time[0]?.period || '')} → ${esc(d.over_time.at(-1)?.period || '')}${top.share ? ` ${L`· highest: ${pct(top.share)} (${esc(top.period)})`}` : ''}</div></div>
   <div class="card"><h3>${L`Members who speak on it most`}</h3><div class="hbars wide">${hbars(d.speakers.map(s => ({label: `<a href="#members/${encodeURIComponent(s.person)}">${esc(s.speaker)}</a> ${term === 15 ? badge(s) : ''}`, v: s.w, color: fc(s.faction), tip: L`${esc(s.faction)} · ${s.n} speeches`})), d.speakers[0]?.w)}</div></div>
  </div>
  <div class="card" style="margin-top:16px"><h3>${L`Agenda items that drove it`}</h3><div class="scroll"><table data-sort="items"><thead><tr><th>${L`Item`}</th><th data-desc>${L`First debated`}</th><th class="num">${L`Speeches`}</th><th class="num" data-init>${L`Words`}</th></tr></thead><tbody>
   ${d.items.map(i => `<tr ${i.bill ? `class="click" data-go="${billHref(i.bill)}"` : ''}><td data-s="${esc(i.agenda)}">${i.bill ? `<a href="${billHref(i.bill)}">${esc(i.agenda)}</a> <span class="small nb">${esc(i.bill)}</span> ${aiBadge(i)}` : esc(i.agenda)}</td><td class="nb">${esc(i.date)}</td><td class="num">${i.n}</td><td class="num" data-s="${i.w}">${num(i.w)}</td></tr>`).join('')}</tbody></table></div></div>`;
  sortables();
}

// ---------------------------------------------------------------- members
let depCache = {};
async function deputies() { return depCache[term] ||= await api('deputies', {term}); }
async function members(person) {
  const deps = await deputies();
  if (person) {
    if (deps.some(d => d.person === person)) return profile(person);
    // e.g. a speaker found in an older debate: go to the last term this person sat in instead of an empty profile
    const rec = (await api('deputy/' + encodeURIComponent(person), {term})).records[0], asked = term;
    setTerm(rec.term);
    return profile(person, L`${rec.name} did not sit in the ${ord(asked)} Saeima, so this is the ${ord(rec.term)}.`);
  }
  const standard = {q: '', f: '', who: 'all'}, st = choices(standard, 'members');
  const facs = [...new Set(deps.map(d => d.faction).filter(Boolean))].sort((a, b) => (RANK[a] || 99) - (RANK[b] || 99));
  if (!facs.includes(st.f)) st.f = '';  // the party chosen in another term does not sit in this one
  // who counts as new is known for the 15th Saeima only
  const groups = term === 15 ? [['all', L`Everyone`, () => true], ['new', L`Newly elected`, d => d.new === 1], ['old', L`Returning`, d => d.new === 0]] : [];
  const inGroup = d => (groups.find(g => g[0] === st.who) || groups[0] || [, , () => true])[2](d);
  const voted = deps.some(d => d.participation != null);
  const checked = deps.some(d => d.facts);
  deps.forEach(d => { const f = d.facts; d.claims = f?.n; d.claims_true = f?.supported; d.claims_false = f?.false; });
  const cols = [
    ['name', L`Member`], ['faction', L`Party`], ['age', L`Age`, L`Age this year, from the birth year (CVK 2026 candidate data, or Wikidata for earlier members)`],
    ['speeches', L`Speeches`], ['words', L`Words`], ['top_topic', L`Main topic`],
    ['years_total', L`Years in Saeima`, L`All terms served since 1993, from the Saeima profile`],
    ['words_per_year', L`Words / year`, L`Debate words per year served in the Saeima, counted over the terms loaded here (12th–15th). Very short tenures extrapolate a few weeks.`],
    ['heat', L`Heat`, L`Heat of the words: exclamations, interjections, sharp language (0–1)`],
    ...(voted ? [['participation', L`Votes cast`, L`Share of the votes held while the member had a seat in which they voted for, against or abstained. Absences count as not voting; the records don't say why somebody was absent.`], ['with_faction', L`With party`, L`How often they voted like their own party's majority`]] : []),
    ...(checked ? [['claims', L`Claims`, L`Factual claims in this member's speeches that an AI checked. Only debates on bills with an AI answer are covered.`],
      ['claims_true', L`True`, L`How many of the checked claims the AI's sources support. A count, not a score: it depends on which bills were analysed here.`], ['claims_false', L`False`, L`How many of the checked claims the AI's sources contradict; disputed and unverifiable claims are counted apart. A count, not a score: it depends on which bills were analysed here.`]] : [])];
  const numeric = new Set(['age', 'speeches', 'words', 'years_total', 'words_per_year', 'heat', 'participation', 'with_faction', 'claims', 'claims_true', 'claims_false']);
  view.innerHTML = `
  <div class="head"><h1>${L`Members`}</h1><p>${term === 15 ? L`"New" means the Saeima's own profile lists no earlier term.` : L`Deputies of the ${ord(term)} Saeima, including those who left during the term.`} ${L`Names can be typed without diacritics (<i>stepanenko</i> finds Stepaņenko). Click a column to sort.`}</p>
   <div class="row" style="margin-top:10px"><input id="mq" type="search" placeholder="${L`Find a member`}" value="${esc(st.q)}" aria-label="${L`Find a member`}" style="width:min(100%,280px)">
   <select id="mf" aria-label="${L`Party`}"><option value="">${L`All parties`}</option>${facs.map(f => `<option ${f === st.f ? 'selected' : ''}>${esc(f)}</option>`).join('')}</select><span class="small" id="mcount" role="status"></span></div>
   ${groups.length ? `<div class="chips" id="mwho" role="group" aria-label="${L`New vs returning`}">${groups.map(([k, l, is]) => `<button class="chip" data-w="${k}">${l} ${deps.filter(is).length}</button>`).join('')}</div>` : ''}</div>
  <div class="card"><div class="scroll"><table class="sticky1" data-sort="members"><thead><tr>${cols.map(([k, l, t]) => `<th class="${numeric.has(k) ? 'num' : ''}" ${k === 'words' ? 'data-init' : ''} ${t ? `data-tip="${esc(t)}"` : ''}>${l}</th>`).join('')}</tr></thead><tbody id="mt"></tbody></table></div></div>`;
  const draw = () => {
    choose(st, standard, 'members');
    const qf = fold(st.q);
    const found = deps.filter(d => (!st.f || d.faction === st.f) && (!qf || fold(d.name + ' ' + d.faction).includes(qf)));
    const rows = found.filter(inGroup), hidden = found.length - rows.length;
    view.querySelectorAll('[data-w]').forEach(b => b.setAttribute('aria-pressed', b.dataset.w === (st.who || 'all')));
    $('#mcount').textContent = L`${rows.length} of ${deps.length}`;
    const n = (d, k, shown, more = '') => `<td class="num" data-s="${d[k] ?? ''}" ${more}>${shown}</td>`;
    $('#mt').innerHTML = rows.map(d => `<tr class="click" data-go="#members/${encodeURIComponent(d.person)}"><td data-s="${esc(d.last ? d.last + ' ' + d.first : d.name)}"><a class="rowlink" href="#members/${encodeURIComponent(d.person)}"><b>${esc(d.name)}</b></a> ${term === 15 ? badge(d) : ''}${term === 15 && d.status === 'previous' ? ` <span class="small">${L`(left)`}</span>` : ''}</td><td class="nb">${partyTag(d.faction)}</td>
      ${n(d, 'age', d.age ?? '–')}${n(d, 'speeches', num(d.speeches))}${n(d, 'words', num(d.words))}<td>${d.top_topic ? topicLink(d.top_topic) : '–'}</td>
      ${n(d, 'years_total', yrs(d.years_total))}${n(d, 'words_per_year', num(d.words_per_year))}${n(d, 'heat', d.heat == null ? '–' : dec(d.heat.toFixed(2)))}
      ${voted ? n(d, 'participation', pct(d.participation)) + n(d, 'with_faction', pct(d.with_faction)) : ''}
      ${checked ? n(d, 'claims', d.claims || '–') + ['claims_true', 'claims_false'].map(k => n(d, k, d[k] ?? '–', d.facts ? `data-tip="${esc(factTip(d.facts))}"` : '')).join('') : ''}</tr>`).join('') || `<tr><td colspan="${cols.length}">${hidden ? L`Nobody in this group matches, but ${hidden} other ${hidden > 1 ? 'members do' : 'member does'}. <button class="link" id="mall">Show everyone</button>` : L`Nobody matches.`}</td></tr>`;
    if ($('#mall')) $('#mall').onclick = () => { st.who = 'all'; draw(); };
    sortables();
  };
  $('#mq').oninput = e => { st.q = e.target.value; draw(); };
  $('#mf').onchange = e => { st.f = e.target.value; draw(); };
  view.querySelectorAll('[data-w]').forEach(b => b.onclick = () => { st.who = b.dataset.w; draw(); });
  draw();
}

// ---- fact-check statistics: the claims AI answers checked, counted per member or party
// Counts only, no percentages: the AI chose the claims, in the few debates somebody had analysed
const FACTS = ['supported', 'disputed', 'false', 'unverifiable'];
const factTip = c => `<b>${L`${c.n} claims checked`}</b><br>${FACTS.map(k => `${VERDICT[k][1]}: ${c[k]}`).join('<br>')}`;
const factBar = c => c.n ? `<span class="fbar" data-tip="${esc(factTip(c))}">${FACTS.filter(k => c[k]).map(k => `<i class="${VERDICT[k][0]}" style="flex-grow:${c[k]}"></i>`).join('')}</span>` : '';
const factLegend = c => `<div class="legend">${FACTS.map(k => `<span><i class="sw f-${VERDICT[k][0]}"></i>${VERDICT[k][1]} <b>${c[k]}</b></span>`).join('')}</div>`;
const factNote = f => `<p class="small">${f.claims?.length ? L`Checked by ${[...new Set(f.claims.map(c => c.model).filter(Boolean))].map(esc).join(', ')}.` + ' ' : ''}${L`An AI picked out the factual claims in the speeches and checked them on the web. Only debates on the ${f.bills} bills with an AI answer are covered: ${f.read} of ${f.speeches} debate speeches here. This is a sample, and the verdicts can be wrong: open the sources. Disputed and unverifiable claims are not counted as false.`}</p>`;
const factKpi = c => `<div class="kpi" data-tip="${esc(factTip(c))}"><b>${c.n}</b><span>${L`claims checked by an AI: ${c.supported} supported, ${c.false} false`}</span></div>`;
const factAll = a => L`All members together: ${num(a.n)} claims, of them ${num(a.supported)} supported, ${num(a.disputed)} disputed, ${num(a.false)} false.`;
function factSection(f) {
  if (!f.bills) return '';
  const c = f.counts;
  return `<section class="card"><h3>${L`What AI fact-checks of their claims found`}</h3>
   ${c.n ? `${factBar(c)}${factLegend(c)}<p class="small">${factAll(f.all)}</p>` : `<p class="small">${L`No checked claims by this member yet.`}</p>`}
   ${factNote(f)}
   ${c.n ? `<details id="fclaims"><summary>${L`The ${c.n} checked claims`}</summary><div class="chips">${['all', ...FACTS].filter(k => k === 'all' || c[k]).map(k => `<button class="chip" data-v="${k}" aria-pressed="${k === 'all'}">${k === 'all' ? L`All` : VERDICT[k][1]} ${k === 'all' ? c.n : c[k]}</button>`).join('')}</div><div id="flist"></div></details>` : ''}</section>`;
}
function wireFacts(root, f) {
  const box = root.querySelector('#fclaims'); if (!box) return;
  const draw = v => {
    box.querySelector('#flist').innerHTML = `<div class="scroll"><table class="facts" data-sort="claims"><thead><tr><th>${L`Verdict`}</th><th>${L`Claim`}</th><th data-desc>${L`Debate`}</th><th data-nosort>${L`Why`}</th></tr></thead><tbody>${f.claims.filter(c => v === 'all' || c.verdict === v).map(c => `<tr><td data-s="${FACTS.indexOf(c.verdict)}">${stat(VERDICT[c.verdict])}</td><td>${esc(c.claim)}</td><td class="small nb" data-s="${esc(c.date)}"><a href="${billHref(c.bill)}">${esc(c.bill)}</a><br>${esc(c.date)}</td><td class="small">${esc(c.explanation)} ${cite(c.refs, c)} <span class="nb">· ${esc(c.model)}</span></td></tr>`).join('')}</tbody></table></div>`;
    sortables(box);
    box.querySelectorAll('[data-v]').forEach(b => b.setAttribute('aria-pressed', b.dataset.v === v));
  };
  box.querySelectorAll('[data-v]').forEach(b => b.onclick = () => draw(b.dataset.v));
  draw('all');
}

async function profile(person, note) {
  const d = await api('deputy/' + encodeURIComponent(person), {term});
  const rec = d.records.find(r => r.term === term) || d.records[0];
  const P = d.person;
  const born = P?.birth_year ? `${L`Born ${P.birth_year}`} <span data-tip="${esc(P.birth_src)}${P.birth_src === 'Wikidata' ? ` ${L`(not official)`}` : ''}" class="badge src">${esc(P.birth_src === 'Wikidata' ? 'Wikidata' : 'CVK')}</span>` : `<span data-tip="${L`No birth year in the CVK 2026 candidate data or Wikidata`}">${L`Birth year unknown`}</span>`;
  const cur = d.terms.find(t => t.term === term) || {}, prevT = d.terms.find(t => t.term < term);
  const tp = d.topics.filter(t => t.term === term && t.topic !== 'other'), mx = tp[0]?.w || 1;
  const prevTopics = d.topics.filter(t => prevT && t.term === prevT.term && t.topic !== 'other').slice(0, 5);
  const pos = Object.fromEntries(d.positions.map(p => [p.position, p.n]));
  const mxW = Math.max(...d.timeline.map(x => x.w), 1);
  view.innerHTML = `<p><a href="#members">${L`← All members`}</a></p>
  <div class="head"><h1>${esc(rec.name)} ${term === 15 ? badge(rec) : ''}</h1>
   <p>${partyTag(rec.faction, rec.faction_label)} · ${ord(term)} Saeima${rec.district ? ' · ' + L`${esc(rec.district)} district` : ''}${P?.terms?.filter(t => t !== term).length ? L` · also served in the ${P.terms.filter(t => t !== term).map(ord).join(', ')} Saeima` : ''}${rec.url ? ` · <a href="${esc(rec.url)}">${L`Saeima profile`}</a>` : ''}</p>
   ${note ? `<p class="small">${esc(note)}</p>` : ''}
   <div class="row"><a class="chip" href="#ask/${encodeURIComponent('?' + rec.name)}">${L`✦ Ask about this deputy`}</a></div></div>
   <div class="kpis">
    <div class="kpi"><b>${cur.speeches || 0}</b><span>${L`debate speeches in ${cur.sittings || 0} sittings`}</span></div>
    <div class="kpi"><b>${num(cur.words)}</b><span>${L`words`}</span></div>
    <div class="kpi"><b>${P?.age ?? '–'}</b><span>${born}${P?.age && P.first_year ? `<br>${L`first elected ${P.first_year}, at about ${P.first_year - P.birth_year}`}` : ''}</span></div>
    <div class="kpi"><b>${yrs(P?.years_total)}</b><span>${L`in the Saeima, all terms (${(P?.terms || []).map(ord).join(', ')})`}</span></div>
    <div class="kpi" data-tip="${L`Debate words spoken in the 12th–15th Saeima divided by the time served in those terms${P?.years_loaded < .5 ? L`. Short tenure: extrapolated from a few weeks.` : ''}`}"><b>${num(P?.words_per_year)}</b><span>${L`words per year in the Saeima${P?.wpy_rank && P.years_loaded >= .5 ? ` ${L`· #${P.wpy_rank} of ${P.wpy_of}`}` : ''}`}</span></div>
    <div class="kpi"><b>${cur.heat == null ? '–' : dec(cur.heat.toFixed(2))}</b><span>${L`average heat of words`}</span></div>
    ${d.voting ? `<div class="kpi" data-tip="${L`Absent from ${num(d.voting.votes - d.voting.present)} votes, present but did not vote in ${num(d.voting.present - d.voting.cast)}. The records don't say why somebody was absent.`}"><b>${pct(d.voting.cast / d.voting.votes)}</b><span>${L`took part in ${num(d.voting.cast)} of the ${num(d.voting.votes)} votes held while in office`}</span></div><div class="kpi"><b>${pct(d.voting.with_faction)}</b><span>${L`votes with own party's majority`}</span></div>` : ''}
    ${d.facts.counts.n ? factKpi(d.facts.counts) : ''}
   </div>
   ${factSection(d.facts)}
   ${d.voting ? `<div class="card" style="margin-bottom:16px"><h3>${L`How they voted`}</h3><div id="mvotes"></div></div>` : ''}
   <div class="prof">
    <div class="card">
     <h3>${L`Topics`}</h3>${hbars(tp.slice(0, 8).map(t => ({label: topicLink(t.topic), v: t.w, color: fc(rec.faction), tip: L`${t.n} speeches`})), mx) || `<p class="small">${L`No debate speeches yet.`}</p>`}
     <h3 style="margin-top:14px">${L`Activity by sitting`}</h3>
     <svg class="fill" viewBox="0 0 300 60" height="60" preserveAspectRatio="none">${d.timeline.map((x, i, a) => { const bw = 300 / Math.max(a.length, 1); return `<rect x="${i * bw + 1}" y="${55 - x.w / mxW * 52}" width="${Math.max(1, bw - 2)}" height="${x.w / mxW * 52}" rx="2" fill="${fc(rec.faction)}" data-tip="${esc(x.date)}: ${L`${x.n} speeches, ${num(x.w)} words`}"/>`; }).join('')}<line x1="0" x2="300" y1="55" y2="55" stroke="var(--axis)"/></svg>
     <p class="small">${L`Calls to vote: ${pos.support || 0} for · ${pos.oppose || 0} against · ${(pos.unclear || 0) + (pos.mixed || 0)} no clear call`}</p>
     ${d.closest_outside.length ? `<h3 style="margin-top:14px">${L`Votes most like… (other parties)`}</h3>${hbars(d.closest_outside.map(s => ({label: `<a href="#members/${encodeURIComponent(s.person)}">${esc(s.name)}</a>`, v: s.agree, color: fc(s.faction), tip: L`${esc(s.faction)} · same vote in ${pct(s.agree)} of ${s.n} shared votes`})), 1, v => pct(v))}` : ''}
     ${d.furthest.length ? `<h3 style="margin-top:14px">${L`Votes least like…`}</h3>${hbars(d.furthest.slice(0, 5).map(s => ({label: `<a href="#members/${encodeURIComponent(s.person)}">${esc(s.name)}</a>`, v: s.agree, color: fc(s.faction), tip: L`${esc(s.faction)} · ${s.n} shared votes`})), 1, v => pct(v))}` : ''}
     ${d.words.length ? `<h3 style="margin-top:14px">${L`Their distinctive words`}</h3><div class="words">${d.words.map(w => `<a href="${findHref({text: w.form, faction: rec.faction || ''})}" data-tip="${L`${w.n} times, ${dec(w.ratio)}× the Saeima average`}">${esc(w.form)}</a>`).join('')}</div>` : ''}
     ${prevT ? `<h3 style="margin-top:14px">${L`In the ${prevT.term}th Saeima`}</h3><p class="small">${L`${prevT.speeches} debate speeches, ${num(prevT.words)} words. Main topics: ${prevTopics.map(t => esc(T(t.topic))).join(', ') || '–'}.`}</p>` : ''}
    </div>
    <div class="card"><h3>${L`Speeches`}</h3><p class="small">${L`${d.speeches_total > d.speeches.length ? L`The newest ${d.speeches.length} of ${num(d.speeches_total)}.` : L`Newest first.`} Labels marked <span class="badge src">rules</span> are automatic.`}</p>
     ${d.speeches.map(s => `<div class="sp"><div class="meta"><span>${esc(s.date)}</span>${s.position && s.position !== 'unclear' ? `<span class="tag ${esc(s.position)}">${esc(tr(s.position))}</span>` : ''}<span>${topicLink(s.topic)}</span>${srcBadge(s.topic_src)}<span>${esc(tr(s.role))}</span>${s.vote_cast ? `<span>${esc(voted(s.vote_cast))}</span>` : ''}${s.applause ? `<span>${L`${s.applause} applause`}</span>` : ''}</div>
       <div style="font-size:13px;margin-top:2px">${s.bill ? `<a class="tlink" href="${billHref(s.bill)}">${esc(s.agenda)}</a> <span class="small nb">${esc(s.bill)}</span> ${aiBadge(s)}` : esc(s.agenda)}</div>
       ${s.summary ? `<p style="margin:4px 0">${esc(s.summary)}</p>` : ''}
       <p class="ctx">${esc(s.pre)}${s.hit ? qmark(s.hit, s.quote_src) : ''}${esc(s.post)}</p>
       <details data-id="${esc(s.id)}"><summary>${L`Full text (${s.words} words)`}</summary><div class="full">${L`Loading…`}</div></details></div>`).join('') || `<p class="small">${L`None in this term.`}</p>`}
    </div>
   </div>`;
  wireFullText(view);
  wireVotes(view);
  wireFacts(view, d.facts);
  sortables();
  if (d.voting) await voteList($('#mvotes'), person);
}

// ---------------------------------------------------------------- seat map
async function seats() {
  // the 15th Saeima: the real seating plan (saeima.lv seat chart); earlier terms have no published seating,
  // so their deputies are drawn in the same chamber shape, grouped by party
  const real = term === 15;
  const all = real ? (await api('seats')).seats : layoutSeats(await deputies());
  const people = all.filter(x => x.name);
  const standard = {find: '', mode: 'faction'}, st = choices(standard, 'seats');
  let find = st.find;
  const facs = [...new Set(people.map(d => d.faction))].map(f => ({f, n: people.filter(d => d.faction === f).length})).sort((a, b) => b.n - a.n);
  const modes = [['faction', L`Party`], ['new', L`New vs returning`], ['words', L`Words spoken`], ['wpy', L`Words / year in Saeima`], ['age', L`Age`], ['years', L`Years in Saeima`], ['heat', L`Heat of words`], ['loyal', L`Votes with party`]]
    .filter(([k]) => (real || k !== 'new') && (k !== 'loyal' || people.some(d => d.with_faction != null)));  // "new" exists for the 15th Saeima only
  const mode = modes.some(([k]) => k === st.mode) ? st.mode : 'faction';
  const intro = real
    ? L`Where each of the ${people.length} deputies sits in the chamber, from the Saeima's own <a href="https://www.saeima.lv/lv/deputati/deputatu-izvietojums-saeimas-sezu-zale/">seating chart</a>. Hover for details, click to open a profile, or type a name to find a seat (diacritics optional).`
    : L`The Saeima publishes its seating chart only for the current chamber, so this is <b>not where they sat</b>: all ${people.length} people who held a seat in the ${ord(term)} Saeima at some point (100 at a time; substitutes and replacements included) are grouped by party, as at the end of the term. Hover for details, click to open a profile, or type a name to find someone.`;
  view.innerHTML = `<div class="head"><h1>${L`Seat map`}</h1>
   <p>${intro}</p>
   <div class="row" style="margin:10px 0"><input id="sfind" type="search" placeholder="${L`Find a deputy, e.g. stepanenko`}" value="${esc(find)}" aria-label="${L`Find a deputy's seat`}" style="width:min(100%,300px)"><span class="small" id="sfound"></span></div>
   <div class="chips">${modes.map(([k, l]) => `<button class="chip" data-m="${k}" aria-pressed="${k === mode}">${l}</button>`).join('')}</div></div>
   <div class="card"><p class="small only-small" id="hzoom"></p><div class="scroll" id="hbox"><div class="chart" id="hemi"></div></div><div class="legend" id="hlegend"></div></div>`;
  view.querySelectorAll('[data-m]').forEach(b => b.onclick = () => { st.mode = b.dataset.m; choose(st, standard, 'seats'); redraw(seats); });
  const ext = k => { const v = people.map(d => d[k]).filter(v => v != null); return [Math.min(...v), Math.max(...v)]; };
  const scale = (k, d, sq) => { const [lo, hi] = ext(k); if (d[k] == null) return 'var(--mid)'; const t = (d[k] - lo) / ((hi - lo) || 1); return seq(sq ? Math.sqrt(t) : t); };
  const color = d => mode === 'faction' ? fc(d.faction) : mode === 'new' ? (d.new ? 'var(--new)' : 'var(--axis)')
    : mode === 'words' ? scale('words', d, true) : mode === 'wpy' ? scale('words_per_year', d, true) : mode === 'age' ? scale('age', d)
    : mode === 'years' ? scale('years_total', d) : mode === 'heat' ? scale('heat', d) : (d.with_faction == null ? 'var(--mid)' : seq((d.with_faction - .8) / .2));
  const range = k => { const [lo, hi] = ext(k); return `${num(lo)} → ${num(hi)}`; };
  $('#hlegend').innerHTML = {faction: facs.map(x => `<span>${sw(x.f)}${esc(x.f || '–')} · ${x.n}</span>`).join('') + (real ? `<span>${L`bold outline = newly elected`}</span>` : ''),
    new: `<span><i class="sw" style="background:var(--new)"></i>${L`new (${people.filter(d => d.new).length})`}</span><span><i class="sw" style="background:var(--axis)"></i>${L`returning (${people.filter(d => !d.new).length})`}</span>`,
    words: `<span>${L`light → dark: debate words ${range('words')} (square-root scale)`}</span>`, wpy: `<span>${L`light → dark: words per year in the Saeima ${range('words_per_year')}`}</span>`,
    age: `<span>${L`light → dark: age ${range('age')}${people.some(d => d.age == null) ? ` ${L`· palest grey = birth year unknown (${people.filter(d => d.age == null).length})`}` : ''}`}</span>`, years: `<span>${L`light → dark: years in the Saeima, ${yrs(ext('years_total')[0])} → ${yrs(ext('years_total')[1])}`}</span>`,
    heat: `<span>${L`light = calm · dark = heated words · grey = no speeches`}</span>`, loyal: `<span>${L`light = votes with own party ≤80% · dark = 100% · grey = no votes`}</span>`}[mode] + (real ? `<span>${L`grey dots: government and President seats`}</span>` : '');
  const label = d => `${d.first ? d.first[0] + '.' : ''} ${d.last || d.name.split(' ').slice(-1)[0]}`;
  const S = 5, narrow = matchMedia('(max-width:900px)');
  // on a small screen the whole chamber is drawn as dots; a tap enlarges it, with the names, at that spot
  let big = !!kept().big;
  const draw = () => {
    const dots = narrow.matches && !big;
    $('#hemi').style.minWidth = narrow.matches && big ? '1100px' : '';
    $('#hzoom').innerHTML = `<button class="chip" id="hbig">${big ? L`Show the whole chamber` : L`Enlarge, with names`}</button> ${dots ? L`or tap a part of the chamber` : ''}`;
    $('#hbig').onclick = () => zoom(.5);
    const f = fold(find.trim());
    const hit = d => f && fold(d.name).includes(f);
    const n = f ? people.filter(hit).length : 0;
    $('#sfound').innerHTML = f ? (n ? `${L`${n} found`}${n < 6 ? ': ' + people.filter(hit).map(d => personLink(d.person, d.name)).join(', ') : ''}` : L`no match`) : '';
    $('#hemi').innerHTML = dots ? `<svg viewBox="-60 -60 1620 900" role="img" aria-label="${L`Seating plan of the Saeima`}">${all.map(x => {
      const on = x.name && hit(x);
      return `<circle cx="${(x.x * S).toFixed(1)}" cy="${(x.y * S).toFixed(1)}" r="${x.name ? on ? 34 : 24 : 9}" fill="${x.name ? color(x) : 'var(--axis)'}" opacity="${x.name && f && !on ? .25 : 1}" ${on || x.new && mode === 'faction' ? `stroke="var(--ink)" stroke-width="${on ? 9 : 5}"` : ''}/>`; }).join('')}</svg>`
    : `<svg viewBox="-110 -70 1720 940" role="group" aria-label="${L`Seating plan of the Saeima`}">` + all.map(x => {
      const X = (x.x * S).toFixed(1), Y = (x.y * S).toFixed(1);
      if (!x.name) return `<circle cx="${X}" cy="${Y}" r="7" fill="var(--axis)" data-tip="${esc(x.label || L`Seat`)}"/>`;
      let a = x.angle; if (a < -90) a += 180;  // keep every label upright
      const t = label(x), on = hit(x), dim = f && !on;
      const fit = t.length * 8.6 > 88 ? ' textLength="88" lengthAdjust="spacingAndGlyphs"' : '';  // long names squeeze to the seat
      return `<a href="#members/${encodeURIComponent(x.person)}"${on ? ' data-hit="1"' : ''}><g transform="translate(${X} ${Y}) rotate(${a})" opacity="${dim ? .18 : 1}"
        data-tip="<b>${esc(x.name)}</b>${x.new ? L` (new)` : ''}<br>${esc(x.faction || '')}${x.age ? L` · age ` + x.age : ''}${x.years_total != null ? ' · ' + yrs(x.years_total) + L` in Saeima` : ''}<br>${L`${x.speeches || 0} speeches, ${num(x.words)} words`}${x.words_per_year != null ? ' · ' + L`${num(x.words_per_year)} words/year` : ''}${x.top_topic ? `<br>${L`Main topic:`} ` + esc(T(x.top_topic)) : ''}${x.with_faction != null ? `<br>${L`Votes with party:`} ` + pct(x.with_faction) : ''}">
        <rect x="-48" y="-14" width="96" height="28" rx="14" fill="color-mix(in oklab, ${color(x)} 55%, var(--card))" stroke="${on ? 'var(--ink)' : color(x)}" stroke-width="${on ? 4 : x.new && mode === 'faction' ? 2.6 : 1.2}"/>
        <text text-anchor="middle" dominant-baseline="central" font-size="15" fill="var(--ink)" font-weight="${on ? 700 : 500}"${fit}>${esc(t)}</text></g></a>`;
    }).join('') + `<text x="750" y="900" text-anchor="middle" font-size="22" fill="var(--mute)">${real ? L`Presidium in front · ${people.length} deputies` : L`${ord(term)} Saeima · ${people.length} people who served, grouped by party · not the real seats`}</text></svg>`;
  };
  // bring the first match into view when the map is wider than the screen
  const reveal = () => $('#hemi [data-hit]')?.scrollIntoView({block: 'nearest', inline: 'center'});
  $('#sfind').oninput = e => { st.find = find = e.target.value; choose(st, standard, 'seats'); draw(); reveal(); };
  // at: where in the width to look, 0–1
  const zoom = at => { big = !big; keep({big}); draw(); const box = $('#hbox'); box.scrollLeft = at * box.scrollWidth - box.clientWidth / 2; $('#hbig').focus({preventScroll: true}); };
  $('#hemi').onclick = e => { if (narrow.matches && !big) { const b = $('#hemi').getBoundingClientRect(); zoom((e.clientX - b.left) / b.width); } };
  narrow.onchange = () => $('#hemi') && draw();
  draw(); reveal();
  if (narrow.matches && big && !find) $('#hbox').scrollLeft = ($('#hbox').scrollWidth - $('#hbox').clientWidth) / 2;
}

// a chamber-shaped layout for terms without a published seating chart: rows of seats on arcs, filled
// party by party from left to right (each party gets a wedge), in the same units as the real chart
function layoutSeats(deps) {
  const n = deps.length, gap = 37, rowGap = 108, r0 = 330, cx = 750, cy = 830;
  let rows = 1;
  const cap = k => Math.floor(Math.PI * (r0 + k * rowGap) / gap);
  while ([...Array(rows).keys()].reduce((a, k) => a + cap(k), 0) < n) rows++;
  const total = [...Array(rows).keys()].reduce((a, k) => a + cap(k), 0);
  const seats = [];
  let left = n;
  for (let k = 0; k < rows; k++) {
    const m = k === rows - 1 ? left : Math.min(left, Math.round(n * cap(k) / total));
    left -= m;
    const r = r0 + k * rowGap;
    for (let i = 0; i < m; i++) {
      const th = Math.PI * (1 - (i + .5) / m);  // left (180°) to right (0°)
      seats.push({th, r, x: (cx + r * Math.cos(th)) / 5, y: (cy - r * Math.sin(th)) / 5, angle: -th * 180 / Math.PI});
    }
  }
  seats.sort((a, b) => b.th - a.th || a.r - b.r);
  const size = {}; deps.forEach(d => size[d.faction] = (size[d.faction] || 0) + 1);
  const order = [...deps].sort((a, b) => ((a.faction === 'IND') - (b.faction === 'IND')) || (size[b.faction] - size[a.faction])
    || String(a.faction).localeCompare(String(b.faction)) || a.name.localeCompare(b.name));
  return seats.map((st, i) => ({...order[i], x: st.x, y: st.y, angle: st.angle}));
}

// ---------------------------------------------------------------- search
async function search(arg) {
  // "#search/%3Ftext=…": how links to a search looked before
  if (arg?.startsWith('?')) history.replaceState(history.state, '', address('search', '', {term: 'all', ...Object.fromEntries([...new URLSearchParams(arg.slice(1))].filter(([, v]) => v))}));
  const standard = {text: '', faction: '', topic: '', term: '', mode: 'words'}, st = choices(standard, 'search');
  st.term = st.term === 'all' || 'term' in place()[2] && M.terms.some(t => String(t.term) === st.term) ? st.term : String(term);
  if (st.mode !== 'meaning') st.mode = 'words';
  const {mode} = st;
  const EX = mode === 'words' ? ['airBaltic', 'valsts valoda', 'pensijas', 'Rail Baltica'] : ['pensiju palielināšana', 'skolotāju trūkums laukos', 'robežas aizsardzība pret droniem'];
  view.innerHTML = `<div class="head"><h1>${L`Search speeches`}</h1>
   <div class="chips" role="group" aria-label="${L`Search mode`}"><button class="chip" data-mode="words" aria-pressed="${mode === 'words'}">${L`Words`}</button><button class="chip" data-mode="meaning" aria-pressed="${mode === 'meaning'}">${L`Meaning`}</button></div>
   <p>${mode === 'words' ? L`Full-text search over every deputy speech in all loaded terms. Latvian endings are matched by prefix (<i>budžet</i> finds budžets, budžetu…), and diacritics are optional.`
     : L`Finds passages that <i>mean</i> something close to your text, even in other words (“pensiju palielināšana” also finds “vecuma pabalstu celšana”). A small multilingual model runs on this computer; nothing is sent anywhere. Write a phrase or a sentence, in Latvian for best results.`}</p>
   <form class="row" id="sf"><input id="sq" type="search" placeholder="${L`e.g. ${esc(EX[0])}`}" value="${esc(st.text)}" style="width:min(100%,360px)" aria-label="${L`Search text`}">
   <select id="st" aria-label="${L`Term`}">${M.terms.map(t => `<option value="${t.term}">${ord(t.term)} Saeima</option>`).join('')}<option value="">${L`All terms`}</option></select>
   <select id="sfac" aria-label="${L`Party`}"><option value="">${L`All parties`}</option>${[...new Set(M.factions.map(f => f.faction))].map(f => `<option>${esc(f)}</option>`).join('')}</select>
   <select id="stop" aria-label="${L`Topic`}"><option value="">${L`All topics`}</option>${Object.entries(M.topics).map(([k, v]) => `<option value="${k}">${esc(tr(v))}</option>`).join('')}</select>
   <button class="chip" type="submit">${L`Search`}</button><button class="chip" type="button" id="sask" data-tip="${L`Claude reads the closest speeches and answers with a quote and a link for every statement`}">${L`✦ Ask the archive`}</button></form>
   <p class="small">${L`Try: ${EX.map(x => `<button class="link" data-ex="${esc(x)}">${esc(x)}</button>`).join(' · ')}`}</p></div><div id="sres" aria-live="polite"></div>`;
  $('#st').value = st.term === 'all' ? '' : st.term; $('#sfac').value = st.faction; $('#stop').value = st.topic;
  view.querySelectorAll('[data-mode]').forEach(b => b.onclick = () => { st.text = $('#sq').value.trim(); st.mode = b.dataset.mode; choose(st, standard, 'search'); keep({limit: null}); redraw(search); });
  view.querySelectorAll('[data-ex]').forEach(b => b.onclick = () => { $('#sq').value = b.dataset.ex; run(); });
  const card = (r, extra, body) => `<div class="card sp" style="margin:8px 0"><div class="meta"><span>${esc(r.date)}</span><a href="#members/${encodeURIComponent(r.person || '')}"><b>${esc(r.speaker)}</b></a><span>${r.term === term ? partyTag(r.faction) : sw(r.faction) + esc(r.faction || '')}</span><span>${r.term === term ? topicLink(r.topic) : esc(T(r.topic))}</span>${r.position && r.position !== 'unclear' ? `<span class="tag ${esc(r.position)}">${esc(tr(r.position))}</span>` : ''}${extra}${r.bill ? `<span><a href="#bills/${encodeURIComponent(r.bill)}">${esc(r.bill)}</a> ${aiBadge(r)}</span>` : ''}</div>
    <div style="font-size:13px">${esc(r.agenda)}</div>${body}
    <details data-id="${esc(r.id)}"><summary>${L`Full text (${r.words} words)`}</summary><div class="full">${L`Loading…`}</div></details></div>`;
  let runs = 0;  // typing or changing a filter starts a new search: only the last one may draw
  const run = async (limit = 40) => {
    const mine = ++runs, res = $('#sres'), text = $('#sq').value.trim();
    keep({limit});
    const f = {term: $('#st').value, faction: $('#sfac').value, topic: $('#stop').value};
    Object.assign(st, {...f, text, term: f.term || 'all'}); choose(st, standard, 'search');
    if (mode === 'meaning' && !text) { res.innerHTML = ''; api('semantic/warm').catch(() => {}); return; }  // loads the model meanwhile
    res.innerHTML = `<p class="muted">${mode === 'meaning' ? L`Searching by meaning… (the first search loads the model, a few seconds)` : L`Searching…`}</p>`;
    let d;
    try { d = await api(mode === 'meaning' ? 'semantic' : 'search', {text, ...f, limit}); }
    catch (e) { if (e instanceof Stale) throw e; if (mine === runs) res.innerHTML = `<p>${L`Search failed: ${esc(trMsg(e.message))}`}</p>`; return; }
    if (mine !== runs) return;
    if (mode === 'meaning') {
      res.innerHTML = (d.rows.length ? `<p class="small">${L`${d.rows.length} closest passages, one per speech. The score is similarity of meaning (0–1): above ~0.6 is usually on point.`}</p>` : `<p>${L`Nothing close in meaning with these filters.`}</p>`) +
        d.rows.map(r => card(r, `<span data-tip="${L`Similarity of meaning`}">${dec(r.score.toFixed(2))}</span>`, `<p style="margin:4px 0">…${esc(r.before)}<mark class="sem">${esc(r.passage)}</mark>${esc(r.after)}…</p>`)).join('');
    } else {
      const hl = x => esc(x).replace(/\[\[/g, '<mark>').replace(/\]\]/g, '</mark>');
      const others = d.by_term.filter(b => String(b.term) !== f.term);
      res.innerHTML = `<p class="small">${text ? L`${num(d.count)} matching speech${d.count === 1 ? '' : 'es'}${d.count > d.rows.length ? L`, the ${d.rows.length} best shown` : ''}.` : L`${num(d.count)} debate speeches with these filters, the newest ${d.rows.length} shown.`}
        ${others.length && f.term ? L`In other terms: ${others.map(b => `<button class="link" data-t="${b.term}">${ord(b.term)} (${num(b.n)})</button>`).join(', ')}.` : ''}</p>` +
        d.rows.map(r => card(r, '', `<p style="margin:4px 0">${hl(r.snip)}${text ? '' : '…'}</p>${r.quote ? `<p class="ctx" style="margin:4px 0">${L`Key quote: ${qmark(r.quote, r.quote_src)}`}</p>` : ''}`)).join('') +
        (d.count > d.rows.length && limit < 200 ? `<p><button class="chip" id="smore">${L`Show up to 200`}</button></p>` : '');
      res.querySelectorAll('[data-t]').forEach(b => b.onclick = () => { $('#st').value = b.dataset.t; run(); });
      if ($('#smore')) $('#smore').onclick = () => run(200);
    }
    wireFullText(res);
  };
  $('#sask').onclick = () => { location.hash = 'ask' + ($('#sq').value.trim() ? '/' + encodeURIComponent('?' + $('#sq').value.trim()) : ''); };
  $('#sf').onsubmit = e => { e.preventDefault(); run(); };
  ['#st', '#sfac', '#stop'].forEach(x => $(x).onchange = () => run());
  await run(kept().limit || 40);
}

// ---------------------------------------------------------------- LLM round trip (shared)
const STATUS = {kept: ['good', L`Kept`], partly_kept: ['warn', L`Partly kept`], in_progress: ['warn', L`In progress`], not_kept: ['bad', L`Not kept`],
  broken: ['bad', L`Acted against it`], no_action: ['none', L`No action found`], unclear: ['none', L`Unclear`]};
const VERDICT = {supported: ['good', L`Supported`], disputed: ['warn', L`Disputed`], false: ['bad', L`False`], unverifiable: ['none', L`Unverifiable`]};
const stat = ([cls, label], t = '') => `<span class="status ${cls}" ${t ? `data-tip="${esc(t)}"` : ''}>${esc(label)}</span>`;
// a citation: S1 → link, OFFICIAL:memo → label, SPEECH:id → the speaker
function cite(refs, a, speeches = {}) {
  const src = Object.fromEntries((a.sources || []).map(s => [s.id, s]));
  // one chip per publisher, speaker or document: two LSM articles are one "LSM" chip listing both
  const items = [], byKey = new Map();
  for (const r of new Set(refs || [])) {
    let kind, label;
    if (src[r]) { kind = 'src'; label = src[r].publisher || r; }
    else if (r.startsWith('OFFICIAL:')) { kind = 'off'; label = {memo: tr('explanatory memo'), titania: tr('Titania'), likumi: 'likumi.lv', programme: tr('programme')}[r.slice(9)] || r; }
    else if (r.startsWith('SPEECH:')) { kind = 'speech'; label = speeches[r.slice(7)] || tr('speech'); }
    else if (r.startsWith('BILL:')) { kind = 'bill'; label = r.slice(5); }
    else continue;
    const k = kind + '|' + label;
    if (byKey.has(k)) byKey.get(k).refs.push(r); else { const it = {kind, label, refs: [r]}; byKey.set(k, it); items.push(it); }
  }
  const chip = it => {
    const short = it.label.length > 24 ? it.label.slice(0, 22) + '…' : it.label;
    if (it.kind === 'src') {
      const ss = it.refs.map(r => src[r]);
      const tip = ss.map(x => `<b>${x.publisher || ''}</b> ${x.date || ''}<br>${x.title || ''}${x.redirect ? `<br><i>${L`Link via a search tool's redirect: may stop working`}</i>` : ''}`).join('<br><br>');
      return `<a class="cite" href="${esc(ss[0].url)}" target="_blank" rel="noopener noreferrer" data-tip="${esc(tip)}">${esc(short)}${ss.length > 1 ? ` ×${ss.length}` : ''}</a>`;
    }
    if (it.kind === 'off') return `<span class="cite off">${esc(short)}</span>`;
    if (it.kind === 'bill') return `<a class="cite" href="#bills/${encodeURIComponent(it.label)}">${esc(short)}</a>`;
    return `<span class="cite">${esc(short)}</span>`;
  };
  return items.slice(0, 4).map(chip).join('') +
    (items.length > 4 ? `<span class="cite" data-tip="${esc(items.slice(4).map(it => it.label).join('<br>'))}">+${items.length - 4}</span>` : '');
}
// ---- export / import / ask Claude: one row of tools per bill or party
// target = {kind: 'bill'|'promises', term, bill|party, key, href}
const billKey = (term, bill) => `${term}-${bill.replace('/', '_')}`;
const partyKey = (term, party) => `${term}-${party.replace(/[^A-Za-z]/g, '').toLowerCase()}`;
const SRC = {code: ['Claude Code', L`Asked through Claude Code on this computer, on your Claude plan`], api: ['API', L`Asked through the Claude API from this app`], paste: [L`pasted`, L`Pasted from the clipboard`], file: [L`file`, L`Imported from a file`]};
const EFFORT = {auto: L`automatic`, low: L`low`, medium: L`medium`, high: L`high`, xhigh: L`very high`, max: L`maximum`};
const effortOf = a => EFFORT[a?._effort || a?.effort] ? L`${EFFORT[a._effort || a.effort]} effort` : '';
const MODEL_NOTE = {'claude-fable-5-2': L`The strongest and the most expensive model.`, 'claude-opus-5-6': L`The newest Opus: a good choice for most questions.`,
  'claude-opus-5-5': L`The previous Opus.`, 'claude-sonnet-5-6': L`Faster than Opus and about half the price.`, 'claude-haiku-5-5': L`The fastest and cheapest, meant for simple tasks.`};
// model and effort for the next Claude runs: one choice for the whole app, remembered on the server
const runPick = (s, kind) => `<div class="runpick"><label>${L`Model`}<select data-pick="model">${s.models.map(m => `<option value="${esc(m.id)}" ${m.id === s.model_id ? 'selected' : ''}>${esc(m.name)}</option>`).join('')}</select></label>
  <label>${L`Effort`}<select data-pick="effort">${s.efforts.map(e => `<option value="${e}" ${e === s.effort ? 'selected' : ''}>${esc(EFFORT[e] || e)}${e === 'auto' && kind ? ` (${esc(EFFORT[s.auto_effort[kind]])})` : ''}</option>`).join('')}</select></label>
  <p class="small">${MODEL_NOTE[s.model_id] || ''} ${L`With more effort Claude thinks and checks longer: slower, and more of your plan or budget.`}${kind ? '' : ' ' + L`Automatic: high for bills and promises, medium for the archive.`}</p></div>`;
const picked = root => { const v = k => root?.querySelector(`[data-pick=${k}]`)?.value; return v('model') ? {model: v('model'), effort: v('effort')} : {}; };
const wirePick = (root, change) => root.querySelectorAll('[data-pick]').forEach(el => el.onchange = () => change(picked(root), el.dataset.pick));
const post = (url, body) => fetch(url, {method: 'POST', headers: {'X-SaeimaRead': '1', 'Content-Type': 'application/json'}, body: JSON.stringify(body)})
  .then(async r => { const d = await r.json().catch(() => ({})); if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : r.status); return d; });
function dialog(html) {
  const d = document.createElement('dialog');
  d.className = 'dlg'; d.innerHTML = html; document.body.append(d);
  d.addEventListener('close', () => d.remove());
  d.addEventListener('click', e => { if (e.target.closest('[data-close]')) d.close(); });
  d.setAttribute('aria-labelledby', 'dlgname');
  const name = () => { const h = d.querySelector('h3'); if (h) h.id = 'dlgname'; };
  name(); new MutationObserver(name).observe(d, {childList: true});  // the contents are filled in later
  d.showModal(); return d;
}
const aiTools = t => `<div class="aitools">
  <span class="split"><a class="chip" href="${esc(t.href)}" download data-tip="${L`Download a Markdown file with instructions, the official context and the evidence, for a chat LLM with web search (Claude, ChatGPT, Gemini)`}">${L`⤓ Export file`}</a><button class="chip" data-act="copy" data-tip="${L`Copy the same text to the clipboard, to paste into a chat LLM`}">${L`⧉ Copy`}</button></span>
  <span class="split"><label class="chip" data-tip="${L`Import the JSON answer an LLM gave, from a file`}"><input type="file" data-act="file" accept=".json,.txt,.md" hidden><span class="lbl">${L`⤒ Import file`}</span></label><button class="chip" data-act="paste" data-tip="${L`Import the answer you copied from the chat`}">${L`⎘ Paste answer`}</button></span>
  <span class="split claude"><button class="chip" data-act="ask" data-tip="${L`Send the export to Claude from this app (through Claude Code, or the API if you chose it in the settings); the answer is checked and stored like an import`}">${L`✦ Ask Claude`}</button><button class="chip" data-act="cfg" aria-label="${L`Claude settings`}" data-tip="${L`Claude settings: model, effort, sign-in`}">⚙</button></span>
  <span class="job small" id="aijob" data-key="${esc(t.key)}" aria-live="polite"></span></div>`;
function wireAITools(t, done) {
  const root = $('.aitools'); if (!root) return;
  root.querySelector('[data-act=copy]').onclick = e => copyExport(t.href, e.currentTarget);
  root.querySelector('[data-act=paste]').onclick = () => pasteAnswer(done);
  root.querySelector('[data-act=ask]').onclick = () => askClaude(t, done);
  root.querySelector('[data-act=cfg]').onclick = () => claudeSettings();
  const f = root.querySelector('[data-act=file]');
  f.onchange = async () => { const x = f.files[0]; f.value = ''; if (x) sendAnswer(await x.text(), x.name, 'file', done); };
  fetch('/api/claude').then(r => r.json()).then(s => {
    const j = s.jobs.find(j => j.kind === t.kind && j.key === t.key), el = $('#aijob');  // the newest run for this page
    if (!j || el?.dataset.key !== t.key) return;
    if (j.status === 'running') { watchJob(j.id, t.key, done); return; }
    // a run that ended while the user was on another page: say how, until dismissed
    if (jobsSeen().includes(j.id)) return;
    if (j.status === 'done') {
      const shown = $('#aicard [data-ai][aria-pressed=true]')?.dataset.ai === j.answer;  // it is the answer on the page already
      if (shown) seeJob(j.id);
      el.innerHTML = `<span class="okline">${L`✓ Claude answered ${esc(when(j.finished * 1000))}`}</span>${shown ? '' : ` <button class="link" data-show>${L`Show it`}</button>`}`;
    }
    else jobEnded(el, j);
    const show = el.querySelector('[data-show]');
    if (show) show.onclick = () => { seeJob(j.id); depCache = {}; done(j.answer); };
  }).catch(() => {});
}
const jobsSeen = () => JSON.parse(localStorage.getItem('jobsSeen') || '[]');
const seeJob = id => localStorage.setItem('jobsSeen', JSON.stringify([id, ...jobsSeen().filter(x => x !== id)].slice(0, 50)));
function jobEnded(el, j) {
  el.className = 'job small err';
  el.innerHTML = `${esc(L`Claude ${j.status === 'cancelled' ? L`was stopped` : `${L`failed:`} ` + trMsg(j.error)}${j.cost ? ` ${L`· cost so far $${dec(j.cost.toFixed(2))}`}` : ''}`)} <button class="link">${L`Dismiss`}</button>`;
  el.querySelector('button').onclick = () => { seeJob(j.id); el.innerHTML = ''; };
}
// a button lights up for a moment: ok = green with ✓, fail = red with ✗; a second flash does not lose the label
function flash(el, text, kind = 'ok') {
  if (!el) return;
  const box = el.querySelector('.lbl') || el;  // the Import label keeps its file input
  box.dataset.label ??= box.innerHTML;
  clearTimeout(el._flash);
  box.textContent = text; el.classList.remove('ok', 'fail', 'warn'); el.classList.add(kind);
  el._flash = setTimeout(() => { box.innerHTML = box.dataset.label; el.classList.remove('ok', 'fail', 'warn'); delete box.dataset.label; }, 2200);
}
const toolBtn = act => $(`.aitools [data-act=${act}]`)?.closest('.chip');
async function copyExport(href, btn) {
  const get = () => fetch(href).then(r => { if (!r.ok) throw new Error(r.status); return r.text(); });
  try {
    // ClipboardItem takes a promise, so the copy still counts as part of the click while the file is made
    if (window.ClipboardItem && navigator.clipboard?.write) await navigator.clipboard.write([new ClipboardItem({'text/plain': get().then(t => new Blob([t], {type: 'text/plain'}))})]);
    else await navigator.clipboard.writeText(await get());
    flash(btn, L`✓ Copied`);
  } catch {
    const text = await get().catch(e => { flash(btn, L`✗ Failed`, 'fail'); return L`Could not make the export: ${e.message}`; });
    const d = dialog(`<h3>${L`Copy the export`}</h3><p class="small">${L`The browser did not allow copying. The text is selected below: press Ctrl+C (⌘C), then paste it into the chat.`}</p><textarea rows="12" readonly></textarea><div class="row end"><button class="chip" data-close>${L`Close`}</button></div>`);
    const ta = d.querySelector('textarea'); ta.value = text; ta.select();
  }
}
async function pasteAnswer(done) {
  let text = '';
  try { text = await navigator.clipboard.readText(); } catch { /* not allowed: ask for it below */ }
  if (text.includes('{')) return sendAnswer(text, 'clipboard', 'paste', done);
  const d = dialog(`<h3>${L`Paste an AI answer`}</h3><p class="small">${text.trim() ? L`The clipboard holds no JSON answer.` : L`The browser did not let the app read the clipboard.`} ${L`Paste the whole answer below (Ctrl+V or ⌘V): the JSON, or the chat reply that contains it.`}</p><textarea rows="12" placeholder="{ &quot;format&quot;: &quot;saeimaread-enrichment/1&quot;, … }"></textarea>
    <div class="row end"><button class="chip" data-close>${L`Cancel`}</button><button class="chip" type="submit">${L`Import`}</button></div>`);
  const ta = d.querySelector('textarea'); ta.focus();
  d.querySelector('[type=submit]').onclick = () => { d.close(); sendAnswer(ta.value, 'clipboard', 'paste', done); };
}
async function sendAnswer(text, name, source, done) {
  const act = source === 'paste' ? 'paste' : 'file';
  if (!text.trim()) { flash(toolBtn(act), L`✗ Empty`, 'fail'); return; }
  const r = await fetch(`/api/import?filename=${encodeURIComponent(name)}&source=${source}`, {method: 'POST', headers: {'X-SaeimaRead': '1', 'Content-Type': 'text/plain'}, body: text})
    .catch(e => ({ok: false, status: e.message, json: async () => ({})}));
  const d = await r.json().catch(() => ({}));
  if (!r.ok) {
    const dl = dialog(`<h3>${L`Import refused`}</h3><p>${esc(trMsg(String(d.detail || r.status)).replace(/^./, c => c.toUpperCase()))}.</p><p class="small">${L`Nothing was stored. The answer must be the JSON object in the format the export asks for (a chat reply that contains it in a code block works too).`}</p><div class="row end"><button class="chip" data-close>${L`Close`}</button></div>`);
    dl.addEventListener('close', () => flash(toolBtn(act), L`✗ Refused`, 'fail'));  // the dialog covers the button until then
    return;
  }
  depCache = {};  // members' claims are counted anew
  recount();
  await done(d.id);  // redraws the page with the new answer; then light up the button of the new page
  if (!d.warnings.length) { flash(toolBtn(act), L`✓ Imported`); return; }
  dialog(`<h3>${L`Imported, with ${d.warnings.length} warnings`}</h3><p class="small">${L`The answer is shown; these parts were dropped or marked:`}</p><ul class="small">${d.warnings.slice(0, 20).map(w => `<li>${esc(trMsg(w))}</li>`).join('')}</ul><div class="row end"><button class="chip" data-close>OK</button></div>`)
    .addEventListener('close', () => flash(toolBtn(act), L`✓ Imported, ${d.warnings.length} warnings`, 'warn'));
}
// Claude settings: which engine runs Ask Claude. Claude Code on this computer (the default) uses your Claude
// login and plan; the API key option is paid per token. A key is checked by the server and kept in data/secrets/.
async function claudeSettings(after) {
  const d = dialog(`<h3>${L`Claude settings`}</h3><p class="muted">${L`Loading…`}</p>`);
  const load = () => fetch('/api/claude').then(r => r.json());
  const draw = (s, note = '') => {
    const c = s.code, a = s.api;
    const codeState = c.ready ? L`<span class="status good">Connected</span> Claude Code ${esc(c.version || '')} found; the bridge is running.`
      : !c.running ? L`<span class="status bad">Not running</span> The bridge starts with the app: close the app and start it again with <code>launch.cmd</code>.`
      : L`<span class="status bad">Not found</span> The <code>claude</code> command is not installed on this computer (claude.com/claude-code).`;
    d.innerHTML = `<h3>${L`Claude settings`}</h3>${runPick(s)}
     <fieldset class="engines"><legend class="small">${L`Ask Claude runs with`}</legend>
      <label class="eng"><input type="radio" name="eng" value="code" ${s.engine === 'code' ? 'checked' : ''}><span>${L`<b>Claude Code on this computer</b> – your Claude login and plan (Pro, Max…): runs count toward the plan's usage limits, with no API tokens or cost.`}
        <span class="small">${codeState}</span></span></label>
      <div class="engbody" ${s.engine === 'code' ? '' : 'hidden'}>
       <div class="row"><button class="chip" id="ctest">${L`Check that Claude Code is signed in`}</button></div>
       <p class="small" id="ctestnote" aria-live="polite"></p>
       <p class="small">${L`Runs use ${esc(s.model)} with web search and web fetch only: no shell, no files, no MCP servers, none of your Claude Code settings. If Claude Code is not signed in, open a terminal, run <code>claude</code> and type <code>/login</code>.`}</p></div>
      <label class="eng"><input type="radio" name="eng" value="api" ${s.engine === 'api' ? 'checked' : ''}><span>${L`<b>Anthropic API key</b> – paid per token in the Claude Console, separately from a Claude plan.`}
        <span class="small">${a.configured ? L`<span class="status good">Key set</span> ${esc(trMsg(a.via))}${a.hint ? L` (ending ${esc(a.hint)})` : ''}` : `<span class="status none">${L`No key`}</span>`}</span></span></label>
      <div class="engbody" ${s.engine === 'api' ? '' : 'hidden'}>
       <form class="keyform"><label for="ckey">${a.saved ? L`Replace the saved key` : L`API key`}</label>
        <div class="row"><input id="ckey" type="password" autocomplete="off" spellcheck="false" placeholder="sk-ant-…" style="flex:1;min-width:220px">
        <button class="chip" type="submit">${L`Check and save`}</button></div></form>
       <p class="small">${L`Create a key in the Claude Console (platform.claude.com → API keys). It is checked with the API (free) and kept on this computer in <code>data/secrets/</code>, which is git-ignored and left out of the Docker image; only its last four characters are shown again. New API accounts have low rate limits, which a large bill can exceed (429).`}</p>
       ${a.saved ? `<div class="row"><button class="chip" data-forget>${L`Forget the saved key`}</button></div>` : ''}</div>
     </fieldset>
     <p class="small" id="cnote" aria-live="polite">${note}</p>
     <div class="row end"><button class="chip" data-close>${L`Close`}</button></div>`;
    wirePick(d, async (choice, which) => {
      try { draw(await post('/api/claude/choice', choice), L`✓ Saved for the next runs.`); d.querySelector(`[data-pick=${which}]`)?.focus(); after?.(); }
      catch (err) { d.querySelector('#cnote').innerHTML = `<span class="errtext">✗ ${esc(trMsg(err.message))}</span>`; }
    });
    d.querySelectorAll('[name=eng]').forEach(r => r.onchange = async () => {
      try { await post('/api/claude/engine', {engine: r.value}); draw(await load(), L`Ask Claude now runs with ${r.value === 'code' ? L`Claude Code on this computer` : L`the API key`}.`); after?.(); }
      catch (err) { d.querySelector('#cnote').innerHTML = `<span class="errtext">✗ ${esc(trMsg(err.message))}</span>`; }
    });
    const tb = d.querySelector('#ctest');
    if (tb) tb.onclick = async () => {
      tb.disabled = true; d.querySelector('#ctestnote').textContent = L`Asking Claude Code for a one-word answer…`;
      const r = await post('/api/claude/test', {}).catch(err => ({ok: false, message: err.message}));
      tb.disabled = false;
      d.querySelector('#ctestnote').innerHTML = r.ok ? `<span class="okline">✓ ${esc(trMsg(r.message))}</span>` : `<span class="errtext">✗ ${esc(trMsg(r.message))}</span>`;
      flash(tb, r.ok ? L`✓ Signed in` : L`✗ Not ready`, r.ok ? 'ok' : 'fail');
    };
    const f = d.querySelector('form');
    if (f) f.onsubmit = async e => {
      e.preventDefault();
      const inp = d.querySelector('#ckey'), btn = f.querySelector('[type=submit]');
      if (!inp.value.trim()) { flash(btn, L`✗ Empty`, 'fail'); return; }
      btn.disabled = true; d.querySelector('#cnote').textContent = L`Checking the key with the API…`;
      try { const r = await post('/api/claude/key', {key: inp.value}); draw(await load(), r.checked ? L`✓ Saved; the API accepted it.` : L`Saved, but the API could not be reached to check it (offline?).`); after?.(); }
      catch (err) { btn.disabled = false; inp.value = ''; d.querySelector('#cnote').innerHTML = `<span class="errtext">${L`✗ Not saved: ${esc(trMsg(err.message))}`}</span>`; flash(btn, L`✗ Refused`, 'fail'); }
    };
    d.querySelector('[data-forget]')?.addEventListener('click', async () => {
      if (!confirm(L`Forget the saved API key? It is deleted from this computer.`)) return;
      await post('/api/claude/key', {key: null}); draw(await load(), L`The saved key was deleted.`); after?.();
    });
  };
  const s = await load().catch(() => null);
  if (!s) { d.innerHTML = `<h3>${L`Claude settings`}</h3><p>${L`The app could not be reached.`}</p><div class="row end"><button class="chip" data-close>${L`Close`}</button></div>`; return; }
  draw(s);
}
async function askClaude(t, done) {
  const s = await fetch('/api/claude').then(r => r.json()).catch(() => ({configured: false}));
  if (!s.configured) { claudeSettings(); return; }
  const d = dialog(`<h3>${L`Ask ${esc(s.model)}`}</h3><p class="muted">${L`Preparing the export…`}</p>`);
  const what = {kind: t.kind, term: t.term, bill: t.bill, party: t.party, lang: LANG};
  let n = 0;
  const draw = async (choice = {}, focus) => {
  const mine = ++n;
  let e;
  try { e = await post('/api/claude/estimate', {...what, ...choice}); }
  catch (err) { if (mine !== n) return; d.innerHTML = `<h3>${L`Ask Claude`}</h3><p>${L`Could not prepare the export: ${esc(trMsg(err.message))}`}</p><div class="row end"><button class="chip" data-close>${L`Close`}</button></div>`; return; }
  if (mine !== n) return;  // the choice was changed again meanwhile
  const code = e.engine === 'code', long = ['xhigh', 'max'].includes(e.effort);
  d.innerHTML = `<h3>${L`Ask ${esc(e.model)} about ${esc(trMsg(e.label))}`}</h3>
   <p>${L`${code ? L`Claude Code on this computer` : L`Claude, through the API,`} reads the same file as the export – about ${num(e.tokens)} tokens${e.counted ? '' : L` (estimated)`} – searches the web, and answers in the import format. The answer is checked like an import and shown next to the other AIs' answers.`}</p>
   ${runPick({...s, model_id: e.model_id, effort: e.effort}, t.kind)}
   <div class="adds">${code ? `<div><b>${L`Your Claude plan`}</b><span>${L`counts toward its usage limits; no API tokens or cost`}</span></div>`
      : `<div><b>$${dec(e.low.toFixed(2))}–${dec(e.high.toFixed(2))}</b><span>${L`rough cost at API list prices; the real cost is shown with the answer`}</span></div>`}
    <div><b>${long ? L`over 10 min` : L`2–10 min`}</b><span>${L`usual time; you can leave this page meanwhile`}</span></div></div>
   ${e.error ? `<p class="small errtext">${code ? esc(trMsg(e.error)) : L`The API could not be reached to count tokens: ${esc(trMsg(e.error))}. The run will probably fail the same way.`}</p>` : ''}
   <p class="small">${L`The file holds only public Saeima records. ${code ? L`Change the engine in the Claude settings (⚙).` : L`It goes to Anthropic's API.`}`}</p>
   <div class="row end"><button class="chip" data-close>${L`Cancel`}</button><button class="chip" type="submit">${L`Ask Claude`}</button></div>`;
  wirePick(d, (c, which) => { d.querySelector('[type=submit]').disabled = true; draw(c, which); });
  if (focus) d.querySelector(`[data-pick=${focus}]`)?.focus();
  d.querySelector('[type=submit]').onclick = async () => {
    const choice = picked(d);
    d.close();
    try { const j = await post('/api/claude/run', {...what, ...choice}); watchRuns(); watchJob(j.id, t.key, done); }
    catch (err) { const el = $('#aijob'); if (el) { el.className = 'job small err'; el.textContent = 'Claude: ' + trMsg(err.message); } flash(toolBtn('ask'), L`✗ Not started`, 'fail'); }
  };
  };
  await draw();
}
const mmss = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
function watchJob(id, key, done) {
  const tick = async () => {
    const el = $('#aijob'); if (el?.dataset.key !== key) return;  // left the page (or opened another bill): the run goes on on the server
    const s = await fetch('/api/claude').then(r => r.json()).catch(() => null);
    if (!s) { setTimeout(tick, 5000); return; }  // the app is restarting: try again
    const j = s.jobs.find(x => x.id === id);
    if (!j) { el.className = 'job small err'; el.textContent = L`The Claude run was lost: the app restarted while it ran.`; return; }
    if (j.status === 'running') {
      el.className = 'job small';
      el.innerHTML = `<span class="spin" aria-hidden="true"></span>${esc(trMsg(j.model))} (${effortOf(j)}): ${esc(trMsg(j.phase))} · ${L`${j.searches} web lookups`} · ${mmss(Date.now() / 1000 - j.started)} <button class="link" id="aistop">${L`Stop`}</button>`;
      $('#aistop').onclick = () => post('/api/claude/cancel?id=' + id, {});
      setTimeout(tick, 2500);
    } else if (j.status === 'done') {
      el.innerHTML = '';
      seeJob(j.id);
      depCache = {};
      await done(j.answer);
      flash(toolBtn('ask'), L`✓ Answered`, 'ok');
      if (j.warnings.length) dialog(`<h3>${L`Claude answered, with ${j.warnings.length} warnings`}</h3><ul class="small">${j.warnings.slice(0, 20).map(w => `<li>${esc(trMsg(w))}</li>`).join('')}</ul><div class="row end"><button class="chip" data-close>OK</button></div>`);
    } else {
      jobEnded(el, j);
      flash(toolBtn('ask'), j.status === 'cancelled' ? L`Stopped` : L`✗ Failed`, 'fail');
    }
  };
  tick();
}

// ---- which AI answer to show: one of them, or two side by side
const langOf = a => a._lang || a.lang || LANG;
const langName = {en: L`in English`, lv: L`in Latvian`};
const langTag = a => langOf(a) === LANG ? '' : `<span class="badge src">${langName[langOf(a)]}</span>`;
// an answer in the other language: say so, and how to get one in this language
const langNote = a => langOf(a) === LANG ? '' : `<p class="small">${langTag(a)} ${L`This answer was written in the other language of the app. Ask Claude again to get one in this language; both are kept.`}</p>`;
const aiSel = (key, answers) => {
  const mine = answers.find(a => langOf(a) === LANG), ids = [mine, ...answers.filter(a => a !== mine)].filter(Boolean).map(a => a._id || a.id);
  let s = {}; try { s = JSON.parse(localStorage.getItem('ai:' + key)) || {}; } catch { /* default */ }
  const a = ids.includes(s.a) ? s.a : ids[0];
  const b = ids.includes(s.b) && s.b !== a ? s.b : ids.find(i => i !== a);
  return {mode: s.mode === 'compare' && b ? 'compare' : 'one', a, b};
};
const setAiSel = (key, s) => localStorage.setItem('ai:' + key, JSON.stringify(s));
const byModel = a => a.model + (effortOf(a) ? ` (${effortOf(a)})` : '');
// the day here, not in Greenwich: an answer from half past midnight is today's
const isoDay = iso => { const d = new Date(iso); return isNaN(d) ? '' : d.toLocaleDateString('sv'); };
const aiName = a => `${byModel(a)} · ${SRC[a._source || a.source]?.[0] || L`file`} · ${isoDay(a._imported || a.imported)}`;
const AB = x => `<span class="ab ${x}" aria-label="${L`answer ${x.toUpperCase()}`}">${x.toUpperCase()}</span>`;
function aiPicker(answers, sel) {
  const id = a => a._id || a.id;
  const one = answers.map(a => `<button class="chip" data-ai="${esc(id(a))}" aria-pressed="${sel.mode === 'one' && sel.a === id(a)}" data-tip="${esc(SRC[a._source || a.source]?.[1] || '')}${(a._usage || a.usage)?.cost != null ? ` ${L`· cost $${dec((a._usage || a.usage).cost.toFixed(2))}`}` : ''}">${esc(a.model)} <span class="small">${effortOf(a) ? esc(effortOf(a)) + ' · ' : ''}${esc(SRC[a._source || a.source]?.[0] || L`file`)} · ${esc(isoDay(a._imported || a.imported))}${langOf(a) === LANG ? '' : ' · ' + langName[langOf(a)]}</span></button>`).join('');
  const opts = cur => answers.map(a => `<option value="${esc(id(a))}" ${cur === id(a) ? 'selected' : ''}>${esc(aiName(a))}</option>`).join('');
  return `<div class="aipick" role="group" aria-label="${L`Which AI answer to show`}">${one}${answers.length > 1 ? `<button class="chip" data-ai="compare" aria-pressed="${sel.mode === 'compare'}" data-tip="${L`Two answers side by side, with where they disagree`}">${L`⇆ Compare`}</button>` : ''}</div>
   ${sel.mode === 'compare' && answers.length > 2 ? `<div class="row">${AB('a')}<select data-ab="a" aria-label="${L`Answer A`}">${opts(sel.a)}</select>${AB('b')}<select data-ab="b" aria-label="${L`Answer B`}">${opts(sel.b)}</select></div>` : ''}`;
}
function wireAiPicker(root, key, answers, redraw) {
  root.querySelectorAll('[data-ai]').forEach(b => b.onclick = () => {
    const s = aiSel(key, answers);
    setAiSel(key, b.dataset.ai === 'compare' ? {...s, mode: 'compare'} : {mode: 'one', a: b.dataset.ai, b: s.a !== b.dataset.ai ? s.a : s.b});
    redraw();
  });
  root.querySelectorAll('[data-ab]').forEach(el => el.onchange = () => {
    const s = aiSel(key, answers); s[el.dataset.ab] = el.value;
    if (s.a === s.b) s[el.dataset.ab === 'a' ? 'b' : 'a'] = answers.map(a => a._id || a.id).find(i => i !== el.value);
    setAiSel(key, {...s, mode: 'compare'}); redraw();
  });
}
const host = u => { try { return new URL(u).hostname.replace(/^www\./, ''); } catch { return ''; } };
// web sites both answers used, and those only one did
function siteDiff(A, B) {
  const sa = new Set((A.sources || []).map(s => host(s.url)).filter(Boolean)), sb = new Set((B.sources || []).map(s => host(s.url)).filter(Boolean));
  const both = [...sa].filter(h => sb.has(h)), onlyA = [...sa].filter(h => !sb.has(h)), onlyB = [...sb].filter(h => !sa.has(h));
  const list = xs => xs.length ? xs.map(esc).join(', ') : '–';
  return `<h4>${L`Web sources`}</h4><table class="cmpt"><tbody><tr><td>${L`Sites both used`}</td><td colspan="2">${list(both)}</td></tr>
    <tr><td>${L`Only ${AB('a')}`}</td><td colspan="2">${list(onlyA)}</td></tr><tr><td>${L`Only ${AB('b')}`}</td><td colspan="2">${list(onlyB)}</td></tr></tbody></table>`;
}

// ---------------------------------------------------------------- parties
const fname = f => FNAME[f] || f;
// a party's colour and short name, opening its page where it has one in this term
const hasPage = f => M.factions.some(x => x.term === term && x.faction === f && x.page);
const partyTag = (f, label) => sw(f) + (hasPage(f) ? `<a class="tlink" href="#parties/${encodeURIComponent(f)}" data-tip="${esc(fname(f))}">${esc(label || f)}</a>` : esc(label || f || '–'));
const partyLink = f => `<a class="tlink" href="#parties/${encodeURIComponent(f)}">${esc(fname(f))}</a>`;
// how a party voted: one word, with the count behind it
const lineTag = v => { if (!v) return '–'; const [k, n] = [['Par', v.par], ['Pret', v.pret], ['Atturas', v.atturas]].sort((a, b) => b[1] - a[1])[0];
  const split = v.par + v.pret + v.atturas > n; return n ? `<span class="tag ${{Par: 'support', Pret: 'oppose'}[k] || 'mixed'}">${esc(voteWord(k))}</span>${split ? ` <span class="small nb">${v.par}–${v.pret}–${v.atturas}</span>` : ''}` : '–'; };
const cut = (s, n = 130) => s.length > n ? s.slice(0, n).trimEnd() + '…' : s;
// "Deputātu A, B, C… pieprasījums ministram X par…": the names stand in another column
const shortTitle = t => cut(String(t || '').replace(/^Deputāt\S+ .*? pieprasījums /, '').replace(/^./, c => c.toUpperCase()));
async function parties(arg) {
  if (arg) {
    // a party that did not sit in the selected term (Back after changing it, a kept link): its last term, as for members
    const its = M.factions.filter(x => x.faction === arg && x.page).map(x => x.term), asked = term;
    if (!its.length || hasPage(arg)) return partyView(arg);
    setTerm(Math.max(...its));
    return partyView(arg, L`${fname(arg)} did not sit in the ${ord(asked)} Saeima, so this is the ${ord(term)}.`);
  }
  const d = await api('parties', {term}), P = d.parties, conf = d.confidence;
  const mx = Math.max(...P.flatMap(p => [p.word_share, p.seat_share]));
  view.innerHTML = `<div class="head"><h1>${L`Parties`}</h1><p>${L`What each party in the ${ord(term)} Saeima does: seats, share of the debate, votes and the bills its members handed in. Click a party for its topics, speakers and bills.`}</p></div>
  <div class="grid"><div class="card span-all"><h3>${L`How much each party speaks`}</h3><p class="small">${L`Bar: share of all debate words. Thin grey line: share of the seats. A longer bar than line means the party speaks more than its size.`}</p>
   <div class="hbars wide">${hbars(P.map(p => ({label: `${sw(p.faction)}${partyLink(p.faction)}`, v: p.word_share, b: p.seat_share, color: fc(p.faction), tip: `<b>${esc(fname(p.faction))}</b><br>${L`${pct(p.word_share, 1)} of the words, ${pct(p.seat_share, 1)} of the seats`}<br>${L`${num(p.speeches)} speeches, ${num(p.words)} words`}`})), mx, v => pct(v, 1))}</div></div></div>
  <div class="card" style="margin-top:16px"><h3>${L`Side by side`}</h3><p class="small">${d.seats_now ? L`Seats are today's.` : L`This term is over: seats are the average number of the party's members at a vote, because members changed parties.`} ${conf ? L`Government: the <button class="link" data-vote="${conf.nr}">vote of confidence of ${esc(conf.time.slice(0, 10))}</button>.` : ''}</p>
   <div class="scroll"><table class="sticky1" data-sort="parties"><thead><tr><th>${L`Party`}</th><th class="num">${L`Seats`}</th>${conf ? `<th>${L`Government`}</th>` : ''}<th class="num">${L`Speeches`}</th><th class="num" data-tip="${L`Debate words divided by seats`}">${L`Words per seat`}</th><th class="num" data-tip="${L`Members who have spoken in a debate`}">${L`Spoke`}</th><th class="num" data-tip="${L`Share of the votes its members could have cast that they did cast. Absences count as not voting.`}">${L`Votes cast`}</th><th class="num" data-tip="${L`Share of votes cast with the party's majority`}">${L`Voted together`}</th><th class="num" data-tip="${L`Bills, draft decisions and requests with more than half of the signatures from this party, and how many of them passed`}">${L`Handed in`}</th>${d.facts.bills ? `<th data-desc data-tip="${esc(L`Verdicts of the AI fact-checks on claims made by its members. Sorts by the number of claims checked.`)}">${L`Fact-checks`}</th>` : ''}</tr></thead><tbody>
   ${P.map(p => `<tr class="click" data-go="#parties/${encodeURIComponent(p.faction)}"><td>${sw(p.faction)}<a class="rowlink" href="#parties/${encodeURIComponent(p.faction)}"><b>${esc(p.faction === 'IND' ? FNAME.IND : p.faction)}</b></a></td><td class="num" data-s="${p.seats ?? ''}">${num(p.seats)}</td>${conf ? `<td class="nb">${lineTag(p.confidence)}</td>` : ''}<td class="num" data-s="${p.speeches}">${num(p.speeches)}</td><td class="num" data-s="${p.seats ? p.words / p.seats : ''}">${p.seats ? num(p.words / p.seats) : '–'}</td><td class="num" data-s="${p.spoke}">${L`${p.spoke} of ${p.members}`}</td><td class="num" data-s="${p.cast ?? ''}">${pct(p.cast)}</td><td class="num" data-s="${p.cohesion ?? ''}">${pct(p.cohesion, 1)}</td><td class="num" data-s="${p.bills}">${p.bills}${p.passed ? ` <span class="small">${L`(${p.passed} passed)`}</span>` : ''}</td>${d.facts.bills ? `<td style="min-width:120px" data-s="${p.facts.n || ''}">${factBar(p.facts) || '–'}</td>` : ''}</tr>`).join('')}</tbody></table></div>
   ${d.facts.bills ? `${factLegend(d.facts.all)}<p class="small">${L`Fact-checks cover the debates on ${d.facts.bills} bills only. The figures above are for all parties together.`}</p>` : ''}</div>`;
  wireVotes(view);
  sortables();
}
async function partyView(f, note) {
  const d = await api('party', {term, party: f});
  const tw = d.topics.reduce((a, t) => a + t.w, 0) || 1, aw = Object.values(d.topics_all).reduce((a, b) => a + b, 0) || 1;
  const tp = d.topics.filter(t => t.topic !== 'other').slice(0, 10).map(t => ({...t, v: t.w / tw, b: (d.topics_all[t.topic] || 0) / aw}));
  const mxS = Math.max(...d.timeline.map(x => x.share), d.seat_share, .01), color = fc(f), c = d.facts.counts;
  const own = d.submitted.filter(b => b.own), co = d.submitted.length - own.length, n = k => own.filter(b => b.outcome === k).length;
  const subRows = list => list.map(b => `<tr class="click" data-go="${billHref(b.bill)}"><td class="nb"><a href="${billHref(b.bill)}">${esc(b.bill)}</a> ${aiBadge(b)}</td><td data-tip="${esc(cut(b.title, 400))}">${esc(shortTitle(b.title))}${b.with.length ? `<div class="small">${L`with ${b.with.map(x => partyTag(x)).join(' ')}`}</div>` : ''}</td><td class="nb">${esc(b.last_date || '')}</td><td>${stateTag(b.now, b.last_result)}<div class="small">${lately(b.last_result, b.now)}</div></td></tr>`).join('');
  const subHead = `<thead><tr><th>${L`Number`}</th><th>${L`Title`}</th><th data-init>${L`Last sitting`}</th><th>${L`State`}</th></tr></thead>`;
  const status = Object.entries(STATUS).filter(([k]) => d.promises.status[k]);
  view.innerHTML = `<p><a href="#parties">${L`← All parties`}</a></p>
  <div class="head"><h1>${esc(fname(f))}</h1><p>${sw(f)}${esc(f === 'IND' ? '' : f + ' · ')}${ord(term)} Saeima${d.confidence ? ` · ${L`<button class="link" data-vote="${d.confidence_vote.nr}">vote of confidence in the government, ${esc(d.confidence_vote.time.slice(0, 10))}</button>:`} ${lineTag(d.confidence)}` : ''}</p>${note ? `<p class="small">${esc(note)}</p>` : ''}
   <div class="chips">${d.all.map(x => `<a class="chip" href="#parties/${encodeURIComponent(x)}" ${x === f ? 'aria-current="page"' : ''}>${sw(x)}${esc(x === 'IND' ? FNAME.IND : x)}</a>`).join('')}</div>
   <div class="row">${d.seats_now ? `<button class="chip" id="pmem">${L`Its members`}</button>` : ''}${d.promises.n ? `<a class="chip" href="#promises/${encodeURIComponent(f)}">${L`Its ${d.promises.n} promises`}</a>` : ''}</div></div>
  <div class="kpis">
   <div class="kpi"><b>${num(d.seats)}</b><span>${d.seats_now ? L`seats, ${d.new} of them new members` : L`members at a vote on average; ${d.members} in all`}</span></div>
   <div class="kpi"><b>${pct(d.word_share)}</b><span>${L`of all debate words, with ${pct(d.seat_share)} of the seats`}</span></div>
   <div class="kpi"><b>${num(d.speeches)}</b><span>${L`debate speeches, ${num(d.words)} words`}</span></div>
   <div class="kpi"><b>${d.spoke}/${d.members}</b><span>${L`members have spoken in a debate`}</span></div>
   ${d.cast != null ? `<div class="kpi"><b>${pct(d.cast)}</b><span>${L`of its members' possible votes were cast`}</span></div>` : ''}
   ${d.cohesion != null ? `<div class="kpi"><b>${pct(d.cohesion, 1)}</b><span>${L`voted with the party's majority`}</span></div>` : ''}
   <div class="kpi"><b>${own.length}</b><span>${L`bills and requests handed in, ${n('passed')} passed`}</span></div>
   ${c.n ? factKpi(c) : ''}
  </div>
  <div class="grid">
   <div class="card"><h3>${L`Its agenda`}</h3><p class="small">${L`Share of the party's debate words per topic. Thin grey line: the whole Saeima.`}</p>
    ${hbars(tp.map(t => ({label: topicLink(t.topic), v: t.v, b: t.b, color, tip: `${L`${t.n} speeches`}<br>${L`${pct(t.v, 1)} here, ${pct(t.b, 1)} in the whole Saeima`}`})), Math.max(...tp.map(t => Math.max(t.v, t.b)), .01), v => pct(v, 1)) || `<p class="small">${L`No debate speeches yet.`}</p>`}</div>
   <div class="card"><h3>${L`Top speakers`}</h3><p class="small">${L`Debate words. Click a name for the member's profile.`}</p>
    <div class="hbars wide">${hbars(d.speakers.map(s => ({label: `<a href="#members/${encodeURIComponent(s.person)}">${esc(s.speaker)}</a> ${term === 15 ? badge(s) : ''}`, v: s.words, color, tip: L`${s.speeches} speeches, ${num(s.words)} words`})), d.speakers[0]?.words)}</div>
    ${d.silent.length ? `<p class="small">${L`No debate speech for this party yet:`} ${d.silent.map(m => `<a href="#members/${encodeURIComponent(m.person)}">${esc(m.name)}</a>`).join(', ')}</p>` : ''}</div>
   <div class="card span-all"><h3>${L`Share of the debate over time`}</h3><p class="small">${L`Each bar is ${term === M.terms[0].term ? L`a sitting day` : L`a month`}: the party's share of the debate words. Dashed line: its share of the seats (${pct(d.seat_share)}).`}</p>
    <svg class="fill" viewBox="0 0 600 90" height="110" preserveAspectRatio="none" role="img" aria-label="${L`Share of the debate over time`}">${d.timeline.map((x, i, a) => { const bw = 600 / a.length, h = x.share / mxS * 82; return `<rect x="${i * bw}" y="0" width="${bw}" height="85" fill="transparent" data-tip="${esc(x.period)}: ${L`${pct(x.share, 1)} of the debate, ${x.n} speeches`}"/><rect x="${i * bw + Math.min(1.5, bw * .1)}" y="${85 - h}" width="${Math.min(60, bw - Math.min(3, bw * .2))}" height="${h}" rx="1.5" fill="${color}" pointer-events="none"/>`; }).join('')}<line x1="0" x2="600" y1="${85 - d.seat_share / mxS * 82}" y2="${85 - d.seat_share / mxS * 82}" stroke="var(--ink)" stroke-dasharray="5 4" vector-effect="non-scaling-stroke" pointer-events="none"/><line x1="0" x2="600" y1="85" y2="85" stroke="var(--axis)" vector-effect="non-scaling-stroke"/></svg>
    <div class="row small" style="justify-content:space-between"><span>${esc(d.timeline[0]?.period || '')}</span><span>${esc(d.timeline.at(-1)?.period || '')}</span></div></div>
   <div class="card span-all"><h3>${L`What it spoke about most`}</h3><p class="small">${L`Bills and agenda items by the party's debate words, and how it voted in the last vote on them.`}</p>
    <div class="scroll"><table data-sort="partyitems"><thead><tr><th>${L`Bill or agenda item`}</th><th>${L`Topic`}</th><th class="num">${L`Speeches`}</th><th class="num" data-init>${L`Words`}</th><th data-desc data-tip="${esc(L`Sort by calls to vote for minus calls to vote against`)}">${L`Calls to vote`}</th><th>${L`Party's vote`}</th></tr></thead><tbody>
    ${d.items.map(i => `<tr ${i.bill ? `class="click" data-go="${billHref(i.bill)}"` : ''}><td data-tip="${esc(cut(i.title || '', 400))}">${i.bill ? `<a href="${billHref(i.bill)}">${esc(shortTitle(i.title))}</a> <span class="small nb">${esc(i.bill)}</span> ${aiBadge(i)}` : esc(shortTitle(i.title) || '–')}</td><td>${topicLink(i.topic)}</td><td class="num">${i.n}</td><td class="num" data-s="${i.w}">${num(i.w)}</td><td class="small nb" data-s="${i.sup || i.opp ? i.sup - i.opp : ''}">${i.sup || i.opp ? L`${i.sup} for · ${i.opp} against` : '–'}</td><td class="nb">${i.vote ? `<button class="link" data-vote="${i.vote.nr}">${lineTag(i.vote)}</button>` : '–'}</td></tr>`).join('')}</tbody></table></div></div>
   <div class="card span-all"><h3>${L`Bills and requests it handed in`}</h3><p class="small">${L`More than half of the signatures are the party's: ${own.length} (${n('passed')} passed, ${n('rejected')} rejected, ${n('open')} open). The government and committees hand in most other bills.`}</p>
    ${own.length ? `<div class="scroll"><table data-sort="handed" ${kept().whole ? '' : 'data-first="15"'} id="psub">${subHead}<tbody>${subRows(own)}</tbody></table></div>${own.length > 15 && !kept().whole ? `<p><button class="chip" id="pmore">${L`Show all ${own.length}`}</button></p>` : ''}` : `<p class="small">${L`None so far.`}</p>`}
    ${co ? `<details><summary>${L`${co} more signed together with a majority from other parties`}</summary><div class="scroll"><table data-sort="signed">${subHead}<tbody>${subRows(d.submitted.filter(b => !b.own))}</tbody></table></div></details>` : ''}</div>
   ${d.agree.length ? `<div class="card"><h3>${L`Votes like…`}</h3><p class="small">${L`How often the majorities of the two parties voted the same, in ${num(d.votes)} votes.`}</p>
    <div class="hbars wide">${hbars(d.agree.map(x => ({label: `${sw(x.faction)}${partyLink(x.faction)}`, v: x.agree, color: fc(x.faction), tip: L`${num(x.n)} votes with a clear line in both parties`})), 1, v => pct(v))}</div>
    ${d.rebels.length ? `<h3 style="margin-top:14px">${L`Most often against the party's majority`}</h3><p class="small">${d.rebels.map(r => `<a href="#members/${encodeURIComponent(r.person)}">${esc(r.name)}</a> ${num(r.n)}`).join(' · ')}</p>` : ''}</div>` : ''}
   ${d.facts.bills ? `<div class="card"><h3>${L`What AI fact-checks of its members' claims found`}</h3>${c.n ? `${factBar(c)}${factLegend(c)}<p class="small">${factAll(d.facts.all)}</p>
    <div class="fpeople">${d.facts.people.slice(0, 10).map(p => `<a href="#members/${encodeURIComponent(p.person)}">${esc(p.name)}</a>${factBar(p)}<span class="small num">${p.n}</span>`).join('')}</div>` : `<p class="small">${L`No checked claims yet.`}</p>`}${factNote(d.facts)}</div>` : ''}
   ${status.length ? `<div class="card"><h3>${L`Its election promises`}</h3><p class="small">${L`Verdicts of ${esc(d.promises.model)} on the ${d.promises.n} promises of its programme.`} <a href="#promises/${encodeURIComponent(f)}">${L`Open the promises`}</a></p>
    ${hbars(status.map(([k, [, label]]) => ({label: esc(label), v: d.promises.status[k], color: `var(--${{good: 'good', warn: 'warn', bad: 'bad'}[STATUS[k][0]] || 'axis'})`})), Math.max(...Object.values(d.promises.status)))}</div>` : ''}
  </div>`;
  wireVotes(view);
  if ($('#pmem')) $('#pmem').onclick = () => { location.hash = address('members', '', {term, f}); };
  if ($('#pmore')) $('#pmore').onclick = () => { keep({whole: true}); delete $('#psub').dataset.first; sortables(); $('#pmore').parentElement.remove(); };
  sortables();
}

// ---------------------------------------------------------------- bills
// the columns of the bills table: name, whether the first click puts the largest first, what it sorts by if not plain
const BILL_COLS = {number: [L`Number`, false], title: [L`Title`, false], date: [L`Last sitting`, true],
  result: [L`State`, true, L`Sort by how far it got, then by how clearly it passed`],
  speeches: [L`Speeches`, true], parties: [L`Parties in the debate`, true, L`Sort by how many parties spoke`], ai: [L`AI`, true, L`Sort by the number of AI answers`]};
async function bills(arg) {
  if (arg) return billView(arg);
  const standard = {q: '', kind: '', state: '', sort: 'date:1'}, st = choices(standard, 'bills');
  view.innerHTML = `<div class="head"><h1>${L`Bills and decisions`}</h1><p>${L`Every bill, draft decision and request debated in the ${ord(term)} Saeima, linked to its number in Titania (the Saeima's legislative database). Open one for the official context – status, explanatory memo, votes – the debate by party, and AI-written context: ask Claude from here, or export it to any chat LLM and import the answer.`}</p>
   <div class="row"><input id="bq" type="search" placeholder="${L`Filter by title or number, e.g. airBaltic, 22/Lp15`}" value="${esc(st.q)}" style="width:min(100%,360px)" aria-label="${L`Filter bills`}">
   <select id="bk" aria-label="${L`Kind`}"><option value="">${L`All kinds`}</option><option value="bill">${L`Bills`}</option><option value="draft decision">${L`Draft decisions`}</option><option value="request">${L`Requests`}</option><option value="question">${L`Questions`}</option></select>
   <select id="bst" aria-label="${L`State`}"><option value="">${L`Any state`}</option><option value="law,adopted">${L`Became law or adopted`}</option><option value="open">${L`Not decided yet`}</option><option value="rejected">${L`Rejected`}</option><option value="returned">${L`Sent back by the President`}</option></select>
   <label class="only-phone">${L`Sort by`} <select id="bsort">${Object.entries(BILL_COLS).map(([k, [name, down]]) => [down, !down].map(d => `<option value="${k}:${+d}">${esc(name)} ${d ? '↓' : '↑'}</option>`).join('')).join('')}</select></label></div></div><div id="blist"><p class="muted">${L`Loading…`}</p></div>`;
  let runs = 0, everything = false;
  let [by, down] = st.sort.split(':'); down = down === '1';
  if (!Object.hasOwn(BILL_COLS, by)) { by = 'date'; down = true; }
  const sortBy = (k, d) => { by = k; down = d; st.sort = `${k}:${+d}`; return run(everything); };
  const head = k => { const [name, first, tip] = BILL_COLS[k], on = by === k;
    return `<th ${k === 'speeches' ? 'class="num"' : ''} aria-sort="${on ? (down ? 'descending' : 'ascending') : 'none'}"><button class="sort" data-sort="${k}" data-tip="${esc(tip || L`Sort by this column; click again to reverse`)}">${esc(name)}<span aria-hidden="true">${on ? (down ? '▼' : '▲') : '↕'}</span></button></th>`; };
  const run = async (all = false) => {
    everything = all; keep({all: all && term});
    const mine = ++runs;
    Object.assign(st, {q: $('#bq').value, kind: $('#bk').value, state: $('#bst').value}); choose(st, standard, 'bills');
    const d = await api('bills', {term, text: $('#bq').value, kind: $('#bk').value, state: $('#bst').value, limit: all ? 5000 : 200, sort: by, desc: down});
    if (mine !== runs) return;  // a slower answer to an earlier filter
    const rows = d.rows;
    $('#blist').innerHTML = rows.length ? `<p class="small">${L`${num(d.total)} debated in the ${ord(term)} Saeima${d.total > rows.length ? L`, the first ${rows.length} shown – filter above or <button class="link" id="ball">show all</button>` : ''}. Results: votes for–against–abstained. Bars: debate speeches per party; striped part argued against.`}</p>
     <div class="card"><div class="scroll"><table class="stack"><thead><tr>${Object.keys(BILL_COLS).map(head).join('')}</tr></thead><tbody>
     ${rows.map(r => `<tr class="click" data-go="${billHref(r.bill)}"><td style="white-space:nowrap">${esc(r.bill)}</td><td><a class="rowlink clamp" href="#bills/${encodeURIComponent(r.bill)}">${esc(r.title)}</a><div class="small">${esc(tr(r.kind || ''))}${r.submitter ? ' · ' + esc(r.submitter.slice(0, 90)) : ''}</div></td>
       <td style="white-space:nowrap">${esc(r.last_date || '')}</td><td class="small">${stateTag(r.now, r.last_result)} ${lately(r.last_result, r.now)}</td><td class="num"><span class="only-phone">${L`speeches:`} </span>${r.speeches}</td>
       <td>${sides(r.sides)}</td><td>${aiBadge(r)}</td></tr>`).join('')}</tbody></table></div></div>`
      : ($('#bq').value || $('#bk').value || $('#bst').value) ? `<p>${L`No bill of the ${ord(term)} Saeima matches.`}</p>` : `<p>${L`No debated bills found. Bill numbers come from the Titania agendas: run an update (Methods → Update the data).`}</p>`;
    if ($('#ball')) $('#ball').onclick = () => run(true);
    $('#bsort').value = `${by}:${+down}`;
    $('#blist').querySelectorAll('[data-sort]').forEach(b => b.onclick = async () => {
      const k = b.dataset.sort; await sortBy(k, by === k ? !down : BILL_COLS[k][1]); $(`#blist [data-sort=${k}]`)?.focus(); });
  };
  let t; $('#bq').oninput = () => { clearTimeout(t); t = setTimeout(() => run(), 250); }; $('#bk').onchange = $('#bst').onchange = () => run();
  $('#bsort').onchange = e => { const [k, d] = e.target.value.split(':'); sortBy(k, d === '1'); };
  $('#bk').value = st.kind; $('#bst').value = st.state;
  if ($('#bk').selectedIndex < 0) $('#bk').value = '';
  if ($('#bst').selectedIndex < 0) $('#bst').value = '';
  await run(kept().all === term);
}
// one small bar per party: width = speeches, outlined part = speeches arguing against
const sides = s => `<span class="sides">${Object.entries(s || {}).sort((a, b) => b[1].n - a[1].n).map(([f, v]) =>
  `<span data-tip="<b>${esc(f)}</b>: ${L`${v.n} speeches · ${v.support} for · ${v.oppose} against`}" style="width:${Math.min(60, 4 + v.n * 3)}px;background:${fc(f)}">${v.oppose ? `<i style="width:${Math.round(v.oppose / v.n * 100)}%"></i>` : ''}</span>`).join('')}</span>`;

async function billView(bill) {
  const bt = +(bill.match(/(\d+)$/) || [0, term])[1];  // 22/Lp15 → 15th Saeima, whatever term was selected
  setTerm(bt);
  const d = await api('bill', {term: bt, bill});
  const b = d.bill, answers = d.llm || [];
  const byId = Object.fromEntries(answers.map(a => [a._id, a]));
  const who = Object.fromEntries([...answers.flatMap(a => a._moved || []), ...d.speeches].map(s => [s.id, `${s.speaker} (${s.faction || '?'})`]));
  const people = Object.fromEntries([...answers.flatMap(a => a._moved || []), ...d.speeches].map(s => [s.id, s.person]));
  const same = d.same_title || [], twin = x => `<a href="#bills/${encodeURIComponent(x.bill)}" data-tip="${esc(x.submitter || '')}">${esc(x.bill)}</a> ${aiBadge(x)} (${x.speeches ? L`${x.speeches} speech${x.speeches > 1 ? 'es' : ''}` : L`not debated`}${x.last_date ? ', ' + esc(x.last_date) : ''})`;
  const target = {kind: 'bill', term: b.term, bill: b.bill, key: billKey(b.term, b.bill), href: `/api/export/bill?term=${b.term}&bill=${encodeURIComponent(b.bill)}&lang=${LANG}`};
  const sk = 'bill:' + target.key;
  const parties = {};
  d.speeches.filter(s => s.role === 'debate').forEach(s => { const p = parties[s.faction || '?'] ||= {n: 0, support: 0, oppose: 0}; p.n++; if (s.position === 'support') p.support++; if (s.position === 'oppose') p.oppose++; });
  const maxN = Math.max(1, ...Object.values(parties).map(p => p.n));
  view.innerHTML = `<p><a href="#bills">${L`← All bills`}</a></p><div class="head"><h1>${esc(b.title)}</h1>
   <p>${stateTag(b.now)} ${b.now.date ? esc(b.now.date) : ''}${unfinished(b.now, b.term) ? ` · ${L`not finished in the ${ord(b.term)} Saeima`}` : ''}</p>
   <p>${esc(b.bill)} · ${esc(tr(b.kind || ''))} · ${ord(b.term)} Saeima${b.submitter ? L` · submitted by ` + esc(b.submitter) : ''}${b.committee && b.committee !== b.submitter ? ' · ' + esc(b.committee) : ''} <span id="blinks"></span></p>
   ${same.length ? `<p class="small">${L`Other bills with this title: ${same.slice(0, 5).map(twin).join(' · ')}${same.length > 5 ? L` · ${same.length - 5} more` : ''}`}</p>` : ''}
   ${aiTools(target)}
   ${d.shortened ? `<p class="small">${L`This debate is too long to give an AI whole: the file holds ${num(d.shortened.sent)} of its ${num(d.shortened.words)} words. The ${num(d.shortened.speeches)} longest speeches are cut after ${num(d.shortened.cap)} words, and the file says so.`} <a href="${esc(target.href)}&max_words=1000000" download>${L`Export the whole debate`}</a> ${L`(for a chat AI that can read that much)`}</p>` : ''}</div>
  <div class="grid">
   <div class="card"><h3>${L`Official context`}</h3><div id="bctx"><p class="muted">${L`Fetching the Titania page and the explanatory memo…`}</p></div></div>
   <div class="card"><h3>${L`Who argued what`}</h3><p class="small">${L`Debate speeches per party; blue = called to vote for, red = against (automatic rules or hand labels).`}</p>
    ${Object.entries(parties).sort((x, y) => y[1].n - x[1].n).map(([f, p]) => `<div class="hbar sided"><span>${partyTag(f)}${p.support || p.oppose ? `<span class="small">${L`${p.support} for · ${p.oppose} against`}</span>` : ''}</span><span class="track"><i style="width:${p.n / maxN * 100}%;background:var(--mid)"></i><i style="width:${p.support / maxN * 100}%;background:var(--pos)"></i><i style="left:${p.support / maxN * 100}%;width:${p.oppose / maxN * 100}%;background:var(--neg)"></i></span><em>${p.n}</em></div>`).join('') || `<p class="small">${L`No debate speeches.`}</p>`}</div>
  </div>
  <div class="card ai" style="margin-top:16px" id="aicard"></div>
  <div class="card" style="margin-top:16px"><h3>${L`Votes`}${d.votes.length > 1 ? ` <span class="small">${num(d.votes.length)}</span>` : ''}</h3>${d.votes.length ? voteTable(d.votes, d.bill.title)
      : `<p class="small">${L`No recorded vote is linked to these speeches.`}${partly(b.term)} ${L`Results per sitting (for–against–abstained): ${b.events.map(e => `${esc(e.date)} ${result(e.result) || '–'}`).join('; ') || '–'}`}</p>`}</div>
  <h2>${L`Speeches (${d.speeches.length})`}</h2><div id="splist"></div>`;
  const draw = () => {
    const sel = aiSel(sk, answers), A = byId[sel.a], B = sel.mode === 'compare' ? byId[sel.b] : null;
    $('#aicard').innerHTML = `<h3>${L`AI context`}</h3>${answers.length ? aiPicker(answers, sel) + (B ? movedNote(A) + movedNote(B) + compareBill(A, B, who, d.speeches) : llmBill(A, who, d.speeches.length, people, d.shortened))
      : `<p class="small">${L`None yet. <b>Ask Claude</b> above, or export this bill to any chat LLM with web search and import its answer. The request asks it to summarise from the official memo first, use the web only for what happened outside the Saeima, cite every statement and fact-check claims made in the debate. Answers from several AIs are kept side by side, so you can compare them.`}</p>`}`;
    wireAiPicker($('#aicard'), sk, answers, draw);
    sortables($('#aicard'));
    $('#splist').innerHTML = d.speeches.map(s => speechCard(s, A, B, who)).join('');
    wireFullText($('#splist'));
  };
  draw();
  wireVotes(view);
  sortables();
  wireAITools(target, id => { if (id) setAiSel(sk, {mode: 'one', a: id}); return billView(bill); });
  const c = await api('bill_context', {term: b.term, bill: b.bill}).catch(e => e instanceof Stale ? null : {error: e.message});
  if (!c || !$('#bctx')) return;
  if (c.error) { $('#bctx').innerHTML = `<p class="small">${L`Not available: ${esc(trMsg(c.error))}. The export will still work from the speeches and sitting results.`}</p>`; return; }
  $('#blinks').innerHTML = ` · <a href="${esc(c.url)}" target="_blank" rel="noopener">Titania</a>${c.likumi_url ? ` · <a href="${esc(c.likumi_url)}" target="_blank" rel="noopener">${L`law on likumi.lv`}</a>` : ''}`;
  const m = c.memo || {};
  $('#bctx').innerHTML = `${c.stages?.length ? `<div class="stages">${c.stages.map(s => `<div class="${s.date ? 'done' : ''}"><b data-tip="${esc(s.stage)}">${esc(stageName(s.stage))}</b><span>${esc(s.date || '')}</span><span>${result(s.result)}</span></div>`).join('')}</div>` : ''}
    <p class="small">${[c.committee && `${L`Committee:`} ` + esc(c.committee), c.rapporteur && `${L`Rapporteur:`} ` + esc(c.rapporteur), c.submitters && `${L`Submitted by:`} ` + esc(c.submitters)].filter(Boolean).join(' · ')}</p>
    ${m.text ? `<p class="small"><b>${m.kind === 'memo' ? L`Explanatory memo (anotācija)` : b.kind === 'bill' ? L`Bill text` : L`Text of the proposal`}</b> – <a href="${esc(m.url)}" target="_blank" rel="noopener">${L`source document`}</a>${m.kind === 'memo' ? '' : L` (no separate memo was found)`}</p>
      <div class="full" style="max-height:220px">${esc(m.text.slice(0, 2500))}${m.text.length > 2500 ? '…' : ''}</div>
      ${m.length > m.text.length ? `<p class="small">${L`Only the first ${num(m.text.length)} of ${num(m.length)} characters are kept here; the rest is in the source document.`}</p>` : ''}
      ${m.text.length > 2500 ? `<details><summary>${L`Whole ${tr(m.kind === 'memo' ? 'memo' : 'text')} (${num(m.text.length)} characters)`}</summary><div class="full">${esc(m.text)}</div></details>` : ''}`
      : `<p class="small">${L`No explanatory memo: ${esc(trMsg(m.error) || L`not found`)}.`}</p>`}`;
}
// one row per vote, one column per party: how the party's majority voted, with the split on hover
function voteTable(votes, title) {
  // "Par priekšlikumu Nr.4. <this bill's title> (1130/Lp14), 2.lasījums": the page already names the bill
  const name = m => {
    const at = title ? m.indexOf(title) : -1;
    const short = at > 0 ? m.slice(0, at).replace(/[\s.]+$/, '') + m.slice(at + title.length).replace(/^\s*\([^)]*\)/, '') : m;
    return short.length > 110 ? short.slice(0, 110) + '…' : short;
  };
  const parties = [...new Set(votes.flatMap(v => v.by_faction.map(f => f.faction)))].filter(Boolean).sort((a, b) => (RANK[a] || 99) - (RANK[b] || 99));
  const cell = f => {
    if (!f) return '<td data-s=""></td>';
    const opts = [[L`For`, f.par, 'support'], [L`Against`, f.pret, 'oppose'], [L`Abst.`, f.atturas, 'mixed']].sort((a, b) => b[1] - a[1]);
    const [label, n, cls] = opts[0];
    return `<td class="num" data-s="${n ? f.par - f.pret - f.atturas : ''}" data-tip="${esc(L`${f.faction}: ${f.par} for, ${f.pret} against, ${f.atturas} abstained, ${f.other} did not vote`)}">${n ? `<span class="tag ${cls}">${label}</span>` : '–'}${opts[1][1] ? '<sup>*</sup>' : ''}</td>`;
  };
  return `<p class="small">${L`How each party's majority voted; * = the party split. Hover for numbers; click a vote to see who voted how.`}</p><div class="scroll${votes.length > 12 ? ' tall' : ''}"><table data-sort="billvotes"><thead><tr><th data-desc>${L`Vote`}</th><th class="num" data-tip="${esc(L`Sort by how clearly it passed: votes for minus against and abstained`)}">${L`For–against–abst.`}</th>${parties.map(p => `<th class="num">${partyTag(p)}</th>`).join('')}</tr></thead><tbody>
    ${votes.map(v => `<tr class="click" data-vote="${v.nr}"><td style="min-width:min(260px,44vw)" data-s="${esc(v.time)}"><span class="small">${esc(v.time.slice(0, 16).replace('T', ' '))}</span><br><button class="link">${esc(name(v.motive))}</button></td><td class="num" data-s="${v.par - v.pret - v.atturas}">${v.par}–${v.pret}–${v.atturas}</td>
      ${parties.map(p => cell(v.by_faction.find(f => f.faction === p))).join('')}</tr>`).join('')}</tbody></table></div>`;
}
// AI context: every point says whether it only restates the Saeima's records or brings something from the web
const isWeb = refs => (refs || []).some(r => /^S\d+$/.test(r));
const origin = refs => isWeb(refs) ? `<span class="orig web" data-tip="${L`Uses web sources: new information from outside the Saeima's records`}">${L`web`}</span>`
  : (refs || []).length ? `<span class="orig rec" data-tip="${L`Only from the Saeima's own records: the memo, Titania, the speeches`}">${L`records`}</span>`
  : `<span class="orig none" data-tip="${L`The answer gives no source for this`}">${L`no source`}</span>`;
// the answer was written when the app still had some of its speeches under this bill; they belong to another one
function movedNote(a) {
  const m = a._moved || [], to = [...new Set(m.map(s => s.bill).filter(Boolean))];
  return m.length ? `<p class="moved">${L`<b>This answer is out of date.</b> ${m.length} of the ${a.speeches.length} speeches it read are about ${to.length ? to.map(x => `<a href="#bills/${encodeURIComponent(x)}">${esc(x)}</a>`).join(', ') + L`, not this bill` : L`something else`}; the app had filed them here by mistake. Ask again for an answer about the right speeches.`}</p>` : '';
}
function llmBill(a, who, nSpeeches, people = {}, cut = null) {
  const point = x => `<li>${esc(x.text)} ${origin(x.sources)}${cite(x.sources, a, who)}</li>`;
  const points = [a.summary, ...(a.what_changes || []), ...(a.who_is_affected || []), ...(a.background || []), ...(a.timeline || []), a.outcome].filter(Boolean);
  const web = points.filter(x => isWeb(x.sources)).length;
  const claims = (a.speeches || []).flatMap(sp => (sp.claims || []).map(c => ({...c, speech: sp.id})));
  const vc = k => claims.filter(c => c.verdict === k).length;
  const redirects = (a.sources || []).filter(x => x.redirect).length;
  const args = side => (a.arguments || []).filter(x => x.side === side);
  const timeline = a.timeline || [];
  const tl = t => `<li><b>${esc(t.date)}</b> ${esc(t.event)} ${origin(t.sources)}${cite(t.sources, a, who)}</li>`;
  return `${movedNote(a)}<p class="small">${L`${esc(byModel(a))} read the exported file (the explanatory memo, the Titania page and ${a._moved?.length ? tr('the') : nSpeeches} speech${!a._moved?.length && nSpeeches === 1 ? '' : 'es'}) and searched the web. Each point says where it comes from: <span class="orig rec">records</span> restates the Saeima's own documents, <span class="orig web">web</span> brings something new from elsewhere. Nothing here is checked for truth – open the sources.`}${cut ? ` ${L`The debate is long: the AI read a shortened version of the longest speeches.`}` : ''}</p>${langNote(a)}
   <div class="adds">
    <div><b>${web}</b><span>${L`of ${points.length} points use web sources`}</span></div>
    <div><b>${claims.length}</b><span>${L`claims from the debate checked${claims.length ? `: ${[['supported', vc('supported')], ['disputed', vc('disputed')], ['false', vc('false')], ['unverifiable', vc('unverifiable')]].filter(x => x[1]).map(x => `${x[1]} ${tr(x[0])}`).join(', ')}` : ''}`}</span></div>
    <div><b>${(a.arguments || []).length}</b><span>${L`arguments, grouped by side and party`}</span></div>
    <div><b>${timeline.length}</b><span>${L`timeline events, also before and after the Saeima`}</span></div>
   </div>
   <div class="ai-grid">
    <div>${a.summary ? `<h4>${L`In short`}</h4><p>${esc(a.summary.text)} ${origin(a.summary.sources)}${cite(a.summary.sources, a, who)}</p>` : ''}
     ${a.what_changes?.length ? `<h4>${L`What changes`}</h4><ul>${a.what_changes.map(point).join('')}</ul>` : ''}
     ${a.who_is_affected?.length ? `<h4>${L`Who is affected`}</h4><ul>${a.who_is_affected.map(point).join('')}</ul>` : ''}</div>
    <div>${a.background?.length ? `<h4>${L`Outside the Saeima`}</h4><ul>${a.background.map(point).join('')}</ul>` : ''}
     ${timeline.length ? `<h4>${L`Timeline`}</h4><ul class="tl">${timeline.slice(0, 6).map(tl).join('')}</ul>${timeline.length > 6 ? `<details><summary>${L`${timeline.length - 6} more events`}</summary><ul class="tl">${timeline.slice(6).map(tl).join('')}</ul></details>` : ''}` : ''}
     ${a.outcome ? `<h4>${L`Outcome so far`}</h4><p>${esc(a.outcome.text)} ${origin(a.outcome.sources)}${cite(a.outcome.sources, a, who)}</p>` : ''}</div>
   </div>
   ${a.arguments?.length ? `<h4>${L`Arguments in the debate`}</h4><div class="args">${[['for', L`For`], ['against', L`Against`], ['other', L`Other`]].map(([side, label]) => args(side).length ? `<div class="side ${side}"><b>${label}</b><ul>${args(side).map(x => `<li>${esc(x.text)}<div class="small">${x.parties.map(p => sw(p) + esc(p)).join(' ')}${x.speeches.length ? ` · ${L`${x.speeches.length} speech${x.speeches.length > 1 ? 'es' : ''}`}` : ''}</div></li>`).join('')}</ul></div>` : '').join('')}</div>` : ''}
   ${claims.length ? `<h4>${L`Fact-checks of claims made in the debate`}</h4><div class="scroll"><table class="facts" data-sort="billclaims"><thead><tr><th>${L`Verdict`}</th><th>${L`Claim`}</th><th>${L`Said by`}</th><th data-nosort>${L`Why`}</th></tr></thead><tbody>
     ${claims.map(c => `<tr><td data-s="${FACTS.indexOf(c.verdict)}">${stat(VERDICT[c.verdict] || VERDICT.unverifiable)}</td><td>${esc(c.claim)}</td><td class="small">${personLink(people[c.speech], who[c.speech] || '')}</td><td class="small">${esc(c.explanation)} ${cite(c.sources, a, who)}</td></tr>`).join('')}</tbody></table></div>` : ''}
   ${a.sources?.length ? `<details><summary>${L`${a.sources.length} web sources${redirects ? L` – ${redirects} link through a search tool's redirect and may stop working` : ''}`}</summary><ol class="small srcs">${a.sources.map(x => `<li><a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.title || x.url)}</a> – ${esc(x.publisher || '')} ${esc(x.date || '')} <span class="badge src">${esc(tr(x.type))}</span>${x.redirect ? ` <span class="badge src" data-tip="${L`The link goes through a search tool's redirect, not to the page itself; it may stop working`}">${L`redirect`}</span>` : ''}</li>`).join('')}</ol></details>` : ''}
   ${a._warnings?.length ? `<details><summary>${L`${a._warnings.length} import warnings`}</summary><ul class="small">${a._warnings.map(w => `<li>${esc(trMsg(w))}</li>`).join('')}</ul></details>` : ''}`;
}
// one speech; with the AI answer shown (A), or two answers side by side (A and B)
const STANCE_CLS = {for: 'support', against: 'oppose'};
const same = (a, b) => { const w = s => fold(s).match(/[\p{L}\d]+/gu)?.join(' '); return w(a) === w(b); };
function speechCard(s, A, B, who) {
  const x = (A?.speeches || []).find(v => v.id === s.id), y = B ? (B.speeches || []).find(v => v.id === s.id) : null;
  const differ = B && x && y && x.stance !== y.stance;
  const tag = (v, label, tip) => v ? `<span class="tag ${STANCE_CLS[v.stance] || 'mixed'}${differ ? ' differ' : ''}" data-tip="${esc(tip)}">${label} ${esc(tr(v.stance))}</span>` : '';
  const claims = (v, a, mark) => (v?.claims || []).map(c => `<li>${mark}${stat(VERDICT[c.verdict] || VERDICT.unverifiable)} ${esc(c.claim)} <span class="small">${esc(c.explanation)}</span> ${cite(c.sources, a, who)}</li>`).join('');
  const cl = B ? claims(x, A, AB('a') + ' ') + claims(y, B, AB('b') + ' ') : claims(x, A, '');
  return `<div class="sp"><div class="meta"><span>${esc(s.date)}</span><a href="#members/${encodeURIComponent(s.person || '')}"><b>${esc(s.speaker)}</b></a><span>${partyTag(s.faction)}</span><span>${esc(tr(s.role || ''))}</span>
     ${s.position && s.position !== 'unclear' ? `<span class="tag ${esc(s.position)}">${esc(tr(s.position))}</span>${srcBadge(s.position_src)}` : ''}${s.vote_cast ? `<span data-tip="${L`How this deputy voted on the motion argued about`}">${esc(voted(s.vote_cast))}</span>` : ''}
     ${B ? tag(x, AB('a'), L`Stance according to ${A.model}${differ ? L` – the two AIs disagree` : ''}`) + tag(y, AB('b'), L`Stance according to ${B.model}${differ ? L` – the two AIs disagree` : ''}`)
         : tag(x, L`AI:`, L`Stance according to ${A?.model || L`the AI answer`}`)}</div>
     ${[[x, B ? AB('a') : ''], [y, AB('b')]].map(([v, mark]) => v?.quote ? `<p class="ctx aiq">${mark}<span class="vlabel">${L`AI's quote`}</span> ${v.quote_ok ? `${qmark(v.quote, 'ai')} <span class="okline small" data-tip="${L`Compared with the speech: it stands there word for word`}">✓ ${L`word for word`}</span>`
        : `“${esc(v.quote)}” <span class="status warn" data-tip="${L`This sentence does not stand in the speech in these words: read the full text`}">${L`not found in the speech`}</span>`}</p>` : '').join('')}
     ${s.quote && ![x, y].some(v => v?.quote_ok && same(v.quote, s.quote)) ? `<p class="ctx" style="margin:4px 0">${x?.quote || y?.quote ? `<span class="small">${s.quote_src === 'rules' ? L`Picked automatically:` : L`Picked by hand:`}</span> ` : ''}${qmark(s.quote, s.quote_src)}</p>` : ''}
     ${cl ? `<ul class="claims">${cl}</ul>` : ''}
     <details data-id="${esc(s.id)}" ${!B && x?.quote_ok ? `data-quote="${esc(x.quote)}"` : ''}><summary>${L`Full text (${s.words} words)`}</summary><div class="full">${L`Loading…`}</div></details></div>`;
}
// two answers for a bill: the numbers, where the stances differ, and the main texts side by side
function compareBill(A, B, who, speeches) {
  const pts = a => [a.summary, ...(a.what_changes || []), ...(a.who_is_affected || []), ...(a.background || []), ...(a.timeline || []), a.outcome].filter(Boolean);
  const claims = a => (a.speeches || []).flatMap(s => s.claims || []);
  const vc = (a, k) => claims(a).filter(c => c.verdict === k).length;
  const side = (a, k) => (a.arguments || []).filter(x => x.side === k).length;
  const rows = [
    [L`Points that use web sources`, a => L`${pts(a).filter(x => isWeb(x.sources)).length} of ${pts(a).length}`],
    [L`Web sources listed`, a => (a.sources || []).length],
    [L`Arguments for / against / other`, a => `${side(a, 'for')} / ${side(a, 'against')} / ${side(a, 'other')}`],
    [L`Speeches given a stance`, a => (a.speeches || []).length],
    [L`Claims fact-checked`, a => claims(a).length],
    [L`… supported / disputed / false / unverifiable`, a => ['supported', 'disputed', 'false', 'unverifiable'].map(k => vc(a, k)).join(' / ')],
    [L`Timeline events`, a => (a.timeline || []).length],
    [L`Import warnings`, a => (a._warnings || []).length],
    [L`Cost`, a => a._usage?.plan ? L`Claude plan` : a._usage?.cost != null ? '$' + dec(a._usage.cost.toFixed(2)) : '–'],
  ];
  const st = a => Object.fromEntries((a.speeches || []).map(s => [s.id, s.stance]));
  const sa = st(A), sb = st(B);
  const both = speeches.filter(s => sa[s.id] && sb[s.id]);
  const differ = both.filter(s => sa[s.id] !== sb[s.id]);
  const onlyA = speeches.filter(s => sa[s.id] && !sb[s.id]).length, onlyB = speeches.filter(s => sb[s.id] && !sa[s.id]).length;
  const tag = v => `<span class="tag ${STANCE_CLS[v] || 'mixed'}">${esc(tr(v))}</span>`;
  const two = f => `<div class="cmp"><div>${AB('a')}${f(A)}</div><div>${AB('b')}${f(B)}</div></div>`;
  const para = x => x ? `<p>${esc(x.text)} ${origin(x.sources)}</p>` : `<p class="small">${L`Not given.`}</p>`;
  const list = xs => xs?.length ? `<ul>${xs.map(x => `<li>${esc(x.text)} ${origin(x.sources)}</li>`).join('')}</ul>` : `<p class="small">${L`None.`}</p>`;
  const argl = a => (a.arguments || []).length ? `<ul>${a.arguments.map(x => `<li><span class="tag ${STANCE_CLS[x.side] || 'mixed'}">${esc(tr(x.side))}</span> ${esc(x.text)} <span class="small">${x.parties.map(esc).join(', ')}</span></li>`).join('')}</ul>` : `<p class="small">${L`None.`}</p>`;
  return `<p class="small">${L`Two AI answers side by side. Where they agree is not proof; where they differ, read the speech and open the sources.`}</p>
   <div class="scroll"><table class="cmpt"><thead><tr><th></th><th>${AB('a')} ${esc(aiName(A))}</th><th>${AB('b')} ${esc(aiName(B))}</th></tr></thead>
    <tbody>${rows.map(([l, f]) => `<tr><td>${l}</td><td>${f(A)}</td><td>${f(B)}</td></tr>`).join('')}</tbody></table></div>
   <h4>${L`Stances of the speakers`}</h4>
   <p>${both.length ? L`Both judged ${both.length} speeches and give the same stance for <b>${both.length - differ.length}</b> (${Math.round((both.length - differ.length) / both.length * 100)}%).` : L`No speech was judged by both.`}
    ${onlyA || onlyB ? `<span class="small">${L`Judged by one only: ${onlyA} by ${AB('a')}, ${onlyB} by ${AB('b')}.`}</span>` : ''}</p>
   ${differ.length ? `<div class="scroll"><table class="cmpt" data-sort="disagree"><thead><tr><th>${L`Where they disagree`}</th><th>${AB('a')}</th><th>${AB('b')}</th><th>${L`Rules`}</th><th>${L`Voted`}</th></tr></thead><tbody>
     ${differ.map(s => `<tr><td>${personLink(s.person, who[s.id])}<div class="small">${esc(s.date)}</div></td><td>${tag(sa[s.id])}</td><td>${tag(sb[s.id])}</td><td>${s.position && s.position !== 'unclear' ? `<span class="tag ${esc(s.position)}">${esc(tr(s.position))}</span>` : '–'}</td><td>${esc(voteWord(s.vote_cast) || '–')}</td></tr>`).join('')}</tbody></table></div>
     <p class="small">${L`"Rules" is the app's own reading of the speaker's call to vote; "voted" is the recorded vote, where there is one.`}</p>` : ''}
   <h4>${L`In short`}</h4>${two(a => para(a.summary))}
   <h4>${L`Outcome so far`}</h4>${two(a => para(a.outcome))}
   ${siteDiff(A, B)}
   <details><summary>${L`Everything else side by side: what changes, who is affected, background, arguments`}</summary>
    <h4>${L`What changes`}</h4>${two(a => list(a.what_changes))}
    <h4>${L`Who is affected`}</h4>${two(a => list(a.who_is_affected))}
    <h4>${L`Outside the Saeima`}</h4>${two(a => list(a.background))}
    <h4>${L`Arguments in the debate`}</h4>${two(argl)}</details>
   <p class="small">${L`Fact-checks of both answers are shown under each speech below, marked ${AB('a')} and ${AB('b')}.`}</p>`;
}
function wireFullText(root) {
  root.querySelectorAll('details[data-id]').forEach(det => det.addEventListener('toggle', async () => {
    if (!det.open || det.dataset.loaded) return;
    det.dataset.loaded = 1;
    const box = det.querySelector('.full');
    try {
      const s = await api('speech/' + encodeURIComponent(det.dataset.id));
      const {quote} = det.dataset;
      box.innerHTML = markQuote(s.text, quote || s.quote, quote ? 'ai' : s.quote_src) + (s.transcript ? `\n\n${L`Source:`} <a href="${esc(s.transcript)}" target="_blank" rel="noopener">${esc(s.transcript)}</a>` : '');
    } catch (e) {
      delete det.dataset.loaded;  // opening it again tries again
      if (!(e instanceof Stale)) box.textContent = L`Could not load the text: ${trMsg(e.message)}. Close and open to try again.`;
    }
  }));
}

// ---------------------------------------------------------------- votes
// who voted how in one vote, in a dialog; those who broke their party's line stand out
function wireVotes(root) {
  root.querySelectorAll('[data-vote]').forEach(tr => tr.onclick = async e => {
    if (tr.matches('tr') && (e.target.closest('a') || String(getSelection()))) return;
    const d = dialog(`<p class="muted">${L`Loading…`}</p>`);
    d.classList.add('wide');
    let v;
    try { v = await api('vote/' + tr.dataset.vote); }
    catch (e) {
      if (e instanceof Stale) { d.close(); throw e; }
      d.innerHTML = `<p>${L`Could not load this vote: ${esc(trMsg(e.message))}`}</p><div class="row end"><button class="chip" data-close>${L`Close`}</button></div>`;
      return;
    }
    const parties = [...new Set(v.casts.map(c => c.faction))].sort((a, b) => (RANK[a] || 99) - (RANK[b] || 99));
    const cast = ['Par', 'Pret', 'Atturas'], off = c => c.majority && cast.includes(c.vote) && c.vote !== c.majority;
    const heads = [L`For`, L`Against`, L`Abstained`, L`Did not vote`];
    const names = cs => cs.map(c => c.listed ? `<a href="#members/${encodeURIComponent(c.person)}" class="${off(c) ? 'rebel' : ''}">${esc(c.name)}</a>` : `<span class="${off(c) ? 'rebel' : ''}">${esc(c.name)}</span>`).join(', ');
    d.innerHTML = `<div class="dlghead"><h3>${esc(v.motive)}</h3><button class="chip x" data-close aria-label="${L`Close`}">✕</button></div>
     <p class="small">${esc(v.time.slice(0, 16).replace('T', ' '))} · ${L`for ${v.par}, against ${v.pret}, abstained ${v.atturas}`}${v.bill ? ` · <a href="${billHref(v.bill)}">${esc(v.bill)}</a>` : v.doc_nr ? ` · ${esc(v.doc_nr)}` : ''}. ${L`Underlined: voted against their party's majority.`}</p>
     <div class="scroll"><table class="who"><thead><tr><th></th>${heads.map(h => `<th>${h}</th>`).join('')}</tr></thead><tbody>
     ${parties.map(p => { const mine = v.casts.filter(c => c.faction === p); return `<tr><td class="nb">${p ? partyTag(p) : sw(p) + esc(FNAME.IND)}</td>${[...cast, null].map((k, i) => { const cs = mine.filter(c => k ? c.vote === k : !cast.includes(c.vote)); return `<td class="small" data-h="${heads[i]}${cs.length ? ` (${cs.length})` : ''}">${names(cs)}</td>`; }).join('')}</tr>`; }).join('')}
     </tbody></table></div>`;
    d.querySelector('.x').focus({preventScroll: true});
    d.addEventListener('click', e => { if (e.target === d || e.target.closest('a')) d.close(); });  // a link, or outside the dialog
  });
}
// a searchable list of votes; with a person: how they voted in each one held while they were in office
const voteTabs = on => `<div class="chips">${[['#votes', L`How the parties vote`], ['#votes/list', L`Find a vote`]].map(([href, name], i) => `<a class="chip" href="${href}" ${i === on ? 'aria-current="page"' : ''}>${name}</a>`).join('')}</div>`;
const VKIND = {main: L`Readings and decisions`, all: L`All votes`, reading: L`Readings of bills`, decision: L`Decisions`, proposal: L`Proposals to change a bill`, referral: L`Sending to a committee`, procedure: L`Procedure`};
const CASTS = {Par: ['support', L`For`], Pret: ['oppose', L`Against`], Atturas: ['mixed', L`Abstained`], none: ['', L`Did not vote`], absent: ['', L`Absent`]};
const castTag = c => { const [cls, name] = CASTS[c] || ['', '–']; return cls ? `<span class="tag ${cls}">${name}</span>` : `<span class="small">${name}</span>`; };
async function voteList(root, person) {
  const standard = {q: '', kind: 'main', result: '', cast: '', year: '', order: 'date:1'}, said = choices(standard);
  const st = {text: said.q, kind: Object.hasOwn(VKIND, said.kind) ? said.kind : 'main', result: said.result, cast: said.cast, year: said.year, sort: said.order.split(':')[0], desc: said.order.endsWith(':1'), limit: +kept().vl || (person ? 10 : 50)};
  if (!['passed', 'failed'].includes(st.result)) st.result = '';
  if (!(Object.hasOwn(CASTS, st.cast) || st.cast === 'rebel')) st.cast = '';
  if (!/^\d{4}$/.test(st.year)) st.year = '';
  if (st.sort !== 'result') st.sort = 'date';
  root.innerHTML = `<div class="row"><input type="search" data-f="text" placeholder="${L`Title or bill number`}" aria-label="${L`Filter votes`}" style="width:min(100%,400px)">
    <select data-f="kind" aria-label="${L`Kind of vote`}">${Object.entries(VKIND).map(([k, name]) => `<option value="${k}">${name}</option>`).join('')}</select>
    <select data-f="result" aria-label="${L`Result`}"><option value="">${L`Passed or not`}</option><option value="passed">${L`Passed`}</option><option value="failed">${L`Did not pass`}</option></select>
    <select data-f="year" aria-label="${L`Year`}"><option value="">${L`Whole term`}</option></select></div>
   ${person ? '<div class="chips" data-casts></div>' : ''}<div data-list aria-live="polite"><p class="muted">${L`Loading…`}</p></div>`;
  const list = root.querySelector('[data-list]'), field = k => root.querySelector(`[data-f=${k}]`);
  let runs = 0;
  const run = async () => {
    const mine = ++runs;
    keep({vl: st.limit});
    choose({q: st.text, kind: st.kind, result: st.result, cast: st.cast, year: st.year, order: `${st.sort}:${+st.desc}`}, standard);
    const d = await api('vote_list', {term, ...st, ...(person ? {person} : {})});
    if (mine !== runs || !list.isConnected) return;  // a slower answer to an earlier filter
    const year = field('year');
    if (year.options.length === 1) { year.insertAdjacentHTML('beforeend', d.years.map(y => `<option>${y}</option>`).join('')); year.value = st.year; }
    const n = k => k === 'all' ? Object.values(d.kinds).reduce((a, b) => a + b, 0) : k === 'main' ? (d.kinds.reading || 0) + (d.kinds.decision || 0) : d.kinds[k] || 0;
    [...field('kind').options].forEach(o => o.textContent = `${VKIND[o.value]} (${num(n(o.value))})`);
    if (person) root.querySelector('[data-casts]').innerHTML = [['', L`All`, n(st.kind)], ...Object.entries(CASTS).map(([k, [, name]]) => [k, name, d.casts[k] || 0]), ['rebel', L`Against their party`, d.rebels]]
      .map(([k, name, c]) => `<button class="chip" data-cast="${k}" aria-pressed="${st.cast === k}">${name} ${num(c)}</button>`).join('');
    const head = (k, name, cls = '') => { const on = st.sort === k; return `<th ${cls} aria-sort="${on ? (st.desc ? 'descending' : 'ascending') : 'none'}"><button class="sort" data-by="${k}" data-tip="${SORT_TIP}">${name}<span aria-hidden="true">${on ? (st.desc ? '▼' : '▲') : '↕'}</span></button></th>`; };
    const what = r => [r.reading ? stageName(`${r.reading}. lasījums`) : '', r.kind === 'proposal' ? L`proposal` : r.kind === 'referral' ? L`sending to a committee` : r.kind === 'procedure' ? L`procedure` : ''].filter(Boolean).join(' · ');
    const name = m => cut(m.replace(/\s*\(\d+\/[A-Za-z]+\d+\)/, '').replace(/,?\s*\d\.\s*lasījums.*$/, ''), 170);
    const other = n('all') - n(st.kind);
    list.innerHTML = d.total ? `<p class="small">${L`${num(d.total)} votes`}${d.total > d.rows.length ? L`, the first ${num(d.rows.length)} shown` : ''}. ${L`Click a vote to see who voted how.`}</p>
     <div class="scroll"><table class="votes"><thead><tr>${head('date', L`Date`)}<th>${L`Vote`}</th>${person ? `<th>${L`Voted`}</th><th>${L`Party's majority`}</th>` : ''}${head('result', L`Result`)}</tr></thead><tbody>
     ${d.rows.map(r => `<tr class="click" data-vote="${r.nr}"><td class="nb">${esc(r.time.slice(0, 10))}</td><td><button class="link">${esc(name(r.motive || '–'))}</button><div class="small">${[esc(what(r)), r.bill ? `<a href="${billHref(r.bill)}">${esc(r.bill)}</a>` : esc(r.doc_nr || '')].filter(Boolean).join(' · ')}</div></td>
      ${person ? `<td class="nb"><span class="only-phone">${L`Voted`}: </span>${castTag(r.cast)}${r.rebel ? ` <span class="status warn">${L`against the party`}</span>` : ''}</td><td class="nb"><span class="only-phone">${L`Party's majority`}: </span>${r.majority ? castTag(r.majority) : '–'}</td>` : ''}
      <td class="nb"><span class="status ${r.passed ? 'good' : 'bad'}">${r.passed ? L`Passed` : L`Did not pass`}</span> <span class="small">${r.par}–${r.pret}–${r.atturas}</span></td></tr>`).join('')}</tbody></table></div>
     ${d.total > d.rows.length ? `<p><button class="chip" data-more>${L`Show more`}</button></p>` : ''}`
      : `<p class="small">${L`No vote matches.`}${other > 0 && !st.cast ? ` <button class="link" data-all>${L`Look in all kinds of votes (${num(n('all'))})`}</button>` : ''}</p>`;
    wireVotes(list);
    list.querySelectorAll('[data-by]').forEach(b => b.onclick = async () => { const k = b.dataset.by; st.desc = st.sort === k ? !st.desc : true; st.sort = k; await run(); list.querySelector(`[data-by=${k}]`)?.focus(); });
    root.querySelectorAll('[data-cast]').forEach(b => b.onclick = async () => { st.cast = b.dataset.cast; first(); await run(); root.querySelector(`[data-cast="${st.cast}"]`)?.focus(); });
    if (list.querySelector('[data-more]')) list.querySelector('[data-more]').onclick = async () => { const at = d.rows.length; st.limit = at < 50 ? 50 : at + 200; await run(); list.querySelectorAll('button.link')[at]?.focus({preventScroll: true}); };
    if (list.querySelector('[data-all]')) list.querySelector('[data-all]').onclick = () => { st.kind = field('kind').value = 'all'; run(); };
  };
  const first = () => { st.limit = person ? 10 : 50; };
  let t;
  root.querySelectorAll('[data-f]').forEach(el => { el.value = st[el.dataset.f];
    el[el.matches('input') ? 'oninput' : 'onchange'] = () => { st[el.dataset.f] = el.value; first(); clearTimeout(t); t = setTimeout(run, el.matches('input') ? 250 : 0); }; });
  await run();
}
async function votes(arg) {
  if (arg) {
    view.innerHTML = `<div class="head"><h1>${L`Find a vote`}</h1>${voteTabs(1)}<p>${L`Every roll-call vote of the ${ord(term)} Saeima. Attendance checks are left out.`}${partly(term)}</p></div><div class="card" id="vlist"></div>`;
    return voteList($('#vlist'));
  }
  let {year} = choices({year: ''});
  if (!/^\d{4}$/.test(year)) year = '';
  let d = await api('votes', {term, year});
  if (year && !d.votes) { year = ''; d = await api('votes', {term, year}); }  // no votes that year: a link from another term
  if (!d.votes) {
    view.innerHTML = `<div class="head"><h1>${L`Votes`}</h1><p>${L`The individual votes of the ${ord(term)} Saeima are not loaded yet.`}${partly(term)} ${L`They are a long download of their own: see Votes under Methods.`}</p></div>`;
    return;
  }
  const facs = d.parties.map(p => p.faction).sort((a, b) => (RANK[a] || 99) - (RANK[b] || 99));
  const wide = facs.length > 6 ? ' span-all' : '';  // more parties than fit in half the page (nine in the 13th Saeima)
  const pair = Object.fromEntries(d.pairs.map(p => [p.a + '|' + p.b, p]));
  view.innerHTML = `<div class="head"><h1>${L`Votes`}</h1>${voteTabs(0)}
    <p>${L`How the deputies of the ${ord(term)} Saeima voted in ${num(d.votes)} roll-call votes: which parties vote together, how united each one is, and who votes differently from their party.`}${partly(term)}</p>
    <div class="chips" role="group" aria-label="${L`Year`}"><button class="chip" data-y="" aria-pressed="${!year}">${L`Whole term`}</button>${d.years.map(y => `<button class="chip" data-y="${y}" aria-pressed="${y === year}">${y}</button>`).join('')}</div></div>
  <div class="grid">
   <div class="card${wide}"><h3>${L`Which parties vote together`}</h3><p class="small">${L`Share of votes in which the majorities of two parties made the same choice. Darker = more often together. Pick a year above to see how it shifted.`}</p>
    <div class="scroll"><table class="heat"><thead><tr><th></th>${facs.map(f => `<th>${partyTag(f)}</th>`).join('')}</tr></thead><tbody>
    ${facs.map(a => `<tr><td class="nb">${partyTag(a)}</td>${facs.map(b => { const p = pair[a + '|' + b]; if (a === b || !p) return '<td class="c"></td>';
      const v = Math.max(0, (p.agree - .3) / .7); return `<td class="c" style="background:${seq(v)};color:${heatInk(v)}" data-tip="${L`${esc(a)} and ${esc(b)}: the same choice in ${pct(p.agree)} of ${num(p.n)} votes`}">${pct(p.agree)}</td>`; }).join('')}</tr>`).join('')}</tbody></table></div></div>
   <div class="card"><h3>${L`How united each party is`}</h3><p class="small">${L`Share of its deputies' votes that followed the party's majority.`}</p>
    ${hbars([...d.parties].sort((a, b) => b.cohesion - a.cohesion).map(p => ({label: partyTag(p.faction), v: p.cohesion, color: fc(p.faction), tip: L`${esc(p.faction)}: ${num(p.votes)} votes`})), 1, v => pct(v, 1))}</div>
   <div class="card"><h3>${L`Who votes differently from their party most often`}</h3><p class="small">${L`Share of a deputy's votes that differed from their party's majority. Free votes and matters of conscience count too, so this is not a mark for or against anyone.`}</p>
    <div class="hbars wide">${hbars(d.rebels.map(r => ({label: `<a href="#members/${encodeURIComponent(r.person)}">${esc(r.name)}</a> <span class="small">${partyTag(r.faction)}</span>`, v: r.n / r.of, color: fc(r.faction), tip: L`${num(r.n)} of ${num(r.of)} votes`})), d.rebels.length ? d.rebels[0].n / d.rebels[0].of : 1, v => pct(v, 1)) || `<p class="small">${L`None.`}</p>`}</div></div>
   <div class="card${wide}"><h3>${L`Votes on which the parties were least united`}</h3><p class="small">${L`Click a vote to see who voted how.`}</p>
    <div class="scroll"><table data-sort="split"><thead><tr><th data-desc>${L`Vote`}</th><th class="num" data-tip="${esc(L`Sort by how clearly it passed: votes for minus against and abstained`)}">${L`For–against–abst.`}</th><th class="num" data-init>${L`Unlike their party`}</th></tr></thead><tbody>
    ${d.split.map(v => `<tr class="click" data-vote="${v.nr}"><td data-s="${esc(v.time)}"><span class="small">${esc(v.time.slice(0, 10))}</span><br><button class="link">${esc(v.motive.length > 130 ? v.motive.slice(0, 130) + '…' : v.motive)}</button></td><td class="num nb" data-s="${v.par - v.pret - v.atturas}">${v.par}–${v.pret}–${v.atturas}</td><td class="num" data-tip="${esc(v.parties)}">${v.n}</td></tr>`).join('')}</tbody></table></div></div>
  </div>`;
  view.querySelectorAll('[data-y]').forEach(b => b.onclick = () => { choose({year: b.dataset.y}, {year: ''}); redraw(votes); });
  wireVotes(view);
  sortables();
}

// ---------------------------------------------------------------- ask the archive
// #ask = the question box; #ask/?text = the box filled in; #ask/key = the answers to one question
async function ask(arg) {
  const key = arg && !arg.startsWith('?') ? arg : '';
  const [list, got] = await Promise.all([api('archive'), key ? api('archive', {key}).catch(e => { if (e instanceof Stale) throw e; return null; }) : null]);
  const about = arg?.startsWith('?') ? arg.slice(1) : '';
  const person = about && (await deputies().catch(() => [])).some(d => d.name === about);
  const typed = person ? L`What has ${about} said about ` : about || got?.answers[0].question || '';
  const EX = [L`What has Šlesers said about airBaltic since 2018, and did it change?`, L`Who argued against higher defence spending, and why?`, L`How did the parties argue about the Istanbul Convention?`];
  const past = list.questions.filter(q => q.key !== key);
  view.innerHTML = `<div class="head"><h1>${L`Ask the archive`}</h1>
    <p>${L`Ask in your own words. Claude looks for what deputies said about it in the 12th–15th Saeima and answers only from those speeches, with a quote and a link for every statement.`}</p>
    <form id="af" class="askbox"><textarea id="aq" rows="2" maxlength="500" placeholder="${esc(EX[0])}" aria-label="${L`Your question`}">${esc(typed)}</textarea>
     <button class="chip primary" type="submit" id="ago">${L`✦ Ask`}</button><button class="chip" type="button" id="acfg" aria-label="${L`Claude settings`}">⚙</button></form>
    <div id="apick"></div>
    <p class="small">${L`Try: ${EX.map(x => `<button class="link" data-ex="${esc(x)}">${esc(x)}</button>`).join(' · ')}`}</p>
    <p class="small" id="ajob" aria-live="polite"></p></div>
   <div id="ares">${key && !got ? `<p>${L`This question has no stored answer.`}</p>` : ''}</div>
   ${past.length ? `<div class="card" style="margin-top:16px"><h3>${L`Asked before`}</h3><ul class="asked">${past.slice(0, 30).map(q => `<li><a href="#ask/${encodeURIComponent(q.key)}">${esc(q.question)}</a> <span class="small">${esc(isoDay(q.imported))}</span></li>`).join('')}</ul></div>` : ''}`;
  if (got) archiveAnswer(got, key);
  const box = $('#aq');
  view.querySelectorAll('[data-ex]').forEach(b => b.onclick = () => { box.value = b.dataset.ex; box.focus(); });
  const showPick = s => { const el = $('#apick'); if (!el || !s.models) return; el.innerHTML = runPick(s, 'archive');
    wirePick(el, (c, which) => post('/api/claude/choice', c).then(r => { showPick(r); $(`#apick [data-pick=${which}]`)?.focus(); }).catch(err => say(esc(trMsg(err.message)), true))); };
  $('#acfg').onclick = () => claudeSettings(() => fetch('/api/claude').then(r => r.json()).then(showPick).catch(() => {}));
  box.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); $('#af').requestSubmit(); } };
  const say = (html, bad) => { const el = $('#ajob'); if (el) { el.className = 'small' + (bad ? ' errtext' : ''); el.innerHTML = html; } };
  $('#af').onsubmit = async e => {
    e.preventDefault();
    if (box.value.trim().length < 5) { box.focus(); return; }
    $('#ago').disabled = true;
    try {
      const s = await fetch('/api/claude').then(r => r.json());
      if (!s.configured) { $('#ago').disabled = false; claudeSettings(); return; }
      const j = await post('/api/archive/ask', {question: box.value, lang: LANG, ...picked($('#apick'))});
      watchRuns();
      follow(j.id);
    } catch (err) { say(esc(trMsg(err.message)), true); if ($('#ago')) $('#ago').disabled = false; }
  };
  const mine = routeSeq;
  const follow = async id => {
    if (mine !== routeSeq) return;  // left the page: the run goes on, and the answer is listed here later
    const s = await fetch('/api/claude').then(r => r.json()).catch(() => null);
    if (mine !== routeSeq) return;
    if (!s) { setTimeout(() => follow(id), 4000); return; }
    const j = s.jobs.find(x => x.id === id);
    if (!j) { say(L`The Claude run was lost: the app restarted while it ran.`, true); $('#ago').disabled = false; return; }
    if (j.status === 'running') {
      $('#ago').disabled = true;
      say(`<span class="spin" aria-hidden="true"></span>${esc(trMsg(j.model))} (${effortOf(j)}): ${esc(trMsg(j.step || j.phase))} · ${mmss(Date.now() / 1000 - j.started)}${['low', 'medium'].includes(j.effort) ? ` · ${L`usually 1–3 minutes`}` : ''} <button class="link" id="astop">${L`Stop`}</button>`);
      $('#astop').onclick = () => post('/api/claude/cancel?id=' + id, {});
      setTimeout(() => follow(id), 1500);
      return;
    }
    seeJob(id);
    if (j.status === 'done') { const to = 'ask/' + encodeURIComponent(j.key); if (location.hash.slice(1) === to) route(); else location.hash = to; return; }
    $('#ago').disabled = false;
    say(j.status === 'cancelled' ? L`Stopped` : esc(trMsg(j.error)), j.status !== 'cancelled');
  };
  fetch('/api/claude').then(r => r.json()).then(s => {  // a question asked earlier may still be running
    if (mine !== routeSeq) return;
    showPick(s);
    const j = s.jobs.find(x => x.kind === 'archive' && x.status === 'running');
    if (j && mine === routeSeq) { if (!box.value) box.value = j.label; follow(j.id); }
  }).catch(() => {});
}
function archiveAnswer(got, key) {
  const sk = 'archive:' + key, answers = got.answers, sp = got.speeches;
  const a = answers.find(x => x._id === aiSel(sk, answers).a) || answers[0];
  const quote = q => { const s = sp[q.speech];
    return `<blockquote class="aq"><p>„${esc(q.quote)}”</p>${s ? `<div class="meta"><span>${esc(s.date)}</span><a href="#members/${encodeURIComponent(s.person || '')}"><b>${esc(s.speaker)}</b></a><span>${sw(s.faction)}${esc(s.faction || '')}</span>${s.bill ? `<a href="#bills/${encodeURIComponent(s.bill)}">${esc(s.bill)}</a>` : ''}${s.transcript ? `<a href="${esc(s.transcript)}" target="_blank" rel="noopener">${L`transcript on saeima.lv`}</a>` : ''}</div>
      <details data-id="${esc(q.speech)}" data-quote="${esc(q.quote)}"><summary>${L`Full text (${s.words} words)`}</summary><div class="full">${L`Loading…`}</div></details>` : `<p class="small">${L`This speech is no longer in the archive.`}</p>`}</blockquote>`; };
  const read = a.read || [], used = new Set(read.filter(r => r.used).map(r => r.speech)).size, years = read.map(r => sp[r.speech]?.date.slice(0, 4)).filter(Boolean).sort();
  const P = a.plan || {}, dropped = (a._warnings || []).filter(w => w.startsWith('dropped')).length;
  const limits = [P.people_names?.join(', '), P.parties?.join(', '), P.from && L`from ${P.from}`, P.to && L`to ${P.to}`].filter(Boolean);
  $('#ares').innerHTML = `<div class="card ai answer">${answers.length > 1 ? aiPicker(answers, {mode: 'one', a: a._id}).replace(/<button class="chip" data-ai="compare".*?<\/button>/, '') : ''}
    <h2>${esc(a.question)}</h2>
    ${a.answered === 'no' ? `<p><span class="status none">${L`Not answered by these speeches`}</span></p>` : a.answered === 'partly' ? `<p><span class="status warn">${L`Answered in part`}</span></p>` : ''}
    ${a.short ? `<p class="short">${esc(a.short)}</p>` : ''}
    ${a.points.length ? `<ol class="points">${a.points.map(p => `<li><p>${esc(p.text)}</p>${p.quotes.map(quote).join('')}</li>`).join('')}</ol>` : ''}
    ${a.change ? `<h4>${L`Did it change?`}</h4><p>${esc(a.change.text)}</p>${a.change.quotes.map(quote).join('')}` : ''}
    ${a.missing ? `<h4>${L`What the speeches do not show`}</h4><p>${esc(a.missing)}</p>` : ''}
    <p class="small">${L`Written by ${esc(byModel(a))} on ${esc(isoDay(a._imported))} from ${read.length} passages${years.length ? ` (${years[0]}–${years.at(-1)})` : ''}. Every quote was checked word for word against the speech; whether what was said is true was not. The search can miss speeches.`}${dropped ? ' ' + L`${dropped} statements without a matching quote were deleted.` : ''}</p>
    <details><summary>${L`What was searched`}</summary><p class="small">${limits.length ? `<b>${L`Limited to:`}</b> ${esc(limits.join(' · '))}<br>` : ''}<b>${L`By meaning:`}</b> ${(P.phrases || []).map(esc).join(' · ')}${P.words?.length ? `<br><b>${L`By word:`}</b> ${P.words.map(esc).join(', ')}` : ''}${P.unknown_people?.length ? `<br><b>${L`Not found among deputies:`}</b> ${esc(P.unknown_people.join(', '))}` : ''}</p></details>
    <details><summary>${L`The ${read.length} passages Claude read, from ${new Set(read.map(r => r.speech)).size} speeches (${used} quoted)`}</summary>${read.map(r => { const s = sp[r.speech]; return s ? `<div class="evid"><div class="meta"><span>${esc(s.date)}</span><a href="#members/${encodeURIComponent(s.person || '')}"><b>${esc(s.speaker)}</b></a><span>${sw(s.faction)}${esc(s.faction || '')}</span>${r.used ? `<span class="badge">${L`quoted`}</span>` : ''}</div><p>${esc(r.passage)}</p></div>` : ''; }).join('')}</details></div>`;
  $('#ares').querySelectorAll('[data-ai]').forEach(b => b.onclick = () => { setAiSel(sk, {mode: 'one', a: b.dataset.ai}); archiveAnswer(got, key); });
  wireFullText($('#ares'));
}

// ---------------------------------------------------------------- promises
async function promises(arg) {
  // "#promises/14/NA": a link that brings its own term; from then on the term is the one selected in the header
  const own = /^(\d+)\/(.+)$/.exec(arg || '');
  if (own) { arg = own[2]; setTerm(+own[1]); history.replaceState(history.state, '', address('promises', arg, {term})); }
  const all = await api('promises', {term: 0});
  const terms = Object.keys(all.terms).map(Number).sort((a, b) => b - a);
  if (!terms.length) { view.innerHTML = `<div class="head"><h1>${L`Promise tracker`}</h1><p>${L`No election programmes loaded yet: run an update (Methods → Update the data).`}</p></div>`; return; }
  const t = terms.includes(term) ? term : terms[0];
  const parties = all.terms[t];
  const party = parties.some(p => p.code === arg) ? arg : parties[0].code;
  const d = await api('promises', {term: t, party});
  const pinfo = parties.find(p => p.code === party);
  const answers = d.answers[party] || [];
  const byId = Object.fromEntries(answers.map(a => [a.id, a]));
  const target = {kind: 'promises', term: t, party, key: partyKey(t, party), href: `/api/export/promises?term=${t}&party=${encodeURIComponent(party)}&lang=${LANG}`};
  const sk = 'promises:' + target.key;
  const standard = {topic: '', match: '', status: ''}, st = choices(standard);
  if (!answers.length || st.status && !/^(differ|same)$/.test(st.status) && !st.status.replace('pair:', '').split('|').every(x => Object.hasOwn(STATUS, x))) st.status = '';
  const who = {};
  d.promises.forEach(p => [...p.own, ...p.others].forEach(h => who[h.speech] = `${h.speaker} (${h.faction || '?'})`));
  view.innerHTML = `<div class="head"><h1>${L`Promise tracker`}</h1><p>${L`Each party's ${pinfo.year} election programme cut into promises, and what its deputies said about each one in the ${ord(t)} Saeima, found by meaning (a local language model), not keywords. Whether a promise was <i>kept</i> is a judgement: ask Claude, or export the party to any chat LLM to research it with sources, then import the answer. Answers from several AIs can be compared.`}</p>
   ${t !== term ? `<p class="small">${L`Showing the ${ord(t)} Saeima: programmes are loaded for the ${terms.map(ord).join(', ')} Saeima (the CVK archive has none for 2014).`}</p>` : ''}
   ${arg && arg !== party ? `<p class="small">${L`${esc(fname(arg))} has no programme for the ${ord(t)} Saeima here, so ${esc(party)} is shown.`}</p>` : ''}
   <div class="chips">${parties.map(p => `<button class="chip" data-p="${esc(p.code)}" aria-pressed="${p.code === party}">${sw(p.code)}${esc(p.code)} <span class="small">${p.n}</span></button>`).join('')}</div>
   <p class="small">${esc(pinfo.list)} · <a href="${esc(pinfo.source)}" target="_blank" rel="noopener">${L`programme on cvk.lv`}</a></p>
   ${aiTools(target)}
   <div class="row"><select id="ptop" aria-label="${L`Topic`}"><option value="">${L`All topics`}</option>${[...new Set(d.promises.map(p => p.topic))].map(k => `<option value="${k}">${esc(T(k))}</option>`).join('')}</select>
   <select id="pmat" aria-label="${L`Debate match`}"><option value="">${L`Any debate match`}</option><option value="strong">${L`Close passage`}</option><option value="some">${L`Related passage`}</option><option value="none">${L`Not in debates`}</option></select>
   <span id="pstatw"></span></div></div>
  <div class="kpis" id="pk"></div>${answers.length ? '<div class="card ai" style="margin-bottom:16px" id="aicard"></div>' : ''}<div id="plist"></div>`;
  view.querySelectorAll('[data-p]').forEach(b => b.onclick = () => location.hash = 'promises/' + encodeURIComponent(b.dataset.p));
  wireAITools(target, id => { if (id) setAiSel(sk, {mode: 'one', a: id}); return promises(party); });
  const MATCH = {strong: L`A deputy of the party said something close in meaning (similarity ≥ 0.70). Said, not necessarily done.`, some: L`Related passages in the same area (similarity 0.60–0.70)`, none: L`Nothing close in this party's debate speeches`};
  let A = null, B = null, shown = kept().shown || 25;
  const vbox = (v, a, mark) => v ? `<div class="verdict">${mark}${B ? stat(STATUS[v.status] || STATUS.unclear) : `<span class="vlabel">${L`AI verdict`}</span>`} ${esc(v.explanation)} ${origin(v.evidence)}${cite(v.evidence, a, who)}</div>`
    : B ? `<div class="verdict none">${mark}<span class="small">${L`No verdict in this answer.`}</span></div>` : '';
  const render = () => {
    keep({shown});
    choose(st, standard);
    const va = p => A ? p.verdicts[A.id] : null, vb = p => B ? p.verdicts[B.id] : null;
    const differ = p => va(p) && vb(p) && va(p).status !== vb(p).status;
    const rows = d.promises.filter(p => (!st.topic || p.topic === st.topic) && (!st.match || p.match === st.match)
      && (!st.status || (st.status === 'differ' ? differ(p) : st.status === 'same' ? va(p) && vb(p) && !differ(p) : st.status.startsWith('pair:') ? st.status === `pair:${va(p)?.status}|${vb(p)?.status}` : va(p)?.status === st.status)));
    const c = k => d.promises.filter(p => p.match === k).length;
    $('#pk').innerHTML = `<div class="kpi"><b>${d.promises.length}</b><span>${L`promises found in the programme`}</span></div>
      <div class="kpi"><b>${c('strong')}</b><span>${L`with a close passage in the party's speeches`}</span></div><div class="kpi"><b>${c('some')}</b><span>${L`with related passages`}</span></div><div class="kpi"><b>${c('none')}</b><span>${L`not raised in its speeches`}</span></div>`;
    $('#plist').innerHTML = `<p class="small">${rows.length === d.promises.length ? L`All ${rows.length} promises` : L`${rows.length} of ${d.promises.length} promises`}${rows.length > shown ? L`, the first ${shown} shown` : ''}.</p>` + rows.slice(0, shown).map(p => `<div class="card promise${differ(p) ? ' differ' : ''}"><div class="meta"><span class="badge src">${esc(T(p.topic))}</span><span class="match ${p.match}" data-tip="${esc(MATCH[p.match])}">${{strong: L`close passage`, some: L`related passage`, none: L`not in debates`}[p.match]}</span>
        ${B ? [[va(p), 'a', A], [vb(p), 'b', B]].map(([v, x, a]) => v ? `<span class="pair">${AB(x)}${stat(STATUS[v.status] || STATUS.unclear, `${L`Verdict of`} ` + a.model)}</span>` : '').join('') + (differ(p) ? `<span class="small">${L`the AIs disagree`}</span>` : '')
          : va(p) ? stat(STATUS[va(p).status] || STATUS.unclear, L`AI verdict – see the reason below`) : ''}<span class="small">${esc(p.id)}</span></div>
      <p class="ptext">${esc(p.text)}</p>
      ${B ? (va(p) || vb(p) ? `<div class="cmp">${vbox(va(p), A, AB('a'))}${vbox(vb(p), B, AB('b'))}</div>` : '') : vbox(va(p), A, '')}
      ${p.own.slice(0, 2).map(evid).join('')}
      ${p.own.length > 2 || p.others.length || p.bills.length ? `<details><summary>${L`More evidence${p.bills.length ? L` · ${p.bills.length} related bills` : ''}`}</summary>
        ${p.own.slice(2).map(evid).join('')}
        ${p.others.length ? `<p class="small" style="margin:8px 0 0"><b>${L`Other parties on this`}</b></p>${p.others.map(evid).join('')}` : ''}
        ${p.bills.length ? `<p class="small" style="margin:8px 0 0"><b>${L`Bills those debates were about`}</b></p><ul class="small">${p.bills.map(b => `<li><a href="#bills/${encodeURIComponent(b.bill)}">${esc(b.bill)}</a> ${aiBadge(b)} ${esc(b.title || '')}${b.party_vote ? ` · ${esc(party)} ${esc(voted(b.party_vote))}` : ''}</li>`).join('')}</ul>` : ''}</details>` : ''}</div>`).join('') + (rows.length > shown ? `<p><button class="chip" id="pmore">${L`Show ${Math.min(25, rows.length - shown)} more`}</button> <button class="chip" id="pall">${L`Show all ${rows.length}`}</button></p>` : '');
    if ($('#pmore')) { $('#pmore').onclick = () => { shown += 25; render(); }; $('#pall').onclick = () => { shown = rows.length; render(); }; }
  };
  const draw = () => {
    if (answers.length) {
      const sel = aiSel(sk, answers);
      A = byId[sel.a]; B = sel.mode === 'compare' ? byId[sel.b] : null;
      $('#aicard').innerHTML = `<h3>${L`AI verdicts`}</h3>${aiPicker(answers, sel)}${B ? comparePromises(A, B, d.promises) : aiPromises(A, d.promises)}`;
      wireAiPicker($('#aicard'), sk, answers, draw);
      if (!B && /^(differ|same|pair:)/.test(st.status)) st.status = '';
      $('#pstatw').innerHTML = `<select id="pstat" aria-label="${L`AI verdict`}"><option value="">${L`Any AI verdict`}</option>${B ? `<option value="differ">${L`Where the AIs disagree`}</option><option value="same">${L`Where they agree`}</option>` : ''}
        ${Object.entries(STATUS).map(([k, [, l]]) => `<option value="${k}">${B ? 'A: ' : ''}${esc(l)}</option>`).join('')}${st.status.startsWith('pair:') ? (([a, b]) => `<option value="${st.status}">A: ${esc(STATUS[a][1])} · B: ${esc(STATUS[b][1])}</option>`)(st.status.slice(5).split('|')) : ''}</select>`;
      $('#pstat').value = st.status;
      $('#aicard').querySelectorAll('[data-pair]').forEach(b => b.onclick = () => { st.status = 'pair:' + b.dataset.pair; shown = 25; draw(); $('#pk').scrollIntoView({block: 'start'}); });
      $('#pstat').onchange = e => { st.status = e.target.value; shown = 25; render(); };
    }
    render();
  };
  for (const [id, k] of [['#ptop', 'topic'], ['#pmat', 'match']]) { $(id).value = st[k]; if ($(id).selectedIndex < 0) $(id).value = st[k] = ''; }
  $('#ptop').onchange = e => { st.topic = e.target.value; shown = 25; render(); };
  $('#pmat').onchange = e => { st.match = e.target.value; shown = 25; render(); };
  draw();
}
const ORDER = ['kept', 'partly_kept', 'in_progress', 'not_kept', 'broken', 'no_action', 'unclear'];
const vbar = vs => { const n = k => vs.filter(v => v.status === k).length;
  return `<div class="vbar" role="img" aria-label="${esc(ORDER.filter(k => n(k)).map(k => `${STATUS[k][1]}: ${n(k)}`).join(', '))}">${ORDER.filter(k => n(k)).map(k => `<span class="${STATUS[k][0]}" style="flex:${n(k)}" data-tip="${esc(STATUS[k][1])}: ${n(k)}"></span>`).join('')}</div>`; };
const srcList = ans => { const redirects = ans.sources.filter(x => x.redirect).length;
  return ans.sources.length ? `<details><summary>${L`${ans.sources.length} web sources${redirects ? L` – ${redirects} link through a search tool's redirect and may stop working` : ''}`}</summary><ol class="small srcs">${ans.sources.map(x => `<li><a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.title || x.url)}</a> – ${esc(x.publisher || '')} ${esc(x.date || '')} <span class="badge src">${esc(tr(x.type))}</span>${x.redirect ? ` <span class="badge src" data-tip="${L`The link goes through a search tool's redirect, not to the page itself; it may stop working`}">${L`redirect`}</span>` : ''}</li>`).join('')}</ol></details>` : ''; };
// one AI answer for a party at a glance: how many promises it judged, the verdicts, where they come from
function aiPromises(ans, promises) {
  const vs = promises.map(p => p.verdicts[ans.id]).filter(Boolean);
  const n = k => vs.filter(v => v.status === k).length;
  const web = vs.filter(v => isWeb(v.evidence)).length;
  return `<p class="small">${L`${esc(byModel(ans))} judged ${vs.length} of ${promises.length} promises from the exported evidence and a web search${ans.usage?.plan ? L` (through Claude Code, on your Claude plan)` : ans.usage?.cost != null ? L` (cost $${dec(ans.usage.cost.toFixed(2))})` : ''}. A verdict is a judgement, not a fact: read its reason and open the sources. Each says where it comes from: <span class="orig rec">records</span> (the programme, speeches, bills) or <span class="orig web">web</span>.`}</p>
   <div class="adds">${ORDER.filter(k => n(k)).map(k => `<div><b>${n(k)}</b><span>${stat(STATUS[k])}</span></div>`).join('')}<div><b>${web}</b><span>${L`verdicts use web sources`}</span></div></div>
   ${vbar(vs)}${srcList(ans)}${langNote(ans)}
   ${ans.warnings.length ? `<details><summary>${L`${ans.warnings.length} import warnings`}</summary><ul class="small">${ans.warnings.map(w => `<li>${esc(trMsg(w))}</li>`).join('')}</ul></details>` : ''}`;
}
// two AI answers for a party: how often they agree, and a table of verdict A against verdict B
function comparePromises(A, B, promises) {
  const both = promises.filter(p => p.verdicts[A.id] && p.verdicts[B.id]);
  const sa = p => p.verdicts[A.id].status, sb = p => p.verdicts[B.id].status;
  const same = both.filter(p => sa(p) === sb(p)).length;
  const near = both.filter(p => sa(p) !== sb(p) && STATUS[sa(p)]?.[0] === STATUS[sb(p)]?.[0]).length;
  const rowsK = ORDER.filter(k => both.some(p => sa(p) === k)), colsK = ORDER.filter(k => both.some(p => sb(p) === k));
  const pc = x => both.length ? Math.round(x / both.length * 100) + '%' : '–';
  return `<p class="small">${L`Two AI answers side by side. When they agree it is not proof; where they differ, choose "Where the AIs disagree" in the verdict filter above the list to read both reasons.`}</p>
   <div class="adds"><div><b>${both.length}</b><span>${L`promises judged by both`}</span></div><div><b>${same} <small>${pc(same)}</small></b><span>${L`same verdict`}</span></div>
    <div><b>${near}</b><span>${L`close (e.g. partly kept vs in progress)`}</span></div><div><b>${both.length - same - near}</b><span>${L`clearly different`}</span></div></div>
   <div class="cmp"><div>${AB('a')} <b>${esc(aiName(A))}</b>${vbar(promises.map(p => p.verdicts[A.id]).filter(Boolean))}</div><div>${AB('b')} <b>${esc(aiName(B))}</b>${vbar(promises.map(p => p.verdicts[B.id]).filter(Boolean))}</div></div>
   ${both.length ? `<h4>${L`Verdict of ${AB('a')} (rows) against ${AB('b')} (columns)`}</h4><div class="scroll"><table class="cmpt matrix"><thead><tr><th></th>${colsK.map(k => `<th>${stat(STATUS[k])}</th>`).join('')}</tr></thead><tbody>
     ${rowsK.map(r => `<tr><th>${stat(STATUS[r])}</th>${colsK.map(c => { const n = both.filter(p => sa(p) === r && sb(p) === c).length; return `<td class="num${r === c ? ' same' : n ? ' off' : ''}">${n ? `<button class="link" data-pair="${r}|${c}">${n}</button>` : ''}</td>`; }).join('')}</tr>`).join('')}</tbody></table></div>
     <p class="small">${L`The diagonal is where both gave the same verdict.`} ${L`Click a number to see those promises.`}</p>` : ''}
   ${siteDiff(A, B)}`;
}
const evid = h => `<div class="evid"><div class="meta"><span>${esc(h.date)}</span><b>${personLink(h.person, h.speaker)}</b><span>${sw(h.faction)}${esc(h.faction || '')}</span><span data-tip="${L`Similarity of meaning, 0–1 (local model)`}">${dec(h.score.toFixed(2))}</span>${h.bill ? `<a href="#bills/${encodeURIComponent(h.bill)}">${esc(h.bill)}</a>` : `<span>${esc((h.agenda || '').slice(0, 70))}</span>`}</div><p>“${esc(h.passage)}”</p></div>`;

// ---------------------------------------------------------------- sessions
async function sessions() {
  const rows = await api('sessions');
  const ok = rows.filter(r => !r.error), bad = rows.filter(r => r.error);
  const by = t => ok.filter(r => r.term === t);
  view.innerHTML = `<div class="head"><h1>${L`Downloaded sittings`}</h1><p>${L`Every sitting the crawler found and what was extracted from it. Edited transcripts are preferred; the unedited live transcript is used until the edited one is published, or where it is pinned (timestamps for audio). The table lists the term chosen at the top.`}</p></div>
  <div class="kpis">${[...new Set(ok.map(r => r.term))].sort((a, b) => b - a).map(t => `<div class="kpi"><b>${by(t).length}</b><span>${L`${ord(t)} Saeima sittings · ${num(by(t).reduce((a, r) => a + r.speeches, 0))} deputy speeches · ${num(by(t).reduce((a, r) => a + (r.votes || 0), 0))} vote records`}</span></div>`).join('')}
   <div class="kpi"><b>${bad.length}</b><span>${L`failed to download or parse`}</span></div></div>
  <h2>${L`${ord(term)} Saeima: ${by(term).length} sittings`}</h2>
  <div class="card"><div class="scroll"><table data-sort="sittings"><thead><tr><th data-init>${L`Date`}</th><th>${L`Kind`}</th><th>${L`Transcript`}</th><th class="num">${L`Turns`}</th><th class="num">${L`Chair`}</th><th class="num">${L`Deputy speeches`}</th><th class="num">${L`Words`}</th><th class="num">${L`Speakers`}</th><th class="num" data-tip="${L`Vote results read out in the text / per-deputy records from Titania / speeches linked to the vote they argued about`}">${L`Votes text/records/linked`}</th><th>${L`Labels`}</th><th>${L`Audio`}</th></tr></thead><tbody>
  ${by(term).map(r => `<tr><td style="white-space:nowrap">${esc(r.date)}</td><td>${esc(tr(r.kind))}</td><td><a href="${esc(r.transcript)}">${esc(tr(r.source))}</a>${JSON.parse(r.alternatives || '[]').length ? ` <span class="small" data-tip="${L`An alternative transcript exists for this day`}">${L`+alt`}</span>` : ''}</td>
    <td class="num">${r.turns}</td><td class="num">${r.chair_turns}</td><td class="num">${r.speeches}</td><td class="num" data-s="${r.words}">${num(r.words)}</td><td class="num">${r.speakers}</td><td class="num" data-s="${r.votes || 0}">${r.text_votes}/${r.votes || 0}/${r.linked || 0}</td><td>${esc(tr(r.labels))}</td><td>${r.audio ? '✓' : ''}</td></tr>`).join('')}
  </tbody></table></div></div>
  ${bad.length ? `<div class="card" style="margin-top:16px"><h3>${L`Problems`}</h3><div class="scroll"><table><tbody>${bad.map(r => `<tr><td>${esc(r.date || '')}</td><td><a href="${esc(r.transcript)}">${esc(r.title || r.id)}</a></td><td class="small">${esc(trMsg(r.error))}</td></tr>`).join('')}</tbody></table></div></div>` : ''}`;
  sortables();
}

// ---------------------------------------------------------------- methods
async function methods() {
  const e = M.label_eval || {};
  view.innerHTML = `<div class="head"><h1>${L`Methods and caveats`}</h1><p>${L`How the numbers are made, how far the automatic labels can be trusted, and what is still open.`}</p></div>
  <div class="grid">
   <div class="card"><h3>${L`Automatic labels vs hand labels`}</h3><p class="small">${L`The keyword/phrase rules were scored against ${e.speeches || 0} debate speeches that were labelled by hand (10 December 2026).`}</p>
    <table><tbody>
     <tr><td>${L`Topic matches the hand label`}</td><td class="num">${pct(e.topic_accuracy)}</td></tr>
     <tr><td>${L`Speech role (debate / rapporteur / procedure)`}</td><td class="num">${pct(e.role_accuracy)}</td></tr>
     <tr><td>${L`Position found (explicit call to vote for/against)`}</td><td class="num">${pct(e.position_coverage)}</td></tr>
     <tr><td>${L`…and correct when found`}</td><td class="num">${pct(e.position_accuracy_when_found)}</td></tr>
     <tr><td>${L`Heat of words: correlation with hand rating`}</td><td class="num">${dec(e.heat_correlation ?? '–')}</td></tr>
     <tr><td>${L`Sentiment: correlation with hand rating`}</td><td class="num">${dec(e.sentiment_correlation ?? '–')}</td></tr>
    </tbody></table>
    <p class="small">${L`A position is the speaker's last call to vote. Calls inside an "if" clause ("ja mēs šo atbalstīsim, tad…") and fallbacks ("ja mēs šo neatbalstīsim, tad aicinu noraidīt visu likumprojektu") are hypotheticals, not the speaker's own side, and are skipped.`}</p>
    <p class="small">${L`Most topic disagreements are between two defensible topics: ${(e.topic_confusions || []).slice(0, 4).map(c => L`${esc(T(c.hand))} vs ${esc(T(c.rules))} (${c.n})`).join(', ')}. Sentiment from rules is too weak to show, so the app uses heat (sharpness of language) instead. Run <code>python -m saeimaread.analyze --sitting ID</code> with an Anthropic API key to label sittings with Claude.`}</p></div>
   <div class="card"><h3>${L`Pipeline`}</h3><pre>${LANG === 'lv' ? LV_PIPELINE : `crawl  → sitting pages, transcripts, Titania votes, deputies
context → programmes, agendas, bill pages, memos
parse  → speaker turns, agenda items, vote results in text
label  → topic / position / heat, link speech → vote
audio  → voice intensity (pinned sittings with audio)
db     → data/saeima.db (SQLite + full-text index)
embed  → passages for the meaning search
promises → programme promises matched to speeches`}</pre>
    <p class="small">${L`Data: <a href="https://www.saeima.lv/lv/sasaukumi/15-saeima/saeimas-sedes/">saeima.lv sittings</a>, transcripts, <a href="https://titania.saeima.lv/LIVS15/saeimalivs2_dk.nsf/DK?ReadForm&calendar=1">Titania votes</a>, deputy lists and profiles. Built ${esc(when(M.built))}.`}</p></div>
  </div>
  <div class="card" style="margin-top:16px" id="upd"><h3>${L`Update the data`}</h3><p class="muted">${L`Loading…`}</p></div>
  <div class="card" style="margin-top:16px" id="llmimp"><h3>${L`AI answers`}</h3><p class="muted">${L`Loading…`}</p></div>
  <div class="grid3" style="margin-top:16px">${CAVEATS.map(([h, t]) => `<div class="card"><h3>${esc(h)}</h3><p style="margin:6px 0 0">${t}</p></div>`).join('')}</div>`;
  updateCard();
  llmImports().catch(() => {});  // only fails when the user has moved on
}
async function llmImports() {
  const [rows, cl] = await Promise.all([api('enrichments'), api('claude')].map(p => p.catch(e => { if (e instanceof Stale) throw e; return null; })));
  const el = $('#llmimp'); if (!el) return;
  el.innerHTML = `<h3>${L`AI answers`}</h3>
   <p class="small">${L`Open a bill (Bills tab) or a party's promises (Promises tab) and either <b>Ask Claude</b> – the app runs Claude Code on this computer (your Claude plan) or the Claude API, and stores the answer – or export it (as a file, or copied to the clipboard) to any chat LLM with web search and import its JSON answer (from a file, or pasted). Every answer is checked for format, ids, verbatim quotes and sources before it is kept in <code>data/enrichments/</code>. Answers are shown as AI-written and never replace the Saeima's data or the hand labels. The newest answer of each AI is shown, and two can be compared side by side.`}</p>
   <div class="row"><span class="small">${L`<b>Ask Claude:</b> ${cl?.configured ? L`ready – ${esc(trMsg(cl.via))}, using ${esc(cl.model)}.` : cl?.engine === 'code' ? L`Claude Code on this computer is not ready: see the Claude settings.` : L`no API key: add one in the Claude settings.`}`}</span><button class="chip" id="mcfg">${L`⚙ Claude settings`}</button></div>
   <p class="small" style="margin:12px 0 6px"><b>${L`Backup:`}</b> ${L`the answers exist only on this computer and cannot be made again from the Saeima's data.`}</p>
   <div class="row" style="margin-bottom:12px">${rows?.length ? `<a class="chip" href="/api/enrichments/backup" download>${L`⤓ Download all ${rows.length}`}</a>` : ''}<label class="chip"><input type="file" id="mback" accept=".zip" hidden><span class="lbl">${L`⤒ Restore from a backup`}</span></label></div>
   ${rows?.length ? `<div class="scroll"><table data-sort="answers"><thead><tr><th data-init>${L`Added`}</th><th>${L`What`}</th><th>${L`Model`}</th><th>${L`How`}</th><th class="num">${L`Cost`}</th><th class="num">${L`Warnings`}</th><th data-nosort></th></tr></thead><tbody>${rows.map(r => `<tr><td data-s="${esc(r.imported || '')}">${esc(when(r.imported))}</td>
     <td>${r.kind === 'archive' ? `<a href="#ask/${encodeURIComponent(r.key)}">${esc(r.question)}</a>` : r.kind === 'bill' ? `<a href="#bills/${encodeURIComponent(r.bill)}">${esc(r.bill)}</a>` : `<a href="${promisesHref(r.term, r.party)}">${L`promises ${esc(r.party)}, ${ord(r.term)}`}</a>`}</td><td>${esc(r.model)}${effortOf(r) ? `<div class="small">${esc(effortOf(r))}</div>` : ''}</td><td class="small" data-tip="${esc(r.file || '')}">${esc(SRC[r.source]?.[1] || r.source)}</td>
     <td class="num" data-s="${r.cost ?? ''}">${r.cost != null ? '$' + dec(r.cost.toFixed(2)) : '–'}</td><td class="num">${r.warnings}</td>
     <td><button class="chip" data-del="${esc(r.path)}">${L`Delete`}</button></td></tr>`).join('')}</tbody></table></div>` : `<p class="small">${L`No AI answers yet.`}</p>`}`;
  sortables(el);
  $('#mback').onchange = async e => {
    const f = e.target.files[0]; if (!f) return;
    const r = await fetch('/api/enrichments/restore', {method: 'POST', headers: {'X-SaeimaRead': '1', 'Content-Type': 'application/zip'}, body: f}).catch(err => ({ok: false, status: err.message, json: async () => ({})}));
    const d = await r.json().catch(() => ({}));
    if (r.ok) { depCache = {}; recount(); await llmImports().catch(() => {}); }
    dialog(r.ok ? `<h3>${L`Backup restored`}</h3><p>${L`${d.added} answers brought back, ${d.here} were here already.`}</p>${d.refused.length ? `<p class="small">${L`${d.refused.length} files were left out:`}</p><ul class="small">${d.refused.slice(0, 20).map(x => `<li>${esc(x.name)}: ${esc(trMsg(x.why))}</li>`).join('')}</ul>` : ''}<div class="row end"><button class="chip" data-close>OK</button></div>`
      : `<h3>${L`Nothing was restored`}</h3><p>${esc(trMsg(String(d.detail || r.status)))}.</p><div class="row end"><button class="chip" data-close>${L`Close`}</button></div>`);
    e.target.value = '';
  };
  $('#mcfg').onclick = () => claudeSettings(() => llmImports().catch(() => {}));
  el.querySelectorAll('[data-del]').forEach(b => b.onclick = async () => {
    if (!confirm(L`Delete this AI answer? This cannot be undone.`)) return;
    await fetch('/api/enrichments?path=' + encodeURIComponent(b.dataset.del), {method: 'DELETE', headers: {'X-SaeimaRead': '1'}});
    depCache = {};
    recount();
    llmImports().catch(() => {});
  });
}
// "Update the data" card: runs the pipeline for the current term on the server and shows its log
let updTimer = null;
async function updateCard() {
  const el = $('#upd');
  if (!el) { clearInterval(updTimer); updTimer = null; return; }  // left the Methods tab
  let u;
  try { u = await api('update'); } catch (err) { el.innerHTML = `<h3>${L`Update the data`}</h3><p>${L`Status unavailable: ${esc(trMsg(err.message))}`}</p>`; return; }
  const running = u.state === 'running';
  const status = {
    idle: L`Last built ${esc(when(u.built))}.`,
    interrupted: `<span class="errtext">${L`The update started ${esc(when(u.started))} did not finish: the app was stopped meanwhile.`}</span> ${L`Start it again; what was already downloaded is kept. Data built ${esc(when(u.built))}.`}`,
    elsewhere: L`An update is running in another window (launch.cmd --update or a terminal). Its new data shows after the app is started again.`,
    running: L`Running since ${esc(when(u.started))}. Keep the launcher window open until it ends.`,
    done: L`Finished ${esc(when(u.finished))}. <button class="chip" onclick="location.reload()">Reload to see the new data</button>`,
    failed: L`Failed ${esc(when(u.finished))}: ${esc(trMsg(u.error) || '')}`,
  }[u.state] || esc(u.state);
  const scrolled = el.querySelector('pre');
  const atBottom = !scrolled || scrolled.scrollTop + scrolled.clientHeight >= scrolled.scrollHeight - 8;
  el.innerHTML = `<h3>${L`Update the data`}</h3>
    <p class="small">${L`Fetches new ${ord(15)} Saeima sittings (and edited versions of recent transcripts) from saeima.lv, the agendas, bill pages and explanatory memos from Titania, then re-parses, re-labels, rebuilds the database, adds new speeches to the meaning search and refreshes the promise tracker. Requests are spaced a second apart; a run takes 20–40 minutes (Titania is slow). The very first run after installing also downloads the language model (~220 MB) and embeds the whole archive, about an hour. The app keeps working meanwhile.`}</p>
    <p><button class="chip" id="updGo" ${running || u.state === 'elsewhere' || !u.writable ? 'disabled' : ''}>${running ? L`Updating…` : L`Fetch the newest sittings`}</button>
       <span class="small" role="status">${status}</span></p>
    ${u.writable ? '' : `<p class="small">${L`The data folder is read-only for this server, so updates are off. Mount <code>./data</code> without <code>:ro</code>, or run <code>launch.cmd --update</code>.`}</p>`}
    ${u.log.length ? `<pre class="log" style="max-height:260px;overflow:auto">${esc(u.log.join('\n'))}</pre>` : ''}`;
  const pre = el.querySelector('pre');
  if (pre && atBottom) pre.scrollTop = pre.scrollHeight;
  $('#updGo').onclick = async () => {
    $('#updGo').disabled = true;
    const r = await fetch('/api/update?terms=15', {method: 'POST', headers: {'X-SaeimaRead': '1'}});
    if (!r.ok) { const d = await r.json().catch(() => ({})); alert(`${L`Could not start the update:`} ` + trMsg(String(d.detail || r.status))); }
    updateCard();
  };
  const follow = running || u.state === 'elsewhere';
  if (follow && !updTimer) updTimer = setInterval(updateCard, 2000);
  if (!follow && updTimer) { clearInterval(updTimer); updTimer = null; }
}
const CAVEATS = [
  [L`Who is "new"`, L`A 15th-Saeima deputy is new when their Saeima profile lists no other term ("Darbība citos sasaukumos"). Substitute deputies who joined after 3 November 2026 count as new too.`],
  [L`Party on the day`, L`Each speech carries the faction printed next to the speaker in the transcript, or in the day's vote records. Deputy lists only show today's faction.`],
  [L`Chair and procedure`, L`The chair's turns, deadline settings, announcements, oaths and committee reports are left out of every topic, position and heat figure.`],
  [L`Edited vs unedited`, L`The Saeima corrects transcripts for a few days. The newest sittings may still use the unedited text; rerun the crawler to pick up edited versions.`],
  [L`Votes`, L`Every roll-call vote is a page in Titania listing each deputy. “Votes cast” is the share of all real votes held while the member had a seat; attendance checks are left out, absences count. The records don't say why somebody was absent. Someone missing for more than five voting days in a row counts as not having the seat (a minister who gave it up, for example). The 15th Saeima's votes come with every update; those of the 12th–14th are a long download of their own (<code>python -m saeimaread.votes</code>, about 25,000 pages, one a second) and join at the next rebuild. A party's line is what most of its deputies who voted chose; a tie is no line. Speech → vote links follow the order of results in the transcript, allowing ±2 for misheard counts. A vote passes with more votes for than against and abstained together; Titania's own results agree in all but 2 of 12,776.`],
  [L`Ask the archive`, L`Claude first turns the question into search terms; the search itself runs on this computer, over the speeches of all terms loaded here. Claude then answers only from the passages found, without the web. Every quote is compared with the speech word for word, and a statement without a matching quote is deleted. What the search did not find, the answer cannot know: treat it as a guide to the speeches, not as a complete record.`],
  [L`Seat map`, L`Seats come from the Saeima's own seating chart for the current chamber; older terms have no published seating, so their members are drawn in the same shape grouped by party, not where they sat.`],
  [L`Terms covered`, L`Transcripts of the 12th–15th Saeima (2014–) are loaded from saeima.lv. Earlier terms exist as transcripts too and can be added with <code>crawl --terms 11 10 …</code>.`],
  [L`Ages`, L`Birth years of 15th-Saeima deputies come from the Central Election Commission's 2026 candidate data (self-declared). For people who served only earlier, Wikidata is used, marked as such; some have none (about half of those who sat only in the 14th Saeima). Ages are "this year minus birth year", so may be one too high.`],
  [L`Words per year in the Saeima`, L`Debate words in the 12th–15th Saeima divided by the time the person served in those terms (exact dates from the Saeima profile; own latest term from mandate date or term start). Years in the Saeima counts all terms since 1993. Members of a few weeks extrapolate wildly; ranks only include people with six months or more.`],
  [L`Bills`, L`Speeches are linked to bill numbers by matching the title the chair reads out to the sitting's Titania agenda. Several bills often share a title; they are told apart by the number, if the chair read it, then by the vote result, the reading and who submitted the bill. Tested on 1,270 speeches where the number was read but hidden from the method, this found the right bill for 96%. When a bill is debated together with a committee's alternative to it, the speeches are listed under the alternative. The explanatory memo is taken from the bill's first document (PDF, Word or signed container); for government budget packages there is often no separate memo, and the bill text is shown instead. Memos of older terms are fetched the first time a bill is opened or exported. A bill's state is the last step it completed in the loaded sittings; being taken off an agenda does not change it. “Not finished” means the term ended first. Titania dates results by the day an agenda began; where the recorded vote was in a later sitting, that sitting's day is shown.`],
  [L`Promise tracker`, L`Promises are sentences and bullets of the CVK election programmes (2018, 2022, 2026) that commit to something: “we will…”, an infinitive (“samazināt…”) or a target. Evidence is the closest passages of the party's own deputies by meaning (a local model), which shows what was <i>said</i>, not what was <i>done</i>; similarity above ~0.6 is usually on topic. Kept or not is only shown as an AI verdict with sources, imported from an LLM answer.`],
  [L`Search by meaning`, L`Every debate speech is cut into ~60-word passages and embedded with <i>paraphrase-multilingual-MiniLM-L12-v2</i> (Apache-2.0), run on this computer with ONNX. It knows Latvian less well than English and misses rare terms; use word search for names and exact phrases.`],
  [L`AI context`, L`Imported LLM answers are checked for format, known speech ids and bill numbers, quotes that appear word for word, and a source for every judged claim. They are not checked for truth: open the sources. Exports put the official memo first and ask the model to cite everything and use the same standard for every party. When several AIs answered, compare them: agreement is no proof, but disagreement shows where to look closer.`],
  [L`Fact-check statistics`, L`The figures count the claims an AI checked in the debates on bills. If several AIs answered one bill, its newest answer counts, so no claim is counted twice. Which debates are covered depends on which bills were analysed here, and the AI chooses which claims to check, so the counts do not measure who is more truthful, and no percentages are shown.`],
  [L`Parties`, L`Speeches count for the party a member belonged to on the day. In finished terms, seats are the party's average number of members at a vote. A bill counts as a party's when more than half of the deputies who signed it belong to the party.`],
  [L`Audio`, L`Voice intensity exists only for sittings pinned with audio (10 December). It is approximate: no per-speech timestamps.`],
];
}
