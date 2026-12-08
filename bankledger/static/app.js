// Bank statement ledger app. Plain JavaScript, no build step. Talks only to the server on this computer.
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const VERDICT = {ties: "Ties out", fails: "Does not tie out", partial: "Partly checked"};
const MARK = {ok: "agrees", fail: "fails", missing: "not printed", warn: "look at this"};
const ROLE_SHORT = {date: "Date", value_date: "Value date", description: "Description", reference: "Reference",
  debit: "Debit", credit: "Credit", amount: "Amount", drcr: "Dr/Cr", balance: "Balance", ignore: "Not used"};
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
let INFO = null;
const QUEUE = {};   // account slug -> list of dropped files waiting or done (kept while the page is open)

function money(p) {            // paise -> 1,23,456.78
  if (p === null || p === undefined) return "";
  const neg = p < 0; p = Math.abs(p);
  let w = String(Math.floor(p / 100)), f = String(p % 100).padStart(2, "0");
  if (w.length > 3) { let head = w.slice(0, -3), tail = w.slice(-3), parts = [];
    while (head.length > 2) { parts.unshift(head.slice(-2)); head = head.slice(0, -2); }
    if (head) parts.unshift(head); w = parts.concat([tail]).join(","); }
  return (neg ? "-" : "") + w + "." + f;
}
function dmy(iso) { return iso ? iso.split("-").reverse().join("-") : ""; }
function period(from, to) {
  if (!from || from === "unknown") return "Unknown period";
  const [y1, m1] = from.split("-"), [y2, m2, d2] = to.split("-");
  if (y1 === y2 && m1 === m2) return `${MONTHS[+m1 - 1]} ${y1}`;
  return `${dmy(from)} to ${dmy(to)}`;
}
async function api(path, body) {
  const opt = body === undefined ? {} : {method: "POST", headers: {"Content-Type": "application/json", "X-Bankledger": "1"}, body: JSON.stringify(body)};
  const r = await fetch("/api/" + path, opt);
  const j = await r.json();
  if (!r.ok) { const e = new Error(j.error || "Something went wrong."); e.data = j; throw e; }
  return j;
}
async function upload(file) {
  const r = await fetch("/api/upload", {method: "POST", headers: {"X-Bankledger": "1", "X-Filename": encodeURIComponent(file.name)}, body: file});
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || "Upload failed.");
  return j;
}
function sample(on) { $("#sampleband").hidden = !on; }
function err(e) { return `<div class="msg bad" role="alert">${esc(e.message || e)}</div>`; }
function setMain(html) { $("#app").innerHTML = html; window.scrollTo(0, 0); }
function nav(which) { $$(".top nav a").forEach((a) => a.classList.toggle("on", a.id === "nav-" + which)); }

// ------------------------------------------------------------------ router
async function route() {
  const h = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  try {
    if (!INFO) INFO = await api("info");
    const acc = await api("accounts");
    sample(acc.samples);
    $("#foot").innerHTML = `Version ${esc(INFO.version)}. Your data folder: <code>${esc(acc.data)}</code>. Passwords are never saved.`;
    if (!h.length) return home(acc);
    if (h[0] === "samples") return await samplesPage();
    if (h[0] === "new") return newAccount();
    if (h[0] === "a" && h.length === 2) return await accountPage(h[1]);
    if (h[0] === "a" && h[2] === "setup") return await setupPage(h[1], h[3]);
    if (h[0] === "a" && h[2] === "s") return await statementPage(h[1], h[3]);
    location.hash = "#/";
  } catch (e) { setMain(err(e) + `<p><a href="#/">Back to accounts</a></p>`); }
}
window.addEventListener("hashchange", route);
window.addEventListener("load", route);

// ------------------------------------------------------------------ home
function home(acc) {
  nav("home");
  const list = acc.accounts;
  if (!list.length) {
    return setMain(`<div class="rowh"><h1>Bank accounts</h1></div>
      <div class="empty"><h2>Turn bank statement PDFs into a ledger you can trust</h2>
      <ol><li><b>Add a bank account</b> once: a name, the bank, and the Tally ledger it goes to.</li>
      <li><b>Drop in its statement PDFs</b>, one month or many. Type the password if the PDF has one.</li>
      <li>The first time, <b>check how the columns were read</b>, on the real page. Next month needs no setup.</li>
      <li><b>See the proof</b>: opening balance plus credits minus debits must equal the closing balance, and every row's balance must follow.</li>
      <li><b>Export</b> to Excel, CSV or a Tally import file, with a check report.</li></ol>
      <p><a class="btn" href="#/new">Add a bank account</a> &nbsp; <a class="btn ghost" href="#/samples" id="try">Try the sample statements</a></p>
      <p class="sub">Version 0.1 reads PDFs with text (the kind you download from net banking), not scanned paper.</p></div>`);
  }
  setMain(`<div class="rowh"><h1>Bank accounts</h1><a class="btn ghost" href="#/samples">Sample statements</a><a class="btn" href="#/new">Add a bank account</a></div>
    <div class="accounts">${list.map(card).join("")}</div>`);
}
function card(a) {
  if (a.error) return `<div class="acct"><h2>${esc(a.name)}</h2><div class="msg bad">${esc(a.error)}</div></div>`;
  const chips = a.statements.map((s) => `<a class="mchip ${s.verdict}" href="#/a/${a.slug}/s/${s.id}" title="${esc(VERDICT[s.verdict])}">${esc(period(s.period_from, s.period_to))}${s.verdict === "fails" ? " - fails" : ""}</a>`).join("");
  const last = a.statements[a.statements.length - 1];
  return `<div class="acct"><div style="display:flex;gap:8px;align-items:center"><h2>${esc(a.name)}</h2>${a.sample ? '<span class="tagsample">sample</span>' : ""}</div>
    <div class="g">${esc(a.bank || "Bank not named")}${a.last4 ? ` &middot; ending ${esc(a.last4)}` : ""} &middot; Tally ledger: ${esc(a.ledger)}</div>
    <div class="g">${a.layout ? `Layout approved ${esc(dmy(a.layout.approved))}` : "No layout yet: the first statement sets it up."}</div>
    <div class="chips">${chips || '<span class="g">No statements yet.</span>'}</div>
    ${last ? `<div class="g">Last closing balance: <b>${money(last.closing_printed ?? last.closing_computed)}</b></div>` : ""}
    <div class="btns"><a class="btn small" href="#/a/${a.slug}">Open</a></div></div>`;
}

// ------------------------------------------------------------------ samples
async function samplesPage() {
  nav("samples");
  const s = await api("samples", {});
  sample(true);
  const rows = s.files.map((f) => `<tr><td><code>${esc(f.file)}</code></td><td>${esc(f.bank)}</td><td>${esc(f.holder)}${f.account ? ` <span class="g">${esc(f.account)}</span>` : ""}</td>
    <td>${f.scanned ? "Scanned copy (pictures only)" : `${f.pages} pages, ${f.rows} rows`}</td>
    <td>${f.password ? `Password <code>${esc(f.password)}</code>` : ""}${f.planted.length ? `Row ${f.planted.join(", ")} has a wrong printed balance, planted on purpose` : ""}${f.scanned ? "Shows the message for scanned PDFs" : ""}</td></tr>`).join("");
  setMain(`<div class="crumbs"><a href="#/">Accounts</a></div><div class="rowh"><h1>Sample statements</h1><a class="btn" href="#/new">Add a bank account</a></div>
    <p class="sub">Invented statements from five invented banks, in five different layouts. Every page says SAMPLE DATA. They are in this folder on your computer:<br><code>${esc(s.folder)}</code></p>
    <table class="hist samplefiles"><tr><th>File</th><th>Bank</th><th>Account holder</th><th>Size</th><th>Note</th></tr>${rows}</table>
    <div class="msg note">To try the whole job: <b>Add a bank account</b> (for example "Tamarind Lane current account", bank "Peacock Sample Bank", ending 4471), then drop <code>peacock_2026-10.pdf</code> on it. Each account page also has buttons that read the sample files for its bank.</div>`);
}

// ------------------------------------------------------------------ new account
function newAccount() {
  nav("home");
  setMain(`<div class="crumbs"><a href="#/">Accounts</a></div><h1>Add a bank account</h1>
    <p class="sub">Once per account. Its statements, its bank layout and its past months are kept together.</p>
    <form class="form" id="f" autocomplete="off">
      <div class="f"><label for="name">Account name</label><input id="name" required placeholder="Current account 4471"><span class="hint">Any name you will recognise.</span></div>
      <div class="f"><label for="bank">Bank</label><input id="bank" placeholder="Name of the bank"></div>
      <div class="f"><label for="last4">Last 4 digits of the account number</label><input id="last4" inputmode="numeric" maxlength="4" placeholder="4471"><span class="hint">Optional. Used to warn you if a statement is for another account.</span></div>
      <div class="f"><label for="ledger">Bank ledger name in Tally</label><input id="ledger" placeholder="Same as the account name"><span class="hint">Exactly as it is in Tally.</span></div>
      <div class="f"><label for="other">Other ledger for each entry</label><input id="other" placeholder="Suspense A/c"><span class="hint">Entries go here for you to sort in Tally.</span></div>
      <div class="f"><label for="company">Tally company</label><input id="company" placeholder="Optional"><span class="hint">Leave empty to import into the company open in Tally.</span></div>
    </form>
    <div id="m"></div><p><button class="btn" id="save">Save the account</button> &nbsp; <a href="#/">Cancel</a></p>`);
  $("#save").onclick = async () => {
    try {
      const a = await api("accounts", {name: $("#name").value, bank: $("#bank").value, last4: $("#last4").value,
        ledger: $("#ledger").value, other_ledger: $("#other").value, company: $("#company").value});
      location.hash = `#/a/${a.slug}`;
    } catch (e) { $("#m").innerHTML = err(e); }
  };
}

// ------------------------------------------------------------------ account page
async function accountPage(slug) {
  nav("home");
  const a = await api(`accounts/${slug}`);
  if (a.sample) sample(true);
  let samples = null;
  if (INFO && (await api("info")).samples) {
    const s = await api("samples");
    const mine = s.files.filter((f) => a.bank && f.bank.toLowerCase() === a.bank.toLowerCase());
    if (mine.length) samples = mine;
  }
  const hist = a.statements.slice().reverse().map((s) => `<tr><td><a href="#/a/${slug}/s/${s.id}">${esc(period(s.period_from, s.period_to))}</a></td>
    <td>${esc(s.file)}</td><td class="num">${s.rows}</td><td><span class="ck ${s.verdict === "ties" ? "ok" : (s.verdict === "fails" ? "" : "unchecked")}" ${s.verdict === "fails" ? 'style="background:var(--ink);color:var(--sheet)"' : ""}>${esc(VERDICT[s.verdict])}</span>${s.rows_failed ? ` ${s.rows_failed} row${s.rows_failed > 1 ? "s" : ""}` : ""}</td>
    <td class="num">${money(s.opening)}</td><td class="num">${money(s.closing_printed ?? s.closing_computed)}</td>
    <td>${s.follows === undefined ? "" : (s.follows ? "Yes, follows on" : "<b>No: a statement may be missing</b>")}</td></tr>`).join("");
  setMain(`<div class="crumbs"><a href="#/">Accounts</a></div>
    <div class="rowh"><h1>${esc(a.name)}</h1>${a.sample ? '<span class="tagsample">sample</span>' : ""}</div>
    <p class="sub">${esc(a.bank || "Bank not named")}${a.last4 ? ` &middot; ending ${esc(a.last4)}` : ""} &middot; Tally ledger <b>${esc(a.ledger)}</b>, other ledger <b>${esc(a.other_ledger)}</b> &middot;
      ${a.layout ? `Layout "${esc(a.layout.name)}", approved ${esc(dmy(a.layout.approved))}` : "No layout yet"}</p>
    <h2>Add statements</h2>
    <div id="dz"></div>
    ${samples ? `<div class="msg note"><b>Sample files for this bank:</b> ${samples.map((f) => `<button class="btn small ghost samplebtn" data-f="${esc(f.file)}">Read ${esc(f.file)}</button>`).join(" ")}</div>` : ""}
    <div class="queue" id="queue"></div>
    <h2>Statements</h2>
    ${hist ? `<table class="hist"><tr><th>Period</th><th>File</th><th>Rows</th><th>Result</th><th>Opening</th><th>Closing</th><th>Follows the one before</th></tr>${hist}</table>` : '<p class="sub">None yet. Drop the first statement above.</p>'}`);
  const dz = $("#dz");
  dz.classList.add("drop");
  dz.innerHTML = `<button class="btn" type="button">Choose statement PDFs</button><p>or drop one or many PDF statements here. Locked PDFs ask for their password.</p><input type="file" multiple accept=".pdf,application/pdf">`;
  const input = $("input", dz);
  $("button", dz).onclick = () => input.click();
  const add = async (files) => {
    const batch = ++BATCH;
    for (const f of files) {
      const item = {name: f.name, state: "uploading", batch, single: files.length === 1};
      queue(slug).push(item); drawQueue(slug);
      try { Object.assign(item, await upload(f), {state: "waiting"}); } catch (e) { Object.assign(item, {state: "stop", message: e.message}); }
      drawQueue(slug);
    }
    runQueue(slug);
  };
  input.onchange = () => add([...input.files]);
  dz.ondragover = (e) => { e.preventDefault(); dz.classList.add("over"); };
  dz.ondragleave = () => dz.classList.remove("over");
  dz.ondrop = (e) => { e.preventDefault(); dz.classList.remove("over"); add([...e.dataTransfer.files]); };
  $$(".samplebtn").forEach((b) => b.onclick = async () => {
    const item = {name: b.dataset.f, state: "uploading", batch: ++BATCH, single: true};
    queue(slug).push(item); drawQueue(slug);
    Object.assign(item, await api(`accounts/${slug}/sample`, {file: b.dataset.f}), {state: "waiting"});
    runQueue(slug);
  });
  drawQueue(slug);
  runQueue(slug);
}
function queue(slug) { return (QUEUE[slug] = QUEUE[slug] || []); }
function drawQueue(slug) {
  const el = $("#queue");
  if (!el) return;
  el.innerHTML = queue(slug).map((it, i) => {
    const st = {
      uploading: '<span class="spin"></span> Copying to the app',
      waiting: "Waiting",
      reading: '<span class="spin"></span> Reading the PDF',
      setup: "Waiting for you to check its columns",
      password: esc(it.message), wrong_password: esc(it.message),
      done: it.statement ? `${esc(period(it.statement.period_from, it.statement.period_to))}: ${it.statement.rows.length} rows. <b>${esc(VERDICT[it.statement.proof.verdict])}</b>${it.how === "known" ? " (read with the layout you approved before)" : ""}` : "",
      stop: esc(it.message),
    }[it.state] || esc(it.state);
    const cls = it.state === "done" ? (it.statement.proof.verdict === "fails" ? "fails" : "done") : (["stop"].includes(it.state) ? "stop" : (it.state.includes("password") ? "lock" : ""));
    const pw = it.state.includes("password") ? `<div class="pwrow"><input type="password" id="pw${i}" placeholder="PDF password" autocomplete="off"><button class="btn small" data-i="${i}">Open</button>
      <small>Used once to open the file. Not saved anywhere.</small></div>` : "";
    const open = it.state === "done" ? `<a class="btn small" href="#/a/${slug}/s/${it.statement.id}">Open</a>` : (it.state === "setup" ? `<a class="btn small" href="#/a/${slug}/setup/${it.job}">Check the columns</a>` : "");
    return `<div class="qi ${cls}"><span class="nm">${esc(it.name)}</span><span class="st">${st}</span>${open}${pw}</div>`;
  }).join("");
  $$(".pwrow button", el).forEach((b) => {
    const i = +b.dataset.i, inp = $(`#pw${i}`);
    const go = () => { const it = queue(slug)[i]; it.state = "waiting"; it.pw = inp.value; inp.value = ""; drawQueue(slug); runQueue(slug); };
    b.onclick = go; inp.onkeydown = (e) => { if (e.key === "Enter") go(); };
    if (!$("input:focus")) inp.focus();
  });
}
let RUNNING = false, BATCH = 0;
async function runQueue(slug) {
  if (RUNNING) return;
  RUNNING = true;
  try {
    for (const it of queue(slug)) {
      if (it.state !== "waiting") continue;
      if (queue(slug).some((x) => x.state === "setup")) break;   // one layout at a time
      it.state = "reading"; drawQueue(slug);
      const pw = it.pw; delete it.pw;
      let r;
      try { r = await api(`accounts/${slug}/read`, {token: it.token, password: pw || null}); }
      catch (e) { Object.assign(it, {state: "stop", message: e.message}); drawQueue(slug); continue; }
      if (r.status === "done") { Object.assign(it, {state: "done", statement: r.statement, how: r.how}); }
      else if (r.status === "setup") { Object.assign(it, {state: "setup", job: r.job, reason: r.reason}); drawQueue(slug); location.hash = `#/a/${slug}/setup/${r.job}`; return; }
      else if (r.status === "password" || r.status === "wrong_password") { Object.assign(it, {state: r.status, message: r.message}); }
      else { Object.assign(it, {state: "stop", message: r.message}); }
      drawQueue(slug);
    }
    const one = queue(slug).find((x) => x.single && x.state === "done" && !x.shown);
    if (one) { one.shown = true; location.hash = `#/a/${slug}/s/${one.statement.id}`; }
  } finally { RUNNING = false; }
}

// ------------------------------------------------------------------ column setup on the real page
async function setupPage(slug, job) {
  nav("home");
  const P = await api(`jobs/${job}`);
  const a = await api(`accounts/${slug}`);
  if (a.sample) sample(true);
  const T = P.template;
  let sel = -1, adding = false, timer = null;
  const roleOpts = Object.keys(ROLE_SHORT).map((r) => `<option value="${r}">${esc(INFO.roles[r])}</option>`).join("");
  const fmtOpts = INFO.date_formats.map(([f, ex]) => `<option value="${esc(f)}">${esc(ex)}</option>`).join("");
  const item = queue(slug).find((x) => x.job === job);
  setMain(`<div class="crumbs"><a href="#/">Accounts</a> / <a href="#/a/${slug}">${esc(a.name)}</a></div>
    <div class="steps"><span class="on">1. Check the columns</span><span>2. Rows and proof</span><span>3. Export</span></div>
    <div class="rowh"><h1>Check the columns</h1></div>
    <p class="sub"><b>${esc(P.file)}</b>: ${esc((item && item.reason) || "First statement in this layout.")} This is page ${P.page} as the bank printed it. Each shaded band is one column. Drag a green line to move a column edge; set what each column holds on the left. The rows read with these columns, and whether they tie out, update on the right.</p>
    ${P.notes.length ? `<div class="msg note">${P.notes.map(esc).join("<br>")}</div>` : ""}
    <div class="pagebox" id="pb"><div class="pagein" id="pi"><img id="pimg" src="/img/job/${job}/${P.page}" alt="Page ${P.page} of the statement"></div></div>
    <p class="sub" style="margin-top:6px">Scroll the page to see more rows. <button class="link" id="addcol">Split a column</button> &middot; hover a line and click &times; to join two columns.</p>
    <div class="setup">
      <div>
        <table class="cols" id="cols"></table>
        <div class="f" style="margin-top:10px"><label for="dfmt">Dates look like</label><select id="dfmt">${fmtOpts}</select></div>
        <label class="sw"><input type="checkbox" class="switch" id="dfill"> Dates are in merged cells (one date for several rows)</label>
        <label class="sw"><input type="checkbox" class="switch" id="dabove"> The description starts above the line with the amounts</label>
        <p class="sub" style="margin:-4px 0 10px 52px">Some banks print the date and amounts on the last line of each row. Set by itself from this statement; flip it if the descriptions on the right sit one row off.</p>
        <div class="f"><label for="lname">Name of this layout</label><input id="lname" value="${esc((a.bank || a.name) + " layout")}"></div>
      </div>
      <div><div class="prev" id="prev"><span class="spin"></span> Reading</div>
        <div id="m"></div>
        <p><button class="btn" id="ok">These columns are right. Save the layout and read the statement</button></p>
        <p class="sub">The layout is saved for this account. Next month's statement from this bank is read with it straight away.</p></div>
    </div>`);
  $("#dfmt").value = T.date_format || "%d/%m/%Y";
  $("#dfill").checked = T.date_fill === "cells";
  $("#dabove").checked = !!T.desc_above;
  const img = $("#pimg"), pi = $("#pi"), pb = $("#pb");
  const margin = 14;
  let S = 1, X0 = 0;
  function layout() {
    const W = pb.clientWidth;
    X0 = Math.min(...T.columns.map((c) => c.x0)) - margin;
    const X1 = Math.max(...T.columns.map((c) => c.x1)) + margin;
    S = W / (X1 - X0);
    img.style.width = (P.page_width * S) + "px";
    pi.style.marginLeft = (-X0 * S) + "px";
    pi.style.width = (P.page_width * S) + "px";
    draw();
    if (!layout.done) { pb.scrollTop = Math.max(0, P.header.top * S - 30); layout.done = true; }
  }
  function draw() {
    $$(".band,.edge,.hband", pi).forEach((e) => e.remove());
    const hb = document.createElement("div");
    hb.className = "hband";
    hb.style.top = (P.header.top - 2) * S + "px"; hb.style.height = (P.header.bottom - P.header.top + 4) * S + "px";
    pi.appendChild(hb);
    T.columns.forEach((c, i) => {
      const b = document.createElement("div");
      b.className = "band" + (c.role === "ignore" ? " ign" : (i % 2 ? " alt" : "")) + (i === sel ? " sel" : "");
      b.style.left = c.x0 * S + "px"; b.style.width = (c.x1 - c.x0) * S + "px";
      b.innerHTML = `<span class="bandtag ${c.role === "ignore" ? "ign" : ""}" data-i="${i}">${esc(ROLE_SHORT[c.role])}</span>`;
      pi.appendChild(b);
    });
    T.columns.forEach((c, i) => {
      if (i === 0) return;
      const e = document.createElement("div");
      e.className = "edge"; e.style.left = c.x0 * S + "px"; e.dataset.i = i;
      e.title = "Drag to move this column edge";
      e.innerHTML = `<div class="x" title="Join these two columns">&times;</div>`;
      pi.appendChild(e);
    });
    $$(".bandtag", pi).forEach((t) => t.onclick = () => { sel = +t.dataset.i; draw(); drawCols(); });
    $$(".edge", pi).forEach((e) => {
      const i = +e.dataset.i;
      $(".x", e).onmousedown = (ev) => ev.stopPropagation();
      $(".x", e).onclick = (ev) => { ev.stopPropagation(); const L = T.columns[i - 1], R = T.columns[i];
        L.x1 = R.x1; if (L.role === "ignore") L.role = R.role; T.columns.splice(i, 1); sel = -1; draw(); drawCols(); later(); };
      e.onmousedown = (ev) => {
        ev.preventDefault(); e.classList.add("drag");
        const move = (m) => {
          const x = (m.clientX - pi.getBoundingClientRect().left) / S;
          const lo = T.columns[i - 1].x0 + 4, hi = T.columns[i].x1 - 4;
          const nx = Math.max(lo, Math.min(hi, x));
          T.columns[i - 1].x1 = nx; T.columns[i].x0 = nx; e.style.left = nx * S + "px";
          const bands = $$(".band", pi);
          bands[i - 1].style.width = (nx - T.columns[i - 1].x0) * S + "px";
          bands[i].style.left = nx * S + "px"; bands[i].style.width = (T.columns[i].x1 - nx) * S + "px";
        };
        const up = () => { document.removeEventListener("mousemove", move); document.removeEventListener("mouseup", up); e.classList.remove("drag"); later(); };
        document.addEventListener("mousemove", move); document.addEventListener("mouseup", up);
      };
    });
  }
  function drawCols() {
    $("#cols").innerHTML = `<tr><td colspan="2" class="sub" style="font-size:12px">Column (heading on the page) and what it holds</td></tr>` +
      T.columns.map((c, i) => `<tr class="${i === sel ? "sel" : ""}"><td class="lab">${i + 1}. ${esc(c.label || "(no heading)")}</td>
      <td><select class="role" data-i="${i}">${roleOpts}</select></td></tr>`).join("");
    $$("#cols select").forEach((s) => { s.value = T.columns[+s.dataset.i].role;
      s.onfocus = () => { sel = +s.dataset.i; draw(); };
      s.onchange = () => { T.columns[+s.dataset.i].role = s.value; draw(); later(); }; });
  }
  pi.onclick = (ev) => {
    if (!adding) return;
    const x = (ev.clientX - pi.getBoundingClientRect().left) / S;
    const i = T.columns.findIndex((c) => c.x0 + 4 < x && x < c.x1 - 4);
    if (i < 0) return;
    const c = T.columns[i];
    T.columns.splice(i + 1, 0, {role: "ignore", label: "", x0: x, x1: c.x1});
    c.x1 = x; adding = false; pi.classList.remove("adding"); $("#addcol").textContent = "Split a column";
    draw(); drawCols(); later();
  };
  $("#addcol").onclick = () => { adding = !adding; pi.classList.toggle("adding", adding); $("#addcol").textContent = adding ? "Click on the page where the new column edge goes" : "Split a column"; };
  $("#dfmt").onchange = later; $("#dfill").onchange = later; $("#dabove").onchange = later;
  function current() { return {...T, date_format: $("#dfmt").value, date_fill: $("#dfill").checked ? "cells" : "previous", desc_above: $("#dabove").checked}; }
  function later() { clearTimeout(timer); timer = setTimeout(preview, 250); }
  async function preview() {
    try { showPrev(await api(`jobs/${job}/preview`, {template: current()})); }
    catch (e) { $("#prev").innerHTML = err(e); }
  }
  function showPrev(r) {
    if (r.problems && r.problems.length) { $("#prev").innerHTML = `<div class="msg bad">${r.problems.map(esc).join("<br>")}</div>`; return; }
    const p = r.proof;
    const fail = p.checks.filter((c) => c.status === "fail");
    $("#prev").innerHTML = `<p class="bigline"><b>${r.count}</b> rows read. <span class="verdict ${p.verdict}" style="font-size:20px;padding:1px 10px">${esc(VERDICT[p.verdict])}</span></p>
      <p class="sub" style="margin:0 0 8px">Running balance agrees on ${p.rows_ok} of ${r.count} rows. Opening ${money(p.opening)} + credits ${money(p.credits)} - debits ${money(p.debits)} = ${money(p.closing_computed)}; printed closing ${money(p.closing_printed) || "not found"}.</p>
      ${fail.length ? `<div class="msg bad">${fail.map((c) => `<b>${esc(c.title)}:</b> ${esc(c.detail)}`).join("<br>")}</div>` : ""}
      ${r.notes_rows ? `<div class="msg note"><b>${r.notes_rows} row${r.notes_rows > 1 ? "s have" : " has"} a note about the description.</b> They are marked after you save.</div>` : ""}
      <p class="sub" style="margin:0 0 6px">The proof checks the money, not the words. Read a few descriptions against the page.</p>
      <table><tr><th>Date</th><th>Description</th><th>Debit</th><th>Credit</th><th>Balance</th></tr>
      ${r.rows.map((x) => `<tr class="${x.status === "fail" ? "fail" : ""}"><td class="d">${esc(dmy(x.date))}</td><td>${esc(x.description)}${x.note ? `<div class="rnote">${esc(x.note)}</div>` : ""}</td><td class="n">${x.debit ? money(x.debit) : ""}</td><td class="n">${x.credit ? money(x.credit) : ""}</td><td class="n">${money(x.balance)}</td></tr>`).join("")}</table>
      <p class="sub" style="margin:6px 0 0">First ${r.rows.length} of ${r.count} rows.</p>`;
  }
  $("#ok").onclick = async () => {
    $("#ok").disabled = true; $("#m").innerHTML = '<p><span class="spin"></span> Saving and reading</p>';
    try {
      const r = await api(`jobs/${job}/confirm`, {template: current(), name: $("#lname").value});
      if (item) Object.assign(item, {state: "done", statement: r.statement, how: r.how});
      const rest = queue(slug).some((x) => x.state === "waiting");
      location.hash = rest ? `#/a/${slug}` : `#/a/${slug}/s/${r.statement.id}`;
      if (item) item.shown = true;
    } catch (e) { $("#m").innerHTML = err(e); $("#ok").disabled = false; }
  };
  drawCols();
  if (img.complete) layout(); else img.onload = layout;
  window.onresize = () => { if ($("#pb")) layout(); };
  showPrev(P);
}

// ------------------------------------------------------------------ statement: proof, rows, export
async function statementPage(slug, sid) {
  nav("home");
  const s = await api(`accounts/${slug}/statements/${sid}`);
  if (s.account.sample) sample(true);
  const p = s.proof, v = p.verdict;
  const failing = p.rows.filter((r) => r.status === "fail");
  const byN = Object.fromEntries(s.rows.map((r) => [r.n, r]));
  const noted = s.rows.filter((r) => r.note);
  let filter = failing.length ? "fail" : "all";
  const eqBad = p.closing_printed !== null && p.closing_computed !== p.closing_printed;
  setMain(`<div class="crumbs"><a href="#/">Accounts</a> / <a href="#/a/${slug}">${esc(s.account.name)}</a></div>
    <div class="steps"><span>1. Columns</span><span class="on">2. Rows and proof</span><span>3. Export</span></div>
    <div class="rowh"><h1>${esc(period(s.period_from, s.period_to))}</h1><span class="verdict ${v}">${esc(VERDICT[v])}</span></div>
    <p class="sub">${esc(s.file)} &middot; ${s.pages} pages &middot; ${s.rows.length} rows &middot; read in ${s.seconds} s${s.how === "known" ? ` with the layout "${esc(s.template.name)}" approved ${esc(dmy(s.template.approved))}` : ""}${s.encrypted ? " &middot; was locked; the password was not saved" : ""}</p>
    <div class="proof"><h2>The proof</h2>
      <div class="eq"><div><span>Opening balance</span><b>${money(p.opening)}</b></div>
        <div><span>+ Credits (${p.n_credits} rows)</span><b>${money(p.credits)}</b></div>
        <div><span>- Debits (${p.n_debits} rows)</span><b>${money(p.debits)}</b></div>
        <div class="res ${eqBad ? "bad" : ""}"><span>= Worked out closing</span><b>${money(p.closing_computed)}</b></div>
        <div><span>Printed closing</span><b>${p.closing_printed === null ? "not printed" : money(p.closing_printed)}</b></div></div>
      <p class="sub" style="margin:0 0 8px">The proof checks the money. It does not check descriptions: look them over the first time you use a bank.</p>
      <ul class="checklist">${p.checks.map((c) => `<li><span class="mk ${c.status}">${MARK[c.status] || c.status}</span><span><b>${esc(c.title)}</b>${esc(c.detail)}</span></li>`).join("")}</ul>
    </div>
    ${failing.length ? `<h2>Rows that fail (${failing.length})</h2>${failing.map((f) => { const r = byN[f.n]; return `<div class="failcard"><h3>Row ${r.n}, page ${r.page}, ${esc(dmy(r.date))}: ${esc(r.description)}</h3>
      <div class="why">${esc(f.reason)}</div><img src="/img/row/${slug}/${sid}/${r.n}" alt="Row ${r.n} on page ${r.page}"></div>`; }).join("")}` : ""}
    <div class="exportbox ${v === "fails" ? "blocked" : ""}" id="exp"></div>
    <div class="tabs" id="tabs"></div>
    <table class="rows" id="rows"></table>`);
  drawTabs(); drawRows(); drawExport();
  function drawTabs() {
    $("#tabs").innerHTML = `<button class="tab ${filter === "all" ? "on" : ""}" data-f="all">All rows (${s.rows.length})</button>
      <button class="tab ${filter === "fail" ? "on" : ""}" data-f="fail">Rows that fail (${failing.length})</button>
      ${noted.length ? `<button class="tab ${filter === "note" ? "on" : ""}" data-f="note">Descriptions to look over (${noted.length})</button>` : ""}<span class="sub">Click a row to see it on the page.</span>`;
    $$("#tabs .tab").forEach((t) => t.onclick = () => { filter = t.dataset.f; drawTabs(); drawRows(); });
  }
  function drawRows() {
    const st = Object.fromEntries(p.rows.map((r) => [r.n, r]));
    const list = s.rows.filter((r) => filter === "all" || (filter === "note" ? !!r.note : st[r.n].status === "fail"));
    $("#rows").innerHTML = `<tr><th>#</th><th>Date</th><th>Description</th><th>Reference</th><th class="num">Debit</th><th class="num">Credit</th><th class="num">Balance</th><th>Page</th><th>Check</th></tr>` +
      list.map((r) => { const x = st[r.n]; return `<tr class="${x.status === "fail" ? "fail" : ""}" data-n="${r.n}"><td>${r.n}</td><td style="white-space:nowrap">${esc(dmy(r.date))}</td><td>${esc(r.description)}${r.note ? `<div class="rnote">${esc(r.note)}</div>` : ""}</td><td>${esc(r.reference)}</td>
        <td class="n">${r.debit ? money(r.debit) : ""}</td><td class="n">${r.credit ? money(r.credit) : ""}</td><td class="n">${money(r.balance)}</td><td>${r.page}</td>
        <td><span class="ck ${x.status}">${x.status === "ok" ? "agrees" : (x.status === "fail" ? "fails" : "not checked")}</span>${r.note ? ' <span class="ck look">look</span>' : ""}</td></tr>`; }).join("") +
      (list.length ? "" : `<tr><td colspan="9" class="sub">No rows here.</td></tr>`);
    $$("#rows tr[data-n]").forEach((tr) => tr.onclick = () => {
      const nx = tr.nextElementSibling;
      if (nx && nx.classList.contains("cropline")) { nx.remove(); return; }
      const c = document.createElement("tr"); c.className = "cropline";
      c.innerHTML = `<td colspan="9"><img src="/img/row/${slug}/${sid}/${tr.dataset.n}" alt="Row ${tr.dataset.n} on the page"></td>`;
      tr.after(c);
    });
  }
  function drawExport() {
    const a = s.account;
    const blocked = v === "fails";
    $("#exp").innerHTML = `<h2>Export</h2>
      ${blocked ? `<div class="msg bad"><b>This statement does not tie out.</b> Exports are stopped, so rows that do not add up do not go into your books by mistake. Check the rows above against the paper statement. If you still want the files, every failing row is marked in them.</div>
        <label class="sw"><input type="checkbox" class="switch" id="withf"> Export with failures marked</label>` :
        `<p class="sub" style="margin:0">${v === "ties" ? "Every check agrees." : "Nothing failed, but not everything could be checked (see the proof above)."} Each file has a check status on every row.</p>`}
      <div class="tally"><div class="f"><label for="tl">Bank ledger in Tally</label><input id="tl" value="${esc(a.ledger)}"></div>
        <div class="f"><label for="to">Other ledger</label><input id="to" value="${esc(a.other_ledger)}"></div>
        <div class="f"><label for="tc">Tally company (optional)</label><input id="tc" value="${esc(a.company)}"></div></div>
      <div class="btns"><button class="btn xb" data-k="xlsx">Excel</button><button class="btn xb" data-k="csv">CSV</button>
        <button class="btn xb" data-k="tally">Tally import file (XML)</button><button class="btn ghost xb" data-k="report">Check report</button></div>
      <p class="sub" style="margin:0">The Tally file is written here for you to import (Gateway of Tally, Import, Vouchers). The tool never posts into Tally. The ledgers must already exist there.</p>
      <div id="xm"></div><div class="files" id="xf">${s.exports.map((n) => `<a href="/files/${slug}/${sid}/${encodeURIComponent(n)}" ${n.endsWith(".html") ? 'target="_blank"' : ""}>${esc(n)}</a>`).join("")}</div>`;
    const sync = () => $$(".xb").forEach((b) => b.disabled = blocked && !$("#withf").checked);
    if (blocked) $("#withf").onchange = sync;
    sync();
    $$(".xb").forEach((b) => b.onclick = async () => {
      $("#xm").innerHTML = '<p><span class="spin"></span> Writing</p>';
      try {
        const r = await api(`accounts/${slug}/statements/${sid}/export`, {kind: b.dataset.k, with_failures: blocked && $("#withf").checked,
          ledger: $("#tl").value, other_ledger: $("#to").value, company: $("#tc").value});
        $("#xm").innerHTML = `<div class="msg ok">Written: <b>${esc(r.name)}</b>. Saved in this statement's folder: <code>${esc(r.path)}</code></div>`;
        $$("#xf a").forEach((x) => x.classList.remove("new"));
        if (!$$("#xf a").some((x) => x.textContent === r.name)) $("#xf").insertAdjacentHTML("afterbegin", `<a class="new" href="${r.url}" ${r.name.endsWith(".html") ? 'target="_blank"' : ""}>${esc(r.name)}</a>`);
        else $$("#xf a").find((x) => x.textContent === r.name).classList.add("new");
      } catch (e) { $("#xm").innerHTML = err(e); }
    });
  }
}
