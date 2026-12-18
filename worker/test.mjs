// Run: node test.mjs <dir with root.pem int.pem leaf.pem leaf.key>
import worker, { verifyAppleJws, makeToken, checkToken } from "./index.js";
import fs from "node:fs"; import crypto from "node:crypto";
const D = process.argv[2] || "/tmp/jwt";
const der = (f) => Buffer.from(fs.readFileSync(`${D}/${f}.pem`, "utf8").replace(/-----[^-]+-----|\s/g, ""), "base64");
const x5c = ["leaf", "int", "root"].map((n) => der(n).toString("base64"));
const rootSha = crypto.createHash("sha256").update(der("root")).digest("hex");
const b64u = (b) => Buffer.from(b).toString("base64url");
function jws(payload, hdr = {}) {
  const h = b64u(JSON.stringify({ alg: "ES256", x5c, ...hdr })), p = b64u(JSON.stringify(payload));
  const sig = crypto.sign("sha256", Buffer.from(h + "." + p), { key: fs.readFileSync(`${D}/leaf.key`), dsaEncoding: "ieee-p1363" });
  return h + "." + p + "." + b64u(sig);
}
const env = { APPLE_ROOT_SHA256: rootSha, TOKEN_SECRET: "s3cret-for-test" };
let fails = 0; const ok = (c, m) => { console.log((c ? "PASS " : "FAIL ") + m); if (!c) fails++; };
const good = { productId: "com.platoscroll.library.complete", bundleId: "x.y", originalTransactionId: "123" };
ok((await verifyAppleJws(env, jws(good))) === "123", "valid purchase accepted");
const rej = async (m, f) => { try { await f(); ok(false, m); } catch (e) { ok(true, m + " (" + e.message + ")"); } };
await rej("refunded refused", () => verifyAppleJws(env, jws({ ...good, revocationDate: 1 })));
await rej("wrong product refused", () => verifyAppleJws(env, jws({ ...good, productId: "other" })));
await rej("wrong bundle refused", () => verifyAppleJws({ ...env, BUNDLE_ID: "a.b" }, jws(good)));
await rej("not Apple's root refused", () => verifyAppleJws({ ...env, APPLE_ROOT_SHA256: "00".repeat(32) }, jws(good)));
const t = jws(good).split("."); t[1] = b64u(JSON.stringify({ ...good, productId: "com.platoscroll.library.complete", originalTransactionId: "999" }));
await rej("tampered payload refused", () => verifyAppleJws(env, t.join(".")));
await rej("missing Apple OIDs refused", async () => { const bad = ["leaf","int","root"].map((n)=>n); return verifyAppleJws({ ...env }, jws(good, { x5c: [x5c[1], x5c[1], x5c[2]] })); });
await rej("garbage refused", () => verifyAppleJws(env, "a.b.c"));
// tokens
const { token } = await makeToken(env, "123");
ok(await checkToken(env, token), "own token accepted");
ok(!(await checkToken(env, token + "x")), "altered token refused");
ok(!(await checkToken(env, token, Date.now() + 49 * 3600e3)), "expired token refused");
ok(!(await checkToken({ TOKEN_SECRET: "other" }, token)), "token from another secret refused");
// serving with ranges
const data = new Uint8Array(1000).map((_, i) => i % 251);
const AUDIO = {
  async head(k) { return k.endsWith("t.m4a") ? { size: 1000, etag: "e1", httpEtag: '"e1"' } : null; },
  async get(k, o) {
    if (!k.endsWith("t.m4a") && !k.endsWith("catalog.json")) return null;
    const buf = k.endsWith("catalog.json") ? new TextEncoder().encode("{}") : data;
    const r = /bytes=(\d*)-(\d*)/.exec(o.range.get("range") || "");
    if (!r) return { size: buf.length, etag: "e1", httpEtag: '"e1"', body: new Response(buf).body };
    const off = +r[1], end = r[2] ? +r[2] : buf.length - 1;
    return { size: buf.length, etag: "e1", httpEtag: '"e1"', range: { offset: off, length: end - off + 1 }, body: new Response(buf.slice(off, end + 1)).body };
  },
};
const E = { ...env, AUDIO, DEV_TOKEN: "dev1" };
const call = (path, init) => worker.fetch(new Request("https://w.example" + path, init), E);
let r = await call("/audio/jowett/t.m4a"); ok(r.status === 401, "no token -> 401");
r = await call("/auth", { method: "POST", body: JSON.stringify({ platform: "ios", jws: jws(good) }) }); const tok = (await r.json()).token; ok(r.status === 200 && !!tok, "/auth ios -> token");
r = await call("/auth", { method: "POST", body: JSON.stringify({ platform: "ios", jws: jws({ ...good, revocationDate: 5 }) }) }); ok(r.status === 403, "/auth refunded -> 403");
r = await call("/auth", { method: "POST", body: JSON.stringify({ platform: "dev", token: "wrong" }) }); ok(r.status === 403 || r.status === 400, "/auth wrong dev token refused");
r = await call("/auth", { method: "POST", body: JSON.stringify({ platform: "dev", token: "dev1" }) }); ok(r.status === 200, "/auth dev token ok");
r = await call("/audio/jowett/t.m4a?t=" + tok); const b = new Uint8Array(await r.arrayBuffer()); ok(r.status === 200 && b.length === 1000 && r.headers.get("content-type") === "audio/mp4" && r.headers.get("accept-ranges") === "bytes", "full file 200, audio/mp4, accept-ranges");
r = await call("/audio/jowett/t.m4a?t=" + tok, { headers: { range: "bytes=100-199" } }); const c = new Uint8Array(await r.arrayBuffer()); ok(r.status === 206 && c.length === 100 && c[0] === 100 && r.headers.get("content-range") === "bytes 100-199/1000", "range 206 with Content-Range");
r = await call("/audio/jowett/t.m4a?t=" + tok, { headers: { range: "bytes=900-" } }); ok(r.status === 206 && r.headers.get("content-range") === "bytes 900-999/1000", "open-ended range");
r = await call("/audio/jowett/t.m4a?t=" + tok, { method: "HEAD" }); ok(r.status === 200 && r.headers.get("content-length") === "1000", "HEAD length");
r = await call("/audio/jowett/catalog.json?t=" + tok); ok(r.status === 200, "catalog served");
r = await call("/audio/jowett/..%2Fsecret.m4a?t=" + tok); ok(r.status === 404, "path trick refused");
r = await call("/audio/jowett/Evil.m4a?t=" + tok); ok(r.status === 404, "unexpected name refused");
r = await call("/audio/jowett/t.m4a", { method: "OPTIONS" }); ok(r.status === 204 && r.headers.get("access-control-allow-origin") === "*", "CORS preflight");
console.log(fails ? fails + " FAILED" : "ALL PASSED"); process.exit(fails ? 1 : 0);
