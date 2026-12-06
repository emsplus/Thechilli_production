/* Games for the wait: four small games for 1 to 4 players on ONE phone (pass it around). The panel can be minimised to a bar, shown normal,
   or maximised to the full screen. Plain DOM / canvas, no libraries (CSP: script-src 'self').
     Slice it   - drag a finger across the falling dishes (20 s each)
     Tap rush   - tap the dish that lights up, fast (20 s each)
     Match pairs- flip two cards, players take turns
     Dice race  - roll in turn, first to 30 wins */
"use strict";
(function () {
  var KEYS = [
    [/chicken|tikka|65|wing|kebab/i, "🍗"], [/egg|omelette/i, "🥚"], [/fish|prawn|shrimp/i, "🐟"], [/mutton|lamb|keema|seekh|karahi/i, "🍖"],
    [/burger/i, "🍔"], [/pizza/i, "🍕"], [/noodle|pasta|chowmein|maggi/i, "🍜"], [/rice|biryani|pulao/i, "🍚"],
    [/dal|curry|masala|paneer|makhani/i, "🍛"], [/naan|roti|paratha|kulcha/i, "🫓"], [/salad|cucumber/i, "🥗"],
    [/jamun|cake|ice|kulfi|sweet|dessert|brownie/i, "🍰"], [/tea|chai|coffee/i, "☕"], [/coke|cola|juice|lassi|shake|soda|drink/i, "🥤"],
    [/fries|chips|potato|aloo/i, "🍟"], [/sandwich|wrap|roll/i, "🥪"], [/soup/i, "🍲"]
  ];
  var FILLER = ["🍅", "🥕", "🌽", "🥔", "🌶️", "🧅", "🍋", "🥭"];
  var SECONDS = 20, DICE_GOAL = 30;
  var GAMES = [
    { id: "slice", name: "Slice it", icon: "🔪", how: "Drag across the falling dishes to cut them. Avoid the 💣. It gets faster as you score." },
    { id: "tap", name: "Tap rush", icon: "👆", how: "Tap the dish that lights up. Never tap the 💣. It speeds up as you score." },
    { id: "match", name: "Match pairs", icon: "🃏", how: "Flip two cards. Same dish = a pair, and you play again." },
    { id: "dice", name: "Dice race", icon: "🎲", how: "Roll in turn. First to " + DICE_GOAL + " wins." }
  ];
  function emojiFor(name) { for (var i = 0; i < KEYS.length; i++) if (KEYS[i][0].test(name)) return KEYS[i][1]; return null; }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined && text !== null) e.textContent = text; return e; }
  function shuffle(a) { for (var i = a.length - 1; i > 0; i--) { var j = Math.floor(Math.random() * (i + 1)), t = a[i]; a[i] = a[j]; a[j] = t; } return a; }
  function bestGet(id) { try { return Number(localStorage.getItem("tq.game.best." + id) || 0) || 0; } catch (e) { return 0; } }
  function bestSet(id, v) { try { localStorage.setItem("tq.game.best." + id, String(v)); } catch (e) { /* private mode */ } }

  function mount(root, getNames) {
    var state = { view: "normal", game: null, n: 1, scores: [], cur: 0, stopFn: null };
    function pool() {
      var out = [];
      (getNames() || []).forEach(function (nm) { var e = emojiFor(nm); if (e && out.indexOf(e) < 0) out.push(e); });
      FILLER.forEach(function (e) { if (out.indexOf(e) < 0) out.push(e); });
      return out;
    }
    function playerName(i) { return state.n === 1 ? "You" : "Player " + (i + 1); }

    /* ---------- shell: header with Minimise / Full screen, then the menu or the running game ---------- */
    root.textContent = "";
    root.setAttribute("data-view", "normal");
    var head = el("div", "g-head"), title = el("strong", "", "Play while you wait");
    var bMin = el("button", "g-ic", "–"), bFull = el("button", "g-ic", "⛶");
    bMin.type = bFull.type = "button"; bMin.setAttribute("aria-label", "Minimise games"); bFull.setAttribute("aria-label", "Maximise games");
    bMin.setAttribute("data-g", "min"); bFull.setAttribute("data-g", "full");
    head.appendChild(title); head.appendChild(bFull); head.appendChild(bMin);
    var body = el("div", "g-body");
    root.appendChild(head); root.appendChild(body);
    function setView(v) {
      state.view = v; root.setAttribute("data-view", v);
      bMin.textContent = v === "min" ? "+" : "–"; bMin.setAttribute("aria-label", v === "min" ? "Open games" : "Minimise games");
      bFull.textContent = v === "full" ? "🗗" : "⛶"; bFull.setAttribute("aria-label", v === "full" ? "Back to normal size" : "Maximise games");
      document.documentElement.classList.toggle("g-lock", v === "full");
      window.dispatchEvent(new Event("resize"));
    }
    bMin.addEventListener("click", function () { setView(state.view === "min" ? "normal" : "min"); });
    bFull.addEventListener("click", function () { setView(state.view === "full" ? "normal" : "full"); });

    function endAll() { if (state.stopFn) { var f = state.stopFn; state.stopFn = null; f(); } }
    function menu() {
      endAll(); state.game = null; body.textContent = "";
      var pl = el("div", "g-players"); pl.appendChild(el("span", "", "Players"));
      for (var i = 1; i <= 4; i++) (function (k) {
        var b = el("button", "g-chip" + (k === state.n ? " on" : ""), String(k)); b.type = "button"; b.setAttribute("data-players", String(k));
        b.addEventListener("click", function () { state.n = k; menu(); }); pl.appendChild(b);
      })(i);
      body.appendChild(pl);
      var grid = el("div", "g-grid");
      GAMES.forEach(function (g) {
        var b = el("button", "g-card"); b.type = "button"; b.setAttribute("data-game", g.id);
        b.appendChild(el("span", "g-em", g.icon)); b.appendChild(el("strong", "", g.name)); b.appendChild(el("small", "", g.how));
        var bs = bestGet(g.id); if (bs && (g.id === "slice" || g.id === "tap")) b.appendChild(el("small", "g-best", "Best " + bs));
        b.addEventListener("click", function () { begin(g); }); grid.appendChild(b);
      });
      body.appendChild(grid);
    }

    /* ---------- one play-through: players take turns, then the scoreboard ---------- */
    var bar, area, status;
    function begin(g) {
      endAll(); state.game = g; state.scores = []; for (var i = 0; i < state.n; i++) state.scores.push(0); state.cur = 0;
      body.textContent = "";
      bar = el("div", "g-bar"); status = el("span", "g-status", ""); var back = el("button", "btn secondary", "Games"); back.type = "button";
      back.addEventListener("click", menu); bar.appendChild(status); bar.appendChild(back);
      area = el("div", "g-area"); body.appendChild(bar); body.appendChild(area);
      if (g.id === "match") return matchGame(); if (g.id === "dice") return diceGame();
      turnIntro();
    }
    function board() {
      var w = el("div", "g-board");
      state.scores.forEach(function (s, i) { w.appendChild(el("span", "g-pl" + (i === state.cur ? " now" : ""), playerName(i) + " " + s)); });
      return w;
    }
    function turnIntro() { // timed games: "Player 2, get ready" -> Start
      area.textContent = ""; status.textContent = state.game.name;
      area.appendChild(board());
      area.appendChild(el("p", "g-hint", state.game.how + " " + SECONDS + " seconds."));
      var go = el("button", "btn", state.n === 1 ? "Start" : playerName(state.cur) + ": Start"); go.type = "button";
      go.addEventListener("click", runTurn); area.appendChild(go);
    }
    function runTurn() {
      area.textContent = ""; var left = SECONDS, pts = 0, done = false, timer = 0, engine;
      var tbar = el("div", "g-turn"), who = el("strong", "", playerName(state.cur)), clock = el("span", "g-clock", left + "s"), sc = el("span", "g-score", "0"), stop = el("button", "btn secondary", "Stop");
      stop.type = "button"; tbar.appendChild(who); tbar.appendChild(sc); tbar.appendChild(clock); tbar.appendChild(stop);
      var stage = el("div", "g-stage"); area.appendChild(tbar); area.appendChild(stage);
      function finish() {
        if (done) return; done = true; clearInterval(timer); if (engine) engine.stop(); state.stopFn = null;
        state.scores[state.cur] = pts; var g = state.game.id;
        if (state.n === 1 && pts > bestGet(g)) bestSet(g, pts);
        if (state.cur + 1 < state.n) { state.cur++; turnIntro(); } else results();
      }
      var api = { pts: function () { return pts; }, add: function (k) { pts = Math.max(0, pts + k); sc.textContent = String(pts); }, size: function () { return { w: stage.clientWidth || 300, h: stage.clientHeight || 260 }; } };
      engine = state.game.id === "slice" ? slice(stage, api, pool()) : tap(stage, api, pool());
      state.stopFn = finish; stop.addEventListener("click", finish);
      timer = setInterval(function () { left--; clock.textContent = Math.max(0, left) + "s"; if (left <= 0) finish(); }, 1000);
    }
    function results(extra) {
      area.textContent = ""; status.textContent = "Result";
      var top = Math.max.apply(null, state.scores), winners = [];
      state.scores.forEach(function (s, i) { if (s === top) winners.push(i); });
      var msg = state.n === 1 ? "You scored " + top : winners.length > 1 ? "It's a tie!" : playerName(winners[0]) + " wins! 🎉";
      if (extra) msg = extra;
      area.appendChild(el("h3", "g-win", msg));
      area.appendChild(board());
      var again = el("button", "btn", "Play again"); again.type = "button"; again.addEventListener("click", function () { begin(state.game); });
      var other = el("button", "btn secondary", "Other games"); other.type = "button"; other.addEventListener("click", menu);
      area.appendChild(again); area.appendChild(other);
    }

    /* ---------- 1. Slice it ---------- */
    function slice(stage, api, names) {
      var canvas = document.createElement("canvas"); canvas.className = "g-canvas"; canvas.setAttribute("aria-label", "Slice the falling dishes by dragging across them");
      stage.appendChild(canvas);
      var ctx = canvas.getContext("2d"), W = 300, H = 260, dpr = 1, raf = 0, last = 0, spawnIn = 0.2, running = true;
      var items = [], halves = [], bits = [], pops = [], trail = [], combo = 0, comboAt = 0, down = false;
      function size() { dpr = window.devicePixelRatio || 1; var s = api.size(); W = Math.max(240, s.w); H = Math.max(200, s.h); canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr); ctx.setTransform(dpr, 0, 0, dpr, 0, 0); }
      function lvl() { return Math.min(8, api.pts() / 8); } // every ~8 points the game gets tougher
      function spawn() {
        var L = lvl(), r = Math.max(18, 36 - L * 1.5 - Math.random() * 8), bomb = L >= 1 && Math.random() < Math.min(0.35, 0.1 + L * 0.04), k = 1 + L * 0.22;
        items.push({ e: bomb ? "💣" : names[Math.floor(Math.random() * names.length)], bomb: bomb, x: r + Math.random() * (W - 2 * r), y: -r, vx: (Math.random() - 0.5) * (70 + L * 20), vy: (60 + Math.random() * 70) * k, r: r, rot: 0, vr: (Math.random() - 0.5) * 4 });
      }
      function cut(it) {
        it.dead = true; if (it.bomb) { combo = 0; api.add(-3); pops.push({ x: it.x, y: it.y, t: "-3 bomb!", life: 1 }); if (navigator.vibrate) { try { navigator.vibrate(60); } catch (e) { /* none */ } } return; }
        var now = performance.now(); combo = (now - comboAt < 600) ? combo + 1 : 1; comboAt = now; api.add(combo > 1 ? combo : 1);
        halves.push({ e: it.e, x: it.x, y: it.y, r: it.r, rot: it.rot, side: -1, vx: it.vx - 70, vy: it.vy - 40, vr: -3, life: 1 });
        halves.push({ e: it.e, x: it.x, y: it.y, r: it.r, rot: it.rot, side: 1, vx: it.vx + 70, vy: it.vy - 40, vr: 3, life: 1 });
        for (var i = 0; i < 8; i++) bits.push({ x: it.x, y: it.y, vx: (Math.random() - 0.5) * 220, vy: (Math.random() - 0.7) * 200, life: 1 });
        pops.push({ x: it.x, y: it.y, t: combo > 1 ? "+" + combo + " combo!" : "+1", life: 1 });
        if (navigator.vibrate) { try { navigator.vibrate(12); } catch (e) { /* none */ } }
      }
      function hit(a, b, it) { var dx = b.x - a.x, dy = b.y - a.y, l2 = dx * dx + dy * dy, t = l2 ? Math.max(0, Math.min(1, ((it.x - a.x) * dx + (it.y - a.y) * dy) / l2)) : 0, px = a.x + t * dx - it.x, py = a.y + t * dy - it.y; return px * px + py * py <= it.r * it.r * 1.1; }
      function pos(ev) { var r = canvas.getBoundingClientRect(); return { x: (ev.clientX - r.left) * (W / r.width), y: (ev.clientY - r.top) * (H / r.height) }; }
      canvas.addEventListener("pointerdown", function (ev) { down = true; trail = [pos(ev)]; try { canvas.setPointerCapture(ev.pointerId); } catch (e) { /* none */ } });
      canvas.addEventListener("pointermove", function (ev) { if (!down) return; var p = pos(ev), a = trail[trail.length - 1] || p; trail.push(p); if (trail.length > 10) trail.shift(); items.forEach(function (it) { if (!it.dead && hit(a, p, it)) cut(it); }); });
      function up() { down = false; trail = []; } canvas.addEventListener("pointerup", up); canvas.addEventListener("pointercancel", up);
      function glyph(e, x, y, r, rot, side, alpha) {
        ctx.save(); ctx.globalAlpha = alpha; ctx.translate(x, y); ctx.rotate(rot);
        if (side) { ctx.beginPath(); ctx.rect(side < 0 ? -r : 0, -r, r, 2 * r); ctx.clip(); }
        ctx.font = Math.round(r * 1.7) + "px system-ui, 'Apple Color Emoji', 'Segoe UI Emoji', sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText(e, 0, 2); ctx.restore();
      }
      function draw() {
        ctx.clearRect(0, 0, W, H);
        items.forEach(function (it) { glyph(it.e, it.x, it.y, it.r, it.rot, 0, 1); });
        halves.forEach(function (h) { glyph(h.e, h.x, h.y, h.r, h.rot, h.side, Math.max(0, h.life)); });
        bits.forEach(function (b) { ctx.globalAlpha = Math.max(0, b.life); ctx.fillStyle = "#f0803c"; ctx.fillRect(b.x, b.y, 4, 4); });
        ctx.globalAlpha = 1;
        if (trail.length > 1) { ctx.strokeStyle = "rgba(60,60,60,.55)"; ctx.lineWidth = 4; ctx.lineCap = "round"; ctx.beginPath(); ctx.moveTo(trail[0].x, trail[0].y); for (var i = 1; i < trail.length; i++) ctx.lineTo(trail[i].x, trail[i].y); ctx.stroke(); }
        pops.forEach(function (p) { ctx.globalAlpha = Math.max(0, p.life); ctx.fillStyle = "#1f6b3a"; ctx.font = "bold 16px system-ui, sans-serif"; ctx.textAlign = "center"; ctx.fillText(p.t, p.x, p.y); });
        ctx.globalAlpha = 1;
      }
      function frame(now) {
        if (!running) return;
        var dt = Math.min(0.05, (now - last) / 1000); last = now;
        spawnIn -= dt; if (spawnIn <= 0) { spawn(); spawnIn = Math.max(0.22, (0.55 + Math.random() * 0.6) * (1 - lvl() * 0.09)); }
        items.forEach(function (it) { it.vy += (140 + lvl() * 25) * dt; it.x += it.vx * dt; it.y += it.vy * dt; it.rot += it.vr * dt; if (it.x < it.r || it.x > W - it.r) it.vx *= -1; });
        items = items.filter(function (it) { return !it.dead && it.y < H + 60; });
        halves.forEach(function (h) { h.vy += 260 * dt; h.x += h.vx * dt; h.y += h.vy * dt; h.rot += h.vr * dt; h.life -= dt * 1.1; }); halves = halves.filter(function (h) { return h.life > 0; });
        bits.forEach(function (b) { b.vy += 300 * dt; b.x += b.vx * dt; b.y += b.vy * dt; b.life -= dt * 1.6; }); bits = bits.filter(function (b) { return b.life > 0; });
        pops.forEach(function (p) { p.y -= 30 * dt; p.life -= dt * 1.2; }); pops = pops.filter(function (p) { return p.life > 0; });
        draw(); raf = requestAnimationFrame(frame);
      }
      function onResize() { if (running) size(); }
      window.addEventListener("resize", onResize);
      size(); last = performance.now(); raf = requestAnimationFrame(frame);
      return { stop: function () { running = false; cancelAnimationFrame(raf); window.removeEventListener("resize", onResize); } };
    }

    /* ---------- 2. Tap rush ---------- */
    function tap(stage, api, names) {
      var grid = el("div", "g-tapgrid"), cells = [], on = -1, running = true, t = 0, bad = false;
      for (var i = 0; i < 12; i++) (function (k) {
        var c = el("button", "g-cell", ""); c.type = "button"; c.setAttribute("data-cell", String(k));
        c.addEventListener("pointerdown", function () {
          if (k !== on) return;
          if (bad) { api.add(-2); } else { api.add(1); }
          c.textContent = ""; c.classList.remove("lit"); on = -1; next();
        });
        cells.push(c); grid.appendChild(c);
      })(i);
      stage.appendChild(grid);
      function next() {
        if (!running) return; clearTimeout(t);
        if (on >= 0) { cells[on].textContent = ""; cells[on].classList.remove("lit"); }
        var k; do { k = Math.floor(Math.random() * 12); } while (k === on);
        var p = api.pts(), gap = Math.max(280, 850 - p * 28); // faster and faster as the score grows
        bad = p >= 8 && Math.random() < Math.min(0.35, 0.12 + (p - 8) * 0.01); // a bomb: do NOT tap it
        on = k; cells[k].textContent = bad ? "💣" : names[Math.floor(Math.random() * names.length)]; cells[k].classList.add("lit");
        t = setTimeout(function () { next(); }, gap);
      }
      next();
      return { stop: function () { running = false; clearTimeout(t); } };
    }

    /* ---------- 3. Match pairs (players alternate; a pair earns another go) ---------- */
    function matchGame() {
      var faces = shuffle(pool()).slice(0, 8), deck = shuffle(faces.concat(faces)), open = [], found = 0, moves = 0, lock = false, cells = [];
      status.textContent = "Match pairs";
      var bd = board(); area.appendChild(bd);
      var grid = el("div", "g-mgrid"); area.appendChild(grid);
      function refresh() { var nb = board(); area.replaceChild(nb, bd); bd = nb; }
      deck.forEach(function (face, i) {
        var c = el("button", "g-mcard", "?"); c.type = "button"; c.setAttribute("data-card", String(i));
        c.addEventListener("click", function () {
          if (lock || c.classList.contains("up") || c.classList.contains("gone")) return;
          c.classList.add("up"); c.textContent = face; open.push(i);
          if (open.length < 2) return;
          moves++; lock = true; var a = open[0], b = open[1]; open = [];
          if (deck[a] === deck[b]) {
            state.scores[state.cur]++; found++;
            setTimeout(function () { cells[a].classList.add("gone"); cells[b].classList.add("gone"); lock = false; refresh(); if (found === 8) finishMatch(); }, 450);
          } else {
            setTimeout(function () { [a, b].forEach(function (x) { cells[x].classList.remove("up"); cells[x].textContent = "?"; }); state.cur = (state.cur + 1) % state.n; lock = false; refresh(); }, 800);
          }
        });
        cells.push(c); grid.appendChild(c);
      });
      function finishMatch() { results(state.n === 1 ? "All 8 pairs in " + moves + " moves! 🎉" : null); }
    }

    /* ---------- 4. Dice race ---------- */
    function diceGame() {
      status.textContent = "Dice race: first to " + DICE_GOAL; var rolls = 0, over = false;
      var bd = board(); area.appendChild(bd);
      var die = el("div", "g-die", "🎲"), roll = el("button", "btn", ""), note = el("p", "g-hint", "");
      roll.type = "button"; area.appendChild(die); area.appendChild(roll); area.appendChild(note);
      function label() { roll.textContent = state.n === 1 ? "Roll" : playerName(state.cur) + ": Roll"; }
      label();
      roll.addEventListener("click", function () {
        if (over) return; var v = 1 + Math.floor(Math.random() * 6); rolls++;
        die.textContent = ["⚀", "⚁", "⚂", "⚃", "⚄", "⚅"][v - 1]; die.setAttribute("data-v", String(v));
        state.scores[state.cur] += v; note.textContent = playerName(state.cur) + " rolled " + v;
        if (state.scores[state.cur] >= DICE_GOAL) { over = true; setTimeout(function () { results(state.n === 1 ? "Reached " + DICE_GOAL + " in " + rolls + " rolls! 🎉" : playerName(state.cur) + " wins! 🎉"); }, 700); return; }
        if (state.n > 1) state.cur = (state.cur + 1) % state.n;
        var nb = board(); area.replaceChild(nb, bd); bd = nb; label();
      });
    }

    menu();
    return { stop: endAll };
  }
  window.TQGame = { mount: mount, emojiFor: emojiFor };
})();
