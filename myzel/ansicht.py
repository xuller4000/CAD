"""Eigenständige HTML-Datei mit drehbarem 3D-Modell, Spannungsfarben und den Nachweiszahlen. Läuft offline."""
import base64
import html
import json

import numpy as np

VORLAGE = """<!DOCTYPE html>
<html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__NAME__</title>
<style>
:root{color-scheme:light dark;--g:#f2f3f5;--t:#1c2024;--l:#6b7280;--k:#fffc}
@media(prefers-color-scheme:dark){:root{--g:#14171a;--t:#e8eaed;--l:#9aa3ad;--k:#1d2125e6}}
*{box-sizing:border-box}body{margin:0;background:var(--g);color:var(--t);font:14px/1.45 system-ui,sans-serif;overflow:hidden}
canvas{position:fixed;inset:0;width:100%;height:100%;touch-action:none;cursor:grab}
section{position:fixed;left:16px;top:16px;padding:14px 16px;background:var(--k);border-radius:8px;max-width:min(330px,calc(100% - 32px))}
h1{font-size:16px;margin:0 0 8px}table{border-collapse:collapse;font-variant-numeric:tabular-nums}
td{padding:2px 14px 2px 0;color:var(--l)}td+td{color:var(--t);padding-right:0}
#b{height:10px;border-radius:3px;margin-top:10px}.s{display:flex;justify-content:space-between;color:var(--l);font-size:12px}
label{display:block;margin-top:10px}
</style>
<canvas id="c" aria-label="3D-Modell, mit der Maus oder dem Finger drehen"></canvas>
<section><h1>__NAME__</h1><table>__ZEILEN__</table>
<div id="b"></div><div class="s"><span>0</span><span>__MAX__ MPa</span></div>
<label><input type="checkbox" id="f" checked> Spannung zeigen</label></section>
<script>
const N=__DATEN__,max=__MAX__;
const roh=(s,T)=>new T(Uint8Array.from(atob(s),c=>c.charCodeAt(0)).buffer);
const P=roh(N.p,Int16Array),I=roh(N.i,Uint32Array),S=roh(N.s,Uint8Array),n=P.length/3;
const V=new Float32Array(P.length),Q=new Float32Array(P.length);
for(let i=0;i<P.length;i++)V[i]=P[i]*N.m;
for(let i=0;i<I.length;i+=3){const a=I[i]*3,b=I[i+1]*3,c=I[i+2]*3;
 const x=V[b]-V[a],y=V[b+1]-V[a+1],z=V[b+2]-V[a+2],u=V[c]-V[a],v=V[c+1]-V[a+1],w=V[c+2]-V[a+2];
 const p=y*w-z*v,q=z*u-x*w,r=x*v-y*u;for(const k of[a,b,c]){Q[k]+=p;Q[k+1]+=q;Q[k+2]+=r}}
const c=document.getElementById('c'),gl=c.getContext('webgl2',{antialias:true,alpha:true});
const farbe=`vec3 k(float t){const vec4 r=vec4(.13572138,4.6153926,-42.66032258,132.13108234),g=vec4(.09140261,2.19418839,4.84296658,-14.18503333),b=vec4(.1066733,12.64194608,-60.58204836,110.36276771);
const vec2 r2=vec2(-152.94239396,59.28637943),g2=vec2(4.27729857,2.82956604),b2=vec2(-89.90310912,27.34824973);
t=clamp(t,0.,1.);vec4 v=vec4(1,t,t*t,t*t*t);vec2 w=v.zw*v.z;return vec3(dot(v,r)+dot(w,r2),dot(v,g)+dot(w,g2),dot(v,b)+dot(w,b2));}`;
const sh=(t,s)=>{const o=gl.createShader(t);gl.shaderSource(o,s);gl.compileShader(o);return o},p=gl.createProgram();
gl.attachShader(p,sh(gl.VERTEX_SHADER,`#version 300 es
in vec3 a,q;in float s;uniform mat3 R;uniform vec4 z;uniform float tief;out vec3 m;out float t;
void main(){vec3 v=R*a;m=R*q;t=s;gl_Position=vec4((v.xy+z.zw)*z.xy,-v.z*tief,1);}`));
gl.attachShader(p,sh(gl.FRAGMENT_SHADER,`#version 300 es
precision highp float;in vec3 m;in float t;uniform float f;out vec4 o;${farbe}
void main(){vec3 n=normalize(m);float d=max(dot(n,normalize(vec3(.4,.6,.8))),0.),e=max(dot(n,normalize(vec3(-.7,-.2,.5))),0.);
vec3 g=mix(vec3(.72,.75,.79),k(t),f);o=vec4(g*(.32+.62*d+.22*e)+pow(d,40.)*.18,1);}`));
gl.linkProgram(p);gl.useProgram(p);
const puffer=(d,name,k,typ,norm)=>{gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());gl.bufferData(gl.ARRAY_BUFFER,d,gl.STATIC_DRAW);
 const l=gl.getAttribLocation(p,name);gl.enableVertexAttribArray(l);gl.vertexAttribPointer(l,k,typ,norm,0,0)};
puffer(V,'a',3,gl.FLOAT,false);puffer(Q,'q',3,gl.FLOAT,false);puffer(S,'s',1,gl.UNSIGNED_BYTE,true);
gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,gl.createBuffer());gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,I,gl.STATIC_DRAW);
gl.enable(gl.DEPTH_TEST);const U=x=>gl.getUniformLocation(p,x),box=document.getElementById('f');
let R=[1,0,0,0,1,0,0,0,1],zoom=1,sx=0,sy=0;
const mul=(a,b)=>{const o=[];for(let j=0;j<3;j++)for(let i=0;i<3;i++)o.push(a[i]*b[j*3]+a[i+3]*b[j*3+1]+a[i+6]*b[j*3+2]);return o};
const dreh=(dx,dy)=>{const a=Math.cos(dx),b=Math.sin(dx),e=Math.cos(dy),f=Math.sin(dy);R=mul([1,0,0,0,e,f,0,-f,e],mul([a,0,-b,0,1,0,b,0,a],R))};
dreh(.35,.75);let soll=false;
function bild(){soll=false;const d=devicePixelRatio||1,w=innerWidth,h=innerHeight;if(c.width!=w*d||c.height!=h*d){c.width=w*d;c.height=h*d}
 gl.viewport(0,0,c.width,c.height);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
 const k=zoom*2.3/N.g*Math.min(w,h);gl.uniformMatrix3fv(U('R'),false,R);gl.uniform4f(U('z'),k/w,k/h,sx,sy);gl.uniform1f(U('f'),box.checked?1:0);gl.uniform1f(U('tief'),1/N.g);
 gl.drawElements(gl.TRIANGLES,I.length,gl.UNSIGNED_INT,0)}
const neu=()=>{if(!soll){soll=true;requestAnimationFrame(bild)}};
const z=new Map();let ab=0;
c.onpointerdown=e=>{c.setPointerCapture(e.pointerId);z.set(e.pointerId,[e.clientX,e.clientY]);ab=0};
c.onpointerup=c.onpointercancel=e=>{z.delete(e.pointerId);ab=0};
c.onpointermove=e=>{const a=z.get(e.pointerId);if(!a)return;const dx=e.clientX-a[0],dy=e.clientY-a[1];z.set(e.pointerId,[e.clientX,e.clientY]);
 const m=zoom*2.3/N.g*Math.min(innerWidth,innerHeight)/2;
 if(z.size==2){const[q,r]=[...z.values()],l=Math.hypot(q[0]-r[0],q[1]-r[1]);if(ab)zoom*=l/ab;ab=l;sx+=dx/2/m;sy-=dy/2/m}
 else if(e.buttons==2||e.shiftKey){sx+=dx/m;sy-=dy/m}else dreh(dx*.008,dy*.008);neu()};
c.oncontextmenu=e=>e.preventDefault();c.onwheel=e=>{e.preventDefault();zoom*=Math.exp(-e.deltaY*.001);neu()};
box.onchange=neu;onresize=neu;
document.getElementById('b').style.background='linear-gradient(90deg,#30123b,#4675ed,#1bcfd4,#61fc6c,#d1e834,#fe9b2d,#d93806,#7a0403)';
bild();
</script></html>"""


def schreibe(pfad, V, F, spannung, zeilen, name="Myzel", hoechstwert=300):
    """V, F: Dreiecksnetz in mm. spannung: MPa je Punkt. zeilen: Liste (Größe, Wert)."""
    V = np.asarray(V, float)
    V = V - (V.min(0) + V.max(0)) / 2
    m = np.abs(V).max() / 32000
    b = lambda a, t: base64.b64encode(np.ascontiguousarray(a, t).tobytes()).decode()  # noqa: E731
    d = dict(p=b(np.round(V / m), "<i2"), i=b(F, "<u4"), s=b(np.clip(np.asarray(spannung) / hoechstwert, 0, 1) * 255, "u1"),
             m=m, g=float(np.linalg.norm(np.ptp(V, axis=0))))
    t = "".join(f"<tr><td>{html.escape(a)}</td><td>{html.escape(str(w))}</td></tr>" for a, w in zeilen)
    aus = VORLAGE.replace("__NAME__", html.escape(name)).replace("__ZEILEN__", t).replace("<span>__MAX__ MPa</span>", f"<span>{hoechstwert:g} MPa</span>".replace(".", ",")).replace("__MAX__", f"{hoechstwert:g}")
    with open(pfad, "w", encoding="utf-8") as f:
        f.write(aus.replace("__DATEN__", json.dumps(d)))


def haut_mit_spannung(bild):
    """Außenhaut des Tetraedernetzes, gekrümmte Dreiecke in vier geteilt."""
    X, E, vm, *_ = bild
    f = np.concatenate([E[:, [0, 2, 1]], E[:, [0, 1, 3]], E[:, [1, 2, 3]], E[:, [0, 3, 2]]])
    m = np.concatenate([E[:, [6, 5, 4]], E[:, [4, 8, 7]], E[:, [5, 9, 8]], E[:, [7, 9, 6]]])
    _, i, z = np.unique(np.sort(f, 1), axis=0, return_index=True, return_counts=True)
    f, m = f[i[z == 1]], m[i[z == 1]]
    F = np.concatenate([np.c_[f[:, 0], m[:, 0], m[:, 2]], np.c_[m[:, 0], f[:, 1], m[:, 1]], np.c_[m[:, 2], m[:, 1], f[:, 2]], m])
    k, F = np.unique(F, return_inverse=True)
    F = F.reshape(-1, 3)
    V = X[k]
    if np.einsum("ij,ij->", V[F[:, 0]], np.cross(V[F[:, 1]], V[F[:, 2]])) < 0:
        F = F[:, ::-1]
    return V, F, vm[k]


def gewicht(kg):
    """0,787 kg, aber 0,812 g statt 0,00 kg."""
    x, e = (kg, "kg") if kg >= 0.1 else (1e3 * kg, "g")
    n = max(0, (3 if e == "kg" else 2) - int(np.floor(np.log10(max(x, 1e-9)))))
    return f"{x:.{min(n, 3)}f}".replace(".", ",") + " " + e


def aus_nachweis(pfad, bericht, bild, name="Myzel"):
    """Außenhaut des FE-Netzes mit Spannung; dunkelrot ist die zulässige Grenze."""
    V, F, s = haut_mit_spannung(bild)
    n, spitze, grenze = bericht["nachweis"][-1], max(x["max"] for x in bericht["nachweis"]), bericht["grenze"]
    de = lambda x, s: f"{x:.{s}f}".replace(".", ",")  # noqa: E731
    st = int(grenze < 100 or not bericht["bestanden"])
    erm, kn, ft = max((x.get("ermuedung") or {}).get("nutzung") or 0 for x in bericht["nachweis"]), bericht.get("knicken"), bericht.get("fertigung")
    spitze = max(x.get("mises") or x["max"] for x in bericht["nachweis"])
    mehr = [("Ermüdung", de(100 * erm, 0) + " % ausgelastet")] if erm else []
    if kn:
        f = kn.get("faktor")
        mehr.append(("Knickt beim", f"{de(f, 1)}-fachen der Last, gefordert {de(kn['soll'], 1)}" if f and np.isfinite(f) else "nichts steht unter Druck"))
    if ft:
        offen = [p["titel"] for p in ft["punkte"] if p["gut"] is False]
        mehr.append((ft["titel"], "alle Vorgaben eingehalten" if not offen else "offen: " + ", ".join(offen)))
    schreibe(pfad, V, F, s, [("Masse", gewicht(bericht["masse"])), ("Verschiebung", de(n["u"], 2) + " mm"), ("Höchste Spannung", de(spitze, st) + " MPa"),
             ("99 % liegen unter", de(n["p99"], st) + " MPa"), ("Zulässig", de(grenze, st) + " MPa"), *mehr,
             ("Nachweis", "bestanden" if bericht["bestanden"] else "nicht bestanden")], name, float(f"{grenze:.4g}"))
