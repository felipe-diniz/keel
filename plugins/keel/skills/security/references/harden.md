# Harden any environment

Read when closing exposure outside the code, on any host: internet surface, access, secrets, network, data, logs,
backup and delivery. This is the base; the exact settings are in [harden-server.md](harden-server.md) (VPS, virtual
machine, own server, Docker), [harden-gcp.md](harden-gcp.md) and [harden-aws.md](harden-aws.md). On another provider,
ask the same questions with its official documentation.

Hybrid is the rule: a cloud application, a server someone rented years ago and a machine at the customer's site. Read
one file per place where something runs. During an intrusion, go straight to that file and leave this one for later.

## Inventory before settings

What nobody remembers is what gets used. List, with an owner for each:

- Domains and subdomains, public addresses, open ports, test and old versions, admin panels, repositories, buckets.
- Who has access: people, former staff, suppliers, service accounts, API keys, remote access tools.
- Where the data is: databases, replicas, dumps, backups, spreadsheets, analytics, customers' machines.

No owner and no use: turn it off first, delete later.

## The ten questions

| # | Question | Good answer |
|---|---|---|
| 1 | What answers from the internet? | only the web entry; database, cache, admin, metrics and remote access are private |
| 2 | Can the origin be reached around the protection layer? | no: the origin accepts only the proxy, CDN or load balancer |
| 3 | Who can change production? | named people, MFA that resists phishing, no shared account, former staff removed |
| 4 | What does each service's identity reach? | only what it uses; one identity per service and environment |
| 5 | Which credentials never expire? | none, or listed with owner, reason and rotation date |
| 6 | Where can the server connect to? | only the destinations it needs; never the metadata service through user input |
| 7 | How much can one client ask? | limits per account, tenant and origin; a ceiling on scale and cost |
| 8 | Would we see it? | logs from every layer, outside the reach of the application, with alerts someone answers |
| 9 | Could we come back? | backup the production identity can't delete, restored in a test, with the time it took |
| 10 | Can the build be used against us? | protected branch, review, minimum token, pinned dependencies and actions, no long-lived key |

## Order of work

1. Today: close databases and remote access open to the internet, turn off what has no owner, MFA for administrators,
   revoke keys of former staff and suppliers.
2. This week: identities per service, secrets in a manager, origin closed behind the proxy, limits on sign-in and
   expensive routes, logs on and kept.
3. This month: restricted outbound traffic, federated CI, restore test, alerts with an owner, rehearsal of
   [respond.md](respond.md).
4. Always: updates (what is exposed and known to be exploited first), access review each quarter, inventory at every new
   service.

## Changing production safely

- Read the current state and save it before the change; it is the undo.
- Watch first where the tool allows it (preview, count, report only), then enforce.
- One change at a time, with a check that the legitimate user still gets in, and a second open session or console
  before touching remote access or firewall, so nobody is locked out.
- Record it in the infrastructure code: a manual fix disappears on the next deploy.

## A web application firewall is a seat belt

It slows generic attacks and buys time to fix. It does not see broken authorization, another tenant's id or an abused
business flow. A rule there is never the fix of a hole in the code.

## Sources

- https://www.cisa.gov/news-events/alerts/2026/11/30/defending-against-malicious-use-agentic-offensive-frameworks
- https://api-security.owasp.org/editions/2023/en/0x11-t10 and https://top10.owasp.org/2025
