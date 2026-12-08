"""Build results/dashboard.html: one self-contained page (no CDN), data embedded as JSON,
charts drawn as SVG by a small script. Run after the experiment."""
import json
from pathlib import Path

import pandas as pd

from .config import HOURS
from .staffing import coverage
from .warehouse import ROOT

LABELS = {"current_rule": "Current rule (2 fixed shifts)", "demand_split": "Spreadsheet split",
          "cpsat": "CP-SAT (all shift types)", "cpsat_no_split": "CP-SAT, no split shifts (recommended)",
          "cpsat_unlimited": "CP-SAT, no shift-type limit"}
RECOMMENDED = "cpsat_no_split"


def parse_key(k: str):
    return tuple((int(a), int(b) - int(a)) for a, b in (seg.split("-") for seg in k.split("+")))


def build(results: Path = ROOT / "results") -> Path:
    s = json.loads((results / "summary.json").read_text())
    fc = pd.read_csv(results / "forecast.csv")
    fh = pd.read_csv(results / "funnel_hour.csv")
    base = s["results"]["base"]

    cov = {}
    for pol in ("current_rule", RECOMMENDED):
        r = {parse_key(k): n for k, n in s["rosters"][pol]["weekday"].items()}
        cov[pol] = [coverage(r, h) for h in HOURS]
    ot_hour = {}
    for pol in ("current_rule", RECOMMENDED):
        d = fh[(fh.policy == pol) & (~fh.is_weekend)].set_index("hour")
        ot_hour[pol] = [round(float(d.loc[h, "on_time"] / d.loc[h, "bookings"]), 4) if h in d.index and d.loc[h, "bookings"] else None
                        for h in HOURS]

    pols = [p for p in base if p != "current_rule"]
    gains = [{"policy": LABELS[p], "key": p, "mean": base[p]["diff_vs_current"]["on_time_rate"]["mean"],
              "lo": base[p]["diff_vs_current"]["on_time_rate"]["ci95"][0],
              "hi": base[p]["diff_vs_current"]["on_time_rate"]["ci95"][1]} for p in pols]
    stress = []
    for scen, lab in (("base", "As forecast"), ("demand_plus20", "Demand +20%"), ("peak_shift_1h", "Peaks 1 h later")):
        d = s["results"][scen][RECOMMENDED]["diff_vs_current"]["on_time_rate"]
        stress.append({"scenario": lab, "mean": d["mean"], "lo": d["ci95"][0], "hi": d["ci95"][1],
                       "n": s["config"]["seeds"][scen]})
    cur, rec = base["current_rule"]["mean"], base[RECOMMENDED]["mean"]
    dr = base[RECOMMENDED]["diff_vs_current"]
    data = dict(hours=HOURS, forecast=[round(x, 2) for x in fc.weekday], coverage=cov, ot_hour=ot_hour,
                gains=gains, stress=stress, cur=cur, rec=rec, diff=dr, labels=LABELS, rec_key=RECOMMENDED,
                rosters={LABELS[p]: s["rosters"][p] for p in s["rosters"]}, cfg=s["config"],
                model=s["model_expected_on_time_per_day"], sweep=s["headcount_sweep_no_split"])
    html = TEMPLATE.replace("/*DATA*/", json.dumps(data))
    out = results / "dashboard.html"
    out.write_text(html)
    return out


TEMPLATE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>HubPulse: staffing a 10-minute house-help hub</title>
<style>
.viz-root{color-scheme:light;--surface-1:#ffffff;--surface-2:#f6f6f4;--text-primary:#191919;--text-secondary:#666666;
 --grid:#e6e6e6;--series-1:#257de0;--series-2:#f47230;--neutral:#9a9a9a;--border:#dcdcdc}
@media (prefers-color-scheme: dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--surface-1:#191919;
 --surface-2:#222222;--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#333333;--series-1:#338ced;--series-2:#e76624;--neutral:#777;--border:#3a3a3a}}
*{box-sizing:border-box}
body{margin:0;font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
.viz-root{background:var(--surface-1);color:var(--text-primary);min-height:100vh;padding:28px clamp(16px,4vw,48px)}
h1{font-size:24px;margin:0 0 4px} h2{font-size:16px;margin:0 0 2px} .sub{color:var(--text-secondary);margin:0 0 14px}
.banner{background:var(--surface-2);border:1px solid var(--border);border-radius:8px;padding:10px 14px;margin:14px 0 22px;color:var(--text-secondary)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-bottom:26px}
.tile{border:1px solid var(--border);border-radius:10px;padding:12px 14px}
.tile .k{color:var(--text-secondary);font-size:12.5px}.tile .v{font-size:24px;font-weight:650;margin:2px 0}
.tile .d{font-size:12.5px;color:var(--text-secondary)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:22px}
.card{border:1px solid var(--border);border-radius:10px;padding:14px 16px}
.legend{display:flex;gap:16px;flex-wrap:wrap;font-size:12.5px;color:var(--text-secondary);margin:6px 0}
.sw{display:inline-block;width:14px;height:3px;border-radius:2px;margin-right:6px;vertical-align:middle}
svg text{fill:var(--text-secondary);font-size:11px}
svg .lab{fill:var(--text-primary);font-size:11.5px}
.tip{position:fixed;pointer-events:none;background:var(--surface-1);border:1px solid var(--border);border-radius:6px;padding:6px 9px;
 font-size:12.5px;box-shadow:0 2px 8px rgba(0,0,0,.12);display:none;z-index:9}
details{margin-top:8px;font-size:12.5px} table{border-collapse:collapse;font-size:12.5px;margin-top:6px}
td,th{border-bottom:1px solid var(--border);padding:3px 8px;text-align:left}
.note{color:var(--text-secondary);font-size:12.5px;margin-top:6px}
</style></head>
<body><div class="viz-root">
<h1>HubPulse: when should the Pros work?</h1>
<p class="sub">One 10-minute house-help hub, 07:00-22:00, 240 paid Pro-hours a day for every option.
Held-out results over <span id="nseeds"></span> replayed fortnights; every option replays the same households and clicks.</p>
<div class="banner"><b>Simulated data.</b> Demand, distances, prices (Rs 179 / 279 / 379 for 30 / 60 / 90 min) and customer
behaviour are assumptions written in <code>hubpulse/config.py</code>, not any company's real numbers.</div>

<div class="tiles" id="tiles"></div>

<div class="grid">
 <div class="card"><h2>Weekday demand: app sessions per hour</h2><p class="sub">Forecast from two training weeks of logged sessions, including ones that never booked.</p>
  <svg id="c1" viewBox="0 0 520 230" width="100%"></svg></div>
 <div class="card"><h2>Pros available per hour (weekday)</h2><p class="sub">Same paid hours; the optimised roster moves them into the peaks.</p>
  <div class="legend" id="l2"></div><svg id="c2" viewBox="0 0 520 230" width="100%"></svg></div>
 <div class="card"><h2>On-time rate by hour (weekday)</h2><p class="sub">Share of bookings with a Pro at the door within 10 minutes. The new roster trades some afternoon slack for the morning peak.</p>
  <div class="legend" id="l3"></div><svg id="c3" viewBox="0 0 520 230" width="100%"></svg></div>
 <div class="card"><h2>Gain in on-time rate vs the current rule</h2><p class="sub">Mean of paired differences, 95% bootstrap interval.</p>
  <svg id="c4" viewBox="0 0 520 230" width="100%"></svg>
  <p class="note">The spreadsheet split keeps two shifts, so it cannot fix a morning and an evening peak at once.</p></div>
 <div class="card"><h2>Does the gain survive a wrong forecast?</h2><p class="sub">Recommended roster, planned on the original forecast, replayed under changed demand.</p>
  <svg id="c5" viewBox="0 0 520 200" width="100%"></svg>
  <p class="note">If peaks arrive an hour later than planned, close to half the gain goes: re-plan the roster weekly from fresh session logs.</p></div>
 <div class="card"><h2>The catch: the gain needs more people</h2><p class="sub">Same 240 paid hours, no split shifts. Gain in on-time rate (pts) by the most Pros the hub may roster in a day.</p>
  <svg id="c6" viewBox="0 0 520 230" width="100%"></svg>
  <p class="note">With today's 30 people the optimiser finds almost nothing; the gain comes from adding 4-hour part-time Pros.</p></div>
 <div class="card"><h2>Rosters (weekday)</h2><p class="sub">Shift pattern: number of Pros. Every roster pays for 240 Pro-hours.</p><div id="ros"></div></div>
</div>
<details><summary>All numbers as a table</summary><div id="tbl"></div></details>
<p class="note" id="modelnote"></p>
<div class="tip" id="tip"></div>
</div>
<script>
const D=/*DATA*/;
const $=id=>document.getElementById(id), css=v=>`var(${v})`;
const pct=x=>(100*x).toFixed(1)+'%', pts=x=>(x>=0?'+':'')+(100*x).toFixed(1)+' pts';
$('nseeds').textContent=D.cfg.seeds.base;
const tip=$('tip');
function hover(el,html){el.addEventListener('mousemove',e=>{tip.innerHTML=html;tip.style.display='block';
 tip.style.left=(e.clientX+12)+'px';tip.style.top=(e.clientY+12)+'px'});el.addEventListener('mouseleave',()=>tip.style.display='none');}
const NS='http://www.w3.org/2000/svg';
function el(svg,tag,a){const n=document.createElementNS(NS,tag);for(const k in a)n.setAttribute(k,a[k]);svg.appendChild(n);return n}
function txt(svg,x,y,s,a={}){const t=el(svg,'text',Object.assign({x,y},a));t.textContent=s;return t}

// tiles
const T=[['On-time rate','on_time_rate',pct,pts],['On-time visits / day','on_time_per_day',x=>x.toFixed(1),x=>(x>=0?'+':'')+x.toFixed(1)],
 ['Conversion','conversion',pct,pts],['90th-pct wait','p90_wait_min',x=>x.toFixed(1)+' min',x=>(x>=0?'+':'')+x.toFixed(1)+' min'],
 ['Pro utilisation','utilisation',pct,pts],['GMV / day','gmv_per_day',x=>'Rs '+Math.round(x).toLocaleString('en-IN'),x=>(x>=0?'+Rs ':'-Rs ')+Math.abs(Math.round(x)).toLocaleString('en-IN')],
 ['Repeat rate (2+ bookings)','repeat_rate',pct,pts]];
$('tiles').innerHTML=T.map(([k,m,f,g])=>{const d=D.diff[m];const sig=(d.ci95[0]>0||d.ci95[1]<0);
 return `<div class="tile"><div class="k">${k}</div><div class="v">${f(D.rec[m])}</div><div class="d">${g(d.mean)} vs current ${f(D.cur[m])}${sig?'':' (no clear change)'}</div></div>`}).join('');

// shared axes helper
function frame(svg,W,H,ymax,ylab,fmt){const L=44,R=12,Tp=10,B=28;const x0=L,x1=W-R,y0=H-B,y1=Tp;
 const ys=v=>y0-(v/ymax)*(y0-y1);
 for(let i=0;i<=4;i++){const v=ymax*i/4,y=ys(v);el(svg,'line',{x1:x0,x2:x1,y1:y,y2:y,stroke:css('--grid'),'stroke-width':1});
  txt(svg,x0-6,y+4,fmt(v),{'text-anchor':'end'})}
 return {x0,x1,y0,y1,ys}}
const H=D.hours, n=H.length;

// c1 forecast bars
(()=>{const s=$('c1'),f=frame(s,520,230,32,'',v=>v.toFixed(0));const bw=(f.x1-f.x0)/n;
 H.forEach((h,i)=>{const v=D.forecast[i],x=f.x0+i*bw+1,y=f.ys(v);
  const r=el(s,'path',{d:`M${x},${f.y0} V${y+3} q0,-3 3,-3 H${x+bw-5} q3,0 3,3 V${f.y0} Z`,fill:css('--neutral')});
  hover(r,`${String(h).padStart(2,'0')}:00 · ${v.toFixed(1)} sessions/h`);
  if(i%2==0)txt(s,x+bw/2-1,f.y0+16,String(h).padStart(2,'0'),{'text-anchor':'middle'})})})();

// line chart helper
function lines(id,lid,series,ymax,fmt,tipfmt,step){const s=$(id),f=frame(s,520,230,ymax,'',fmt);const bw=(f.x1-f.x0)/n;
 const xs=i=>f.x0+bw*(i+0.5);
 H.forEach((h,i)=>{if(i%2==0)txt(s,xs(i),f.y0+16,String(h).padStart(2,'0'),{'text-anchor':'middle'})});
 $(lid).innerHTML=series.map(se=>`<span><i class="sw" style="background:${css(se.c)}"></i>${se.name}</span>`).join('');
 series.forEach(se=>{let d='';se.v.forEach((v,i)=>{if(v==null)return;const x=xs(i),y=f.ys(v);
   if(step){d+=(d?`H${x-bw/2}V${y}`:`M${x-bw/2},${y}`)+`H${x+bw/2}`}else d+=(d?'L':'M')+x+','+y});
  el(s,'path',{d,fill:'none',stroke:css(se.c),'stroke-width':2,'stroke-linejoin':'round'});
  if(!step)se.v.forEach((v,i)=>{if(v!=null)el(s,'circle',{cx:xs(i),cy:f.ys(v),r:3,fill:css(se.c),stroke:css('--surface-1'),'stroke-width':2})})});
 H.forEach((h,i)=>{const r=el(s,'rect',{x:f.x0+i*bw,y:f.y1,width:bw,height:f.y0-f.y1,fill:'transparent'});
  hover(r,`<b>${String(h).padStart(2,'0')}:00</b><br>`+series.map(se=>`${se.name}: ${tipfmt(se.v[i])}`).join('<br>'))})}
const cur={name:'Current rule',c:'--series-2'}, rec={name:'Recommended roster',c:'--series-1'};
lines('c2','l2',[Object.assign({v:D.coverage.current_rule},cur),Object.assign({v:D.coverage[D.rec_key]},rec)],
 32,v=>v.toFixed(0),v=>v.toFixed(1)+' Pros',true);
lines('c3','l3',[Object.assign({v:D.ot_hour.current_rule},cur),Object.assign({v:D.ot_hour[D.rec_key]},rec)],
 1,v=>(100*v).toFixed(0)+'%',v=>v==null?'-':pct(v),false);

// interval chart helper (horizontal)
function intervals(id,rows,label,W,Hh,xmax){const s=$(id);const L=200,R=50,top=14,rowh=(Hh-top-26)/rows.length;
 const xs=v=>L+(v/xmax)*(W-L-R);
 for(let i=0;i<=4;i++){const v=xmax*i/4,x=xs(v);el(s,'line',{x1:x,x2:x,y1:top,y2:Hh-24,stroke:css('--grid')});txt(s,x,Hh-8,'+'+(100*v).toFixed(0)+' pts',{'text-anchor':'middle'})}
 rows.forEach((r,i)=>{const y=top+rowh*(i+0.5);const c=r.key===D.rec_key||r.rec?'--series-1':'--neutral';
  txt(s,L-10,y+4,label(r),{'text-anchor':'end',class:'lab'});
  el(s,'line',{x1:xs(Math.max(r.lo,0)),x2:xs(r.hi),y1:y,y2:y,stroke:css(c),'stroke-width':2,'stroke-linecap':'round'});
  const dot=el(s,'circle',{cx:xs(Math.max(r.mean,0)),cy:y,r:5,fill:css(c),stroke:css('--surface-1'),'stroke-width':2});
  txt(s,xs(r.hi)+8,y+4,pts(r.mean),{class:'lab'});
  hover(dot,`${label(r)}<br>${pts(r.mean)} (95% CI ${pts(r.lo)} to ${pts(r.hi)})`)})}
intervals('c4',D.gains,r=>r.key===D.rec_key?'Recommended: no split shifts':r.policy,520,230,0.12);
intervals('c5',D.stress.map(r=>Object.assign({rec:true},r)),r=>`${r.scenario} (${r.n} runs)`,520,200,0.12);

// c6 headcount sweep (vertical bars)
(()=>{const s=$('c6'),f=frame(s,520,230,0.12,'',v=>'+'+(100*v).toFixed(0));const m=D.sweep.length,bw=(f.x1-f.x0)/m;
 D.sweep.forEach((r,i)=>{const x=f.x0+i*bw+bw*0.2,w=bw*0.6,v=Math.max(r.on_time_gain,0),y=f.ys(v);
  const c=r.max_pros===D.cfg.max_pros?'--series-1':'--neutral';
  const b=el(s,'path',{d:`M${x},${f.y0} V${y+3} q0,-3 3,-3 H${x+w-3} q3,0 3,3 V${f.y0} Z`,fill:css(c)});
  hover(b,`Up to ${r.max_pros} Pros/day<br>${pts(r.on_time_gain)} (95% CI ${pts(r.ci95[0])} to ${pts(r.ci95[1])}), ${r.seeds} runs`);
  txt(s,x+w/2,y-6,pts(r.on_time_gain).replace(' pts',''),{'text-anchor':'middle',class:'lab'});
  txt(s,x+w/2,f.y0+16,r.max_pros+' Pros',{'text-anchor':'middle'})});
})();

// rosters + table
const keys=Object.keys(D.rosters);
$('ros').innerHTML='<table><tr><th>Option</th><th>Weekday shifts</th></tr>'+keys.map(k=>`<tr><td>${k}</td><td>${Object.entries(D.rosters[k].weekday).map(([p,c])=>`${p}: ${c}`).join(', ')}</td></tr>`).join('')+'</table>';
const M=[['on_time_rate',pct],['on_time_per_day',x=>x.toFixed(1)],['conversion',pct],['p90_wait_min',x=>x.toFixed(1)],['utilisation',pct],['repeat_rate',pct],['gmv_per_day',x=>Math.round(x)]];
$('tbl').innerHTML='<table><tr><th>Metric</th><th>Current</th><th>Recommended</th><th>Diff (95% CI)</th></tr>'+M.map(([m,f])=>
 `<tr><td>${m}</td><td>${f(D.cur[m])}</td><td>${f(D.rec[m])}</td><td>${D.diff[m].mean.toFixed(4)} [${D.diff[m].ci95[0].toFixed(4)}, ${D.diff[m].ci95[1].toFixed(4)}]</td></tr>`).join('')+'</table>';
$('modelnote').textContent=`Planning model check: the Erlang-B model expected ${D.model[D.rec_key].weekday} on-time visits on a weekday for the recommended roster; the simulation delivered about 24% fewer, and 35-40% fewer for the two-shift rules, because the model ignores rides near shift ends and traffic noise. It gets the big call right (optimised rosters beat two shifts) but cannot separate close options, which is why every option is judged in the simulation.`;
</script></body></html>
"""

if __name__ == "__main__":
    print(build())
