/* Table menu: GET /api/v1/table-qr/public/menu/{token}. View-only unless data.ordering_enabled, in which case an
   orderable dish gets a +/- stepper, a sticky cart bar opens a checkout, and "Send to the kitchen" posts the order
   (POST /api/v1/table-qr/public/order/{token}) -- no payment here, that stays at the counter (docs/TABLE_QR_ORDERING.md). */
"use strict";
(function () {
  var T = window.TQ, $ = function (id) { return document.getElementById(id); };
  var FOOD = { veg: "Vegetarian", non_veg: "Non-vegetarian", egg: "Contains egg" };
  var data = null;
  var ordering = false;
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
    return T.el("li", { className: cls, "data-name": (it.name + " " + (it.description || "")).toLowerCase() }, [body, img]);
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
    renderCartBar();
  }

  function filter() {
    var q = $("q").value.trim().toLowerCase(), any = false;
    document.querySelectorAll(".cat").forEach(function (sec) {
      var shown = 0;
      sec.querySelectorAll(".item").forEach(function (li) {
        var ok = !q || li.getAttribute("data-name").indexOf(q) !== -1;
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
    if (name) body.guest_name = name;
    if (phone) body.guest_phone = phone;
    T.getJSON("/api/v1/table-qr/public/order/" + T.token(), { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then(function (res) {
        btn.disabled = false; btn.textContent = "Send to the kitchen";
        if (res.status === 201) {
          cart = {}; render(); // redraws every stepper back to 0, not just the cart bar
          closeCheckout();
          $("orderdone").hidden = false;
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
    $("cartbtn").addEventListener("click", openCheckout);
    $("closecheckout").addEventListener("click", closeCheckout);
    $("placeorder").addEventListener("click", placeOrder);
    $("orderagain").addEventListener("click", function () { $("orderdone").hidden = true; });
    load();
  });
})();
