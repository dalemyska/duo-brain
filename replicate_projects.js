/* duo-brain project replicator — paste into the DevTools console of a claude.ai tab
   that is signed in as the TARGET account. Reads window.DUO_PAYLOAD (set beforehand).
   Idempotent: skips a project whose name already exists in the target. */
(async () => {
  const PAYLOAD = window.DUO_PAYLOAD;
  if (!Array.isArray(PAYLOAD)) throw new Error("window.DUO_PAYLOAD not set");
  const LIMIT = window.DUO_LIMIT ?? Infinity;        // set to 1 for a canary run
  const DRY   = window.DUO_DRY ?? false;
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const J = async (m, u, b) => {
    const r = await fetch(u, {method: m, headers: {"content-type": "application/json",
      "accept": "application/json"}, body: b ? JSON.stringify(b) : undefined});
    const t = await r.text();
    let d = null; try { d = JSON.parse(t); } catch (e) {}
    return {ok: r.ok, status: r.status, data: d, raw: t.slice(0, 300)};
  };
  // discover target org
  const boot = await J("GET", "/api/organizations");
  if (!boot.ok) throw new Error("cannot read /api/organizations: " + boot.status);
  const org = (boot.data.find(o => (o.capabilities || []).includes("chat")) || boot.data[0]).uuid;
  const existing = await J("GET", `/api/organizations/${org}/projects`);
  const have = new Set((existing.data || []).map(p => p.name));
  console.log(`target org ${org} | ${have.size} existing projects | payload ${PAYLOAD.length}`);
  const report = {created: [], skipped: [], failed: []};
  let n = 0;
  for (const p of PAYLOAD) {
    if (n >= LIMIT) break;
    if (!p.prompt_template.trim() && !p.docs.length) { report.skipped.push([p.name, "empty"]); continue; }
    if (have.has(p.name)) { report.skipped.push([p.name, "exists"]); continue; }
    n++;
    if (DRY) { report.created.push([p.name, "DRY"]); continue; }
    const c = await J("POST", `/api/organizations/${org}/projects`,
      {name: p.name, description: p.description, is_private: true});
    if (!c.ok) { report.failed.push([p.name, "create " + c.status, c.raw]); continue; }
    const uuid = c.data.uuid;
    if (p.prompt_template.trim()) {
      let r = await J("PUT", `/api/organizations/${org}/projects/${uuid}`,
        {prompt_template: p.prompt_template});
      if (!r.ok) r = await J("PATCH", `/api/organizations/${org}/projects/${uuid}`,
        {prompt_template: p.prompt_template});
      if (!r.ok) report.failed.push([p.name, "instructions " + r.status, r.raw]);
    }
    let dok = 0;
    for (const d of p.docs) {
      const r = await J("POST", `/api/organizations/${org}/projects/${uuid}/docs`,
        {file_name: d.file_name, content: d.content});
      if (r.ok) dok++; else report.failed.push([p.name + "/" + d.file_name, "doc " + r.status, r.raw]);
      await sleep(250);
    }
    report.created.push([p.name, `instr=${p.prompt_template.length} docs=${dok}/${p.docs.length}`]);
    console.log(`✓ ${p.name} (${dok}/${p.docs.length} docs)`);
    await sleep(600);
  }
  console.log("CREATED:", report.created.length, "SKIPPED:", report.skipped.length,
              "FAILED:", report.failed.length);
  if (report.failed.length) console.log("failures:", report.failed);
  window.DUO_REPORT = report;
  return report;
})();
