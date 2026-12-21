/* OLIVE / TABLE — Experiment mode (rubric item 9: record experiments for 5 users)
 *
 * Within-subjects study: every participant does the SAME ordering tasks with each
 * interaction technique (Touch, Hand gestures, optional Gaze-assisted), in a
 * counterbalanced order. Everything is logged automatically in SQLite by the hub:
 *   task completion time, success, errors / wrong selections, recognition failures,
 *   number of actions, every interaction event, emotion timeline, gaze points (CSV)
 * and after each condition the participant fills SUS, UES-SF and a 1–7 satisfaction
 * item on the tablet. Export with:  python -m tools.export_experiments
 */
(() => {
  const CONDITIONS = { touch: "Touch", gesture: "Hand gestures", gaze: "Gaze-assisted" };
  const TASKS = [
    { id: "T1", text: "Order a House burger and a Fresh orange juice.", target: { m1: 1, d1: 1 } },
    { id: "T2", text: "Find a vegetarian main course under EGP 160, add one, and place the order.", anyOf: ["m2", "m4"] },
    { id: "T3", text: "Order two Mint lemonades and one Chocolate sundae.", target: { d3: 2, ds2: 1 } },
    { id: "T4", text: "You need help: ask a member of staff to come to your table.", staff: true },
  ];
  const SUS = [
    "I think that I would like to use this system frequently.",
    "I found the system unnecessarily complex.",
    "I thought the system was easy to use.",
    "I think that I would need the support of a technical person to be able to use this system.",
    "I found the various functions in this system were well integrated.",
    "I thought there was too much inconsistency in this system.",
    "I would imagine that most people would learn to use this system very quickly.",
    "I found the system very cumbersome to use.",
    "I felt very confident using the system.",
    "I needed to learn a lot of things before I could get going with this system.",
  ];
  const UES = [ // UES short form (O'Brien, Cairns & Hall, 2018): FA, PU (reversed), AE, RW
    ["FA-S.1", "I lost myself in this experience."], ["FA-S.2", "The time I spent using the menu just slipped away."],
    ["FA-S.3", "I was absorbed in this experience."], ["PU-S.1", "I felt frustrated while using this menu."],
    ["PU-S.2", "I found this menu confusing to use."], ["PU-S.3", "Using this menu was taxing."],
    ["AE-S.1", "This menu was attractive."], ["AE-S.2", "This menu was aesthetically appealing."],
    ["AE-S.3", "This menu appealed to my senses."], ["RW-S.1", "Using this menu was worthwhile."],
    ["RW-S.2", "My experience was rewarding."], ["RW-S.3", "I felt interested in this experience."],
  ];

  const E = { active: false, pid: null, conds: [], ci: 0, ti: 0, running: false, t0: 0, n: null, timer: null };
  window.EXP = E;
  const bar = $("#exp-bar"), modal = $("#exp-modal"), body = $("#exp-modal-body");

  // ------------------------------------------------------------ setup
  $("#btn-exp").addEventListener("click", () => { $("#ctx-panel").classList.add("hidden"); setup(); });
  function order(pid, conds) {
    // counterbalancing: participant number picks a row of a Latin square (reversed for even numbers with 2 conditions)
    const n = parseInt((pid.match(/\d+/) || ["1"])[0], 10) || 1;
    if (conds.length === 2) return n % 2 ? conds : [...conds].reverse();
    const rows = [[0, 1, 2], [1, 2, 0], [2, 0, 1], [0, 2, 1], [2, 1, 0], [1, 0, 2]];
    return rows[(n - 1) % 6].map((i) => conds[i]);
  }
  function setup() {
    body.innerHTML = `<h2 class="serif-lg">Experiment mode</h2>
      <p class="muted">For the facilitator. Read the consent text aloud, then enter the participant's details.</p>
      <div class="profile-grid">
        <div class="panel">
          <label class="form-field">Participant ID<input id="ex-pid" placeholder="P01" maxlength="6"></label>
          <label class="form-field">Age group<select id="ex-age"><option>18–24</option><option>25–34</option><option>35–44</option><option>45+</option></select></label>
          <label class="form-field">Gender (optional)<select id="ex-gender"><option value="">Prefer not to say</option><option>Female</option><option>Male</option></select></label>
          <label class="form-field">Experience with touch-screen kiosks (1 none – 5 daily)<input id="ex-tech" type="number" min="1" max="5" value="3"></label>
          <div class="checks"><b class="small">Conditions</b>
            <label><input type="checkbox" class="ex-cond" value="touch" checked> Touch</label>
            <label><input type="checkbox" class="ex-cond" value="gesture" checked> Hand gestures</label>
            <label><input type="checkbox" class="ex-cond" value="gaze"> Gaze-assisted (calibrate first)</label></div>
        </div>
        <div class="panel consent">
          <h3>Consent</h3>
          <p class="small">You are invited to take part in a study about ordering food on a restaurant tablet with touch and with hand gestures.
          You will complete ${TASKS.length} short tasks with each method and answer short questionnaires (about 20 minutes).
          The camera is used to track your hands, face expression and gaze while you use the tablet. <b>No video or photos are recorded</b>:
          we keep only numbers (times, counts, expression labels and gaze coordinates) under a participant code, never your name.
          You may stop at any time without giving a reason. Results are used only for the CS484 course project.</p>
          <label class="checks"><input type="checkbox" id="ex-consent"> The participant has read and agrees to take part.</label>
          <p class="muted small" id="ex-order"></p>
          <div class="err" id="ex-err"></div>
          <button class="btn primary wide" id="ex-go">Start the session</button>
          <button class="btn outline wide" data-exclose>Cancel</button>
        </div>
      </div>`;
    modal.classList.remove("hidden");
    const upd = () => { if (!$("#ex-pid")) return; const pid = $("#ex-pid").value.trim().toUpperCase() || "P01";
      $("#ex-order").textContent = "Order for " + pid + ": " + order(pid, conds()).map((c) => CONDITIONS[c]).join(" → "); };
    const conds = () => [...document.querySelectorAll(".ex-cond:checked")].map((x) => x.value);
    body.oninput = upd; upd();  // (oninput, not addEventListener: the modal body is reused for the questionnaires)
    $("#ex-go").onclick = () => {
      const pid = $("#ex-pid").value.trim().toUpperCase();
      if (!/^P\d{1,3}$/.test(pid)) return ($("#ex-err").textContent = "Use an ID like P01 (no names).");
      if (conds().length < 2) return ($("#ex-err").textContent = "Choose at least two conditions to compare.");
      if (!$("#ex-consent").checked) return ($("#ex-err").textContent = "Consent is required before starting.");
      Object.assign(E, { active: true, pid, conds: order(pid, conds()), ci: 0, ti: 0 });
      send({ type: "exp_register", pid, conditions: E.conds, info: { consent: true, age: $("#ex-age").value, gender: $("#ex-gender").value, tech: $("#ex-tech").value } });
      modal.classList.add("hidden");
      document.body.classList.add("exp-on");
      showBar();
    };
  }
  body.addEventListener("click", (e) => { if (e.target.closest("[data-exclose]")) modal.classList.add("hidden"); });

  // ------------------------------------------------------------ bar + trials
  const cond = () => E.conds[E.ci], task = () => TASKS[E.ti];
  function showBar() {
    bar.classList.remove("hidden");
    const t = task();
    bar.innerHTML = `<span class="pill">${E.pid}</span><b>${CONDITIONS[cond()]}</b><small>condition ${E.ci + 1}/${E.conds.length} · task ${E.ti + 1}/${TASKS.length}</small>
      <span class="task">${esc(t.text)}</span><span id="ex-clock">${E.running ? "" : "ready"}</span>
      ${E.running ? `<button class="btn outline sm" id="ex-skip">Give up</button>` : `<button class="btn primary sm" id="ex-start">Start task</button>`}
      <button class="link-btn" id="ex-quit">Quit</button>`;
    $("#ex-start") && ($("#ex-start").onclick = startTask);
    $("#ex-skip") && ($("#ex-skip").onclick = () => endTask(false));
    $("#ex-quit").onclick = () => { if (confirm("Stop the session? Finished trials are kept.")) quit(); };
  }
  function startTask() {
    resetSession();
    send({ type: "demo_set_hour", hour: 13 });     // same lunch menu for everybody
    const c = cond();
    S.inputMode = c === "touch" ? "touch" : "gesture";
    if (c !== "touch") S.handControl = true;
    go("home");
    E.n = { errors: 0, recog: 0, actions: 0 };
    E.running = true; E.t0 = performance.now();
    send({ type: "exp_start_trial", pid: E.pid, condition: c, task_id: task().id, task_text: task().text });
    showBar();
    E.timer = setInterval(() => { const el = $("#ex-clock"); if (el) el.textContent = `${((performance.now() - E.t0) / 1000).toFixed(0)} s`; }, 500);
  }
  function endTask(success) {
    if (!E.running) return;
    E.running = false; clearInterval(E.timer);
    send({ type: "exp_end_trial", success, errors: E.n.errors, recog_failures: E.n.recog, actions: E.n.actions });
    toast(success ? "Task complete" : "Task ended", `${((performance.now() - E.t0) / 1000).toFixed(1)} s · ${E.n.errors} errors · ${E.n.actions} actions`, null, "plain");
    E.ti++;
    if (E.ti >= TASKS.length) { E.ti = 0; setTimeout(() => questionnaires(cond()), 900); }
    else setTimeout(showBar, 900);
  }
  function quit() {
    if (E.running) endTask(false);
    E.active = false; bar.classList.add("hidden"); document.body.classList.remove("exp-on");
    send({ type: "demo_set_hour", hour: null }); resetSession();
  }
  const ev = (kind, detail) => E.running && send({ type: "exp_event", kind, detail });

  // ------------------------------------------------------------ automatic logging (wraps app.js functions)
  const _add = window.addToCart, _setQty = window.setQty, _place = window.placeOrder, _gesture = window.onGesture, _hclick = window.onHandClick;
  window.addToCart = (id, qty = 1) => {
    if (E.running) {
      const t = task(), ok = t.target ? id in t.target : t.anyOf ? t.anyOf.includes(id) : false;
      if (!ok) E.n.errors++;
      ev(ok ? "add" : "wrong_add", { id, qty, mode: S.inputMode });
    }
    return _add(id, qty);
  };
  window.setQty = (id, q) => {
    if (E.running) { const before = S.cart.get(id) || 0; if (q < before) E.n.errors++; ev("qty", { id, from: before, to: q }); }
    return _setQty(id, q);
  };
  window.placeOrder = () => {
    // Between tasks nothing is recorded: an order placed now would be lost, so stop and point at Start task.
    if (E.active && !E.running) {
      toast("Press “Start task” first", "This task has not started yet, so the order was not sent. Start the task in the top bar, then order.", null, "warn");
      $("#ex-start")?.animate([{ transform: "scale(1)" }, { transform: "scale(1.15)" }, { transform: "scale(1)" }], { duration: 450, iterations: 3 });
      return;
    }
    if (E.running && S.cart.size) {
      const t = task(), cart = Object.fromEntries(S.cart);
      let ok = false;
      if (t.target) ok = Object.keys(cart).length === Object.keys(t.target).length && Object.entries(t.target).every(([k, v]) => cart[k] === v);
      if (t.anyOf) ok = Object.keys(cart).length === 1 && t.anyOf.includes(Object.keys(cart)[0]);
      ev("place_order", { cart, ok });
      _place();
      return setTimeout(() => endTask(ok), 300);
    }
    return _place();
  };
  window.onGesture = (name, score) => {
    if (E.running && handOn()) { E.n.actions++; if (name === "unknown") E.n.recog++; ev("gesture", { name, score }); }
    return _gesture(name, score);
  };
  // Lock the input method to the condition while a task runs: in the gesture condition a tap on
  // "Explore the menu" (or "Touch") used to switch hand control off; in the touch condition a raised
  // palm switched it on. Both mixed the two conditions.
  const _setInputMode = window.setInputMode, _palm = window.onPalm;
  window.setInputMode = (mode) => {
    if (E.running && cond() !== "gaze") mode = cond() === "touch" ? "touch" : "gesture";
    if (E.running && mode === "gesture") S.handControl = true;
    return _setInputMode(mode);
  };
  window.onPalm = () => {
    if (E.running && cond() === "touch") return;
    return _palm();
  };
  window.onHandClick = () => {
    const t = handTarget();  // the button the pinch selects (locked when the pinch began)
    if (E.running && handOn()) { E.n.actions++; if (!t) E.n.recog++; ev("pinch", { on: t?.dataset.label || t?.textContent?.trim().slice(0, 30) || null }); }
    return _hclick();
  };
  document.addEventListener("click", (e) => {
    if (!E.running || !e.isTrusted) return;           // real touches (pinch clicks are counted above)
    const t = e.target.closest("button, [data-target]");
    if (!t || t.closest("#exp-bar")) return;
    E.n.actions++;
    if (t.disabled) E.n.errors++;
    ev("touch", { el: t.id || t.dataset.label || t.textContent.trim().slice(0, 30), mode: S.inputMode });
    if (S.inputMode === "touch" && cond() === "gesture") ev("touch_in_gesture_condition", {});
  }, true);
  const _send = window.send;
  window.send = (m) => {
    if (E.running && m.type === "call_staff" && task().staff) setTimeout(() => endTask(true), 300);
    return _send(m);
  };
  // Gaze-assisted condition: looking at a dish for 1.5 s opens it (confirm by touch or pinch)
  let lastGazeItem = null;
  window.addEventListener("hub", (e) => {
    const m = e.detail;
    if (m.type === "context" && E.running && cond() === "gaze") {
      const g = m.context.adaptive?.gaze_item;
      if (g && g !== lastGazeItem && !S.sheetItem) { lastGazeItem = g; E.n.actions++; ev("gaze_open", { id: g }); openSheet(g); }
      if (!g) lastGazeItem = null;
    }
    if (m.type === "gesture" && E.running) ev("gesture_raw", { name: m.name });
  });

  // ------------------------------------------------------------ questionnaires (after each condition)
  function likert(name, n, lo, hi) {
    return `<div class="likert">${Array.from({ length: n }, (_, i) => `<label><input type="radio" name="${name}" value="${i + 1}"><span>${i + 1}</span></label>`).join("")}</div>
      <div class="likert-ends"><small>${lo}</small><small>${hi}</small></div>`;
  }
  function questionnaires(c) {
    bar.classList.add("hidden");
    body.oninput = null;
    body.innerHTML = `<h2 class="serif-lg">About ${CONDITIONS[c].toLowerCase()}</h2>
      <p class="muted">Please answer about the <b>${CONDITIONS[c]}</b> method you just used. There are no right answers.</p>
      <div class="q-scroll">
      <h3>A. System Usability Scale (1 = strongly disagree, 5 = strongly agree)</h3>
      ${SUS.map((q, i) => `<div class="q"><p>${i + 1}. ${q}</p>${likert("sus" + (i + 1), 5, "Strongly disagree", "Strongly agree")}</div>`).join("")}
      <h3>B. Engagement (UES short form, 1 = strongly disagree, 5 = strongly agree)</h3>
      ${UES.map(([k, q]) => `<div class="q"><p>${q}</p>${likert("ues" + k, 5, "Strongly disagree", "Strongly agree")}</div>`).join("")}
      <h3>C. Satisfaction</h3>
      <div class="q"><p>Overall, how satisfied are you with ordering this way?</p>${likert("sat", 7, "Very dissatisfied", "Very satisfied")}</div>
      <div class="q"><p>Comments (optional)</p><textarea id="q-comment" rows="2" style="width:100%"></textarea></div>
      </div><div class="err" id="q-err"></div>
      <button class="btn primary wide" id="q-save">Save answers</button>`;
    modal.classList.remove("hidden");
    $("#q-save").onclick = () => {
      const val = (n) => +(document.querySelector(`input[name="${n}"]:checked`)?.value || 0);
      const sus = Object.fromEntries(SUS.map((_, i) => [i + 1, val("sus" + (i + 1))]));
      const ues = Object.fromEntries(UES.map(([k]) => [k, val("ues" + k)]));
      const sat = val("sat");
      const missing = [...Object.values(sus), ...Object.values(ues), sat].filter((v) => !v).length;
      if (missing) return ($("#q-err").textContent = `${missing} question(s) are not answered yet.`);
      send({ type: "exp_questionnaire", pid: E.pid, condition: c, instrument: "sus", answers: sus });
      send({ type: "exp_questionnaire", pid: E.pid, condition: c, instrument: "ues_sf", answers: ues });
      send({ type: "exp_questionnaire", pid: E.pid, condition: c, instrument: "satisfaction", answers: { overall: sat } });
      const cm = $("#q-comment").value.trim();
      if (cm) send({ type: "exp_event", kind: "comment", detail: { condition: c, text: cm } });
      modal.classList.add("hidden");
      E.ci++;
      if (E.ci >= E.conds.length) finish(); else { toast(`Next: ${CONDITIONS[cond()]}`, "Take a short break first.", null, "plain"); showBar(); }
    };
  }
  function finish() {
    body.innerHTML = `<h2 class="serif-lg">Thank you, ${E.pid}!</h2><p class="lead">The session is complete and saved.</p>
      <p class="muted">Facilitator: ask the final preference question (which method would you choose and why?) and note it on the checklist.</p>
      <button class="btn primary wide" data-exclose>Close</button>`;
    modal.classList.remove("hidden");
    quit();
  }
})();
