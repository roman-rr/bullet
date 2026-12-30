(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const D = JSON.parse($('data').textContent);
  const K = D.const, F = D.files, M = D.meta;
  const COL = K.CW + K.GAP;
  // a block is an array: kind, name, status, before span, after span, depth in the file, nesting, +, -, link, edited, parameters
  const BK = 0, BN = 1, BS = 2, B0 = 3, B1 = 4, A0 = 5, A1 = 6, TD = 7, NE = 8, PL = 9, MI = 10, LF = 11, LB = 12, ED = 13, PA = 14, AU = 15, AP = 16, AI = 17;
  const KIND = ['function', 'method', 'class', 'imports', 'module-level code', 'file'];
  const MONO = 'ui-monospace, SFMono-Regular, Menlo, monospace';
  const C = {
    bg: '#0b0c0e', area: '#101216', areaLine: '#222730', areaText: '#8b949e', band: '#5b6470',
    plot: '#14171b', plotLit: '#1d2228', far: '#1a1d22', farLit: '#b4bdc8',
    brick: ['#3b424c', '#3b424c', '#2a3038', '#1f2328', '#262b32', '#2c323a'],
    dim: ['#2a2f36', '#2a2f36', '#1f2329', '#17191d', '#1b1e23', '#1d2126'],
    added: '#56b4e9', changed: '#f0e442', removed: '#e69f00', moved: '#009e73', copied: '#cc79a7', risk: '#d55e00',
    row: 'rgba(255,255,255,.24)', rowAdd: 'rgba(206,236,255,.92)', rowDel: 'rgba(255,190,90,.5)',
    text: '#c9d1d9', textDim: '#7d8794', ghost: '#59616c',
  };
  const rgb = (c) => (c[0] === '#' ? [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16)) : c.slice(4, -1).split(',').map(Number));
  const mixCache = new Map();
  function mix(a, b, t) {
    const key = a + b + Math.round(t * 20);
    let hit = mixCache.get(key);
    if (!hit) {
      const p = rgb(a), q = rgb(b), u = Math.round(t * 20) / 20;
      hit = `rgb(${p.map((v, i) => Math.round(v + (q[i] - v) * u)).join(',')})`;
      mixCache.set(key, hit);
    }
    return hit;
  }

  const S = { view: 'pr', mode: 'after', colours: true, imports: true, marks: false, depth: 3, context: 1, authors: false, only: -1, ai: false, folders: true, growth: false };
  const CONTEXT = { pr: 0.3, repo: 1 }; // how strongly each view shows what the change left alone
  const PEOPLE = D.authors || [];
  const PALETTE = ['#56b4e9', '#e69f00', '#009e73', '#cc79a7', '#f0e442', '#0072b2', '#d55e00'];
  const authorColour = (i) => (i >= 0 && i < PALETTE.length ? PALETTE[i] : '#8b949e');
  const DEPTHS = ['packages', 'files', 'functions', 'lines'];
  const cam = { s: 1, x: 0, y: 0 };
  const cv = $('scene'), ctx = cv.getContext('2d');
  let L = null, unitArea = new Map(), tour = [];
  let W = 0, Hh = 0, dirty = true, hover = null, sel = null, anim = null, fitS = 1, alpha0 = 1, move = null;

  // ---------------------------------------------------------------- geometry

  // an area is one rectangle; inside it the columns run in rows of a.cpr
  const LINE = K.H * K.RH + K.ROW_GAP;
  const colX = (a, c) => a.x + K.PAD + (c % a.cpr) * COL;
  const colY = (a, c) => a.y + K.AREA_HDR + Math.floor(c / a.cpr) * LINE;
  const sameRow = (a, c, d) => Math.floor(c / a.cpr) === Math.floor(d / a.cpr);

  // ---------------------------------------------------------------- review

  // What the reader marked as reviewed: path -> the file's content name at that time. A file that changes
  // again after it was marked is unmarked by that alone. Kept in this browser, one record per pull request.
  // what a browser kept under the tool's first name (review marks, the panel's folds) moves to the new one, once
  for (const key of Object.keys(localStorage)) {
    const now = key.replace(/^prism:/, 'bullet:');
    if (now !== key && localStorage.getItem(now) === null) localStorage.setItem(now, localStorage.getItem(key));
  }
  const REVIEW = `bullet:review:${M.repo}:${M.pr ? '#' + M.pr.number : M.base.slice(0, 12) + '..' + M.head.slice(0, 12)}`;
  let review = {};
  try {
    review = JSON.parse(localStorage.getItem(REVIEW) || '{}') || {};
  } catch (e) {
    review = {};
  }
  const seen = (f) => f.st !== '=' && review[f.p] === f.v;
  const weight = (f) => f.a + f.d || 1;

  function settle() {
    // an area is reviewed when every changed file in it is
    for (const Lx of Object.values(D.layouts)) {
      for (const a of Lx.areas) {
        const mine = a.files.map((i) => F[i]).filter((f) => f.st !== '=');
        a.done = mine.length > 0 && mine.every(seen);
        a.part = mine.filter(seen).length;
      }
    }
  }

  function mark(files, on) {
    for (const f of files) {
      if (f.st === '=') continue;
      if (on) review[f.p] = f.v;
      else delete review[f.p];
    }
    try {
      localStorage.setItem(REVIEW, JSON.stringify(review));
    } catch (e) {
      /* marks still hold until the page is closed */
    }
    settle();
    sync();
  }

  // how faint a reviewed thing is drawn: [file, package, package as one block, name]
  const faint = () => (S.view === 'repo' ? [0.15, 0.4, 0.2, 0.45] : [0.07, 0.2, 0.1, 0.3]);
  const filesOf = (a) => a.files.map((i) => F[i]).filter((f) => f.st !== '=');

  function progress() {
    const box = $('progress'), changed = F.filter((f) => f.st !== '=');
    box.hidden = !changed.length || growthOn();
    if (box.hidden) return;
    const all = changed.reduce((n, f) => n + weight(f), 0), did = changed.filter(seen);
    const share = Math.round((100 * did.reduce((n, f) => n + weight(f), 0)) / all);
    const packs = D.layouts.pr.areas.filter((a) => a.lit);
    $('p-pct').textContent = `${share}%`;
    $('p-fill').style.width = `${share}%`;
    $('p-detail').textContent = `${packs.filter((a) => a.done).length} of ${packs.length} packages · ${did.length} of ${changed.length} files`;
    $('p-reset').hidden = !did.length;
    $('p-reset').textContent = 'Reset';
  }

  function menu(e, what) {
    // right click: mark a file or a package as reviewed, or take the mark back
    e.preventDefault();
    const box = $('ctx');
    box.replaceChildren();
    if (!what) return (box.hidden = true);
    const item = (text, run) => {
      const b = el('button', '', text);
      b.onclick = () => ((box.hidden = true), run());
      box.append(b);
    };
    if (what.f && what.f.st !== '=') {
      const name = what.f.p.slice(what.f.p.lastIndexOf('/') + 1);
      item(seen(what.f) ? `Not reviewed: ${name}` : `Reviewed: ${name}`, () => mark([what.f], !seen(what.f)));
    }
    if (what.a && what.a.lit) {
      const n = filesOf(what.a).length, label = `${what.a.unit} (${n} file${n === 1 ? '' : 's'})`;
      item(what.a.done ? `Not reviewed: ${label}` : `Reviewed: ${label}`, () => mark(filesOf(what.a), !what.a.done));
    }
    if (!box.children.length) return (box.hidden = true);
    box.hidden = false;
    box.style.left = Math.min(W - box.offsetWidth - 8, e.clientX) + 'px';
    box.style.top = Math.min(Hh - box.offsetHeight - 8, e.clientY) + 'px';
  }

  // ---------------------------------------------------------------- arrangement

  const STORE = 'bullet:view:' + M.repo; // the one saved view of the whole repo: where each package stands, and its notes
  const BELOW = K.TITLE + 50; // from the bottom of one area to the top of the one under it: room for a name
  const layouts = Object.values(D.layouts);
  // one colour per top folder, for its name and for the frame of its packages. A folder keeps its colour
  // from one pull request to the next: it comes from the folder's name, not from its place in a list.
  const FOLDER_COLOURS = ['#7aa2f7', '#bb9af7', '#73daca', '#e0af68', '#f7768e', '#9ece6a', '#2ac3de', '#ff9e64', '#c0caf5', '#d7ba7d', '#89ddff', '#f4b8e4'];
  const folderColour = (() => {
    const given = new Map(), used = new Set();
    for (const name of [...new Set(layouts.flatMap((Lx) => Lx.areas.map((a) => a.band)))].sort()) {
      let hash = 0;
      for (const ch of name) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
      let i = hash % FOLDER_COLOURS.length;
      for (let tries = 0; used.has(i) && tries < FOLDER_COLOURS.length; tries++) i = (i + 1) % FOLDER_COLOURS.length;
      used.add(i);
      given.set(name, FOLDER_COLOURS[i]);
    }
    return (band) => given.get(band) || '#8b949e';
  })();
  let saved = { places: {}, labels: [] }, undo = [];
  const OWNER_ROOM = 420; // room above each part of an arrangement for its name

  function shape(a) {
    // an area's own rectangle: a short one is a single row of columns, a long one folds into rows
    if (!a.cols) {
      a.cpr = 1;
      a.w = Math.max(240, 60 + 62 * a.name.length); // wide enough for its name
      a.h = K.AREA_HDR + 110;
      return;
    }
    a.cpr = a.cols <= 12 ? a.cols : Math.ceil(Math.sqrt(7 * a.cols));
    const lines = Math.ceil(a.cols / a.cpr);
    a.w = 2 * K.PAD + a.cpr * K.CW + (a.cpr - 1) * K.GAP;
    a.h = K.AREA_HDR + lines * K.H * K.RH + (lines - 1) * K.ROW_GAP + K.PAD;
  }

  function bounds(Lx) {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const a of Lx.areas) {
      x0 = Math.min(x0, a.x);
      y0 = Math.min(y0, a.y - K.TITLE);
      const letters = a.name.length + (a.unit.startsWith(a.band + '/') ? a.band.length + 1 : 0);
      x1 = Math.max(x1, a.x + Math.max(a.w, letters * K.TITLE * 0.26)); // a narrow block's name runs past it
      y1 = Math.max(y1, a.y + a.h);
    }
    for (const note of Lx.labels || []) (x0 = Math.min(x0, note.x)), (y0 = Math.min(y0, note.y - OWNER_ROOM * 0.5));
    Lx.box = Lx.areas.length ? [x0, y0, x1, y1] : [0, 0, 400, 300];
  }

  function pack(Lx, partOf, names) {
    // Masonry: areas in their order, short ones stacked in a column beside a tall one, so space is shared in
    // proportion. `partOf` parts them: with `names` each part starts on a row of its own under its name,
    // without names a wider gap parts them.
    const seq = Lx.areas.map((a, i) => [partOf(a), i, a]).sort((p, q) => p[0] - q[0] || p[1] - q[1]);
    const single = K.AREA_HDR + K.H * K.RH + K.PAD, target = 2 * single + K.TITLE + BELOW;
    const place = (limit, out) => {
      let x = 0, top = names ? OWNER_ROOM : 0, rowH = 0, widest = 0, stack = null, kind = null;
      for (const [part, , a] of seq) {
        const parted = kind !== null && part !== kind;
        if (names && (parted || kind === null)) {
          if (parted) (top += rowH + K.AREA_GAP + OWNER_ROOM), (rowH = 0), (x = 0), (stack = null);
          if (out) out.labels.push({ t: names[part] || '', who: part, x: 0, y: top - OWNER_ROOM * 0.25 });
        }
        kind = part;
        const need = K.TITLE + a.h;
        if (stack && !parted && stack.h + BELOW - K.TITLE + need <= Math.max(target, rowH) && a.w <= stack.w * 2.5) {
          if (out) out.at.set(a, [stack.x, top + stack.h + BELOW]);
          stack.h += BELOW - K.TITLE + need;
          stack.w = Math.max(stack.w, a.w);
        } else {
          if (stack) x = stack.x + stack.w + K.AREA_GAP + (parted && !names ? K.BAND_GAP * 2 : 0);
          if (x && x + a.w > limit) (x = 0), (top += rowH + K.AREA_GAP), (rowH = 0);
          if (out) out.at.set(a, [x, top + K.TITLE]);
          stack = { x, w: a.w, h: need };
        }
        rowH = Math.max(rowH, stack.h);
        widest = Math.max(widest, stack.x + stack.w);
      }
      return [widest, top + rowH];
    };
    let lo = Math.max(600, ...Lx.areas.map((a) => a.w)), hi = Math.max(lo, Lx.areas.reduce((n, a) => n + a.w + K.AREA_GAP + K.BAND_GAP, 0));
    for (let i = 0; i < 40; i++) {
      const mid = (lo + hi) / 2, [w, h] = place(mid, null);
      if (Math.max(w, mid * 0.6) / h < K.ASPECT) lo = mid;
      else hi = mid;
    }
    const out = { at: new Map(), labels: [] };
    place(hi, out);
    return out;
  }

  function build(Lx) {
    // the default arrangement: by importance, a wider gap between the kinds of code
    for (const [a, p] of pack(Lx, (a) => a.floor, null).at) (a.home = p), ([a.x, a.y] = p);
    Lx.labels = [];
    bounds(Lx);
  }

  function magnet(a, x, y) {
    // a dragged area pulls towards its neighbours: edges in line, or the usual gap beside, above or under them
    const reach = Math.max(K.SNAP, 18 / cam.s);
    let bx = null, by = null, dx = reach, dy = reach;
    const x0 = cam.x - a.w, x1 = cam.x + W / cam.s + a.w, y0 = cam.y - a.h, y1 = cam.y + Hh / cam.s + a.h;
    for (const o of L.areas) {
      if (o === a || o.x > x1 || o.x + o.w < x0 || o.y > y1 || o.y + o.h < y0) continue;
      for (const cx of [o.x, o.x + o.w + K.AREA_GAP, o.x - K.AREA_GAP - a.w, o.x + o.w - a.w]) if (Math.abs(cx - x) < dx) (dx = Math.abs(cx - x)), (bx = cx);
      for (const cy of [o.y, o.y + o.h + BELOW, o.y - BELOW - a.h, o.y + o.h - a.h]) if (Math.abs(cy - y) < dy) (dy = Math.abs(cy - y)), (by = cy);
    }
    const snap = (v) => Math.round(v / K.SNAP) * K.SNAP;
    return { x: bx === null ? snap(x) : bx, y: by === null ? snap(y) : by, gx: bx !== null, gy: by !== null };
  }

  for (const Lx of layouts) {
    Lx.byUnit = new Map(Lx.areas.map((a) => [a.unit, a]));
    for (const a of Lx.areas) {
      const inside = a.files.map((i) => F[i]), lit = inside.filter((f) => f.st !== '=');
      a.lit = lit.length;
      a.plus = lit.reduce((n, f) => n + f.a, 0);
      a.minus = lit.reduce((n, f) => n + f.d, 0);
      a.rows = inside.reduce((n, f) => n + f.n, 0);
      a.fresh = lit.length > 0 && lit.length === inside.length && lit.every((f) => f.st === 'A');
      const by = new Map();
      for (const f of inside) if (f.au >= 0) by.set(f.au, (by.get(f.au) || 0) + f.ln);
      let best = -1, most = 0, all = 0;
      for (const [who, n] of by) (all += n), n > most && ((most = n), (best = who));
      a.au = best;
      a.ap = all ? most / all : 0;
      a.ai = inside.reduce((n, f) => Math.max(n, f.ai || 0), 0);
      a.aiShare = inside.reduce((n, f) => n + (f.ai === 2 ? f.n : 0), 0) / Math.max(1, a.rows);
      shape(a);
    }
    build(Lx);
  }

  function storeMap() {
    // a served page keeps its view on the server, so it is the same in every browser; a file keeps it in this one
    if (M.api) {
      fetch(M.api, { method: 'PUT', body: JSON.stringify(saved) }).catch(() => {});
      return;
    }
    try {
      localStorage.setItem(STORE, JSON.stringify(saved));
    } catch (e) {
      /* a page that cannot store still works */
    }
  }

  function takeSaved(kept) {
    if (kept && kept.places) saved = { places: kept.places, labels: kept.labels || [] };
    const Lx = D.layouts.repo;
    if (!Lx) return;
    for (const a of Lx.areas) if (Array.isArray(saved.places[a.unit])) [a.x, a.y] = saved.places[a.unit];
    Lx.labels = saved.labels;
    bounds(Lx);
  }

  function loadMap() {
    // the saved view: where the reader, or an arrangement, put each package of the whole repo
    if (M.api) {
      fetch(M.api)
        .then((answer) => answer.json())
        .then((kept) => {
          takeSaved(kept);
          if (S.view === 'repo') fit(true);
          sync();
        })
        .catch(() => {});
      return;
    }
    try {
      takeSaved(JSON.parse(localStorage.getItem(STORE) || 'null'));
    } catch (e) {
      saved = { places: {}, labels: [] };
    }
  }

  function persist(key) {
    // only the whole repo has a saved view; the change is laid out fresh for each pull request
    const Lx = D.layouts[key];
    bounds(Lx);
    dirty = true;
    if (key !== 'repo') return;
    saved = { places: {}, labels: Lx.labels };
    for (const a of Lx.areas) if (a.x !== a.home[0] || a.y !== a.home[1]) saved.places[a.unit] = [a.x, a.y];
    storeMap();
  }

  function snapshot(Lx) {
    return { at: new Map(Lx.areas.map((a) => [a, [a.x, a.y]])), labels: Lx.labels };
  }

  function arrange(kind) {
    // a helper: it moves the blocks of this one view into parts. It can be undone, and what it leaves is saved
    const key = S.view, Lx = D.layouts[key], before = snapshot(Lx);
    let out = { at: new Map(Lx.areas.map((a) => [a, a.home])), labels: [] };
    if (kind === 'owner' && PEOPLE.length) {
      out = pack(Lx, (a) => (a.au >= 0 ? a.au : PEOPLE.length), [...PEOPLE.map((p) => p.name), 'no main author']);
      S.authors = true;
    } else if (kind === 'ai') {
      out = pack(Lx, (a) => 2 - a.ai, ['meets a model: calls one, or carries what it reads', 'one import away from a model', 'everything else']);
      S.ai = true;
    }
    for (const [a, p] of out.at) [a.x, a.y] = p;
    Lx.labels = out.labels.map((l) => ({ ...l, kind }));
    undo.push({ key, snap: before });
    persist(key);
    fit();
    sync();
  }

  function setPlace(key, a, x, y) {
    a.x = x;
    a.y = y;
    persist(key);
  }

  function undoMove() {
    const last = undo.pop();
    if (!last) return;
    const Lx = D.layouts[last.key];
    if (last.snap) {
      // an arrangement is undone as a whole
      for (const [a, p] of last.snap.at) [a.x, a.y] = p;
      Lx.labels = last.snap.labels;
    } else {
      const a = Lx.byUnit.get(last.unit);
      (a.x = last.x), (a.y = last.y);
    }
    persist(last.key);
    if (S.view !== last.key) setView(last.key, true);
    else if (last.snap) fit();
    sync();
  }

  function resetMap() {
    arrange('default');
  }

  function gaps(a, q0, qEnd, fn) {
    // the strips between the columns of one file, so a long file can be drawn as one piece
    const c0 = Math.floor(q0 / K.H), c1 = Math.floor((qEnd - 1) / K.H), s = cam.s;
    for (let c = c0; c < c1; c++) {
      if (!sameRow(a, c, c + 1)) continue;
      const from = c === c0 ? (q0 + K.HDR) % K.H : 0, to = c + 1 === c1 ? ((qEnd - 1) % K.H) + 1 : K.H;
      if (to > from) fn(X(colX(a, c) + K.CW), Y(colY(a, c) + from * K.RH), K.GAP * s + 1, (to - from) * K.RH * s);
    }
  }

  function flow(a, qa, qb, fn) {
    // flow positions [qa, qb) of an area, as screen rectangles, one per column they cross
    if (qb <= qa) return;
    const s = cam.s, c0 = Math.floor(qa / K.H), c1 = Math.floor((qb - 1) / K.H), cw = K.CW * s;
    for (let c = c0; c <= c1; c++) {
      const sx = (colX(a, c) - cam.x) * s;
      if (sx > W || sx + cw < 0) continue;
      const from = Math.max(qa, c * K.H), to = Math.min(qb, (c + 1) * K.H);
      const sy = (colY(a, c) + (from - c * K.H) * K.RH - cam.y) * s, sh = (to - from) * K.RH * s;
      if (sy > Hh || sy + sh < 0) continue;
      fn(sx, sy, cw, sh, c === c0, c === c1);
    }
  }

  function spanOf(b) {
    // the rows a block takes in the current mode; third value: it is drawn as an outline
    const st = b[BS];
    if (S.mode === 'after') {
      if (b[A0] >= 0) return [b[A0], b[A1], false];
      if (st === 3 || st === 5) return [b[B0], b[B1], true];
    } else {
      if (b[B0] >= 0) return [b[B0], b[B1], false];
      if (st === 2 || st === 4 || st === 6) return [b[A0], b[A1], true];
    }
    return null;
  }

  function fileBox(a, f, q0) {
    const qEnd = q0 + K.HDR + f.n, c0 = Math.floor(q0 / K.H), c1 = Math.floor((qEnd - 1) / K.H);
    if (c0 === c1) return [colX(a, c0), colY(a, c0) + (q0 % K.H) * K.RH, colX(a, c0) + K.CW, colY(a, c0) + ((qEnd - 1) % K.H + 1) * K.RH];
    let x0 = Infinity, x1 = -Infinity;
    for (let c = c0; c <= c1; c++) (x0 = Math.min(x0, colX(a, c))), (x1 = Math.max(x1, colX(a, c) + K.CW));
    return [x0, colY(a, c0), x1, colY(a, c1) + K.H * K.RH];
  }

  // ---------------------------------------------------------------- drawing

  function statusColour(st) {
    if (st === 1) return C.changed;
    if (st === 2) return C.added;
    if (st === 3) return C.removed;
    if (st === 4 || st === 5) return C.moved;
    if (st === 6) return S.marks ? C.copied : C.added;
    return null;
  }

  function brickColour(f, b, rows) {
    const quiet = S.view === 'repo' && f.st === '=';
    const base = (quiet ? C.dim : C.brick)[b[BK]];
    if (S.authors) return b[AU] < 0 ? base : mix(base, authorColour(b[AU]), 0.3 + (0.7 * b[AP]) / 100);
    if (!S.colours) return base;
    const st = b[BS];
    if (b[BK] === 5 && st === 1) return base;
    if (st === 1) return mix(base, C.changed, Math.min(1, 0.1 + 0.9 * (b[PL] + b[MI]) / Math.max(1, rows)));
    if (S.mode === 'after') return st === 2 || st === 4 || st === 6 ? statusColour(st) : base;
    return st === 3 || st === 5 ? statusColour(st) : base;
  }

  // -- a demo scene, not in the list of keys: agents at work on the picture (Alt+Shift+A) -------------

  const AGENTS = [['Atlas', '#9fe0c4'], ['Vega', '#86c8f2'], ['Orion', '#f6ad3c'], ['Juno', '#6d97f7'], ['Lyra', '#f3b3c5'], ['Rhea', '#b9a2f8'],
    ['Kepler', '#c5e86c'], ['Iris', '#ff8f7a'], ['Sol', '#f7dc6f'], ['Mira', '#5fd6cf'], ['Ceres', '#e58ad6'], ['Pax', '#9db4d6']];
  const VERBS = ['writing', 'writing', 'refactoring', 'fixing', 'testing', 'reading', 'reviewing'];
  const FADE = 14000; // how long finished work stays on the picture
  let swarm = null, swarming = false;
  const rnd = (a, b) => a + Math.random() * (b - a);
  const pickBy = (items, weight) => {
    let roll = Math.random() * items.reduce((n, it) => n + weight(it), 0);
    for (const it of items) if ((roll -= weight(it)) <= 0) return it;
    return items[items.length - 1];
  };
  // the part of some rows of a file that stands in their first column
  const rowsBox = (a, qa, qb) => {
    const c = Math.floor(qa / K.H), end = Math.min(qb, (c + 1) * K.H);
    return [colX(a, c), colY(a, c) + (qa - c * K.H) * K.RH, colX(a, c) + K.CW, colY(a, c) + (end - c * K.H) * K.RH];
  };

  function swarmSet(n) {
    if (!n) {
      // they do not vanish: each drops its work and flies out over the nearest edge
      if (!swarm || swarm.leaving) return;
      swarm.leaving = performance.now();
      for (const g of swarm.agents) {
        if (g.patch && !g.patch.gone) g.patch.gone = swarm.leaving;
        const px = X(g.sx === undefined ? g.x : g.sx), py = Y(g.sy === undefined ? g.y : g.sy), side = Math.min(px, W - px) < Math.min(py, Hh - py);
        const ox = side ? (px < W / 2 ? -60 : W + 60) : px + rnd(-120, 120), oy = side ? py + rnd(-120, 120) : py < Hh / 2 ? -60 : Hh + 60;
        g.x = px / cam.s + cam.x;
        g.y = py / cam.s + cam.y;
        g.from = [g.x, g.y];
        g.to = [ox / cam.s + cam.x, oy / cam.s + cam.y];
        g.ctrl = [(g.from[0] + g.to[0]) / 2, (g.from[1] + g.to[1]) / 2];
        g.state = 'fly';
        g.leaving = true;
        g.t = 0;
        g.dur = rnd(380, 640);
        g.label = g.name;
      }
      return;
    }
    $('swarm').hidden = false;
    swarm = { agents: [], patches: swarm ? swarm.patches : [], last: performance.now() };
    for (let i = 0; i < n; i++) {
      // each comes in from outside the window, one after another
      const [name, colour] = AGENTS[i % AGENTS.length], edge = i % 4;
      const px = edge === 0 ? -40 : edge === 2 ? W + 40 : rnd(0, W), py = edge === 1 ? -40 : edge === 3 ? Hh + 40 : rnd(0, Hh);
      swarm.agents.push({ name, colour, x: px / cam.s + cam.x, y: py / cam.s + cam.y, state: 'idle', t: 0, dur: 150 + i * 230, trail: [], label: name, home: null, stay: 0, did: [] });
    }
    if (!swarming) (swarming = true), requestAnimationFrame(swarmFrame);
  }

  function swarmThing(g, again) {
    // something real to work on: a function, else its file, else its package, whichever the picture shows large enough
    const s = cam.s, left = $('summary').hidden ? 20 : 280, bottom = Hh - (growthOn() ? 190 : 20);
    const seen = (r) => X(r[2]) > left + 8 && X(r[0]) < W - 28 && Y(r[3]) > 64 && Y(r[1]) < bottom - 8;
    const large = (r) => (r[2] - r[0]) * s >= 12 && (r[3] - r[1]) * s >= 18;
    const whole = (a) => [a.x, a.y, a.x + a.w, a.y + a.h];
    const open = L.areas.filter((a) => !a.stub && a.files.length && seen(whole(a)));
    if (!open.length) return null;
    // a few things in one package, then on to another
    if (!(g.stay > 0 && open.includes(g.home))) {
      const taken = new Set(swarm.agents.map((o) => o.home)), free = open.filter((a) => !taken.has(a));
      g.home = pickBy(free.length ? free : open, (a) => Math.sqrt(a.w * a.h));
      g.stay = Math.round(rnd(2, 5));
    }
    g.stay--;
    const a = g.home;
    let best = { a, rect: whole(a), name: a.unit, kind: 'package', key: a.unit };
    // one agent to a file, and to a package where packages are the work
    const busy = new Set(swarm.patches.filter((p) => !p.gone).map((p) => p.key.split('::')[0]));
    // a whole package is one piece of work: the next one is another package
    if (S.depth === 1 || growthOn()) return (g.stay = 0), busy.has(a.unit) ? (again ? null : swarmThing(g, true)) : best;
    let small = null, room = false;
    for (let tries = 0; tries < 8; tries++) {
      const fi = pickBy(a.files, (i) => Math.sqrt(F[i].n + 1)), f = F[fi], q0 = L.place[fi][1], qEnd = q0 + K.HDR + f.n;
      // of a file that runs over several columns, one column: every frame is as wide as the code is drawn
      const col = Math.floor(rnd(Math.floor(q0 / K.H), Math.floor((qEnd - 1) / K.H) + 1)), box = rowsBox(a, Math.max(q0, col * K.H), qEnd);
      if (!seen(box)) continue;
      const fits = (box[2] - box[0]) * s >= 8 && (box[3] - box[1]) * s >= 6;
      room = room || fits;
      if (busy.has(f.p) || g.did.includes(f.p)) continue;
      if (!large(box)) {
        // a short file still beats the whole package, while it can be seen at all
        if (fits && (!small || box[3] - box[1] > small.rect[3] - small.rect[1])) small = { a, rect: box, name: f.p.split('/').pop(), kind: 'file', key: f.p };
        continue;
      }
      best = { a, rect: box, name: f.p.split('/').pop(), kind: 'file', key: f.p };
      const blocks = S.depth > 2 ? f.B.filter((b) => b[BK] <= 2 && spanOf(b)) : [];
      for (let k = 0; k < 4 && blocks.length; k++) {
        const b = blocks[Math.floor(Math.random() * blocks.length)], span = spanOf(b), part = rowsBox(a, q0 + K.HDR + span[0], q0 + K.HDR + span[1]);
        if (!large(part) || !seen(part) || g.did.includes(`${f.p}::${b[BN]}`)) continue;
        const short = b[BN].split('.').pop();
        return { a, rect: part, name: short.includes(' ') ? `"${short}"` : b[BK] === 2 ? short : `${short}()`, kind: 'function', key: `${f.p}::${b[BN]}` };
      }
      return best;
    }
    if (small) return small;
    // nothing new to do here: another package, once
    if (!again) return (g.stay = 0), swarmThing(g, true);
    // files can be seen but all are taken or just done: wait a moment. Files too small to see: the package is the work
    if (room) return (g.did = []), null;
    return busy.has(a.unit) ? null : best;
  }

  function swarmPick(g) {
    const thing = swarmThing(g);
    if (!thing) return false;
    g.did.push(thing.key);
    if (g.did.length > 10) g.did.shift();
    const s = cam.s, [x0, y0, x1, y1] = thing.rect, inset = 1.5 / s, w = x1 - x0 - 2 * inset, h = y1 - y0 - 2 * inset;
    // its lines, at the pitch of the code where that can be seen
    const step = Math.max(h / 46, thing.kind === 'package' ? 5 / s : Math.max(K.RH, 3 / s)), count = Math.max(1, Math.floor(h / step)), rows = [];
    for (let i = 0; i < count; i++) {
      const indent = [0, 0, 1, 1, 2, 3][Math.floor(Math.random() * 6)] * w * 0.09, len = Math.random() < 0.12 ? 0 : (w - indent) * rnd(0.35, 1), segs = [];
      for (let at = 0; at < len; ) {
        const word = Math.min(len - at, w * rnd(0.12, 0.4));
        segs.push([indent + at, indent + at + word]);
        at += word + w * 0.05;
      }
      rows.push({ x0: indent, len, segs });
    }
    const verb = VERBS[Math.floor(Math.random() * VERBS.length)], read = verb === 'reading' || verb === 'reviewing';
    const total = rows.reduce((n, r) => n + r.len, 0);
    g.patch = { a: thing.a, key: thing.key, x: x0 + inset, y: y0 + inset, w, h, step, rows, typed: 0, total, read, colour: g.colour, gone: 0, drawn: 0, time: Math.max(900, Math.min(3200, 650 + count * 60)) * (read ? 0.6 : 1) };
    swarm.patches.push(g.patch);
    if (swarm.patches.length > 200) swarm.patches.shift();
    const what = thing.name.length > 30 ? thing.name.slice(0, 29) + '…' : thing.name;
    g.label = `${g.name} · ${verb} ${what}`;
    g.what = what;
    // the flight: a curve, longer for a longer way
    const fromX = g.sx === undefined ? g.x : g.sx, fromY = g.sy === undefined ? g.y : g.sy;
    const far = Math.hypot((x0 - fromX) * s, (y0 - fromY) * s), bend = rnd(0.1, 0.24) * (Math.random() < 0.5 ? -1 : 1);
    if (g.sx !== undefined) (g.x = g.sx), (g.y = g.sy);
    g.from = [g.x, g.y];
    g.to = [x0, y0];
    g.ctrl = [(g.x + x0) / 2 - (y0 - g.y) * bend, (g.y + y0) / 2 + (x0 - g.x) * bend];
    g.state = 'fly';
    g.t = 0;
    g.dur = Math.max(320, Math.min(1100, 240 + far * 1.1));
    return true;
  }

  function swarmStep(g, dt, now) {
    g.t += dt;
    const p = g.patch;
    if (g.state === 'idle') {
      if (g.t >= g.dur && !swarmPick(g)) g.t = 0;
    } else if (g.state === 'fly') {
      const u = Math.min(1, g.t / g.dur), e = u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2, k = 1 - e;
      g.x = k * k * g.from[0] + 2 * k * e * g.ctrl[0] + e * e * g.to[0];
      g.y = k * k * g.from[1] + 2 * k * e * g.ctrl[1] + e * e * g.to[1];
      if (u >= 1) (g.state = g.leaving ? 'out' : 'frame'), (g.t = 0), (g.dur = rnd(260, 420));
    } else if (g.state === 'frame') {
      // it drags a frame open around the thing, corner to corner, before it fills it
      const u = Math.min(1, g.t / g.dur);
      p.drawn = 1 - Math.pow(1 - u, 3);
      g.x = p.x + p.w * p.drawn;
      g.y = p.y + p.h * p.drawn;
      if (u >= 1) (g.state = 'work'), (g.t = 0);
    } else if (g.state === 'work') {
      // the pointer runs along the line it is on
      p.typed = p.total * Math.min(1, g.t / p.time);
      let left = p.typed, row = 0;
      while (row < p.rows.length - 1 && left >= p.rows[row].len) left -= p.rows[row++].len;
      g.x = p.x + p.rows[row].x0 + Math.min(left, p.rows[row].len);
      g.y = p.y + (row + 0.5) * p.step;
      if (g.t >= p.time) {
        p.gone = now;
        // what it leaves behind, as a change is counted: lines added and removed
        const added = p.rows.filter((r) => r.len).length;
        g.label = `${g.name} · ✓ ${g.what}` + (p.read ? '' : `  +${added} −${Math.floor(added * rnd(0, 0.6))}`);
        g.state = 'idle';
        g.t = 0;
        g.dur = rnd(220, 620);
      }
    }
    // the pointer that is drawn glides after the working point, so a new line or a corner is not a jump
    const pull = g.state === 'fly' || g.sx === undefined ? 1 : 1 - Math.exp(-dt / 85);
    g.sx = (g.sx === undefined ? g.x : g.sx) + (g.x - (g.sx === undefined ? g.x : g.sx)) * pull;
    g.sy = (g.sy === undefined ? g.y : g.sy) + (g.y - (g.sy === undefined ? g.y : g.sy)) * pull;
    if (g.state === 'fly') g.trail.push([g.sx, g.sy, now]); // a tail only in flight
    while (g.trail.length && now - g.trail[0][2] > 260) g.trail.shift();
  }

  function swarmFrame(now) {
    if (swarm && swarm.leaving && swarm.agents.every((g) => g.state === 'out')) (swarm = null), ($('swarm').hidden = true);
    if (!swarm) return (swarming = false);
    const dt = Math.min(60, now - swarm.last);
    swarm.last = now;
    for (const g of swarm.agents) swarmStep(g, dt, now);
    swarm.patches = swarm.patches.filter((p) => !p.gone || now - p.gone < (swarm.leaving ? 700 : FADE));
    swarmDraw(now);
    requestAnimationFrame(swarmFrame);
  }

  function swarmDraw(now) {
    const sheet = $('swarm'), dpr = window.devicePixelRatio || 1, s = cam.s;
    if (sheet.width !== Math.round(W * dpr) || sheet.height !== Math.round(Hh * dpr)) (sheet.width = Math.round(W * dpr)), (sheet.height = Math.round(Hh * dpr));
    const c = sheet.getContext('2d');
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    c.clearRect(0, 0, W, Hh);
    for (const p of swarm.patches) {
      const x = X(p.x), y = Y(p.y), w = p.w * s, h = p.h * s, step = p.step * s;
      if (x > W || y > Hh || x + w < 0 || y + h < 0) continue;
      const life = p.gone ? Math.max(0, 1 - (now - p.gone) / (swarm.leaving ? 700 : FADE)) : 1, flash = p.gone ? Math.max(0, 1 - (now - p.gone) / 320) : 0;
      c.fillStyle = c.strokeStyle = p.colour;
      c.globalAlpha = 0.1 * life + 0.3 * flash;
      c.fillRect(x - 2, y - 2, (w + 4) * p.drawn, (h + 4) * p.drawn);
      if (!p.gone || flash) {
        // what is being worked on: a dashed frame, as one drawn in a design tool; and its package, faintly
        c.globalAlpha = p.gone ? flash : 0.95;
        c.lineWidth = 1.2;
        if (!p.gone) c.setLineDash([5, 4]);
        c.strokeRect(x - 3.5, y - 3.5, (w + 7) * p.drawn, (h + 7) * p.drawn);
        c.setLineDash([]);
        c.globalAlpha = p.gone ? flash * 0.4 : 0.3;
        c.strokeRect(X(p.a.x) - 1.5, Y(p.a.y) - 1.5, p.a.w * s + 3, p.a.h * s + 3);
      }
      c.globalAlpha = (p.read ? 0.4 : 0.92) * (p.gone ? life * 0.85 : 1);
      const thick = Math.max(1.2, Math.min(3, step * 0.5));
      let left = p.typed;
      p.rows.forEach((row, i) => {
        const upTo = row.x0 + Math.max(0, Math.min(left, row.len));
        left -= row.len;
        for (const [a, b] of row.segs) if (a < upTo) c.fillRect(x + a * s, y + i * step + (step - thick) / 2, (Math.min(b, upTo) - a) * s, thick);
      });
    }
    c.textBaseline = 'middle';
    c.font = '500 13px -apple-system, system-ui, sans-serif';
    for (const g of swarm.agents) {
      if (g.state === 'out') continue;
      const x = X(g.sx), y = Y(g.sy);
      c.strokeStyle = g.colour;
      c.lineCap = 'round';
      for (let i = 1; i < g.trail.length; i++) {
        // the way it came, fading behind it
        c.globalAlpha = 0.5 * (1 - (now - g.trail[i][2]) / 260);
        c.lineWidth = 2;
        c.beginPath();
        c.moveTo(X(g.trail[i - 1][0]), Y(g.trail[i - 1][1]));
        c.lineTo(X(g.trail[i][0]), Y(g.trail[i][1]));
        c.stroke();
      }
      c.globalAlpha = 1;
      c.save();
      c.translate(x, y);
      c.shadowColor = 'rgba(0,0,0,.55)';
      c.shadowBlur = 6;
      c.shadowOffsetY = 2;
      c.beginPath();
      for (const [i, [ax, ay]] of [[0, 0], [24, 8.5], [12, 12], [8.5, 24]].entries()) i ? c.lineTo(ax, ay) : c.moveTo(ax, ay);
      c.closePath();
      c.lineJoin = 'round';
      c.fillStyle = g.colour;
      c.fill();
      c.shadowColor = 'transparent';
      c.lineWidth = 1.6;
      c.strokeStyle = '#ffffff';
      c.stroke();
      c.restore();
    }
    // name tags last, each where it covers no other tag and no other arrow; a tag keeps its side while that side is free
    const tags = swarm.agents.map((g) => [X(g.sx) - 2, Y(g.sy) - 2, X(g.sx) + 26, Y(g.sy) + 26]);
    for (const g of swarm.agents) {
      if (g.state === 'out') continue;
      const x = X(g.sx), y = Y(g.sy), wide = c.measureText(g.label).width + 16;
      const sides = [[18, 23], [18, -28], [-wide - 4, 23], [-wide - 4, -28], [18, 49], [-wide - 4, 49], [18, -54]];
      const fits = (k) => {
        const r = [x + sides[k][0], y + sides[k][1], x + sides[k][0] + wide, y + sides[k][1] + 22];
        if (r[0] < ($('summary').hidden ? 4 : 272) || r[2] > W - 4 || r[1] < 44 || r[3] > Hh - 4) return null;
        return tags.some((t, i) => !(i < swarm.agents.length && swarm.agents[i] === g) && r[0] < t[2] && r[2] > t[0] && r[1] < t[3] && r[3] > t[1]) ? null : r;
      };
      let k = g.side || 0, r = fits(k);
      for (let n = 0; !r && n < sides.length; n++) r = fits((k = n));
      if (!r) (k = 0), (r = [x + 18, y + 23, x + 18 + wide, y + 45]);
      g.side = k;
      tags.push(r);
      // the tag slides to a new side, it does not jump there
      g.lx = g.lx === undefined ? r[0] - x : g.lx + (r[0] - x - g.lx) * 0.22;
      g.ly = g.ly === undefined ? r[1] - y : g.ly + (r[1] - y - g.ly) * 0.22;
      c.globalAlpha = 1;
      c.fillStyle = g.colour;
      c.beginPath();
      c.roundRect(x + g.lx, y + g.ly, wide, 22, 3);
      c.fill();
      c.fillStyle = '#101216';
      c.fillText(g.label, x + g.lx + 8, y + g.ly + 11.5);
    }
    c.globalAlpha = 1;
  }

  // -- growth: every package after each step of the repo's main line, and who added its lines ---------

  let G = null;
  const growthOn = () => S.growth && G !== null;

  async function loadGrowth() {
    const raw = await (await fetch(M.api.replace('/api/view/', '/api/growth/'))).json();
    const N = raw.steps.length, U = raw.units.length, P = raw.people.length;
    const size = raw.units.map(() => new Int32Array(N)), who = raw.units.map(() => raw.people.map(() => new Float32Array(N)));
    const total = raw.people.map(() => new Float32Array(N)), all = new Int32Array(N), touched = [];
    const nowSize = new Int32Array(U), nowWho = raw.units.map(() => new Float32Array(P));
    raw.steps.forEach((st, i) => {
      for (const [u, d, writers] of st.u) {
        nowSize[u] += d;
        for (const [p, c] of writers) nowWho[u][p] += c;
      }
      touched.push(new Set(st.u.map((c) => c[0])));
      for (let u = 0; u < U; u++) {
        size[u][i] = nowSize[u];
        let sum = 0;
        for (let p = 0; p < P; p++) sum += who[u][p][i] = Math.max(0, nowWho[u][p]);
        // a person's part of a package: their share of the lines added to the files still in it
        if (sum > 0) for (let p = 0; p < P; p++) total[p][i] += (nowSize[u] * who[u][p][i]) / sum;
        all[i] += nowSize[u];
      }
    });
    let spare = PEOPLE.length;
    G = {
      n: N, steps: raw.steps, people: raw.people, size, who, total, all, touched, at: N - 1, playing: 0,
      t: raw.steps.map((st) => st.t),
      unit: new Map(raw.units.map((name, u) => [name, u])),
      peak: size.map((row) => row.reduce((m, v) => Math.max(m, v), 1)),
      top: all.reduce((m, v) => Math.max(m, v), 1),
      colour: raw.people.map((name) => authorColour(PEOPLE.findIndex((p) => p.name === name) >= 0 ? PEOPLE.findIndex((p) => p.name === name) : spare++)),
      order: raw.people.map((_, p) => p).sort((a, b) => total[b][N - 1] - total[a][N - 1]),
    };
  }

  function setStep(i) {
    if (!G) return;
    G.at = Math.max(0, Math.min(G.n - 1, Math.round(i)));
    const st = G.steps[G.at], lines = G.all[G.at];
    $('g-date').textContent = new Date(st.t * 1000).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
    $('g-step').textContent = `step ${G.at + 1} of ${G.n} · ${lines.toLocaleString()} lines`;
    $('g-title').textContent = st.s;
    $('g-title').title = `${st.s}\n${G.people[st.w]} · ${st.c}`;
    const box = $('g-people');
    box.replaceChildren();
    for (const p of G.order) {
      const part = G.total[p][G.at];
      if (part < 0.5) continue;
      const one = el('span', ''), sw = el('i', '');
      sw.style.background = G.colour[p];
      one.append(sw, `${G.people[p]} ${Math.round(part).toLocaleString()} · ${Math.round((100 * part) / Math.max(1, lines))}%`);
      box.append(one);
    }
    drawChart();
    dirty = true;
  }

  function play(on) {
    if (!G) return;
    clearInterval(G.playing);
    G.playing = 0;
    if (on) {
      if (G.at >= G.n - 1) setStep(0);
      G.playing = setInterval(() => (G.at >= G.n - 1 ? play(false) : setStep(G.at + 1)), 45);
    }
    $('g-play').textContent = G.playing ? '❚❚' : '▶';
  }

  function drawChart() {
    const chart = $('g-chart'), r = chart.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
    if (!r.width) return;
    if (chart.width !== Math.round(r.width * dpr)) (chart.width = Math.round(r.width * dpr)), (chart.height = Math.round(r.height * dpr));
    const c = chart.getContext('2d'), w = r.width, h = r.height, N = G.n, foot = 15, span = Math.max(1, G.t[N - 1] - G.t[0]);
    const xs = (i) => ((G.t[i] - G.t[0]) / span) * (w - 1), ys = (v) => h - foot - (v / G.top) * (h - foot - 4);
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    c.clearRect(0, 0, w, h);
    let base = new Float32Array(N);
    for (const p of G.order) {
      // one person's band: a value holds until the next step
      const top = base.map((v, i) => v + G.total[p][i]);
      c.beginPath();
      c.moveTo(xs(0), ys(top[0]));
      for (let i = 1; i < N; i++) c.lineTo(xs(i), ys(top[i - 1])), c.lineTo(xs(i), ys(top[i]));
      c.lineTo(w, ys(top[N - 1]));
      c.lineTo(w, ys(base[N - 1]));
      for (let i = N - 1; i > 0; i--) c.lineTo(xs(i), ys(base[i])), c.lineTo(xs(i), ys(base[i - 1]));
      c.closePath();
      c.fillStyle = mix('#2a2f36', G.colour[p], 0.8);
      c.fill();
      base = top;
    }
    c.font = '10px ui-monospace, Menlo, monospace';
    c.fillStyle = '#7d8794';
    const first = new Date(G.t[0] * 1000), month = new Date(first.getFullYear(), first.getMonth() + 1, 1);
    for (; month.getTime() / 1000 < G.t[N - 1]; month.setMonth(month.getMonth() + 1)) {
      const x = ((month.getTime() / 1000 - G.t[0]) / span) * (w - 1);
      c.fillRect(Math.round(x), h - foot, 1, 4);
      c.fillText(month.toLocaleDateString(undefined, { month: 'short' }), x + 3, h - 2);
    }
    c.fillText(`${Math.round(G.top / 1000).toLocaleString()}k lines`, 4, 12);
    const x = Math.round(xs(G.at)) + 0.5;
    c.strokeStyle = '#ffffff';
    c.lineWidth = 1;
    c.beginPath();
    c.moveTo(x, 0);
    c.lineTo(x, h - foot);
    c.stroke();
    c.fillStyle = '#ffffff';
    c.beginPath();
    c.arc(x, ys(G.all[G.at]), 3, 0, 6.3);
    c.fill();
  }

  function scrub(e) {
    const r = $('g-chart').getBoundingClientRect(), when = G.t[0] + ((e.clientX - r.left) / Math.max(1, r.width - 1)) * (G.t[G.n - 1] - G.t[0]);
    let lo = 0, hi = G.n - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (G.t[mid] <= when) lo = mid;
      else hi = mid - 1;
    }
    play(false);
    setStep(lo);
  }

  async function toggleGrowth(on) {
    if (on && !G) {
      try {
        await loadGrowth();
      } catch (e) {
        return;
      }
    }
    S.growth = on && G !== null;
    $('growth').hidden = !S.growth;
    if (S.growth) {
      G.back = S.view;
      if (D.layouts.repo && S.view !== 'repo') setView('repo', true);
      setStep(G.at);
    } else if (G) {
      play(false);
      if (G.back && G.back !== S.view) setView(G.back, true);
    }
    fit();
    sync();
  }

  function drawGrowth(a) {
    // a package as it stood at this step: filled as far as its lines then, in the colours of who added them
    const s = cam.s, x = X(a.x), y = Y(a.y), w = a.w * s, h = a.h * s, u = G.unit.get(a.unit), i = G.at;
    const lines = u === undefined ? 0 : G.size[u][i], held = move && move.a === a, now = u !== undefined && G.touched[i].has(u);
    ctx.globalAlpha = lines > 0 ? 1 : 0.3;
    ctx.fillStyle = '#15181c';
    ctx.fillRect(x, y, w, h);
    if (lines > 0) {
      const full = Math.max(2, (h * lines) / G.peak[u]);
      let sum = 0, top = y + h;
      for (const p of G.order) sum += G.who[u][p][i];
      for (const p of G.order) {
        const part = sum > 0 ? (full * G.who[u][p][i]) / sum : 0;
        if (part <= 0) continue;
        ctx.fillStyle = mix('#2a2f36', G.colour[p], 0.8);
        ctx.fillRect(x, top - part, w, part);
        top -= part;
      }
      if (sum <= 0) (ctx.fillStyle = '#3d444e'), ctx.fillRect(x, y + h - full, w, full);
    }
    ctx.strokeStyle = held || now ? '#ffffff' : C.areaLine;
    ctx.lineWidth = held || now ? 2 : 1;
    ctx.strokeRect(x + 0.5, y + 0.5, w - 1, h - 1);
    ctx.globalAlpha = 1;
  }

  function drawArea(a) {
    if (growthOn()) return drawGrowth(a);
    const s = cam.s, x = X(a.x), y = Y(a.y), w = a.w * s, h = a.h * s, block = S.depth === 1 && !a.stub, held = move && move.a === a;
    let fill = C.area, alpha = a.lit ? (a.done ? faint()[block ? 2 : 1] : 1) : (a.stub ? 0.3 : 0.07) + (a.stub ? 0.7 : 0.93) * S.context;
    if (block) {
      // depth "packages": one block per package, as large as its code
      fill = a.lit ? '#3d444e' : '#1c2025';
      if (S.authors) {
        if (a.au >= 0) fill = mix('#2a2f36', authorColour(a.au), 0.3 + 0.6 * a.ap);
        if (S.only >= 0 && a.au !== S.only) alpha *= 0.25;
      } else if (S.folders) fill = mix('#1c2025', folderColour(a.band), a.lit ? 0.68 : 0.3);
      else if (a.lit && S.colours) fill = a.fresh ? C.added : mix('#3d444e', C.changed, Math.min(0.5, 0.05 + (a.plus + a.minus) / Math.max(1, a.rows)));
    }
    ctx.globalAlpha = alpha;
    ctx.fillStyle = fill;
    ctx.fillRect(x, y, w, h);
    if (block && S.ai && a.aiShare > 0) hatch(x, y + h - Math.min(18, h * 0.25), Math.max(6, w * a.aiShare), Math.min(18, h * 0.25), 2);
    const tone = S.folders ? folderColour(a.band) : null;
    ctx.strokeStyle = held ? '#ffffff' : block && a.lit ? C.farLit : tone || C.areaLine;
    ctx.lineWidth = held ? 2 : 1;
    if (tone && !held && !(block && a.lit)) ctx.globalAlpha = alpha * 0.5;
    if (a.stub) ctx.setLineDash([4, 4]);
    ctx.strokeRect(x + 0.5, y + 0.5, w - 1, h - 1);
    ctx.setLineDash([]);
    if (tone && !a.stub) {
      // the folder's colour along the top edge of each of its packages
      ctx.globalAlpha = alpha * 0.9;
      ctx.fillStyle = tone;
      ctx.fillRect(x, y, w, Math.max(2, Math.min(5, 10 * s)));
    }
    ctx.globalAlpha = 1;
  }

  function drawGroups(a) {
    // a sub-folder with several files: a line over its columns, and its name
    const s = cam.s, cw = K.CW * s;
    if (cw < 9 || !a.groups.length) return;
    const fs = Math.min(11, K.AREA_HDR * s * 0.42);
    ctx.strokeStyle = '#4b535e';
    ctx.lineWidth = 1;
    for (const g of a.groups) {
      for (let c = g.c0; c <= g.c1; ) {
        const end = Math.min(g.c1, c - (c % a.cpr) + a.cpr - 1);
        const x0 = X(colX(a, c)), x1 = X(colX(a, end) + K.CW), y = Y(colY(a, c)) - Math.max(2.5, 4 * s);
        ctx.beginPath();
        ctx.moveTo(x0, y + 3);
        ctx.lineTo(x0, y);
        ctx.lineTo(x1, y);
        ctx.lineTo(x1, y + 3);
        ctx.stroke();
        if (c === g.c0 && fs >= 7.5) {
          const room = Math.floor((x1 - x0 - 6) / (fs * 0.61)), text = g.name + '/';
          if (room >= 3) {
            ctx.font = `${fs}px ${MONO}`;
            const shown = text.length > room ? text.slice(0, room - 1) + '…' : text;
            ctx.fillStyle = C.area;
            ctx.fillRect(x0 + 5, y - fs * 0.6, shown.length * fs * 0.61 + 6, fs * 1.2);
            ctx.fillStyle = '#9aa3ae';
            ctx.fillText(shown, x0 + 8, y + fs * 0.34);
          }
        }
        c = end + 1;
      }
    }
  }

  function halo(text, x, y, colour) {
    ctx.lineWidth = 3;
    ctx.strokeStyle = 'rgba(8,9,11,.9)';
    ctx.lineJoin = 'round';
    ctx.strokeText(text, x, y);
    ctx.fillStyle = colour;
    ctx.fillText(text, x, y);
  }

  function drawLabels(seen) {
    // a package's name stands above its block; one too long for a narrow block runs on over free room, or rises on a pole above its neighbours' names
    const s = cam.s, strip = K.TITLE * s, gap = K.AREA_GAP * s, far = strip * 0.42 < 8.5, late = [], wider = [], put = [];
    const boxes = seen.map((a) => [X(a.x), Y(a.y), X(a.x) + a.w * s, Y(a.y) + a.h * s, a]);
    const hit = (r, t) => r[0] < t[2] && r[2] > t[0] && r[1] < t[3] && r[3] > t[1];
    const free = (r, own, but) => !put.some((p) => p !== but && (hit(r, p.r) || (p.pole && hit(r, p.pole)))) && !(own && boxes.some((t) => t[4] !== own && hit(r, t)));
    // a name claims its letters and most of one more, so two names never read as one
    const rect = (x, base, n, size) => [x - 2, base - size * 0.74, x + (n + 0.75) * size * 0.61, base + size * 0.22];
    const born = (a) => G.unit.has(a.unit) && G.size[G.unit.get(a.unit)][G.at] > 0;
    const alphaOf = (a) => (growthOn() ? (born(a) ? 1 : 0.22) : a.lit ? (a.done ? faint()[3] : 1) : (a.stub ? 0.4 : 0.12) + (a.stub ? 0.6 : 0.88) * S.context);
    const fs = far ? 10 : Math.min(20, strip * 0.42), ch = fs * 0.61, drop = Math.max(4, Math.min(12, strip * 0.2));
    const up = Math.min(fs, Math.max(9.5, strip * 0.36)); // the size of a raised name
    const tickOf = (a) => (a.done ? '✓ ' : '');
    const place = (a, x, base, size, prefix, label, pole) => {
      const tick = tickOf(a), p = { a, x, base, size, tick, prefix, label, pole, r: rect(x, base, tick.length + prefix.length + label.length, size) };
      put.push(p);
      return p;
    };
    for (const a of seen) {
      const x = X(a.x), y = Y(a.y), w = a.w * s, n = tickOf(a).length + a.name.length;
      if (far) {
        // from very far the name is laid over the block, like a map
        if (a.h * s < 13) continue;
        if (n <= Math.floor((w - 4) / ch)) place(a, x + 3, y + fs + 1, fs, '', a.name);
        else late.push(a);
        continue;
      }
      const room = (w + gap - 2) / ch - 0.75, prefix = a.unit.startsWith(a.band + '/') ? a.band + '/' : '';
      if (prefix.length + n <= room) place(a, x, y - drop, fs, prefix, a.name);
      else if (n > room) late.push(a);
      else if (prefix) wider.push(place(a, x, y - drop, fs, '', a.name));
      else place(a, x, y - drop, fs, '', a.name);
    }
    // right to left, so a run of narrow blocks steps up towards the left and no pole crosses a name
    for (const a of late.sort((p, q) => q.x - p.x || p.y - q.y)) {
      const x = X(a.x), y = Y(a.y), w = a.w * s, h = a.h * s, n = tickOf(a).length + a.name.length;
      let done = false;
      if (far) {
        const lines = Math.min(6, Math.floor((h - 2) / (fs + 2))), room = Math.floor((w - 4) / ch) - tickOf(a).length;
        for (let k = 0; k < lines && !done; k++) {
          const base = y + fs + 1 + k * (fs + 2);
          if (free(rect(x + 3, base, n, fs), a)) place(a, x + 3, base, fs, '', a.name), (done = true); // only over empty ground
        }
        if (!done && room >= 3) place(a, x + 3, y + fs + 1, fs, '', a.name.slice(0, room - 1) + '…');
        continue;
      }
      const base = y - drop, prefix = a.unit.startsWith(a.band + '/') ? a.band + '/' : '';
      if (prefix && free(rect(x, base, n + prefix.length, fs), a)) place(a, x, base, fs, prefix, a.name), (done = true);
      else if (free(rect(x, base, n, fs), a)) place(a, x, base, fs, '', a.name), (done = true);
      for (let k = 1; k <= 4 && !done; k++) {
        const b = base - fs * 1.05 - 1 - (k - 1) * up * 1.22, pole = [x - 1, b, x + 2, y];
        if (free(rect(x, b, n, up), a) && free(pole)) place(a, x, b, up, '', a.name, pole), (done = true);
      }
      const room = Math.floor((w + gap * 0.5) / ch) - tickOf(a).length;
      if (!done && room >= 2) place(a, x, base, fs, '', a.name.slice(0, room - 1) + '…');
    }
    // a name that stands without its folder gets it back where the room beside it stayed free
    for (const p of wider.sort((p, q) => p.a.x - q.a.x || p.a.y - q.a.y)) {
      const prefix = p.a.band + '/', r = rect(p.x, p.base, p.tick.length + prefix.length + p.label.length, fs);
      if (free(r, p.a, p)) (p.prefix = prefix), (p.r = r);
    }
    for (const p of put) {
      const a = p.a, bright = a.lit || a.stub ? '#e6edf3' : '#aab3be', cw = p.size * 0.61;
      ctx.globalAlpha = alphaOf(a);
      if (far) {
        ctx.font = `600 ${fs}px ${MONO}`;
        halo(p.tick + p.label, p.x, p.base, '#c3ccd6');
        continue;
      }
      ctx.font = `700 ${p.size}px ${MONO}`;
      ctx.fillStyle = bright;
      if (p.tick) ctx.fillText(p.tick, p.x, p.base);
      if (p.prefix) {
        ctx.fillStyle = S.folders ? folderColour(a.band) : C.band;
        ctx.fillText(p.prefix, p.x + p.tick.length * cw, p.base);
        ctx.fillStyle = bright;
      }
      ctx.fillText(p.label, p.x + (p.tick.length + p.prefix.length) * cw, p.base);
      if (p.pole) (ctx.globalAlpha *= 0.55), ctx.fillRect(p.x, p.base + 3, 1, p.pole[3] - p.base - 3);
    }
    for (const a of seen) {
      const x = X(a.x), y = Y(a.y), w = a.w * s, h = a.h * s;
      if (growthOn()) {
        if (born(a) && w >= 84 && h >= (far ? 44 : 30)) {
          // from far the name is laid over the block's first line, so the count goes under it
          ctx.globalAlpha = 1;
          ctx.font = `12px ${MONO}`;
          halo(`${G.size[G.unit.get(a.unit)][G.at].toLocaleString()} lines`, x + (far ? 3 : 8), y + (far ? 28 : 18), '#e6edf3');
        }
      } else if (S.depth === 1 && a.lit && !S.authors && w >= 110 && h >= 52) {
        ctx.globalAlpha = alphaOf(a);
        ctx.font = `12px ${MONO}`;
        ctx.fillStyle = S.folders || (S.colours && (a.fresh || (a.plus + a.minus) / Math.max(1, a.rows) > 0.3)) ? 'rgba(0,0,0,.82)' : '#c9d1d9';
        ctx.fillText(`${a.lit} of ${a.files.length} files`, x + 10, y + 24);
        ctx.fillText(`+${a.plus} −${a.minus}`, x + 10, y + 41);
      }
    }
    ctx.globalAlpha = 1;
  }

  function drawOwners() {
    // the names an arrangement left above its parts; they belong to the view and stay where they were put
    if (!L.labels || !L.labels.length) return;
    const fs = Math.max(12, Math.min(32, OWNER_ROOM * 0.36 * cam.s)), all = PEOPLE.reduce((sum, p) => sum + p.lines, 0);
    ctx.font = `700 ${fs}px ${MONO}`;
    for (const note of L.labels) {
      const person = note.kind === 'owner' ? PEOPLE[note.who] : null;
      ctx.fillStyle = person ? authorColour(note.who) : '#e6edf3';
      ctx.fillText(note.t + (person && S.view === 'repo' ? ` · ${Math.round((100 * person.lines) / all)}% of the lines` : ''), X(note.x), Y(note.y));
    }
  }

  // the mark for code that meets a model: hatching, which sits on top of any colour
  const HATCH = (() => {
    const tile = document.createElement('canvas');
    tile.width = tile.height = 8;
    const g = tile.getContext('2d');
    for (const [colour, shift] of [['rgba(0,0,0,.45)', 1], ['rgba(255,255,255,.8)', 0]]) {
      g.strokeStyle = colour;
      g.lineWidth = 1.3;
      g.beginPath();
      for (const o of [-8, 0, 8]) (g.moveTo(o - 1 + shift, 9), g.lineTo(o + 9 + shift, -1));
      g.stroke();
    }
    return ctx.createPattern(tile, 'repeat');
  })();

  function hatch(x, y, w, h, level) {
    if (level === 2) {
      ctx.fillStyle = HATCH;
      ctx.fillRect(x, y, w, h);
    } else if (level === 1 && h >= 3) {
      ctx.strokeStyle = 'rgba(255,255,255,.75)';
      ctx.lineWidth = 1;
      ctx.setLineDash([1.5, 3]);
      ctx.strokeRect(x + 1.5, y + 1.5, w - 3, h - 3);
      ctx.setLineDash([]);
    }
  }

  function drawGround() {
    // a faint grid of dots, to line things up and to remember places by
    const s = cam.s, step = [200, 1000, 5000].find((g) => g * s >= 26);
    if (!step) return;
    ctx.fillStyle = 'rgba(255,255,255,.10)';
    const fx = Math.floor(cam.x / step) * step, fy = Math.floor(cam.y / step) * step;
    for (let wx = fx; (wx - cam.x) * s < W; wx += step) for (let wy = fy; (wy - cam.y) * s < Hh; wy += step) ctx.fillRect(Math.round(X(wx)), Math.round(Y(wy)), 1.5, 1.5);
  }

  function drawFile(a, f, q0) {
    const s = cam.s, cw = K.CW * s, lit = f.st !== '=';
    const qEnd = q0 + K.HDR + f.n;
    if (!lit && S.context < 0.03) return;
    alpha0 = ctx.globalAlpha = lit ? (seen(f) ? faint()[0] : 1) : S.context;
    if (S.depth === 2 && cw >= 6) {
      drawFileBlock(a, f, q0, qEnd, cw, lit);
      alpha0 = ctx.globalAlpha = 1;
      return;
    }
    if (cw < 6) {
      // far: a file is one flat plot
      let colour = lit ? C.farLit : C.far;
      if (S.authors) colour = f.au >= 0 ? mix(C.far, authorColour(f.au), S.only >= 0 && f.au !== S.only ? 0.12 : 0.8) : C.far;
      else if (lit && S.colours && f.st === 'A') colour = C.added;
      else if (lit && S.colours && f.st === 'D') colour = mix(C.bg, C.removed, 0.55);
      ctx.fillStyle = colour;
      flow(a, q0, qEnd, (x, y, w, h) => ctx.fillRect(x, y, Math.max(w, 1), Math.max(h, 1)));
      if (S.ai && f.ai === 2) flow(a, q0, qEnd, (x, y, w, h) => hatch(x, y, Math.max(w, 1), Math.max(h, 1), 2));
      if (S.marks && f.r === 1) {
        ctx.fillStyle = C.risk;
        flow(a, q0, Math.min(qEnd, q0 + K.HDR), (x, y, w) => ctx.fillRect(x, y, Math.max(w, 1.5), 2));
      }
      alpha0 = ctx.globalAlpha = 1;
      return;
    }
    ctx.fillStyle = lit && S.view === 'repo' ? C.plotLit : C.plot;
    flow(a, q0 + K.HDR, qEnd, (x, y, w, h) => ctx.fillRect(x, y, w, h));
    ctx.fillStyle = lit && S.view === 'repo' ? '#2a3038' : '#20252c';
    gaps(a, q0, qEnd, (x, y, w, h) => ctx.fillRect(x, y, w, h));
    drawHeader(a, f, q0, cw, lit);
    drawBlocks(a, f, q0, cw);
    if (S.depth >= 4) drawRows(a, f, q0, cw);
    for (const [b, bx, y, bw, hh, fill, dark] of f._named) {
      // names go on last, on a patch of the brick's own colour, so the rows under them do not show through
      const fs = Math.min(10.5, hh * 0.7), room = Math.floor((bw - 8) / (fs * 0.61));
      if (room < 4) continue;
      const short = b[BN].slice(b[BN].lastIndexOf('.') + 1), text = short.length > room ? short.slice(0, room - 1) + '…' : short;
      ctx.font = `${fs}px ${MONO}`;
      ctx.fillStyle = fill;
      ctx.fillRect(bx + 4.5, y + 1, text.length * fs * 0.61 + 5, Math.min(hh - 2, fs + 3));
      ctx.fillStyle = dark ? 'rgba(0,0,0,.8)' : 'rgba(255,255,255,.66)';
      ctx.fillText(text, bx + 6, y + fs + 0.5);
    }
    if (lit && S.view === 'repo') {
      ctx.strokeStyle = C.farLit;
      ctx.lineWidth = 1;
      flow(a, q0 + K.HDR, qEnd, (x, y, w, h) => ctx.strokeRect(x - 1.5, y - 0.5, w + 3, h + 1));
    }
    alpha0 = ctx.globalAlpha = 1;
  }

  function drawFileBlock(a, f, q0, qEnd, cw, lit) {
    // depth "files": one block per file, as large as its lines, its columns joined into one piece
    const s = cam.s, from = q0 + K.HDR, absent = S.mode === 'after' ? f.st === 'D' : f.st === 'A';
    let fill = lit ? '#4a525d' : S.view === 'repo' ? C.dim[0] : C.brick[0], edge = null;
    if (S.authors) {
      if (f.au >= 0) fill = mix('#2a2f36', authorColour(f.au), S.only >= 0 && f.au !== S.only ? 0.08 : 0.3 + (0.7 * f.ap) / 100);
    } else if (lit && S.colours) {
      if (f.st === 'A') fill = C.added;
      else if (f.st === 'D') fill = C.removed;
      else (fill = mix('#4a525d', C.changed, Math.min(0.9, 0.05 + (f.a + f.d) / Math.max(1, f.n)))), (edge = C.changed);
    }
    if (absent) {
      ctx.strokeStyle = ctx.fillStyle = S.colours && !S.authors ? fill : C.ghost;
      ctx.setLineDash([4, 3]);
      ctx.lineWidth = 1;
      flow(a, from, qEnd, (x, y, w, h) => {
        ctx.globalAlpha = alpha0 * 0.14;
        ctx.fillRect(x, y, w, h);
        ctx.globalAlpha = alpha0 * 0.9;
        ctx.strokeRect(x + 0.5, y + 0.5, w - 1, Math.max(h - 1, 1));
      });
      ctx.setLineDash([]);
      ctx.globalAlpha = alpha0;
    } else {
      ctx.fillStyle = fill;
      flow(a, from, qEnd, (x, y, w, h) => ctx.fillRect(x, y, w, Math.max(h, 1)));
      gaps(a, q0, qEnd, (x, y, w, h) => ctx.fillRect(x - 0.5, y, w + 0.5, h));
      if (S.ai && f.ai) flow(a, from, qEnd, (x, y, w, h) => hatch(x, y, w, Math.max(h, 1), f.ai));
      if (edge) {
        ctx.fillStyle = edge;
        flow(a, from, qEnd, (x, y, w, h, first) => first && ctx.fillRect(x, y, Math.max(2, 2.5 * s), Math.max(h, 1)));
      }
    }
    drawHeader(a, f, q0, cw, lit);
  }

  function drawHeader(a, f, q0, cw, lit) {
    const hh = K.HDR * K.RH * cam.s, done = lit && seen(f);
    if (done) ctx.globalAlpha = 0.6;
    flow(a, q0, q0 + K.HDR, (x, y, w) => {
      if (S.marks && f.r) {
        ctx.fillStyle = f.r === 1 ? C.risk : C.ghost;
        ctx.fillRect(x, y + hh - 2.5, w, f.r === 1 ? 2 : 1);
      }
      if (hh < 7.5 || cw < 44) return;
      const fs = Math.min(12, hh * 0.72);
      ctx.font = `${lit ? 600 : 400} ${fs}px ${MONO}`;
      ctx.fillStyle = lit ? C.text : C.textDim;
      const sign = (done ? '✓ ' : '') + (f.st === 'A' ? '+ ' : f.st === 'D' ? '− ' : f.st === 'R' ? '→ ' : '');
      let tail = '';
      if (S.marks && f.t >= 0) tail = f.t ? ' ✓' : ' ○';
      const room = Math.max(3, Math.floor(w / (fs * 0.61)) - sign.length - tail.length);
      const rel = f.p.startsWith(a.unit + '/') ? f.p.slice(a.unit.length + 1) : f.p.slice(f.p.lastIndexOf('/') + 1);
      const name = rel.length > room ? '…' + rel.slice(rel.length - room + 1) : rel;
      ctx.fillText(sign + name + tail, x, y + hh * 0.5 + fs * 0.36);
      const delta = lit && (f.a || f.d) ? `+${f.a} −${f.d}` : '';
      if (delta && (sign + name + tail).length * fs * 0.61 + delta.length * fs * 0.55 + 14 < w) {
        ctx.font = `${fs * 0.9}px ${MONO}`;
        ctx.fillStyle = C.textDim;
        ctx.fillText(delta, x + w - delta.length * fs * 0.55, y + hh * 0.5 + fs * 0.36);
      }
    });
    ctx.globalAlpha = alpha0;
  }

  function drawBlocks(a, f, q0, cw) {
    const s = cam.s, rh = K.RH * s, labels = (S.depth < 4 || rh < 9) && cw >= 78, lit = f.st !== '=';
    const gap = Math.min(2, Math.max(0.5, 0.7 * s));
    const named = [], fade = S.depth >= 4 ? Math.max(0, Math.min(1, (rh - 5) / 5)) : 0;
    f._named = named;
    for (const b of f.B) {
      const sp = spanOf(b);
      if (!sp) continue;
      const inset = Math.min(b[TD], 6) * 3 * s, st = b[BS], rows = sp[1] - sp[0];
      if (sp[2]) {
        ctx.strokeStyle = S.colours && !S.authors ? statusColour(st) : C.ghost;
        ctx.globalAlpha = alpha0 * (S.mode === 'after' ? 0.9 : 0.45);
        ctx.lineWidth = 1;
        ctx.setLineDash(rh * rows > 8 ? [3, 2] : []);
        ctx.fillStyle = ctx.strokeStyle;
        const veil = ctx.globalAlpha * 0.16, line = ctx.globalAlpha;
        flow(a, q0 + K.HDR + sp[0], q0 + K.HDR + sp[1], (x, y, w, h, first, last) => {
          const hh = Math.max(h - (last ? gap : 0), 1);
          // what is not there: a veil of its colour inside a dashed edge
          ctx.globalAlpha = veil;
          ctx.fillRect(x + inset, y, w - inset, hh);
          ctx.globalAlpha = line;
          if (hh < 2.2) ctx.strokeRect(x + inset, y + 0.5, w - inset, 0.01);
          else ctx.strokeRect(x + inset + 0.5, y + 0.5, w - inset - 1, hh - 1);
        });
        ctx.setLineDash([]);
        ctx.globalAlpha = alpha0;
        continue;
      }
      // what the change left alone fades with the context slider
      const still = lit && (st === 0 || st === 7) && S.context < 1;
      if (still && S.context < 0.03) continue;
      ctx.globalAlpha = alpha0 * (still ? S.context : 1) * (S.authors && S.only >= 0 && b[AU] !== S.only ? 0.18 : 1);
      if (b[BK] === 5) {
        // a file that is not code: a sheet with an edge, its lines drawn on it
        const edge = S.colours && S.mode === 'after' && st === 2 ? C.added : S.colours && S.mode === 'before' && st === 3 ? C.removed : '#3a414b';
        ctx.strokeStyle = edge;
        ctx.lineWidth = 1;
        flow(a, q0 + K.HDR + sp[0], q0 + K.HDR + sp[1], (x, y, w, h) => {
          ctx.fillStyle = '#181b20';
          ctx.fillRect(x, y, w, h);
          ctx.strokeRect(x + 0.5, y + 0.5, w - 1, Math.max(h - 1, 1));
        });
        continue;
      }
      let fill = brickColour(f, b, rows);
      const tinted = (S.colours || S.authors) && fill !== (S.view === 'repo' && f.st === '=' ? C.dim : C.brick)[b[BK]];
      const edge = tinted ? (S.mode === 'after' || st === 1 ? statusColour(st) : statusColour(st)) : null;
      // close enough to read the code, a brick turns into a dark panel with its colour kept on the edge
      if (fade > 0) fill = mix(fill, '#15181c', fade * (tinted ? 0.84 : 0.5));
      const bright = tinted && fade < 0.45 && st !== 1;
      flow(a, q0 + K.HDR + sp[0], q0 + K.HDR + sp[1], (x, y, w, h, first, last) => {
        const hh = Math.max(h - (last ? gap : 0), 0.8), bx = x + inset, bw = w - inset;
        ctx.fillStyle = fill;
        if (hh >= 9 && bw >= 30) {
          const r = Math.min(3, hh / 4);
          ctx.beginPath();
          ctx.roundRect(bx, y, bw, hh, [first ? r : 0, first ? r : 0, last ? r : 0, last ? r : 0]);
          ctx.fill();
        } else ctx.fillRect(bx, y, bw, hh);
        if (S.ai && b[AI]) hatch(bx, y, bw, hh, b[AI]);
        if (edge && (st === 1 || fade > 0)) {
          ctx.fillStyle = edge;
          ctx.fillRect(bx, y + (first && hh >= 9 ? 1.5 : 0), Math.max(2, Math.min(4, 2.5 * s)), hh - (first && hh >= 9 ? 1.5 : 0) - (last && hh >= 9 ? 1.5 : 0));
        }
        if (hh >= 7 && b[BK] !== 3) {
          ctx.fillStyle = 'rgba(255,255,255,.10)';
          ctx.fillRect(bx + 2, y, bw - 4, 1);
          ctx.fillStyle = 'rgba(0,0,0,.30)';
          ctx.fillRect(bx + 2, y + hh - 1, bw - 4, 1);
        }
        if (first && labels && b[BK] <= 2 && hh >= 11 && !(still && S.context < 0.5)) named.push([b, bx, y, bw, hh, fill, bright]);
      });
      ctx.globalAlpha = alpha0;
    }
  }

  function drawRows(a, f, q0, cw) {
    const R = f.R, s = cam.s, rh = K.RH * s;
    if (!R || rh < 1.1) return;
    const textMode = rh >= 9, after = S.mode === 'after';
    const stat = R.s, ind = R.i, len = R.l, txt = R.t;
    const qa = q0 + K.HDR, qb = qa + f.n;
    const c0 = Math.floor(qa / K.H), c1 = Math.floor((qb - 1) / K.H);
    let chars = 0;
    if (textMode) {
      const fs = rh * 0.78;
      ctx.font = `${fs.toFixed(2)}px ${MONO}`;
      chars = Math.floor((cw - 3) / (fs * 0.602));
    }
    for (let c = c0; c <= c1; c++) {
      const sx = (colX(a, c) - cam.x) * s;
      if (sx > W || sx + cw < 0) continue;
      const colTop = (colY(a, c) - cam.y) * s;
      const topRow = Math.floor(-colTop / rh), botRow = Math.ceil((Hh - colTop) / rh);
      const from = Math.max(qa, c * K.H, c * K.H + topRow), to = Math.min(qb, (c + 1) * K.H, c * K.H + botRow);
      for (let q = from; q < to; q++) {
        const r = q - qa, ch = stat.charCodeAt(r);
        if (!after && ch === 43) continue; // a line that does not exist yet
        const y = colTop + (q - c * K.H) * rh;
        const colour = !S.colours ? (ch === 45 && after ? 'rgba(255,255,255,.09)' : C.row) : ch === 43 ? C.rowAdd : ch === 45 ? C.rowDel : C.row;
        if (ind[r] > 4 && len[r] && !(after && ch === 45)) {
          ctx.fillStyle = textMode ? 'rgba(0,0,0,.16)' : 'rgba(0,0,0,.34)';
          ctx.fillRect(sx + 6 * s, y, Math.min(ind[r] - 2, K.CW - 6) * s, rh + 0.5);
        }
        if (textMode) {
          const line = txt[r];
          if (!line) continue;
          ctx.fillStyle = !S.colours ? (ch === 45 && after ? 'rgba(255,255,255,.28)' : 'rgba(255,255,255,.7)') : ch === 43 ? '#e3f4ff' : ch === 45 ? 'rgba(255,196,110,.75)' : 'rgba(255,255,255,.62)';
          if (ch !== 61 && S.colours) {
            ctx.save();
            ctx.globalAlpha = 0.16;
            ctx.fillStyle = ch === 43 ? C.added : C.removed;
            ctx.fillRect(sx, y, cw, rh);
            ctx.restore();
            ctx.fillStyle = ch === 43 ? '#e3f4ff' : 'rgba(255,196,110,.8)';
          }
          ctx.fillText(line.length > chars ? line.slice(0, chars) : line, sx + 6, y + rh * 0.78);
        } else {
          const l = len[r];
          if (!l) continue;
          const i = ind[r], w = Math.min(l, K.CW - i - 2) * s;
          if (w <= 0) continue;
          ctx.fillStyle = colour;
          ctx.fillRect(sx + (i + 2) * s, y + rh * 0.2, w, Math.max(1, rh * 0.58));
        }
      }
    }
  }

  function drawEdges() {
    const strength = Math.max(0, Math.min(1, (3.2 - cam.s / fitS) / 1.4));
    if (!strength) return;
    for (const e of D.edges) {
      const ia = unitArea.get(e.from), ib = unitArea.get(e.to);
      if (ia === undefined || ib === undefined) continue;
      const A = L.areas[ia], B = L.areas[ib];
      const plus = e.mods.filter((m) => m[2] === '+').length, minus = e.mods.length - plus;
      const x0 = X(A.x + A.w * 0.5), y0 = Y(A.y), x1 = X(B.x + B.w * 0.5), y1 = Y(B.y);
      const lift = Math.max(26, Math.min(170, Math.hypot(x1 - x0, y1 - y0) * 0.2));
      ctx.beginPath();
      ctx.moveTo(x0, y0);
      ctx.bezierCurveTo(x0, y0 - lift, x1, y1 - lift, x1, y1);
      ctx.strokeStyle = !S.colours ? '#aab3be' : plus >= minus ? C.added : C.removed;
      ctx.globalAlpha = 0.6 * strength * (A.done ? 0.2 : 1);
      ctx.lineWidth = Math.min(3.5, 0.8 + e.mods.length * 0.45) + (e.before === 0 ? 1.5 : 0);
      ctx.stroke();
      ctx.fillStyle = ctx.strokeStyle;
      ctx.beginPath();
      ctx.moveTo(x1, y1 + 1);
      ctx.lineTo(x1 - 5, y1 - 8);
      ctx.lineTo(x1 + 5, y1 - 8);
      ctx.fill();
      ctx.beginPath();
      ctx.arc(x0, y0, e.before === 0 ? 4.5 : 2.5, 0, 6.3);
      ctx.fill();
      ctx.globalAlpha = 1;
    }
  }

  function outline(p, colour, width) {
    if (!p || !p.f) return;
    const a = L.areas[p.ai];
    ctx.strokeStyle = colour;
    ctx.lineWidth = width;
    if (p.b) {
      const sp = spanOf(p.b);
      if (!sp) return;
      const inset = Math.min(p.b[TD], 6) * 3 * cam.s;
      flow(a, p.q0 + K.HDR + sp[0], p.q0 + K.HDR + sp[1], (x, y, w, h) =>
        ctx.strokeRect(x + inset - 0.5, y - 0.5, w - inset + 1, Math.max(h, 2) + 1));
    } else {
      flow(a, p.q0, p.q0 + K.HDR + p.f.n, (x, y, w, h) => ctx.strokeRect(x - 1.5, y - 1.5, w + 3, h + 3));
    }
  }

  function locate(fi, bi) {
    const at = L.place[fi];
    if (!at) return null;
    return { ai: at[0], a: L.areas[at[0]], q0: at[1], f: F[fi], fi, b: bi >= 0 ? F[fi].B[bi] : null, bi };
  }

  function anchor(p) {
    // screen point of a block's first row
    const b = p.b, r = b[A0] >= 0 ? b[A0] : b[B0], q = p.q0 + K.HDR + r, c = Math.floor(q / K.H);
    return [X(colX(p.a, c) + K.CW / 2), Y(colY(p.a, c) + (q - c * K.H) * K.RH)];
  }

  function drawLink(p) {
    if (!p || !p.b || p.b[LF] < 0) return;
    const other = locate(p.b[LF], p.b[LB]);
    if (!other) return;
    const saved = S.mode;
    const [x0, y0] = anchor(p), [x1, y1] = anchor(other);
    ctx.strokeStyle = S.colours ? statusColour(p.b[BS]) || C.text : C.text;
    ctx.lineWidth = 1.5;
    ctx.setLineDash([5, 3]);
    ctx.beginPath();
    ctx.moveTo(x0, y0);
    ctx.lineTo(x1, y1);
    ctx.stroke();
    ctx.setLineDash([]);
    S.mode = other.b[A0] >= 0 ? 'after' : saved;
    outline(other, ctx.strokeStyle, 1.5);
    S.mode = saved;
  }

  const X = (wx) => (wx - cam.x) * cam.s, Y = (wy) => (wy - cam.y) * cam.s;

  function draw() {
    dirty = false;
    const s = cam.s;
    ctx.fillStyle = C.bg;
    ctx.fillRect(0, 0, W, Hh);
    ctx.textBaseline = 'alphabetic';
    const x0 = cam.x, y0 = cam.y, x1 = cam.x + W / s, y1 = cam.y + Hh / s, seen = [];
    drawGround();
    for (const a of L.areas) {
      if (a.x > x1 || a.x + a.w < x0 || a.y > y1 || a.y + a.h < y0 - K.TITLE) continue;
      seen.push(a);
      drawArea(a);
    }
    if (S.imports && !growthOn()) drawEdges();
    if (S.depth > 1 && !growthOn()) {
      for (const a of seen) {
        for (const fi of a.files) drawFile(a, F[fi], L.place[fi][1]);
        drawGroups(a);
      }
    }
    drawLabels(seen);
    drawOwners();
    if (move) {
      // the lines a dragged area has caught on
      ctx.fillStyle = C.added;
      if (move.gx) ctx.fillRect(Math.round(X(move.a.x)), 0, 1, Hh);
      if (move.gy) ctx.fillRect(0, Math.round(Y(move.a.y)), W, 1);
    }
    if (sel) outline(sel, '#ffffff', 2);
    if (hover && hover.f) {
      outline(hover, 'rgba(255,255,255,.85)', 1);
      drawLink(hover);
    }
    if (sel) drawLink(sel);
  }

  // ---------------------------------------------------------------- camera

  function frame() {
    if (anim) {
      const t = Math.min(1, (performance.now() - anim.t0) / anim.ms), e = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
      cam.s = anim.from.s + (anim.to.s - anim.from.s) * e;
      cam.x = anim.from.x + (anim.to.x - anim.from.x) * e;
      cam.y = anim.from.y + (anim.to.y - anim.from.y) * e;
      if (t >= 1) anim = null;
      dirty = true;
    }
    if (dirty) draw();
    requestAnimationFrame(frame);
  }

  function target(x0, y0, x1, y1, pad) {
    const leftPad = $('summary').hidden ? 20 : 280, topPad = 52, right = $('detail').hidden ? 20 : $('detail').offsetWidth + 20;
    const w = Math.max(50, W - leftPad - right), h = Math.max(50, Hh - topPad - 50);
    const s = Math.min(w / (x1 - x0 + 2 * pad), h / (y1 - y0 + 2 * pad), 14);
    return { s, x: x0 - pad - (leftPad + (w - (x1 - x0 + 2 * pad) * s) / 2) / s, y: y0 - pad - (topPad + (h - (y1 - y0 + 2 * pad) * s) / 2) / s };
  }

  function fly(to, ms = 240) {
    anim = { from: { ...cam }, to, t0: performance.now(), ms };
  }

  function fit(instant) {
    const [bx0, by0, bx1, by1] = L.box;
    let to = target(bx0, by0, bx1, by1, 40);
    // room above the first row for the import lines, which rise a fixed height on the screen
    if (growthOn()) to = target(bx0, by0, bx1, by1 + 170 / to.s, 40); // room for the chart under the picture
    else if (S.imports && D.edges.length) to = target(bx0, by0 - 110 / to.s, bx1, by1, 40);
    fitS = to.s;
    if (instant) Object.assign(cam, to), (dirty = true);
    else fly(to);
  }

  function zoomAt(px, py, factor) {
    const s = Math.max(fitS * 0.4, Math.min(16, cam.s * factor));
    const wx = px / cam.s + cam.x, wy = py / cam.s + cam.y;
    cam.s = s;
    cam.x = wx - px / s;
    cam.y = wy - py / s;
    anim = null;
    dirty = true;
  }

  function resize() {
    const dpr = window.devicePixelRatio || 1;
    W = window.innerWidth;
    Hh = window.innerHeight;
    cv.width = Math.round(W * dpr);
    cv.height = Math.round(Hh * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    dirty = true;
  }

  // ---------------------------------------------------------------- picking

  function pick(px, py) {
    const wx = px / cam.s + cam.x, wy = py / cam.s + cam.y;
    for (let ai = 0; ai < L.areas.length; ai++) {
      const a = L.areas[ai];
      if (wx < a.x || wx > a.x + a.w || wy < a.y - K.TITLE || wy > a.y + a.h) continue;
      if (wy < a.y || S.depth === 1 || a.stub) return { a, ai, head: true }; // its name, or the whole block: the handle to move it by
      const lx = wx - a.x - K.PAD, ly = wy - a.y - K.AREA_HDR;
      const inRow = Math.floor(lx / COL), line = Math.floor(ly / LINE), rowIn = Math.floor((ly - line * LINE) / K.RH), c = line * a.cpr + inRow;
      if (lx < 0 || ly < 0 || lx - inRow * COL > K.CW || inRow >= a.cpr || c >= a.cols || rowIn >= K.H) return { a, ai, head: ly < 0 };
      const q = c * K.H + rowIn;
      let lo = 0, hi = a.files.length - 1, hit = -1;
      while (lo <= hi) {
        const mid = (lo + hi) >> 1;
        if (L.place[a.files[mid]][1] <= q) (hit = mid), (lo = mid + 1);
        else hi = mid - 1;
      }
      if (hit < 0) return { a, ai };
      const fi = a.files[hit], f = F[fi], q0 = L.place[fi][1], r = q - q0 - K.HDR;
      if (r >= f.n) return { a, ai };
      const p = { a, ai, f, fi, q0, r, b: null, bi: -1 };
      if (r < 0 || S.depth < 3) return p;
      for (let bi = 0; bi < f.B.length; bi++) {
        const b = f.B[bi], sp = spanOf(b);
        if (sp && r >= sp[0] && r < sp[1] && (!p.b || b[TD] >= p.b[TD])) (p.b = b), (p.bi = bi);
      }
      return p;
    }
    return null;
  }

  function headLines(f) {
    // row -> line number in the new file
    if (!f.R) return null;
    if (!f._lines) {
      const out = new Int32Array(f.n + 1);
      let n = 0;
      for (let r = 0; r < f.n; r++) {
        if (f.R.s.charCodeAt(r) !== 45) n++;
        out[r] = n;
      }
      f._lines = out;
    }
    return f._lines;
  }

  function describe(b, rows) {
    const st = b[BS], parts = [];
    if (st === 0) parts.push('not changed');
    if (st === 1) parts.push(b[ED] ? 'comments or layout changed' : 'changed');
    if (st === 2) parts.push('new');
    if (st === 3) parts.push('removed');
    if (st === 4 || st === 5) {
      const other = b[LF] >= 0 ? F[b[LF]] : null;
      const where = other ? ` ${st === 4 ? 'from' : 'to'} ${other.p}` : '';
      parts.push((st === 4 ? 'moved here' : 'moved away') + where + (b[ED] ? ', then edited' : ', unchanged'));
    }
    if (st === 6) parts.push(b[LF] >= 0 ? `new; same code as ${F[b[LF]].B[b[LB]][BN]} in ${F[b[LF]].p}` : 'new');
    parts.push(`${rows} line${rows === 1 ? '' : 's'}`);
    if (b[PL] || b[MI]) parts.push(`+${b[PL]} −${b[MI]}`);
    if (b[BK] < 2) parts.push(`nesting ${b[NE]}`, `${b[PA]} parameter${b[PA] === 1 ? '' : 's'}`);
    if (b[AI] === 2) parts.push('meets a model');
    if (b[AI] === 1) parts.push('one import away from a model');
    return parts.join(' · ');
  }

  function showTip(p, px, py) {
    const tip = $('tip');
    if (!p || (!p.f && !p.a)) {
      tip.hidden = true;
      return;
    }
    tip.replaceChildren();
    if (!p.f) {
      const inside = p.a.files.map((i) => F[i]), lit = inside.filter((f) => f.st !== '=');
      const t = el('div', 't', p.a.unit), d = el('div', 's');
      d.textContent = p.a.stub
        ? 'Nothing changed in this package. It is shown because an import of it was added or removed:'
        : `${inside.length} file${inside.length === 1 ? '' : 's'} shown · ${lit.length} in the change · +${lit.reduce((n, f) => n + f.a, 0)} −${lit.reduce((n, f) => n + f.d, 0)} · imported by ${p.a.used_by} other package${p.a.used_by === 1 ? '' : 's'}`;
      tip.append(t, d);
      if (p.a.stub) {
        const lines = [];
        for (const e of D.edges) if (e.to === p.a.unit || e.from === p.a.unit) for (const m of e.mods) lines.push(`${m[0]} ${m[2] === '+' ? 'now imports' : 'no longer imports'} ${m[1]}`);
        for (const line of lines.slice(0, 5)) tip.append(el('div', 's', line));
        if (lines.length > 5) tip.append(el('div', 's', `and ${lines.length - 5} more`));
      }
      tip.hidden = false;
      tip.style.left = Math.min(W - tip.offsetWidth - 8, px + 14) + 'px';
      tip.style.top = Math.min(Hh - tip.offsetHeight - 8, py + 16) + 'px';
      return;
    }
    const add = (cls, text) => {
      const d = document.createElement('div');
      d.className = cls;
      d.textContent = text;
      tip.append(d);
    };
    if (p.b) {
      const sp = spanOf(p.b);
      add('t', p.b[BK] > 2 ? KIND[p.b[BK]] : p.b[BN]);
      add('s', (p.b[BK] <= 2 ? KIND[p.b[BK]] + ' · ' : '') + describe(p.b, sp[1] - sp[0]));
    }
    add(p.b ? 's' : 't', p.f.p);
    if (!p.b) {
      const what = { A: 'new file', D: 'deleted file', R: `renamed from ${p.f.op}`, M: 'changed file', '=': 'not in this change' }[p.f.st];
      add('s', `${what} · ${p.f.ln} lines${p.f.a || p.f.d ? ` · +${p.f.a} −${p.f.d}` : ''}${p.f.fi ? ` · imported by ${p.f.fi} modules` : ''}`);
      if (seen(p.f)) add('s', 'you marked this file reviewed');
      if (p.f.ait) add('s', `models and agents: ${p.f.ait.join(', ')}`);
      if (S.marks && p.f.r) add('s', `sensitive path: ${p.f.rn}`);
      if (S.marks && p.f.t >= 0) add('s', p.f.t ? 'a changed test imports it' : 'no changed test imports it');
    }
    tip.hidden = false;
    const w = tip.offsetWidth, h = tip.offsetHeight;
    tip.style.left = Math.min(W - w - 8, px + 14) + 'px';
    tip.style.top = Math.min(Hh - h - 8, py + 16) + 'px';
  }

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  // -- what the pull request says of itself ---------------------------------------------------------

  function inline(into, text) {
    // code, bold, links, bare addresses and emphasis inside one line; everything else is plain text
    const mark = /(`[^`]+`)|(\*\*[^*]+\*\*)|(!?\[[^\]]+\]\([^)\s]+\))|(https?:\/\/[^\s)>\]]+)|(\*[^*\s][^*]*\*)/g;
    let at = 0;
    for (let m; (m = mark.exec(text)); at = mark.lastIndex) {
      if (m.index > at) into.append(text.slice(at, m.index));
      const t = m[0];
      if (m[1]) into.append(el('code', '', t.slice(1, -1)));
      else if (m[2]) into.append(el('b', '', t.slice(2, -2)));
      else if (m[5]) into.append(el('em', '', t.slice(1, -1)));
      else {
        const parts = m[3] ? /^!?\[([^\]]+)\]\(([^)\s]+)\)$/.exec(t) : [t, t, t], link = el('a', '', parts[1]);
        if (/^https?:\/\//.test(parts[2])) (link.href = parts[2]), (link.target = '_blank'), (link.rel = 'noopener');
        into.append(link);
      }
    }
    if (at < text.length) into.append(text.slice(at));
    return into;
  }

  function markdown(text) {
    // the description as GitHub would show it, near enough to read: built node by node, never as HTML
    const out = el('div', 'md'), lines = text.replace(/<!--[\s\S]*?-->/g, '').replace(/\r/g, '').split('\n');
    const plain = (line) => line.replace(/<\/?[a-zA-Z][^>]*>/g, '');
    let para = [];
    const flush = () => {
      if (para.length) out.append(inline(el('p'), para.join(' ')));
      para = [];
    };
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i], bare = plain(line).trim();
      if (/^\s*```/.test(line)) {
        flush();
        const code = [], kind = line.trim().slice(3).trim().toLowerCase();
        for (i++; i < lines.length && !/^\s*```/.test(lines[i]); i++) code.push(lines[i]);
        const pre = el('pre');
        pre.append(el('code', '', code.join('\n')));
        if (kind === 'mermaid') {
          // a chart: its text stays until the drawing is ready, and for good where it cannot be drawn
          const chart = el('div', 'chart');
          chart.dataset.src = code.join('\n');
          chart.append(pre);
          out.append(chart);
        } else out.append(pre);
      } else if (/^\s*\|.*\|\s*$/.test(line) && /^\s*\|[\s:|-]+\|\s*$/.test(lines[i + 1] || '')) {
        flush();
        const table = el('table'), cells = (row) => row.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
        const head = el('tr');
        for (const c of cells(line)) head.append(inline(el('th'), c));
        table.append(head);
        for (i += 2; i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i]); i++) {
          const tr = el('tr');
          for (const c of cells(lines[i])) tr.append(inline(el('td'), plain(c)));
          table.append(tr);
        }
        i--;
        out.append(table);
      } else if (/^#{1,6}\s/.test(bare)) {
        flush();
        out.append(inline(el('h4', bare.startsWith('# ') || bare.startsWith('## ') ? 'big' : ''), bare.replace(/^#+\s+/, '')));
      } else if (/^(-{3,}|\*{3,}|_{3,})$/.test(bare)) {
        flush();
        out.append(el('hr'));
      } else if (/^\s*([-*+]|\d+[.)])\s+/.test(line)) {
        flush();
        const m = /^(\s*)([-*+]|\d+[.)])\s+(\[[ xX]\]\s+)?(.*)$/.exec(line), row = el('div', 'li');
        row.style.marginLeft = `${Math.min(4, Math.floor(m[1].replace(/\t/g, '  ').length / 2)) * 14}px`;
        row.append(el('i', '', m[3] ? (/x/i.test(m[3]) ? '☑' : '☐') : /\d/.test(m[2]) ? m[2] : '•'), inline(el('span'), plain(m[4])));
        out.append(row);
      } else if (/^\s*>/.test(line)) {
        flush();
        out.append(inline(el('blockquote'), plain(line.replace(/^\s*>\s?/, ''))));
      } else if (!bare) flush();
      else para.push(bare);
    }
    flush();
    return out;
  }

  let charting = null, charts = 0;

  function drawCharts(root) {
    // the charts of a description, drawn by mermaid from the server's own copy; without it they stay as text
    const boxes = [...root.querySelectorAll('.chart')];
    if (!boxes.length || !M.api) return;
    charting =
      charting ||
      new Promise((ready, failed) => {
        const lib = document.createElement('script');
        lib.src = '/static/mermaid.min.js?v=13';
        lib.onload = () => (window.mermaid.initialize({ startOnLoad: false, theme: 'dark', securityLevel: 'strict' }), ready(window.mermaid));
        lib.onerror = failed;
        document.head.append(lib);
      });
    charting
      .then(async (mermaid) => {
        for (const box of boxes) {
          if (!(await mermaid.parse(box.dataset.src, { suppressErrors: true }))) continue;
          const drawn = await mermaid.render(`chart-${++charts}`, box.dataset.src);
          box.innerHTML = drawn.svg; // mermaid's own output, made with its strict setting
          const svg = box.querySelector('svg'), view = svg && svg.viewBox.baseVal;
          if (!view || !view.width) continue;
          // shrunk a little to fit the panel; a chart that would become too small to read keeps its size and scrolls sideways
          const room = box.clientWidth - 22, scale = view.width > room && room / view.width >= 0.75 ? room / view.width : 1;
          svg.setAttribute('width', view.width * scale);
          svg.setAttribute('height', view.height * scale);
          svg.style.maxWidth = 'none';
        }
      })
      .catch(() => {});
  }

  function showDescription(on) {
    const box = $('detail'), pr = M.pr;
    if (!on || !pr) return select(null);
    sel = null;
    box.hidden = false;
    box.dataset.said = '1';
    box.classList.toggle('wide', localStorage.getItem('bullet:said-wide') === '1');
    const fill = (facts) => {
      box.replaceChildren();
      const head = el('header'), close = el('button', 'x', '×'), wider = el('button', 'x', box.classList.contains('wide') ? '⇥' : '⇤'), line = el('div', 'facts');
      close.onclick = () => select(null);
      wider.title = 'Make this panel wider or narrower';
      wider.style.marginRight = '6px';
      wider.onclick = () => {
        localStorage.setItem('bullet:said-wide', box.classList.toggle('wide') ? '1' : '');
        wider.textContent = box.classList.contains('wide') ? '⇥' : '⇤';
        drawCharts(box);
        fit();
      };
      head.append(wider);
      const when = facts.opened ? new Date(facts.opened).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '';
      head.append(close, el('h3', '', `#${facts.number} ${facts.title}`), el('div', 'path', [facts.author, facts.state, facts.base && `${facts.base} ← ${facts.branch}`, when && `opened ${when}`].filter(Boolean).join(' · ')));
      for (const name of facts.labels || []) line.append(el('span', 'chip', name));
      if (facts.url) {
        const link = el('a', '', 'Open on GitHub ↗');
        link.href = facts.url;
        link.target = '_blank';
        link.rel = 'noopener';
        line.append(link);
      }
      head.append(line);
      const body = facts.body && facts.body.trim() ? markdown(facts.body) : el('div', 'md', 'This pull request has no description.');
      box.append(head, body);
      drawCharts(body);
    };
    fill(pr);
    fit(); // the picture moves aside, so the description covers none of it
    // a description is edited without a new commit: on a served page, ask for it as it is now
    if (M.api) {
      fetch(M.api.replace('/api/view/', '/api/pull/') + '/' + pr.number)
        .then((r) => (r.ok ? r.json() : null))
        .then((fresh) => {
          if (fresh && box.dataset.said === '1' && !box.hidden && (fresh.body !== pr.body || fresh.title !== pr.title || fresh.state !== pr.state)) Object.assign(pr, fresh), fill(pr);
        })
        .catch(() => {});
    }
    dirty = true;
  }

  function showDetail(p) {
    const box = $('detail'), said = box.dataset.said === '1';
    delete box.dataset.said;
    box.classList.remove('wide');
    if (!p || !p.f) {
      box.hidden = true;
      if (said) fit(); // the picture takes back the room the description had
      return;
    }
    const f = p.f, b = p.b;
    box.hidden = false;
    box.replaceChildren();
    const head = el('header');
    const close = el('button', 'x', '×');
    close.onclick = () => select(null);
    head.append(close, el('h3', '', b && b[BK] <= 2 ? b[BN] : b ? KIND[b[BK]] : f.p.slice(f.p.lastIndexOf('/') + 1)), el('div', 'path', f.p));
    const facts = el('div', 'facts');
    let from = 0, to = f.n;
    if (b) {
      const spans = [[b[B0], b[B1]], [b[A0], b[A1]]].filter((x) => x[0] >= 0);
      from = Math.min(...spans.map((x) => x[0]));
      to = Math.max(...spans.map((x) => x[1]));
      const sp = spanOf(b) || [from, to];
      facts.append(el('span', '', (b[BK] <= 2 ? KIND[b[BK]] + ' · ' : '') + describe(b, sp[1] - sp[0])));
    } else facts.append(el('span', '', `${f.ln} lines · +${f.a} −${f.d}`));
    const lines = headLines(f);
    if (M.slug && f.st !== 'D') {
      const l0 = lines ? Math.max(1, lines[from] || 1) : from + 1, l1 = lines ? lines[Math.max(from, to - 1)] : to;
      const link = el('a', '', 'open on GitHub');
      link.href = `https://github.com/${M.slug}/blob/${M.head}/${f.p}` + (b ? `#L${l0}-L${l1}` : '');
      link.target = '_blank';
      link.rel = 'noopener';
      facts.append(link);
    }
    if (M.pr && f.h) {
      const link = el('a', '', 'in the PR diff');
      link.href = `${M.pr.url}/files#diff-${f.h}`;
      link.target = '_blank';
      link.rel = 'noopener';
      facts.append(link);
    }
    if (f.st !== '=') {
      const done = el('button', '', seen(f) ? '✓ Reviewed' : 'Mark file reviewed');
      done.title = 'V does the same for what is under the pointer';
      done.onclick = () => (mark([f], !seen(f)), showDetail(sel));
      facts.append(done);
    }
    head.append(facts);
    box.append(head);
    if (!f.R) {
      box.append(el('div', 'note', f.st === '=' ? 'This file is not part of the change, so its text is not in the page.' : 'No text kept for this file.'));
      return;
    }
    const pre = el('pre');
    const last = Math.min(to, from + 1500);
    for (let r = from; r < last; r++) {
      const ch = f.R.s[r];
      pre.append(el('div', ch === '+' ? 'p' : ch === '-' ? 'm' : '', (ch === '+' ? '+ ' : ch === '-' ? '− ' : '  ') + f.R.t[r]));
    }
    if (last < to) pre.append(el('div', '', `  … ${to - last} more lines`));
    box.append(pre);
  }

  function select(p) {
    sel = p && p.f ? p : null;
    showDetail(sel);
    dirty = true;
  }

  function focus(fi, bi) {
    const p = locate(fi, bi);
    if (!p) return;
    if (p.b && !spanOf(p.b)) setMode(p.b[A0] >= 0 ? 'after' : 'before');
    select(p);
    const box = fileBox(p.a, p.f, p.q0);
    if (p.b) {
      const sp = spanOf(p.b), q = p.q0 + K.HDR + sp[0], c = Math.floor(q / K.H);
      const x = colX(p.a, c), y = colY(p.a, c) + (q - c * K.H) * K.RH;
      const h = Math.min((sp[1] - sp[0]) * K.RH, K.H * K.RH - (q - c * K.H) * K.RH);
      fly(target(x - K.CW, y - 60, x + 2 * K.CW, y + Math.max(h, 120) + 60, 10));
    } else fly(target(box[0], box[1], box[2], box[3], 40));
  }

  // ---------------------------------------------------------------- panels

  const PANEL = 'bullet:panel';
  function folds() {
    try {
      return JSON.parse(localStorage.getItem(PANEL) || '{}') || {};
    } catch (e) {
      return {};
    }
  }

  function foldable(box) {
    // every block of the panel folds by its title; which ones are shut is remembered by this browser
    const shut = folds();
    let body = null;
    for (const node of [...box.children]) {
      if (node.tagName === 'H4') {
        const key = node.textContent.replace(/:.*$/, ''), mine = el('div', 'body');
        node.after(mine);
        node.classList.toggle('shut', Boolean(shut[key]));
        node.title = 'Click to fold or unfold';
        mine.hidden = Boolean(shut[key]);
        node.onclick = () => {
          const now = folds();
          mine.hidden = !mine.hidden;
          node.classList.toggle('shut', mine.hidden);
          if (mine.hidden) now[key] = 1;
          else delete now[key];
          try {
            localStorage.setItem(PANEL, JSON.stringify(now));
          } catch (e) {
            /* folding still works without storage */
          }
        };
        body = mine;
      } else if (body && !node.classList.contains('fold')) body.append(node);
    }
  }

  function showSummary(shown) {
    $('summary').hidden = !shown;
    $('summary-open').hidden = shown;
    fit();
  }

  function summary() {
    const box = $('summary');
    box.replaceChildren();
    const fold = el('button', 'fold', '‹');
    fold.title = 'Hide the summary (S)';
    fold.onclick = () => showSummary(false);
    box.append(fold);
    const touched = [];
    F.forEach((f, i) => f.st !== '=' && touched.push(i));
    const row = (label, value, colour, ghost) => {
      const r = el('div', 'row'), left = el('span');
      if (colour) {
        const sw = el('i', 'sw' + (ghost ? ' ghost' : ''));
        sw.style.background = colour;
        sw.style.borderColor = colour;
        left.append(sw);
      }
      left.append(label);
      r.append(left, el('b', '', String(value)));
      box.append(r);
      return r;
    };
    const count = { A: 0, M: 0, D: 0, R: 0 }, kinds = {}, units = new Set();
    let plus = 0, minus = 0;
    const sym = [0, 0, 0, 0, 0, 0, 0, 0], big = [], deep = [], moves = new Map();
    for (const i of touched) {
      const f = F[i];
      count[f.st]++;
      kinds[f.k] = (kinds[f.k] || 0) + 1;
      units.add(f.u);
      plus += f.a;
      minus += f.d;
      f.B.forEach((b, bi) => {
        if (b[BK] > 2) return;
        sym[b[BS]]++;
        const rows = b[A1] - b[A0];
        if (b[BK] < 2 && f.k !== 'test' && (b[BS] === 2 || b[BS] === 6 || b[BS] === 1)) {
          big.push([rows, i, bi]);
          if (b[NE] >= 3) deep.push([b[NE], i, bi]);
        }
        if (b[BS] === 5 && b[LF] >= 0) {
          const m = moves.get(i) || { n: 0, to: new Set(), first: bi };
          m.n++;
          m.to.add(b[LF]);
          moves.set(i, m);
        }
      });
    }
    if (!touched.length) {
      // a picture with no change in it: the repo as it stands
      box.append(el('h4', '', 'The repo'));
      row('files', F.length);
      row('lines', F.reduce((n, f) => n + f.ln, 0).toLocaleString('en'));
      row('packages', D.layouts.repo ? D.layouts.repo.areas.length : 0);
      row('at commit', M.head.slice(0, 8));
    }
    if (touched.length) box.append(el('h4', '', 'The change'));
    if (M.pr && M.pr.body && M.pr.body.trim()) {
      // how the description starts; a click opens all of it
      const said = el('div', 'said', M.pr.body.replace(/<!--[\s\S]*?-->/g, '').replace(/[#*`>|]/g, '').replace(/\s+/g, ' ').trim().slice(0, 260));
      said.title = 'The description of the pull request. Click to read it all (E)';
      said.onclick = () => showDescription(true);
      box.append(said);
    }
    if (touched.length) row('files', touched.length);
    const parts = [count.A && `${count.A} new`, count.M && `${count.M} changed`, count.D && `${count.D} deleted`, count.R && `${count.R} renamed`].filter(Boolean);
    if (touched.length) {
      box.append(el('div', 'sub', parts.join(', ')));
      box.append(el('div', 'sub', Object.entries(kinds).map(([k, n]) => `${n} ${k}`).join(', ')));
      row('lines', `+${plus} −${minus}`);
    }
    if (D.new_dirs.length) {
      // first, because it is the rarer and the bigger decision; listed like the changed packages under it
      box.append(el('h4', '', `Packages created: ${D.new_dirs.length}`));
      for (const dir of D.new_dirs) {
        const r = el('div', 'row pick'), name = el('span', 'name'), sw = el('i', 'sw');
        sw.style.background = folderColour(dir.p.split('/')[0]);
        name.append(sw, dir.p);
        r.append(name, el('b', '', `${dir.files} · +${dir.lines}`));
        r.title = `${dir.p}/ did not exist before: ${dir.files} file${dir.files === 1 ? '' : 's'}, ${dir.lines} lines`;
        r.onclick = () => {
          let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
          F.forEach((f, i) => {
            const at = L.place[i];
            if (!at || !f.p.startsWith(dir.p + '/')) return;
            const b = fileBox(L.areas[at[0]], f, at[1]);
            (x0 = Math.min(x0, b[0])), (y0 = Math.min(y0, b[1])), (x1 = Math.max(x1, b[2])), (y1 = Math.max(y1, b[3]));
          });
          if (x0 < Infinity) fly(target(x0, y0, x1, y1, 80));
        };
        box.append(r);
      }
    }
    // the packages the change touched, by name so one folder's packages stand together; a click goes there
    if (touched.length) box.append(el('h4', '', `Packages changed: ${units.size}`));
    const top = (a) => (a.unit.startsWith('(') ? 1 : 0);
    const packs = D.layouts.pr.areas.filter((a) => a.lit).sort((p, q) => top(p) - top(q) || (p.unit < q.unit ? -1 : 1));
    for (const a of packs) {
      const r = el('div', 'row pick');
      const name = el('span', 'name'), sw = el('i', 'sw');
      sw.style.background = folderColour(a.band);
      name.append(sw, a.unit);
      r.append(name, el('b', '', `${a.lit} · +${a.plus} −${a.minus}`));
      r.title = `${a.unit}: ${a.lit} file${a.lit === 1 ? '' : 's'} changed, ${a.plus} lines added, ${a.minus} removed. Right click to mark it reviewed`;
      if (a.done) r.classList.add('done'), name.prepend('✓ ');
      else if (a.part) name.append(el('span', 'sub', ` ${a.part}/${a.lit}`));
      r.oncontextmenu = (e) => menu(e, { a: L.byUnit.get(a.unit) || a });
      r.onclick = () => {
        const here = L.byUnit.get(a.unit);
        if (here) fly(target(here.x, here.y - K.TITLE, here.x + here.w, here.y + here.h, 80));
      };
      box.append(r);
    }
    // what the change created: folders that did not exist, and files. A new folder is a question to ask:
    // could this have lived in a package that is already there?
    const split = (path) => {
      const cut = path.lastIndexOf('/') + 1, name = el('span', 'name');
      name.append(el('span', 'sub', path.slice(0, cut)), path.slice(cut));
      return name;
    };
    const created = touched.filter((i) => F[i].st === 'A').sort((a, b) => (F[a].p < F[b].p ? -1 : 1));
    if (created.length) {
      box.append(el('h4', '', `New files: ${created.length}`));
      const fresh = (path) => D.new_dirs.some((dir) => path.startsWith(dir.p + '/'));
      for (const i of created.slice(0, 60)) {
        const r = el('div', 'row pick');
        r.append(split(F[i].p), el('b', '', `${F[i].ln}`));
        r.title = `${F[i].p}: ${F[i].ln} lines, ${fresh(F[i].p) ? 'in a new folder' : 'in a folder that was already there'}. Right click to mark it reviewed`;
        if (seen(F[i])) r.classList.add('done');
        r.oncontextmenu = (e) => menu(e, { f: F[i] });
        r.onclick = () => focus(i, -1);
        box.append(r);
      }
      if (created.length > 60) box.append(el('div', 'sub', `and ${created.length - 60} more`));
    }
    if (touched.length) {
      box.append(el('h4', '', 'Functions and classes'));
      row('new', sym[2] + sym[6], C.added);
      row('changed', sym[1], C.changed);
      row('moved', sym[4], C.moved);
      row('removed', sym[3], C.removed, true);
      box.append(el('div', 'sub', 'A block is as tall as its lines. A dashed outline is not there in this view.'));
    }
    if (moves.size) {
      box.append(el('h4', '', 'Moved'));
      for (const [i, m] of moves) {
        const r = el('div', 'pick');
        r.append(el('div', 'name', F[i].p), el('div', 'sub', `${m.n} moved into ${m.to.size} file${m.to.size === 1 ? '' : 's'}`));
        r.onclick = () => focus(i, -1);
        box.append(r);
      }
    }
    const list = (title, items, text) => {
      if (!items.length) return;
      box.append(el('h4', '', title));
      for (const [value, i, bi] of items) {
        const r = el('div', 'row pick');
        r.append(el('span', 'name', F[i].B[bi][BN]), el('b', '', text(value)));
        r.title = F[i].p;
        r.onclick = () => focus(i, bi);
        box.append(r);
      }
    };
    list('Longest new or changed functions', big.sort((a, b) => b[0] - a[0]).slice(0, 8), (v) => `${v} lines`);
    list('Deepest nesting', deep.sort((a, b) => b[0] - a[0] || b[2] - a[2]).slice(0, 5), (v) => `${v} deep`);
    const mine = Object.keys(saved.places).length;
    const hint = el('div', 'sub', mine ? `You have placed ${mine} package${mine === 1 ? '' : 's'} of the whole repo yourself. ` : 'Drag a package by its name to put it where you like; it catches on its neighbours. In the whole repo your places are kept. ');
    if (mine) {
      const back = el('a', '', 'Back to the default');
      back.href = '#';
      back.onclick = (e) => (e.preventDefault(), resetMap());
      hint.append(back);
    }
    // what this change does to code that meets a model: shown whenever there is any
    const ai = [], near = [];
    for (const i of touched) F[i].B.forEach((b, bi) => b[BK] <= 2 && b[BS] !== 0 && b[BS] !== 7 && (b[AI] === 2 ? ai : b[AI] === 1 ? near : []).push([i, bi]));
    const told = touched.filter((i) => F[i].aic);
    if (ai.length || near.length || told.length || S.ai) {
      box.append(el('h4', '', 'Models and agents'));
      if (S.ai) box.append(el('div', 'sub', '▨ hatched: calls a model, or carries a prompt, a model name or an agent tool'), el('div', 'sub', '┄ dotted edge: one import away from a model'));
      for (const i of told) {
        const r = el('div', 'pick');
        r.append(el('div', 'name', F[i].p), el('div', 'sub', 'changed here: ' + F[i].aic.join(', ')));
        r.onclick = () => ((S.ai = true), sync(), focus(i, -1));
        box.append(r);
      }
      const walk = (label, items) => {
        if (!items.length) return;
        const r = row(label, items.length);
        r.classList.add('pick');
        r.title = 'Click to go through them';
        let at = -1;
        r.onclick = () => ((S.ai = true), sync(), (at = (at + 1) % items.length), focus(items[at][0], items[at][1]));
      };
      walk('changed blocks that meet a model', ai);
      walk('changed blocks one import away', near);
    }
    if (S.authors && PEOPLE.length) {
      box.append(el('h4', '', 'Who wrote the code'));
      const all = PEOPLE.reduce((n, p) => n + p.lines, 0);
      PEOPLE.slice(0, PALETTE.length).forEach((p, i) => {
        const r = row(p.name, `${Math.round((100 * p.lines) / all)}%`, authorColour(i)), st = WORK[i];
        r.classList.add('pick');
        r.style.opacity = S.only >= 0 && S.only !== i ? 0.45 : 1;
        r.title = 'Click to show only this person';
        r.onclick = () => ((S.only = S.only === i ? -1 : i), sync());
        if (!st.n) return;
        st.lens.sort((a, b) => a - b);
        const half = st.lens[st.lens.length >> 1];
        const line = el('div', 'sub pick', `${st.n} functions · half under ${half + 1} lines · ${st.big} over 80 · longest ${st.longest}`);
        line.title = 'Code only, tests left out. Click for the longest one';
        line.onclick = () => st.at && focus(st.at[0], st.at[1]);
        box.append(line);
      });
      box.append(el('div', 'sub', 'A block has the colour of whoever last changed most of its lines as they stand today. Not who created it, and not who committed most often.'));
    }
    if (S.marks) {
      const sensitive = touched.filter((i) => F[i].r === 1), untested = touched.filter((i) => F[i].t === 0);
      const files = (title, items, text) => {
        if (!items.length) return;
        box.append(el('h4', '', title));
        for (const i of items) {
          const r = el('div', 'pick');
          r.append(el('div', 'name', F[i].p));
          if (text) r.append(el('div', 'sub', text(F[i])));
          r.onclick = () => focus(i, -1);
          box.append(r);
        }
      };
      files('Sensitive paths', sensitive, (f) => f.rn);
      files('Code no changed test imports', untested);
    }
    if (D.edges.length) {
      box.append(el('h4', '', 'Imports between packages'));
      box.append(el('div', 'sub', 'The curved lines: blue for an import added, orange for one removed.'));
      for (const e of D.edges) {
        const plusN = e.mods.filter((m) => m[2] === '+').length, minusN = e.mods.length - plusN;
        const r = el('div', 'row pick');
        const short = (u) => (u.includes('/') ? u.slice(u.indexOf('/') + 1) : u);
        r.append(el('span', 'name', `${short(e.from)} → ${short(e.to)}`), el('b', '', (e.before === 0 ? 'first · ' : '') + (plusN ? `+${plusN}` : '') + (minusN ? ` −${minusN}` : '')));
        r.title = `${e.from} → ${e.to}\n` + e.mods.map((m) => `${m[2]} ${m[0]} imports ${m[1]}${m[3] ? ' (inside a function)' : ''}`).join('\n');
        r.onclick = () => {
          const A = L.areas[unitArea.get(e.from)], B = L.areas[unitArea.get(e.to)];
          if (!A || !B) return;
          fly(target(Math.min(A.x, B.x), Math.min(A.y, B.y) - K.TITLE - 150, Math.max(A.x + A.w, B.x + B.w), Math.max(A.y + A.h, B.y + B.h), 30));
        };
        box.append(r);
      }
    }
    box.append(el('h4', '', 'Arranging'), hint);
    box.append(el('h4', '', 'Keys'));
    const mac = /Mac|iPhone|iPad/.test(navigator.platform), mod = mac ? '⌘' : 'Ctrl ';
    for (const [keys, what] of [
      ['← →', 'depth'],
      [`${mod}← ${mod}→`, 'context'],
      ['B', 'before / after'],
      ['C', 'colours'],
      ['A', 'who wrote it'],
      ['G', 'models and agents'],
      ['V', 'reviewed (under the pointer)'],
      ['right click', 'reviewed: file or package'],
      ['D', 'folder colours'],
      ['1  2', 'change / repo'],
      ['N  P', 'next / previous file'],
      ['F', 'fit'],
      [`${mod}Z`, 'undo a move'],
      ['S', 'hide this panel'],
      ['?', 'all keys'],
    ]) {
      const r = el('div', 'row');
      r.append(el('span', 'sub', what), el('b', 'key', keys));
      box.append(r);
    }
    foldable(box);
  }

  // per person: how many functions, how long. Code only; tests are left out
  const WORK = PEOPLE.map(() => ({ n: 0, big: 0, longest: 0, at: null, lens: [] }));
  F.forEach((f, fi) => {
    if (f.k !== 'code') return;
    f.B.forEach((b, bi) => {
      if (b[BK] > 1 || b[AU] < 0 || b[A0] < 0) return;
      const st = WORK[b[AU]], len = b[A1] - b[A0];
      st.n++;
      st.lens.push(len);
      if (len > 80) st.big++;
      if (len > st.longest) (st.longest = len), (st.at = [fi, bi]);
    });
  });


  function sync() {
    for (const b of $('seg-view').children) b.classList.toggle('on', b.dataset.view === S.view);
    for (const b of $('seg-mode').children) b.classList.toggle('on', b.dataset.mode === S.mode);
    $('t-colours').classList.toggle('on', S.colours);
    $('t-imports').classList.toggle('on', S.imports);
    $('t-marks').classList.toggle('on', S.marks);
    $('t-authors').classList.toggle('on', S.authors);
    $('t-ai').classList.toggle('on', S.ai);
    $('t-folders').classList.toggle('on', S.folders);
    $('t-growth').classList.toggle('on', S.growth);
    $('t-growth').hidden = !M.api;
    $('t-authors').hidden = !PEOPLE.length;
    $('arrange-pop').querySelector('[data-by=owner]').hidden = !PEOPLE.length;
    $('b-undo').disabled = !undo.length;
    $('r-depth').value = S.depth;
    $('depth-name').textContent = DEPTHS[S.depth - 1];
    $('r-context').value = Math.round(S.context * 100);
    summary();
    progress();
    dirty = true;
  }

  function setView(view, instant) {
    if (!D.layouts[view]) return;
    S.view = view;
    L = D.layouts[view];
    unitArea = new Map(L.areas.map((a, i) => [a.unit, i]));
    S.context = CONTEXT[view];
    tour = [];
    for (const a of L.areas) for (const fi of a.files) if (F[fi].st !== '=') tour.push(fi);
    if (sel) sel = locate(sel.fi, sel.bi);
    hover = null;
    fit(instant);
    sync();
  }



  function setMode(mode) {
    S.mode = mode;
    sync();
  }

  function step(delta) {
    if (!tour.length) return;
    const at = sel ? tour.indexOf(sel.fi) : -1;
    focus(tour[(at + delta + tour.length) % tour.length], -1);
  }

  // ---------------------------------------------------------------- input

  let drag = null;
  cv.addEventListener('wheel', (e) => {
    e.preventDefault();
    if (e.ctrlKey || e.metaKey) zoomAt(e.clientX, e.clientY, Math.exp(-e.deltaY * 0.012));
    else {
      cam.x += e.deltaX / cam.s;
      cam.y += e.deltaY / cam.s;
      anim = null;
      dirty = true;
    }
  }, { passive: false });
  cv.addEventListener('pointerdown', (e) => {
    $('ctx').hidden = true;
    if (e.button !== 0 || e.ctrlKey) return; // a right click is for the menu
    const p = pick(e.clientX, e.clientY);
    if (!$('arrange-pop').hidden) arrangeMenu(false);
    const held = p && !p.f && p.head ? p.a : null;
    drag = { x: e.clientX, y: e.clientY, cx: cam.x, cy: cam.y, moved: false, area: held, ax: held ? held.x : 0, ay: held ? held.y : 0 };
    cv.setPointerCapture(e.pointerId);
  });
  cv.addEventListener('pointermove', (e) => {
    if (drag) {
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 4) drag.moved = true;
      if (drag.moved && drag.area) {
        const a = drag.area, to = magnet(a, drag.ax + dx / cam.s, drag.ay + dy / cam.s);
        a.x = to.x;
        a.y = to.y;
        move = { a, gx: to.gx, gy: to.gy };
        $('tip').hidden = true;
        dirty = true;
        return;
      }
      if (drag.moved) {
        cam.x = drag.cx - dx / cam.s;
        cam.y = drag.cy - dy / cam.s;
        anim = null;
        cv.classList.add('drag');
        $('tip').hidden = true;
        dirty = true;
      }
      return;
    }
    const p = pick(e.clientX, e.clientY);
    const same = hover && p && hover.fi === p.fi && hover.bi === p.bi;
    cv.style.cursor = p && !p.f && p.head ? 'move' : '';
    hover = p;
    if (!same) dirty = true;
    showTip(p, e.clientX, e.clientY);
  });
  cv.addEventListener('pointerup', (e) => {
    cv.classList.remove('drag');
    const was = drag;
    drag = null;
    if (move) {
      const a = move.a;
      move = null;
      if (a.x !== was.ax || a.y !== was.ay) {
        undo.push({ key: S.view, unit: a.unit, x: was.ax, y: was.ay });
        setPlace(S.view, a, a.x, a.y);
        sync();
      }
      dirty = true;
      return;
    }
    if (was && !was.moved) select(pick(e.clientX, e.clientY));
  });
  cv.addEventListener('pointerleave', () => {
    hover = null;
    $('tip').hidden = true;
    dirty = true;
  });
  cv.addEventListener('contextmenu', (e) => {
    const p = pick(e.clientX, e.clientY);
    menu(e, p && (p.f || p.a) ? { f: p.f, a: p.a } : null);
  });
  cv.addEventListener('dblclick', (e) => {
    const p = pick(e.clientX, e.clientY);
    if (p && p.f) focus(p.fi, -1);
  });
  window.addEventListener('resize', resize);
  window.addEventListener('resize', () => growthOn() && drawChart());
  window.addEventListener('keydown', (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'z') {
      e.preventDefault();
      undoMove();
      return;
    }
    if (growthOn() && (e.key === 'ArrowLeft' || e.key === 'ArrowRight' || e.key === ' ') && !e.metaKey && !e.ctrlKey) {
      e.preventDefault();
      if (e.key === ' ') play(!G.playing);
      else play(false), setStep(G.at + (e.key === 'ArrowRight' ? 1 : -1) * (e.shiftKey ? 10 : 1));
      return;
    }
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      // arrows change the depth; with Cmd or Ctrl they change the context
      e.preventDefault();
      const way = e.key === 'ArrowRight' ? 1 : -1;
      if (e.metaKey || e.ctrlKey) S.context = CONTEXT[S.view] = Math.max(0, Math.min(1, Math.round((S.context + way * 0.1) * 10) / 10));
      else S.depth = Math.max(1, Math.min(4, S.depth + way));
      sync();
      return;
    }
    if (e.altKey && e.shiftKey && e.code === 'KeyA') {
      // the demo scene: five agents, then twelve, then none
      e.preventDefault();
      swarmSet(!swarm || swarm.leaving ? 5 : swarm.agents.length === 5 ? 12 : 0);
      return;
    }
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const k = e.key.toLowerCase();
    if (k === 'escape') ($('help').hidden = true), ($('ctx').hidden = true), arrangeMenu(false), select(null), swarmSet(0);
    else if (k === 'v' && hover && hover.f && hover.f.st !== '=') mark([hover.f], !seen(hover.f));
    else if (k === 'v' && hover && hover.a && hover.a.lit) mark(filesOf(hover.a), !hover.a.done);
    else if (k === '1') setView('pr');
    else if (k === '2') setView('repo');
    else if (k === 'b') setMode(S.mode === 'after' ? 'before' : 'after');
    else if (k === 'c') (S.colours = !S.colours), sync();
    else if (k === 'i') (S.imports = !S.imports), sync();
    else if (k === 'm') (S.marks = !S.marks), sync();
    else if (k === 'f') fit();
    else if (k === '[' || k === ']') (S.depth = Math.max(1, Math.min(4, S.depth + (k === ']' ? 1 : -1)))), sync();
    else if (k === 'r') resetMap();
    else if (k === 'a') (S.authors = !S.authors), (S.only = -1), sync();
    else if (k === 'g') (S.ai = !S.ai), sync();
    else if (k === 't' && M.api) toggleGrowth(!S.growth);
    else if (k === 'e' && M.pr) showDescription($('detail').dataset.said !== '1' || $('detail').hidden);
    else if (k === 'd') (S.folders = !S.folders), sync();
    else if (k === 's') showSummary($('summary').hidden);
    else if (k === 'n') step(1);
    else if (k === 'p') step(-1);
    else if (k === '+' || k === '=') zoomAt(W / 2, Hh / 2, 1.3);
    else if (k === '-') zoomAt(W / 2, Hh / 2, 1 / 1.3);
    else if (k === '?') $('help').hidden = !$('help').hidden;
  });
  for (const b of $('seg-view').children) b.onclick = () => setView(b.dataset.view);
  for (const b of $('seg-mode').children) b.onclick = () => setMode(b.dataset.mode);
  $('t-colours').onclick = () => ((S.colours = !S.colours), sync());
  $('t-imports').onclick = () => ((S.imports = !S.imports), sync());
  $('t-marks').onclick = () => ((S.marks = !S.marks), sync());
  $('b-fit').onclick = () => fit();
  $('summary-open').onclick = () => showSummary(true);
  $('p-reset').onclick = () => {
    // the first click asks, the second one does it
    const b = $('p-reset');
    if (b.textContent === 'Reset') return void (b.textContent = 'Forget all marks?');
    mark(F.filter((f) => f.st !== '='), false);
  };
  for (const id of ['r-depth', 'r-context']) $(id).addEventListener('change', (e) => e.target.blur());
  $('r-depth').oninput = (e) => ((S.depth = Number(e.target.value)), sync());
  $('r-context').oninput = (e) => ((S.context = CONTEXT[S.view] = Number(e.target.value) / 100), (dirty = true));
  $('t-authors').onclick = () => ((S.authors = !S.authors), (S.only = -1), sync());
  $('b-undo').onclick = () => undoMove();
  $('t-ai').onclick = () => ((S.ai = !S.ai), sync());
  $('t-growth').onclick = () => toggleGrowth(!S.growth);
  $('g-play').onclick = () => play(!G.playing);
  $('g-chart').addEventListener('pointerdown', (e) => ($('g-chart').setPointerCapture(e.pointerId), scrub(e)));
  $('g-chart').addEventListener('pointermove', (e) => e.buttons && scrub(e));
  $('t-folders').onclick = () => ((S.folders = !S.folders), sync());
  let asked = null;
  function arrangeMenu(open) {
    const pop = $('arrange-pop');
    pop.hidden = !open;
    $('arrange-ask').hidden = true;
    asked = null;
    if (!open) return;
    const at = $('b-arrange').getBoundingClientRect();
    pop.style.top = at.bottom + 6 + 'px';
    pop.style.left = Math.max(8, Math.min(W - 280, at.left)) + 'px';
  }
  $('b-arrange').onclick = () => arrangeMenu($('arrange-pop').hidden);
  for (const b of $('arrange-pop').querySelectorAll('[data-by]')) {
    b.onclick = () => {
      // only the whole repo has a saved arrangement to lose
      const mine = S.view === 'repo' && (Object.keys(saved.places).length || saved.labels.length);
      if (mine) (asked = b.dataset.by), ($('arrange-ask').hidden = false);
      else arrangeMenu(false), arrange(b.dataset.by);
    };
  }
  $('arrange-yes').onclick = () => {
    const by = asked;
    arrangeMenu(false);
    if (by) arrange(by);
  };
  $('arrange-no').onclick = () => arrangeMenu(false);
  $('b-help').onclick = () => ($('help').hidden = !$('help').hidden);
  $('help').onclick = () => ($('help').hidden = true);

  // ---------------------------------------------------------------- start

  const what = $('what');
  if (M.api) {
    const home = el('a', '', M.repo);
    home.href = '/' + M.repo;
    home.title = 'The whole repo';
    what.append(home, ' · ');
  } else what.append(M.repo + ' · ');
  if (M.pr) {
    const link = el('a', '', `#${M.pr.number} ${M.pr.title}`);
    link.href = M.pr.url;
    link.target = '_blank';
    link.rel = 'noopener';
    what.append(link);
    $('b-desc').hidden = false;
    $('b-desc').onclick = () => showDescription($('detail').dataset.said !== '1' || $('detail').hidden);
  } else what.append(M.base === M.head ? `at ${M.head.slice(0, 8)}` : `${M.base.slice(0, 8)}..${M.head.slice(0, 8)}`);
  function fromAddress() {
    // #view=repo&mode=before&colours=0&at=path/to/file.py::name&zoom=3&sel=1 opens the page in that state
    const h = new URLSearchParams(location.hash.slice(1));
    if (h.get('summary') === '0') ($('summary').hidden = true), ($('summary-open').hidden = false);
    const alone = !D.layouts.pr.areas.length && D.layouts.repo; // no change to show: the whole repo is the picture
    if (alone) ($('seg-view').hidden = true), ($('seg-mode').hidden = true), (CONTEXT.repo = 1);
    setView((h.get('view') === 'repo' || alone) && D.layouts.repo ? 'repo' : 'pr', true);
    if (h.get('mode') === 'before') S.mode = 'before';
    for (const k of ['colours', 'imports', 'marks']) if (h.has(k)) S[k] = h.get(k) === '1';
    if (h.has('depth')) S.depth = Math.max(1, Math.min(4, Number(h.get('depth')) || 3));
    if (h.has('context')) S.context = CONTEXT[S.view] = Math.max(0, Math.min(1, Number(h.get('context')) / 100));
    if (h.get('authors') === '1') S.authors = true;
    if (h.get('ai') === '1') S.ai = true;
    if (h.get('folders') === '0') S.folders = false;
    if (h.has('arrange')) arrange(h.get('arrange')), fit(true);
    if (h.has('at')) {
      const [path, name] = h.get('at').split('::');
      const fi = F.findIndex((f) => f.p === path), bi = fi >= 0 && name ? F[fi].B.findIndex((b) => b[BN] === name) : -1;
      const p = fi >= 0 ? locate(fi, bi) : null;
      if (p) {
        const sp = p.b && spanOf(p.b), q = p.q0 + (sp ? K.HDR + sp[0] : 0), c = Math.floor(q / K.H);
        cam.s = Number(h.get('zoom')) || 1;
        cam.x = colX(p.a, c) - Number(h.get('left') || 300) / cam.s;
        cam.y = colY(p.a, c) + (q - c * K.H) * K.RH - Number(h.get('top') || 90) / cam.s;
        if (h.get('sel') === '1') select(p);
      }
    } else if (h.has('zoom')) zoomAt(W / 2, Hh / 2, Number(h.get('zoom')));
    if (h.has('swarm')) swarmSet(Number(h.get('swarm')) || 5);
    if (h.get('said') === '1') showDescription(true);
    if (h.get('growth') === '1' && M.api) toggleGrowth(true).then(() => h.has('step') && setStep(Number(h.get('step')) - 1));
    sync();
  }

  if (!D.layouts.repo) $('seg-view').hidden = true;
  loadMap();
  settle();
  resize();
  summary();
  fromAddress();
  window.addEventListener('hashchange', fromAddress);
  requestAnimationFrame(frame);
  window.bullet = { state: S, cam, data: D, focus, setView, setMode, fit, agents: () => (swarm ? swarm.agents.map((g) => g.label) : []) };
})();
