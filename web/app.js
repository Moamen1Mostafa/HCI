/* OLIVE / TABLE — tablet UI (Figma screens S-01 … S-18)
 * Connects to the Python hub over a WebSocket (ws://<host>:8765).
 * Hub → tablet: init, context, menu, bt_devices, cursor, click, gesture, palm,
 *               order_result, order_status, redeem_result, game_session,
 *               game_connected, registered, toast, error, reset_session
 * Phase IV:     emotion, face, gaze, objects, action, ar_status, profile,
 *               face_enroll_*, gaze_calib_*, exp_*  (gaze.js / experiment.js
 *               receive every message as a "hub" window event)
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
  users: [], profile: null, lastAction: null,
  table: localStorage.getItem("olive_table") || "08",   // which table this tablet stands on
};

// ================================================================ socket
function connect() {
  const ws = new WebSocket(`ws://${location.hostname || "localhost"}:8765`);
  S.ws = ws;
  ws.onclose = () => { $("#conn-lost").classList.remove("hidden"); setTimeout(connect, 1500); };
  ws.onopen = () => { $("#conn-lost").classList.add("hidden"); send({ type: "screen_size", w: innerWidth, h: innerHeight }); };
  ws.onmessage = (e) => { const m = JSON.parse(e.data); onMessage(m); window.dispatchEvent(new CustomEvent("hub", { detail: m })); };
}
function send(m) { return S.ws && S.ws.readyState === 1 && S.ws.send(JSON.stringify(m)); } // a function (not const) so experiment.js can wrap it

function onMessage(m) {
  switch (m.type) {
    case "init": S.menu = m.menu; S.rewards = m.rewards; S.users = m.users || []; fillDemoLists(); fillTables(m.tables || [S.table]); render(); break;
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
    // ---- Phase IV ----
    case "action": onAction(m); break;
    case "profile": S.profile = m; renderProfile(); break;
    case "face_enroll_progress": faceProgress(m); break;
    case "face_enroll_result": faceProgress({ n: m.ok ? 1 : 0, of: 1, text: m.text }); toast(m.ok ? "Face registered" : "Face registration failed", m.text || "", null, m.ok ? "" : "warn"); if (m.ok) send({ type: "profile" }); break;
    case "ar_status": if (m.unity) toast(`Showing ${m.payload.name} in AR`, "Point the AR camera at the table card.", null, "plain"); break;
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
  ctx.table = S.table;   // the context is shared, the table number belongs to this tablet
  const prev = S.ctx;
  S.ctx = ctx;
  if (prev && prev.user?.id !== ctx.user?.id) { S.cat = null; S.profile = null; }
  render();
  if (S.sheetItem) renderCheaper();
}

// ================================================================ table number (picked on the welcome screen)
function fillTables(tables) {
  if (!tables.includes(S.table)) S.table = tables[0];
  $("#table-pick").innerHTML = tables.map((t) => `<option>${t}</option>`).join("");
  setTable(S.table);
}
function setTable(t) {
  S.table = $("#table-pick").value = t;
  if (S.ctx) S.ctx.table = t;
  localStorage.setItem("olive_table", t);
  $$("[data-tno]").forEach((el) => { el.textContent = t; });
  send({ type: "set_table", table: t });
}
$("#table-pick").addEventListener("change", (e) => { setTable(e.target.value); render(); });

// ================================================================ navigation
function go(screen) {
  S.screen = screen;
  $$(".screen").forEach((el) => el.classList.toggle("active", el.id === "s-" + screen));
  if (screen === "review") S.orderKey = S.orderKey || newKey();
  ["sheet", "redeem"].forEach(closeModal);
  send({ type: "screen", screen });
  render();
  $(`#s-${screen}`).scrollTop = 0;
}
function back() {
  for (const id of ["sheet", "redeem", "signin", "help", "profile"]) if (!$("#" + id).classList.contains("hidden")) return closeModal(id);
  const parent = { menu: "home", review: "menu", success: "home", rewards: "home", games: "home", home: "welcome" };
  go(parent[S.screen] || "home");
}
const openModal = (id) => $("#" + id).classList.remove("hidden");
function closeModal(id) { $("#" + id).classList.add("hidden"); if (id === "sheet") { S.sheetItem = null; send({ type: "viewing", item_id: null }); } }
const newKey = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random());

// ================================================================ render
// ================================================================ layout stability
// The hub sends a new context about 3 times a second, and the readings behind the adaptive screen
// (emotion, light, gaze) flicker. Anything that would change the size or place of things on screen
// goes through steady(): a new value must stay the same for `settle` ms, the old one stays for at
// least `hold` ms, and nothing changes while the guest is pointing, pinching or touching (layoutBusy).
// Changes the guest makes (a tap, a new screen or category) still show at once.
Object.assign(S, { lastTouch: 0, pointerXY: null, cursorXY: null, pinching: false, pinchEl: null, pinchXY: null, pinchLock: false, pinchT: null,
  shownContent: [], why: {}, gazeItem: null, cheaper: [] });
const STEADY = {}, DRAWN = new WeakMap();
let steadyPass = 0;   // bumped by every render(): steadyDue() only looks at values the current screen still reads
function steady(key, value, hold = 15000, settle = 1500, busy = layoutBusy) {
  const v = JSON.stringify(value ?? null), now = performance.now();
  const s = STEADY[key] || (STEADY[key] = { shown: v, since: -Infinity, next: v, nextSince: now });
  if (v !== s.next) { s.next = v; s.nextSince = now; }
  Object.assign(s, { hold, settle, busy, pass: steadyPass });
  if (s.next !== s.shown && now - s.nextSince >= settle && now - s.since >= hold && !busy()) { s.shown = s.next; s.since = now; }
  return JSON.parse(s.shown);
}
// a held-back change is ready to show (checked by the timer, so it also arrives when the hub is quiet)
function steadyDue() {
  const now = performance.now();
  // A value the current screen no longer reads (e.g. "featured" after leaving the menu) is skipped:
  // it can never be shown here, so it would make the timer re-render every 500 ms without end.
  return Object.values(STEADY).some((s) => s.pass === steadyPass && s.next !== s.shown && now - s.nextSince >= s.settle && now - s.since >= s.hold && !s.busy());
}
// the guest opened another screen or category: the layout changes anyway, so show settled changes now
function steadyFlush() {
  const now = performance.now();
  for (const s of Object.values(STEADY)) if (s.next !== s.shown && now - s.nextSince >= s.settle) { s.shown = s.next; s.since = now; }
}
function layoutBusy() {
  const now = performance.now();
  return S.pinchLock || (handOn() && now - S.lastCursor < 1200) || now - S.lastTouch < 1200;
}
// The message strip cannot move the menu, so it may change while the guest points at a dish; it only
// waits while the hand or finger is on or near the strip itself (its buttons must not swap under it).
function notesBusy() {
  const now = performance.now(), r = $("#notices").getBoundingClientRect();
  const near = (p) => !!p && r.height > 0 && p[1] > r.top - 40 && p[1] < r.bottom + 40;
  return (handOn() && now - S.lastCursor < 1200 && near(S.cursorXY)) || (now - S.lastTouch < 1200 && near(S.pointerXY));
}
// Replace an element's HTML only when it really changed: the button under the hand or finger keeps
// its hover outline, and nothing is rebuilt three times a second.
function setHtml(el, html) {
  if (!el || DRAWN.get(el) === html) return false;
  el.innerHTML = html; DRAWN.set(el, html); return true;
}
["pointerdown", "pointermove", "wheel"].forEach((t) => addEventListener(t, (e) => { S.lastTouch = performance.now(); S.pointerXY = [e.clientX, e.clientY]; }, { capture: true, passive: true }));

function render() {
  if (!S.menu || !S.ctx) return;
  steadyPass++;
  const c = S.ctx, u = c.user;
  const ad = c.adaptive || {};
  if (S.screen !== S.drawnScreen || S.cat !== S.drawnCat) { steadyFlush(); S.drawnScreen = S.screen; S.drawnCat = S.cat; }
  // In experiment mode every participant gets the same layout: no simplified or enlarged screen mid-study.
  const study = !!window.EXP?.active;
  const simplify = steady("simplify", !!ad.simplify && !study, 20000, 2000);
  const large = steady("large", !!c.large_targets && !study, 20000, 2000);
  S.gazeItem = steady("gaze", ad.gaze_item || null, 2500, 600);
  S.cheaper = steady("cheaper", ad.cheaper || [], 8000, 1000);
  const body = document.body, theme = `theme-${c.theme}`;
  [...body.classList].filter((k) => k.startsWith("theme-") && k !== theme).forEach((k) => body.classList.remove(k));
  body.classList.add(theme);
  // only the classes render() owns are toggled ("away" and "attn-cart" belong to gaze.js)
  Object.entries({ "large-targets": large, welcome: S.screen === "welcome", "hand-mode": handOn(), simplify, "exp-on": !!window.EXP?.active })
    .forEach(([k, on]) => body.classList.toggle(k, !!on));

  // nav + session bar
  $$(".tab").forEach((t) => t.classList.toggle("active", t.dataset.go === S.screen || (t.dataset.go === "menu" && ["menu", "review"].includes(S.screen))));
  $("#cart-label").textContent = `Order · ${cartCount()} · ${money(cartTotal())}`;
  $("#sess-who").textContent = u ? `${u.name} · ${u.points} points` : "Welcome, guest";
  $("#sess-status").textContent = cameraOn() ? (handOn() ? "Camera on · Hand control" : "Camera on · Touch") : "Camera off";
  const notes = renderNotices(c, simplify);
  $("#btn-profile").classList.toggle("hidden", !u);
  $("#btn-save-order").classList.toggle("hidden", !u || !S.cart.size);
  // Heuristic-evaluation fix: the guest never sees an emotion label ("Angry" is intrusive);
  // only a neutral note when the screen adapted. The label stays in the staff/facilitator Context panel.
  const adapted = simplify || notes.treat || S.cheaper.length || S.gazeItem;
  $("#sess-emotion").classList.toggle("hidden", !adapted);
  if (adapted) $("#sess-emotion").textContent = "✨ Adapted for you";
  setHtml($("#modules"), `Context` + [["gesture", "Camera"], ["bluetooth", "Bluetooth"]].map(([m, n]) =>
    `<i class="dot ${c.modules?.[m] || c.modules?.[m + "-sim"] ? "ok" : ""}"></i>${n}`).join("") + `<i class="dot ${c.games_unlocked ? "ok" : ""}"></i>Beacon`);

  renderWelcome(); renderHome();
  if (S.screen === "menu") renderMenu();
  if (S.screen === "review") renderReview();
  if (S.screen === "rewards") renderRewards();
  if (S.screen === "games") renderGames();
  renderCtxPanel();
  // A button under the hand was redrawn (e.g. "In your order" added to its card). The layout did not
  // move, so its replacement is at the same place: keep pointing at it.
  if (S.pinchEl && !S.pinchEl.isConnected) S.pinchEl = S.pinchXY ? pickTarget(...S.pinchXY) : null;
  if (S.hoverEl && !S.hoverEl.isConnected) setHover(S.pinchLock ? S.pinchEl : handOn() && S.cursorXY ? pickTarget(...S.cursorXY) : null);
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
  setHtml($("#mode-controls"), handOn()
    ? `<span class="mode-chip"><svg><use href="#i-hand"/></svg>Hand control active</span><span class="status"><svg><use href="#i-check"/></svg>Camera on</span>
       <button class="link-btn" data-target data-action="touch">Turn camera off</button><button class="btn outline" data-target data-action="touch">Use touch instead</button>`
    : `<div class="segmented" role="group" aria-label="Input method"><button class="seg on" data-target data-action="touch" aria-pressed="true"><svg><use href="#i-tick"/></svg>Touch</button><button class="seg" data-target data-action="hand" aria-pressed="false"><svg><use href="#i-hand"/></svg>Hand control</button></div>`);
  setHtml($("#cat-rail"), cats.map((id) => `<button class="cat ${id === S.cat ? "current" : ""}" data-target data-cat="${id}" data-label="${esc(catName(catInfo(id)))}">${esc(catName(catInfo(id)))}</button>`).join(""));

  const rank = c.adaptive?.attention_rank || {};
  let items = (S.cat === "foryou" ? c.favorites.map(itemById).filter(Boolean)
    : S.menu.items.filter((i) => i.cat === S.cat && (S.showAll || c.visible_items.includes(i.id))))
    // gaze attention: dishes people look at most move up (stable for the rest)
    .map((i, n) => [i, n]).sort((a, b) => (rank[a[0].id] ?? 999) - (rank[b[0].id] ?? 999) || a[1] - b[1]).map((x) => x[0]);
  // the order is fixed while the guest stays in this category, so cards never move under the cursor / gaze
  if (S.rankCache?.cat === S.cat) items.sort((a, b) => (S.rankCache.pos[a.id] ?? 999) - (S.rankCache.pos[b.id] ?? 999));
  else S.rankCache = { cat: S.cat, pos: Object.fromEntries(items.map((i, n) => [i.id, n])) };
  const featured = steady("featured", c.featured || []);
  setHtml($("#featured"), S.cat === cats[0] && featured.length && S.cat !== "foryou"
    ? featured.map((id) => itemById(id)).filter(Boolean).map((i) => `<span class="status"><svg><use href="#i-check"/></svg>${c.user ? "Recommended for you" : "Popular this " + (c.meal_period === "late" ? "evening" : c.meal_period)}: ${esc(i.name)}</span>`).join("") : "");
  patchGrid(items);
  renderOrderPanel();
}

// Dish cards are patched one at a time: a card is redrawn only when its own content changed (added to
// the order, looked at...), the whole grid only when the list of dishes changed. Cards never move.
function patchGrid(items) {
  const grid = $("#grid"), keys = items.map((i) => i.id).join(","), htmls = items.map(cardHtml);
  if (!items.length) { grid.dataset.keys = ""; setHtml(grid, `<div class="empty">Nothing here right now.</div>`); return; }
  if (grid.dataset.keys !== keys || grid.children.length !== items.length) {
    grid.dataset.keys = keys; grid.innerHTML = htmls.join(""); DRAWN.set(grid, null);
    [...grid.children].forEach((el, n) => DRAWN.set(el, htmls[n]));
    return;
  }
  [...grid.children].forEach((el, n) => {
    if (DRAWN.get(el) === htmls[n]) return;
    const t = document.createElement("template");
    t.innerHTML = htmls[n].trim();
    const card = t.content.firstElementChild;
    el.replaceWith(card); DRAWN.set(card, htmls[n]);
  });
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
  const rec = S.shownContent.some((x) => ["recommendation", "offer"].includes(x.kind) && x.item_ids.includes(i.id));
  const gazed = S.gazeItem === i.id;
  return `<div class="card ${notNow ? "off" : ""} ${rec ? "rec" : ""} ${gazed ? "gazed" : ""}" data-item="${i.id}">${rec ? `<span class="rec-chip">Recommended now</span>` : ""}
    <button class="photo" data-target data-open="${i.id}" data-label="${esc(i.name)}">${photo(i)}${badge}</button>
    <h3>${esc(i.name)}</h3>
    <p>${tags ? tags + "<br>" : ""}${esc(i.desc)}</p>
    <div class="foot"><span class="price">${money(i.price)}</span>${btn}</div>
    ${gazed ? `<div class="gaze-chip"><svg><use href="#i-eye"/></svg><span>Caught your eye?</span><button class="link-btn" data-target data-open="${i.id}">Details</button><button class="link-btn" data-target data-content-ar="${i.id}">AR</button></div>` : ""}</div>`;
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
  $("#demo-user").value = c.user ? c.user.id : "";
  const sc = c.scenario;
  if (sc) {
    const idx = sc.steps.indexOf(sc.stage);
    $("#ctx-scenario").innerHTML = `<div class="steps-mini">${sc.steps.map((st, i) => `<span class="${i < idx ? "done" : i === idx ? "now" : ""}" title="${st}">${i + 1}</span>`).join("")}</div>
      <b>${esc(sc.label)}</b> <small class="muted">· ${sc.for_s}s${sc.session ? " · " + sc.session : ""}</small>
      <ol class="hist-mini">${sc.history.slice().reverse().slice(0, 5).map((h) => `<li>${new Date(h.t * 1000).toLocaleTimeString()} · ${esc(h.label)} <small>(${esc(h.event)}${h.detail ? ": " + esc(h.detail) : ""})</small></li>`).join("")}</ol>`;
  }
  const mods = c.modules || {}, on = (m) => mods[m] ? "ok" : "";
  $("#ctx-sensors").innerHTML = [["gesture", "Hands"], ["face", "Face ID"], ["emotion", "Emotion"], ["gaze", "Gaze"], ["objects", "YOLO"], ["actions", "$1 actions"], ["bluetooth", "Bluetooth"]]
    .map(([m, n]) => `<span><i class="dot ${on(m) || (m === "bluetooth" && mods["bluetooth-sim"] ? "ok" : "")}"></i>${n}</span>`).join("")
    + `<span><i class="dot ${c.emotion ? "ok" : ""}"></i>${c.emotion ? EMOJI[c.emotion] + " " + c.emotion : "no emotion"}</span>`
    + `<span><i class="dot ${Object.keys(c.objects || {}).length ? "ok" : ""}"></i>${Object.keys(c.objects || {}).join(", ") || "no objects"}</span>`;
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
  const fav = S.ctx.user && (S.ctx.favorites.includes(i.id) || S.profile?.user?.favorites?.includes(i.id));
  $("#sheet-fav").classList.toggle("hidden", !S.ctx.user);
  $("#sheet-fav span").textContent = fav ? "In favourites" : "Favourite";
  $("#sheet-fav").classList.toggle("on", !!fav);
  send({ type: "viewing", item_id: i.id });
  openModal("sheet");
  renderCheaper();
}
function renderCheaper() {
  const box = $("#sheet-cheaper"), ids = S.cheaper || [];
  if (!S.sheetItem || !ids.length) return box.classList.add("hidden");
  box.classList.remove("hidden");
  setHtml(box, `<b>Lighter on the wallet</b><small class="muted">Similar dishes for less</small>` + ids.map(itemById).filter(Boolean)
    .map((i) => `<button class="mini-dish" data-target data-open="${i.id}"><span>${esc(i.name)}</span><b>${money(i.price)}</b></button>`).join(""));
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
  send({ type: "activity", input_mode: S.inputMode });
  if (d.demoAction) { const [source, name] = d.demoAction.split(":"); return send({ type: "demo_action", source, name }); }
  if (d.content) return contentAction(d.content, d.cid);
  if (d.contentAr) return send({ type: "ar_show", item_id: d.contentAr });
  if (d.favdel) return send({ type: "toggle_favorite", item_id: d.favdel });
  if (d.savedAdd) { const so = S.profile.saved.find((x) => x.id === +d.savedAdd); so.items.forEach((l) => addToCart(l.id, l.qty)); closeModal("profile"); return go("review"); }
  if (d.savedDel) return send({ type: "delete_saved_order", id: +d.savedDel });
  if (d.savedRen) { const row = t.closest(".mini"); row.innerHTML = `<input class="ren" maxlength="40" value="${esc(S.profile.saved.find((x) => x.id === +d.savedRen).name)}"><button class="link-btn" data-target data-saved-ok="${d.savedRen}">Save</button>`; row.querySelector("input").focus(); return; }
  if (d.savedOk) return send({ type: "rename_saved_order", id: +d.savedOk, name: t.parentElement.querySelector("input").value });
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
    case "btn-profile": openModal("profile"); return send({ type: "profile" });
    case "pf-save": return send({ type: "update_profile", fields: { name: $("#pf-name").value, language: $("#pf-lang").value,
      diet: $("#pf-veg").checked ? ["vegetarian"] : [], age_group: $("#pf-child").checked ? "child" : "adult" } });
    case "pf-face": return send({ type: "face_enroll" });
    case "pf-delete": if (confirm("Delete your account, points and face data? This cannot be undone.")) { closeModal("profile"); send({ type: "delete_account" }); } return;
    case "btn-save-order": {
      const name = `${new Date().toLocaleDateString("en-GB", { weekday: "long" })} ${S.ctx.meal_period}`;  // e.g. "Friday lunch"; rename in My profile
      return send({ type: "save_order", name, items: [...S.cart].map(([id, qty]) => ({ id, qty })) });
    }
    case "sheet-fav": send({ type: "toggle_favorite", item_id: S.sheetItem.id }); $("#sheet-fav span").textContent = $("#sheet-fav").classList.toggle("on") ? "In favourites" : "Favourite"; return;
    case "sheet-ar": return send({ type: "ar_show", item_id: S.sheetItem.id });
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
["sheet", "redeem", "signin", "help", "profile"].forEach((id) => $("#" + id).addEventListener("click", (e) => { if (e.target.id === id) closeModal(id); }));
$("#show-all").addEventListener("change", (e) => { S.showAll = e.target.checked; render(); });

function openSignin() {
  $("#si-form").classList.add("hidden"); $("#si-devices").classList.remove("hidden");
  $("#si-title").textContent = "Sign in with your phone";
  $("#si-text").textContent = "Turn on Bluetooth and open your phone's Bluetooth settings so it is visible. Phones near this table appear below.";
  openModal("signin"); renderDevices();
}

function setInputMode(mode) {
  send({ type: "activity", input_mode: mode === "gesture" && cameraOn() ? "gesture" : "touch" });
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
function pickTarget(x, y) { return document.elementFromPoint(x, y)?.closest("[data-target], button") || null; }
function setHover(el) {
  if (el === S.hoverEl) return;
  S.hoverEl?.classList.remove("hover"); el?.classList.add("hover"); S.hoverEl = el;
  $("#pointer-title").textContent = el ? `Pointing at ${(el.dataset.label || el.textContent).trim().slice(0, 40)}` : "Pointing at nothing yet";
}
// what a pinch selects right now: the button locked when the pinch began, otherwise the one pointed at
function handTarget() { return S.pinchLock ? S.pinchEl : S.hoverEl; }
function releasePinch() { clearTimeout(S.pinchT); S.pinchT = null; S.pinchLock = false; S.pinchEl = null; S.pinchXY = null; }
function onCursor(m) {
  if (!handOn()) return;
  S.lastCursor = performance.now();
  const x = m.x * innerWidth, y = m.y * innerHeight, cur = $("#cursor");
  S.cursorXY = [x, y];
  cur.classList.add("on"); cur.classList.toggle("pinch", m.pinching);
  cur.style.transform = `translate(${x}px, ${y}px)`;
  // Pinch locks the target: closing the thumb can nudge the cursor, but the button that was under it
  // when the pinch began is the one selected on release (the lock ends 0.4 s after the fingers open).
  if (m.pinching && !S.pinching) { releasePinch(); S.pinchLock = true; S.pinchEl = S.hoverEl; S.pinchXY = [x, y]; }
  if (!m.pinching && S.pinching && S.pinchLock) { clearTimeout(S.pinchT); S.pinchT = setTimeout(releasePinch, 400); }
  S.pinching = m.pinching;
  if (!S.pinchLock) {
    // Sticky target: in the small gaps between buttons, and with hand tremor at an edge, the button
    // stays selected while the cursor is within 24 px of it.
    let el = pickTarget(x, y);
    if (!el && S.hoverEl?.isConnected) {
      const r = S.hoverEl.getBoundingClientRect(), pad = 24;
      if (x > r.left - pad && x < r.right + pad && y > r.top - pad && y < r.bottom + pad) el = S.hoverEl;
    }
    setHover(el);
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
  if (S.handControl && performance.now() - S.lastCursor > 1500) {
    // the hand left (maybe mid-pinch, which sends no "released" update): reset the cursor, pinch and trail
    $("#cursor").classList.remove("on", "pinch"); setHover(null); releasePinch(); S.pinching = false;
    if (S.trail.length) { S.trail = []; drawTrail(); }
  }
  if (S.game && S.screen === "games") tickQR();
  if (S.ctx && S.menu && steadyDue()) render();   // a held-back change is due and nobody is pointing or touching
}, 500);

function onHandClick() {
  if (!handOn()) return;
  let el = handTarget();
  if (el && !el.isConnected) el = pickTarget(...(S.pinchXY || S.cursorXY));
  releasePinch();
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
  for (const k in STEADY) delete STEADY[k];
  releasePinch(); S.why = {};
  $("#cursor").classList.remove("on");
  ["sheet", "redeem", "signin", "help", "profile"].forEach(closeModal);
  S.profile = null;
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
$("#demo-emotion").addEventListener("change", (e) => send({ type: "demo_set_emotion", emotion: e.target.value }));
$$(".demo-objs input").forEach((el) => el.addEventListener("change", () => send({ type: "demo_set_objects", objects: $$(".demo-objs input:checked").map((x) => x.value) })));
$("#demo-gaze").addEventListener("change", (e) => e.target.value && send({ type: "demo_gaze_item", item_id: e.target.value }));
function fillDemoLists() {
  $("#demo-gaze").innerHTML = `<option value="">—</option>` + S.menu.items.map((i) => `<option value="${i.id}">${esc(i.name)}</option>`).join("");
  $("#demo-user").innerHTML = `<option value="">Nobody / guest</option>` + S.users.map((u) => `<option value="${u.id}">${esc(u.name)}</option>`).join("");
}

// ================================================================ Phase IV: context content + adaptive interface
const EMOJI = { happy: "😊", neutral: "😐", sad: "😢", angry: "😠", surprise: "😮", fear: "😨", disgust: "🤢" };
// ---- message strip: warnings, adaptive help and staff-managed content (CRUD) ----
// Everything shares one strip of fixed height under the session bar, at most 3 side by side. The strip
// is always there on the working screens, so a message coming or going never moves the menu, and
// steady() stops flickering readings from swapping messages under the guest's hand.
const NOTE_KIND = { banner: "News", offer: "Offer", recommendation: "For you", tip: "Tip", ar: "AR" };
function renderNotices(c, simplify) {
  const a = c.adaptive || {};
  const n = steady("notices", {
    warn: (c.warnings || []).map((w) => w.text),
    help: a.offer_help ? { touch: !!a.suggest_touch } : null,
    tip: a.help_tip || null,
    content: (c.content || []).map((x) => ({ id: x.id, kind: x.kind, title: x.title, body: x.body || "", item_ids: x.item_ids || [] })),
    treat: !!a.treat,
  }, 6000, 1500, notesBusy);
  S.shownContent = n.content;
  for (const x of c.content || []) S.why[x.id] = S.why[x.id] || x.why;  // tooltip: why it is shown
  const out = n.warn.map((t) => `<div class="note warn"><svg><use href="#i-alert"/></svg><span>${esc(t)}</span></div>`);
  if (n.help) out.push(`<div class="note adapt"><svg><use href="#i-info"/></svg><span>Need a hand? We're happy to help.</span>
      <button class="btn primary sm" data-target data-action="staff">Call staff</button>${n.help.touch ? `<button class="btn outline sm" data-target data-action="touch">Switch to touch</button>` : ""}</div>`);
  if (n.tip && ["home", "menu", "review"].includes(S.screen)) out.push(`<div class="note tip"><svg><use href="#i-info"/></svg><span>${esc(n.tip)}</span></div>`);
  // offers also show after ordering ("Order received"): "Another drink?", "Play while you wait"
  if (["home", "menu", "success"].includes(S.screen)) {
    const list = n.content.filter((x) => x.kind !== "tip" || !n.help).slice(0, simplify ? 1 : 2);
    for (const x of list) {
      const items = x.item_ids.map(itemById).filter(Boolean);
      const btn = x.kind === "offer" && items.length ? `<button class="btn primary sm" data-target data-content="add" data-cid="${x.id}">Add ${items.length > 1 ? "both" : ""} · ${money(items.reduce((s, i) => s + i.price, 0))}</button>`
        : x.kind === "recommendation" && items.length ? `<button class="btn outline sm" data-target data-content="see" data-cid="${x.id}">See ${esc(items[0].name)}</button>`
        : x.kind === "ar" && items.length ? `<button class="btn outline sm" data-target data-content="ar" data-cid="${x.id}"><svg><use href="#i-cube"/></svg>View in AR</button>` : "";
      out.push(`<div class="ctx-banner ${x.kind}" title="Shown because: ${esc(S.why[x.id] || "")}"><span class="kind">${NOTE_KIND[x.kind] || x.kind}</span>
      <div><b>${esc(x.title)}</b><small>${esc(x.body)}</small></div>${btn}</div>`);
    }
    if (n.treat && !list.some((x) => x.item_ids.some((i) => itemById(i)?.cat === "desserts")))
      out.push(`<div class="ctx-banner treat"><span class="kind">for you</span><div><b>Feeling good? Finish with something sweet.</b>
      <small>Desserts, a game on your phone, or a reward with your points.</small></div><button class="btn outline sm" data-target data-cat-go="desserts">Desserts</button></div>`);
  }
  setHtml($("#notices"), out.slice(0, 3).join(""));
  return n;
}
function contentAction(what, cid) {
  const x = [...S.shownContent, ...(S.ctx.content || [])].find((r) => String(r.id) === String(cid));
  if (!x) return;
  if (what === "add") x.item_ids.forEach((i) => addToCart(i));
  if (what === "see") { const it = itemById(x.item_ids[0]); S.cat = it.cat; go("menu"); openSheet(it.id); }
  if (what === "ar") send({ type: "ar_show", item_id: x.item_ids[0] });
}
document.addEventListener("click", (e) => { const b = e.target.closest("[data-cat-go]"); if (b) { S.cat = b.dataset.catGo; go("menu"); } });

// ---- $1 actions (skeleton + objects) ----
function onAction(m) {
  // During the user study only touch / hand gestures are compared: a stray body or object action
  // (the $1 recogniser sometimes fires on ordinary movement) must not navigate mid-task.
  if (window.EXP?.active) return;
  toast(`${m.source === "object" ? "Object" : "Body"} action: ${m.name}`, m.meaning || "", null, "plain");
  if (m.source === "skeleton" && m.name === "clap") go("games");
  if (m.source === "skeleton" && m.name === "boxing") back();
  if (m.source === "object" && m.name === "circle") { S.cat = "drinks"; go("menu"); }
}

// ---- customer profile (CRUD) ----
function renderProfile() {
  const p = S.profile; if (!p) return;
  const u = p.user;
  if (document.activeElement?.id !== "pf-name") $("#pf-name").value = u.name;
  $("#pf-lang").value = u.language; $("#pf-veg").checked = u.diet.includes("vegetarian"); $("#pf-child").checked = u.age_group === "child";
  $("#pf-face-text").textContent = u.face_enrolled ? `Face ID is on (registered ${u.face_enrolled.slice(0, 10)}). Register again to update it.`
    : "Sign in by looking at the camera. We keep only 128 numbers that describe your face (an encoding), never the photos.";
  $("#pf-favs").innerHTML = u.favorites.map(itemById).filter(Boolean).map((i) => `<div class="mini"><span>${esc(i.name)}</span>
      <button class="link-btn" data-target data-favdel="${i.id}">Remove</button></div>`).join("") || `<p class="muted small">Tap ♡ Favourite on any dish.</p>`;
  $("#pf-saved").innerHTML = p.saved.map((o) => `<div class="mini"><span><b>${esc(o.name)}</b><br><small>${o.items.map((l) => `${l.qty}× ${esc(itemById(l.id)?.name || l.id)}`).join(", ")}</small></span>
      <span class="row" style="gap:2px"><button class="link-btn" data-target data-saved-add="${o.id}">Add</button><button class="link-btn" data-target data-saved-ren="${o.id}">Rename</button>
      <button class="link-btn danger" data-target data-saved-del="${o.id}">Delete</button></span></div>`).join("") || `<p class="muted small">Use “Save this order” in the order panel.</p>`;
}
function faceProgress(m) {
  const bar = $("#pf-face-bar"); bar.classList.remove("hidden");
  bar.firstElementChild.style.width = `${Math.round((m.n / (m.of || 1)) * 100)}%`;
  if (m.text) $("#pf-face-text").textContent = m.text;
}

// screenshot / demo helpers, e.g. index.html?screen=menu&cat=mains&sheet=m1&panel=1
const QP = new URLSearchParams(location.search);
let qpDone = false;
window.addEventListener("hub", (e) => {
  if (qpDone || e.detail.type !== "context" || !S.menu) return;
  qpDone = true;
  if (QP.get("cat")) S.cat = QP.get("cat");
  if (QP.get("screen")) go(QP.get("screen"));
  if (QP.get("sheet")) openSheet(QP.get("sheet"));
  if (QP.get("panel")) $("#ctx-panel").classList.remove("hidden");
  if (QP.get("modal")) openModal(QP.get("modal"));
});
// kiosk mode for real customers: no demo Context panel (it would let anyone change the context)
if (QP.get("kiosk")) { $("#btn-context").classList.add("hidden"); $("#ctx-panel").classList.add("hidden"); }
window.addEventListener("hub", () => {
});

go("welcome");
connect();
