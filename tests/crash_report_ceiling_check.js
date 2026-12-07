// Review 2026-11-23, 2.5 (what was still open after #295), against api/crash-report.js with a fake GitHub and a fake
// store (no network):
//   1. past the ceiling on new issues a new crash is refused (429) and nothing more is posted; a crash that already
//      has its issue is still counted there;
//   2. a store failure at any moment leaves no counter without an expiry;
//   3. one address written in different ways is counted as one address.
// Run by tests/test_crash_report_ceiling.py.
const assert = require("assert");
const path = require("path");
const ep = require(process.argv[2] || path.join(__dirname, "..", "api", "crash-report.js"));
const ALLOW = require(path.join(__dirname, "..", "api", "_crash-report-allow.json"));

function fakeGitHub() {
  const issues = [];
  return {
    issues,
    async search(q) { const m = q.match(/in:title "crash ([^"]+)"/);
      return { items: issues.filter((i) => i.title.startsWith(`[crash ${m[1]}]`)).map((i) => ({ ...i, labels: i.labels.map((name) => ({ name })) })) }; },
    async create(title, body, labels) { const i = { number: issues.length + 1, title, body, labels, state: "open" }; issues.push(i); return i; },
    async update(n, f) { Object.assign(issues[n - 1], f); return issues[n - 1]; },
    async comment() { return {}; },
    async released() { return true; },
  };
}
const FILES = Object.keys(ALLOW.files);
const ERRORS = ["KeyError", "ValueError", "TypeError", "IndexError"];
const crash = (n) => ({ schema: 1, version: "0.4.1", installed: "pip", os: "Windows-11", python: "3.13.1", where: "web UI",
  error: ERRORS[Math.floor(n / FILES.length)], frames: [{ file: FILES[n % FILES.length], line: 7, function: "<module>" }] });   // a distinct crash
const real = () => ({ schema: 1, version: "0.4.1", installed: "pip", os: "Linux-6.8.0-45-generic", python: "3.12.1", where: "librarian",
  error: "ZeroDivisionError", frames: [1, 2, 3, 4, 5, 6, 7].map((line) => ({ file: "ecadlib/userconfig.py", line, function: "check_name" })) });
const HOUR = 3600e3, T0 = Date.UTC(2026, 11, 6);

(async () => {
  // 1. eight addresses, four made-up crashes each over two hours apiece: the day's ceiling on new issues is reached
  const gh = fakeGitHub(), st = ep.memoryStore();
  const [dayMax] = ep.LIMITS.newIssuesDay, [ipDay] = ep.LIMITS.newPerIpDay;
  assert.ok(8 * ipDay >= dayMax, "eight addresses are enough to reach the ceiling");
  let n = 0, r;
  for (let a = 0; a < 8; a++) for (let j = 0; j < ipDay; j++) {
    await ep.handle(crash(n++), gh, { store: st, ip: `198.51.100.${a}`, now: T0 + (Math.floor(a / 2) + Math.floor(j / 2)) * HOUR });
  }
  assert.strictEqual(gh.issues.length, dayMax, "the ceiling on new issues holds");
  // ... past it a new crash is refused, and nothing at all is posted for it: no issue, no edit, no comment
  const before = JSON.stringify(gh.issues);
  r = await ep.handle(real(), gh, { store: st, ip: "203.0.113.9", now: T0 + 20 * HOUR });
  assert.strictEqual(r.status, 429, JSON.stringify(r));
  assert.strictEqual(JSON.stringify(gh.issues), before, "nothing is posted past the ceiling");
  // a crash that already has its own issue is counted there as before, ceiling or not
  r = await ep.handle(crash(0), gh, { store: st, ip: "203.0.113.11", now: T0 + 20.5 * HOUR });
  assert.ok(r.status === 200 && r.json.new === false, JSON.stringify(r));
  // the next day the refused crash, reported again, gets its issue
  // (a fresh store: the fake one keeps its five-minute "being filed" mark by the real clock, not by `now`)
  r = await ep.handle(real(), gh, { store: ep.memoryStore(), ip: "203.0.113.9", now: T0 + 30 * HOUR });
  assert.ok(r.status === 201 && r.json.new === true, JSON.stringify(r));

  // 2. a store failure at any moment: no counter is left without an expiry (its name holds the keyed address hash,
  //    and the privacy text says the counters are forgotten), and the address reports again in the next hour
  for (let failAt = 1; failAt <= 12; failAt++) {
    const db = new Map(); let calls = 0;
    const ok = (result) => ({ ok: true, json: async () => ({ result }) });
    const fetchImpl = async (url, o) => { const [cmd, k, ...rest] = JSON.parse(o.body);
      if (++calls === failAt) return { ok: false, status: 500 };
      if (cmd === "INCR") { const e = db.get(k) || { n: 0 }; e.n += 1; db.set(k, e); return ok(e.n); }
      if (cmd === "EXPIRE") { db.get(k).ttl = rest[0]; return ok(1); }
      if (cmd === "SET") { if (db.has(k)) return ok(null);
        assert.ok(rest.includes("NX") && rest.includes("EX"), "a new key is made with its expiry: " + rest);
        db.set(k, { n: Number(rest[0]), ttl: rest[rest.indexOf("EX") + 1] }); return ok("OK"); }
      throw new Error("unexpected store command " + cmd); };
    const rs = ep.redisStore("https://kv.example", "t", fetchImpl), g = fakeGitHub();
    const codes = [];
    for (let k = 0; k < 3; k++) codes.push(await ep.handle(crash(k % 2), g, { store: rs, ip: "4.4.4.4", now: T0 }).then((x) => x.status, () => "store failed"));
    assert.ok(codes.includes("store failed"), `failure ${failAt}: ${codes}`);
    const stuck = [...db.entries()].filter(([, e]) => !(e.ttl > 0));
    assert.deepStrictEqual(stuck, [], `store failure at command ${failAt} left a counter without an expiry`);
    for (const [k, e] of [...db.entries()]) if (e.ttl <= 3600) db.delete(k);          // an hour passes: what expires is gone
    r = await ep.handle(crash(0), g, { store: rs, ip: "4.4.4.4", now: T0 + HOUR });
    assert.ok(r.status === 200 || r.status === 201, `failure ${failAt}: an hour later ` + JSON.stringify(r));
  }
  // the counter still counts: 1, 2, 3 ... with one expiry, set when it was made
  {
    const db = new Map();
    const fetchImpl = async (url, o) => { const [cmd, k, ...rest] = JSON.parse(o.body);
      if (cmd === "SET") { if (db.has(k)) return { ok: true, json: async () => ({ result: null }) }; db.set(k, { n: 1, ttl: rest[3] }); return { ok: true, json: async () => ({ result: "OK" }) }; }
      const e = db.get(k); e.n += 1; return { ok: true, json: async () => ({ result: e.n }) }; };
    const rs = ep.redisStore("https://kv.example", "t", fetchImpl);
    assert.deepStrictEqual([await rs.incr("c", 3600), await rs.incr("c", 3600), await rs.incr("c", 3600)], [1, 2, 3]);
    assert.strictEqual(db.get("c").ttl, 3600);
  }

  // 3. one address, however it is written, is one address
  const same = ["2001:db8:1:1::1", "2001:DB8:1:1::1", "2001:0db8:0001:0001:0:0:0:1", "2001:db8:1:1:0::1", "[2001:db8:1:1::1]", "[2001:db8:1:1::1]:443",
    "2001:db8:1:1::1%eth0", " 2001:db8:1:1::1 "];
  assert.deepStrictEqual([...new Set(same.map((a) => ep.ipKey(a, "s")))].length, 1, JSON.stringify(same.map(ep.ipGroup)));
  for (const a of ["::ffff:203.0.113.7", "::FFFF:203.0.113.7", "0:0:0:0:0:ffff:203.0.113.7", "[::ffff:203.0.113.7]:443", "203.0.113.7:51234"]) {
    assert.strictEqual(ep.ipKey(a, "s"), ep.ipKey("203.0.113.7", "s"), a + " -> " + ep.ipGroup(a));
  }
  assert.notStrictEqual(ep.ipKey("203.0.113.7", "s"), ep.ipKey("203.0.113.8", "s"));
  assert.notStrictEqual(ep.ipKey("2001:db8:1:1::1", "s"), ep.ipKey("2001:db8:2:1::1", "s"));
  console.log("crash report ceiling: all checks passed");
})().catch((e) => { console.error(e); process.exit(1); });
