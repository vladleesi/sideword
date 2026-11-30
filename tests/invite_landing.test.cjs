const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const test = require("node:test");

const script = fs.readFileSync("app/static/invite-landing.js", "utf8");
for (const status of ["active", "closed", "used", "revoked", "expired", "unknown"]) {
  test("fragment-only landing renders " + status, async () => {
    const token = "synthetic".repeat(4);
    const nodes = new Map();
    const document = { querySelector(key) {
      if (!nodes.has(key)) nodes.set(key, { hidden: true });
      return nodes.get(key);
    } };
    let requests = 0;
    await vm.runInNewContext(script, { location: { hash: "#invite=" + token }, document, URLSearchParams,
      fetch: async (url, options) => {
        assert.equal(url, "/api/v1/links/status");
        assert.equal(options.method, "POST");
        assert.equal(JSON.parse(options.body).token, token);
        requests++;
        return { ok: true, json: async () => ({ status, personal: true, password_required: true }) };
      } });
    assert.equal(requests, 1);
    assert.equal(nodes.get("#open-invite")?.href,
      ["active", "closed", "used"].includes(status) ? "/client#invite=" + token : undefined);
    if (status === "active") {
      assert.equal(nodes.get("#invite-value").textContent, token);
      assert.equal(nodes.get("#invite-password").hidden, false);
      assert.match(nodes.get("#invite-type").textContent, /private 1:1/);
    } else assert.ok(nodes.get("#invite-status").textContent);
  });
}
