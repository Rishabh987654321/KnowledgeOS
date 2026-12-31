// A small stand-in for Supabase Auth, so browser tests need no network or keys.
// Emails are kept in memory; tests read the latest link from /test/mail.
import { createHash, generateKeyPairSync, randomUUID, sign } from "node:crypto";
import { createServer } from "node:http";

const PORT = Number(process.env.FAKE_AUTH_PORT);
const ORIGIN = `http://localhost:${PORT}`;
const ISSUER = `${ORIGIN}/auth/v1`;
const { privateKey, publicKey } = generateKeyPairSync("ec", { namedCurve: "P-256" });
const users = new Map();
const refreshTokens = new Map();
const links = new Map();
const codes = new Map();
const mail = new Map();

const b64 = (value) => Buffer.from(value).toString("base64url");
const publicUser = ({ id, email, email_confirmed_at }) => ({
  id, aud: "authenticated", role: "authenticated", email, email_confirmed_at,
  app_metadata: { provider: "email" }, user_metadata: {}, identities: [], created_at: "2026-01-01T00:00:00Z",
});

function session(user) {
  const now = Math.floor(Date.now() / 1000);
  // "short-" accounts get tokens that are about to expire, to exercise refreshing.
  const expires_in = user.email.startsWith("short-") ? 5 : 3600;
  const body = `${b64(JSON.stringify({ alg: "ES256", kid: "e2e", typ: "JWT" }))}.${b64(
    JSON.stringify({
      iss: ISSUER, aud: "authenticated", role: "authenticated", sub: user.id, email: user.email,
      iat: now, exp: now + expires_in, session_id: randomUUID(), aal: "aal1", is_anonymous: false,
    }),
  )}`;
  const signature = sign("sha256", Buffer.from(body), { key: privateKey, dsaEncoding: "ieee-p1363" });
  const refresh_token = randomUUID();
  refreshTokens.set(refresh_token, user.email);
  return {
    access_token: `${body}.${b64(signature)}`, token_type: "bearer", expires_in,
    expires_at: now + expires_in, refresh_token, user: publicUser(user),
  };
}

function sendLink(user, redirectTo, challenge) {
  const token = randomUUID();
  links.set(token, { email: user.email, redirectTo, challenge });
  mail.set(user.email, `${ISSUER}/verify?token=${token}`);
}

const fail = (status, error_code, msg = error_code) => [status, { error_code, msg }];

function bearer(request) {
  const payload = request.headers.authorization?.split(".")[1];
  return payload && users.get(JSON.parse(Buffer.from(payload, "base64url")).email);
}

function handle(request, url, body) {
  const route = `${request.method} ${url.pathname.replace("/auth/v1", "")}`;
  const user = users.get(body.email);
  switch (route) {
    case "GET /.well-known/jwks.json":
      return [200, { keys: [{ ...publicKey.export({ format: "jwk" }), kid: "e2e", alg: "ES256", use: "sig", key_ops: ["verify"] }] }];
    case "GET /test/mail":
      return [200, { link: mail.get(url.searchParams.get("email")) ?? null }];
    case "POST /signup": {
      const created = user ?? { id: randomUUID(), email: body.email, password: body.password, email_confirmed_at: null };
      if (!user) users.set(body.email, created);
      if (!created.email_confirmed_at) sendLink(created, url.searchParams.get("redirect_to"), body.code_challenge);
      return [200, publicUser(created)];
    }
    case "POST /recover":
      if (user) sendLink(user, url.searchParams.get("redirect_to"), body.code_challenge);
      return [200, {}];
    case "GET /verify": {
      const link = links.get(url.searchParams.get("token"));
      links.delete(url.searchParams.get("token"));
      if (!link) return fail(403, "otp_expired");
      users.get(link.email).email_confirmed_at ??= new Date().toISOString();
      const code = randomUUID();
      codes.set(code, link);
      return [303, null, { location: `${link.redirectTo}?code=${code}` }];
    }
    case "POST /token":
      switch (url.searchParams.get("grant_type")) {
        case "password":
          if (!user || user.password !== body.password) return fail(400, "invalid_credentials");
          if (!user.email_confirmed_at) return fail(400, "email_not_confirmed");
          return [200, session(user)];
        case "refresh_token": {
          const owner = users.get(refreshTokens.get(body.refresh_token));
          return owner ? [200, session(owner)] : fail(400, "refresh_token_not_found");
        }
        case "pkce": {
          const link = codes.get(body.auth_code);
          codes.delete(body.auth_code);
          const challenge = createHash("sha256").update(body.code_verifier ?? "").digest("base64url");
          return link?.challenge === challenge ? [200, session(users.get(link.email))] : fail(400, "bad_code_verifier");
        }
      }
      return fail(400, "validation_failed");
    case "GET /user":
    case "PUT /user": {
      const current = bearer(request);
      if (!current) return fail(401, "bad_jwt");
      if (body.password) current.password = body.password;
      return [200, publicUser(current)];
    }
    // Like scripts/supabase_delete_account.sql: only ever the person whose token it is.
    case "POST /rest/v1/rpc/delete_my_account": {
      const current = bearer(request);
      if (!current) return fail(401, "bad_jwt");
      users.delete(current.email);
      return [204, null];
    }
    case "POST /logout":
      return [204, null];
  }
  return fail(404, "not_found");
}

createServer(async (request, response) => {
  let raw = "";
  for await (const chunk of request) raw += chunk;
  const [status, body, headers] = handle(request, new URL(request.url, ORIGIN), raw ? JSON.parse(raw) : {});
  response.writeHead(status, { "content-type": "application/json", ...headers });
  response.end(body === null ? undefined : JSON.stringify(body));
}).listen(PORT, () => console.log(`fake auth on ${ORIGIN}`));
