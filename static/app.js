const $ = (id) => document.getElementById(id);
let CATALOG = null;
let AUDIT = null;

const GROUPS = [["major", "Major core"], ["math", "Math"], ["sci", "Science/math electives"],
  ["elective", "Concentration electives"], ["ge", "General Education"]];
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const shortTitle = (t) => t.replace(/^GE \w+: /, "");
const titleOf = (code) => (CATALOG.courses.find((c) => c.code === code) || {}).title || "";

async function loadCatalog() {
  const res = await fetch("/api/catalog");
  CATALOG = await res.json();
  $("concentration").innerHTML = Object.entries(CATALOG.concentrations)
    .map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("");
  $("completed").innerHTML = GROUPS.map(([type, label]) => {
    const items = CATALOG.courses.filter((c) => c.type === type)
      .map((c) => `<label><input type="checkbox" value="${esc(c.code)}"> <b class="code">${esc(c.code)}</b> <span class="t">${esc(shortTitle(c.title))}</span></label>`)
      .join("");
    return `<div class="group">${label}</div>${items}`;
  }).join("");
}

// ------------------------------------------------------------------ degree audit import
$("auditFile").addEventListener("change", async () => {
  const file = $("auditFile").files[0];
  if (!file) return;
  $("auditStatus").textContent = "Reading audit…";
  const body = new FormData();
  body.append("audit", file);
  try {
    const res = await fetch("/api/audit", { method: "POST", body });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || res.statusText);
    AUDIT = data;
    applyAudit();
    $("auditStatus").textContent = "✓ Audit imported. Review your profile, then build your roadmap.";
  } catch (err) {
    AUDIT = null;
    $("auditStatus").textContent = "";
    $("auditSummary").innerHTML = `<div class="errors">${esc(err.message)}</div>`;
  }
});

$("countIP").addEventListener("change", () => { if (AUDIT) applyAudit(); });

function applyAudit() {
  const v = AUDIT[$("countIP").checked ? "with_in_progress" : "without_in_progress"];
  fillForm(v.student);
  renderAudit(v.report);
  $("results").innerHTML = '<div class="empty">Click <b>Build my roadmap</b> to plan the rest of your degree.</div>';
}

function fillForm(s) {
  $("concentration").value = s.concentration;
  const [season, year] = s.start_term.split(" ");
  $("season").value = season === "Fall" ? "Fall" : "Spring";
  $("year").value = year;
  $("years").value = s.target_years;
  $("other").value = s.transfer_units;
  const done = new Set(s.completed);
  document.querySelectorAll("#completed input").forEach((i) => { i.checked = done.has(i.value); });
}

function list(items, empty = "None") {
  return items.length ? `<ul>${items.map((x) => `<li>${x}</li>`).join("")}</ul>` : `<p class="t">${empty}</p>`;
}

function renderAudit(r) {
  const first = (r.name || "").split(",")[1]?.trim();
  const ipUnits = r.in_progress_units ? ` + ${r.in_progress_units} in progress` : "";
  const slots = Object.entries(r.slots).map(([slot, how]) => `<b>${esc(slot)}</b> <span class="t">${esc(how)}</span>`);
  const needed = r.needed_by_planner.map((c) => `<b>${esc(c)}</b> <span class="t">${esc(shortTitle(titleOf(c)))}</span>`);
  const ip = r.in_progress.map((c) => `<b>${esc(c.code)}</b> <span class="t">${esc(c.term)}</span>`);
  const attention = [
    ...r.failed_not_retaken.map((f) => `<b>${esc(f.code)}</b> failed ${esc(f.term)}, not passed yet`),
    ...r.warnings.map(esc),
  ];
  const auditLists = r.audit_still_lists.map((b) => {
    const shown = b.courses.slice(0, 12).join(", ") + (b.courses.length > 12 ? `, … (+${b.courses.length - 12})` : "");
    return `<b>${esc(b.requirement)}:</b> <span class="t">${esc(shown)}</span>`;
  });

  $("auditSummary").innerHTML = `
    <div class="audit panel">
      <h3>${first ? `Hi ${esc(first)} — ` : ""}audit imported</h3>
      <p class="t">${esc(r.program || "")} · Catalog ${esc(r.catalog_year || "?")} ·
        Audit graduation date ${esc(r.expected_graduation || "—")} · ${r.units_earned ?? "?"} units earned${ipUnits}</p>
      <div class="audit-grid">
        <div><h4>Still needed (the planner will schedule these)</h4>${list(needed, "Nothing — all requirements are covered 🎉")}</div>
        <div><h4>Needs attention</h4>${list(attention)}</div>
        <div><h4>In progress (${ip.length})</h4>${list(ip)}</div>
        <div><h4>Audit still lists</h4>${list(auditLists, "No open TAKE lines")}</div>
      </div>
      <details><summary>Counted as complete: ${r.completed_courses.length} courses + ${Object.keys(r.slots).length} GE/science requirements</summary>
        <p>${r.completed_courses.map(esc).join(", ")}</p>${list(slots)}
        <p class="t">Counted by your audit but not individual courses in this planner: ${esc(r.not_in_catalog.join(", ") || "none")}</p>
      </details>
    </div>`;
}

// ------------------------------------------------------------------ planning
function readForm() {
  const completed = [...document.querySelectorAll("#completed input:checked")].map((i) => i.value);
  const prefs = $("prefs").value.split(",").map((s) => s.trim().toUpperCase().replace(/^([A-Z]+)\s*(\d)/, "$1 $2")).filter(Boolean);
  return {
    student: {
      concentration: $("concentration").value,
      start_term: `${$("season").value} ${$("year").value}`,
      target_years: +$("years").value,
      preferred_units: +$("preferred").value,
      max_units: +$("max").value,
      work_hours: +$("work").value,
      transfer_units: +$("other").value,
      include_short_terms: $("short").checked,
      elective_preferences: prefs,
      completed,
    },
    optimizer: $("optimizer").value,
    prompt_style: $("style").value,
    use_llm: $("usellm").checked,
  };
}

function stat(k, v, cls = "") { return `<div class="stat"><div class="k">${k}</div><div class="v ${cls}">${v}</div></div>`; }

function render(r) {
  if (!r.terms.length) {
    $("results").innerHTML = `<div class="empty">Nothing left to schedule — every requirement in this planner is covered.
      ${r.errors.length ? "<br>" + r.errors.map((e) => esc(e.message)).join("<br>") : ""}</div>`;
    return;
  }
  const o = r.optimizer, maxDiff = Math.max(...r.terms.map((t) => t.difficulty), 1);
  const sourceLabel = { llm: "LLM (validated)", baseline: "Greedy planner", baseline_fallback: "Greedy (LLM failed)" }[r.source];
  const llm = r.llm.enabled ? `${r.llm.attempts} attempt(s)${r.llm.first_try_valid ? " · valid 1st try" : ""}` : "off";

  const stats = [
    stat("Plan valid", r.valid ? "✓ Yes" : "✗ No", r.valid ? "good" : "bad"),
    stat("Graduates", esc(r.summary.graduation_term)),
    stat("Total units", r.summary.total_units),
    stat("Source", sourceLabel),
    stat("LLM", llm),
    stat("Workload cost", `${o.cost_before.toFixed(1)} → ${o.cost_after.toFixed(1)}`, o.cost_after < o.cost_before ? "good" : ""),
    stat("Difficulty variance", `${o.breakdown_before.variance.toFixed(1)} → ${o.breakdown_after.variance.toFixed(1)}`),
  ].join("");

  const notes = r.notes.length ? `<div class="notes">${r.notes.map(esc).join("<br>")}</div>` : "";
  const errors = r.errors.length ? `<div class="errors"><b>Problems:</b><br>${r.errors.map((e) => esc(e.message)).join("<br>")}</div>` : "";

  const terms = r.terms.filter((t) => t.courses.length || !t.short).map((t) => `
    <div class="term ${t.short ? "short" : ""}">
      <h4>${esc(t.name)} <small>${t.units} units</small></h4>
      <div class="meter" title="Difficulty ${t.difficulty}"><span style="width:${(100 * t.difficulty) / maxDiff}%"></span></div>
      ${t.courses.map((c) => `
        <div class="course ${c.type}">
          <div><b>${esc(c.code)}</b><div class="t">${esc(shortTitle(c.title))}</div></div>
          <div class="diff">${c.units}u · ${"●".repeat(c.difficulty)}</div>
        </div>`).join("") || '<div class="t">No courses</div>'}
      ${t.reason ? `<div class="reason">${esc(t.reason)}</div>` : ""}
    </div>`).join("");

  $("results").innerHTML = `
    <div class="stats">${stats}</div>${notes}${errors}
    <div class="legend"><span><i style="background:var(--major)"></i>Major/Math/Science</span>
      <span><i style="background:var(--elective)"></i>Elective</span><span><i style="background:var(--ge)"></i>GE</span>
      <span>● = difficulty</span></div>
    <div class="terms">${terms}</div>
    <details><summary>Optimizer &amp; LLM details</summary>
      <pre>${esc(JSON.stringify({ optimizer: r.optimizer, llm: r.llm, runtime_ms: r.runtime_ms }, null, 2))}</pre>
    </details>`;
}

$("form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = $("go");
  btn.disabled = true; btn.textContent = "Planning…";
  try {
    const res = await fetch("/api/plan", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(readForm()) });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || res.statusText);
    render(data);
  } catch (err) {
    $("results").innerHTML = `<div class="errors">${esc(err.message)}</div>`;
  } finally {
    btn.disabled = false; btn.textContent = "Build my roadmap";
  }
});

loadCatalog();
