"""The agent page as one string, so packaging needs no data files.

Tabs, status polling, the status tab, the settings form (App.initSettings) and the
pairing panel (App.renderPairing).
"""
from __future__ import annotations

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>pump-o-matic agent</title>
<style>
*{box-sizing:border-box}
body{margin:0;font:16px/1.4 system-ui,sans-serif;background:#f5f5f7;color:#1c1c1e}
header{background:#fff;border-bottom:1px solid #d8d8dc;padding:.75rem 1rem}
header h1{margin:0;font-size:1.25rem;overflow-wrap:anywhere}
main{width:100%;max-width:56rem;margin:0 auto;padding:1rem}
nav{display:flex;flex-wrap:wrap;gap:.25rem;margin-bottom:1rem}
nav button{flex:1 1 6rem;min-height:44px;padding:.5rem 1rem;border:1px solid #c4c4c9;background:#fff;border-radius:.5rem;font:inherit;cursor:pointer}
nav button[aria-selected=true]{background:#1c1c1e;color:#fff;border-color:#1c1c1e}
section[hidden]{display:none}
.card{background:#fff;border:1px solid #d8d8dc;border-radius:.75rem;padding:1rem;margin-bottom:1rem}
.card h2{margin:0 0 .5rem;font-size:1.05rem}
.muted{color:#666}
.err{color:#b00020;overflow-wrap:anywhere}
.banner{padding:.75rem 1rem;border-radius:.5rem;margin-bottom:1rem;background:#fff4d6;border:1px solid #e6c65c}
.banner.bad{background:#fde7e9;border-color:#e08a93}
dl{display:grid;grid-template-columns:max-content 1fr;gap:.25rem 1rem;margin:0}
dt{color:#666}
dd{margin:0;overflow-wrap:anywhere}
ul.log{list-style:none;margin:0;padding:0;max-height:20rem;overflow:auto}
ul.log li{font:13px ui-monospace,monospace;padding:.15rem 0;overflow-wrap:anywhere}
.dot{display:inline-block;width:.7em;height:.7em;border-radius:50%;background:#999;margin-right:.4em}
.dot.ok{background:#1a9a4a}.dot.bad{background:#c62828}
.field{margin-bottom:1rem}
.field[hidden]{display:none}
.field label,.field .lbl{display:block;font-weight:600;margin-bottom:.2rem}
.field input[type=text],.field input[type=number],.field select{width:100%;min-height:44px;padding:.4rem .6rem;font:inherit;border:1px solid #c4c4c9;border-radius:.5rem;background:#fff}
.field.invalid input,.field.invalid select{border-color:#b00020}
.help{font-size:.875rem;color:#666;margin:.2rem 0 0}
.ferr{font-size:.875rem;color:#b00020;margin:.2rem 0 0}
.chips{display:flex;flex-wrap:wrap;gap:.4rem;margin-bottom:.4rem}
.chip{display:inline-flex;align-items:center;gap:.25rem;background:#e8e8ed;border-radius:1rem;padding:.2rem .3rem .2rem .7rem}
.chip button{min-width:32px;min-height:32px;border:0;background:transparent;font:inherit;cursor:pointer;border-radius:50%}
.row{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center}
.row input{flex:1 1 8rem;width:auto}
.btn{min-height:44px;padding:.5rem 1rem;border:1px solid #c4c4c9;background:#fff;border-radius:.5rem;font:inherit;cursor:pointer}
.btn.primary{background:#1c1c1e;color:#fff;border-color:#1c1c1e}
.btn:disabled{opacity:.45;cursor:not-allowed}
.code{font:700 2.75rem/1.1 ui-monospace,monospace;letter-spacing:.15em;margin:.5rem 0;overflow-wrap:anywhere}
.cmd{display:inline-block;font:1rem ui-monospace,monospace;background:#e8e8ed;border-radius:.4rem;padding:.4rem .6rem;overflow-wrap:anywhere}
.steps{padding-left:1.4rem;margin:.25rem 0 1rem}
.steps li{margin-bottom:.25rem}
.pair-grid h3{margin:.75rem 0 .25rem;font-size:1rem}
@media (min-width:900px){.pair-grid{display:grid;grid-template-columns:1fr 1fr;gap:1rem}}
@media (min-width:900px){#status-grid{display:grid;grid-template-columns:1fr 1fr;gap:1rem}#status-grid .card{margin-bottom:0}#status-grid .wide{grid-column:1/-1}}
</style>
</head>
<body>
<header><h1 id="agent-name">pump-o-matic agent</h1></header>
<main>
<div id="banner-restarting" class="banner" role="status" hidden>Restarting with the new settings. This page updates on its own.</div>
<div id="banner-reload-error" class="banner bad" role="alert" hidden></div>
<nav role="tablist" aria-label="Sections">
<button type="button" role="tab" id="tab-status" data-tab="status" aria-selected="true">Status</button>
<button type="button" role="tab" id="tab-pairing" data-tab="pairing" aria-selected="false">Pairing</button>
<button type="button" role="tab" id="tab-settings" data-tab="settings" aria-selected="false">Settings</button>
</nav>

<section id="panel-status" role="tabpanel" aria-labelledby="tab-status">
<div id="status-grid">
<div class="card"><h2>Agent</h2>
<dl>
<dt>Name</dt><dd id="st-name">-</dd>
<dt>Hub</dt><dd id="st-hub">-</dd>
<dt>Pairing</dt><dd id="st-pairing">-</dd>
</dl>
<p id="st-error" class="err" hidden></p>
</div>
<div class="card"><h2>Pump</h2>
<dl>
<dt>Plug</dt><dd id="st-plug">-</dd>
<dt>Paused</dt><dd id="st-paused">-</dd>
<dt>Queue</dt><dd id="st-queue">-</dd>
<dt>Detail</dt><dd id="st-detail">-</dd>
</dl>
</div>
<div class="card wide"><h2>Recent activity</h2>
<ul class="log" id="st-log"></ul>
</div>
</div>
</section>

<section id="panel-pairing" role="tabpanel" aria-labelledby="tab-pairing" hidden>
<!-- App.renderPairing(status) fills #pairing-panel. -->
<div id="pairing-panel" class="card"><p class="muted">Loading...</p></div>
</section>

<section id="panel-settings" role="tabpanel" aria-labelledby="tab-settings" hidden>
<div id="welcome" class="banner" hidden>Welcome! Fill in the settings below and save. The agent connects to the Hub after the first save.</div>
<div id="config-errors" class="banner bad" role="alert" hidden></div>
<div id="settings-form" class="card"><p class="muted">Loading...</p></div>
</section>
</main>
<script>
"use strict";
(function () {
  var POLL_MS = 2000;
  var tabs = ["status", "pairing", "settings"];
  var state = { status: null, firstRunHandled: false, errorsHandled: false, settingsInited: false };

  function $(id) { return document.getElementById(id); }
  function text(id, value) { $(id).textContent = value; }

  // All writes go through here: always JSON, even with no body.
  function api(method, url, body) {
    var opts = { method: method, headers: { "Content-Type": "application/json" } };
    if (method !== "GET") { opts.body = JSON.stringify(body === undefined ? {} : body); }
    return fetch(url, opts).then(function (resp) {
      return resp.json().catch(function () { return {}; }).then(function (data) {
        return { ok: resp.ok, status: resp.status, data: data };
      });
    });
  }

  function showTab(name) {
    tabs.forEach(function (t) {
      var on = t === name;
      $("panel-" + t).hidden = !on;
      $("tab-" + t).setAttribute("aria-selected", on ? "true" : "false");
    });
    if (name === "settings" && !state.settingsInited && window.App.initSettings) {
      state.settingsInited = true;
      window.App.initSettings();
    }
  }
  tabs.forEach(function (t) {
    $("tab-" + t).addEventListener("click", function () { showTab(t); });
  });

  function renderStatus(s) {
    state.status = s;
    var restarting = s.mode === "restarting";
    $("banner-restarting").hidden = !restarting;
    var re = $("banner-reload-error");
    re.hidden = !s.reload_error;
    re.textContent = s.reload_error ? "The new settings could not be applied: " + s.reload_error : "";

    text("agent-name", s.name || "pump-o-matic agent");
    document.title = (s.name ? s.name + " - " : "") + "pump-o-matic agent";
    text("st-name", s.name || "-");

    var hub = $("st-hub");
    hub.textContent = "";
    var dot = document.createElement("span");
    dot.className = "dot " + (restarting ? "" : (s.connected ? "ok" : "bad"));
    hub.appendChild(dot);
    var hubText = restarting ? "restarting" :
      (s.mode === "setup" ? "not started (finish setup in Settings)" :
      (s.connected ? "connected" : "disconnected"));
    hub.appendChild(document.createTextNode(hubText));
    var er = $("st-error");
    er.hidden = !(s.last_error && !s.connected && !restarting);
    er.textContent = s.last_error || "";

    var pairing = "not paired";
    if (s.paired) { pairing = "paired with " + (s.owner || "unknown"); }
    else if (s.pairing_code) { pairing = "waiting for pairing, code " + s.pairing_code; }
    else if (s.rejected_reason) { pairing = "rejected: " + s.rejected_reason; }
    text("st-pairing", pairing);

    var p = s.pump;
    if (p) {
      text("st-plug", p.plug + (p.accepting ? "" : " (not accepting)"));
      text("st-paused", p.paused ? "yes" : "no");
      text("st-queue", String((p.queue ? p.queue.length : 0) + (p.running ? 1 : 0)));
      text("st-detail", p.detail || "-");
    } else {
      ["st-plug", "st-paused", "st-queue", "st-detail"].forEach(function (id) { text(id, "-"); });
    }

    var log = $("st-log");
    log.textContent = "";
    (s.log || []).forEach(function (line) {
      var li = document.createElement("li");
      li.textContent = line;
      log.appendChild(li);
    });

    // Settings tab: first-run welcome and config errors.
    $("welcome").hidden = !s.first_run;
    var ce = $("config-errors");
    var keys = Object.keys(s.config_errors || {});
    ce.textContent = "";
    ce.hidden = keys.length === 0;
    if (keys.length) {
      var h = document.createElement("strong");
      h.textContent = "The settings file has problems:";
      ce.appendChild(h);
      var ul = document.createElement("ul");
      keys.forEach(function (k) {
        var li = document.createElement("li");
        li.textContent = k + ": " + s.config_errors[k];
        ul.appendChild(li);
      });
      ce.appendChild(ul);
    }
    if (s.first_run && !state.firstRunHandled) { state.firstRunHandled = true; showTab("settings"); }
    else if (keys.length && !state.errorsHandled) { state.errorsHandled = true; showTab("settings"); }

    if (window.App.renderPairing) { window.App.renderPairing(s); }
    if (window.App.onStatus) { window.App.onStatus(s); }
  }

  function poll() {
    api("GET", "/status.json").then(function (r) {
      if (r.ok) { renderStatus(r.data); }
    }).catch(function () {
      // Agent may be restarting; keep the last view and try again.
    }).then(function () { setTimeout(poll, POLL_MS); });
  }

  // Hooks for tasks 7.2 (initSettings, onStatus) and 7.3 (renderPairing).
  window.App = { api: api, showTab: showTab, getStatus: function () { return state.status; } };
  poll();
})();
</script>
<script>
"use strict";
(function () {
  var fields = [], values = {}, secrets = {}, errors = {}, saving = false, notice = "";
  var timer = null, seq = 0, form = null, saveBtn = null, noticeEl = null, statusEl = null;
  var rows = {}, errEls = {}, chipBoxes = {};
  var root = function () { return document.getElementById("settings-form"); };
  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) { e.className = cls; }
    if (txt !== undefined) { e.textContent = txt; }
    return e;
  }
  function restarting() { var s = window.App.getStatus(); return !!(s && s.mode === "restarting"); }
  function payload() {
    var v = {};
    fields.forEach(function (f) {
      if (f.secret) {
        var sec = secrets[f.name];
        v[f.name] = sec.mode === "replace" ? sec.value : (sec.mode === "clear" ? "" : null);
      } else { v[f.name] = values[f.name]; }
    });
    return { values: v };
  }
  function visible(f) {
    if (!f.visible_when) { return true; }
    return f.visible_when[1].indexOf(values[f.visible_when[0]]) !== -1;
  }
  function refreshVisibility() {
    fields.forEach(function (f) { rows[f.name].hidden = !visible(f); });
  }
  function refreshState() {
    var invalid = Object.keys(errors).length > 0;
    saveBtn.disabled = invalid || saving || restarting();
    fields.forEach(function (f) {
      var msg = errors[f.name];
      errEls[f.name].textContent = msg || "";
      errEls[f.name].hidden = !msg;
      rows[f.name].classList.toggle("invalid", !!msg);
    });
    // Errors on hidden fields still block saving; show them in the summary.
    var extra = Object.keys(errors).filter(function (k) {
      return !fields.some(function (f) { return f.name === k && visible(f); });
    }).map(function (k) { return k + ": " + errors[k]; });
    statusEl.textContent = extra.join(" ");
    statusEl.hidden = extra.length === 0;
  }
  function scheduleValidate() {
    refreshVisibility();
    if (timer) { clearTimeout(timer); }
    timer = setTimeout(function () {
      var mine = ++seq;
      window.App.api("POST", "/api/settings/validate", payload()).then(function (r) {
        if (mine !== seq) { return; }
        errors = (r.ok && r.data.errors) || {};
        refreshState();
      }).catch(function () {});
    }, 300);
  }
  function changed() { notice = ""; showNotice(); scheduleValidate(); }
  function showNotice() { noticeEl.textContent = notice; noticeEl.hidden = !notice; }
  function parseList(str) {
    return String(str).split(",").map(function (x) { return x.trim(); }).filter(Boolean);
  }
  function buildChips(f, box) {
    var chips = el("div", "chips");
    var add = el("div", "row");
    var input = el("input"); input.type = "number"; input.min = "1"; input.step = "any";
    input.setAttribute("aria-label", "New duration in seconds");
    var btn = el("button", "btn", "Add"); btn.type = "button";
    add.appendChild(input); add.appendChild(btn);
    box.appendChild(chips); box.appendChild(add);
    function draw() {
      chips.textContent = "";
      parseList(values[f.name]).forEach(function (d, i) {
        var c = el("span", "chip", d + " s");
        var x = el("button", null, "\u00d7"); x.type = "button";
        x.setAttribute("aria-label", "Remove " + d + " seconds");
        x.addEventListener("click", function () {
          var l = parseList(values[f.name]); l.splice(i, 1);
          values[f.name] = l.join(", "); draw(); changed();
        });
        c.appendChild(x); chips.appendChild(c);
      });
    }
    function addOne() {
      var v = input.value.trim();
      if (!v) { return; }
      var l = parseList(values[f.name]); l.push(v);
      values[f.name] = l.join(", "); input.value = ""; draw(); changed();
    }
    btn.addEventListener("click", addOne);
    input.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); addOne(); } });
    draw();
  }
  function buildSecret(f, box, id) {
    var sec = secrets[f.name];
    var info = el("p", "help"), input = el("input"), actions = el("div", "row");
    input.type = "password"; input.id = id; input.autocomplete = "new-password";
    var replace = el("button", "btn"), clear = el("button", "btn");
    replace.type = clear.type = "button";
    function draw() {
      var isSet = sec.set;
      info.textContent = sec.mode === "clear" ? "Will be cleared on save." :
        (sec.mode === "replace" ? "Will be replaced on save." : (isSet ? "A value is set." : "Not set."));
      input.hidden = sec.mode !== "replace";
      replace.textContent = sec.mode === "replace" ? "Keep current" : (isSet ? "Replace" : "Set");
      clear.textContent = sec.mode === "clear" ? "Keep current" : "Clear";
      clear.hidden = !isSet || sec.mode === "replace";
      replace.hidden = sec.mode === "clear";
    }
    replace.addEventListener("click", function () {
      if (sec.mode === "replace") { sec.mode = "keep"; sec.value = ""; input.value = ""; }
      else { sec.mode = "replace"; }
      draw(); changed(); if (sec.mode === "replace") { input.focus(); }
    });
    clear.addEventListener("click", function () {
      sec.mode = sec.mode === "clear" ? "keep" : "clear"; draw(); changed();
    });
    input.addEventListener("input", function () { sec.value = input.value; changed(); });
    box.appendChild(info); box.appendChild(input); actions.appendChild(replace); actions.appendChild(clear);
    box.appendChild(actions);
    draw();
  }
  function render(data) {
    fields = data.fields; values = {}; secrets = {}; errors = {}; rows = {}; errEls = {};
    fields.forEach(function (f) {
      var v = data.values[f.name];
      if (f.secret) { secrets[f.name] = { set: !!(v && v.set), mode: "keep", value: "" }; }
      else { values[f.name] = v === undefined || v === null ? "" : String(v); }
    });
    form = el("form"); form.noValidate = true;
    var lastSection = "";
    fields.forEach(function (f) {
      var id = "f-" + f.name.replace(".", "-");
      var row = el("div", "field"); rows[f.name] = row;
      var lab = el(f.kind === "list" || f.kind === "secret" ? "span" : "label", "lbl", f.label);
      if (lab.tagName === "LABEL") { lab.htmlFor = id; }
      row.appendChild(lab);
      var box = el("div");
      if (f.kind === "choice") {
        var sel = el("select"); sel.id = id;
        f.choices.forEach(function (c) {
          var o = el("option", null, c); o.value = c; sel.appendChild(o);
        });
        sel.value = values[f.name];
        sel.addEventListener("change", function () { values[f.name] = sel.value; changed(); });
        box.appendChild(sel);
      } else if (f.kind === "list") {
        buildChips(f, box);
      } else if (f.kind === "secret") {
        buildSecret(f, box, id);
      } else {
        var inp = el("input"); inp.id = id; inp.value = values[f.name];
        inp.type = f.kind === "number" ? "number" : "text";
        if (f.kind === "number") { inp.step = "any"; }
        inp.addEventListener("input", function () { values[f.name] = inp.value; changed(); });
        box.appendChild(inp);
      }
      row.appendChild(box);
      row.appendChild(el("p", "help", f.help));
      var fe = el("p", "ferr"); fe.setAttribute("role", "alert"); fe.hidden = true; errEls[f.name] = fe;
      row.appendChild(fe);
      form.appendChild(row);
    });
    statusEl = el("p", "ferr"); statusEl.hidden = true; form.appendChild(statusEl);
    noticeEl = el("p", "banner"); noticeEl.setAttribute("role", "status"); noticeEl.hidden = true;
    form.appendChild(noticeEl);
    saveBtn = el("button", "btn primary", "Save"); saveBtn.type = "submit";
    form.appendChild(saveBtn);
    form.addEventListener("submit", function (e) { e.preventDefault(); save(); });
    var host = root(); host.textContent = ""; host.appendChild(form);
    refreshVisibility(); refreshState();
  }
  function save() {
    if (saveBtn.disabled) { return; }
    var wasFirstRun = !!(window.App.getStatus() || {}).first_run;
    saving = true; refreshState();
    window.App.api("PUT", "/api/settings", payload()).then(function (r) {
      saving = false;
      var d = r.data || {};
      if (!r.ok && d.errors && Object.keys(d.errors).length) {
        errors = d.errors; refreshState(); return;
      }
      if (!r.ok || !d.saved) {
        notice = d.error || "The settings could not be saved."; showNotice(); refreshState(); return;
      }
      var msgs = [];
      if (d.applied) { msgs.push("Saved."); }
      else { msgs.push("Saved, but the new settings could not be applied" + (d.error ? ": " + d.error : ".")); }
      if ((d.restart_needed_for || []).indexOf("UI.port") !== -1) {
        msgs.push("The status page port changes after you restart the agent.");
      }
      var msg = msgs.join(" ");
      return load().then(function () {
        notice = msg; showNotice();
        if (wasFirstRun && d.applied) { window.App.showTab("pairing"); }
      });
    }).catch(function () {
      saving = false; notice = "Could not reach the agent."; showNotice(); refreshState();
    });
  }
  function load() {
    return window.App.api("GET", "/api/settings").then(function (r) {
      if (r.ok) { render(r.data); }
      else { root().textContent = "Could not load the settings."; }
    }).catch(function () { root().textContent = "Could not load the settings."; });
  }
  window.App.initSettings = function () { load(); };
  window.App.onStatus = function () { if (saveBtn) { refreshState(); } };
})();
</script>
<script>
"use strict";
(function () {
  var key = "", forgotten = false, copied = false, busy = false, msg = "";
  var countdownEl = null, expiresAt = 0, ticker = null;
  var root = function () { return document.getElementById("pairing-panel"); };
  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) { e.className = cls; }
    if (txt !== undefined) { e.textContent = txt; }
    return e;
  }
  function btn(label, cls, fn) {
    var b = el("button", "btn" + (cls ? " " + cls : ""), label); b.type = "button";
    b.addEventListener("click", fn); return b;
  }
  function fmt(sec) {
    var m = Math.floor(sec / 60), r = sec % 60;
    return m + ":" + (r < 10 ? "0" : "") + r;
  }
  function tick() {
    if (!countdownEl) { return; }
    var left = Math.ceil(expiresAt - Date.now() / 1000);
    if (left <= 0) { render(window.App.getStatus(), true); return; }
    countdownEl.textContent = "Expires in " + fmt(left);
  }
  function post(url, body, after) {
    busy = true; msg = "";
    return window.App.api("POST", url, body).then(function (r) {
      busy = false;
      if (!r.ok) { msg = (r.data && (r.data.error || r.data.message)) || "The request failed."; }
      else if (after) { after(); }
      render(window.App.getStatus(), true);
    }).catch(function () {
      busy = false; msg = "Could not reach the agent."; render(window.App.getStatus(), true);
    });
  }
  function copyCommand(cmd, note) {
    function done(ok) {
      copied = ok; note.textContent = ok ? "Copied" : "Copy failed. Select the command and copy it by hand.";
      if (ok) { setTimeout(function () { copied = false; if (note.parentNode) { note.textContent = ""; } }, 3000); }
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(cmd).then(function () { done(true); }, function () { fallback(); });
    } else { fallback(); }
    function fallback() {
      var ta = el("textarea"); ta.value = cmd; ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select();
      var ok = false;
      try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      document.body.removeChild(ta); done(ok);
    }
  }
  function steps(title, items) {
    var box = el("div");
    box.appendChild(el("h3", null, title));
    var ol = el("ol", "steps");
    items.forEach(function (t) { ol.appendChild(el("li", null, t)); });
    box.appendChild(ol);
    return box;
  }
  function notice(host) {
    if (msg) { var m = el("p", "err", msg); m.setAttribute("role", "alert"); host.appendChild(m); }
  }
  function pairedView(s, host) {
    host.appendChild(el("h2", null, "Paired"));
    var dl = el("dl");
    dl.appendChild(el("dt", null, "Owner")); dl.appendChild(el("dd", null, s.owner || "unknown"));
    dl.appendChild(el("dt", null, "Agent name")); dl.appendChild(el("dd", null, s.name || "-"));
    host.appendChild(dl);
    host.appendChild(el("p", "muted", "Use this pump from the bot you paired it with."));
    notice(host);
    var b = btn("Forget pairing", null, function () {
      if (window.confirm("Forget this pairing? The agent gets a new code and must be paired again.")) {
        post("/api/pairing/forget", { confirm: true }, function () { forgotten = true; });
      }
    });
    b.disabled = busy; b.style.marginTop = "1rem";
    host.appendChild(b);
  }
  function unpairedView(s, host) {
    host.appendChild(el("h2", null, "Pair this agent"));
    if (forgotten) {
      var f = el("p", "banner", "Pairing forgotten on this agent. The pump is still listed on the Hub: send /unpair in the bot to remove it there.");
      f.setAttribute("role", "status"); host.appendChild(f);
    }
    if (s.rejected_reason) {
      var rj = el("p", "banner bad", "The Hub rejected pairing: " + s.rejected_reason);
      rj.setAttribute("role", "alert"); host.appendChild(rj);
    }
    if (s.mode === "setup") {
      host.appendChild(el("p", "muted", "Finish setup in Settings first. The agent connects to the Hub after you save."));
      return;
    }
    if (s.mode === "restarting") {
      host.appendChild(el("p", "muted", "Restarting with the new settings..."));
      return;
    }
    if (!s.connected) {
      host.appendChild(el("p", null, "Waiting for the Hub..."));
      if (s.last_error) { host.appendChild(el("p", "err", "Last error: " + s.last_error)); }
      return;
    }
    var code = s.pairing_code, cmd = s.pair_command || (code ? "/pair " + code : "");
    var expired = !!code && s.pairing_expires_at > 0 && s.pairing_expires_at <= Date.now() / 1000;
    if (!code) {
      host.appendChild(el("p", "muted", "Waiting for a pairing code from the Hub..."));
    } else if (expired) {
      var ex = el("p", "banner bad", "This code expired. Get a new one to continue.");
      ex.setAttribute("role", "alert"); host.appendChild(ex);
    } else {
      host.appendChild(el("div", "code", code));
      var row = el("div", "row");
      row.appendChild(el("code", "cmd", cmd));
      var note = el("span", "muted"); note.setAttribute("role", "status");
      row.appendChild(btn("Copy command", null, function () { copyCommand(cmd, note); }));
      row.appendChild(note);
      host.appendChild(row);
      if (s.pairing_expires_at > 0) {
        countdownEl = el("p", "muted"); countdownEl.setAttribute("role", "timer");
        expiresAt = s.pairing_expires_at; host.appendChild(countdownEl); tick();
      }
    }
    notice(host);
    var nb = btn("Get a new code", expired ? "primary" : "", function () { post("/api/pairing/new-code"); });
    nb.disabled = busy; nb.style.margin = ".75rem 0";
    host.appendChild(nb);
    var grid = el("div", "pair-grid");
    var c = code || "CODE";
    grid.appendChild(steps("Telegram", [
      "Open the pump-o-matic bot in Telegram.",
      "Send the command /pair " + c,
      "Wait for the bot to confirm. This page switches to the paired view."
    ]));
    grid.appendChild(steps("Discord", [
      "Open a server or DM where the pump-o-matic bot is present.",
      "Send the command /pair " + c,
      "Wait for the bot to confirm. This page switches to the paired view."
    ]));
    host.appendChild(grid);
  }
  function render(s, force) {
    if (!s) { return; }
    var expired = s.pairing_code && s.pairing_expires_at > 0 && s.pairing_expires_at <= Date.now() / 1000;
    var k = [s.paired, s.owner, s.name, s.mode, s.connected, s.pairing_code, s.pair_command,
      s.pairing_expires_at, s.rejected_reason, s.last_error, !!expired, forgotten, busy, msg].join("|");
    if (!force && k === key) { return; }
    key = k; countdownEl = null;
    var host = el("div");
    if (s.paired) { pairedView(s, host); } else { unpairedView(s, host); }
    var r = root(); r.textContent = ""; r.appendChild(host);
    if (!ticker) { ticker = setInterval(tick, 1000); }
  }
  window.App.renderPairing = function (s) {
    if (s.paired && forgotten) { forgotten = false; }
    render(s, false);
  };
})();
</script>
</body>
</html>
"""
