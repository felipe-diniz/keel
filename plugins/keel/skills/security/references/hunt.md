# Hunt: holes in the code

Read when looking for the hole an attacker used or could use: authentication, authorization, injection, server-side
requests, uploads, secrets, business flows without limits, dependencies, CI and clients that talk to the database.

Signals are for Node, NestJS, Angular, MongoDB and MySQL; adapt the names to the stack. A hit is a lead: read the path
from the request to the effect before calling it a finding. Tenant isolation, exports, debug routes and secrets in the
repository have their catalogs in the `lgpd` skill. Multi-tenant system:
[hunt-isolation.md](../../lgpd/references/hunt-isolation.md), pattern 1 always and the others for what the project has
(cache, socket, queue, search, files). Always: [hunt-storage.md](../../lgpd/references/hunt-storage.md) §5 and §6. Only
with a front end: [web-platform's security.md](../../web-platform/references/security.md).

## Map first

List every way in, because the hole is usually where nobody looked: routes (`rg -n "@(Get|Post|Put|Patch|Delete|All)\("`,
`app\.(get|post|use)\(`), gateways and sockets, webhooks, queues, scheduled jobs, file imports, public links, old API
versions, internal services with a public address, desktop and mobile clients. For each: who may call it, where the
identity comes from, what it reads and changes. A route missing from the documentation goes to the top.

## Patterns

### 1. Route without authentication
- Signal: guards applied one by one instead of globally: a controller without `@UseGuards`, no `APP_GUARD`; every
  `@Public()`, `@SkipAuth()`, `AllowAnonymous` and path list in a middleware; "internal" routes trusted because of a
  header, an origin or a secret address; the check made only in the Angular guard.
- Fix: deny by default with a global guard, public routes on a short list reviewed one by one; service-to-service calls
  carry an identity.
- Test: walks the router and fails when a route outside the list answers without a token.

### 2. Authorization missing or on the wrong object
- Signal: the route checks login but not role or ownership; the role read from the body or from a token field the
  client can choose; update and delete by id alone; a check in the list screen and not in the detail; bulk endpoints
  that check the first item.
- Fix: role on the route, ownership and tenant in the query itself.
- Test: a lower role and another tenant, for each verb.

### 3. Fields the client should not set or see
- Signal: `Object.assign(entity, body)`, `...req.body`, `create(body)`, `updateOne(filter, body)`; `ValidationPipe`
  without `whitelist: true` and `forbidNonWhitelisted: true`; the entity returned whole.
- Fix: input DTO with a closed list, output DTO; role, tenant, price, balance and status are never input.

### 4. SQL injection
- Signal: `rg -n 'query\(.*(\$\{|\+)|\.raw\(|queryRawUnsafe|executeRawUnsafe|createQueryBuilder'` and, in each,
  whether text from the request reaches the string; column, table and sort direction taken from the request; dynamic SQL
  inside procedures; string concatenation in desktop code.
- Fix: bound parameters always; column and direction from an allowlist.

### 5. NoSQL injection
- Signal: a filter that receives an object from the request: `find(req.query)`, `findOne({ email: body.email })` with
  no type check, `$where`, `$expr`, `$function`, `new RegExp(` with user text.
- Fix: validate the type (a string stays a string) before the query; reject keys starting with `$`
  (Mongoose: `sanitizeFilter: true`, off by default); server-side JavaScript off in the database
  (`security.javascriptEnabled: false`); user text escaped in a regular expression, with a size limit.

### 6. Server fetches an address from the user (SSRF)
- Signal: `rg -n "(axios|fetch|got|request|http\.get|HttpService)" ` where the address, host or path comes from the
  request, from a tenant setting or from a file: webhooks, image import, PDF from HTML, link preview, integrations.
- Fix: allowlist of hosts; otherwise https only, resolve the name and refuse private, loopback, link-local and metadata
  addresses at connection time, no automatic redirects, timeout and size limit; outbound network restricted
  ([harden.md](harden.md)).

### 7. File upload
- Signal: upload without login; type taken from the extension or `Content-Type`; original name used in the path; file
  stored in a folder the server serves or runs; no size limit; SVG or HTML served from the application's domain; archives
  extracted without checking paths; spreadsheets and XML parsed with external entities on.
- Fix: login and quota; type checked by content against an allowlist; generated name; private bucket; served from
  another domain with `Content-Disposition: attachment` and `nosniff`; malware scan where others download it.

### 8. Commands, templates and unsafe parsing
- Signal: `rg -n "child_process|exec\(|execSync|spawn\(.*shell|eval\(|new Function|vm\.run|deserialize|yaml\.load"`;
  templates compiled from user text; path joined with user input.
- Fix: no shell, fixed binary and argument list; templates are fixed and data is data; resolve the path and check it
  stays in the folder.

### 9. Sign-in, session and token
- Signal: JWT decoded without verifying (`jwt.decode`), algorithm not fixed, long expiry with no revocation, the same
  secret across environments, a default secret in the code (`|| 'secret'`); password reset with a guessable or reusable
  token; sign-in, code and reset without attempt limits; answers that tell whether the e-mail exists; password hash
  that is fast or unsalted; default or shared support accounts.
- Fix: verify with a fixed algorithm, issuer and audience; short access token and revocable refresh token; limit per
  account and per origin; argon2id, scrypt or bcrypt; MFA for administrators and staff.

### 10. No limits (what automated attackers use most)
- Signal: no limiter (`@nestjs/throttler`, gateway or load balancer) on sign-in, search, export, message sending, AI
  calls and expensive reports; `limit` from the request without a ceiling; sequential ids; a spec, playground or source
  map published in production.
- Fix: limit per account, tenant and origin; page ceiling; quota for exports; non-sequential public ids (they
  complement authorization, never replace it); specification and maps out of production or behind sign-in.

### 11. Business flows and money
- Signal: price, discount, balance or reservation status accepted from the client; a webhook without signature check or
  replay control; a refund, credit or cancel without role; two simultaneous requests that spend the same balance.
- Fix: value computed on the server; signature and unique event id; transaction or lock. This is critical risk.

### 12. Secrets and configuration
- Signal: credentials in code, image, front-end bundle, mobile app or installer; the same database user for every
  service; `CORS` with `origin: true` and credentials; verbose errors; state-changing routes with cookie sign-in and no
  CSRF protection. Never open environment files: list them by name.
- Fix: secret manager, one identity per service with the minimum, origin allowlist, generic error with an id.

### 13. Dependencies, image and CI
- Signal: the project's own audit command (`npm audit`, `pnpm audit`, `bun audit`), end-of-life runtime, no lockfile;
  workflows with `pull_request_target` that run the contributor's code, actions pinned by tag, write-all permissions,
  secrets printed, long-lived cloud keys.
- Fix: update what is reachable and exploited first; pin actions by SHA; `permissions:` minimum; federated identity
  instead of keys.

### 14. Desktop, mobile and on-premises clients
- Signal: a client that connects straight to the database; a database port open to the internet; the vendor's default
  database password; the same password at every customer; a permission checked only on the client; updates without
  signature; remote access without MFA.
- Fix: an API between client and database, or at least a private network and one password per installation; permission
  checked on the server; signed updates.

## Order and proof

- Order: exposed without login, then login of any customer, then staff. Within each: money and personal data first.
- After one finding, search the same mistake in the whole repository and in sibling repositories.
- Proof is a test in the repository, on local or test data, that shows the check is missing and passes with the fix.
  Never probe production, a customer's environment or a third party, and never write an attack tool to prove a point.
- What was not read is listed as not covered. "No findings" without the list of what was read is not a result.
