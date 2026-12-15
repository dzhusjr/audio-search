"""Builds the visualiser page from the measured traces."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = json.loads((ROOT / "bench" / "results" / "replay.json").read_text())
OUT = ROOT / "docs" / "playground.html"
PUBLISH = Path("/home/claude/pipeline-playground.html")

HTML = r"""<title>Audio Pipeline Playground</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Space+Grotesk:wght@500;600;700&display=swap">
<style>
/* layout: header, scenario + transport pickers, replay canvas, transport timeline, measured numbers, findings */
:root{
  --bg:#f7f5f1; --surface:#fff; --surface-2:#efebe3; --border:#dcd5c8;
  --fg:#1b1915; --muted:#6d6555; --faint:#a39a88;
  --accent:#b4502d; --accent-soft:#f4e4da;
  --ok:#3c7a5a; --warn:#a9781d; --bad:#b03a30;
  --mode:#3c7a5a; --mode-soft:#e3efe8;
}
@media (prefers-color-scheme: dark){ :root:not([data-theme="light"]){
  --bg:#141310; --surface:#1d1b16; --surface-2:#252219; --border:#38332a;
  --fg:#ece7dc; --muted:#a79d89; --faint:#6f6757;
  --accent:#e0855a; --accent-soft:#3a2a21;
  --ok:#6fbf93; --warn:#dcae57; --bad:#e07a6e;
  --mode:#6fbf93; --mode-soft:#1f2c26; color-scheme:dark; } }
:root[data-theme="dark"]{
  --bg:#141310; --surface:#1d1b16; --surface-2:#252219; --border:#38332a;
  --fg:#ece7dc; --muted:#a79d89; --faint:#6f6757;
  --accent:#e0855a; --accent-soft:#3a2a21;
  --ok:#6fbf93; --warn:#dcae57; --bad:#e07a6e;
  --mode:#6fbf93; --mode-soft:#1f2c26; color-scheme:dark; }
*{box-sizing:border-box}
body{margin:0; background:var(--bg); color:var(--fg);
  font:15px/1.5 "Inter",system-ui,-apple-system,sans-serif;
  padding-left:max(16px, env(safe-area-inset-left,0px));
  padding-right:max(16px, env(safe-area-inset-right,0px));
  padding-block:2rem 3rem;}
main{max-width:1060px; margin:0 auto; display:flex; flex-direction:column; gap:1rem}
h1{font-family:"Space Grotesk",sans-serif; font-size:1.45rem; font-weight:700; margin:0; text-wrap:balance}
.lede{color:var(--muted); margin:.3rem 0 0; max-width:68ch; font-size:.94rem}
.badge{display:inline-block; font-size:.74rem; color:var(--accent); border:1px solid var(--accent);
  border-radius:20px; padding:.08rem .55rem; margin-top:.5rem}
.tabs{display:flex; gap:.5rem; flex-wrap:wrap}
.tab{flex:1 1 170px; min-width:0; cursor:pointer; text-align:left; background:var(--surface);
  color:var(--fg); border:1px solid var(--border); border-radius:12px; padding:.65rem .8rem; font:inherit}
.tab b{display:block; font-family:"Space Grotesk",sans-serif; font-size:.95rem}
.tab span{display:block; font-size:.76rem; color:var(--muted); margin-top:.1rem; font-variant-numeric:tabular-nums}
.tab[aria-selected="true"]{border-color:var(--mode); background:var(--mode-soft)}
.tab:focus-visible{outline:2px solid var(--accent); outline-offset:2px}
.scen{display:flex; gap:.4rem; flex-wrap:wrap}
.scen button{cursor:pointer; font:inherit; font-size:.84rem; padding:.4rem .75rem; border-radius:20px;
  border:1px solid var(--border); background:var(--surface); color:var(--muted)}
.scen button[aria-pressed="true"]{background:var(--accent-soft); border-color:var(--accent); color:var(--fg)}
.stage{background:var(--surface); border:1px solid var(--border); border-radius:14px; padding:.6rem}
canvas{width:100%; height:auto; display:block; border-radius:10px}
.transport{display:flex; align-items:center; gap:.7rem; padding:.55rem .3rem 0; flex-wrap:wrap}
.transport input[type=range]{flex:1 1 220px; min-width:140px; accent-color:var(--mode)}
.clock{font-family:"Space Grotesk",sans-serif; font-variant-numeric:tabular-nums; font-size:.9rem; color:var(--muted)}
button.act{cursor:pointer; font:inherit; font-size:.84rem; padding:.35rem .7rem; border-radius:9px;
  border:1px solid var(--border); background:var(--surface-2); color:var(--fg)}
button.act:hover{border-color:var(--mode)}
.seg{display:inline-flex; border:1px solid var(--border); border-radius:9px; overflow:hidden}
.seg button{cursor:pointer; font:inherit; font-size:.8rem; padding:.35rem .6rem; border:0;
  background:var(--surface-2); color:var(--muted)}
.seg button[aria-pressed="true"]{background:var(--mode-soft); color:var(--fg)}
.panel{background:var(--surface); border:1px solid var(--border); border-radius:14px; padding:1rem}
.panel h2{font-family:"Space Grotesk",sans-serif; font-size:.8rem; letter-spacing:.07em;
  text-transform:uppercase; color:var(--muted); margin:0 0 .75rem}
.metrics{display:grid; grid-template-columns:repeat(auto-fit,minmax(112px,1fr)); gap:.55rem}
.m{background:var(--surface-2); border:1px solid var(--border); border-radius:10px; padding:.55rem .65rem}
.m .k{font-size:.71rem; color:var(--muted); display:block; line-height:1.3}
.m .v{font-family:"Space Grotesk",sans-serif; font-size:1.22rem; font-weight:600; font-variant-numeric:tabular-nums}
.m .u{font-size:.7rem; color:var(--faint); margin-left:.12rem}
.cmp{display:grid; grid-template-columns:repeat(auto-fit,minmax(215px,1fr)); gap:.7rem}
.cmp .c{border:1px solid var(--border); border-radius:11px; padding:.7rem .8rem; background:var(--surface-2)}
.cmp .c h3{font-family:"Space Grotesk",sans-serif; font-size:.88rem; margin:0 0 .45rem; display:flex; gap:.4rem; align-items:center}
.cmp .c[data-on="1"]{border-color:var(--mode); background:var(--mode-soft)}
.dot{width:9px;height:9px;border-radius:50%;flex:none}
dl{margin:0; display:grid; grid-template-columns:1fr auto; gap:.18rem .6rem; font-size:.81rem}
dt{color:var(--muted)} dd{margin:0; font-variant-numeric:tabular-nums; text-align:right}
.find p{margin:0 0 .6rem} .find p:last-child{margin:0}
.find .take{border-left:3px solid var(--accent); padding-left:.8rem}
footer{color:var(--faint); font-size:.78rem; text-align:center; max-width:70ch; margin:0 auto}
code{font-family:ui-monospace,monospace; font-size:.86em; background:var(--accent-soft); padding:.08em .35em; border-radius:4px}
</style>

<main>
  <header>
    <h1>Audio Pipeline Playground</h1>
    <p class="lede">Той самий пайплайн обробки треку — STT, жанр, ембедінг, індексація — прогнаний через чотири оркестратори. Нижче не симуляція: це відтворення реальних прогонів, подія за подією, з трейсів бенчмарку.</p>
    <span class="badge">реальні заміри · 24 треки · 3 прогони на сценарій · 2 ядра</span>
    <p class="lede" style="margin-top:.6rem"><b>Temporal</b> реалізований у репозиторії (workflow, activities, compose-профіль), але в цих замірах його немає: середовище, де вони робились, не має доступу до бінарника сервера. Рядок лишається порожнім, поки не буде запущено локально.</p>
  </header>

  <div class="scen" role="group" aria-label="Сценарій">
    <button data-s="balanced" aria-pressed="true">Збалансовано: 2 воркери / 2 слоти</button>
    <button data-s="oversub" aria-pressed="false">Воркерів більше, ніж слотів: 4 / 2</button>
    <button data-s="widened" aria-pressed="false">Слоти розширено: 4 / 4</button>
    <button data-s="kill" aria-pressed="false">Збій воркера</button>
    <button data-s="sparse" aria-pressed="false">Рідкі запити: 1 трек / 10 с</button>
  </div>

  <div class="tabs" role="tablist" aria-label="Транспорт">
    <button class="tab" role="tab" data-t="celery" aria-selected="true"><b>A · Celery + RabbitMQ</b><span id="s-celery"></span></button>
    <button class="tab" role="tab" data-t="log" aria-selected="false"><b>B · Лог з офсетами</b><span id="s-log"></span></button>
    <button class="tab" role="tab" data-t="faas" aria-selected="false"><b>C · Serverless</b><span id="s-faas"></span></button>
    <button class="tab" role="tab" data-t="dagster" aria-selected="false"><b>D · Dagster</b><span id="s-dagster"></span></button>
  </div>

  <div class="stage">
    <canvas id="cv"></canvas>
    <div class="transport">
      <button class="act" id="play">Пауза</button>
      <input type="range" id="scrub" min="0" max="1000" value="0" aria-label="Час прогону">
      <span class="clock" id="clock">0.0 / 0.0 с</span>
      <span class="seg" role="group" aria-label="Швидкість">
        <button data-sp="0.5" aria-pressed="false">×0.5</button>
        <button data-sp="1" aria-pressed="true">×1</button>
        <button data-sp="2" aria-pressed="false">×2</button>
      </span>
    </div>
  </div>

  <section class="panel">
    <h2>Під час прогону</h2>
    <div class="metrics">
      <div class="m"><span class="k">Час</span><span class="v" id="m-t">0<span class="u">с</span></span></div>
      <div class="m"><span class="k">У індексі</span><span class="v" id="m-idx">0</span></div>
      <div class="m"><span class="k">Чекають</span><span class="v" id="m-back">0</span></div>
      <div class="m"><span class="k">В обробці</span><span class="v" id="m-run">0</span></div>
      <div class="m"><span class="k">Слоти моделі</span><span class="v" id="m-model">0</span></div>
      <div class="m"><span class="k">Черга до моделі</span><span class="v" id="m-mq">0</span></div>
    </div>
  </section>

  <section class="panel">
    <h2>Виміряно на цьому прогоні</h2>
    <div class="cmp" id="cmp"></div>
  </section>

  <section class="panel find">
    <h2>Що показали цифри</h2>
    <div id="findings"></div>
  </section>

  <footer>Код, що це згенерував, лежить у репозиторії пет-проєкту: спільна бібліотека кроків, три транспорти, сервіс моделей на FastAPI з лімітом конкурентності, docker-compose і харнес бенчмарку. Інференс — справжні numpy-матмули по справжніх WAV, не sleep(). Прогони на 2 vCPU, тож абсолютні секунди малі, а різниця між транспортами в межах кількох відсотків: порівнювати варто співвідношення, не секунди.</footer>
</main>

<script>
const DATA = __DATA__;
(() => {
  "use strict";
  const MODES = {
    celery:{color:"#3c7a5a", soft:"#e3efe8", softDark:"#1f2c26", hold:"Черга · RabbitMQ", unit:"Воркери"},
    log:{color:"#2f6b9a", soft:"#e2edf6", softDark:"#1b2733", hold:"Лог · партиції", unit:"Консьюмери"},
    faas:{color:"#8a5bb0", soft:"#efe6f6", softDark:"#2a2033", hold:"Події", unit:"Інстанси"},
    dagster:{color:"#b06a1f", soft:"#f7ead9", softDark:"#332519", hold:"Черга ранів", unit:"Run workers"},
  };
  const NAMES = {celery:"Celery + RabbitMQ", log:"Лог з офсетами", faas:"Serverless", dagster:"Dagster"};
  const ORDER = ["celery", "log", "faas", "dagster"];
  const STEP_LABEL = {stt:"STT", genre:"Жанр", emb:"Вектор", idx:"Індекс"};
  const FINDINGS = {
    balanced:`<p>24 треки одразу, воркерів 2, слотів моделі 2 — скільки роботи, стільки й рук. Кожен сценарій прогнано тричі; у дужках діапазон.</p>
      <p class="take">Celery, лог і serverless дають 108–119 треків/хв, і їхні діапазони перекриваються — різниця між ними це шум. Dagster стабільно нижче (86–97) у всіх прогонах, тож його відставання реальне, а не випадкове.</p>`,
    oversub:`<p>Те саме навантаження, але воркерів 4 при тих самих 2 слотах моделі.</p>
      <p class="take">Пропускна здатність не зросла (116 → 119 /хв, у межах шуму), а оплачений час ресурсу подвоївся: 24.7 → 48.5 секунди. Рівно надлишок пішов у блокування — 23.1 с чекання моделі, корисна частка впала з 0.97 до 0.50.</p>`,
    widened:`<p>Воркерів 4 і слотів моделі теж 4 — вузьке місце ніби розширене.</p>
      <p class="take">І це нічого не дало: 119 → 114 /хв. Слоти впираються в ядра — два слоти вже вантажать обидва, третій і четвертий додають лише перемикання контексту. Справжнє вузьке місце тут CPU, а не налаштування черги. У першій версії цього звіту, з одним прогоном на конфігурацію, тут був «приріст з 92 до 114» — виявилось, що 92 було викидом.</p>`,
    kill: `<p>На 5-й секунді один воркер вбивається <code>SIGKILL</code> посеред задачі. Усі чотири дійшли до 24/24 у всіх трьох прогонах.</p>
      <p class="take">Celery втратив на цьому близько 0.7 с від своєї базової лінії: RabbitMQ перевидає неспідтверджене повідомлення одразу після розриву з'єднання. Той самий тест із Redis як брокером відновлювався 81 секунду — брокер важливіший за транспорт. Dagster відновлюється лише тому, що його черга в цьому репозиторії підтверджує роботу явно; його власна run queue за замовчуванням впалий run не перезапускає.</p>`,
    sparse:`<p>Один трек кожні 10 секунд — профіль, коли система здебільшого простоює. Один прогін: тут темп задає надходження, а не система.</p>
      <p class="take">Serverless заплатив <b id="f4"></b> ресурс-секунд проти <b id="f5"></b> в always-on, тобто вдвічі менше, ціною <b id="f6"></b> холодних стартів і повільнішого p95 (<b id="f7"></b> проти <b id="f8"></b>).</p>`,
  };

  let scen = "balanced", tr = "celery", t = 0, playing = true, speed = 1, lastFrame = performance.now();
  const $ = id => document.getElementById(id);
  const run = () => DATA.scenarios[scen][tr];

  function prep(r){
    if(r._p) return r._p;
    const model = [];
    for(const e of r.events){
      if(r.kinds[e[1]] === "model"){
        const wait = e[5] || 0, comp = e[6] || 0;
        model.push({busyFrom: e[0]-comp, busyTo: e[0], waitFrom: e[0]-comp-wait});
      }
    }
    r._p = {model, end: r.events.length ? r.events[r.events.length-1][0] : 1};
    return r._p;
  }

  function stateAt(r, time){
    const S = {msgs:new Map(), rows:[], rowOf:new Map(), dead:new Set(),
               indexed:0, retries:0, colds:0, killedAt:null, rebal:0};
    const maxRows = Math.max(r.workers || 1, 1);
    for(let i=0;i<maxRows;i++) S.rows.push({name:null, last:-1e9});
    const pick = (name, time) => {
      if(S.rowOf.has(name)) return S.rowOf.get(name);
      let best = 0, bestT = Infinity;
      for(let i=0;i<S.rows.length;i++){
        if(S.rows[i].name === null){ best = i; bestT = -Infinity; break; }
        if(S.rows[i].last < bestT){ bestT = S.rows[i].last; best = i; }
      }
      const old = S.rows[best].name;
      if(old !== null) S.rowOf.delete(old);
      S.rows[best] = {name, last:time};
      S.rowOf.set(name, best);
      return best;
    };
    for(const e of r.events){
      if(e[0] > time) break;
      const kind = r.kinds[e[1]], track = e[2], step = e[3] >= 0 ? r.steps[e[3]] : null;
      const wname = e[4] >= 0 ? r.worker_names[e[4]] : null;
      const key = track + ":" + step;
      if(kind === "enqueued"){
        if(!S.msgs.has(key)) S.msgs.set(key, {track, step, place:"hold", worker:null, flash:0});
      } else if(kind === "start"){
        const row = pick(wname, e[0]);
        S.rows[row].last = e[0];
        const m = S.msgs.get(key) || {track, step, flash:0};
        m.place = "worker"; m.worker = row; m.wname = wname;
        S.msgs.set(key, m);
      } else if(kind === "done"){
        S.msgs.delete(key);
        if(wname && S.rowOf.has(wname)) S.rows[S.rowOf.get(wname)].last = e[0];
      } else if(kind === "indexed"){
        S.indexed++;
      } else if(kind === "cold_start"){
        S.colds++;
        const row = pick(wname, e[0]);
        S.rows[row].cold = e[0];
      } else if(kind === "killed"){
        S.killedAt = e[0];
        for(const [n,i] of S.rowOf) if(n === wname || wname.includes(String(i))) S.dead.add(i);
        if(!S.dead.size) S.dead.add(0);
      } else if(kind === "retry"){ S.retries++; }
      else if(kind === "rebalance"){ S.rebal++; }
    }
    if(S.killedAt !== null && time - S.killedAt > 6) S.dead.clear();
    const p = prep(r);
    S.modelBusy = p.model.filter(w => time >= w.busyFrom && time < w.busyTo).length;
    S.modelWait = p.model.filter(w => time >= w.waitFrom && time < w.busyFrom).length;
    S.back = 0; S.running = 0;
    for(const m of S.msgs.values()) (m.place === "worker" ? S.running++ : S.back++);
    return S;
  }

  // ---------- canvas ----------
  const cv = $("cv"), ctx = cv.getContext("2d");
  let W = 900, H = 450, C = {};
  const N = {};
  function resize(){
    const rect = cv.parentElement.getBoundingClientRect();
    W = Math.max(320, rect.width - 20);
    H = Math.max(320, Math.min(470, W * 0.50));
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    cv.width = W*dpr; cv.height = H*dpr; cv.style.height = H+"px";
    ctx.setTransform(dpr,0,0,dpr,0,0);
    N.src   = {x:W*0.055, y:H*0.47};
    N.hold  = {x:W*0.115, y:H*0.085, w:W*0.185, h:H*0.76};
    N.units = {x:W*0.375, y:H*0.085, w:W*0.215, h:H*0.76};
    N.model = {x:W*0.665, y:H*0.085, w:W*0.28, h:H*0.355};
    N.index = {x:W*0.665, y:H*0.515, w:W*0.28, h:H*0.33};
  }
  function tokens(){
    const s = getComputedStyle(document.documentElement), g = n => s.getPropertyValue(n).trim();
    C = {fg:g("--fg"), muted:g("--muted"), faint:g("--faint"), border:g("--border"),
         surface:g("--surface"), surface2:g("--surface-2"), accent:g("--accent"),
         warn:g("--warn"), bad:g("--bad"), mode:MODES[tr].color};
  }
  function rr(x,y,w,h,r){ ctx.beginPath(); const q=Math.min(r,w/2,h/2);
    ctx.moveTo(x+q,y); ctx.arcTo(x+w,y,x+w,y+h,q); ctx.arcTo(x+w,y+h,x,y+h,q);
    ctx.arcTo(x,y+h,x,y,q); ctx.arcTo(x,y,x+w,y,q); ctx.closePath(); }
  function txt(s,x,y,size,color,align){ ctx.font = size+'px "Inter",system-ui,sans-serif';
    ctx.fillStyle = color; ctx.textAlign = align||"left"; ctx.textBaseline="middle"; ctx.fillText(s,x,y); }

  const pos = new Map();   // key -> {x,y}
  function unitBox(i, n){ const b = N.units, gap = Math.min(10,b.h*0.03),
    h = (b.h - gap*(n-1))/n; return {x:b.x, y:b.y+i*(h+gap), w:b.w, h}; }

  function draw(S, r, dt){
    tokens();
    const fs = Math.max(9.5, Math.min(12, W/80));
    ctx.clearRect(0,0,W,H);
    const s = N.src;
    ctx.fillStyle = C.surface2; ctx.strokeStyle = C.border; ctx.lineWidth = 1;
    rr(s.x-26,s.y-30,52,60,10); ctx.fill(); ctx.stroke();
    txt("Upload", s.x, s.y-9, fs, C.fg, "center");
    txt(r.metrics.tracks + " трек.", s.x, s.y+9, fs-1, C.muted, "center");

    // backlog
    const b = N.hold;
    ctx.fillStyle = C.surface2; ctx.strokeStyle = C.border; rr(b.x,b.y,b.w,b.h,11); ctx.fill(); ctx.stroke();
    txt(MODES[tr].hold, b.x+b.w/2, b.y-12, fs, C.muted, "center");
    txt(S.back + " чекає", b.x+b.w/2, b.y+b.h-14, fs, S.back>8?C.warn:C.faint, "center");
    if(tr === "log"){
      const n = Math.max(1, r.workers), gap = Math.min(8,b.h*0.025), lh = (b.h-gap*(n-1))/n;
      for(let i=0;i<n;i++){ ctx.strokeStyle = C.border;
        rr(b.x+4, b.y+i*(lh+gap)+2, b.w-8, lh-4, 7); ctx.stroke();
        txt("p"+i, b.x+8, b.y+i*(lh+gap)+lh-10, fs-2, C.faint, "left"); }
    }

    // units
    const n = Math.max(1, r.workers);
    txt(MODES[tr].unit, N.units.x + N.units.w/2, N.units.y-12, fs, C.muted, "center");
    for(let i=0;i<n;i++){
      const box = unitBox(i,n), row = S.rows[i] || {};
      const dead = S.dead.has(i);
      const empty = row.name === null;
      const busy = [...S.msgs.values()].find(m => m.place==="worker" && m.worker===i);
      ctx.save(); ctx.globalAlpha = empty ? .32 : 1;
      ctx.fillStyle = C.surface; ctx.strokeStyle = dead ? C.bad : (busy ? C.mode : C.border);
      ctx.lineWidth = busy ? 1.8 : 1;
      if(empty) ctx.setLineDash([4,4]);
      rr(box.x,box.y,box.w,box.h,9); ctx.fill(); ctx.stroke(); ctx.restore();
      const cy = box.y + box.h/2;
      let label = empty ? "—" : (row.name || "");
      let color = C.muted;
      if(dead){ label = (row.name||"") + " · впав"; color = C.bad; }
      else if(busy){ label = (row.name||"") + " · " + (STEP_LABEL[busy.step]||busy.step); color = C.fg; }
      txt(label, box.x+11, cy, fs, color, "left");
      if(busy && busy.step !== "idx"){
        ctx.save(); ctx.strokeStyle = C.mode; ctx.globalAlpha = .3; ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(box.x+box.w, cy); ctx.lineTo(N.model.x, N.model.y+N.model.h/2); ctx.stroke(); ctx.restore();
      }
    }

    // model service
    const m = N.model;
    ctx.fillStyle = C.surface; ctx.strokeStyle = C.border; rr(m.x,m.y,m.w,m.h,11); ctx.fill(); ctx.stroke();
    txt("Сервіс моделей", m.x+12, m.y+18, fs, C.fg, "left");
    txt("STT · жанр · ембедінг", m.x+12, m.y+34, fs-1.5, C.muted, "left");
    const slots = r.slots || 2, cw = (m.w-24)/slots, cy2 = m.y+m.h-32;
    for(let i=0;i<slots;i++){
      const on = i < S.modelBusy;
      ctx.fillStyle = on ? C.mode : "transparent"; ctx.strokeStyle = on ? C.mode : C.border;
      rr(m.x+12+i*cw+2, cy2, cw-6, 16, 5); if(on) ctx.fill(); ctx.stroke();
    }
    txt(S.modelBusy+"/"+slots+" зайнято" + (S.modelWait ? " · черга "+S.modelWait : ""),
        m.x+12, m.y+m.h-9, fs-1.5, S.modelWait ? C.warn : C.faint, "left");

    // index
    const ix = N.index;
    ctx.fillStyle = C.surface; ctx.strokeStyle = C.border; rr(ix.x,ix.y,ix.w,ix.h,11); ctx.fill(); ctx.stroke();
    txt("Індекс", ix.x+12, ix.y+18, fs, C.fg, "left");
    txt("треків записано", ix.x+12, ix.y+ix.h-14, fs-1.5, C.muted, "left");
    ctx.font = '600 '+Math.min(26,W/32)+'px "Space Grotesk",system-ui,sans-serif';
    ctx.fillStyle = C.mode; ctx.textAlign = "right"; ctx.textBaseline = "alphabetic";
    ctx.fillText(String(S.indexed), ix.x+ix.w-12, ix.y+ix.h-14);

    // loop back
    ctx.save(); ctx.strokeStyle = C.border; ctx.setLineDash([5,5]);
    ctx.beginPath();
    ctx.moveTo(N.units.x+N.units.w*0.5, N.units.y+N.units.h+5);
    ctx.bezierCurveTo(N.units.x, N.units.y+N.units.h+22, N.hold.x, N.units.y+N.units.h+22,
                      N.hold.x+N.hold.w*0.5, N.hold.y+N.hold.h+5);
    ctx.stroke(); ctx.restore();
    txt("наступний крок того самого треку", (N.hold.x+N.units.x+N.units.w)/2,
        N.units.y+N.units.h+34, fs-1.5, C.faint, "center");

    // particles
    const seen = new Set(); let qi = 0;
    for(const [key,msg] of S.msgs){
      let tx, ty;
      if(msg.place === "worker"){
        const box = unitBox(msg.worker, n); tx = box.x + box.w*0.74; ty = box.y + box.h/2;
      } else {
        const cols = 3, cell = Math.min(20, N.hold.w/3.4);
        const c = qi % cols, rw = Math.floor(qi/cols); qi++;
        tx = N.hold.x + 14 + c*cell; ty = N.hold.y + 16 + Math.min(rw,9)*cell*0.78;
      }
      let p = pos.get(key);
      if(!p){ p = {x:N.src.x, y:N.src.y}; pos.set(key,p); }
      const k = Math.min(1, dt*8);
      p.x += (tx-p.x)*k; p.y += (ty-p.y)*k;
      seen.add(key);
      const rad = Math.max(3, Math.min(5, W/190));
      ctx.fillStyle = msg.step === "idx" ? C.accent : C.mode;
      ctx.beginPath(); ctx.arc(p.x, p.y, rad, 0, 6.2832); ctx.fill();
    }
    for(const key of pos.keys()) if(!seen.has(key)) pos.delete(key);
  }

  // ---------- ui ----------
  function paintChrome(){
    const cfg = MODES[tr];
    const dark = matchMedia("(prefers-color-scheme: dark)").matches && document.documentElement.dataset.theme !== "light";
    document.documentElement.style.setProperty("--mode", cfg.color);
    document.documentElement.style.setProperty("--mode-soft",
      (document.documentElement.dataset.theme === "dark" || dark) ? cfg.softDark : cfg.soft);
    for(const el of document.querySelectorAll(".tab")) el.setAttribute("aria-selected", String(el.dataset.t === tr));
    for(const el of document.querySelectorAll(".scen button")) el.setAttribute("aria-pressed", String(el.dataset.s === scen));
    for(const key of ORDER){
      const r = DATA.scenarios[scen][key];
      const el = $("s-"+key);
      if(!el) continue;
      if(!r){ el.textContent = "—"; continue; }
      const sp = (r.spread||{}).throughput_per_min;
      el.textContent = sp && sp[0] !== sp[1]
        ? `${r.metrics.throughput_per_min} /хв (${sp[0]}–${sp[1]}) · ${r.runs} прогони`
        : `${r.metrics.throughput_per_min} /хв · ${r.runs} прогін`;
    }
    const box = $("cmp"); box.innerHTML = "";
    for(const key of ORDER){
      const r = DATA.scenarios[scen][key]; if(!r) continue;
      const m = r.metrics;
      const c = document.createElement("div"); c.className = "c"; c.dataset.on = key === tr ? "1" : "0";
      const h = document.createElement("h3");
      const d = document.createElement("span"); d.className = "dot"; d.style.background = MODES[key].color;
      h.append(d, document.createTextNode(NAMES[key])); c.append(h);
      const dl = document.createElement("dl");
      const sp = r.spread || {};
      const rng = (k, unit) => sp[k] && sp[k][0] !== sp[k][1]
        ? ` (${sp[k][0]}–${sp[k][1]})` : "";
      const rows = [
        ["Прогонів", r.runs || 1],
        ["Повний прогін", r.wall + " с" + rng("wall_s")],
        ["Пропускна здатність", m.throughput_per_min + " /хв" + rng("throughput_per_min")],
        ["p50 / p95", m.p50_s + " / " + m.p95_s + " с" + rng("p95_s")],
        ["Оплачено ресурсу", m.paid_s + " с"],
        ["З них у простої", m.idle_s + " с"],
        ["З них у блокуванні", m.blocked_s + " с"],
        ["Корисна частка", m.efficiency],
        ["Холодні старти", m.cold_starts],
        ["Ретраї", m.retries],
        ["Оброблено", m.indexed + "/" + m.tracks],
      ];
      for(const [k,v] of rows){ const dt_=document.createElement("dt"); dt_.textContent=k;
        const dd=document.createElement("dd"); dd.textContent=v; dl.append(dt_,dd); }
      c.append(dl); box.append(c);
    }
    $("findings").innerHTML = FINDINGS[scen];
    const S = DATA.scenarios[scen];
    if(false && S.celery){
      const lo = Math.min(...ORDER.filter(k=>S[k]).map(k=>S[k].metrics.throughput_per_min));
      const hi = Math.max(...ORDER.filter(k=>S[k]).map(k=>S[k].metrics.throughput_per_min));
      if($("f1")) $("f1").textContent = `${lo}–${hi} треків/хв`;
    }
    if(scen === "oversub" && S.celery){
      if($("f2")) $("f2").textContent = `${S.celery.metrics.blocked_s} с`;
      if($("f3")) $("f3").textContent = `${S.celery.metrics.paid_s} с`;
    }
    if(scen === "widened" && S.celery && $("f9")) $("f9").textContent = S.celery.metrics.throughput_per_min;
    if(scen === "sparse" && S.faas){
      if($("f4")) $("f4").textContent = S.faas.metrics.paid_s;
      if($("f5")) $("f5").textContent = S.celery.metrics.paid_s;
      if($("f6")) $("f6").textContent = S.faas.metrics.cold_starts;
      if($("f7")) $("f7").textContent = S.faas.metrics.p95_s + " с";
      if($("f8")) $("f8").textContent = S.celery.metrics.p95_s + " с";
    }
  }

  for(const el of document.querySelectorAll(".tab"))
    el.addEventListener("click", () => { tr = el.dataset.t; pos.clear(); paintChrome(); });
  for(const el of document.querySelectorAll(".scen button"))
    el.addEventListener("click", () => { scen = el.dataset.s; t = 0; pos.clear(); paintChrome(); });
  $("play").addEventListener("click", e => { playing = !playing; e.target.textContent = playing ? "Пауза" : "Грати"; });
  $("scrub").addEventListener("input", e => { t = (+e.target.value/1000) * total(); playing = false; $("play").textContent = "Грати"; });
  for(const el of document.querySelectorAll(".seg button"))
    el.addEventListener("click", () => { speed = +el.dataset.sp;
      for(const o of document.querySelectorAll(".seg button")) o.setAttribute("aria-pressed", String(o===el)); });
  window.addEventListener("resize", resize);
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", paintChrome);

  function total(){ const r = run(); return Math.max(r.wall || 1, prep(r).end) + 0.6; }

  resize(); paintChrome();
  function frame(now){
    const dt = Math.min(0.05, (now - lastFrame)/1000); lastFrame = now;
    const r = run(), T = total();
    if(playing){ t += dt*speed; if(t > T){ t = 0; pos.clear(); } }
    const S = stateAt(r, t);
    draw(S, r, dt);
    $("scrub").value = Math.round(t/T*1000);
    $("clock").textContent = t.toFixed(1) + " / " + T.toFixed(1) + " с";
    $("m-t").innerHTML = t.toFixed(1) + '<span class="u">с</span>';
    $("m-idx").textContent = S.indexed;
    $("m-back").textContent = S.back;
    $("m-run").textContent = S.running;
    $("m-model").textContent = S.modelBusy + "/" + (r.slots||2);
    $("m-mq").textContent = S.modelWait;
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
})();
</script>
"""

page = HTML.replace("__DATA__", json.dumps(DATA, separators=(",", ":")))

# the artifact host wraps the fragment itself; the repo copy has to stand alone,
# or a browser opening it from disk falls back to quirks mode
STANDALONE = ('<!doctype html>\n<html lang="uk">\n<head>\n<meta charset="utf-8">\n'
              '<meta name="viewport" content="width=device-width, initial-scale=1, '
              'viewport-fit=cover">\n{head}\n</head>\n<body>\n{body}\n</body>\n</html>\n')


def standalone(fragment: str) -> str:
    cut = fragment.index("<main>")
    return STANDALONE.format(head=fragment[:cut].strip(), body=fragment[cut:].strip())


OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(standalone(page))
if PUBLISH.parent.exists():
    PUBLISH.write_text(page)
print(f"wrote {OUT} ({OUT.stat().st_size/1024:.0f} KB) and {PUBLISH}")
