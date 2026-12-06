/* Table menu: GET /api/v1/table-qr/public/menu/{token}. View-only unless data.ordering_enabled, in which case an
   orderable dish gets a +/- stepper, a sticky cart bar opens a checkout, and "Send to the kitchen" posts the order
   (POST /api/v1/table-qr/public/order/{token}) -- no payment here, that stays at the counter (docs/TABLE_QR_ORDERING.md). */
"use strict";
(function () {
  var T = window.TQ, $ = function (id) { return document.getElementById(id); };
  // The guest's own order, kept on this phone: the order id from the server is the handle (nothing else is stored), so reopening the
  // QR page later shows where the order is (waiting / accepted / cooking / ready), who took it and, once the restaurant makes the
  // bill, the bill itself. Polls while the page is visible; forgets the order 12 h after it was placed or on "Hide".
  var trackTimer = null, trackId = null;
  var STORE = "tq.order." + (T.token() || "x").slice(0, 24);
  var STEPS = ["Order placed", "Cooking", "Bill"];
  var STAGE_AT = { waiting: 1, kitchen: 1, preparing: 1, ready: 2, billed: 2, paid: 3 }; // steps completed so far
  var STAGE_TEXT = {
    waiting:   ["Waiting for the staff", "Your order has been sent to our staff. They will confirm it shortly."],
    kitchen:   ["Order accepted", "Your order is with the kitchen."],
    preparing: ["Cooking now", "The kitchen is preparing your order."],
    ready:     ["Your order is ready", "Please collect it or wait at your table."],
    billed:    ["Your bill is ready", "Please pay at the counter or to your server."],
    paid:      ["Paid. Thank you!", "We hope you enjoyed your meal."],
    rejected:  ["Sorry, we could not take this order", "Please ask the staff."],
    cancelled: ["This order was cancelled", "Please ask the staff."]
  };
  function rupees(v) { return T.money(Math.round(Number(v) * 100)); }
  // Every order this guest placed in the last 12 h (a table can order again and again): one card each, newest first.
  var orders = {}, minimisedBy = {}, boxes = {}, lastBody = {};
  function loadIds() {
    try {
      var v = JSON.parse(localStorage.getItem(STORE) || "[]");
      if (!Array.isArray(v)) v = v && v.id ? [v] : []; // the first version kept just one order
      return v.filter(function (o) { return o && o.id && Date.now() - o.at < 12 * 3600 * 1000; }).slice(-8);
    } catch (e) { return []; }
  }
  function saveIds(list) { try { localStorage.setItem(STORE, JSON.stringify(list)); } catch (e) { /* private mode: this visit only */ } }
  function remember(id) { var l = loadIds().filter(function (o) { return o.id !== id; }); l.push({ id: id, at: Date.now() }); saveIds(l); }
  function forget(id) {
    saveIds(loadIds().filter(function (o) { return o.id !== id; }));
    delete orders[id];
    if (boxes[id]) { clearClock(boxes[id]); boxes[id].remove(); delete boxes[id]; }
    refreshShell();
  }
  function saved() { return loadIds().map(function (o) { return o.id; }); }
  // The cards share one section; the game below shows only while some order is still waiting or being cooked.
  function refreshShell() {
    var ids = Object.keys(boxes);
    $("track").hidden = ids.length === 0;
    var g = $("tqgame"); if (g) g.hidden = false; // games are there with or without an order
  }
  function clearClock(box) { if (box._clock) { clearInterval(box._clock); box._clock = null; } }
  function stopTracking() { if (trackTimer) { clearInterval(trackTimer); trackTimer = null; } }
  // A small animated scene per stage (SVG + CSS animation, no libraries): the bell rings while we wait, the pot bubbles and steams while it
  // cooks, the receipt slides out when the bill is ready, a tick when it is paid.
  var NS = "http://www.w3.org/2000/svg";
  function svg(tag, attrs, kids) {
    var e = document.createElementNS(NS, tag);
    Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
    (kids || []).forEach(function (c) { e.appendChild(c); });
    return e;
  }
  function sceneFor(stage) {
    var kind = stage === "waiting" ? "bell" : (stage === "kitchen" || stage === "preparing") ? "pot" : stage === "ready" ? "plate" : stage === "billed" ? "bill" : stage === "paid" ? "tick" : null;
    if (!kind) return null;
    var kids = [];
    if (kind === "bell") kids = [svg("g", { "class": "sc-swing" }, [svg("path", { d: "M60 24c-14 0-22 10-22 26v14l-8 10h60l-8-10V50c0-16-8-26-22-26z", fill: "#e3b341" }), svg("circle", { cx: 60, cy: 82, r: 6, fill: "#b8860b" })]), svg("circle", { cx: 60, cy: 20, r: 4, fill: "#b8860b" })];
    if (kind === "pot") kids = [
      svg("path", { "class": "sc-steam s1", d: "M44 40c-6-8 6-12 0-20", fill: "none", stroke: "#b9b2a3", "stroke-width": 4, "stroke-linecap": "round" }),
      svg("path", { "class": "sc-steam s2", d: "M60 40c-6-8 6-12 0-20", fill: "none", stroke: "#b9b2a3", "stroke-width": 4, "stroke-linecap": "round" }),
      svg("path", { "class": "sc-steam s3", d: "M76 40c-6-8 6-12 0-20", fill: "none", stroke: "#b9b2a3", "stroke-width": 4, "stroke-linecap": "round" }),
      svg("g", { "class": "sc-wobble" }, [svg("rect", { x: 28, y: 46, width: 64, height: 40, rx: 8, fill: "#c4552d" }), svg("rect", { x: 22, y: 42, width: 76, height: 8, rx: 4, fill: "#8f3a1d" }), svg("circle", { "class": "sc-bubble b1", cx: 46, cy: 66, r: 4, fill: "#f6c7a8" }), svg("circle", { "class": "sc-bubble b2", cx: 66, cy: 70, r: 3, fill: "#f6c7a8" })])];
    if (kind === "plate") kids = [svg("ellipse", { cx: 60, cy: 74, rx: 40, ry: 12, fill: "#e8e2d4" }), svg("path", { "class": "sc-pop", d: "M32 70c4-26 52-26 56 0z", fill: "#e3b341" })];
    if (kind === "bill") kids = [svg("g", { "class": "sc-slide" }, [svg("rect", { x: 34, y: 14, width: 52, height: 76, rx: 6, fill: "#fff", stroke: "#cfc8b8", "stroke-width": 3 }), svg("path", { d: "M44 34h32M44 48h32M44 62h20", stroke: "#b9b2a3", "stroke-width": 4, "stroke-linecap": "round" })])];
    if (kind === "tick") kids = [svg("circle", { cx: 60, cy: 52, r: 32, fill: "#1f6b3a" }), svg("path", { "class": "sc-draw", d: "M44 52l12 12 22-24", fill: "none", stroke: "#fff", "stroke-width": 7, "stroke-linecap": "round", "stroke-linejoin": "round" })];
    var el = svg("svg", { viewBox: "0 0 120 100", width: 120, height: 100, role: "img", "aria-label": "Order progress" }, kids);
    el.setAttribute("class", "scene scene-" + kind);
    return el;
  }
  function renderTrack(id, b) {
    var st = STAGE_TEXT[b.stage];
    if (!st) return;
    lastBody[id] = b;
    var minimised = !!minimisedBy[id];
    var box = boxes[id];
    if (!box) { // newest on top
      box = T.el("div", { className: "track", "data-id": id });
      boxes[id] = box;
      var holder = $("track");
      holder.insertBefore(box, holder.firstChild);
    }
    clearClock(box);
    box.textContent = "";
    box.setAttribute("data-stage", b.stage);
    box.className = "track" + (minimised ? " mini" : "");
    if (minimised) { // a slim bar that stays on screen: the stage, the running timer, and one tap to open the whole card
      var clockMini = timerFor(b, true, box);
      var open = T.el("button", { type: "button", className: "mini-open", "aria-expanded": "false" }, [
        T.el("span", { className: "mini-dot" + (b.stage === "paid" ? " ok" : "") }), T.el("strong", { text: st[0] }), clockMini, T.el("span", { className: "mini-go", text: "View order" })]);
      open.addEventListener("click", function () { minimisedBy[id] = false; renderTrack(id, lastBody[id]); box.scrollIntoView({ block: "start" }); });
      box.appendChild(open);
      refreshShell();
      return;
    }
    var scene = sceneFor(b.stage);
    if (scene) box.appendChild(T.el("div", { className: "scene-wrap" }, [scene]));
    var at0 = b.placed_at ? new Date(b.placed_at) : null;
    if (at0 && !isNaN(at0)) box.appendChild(T.el("p", { className: "oat", text: "Order placed at " + at0.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) }));
    box.appendChild(T.el("h2", { text: st[0] }));
    box.appendChild(T.el("p", { className: "muted", text: b.stage === "rejected" && b.reason ? "Reason: " + b.reason : st[1] }));
    if (b.handled_by && b.stage !== "rejected") box.appendChild(T.el("p", { className: "handled", text: "Taken by " + b.handled_by }));
    if (STAGE_AT[b.stage] !== undefined) {
      var at = STAGE_AT[b.stage];
      box.appendChild(T.el("ol", { className: "steps" }, STEPS.map(function (n, i) {
        return T.el("li", { className: i < at ? "done" : i === at ? "now" : "", text: n });
      })));
    }
    var clock = timerFor(b, false, box);
    if (clock) box.appendChild(clock);
    if (b.items && b.items.length) {
      box.appendChild(T.el("ul", { className: "tlines" }, b.items.map(function (i) { return T.el("li", { text: i.quantity + " × " + i.name }); })));
    }
    if (b.bill) {
      var bl = T.el("div", { className: "tbill" });
      bl.appendChild(T.el("h3", { text: "Bill " + b.bill.invoice }));
      bl.appendChild(T.el("ul", { className: "tlines" }, b.bill.lines.map(function (l) {
        return T.el("li", {}, [T.el("span", { text: l.quantity + " × " + l.name }), T.el("span", { text: rupees(l.amount) })]);
      })));
      bl.appendChild(T.el("p", { className: "ttotal" }, [T.el("span", { text: "Total" }), T.el("strong", { text: rupees(b.bill.total) })]));
      if (Number(b.bill.paid) > 0) bl.appendChild(T.el("p", { className: "ttotal" }, [T.el("span", { text: "Paid" }), T.el("span", { text: rupees(b.bill.paid) })]));
      if (b.stage === "billed") bl.appendChild(T.el("p", { className: "ttotal due" }, [T.el("span", { text: "To pay" }), T.el("strong", { text: rupees(b.bill.due) })]));
      box.appendChild(bl);
    }
    var finished = b.stage === "paid" || b.stage === "rejected" || b.stage === "cancelled";
    if (finished) saveIds(loadIds().filter(function (o) { return o.id !== id; })); // paid / rejected / cancelled: nothing stays saved on the phone (this card goes on Close or reload)
    var hide = T.el("button", { type: "button", className: "btn secondary", text: finished ? "Close" : "Minimise" });
    hide.addEventListener("click", function () { if (finished) forget(id); else { minimisedBy[id] = true; renderTrack(id, lastBody[id]); } }); // the order is never lost: it shrinks to a bar
    box.appendChild(hide);
    refreshShell();
    var dt = $("donetitle"), dx = $("donetext");
    if (dt && !$("orderdone").hidden) { dt.textContent = st[0]; dx.textContent = st[1]; }
  }
  // A live timer under the steps so the guest sees time moving: "Waiting 0:42" for the staff, "Cooking 4:10" with a bar that fills toward
  // what this kitchen usually takes (only when the server has that figure; otherwise the bar just keeps moving).
  function mmss(sec) { sec = Math.max(0, Math.floor(sec)); var m = Math.floor(sec / 60), r = sec % 60; return m + ":" + (r < 10 ? "0" : "") + r; }
  function timerFor(b, compact, box) {
    var from = null, label = null;
    if (b.stage === "waiting") { from = b.placed_at; label = "Waiting"; }
    else if (b.stage === "kitchen") { from = b.accepted_at; label = "In the kitchen queue"; }
    else if (b.stage === "preparing") { from = b.cooking_at || b.accepted_at; label = "Cooking"; }
    if (!from) return null;
    var skew = b.server_now ? Date.parse(b.server_now) - Date.now() : 0; // the phone's clock may be off: count from the server's time
    var start = Date.parse(from);
    var eta = b.stage === "preparing" || b.stage === "kitchen" ? b.eta_minutes : null;
    var txt = T.el("strong", { className: "tclock-n" });
    var bar = T.el("div", { className: "tbar" + (eta ? "" : " indeterminate") }, [T.el("span", { className: "tbar-in" })]);
    if (compact) { var one = T.el("span", { className: "mini-clock" }, [T.el("span", { text: label + " " }), txt]); } 
    var wrap = compact ? one : T.el("div", { className: "tclock", role: "timer" }, [T.el("span", { text: label + " " }), txt, bar]);
    if (eta && !compact) wrap.appendChild(T.el("p", { className: "tclock-eta", text: "Usually about " + eta + " min" }));
    function upd() {
      var sec = (Date.now() + skew - start) / 1000;
      txt.textContent = mmss(sec);
      if (eta && !compact) bar.firstChild.style.width = Math.min(95, Math.max(4, (sec / (eta * 60)) * 100)) + "%";
    }
    upd();
    box._clock = setInterval(upd, 1000);
    return wrap;
  }
  var knownIds = {};
  function pollOne(id) {
    return T.getJSON("/api/v1/table-qr/public/order-status/" + T.token() + "/" + id).then(function (r) {
      if (r.status === 404) { forget(id); return; }
      if (r.status !== 200 || !r.body) return;
      renderTrack(id, r.body);
    });
  }
  function pollAll() {
    if (document.visibilityState === "hidden") return;
    Object.keys(knownIds).forEach(function (id) {
      var b = lastBody[id];
      if (b && (b.stage === "paid" || b.stage === "rejected" || b.stage === "cancelled")) return; // finished: nothing more to ask
      pollOne(id);
    });
  }
  function trackOrder(id) {
    remember(id);
    knownIds[id] = true;
    minimisedBy[id] = false;
    pollOne(id);
    if (!trackTimer) {
      trackTimer = setInterval(pollAll, 6000);
      document.addEventListener("visibilitychange", pollAll);
    }
  }
  var FOOD = { veg: "Vegetarian", non_veg: "Non-vegetarian", egg: "Contains egg" };
  var data = null;
  var ordering = false;
  var hasTable = false;
  // "Call the staff": clean the table, water, bill please, other. One open request per kind; the phone follows it until a waiter marks it done.
  var CALLS = [["clean", "🧹", "Clean table"], ["water", "💧", "Water"], ["bill", "🧾", "Bill please"], ["other", "🙋", "Other"]];
  function initCall() {
    var box = $("callstaff"); if (!box) return;
    box.hidden = false; box.textContent = "";
    var h = document.createElement("strong"); h.textContent = "Need something? Call the staff"; box.appendChild(h);
    var row = document.createElement("div"); row.className = "callrow"; box.appendChild(row);
    var msg = document.createElement("p"); msg.className = "callmsg"; msg.setAttribute("role", "status"); box.appendChild(msg);
    var open = {}; // kind -> request id still waiting
    function say() { var k = Object.keys(open); msg.textContent = k.length ? "Request sent. The staff has been told and will come to your table." : ""; }
    function poll(kind) {
      var id = open[kind]; if (!id) return;
      T.getJSON("/api/v1/table-qr/public/request-status/" + T.token() + "/" + id).then(function (r) {
        if (r.status === 200 && r.body && r.body.status === "done") {
          delete open[kind]; var b = row.querySelector('[data-call="' + kind + '"]'); if (b) { b.classList.remove("sent"); b.disabled = false; }
          msg.textContent = "Done ✓ " + (CALLS.filter(function (c) { return c[0] === kind; })[0] || [0, 0, kind])[2] + " is taken care of."; return;
        }
        setTimeout(function () { poll(kind); }, 4000);
      }).catch(function () { setTimeout(function () { poll(kind); }, 6000); });
    }
    CALLS.forEach(function (c) {
      var b = document.createElement("button"); b.type = "button"; b.className = "callbtn"; b.setAttribute("data-call", c[0]);
      b.textContent = c[1] + " " + c[2];
      b.addEventListener("click", function () {
        var body = { kind: c[0] };
        if (c[0] === "other") { var t = window.prompt("What do you need?", ""); if (t === null) return; body.note = t.trim().slice(0, 200); }
        b.disabled = true;
        T.getJSON("/api/v1/table-qr/public/request/" + T.token(), { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then(function (r) {
          if (r.status === 201 && r.body && r.body.id) { open[c[0]] = r.body.id; b.classList.add("sent"); say(); poll(c[0]); }
          else { b.disabled = false; msg.textContent = T.errMessage(r); }
        }).catch(function () { b.disabled = false; msg.textContent = "Could not send. Please call the staff."; });
      });
      row.appendChild(b);
    });
  }
  var cart = {}; // key (itemId or itemId+"|"+variantId) -> {itemId, variantId, name, price, qty}

  function cartKey(itemId, variantId) { return variantId ? itemId + "|" + variantId : itemId; }
  function cartCount() {
    var n = 0;
    for (var k in cart) n += cart[k].qty;
    return n;
  }
  function cartTotal() {
    var t = 0;
    for (var k in cart) t += cart[k].qty * cart[k].price;
    return t;
  }

  function setQty(itemId, variantId, name, price, qty) {
    var key = cartKey(itemId, variantId);
    if (qty <= 0) { delete cart[key]; }
    else { cart[key] = { itemId: itemId, variantId: variantId, name: name, price: price, qty: qty }; }
    renderCartBar();
  }

  function stepperNode(label, itemId, variantId, price) {
    var key = cartKey(itemId, variantId);
    var out = T.el("output", { text: String((cart[key] || {}).qty || 0) });
    function refresh() { out.textContent = String((cart[key] || {}).qty || 0); }
    var minus = T.el("button", { type: "button", "aria-label": "Fewer " + label });
    minus.textContent = "−";
    var plus = T.el("button", { type: "button", "aria-label": "More " + label, className: (cart[key] ? "" : "add") });
    plus.textContent = cart[key] ? "+" : "Add";
    // Whichever button changes the quantity, both must agree afterwards on whether this is still "Add" (nothing in
    // the cart yet) or "+" (already there): decrementing back to 0 must turn "+" back into "Add", not leave it stuck.
    function syncPlus() {
      var inCart = !!cart[key];
      plus.className = inCart ? "" : "add";
      plus.textContent = inCart ? "+" : "Add";
    }
    minus.addEventListener("click", function () {
      var q = ((cart[key] || {}).qty || 0) - 1;
      setQty(itemId, variantId, label, price, q); refresh(); syncPlus();
    });
    plus.addEventListener("click", function () {
      var q = ((cart[key] || {}).qty || 0) + 1;
      setQty(itemId, variantId, label, price, q); refresh(); syncPlus();
    });
    return T.el("div", { className: "stepper" }, [minus, out, plus]);
  }

  function itemNode(it) {
    var cls = "item" + (it.sold_out ? " sold-out" : "");
    var name = T.el("div", { className: "name-row" }, [
      it.food_type ? T.el("span", { className: "fm " + it.food_type, role: "img", "aria-label": FOOD[it.food_type] || "" }) : null,
      T.el("h3", { text: it.name })
    ]);
    var orderable = ordering && !it.sold_out;
    var priceArea;
    if (it.variants && it.variants.length) {
      var rows = it.variants.map(function (v) {
        var row = T.el("div", { className: "vline" }, [
          T.el("span", { className: "vname", text: v.name + " · " + T.money(v.price) }),
          orderable ? stepperNode(it.name + ", " + v.name, it.id, v.id, v.price) : null
        ]);
        return row;
      });
      priceArea = T.el("div", {}, rows);
    } else {
      priceArea = T.el("div", {}, [
        T.el("p", { className: "price", text: T.money(it.price) }),
        orderable ? stepperNode(it.name, it.id, null, it.price) : null
      ]);
    }
    var body = T.el("div", { className: "body" }, [
      name,
      it.description ? T.el("p", { className: "desc", text: it.description }) : null,
      priceArea,
      it.sold_out ? T.el("span", { className: "sold-tag", text: "Sold out today" }) : null
    ]);
    var img = it.image ? T.el("img", { src: it.image, alt: "", loading: "lazy", decoding: "async", width: "84", height: "84" }) : null;
    if (img) img.addEventListener("error", function () { img.remove(); });
    return T.el("li", { className: cls, "data-name": (it.name + " " + (it.description || "")).toLowerCase(), "data-food": it.food_type === "veg" ? "veg" : it.food_type ? "nonveg" : "" }, [body, img]);
  }

  function render() {
    var menu = $("menu"); menu.textContent = "";
    var chips = $("chips"); chips.textContent = "";
    var byCat = {};
    data.items.forEach(function (it) { (byCat[it.category] = byCat[it.category] || []).push(it); });
    data.categories.forEach(function (c, i) {
      var id = "c" + i;
      var list = T.el("ul", { className: "items" }, (byCat[c.id] || []).map(itemNode));
      menu.appendChild(T.el("section", { className: "cat", id: id, "aria-labelledby": id + "-h" }, [T.el("h2", { id: id + "-h", text: c.name }), list]));
      chips.appendChild(T.el("a", { className: "chip", href: "#" + id, text: c.name }));
    });
    if (!data.items.length) T.showState($("state"), "The menu is being updated", "Please ask the staff for today's dishes.");
    chips.hidden = data.categories.length < 2;
    $("search-wrap").hidden = data.items.length < 6;
    // The Veg / Non-veg switch is for a menu that has BOTH kinds. A pure veg (or pure non-veg) place has nothing to switch between, so it
    // never shows a "Non-veg" choice that would only give an empty list.
    var hasVeg = data.items.some(function (i) { return i.food_type === "veg"; });
    var hasNon = data.items.some(function (i) { return i.food_type === "non_veg" || i.food_type === "egg"; });
    $("foodfilter").hidden = !(hasVeg && hasNon);
    if (!(hasVeg && hasNon)) foodFilter = "all";
    renderCartBar();
  }

  var foodFilter = "all"; // all | veg | nonveg (the guest's Veg / Non-veg switch)
  function setFood(v) {
    foodFilter = v;
    document.querySelectorAll("#foodfilter button").forEach(function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-food") === v ? "true" : "false"); });
    if (data) filter();
  }
  function filter() {
    var q = $("q").value.trim().toLowerCase(), any = false;
    document.querySelectorAll(".cat").forEach(function (sec) {
      var shown = 0;
      sec.querySelectorAll(".item").forEach(function (li) {
        var f = li.getAttribute("data-food"); // "" = no mark on the dish: shown under All only
        var ok = (!q || li.getAttribute("data-name").indexOf(q) !== -1) && (foodFilter === "all" || f === foodFilter);
        li.hidden = !ok; if (ok) shown++;
      });
      sec.hidden = shown === 0; if (shown) any = true;
    });
    $("none").hidden = any;
    $("chips").hidden = !!q || data.categories.length < 2;
  }

  function renderCartBar() {
    var bar = $("cartbar"), btn = $("cartbtn");
    if (!ordering) { bar.hidden = true; return; }
    var n = cartCount();
    if (n === 0) { bar.hidden = true; return; }
    bar.hidden = false;
    btn.textContent = "";
    btn.appendChild(T.el("span", { text: n + (n === 1 ? " item" : " items") }));
    btn.appendChild(T.el("span", { text: T.money(cartTotal()) }));
  }

  function renderCheckout() {
    var ul = $("cartlines"); ul.textContent = "";
    var total = $("carttotal"); total.hidden = cartCount() === 0;
    Object.keys(cart).forEach(function (key) {
      var c = cart[key];
      var minus = T.el("button", { type: "button", "aria-label": "Fewer " + c.name }); minus.textContent = "−";
      var out = T.el("output", { text: String(c.qty) });
      var plus = T.el("button", { type: "button", "aria-label": "More " + c.name }); plus.textContent = "+";
      minus.addEventListener("click", function () { setQty(c.itemId, c.variantId, c.name, c.price, c.qty - 1); renderCheckout(); render(); });
      plus.addEventListener("click", function () { setQty(c.itemId, c.variantId, c.name, c.price, c.qty + 1); renderCheckout(); render(); });
      ul.appendChild(T.el("li", { className: "cartline" }, [
        T.el("span", { className: "cname", text: c.name }),
        T.el("div", { className: "stepper" }, [minus, out, plus]),
        T.el("span", { className: "cprice", text: T.money(c.price * c.qty) })
      ]));
    });
    total.textContent = "";
    total.appendChild(T.el("span", { text: "Total" }));
    total.appendChild(T.el("span", { text: T.money(cartTotal()) }));
  }

  function openCheckout() {
    renderCheckout();
    $("checkouterr").hidden = true;
    $("checkout").hidden = false;
    document.body.style.overflow = "hidden";
  }
  function closeCheckout() {
    $("checkout").hidden = true;
    document.body.style.overflow = "";
  }

  function placeOrder() {
    var lines = Object.keys(cart).map(function (key) {
      var c = cart[key];
      return { item_id: c.itemId, variant_id: c.variantId, quantity: c.qty };
    });
    if (!lines.length) return;
    var btn = $("placeorder");
    btn.disabled = true; btn.textContent = "Sending…";
    var body = { lines: lines };
    var name = $("gname").value.trim(), phone = $("gphone").value.trim();
    if (!hasTable && !name && !phone) { // the restaurant-wide QR has no table: staff need a name or a number to call
      var e0 = $("checkouterr");
      e0.textContent = "Enter your name or mobile number so we can call you when the order is ready.";
      e0.hidden = false;
      return;
    }
    if (name) body.guest_name = name;
    if (phone) body.guest_phone = phone;
    T.getJSON("/api/v1/table-qr/public/order/" + T.token(), { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then(function (res) {
        btn.disabled = false; btn.textContent = "Send to the kitchen";
        if (res.status === 201) {
          cart = {}; render(); // redraws every stepper back to 0, not just the cart bar
          closeCheckout();
          var pend = !!(res.body && res.body.pending); // staff confirm first: nothing is in the kitchen yet
          $("donetitle").textContent = pend ? "Waiting for the staff" : "Sent to the kitchen";
          $("donetext").textContent = pend ? "Your order has been sent to our staff. They will confirm it shortly, then it goes to the kitchen. Pay at the counter whenever you're ready."
                                           : "Your order has reached the kitchen. Pay at the counter whenever you're ready.";
          $("orderdone").hidden = false;
          if (res.body && res.body.id) trackOrder(res.body.id);
          return;
        }
        var err = $("checkouterr");
        err.textContent = res.status === 429 ? T.errMessage(res) : T.errMessage(res);
        err.hidden = false;
      }).catch(function () {
        btn.disabled = false; btn.textContent = "Send to the kitchen";
        var err = $("checkouterr");
        err.textContent = "No connection. Check your internet and try again.";
        err.hidden = false;
      });
  }

  function load() {
    var tok = T.token(), state = $("state");
    state.hidden = true;
    $("loading").hidden = false;
    if (!tok) { $("loading").hidden = true; T.inactive(state); return; }
    T.getJSON("/api/v1/table-qr/public/menu/" + tok).then(function (res) {
      $("loading").hidden = true; $("main").setAttribute("aria-busy", "false");
      if (res.status === 404) { T.inactive(state); return; }
      if (res.status === 429) { T.showState(state, "Please wait a moment", "Too many people opened the menu at once. Try again in a minute.", load); return; }
      if (res.status !== 200) { T.showState(state, "The menu could not be loaded", T.errMessage(res), load); return; }
      data = res.body;
      ordering = !!data.ordering_enabled;
      hasTable = !!data.table;
      if (hasTable) initCall();
      if (ordering && !hasTable) { // common QR: a takeaway order, so ask for a contact
        $("gname").placeholder = "Your name (needed if no number)";
        $("gphone").placeholder = "10-digit mobile number (needed if no name)";
      }
      $("rest").textContent = data.restaurant.name;
      document.title = data.restaurant.name + " · " + (ordering ? "Order" : "Menu");
      if (data.table) { $("table").textContent = "Table " + data.table.label; $("table").hidden = false; }
      render();
      $("view-note").hidden = ordering;
      if (data.tax_note) { $("tax").textContent = data.tax_note; $("tax").hidden = false; }
      if (data.review_path) { $("cta-link").setAttribute("href", data.review_path); $("cta").hidden = false; }
    }).catch(function () {
      $("loading").hidden = true;
      T.showState(state, "No connection", "Check your internet connection and try again.", load);
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    $("q").addEventListener("input", function () { if (data) filter(); });
    document.querySelectorAll("#foodfilter button").forEach(function (b) { b.addEventListener("click", function () { setFood(b.getAttribute("data-food")); }); });
    $("cartbtn").addEventListener("click", openCheckout);
    $("closecheckout").addEventListener("click", closeCheckout);
    $("placeorder").addEventListener("click", placeOrder);
    $("orderagain").addEventListener("click", function () { $("orderdone").hidden = true; });
    load();
    if (window.TQGame && $("tqgame")) window.TQGame.mount($("tqgame"), function () {
      var names = []; Object.keys(lastBody).forEach(function (i) { (lastBody[i].items || []).forEach(function (x) { names.push(x.name); }); }); return names;
    });
    saved().forEach(trackOrder); // a guest who reopens the QR page sees every order again
  });
})();
