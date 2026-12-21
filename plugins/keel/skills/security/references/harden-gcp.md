# Harden Google Cloud

Read when the system runs on Google Cloud: Cloud Run, load balancer and Cloud Armor, IAM, Secret Manager, audit logs,
federated CI, and what to do there with a stolen credential or a changed revision. Base questions:
[harden.md](harden.md).

Checked in the official documentation on 2026-12-21. Confirm a flag with `--help` before proposing it.

## Entry

- **Cloud Run behind the load balancer only:** `--ingress internal-and-cloud-load-balancing`, or `internal` for what
  has no public use. Without it, the default `run.app` address goes around Cloud Armor. `--no-default-url` removes that
  address, and breaks Scheduler, Tasks and Pub/Sub calls that use it.
- **Who may call:** a service that is not public requires the invoker check. List every service open to `allUsers` or
  with the check disabled; the organization policy `run.managed.requireInvokerIam` prevents new ones.
- **Tagged revisions** have their own address: an old vulnerable version may still answer. Remove unused tags.
- **Ceiling:** `--max` per service limits cost and load on the database. `--max 0` removes the limit; to stop a
  service, `--scaling=0`.

## Cloud Armor

- Rate limit with `throttle` or `rate-based-ban`, on sign-in, reset, search and export first. The key can combine up to
  three of address, header, cookie, path, TLS fingerprint and others. Behind another proxy, use the key that reads the
  forwarded address. Limits are approximate and per region.
- Preconfigured rules (`evaluatePreconfiguredWaf`) start at sensitivity 1 and with `--preview`; read the log, then
  enforce. By default only the first 64 kB of the body is inspected.
- Adaptive Protection without the Enterprise tier gives only a basic alert.

## Identity

- One service account per service. The default compute account may hold Editor: don't use it. The constraint
  `iam.automaticIamGrantsForDefaultServiceAccounts` stops the automatic grant.
- No keys: `iam.managed.disableServiceAccountKeyCreation` and `iam.managed.disableServiceAccountKeyUpload`.
- GitHub Actions through Workload Identity Federation, always with an attribute condition on the organization and
  repository, by numeric id when possible. A pool without a narrow condition accepts more than intended.
- Look for `roles/owner`, `roles/editor`, `roles/iam.serviceAccountTokenCreator` and `roles/iam.serviceAccountUser`:
  they are the usual path from one service to the whole project.

## Metadata and outbound traffic

- The metadata server gives the service's access token to whoever can make the server call it. It requires the header
  `Metadata-Flavor: Google`, which stops only the simplest SSRF. The real limits are a validated destination in the code
  and an identity with little power.
- Outbound: `--vpc-egress=all-traffic` with firewall rules by network tag. The documentation read does not say that the
  firewall blocks the metadata server on Cloud Run: don't assume it.

## Secrets

- In Secret Manager, access per secret and not per project. As an environment variable, `latest` is resolved when the
  instance starts: pin the version and redeploy on rotation. As a volume, it is read at each access.
- Rotate: add version, deploy, `gcloud secrets versions disable`, check, destroy later.

## Logs

- On by default: Admin Activity and System Event (400 days in `_Required`). `_Default` keeps 30 days: raise it or
  export.
- **Off by default: Data Access**, except BigQuery. Without it there is no record of who read a secret or an object.
  Turn it on for Secret Manager, IAM and Cloud Storage; the cost follows the volume.
- Cloud Run writes request logs. Runtime threat detection for Cloud Run needs a paid Security Command Center tier.

## In an incident

- **Stolen service account key:** disabling or deleting the key does not end tokens already issued: they last 60
  minutes, or up to 12 hours where extended. To cut now, disable the service account or apply a deny policy (it stops the
  services that use it). Then new key or no key, remove undue `serviceAccountTokenCreator`, wait out the token
  lifetime, enable again, look for what was created and delete it after copying the evidence.
- **Changed or vulnerable revision:** `gcloud run services update-traffic SERVICE --to-revisions REVISION=100` returns to
  a good one; `--ingress internal` closes the public entry. Old revisions stay until deleted: keep the suspicious
  one, without tag, and record its image digest, identity and variables by name.
- **Evidence:** export Logging to a bucket in another project with locked retention. No official procedure for
  preserving a Cloud Run instance was found: assume its disk and memory are lost.

## Sources

- https://docs.cloud.google.com/docs/security/compromised-credentials
- https://docs.cloud.google.com/run/docs/securing/ingress and https://docs.cloud.google.com/run/docs/securing/service-identity
- https://docs.cloud.google.com/run/docs/rollouts-rollbacks-traffic-migration
- https://docs.cloud.google.com/run/docs/configuring/services/secrets and https://docs.cloud.google.com/run/docs/configuring/vpc-direct-vpc
- https://docs.cloud.google.com/armor/docs/rate-limiting-overview and https://docs.cloud.google.com/armor/docs/waf-rules
- https://docs.cloud.google.com/logging/docs/audit and https://docs.cloud.google.com/logging/docs/store-log-entries
- https://docs.cloud.google.com/iam/docs/workload-identity-federation-with-deployment-pipelines
- https://docs.cloud.google.com/resource-manager/docs/organization-policy/restricting-service-accounts
