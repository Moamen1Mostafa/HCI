/* Staff dashboard — Phase IV pages
 *   Context content : full CRUD (create / read / update / delete) with validation, audit log and a
 *                     live "who will see this" preview. Every change reaches every tablet instantly.
 *   Attention       : gaze heatmap (Gaussian kernel, like tools/gaze_heatmap.py) + attention per dish
 *   Scenario & study: scenario state + log, experiment participants
 */
(() => {
  const P = { editing: null, previewTimer: null, lastUndo: null };
  const MEALS = ["breakfast", "lunch", "dinner", "late"];
  const EMOS = ["happy", "neutral", "sad", "angry", "surprise", "fear", "disgust"];
  const OBJECTS = ["cup", "bottle", "bowl", "fork", "knife", "spoon", "cell phone", "sandwich", "cake", "menu card"];
  const STAGES = ["arrived", "identified", "greeted", "browsing", "ordered", "preparing", "served", "completed", "playing"];
  const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  const ACTIONS = ["wave", "clap", "boxing", "circle", "shake", "lift"];
  const chips = (id, values, labels) => ($("#" + id).innerHTML = values.map((v, i) => `<label><input type="checkbox" value="${v}">${labels ? labels[i] : v}</label>`).join(""));
  chips("cf-meal", MEALS); chips("cf-emotion", EMOS); chips("cf-objects", OBJECTS); chips("cf-stage", STAGES);
  chips("cf-weekday", DAYS.map((_, i) => i), DAYS); chips("cf-action", ACTIONS);
  const checked = (id) => [...document.querySelectorAll(`#${id} input:checked`)].map((x) => x.value);
  const setChecked = (id, vals) => document.querySelectorAll(`#${id} input`).forEach((x) => (x.checked = (vals || []).map(String).includes(x.value)));
  const selected = (id) => [...$("#" + id).selectedOptions].map((o) => o.value);
  const setSelected = (id, vals) => [...$("#" + id).options].forEach((o) => (o.selected = (vals || []).includes(o.value)));

  window.onPhase4Message = (m) => {
    if (m.type === "staff_saved") {
      toast(m.text);
      if (m.undo) { P.lastUndo = m.undo; undoToast(m.undo); }
      if (!m.undo) clearForm();
    }
    if (m.type === "staff_preview") renderPreview(m.preview);
  };

  // ---------------------------------------------------------------- content list
  function condText(c) {
    const out = [];
    for (const [k, v] of Object.entries(c)) {
      const val = Array.isArray(v) ? (k === "weekday" ? v.map((d) => DAYS[d]) : k === "gaze_interest" || k === "user_ids" ? v.map(nameOf) : v).join(", ") : String(v);
      out.push(`<span class="cond">${k.replace("_", " ")}: ${esc(val)}</span>`);
    }
    return out.join("") || `<span class="cond">always</span>`;
  }
  const nameOf = (id) => S.data.menu.items.find((i) => i.id === id)?.name || S.data.users?.find((u) => u.id === id)?.name || id;
  function renderList() {
    const d = S.data, matched = new Set(d.matched || []);
    $("#cc-list").innerHTML = d.contents.map((c) => `<tr class="content-row ${c.active ? "" : "off"}">
      <td><span class="kind ${c.kind}">${c.kind}</span> ${matched.has(c.id) ? `<span class="live">● on the tablet now</span>` : ""}<br><b>${esc(c.title)}</b><br>
        <small class="muted">${esc(c.body || "")}${c.item_ids.length ? "<br>Dishes: " + c.item_ids.map(nameOf).map(esc).join(", ") : ""}</small></td>
      <td>${condText(c.conditions)}${c.start_date || c.end_date ? `<br><small class="muted">${c.start_date || "…"} → ${c.end_date || "…"}</small>` : ""}</td>
      <td>${c.priority}</td>
      <td><button class="switch ${c.active ? "on" : ""}" data-cc-toggle="${c.id}" aria-label="Active"></button></td>
      <td><button class="btn outline" data-cc-edit="${c.id}">Edit</button><br><button class="link-btn danger" data-cc-del="${c.id}">Delete</button></td></tr>`).join("")
      || `<tr><td colspan="5" class="muted">No content yet. Create the first one.</td></tr>`;
    $("#cc-audit").innerHTML = (d.audit || []).map((a) => `<div class="mini"><span><b>${esc(a.who)}</b> · ${esc(a.action)}<br><small>${esc(a.detail || "")}</small></span><small>${a.created.slice(5, 16).replace("T", " ")}</small></div>`).join("");
    const items = d.menu.items.map((i) => `<option value="${i.id}">${esc(i.name)} · EGP ${i.price}</option>`).join("");
    if (!$("#cf-items").options.length) { $("#cf-items").innerHTML = items; $("#cf-gaze").innerHTML = items; }
    const users = (d.users || []).map((u) => `<option value="${u.id}">${esc(u.name)}</option>`).join("");
    if ($("#cf-users").options.length !== (d.users || []).length) $("#cf-users").innerHTML = users;
  }

  // ---------------------------------------------------------------- form
  function formRow() {
    const cond = {
      meal_period: checked("cf-meal"), emotion: checked("cf-emotion"), objects_present: checked("cf-objects"),
      scenario_stage: checked("cf-stage"), weekday: checked("cf-weekday").map(Number), action: checked("cf-action"),
      user_ids: selected("cf-users"), gaze_interest: selected("cf-gaze"),
      age_group: $("#cf-age").value, diet: $("#cf-diet").value,
      identified: $("#cf-ident").value ? $("#cf-ident").value === "true" : null,
      beacon: $("#cf-beacon").value ? $("#cf-beacon").value === "true" : null,
    };
    Object.keys(cond).forEach((k) => (cond[k] == null || cond[k] === "" || (Array.isArray(cond[k]) && !cond[k].length)) && delete cond[k]);
    return { title: $("#cf-title").value, body: $("#cf-body").value, kind: $("#cf-kind").value, priority: +$("#cf-priority").value,
      item_ids: selected("cf-items"), ar_model: $("#cf-ar").value || null, active: $("#cf-active").value === "1",
      start_date: $("#cf-start").value || null, end_date: $("#cf-end").value || null, conditions: cond };
  }
  function fillForm(c) {
    P.editing = c ? c.id : null;
    $("#cc-form-title").textContent = c ? `Edit #${c.id}` : "New content";
    $("#cf-save").textContent = c ? "Save changes" : "Create";
    $("#cf-title").value = c?.title || ""; $("#cf-body").value = c?.body || ""; $("#cf-kind").value = c?.kind || "banner";
    $("#cf-priority").value = c?.priority ?? 10; $("#cf-ar").value = c?.ar_model || ""; $("#cf-active").value = c && !c.active ? "0" : "1";
    $("#cf-start").value = c?.start_date || ""; $("#cf-end").value = c?.end_date || "";
    const k = c?.conditions || {};
    setChecked("cf-meal", k.meal_period); setChecked("cf-emotion", k.emotion); setChecked("cf-objects", k.objects_present);
    setChecked("cf-stage", k.scenario_stage); setChecked("cf-weekday", k.weekday); setChecked("cf-action", k.action);
    setSelected("cf-items", c?.item_ids); setSelected("cf-users", k.user_ids); setSelected("cf-gaze", k.gaze_interest);
    $("#cf-age").value = k.age_group || ""; $("#cf-diet").value = k.diet || "";
    $("#cf-ident").value = k.identified == null ? "" : String(k.identified); $("#cf-beacon").value = k.beacon == null ? "" : String(k.beacon);
    $("#cf-err").textContent = "";
    preview();
  }
  const clearForm = () => fillForm(null);
  function validate(r) {
    if (!r.title.trim()) return "Give the content a title.";
    if (["offer", "recommendation"].includes(r.kind) && !r.item_ids.length) return "Offers and recommendations need at least one dish.";
    if (r.start_date && r.end_date && r.start_date > r.end_date) return "The end date is before the start date.";
    return "";
  }
  $("#cc-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const r = formRow(), err = validate(r);
    $("#cf-err").textContent = err;
    if (err) return;
    send(P.editing ? { type: "staff_content_update", id: P.editing, row: r } : { type: "staff_content_create", row: r });
  });
  $("#cf-cancel").addEventListener("click", clearForm);
  $("#cc-new").addEventListener("click", () => { clearForm(); $("#cf-title").focus(); });
  $("#cc-form").addEventListener("input", () => { clearTimeout(P.previewTimer); P.previewTimer = setTimeout(preview, 250); });
  $("#cc-form").addEventListener("change", () => { clearTimeout(P.previewTimer); P.previewTimer = setTimeout(preview, 100); });
  function preview() { send({ type: "staff_content_preview", row: formRow() }); }
  function renderPreview(p) {
    $("#cf-preview").innerHTML = `<b>Who will see this</b><br>${p.people.map(esc).join(", ") || "<i>nobody (no customer matches)</i>"}
      <br><small>${p.situations.map(esc).join(" · ")}</small><br>${p.live_now ? `<span class="live">● would show on Table ${S.data?.table || "08"} right now</span>` : `<small class="muted">Not showing on Table ${S.data?.table || "08"} at this moment.</small>`}`;
  }

  document.addEventListener("click", (e) => {
    const t = e.target.closest("button"); if (!t) return;
    const d = t.dataset, c = (id) => S.data.contents.find((x) => x.id === +id);
    if (d.ccEdit) { fillForm(c(d.ccEdit)); scrollTo({ top: 0, behavior: "smooth" }); }
    if (d.ccToggle) send({ type: "staff_content_update", id: +d.ccToggle, row: { active: !c(d.ccToggle).active } });
    if (d.ccDel && confirm(`Delete “${c(d.ccDel).title}”? Tablets stop showing it immediately.`)) send({ type: "staff_content_delete", id: +d.ccDel });
    if (t.id === "att-reset" && confirm("Reset all gaze attention data?")) send({ type: "staff_reset_attention" });
  });
  function undoToast(row) {
    const tt = document.createElement("div");
    tt.className = "toast"; tt.innerHTML = `<div class="tx"><b>Deleted “${esc(row.title)}”</b></div>`;
    const b = document.createElement("button"); b.className = "undo"; b.textContent = "Undo";
    b.onclick = () => { send({ type: "staff_content_create", row }); tt.remove(); };
    tt.appendChild(b); $("#toasts").appendChild(tt); setTimeout(() => tt.remove(), 6000);
  }

  // ---------------------------------------------------------------- attention heatmap
  function renderHeat() {
    const d = S.data, cv = $("#heat"), W = 480, H = 270;
    cv.width = W; cv.height = H;
    const g = cv.getContext("2d"), pts = d.gaze_points || [], [sw, sh] = d.screen_px || [1920, 1080];
    const grid = new Float32Array(W * H), r = 9, ker = [];
    for (let dy = -2 * r; dy <= 2 * r; dy++) for (let dx = -2 * r; dx <= 2 * r; dx++) ker.push([dx, dy, Math.exp(-(dx * dx + dy * dy) / (2 * r * r))]);
    let mx = 0;
    for (const [x, y] of pts) {
      const cx = Math.round((x / sw) * W), cy = Math.round((y / sh) * H);
      for (const [dx, dy, w] of ker) { const X = cx + dx, Y = cy + dy; if (X >= 0 && Y >= 0 && X < W && Y < H) { const v = (grid[Y * W + X] += w); if (v > mx) mx = v; } }
    }
    const img = g.createImageData(W, H);
    for (let i = 0; i < W * H; i++) {
      const v = mx ? grid[i] / mx : 0; if (v < 0.03) continue;
      const [R, G, B] = jet(v); img.data.set([R, G, B, Math.round(60 + 170 * v)], i * 4);
    }
    g.putImageData(img, 0, 0);
    $("#heat-meta").textContent = `${pts.length} gaze points · screen ${sw}×${sh}px · Gaussian kernel σ≈${Math.round((r * sw) / W)}px`;
    const att = Object.values(d.attention || {}).sort((a, b) => b.dwell_ms - a.dwell_ms), top = att[0]?.dwell_ms || 1;
    $("#att-list").innerHTML = att.map((a) => `<tr><td style="width:40%">${esc(nameOf(a.item_id))}</td><td><div class="bar" style="width:${(a.dwell_ms / top) * 100}%"></div></td>
      <td><small>${(a.dwell_ms / 1000).toFixed(1)} s · ${a.looks} looks</small></td></tr>`).join("") || `<tr><td class="muted">No gaze data yet — calibrate the gaze tracker on the tablet.</td></tr>`;
  }
  function jet(v) { // blue -> green -> yellow -> red
    const r = Math.min(1, Math.max(0, 1.5 - Math.abs(4 * v - 3))), gg = Math.min(1, Math.max(0, 1.5 - Math.abs(4 * v - 2))), b = Math.min(1, Math.max(0, 1.5 - Math.abs(4 * v - 1)));
    return [r * 255, gg * 255, b * 255];
  }

  // ---------------------------------------------------------------- scenario + study
  function renderStudy() {
    const d = S.data, table = P.table || d.table, sc = d.scenarios?.[table];
    $("#sc-tables").innerHTML = Object.entries(d.scenarios || {}).sort().map(([t, s]) =>
      `<button class="btn ${t === table ? "primary" : "outline"}" data-sc-table="${t}">Table ${t}${s.stage === "idle" ? "" : " · " + esc(s.stage)}</button>`).join("");
    $("#sc-title").textContent = `Scenario now · Table ${table}`;
    if (sc) {
      const idx = sc.steps.indexOf(sc.stage);
      $("#sc-now").innerHTML = `<div class="steps-mini">${sc.steps.map((s, i) => `<span class="${i < idx ? "done" : i === idx ? "now" : ""}">${s}</span>`).join("")}</div>
        <p><b>${esc(sc.label)}</b> for ${sc.for_s}s · session ${esc(sc.session || "—")}</p>`;
    }
    $("#sc-log").innerHTML = (d.scenario_log || []).filter((r) => r.table_no === table).map((r) => `<tr><td>${r.created.slice(11, 19)}</td><td><b>${esc(r.stage)}</b></td><td>${esc(r.event)}${r.detail ? " · " + esc(r.detail) : ""}</td><td><small>${esc(r.session_id || "")}</small></td></tr>`).join("")
      || `<tr><td colspan="4" class="muted">Nothing has happened at this table yet.</td></tr>`;
    $("#ex-list").innerHTML = (d.experiments || []).map((p) => `<tr><td><b>${esc(p.pid)}</b><br><small>${esc(p.age || "")}</small></td><td>${p.conditions.join(" → ")}</td>
      <td>${p.trials.map((t) => `${t.condition}: ${t.n}`).join("<br>") || "—"}</td><td>${p.questionnaires.join(", ") || "—"}</td></tr>`).join("")
      || `<tr><td colspan="4" class="muted">No participants yet.</td></tr>`;
  }

  $("#sc-tables").addEventListener("click", (e) => {
    const b = e.target.closest("[data-sc-table]");
    if (b) { P.table = b.dataset.scTable; renderStudy(); }
  });

  window.renderPhase4 = () => {
    if (!S.data?.contents) return;
    if (S.view === "content") renderList();
    if (S.view === "attention") renderHeat();
    if (S.view === "study") renderStudy();
    if (S.view === "content" && P.firstPreview !== true) { P.firstPreview = true; clearForm(); }
  };
})();
