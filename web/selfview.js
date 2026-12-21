/* Live camera mirror (self-view).
 * Shows the shared webcam (camera_server's MJPEG preview on 127.0.0.1:5052) mirrored in a corner,
 * so the customer can see whether their hand and face are in view. Frames are only streamed, never stored.
 * Hidden automatically when the camera isn't running; retried every few seconds.
 */
(function () {
  const PORT = 5052;
  const url = () => `http://127.0.0.1:${PORT}/stream?t=${Date.now()}`;
  const box = document.getElementById("selfview"), img = document.getElementById("selfview-img");
  const hideBtn = document.getElementById("selfview-toggle"), showBtn = document.getElementById("selfview-show");
  let userHidden = localStorage.getItem("olive_selfview_hidden") === "1";
  let live = false, retry = null;

  function update() {
    box.classList.toggle("hidden", !live || userHidden);
    showBtn.classList.toggle("hidden", !live || !userHidden);
  }
  function connect() {
    clearTimeout(retry);
    // Drag the mirror anywhere (touch or mouse) so it never hides a button; position is remembered.
  const saved = JSON.parse(localStorage.getItem("olive_selfview_pos") || "null");
  function place(x, y) {
    const w = box.offsetWidth || 180, h = box.offsetHeight || 130;
    x = Math.max(6, Math.min(innerWidth - w - 6, x)); y = Math.max(6, Math.min(innerHeight - h - 6, y));
    Object.assign(box.style, { left: x + "px", top: y + "px", bottom: "auto" });
    return { x, y };
  }
  if (saved) requestAnimationFrame(() => place(saved.x, saved.y));
  let drag = null;
  box.addEventListener("pointerdown", (e) => {
    if (e.target === hideBtn) return;
    const r = box.getBoundingClientRect();
    drag = { dx: e.clientX - r.left, dy: e.clientY - r.top, id: e.pointerId };
    box.setPointerCapture(e.pointerId); box.classList.add("dragging"); e.preventDefault();
  });
  box.addEventListener("pointermove", (e) => { if (drag) place(e.clientX - drag.dx, e.clientY - drag.dy); });
  const end = () => {
    if (!drag) return;
    drag = null; box.classList.remove("dragging");
    const r = box.getBoundingClientRect();
    localStorage.setItem("olive_selfview_pos", JSON.stringify({ x: r.left, y: r.top }));
  };
  box.addEventListener("pointerup", end); box.addEventListener("pointercancel", end);
  addEventListener("resize", () => { const r = box.getBoundingClientRect(); if (box.style.top) place(r.left, r.top); });

  if (userHidden) { img.removeAttribute("src"); return; }   // stop streaming while hidden
    img.src = url();
  }
  img.addEventListener("load", () => { live = true; update(); });   // first MJPEG frame arrived
  img.addEventListener("error", () => { live = false; update(); retry = setTimeout(connect, 5000); });
  hideBtn.addEventListener("click", () => { userHidden = true; localStorage.setItem("olive_selfview_hidden", "1"); update(); connect(); });
  showBtn.addEventListener("click", () => { userHidden = false; localStorage.removeItem("olive_selfview_hidden"); connect(); update(); });

  // Drag the mirror anywhere (touch or mouse) so it never hides a button; position is remembered.
  const saved = JSON.parse(localStorage.getItem("olive_selfview_pos") || "null");
  function place(x, y) {
    const w = box.offsetWidth || 180, h = box.offsetHeight || 130;
    x = Math.max(6, Math.min(innerWidth - w - 6, x)); y = Math.max(6, Math.min(innerHeight - h - 6, y));
    Object.assign(box.style, { left: x + "px", top: y + "px", bottom: "auto" });
    return { x, y };
  }
  if (saved) requestAnimationFrame(() => place(saved.x, saved.y));
  let drag = null;
  box.addEventListener("pointerdown", (e) => {
    if (e.target === hideBtn) return;
    const r = box.getBoundingClientRect();
    drag = { dx: e.clientX - r.left, dy: e.clientY - r.top, id: e.pointerId };
    box.setPointerCapture(e.pointerId); box.classList.add("dragging"); e.preventDefault();
  });
  box.addEventListener("pointermove", (e) => { if (drag) place(e.clientX - drag.dx, e.clientY - drag.dy); });
  const end = () => {
    if (!drag) return;
    drag = null; box.classList.remove("dragging");
    const r = box.getBoundingClientRect();
    localStorage.setItem("olive_selfview_pos", JSON.stringify({ x: r.left, y: r.top }));
  };
  box.addEventListener("pointerup", end); box.addEventListener("pointercancel", end);
  addEventListener("resize", () => { const r = box.getBoundingClientRect(); if (box.style.top) place(r.left, r.top); });

  if (userHidden) { live = true; update(); }   // show the "Show camera" button; stream starts on click
  connect();
})();
