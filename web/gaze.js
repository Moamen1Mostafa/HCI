/* OLIVE / TABLE — gaze on the tablet (Lab 7 / sho-87 webcam-eye-tracker method)
 *
 * 1. Calibration: dots appear one by one; the customer looks at each one while
 *    services/gaze_service.py records eye images + the dot's screen position.
 *    Then the service TRAINS a model for this user and reports the error in pixels.
 * 2. Live: the service streams gaze (x, y) 0..1; this file finds the dish card under
 *    the gaze point, measures dwell time and tells the hub (attention heatmap + adaptive UI):
 *      - dwell >= 1.5 s on a dish   -> highlight it, offer details / AR
 *      - dishes with most attention -> move up (context engine ranks them)
 *      - order button never looked at while the cart is full -> it pulses
 *      - looking away -> "away" state (session timers pause)
 */
(() => {
  const G = { dwellItem: null, dwellStart: 0, dwellSent: false, lastOnScreen: 0, lastCartLook: performance.now(),
              showDot: false, calib: null, away: false, x: null, y: null };
  window.GAZE = G;
  const dot = $("#gaze-dot");
  const DWELL_MS = 1500;

  window.addEventListener("hub", (e) => {
    const m = e.detail;
    if (m.type === "gaze") onGaze(m);
    if (m.type === "gaze_calib_status") calibStatus(m);
    if (m.type === "gaze_calib_result") calibResult(m);
  });

  // ------------------------------------------------------------ live gaze
  function onGaze(m) {
    const now = performance.now();
    if (!m.on_screen || m.x == null) {
      if (now - G.lastOnScreen > 2000 && !G.away) { G.away = true; document.body.classList.add("away"); }
      endDwell(now);
      dot.classList.add("hidden");
      return;
    }
    G.lastOnScreen = now;
    if (G.away) { G.away = false; document.body.classList.remove("away"); }
    const x = m.x * innerWidth, y = m.y * innerHeight;
    G.x = G.x == null ? x : G.x * 0.6 + x * 0.4;   // light smoothing on top of the service's own
    G.y = G.y == null ? y : G.y * 0.6 + y * 0.4;
    if (G.showDot || G.calib) { dot.classList.remove("hidden"); dot.style.transform = `translate(${G.x}px, ${G.y}px)`; }
    else dot.classList.add("hidden");
    if (G.calib) return;

    const el = document.elementFromPoint(G.x, G.y);
    const card = el?.closest(".card[data-item]");
    const item = card?.dataset.item || null;
    if (item !== G.dwellItem) { endDwell(now); G.dwellItem = item; G.dwellStart = now; G.dwellSent = false; }
    else if (item && !G.dwellSent && now - G.dwellStart >= DWELL_MS) {
      G.dwellSent = true;
      send({ type: "gaze_dwell", item_id: item, ms: Math.round(now - G.dwellStart) });
    }
    // missed area: the order button / panel
    if (el?.closest("#btn-cart, .order-panel, #btn-place, .review-big")) G.lastCartLook = now;
    const cartFull = S.cart.size > 0 && ["menu", "home"].includes(S.screen);
    document.body.classList.toggle("attn-cart", cartFull && now - G.lastCartLook > 20000);
  }
  function endDwell(now) {
    if (G.dwellItem && !G.dwellSent && now - G.dwellStart > 300)
      send({ type: "gaze_dwell", item_id: G.dwellItem, ms: Math.round(now - G.dwellStart) });
    G.dwellItem = null;
  }

  // ------------------------------------------------------------ calibration
  const box = $("#gaze-calib"), cdot = $("#gc-dot"), text = $("#gc-text");
  function points() {
    // 5 x 4 grid with a margin, shuffled (sho-87 collects points over the whole screen)
    const pts = [];
    for (let r = 0; r < 4; r++) for (let c = 0; c < 5; c++) pts.push([0.06 + c * 0.22, 0.08 + r * 0.28]);
    for (let i = pts.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [pts[i], pts[j]] = [pts[j], pts[i]]; }
    return [[0.5, 0.5], ...pts];
  }
  window.openCalibration = () => {
    box.classList.remove("hidden"); text.classList.remove("hidden"); cdot.classList.add("hidden");
    text.querySelector("p").textContent = "Look at each dot until it shrinks away. Keep your head still and comfortable. It takes about a minute.";
    $("#gc-start").classList.remove("hidden");
  };
  $("#btn-calibrate").addEventListener("click", () => { $("#ctx-panel").classList.add("hidden"); openCalibration(); });
  $("#gc-cancel").addEventListener("click", () => { if (G.calib) send({ type: "gaze_calibrate", phase: "stop" }); G.calib = null; box.classList.add("hidden"); });
  $("#gc-start").addEventListener("click", async () => {
    G.calib = { pts: points(), i: 0 };
    text.classList.add("hidden");
    send({ type: "gaze_calibrate", phase: "start", w: innerWidth, h: innerHeight });
    for (const [x, y] of G.calib.pts) {
      if (!G.calib) return;
      cdot.classList.remove("hidden", "shrink");
      cdot.style.left = `${x * 100}%`; cdot.style.top = `${y * 100}%`;
      await wait(700);                       // let the eyes settle on the new dot
      send({ type: "gaze_calibrate", phase: "point", x, y });
      cdot.classList.add("shrink");
      await wait(1300);                      // record while the dot shrinks
      send({ type: "gaze_calibrate", phase: "point_end" });
    }
    if (!G.calib) return;
    cdot.classList.add("hidden"); text.classList.remove("hidden");
    $("#gc-start").classList.add("hidden");
    text.querySelector("p").textContent = "Training your personal gaze model…";
    send({ type: "gaze_calibrate", phase: "train" });
  });
  function calibStatus(m) { if (m.text && !text.classList.contains("hidden")) text.querySelector("p").textContent = m.text; }
  function calibResult(m) {
    G.calib = null;
    text.classList.remove("hidden"); cdot.classList.add("hidden");
    text.querySelector("p").innerHTML = m.ok
      ? `Done. Average error <b>${Math.round(m.error_px)} px</b> (${m.error_deg?.toFixed(1)}° of visual angle) on points held out from training.<br>Model: ${esc(m.model)} · ${m.samples} samples.`
      : `Calibration failed: ${esc(m.text || "not enough eye samples")}. Check the lighting and try again.`;
    $("#gc-start").classList.remove("hidden"); $("#gc-start").textContent = "Calibrate again";
    G.showDot = !!m.ok;
    setTimeout(() => { if (!G.calib) box.classList.add("hidden"); }, m.ok ? 4000 : 8000);
  }
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  addEventListener("keydown", (e) => { if (e.key === "g" && e.altKey) G.showDot = !G.showDot; });
})();
