"use strict";

/* =========================================================
   Settings you may want to change
   ========================================================= */
const API_BASE = "https://s38dou2pzb.execute-api.ap-south-1.amazonaws.com"; // no trailing slash
const USE_MOCK = false;       // true = use web/mock.json instead of the real API
const POLL_MS = 15000;        // how often to refresh the status (15 seconds)

// Demo timings, in minutes from now. Taufiq will confirm the final pair.
const LEG1_DEP_MIN = 1;       // Train 1 leaves in 1 minute
const LEG1_ARR_MIN = 25;      // Train 1 reaches HUB in 25 minutes
const LEG2_DEP_MIN = 40;      // Train 2 leaves HUB in 40 minutes

// Demo route
const ROUTE = { origin: "ORIGIN", hub: "HUB", dest: "DEST" };

const STORAGE_KEY = "fogmode.tripId";

/* =========================================================
   Text for each alert level
   ========================================================= */
const LEVELS = {
  NONE:    { label: "All clear", text: "No action needed right now." },
  WATCH:   { label: "Watch",     text: "Heads up: your connection might be at risk." },
  WARNING: { label: "Warning",   text: "It is getting risky. Be ready to change plans." },
  ACT:     { label: "Act now",   text: "You will very likely miss it. Take the next service." },
};

const ERROR_TEXT = {
  invalid_email: "That email address does not look right. Please check it.",
  invalid_json: "Something went wrong sending the request. Please try again.",
  invalid_body: "Something went wrong sending the request. Please try again.",
  departure_not_future: "Train 2 has already left in the demo timing. Please create a new trip.",
  invalid_connection_times: "Train 2 must leave after Train 1 arrives.",
  walk_mean_out_of_range: "Typical walk time must be between 1 and 30 minutes.",
  walk_sd_out_of_range: "Walk uncertainty must be between 0 and 10 minutes.",
  invalid_scenario: "That scenario is not available.",
  trip_not_found: "We could not find that trip. Please create a new one.",
};

/* =========================================================
   Small helpers
   ========================================================= */
const $ = (id) => document.getElementById(id);

const el = {
  tripCard: $("trip-card"), statusCard: $("status-card"),
  form: $("trip-form"), email: $("email"),
  walkMean: $("walk-mean"), walkSd: $("walk-sd"),
  formError: $("form-error"), createBtn: $("create-btn"),
  newTripBtn: $("new-trip-btn"), staleBanner: $("stale-banner"),
  gauge: $("gauge"), gaugeArc: $("gauge-arc"), gaugeValue: $("gauge-value"),
  gaugeLevel: $("gauge-level"), gaugeCaption: $("gauge-caption"),
  nextService: $("next-service"), scenario: $("scenario"),
  startBtn: $("start-btn"), scenarioNote: $("scenario-note"),
  alertList: $("alert-list"), emptyAlerts: $("empty-alerts"),
};

let tripId = null;
let pollTimer = null;

// Times from the server are UTC epoch seconds. We only ever show them in IST.
function formatIST(epochSeconds) {
  return new Date(epochSeconds * 1000).toLocaleTimeString("en-IN", {
    timeZone: "Asia/Kolkata", hour: "numeric", minute: "2-digit", hour12: true,
  }) + " IST";
}

function friendlyError(error) {
  return ERROR_TEXT[error.message] || "Something went wrong. Please try again in a moment.";
}

// localStorage can fail (private mode etc.), so always wrap it.
function saveTripId(id) { try { localStorage.setItem(STORAGE_KEY, id); } catch (e) { /* ignore */ } }
function loadTripId()   { try { return localStorage.getItem(STORAGE_KEY); } catch (e) { return null; } }
function clearTripId()  { try { localStorage.removeItem(STORAGE_KEY); } catch (e) { /* ignore */ } }

/* =========================================================
   Talking to the server
   ========================================================= */
async function api(path, method = "GET", body = null) {
  if (USE_MOCK) {
    if (method === "POST" && path === "/trips") return { trip_id: "demo-123" };
    if (method === "POST") return { ok: true };
    if (method === "DELETE") return null;
    const res = await fetch("mock.json");
    return res.json();
  }

  // No custom headers on purpose: this keeps the request "simple", so the
  // browser does not send a CORS preflight check first.
  const options = { method };
  if (body) options.body = JSON.stringify(body);

  const res = await fetch(API_BASE + path, options);
  if (res.status === 204) return null;                 // DELETE answers with nothing
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || "request_failed");
  return data;
}

// Builds the trip request. Times are computed from the current time.
function buildTripBody(email, walkMean, walkSd) {
  const now = Math.floor(Date.now() / 1000);
  const n = 1000 + Math.floor(Math.random() * 9000);   // fresh number for every trip
  return {
    leg1: {
      train_id: `T1-${n}`, from: ROUTE.origin, to: ROUTE.hub,
      sched_dep: now + LEG1_DEP_MIN * 60,
      sched_arr_transfer: now + LEG1_ARR_MIN * 60,
    },
    leg2: {
      train_id: `T2-${n}`, from: ROUTE.hub, to: ROUTE.dest, dest: ROUTE.dest,
      sched_dep: now + LEG2_DEP_MIN * 60,
    },
    walk_mean: walkMean,
    walk_sd: walkSd,
    email,
  };
}

/* =========================================================
   Drawing the screen
   ========================================================= */
function setGauge(p, level) {
  const meta = LEVELS[level] || LEVELS.NONE;
  if (typeof p === "number") {
    const pct = Math.round(p * 100);
    el.gaugeArc.style.strokeDasharray = `${Math.max(p, 0.01) * 100} 100`;
    el.gaugeValue.textContent = `${pct}%`;
    el.gauge.setAttribute("aria-label", `Chance of missing the connection: ${pct} percent, level ${meta.label}`);
  } else {
    el.gaugeArc.style.strokeDasharray = "0 100";
    el.gaugeValue.textContent = "--";
    el.gauge.setAttribute("aria-label", "Chance of missing the connection: not available yet");
  }
  el.gaugeLevel.textContent = meta.label;
  el.gaugeLevel.dataset.level = level;
  el.statusCard.dataset.level = level;
}

function renderNextService(alerts) {
  if (!alerts.length) { el.nextService.classList.add("hidden"); return; }
  const service = alerts[0].next_service;            // newest alert first; can be null
  el.nextService.replaceChildren();
  if (service) {
    const strong = document.createElement("strong");
    strong.textContent = "Next option: ";
    const text = document.createTextNode(
      `${service.train_name} (${service.train_id}) leaves HUB at ${formatIST(service.dep_ts)}.`
    );
    el.nextService.append(strong, text);
  } else {
    el.nextService.textContent = "No later service is available right now.";
  }
  el.nextService.classList.remove("hidden");
}

function alertItem(alert) {
  const li = document.createElement("li");
  li.dataset.level = alert.level;

  const top = document.createElement("div");
  top.className = "alert-top";
  const level = document.createElement("span");
  level.textContent = (LEVELS[alert.level] || LEVELS.NONE).label;
  const pct = document.createElement("span");
  pct.textContent = `${Math.round(alert.p_miss * 100)}% chance of missing`;
  const time = document.createElement("span");
  time.className = "alert-time";
  time.textContent = formatIST(alert.ts);
  top.append(level, pct, time);

  const message = document.createElement("p");
  message.textContent = alert.message;               // already in IST, show as is

  li.append(top, message);
  return li;
}

function render(data) {
  const trip = data.trip || {};
  const level = data.alert_state || "NONE";
  const alerts = data.alerts || [];
  const started = Boolean(trip.sim_scenario);
  const ended = trip.status === "ENDED";
  const p = typeof data.last_p === "number" ? data.last_p : null;

  setGauge(p, level);

  // Low-confidence message: shown whenever the server says the data is stale
  // (the backend does not write one itself).
  el.staleBanner.classList.toggle("hidden", ended || !data.stale);

  if (ended) {
    el.gaugeCaption.textContent = "This trip has ended. Train 2 has left.";
  } else if (!started) {
    el.gaugeCaption.textContent = "Trip created. Pick a scenario and press Start.";
  } else if (p === null) {
    el.gaugeCaption.textContent = "Scenario running. Waiting for the first update (up to a minute).";
  } else {
    const age = typeof data.data_age_min === "number"
      ? ` Latest report: ${Math.round(data.data_age_min)} min ago.` : "";
    el.gaugeCaption.textContent = LEVELS[level].text + age;
  }

  el.startBtn.disabled = ended;
  el.alertList.replaceChildren(...alerts.map(alertItem));
  el.emptyAlerts.classList.toggle("hidden", alerts.length > 0);
  renderNextService(alerts);

  if (ended) stopPolling();
}

/* =========================================================
   Polling
   ========================================================= */
async function refresh() {
  if (!tripId) return;
  try {
    render(await api(`/trips/${tripId}`));
  } catch (error) {
    if (error.message === "trip_not_found") { resetToForm(); return; }
    console.error(error);
    el.gaugeCaption.textContent = "Could not reach the server. Retrying...";
  }
}

function startPolling() {
  stopPolling();
  refresh();
  pollTimer = setInterval(refresh, POLL_MS);
}

function stopPolling() {
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = null;
}

/* =========================================================
   Switching between the form and the status screen
   ========================================================= */
function showStatus(id) {
  tripId = id;
  saveTripId(id);
  el.tripCard.classList.add("hidden");
  el.statusCard.classList.remove("hidden");
  el.scenarioNote.classList.add("hidden");
  setGauge(null, "NONE");
  el.gaugeCaption.textContent = "Waiting for the first update.";
  startPolling();
}

function resetToForm() {
  stopPolling();
  tripId = null;
  clearTripId();
  el.statusCard.classList.add("hidden");
  el.tripCard.classList.remove("hidden");
  el.staleBanner.classList.add("hidden");
  el.alertList.replaceChildren();
  el.emptyAlerts.classList.remove("hidden");
  el.nextService.classList.add("hidden");
  el.startBtn.disabled = false;
  el.createBtn.disabled = false;
}

/* =========================================================
   Button handlers
   ========================================================= */
el.form.addEventListener("submit", async (event) => {
  event.preventDefault();
  el.formError.classList.add("hidden");

  const email = el.email.value.trim();
  const walkMean = Number(el.walkMean.value);
  const walkSd = Number(el.walkSd.value);
  if (!email || !el.email.checkValidity()) {
    el.formError.textContent = ERROR_TEXT.invalid_email;
    el.formError.classList.remove("hidden");
    el.email.focus();
    return;
  }

  el.createBtn.disabled = true;
  el.createBtn.textContent = "Creating...";
  try {
    // Step 1: create the trip
    const result = await api("/trips", "POST", buildTripBody(email, walkMean, walkSd));

    // Step 2: start the chosen scenario straight away (fog_creep by default)
    let startFailed = false;
    try {
      await api(`/sim/${result.trip_id}/start`, "POST", { scenario: el.scenario.value });
    } catch (startError) {
      console.error(startError);
      startFailed = true;
    }

    // Step 3: show the status screen and start refreshing
    showStatus(result.trip_id);
    el.scenarioNote.textContent = startFailed
      ? "Trip created, but the scenario did not start. Press Start fog scenario to try again."
      : "Scenario started. The gauge updates about once a minute.";
    el.scenarioNote.classList.remove("hidden");
  } catch (error) {
    console.error(error);
    el.formError.textContent = friendlyError(error);
    el.formError.classList.remove("hidden");
  } finally {
    el.createBtn.disabled = false;
    el.createBtn.textContent = "Create trip";
  }
});

el.startBtn.addEventListener("click", async () => {
  if (!tripId) return;
  el.startBtn.disabled = true;
  try {
    await api(`/sim/${tripId}/start`, "POST", { scenario: el.scenario.value });
    el.scenarioNote.textContent = "Scenario started. The gauge updates about once a minute.";
    el.scenarioNote.classList.remove("hidden");
    refresh();
  } catch (error) {
    console.error(error);
    el.scenarioNote.textContent = friendlyError(error);
    el.scenarioNote.classList.remove("hidden");
  } finally {
    el.startBtn.disabled = false;
  }
});

el.newTripBtn.addEventListener("click", async () => {
  const oldId = tripId;
  resetToForm();
  if (oldId) { try { await api(`/trips/${oldId}`, "DELETE"); } catch (e) { /* best effort */ } }
});

/* =========================================================
   Snow (decoration only)
   ========================================================= */
function makeSnow(count = 16) {
  const holder = $("snow");
  for (let i = 0; i < count; i++) {
    const flake = document.createElement("span");
    flake.className = "flake";
    flake.textContent = "❄";
    flake.style.left = `${Math.random() * 100}%`;
    flake.style.fontSize = `${0.7 + Math.random() * 1.1}rem`;
    flake.style.animationDuration = `${12 + Math.random() * 14}s`;
    flake.style.animationDelay = `${-Math.random() * 20}s`;
    holder.appendChild(flake);
  }
}

/* =========================================================
   Start
   ========================================================= */
makeSnow();
const savedId = loadTripId();
if (savedId) showStatus(savedId);
