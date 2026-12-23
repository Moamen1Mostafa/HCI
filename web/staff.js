/* Staff workspace (Figma S-19a, S-19b, S-20a). Same WebSocket hub as the tablet. */
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const S = { ws: null, staff: null, data: null, view: "orders", filter: "active", editing: null, seen: new Set(), creds: null };
const NEXT = { received: ["preparing", "Start preparing"], preparing: ["ready", "Mark ready"], ready: ["completed", "Mark Completed"] };
const FILTERS = [["active", "Active"], ["received", "Received"], ["preparing", "Preparing"], ["ready", "Ready"], ["completed", "Completed"], ["cancelled", "Cancelled"]];

function connect() {
  const ws = new WebSocket(`ws://${location.hostname || "localhost"}:8765`);
  S.ws = ws;
  ws.onopen = () => { $("#live").textContent = "Live · connected to hub"; if (S.creds) send({ type: "staff_login", ...S.creds }); };
  ws.onclose = () => { $("#live").textContent = "Reconnecting…"; setTimeout(connect, 1500); };
  ws.onmessage = (e) => onMessage(JSON.parse(e.data));
}
function send(m) { return S.ws?.readyState === 1 && S.ws.send(JSON.stringify(m)); }

function onMessage(m) {
  if (m.type === "staff_login_result") {
    if (!m.ok) { $("#err").textContent = "We couldn't sign you in. Check your details or contact your manager."; S.creds = null; return; }
    S.staff = m.staff;
    $("#who").textContent = `${m.staff.name} · ${m.staff.role}`;
    $("#role-chip").innerHTML = `<svg><use href="#i-check"/></svg>${m.staff.role === "admin" ? "Admin role" : "Service role"} · Signed in`;
    show(S.view);
  } else if (m.type === "staff_data") {
    const fresh = m.orders.filter((o) => o.status === "received" && !S.seen.has(o.ref));
    if (S.data && fresh.length) { toast(`New order · Table ${fresh[0].table_no} · ${fresh[0].ref}`); flash(); }
    m.orders.forEach((o) => S.seen.add(o.ref));
    S.data = m;
    render();
  } else if (m.type === "staff_alert") { toast(m.text, true); flash(); }
  else if (m.type === "error") toast(m.text, true);
  else window.onPhase4Message?.(m);
}

function show(view) {
  S.view = view;
  $("#v-login").classList.toggle("hidden", !!S.staff);
  $("#v-orders").classList.toggle("hidden", !S.staff || view !== "orders");
  $("#v-menu").classList.toggle("hidden", !S.staff || view !== "menu");
  ["content", "attention", "study"].forEach((v) => $("#v-" + v).classList.toggle("hidden", !S.staff || view !== v));
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.view === view));
  render();
}

function render() {
  if (!S.staff || !S.data) return;
  const d = S.data;
  const count = (f) => d.orders.filter((o) => (f === "active" ? !["completed", "cancelled"].includes(o.status) : o.status === f)).length;
  $("#filters").innerHTML = FILTERS.map(([k, n]) => `<button class="btn ${S.filter === k ? "on" : "outline"}" data-filter="${k}">${n} · ${count(k)}</button>`).join("");
  $("#stats").innerHTML = [["Orders today", d.stats.orders_today], ["Sales today", "EGP " + d.stats.sales_today],
    ["Ordered by hand gestures", d.stats.gesture_orders], [`At Table ${d.table} now`, d.table_user || "Guest / nobody"]]
    .map(([l, v]) => `<div class="panel"><b>${esc(v)}</b><small>${l}</small></div>`).join("");
  const list = d.orders.filter((o) => (S.filter === "active" ? !["completed", "cancelled"].includes(o.status) : o.status === S.filter));
  $("#orders").innerHTML = list.map(orderHtml).join("") || `<div class="panel empty">No ${S.filter} orders.</div>`;
  $("#assist").innerHTML = d.assists.length ? d.assists.map((a) => `<div class="mini"><span><b>Table ${a.table_no}</b> · ${esc(a.user_name)}<br><small>${a.created.slice(11, 16)} · help requested</small></span>
      <button class="btn outline" data-resolve="${a.id}">Resolve</button></div>`).join("") : `<p class="muted">No open requests.</p>`;
  $("#redeems").innerHTML = d.redemptions.length ? d.redemptions.slice(0, 5).map((r) => `<div class="mini"><span><b>${esc(r.code)}</b> · ${esc(r.user)}<br><small>${esc(r.reward)} · ${r.created.slice(11, 16)}</small></span></div>`).join("")
    + `<span class="status" style="margin-top:10px"><svg><use href="#i-check"/></svg>Visible to staff · No second deduction</span>` : `<p class="muted">No rewards redeemed yet.</p>`;
  $("#nearby").innerHTML = (d.nearby.length ? d.nearby.map((n) => `<div class="mini"><span><b>${esc(n.name)}</b><br><small>${n.masked}${n.rssi != null ? " · " + n.rssi + " dBm" : ""}</small></span>
      <span class="pill">${n.user ? esc(n.user) : "unregistered"}</span></div>`).join("") : `<p class="muted">No phones detected near the table.</p>`);
  renderMenu();
  window.renderPhase4?.();
}

function orderHtml(o) {
  const summary = o.items.map((l) => `${l.qty} × ${l.name}`).join(" + ");
  const maths = o.items.map((l) => `${l.qty} × ${l.name} EGP ${l.price * l.qty}`).join(" + ") + ` = EGP ${o.total}`;
  const next = NEXT[o.status];
  return `<div class="panel order ${o.status === "received" ? "new" : ""}">
    <div class="order-top">${o.status === "received" ? `<span class="status"><svg><use href="#i-check"/></svg>New order · Table ${o.table_no}</span>` : `<span></span>`}
      <small>Received ${o.created.slice(11, 16)} · ${o.input_mode === "gesture" ? "✋ hand control" : "👆 touch"}</small></div>
    <div class="order-main"><div class="tbl"><b>Table ${o.table_no}</b><small>Order ${o.ref} · ${esc(o.user_name)}</small></div>
      <div><b>${esc(summary)}</b><br><small>${o.items.reduce((a, l) => a + l.qty, 0)} items</small></div>
      <b style="font-size:18px">EGP ${o.total}</b><span class="pill ${o.status}">${o.status}</span></div>
    <div class="order-foot"><small>${esc(maths)}<br>${o.user_id ? (o.points_posted ? "Member points posted." : `Completing posts ${o.points_pending} member points once.`) : "Guest order · no points."} Payment is handled by staff.</small>
      <div class="row">${next ? `${o.status !== "received" ? "" : ""}<button class="btn ${next[0] === "completed" ? "primary" : "outline"}" data-status="${next[0]}" data-id="${o.id}">${next[1]}</button>` : ""}
        ${!["completed", "cancelled"].includes(o.status) ? `<button class="link-btn" data-status="cancelled" data-id="${o.id}">Cancel</button>` : ""}
        ${o.status === "completed" && S.staff.role === "admin" ? `<button class="link-btn" data-status="ready" data-id="${o.id}">Reopen</button>` : ""}</div></div></div>`;
}

function renderMenu() {
  const m = S.data.menu, sel = $("#cat-filter");
  if (!sel.options.length) sel.innerHTML = `<option value="">All categories</option>` + m.categories.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("");
  const catName = (id) => m.categories.find((c) => c.id === id)?.name || id;
  const items = m.items.filter((i) => !sel.value || i.cat === sel.value);
  $("#dishes").innerHTML = items.map((i) => {
    const ed = S.editing === i.id;
    return `<tr><td><div class="dish"><div class="th">${i.img ? `<img src="img/${i.img}">` : i.emoji}</div>
        <div>${ed ? `<input id="ed-name" value="${esc(i.name)}">` : `<b>${esc(i.name)}</b>`}<br><small class="muted">${ed ? "Editing details" : "Edit details & price"}</small></div></div></td>
      <td>${esc(catName(i.cat))}</td>
      <td>${ed ? `<input id="ed-price" type="number" min="1" value="${i.price}">` : `<b>EGP ${i.price}</b>`}</td>
      <td>${i.available ? "Available" : "Off"} <button class="switch ${i.available ? "on" : ""}" data-toggle="${i.id}" aria-label="Toggle availability"></button></td>
      <td>${ed ? `<button class="btn primary" data-save="${i.id}">Save</button> <button class="link-btn" data-cancel>Cancel</button>` : `<button class="btn outline" data-edit="${i.id}">Edit</button>`}</td></tr>`;
  }).join("");
  const off = m.items.filter((i) => !i.available);
  $("#menu-notice").innerHTML = off.length ? `<div class="panel sage notice" style="flex-direction:row"><span class="status warn"><svg><use href="#i-alert"/></svg>Cart update</span>
    <span class="muted">${off.map((i) => esc(i.name)).join(", ")} ${off.length > 1 ? "are" : "is"} unavailable. Guests can't add ${off.length > 1 ? "them" : "it"}, and the tablet removes ${off.length > 1 ? "them" : "it"} from open carts automatically.</span></div>` : "";
}

document.addEventListener("click", (e) => {
  const t = e.target.closest("button"); if (!t) return;
  const d = t.dataset;
  if (d.view) return show(d.view);
  if (d.filter) { S.filter = d.filter; return render(); }
  if (d.status) return send({ type: "staff_set_status", order_id: +d.id, status: d.status });
  if (d.resolve) return send({ type: "staff_resolve_assist", id: +d.resolve });
  if (d.toggle) { const i = S.data.menu.items.find((x) => x.id === d.toggle); return send({ type: "staff_set_available", item_id: i.id, available: !i.available }); }
  if (d.edit) { S.editing = d.edit; return renderMenu(); }
  if (d.cancel !== undefined) { S.editing = null; return renderMenu(); }
  if (d.save) { send({ type: "staff_update_item", item_id: d.save, fields: { name: $("#ed-name").value, price: $("#ed-price").value } }); S.editing = null; return toast("Saved · shared with every menu"); }
  if (t.id === "signout") { S.staff = null; S.creds = null; location.reload(); }
});
$("#cat-filter").addEventListener("change", renderMenu);
$("#login-form").addEventListener("submit", (e) => {
  e.preventDefault();
  S.creds = { username: $("#u").value, pin: $("#p").value };
  $("#err").textContent = "";
  send({ type: "staff_login", ...S.creds });
});

function toast(text, warn) {
  const t = document.createElement("div");
  t.className = "toast " + (warn ? "warn" : "");
  t.innerHTML = `<svg><use href="#i-check"/></svg><div class="tx"><b>${esc(text)}</b></div>`;
  $("#toasts").appendChild(t); setTimeout(() => t.remove(), 3500);
}
let flashTimer;
function flash() { let n = 0; clearInterval(flashTimer); flashTimer = setInterval(() => { document.title = n++ % 2 ? "● New activity" : "OLIVE / TABLE · Staff"; if (n > 8) clearInterval(flashTimer); }, 600); }

show("orders");
connect();
