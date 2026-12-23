// Interface language. English texts stand in app.js as L`text ${value}`; the Latvian ones are in lv.js under the
// same text with {0}, {1}… for the values. {0|runa|runas} picks the form for the number: 1, 21, 31… take the first.
// A text missing from lv.js shows in English. Content from the Saeima is Latvian in both.
const LANG = (() => {
  try { const s = localStorage.getItem('lang'); if (s === 'lv' || s === 'en') return s; } catch { /* no storage: go by the browser */ }
  return (navigator.languages || [navigator.language || '']).some(l => /^lv\b/i.test(l)) ? 'lv' : 'en';
})();
const singular = v => { const n = +String(v).replace(/<[^>]*>/g, '').replace(/[\s\u00a0\u202f]/g, '').replace(',', '.'); return n % 10 === 1 && n % 100 !== 11; };
const fill = (text, values) => text.replace(/\{(\d+)(?:\|([^{}|]*)\|([^{}|]*))?\}/g,
  (_, i, one, many) => one === undefined ? values[i] : singular(values[i]) ? one : many);
// "1 speeches" → "1 speech": the English texts are written for several; one follows from them
const ONE = /^ ((?:debate |checked |web |import |more |related |matching )?)(speeches|sittings|words|members|votes|claims|promises|passages|warnings|bills|sources|deputies)\b/;
const english = (strings, values) => strings.reduce((a, s, i) => a + values[i - 1] + (String(values[i - 1]) !== '1' ? s
  : s.replace(ONE, (_, before, word) => ` ${before}${word === 'speeches' ? 'speech' : word === 'deputies' ? 'deputy' : word.slice(0, -1)}`)));
function L(strings, ...values) {
  if (LANG !== 'lv') return english(strings, values);
  const key = strings.reduce((a, s, i) => `${a}{${i - 1}}${s}`).replace(/\s+/g, ' ');
  if (LV[key] == null) { console.info('no Latvian text:', key); return english(strings, values); }
  return fill(LV[key], values);
}
// words that come as data: topics, kinds, positions, and messages from the server
const tr = s => LANG === 'lv' && s != null ? LV[s] ?? s : s;
function trMsg(s) {
  if (LANG !== 'lv' || !s) return s;
  if (LV[s] != null) return LV[s];
  for (const [rx, text] of LV_MESSAGES) { const m = rx.exec(s); if (m) return fill(text, m.slice(1).map(trMsg)); }
  return s;
}
// 0.62 → 0,62 in Latvian
const dec = s => LANG === 'lv' ? String(s).replace('.', ',') : String(s);
document.documentElement.lang = LANG;
