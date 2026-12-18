/* Data-flow engine: draws a clickable flow diagram from window.FLOW.
 *
 * A page sets window.FLOW = {
 *   title: 'Як працюють <b>Forms</b> і <b>Views</b>',   // HTML
 *   subtitle: 'Шлях даних …',
 *   back: {href: '../../04_forms_and_validation/django_forms_full/', text: '← до розділу'},  // optional
 *   board: {w: 1080, h: 1400},
 *   scenes: [{id: 'get', label: '① GET — показати форму', color: '#2f6df0',
 *             seq: ['browser', 'view', …], edges: ['e1', …]}, …],   // 'all' is added automatically
 *   nodes: [{id, x, y, w, h, cat, ic, title, sub, shape: 'diamond'?,
 *            d: {tag, lead, code: [[…tokens]], note, danger: true?, src: 'notes_app/views.py · note_create'}}],
 *   edges: [{id, from, to, t: 'req'|'success'|'error'|'resp'|'neutral', kind, …}],
 *   labels: [{x, y, text, t, rot?, edges: ['e4']}],
 *   intro: {heading, hint, legend: [{t, dash?, text}], example: {title, html}},
 * }
 *
 * Edge kinds (box sides of `from` → `to`):
 *   v      bottom → top          vUp   top → bottom
 *   hR     right → left          hL    left → right
 *   retL / retR  out of the left / right side, along the channel x = ch, up to y = chTop,
 *                then across to x = entry and down/up into the target box (return arrows)
 *   poly   explicit points: pts: [[x, y], …] (first and last are used as given)
 *   curve  free bezier from (fx, fy) to (tx, ty) with control points c1, c2: [[x, y], [x, y]]
 */
(function () {
  'use strict';
  const F = window.FLOW;
  const RAW = {req: '#2f6df0', success: '#1aa05a', error: '#e0533d', resp: '#8a5cf0', neutral: '#9aa3b4'};
  const LBL = {req: 'el-req', success: 'el-ok', error: 'el-err', resp: 'el-resp', neutral: 'el-neutral'};
  const TAGS = {
    client: ['#f08a45', '#fff2e7'], mw: ['#7a8aa3', '#eef1f7'], url: ['#9b6ef0', '#f2ecfe'],
    view: ['#4b86f0', '#e9f1ff'], get: ['#2693ad', '#e2f7fb'], form: ['#1f9457', '#e6f8ee'],
    decision: ['#c98e1c', '#fff6df'], safe: ['#13937a', '#e0f6f0'], service: ['#6157d6', '#ecebfe'],
    orm: ['#bb8836', '#fbf0df'], db: ['#b8930f', '#fdf2d2'], err: ['#cf4631', '#fdeae8'],
    resp: ['#7a52d8', '#f3ecfd'], cache: ['#2f7fc4', '#e8f4fd'], queue: ['#b83a7d', '#fde8f3'],
    ext: ['#5a9a26', '#eef7e4'], ws: ['#188787', '#e4f5f5'], neutral: ['#5d6679', '#f6f7fa'],
  };
  const W = F.board.w, H = F.board.h;
  const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

  /* ---------- page skeleton ---------- */
  document.title = F.pageTitle || F.title.replace(/<[^>]+>/g, '');
  document.body.innerHTML = `
<header>
  <div class="brand"><h1>${F.title}</h1><p>${F.subtitle || ''}</p></div>
  ${F.back ? `<a class="backlink" href="${F.back.href}">${F.back.text}</a>` : ''}
  <div class="scenes" id="scenes"></div>
</header>
<main>
  <div id="stagewrap">
    <div id="stage"><div id="board">
      <svg id="wires" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><defs></defs></svg>
    </div></div>
    <div class="scrolltip" id="scrolltip">${F.scrollHint || '↕ прокрути, щоб побачити весь потік'}</div>
  </div>
  <aside id="panel">
    <div id="steps">
      <button class="stepbtn" id="prev" aria-label="назад">‹</button>
      <div class="lbl"><b id="stepcount"></b><span id="stepname"></span></div>
      <button class="stepbtn" id="next" aria-label="далі">›</button>
    </div>
    <div id="pbody"></div>
  </aside>
</main>`;

  const board = document.getElementById('board');
  board.style.width = W + 'px';
  board.style.height = H + 'px';
  const svg = document.getElementById('wires');
  const defs = svg.querySelector('defs');
  const byId = {};
  F.nodes.forEach(n => { byId[n.id] = n; });

  /* ---------- scenes ---------- */
  const SCEN = {all: {nodes: F.nodes.map(n => n.id), edges: F.edges.map(e => e.id), seq: null}};
  const scenesEl = document.getElementById('scenes');
  const allLabel = F.allLabel || '🔭 Уся схема';
  scenesEl.insertAdjacentHTML('beforeend', `<button class="scene-btn" data-s="all" data-c="#2b3346">${allLabel}</button>`);
  (F.scenes || []).forEach(s => {
    SCEN[s.id] = {seq: s.seq, nodes: s.seq, edges: s.edges};
    scenesEl.insertAdjacentHTML('beforeend', `<button class="scene-btn" data-s="${s.id}" data-c="${s.color || '#2f6df0'}">${s.label}</button>`);
  });

  /* ---------- arrows ---------- */
  Object.entries(RAW).forEach(([k, c]) => {
    const m = document.createElementNS('http://www.w3.org/2000/svg', 'marker');
    m.setAttribute('id', 'arw-' + k);
    m.setAttribute('viewBox', '0 0 10 10'); m.setAttribute('refX', '8'); m.setAttribute('refY', '5');
    m.setAttribute('markerWidth', '7'); m.setAttribute('markerHeight', '7');
    m.setAttribute('orient', 'auto-start-reverse');
    const p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    p.setAttribute('d', 'M0,0 L10,5 L0,10 z'); p.setAttribute('fill', c);
    m.appendChild(p); defs.appendChild(m);
  });

  const box = n => ({l: n.x - n.w / 2, r: n.x + n.w / 2, t: n.y - n.h / 2, b: n.y + n.h / 2, cx: n.x, cy: n.y});
  const curveV = (x1, y1, x2, y2) => `M ${x1} ${y1} C ${x1} ${(y1 + y2) / 2} ${x2} ${(y1 + y2) / 2} ${x2} ${y2}`;
  const curveH = (x1, y1, x2, y2) => `M ${x1} ${y1} C ${(x1 + x2) / 2} ${y1} ${(x1 + x2) / 2} ${y2} ${x2} ${y2}`;
  const unit = (dx, dy) => { const m = Math.hypot(dx, dy) || 1; return [dx / m, dy / m]; };
  function rpoly(pts, r) {
    let d = `M ${pts[0][0]} ${pts[0][1]}`;
    for (let i = 1; i < pts.length - 1; i++) {
      const [x, y] = pts[i], [px, py] = pts[i - 1], [nx, ny] = pts[i + 1];
      const v1 = unit(px - x, py - y), v2 = unit(nx - x, ny - y);
      d += ` L ${x + v1[0] * r} ${y + v1[1] * r} Q ${x} ${y} ${x + v2[0] * r} ${y + v2[1] * r}`;
    }
    const z = pts[pts.length - 1];
    return d + ` L ${z[0]} ${z[1]}`;
  }
  function edgePath(e) {
    const a = box(byId[e.from]), b = box(byId[e.to]);
    switch (e.kind || 'v') {
      case 'v': return curveV(e.fx ?? a.cx, a.b, e.tx ?? b.cx, b.t);
      case 'vUp': return curveV(e.fx ?? a.cx, a.t, e.tx ?? b.cx, b.b);
      case 'hL': return curveH(a.l, e.fy ?? a.cy, b.r, e.ty ?? b.cy);
      case 'hR': return curveH(a.r, e.fy ?? a.cy, b.l, e.ty ?? b.cy);
      case 'retL':
      case 'retR': {
        const sx = e.kind === 'retL' ? a.l : a.r;
        const entry = e.entry ?? b.cx;
        // the channel runs below the target → enter through its bottom; above it → through its top
        const into = e.chTop >= b.cy ? b.b : b.t;
        return rpoly([[sx, e.fy ?? a.cy], [e.ch, e.fy ?? a.cy], [e.ch, e.chTop], [entry, e.chTop], [entry, into]], 16);
      }
      case 'poly': return rpoly(e.pts, 16);
      case 'curve': return `M ${e.f[0]} ${e.f[1]} C ${e.c1[0]} ${e.c1[1]} ${e.c2[0]} ${e.c2[1]} ${e.t2[0]} ${e.t2[1]}`;
      default: throw new Error('unknown edge kind ' + e.kind + ' in ' + e.id);
    }
  }
  const edgeEls = {};
  F.edges.forEach(e => {
    if (!byId[e.from] || !byId[e.to]) throw new Error('edge ' + e.id + ': unknown node');
    const p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    p.setAttribute('d', edgePath(e));
    p.setAttribute('class', 'edge' + (e.t === 'resp' || e.dash ? ' dash' : ''));
    p.setAttribute('stroke', RAW[e.t] || RAW.neutral);
    p.setAttribute('marker-end', 'url(#arw-' + (RAW[e.t] ? e.t : 'neutral') + ')');
    svg.appendChild(p); edgeEls[e.id] = p;
  });

  /* ---------- nodes ---------- */
  const nodeEls = {};
  F.nodes.forEach(n => {
    const el = document.createElement('div');
    el.className = 'node c-' + n.cat + (n.shape === 'diamond' ? ' diamond' : '');
    el.style.left = n.x + 'px'; el.style.top = n.y + 'px';
    el.style.width = n.w + 'px'; el.style.height = n.h + 'px';
    el.tabIndex = 0;
    el.innerHTML = `<div class="nt"><span class="ic">${n.ic || ''}</span>${n.title}</div>` + (n.sub ? `<div class="ns">${n.sub}</div>` : '');
    el.addEventListener('click', () => onNodeClick(n.id));
    el.addEventListener('keydown', ev => { if (ev.key === 'Enter' || ev.key === ' ') { onNodeClick(n.id); ev.preventDefault(); } });
    board.appendChild(el); nodeEls[n.id] = el;
  });

  const labelEls = [];
  (F.labels || []).forEach(L => {
    const el = document.createElement('div');
    el.className = 'elabel ' + (LBL[L.t] || L.cls || 'el-neutral') + (L.rot ? ' rot' : '');
    el.style.left = L.x + 'px'; el.style.top = L.y + 'px';
    el.textContent = L.text; board.appendChild(el);
    labelEls.push({el, edges: L.edges || []});
  });

  /* ---------- panel ---------- */
  const CLS = new Set(['', 'k', 's', 'c', 'f']);
  function codeHTML(lines) {
    return lines.map(line => {
      if (typeof line === 'string') return esc(line);
      const tokens = (line.length === 2 && typeof line[0] === 'string' && typeof line[1] === 'string' && CLS.has(line[0])) ? [line] : line;
      return tokens.map(tok => Array.isArray(tok) ? `<span class="${tok[0]}">${esc(tok[1])}</span>` : esc(tok)).join('');
    }).join('\n');
  }
  function showDetail(id) {
    const n = byId[id], d = n.d || {};
    const [tc, tb] = TAGS[n.cat] || TAGS.neutral;
    const pbody = document.getElementById('pbody');
    pbody.innerHTML = `
      <span class="ptag" style="background:${tb};color:${tc}">${d.tag || ''}</span>
      <h2>${n.ic || ''} ${n.title}</h2>
      <p class="lead">${d.lead || ''}</p>
      ${d.code ? `<pre>${codeHTML(d.code)}</pre>` : ''}
      ${d.note ? `<div class="note${d.danger ? ' danger' : ''}">💡 ${d.note}</div>` : ''}
      ${d.src ? `<div class="src">📄 ${d.src}</div>` : ''}`;
    pbody.scrollTop = 0;
  }
  const I = F.intro || {};
  const INTRO = `
    <div class="intro">
      <span class="ptag" style="background:#e9f1ff;color:#2f6df0">${I.tag || 'Інтерактивна схема'}</span>
      <h2>${I.heading || ''}</h2>
      <p class="hint">${I.hint || 'Натисни на <b>будь-який кольоровий блок</b>, щоб дізнатись, що там відбувається.<br><br>Або обери <b>сценарій угорі</b> й крокуй кнопками <b>‹ ›</b>.'}</p>
      <div class="legend">${(I.legend || []).map(r => `<div class="row"><span class="swatch${r.dash ? ' dash' : ''}" style="border-color:${RAW[r.t] || r.color}"></span> ${r.text}</div>`).join('')}</div>
      ${I.example ? `<div class="ex"><h3>📝 ${I.example.title}</h3>${I.example.html}</div>` : ''}
    </div>`;

  /* ---------- state ---------- */
  let scene = 'all', step = -1, selected = null;
  const KEY = 'flow:' + (F.id || location.pathname);
  function renderPanel() { if (selected) showDetail(selected); else document.getElementById('pbody').innerHTML = INTRO; }
  function applyScene() {
    const sc = SCEN[scene], nodeSet = new Set(sc.nodes), edgeSet = new Set(sc.edges), dimming = scene !== 'all';
    F.nodes.forEach(n => { const el = nodeEls[n.id]; el.classList.toggle('dim', dimming && !nodeSet.has(n.id)); el.classList.remove('current'); });
    F.edges.forEach(e => { const el = edgeEls[e.id], inSet = edgeSet.has(e.id); el.classList.toggle('dim', dimming && !inSet); el.classList.toggle('active', dimming && inSet); });
    labelEls.forEach(L => { L.el.classList.toggle('dim', dimming && !L.edges.some(id => edgeSet.has(id))); });
    F.nodes.forEach(n => nodeEls[n.id].classList.toggle('sel', n.id === selected));
    document.querySelectorAll('.scene-btn').forEach(b => {
      const on = b.dataset.s === scene;
      b.classList.toggle('on', on);
      b.style.background = on ? b.dataset.c : '';
    });
  }
  function updateSteps() {
    const bar = document.getElementById('steps');
    if (scene === 'all') { bar.classList.remove('show'); return; }
    bar.classList.add('show');
    const seq = SCEN[scene].seq;
    document.getElementById('stepcount').textContent = `${F.stepWord || 'Крок'} ${step + 1} / ${seq.length}`;
    document.getElementById('stepname').innerHTML = byId[seq[step]].title;
    document.getElementById('prev').disabled = step <= 0;
    document.getElementById('next').disabled = step >= seq.length - 1;
    F.nodes.forEach(n => nodeEls[n.id].classList.remove('current'));
    nodeEls[seq[step]].classList.add('current');
  }
  function gotoStep(i) {
    const seq = SCEN[scene].seq;
    step = Math.max(0, Math.min(seq.length - 1, i));
    selected = seq[step];
    applyScene(); updateSteps(); renderPanel(); scrollToNode(selected); save();
  }
  function onNodeClick(id) {
    selected = id;
    if (scene !== 'all' && SCEN[scene].seq.includes(id)) { step = SCEN[scene].seq.indexOf(id); updateSteps(); }
    applyScene(); renderPanel(); scrollToNode(id); save();
  }
  function setScene(s) {
    scene = s;
    if (s === 'all') step = -1; else { step = 0; selected = SCEN[s].seq[0]; }
    applyScene(); updateSteps(); renderPanel();
    if (s !== 'all') scrollToNode(SCEN[s].seq[0]);
    save();
  }

  /* ---------- scale & scroll ---------- */
  const wrap = document.getElementById('stagewrap'), stage = document.getElementById('stage');
  let scale = 1;
  function fit() {
    const avail = wrap.clientWidth - 36;
    if (avail <= 40) return;
    const s = Math.max(0.25, Math.min(1, avail / W));
    if (Math.abs(s - scale) < 0.002 && stage.style.height) return;
    scale = s;
    board.style.transform = `translateX(-50%) scale(${scale})`;
    stage.style.height = (H * scale + 24) + 'px';
  }
  function scrollToNode(id) {
    const n = byId[id];
    wrap.scrollTo({top: Math.max(0, n.y * scale - wrap.clientHeight / 2 + 30), behavior: 'smooth'});
  }
  window.addEventListener('resize', fit);
  if (window.ResizeObserver) {
    let busy = false;
    new ResizeObserver(() => { if (busy) return; busy = true; requestAnimationFrame(() => { busy = false; fit(); }); }).observe(wrap);
  }
  window.addEventListener('load', fit);

  function save() { try { localStorage.setItem(KEY, JSON.stringify({scene, step, selected})); } catch (e) { /* private mode */ } }
  function load() {
    try {
      const s = JSON.parse(localStorage.getItem(KEY) || 'null');
      if (s && SCEN[s.scene] && (!s.selected || byId[s.selected])) { scene = s.scene; step = s.step; selected = s.selected; }
    } catch (e) { /* ignore */ }
  }

  scenesEl.addEventListener('click', e => { const b = e.target.closest('.scene-btn'); if (b) setScene(b.dataset.s); });
  document.getElementById('prev').addEventListener('click', () => gotoStep(step - 1));
  document.getElementById('next').addEventListener('click', () => gotoStep(step + 1));
  document.addEventListener('keydown', e => {
    if (scene === 'all') return;
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') { gotoStep(step + 1); e.preventDefault(); }
    if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') { gotoStep(step - 1); e.preventDefault(); }
  });
  let hinted = false;
  wrap.addEventListener('scroll', () => { if (!hinted) { hinted = true; document.getElementById('scrolltip').style.opacity = '0'; } }, {once: true});
  if (H > 900) setTimeout(() => { const t = document.getElementById('scrolltip'); t.style.opacity = '.92'; setTimeout(() => { if (!hinted) t.style.opacity = '0'; }, 3200); }, 900);

  load();
  requestAnimationFrame(fit);
  setTimeout(fit, 120);
  applyScene(); updateSteps(); renderPanel();
  if (scene !== 'all' && step >= 0) setTimeout(() => scrollToNode(SCEN[scene].seq[step]), 200);
})();
