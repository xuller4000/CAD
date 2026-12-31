// Urheber: Tristan Glas, © 2026
// 3D-Ansicht in WebGL2, ohne Fremdbibliothek.
const FARBE = `vec3 k(float t){const vec4 r=vec4(.13572138,4.6153926,-42.66032258,132.13108234),g=vec4(.09140261,2.19418839,4.84296658,-14.18503333),b=vec4(.1066733,12.64194608,-60.58204836,110.36276771);
const vec2 r2=vec2(-152.94239396,59.28637943),g2=vec2(4.27729857,2.82956604),b2=vec2(-89.90310912,27.34824973);
t=clamp(t,0.,1.);vec4 v=vec4(1,t,t*t,t*t*t);vec2 w=v.zw*v.z;return vec3(dot(v,r)+dot(w,r2),dot(v,g)+dot(w,g2),dot(v,b)+dot(w,b2));}`;
const ECKE = `#version 300 es
layout(location=0) in vec3 a;layout(location=1) in vec3 q;layout(location=2) in float s;
uniform mat3 R;uniform vec3 M;uniform vec4 z;uniform float tiefe,zurueck;out vec3 m;out float t;
void main(){vec3 v=R*(a-(dot(q,q)>0.?normalize(q):q)*s*zurueck-M);m=R*q;t=s;gl_Position=vec4((v.xy+z.zw)*z.xy,-v.z*tiefe,1.);}`;
const PIXEL = `#version 300 es
precision highp float;in vec3 m;in float t;uniform vec4 c;uniform float smin,smax,licht,wander,glut;out vec4 o;${FARBE}
void main(){if(licht<.5){o=c;return;}
vec3 n=normalize(m);if(!gl_FrontFacing)n=-n;
float d=max(dot(n,normalize(vec3(.35,.55,.85))),0.),e=max(dot(n,normalize(vec3(-.8,-.1,.45))),0.),h=.5+.5*n.y,f=pow(1.-max(n.z,0.),3.);
vec3 g=smax>0.?k((t-smin)/(smax-smin)):c.rgb;if(wander>0.)g=mix(g,t>0.?vec3(.13,.74,.36):vec3(.98,.20,.30),glut*smoothstep(.03,.25,abs(t)/wander));o=vec4(g*(.30+.16*h+.52*d+.16*e)+vec3(.10)*f+vec3(.16)*pow(max(dot(n,normalize(vec3(.2,.35,1.))),0.),48.),c.a);}`;

// Drehmatrix (spaltenweise) und Quaternion
function quat(R) {
  const [a, b, c, d, e, f, g, h, i] = R, s = [1 + a + e + i, 1 + a - e - i, 1 - a + e - i, 1 - a - e + i], k = s.indexOf(Math.max(...s)), r = 2 * Math.sqrt(s[k]);
  return [[r / 4, (f - h) / r, (g - c) / r, (b - d) / r], [(f - h) / r, r / 4, (d + b) / r, (g + c) / r], [(g - c) / r, (d + b) / r, r / 4, (h + f) / r], [(b - d) / r, (g + c) / r, (h + f) / r, r / 4]][k];
}
function matrix(q) { const l = Math.hypot(...q), [w, x, y, z] = q.map(v => v / l); return [1 - 2 * (y * y + z * z), 2 * (x * y + w * z), 2 * (x * z - w * y), 2 * (x * y - w * z), 1 - 2 * (x * x + z * z), 2 * (y * z + w * x), 2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)]; }

export const zerlege = (s, T) => s instanceof T ? s : new T(Uint8Array.from(atob(s), c => c.charCodeAt(0)).buffer);

function normalen(V, I) {
  const Q = new Float32Array(V.length);
  for (let i = 0; i < I.length; i += 3) {
    const a = I[i] * 3, b = I[i + 1] * 3, c = I[i + 2] * 3;
    const x = V[b] - V[a], y = V[b + 1] - V[a + 1], z = V[b + 2] - V[a + 2], u = V[c] - V[a], v = V[c + 1] - V[a + 1], w = V[c + 2] - V[a + 2];
    const p = y * w - z * v, q = z * u - x * w, r = x * v - y * u;
    for (const k of [a, b, c]) { Q[k] += p; Q[k + 1] += q; Q[k + 2] += r; }
  }
  return Q;
}
// Kanten mit Knick über ~28 Grad behalten: harte Schattierung und Umrisslinien
export function kantig(V, I) {
  const n = I.length / 3, N = new Float32Array(3 * n), an = new Map(), L = [], P = new Float32Array(9 * n), Q = new Float32Array(9 * n);
  for (let t = 0; t < n; t++) {
    const [a, b, c] = [0, 1, 2].map(k => I[3 * t + k] * 3);
    const x = V[b] - V[a], y = V[b + 1] - V[a + 1], z = V[b + 2] - V[a + 2], u = V[c] - V[a], v = V[c + 1] - V[a + 1], w = V[c + 2] - V[a + 2];
    N.set([y * w - z * v, z * u - x * w, x * v - y * u], 3 * t);
    for (let k = 0; k < 3; k++) { const i = I[3 * t + k], j = I[3 * t + (k + 1) % 3], s = i < j ? i * 16777216 + j : j * 16777216 + i; an.has(s) ? an.get(s).push(t) : an.set(s, [t]); }
  }
  const lg = t => Math.hypot(N[3 * t], N[3 * t + 1], N[3 * t + 2]) || 1;
  const cos = (s, t) => (N[3 * s] * N[3 * t] + N[3 * s + 1] * N[3 * t + 1] + N[3 * s + 2] * N[3 * t + 2]) / lg(s) / lg(t);
  for (const [s, t] of an) if (t.length == 2 && cos(t[0], t[1]) < .88) for (const i of [Math.floor(s / 16777216), s % 16777216]) L.push(V[3 * i], V[3 * i + 1], V[3 * i + 2]);
  const um = Array.from({ length: V.length / 3 }, () => []);
  for (let t = 0; t < n; t++) for (let k = 0; k < 3; k++) um[I[3 * t + k]].push(t);
  for (let t = 0; t < n; t++) for (let k = 0; k < 3; k++) {
    const i = I[3 * t + k], o = 9 * t + 3 * k; let x = 0, y = 0, z = 0;
    for (const s of um[i]) if (s == t || cos(s, t) > .88) { x += N[3 * s]; y += N[3 * s + 1]; z += N[3 * s + 2]; }
    P.set(V.subarray(3 * i, 3 * i + 3), o); Q.set([x, y, z], o);
  }
  return { P, Q, L: new Float32Array(L) };
}
const senk = a => { const b = Math.abs(a[2]) < .9 ? [0, 0, 1] : [1, 0, 0], u = kreuz(a, b), l = Math.hypot(...u); const s = u.map(x => x / l); return [s, kreuz(a, s)]; };
const kreuz = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
// Dreiecke eines Drehkörpers um p + z a; profil = [[z, r], ...]
function drehkoerper(p, a, profil, n = 48, s0 = 0, zug = null) {
  const [s, t] = senk(a), V = [], I = [];
  for (const [z, r] of profil) for (let i = 0; i < n; i++) {
    const w = 2 * Math.PI * i / n; let e = [0, 1, 2].map(k => r * (Math.cos(w) * s[k] + Math.sin(w) * t[k]));
    if (zug) { const q = e[0] * zug.d[0] + e[1] * zug.d[1] + e[2] * zug.d[2]; e = e.map((x, k) => x + (q >= 0 ? 1 : -1) * zug.l * zug.d[k]); }
    V.push(...[0, 1, 2].map(k => p[k] + z * a[k] + e[k]));
  }
  for (let j = 0; j + 1 < profil.length; j++) for (let i = 0; i < n; i++) { const b = j * n + i, c = j * n + (i + 1) % n; I.push(b, c, c + n, b, c + n, b + n); }
  return { V, I };
}

export class Ansicht {
  constructor(c, schilder, ohne = () => 0) {
    this.ohne = ohne; this.versuch = 0; this.schilder = schilder; this.teile = new Map(); this.R = [1, 0, 0, 0, 1, 0, 0, 0, 1]; this.M = [0, 0, 0]; this.g = 100; this.zoom = 1; this.s = [0, 0]; this.namen = []; this.waehlbar = [];
    this.smin = this.smax = 0; this.zurueck = 0; this.glut = 1; this.rand = { l: 0, r: 0, o: 0, u: 0 };
    this.ruhig = matchMedia('(prefers-reduced-motion: reduce)'); this.fahrt = 0; this.waechter = new ResizeObserver(() => this.neu()); this.nimm(c);
    this.dreh(-.6, 0); this.dreh(0, -1.0);
  }
  // Der Grafikprozess darf jederzeit wegbrechen (Treiber, Ruhezustand, Speicher). Die Netze bleiben darum hier liegen und gehen danach neu auf die Karte
  nimm(c) {
    this.c = c; this.maus(); this.waechter.disconnect(); this.waechter.observe(c);
    c.addEventListener('webglcontextlost', e => { e.preventDefault(); if (c == this.c) { this.gl = null; this.spaeter(); } });
    c.addEventListener('webglcontextrestored', () => { if (c == this.c && !this.gl) this.starte(); });
    this.starte();
  }
  starte() {
    clearTimeout(this.uhr); this.gl = null;
    try { this.gl = this.programm(this.c.getContext('webgl2', { antialias: true, alpha: true, premultipliedAlpha: false })); } catch (e) { console.warn('3D-Ansicht:', e.message); }
    this.schilder.hidden = !this.gl; this.c.style.visibility = this.gl ? '' : 'hidden'; if (!this.gl) return this.spaeter();   // Schilder ohne Bild dahinter schwebten im Leeren
    this.ohne(false); this.versuch = 0; for (const t of this.teile.values()) this.lade(t); this.neu();
  }
  // kommt der Kontext nicht von selbst zurück, hilft nur eine frische Zeichenfläche
  spaeter() {
    clearTimeout(this.uhr); if (this.versuch == 4) this.ohne(true);
    this.uhr = setTimeout(() => { const n = this.c.cloneNode(); this.c.replaceWith(n); this.nimm(n); }, Math.min(500 * 2 ** this.versuch++, 30000));
  }
  programm(gl) {
    if (!gl) throw new Error('kein WebGL2'); if (gl.isContextLost()) throw new Error('Grafikkontext verloren');
    const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(o)); return o; };
    const p = this.p = gl.createProgram(); gl.attachShader(p, sh(gl.VERTEX_SHADER, ECKE)); gl.attachShader(p, sh(gl.FRAGMENT_SHADER, PIXEL)); gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p) || 'Programm nicht gebunden');
    this.U = Object.fromEntries(['R', 'M', 'z', 'tiefe', 'c', 'smin', 'smax', 'licht', 'zurueck', 'wander', 'glut'].map(k => [k, gl.getUniformLocation(p, k)]));
    return gl;
  }
  // teil: {P, Q, I?, S?, farbe, deckt, linien}
  setze(name, t) {
    const gl = this.gl, alt = this.teile.get(name);
    if (alt) { if (gl && alt.gl == gl) { gl.deleteVertexArray(alt.vao); alt.puffer.forEach(b => gl.deleteBuffer(b)); } this.teile.delete(name); }
    if (t) {
      const neu = { P: t.P, Q: t.Q, S: t.S, I: t.I, n: t.I ? t.I.length : t.P.length / 3, indiziert: !!t.I, spannung: !!t.S && !t.wander, wander: t.wander || 0, farbe: t.farbe, deckt: t.deckt ?? 1, linien: t.linien, sichtbar: t.sichtbar ?? true };
      this.teile.set(name, neu); this.lade(neu);
    }
    this.neu();
  }
  lade(t) {
    const gl = this.gl; if (!gl) return;
    const vao = gl.createVertexArray(), puffer = []; gl.bindVertexArray(vao);
    const lege = (d, i, k) => { if (!d) return; const b = gl.createBuffer(); puffer.push(b); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, d, gl.STATIC_DRAW); gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, k, gl.FLOAT, false, 0, 0); };
    lege(t.P, 0, 3); lege(t.Q, 1, 3); lege(t.S, 2, 1);
    if (t.I) { const b = gl.createBuffer(); puffer.push(b); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, b); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, t.I, gl.STATIC_DRAW); }
    gl.bindVertexArray(null); Object.assign(t, { vao, puffer, gl });
  }
  zeige(name, an) { const t = this.teile.get(name); if (t) { t.sichtbar = an; this.neu(); } }
  netz(name, d, wie) { const P = zerlege(d.p, Float32Array), I = zerlege(d.i, Uint32Array); this.setze(name, { P, I, Q: normalen(P, I), S: d.s ? zerlege(d.s, Float32Array) : null, ...wie }); return { P, I }; }
  // Bild vom Wachsen: 'bau' ist die Form, eingefärbt nach Wanderung seit dem vorigen Bild, 'weg' die Haut dessen, was ganz wegfiel
  wuchs(d) {
    this.setze('bau', { ...d.neu, S: d.neu.S || null, wander: d.neu.S ? d.dm : 0, farbe: [.74, .77, .81] });
    this.setze('weg', d.weg ? { ...d.weg, farbe: [.98, .20, .30], deckt: .5 } : null);
  }
  static entpacke(d) {
    const haut = (h) => {
      if (!h) return null;
      const u = zerlege(h.p, Uint16Array), I = zerlege(h.i, Uint32Array), P = new Float32Array(u.length); for (let i = 0; i < u.length; i++) P[i] = h.o[i % 3] + h.s * u[i];
      let S = null; if (h.d) { const w = zerlege(h.d, Int8Array); S = new Float32Array(w.length); for (let i = 0; i < w.length; i++) S[i] = w[i] / 127 * d.dm; }
      return { P, I, S, Q: normalen(P, I) };
    };
    return { dm: d.dm, neu: haut(d.neu), weg: haut(d.weg) };
  }
  deckung(name, x) { const t = this.teile.get(name); if (t) t.deckt = x; }
  koerper(name, liste, farbe, deckt = 1) {
    if (!liste.length) return this.setze(name, null);
    const V = [], I = []; for (const k of liste) { const o = V.length / 3; for (const x of k.V) V.push(x); for (const i of k.I) I.push(i + o); }
    const h = kantig(new Float32Array(V), new Uint32Array(I)); this.setze(name, { P: h.P, Q: h.Q, farbe, deckt });
  }
  static zylinder(p, a, R, L, zug) { return drehkoerper(p, a, [[-L / 2, .001], [-L / 2, R], [L / 2, R], [L / 2, .001]], 56, 0, zug); }
  static reif(p, a, R, d, zug) { const n = 12, profil = []; for (let i = 0; i <= n; i++) { const w = 2 * Math.PI * i / n; profil.push([d * Math.sin(w), R + d * Math.cos(w)]); } return drehkoerper(p, a, profil, 64, 0, zug); }
  static kugel(p, R) { const n = 14, profil = []; for (let i = 0; i <= n; i++) { const w = Math.PI * i / n; profil.push([-R * Math.cos(w), Math.max(.001 * R, R * Math.sin(w))]); } return drehkoerper(p, [0, 0, 1], profil, 24); }
  static pfeil(von, nach, d) {
    const a = nach.map((x, k) => x - von[k]), l = Math.hypot(...a), e = a.map(x => x / l), k = Math.min(4.2 * d, .5 * l);
    return drehkoerper(von, e, [[0, .001], [0, d], [l - k, d], [l - k, 2.3 * d], [l, .001]], 28);
  }
  static ring(p, a, R, d, bogen = 5.2) {      // Drehpfeil um a
    const [s, t] = senk(a), V = [], I = [], n = 40, m = 14, spitze = 6;
    for (let i = 0; i <= n; i++) {
      const w = bogen * i / n, r = i > n - spitze ? d * 2.6 * (n - i) / spitze + .001 : d, c = [0, 1, 2].map(k => Math.cos(w) * s[k] + Math.sin(w) * t[k]);
      for (let j = 0; j < m; j++) { const q = 2 * Math.PI * j / m; V.push(...[0, 1, 2].map(k => p[k] + (R + r * Math.cos(q)) * c[k] + r * Math.sin(q) * a[k])); }
    }
    for (let i = 0; i < n; i++) for (let j = 0; j < m; j++) { const b = i * m + j, c = i * m + (j + 1) % m; I.push(b, c + m, c, b, b + m, c + m); }
    return { V, I };
  }
  einpassen(V) {
    const lo = [1e9, 1e9, 1e9], hi = [-1e9, -1e9, -1e9];
    for (let i = 0; i < V.length; i++) { const k = i % 3; if (V[i] < lo[k]) lo[k] = V[i]; if (V[i] > hi[k]) hi[k] = V[i]; }
    this.M = lo.map((x, k) => (x + hi[k]) / 2); this.g = Math.hypot(...hi.map((x, k) => x - lo[k])); this.box = [lo, hi]; this.halt(); this.zoom = 1; this.s = [0, 0]; this.neu();
  }
  mitte() { this.fahre(this.R, 1, [0, 0]); }
  naeher(f, x, y) {      // auf den Punkt unter dem Zeiger zu
    const z1 = Math.min(60, Math.max(.2, this.zoom * f)), m = this.masse(), u = (2 * x / m.w - 1) / m.x, v = (1 - 2 * y / m.h) / m.y, q = this.zoom / z1; this.zoom = z1; const n = this.masse(); this.s[0] += u * q - u + m.ox - n.ox; this.s[1] += v * q - v + m.oy - n.oy; this.neu();
  }
  halt() { cancelAnimationFrame(this.fahrt); this.fahrt = 0; }
  // Kamerafahrt: Drehung über die Kugel, Ausschnitt gleitet mit. Jede Berührung übernimmt sofort
  fahre(R, zoom, s) {
    this.halt(); if (this.ruhig.matches || !this.gl) { this.R = [...R]; this.zoom = zoom; this.s = [...s]; return this.neu(); }
    const a = quat(this.R), b = quat(R), z0 = this.zoom, s0 = [...this.s], t0 = performance.now(); let c = a.reduce((x, y, i) => x + y * b[i], 0); if (c < 0) { c = -c; b.forEach((x, i) => b[i] = -x); }
    const w = Math.acos(Math.min(1, c)), D = 380 + 160 * w, schritt = t => {
      const x = Math.min(1, Math.max(0, (t - t0) / D)), e = 1 - (1 - x) ** 4, [p, q] = w < 1e-3 ? [1 - e, e] : [Math.sin((1 - e) * w) / Math.sin(w), Math.sin(e * w) / Math.sin(w)];
      this.R = x == 1 ? [...R] : matrix(a.map((v, i) => p * v + q * b[i])); this.zoom = z0 * (zoom / z0) ** e; this.s = s0.map((v, i) => v + e * (s[i] - v)); this.neu(); this.fahrt = x < 1 ? requestAnimationFrame(schritt) : 0;
    };
    this.fahrt = requestAnimationFrame(schritt);
  }
  roll(w) { const c = Math.cos(w), s = Math.sin(w); this.R = this.mul([c, s, 0, -s, c, 0, 0, 0, 1], this.R); this.neu(); }
  // Loslassen mit Schwung dreht weiter und läuft aus
  schwinge(dx, dy) {
    this.halt(); if (this.ruhig.matches) return; let t0 = performance.now();
    const schritt = t => { const d = Math.min(40, Math.max(0, t - t0)); t0 = t; this.dreh(dx * d, dy * d); const f = Math.exp(-d / 260); dx *= f; dy *= f; this.fahrt = Math.hypot(dx, dy) > 4e-5 ? requestAnimationFrame(schritt) : 0; }; this.fahrt = requestAnimationFrame(schritt);
  }
  mul(a, b) { const o = []; for (let j = 0; j < 3; j++) for (let i = 0; i < 3; i++) o.push(a[i] * b[j * 3] + a[i + 3] * b[j * 3 + 1] + a[i + 6] * b[j * 3 + 2]); return o; }
  dreh(dx, dy) { const a = Math.cos(dx), b = Math.sin(dx), e = Math.cos(dy), f = Math.sin(dy); this.R = this.mul([1, 0, 0, 0, e, f, 0, -f, e], this.mul([a, 0, -b, 0, 1, 0, b, 0, a], this.R)); this.neu(); }
  richtung(name, sofort) {
    const vor = this.R;
    // Spalten: Bild der Achsen x, y, z
    const w = { X: [0, 0, 1, 1, 0, 0, 0, 1, 0], Y: [-1, 0, 0, 0, 0, 1, 0, 1, 0], Z: [1, 0, 0, 0, 1, 0, 0, 0, 1] }[name];
    if (w) this.R = w; else { this.R = [1, 0, 0, 0, 1, 0, 0, 0, 1]; const a = Math.PI / 4, c = Math.cos(a), s = Math.sin(a), e = .62, f = Math.sqrt(1 - e * e); this.R = this.mul([1, 0, 0, 0, e, -f, 0, f, e], [c, -s, 0, s, c, 0, 0, 0, 1]); }
    if (sofort) { this.halt(); this.zoom = 1; this.s = [0, 0]; return this.neu(); }
    const R = this.R; this.R = vor; this.fahre(R, this.zoom, this.s);
  }
  masse() {
    const w = this.c.clientWidth || 1, h = this.c.clientHeight || 1, r = this.rand, fw = Math.max(w - r.l - r.r, 160), fh = Math.max(h - r.o - r.u, 160);
    const k = this.zoom * 1.72 / this.g * Math.min(fw, fh * 1.25), mx = (r.l - r.r) / k, my = (r.u - r.o) / k;
    return { w, h, k, x: k / w, y: k / h, ox: this.s[0] + mx, oy: this.s[1] + my };
  }
  auf(p) { const R = this.R, q = p.map((x, i) => x - this.M[i]), m = this.masse(), v = [0, 1].map(i => R[i] * q[0] + R[i + 3] * q[1] + R[i + 6] * q[2]); return [m.w * (.5 + .5 * (v[0] + m.ox) * m.x), m.h * (.5 - .5 * (v[1] + m.oy) * m.y)]; }
  strahl(x, y) {
    const m = this.masse(), R = this.R, u = (2 * x / m.w - 1) / m.x - m.ox, v = (1 - 2 * y / m.h) / m.y - m.oy, w = 2 * this.g;
    return { p: [0, 1, 2].map(i => this.M[i] + R[3 * i] * u + R[3 * i + 1] * v + R[3 * i + 2] * w), d: [0, 1, 2].map(i => -R[3 * i + 2]) };
  }
  // Nächste Bohrung unter dem Zeiger (Zylinder mit etwas Zugabe), index in this.waehlbar
  treffer(x, y) {
    const { p, d } = this.strahl(x, y); let best = -1, tb = 1e18;
    this.waehlbar.forEach((b, i) => {
      const a = b.achse, R = b.radius + Math.max(1, .012 * this.g), q = p.map((v, k) => v - b.mitte[k]), da = d[0] * a[0] + d[1] * a[1] + d[2] * a[2], qa = q[0] * a[0] + q[1] * a[1] + q[2] * a[2];
      const D = d.map((v, k) => v - da * a[k]), Q = q.map((v, k) => v - qa * a[k]), A = D[0] ** 2 + D[1] ** 2 + D[2] ** 2, B = D[0] * Q[0] + D[1] * Q[1] + D[2] * Q[2], C = Q[0] ** 2 + Q[1] ** 2 + Q[2] ** 2 - R * R;
      const pruef = t => { const z = qa + t * da, r = Math.hypot(...Q.map((v, k) => v + t * D[k])); if (Math.abs(z) <= b.laenge / 2 + .5 && r <= R * 1.001 && t < tb) { tb = t; best = i; } };
      const di = B * B - A * C; if (A > 1e-9 && di >= 0) for (const s of [-1, 1]) pruef((-B + s * Math.sqrt(di)) / A);
      if (Math.abs(da) > 1e-6) for (const s of [-1, 1]) pruef((s * b.laenge / 2 - qa) / da);
    });
    return best;
  }
  // Vorderste Bauraumfläche unter dem Zeiger: { t: Dreieck, g: Gewichte seiner Ecken, id: Nummer der Fläche, p: Punkt, n: Normale nach außen }
  flaeche(x, y, N = this.gebiete) {
    if (!N) return null; const { p, d } = this.strahl(x, y), { V, I, F } = N; let best = -1, tb = 1e18, g = null;
    for (let i = 0; i < I.length; i += 3) {
      const a = 3 * I[i], b = 3 * I[i + 1], c = 3 * I[i + 2], ux = V[b] - V[a], uy = V[b + 1] - V[a + 1], uz = V[b + 2] - V[a + 2], vx = V[c] - V[a], vy = V[c + 1] - V[a + 1], vz = V[c + 2] - V[a + 2];
      const hx = d[1] * vz - d[2] * vy, hy = d[2] * vx - d[0] * vz, hz = d[0] * vy - d[1] * vx, det = ux * hx + uy * hy + uz * hz; if (det < 1e-12) continue;      // nur Dreiecke, die zum Betrachter zeigen
      const sx = p[0] - V[a], sy = p[1] - V[a + 1], sz = p[2] - V[a + 2], u = (sx * hx + sy * hy + sz * hz) / det; if (u < 0 || u > 1) continue;
      const qx = sy * uz - sz * uy, qy = sz * ux - sx * uz, qz = sx * uy - sy * ux, v = (d[0] * qx + d[1] * qy + d[2] * qz) / det; if (v < 0 || u + v > 1) continue;
      const t = (vx * qx + vy * qy + vz * qz) / det; if (t < tb) { tb = t; best = i; g = [1 - u - v, u, v]; }
    }
    if (best < 0) return null; const e = [0, 1, 2].map(k => 3 * I[best + k]), u = [0, 1, 2].map(k => V[e[1] + k] - V[e[0] + k]), v = [0, 1, 2].map(k => V[e[2] + k] - V[e[0] + k]), n = kreuz(u, v), l = Math.hypot(...n);
    return { t: best / 3, g, id: F?.[best / 3], p: p.map((q, k) => q + tb * d[k]), n: n.map(q => q / l) };
  }
  // Nächster Punkt auf der Fläche id: { p, n }
  lot(id, X) {
    const { V, I, F } = this.gebiete, ab = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]], mal = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; let best = null, db = 1e18;
    for (let t = 0; t < F.length; t++) if (F[t] == id) {
      const E = [0, 1, 2].map(k => { const q = 3 * I[3 * t + k]; return [V[q], V[q + 1], V[q + 2]]; }), n = kreuz(ab(E[1], E[0]), ab(E[2], E[0])), l = Math.hypot(...n); if (l < 1e-12) continue;
      const w = mal(ab(X, E[0]), n) / l, q = X.map((x, k) => x - w * n[k] / l), nimm = p => { const d = mal(ab(X, p), ab(X, p)); if (d < db - 1e-12) { db = d; best = { p, n: n.map(x => x / l) }; } };
      if ([0, 1, 2].every(k => mal(kreuz(ab(E[(k + 1) % 3], E[k]), ab(q, E[k])), n) >= 0)) nimm(q);
      else for (let k = 0; k < 3; k++) { const a = E[k], r = ab(E[(k + 1) % 3], a), u = Math.max(0, Math.min(1, mal(ab(X, a), r) / (mal(r, r) || 1))); nimm(a.map((x, j) => x + u * r[j])); }
    }
    return best;
  }
  // Richtung, in der die meisten geraden Randkanten einer ebenen Fläche laufen. null, wenn keine heraussticht, etwa bei einem Kreis
  kante(id) {
    const { V, I, F } = this.gebiete, R = new Map(), L = []; let ganz = 0; const ecke = i => [V[3 * i], V[3 * i + 1], V[3 * i + 2]];
    for (let t = 0; t < F.length; t++) if (F[t] == id) for (let k = 0; k < 3; k++) { const i = I[3 * t + k], j = I[3 * t + (k + 1) % 3], s = i < j ? `${i},${j}` : `${j},${i}`; R.has(s) ? R.delete(s) : R.set(s, [i, j]); }
    for (const [i, j] of R.values()) {
      const a = ecke(i), d = ecke(j).map((x, k) => x - a[k]), l = Math.hypot(...d); if (l < 1e-9) continue; ganz += l; const e = d.map(x => x / l);
      const q = L.find(q => Math.abs(q.e[0] * e[0] + q.e[1] * e[1] + q.e[2] * e[2]) > .99996); q ? q.l += l : L.push({ e, l });
    }
    const b = L.reduce((a, q) => q.l > (a?.l || 0) + 1e-6 ? q : a, null); return b && b.l > .15 * ganz ? b.e : null;
  }
  // Dreiecke einer Fläche, um s nach außen gerückt, damit sie vor dem Bauraum liegt
  gebiet(id, s) {
    const { V, I, F } = this.gebiete, P = [], J = [];
    for (let t = 0; t < F.length; t++) if (F[t] == id) {
      const e = [0, 1, 2].map(k => 3 * I[3 * t + k]), u = [0, 1, 2].map(k => V[e[1] + k] - V[e[0] + k]), v = [0, 1, 2].map(k => V[e[2] + k] - V[e[0] + k]), n = kreuz(u, v), l = Math.hypot(...n) || 1;
      for (const a of e) { J.push(J.length); P.push(...[0, 1, 2].map(k => V[a + k] + s * n[k] / l)); }
    }
    return { V: P, I: J };
  }
  neu() { if (!this.soll) { this.soll = true; requestAnimationFrame(() => this.bild()); } }
  bild() { this.soll = false; if (this.gl) this.zeichne(); const da = [];
    this.namen.forEach(n => {
      const [x, y] = this.auf(n.p); n.el.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px) translate(-50%,-50%)`;
      n.b ??= n.el.offsetWidth / 2 + 3; n.h ??= n.el.offsetHeight / 2 + 2;      // Knoten sind viele, der Größe nach: verdeckte Schilder treten zurück, die Kugel bleibt
      const zu = n.art == 'speiser' && da.some(q => Math.abs(q.x - x) < q.b + n.b && Math.abs(q.y - y) < q.h + n.h); n.el.classList.toggle('weg', zu); if (!zu) da.push({ x, y, b: n.b, h: n.h });
    }); }
  zeichne() {
    const { gl, c, U } = this, d = Math.min(devicePixelRatio || 1, 2), W = Math.round(c.clientWidth * d), H = Math.round(c.clientHeight * d);
    if (c.width != W || c.height != H) { c.width = W; c.height = H; }
    const m = this.masse(); gl.viewport(0, 0, W, H); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT); gl.useProgram(this.p); gl.enable(gl.DEPTH_TEST);
    gl.uniformMatrix3fv(U.R, false, this.R); gl.uniform3fv(U.M, this.M); gl.uniform4f(U.z, m.x, m.y, m.ox, m.oy); gl.uniform1f(U.tiefe, 1 / (2.2 * this.g));
    const male = t => { gl.uniform1f(U.zurueck, t.wander ? this.zurueck : 0); gl.uniform1f(U.wander, t.wander); gl.uniform1f(U.glut, this.glut); gl.uniform4f(U.c, ...t.farbe, t.deckt); gl.uniform1f(U.smin, this.smin); gl.uniform1f(U.smax, t.spannung ? this.smax : 0); gl.uniform1f(U.licht, t.linien ? 0 : 1); gl.bindVertexArray(t.vao); const a = t.linien ? gl.LINES : gl.TRIANGLES; t.indiziert ? gl.drawElements(a, t.n, gl.UNSIGNED_INT, 0) : gl.drawArrays(a, 0, t.n); };
    const T = [...this.teile.values()].filter(t => t.sichtbar);
    gl.disable(gl.BLEND); gl.depthMask(true); T.filter(t => t.deckt >= 1).forEach(male);
    gl.enable(gl.BLEND); gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false);
    T.filter(t => t.deckt < 1 && !t.linien).forEach(t => { gl.enable(gl.CULL_FACE); for (const s of [gl.FRONT, gl.BACK]) { gl.cullFace(s); male(t); } gl.disable(gl.CULL_FACE); });
    T.filter(t => t.deckt < 1 && t.linien).forEach(male); gl.depthMask(true); gl.bindVertexArray(null);
  }
  beschrifte(liste) { this.schilder.replaceChildren(); this.namen = liste.map(n => { const el = document.createElement('b'); el.textContent = n.text; el.className = n.art; this.schilder.append(el); return { ...n, el }; }); this.neu(); }
  maus() {
    const c = this.c, z = new Map(); let ab = 0, weg = 0, tempo = [0, 0, 0];
    c.onpointerdown = e => { c.setPointerCapture(e.pointerId); this.halt(); z.set(e.pointerId, [e.clientX, e.clientY]); ab = 0; weg = 0; tempo = [0, 0, 0]; };
    const los = e => { z.delete(e.pointerId); ab = 0; if (!z.size) c.classList.remove('dreht'); };
    c.onpointerup = e => { const war = z.has(e.pointerId); los(e); if (war && !z.size && weg > 8 && e.timeStamp - tempo[2] < 45 && Math.hypot(tempo[0], tempo[1]) > 3e-4) this.schwinge(tempo[0], tempo[1]); if (war && weg < 5 && e.button == 0 && this.klick) this.klick(this.treffer(e.clientX, e.clientY), N => this.flaeche(e.clientX, e.clientY, N)); };
    c.onpointercancel = los;
    c.onpointermove = e => {
      const a = z.get(e.pointerId); if (!a) return;
      const dx = e.clientX - a[0], dy = e.clientY - a[1]; weg += Math.abs(dx) + Math.abs(dy); if (weg >= 5) c.classList.add('dreht'); z.set(e.pointerId, [e.clientX, e.clientY]); const m = this.masse().k / 2;
      if (z.size == 2) { const [q, r] = [...z.values()], l = Math.hypot(q[0] - r[0], q[1] - r[1]); if (ab) this.zoom *= l / ab; ab = l; this.s[0] += dx / 2 / m; this.s[1] -= dy / 2 / m; this.neu(); }
      else if (e.buttons == 2 || e.buttons == 4 || e.shiftKey) { this.s[0] += dx / m; this.s[1] -= dy / m; this.neu(); }
      else { this.dreh(dx * .008, dy * .008); const t = e.timeStamp, d = Math.max(4, Math.min(50, t - tempo[2])); tempo = [.5 * tempo[0] + .5 * dx * .008 / d, .5 * tempo[1] + .5 * dy * .008 / d, t]; }
    };
    c.oncontextmenu = e => e.preventDefault(); c.ondblclick = () => this.mitte();
    c.addEventListener('wheel', e => {
      e.preventDefault(); this.halt(); const k = this.masse().k / 2;
      if (e.shiftKey || e.altKey) { const q = e.shiftKey && !e.deltaX; this.s[0] -= (q ? e.deltaY : e.deltaX) / k; this.s[1] += (q ? 0 : e.deltaY) / k; return this.neu(); }
      this.naeher(Math.exp(-Math.max(-120, Math.min(120, e.deltaY)) * (e.ctrlKey ? .011 : .0016)), e.clientX, e.clientY);      // mit ctrlKey melden Chrome und Edge das Spreizen auf dem Trackpad
    }, { passive: false });
    let mass = 1, winkel = 0;      // Safari und das Mac-Fenster melden Trackpad-Gesten eigens
    c.addEventListener('gesturestart', e => { e.preventDefault(); this.halt(); mass = 1; winkel = 0; });
    c.addEventListener('gesturechange', e => { e.preventDefault(); if (z.size) return; this.naeher(e.scale / mass, e.clientX, e.clientY); mass = e.scale; this.roll((winkel - e.rotation) * Math.PI / 180); winkel = e.rotation; });
    c.addEventListener('gestureend', e => e.preventDefault());
  }
}
