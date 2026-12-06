
const D = {"pa_start": 0.0, "pa_end": 0.06, "pa_step": 0.002, "accel": 2500.0, "speed": 160.0, "diameter": 0.0, "band_height": 5.0, "wall_loops": 2, "layer_height": 0.2, "skirt_diameter": 0.0, "base_layers": 1}, EXT = {"direct": [0.0, 0.06, 0.002], "bowden": [0.0, 0.6, 0.02]}, MAXH = 250.0, LIM = {"w": 0.42, "vol": 12.0, "hmin": 0.04, "spd": 0, "acc": 0};
const ids = ["pa_start","pa_end","pa_step","accel","speed","diameter","band_height","wall_loops","layer_height","skirt_diameter","base_layers"];
const num = id => parseFloat(String(document.getElementById(id).value).replace(",", "."));
function fill(){ ids.forEach(i => document.getElementById(i).value = String(D[i]).replace(".", ",")); }
function info(){
  const s=num("pa_start"), e=num("pa_end"), st=num("pa_step"), bh=num("band_height"), lh=num("layer_height");
  const el=document.getElementById("info");
  if(!(st>0) || !(e>=s) || !(bh>0) || !(lh>0)){ el.innerHTML='<span class="warn">Перевір значення</span>'; return; }
  const n=Math.floor((e-s)/st+1e-9)+1, h=n*Math.max(1,Math.round(bh/lh))*lh;
  const v0=num("speed"), a0=num("accel"), d=num("diameter");
  const area=(LIM.w-lh)*lh+Math.PI*lh*lh/4;
  let v=v0, a=a0, lim=[];
  const vcaps=[];
  if(LIM.spd>0) vcaps.push([LIM.spd, `макс. швидкість принтера ${LIM.spd} мм/с`]);
  vcaps.sort((x,y)=>x[0]-y[0]); if(vcaps.length && v>vcaps[0][0]+1e-6){ v=Math.round(vcaps[0][0]*10)/10; lim.push(`швидкість ${v0} → ${v} мм/с (${vcaps[0][1]})`); }
  if(LIM.acc>0 && a>LIM.acc){ a=LIM.acc; lim.push(`прискорення ${a0} → ${a} мм/с² (ліміт принтера)`); }
  const c5=x=>Math.ceil(x/5-1e-9)*5;
  const dm=(v>0&&a>0)?c5(Math.max(30.0, 1.25*2*v*v/a, (v*v/a)/(1-0.5)/Math.PI)):0, ds=c5(n*Math.max(1,Math.round(bh/lh))*lh/4.0);
  let t=`Поясів: ${n}, висота вежі ≈ ${h.toFixed(1)} мм + юбка<br>Діаметр: ${d>0?d:Math.max(dm,ds)} мм `+
        `(розгін/гальмування на ${(v*v/a).toFixed(1)} мм шляху; мінімум для руху ${dm} мм, для стійкості ${ds} мм)`;
  const q=v*area, vmax=LIM.vol>0?LIM.vol/area:0;
  t+=`<br>Зовнішня стінка: ${v} мм/с, ${a} мм/с², лінія ${LIM.w}×${lh} мм → витрата <b>${q.toFixed(2)} мм³/с</b>; внутрішня — за пресетом процесу`;
  if(lim.length) t+=`<br><span class="warn">Ліміт принтера: ${lim.join("; ")}</span>`;
  if(d>0 && d<dm) t+=`<br><span class="warn">Замалий діаметр для такої швидкості й прискорення</span>`;
  if(MAXH && h>MAXH) t+=`<br><span class="warn">Більше за висоту друку принтера (${MAXH} мм)</span>`;
  el.innerHTML=t;
}
document.querySelectorAll('input[name=ext]').forEach(r => r.onchange = () => {
  const d=EXT[r.value]; ["pa_start","pa_end","pa_step"].forEach((k,i)=>document.getElementById(k).value=String(d[i]).replace(".",",")); info(); });
ids.forEach(i => document.getElementById(i).oninput = info);
document.getElementById("print_values").onchange = info;
function ok(){
  const r={extruder:document.querySelector('input[name=ext]:checked').value,
           print_values:document.getElementById("print_values").checked,
           open_after:document.getElementById("open_after").checked,
           purge_line:document.getElementById("purge_line").checked,
           send_to_printer:document.getElementById("send_to_printer").checked,
           start_print:document.getElementById("send_to_printer").checked && document.getElementById("start_print").checked};
  for(const i of ids){ const v=num(i); if(isNaN(v)){ alert("Некоректне значення: "+i); return; } r[i]=v; }
  window.orca.submit(r);
}
function cancel(){ if(window.orca && window.orca.close) window.orca.close(); else if(window.orca) window.orca.submit(null); }
fill(); info();
