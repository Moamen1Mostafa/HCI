/* OLIVE / TABLE — tablet UI (Figma screens S-01 … S-18)
 * Connects to the Python hub over a WebSocket (ws://<host>:8765).
 * Hub → tablet: init, context, menu, bt_devices, cursor, click, gesture, palm,
 *               order_result, order_status, redeem_result, game_session,
 *               game_connected, registered, toast, error, reset_session
 */
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

const S = {
  ws: null, menu: null, rewards: [], ctx: null, screen: "welcome",
  inputMode: "touch", handControl: false, lang: null,
  cart: new Map(), cat: null, showAll: false, sheetItem: null, sheetQty: 1,
  orderKey: null, sending: false, lastOrder: null, devices: [], regMac: null, redeemId: null,
  game: null, gameTimer: null, lastCursor: 0, hoverEl: null, trail: [],
};

// ================================================================ socket
function connect() {
  const ws = new WebSocket(`ws://${location.hostname || "localhost"}:8765`);
  S.ws = ws;
  ws.onopen = () => $("#conn-lost").classList.add("hidden");
  ws.onclose = () => { $("#conn-lost").classList.remove("hidden"); setTimeout(connect, 1500); };
  ws.onmessage = (e) => onMessage(JSON.parse(e.data));
}
const send = (m) => S.ws && S.ws.readyState === 1 && S.ws.send(JSON.stringify(m));

function onMessage(m) {
  switch (m.type) {
    case "init": S.menu = m.menu; S.rewards = m.rewards; render(); break;
    case "menu": S.menu = m.menu; dropUnavailable(); render(); break;
    case "context": onContext(m.context); break;
    case "bt_devices": S.devices = m.devices; renderDevices(); break;
    case "cursor": onCursor(m); break;
    case "click": onHandClick(); break;
    case "gesture": onGesture(m.name, m.score); break;
    case "palm": onPalm(); break;
    case "order_result": onOrderResult(m); break;
    case "order_status": onOrderStatus(m); break;
    case "redeem_result": onRedeemResult(m); break;
    case "game_session": showGameQR(m); break;
    case "game_connected": if (S.game && S.game.token === m.token) { S.game.connected = true; renderGames(); toast("Game connected", "Have fun! Your order stays on this tablet."); } break;
    case "registered": closeModal("signin"); toast(`Welcome, ${m.user}!`, "Your account is linked to your phone. Points start with your next order."); go("home"); break;
    case "toast": toast(m.text, "", null, m.kind === "warn" ? "warn" : ""); break;
    case "error": if (m.for === "place_order") { S.sending = false; render(); } toast(m.text, "", null, "warn"); break;
    case "reset_session": resetSession(); break;
  }
}

// ================================================================ helpers
const money = (n) => `EGP ${n}`;
const itemById = (id) => S.menu?.items.find((i) => i.id === id);
const cartCount = () => [...S.cart.values()].reduce((a, b) => a + b, 0);
const cartTotal = () => [...S.cart].reduce((s, [id, q]) => s + (itemById(id)?.price || 0) * q, 0);
const lang = () => S.lang || S.ctx?.language || "en";
const catName = (c) => (lang() === "ar" && c.ar ? c.ar : c.name);
const handOn = () => S.handControl && S.inputMode === "gesture";
const cameraOn = () => !!S.ctx?.modules?.gesture;
const photo = (i, big) => {
  const src = big && i.detail_img ? i.detail_img : i.img;
  return src ? `<img src="img/${src}" alt="${esc(i.name)}">` : `<span>${i.emoji || "🍽️"}</span>`;
};

// ================================================================ context
function onContext(ctx) {
  const prev = S.ctx;
  S.ctx = ctx;
  if (prev && prev.user?.id !== ctx.user?.id) S.cat = null;
  render();
}

// ================================================================ navigation
function go(screen) {
  S.screen = screen;
  $$(".screen").forEach((el) => el.classList.toggle("active", el.id === "s-" + screen));
  if (screen === "review") S.orderKey = S.orderKey || newKey();
  ["sheet", "redeem"].forEach(closeModal);
  render();
  $(`#s-${screen}`).scrollTop = 0;
}
function back() {
  for (const id of ["sheet", "redeem", "signin", "help"]) if (!$("#" + id).classList.contains("hidden")) return closeModal(id);
  const parent = { menu: "home", review: "menu", success: "home", rewards: "home", games: "home", home: "welcome" };
  go(parent[S.screen] || "home");
}
const openModal = (id) => $("#" + id).classList.remove("hidden");
function closeModal(id) { $("#" + id).classList.add("hidden"); if (id === "sheet") S.sheetItem = null; }
const newKey = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random());

// ================================================================ render
function render() {
  if (!S.menu || !S.ctx) return;
  const c = S.ctx, u = c.user;
  document.body.className = [`theme-${c.theme}`, c.large_targets && "large-targets", S.screen === "welcome" && "welcome", handOn() && "hand-mode"].filter(Boolean).join(" ");

  // nav + session bar
  $$(".tab").forEach((t) => t.classList.toggle("active", t.dataset.go === S.screen || (t.dataset.go === "menu" && ["menu", "review"].includes(S.screen))));
  $("#cart-label").textContent = `Order · ${cartCount()} · ${money(cartTotal())}`;
  if (S.hoverEl && !document.body.contains(S.hoverEl)) { S.hoverEl = null; $("#pointer-title").textContent = "Pointing at nothing yet"; }
  $("#sess-who").textContent = u ? `${u.name} · ${u.points} points` : "Welcome, guest";
  $("#sess-status").textContent = cameraOn() ? (handOn() ? "Camera on · Hand control" : "Camera on · Touch") : "Camera off";
  $("#warnings").innerHTML = (c.warnings || []).map((w) => `<div class="warning"><svg><use href="#i-alert"/></svg>${esc(w.text)}</div>`).join("");
  $("#modules").innerHTML = `Context` + [["gesture", "Camera"], ["bluetooth", "Bluetooth"]].map(([m, n]) =>
    `<i class="dot ${c.modules?.[m] || c.modules?.[m + "-sim"] ? "ok" : ""}"></i>${n}`).join("") + `<i class="dot ${c.games_unlocked ? "ok" : ""}"></i>Beacon`;

  renderWelcome(); renderHome();
  if (S.screen === "menu") renderMenu();
  if (S.screen === "review") renderReview();
  if (S.screen === "rewards") renderRewards();
  if (S.screen === "games") renderGames();
  renderCtxPanel();
}

function renderWelcome() {
  const u = S.ctx.user, ar = lang() === "ar";
  $("#welcome-title").innerHTML = u ? `Welcome back,<br>${esc(u.name)}.` : ar ? "مكانك<br>على الطاولة." : "A place at<br>the table.";
  $("#welcome-sub").textContent = u ? `${S.ctx.period_label} is ready. Your points and favourites are waiting.` :
    ar ? "اجلس واسترخِ. تصفح قائمتنا واعتبر المكان بيتك." : "Settle in. Explore our menu and make yourself at home.";
  $("#btn-start").textContent = u ? `Continue as ${u.name}` : ar ? "المتابعة كضيف" : "Continue as guest";
  $("#welcome-fine").textContent = u ? `${u.points} points · recognised by your phone's Bluetooth` : "No account or personal details needed to order or play.";
  $("#btn-signin").textContent = u ? "Not you? Continue as guest" : "Sign in with your phone";
  $("#signin-hint").textContent = u ? "Your phone stays yours. We only read its Bluetooth address." : "Bring your registered phone close. We recognise it by Bluetooth.";
  $("#welcome-cam").textContent = cameraOn() ? "Camera on · Hand control is always optional" : "Camera off · Hand control is always optional";
  $(".hand-invite").classList.toggle("hidden", !cameraOn());
}

function renderHome() {
  const c = S.ctx, u = c.user;
  $("#home-title").textContent = u ? `${c.greeting}.` : "Make yourself at home.";
  $("#home-sub").textContent = u ? `${c.period_label} · ${u.diet?.includes("vegetarian") ? "showing vegetarian dishes" : u.age_group === "child" ? "kids' favourites first" : "your favourites are on top"}.`
    : `Choose how you'd like to spend your time at the table · ${c.period_label}.`;
  $("#home-games").classList.toggle("locked", !c.games_unlocked);
  $("#home-games-text").textContent = c.games_unlocked ? "A moment of play on your phone. Bluetooth is needed to connect."
    : "Games open only inside the restaurant. We couldn't find the restaurant beacon yet.";
  $("#member-name").textContent = u ? u.name : "Welcome, guest";
  $("#member-sub").textContent = u ? `${u.points} points` : "No account needed";
  const next = u && S.rewards.find((r) => r.cost > u.points);
  $("#member-line").textContent = u ? (next ? `${next.cost - u.points} points to ${next.short}.` : "You can redeem any reward today.") : "A little treat for next time.";
  $("#member-line2").textContent = u ? "Points post when staff mark your order completed." : "Rewards are optional. You can order and play without sharing personal details.";
  const re = (c.reorder || []).map(itemById).filter((i) => i && i.available !== false);
  $("#reorder-box").classList.toggle("hidden", !re.length);
  $("#reorder-names").textContent = re.map((i) => i.name).join(" + ");
}

function currentCats() { return S.ctx.category_order; }
function catInfo(id) {
  if (id === "foryou") return { id, name: "For you", ar: "لك", title: "Picked for you.", sub: "Your favourites, ready when you are." };
  return S.menu.categories.find((x) => x.id === id);
}

function renderMenu() {
  const c = S.ctx, cats = currentCats();
  if (!S.cat || !cats.includes(S.cat)) S.cat = cats[0];
  const info = catInfo(S.cat);
  $("#cat-title").textContent = lang() === "ar" && info.ar ? info.ar : info.title || info.name;
  $("#cat-sub").textContent = info.sub || "";
  $("#mode-controls").innerHTML = handOn()
    ? `<span class="mode-chip"><svg><use href="#i-hand"/></svg>Hand control active</span><span class="status"><svg><use href="#i-check"/></svg>Camera on</span>
       <button class="link-btn" data-target data-action="touch">Turn camera off</button><button class="btn outline" data-target data-action="touch">Use touch instead</button>`
    : `<button class="btn outline" data-target data-action="hand">Touch <svg><use href="#i-tick"/></svg> / Hand control</button>`;
  $("#cat-rail").innerHTML = cats.map((id) => `<button class="cat ${id === S.cat ? "current" : ""}" data-target data-cat="${id}" data-label="${esc(catName(catInfo(id)))}">${esc(catName(catInfo(id)))}</button>`).join("");

  const items = S.cat === "foryou" ? c.favorites.map(itemById).filter(Boolean)
    : S.menu.items.filter((i) => i.cat === S.cat && (S.showAll || c.visible_items.includes(i.id)));
  $("#featured").innerHTML = S.cat === cats[0] && c.featured.length && S.cat !== "foryou"
    ? c.featured.map((id) => itemById(id)).filter(Boolean).map((i) => `<span class="status"><svg><use href="#i-check"/></svg>${c.user ? "Recommended for you" : "Popular this " + (c.meal_period === "late" ? "evening" : c.meal_period)}: ${esc(i.name)}</span>`).join("") : "";
  $("#grid").innerHTML = items.map(cardHtml).join("") || `<div class="empty">Nothing here right now.</div>`;
  renderOrderPanel();
}

function cardHtml(i) {
  const c = S.ctx, why = c.hidden_reason[i.id], unavailable = i.available === false, notNow = why && !unavailable;
  const inCart = S.cart.get(i.id);
  const badge = unavailable ? `<span class="status"><svg><use href="#i-ban"/></svg>Not available today</span>`
    : inCart ? `<span class="status"><svg><use href="#i-tick"/></svg>In your order · ${inCart}</span>` : "";
  const btn = unavailable ? `<button class="btn disabled" disabled>Unavailable</button>`
    : notNow ? `<button class="btn disabled" disabled>${why.startsWith("Not served") ? "Not served now" : why}</button>`
    : `<button class="btn outline" data-target data-add="${i.id}" data-label="Add ${esc(i.name)}"><svg><use href="#i-plus"/></svg>Add</button>`;
  const tags = (c.favorites.includes(i.id) ? `<span class="fav">♥ favourite</span>` : "") + (i.tags.includes("vegetarian") ? `<span class="tag">vegetarian</span>` : "") + (i.tags.includes("spicy") ? `<span class="tag">spicy</span>` : "");
  return `<div class="card ${notNow ? "off" : ""}">
    <button class="photo" data-target data-open="${i.id}" data-label="${esc(i.name)}">${photo(i)}${badge}</button>
    <h3>${esc(i.name)}</h3>
    <p>${tags ? tags + "<br>" : ""}${esc(i.desc)}</p>
    <div class="foot"><span class="price">${money(i.price)}</span>${btn}</div></div>`;
}

function renderOrderPanel() {
  const lines = [...S.cart];
  $("#panel-meta").textContent = `Table ${S.ctx.table} · ${cartCount()} item${cartCount() === 1 ? "" : "s"}`;
  $("#panel-lines").innerHTML = lines.length ? lines.map(([id, q]) => `<div class="pl"><b>${q} × ${esc(itemById(id).name)}</b><small>${money(itemById(id).price * q)}</small></div>`).join("")
    : `<div class="pl"><small>Nothing yet. Add a dish to start.</small></div>`;
  $("#panel-total").textContent = money(cartTotal());
  $("#hb-title").textContent = `Review order · ${cartCount()} item${cartCount() === 1 ? "" : "s"}`;
  $("#hb-sub").textContent = `${money(cartTotal())} · Table ${S.ctx.table}`;
}

function lineHtml(id, q, editable) {
  const i = itemById(id);
  return `<div class="line"><div class="thumb">${photo(i)}</div>
    <div class="nm"><b>${esc(i.name)}</b><small>${q} × ${money(i.price)}</small></div>
    ${editable ? `<div class="stepper"><button data-target data-dec="${id}" aria-label="One less"><svg><use href="#i-minus"/></svg></button><b>${q}</b>
      <button data-target data-inc="${id}" aria-label="One more"><svg><use href="#i-plus"/></svg></button></div>
      <button class="remove" data-target data-remove="${id}">Remove</button>` : ""}
    <span class="amt">${money(i.price * q)}</span></div>`;
}

function renderReview() {
  const lines = [...S.cart];
  $("#rv-meta").textContent = `Table ${S.ctx.table} · ${cartCount()} item${cartCount() === 1 ? "" : "s"}`;
  $("#review-lines").innerHTML = lines.length ? lines.map(([id, q]) => lineHtml(id, q, true)).join("")
    : `<div class="empty">Your order is empty.<br><br><button class="btn primary" data-target data-go="menu">Browse the menu</button></div>`;
  $("#review-total").textContent = `Total · ${money(cartTotal())}`;
  const b = $("#btn-place");
  b.disabled = !lines.length || S.sending;
  b.textContent = S.sending ? "Sending your order…" : `Place order · ${money(cartTotal())}`;
}

function renderSuccess() {
  const o = S.lastOrder;
  if (!o) return;
  const label = { received: "Received", preparing: "Being prepared", ready: "Ready to serve", completed: "Completed", cancelled: "Cancelled" }[o.status] || o.status;
  $("#ok-chip").textContent = `${label} · ${o.ref} · Table ${o.table_no}`;
  $("#ok-lines").innerHTML = o.items.map((l) => lineHtml(l.id, l.qty, false)).join("");
  $("#ok-total").textContent = `Total · ${money(o.total)}`;
  if (o.user_id) {
    $("#ok-points-title").textContent = o.points_posted_now ? `+${o.points_posted_now} points added!` : "Points come a little later.";
    $("#ok-points").textContent = o.points_posted_now ? "Thank you. Your new balance is on the Rewards page."
      : `You'll earn ${o.points_pending} points. For members, points post only when staff mark the order Completed — not when it is sent.`;
  } else {
    $("#ok-points-title").textContent = "Collect points next time.";
    $("#ok-points").textContent = "Sign in with your phone before ordering to earn 1 point for every EGP 10.";
  }
}

function renderRewards() {
  const u = S.ctx.user;
  if (!u) {
    $("#rewards-body").innerHTML = `<div class="panel locked-box"><svg><use href="#i-user"/></svg><h2>Sign in to see your points</h2>
      <p class="muted">We recognise members by their phone's Bluetooth — no passwords to type on a shared tablet.</p>
      <button class="btn primary" data-target data-action="signin">Sign in with your phone</button></div>`;
    return;
  }
  const next = S.rewards.find((r) => r.cost > u.points);
  const pct = next ? Math.min(100, Math.round((u.points / next.cost) * 100)) : 100;
  $("#rewards-body").innerHTML = `<div class="loyalty">
      <div class="panel balance"><small>${esc(u.name)} · member</small><div class="pts">${u.points}</div><small>points available</small></div>
      <div class="panel"><b>${next ? `${next.cost - u.points} points to ${esc(next.short)}` : "Every reward is unlocked"}</b>
        <div class="progress"><div style="width:${pct}%"></div></div>
        <small class="muted">1 point for every EGP 10. Points post when staff mark your order completed.</small>
        <div style="margin-top:12px">${(u.ledger || []).map((l) => `<div class="hist"><span>${esc(l.reason)}</span><b class="${l.delta > 0 ? "plus" : "minus"}">${l.delta > 0 ? "+" : ""}${l.delta}</b></div>`).join("")}</div></div>
    </div>
    <div class="reward-grid">${S.rewards.map((r) => {
      const ok = u.points >= r.cost;
      return `<div class="panel reward"><div class="rimg">${r.img ? `<img src="img/${r.img}" alt="">` : r.emoji}</div>
        ${ok ? `<span class="status"><svg><use href="#i-gift"/></svg>${r.cost} points</span>` : `<span class="status warn"><svg><use href="#i-lock"/></svg>Locked · ${r.cost} pts</span>`}
        <h3>${esc(r.name)}.</h3>
        <button class="btn ${ok ? "outline" : "disabled"}" ${ok ? `data-target data-redeem="${r.id}"` : "disabled"}>${ok ? "Redeem" : `${r.cost - u.points} more points needed`}</button></div>`;
    }).join("")}</div>`;
}

const GAMES = [
  { id: "trivia", name: "Table Trivia", em: "❓", d: "Quick food questions for the whole table." },
  { id: "tap", name: "Tap the Tomato", em: "🍅", d: "A 20-second reflex game." },
  { id: "memory", name: "Kitchen Memory", em: "🧠", d: "Match the dishes, beat your friends." },
];
function renderGames() {
  const c = S.ctx;
  if (!c.games_unlocked) {
    $("#games-sub").textContent = "Games are for guests at the table.";
    $("#games-body").innerHTML = `<div class="panel locked-box"><svg><use href="#i-bt"/></svg><h2>We couldn't confirm you're at the table.</h2>
      <p class="muted">Games unlock when the restaurant's Bluetooth beacon is in range. Make sure you're seated inside, then try again.</p>
      <div class="row" style="justify-content:center"><button class="btn primary" data-target data-action="staff">Ask staff · Table ${c.table}</button>
      <button class="btn outline" data-target data-go="home">Back home</button></div></div>`;
    return;
  }
  if (!S.game) {
    $("#games-sub").textContent = "Pick a game. It opens on your phone, your order stays on this tablet.";
    $("#games-body").innerHTML = `<div class="games-grid">${GAMES.map((g) => `<div class="panel game"><div class="gi">${g.em}</div><h3>${g.name}</h3>
      <small class="muted">${g.d}</small><button class="btn primary" data-target data-game="${g.id}">Play on my phone</button></div>`).join("")}</div>`;
    return;
  }
  const g = GAMES.find((x) => x.id === S.game.game) || GAMES[0];
  $("#games-sub").textContent = `${g.name} · Connect your phone to this table session.`;
  const step = (n, title, sub, done) => `<div class="step ${done ? "done" : ""}"><span class="num"><svg style="width:14px;height:14px"><use href="#i-check"/></svg>${n}</span><div><b>${title}</b><small>${sub}</small></div></div>`;
  $("#games-body").innerHTML = `<div class="qr-layout">
     <div><div class="panel qr-panel"><div id="qr"></div><div><h2>Play on your phone</h2>
       <span class="status">Table ${c.table} · single-use code</span><p class="muted small">Expires in <b id="qr-left"></b>. Single-use session.</p></div></div>
       <div class="row" style="margin-top:18px"><button class="btn outline" data-target data-action="newcode">New code</button>
       <button class="link-btn" data-target data-action="cancelgame">Cancel</button></div>
       <p class="fine">A new code invalidates the previous one. This code is only for games — never orders or payments.</p></div>
     <div class="panel steps-list"><h2>Three simple steps.</h2>
       ${step(1, "Scan the game code", "Use your phone camera to open this table's hand-off.", true)}
       ${step(2, "Allow Bluetooth", "We check the restaurant beacon is nearby.", c.games_unlocked)}
       ${step(3, "Wait for connection", "Keep your phone near the table and follow its instructions.", S.game.connected)}
       <hr style="margin:12px 0"><small class="muted">No personal data needed. Your order stays on this tablet.</small></div></div>`;
  if (window.QRCode) new QRCode($("#qr"), { text: S.game.url, width: 216, height: 216, colorDark: "#173e32" });
  else $("#qr").innerHTML = `<div><b>QR · offline</b><br>${esc(S.game.url)}</div>`;
  tickQR();
}
function tickQR() {
  const left = Math.max(0, Math.round((S.game.expires - Date.now()) / 1000));
  if ($("#qr-left")) $("#qr-left").textContent = `${String(Math.floor(left / 60)).padStart(2, "0")}:${String(left % 60).padStart(2, "0")}`;
}

function renderDevices() {
  if ($("#signin").classList.contains("hidden")) return;
  const btOnline = S.ctx?.modules?.bluetooth || S.ctx?.modules?.["bluetooth-sim"];
  $("#si-devices").innerHTML = !btOnline ? `<p class="status warn">The Bluetooth service isn't running on this tablet.</p>`
    : !S.devices.length ? `<p class="muted">No phones found yet. Scanning every few seconds…</p>`
    : S.devices.map((d) => `<div class="device"><div><b>${esc(d.name)}</b><small>${d.masked}${d.rssi != null ? ` · signal ${d.rssi} dBm` : ""}${d.user ? ` · registered to ${esc(d.user)}` : ""}</small></div>
      ${d.user ? `<button class="btn primary" data-target data-signin="${d.mac}">This is me</button>` : `<button class="btn outline" data-target data-register="${d.mac}">Register this phone</button>`}</div>`).join("");
}

function renderCtxPanel() {
  const c = S.ctx;
  $("#ctx-rules").innerHTML = c.rules_fired.map((r) => `<li>${esc(r)}</li>`).join("");
  if (document.activeElement !== $("#demo-hour")) $("#demo-hour").value = c.hour;
  $("#demo-hour-v").textContent = `${String(c.hour).padStart(2, "0")}:00${c.hour_overridden ? " (demo)" : ""}`;
  $("#demo-user").value = c.user && ["U001", "U002", "U003"].includes(c.user.id) ? c.user.id : "";
  $("#demo-beacon").checked = c.games_unlocked;
  $("#demo-person").checked = c.person_present;
  $("#demo-hand").checked = c.hand_present;
  $("#demo-dark").checked = c.large_targets;
}

// ================================================================ cart & orders
function addToCart(id, qty = 1) {
  const item = itemById(id);
  if (!item || item.available === false) return toast("That dish isn't available today.", "", null, "warn");
  const before = S.cart.get(id) || 0;
  S.cart.set(id, Math.min(before + qty, 20));
  S.orderKey = null;
  toast(`${item.name} added`, `${S.cart.get(id)} in your order · ${money(item.price)} · Total ${money(cartTotal())}`,
    () => { before ? S.cart.set(id, before) : S.cart.delete(id); render(); });
  render();
}
function setQty(id, q) { if (q <= 0) S.cart.delete(id); else S.cart.set(id, Math.min(q, 20)); S.orderKey = null; render(); }
function dropUnavailable() {
  for (const id of [...S.cart.keys()]) if (itemById(id)?.available === false) { S.cart.delete(id); toast(`${itemById(id).name} is no longer available`, "We removed it from your order.", null, "warn"); }
}
function placeOrder() {
  if (!S.cart.size || S.sending) return;
  S.sending = true;
  S.orderKey = S.orderKey || newKey();
  render();
  send({ type: "place_order", key: S.orderKey, input_mode: S.inputMode, items: [...S.cart].map(([id, qty]) => ({ id, qty })) });
  setTimeout(() => { if (S.sending) { S.sending = false; render(); toast("Connection is slow", "Your order isn't confirmed yet. Try again — it will never be sent twice.", null, "warn"); } }, 7000);
}
function onOrderResult(m) {
  S.sending = false;
  S.cart.clear(); S.orderKey = null;
  S.lastOrder = m.order;
  go("success");
  renderSuccess();
}
function onOrderStatus(m) {
  if (!S.lastOrder || S.lastOrder.ref !== m.ref) return;
  S.lastOrder.status = m.status;
  if (m.points_posted) { S.lastOrder.points_posted_now = m.points_posted; toast(`+${m.points_posted} points added`, `Order ${m.ref} is completed. Thank you!`); }
  else toast(`Order ${m.ref}: ${m.status}`, "Update from the kitchen.", null, "plain");
  renderSuccess();
}

function openRedeem(id) {
  const r = S.rewards.find((x) => x.id === id), u = S.ctx.user;
  S.redeemId = id;
  $("#rd-title").textContent = `${r.short}, on us.`;
  $("#rd-text").textContent = `Use ${r.cost} of your ${u.points} points for one ${r.short.toLowerCase()} reward.`;
  $("#rd-after").textContent = `Balance after redemption · ${u.points - r.cost} points`;
  $("#rd-yes").textContent = `Redeem · ${r.cost} points`;
  openModal("redeem");
}
function onRedeemResult(m) {
  closeModal("redeem");
  toast(`${m.reward.short} redeemed`, `Show code ${m.code} to staff. It's also in their dashboard.`);
}

// ================================================================ item sheet
function openSheet(id) {
  const i = itemById(id);
  S.sheetItem = i; S.sheetQty = 1;
  $("#sheet-photo").innerHTML = photo(i, true);
  $("#sheet-badge").textContent = i.badge || "";
  $("#sheet-badge").classList.toggle("hidden", !i.badge);
  $("#sheet-name").textContent = i.name;
  $("#sheet-desc").textContent = i.desc;
  $("#sheet-ingr").textContent = i.ingredients;
  const why = S.ctx.hidden_reason[i.id];
  const blocked = i.available === false || (why && why.startsWith("Not served"));
  $("#sheet-add").disabled = blocked;
  $("#sheet-preserved").textContent = cartCount() ? `Your order is preserved · ${cartCount()} items · ${money(cartTotal())}` : "";
  updateSheet(blocked ? (i.available === false ? "Not available today" : "Not served at this time") : null);
  openModal("sheet");
}
function updateSheet(blockedText) {
  const i = S.sheetItem;
  $("#sheet-qty").textContent = S.sheetQty;
  $("#sheet-price").textContent = money(i.price);
  $("#sheet-add-text").textContent = blockedText || `Add to order · ${money(i.price * S.sheetQty)}`;
}

// ================================================================ clicks (touch AND hand pinch use the same path)
document.addEventListener("click", (e) => {
  const t = e.target.closest("button, [data-target]");
  if (!t || t.disabled) return;
  const d = t.dataset;
  if (d.go) { if (d.input) setInputMode(d.input); return go(d.go); }
  if (d.cat) { S.cat = d.cat; return render(); }
  if (d.open) return openSheet(d.open);
  if (d.add) return addToCart(d.add);
  if (d.inc) return setQty(d.inc, S.cart.get(d.inc) + 1);
  if (d.dec) return setQty(d.dec, S.cart.get(d.dec) - 1);
  if (d.remove) { const q = S.cart.get(d.remove); setQty(d.remove, 0); return toast(`${itemById(d.remove).name} removed`, "", () => setQty(d.remove, q)); }
  if (d.redeem) return openRedeem(d.redeem);
  if (d.game) return send({ type: "game_session", game: d.game });
  if (d.close) return closeModal(d.close);
  if (d.help !== undefined) return openModal("help");
  if (d.signin) { send({ type: "sign_in_device", mac: d.signin }); closeModal("signin"); return go("home"); }
  if (d.register) { S.regMac = d.register; $("#si-form").classList.remove("hidden"); $("#si-devices").classList.add("hidden"); $("#si-title").textContent = "Create an account"; $("#si-text").textContent = `Linking to ${S.devices.find((x) => x.mac === d.register)?.name || "your phone"}.`; return $("#rg-name").focus(); }
  if (d.action) {
    switch (d.action) {
      case "hand": return setInputMode("gesture");
      case "touch": return setInputMode("touch");
      case "signin": return openSignin();
      case "staff": return send({ type: "call_staff" });
      case "newcode": return send({ type: "game_session", game: S.game.game });
      case "cancelgame": S.game = null; clearInterval(S.gameTimer); return renderGames();
    }
  }
  switch (t.id) {
    case "btn-home": return go(S.screen === "welcome" ? "welcome" : "home");
    case "btn-cart": return go("review");
    case "btn-place": return placeOrder();
    case "btn-help": return openModal("help");
    case "btn-staff": closeModal("help"); return send({ type: "call_staff" });
    case "btn-touch": closeModal("help"); return setInputMode("touch");
    case "btn-start": return go("home");
    case "btn-signin": if (S.ctx.user) { send({ type: "continue_as_guest" }); return go("home"); } return openSignin();
    case "btn-lang": S.lang = lang() === "ar" ? "en" : "ar"; return render();
    case "btn-finish": send({ type: "end_session" }); return;
    case "btn-reorder": S.ctx.reorder.forEach((id) => addToCart(id)); return go("review");
    case "btn-context": return $("#ctx-panel").classList.toggle("hidden");
    case "sheet-close": return closeModal("sheet");
    case "sheet-minus": S.sheetQty = Math.max(1, S.sheetQty - 1); return updateSheet();
    case "sheet-plus": S.sheetQty = Math.min(20, S.sheetQty + 1); return updateSheet();
    case "sheet-add": addToCart(S.sheetItem.id, S.sheetQty); return closeModal("sheet");
    case "rd-yes": return send({ type: "redeem", reward_id: S.redeemId });
    case "rg-back": $("#si-form").classList.add("hidden"); $("#si-devices").classList.remove("hidden"); return renderDevices();
    case "rg-save":
      return send({ type: "register", mac: S.regMac, name: $("#rg-name").value, language: $("#rg-lang").value,
        diet: $("#rg-veg").checked ? ["vegetarian"] : [], age_group: $("#rg-child").checked ? "child" : "adult" });
  }
});
["sheet", "redeem", "signin", "help"].forEach((id) => $("#" + id).addEventListener("click", (e) => { if (e.target.id === id) closeModal(id); }));
$("#show-all").addEventListener("change", (e) => { S.showAll = e.target.checked; render(); });

function openSignin() {
  $("#si-form").classList.add("hidden"); $("#si-devices").classList.remove("hidden");
  $("#si-title").textContent = "Sign in with your phone";
  $("#si-text").textContent = "Turn on Bluetooth and open your phone's Bluetooth settings so it is visible. Phones near this table appear below.";
  openModal("signin"); renderDevices();
}

function setInputMode(mode) {
  if (mode === "gesture") {
    S.inputMode = "gesture";
    if (!cameraOn()) { S.inputMode = "touch"; toast("Camera service isn't running", "Touch works for everything. Start gesture_service to use hand control.", null, "warn"); }
    else if (!S.handControl) toast("Raise an open palm to start", "Hold it still for a moment. Touch keeps working too.", null, "plain");
  } else {
    S.inputMode = "touch"; S.handControl = false;
    $("#cursor").classList.remove("on"); S.hoverEl?.classList.remove("hover");
    toast("Touch mode", "Raise an open palm any time to use hand control again.", null, "plain");
  }
  render();
}

// ================================================================ hand cursor
const canvas = $("#trail"), g2 = canvas.getContext("2d");
const fit = () => { canvas.width = innerWidth; canvas.height = innerHeight; };
addEventListener("resize", fit); fit();

function onPalm() {
  S.handControl = true; S.inputMode = "gesture";
  if (S.screen === "welcome") go("home");
  toast("Hand control on", "Point to move · pinch + release to select · pinch and draw for shortcuts.");
  render();
}
function onCursor(m) {
  if (!handOn()) return;
  S.lastCursor = performance.now();
  const x = m.x * innerWidth, y = m.y * innerHeight, cur = $("#cursor");
  cur.classList.add("on"); cur.classList.toggle("pinch", m.pinching);
  cur.style.transform = `translate(${x}px, ${y}px)`;
  const el = document.elementFromPoint(x, y)?.closest("[data-target], button");
  if (el !== S.hoverEl) {
    S.hoverEl?.classList.remove("hover"); el?.classList.add("hover"); S.hoverEl = el;
    $("#pointer-title").textContent = el ? `Pointing at ${(el.dataset.label || el.textContent).trim().slice(0, 40)}` : "Pointing at nothing yet";
  }
  if (m.pinching) S.trail.push([x, y]); else if (S.trail.length) setTimeout(() => { S.trail = []; drawTrail(); }, 250);
  drawTrail();
}
function drawTrail() {
  g2.clearRect(0, 0, canvas.width, canvas.height);
  if (S.trail.length < 2) return;
  g2.strokeStyle = "rgba(165,76,53,.75)"; g2.lineWidth = 8; g2.lineCap = g2.lineJoin = "round";
  g2.beginPath(); S.trail.forEach(([x, y], i) => (i ? g2.lineTo(x, y) : g2.moveTo(x, y))); g2.stroke();
}
setInterval(() => {
  if (S.handControl && performance.now() - S.lastCursor > 1500) { $("#cursor").classList.remove("on"); S.hoverEl?.classList.remove("hover"); S.hoverEl = null; }
  if (S.game && S.screen === "games") tickQR();
}, 500);

function onHandClick() {
  if (!handOn()) return;
  const el = S.hoverEl;
  if (!el) return toast("Pinch over a button to select it", "", null, "plain");
  if (el.disabled) return toast("That option isn't available right now", "", null, "warn");
  el.classList.add("pressed"); setTimeout(() => el.classList.remove("pressed"), 220);
  el.click();
}

// ================================================================ DollarPy movements
const LABEL = { swipe_left: "Next category", swipe_right: "Previous category", swipe_up: "Scrolling down", swipe_down: "Scrolling up",
  circle: "Opening your order", check: "Confirmed", x: "Back", triangle: "Calling staff" };
function onGesture(name, score) {
  if (!handOn()) return;
  if (name === "unknown") return toast("Movement not recognised", "Try again slowly, or pinch a button instead.", null, "warn");
  const sheetOpen = !$("#sheet").classList.contains("hidden"), redeemOpen = !$("#redeem").classList.contains("hidden");
  switch (name) {
    case "swipe_left": case "swipe_right": {
      if (S.screen !== "menu") { go("menu"); break; }
      const cats = currentCats(), i = cats.indexOf(S.cat);
      const j = name === "swipe_left" ? Math.min(i + 1, cats.length - 1) : Math.max(i - 1, 0);
      if (i === j) return toast(i === 0 ? "This is the first category" : "This is the last category", "", null, "plain");
      S.cat = cats[j]; render(); break;
    }
    case "swipe_up": case "swipe_down": {
      const box = $(`#s-${S.screen}`);
      box.scrollBy({ top: (name === "swipe_up" ? 1 : -1) * box.clientHeight * 0.7 }); break;
    }
    case "circle": go("review"); break;
    case "check":
      if (sheetOpen) { addToCart(S.sheetItem.id, S.sheetQty); closeModal("sheet"); return; }
      if (redeemOpen) return $("#rd-yes").click();
      if (S.screen === "review") return placeOrder();
      return toast("Nothing to confirm here", "Draw a circle to open your order first.", null, "plain");
    case "x": back(); break;
    case "triangle": send({ type: "call_staff" }); return;
  }
  toast(LABEL[name], `DollarPy match ${Math.round(score * 100)}%`, null, "plain");
}

// ================================================================ session
function resetSession() {
  S.cart.clear(); S.orderKey = null; S.cat = null; S.handControl = false; S.inputMode = "touch"; S.lastOrder = null; S.lang = null;
  S.game = null; clearInterval(S.gameTimer);
  $("#cursor").classList.remove("on");
  ["sheet", "redeem", "signin", "help"].forEach(closeModal);
  go("welcome");
}

function showGameQR(m) {
  S.game = { ...m, expires: Date.now() + m.expires_in * 1000, connected: false };
  renderGames();
}

// ================================================================ toasts
function toast(title, sub = "", undo = null, kind = "") {
  const t = document.createElement("div");
  t.className = "toast " + kind;
  t.innerHTML = `<svg><use href="#i-check"/></svg><div class="tx"><b>${esc(title)}</b>${sub ? `<small>${esc(sub)}</small>` : ""}</div>`;
  if (undo) { const b = document.createElement("button"); b.className = "undo"; b.textContent = "Undo"; b.onclick = (e) => { e.stopPropagation(); undo(); t.remove(); }; t.appendChild(b); }
  $("#toasts").appendChild(t);
  while ($("#toasts").children.length > 2) $("#toasts").firstChild.remove();
  setTimeout(() => t.remove(), undo ? 5000 : 3200);
}

// ================================================================ demo panel
$("#demo-hour").addEventListener("input", (e) => send({ type: "demo_set_hour", hour: +e.target.value }));
$("#demo-hour-real").addEventListener("click", () => send({ type: "demo_set_hour", hour: null }));
$("#demo-user").addEventListener("change", (e) => send({ type: "demo_set_user", user_id: e.target.value }));
$("#demo-beacon").addEventListener("change", (e) => send({ type: "demo_set_beacon", on: e.target.checked }));
["#demo-person", "#demo-hand"].forEach((s) => $(s).addEventListener("change", () => send({ type: "demo_set_presence", person: $("#demo-person").checked, hand: $("#demo-hand").checked })));
$("#demo-dark").addEventListener("change", (e) => send({ type: "demo_set_light", brightness: e.target.checked ? 30 : 140 }));

go("welcome");
connect();
