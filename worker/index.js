// Plato Scroll audio Worker: checks the one-time purchase, then serves recordings from R2.
//
//   POST /auth                      body {platform:"ios", jws}          App Store signed transaction
//                                        {platform:"android", token}    Google Play purchase token
//                                   -> {token, exp}   (48 hours; the app sends it as ?t=)
//   GET  /audio/jowett/<file>?t=    m4a / json / catalog.json, with Range support
//
// Bindings and secrets (see README.md): AUDIO (R2 bucket), TOKEN_SECRET,
// optional BUNDLE_ID, ANDROID_PACKAGE, GOOGLE_SA_JSON, DEV_TOKEN, APPLE_ROOT_SHA256.

const PRODUCT = "com.platoscroll.library.complete";
const APPLE_ROOT_G3_SHA256 = "63343abfb89a6a03ebb57e9b3f5fa7be7c4f5c756f3017b3a8c488c3653e9179";
const TOKEN_TTL_MS = 48 * 3600 * 1000;
const FILE_RE = /^(catalog\.json|[a-z0-9]+(?:-[a-z0-9]+)*\.(?:m4a|json))$/;
const enc = new TextEncoder();

// ------------------------------------------------------------------ small helpers
const b64u = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const unb64u = (s) => { s = s.replace(/-/g, "+").replace(/_/g, "/"); while (s.length % 4) s += "="; const bin = atob(s); const u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); return u; };
const unb64 = (s) => unb64u(s.replace(/\+/g, "-").replace(/\//g, "_"));
const hex = (buf) => [...new Uint8Array(buf)].map((x) => x.toString(16).padStart(2, "0")).join("");
const J = (o, status = 200, extra = {}) => new Response(JSON.stringify(o), { status, headers: { "content-type": "application/json", ...cors(), ...extra } });

function cors() {
  return {
    "access-control-allow-origin": "*",
    "access-control-allow-methods": "GET, HEAD, POST, OPTIONS",
    "access-control-allow-headers": "content-type, range, if-none-match, if-range",
    "access-control-expose-headers": "content-range, content-length, accept-ranges, etag",
    "access-control-max-age": "86400",
  };
}

// ------------------------------------------------------------------ our own short-lived token
async function hmacKey(secret) { return crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign", "verify"]); }
export async function makeToken(env, sub, now = Date.now()) {
  const body = b64u(enc.encode(JSON.stringify({ exp: now + TOKEN_TTL_MS, sub })));
  const sig = await crypto.subtle.sign("HMAC", await hmacKey(env.TOKEN_SECRET), enc.encode(body));
  return { token: body + "." + b64u(sig), exp: now + TOKEN_TTL_MS };
}
export async function checkToken(env, token, now = Date.now()) {
  if (!token || typeof token !== "string" || token.length > 600) return false;
  const [body, sig] = token.split(".");
  if (!body || !sig) return false;
  let ok = false;
  try { ok = await crypto.subtle.verify("HMAC", await hmacKey(env.TOKEN_SECRET), unb64u(sig), enc.encode(body)); } catch { return false; }
  if (!ok) return false;
  try { return JSON.parse(new TextDecoder().decode(unb64u(body))).exp > now; } catch { return false; }
}

// ------------------------------------------------------------------ App Store: signed transaction (JWS)
// A tiny DER reader, enough to take a certificate apart.
function der(buf, pos = 0) {
  const tag = buf[pos]; let len = buf[pos + 1], hdr = 2;
  if (len & 0x80) { const n = len & 0x7f; len = 0; for (let i = 0; i < n; i++) len = len * 256 + buf[pos + 2 + i]; hdr = 2 + n; }
  return { tag, start: pos, hdr, len, end: pos + hdr + len, body: buf.subarray(pos + hdr, pos + hdr + len) };
}
function children(buf, node) { const out = []; let p = node.start + node.hdr; while (p < node.end) { const k = der(buf, p); out.push(k); p = k.end; } return out; }
function parseCert(u8) {
  const cert = der(u8, 0), [tbs, sigAlg, sigBits] = children(u8, cert);
  const t = children(u8, tbs); let i = 0; if (t[0].tag === 0xa0) i = 1;   // optional [0] version
  const spki = t[i + 5];  // serial, sigAlg, issuer, validity, subject, spki
  const validity = children(u8, t[i + 3]);
  const readTime = (n) => { const s = new TextDecoder().decode(n.body); const m = n.tag === 0x17 ? /^(\d\d)(\d\d)(\d\d)(\d\d)(\d\d)(\d\d)Z$/.exec(s) : /^(\d{4})(\d\d)(\d\d)(\d\d)(\d\d)(\d\d)Z$/.exec(s); let y = +m[1]; if (n.tag === 0x17) y += y >= 50 ? 1900 : 2000; return Date.UTC(y, +m[2] - 1, +m[3], +m[4], +m[5], +m[6]); };
  return {
    raw: u8, tbs: u8.subarray(tbs.start, tbs.end), spki: u8.subarray(spki.start, spki.end),
    sig: sigBits.body.subarray(1), sigOid: hex(u8.subarray(children(u8, sigAlg)[0].start, children(u8, sigAlg)[0].end)),
    notBefore: readTime(validity[0]), notAfter: readTime(validity[1]),
  };
}
function ecdsaDerToRaw(sig, size) {            // DER SEQUENCE{r,s} -> r||s, fixed width
  const seq = der(sig, 0), [r, s] = children(sig, seq);
  const fix = (n) => { let b = n.body; while (b.length > size && b[0] === 0) b = b.subarray(1); const o = new Uint8Array(size); o.set(b, size - b.length); return o; };
  const out = new Uint8Array(size * 2); out.set(fix(r), 0); out.set(fix(s), size); return out;
}
function curveOf(spki) { const s = hex(spki); return s.includes("2b81040022") ? "P-384" : s.includes("2a8648ce3d030107") ? "P-256" : null; }
async function verifyCertSig(child, parent) {
  const curve = curveOf(parent.spki); if (!curve) throw new Error("unsupported key");
  const size = curve === "P-384" ? 48 : 32;
  const h = /2a8648ce3d040303$/.test(child.sigOid) ? "SHA-384" : /2a8648ce3d040302$/.test(child.sigOid) ? "SHA-256" : null;
  if (!h) throw new Error("unsupported signature");
  const key = await crypto.subtle.importKey("spki", parent.spki, { name: "ECDSA", namedCurve: curve }, false, ["verify"]);
  return crypto.subtle.verify({ name: "ECDSA", hash: h }, key, ecdsaDerToRaw(child.sig, size), child.tbs);
}
const hasBytes = (u8, hexStr) => hex(u8).includes(hexStr);
// Apple marks its receipt-signing certificates with these OIDs (1.2.840.113635.100.6.11.1 on the leaf, 1.2.840.113635.100.6.2.1 on the intermediate)
const OID_LEAF = "2a864886f76364060b01";
const OID_INTERMEDIATE = "2a864886f76364060201";

export async function verifyAppleJws(env, jws, now = Date.now()) {
  const parts = String(jws || "").split(".");
  if (parts.length !== 3) throw new Error("not a JWS");
  const header = JSON.parse(new TextDecoder().decode(unb64u(parts[0])));
  if (header.alg !== "ES256" || !Array.isArray(header.x5c) || header.x5c.length !== 3) throw new Error("bad header");
  const certs = header.x5c.map((c) => parseCert(unb64(c)));
  const [leaf, inter, root] = certs;
  const want = (env.APPLE_ROOT_SHA256 || APPLE_ROOT_G3_SHA256).toLowerCase();
  if (hex(await crypto.subtle.digest("SHA-256", root.raw)) !== want) throw new Error("root is not Apple's");
  if (!(await verifyCertSig(inter, root)) || !(await verifyCertSig(leaf, inter)) || !(await verifyCertSig(root, root))) throw new Error("chain does not verify");
  for (const c of certs) if (now < c.notBefore || now > c.notAfter) { if (c !== leaf) throw new Error("certificate expired"); }   // a leaf is judged by the transaction date, not today
  if (!env.APPLE_SKIP_OID && (!hasBytes(leaf.raw, OID_LEAF) || !hasBytes(inter.raw, OID_INTERMEDIATE))) throw new Error("not an App Store certificate");
  const leafKey = await crypto.subtle.importKey("spki", leaf.spki, { name: "ECDSA", namedCurve: "P-256" }, false, ["verify"]);
  const okSig = await crypto.subtle.verify({ name: "ECDSA", hash: "SHA-256" }, leafKey, unb64u(parts[2]), enc.encode(parts[0] + "." + parts[1]));
  if (!okSig) throw new Error("signature does not verify");
  const p = JSON.parse(new TextDecoder().decode(unb64u(parts[1])));
  if (p.productId !== PRODUCT) throw new Error("wrong product");
  if (p.revocationDate) throw new Error("refunded");
  if (env.BUNDLE_ID && p.bundleId !== env.BUNDLE_ID) throw new Error("wrong app");
  if (p.expiresDate && p.expiresDate < now) throw new Error("expired");
  return String(p.originalTransactionId || p.transactionId || "ios");
}

// ------------------------------------------------------------------ Google Play: purchase token
async function googleAccessToken(env, fetchFn = fetch) {
  const sa = JSON.parse(env.GOOGLE_SA_JSON);
  const now = Math.floor(Date.now() / 1000);
  const head = b64u(enc.encode(JSON.stringify({ alg: "RS256", typ: "JWT" })));
  const claim = b64u(enc.encode(JSON.stringify({ iss: sa.client_email, scope: "https://www.googleapis.com/auth/androidpublisher", aud: "https://oauth2.googleapis.com/token", iat: now, exp: now + 3000 })));
  const pem = sa.private_key.replace(/-----[^-]+-----/g, "").replace(/\s+/g, "");
  const key = await crypto.subtle.importKey("pkcs8", unb64(pem), { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["sign"]);
  const sig = b64u(await crypto.subtle.sign("RSASSA-PKCS1-v1_5", key, enc.encode(head + "." + claim)));
  const r = await fetchFn("https://oauth2.googleapis.com/token", { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" }, body: "grant_type=" + encodeURIComponent("urn:ietf:params:oauth:grant-type:jwt-bearer") + "&assertion=" + head + "." + claim + "." + sig });
  if (!r.ok) throw new Error("google auth " + r.status);
  return (await r.json()).access_token;
}
export async function verifyPlayToken(env, purchaseToken, fetchFn = fetch) {
  if (!env.GOOGLE_SA_JSON || !env.ANDROID_PACKAGE) throw new Error("play not configured");
  if (!/^[\w.\-]{10,400}$/.test(purchaseToken || "")) throw new Error("bad token");
  const at = await googleAccessToken(env, fetchFn);
  const url = `https://androidpublisher.googleapis.com/androidpublisher/v3/applications/${encodeURIComponent(env.ANDROID_PACKAGE)}/purchases/products/${PRODUCT}/tokens/${encodeURIComponent(purchaseToken)}`;
  const r = await fetchFn(url, { headers: { authorization: "Bearer " + at } });
  if (!r.ok) throw new Error("play said " + r.status);
  const p = await r.json();
  if (p.purchaseState !== 0) throw new Error("not purchased");   // 0 = purchased, 1 = cancelled, 2 = pending
  return "and-" + (p.orderId || purchaseToken.slice(0, 16));
}

// ------------------------------------------------------------------ the Worker
async function auth(request, env) {
  let body; try { body = await request.json(); } catch { return J({ error: "bad request" }, 400); }
  try {
    let sub;
    if (body.platform === "ios") sub = await verifyAppleJws(env, body.jws);
    else if (body.platform === "android") sub = await verifyPlayToken(env, body.token);
    else if (body.platform === "dev" && env.DEV_TOKEN && body.token === env.DEV_TOKEN) sub = "dev";
    else return J({ error: "unknown platform" }, 400);
    return J(await makeToken(env, sub));
  } catch (e) {
    return J({ error: "not purchased", why: String(e.message || e).slice(0, 120) }, 403);
  }
}

async function serve(request, env, file) {
  const key = "audio/jowett/" + file;
  const isJson = file.endsWith(".json");
  const obj = request.method === "HEAD" ? await env.AUDIO.head(key) : await env.AUDIO.get(key, { range: request.headers, onlyIf: request.headers });
  if (!obj) return J({ error: "not found" }, 404);
  const h = new Headers(cors());
  h.set("content-type", isJson ? "application/json" : "audio/mp4");
  h.set("accept-ranges", "bytes");
  h.set("etag", obj.httpEtag || `"${obj.etag}"`);
  h.set("cache-control", file === "catalog.json" ? "private, no-cache" : "private, max-age=86400");
  if (request.method === "HEAD") { h.set("content-length", String(obj.size)); return new Response(null, { headers: h }); }
  if (!("body" in obj) || obj.body == null) return new Response(null, { status: 304, headers: h });   // If-None-Match matched
  let status = 200;
  if (obj.range && request.headers.get("range")) {
    const r = obj.range, off = r.offset ?? 0, len = r.length ?? obj.size - off;
    h.set("content-range", `bytes ${off}-${off + len - 1}/${obj.size}`);
    h.set("content-length", String(len)); status = 206;
  } else h.set("content-length", String(obj.size));
  return new Response(obj.body, { status, headers: h });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: cors() });
    if (url.pathname === "/auth" && request.method === "POST") return auth(request, env);
    const m = /^\/audio\/jowett\/([^/]+)$/.exec(url.pathname);
    if (m && (request.method === "GET" || request.method === "HEAD")) {
      if (!FILE_RE.test(m[1])) return J({ error: "not found" }, 404);
      if (!(await checkToken(env, url.searchParams.get("t")))) return J({ error: "unlock needed" }, 401);
      return serve(request, env, m[1]);
    }
    if (url.pathname === "/") return new Response("ok", { headers: cors() });
    return J({ error: "not found" }, 404);
  },
};
