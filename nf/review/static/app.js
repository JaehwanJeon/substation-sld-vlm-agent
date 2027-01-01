/* The canvas — two layers that are never composited, and edits that are only intents.
 *
 * Layer 1: the base render of the drawing, as a Leaflet image overlay. Its pixels ARE
 * the coordinate system: every x/y in network.json is quoted in them, so the overlay
 * is placed so that latLng(-y, x) is exactly drawing pixel (x, y). One sign flip and
 * nothing else — Leaflet's y grows up, a drawing's grows down.
 *
 * Layer 2: the network, drawn client-side as fixed-screen-size SVG glyphs (divIcon)
 * and polylines. Zooming moves them with the drawing but never scales them: the same
 * glyph language as overlay.py (bar/square/crossed square/circles/diamond), the
 * same review colours (red unreviewed, dark green approved).
 *
 * Editing: this page never writes the network. Every gesture (drag a node, click two
 * elements together, delete) becomes one POST /edit intent; the server applies it
 * through NetworkGraph with by="expert" — the provenance ledger — and the SSE stream
 * brings the result back, the same way a harness mutation would arrive.
 */
"use strict";

const toLL = (x, y) => L.latLng(-y, x);
const toXY = (ll) => ({ x: ll.lng, y: -ll.lat });

const RED = "#d02020", GREEN = "#0a6b2d";
const CROP = "#e11d48";      // replay.py's region outline (overlay.REGION_PALETTE[0])
const HOT = "#3d6fd0";   // what the pointer is on (same blue as the selection ring)

/* the glyph language, one small SVG per kind (stroke = review colour) */
function glyphSVG(kind, colour) {
  const s = `fill="none" stroke="${colour}" stroke-width="2"`;
  const body = {
    bus:         `<rect x="1" y="11" width="26" height="6" ${s} fill="#fff"/>`,
    junction:    `<circle cx="14" cy="14" r="4" stroke="${colour}" stroke-width="2" fill="#fff"/>`,
    breaker:     `<rect x="8" y="8" width="12" height="12" ${s} fill="#fff"/>`,
    disconnect:  `<rect x="8" y="8" width="12" height="12" ${s} fill="#fff"/>` +
                 `<path d="M8 8 L20 20 M20 8 L8 20" ${s}/>`,
    transformer: `<circle cx="14" cy="10" r="6" ${s} fill="#fff"/>` +
                 `<circle cx="14" cy="18" r="6" ${s} fill="none"/>`,
    terminal:    `<path d="M14 4 L24 14 L14 24 L4 14 Z" ${s} fill="#fff"/>`,
    /* retired kinds, kept so an archived run still renders (see graph.KINDS) */
    source:      `<path d="M5 5 L23 5 L14 21 Z" ${s} fill="#fff"/>`,
    sink:        `<path d="M5 21 L23 21 L14 5 Z" ${s} fill="#fff"/>`,
    line:        `<path d="M4 14 L24 14" ${s}/>`,
    deadend:     `<path d="M6 24 L14 4 L22 24 M8 19 L20 19" ${s}/>`,
  }[kind] || `<circle cx="14" cy="14" r="6" ${s} fill="#fff"/>`;
  return `<svg width="28" height="28" viewBox="0 0 28 28">${body}</svg>`;
}

/* ── page state ─────────────────────────────────────────────── */
const map = L.map("map", {
  crs: L.CRS.Simple, minZoom: -3, maxZoom: 5,
  zoomSnap: 0.25, zoomDelta: 0.5, attributionControl: false,
});
let overlay = null;                          // the drawing layer
const netLayer = L.layerGroup().addTo(map);  // the topology layer
const cropLayer = L.layerGroup().addTo(map); // where a running model is looking
let eventSource = null;
let currentRun = null;
let lastGraph = { nodes: [], edges: [] };
const seen = new Set();      // node ids already on screen (for the 'fresh' pop)
const markers = {};          // id -> L.marker currently on the map

let mode = "select";         // select | place | connect | delete
let selectedId = null;       // element shown in the panel
let connectFrom = null;      // first end of a pending connection
let noTools = false;         // a comparison run without tools: edited by hand only
let runMeta = {};            // the open run's condition, size and how its reply was read

const $ = (id) => document.getElementById(id);
const setLive = (on) => { $("live").className = "live " + (on ? "on" : "off"); };

/* Text that arrives from the server -- labels a model read off a drawing, table notes,
   run names -- is escaped before it goes into any HTML built here, so a "<" in a label
   is a character on the screen, not markup. */
const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ESC[c]);

let msgTimer = null;
function say(text) {
  $("msg").textContent = text;
  clearTimeout(msgTimer);
  msgTimer = setTimeout(() => { $("msg").textContent = ""; }, 5000);
}

/* ── talking to the server ──────────────────────────────────── */
async function send(op) {
  if (revBusy) { say(REV_BUSY_MSG); return { ok: false }; }
  const r = await fetch(`/api/runs/${encodeURIComponent(currentRun)}/edit`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(op),
  });
  const out = await r.json().catch(() => ({ ok: false, msg: `HTTP ${r.status}` }));
  say(out.msg || (out.ok ? "ok" : "failed"));
  return out;
}

async function undo() {
  const r = await fetch(`/api/runs/${encodeURIComponent(currentRun)}/undo`,
                        { method: "POST" });
  say((await r.json()).msg);
}

/* ── drawing layer ──────────────────────────────────────────── */
function showImage(run) {
  return new Promise((resolve) => {
    const img = new Image();
    /* a run just launched can be opened while its render is still being written:
       try again until it reads, or until another run is opened */
    img.onerror = () => setTimeout(() => {
      if (run === currentRun) img.src = `/api/runs/${encodeURIComponent(run)}/image?t=${Date.now()}`;
      else resolve(null);
    }, 1500);
    img.onload = () => {
      if (run !== currentRun) { resolve(null); return; }   // another run was opened meanwhile
      const [w, h] = [img.naturalWidth, img.naturalHeight];
      const bounds = L.latLngBounds(toLL(0, h), toLL(w, 0));
      if (overlay) overlay.remove();
      overlay = L.imageOverlay(img.src, bounds).addTo(map);
      map.setMaxBounds(bounds.pad(0.25));
      map.fitBounds(bounds);
      resolve({ w, h });
    };
    img.src = `/api/runs/${encodeURIComponent(run)}/image`;
  });
}

/* ── topology layer ─────────────────────────────────────────── */
/* The point on the conductor a—b nearest to where the pointer landed, so a node
   inserted by clicking a line sits ON the line rather than a few pixels beside it. */
function onSegment(p, a, b) {
  const dx = b.x - a.x, dy = b.y - a.y, len2 = dx * dx + dy * dy;
  if (!len2) return { x: a.x, y: a.y };
  const t = Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / len2));
  return { x: Math.round(a.x + t * dx), y: Math.round(a.y + t * dy) };
}

function ringClass(id) {
  return id === selectedId ? " selected" : id === connectFrom ? " pending" : "";
}

function onElementClick(id) {
  if (mode === "delete") {
    send({ op: "remove", id });
    if (selectedId === id) closePanel();
  } else if (mode === "connect") {
    if (!connectFrom) {
      connectFrom = id;
      say(`from ${id} — now click the other element`);
      redraw();
    } else if (connectFrom !== id) {
      send({ op: "connect", a: connectFrom, b: id });
      connectFrom = null;
    }
  } else {                                   // select (and place: a click on an
    openPanel(id);                           //  existing element selects, not stacks)
  }
}

/* Hover highlight. A 2px line on a dense drawing is findable but not followable: at
   500kV the same conductor crosses a dozen others, and which one the pointer is on is
   only clear once it separates itself. Hovering thickens it and turns it blue — and
   hovering an ELEMENT lights every conductor that touches it, so one pointer answers
   "what is this connected to" without a click. Purely visual: nothing is sent. */
function hotLines(lines, on) {
  for (const l of lines || []) {
    l.setStyle(on ? { color: HOT, weight: 5, opacity: 1 } : l._base);
    if (on) l.bringToFront();
  }
}

function drawGraph(g) {
  lastGraph = g;
  netLayer.clearLayers();
  for (const k in markers) delete markers[k];
  /* a comparison run can be written without positions: such elements are counted, and
     never drawn at 0, 0 (nor their connections) */
  const placed = g.nodes.filter((n) => Number.isFinite(n.x) && Number.isFinite(n.y));
  const nodes = Object.fromEntries(placed.map((n) => [n.id, n]));
  const incident = {};                       // node id -> the lines that touch it

  for (const e of g.edges) {
    const a = nodes[e.a], b = nodes[e.b];
    if (!a || !b) continue;
    const base = { color: e.approved ? GREEN : RED, weight: 2, opacity: 0.8 };
    const line = L.polyline([toLL(a.x, a.y), toLL(b.x, b.y)], {
      ...base, interactive: true, bubblingMouseEvents: false,
    }).addTo(netLayer);
    line._base = base;                       // what to restore on mouseout
    (incident[e.a] ||= []).push(line);
    (incident[e.b] ||= []).push(line);
    line.on("mouseover", () => hotLines([line], true));
    line.on("mouseout", () => hotLines([line], false));
    line.bindTooltip(`${esc(e.a)} — ${esc(e.b)}`, { className: "nodelabel", sticky: true });
    line.on("click", (ev) => {
      if (mode === "delete") send({ op: "disconnect", a: e.a, b: e.b });
      else if (mode === "place") {          // insert the chosen kind INTO this connection
        const { x, y } = onSegment(toXY(ev.latlng), a, b);
        send({ op: "split", a: e.a, b: e.b, kind: $("kind").value, x, y });
      }
    });
  }

  for (const n of placed) {
    const colour = n.approved ? GREEN : RED;
    const fresh = seen.size && !seen.has(n.id) ? " fresh" : "";
    const icon = L.divIcon({
      className: "glyph" + fresh + ringClass(n.id) + linkClass(n.id),
      html: glyphSVG(n.kind, colour),
      iconSize: [28, 28], iconAnchor: [14, 14],
    });
    const m = L.marker(toLL(n.x, n.y), {
      icon, draggable: true, bubblingMouseEvents: false,
    }).addTo(netLayer);
    markers[n.id] = m;
    m.on("click", () => onElementClick(n.id));
    m.on("mouseover", () => {
      m.getElement()?.classList.add("hot");
      hotLines(incident[n.id], true);
    });
    m.on("mouseout", () => {
      m.getElement()?.classList.remove("hot");
      hotLines(incident[n.id], false);
    });
    m.on("dragend", () => {
      const { x, y } = toXY(m.getLatLng());
      if (Math.hypot(x - n.x, y - n.y) < 1) return;   // a twitch, not a move
      send({ op: "move", id: n.id, x, y });
    });
    m.bindTooltip(
      `<b>${esc(n.id)}</b> ${esc(n.kind)}${n.label ? " — " + esc(n.label) : ""}` +
      `${n.voltage_kv ? " · " + esc(n.voltage_kv) + "kV" : ""}<br>` +
      `(${esc(n.x)}, ${esc(n.y)}) · ${n.approved ? "approved" : "unreviewed"}` +
      `${n.by !== "model" ? " · by " + esc(n.by) : ""}${n.late ? " · late" : ""}`,
      { className: "nodelabel", direction: "top", offset: [0, -10] });
    if (n.label) {   // the printed label, as its own permanent fixed-size tooltip
      L.tooltip({ permanent: true, direction: "right", offset: [10, 0],
                  className: "nodelabel", interactive: false })
        .setLatLng(toLL(n.x, n.y)).setContent(esc(n.label)).addTo(netLayer);
    }
  }
  g.nodes.forEach((n) => seen.add(n.id));
  takePendingBlocker();                     // a blocker clicked before the graph was here

  const ok = g.nodes.filter((n) => n.approved).length;
  const holes = links ? g.nodes.filter((n) => links.nodes?.[n.id]?.status !== "ok").length : 0;
  const unplaced = g.nodes.length - placed.length;
  const cmp = runMeta.condition === "no_tools";
  $("stats").textContent =
    (cmp ? "comparison run without tools · engineer edits only, AI revision unavailable · " : "")
    + `${g.nodes.length} nodes · ${g.edges.length} edges · ${ok} approved`
    + (unplaced ? ` · ${unplaced} without a position on the drawing (not drawn)` : "")
    + (links ? ` · ${g.nodes.length - holes} linked, ${holes} without a number` : "")
    + (cmp && runMeta.parsed === false ? " · no network could be read from the reply" : "")
    + (cmp && runMeta.problems ? ` · ${runMeta.problems} problem(s) in parse_report.json` : "");
}

const redraw = () => drawGraph(lastGraph);

/* ── the edit panel ─────────────────────────────────────────── */
function openPanel(id) {
  const n = lastGraph.nodes.find((n) => n.id === id);
  if (!n) return;
  selectedId = id;
  $("p-id").textContent = n.id;
  $("p-state").textContent =
    `${n.approved ? "approved" : "unreviewed"} · by ${n.by}${n.edited ? " · edited" : ""}`;
  $("p-kind").value = n.kind;
  $("p-label").value = n.label || "";
  $("p-kv").value = n.voltage_kv ?? "";
  fillLinkPanel(n);
  $("panel").hidden = false;
  redraw();
}

function closePanel() {
  selectedId = null;
  $("panel").hidden = true;
  redraw();
}

async function savePanel() {
  const kv = $("p-kv").value;
  await send({ op: "update", id: selectedId, kind: $("p-kind").value,
               label: $("p-label").value, voltage_kv: kv === "" ? null : Number(kv) });
}

/* ── live stream ────────────────────────────────────────────── */
/* What the run is doing (nf/review/live.py): its state, and the box the harness last
   cropped, in drawing pixels -- the region replay.py outlines frame by frame. It is
   drawn on the map like the network, so it stays on the drawing through pan and zoom.
   Only the harness's own record of the crop arrives here, never the model's words. */
const STATE_TEXT = {
  starting: "⏳ starting — rendering the drawing",
  running: "⏳ running",
  unfinished: "⏳ unfinished — started elsewhere, or stopped without finishing",
  error: "⚠ ended without a validated network",
  none: "",
};

function showProgress(p) {
  cropLayer.clearLayers();
  if (p.crop) {
    const [x0, y0, x1, y1] = p.crop.box;
    L.rectangle(L.latLngBounds(toLL(x0, y1), toLL(x1, y0)), {
      color: CROP, weight: 3, fillColor: CROP, fillOpacity: 0.06, interactive: false,
      className: "croprect",
    }).addTo(cropLayer);
    L.tooltip({ permanent: true, direction: "top", className: "croptag", interactive: false })
      .setLatLng(toLL(x0, y0)).setContent(`step ${p.crop.step}`).addTo(cropLayer);
  }
  let text = p.state === "finished"     // a comparison run never submits: its stats say how it was read
    ? (noTools ? "" : p.submitted === false ? "⚠ finished without a validated network" : p.submitted ? "✅ finished" : "")
    : STATE_TEXT[p.state] ?? "";
  if (text && p.state !== "none") {
    if (p.step) text += ` · step ${p.step}`;
    if (p.crop && p.state !== "starting") text += ` · ${p.crops} crops, looking at `
      + `${p.crop.box[0]},${p.crop.box[1]} – ${p.crop.box[2]},${p.crop.box[3]} px`;
    if (p.state === "error" && p.returncode !== null) text += ` (exit ${p.returncode}) — see the log`;
  }
  $("progress").textContent = text;
  $("progress").className = p.state;
}

function follow(run) {
  if (eventSource) eventSource.close();
  eventSource = new EventSource(`/api/runs/${encodeURIComponent(run)}/events`);
  eventSource.onopen = () => setLive(true);
  eventSource.onerror = () => setLive(false);
  eventSource.onmessage = (ev) => {
    drawGraph(JSON.parse(ev.data));
    clearTimeout(blockTimer);                     // an edit, an undo, a revision applied or restored
    blockTimer = setTimeout(() => currentRun === run && loadBlockers(run), 300);
    if (currentRun) loadReview(currentRun);   // an edit unstamps the review
  };
  eventSource.addEventListener("progress", (ev) => {
    if (run !== currentRun) return;
    const p = JSON.parse(ev.data);
    showProgress(p);
    revisionProgress(run, p);
  });
}

/* ── modes & keys ───────────────────────────────────────────── */
function setMode(m) {
  mode = m;
  connectFrom = null;
  document.querySelectorAll("#tools button[data-mode]").forEach(
    (b) => b.classList.toggle("on", b.dataset.mode === m));
  $("map").style.cursor = m === "place" ? "crosshair" : "";
  redraw();
}

/* ── run selection ──────────────────────────────────────────── */
/* A comparison run is drawn like any other, and the engineer may edit it by hand (the
   server keeps the model's output before the first edit). No model revises it, and it
   is not linked, submitted or computed: those controls are off (the server refuses
   those requests as well). */
function setNoTools(on) {
  noTools = on;
  document.querySelectorAll("#tools button, #tools select").forEach((b) => { b.disabled = revBusy; });
  const off = on || revBusy;                 // a revision owning the run locks the same controls
  for (const id of ["link-go", "submit-go", "compute-go", "revise-go"]) $(id).disabled = off;
  if (!off && review) paintReview();
}

async function showMeta(run) {
  let m = {};
  try { m = await (await fetch(`/api/runs/${encodeURIComponent(run)}/meta`)).json(); } catch { m = {}; }
  if (run !== currentRun) return;            // a late answer about a run no longer open
  runMeta = m;
  setNoTools(m.condition === "no_tools");
  redraw();                                  // the stats line says what kind of run it is
}

async function openRun(run) {
  currentRun = run;
  $("run").title = run;                     // the whole name, however the menu cuts it
  if (eventSource) { eventSource.close(); eventSource = null; setLive(false); }   // never another run's graph
  runMeta = {};
  revActive = null; revBusy = false; $("jobchip").hidden = true; $("revstate").hidden = true;
  blockSeq++; blockPending = null; setBlockers(null, false);     // never another run's blockers
  lastGraph = { nodes: [], edges: [] };     // never redraw the previous run on this one
  seen.clear();
  connectFrom = null;
  closePanel();
  closeReport();                            // never another run's report
  netLayer.clearLayers();
  cropLayer.clearLayers();
  $("progress").textContent = "";
  redraw();                    // a run with no element yet still says so
  history.replaceState(null, "", "#" + encodeURIComponent(run));
  setLinks(null);
  curveData = null; pairData = null; fitData = null; pairPick = null; pairView = null; pairIndex = null; resultView = "curve";
  fitSeq++;
  resultKey = null; resultState = "open"; curveSeq++; pairSeq++; drawCurve();   // a new run starts afresh
  await showMeta(run);
  if (run !== currentRun) return;           // another run was opened meanwhile
  await showImage(run);
  if (run !== currentRun) return;
  follow(run);                 // the first SSE message carries the current graph
  loadLinks(run);              // whatever the last Link produced, if it ever ran
  loadRevisions(run);          // the last revision's outcome; reading it never starts one
  loadReview(run);
  loadCurve(run);              // and whatever the last sweep produced
}

/* ── the run's report ───────────────────────────────────────────
   REPORT.md as the run's extraction left it: the model's own account, handed over with
   its network. Reading it changes nothing and sends nothing; it is shown as plain text,
   never as markup. It belongs to the initial extraction -- a revision keeps its report
   in its own folder -- so the dialog says so, and says when the model was revised since.
   Opening another run closes it, and an answer for an earlier request is dropped. */
let reportSeq = 0;             // the newest request (older answers are dropped)

function closeReport() {
  reportSeq++;
  if ($("report").open) $("report").close();
  $("rep-what").textContent = "";
  $("rep-none").textContent = "";
  $("rep-text").textContent = "";
  $("rep-text").hidden = true;
}

async function openReport() {
  const run = currentRun;
  if (!run) return;
  closeReport();
  const mine = reportSeq;
  $("rep-none").textContent = "reading the report…";
  $("report").showModal();
  let r = null, d = {};
  try {
    r = await fetch(`/api/runs/${encodeURIComponent(run)}/report`);
    d = await r.json().catch(() => ({}));
  } catch { r = null; }
  if (mine !== reportSeq || run !== currentRun || !$("report").open) return;   // closed, or overtaken
  if (!r || !r.ok) {
    $("rep-none").textContent = r && r.status === 404 && d.detail === "Not Found"
      ? "this server does not serve reports yet: it has to be restarted with the current code"
      : `the report could not be read (${d.detail || (r ? `HTTP ${r.status}` : "no answer from the server")})`;
    return;
  }
  const rec = d.run || {};
  if (!d.exists) {
    $("rep-none").textContent = rec.condition === "empty"
      ? "No report: this run was drawn by hand (empty graph), so no model wrote one."
      : "No report: this run's extraction has not handed a network over with one — it may "
        + "still be running, or it stopped, failed or predates reports.";
    return;
  }
  const by = [rec.provider, rec.model].filter(Boolean).join(" ");
  const n = d.revisions_applied || 0;
  $("rep-what").textContent = `Written by the model${by ? ` (${by})` : ""} with the network it handed `
    + `over in this run's initial extraction${rec.condition === "no_tools" ? " (without tools: the report in its reply)" : ""}. `
    + "It describes that extraction only, not the engineer's later edits."
    + (n ? ` Since then ${n} AI revision(s) have been applied to this network; this is not `
         + "their report — each revision keeps its own in its folder." : "");
  if (d.empty) {
    $("rep-none").textContent = "The report is empty: the model handed the network over without writing anything in it.";
    return;
  }
  $("rep-none").textContent = "";
  $("rep-text").textContent = d.text;      // the model's words, as characters: no markup
  $("rep-text").hidden = false;
}

/* ── asking the model to revise the current network ─────────────
   Send is the only thing that starts a revision, and it is a paid run: the dialog says
   so, names the model, and the button is disabled the moment it is pressed. Opening the
   dialog, reloading the page or reading the revision state never starts one. While a
   revision owns the run the server refuses every change to it; the page locks the same
   controls and shows the revision's working network and tools live (the event stream
   switches to it), then its outcome and the actual changes. The review is withdrawn by
   an applied revision, so Compute waits for the engineer's Submit. */
const REV_BUSY_MSG = "a revision by the model owns this run — wait for it, or stop it";
let revBusy = false;           // a revision owns the open run
let revActive = null;          // its id
let revOrigin = null;          // the provider and model the run was extracted with
let revKnown = null;           // the revision ids last read for the open run

function setRevBusy(on) {
  revBusy = on;
  setNoTools(noTools);
  if (on) setMode("select");
}

function revSummary(m) {
  const d = m.diff;
  if (!d) return "";
  const n = d.added_nodes.length + d.removed_nodes.length + Object.keys(d.changed_nodes).length
    + d.added_edges.length + d.removed_edges.length;
  if (!n) return "no change to the network";
  const part = (k, sign, what) => (k ? `${sign}${k} ${what}` : "");
  return [part(d.added_nodes.length, "+", "element(s)"), part(d.removed_nodes.length, "−", "element(s)"),
          part(Object.keys(d.changed_nodes).length, "", "changed"),
          part(d.added_edges.length, "+", "connection(s)"), part(d.removed_edges.length, "−", "connection(s)")]
    .filter(Boolean).join(", ");
}

function paintRevision(d) {
  revKnown = d.revisions.map((m) => m.id);
  const last = d.revisions[d.revisions.length - 1];
  revOrigin = d.origin || null;
  $("rev-restore").hidden = true;
  if (d.active) {
    $("revstate").hidden = false;
    $("rev-text").textContent = `✎ revision ${d.active.id} running — the run is locked until it ends`;
    return;
  }
  if (!last) { $("revstate").hidden = true; return; }
  $("revstate").hidden = false;
  const id = last.id.split("-")[0];
  const text = {
    applied: `✎ revision ${id} applied: ${revSummary(last)} — review it and Submit again before Compute`,
    not_applied: `✎ revision ${id} not applied (${last.reason}); ${last.kept}`,
    restored: `✎ revision ${id} restored: the pre-revision model is back — Submit it again before Compute`,
    running: `✎ revision ${id} was interrupted (the server restarted); nothing was applied`,
  }[last.status] || `✎ revision ${id}: ${last.status}`;
  $("rev-text").textContent = text;
  $("rev-text").title = `request: ${last.request}\nmodel: ${last.provider} ${last.model}`;
  if (last.status === "applied") {
    $("rev-restore").hidden = false;
    $("rev-restore").dataset.id = last.id;
  }
}

async function loadRevisions(run) {
  let d;
  try {
    const r = await fetch(`/api/runs/${encodeURIComponent(run)}/revisions`);
    d = r.ok ? await r.json() : null;
  } catch { d = null; }
  if (run !== currentRun) return;
  if (!d) { $("revstate").hidden = true; revOrigin = null; return; }   // an older server
  paintRevision(d);
}

/* the event stream says when a revision owns the run, and when it lets go */
function revisionProgress(run, p) {
  const id = p.revision && p.revision.active ? p.revision.id : null;
  if (id === revActive) return;
  const ended = revActive && !id;
  revActive = id;
  setRevBusy(!!id);
  $("jobchip").hidden = !id;
  if (id) $("job-text").textContent = `✎ revising (${id.split("-")[0]})`;
  loadRevisions(run);
  if (ended) {
    loadReview(run);
    loadLinks(run);
    say("the revision ended — see the line above for what it changed");
  }
}

function setupRevise() {
  const dlg = $("revise");
  const ps = $("v-provider");
  const cost = () => {
    const p = ps.value, m = chosenModel("v") || providers[p]?.default_model || "";
    $("v-cost").textContent = `Send starts ONE paid run of ${p} ${m} on this drawing`
      + (providers[p]?.cost_note ? ` (${providers[p].cost_note})` : "")
      + ". Nothing is sent before you press Send, and nothing is retried.";
  };
  $("revise-go").onclick = async () => {
    if (noTools || revBusy || !currentRun) return;
    providers = await (await fetch("/api/providers")).json();
    ps.innerHTML = Object.keys(providers)
      .map((p) => `<option value="${esc(p)}">${esc(p)} — ${esc(providers[p].default_model)}</option>`).join("");
    const o = revOrigin;                      // the run's own provider and model, when it has one
    if (o && providers[o.provider]) {
      ps.value = o.provider;
      if (o.model && modelPick[o.provider] === undefined && o.model !== providers[o.provider].default_model) {
        modelPick[o.provider] = o.model;
      }
    }
    ps.onchange = () => { loadModels(ps.value, false, "v").then(cost); cost(); };
    loadModels(ps.value, false, "v").then(cost);
    $("v-request").value = "";
    $("v-send").disabled = false;              // opening the dialog afresh is the deliberate act
    $("v-check").hidden = !unsure[currentRun];
    $("v-status").textContent = unsure[currentRun]
      ? "an earlier Send's outcome is still unknown — press Check status, or look at the run's "
        + "revision line, before sending again: a second Send is a second paid run" : "";
    cost();
    dlg.showModal();
  };
  $("v-cancel").onclick = () => dlg.close();
  $("v-model-pick").onchange = () => {
    modelPick[ps.value] = $("v-model-pick").value;
    showModelRows("v"); showModelHelp("v"); cost();
    if ($("v-model-pick").value === CUSTOM) $("v-model").focus();
  };
  $("v-model").oninput = () => { modelTyped[ps.value] = $("v-model").value; cost(); };
  $("v-models-refresh").onclick = () => loadModels(ps.value, true, "v");
  $("revise-form").onsubmit = async (ev) => {
    ev.preventDefault();
    if ($("v-send").disabled) return;
    const model = chosenModel("v");
    if ($("v-model-pick").value === CUSTOM && !model) { say("type the model ID, or pick one"); return; }
    if (!$("v-request").value.trim()) { say("write what the model should change"); return; }
    $("v-send").disabled = true;               // one press, one run
    $("v-status").textContent = "";
    const run = currentRun, before = new Set(revKnown || []);
    let r = null, out = {};
    try {
      r = await fetch(`/api/runs/${encodeURIComponent(run)}/revise`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ request: $("v-request").value, provider: ps.value, model,
                               max_steps: $("v-steps").value ? +$("v-steps").value : null }) });
      out = await r.json().catch(() => ({}));
    } catch { r = null; }
    if (r && r.ok) {
      dlg.close();
      say(`revision ${out.id.split("-")[0]} started with ${out.provider} ${out.model}`);
      setRevBusy(true);
      loadRevisions(run);
      return;
    }
    if (r && r.status < 500) {                 // the server answered, and refused: nothing started
      say(out.detail || `HTTP ${r.status}`);
      $("v-status").textContent = out.detail || `refused (HTTP ${r.status})`;
      $("v-send").disabled = false;
      return;
    }
    /* No answer, or a server error: the request may or may not have started a (paid)
       revision -- and it may still be on its way, so a record without it proves nothing.
       Never send it again on our own; read the record, and say only what it shows. */
    unsure[run] = before;
    $("v-check").hidden = false;
    await checkSent(run);
  };
  $("v-check").onclick = () => checkSent(currentRun);
  setupRestore();
}

/* An earlier Send of this run whose answer was lost: the revision ids known before it. */
const unsure = {};

/* Read-only: look for the revision a Send with a lost answer may have started. Finding one
   settles it; not finding one does not (the request may still arrive), so Send stays
   disabled -- only opening the dialog afresh, a deliberate act, offers it again. */
async function checkSent(run) {
  const before = unsure[run];
  if (!before) return;
  $("v-status").textContent = "outcome unknown — checking the run's revision record (nothing is sent)…";
  let d = null;
  try {
    const g = await fetch(`/api/runs/${encodeURIComponent(run)}/revisions`);
    d = g.ok ? await g.json() : null;
  } catch { d = null; }
  if (run !== currentRun) return;
  if (!d) {
    $("v-status").textContent = "outcome unknown — the server cannot be reached to check whether a "
      + "revision started. Do not send again; press Check status, or reload the page later.";
    return;
  }
  paintRevision(d);
  const fresh = d.revisions.filter((m) => !before.has(m.id));
  if (d.active || fresh.length) {
    const m = d.active || fresh[fresh.length - 1];
    delete unsure[run];
    $("v-check").hidden = true;
    $("revise").close();
    say(`the revision did start (${m.id.split("-")[0]}) — its answer was lost, not the run`);
    if (d.active) setRevBusy(true);
    return;
  }
  $("v-status").textContent = "no revision recorded yet — the outcome remains unknown: the request "
    + "may still be on its way. Do not send again; press Check status to read the record again.";
}

function setupRestore() {
  $("rev-restore").onclick = async () => {
    const id = $("rev-restore").dataset.id;
    if (!id || revBusy) return;
    if (!confirm(`Restore the model as it was before revision ${id.split("-")[0]}?\n\nThe revised `
                 + "version stays in the revision's folder. The review stays withdrawn: Submit "
                 + "the restored model before Compute.")) return;
    const r = await fetch(`/api/runs/${encodeURIComponent(currentRun)}/revision/restore`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ revision: id, confirm: true }) });
    const out = await r.json().catch(() => ({}));
    say(r.ok ? "the pre-revision model is restored — Submit it again before Compute"
             : out.detail || `HTTP ${r.status}`);
    loadRevisions(currentRun); loadReview(currentRun); loadLinks(currentRun);
  };
}

/* ── launching a run ────────────────────────────────────────── */
let providers = {};
let jobTimer = null;

/* The model menu: every model the provider's account lists on the server
   (nf/extract/models.py), grouped by what is known of whether this harness runs it:
   compatible only with a submitted run here, incompatible only where the provider's
   list says so (those are shown disabled, with the reason), unknown otherwise. Any ID
   can still be typed by hand. The choice is kept per provider while switching, and a list that arrives after
   the provider was switched again, or after a newer request, is dropped. */
const CUSTOM = "__custom__";
const STATUS_GROUP = { compatible: "compatible — a submitted run here",
                       unknown: "unknown — not run with this harness here",
                       incompatible: "incompatible — the provider's list says so" };
let launcherProvider = null;   // the provider last picked in the dialog
const modelPick = {};          // provider -> the menu value chosen ("" = default)
const modelTyped = {};         // provider -> the custom ID typed
const modelSeq = {};       // menu prefix -> the latest list request (older answers are dropped)

/* p: whose menu -- "l" the launcher's, "v" the revision dialog's; the choice per provider
   is shared, so a model picked in one is the one shown in the other. */
function fillModels(provider, list, p = "l") {
  const sel = $(`${p}-model-pick`);
  const def = providers[provider]?.default_model ?? "";
  const ms = list?.models ?? [];
  let html = `<option value="">(default) ${esc(def)}</option>`;
  for (const st of ["compatible", "unknown", "incompatible"]) {
    const group = ms.filter((m) => m.status === st);
    if (!group.length) continue;
    html += `<optgroup label="${esc(STATUS_GROUP[st])} (${group.length})">`
      + group.map((m) => `<option value="${esc(m.id)}" title="${esc(m.reason)}"`
        + `${st === "incompatible" ? " disabled" : ""}>${esc(m.id)}`
        + `${m.name && m.name !== m.id ? ` — ${esc(m.name)}` : ""}${m.default ? " ★" : ""}`
        + `${m.hint ? ` · name suggests ${esc(m.hint)}?` : ""}</option>`).join("")
      + "</optgroup>";
  }
  let want = modelPick[provider] ?? "";
  const usable = new Set(ms.filter((m) => m.status !== "incompatible").map((m) => m.id));
  if (want && want !== CUSTOM && !usable.has(want)) {
    if (list?.ok) {            // listed afresh and it is not (or no longer) usable: keep it, typed
      modelTyped[provider] = want; modelPick[provider] = want = CUSTOM;
    } else {                   // no list yet, or none to be had: keep it as it was chosen
      html += `<option value="${esc(want)}">${esc(want)}</option>`;
    }
  }
  html += `<option value="${CUSTOM}">custom ID…</option>`;
  sel.innerHTML = html;
  sel.value = want;
  $(`${p}-model`).value = modelTyped[provider] ?? "";
  showModelRows(p);
  const note = $(`${p}-models-note`);
  note.className = "models-note" + (list && list.ok && !list.stale ? "" : " bad");
  if (!list) {
    note.textContent = "listing models…";
  } else if (!list.ok) {
    note.textContent = `${list.error || "the model list is unavailable"} — the default or a typed ID still work`;
  } else {
    const n = (st) => ms.filter((m) => m.status === st).length;
    note.textContent = `${ms.length} models listed (${n("compatible")} compatible, ${n("unknown")} unknown, `
      + `${n("incompatible")} incompatible) · ${list.fetched_at}${list.cached ? " (cached)" : ""}`
      + (list.stale ? ` · showing the last list: ${list.error}` : "");
  }
  showModelHelp(p);
}

function showModelHelp(p = "l") {
  const sel = $(`${p}-model-pick`);
  sel.title = sel.selectedOptions[0]?.title || "";
}

function showModelRows(p = "l") {
  const on = (p !== "l" || $("l-condition").value !== "empty") && $(`${p}-model-pick`).value === CUSTOM;
  $(`${p}-custom-row`).style.display = on ? "" : "none";
}

async function loadModels(provider, refresh = false, p = "l") {
  const mine = modelSeq[p] = (modelSeq[p] || 0) + 1;
  fillModels(provider, null, p);
  let list;
  try {
    const r = await fetch(`/api/providers/${encodeURIComponent(provider)}/models${refresh ? "?refresh=true" : ""}`);
    list = r.ok ? await r.json()
      : { ok: false, error: r.status === 404 ? "this server does not list models" : `HTTP ${r.status}` };
  } catch {
    list = { ok: false, error: "the model list could not be reached" };
  }
  if (mine !== modelSeq[p] || $(`${p}-provider`).value !== provider) return;   // stale
  fillModels(provider, list, p);
}

function chosenModel(p = "l") {
  const v = $(`${p}-model-pick`).value;
  return v === CUSTOM ? $(`${p}-model`).value.trim() : v;
}

function watchJob(run) {
  clearInterval(jobTimer);
  $("jobchip").hidden = true;
  jobTimer = setInterval(async () => {
    if (run !== currentRun) return;
    const j = await (await fetch(`/api/runs/${encodeURIComponent(run)}/job`)).json();
    if (!j.known) { clearInterval(jobTimer); return; }
    if (j.running) {
      $("jobchip").hidden = false;
      $("job-text").textContent =
        `⏳ ${j.provider} ${j.model} · ${Math.floor(j.seconds / 60)}m${j.seconds % 60}s`;
    } else {
      clearInterval(jobTimer);
      $("jobchip").hidden = true;
      say(j.returncode === 0 ? "✅ run finished" : `⚠ run ended (exit ${j.returncode}) — see the log`);
      if (noTools) showMeta(run);            // how a comparison run's reply was read is known only now
    }
  }, 2000);
}

/* The menu lists every run, by its title in runs/_display.json if it has one (GET
   /api/runs/display). Display only: an option's value is always the run ID, so the URL,
   every request and a link name the run itself, and a run the file does not know is listed
   by its ID. A run no longer in use is moved out of runs/, not hidden here. */
let runDisplay = {};

async function loadDisplay() {
  try {
    const r = await fetch("/api/runs/display");
    const d = r.ok ? await r.json() : null;
    return d && d.runs && typeof d.runs === "object" ? d.runs : null;
  } catch { return null; }
}

function shownAs(run) {
  const d = Object.prototype.hasOwnProperty.call(runDisplay, run) ? runDisplay[run] || {} : {};
  return typeof d.title === "string" && d.title ? d.title : run;
}

async function refreshRuns(picked) {
  const runs = await (await fetch("/api/runs")).json();
  runDisplay = (await loadDisplay()) ?? runDisplay;   // a failed read keeps the last good one
  const sel = $("run");
  const keep = picked || sel.value;
  const have = JSON.stringify([...sel.options].map((o) => [o.value, o.textContent]));
  if (JSON.stringify(runs.map((r) => [r, shownAs(r)])) !== have) {   // rebuild only on real change,
    sel.replaceChildren(...runs.map((r) => new Option(shownAs(r), r)));   // so an open dropdown is not yanked
    if (runs.includes(keep)) sel.value = keep;
  } else if (picked && runs.includes(picked)) {
    sel.value = picked;
  }
  return runs;
}

function setupLauncher() {
  const dlg = $("launch");
  const cond = $("l-condition");
  /* only the fields a condition uses. The labels are display:flex in app.css, which
     outranks the hidden attribute, so they are shown and hidden by style instead. */
  const show = (id, on) => { $(id).style.display = on ? "" : "none"; };
  const fit = () => {
    const c = cond.value;
    for (const id of ["l-provider-row", "l-scope-row", "l-model-row", "l-cost", "l-models-note"]) show(id, c !== "empty");
    show("l-steps-row", c === "tools");
    showModelRows();
  };
  cond.onchange = fit;
  $("new-run").onclick = async () => {
    providers = await (await fetch("/api/providers")).json();
    const ps = $("l-provider");
    ps.innerHTML = Object.keys(providers)
      .map((p) => `<option value="${esc(p)}">${esc(p)} — ${esc(providers[p].default_model)}</option>`)
      .join("");
    if (providers[launcherProvider]) ps.value = launcherProvider;
    const note = () => { $("l-cost").textContent = providers[ps.value].cost_note; };
    ps.onchange = () => { launcherProvider = ps.value; note(); loadModels(ps.value); };
    note();
    loadModels(ps.value);
    $("l-scope").value = "";               // typed afresh for every run, never carried over
    fit();
    dlg.showModal();
  };
  $("l-cancel").onclick = () => dlg.close();
  $("l-model-pick").onchange = () => {
    modelPick[$("l-provider").value] = $("l-model-pick").value;
    showModelRows(); showModelHelp();
    if ($("l-model-pick").value === CUSTOM) $("l-model").focus();
  };
  $("l-model").oninput = () => { modelTyped[$("l-provider").value] = $("l-model").value; };
  $("l-models-refresh").onclick = () => loadModels($("l-provider").value, true);
  $("l-file").onchange = () => {          // suggest a run name from the file name
    const f = $("l-file").files[0];
    if (f && !$("l-name").value) {
      $("l-name").value = f.name.replace(/\.[^.]+$/, "").replace(/[^A-Za-z0-9_\-]/g, "_");
    }
  };
  $("launch-form").onsubmit = async (ev) => {
    ev.preventDefault();
    const model = chosenModel();
    if (cond.value !== "empty" && $("l-model-pick").value === CUSTOM && !model) {
      say("type the model ID, or pick one from the list"); $("l-model").focus(); return;
    }
    const fd = new FormData();
    fd.append("image", $("l-file").files[0]);
    fd.append("name", $("l-name").value);
    fd.append("provider", $("l-provider").value);
    fd.append("model", cond.value === "empty" ? "" : model);
    fd.append("max_steps", $("l-steps").value || "0");
    fd.append("condition", cond.value);
    fd.append("scope", $("l-scope").value);
    const r = await fetch("/api/launch", { method: "POST", body: fd });
    const out = await r.json().catch(() => ({}));
    if (!r.ok) { say(out.detail || `HTTP ${r.status}`); return; }
    dlg.close();
    const name = out.name;
    if (out.condition === "empty") {        // ready at once: nothing runs
      await refreshRuns(name);
      openRun(name);
      say(`empty graph ${name} ready — every action is logged`);
      return;
    }
    say(`run ${name} started with ${out.model || model || "the default model"} — waiting for the first render…`);
    const opened = setInterval(async () => {   // the run dir appears once prepare() ran
      const runs = await refreshRuns(name);
      if (runs.includes(name)) {
        clearInterval(opened);
        openRun(name);
        watchJob(name);
      }
    }, 1500);
  };
}

/* ── the review stage ───────────────────────────────────────────
   The drawing says WHERE the equipment is; the tables say what each piece of it is
   likely to do. This section shows the join between them and lets the expert overrule
   it. Nothing here computes a probability for the analysis -- the curves drawn are the
   locked fits being LOOKED AT, which is the whole point of a review stage. */
let links = null;              // links.json of the open run, or null if never linked
let tablesData = null;         // /api/tables, fetched once
let classByKey = {};
let rowSel = { key: null, scenario: null };   // the table row under inspection

const sameV = (a, b) => (a === null || a === undefined || b === null || b === undefined)
  ? (a ?? null) === (b ?? null) : Math.abs(a - b) < 1e-9;

function fmt(v, d = 4) {
  if (v === null || v === undefined) return "—";
  let s = Number(v).toPrecision(d);
  if (s.includes("e")) return s;
  if (s.includes(".")) s = s.replace(/0+$/, "").replace(/\.$/, "");
  return s;
}

const CURVE_COLS = ["#7cd39a", "#79c4ea", "#f0b95e", "#b3a8f0"];

/* One plot per intensity measure, never one plot for all four scenarios: s2 is measured
   in inches of ice and s3-s5 in mph, so putting them on one axis would draw a
   comparison that does not exist. The points are the server's (Tables.plot, with the
   fragility_model the sweep itself evaluates); the page only draws them. */
function curveSVG(grp) {
  if (!grp.curves.length) return "";
  const W = 372, H = 152, L = 36, B = 26, T = 8, R = 8;
  const xs = grp.x, xmin = xs[0], xmax = xs[xs.length - 1];
  const px = (x) => L + ((x - xmin) / (xmax - xmin)) * (W - L - R);
  const py = (p) => H - B - p * (H - B - T);
  let g = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}">`;
  for (const p of [0, 0.5, 1]) {
    g += `<line x1="${L}" y1="${py(p)}" x2="${W - R}" y2="${py(p)}" `
      + `stroke="#34405a" stroke-width="1"/>`
      + `<text x="${L - 5}" y="${py(p) + 3.5}" fill="#7f8fa3" font-size="9" `
      + `text-anchor="end">${p}</text>`;
  }
  for (const f of [0, 0.5, 1]) {
    const x = xmin + f * (xmax - xmin);
    g += `<text x="${px(x)}" y="${H - B + 12}" fill="#7f8fa3" font-size="9" `
      + `text-anchor="middle">${fmt(x, 3)}</text>`;
  }
  g += `<text x="${W - R}" y="${H - 2}" fill="#9ab" font-size="10" `
    + `text-anchor="end">${esc(grp.im)}</text>`;
  grp.curves.forEach((c, i) => {
    const pts = xs.map((x, k) => `${px(x).toFixed(1)},${py(c.p[k]).toFixed(1)}`);
    const col = CURVE_COLS[i % CURVE_COLS.length];
    g += `<polyline points="${pts.join(" ")}" fill="none" stroke="${col}" stroke-width="2"/>`;
    g += `<text x="${L + 4}" y="${T + 10 + i * 12}" fill="${col}" font-size="10">`
      + `${esc(c.scenario)} · lam ${fmt(c.lam, 5)} · β ${fmt(c.beta, 3)}</text>`;
  });
  return g + "</svg>";
}

let rowTicket = 0;   // the row asked for last: an answer for an earlier click is dropped

async function showRow() {
  const box = $("t-curve");
  const k = classByKey[rowSel.key];
  if (!k) { box.innerHTML = ""; return; }
  const ticket = ++rowTicket;
  const chosen = rowSel.scenario
    ? k.curves.filter((c) => c.scenario === rowSel.scenario) : k.curves;
  let html = `<div class="cap"><b>${esc(k.key)}</b>`
    + `${rowSel.scenario ? " · " + esc(rowSel.scenario) : ""}`
    + `${k.band ? " · " + esc(k.band) : ""}</div>`;
  if (chosen.length) {
    const q = rowSel.scenario ? `?scenario=${encodeURIComponent(rowSel.scenario)}` : "";
    let groups = [];
    try {
      groups = await (await fetch(`/api/tables/${encodeURIComponent(k.key)}/plot${q}`)).json();
    } catch { groups = []; }
    if (ticket !== rowTicket) return;
    for (const grp of groups) {
      const svg = curveSVG(grp);
      html += svg || `<div class="cap">${esc(grp.im)}: ${grp.scenarios.map(esc).join(", ")}`
        + ` — degenerate fit, the data are flat, so P = 0 (ice does not break a busbar)</div>`;
      if (svg && grp.condition) html += `<div class="cap">${esc(grp.condition)}</div>`;
    }
  } else if (k.model === "scalar") {
    html += `<div class="facts"><b>q = ${fmt(k.q, 3)}</b>`
      + `${k.lambda_per_year ? ` · λ = ${fmt(k.lambda_per_year, 3)}/yr · MTTR = ${fmt(k.mttr_hours, 4)} h` : ""}`
      + `<br>${esc(k.source)}</div>`;
  } else {
    html += `<div class="facts">no failure model — ${esc(k.note || "no data")}</div>`;
  }
  if (k.note && chosen.length) html += `<div class="cap">${esc(k.note)}</div>`;
  box.innerHTML = html;
}

function nodeCounts() {
  const c = {};
  for (const nid in (links?.nodes || {})) {
    const key = links.nodes[nid].class_key;
    if (key) c[key] = (c[key] || 0) + 1;
  }
  return c;
}

function renderTables() {
  if (!tablesData) return;
  const counts = nodeCounts();
  $("t-case").textContent = tablesData.case;

  const fun = tablesData.classes.map((k) => {
    const what = k.model === "scalar" ? `q = ${fmt(k.q, 3)}`
      : k.model === "curve" ? `curve · ${esc(k.curve_dir)}`
      : !k.failable ? "not a failable element" : "no data";
    const n = counts[k.key];
    const on = rowSel.key === k.key && !rowSel.scenario ? " on" : "";
    return `<div class="trow${on}" data-key="${esc(k.key)}">`
      + `<span class="k">${esc(k.key)}</span>`
      + `<span class="b">${esc(k.band || (k.voltage_kv === null ? "any voltage" : "—"))}</span>`
      + `<span class="${k.has_value ? "" : "note"}">${what}</span>`
      + `<span class="n">${n ? "×" + n : ""}</span></div>`;
  }).join("");
  $("t-func").innerHTML = fun;

  const rows = [];
  for (const k of tablesData.classes) {
    for (const c of k.curves) {
      const on = rowSel.key === k.key && rowSel.scenario === c.scenario ? " on" : "";
      const num = c.lam ? `lam ${fmt(c.lam, 5)} · β ${fmt(c.beta, 3)}`
        : `<span class="note">${esc(c.fit_status)}</span>`;
      rows.push(`<div class="trow${on}" data-key="${esc(k.key)}" data-scenario="${esc(c.scenario)}">`
        + `<span class="k">${esc(k.key)} · ${esc(c.scenario)}</span>`
        + `<span class="b">${esc(c.im)}</span><span>${num}</span>`
        + `<span class="n">${esc(c.condition)}</span></div>`);
    }
  }
  $("t-struct").innerHTML = rows.join("");

  document.querySelectorAll("#tables .trow").forEach((el) => {
    el.onclick = () => {
      rowSel = { key: el.dataset.key, scenario: el.dataset.scenario || null };
      renderTables();
      showRow();
      redraw();                        // light up the elements carrying this row
    };
  });
  showRow();
}

function linkClass(id) {
  const rec = links?.nodes?.[id];
  if (!rec) return links ? " hole" : "";           // linked run, unlinked element
  let c = rec.status === "ok" ? "" : " hole";
  if (rowSel.key && rec.class_key === rowSel.key) c += " classhit";
  return c;
}

function comboOf(n) {
  return (links?.combinations || []).find(
    (c) => c.kind === n.kind && sameV(c.voltage_kv, n.voltage_kv));
}

function chip(el, text, cls) {
  el.textContent = text || "";
  el.className = "chip" + (cls ? " " + cls : "");
}

function fillLinkPanel(n) {
  const box = $("p-link");
  if (!links) { box.hidden = true; return; }
  box.hidden = false;
  const rec = links.nodes?.[n.id];
  const combo = comboOf(n);
  if (!combo) {
    $("p-class").textContent = "—";
    chip($("p-status"), "not in this linking", "unlinked");
    $("p-verdict").textContent = "";
    $("p-reason").textContent =
      "this element's (kind, voltage) was not in the graph when Link last ran — press 🔗 Link again";
    $("p-setclass").disabled = $("p-revert").disabled = true;
    return;
  }
  $("p-setclass").disabled = $("p-revert").disabled = false;
  const key = combo.class_key;
  $("p-class").textContent = key || "(blank)";
  chip($("p-status"), rec?.status || "unlinked", rec?.status || "unlinked");
  const v = combo.check.verdict;
  $("p-verdict").innerHTML =
    `<span class="chip ${esc(v)}">${esc(v)}</span>`
    + (v === "differs" ? ` the table says <b>${esc(combo.check.table_says)}</b>` : "")
    + `<span class="chip ${combo.by === "expert" ? "expert" : ""}">${esc(combo.by)}</span>`
    + ` · ${esc(combo.n_nodes)} element(s)`;
  $("p-reason").innerHTML = esc(combo.reason)
    + (combo.lookup_said
      ? `<br>— the tables said <b>${esc(combo.lookup_said.class_key || "(blank)")}</b>: `
        + esc(combo.lookup_said.reason)
      : "");
  $("p-classpick").value = key || "";
  $("p-setclass").textContent = `Set all ${combo.n_nodes}`;
}

function setLinks(payload) {
  links = payload && payload.exists ? payload : null;
  if (currentRun) loadBlockers(currentRun);      // a Link or a row set or reverted changes them
  renderTables();
  if (currentRun) loadReview(currentRun);
  if (selectedId) {
    const n = lastGraph.nodes.find((m) => m.id === selectedId);
    if (n) fillLinkPanel(n);
  }
  redraw();
}

async function loadLinks(run) {
  try {
    setLinks(await (await fetch(`/api/runs/${encodeURIComponent(run)}/links`)).json());
  } catch { setLinks(null); }
}

async function loadTables() {
  tablesData = await (await fetch("/api/tables")).json();
  classByKey = Object.fromEntries(tablesData.classes.map((k) => [k.key, k]));
  $("p-classpick").innerHTML = `<option value="">(blank)</option>`
    + tablesData.classes.map((k) => `<option value="${esc(k.key)}">${esc(k.key)}</option>`).join("");
  renderTables();
}

async function runLink() {
  if (!currentRun) return;
  const btn = $("link-go");
  btn.classList.add("busy");
  btn.textContent = "🔗 linking…";
  say("looking up which row each element carries…");
  try {
    const r = await fetch(`/api/runs/${encodeURIComponent(currentRun)}/link`, { method: "POST" });
    const out = await r.json().catch(() => ({}));
    if (!r.ok) { say(out.detail || `HTTP ${r.status}`); return; }
    setLinks(out);
    const holes = Object.values(out.nodes).filter((x) => x.status !== "ok").length;
    const judged = out.combinations.filter((c) => c.check.verdict !== "agrees").length;
    say(`linked ${out.combinations.length} combinations`
      + `${holes ? ` · ${holes} element(s) carry no number` : ""}`
      + `${judged ? ` · ${judged} need a look` : ""}`);
  } finally {
    btn.classList.remove("busy");
    btn.textContent = "🔗 Link";
  }
}

async function sendClass(path, body) {
  const r = await fetch(`/api/runs/${encodeURIComponent(currentRun)}/links/${path}`,
    { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body) });
  const out = await r.json().catch(() => ({}));
  say(out.msg || out.detail || `HTTP ${r.status}`);
  if (out.ok && out.links) setLinks({ exists: true, ...out.links });
}

function reviewControls() {
  $("link-go").onclick = runLink;
  const t = $("tables-toggle");
  const toggle = (on) => {
    $("tables").hidden = !on;
    t.classList.toggle("on", on);
    document.body.classList.toggle("tables-open", on);
  };
  t.onclick = () => toggle($("tables").hidden);
  $("tables-close").onclick = () => toggle(false);
  $("p-setclass").onclick = () => {
    const n = lastGraph.nodes.find((m) => m.id === selectedId);
    if (!n) return;
    sendClass("set", { kind: n.kind, voltage_kv: n.voltage_kv ?? null,
                       class_key: $("p-classpick").value || null });
  };
  $("p-revert").onclick = () => {
    const n = lastGraph.nodes.find((m) => m.id === selectedId);
    if (!n) return;
    sendClass("revert", { kind: n.kind, voltage_kv: n.voltage_kv ?? null });
  };
}

/* ── terminal-connectivity fragility ────────────────────────── */
let review = { submitted: false, stale: false };
let curveData = null;
let pairData = null;           // /pairwise of the shown curve: the tensor, or {exists: false}
let resultView = "curve";      // curve | matrix
let pairIndex = null;          // the intensity shown in the matrix (kept across reloads)
let pairPick = null;           // [i, j] of the cell pinned by a click
let pairView = null;           // [i, j] of the pair whose curve is shown instead of the matrix
let fitData = null;            // /pairfit of the shown tensor, or {exists: false}
let fitSeq = 0;
let scenarios = {};

const SERIES_COLS = ["#7cd39a", "#79c4ea", "#f0b95e", "#b3a8f0", "#e88ab0", "#8ad8d0"];

/* The viewBox is the drawing's own coordinate system and the CSS stretches it to the
   panel, so these numbers set proportions and text size relative to the plot, not how
   big it ends up on screen. */
function plotSeries(xs, series, ymax, xlabel) {
  const W = 800, H = 400, L = 62, B = 40, T = 14, R = 16;
  const xmin = xs[0], xmax = xs[xs.length - 1];
  const px = (x) => L + ((x - xmin) / (xmax - xmin)) * (W - L - R);
  const py = (y) => H - B - (y / ymax) * (H - B - T);
  let g = `<svg viewBox="0 0 ${W} ${H}">`;
  for (const f of [0, 0.25, 0.5, 0.75, 1]) {
    const y = f * ymax;
    g += `<line x1="${L}" y1="${py(y)}" x2="${W - R}" y2="${py(y)}" stroke="#34405a"/>`
      + `<text x="${L - 8}" y="${py(y) + 5}" fill="#7f8fa3" font-size="14" `
      + `text-anchor="end">${fmt(y, 2)}</text>`;
  }
  for (const f of [0, 0.25, 0.5, 0.75, 1]) {
    const x = xmin + f * (xmax - xmin);
    g += `<line x1="${px(x)}" y1="${T}" x2="${px(x)}" y2="${H - B}" stroke="#2a3446"/>`
      + `<text x="${px(x)}" y="${H - B + 18}" fill="#7f8fa3" font-size="14" `
      + `text-anchor="middle">${fmt(x, 3)}</text>`;
  }
  g += `<text x="${W - R}" y="${H - 6}" fill="#9ab" font-size="15" `
    + `text-anchor="end">${esc(xlabel)}</text>`;
  series.forEach((se, i) => {
    const col = SERIES_COLS[i % SERIES_COLS.length];
    const pts = xs.map((x, k) => `${px(x).toFixed(1)},${py(se.ys[k]).toFixed(1)}`);
    g += `<polyline points="${pts.join(" ")}" fill="none" stroke="${col}" stroke-width="2.5"/>`;
    if (series.length <= 8) {
      g += `<text x="${L + 8}" y="${T + 16 + i * 17}" fill="${col}" font-size="14">${esc(se.label)}</text>`;
    }
  });
  return g + "</svg>";
}

/* ── the result panel's state ───────────────────────────────────
   open | min | closed, changed only by what the engineer does: Compute succeeding and
   the Results bar open it; – minimises it to the bar; ✕ closes it (the bar still
   reopens it); opening the blockers list minimises it. A refresh (the review, the
   linking, a scenario or towers switch) changes what it shows, never whether it shows.
   Its content is one result -- run, scenario, towers: the curve or matrix tab, the
   intensity and the pinned cell belong to it and come back with it; a different result
   starts afresh. Switching scenario or towers empties it at once, so an old scenario's
   numbers are never on screen under a new scenario's name. Reopening reads what is
   already loaded or saved; it never computes. */
let resultState = "open";      // open | min | closed
let resultKey = null;          // run|scenario|towers of the result shown
let curveSeq = 0;

function selectionKey(run) {
  return `${run}|${$("scenario").value}|${$("towers").value === "in"}`;
}

function adoptResult(key) {                 // a different result: its own tab and intensity
  if (key !== resultKey) { resultView = "curve"; pairIndex = null; pairPick = null; pairView = null; resultKey = key; }
}

function setResultState(st) {
  resultState = st;
  applyResultState();
}

function applyResultState() {
  const has = !!curveData;
  $("result").hidden = !(has && resultState === "open");
  const bar = $("results-bar");
  bar.hidden = !(has && resultState !== "open");
  if (!has) return;
  const d = curveData;
  const pairTxt = resultView === "matrix" && pairView && pairData && pairData.exists
    ? ` · ${pairName(pairData.terminals[pairView[0]])} — ${pairName(pairData.terminals[pairView[1]])}` : "";
  const at = resultView === "matrix" && pairData && pairData.exists && pairIndex !== null
    ? ` · matrix at ${fmt(pairData.grid[pairIndex], 6)} ${pairData.unit}` : resultView === "matrix" ? " · matrix" : " · curve";
  $("results-bar-text").textContent = `Results · ${d.scenario} · towers ${d.deadends === false ? "out" : "in"}${at}${pairTxt}`
    + (d.stale ? " · outdated" : "");
  bar.classList.toggle("stale", !!d.stale);
  bar.title = `reopen the saved result (${resultState === "min" ? "minimised" : "closed"}) — nothing is computed`;
}

function clearResult() {                    // the selection changed: nothing of the old one stays
  curveData = null; pairData = null; fitData = null;
  applyResultState();
}

function drawCurve() {
  const box = $("result");
  applyResultState();
  if (!curveData) return;
  $("r-view-curve").classList.toggle("on", resultView === "curve");
  $("r-view-matrix").classList.toggle("on", resultView === "matrix");
  $("r-curve-view").hidden = resultView !== "curve";
  $("r-matrix").hidden = resultView !== "matrix";
  drawMatrix();
  const d = curveData;
  box.classList.toggle("stale", !!d.stale);
  $("r-title").textContent = `P_sub — external-line disconnection · ${d.scenario} · ${d.condition}`
    + (d.deadends === false ? " · towers out" : "") + (d.stale ? " · outdated" : "");
  const series = [{ label: "loss of intact connectivity", ys: d.p_failure }];
  let ymax = 1;
  const top = Math.max(...d.p_failure);
  if (top < 0.2) ymax = Math.max(0.01, Math.ceil(top * 120) / 100);
  $("r-plot").innerHTML = plotSeries(d.grid, series, ymax, d.label);
  $("r-cap").textContent =
    (d.stale ? "⚠ swept before the latest change to the network or its linking — "
      + "submit and compute again. " : "")
    + `${d.n_mc.toLocaleString()} samples × ${d.grid.length} points · ${d.seconds}s`
    + ` · ${d.n_terminals} external lines · ${d.n_baseline_pairs} intact pairs`
    + (ymax < 1 ? ` · y axis to ${ymax}` : "");
}

/* ── what blocks Compute ─────────────────────────────────────────
   The elements the sweep needs, for the towers reading chosen, that have no component
   row -- so no failure probability -- with why (nf.compute.sweep.assessment: the same
   list Compute refuses with). Listed in a panel; ringed on the drawing in a layer of its
   own, outside the glyphs, so the class and review colours, the selection and the crop
   box are untouched and the rings stay on their elements through pan and zoom. Clicking
   one centres it and opens its panel, where its row is chosen. Reading the list changes
   nothing. Only the newest answer for the open run and reading is ever shown. */
const blockLayer = L.layerGroup().addTo(map);
let blockData = null;          // the last assessment shown, or null
let blockSeq = 0;              // the newest request (older answers are dropped)
let blockTimer = null;
let blockPick = null;          // the id clicked in the list

async function loadBlockers(run) {
  const mine = ++blockSeq;
  const towers = $("towers").value === "in";
  let d = null;
  try {
    const r = await fetch(`/api/runs/${encodeURIComponent(run)}/blockers?deadends=${towers}`);
    d = r.ok ? await r.json() : null;
  } catch { d = null; }
  if (mine !== blockSeq || run !== currentRun || towers !== ($("towers").value === "in")) return null;
  setBlockers(d, false);
  return d;
}

function setBlockers(d, open) {
  blockData = d;
  const btn = $("blockers-go");
  const shown = d && d.state !== "ready" && d.state !== "no_network";
  btn.hidden = !shown;
  if (!shown) { $("blockers").hidden = true; drawBlockRings(); return; }
  $("blockers-n").textContent = d.state === "blocked" ? `${d.count} to resolve`
    : d.state === "not_linked" ? "not linked" : "cannot compute";
  btn.title = d.state === "blocked"
    ? `${d.count} element(s) Compute needs have no component row (no failure probability), `
      + `towers ${d.deadends ? "in" : "out"} — click to list and locate them`
    : d.detail || "";
  const reading = `towers ${d.deadends ? "in" : "out"}`;
  $("b-title").textContent = d.state === "blocked" ? `Compute blockers · ${d.count} · ${reading}`
    : `Compute cannot run · ${reading}`;
  $("b-what").textContent = d.state === "blocked"
    ? "These elements are needed by Compute and have no usable component row, so they have no "
      + "failure probability. Click one to find it on the drawing and open its panel; a row set "
      + "there applies to every element of the same kind and voltage."
      + (d.deadends ? " With towers out, the external lines' boundary towers are not needed." : "")
    : d.state === "not_linked" ? "This run has not been linked yet: press Link first."
    : `The drawing gives the sweep nothing to evaluate: ${d.detail}`;
  const kv = (v) => (v === null || v === undefined ? "no kV" : `${v} kV`);
  $("b-list").innerHTML = (d.blockers || []).map((b) =>
    `<div class="b-row${b.id === blockPick ? " on" : ""}" role="listitem" data-id="${esc(b.id)}" title="${esc(b.reason)}">`
    + `<b>${esc(b.id)}</b> ${esc(b.label || "")} · ${esc(b.kind || "?")} · ${esc(kv(b.voltage_kv))}`
    + `<br><span class="why">${esc(b.reason)}</span>`
    + (b.class_key ? ` <span class="has">· row now: ${esc(b.class_key)}</span>` : "") + "</div>").join("");
  $("b-list").querySelectorAll(".b-row").forEach((el) => {
    el.onclick = () => {
      const b = (blockData.blockers || []).find((x) => x.id === el.dataset.id);
      if (!b) return;
      blockPick = b.id;
      $("b-list").querySelectorAll(".b-row").forEach((r) => r.classList.toggle("on", r === el));
      goToBlocker(b);
    };
  });
  if (open) openBlockers();
  drawBlockRings();
}

/* The list can arrive before the drawing and its network do (the image loads first, then
   the stream brings the graph). A click then is not dropped: it says so, and is carried
   out as soon as the element is drawn (drawGraph calls takePendingBlocker). */
let blockPending = null;       // the blocker clicked before its element was on the page

function goToBlocker(b) {
  if (!lastGraph.nodes.some((n) => n.id === b.id)) {
    blockPending = b;
    say(`the drawing is still loading — ${b.id} opens as soon as it is drawn`);
    return;
  }
  blockPending = null;
  if (typeof b.x === "number" && typeof b.y === "number") {
    map.setView(toLL(b.x, b.y), Math.max(map.getZoom(), 0.5), { animate: false });
  }
  openPanel(b.id);
}

function takePendingBlocker() {
  const b = blockPending;
  if (b && lastGraph.nodes.some((n) => n.id === b.id)) {
    blockPending = null;
    setTimeout(() => { if (currentRun && overlay) goToBlocker(b); }, 0);   // after this draw
  }
}

/* The list opens over the stage's top-left; the result panel, bottom-left and possibly
   tall, is closed while it is open so neither hides the other (Compute brings it back). */
function openBlockers() {
  $("blockers").hidden = false;
  if (resultState === "open") setResultState("min");   // the bar keeps it one click away
}

function drawBlockRings() {
  blockLayer.clearLayers();
  if (!blockData || !blockData.blockers || !$("b-show").checked) return;
  for (const b of blockData.blockers) {
    if (typeof b.x !== "number" || typeof b.y !== "number") continue;
    L.circleMarker(toLL(b.x, b.y), { radius: 18, color: "#ff5fa2", weight: 3, fill: false,
                                     interactive: false, className: "blockring" }).addTo(blockLayer);
  }
}

/* ── the pair matrix ─────────────────────────────────────────────
   P(a pair of external lines connected in the intact model is no longer connected | IM),
   one matrix per intensity (nf/compute/pairwise.py), from the same samples as the curve.
   Fixed 0..1 scale, one hue (the validated blue ramp, dark-surface order: near 0 dark,
   near 1 light). Not applicable -- the diagonal, pairs the intact model does not
   connect -- is hatched grey and says N/A, so it never reads as a probability. A curve
   with no matrix says so in words; nothing is drawn as if it were zeros. */
const PAIR_RAMP = ["#0d366b", "#104281", "#184f95", "#1c5cab", "#256abf", "#2a78d6", "#3987e5",
                   "#5598e7", "#6da7ec", "#86b6ef", "#9ec5f4", "#b7d3f6", "#cde2fb"];

function pairColour(p) {
  const t = Math.min(1, Math.max(0, p)) * (PAIR_RAMP.length - 1);
  const k = Math.min(PAIR_RAMP.length - 2, Math.floor(t)), f = t - k;
  const rgb = (h) => [1, 3, 5].map((o) => parseInt(h.slice(o, o + 2), 16));
  const [a, b] = [rgb(PAIR_RAMP[k]), rgb(PAIR_RAMP[k + 1])];
  return `rgb(${a.map((v, i) => Math.round(v + (b[i] - v) * f)).join(",")})`;
}

let pairSeq = 0;
async function loadPairwise(run) {
  const mine = ++pairSeq, key = selectionKey(run);
  let out;
  try {
    out = await (await fetch(`/api/runs/${encodeURIComponent(run)}/pairwise?scenario=${$("scenario").value}`
      + `&deadends=${$("towers").value === "in"}`)).json();
  } catch { out = { exists: false, unreachable: true }; }
  if (mine !== pairSeq || run !== currentRun || key !== selectionKey(run)) return;   // stale
  pairData = out;
  await loadPairfit(run, key);
}

/* The stored lognormal fits of the tensor (nf/compute/pairfit.py), read only, under the
   same identity guard: a fit is only ever shown for the run, scenario and towers whose
   tensor is on screen. */
async function loadPairfit(run, key) {
  const mine = ++fitSeq;
  let out;
  try {
    out = await (await fetch(`/api/runs/${encodeURIComponent(run)}/pairfit?scenario=${$("scenario").value}`
      + `&deadends=${$("towers").value === "in"}`)).json();
  } catch { out = { exists: false, unreachable: true }; }
  if (mine !== fitSeq || run !== currentRun || key !== selectionKey(run)) return;   // stale
  fitData = out;
}

const pairName = (t) => t.label || t.id;

function pairText(d, i, j, k) {
  const a = d.terminals[i], b = d.terminals[j], v = d.p_loss[k][i][j];
  const at = `at ${fmt(d.grid[k], 6)} ${d.unit}`;
  if (v !== null) return `${pairName(a)} — ${pairName(b)}: ${v.toFixed(6)} ${at}`;
  return `${pairName(a)} — ${pairName(b)}: N/A — `
    + (i === j ? "the same line" : "not connected in the intact model");
}

function drawMatrix() {
  if ($("r-matrix").hidden) return;
  const d = pairData;
  $("m-pair").hidden = true; $("m-plot").hidden = false; $("m-read").hidden = false;   // until a pair is shown
  $("m-title").textContent = "Connectivity loss probability";
  if (!d || !d.exists) {
    $("m-plot").innerHTML = `<div class="m-none">${d && d.unreachable ? "the matrix could not be read"
      : d && d.curve_exists ? "no pairwise matrix for this curve: it was swept before the matrix was kept"
        + " — Compute again to sweep both from the same samples"
      : "no pairwise matrix yet — Compute sweeps it with the curve"}</div>`;
    $("m-read").textContent = ""; $("m-cap").textContent = "";
    $("m-im").disabled = true; $("m-im-val").textContent = "";
    return;
  }
  const [G, n] = d.shape;
  const inPair = pairView && pairView[0] < n && pairView[1] < n;
  $("m-pair").hidden = !inPair;
  $("m-plot").hidden = !!inPair;
  $("m-read").hidden = !!inPair;
  if (pairIndex === null || pairIndex >= G) pairIndex = Math.floor((G - 1) / 2);
  $("m-im").disabled = false; $("m-im").max = G - 1; $("m-im").value = pairIndex;
  $("m-im-val").textContent = `${fmt(d.grid[pairIndex], 6)} ${d.unit} (${pairIndex + 1} of ${G})`;
  if (inPair) { drawPair(d, pairIndex); return; }
  const k = pairIndex;
  const cs = Math.max(10, Math.min(34, Math.floor(520 / n))), gap = cs >= 14 ? 2 : 1;
  const names = d.terminals.map((t) => pairName(t));
  const short = (s) => (s.length > 22 ? s.slice(0, 21) + "…" : s);
  const L = 8 + 6.5 * Math.min(22, Math.max(...names.map((s) => short(s).length))), T = L * 0.75;
  const W = L + n * cs + 70, H = T + n * cs + 10;
  let g = `<svg viewBox="0 0 ${W} ${H}" width="${W}" role="img" aria-label="Connectivity loss probability `
    + `at ${esc(fmt(d.grid[k], 6))} ${esc(d.unit)}"><defs><pattern id="na-hatch" width="6" height="6" `
    + `patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill="#262d3a"/>`
    + `<line x1="0" y1="0" x2="0" y2="6" stroke="#55627a" stroke-width="2"/></pattern>`
    + `<linearGradient id="pair-scale" x1="0" y1="1" x2="0" y2="0">`
    + PAIR_RAMP.map((c, i) => `<stop offset="${i / (PAIR_RAMP.length - 1)}" stop-color="${c}"/>`).join("")
    + `</linearGradient></defs>`;
  names.forEach((s, i) => {
    g += `<text x="${L - 6}" y="${T + i * cs + cs / 2 + 4}" fill="#9ab" font-size="11" text-anchor="end">`
      + `<title>${esc(s)}</title>${esc(short(s))}</text>`
      + `<text transform="translate(${L + i * cs + cs / 2 + 4},${T - 6}) rotate(-50)" fill="#9ab" `
      + `font-size="11"><title>${esc(s)}</title>${esc(short(s))}</text>`;
  });
  for (let i = 0; i < n; i++) {
    for (let j = 0; j < n; j++) {
      const v = d.p_loss[k][i][j];
      const pin = pairPick && pairPick[0] === i && pairPick[1] === j ? " on" : "";
      g += `<rect class="cell${pin}" data-i="${i}" data-j="${j}" x="${L + j * cs + gap / 2}" `
        + `y="${T + i * cs + gap / 2}" width="${cs - gap}" height="${cs - gap}" rx="2" `
        + `fill="${v === null ? "url(#na-hatch)" : pairColour(v)}"><title>${esc(pairText(d, i, j, k))}</title></rect>`;
    }
  }
  const lx = L + n * cs + 16, lh = Math.min(n * cs, 200);
  g += `<rect x="${lx}" y="${T}" width="12" height="${lh}" fill="url(#pair-scale)"/>`
    + [0, 0.5, 1].map((f) => `<text x="${lx + 16}" y="${T + lh - f * lh + 4}" fill="#9ab" font-size="11">${f}</text>`).join("")
    + `<rect x="${lx}" y="${T + lh + 10}" width="12" height="12" fill="url(#na-hatch)"/>`
    + `<text x="${lx + 16}" y="${T + lh + 20}" fill="#9ab" font-size="11">N/A</text>`;
  $("m-plot").innerHTML = g + "</svg>";
  const svg = $("m-plot").querySelector("svg");
  const at = (ev) => ev.target.closest && ev.target.closest("rect.cell");
  svg.onpointermove = (ev) => { const c = at(ev); if (c) $("m-read").textContent = pairText(d, +c.dataset.i, +c.dataset.j, k); };
  svg.onpointerleave = () => { $("m-read").textContent = pairPick ? pairText(d, pairPick[0], pairPick[1], k) : ""; };
  svg.onclick = (ev) => {                    // a pair: its curve; N/A: just pinned
    const c = at(ev);
    if (!c) return;
    pairPick = [+c.dataset.i, +c.dataset.j];
    if (d.p_loss[k][pairPick[0]][pairPick[1]] !== null) pairView = pairPick.slice();
    drawMatrix();
  };
  $("m-read").textContent = pairPick && pairPick[0] < n && pairPick[1] < n ? pairText(d, pairPick[0], pairPick[1], k) : "";
  const applicable = d.baseline_pair_mask.flat().filter(Boolean).length / 2;
  $("m-cap").textContent = (d.stale ? "⚠ swept before the latest change to the network or its linking — "
      + "submit and compute again. " : "")
    + (d.matches_curve ? "" : "⚠ this matrix and the curve shown are not from the same sweep. ")
    + `${d.n_mc.toLocaleString()} samples × ${G} points · seed ${d.seed} · ${n} external lines · `
    + `${applicable} applicable pairs · ${d.deadends ? "towers in" : "towers out"} · hover for the exact value, click to pin`;
}

/* ── one pair's curve ──────────────────────────────────────────
   The tensor's own Monte Carlo points for the pair (pairData.p_loss), and -- only when a
   stored fit is accepted and was made for exactly these numbers (matches_source) -- its
   lognormal line and function, with the selected intensity marked. Anything else says
   why in words; no curve is drawn for a fit that is not accepted. The line is the
   server's fitted values at the grid (pairfit.load): the page has no fragility formula
   of its own. */
const FIT_WHY = {
  insufficient_variation: "insufficient variation within the sampled IM range for this display (max − min below 0.05) — this does not say P_loss is independent of the hazard",
  degenerate: "every point has the same value — there is nothing to fit",
  failed: "the least-squares solver did not converge",
  sharp_transition: "the fitted β is below 0.005: a transition sharper than this display accepts (a conservative flag)",
  poor: "one lognormal does not follow these points (error above the display limit)",
  invalid: "the points hold values that cannot be fitted",
};

function drawPair(d, k) {
  const [i, j] = pairView, a = d.terminals[i], b = d.terminals[j];
  const xs = d.grid, ys = xs.map((_, m) => d.p_loss[m][i][j]);
  $("m-pair-title").textContent = `${pairName(a)} — ${pairName(b)}`;
  const fd = fitData && fitData.exists ? fitData : null;
  const usable = fd && !fd.error && fd.matches_source;
  const fit = usable && fd.fits && fd.fits[i] ? fd.fits[i][j] : null;
  const W = 640, H = 300, L = 52, R = 14, T = 12, B = 38;
  const x0 = xs[0], x1 = xs[xs.length - 1];
  const px = (x) => L + ((x - x0) / (x1 - x0)) * (W - L - R);
  const py = (y) => H - B - y * (H - B - T);
  let g = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="P_loss for ${esc(pairName(a))} and ${esc(pairName(b))}">`;
  for (const f of [0, 0.25, 0.5, 0.75, 1]) {
    g += `<line x1="${L}" x2="${W - R}" y1="${py(f)}" y2="${py(f)}" stroke="#34405a"/>`
      + `<text x="${L - 6}" y="${py(f) + 4}" fill="#7f8fa3" font-size="12" text-anchor="end">${f}</text>`;
  }
  for (const f of [0, 0.5, 1]) {
    const x = x0 + f * (x1 - x0);
    g += `<text x="${px(x)}" y="${H - B + 16}" fill="#7f8fa3" font-size="12" text-anchor="middle">${fmt(x, 4)}</text>`;
  }
  g += `<text x="${W - R}" y="${H - 6}" fill="#9ab" font-size="13" text-anchor="end">${esc(d.label || "IM")}</text>`;
  g += `<line id="m-pair-im" x1="${px(xs[k])}" x2="${px(xs[k])}" y1="${T}" y2="${H - B}" stroke="#f0b95e" stroke-dasharray="4 3"/>`;
  if (fit && fit.accepted && fit.fitted) {
    const pts = xs.map((x, m) => `${px(x).toFixed(1)},${py(fit.fitted[m]).toFixed(1)}`);
    g += `<polyline points="${pts.join(" ")}" fill="none" stroke="${SERIES_COLS[0]}" stroke-width="2"/>`;
  }
  ys.forEach((y, m) => { g += `<circle cx="${px(xs[m]).toFixed(1)}" cy="${py(y).toFixed(1)}" r="2.5" fill="${SERIES_COLS[1]}"/>`; });
  g += `<circle cx="${L + 10}" cy="${T + 8}" r="3" fill="${SERIES_COLS[1]}"/><text x="${L + 18}" y="${T + 12}" fill="#9ab" font-size="12">Monte Carlo (${d.n_mc.toLocaleString()} samples per point)</text>`;
  if (fit && fit.accepted) {
    g += `<line x1="${L + 4}" x2="${L + 16}" y1="${T + 26}" y2="${T + 26}" stroke="${SERIES_COLS[0]}" stroke-width="2"/><text x="${L + 18}" y="${T + 30}" fill="#9ab" font-size="12">lognormal fit</text>`;
  }
  $("m-pair-plot").innerHTML = g + "</svg>";
  const u = esc(d.unit || "");
  const atIm = `at ${fmt(xs[k], 6)} ${u}: Monte Carlo ${ys[k].toFixed(6)}`;
  let fn = "", st = "";
  if (!fd) {
    fn = `<span class="warn">${fitData && fitData.pairwise_exists
      ? "No fit is stored for this result yet (it was saved before fitting) — the points are shown as computed."
      : "No fit to show."}</span>`;
  } else if (fd.error) {
    fn = `<span class="warn">The fit failed for this result: ${esc(fd.error)}</span>`;
  } else if (!fd.matches_source) {
    fn = '<span class="warn">The stored fit was made for other numbers than this tensor — not shown.</span>';
  } else if (!fit) {
    fn = '<span class="warn">No fit for this pair.</span>';
  } else if (!fit.accepted) {
    fn = `<span class="warn">No fragility function shown: ${esc(FIT_WHY[fit.status] || fit.status)}.</span>`;
    st = `points ${fmt(fit.y_min, 4)} – ${fmt(fit.y_max, 4)}`
      + (fit.rmse !== null ? ` · least-squares RMSE ${fit.rmse.toFixed(4)}, max |error| ${fit.max_abs_err.toFixed(4)}` : "");
  } else {
    const lam = fit.lambda.toPrecision(6), bet = fit.beta.toPrecision(4);
    fn = `<span id="m-pair-expr"><i>P</i><sub>loss</sub>(<i>IM</i>) ≈ Φ( ln(<i>IM</i> / ${lam} ${u}) / ${bet} )</span>`
      + `<br><span style="font:12px system-ui">with <i>IM</i> in ${u} (<i>IM</i> / λ is dimensionless); general form `
      + `<i>P</i><sub>loss</sub>(<i>IM</i>) = Φ( ln(<i>IM</i> / λ) / β ), λ = ${lam} ${u} (median), β = ${bet} `
      + `(logarithmic standard deviation); constants rounded for display</span>`
      + `<br>${atIm}; fit ${fit.fitted ? fit.fitted[k].toFixed(6) : "—"}`;
    st = `RMSE ${fit.rmse.toFixed(4)} · max |error| `
      + `${fit.max_abs_err.toFixed(4)} · points ${fmt(fit.y_min, 4)} – ${fmt(fit.y_max, 4)} · IM range `
      + `${fmt(fd.im_range[0], 5)} – ${fmt(fd.im_range[1], 5)} ${u} · nonlinear least squares`;
    if (fit.flags.includes("limited_range")) st += ' · <span class="warn">the points do not span the whole transition: outside them the curve is an extrapolation</span>';
    if (fit.flags.includes("median_outside_range")) st += ' · <span class="warn">λ lies outside the swept range — an extrapolation</span>';
  }
  if (!(fit && fit.accepted)) fn += `<br><span style="font:12px system-ui">${atIm}</span>`;
  if (fd && fd.stale) st = '<span class="warn">⚠ outdated: swept before the latest change to the network or its linking.</span> ' + st;
  $("m-pair-fn").innerHTML = fn;
  $("m-pair-stats").innerHTML = st;
}

function paintReview() {
  const b = $("submit-go");
  b.classList.toggle("done", review.submitted && !review.stale);
  b.classList.toggle("stale", !!review.stale);
  b.textContent = review.stale ? "✔ Submit (changed)"
    : review.submitted ? "✔ Submitted" : review.revoked ? "✔ Submit (revised)" : "✔ Submit";
  const ready = review.submitted && !review.stale && !revBusy && !noTools;
  $("compute-go").disabled = !ready;
  $("compute-go").title = ready ? "sweep the hazard and draw P_sub(x)"
    : "submit the reviewed drawing first";
}

async function loadReview(run) {
  try {
    review = await (await fetch(`/api/runs/${encodeURIComponent(run)}/review`)).json();
  } catch { review = { submitted: false, stale: false }; }
  paintReview();
  if (curveData) loadCurve(run, true);    // whatever unstamped the review may outdate the curve
}

async function runSubmit() {
  const r = await fetch(`/api/runs/${encodeURIComponent(currentRun)}/submit`, { method: "POST" });
  const out = await r.json().catch(() => ({}));
  say(out.msg || out.detail || `HTTP ${r.status}`);
  await loadReview(currentRun);
}

async function runCompute() {
  const btn = $("compute-go");
  btn.classList.add("busy");
  btn.textContent = "▶ computing…";
  try {
    // preflight: the same list Compute would refuse with, read before the expensive part
    const pre = await loadBlockers(currentRun);
    if (pre && pre.state !== "ready") {
      setBlockers(pre, true);
      say(pre.state === "blocked" ? `${pre.count} element(s) need a component row before Compute — see the list`
          : pre.detail || "Compute cannot run yet");
      return;
    }
    say(`sweeping ${$("scenario").value} — a million samples at each point…`);
    const r = await fetch(`/api/runs/${encodeURIComponent(currentRun)}/compute`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scenario: $("scenario").value,
                             deadends: $("towers").value === "in" }) });
    const out = await r.json().catch(() => ({}));
    if (!r.ok && out.blockers) {               // refused for missing rows: show which, and keep showing
      setBlockers({ state: "blocked", count: out.blockers.length, blockers: out.blockers,
                    deadends: out.deadends }, true);
      say(`${out.blockers.length} element(s) need a component row before Compute — see the list`);
      return;
    }
    if (!r.ok) { say(out.detail || `HTTP ${r.status}`); return; }
    adoptResult(`${currentRun}|${out.scenario}|${out.deadends !== false}`);
    curveSeq++;                                // an older load must not replace this
    curveData = out;
    await loadPairwise(currentRun);
    resultState = "open";
    drawCurve();
    say(`swept ${out.grid.length} points in ${out.seconds}s`);
  } finally {
    btn.classList.remove("busy");
    btn.textContent = "▶ Compute";
  }
}

async function loadScenarios() {
  scenarios = await (await fetch("/api/scenarios")).json();
  $("scenario").innerHTML = Object.entries(scenarios)
    .map(([k, v]) => `<option value="${esc(k)}">${esc(k)} — ${esc(v.condition)}</option>`).join("");
}

/* keepClosed: a refresh of the curve's state, which must not reopen a panel the expert
   closed. The canvas sweeps and shows 100 points per scenario only; a curve on the
   scenario's old grid is named, never drawn as if it were one of them. */
let legacyCurve = null;
async function loadCurve(run, keepClosed = false) {
  const mine = ++curveSeq, key = selectionKey(run);
  let got = null;
  try {
    const out = await (await fetch(
      `/api/runs/${encodeURIComponent(run)}/curve?scenario=${$("scenario").value}`
      + `&deadends=${$("towers").value === "in"}`)).json();
    got = out.exists ? out : null;
    legacyCurve = out.legacy || null;
  } catch { got = null; legacyCurve = null; }
  if (mine !== curveSeq || run !== currentRun || key !== selectionKey(run)) return;   // stale
  if (got) adoptResult(key);
  curveData = got;
  await loadPairwise(run);
  if (mine !== curveSeq || run !== currentRun || key !== selectionKey(run)) return;
  if (!got && legacyCurve && !keepClosed) {
    say(`a curve on the old ${legacyCurve.points ?? "?"}-point grid is kept in ${legacyCurve.file}`
        + " — Compute sweeps 100 points into a file of its own");
  }
  drawCurve();                               // the state decides whether it shows
}

function computeControls() {
  $("submit-go").onclick = runSubmit;
  $("compute-go").onclick = runCompute;
  $("r-close").onclick = () => setResultState("closed");
  $("r-min").onclick = () => setResultState("min");
  $("results-bar").onclick = () => { if (curveData) { setResultState("open"); drawCurve(); } };
  $("scenario").onchange = () => { clearResult(); loadCurve(currentRun); };
  $("towers").onchange = () => { clearResult(); loadCurve(currentRun); loadBlockers(currentRun); };
  $("blockers-go").onclick = () => { if ($("blockers").hidden) openBlockers(); else $("blockers").hidden = true; };
  $("b-close").onclick = () => { $("blockers").hidden = true; };
  $("b-show").onchange = drawBlockRings;
  $("r-view-curve").onclick = () => { resultView = "curve"; drawCurve(); };
  $("r-view-matrix").onclick = () => { resultView = "matrix"; drawCurve(); };
  $("m-im").oninput = () => { pairIndex = +$("m-im").value; drawMatrix(); };
  $("m-back").onclick = () => { pairView = null; drawMatrix(); };

}

/* The header wraps to as many rows as the window needs, and the map below it gets what
   is left (#stage in app.css). Leaflet only notices a window resize, so it is told when
   its box changes for any other reason -- the header gaining a row, say. */
function trackStage() {
  new ResizeObserver(() => map.invalidateSize()).observe($("map"));
}

async function init() {
  trackStage();
  let wanted = "";
  try { wanted = decodeURIComponent(location.hash.slice(1)); } catch { /* not a run name */ }
  const runs = await refreshRuns(wanted);
  const sel = $("run");
  sel.onchange = () => { openRun(sel.value); watchJob(sel.value); };
  if (runs.includes(wanted)) sel.value = wanted;
  if (sel.value) { openRun(sel.value); watchJob(sel.value); }
  setupLauncher();
  setupRevise();
  $("report-go").onclick = openReport;
  $("rep-close").onclick = closeReport;
  $("report").addEventListener("close", () => {   // Escape too; a reopened one is left alone
    if (!$("report").open) closeReport();
  });
  setInterval(refreshRuns, 5000);   // a run launched elsewhere appears by itself
  $("job-stop").onclick = async () => {
    const what = revActive ? "revision/stop" : "stop";       // a revision, or the extraction
    const r = await fetch(`/api/runs/${encodeURIComponent(currentRun)}/${what}`,
                          { method: "POST" });
    say((await r.json()).msg);
  };

  document.querySelectorAll("#tools button[data-mode]").forEach(
    (b) => (b.onclick = () => setMode(b.dataset.mode)));
  $("undo").onclick = undo;
  $("p-save").onclick = savePanel;
  reviewControls();
  computeControls();
  loadTables();
  await loadScenarios();
  $("p-close").onclick = closePanel;

  map.on("click", (ev) => {
    if (mode !== "place") return;
    const { x, y } = toXY(ev.latlng);
    send({ op: "place", kind: $("kind").value, x, y });
  });
  map.on("mousemove", (ev) => {
    const { x, y } = toXY(ev.latlng);
    $("cursor").textContent = `${Math.round(x)}, ${Math.round(y)} px`;
  });

  document.addEventListener("keydown", (ev) => {
    if (ev.target.tagName === "INPUT" || ev.target.tagName === "SELECT") return;
    if ($("report").open) return;      // its Escape closes the report only; no key edits behind it
    if (ev.key === "Escape") { connectFrom = null; closePanel(); say(""); }
    if (ev.key === "Delete" && selectedId) {
      send({ op: "remove", id: selectedId }); closePanel();
    }
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "z") {
      ev.preventDefault(); undo();
    }
  });
}

init();
