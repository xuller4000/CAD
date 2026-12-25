// Urheber: Tristan Glas, © 2026
// Koordinatensysteme für Lasten. Gespeichert wird jede Kraft in den Achsen des Bauraums, ein System rechnet nur beim Eintragen um.
// Ein System ist { name, aus, winkel, basis, achsen }: basis kommt aus der Vorlage (Bohrung, Fläche, Linie), achsen sind nach dem Drehen die drei Einheitsvektoren
export const BAURAUM = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
const mal = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2], kreuz = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]], eins = v => { const l = Math.hypot(...v) || 1; return v.map(x => x / l); };
export const rund = (x, n = 6) => +x.toFixed(n) || 0;      // || 0 macht aus -0 eine 0
const quer = (z, wuensche) => { const w = wuensche.find(w => Math.abs(mal(w, z)) < .9), t = mal(w, z); return eins(w.map((x, k) => x - t * z[k])); };
// Z liegt fest, X bleibt so nah wie möglich an der X-Achse des Bauraums. Mit einer Kante läuft X an ihr entlang oder senkrecht dazu
export function ausZ(z, kante) {
  z = eins(z); let x = quer(z, BAURAUM); if (!kante) return [x, kreuz(z, x), z];
  const k = quer(z, [eins(kante), ...BAURAUM]), wahl = [k, kreuz(z, k)].flatMap(v => [v, v.map(q => -q)]); x = wahl.reduce((a, b) => mal(b, x) > mal(a, x) + 1e-9 ? b : a); return [x, kreuz(z, x), z];
}
// X liegt fest, Z bleibt so nah wie möglich oben
export function ausX(x) { x = eins(x); const z = quer(x, [BAURAUM[2], BAURAUM[1]]); return [x, kreuz(z, x), z]; }
// Erst um X, dann um das mitgedrehte Y, dann um das mitgedrehte Z, Winkel in Grad
export function gedreht(B, winkel) {
  let [x, y, z] = B; const um = (a, b, w) => { const c = Math.cos(w * Math.PI / 180), s = Math.sin(w * Math.PI / 180); return [a.map((q, k) => c * q + s * b[k]), a.map((q, k) => c * b[k] - s * q)]; };
  [y, z] = um(y, z, winkel[0]); [z, x] = um(z, x, winkel[1]); [x, y] = um(x, y, winkel[2]);
  return [x, y, z].map(v => eins(v).map(q => rund(q, 12)));
}
export const hinein = (B, v) => B.map(a => mal(a, v)), heraus = (B, v) => [0, 1, 2].map(k => rund(B[0][k] * v[0] + B[1][k] * v[1] + B[2][k] * v[2]));
// Richtung als zwei Winkel: in der XY-Ebene von X nach Y und heraus nach Z
export const zuWinkel = v => { const h = Math.hypot(v[0], v[1]), b = Math.hypot(...v); return { ebene: h > 1e-7 * b ? Math.atan2(v[1], v[0]) * 180 / Math.PI : null, heraus: b ? Math.atan2(v[2], h) * 180 / Math.PI : 0 }; };
export const ausWinkel = (b, ebene, heraus) => { const [e, h] = [ebene, heraus].map(w => w * Math.PI / 180); return [b * Math.cos(h) * Math.cos(e), b * Math.cos(h) * Math.sin(e), b * Math.sin(h)]; };
