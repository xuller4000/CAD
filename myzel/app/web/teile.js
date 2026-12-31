// Urheber: Tristan Glas, © 2026
// Kleine Helfer, die mehrere Teile der Oberfläche brauchen

// el('div.klasse', {onclick, ...}, kinder...)
export function el(was, a, ...kinder) {
  const [tag, ...kl] = was.split('.'), e = document.createElement(tag);
  if (kl.length) e.className = kl.join(' ');
  for (const [k, v] of Object.entries(a || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) e[k] = v; else if (k in e && k != 'list' && typeof v != 'string') e[k] = v; else e.setAttribute(k, v === true ? '' : v);
  }
  e.append(...kinder.flat(9).filter(k => k != null && k !== false));
  return e;
}
export const svg = s => { const t = document.createElement('template'); t.innerHTML = s.trim(); return t.content.firstChild; };
export const zahl = (x, n = 2) => Number(x).toLocaleString('de-DE', { maximumFractionDigits: n });
export const glatt = x => Number(x).toLocaleString('de-DE', { maximumFractionDigits: 6, useGrouping: false });
// "12.000" heißt bei Kräften zwölftausend, bei Maßen zwölf. Stehen Punkt und Komma da, trennt das hintere die Nachkommastellen
export const lies = (s, tausender) => { s = String(s).trim().replace(/[\s']/g, '').replace('−', '-'); if (tausender && /^[-+]?[1-9]\d{0,2}(\.\d{3})+$/.test(s)) s = s.replace(/\./g, ''); if (s.includes(',')) s = s.lastIndexOf('.') > s.lastIndexOf(',') ? s.replace(/,/g, '') : s.replace(/\./g, '').replace(',', '.'); return s === '' ? NaN : Number(s); };
export const zeile = (name, ...r) => el('div.zeile', null, el('span', null, name), ...r);
// Wer beim Neuzeichnen in einem Feld stand, soll danach im selben stehen. Der Name zählt vor der Stelle, denn es können Zeilen dazugekommen sein
export function merkeFeld(kasten) {
  const alle = () => [...kasten.querySelectorAll('input,select,textarea,button,a')], alt = document.activeElement, nr = alle().indexOf(alt), name = alt?.getAttribute?.('aria-label');
  return () => { if (nr < 0) return; const L = alle(), gleich = name ? L.filter(e => e.getAttribute('aria-label') == name) : [], neu = gleich.length == 1 ? gleich[0] : L[nr]; if (neu?.tagName == alt.tagName) neu.focus({ preventScroll: true }); };
}
const strich = (kl, feld, dicke, d) => svg(`<svg class="${kl}" viewBox="0 0 ${feld}" fill="none" stroke="currentColor" stroke-width="${dicke}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${d}"/></svg>`);
// Erklärungen stehen nicht auf der Seite, sondern hinter einem kleinen i. Ein Eintrag ist ein Satz oder [Begriff, Satz]
let blase;
function zu() { if (!blase) return; blase.knopf.setAttribute('aria-expanded', 'false'); blase.e.remove(); blase = null; for (const [n, f] of ENDE) removeEventListener(n, f, true); }
const ENDE = [['pointerdown', e => { if (!blase.e.contains(e.target) && !blase.knopf.contains(e.target)) zu(); }], ['keydown', e => { if (e.key == 'Escape') { e.preventDefault(); e.stopPropagation(); const k = blase.knopf; zu(); k.focus?.({ preventScroll: true }); } }], ['wheel', e => { if (!blase.e.contains(e.target)) zu(); }], ['resize', () => zu()]];
function auf(knopf, text) {
  if (blase?.knopf === knopf) return zu(); zu();
  const wo = knopf.closest('dialog'), R = wo ? wo.getBoundingClientRect() : { left: 0, top: 0, width: innerWidth, height: innerHeight }, r = knopf.getBoundingClientRect(), e = el('div.blase', { role: 'note', tabIndex: -1 }, text.map(t => Array.isArray(t) ? el('p', null, el('b', null, t[0]), ' ', t[1]) : el('p', null, t)));
  (wo || document.body).append(e); const b = e.offsetWidth, h = e.offsetHeight, x = Math.min(Math.max(12, r.left - R.left + r.width / 2 - b / 2), R.width - b - 12), unten = r.bottom - R.top + 6, hoch = unten + h > R.height - 12 && r.top - R.top - h - 6 > 12;
  e.style.left = `${x}px`; e.style.top = `${hoch ? r.top - R.top - h - 6 : Math.min(unten, R.height - h - 12)}px`; e.style.transformOrigin = `${r.left - R.left + r.width / 2 - x}px ${hoch ? '100%' : '0'}`;
  knopf.setAttribute('aria-expanded', 'true'); blase = { knopf, e }; for (const [n, f] of ENDE) addEventListener(n, f, true);
}
export const info = (was, ...text) => el('button.info', { type: 'button', 'aria-label': `Mehr zu ${was}`, 'aria-expanded': 'false', onclick: e => { e.stopPropagation(); auf(e.currentTarget, text); } }, svg('<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" aria-hidden="true"><circle cx="8" cy="8" r="6.6"/><path d="M8 7.3v3.6"/><circle cx="8" cy="4.9" r=".55" fill="currentColor" stroke-width=".5"/></svg>'));
// Beschriftung mit Erklärung: mit('Sitz', 'So hart …')
export const mit = (t, ...text) => (text = text.filter(Boolean)).length ? [t, info(t, ...text)] : [t];
export const kopf = (t, ...text) => el('h2', null, mit(t, ...text)), teil = (t, ...text) => el('h3', null, mit(t, ...text));
export const pfeil = () => strich('pfeil', '9 14', 2, 'M2 2l5 5-5 5'), haken = () => strich('haken', '16 16', 2.2, 'M3 8.5l3.4 3.4L13 4.6');
export const herunter = () => strich('laden-bild', '16 16', 1.7, 'M8 2v8M4.8 7L8 10.2 11.2 7M3 13.5h10');
export const ablage = () => strich('bild', '16 16', 1.7, 'M3 2.5h8L13.5 5v8.5H3zM5.5 2.5v3.6h4.6V2.5M5.3 13.5V9.6h5.6v3.9');
export const plus = () => strich('bild', '16 16', 2, 'M8 2.5v11M2.5 8h11'), kreuz = () => strich('bild', '16 16', 2, 'M3.6 3.6l8.8 8.8M12.4 3.6l-8.8 8.8'), zurueck = () => strich('bild', '16 16', 2.1, 'M10.4 2.6L5 8l5.4 5.4'), lupe = () => strich('bild', '16 16', 1.7, 'M11 11l3.2 3.2M12 7a5 5 0 1 1-10 0 5 5 0 0 1 10 0z');
