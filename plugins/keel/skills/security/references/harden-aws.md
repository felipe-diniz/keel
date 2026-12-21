# Harden AWS

Read when a system the team already has runs on AWS: identities and keys, EC2 and its metadata service, exposure, WAF,
logs, federated CI, and what to do there with a stolen key or an invaded instance. It is for defending what exists, not
advice to choose the provider. Base questions: [harden.md](harden.md); what runs inside the machine:
[harden-server.md](harden-server.md).

Checked in the official documentation on 2026-12-21. Items marked (*) came from a search excerpt of the official page,
not from the whole page: open it before relying on them. Confirm a command with `help` before proposing it.

## Identity

- Root user: MFA, no access key, not used day to day. In an organization, remove root credentials from member accounts.
- People through IAM Identity Center; workloads through roles. Every IAM user with a key goes on a list with owner and
  end date.
- GitHub Actions through OIDC, with `aud` equal to `sts.amazonaws.com` and `sub` narrowed to organization, repository
  and branch or environment.
- Access Analyzer finds access from outside the account and access nobody uses (*). Service control policies limit
  member accounts; they don't affect the management account.

## Exposure

- S3: the four Block Public Access settings on at the account level. New buckets block by default; old ones may not.
- Security groups open to `0.0.0.0/0` on anything but the web entry; Security Hub controls EC2.19, EC2.53 and EC2.54
  find them (*).
- RDS: `--no-publicly-accessible` (*). Lambda function URL with `AuthType` `NONE` answers anyone.
- Machines through Session Manager, with no inbound port and no SSH key (*).

## Metadata service

- Require version 2: `aws ec2 modify-instance-metadata-options --instance-id I --http-tokens required --http-endpoint
  enabled`. First see in the `MetadataNoToken` metric who still uses version 1. The account default is per region and
  changes only new instances. Containers need a hop limit of 2.
- It reduces theft of the role's credentials through SSRF or an open proxy. The code still validates the destination,
  and the role still has little power.

## Edge

- WAF rate-based rule: windows of 60, 120, 300 or 600 seconds, minimum limit 10, by address, forwarded address, header,
  cookie, path, TLS fingerprint and others. Managed groups start in Count (*), then block.
- The origin can't answer around CloudFront: origin access control for S3 with the distribution's `AWS:SourceArn`; for
  the load balancer, VPC origins, or a secret header with 403 as the default answer. CloudFront's prefix list alone
  lets in any customer's distribution.

## Logs

- By default: 90 days of management events per region. **Off by default:** data events (who read an object or a
  function call), a trail that keeps them, VPC Flow Logs (*), load balancer access logs (*), S3 access logs (*).
- One organization trail, in another account, with log file validation. GuardDuty covers management events, flow and
  DNS (*); S3, runtime, database and Lambda are separate plans.

## Secrets

- Secrets Manager with rotation, access per secret. Not in user data, image, variable printed by the build or parameter
  in plain text.

## In an incident

**Stolen key**, in AWS's order (*): preserve evidence, see what the key did, disable it, review CloudTrail, cut the
unknown identities, remove what was created, rotate the secrets it reached, protect root.

- Disable, don't delete: `aws iam update-access-key --access-key-id ID --status Inactive --user-name U`.
- **Temporary credentials already issued stay valid until they expire** (15 minutes to 36 hours). For a role, "Revoke
  active sessions" attaches `AWSRevokeOlderSessions`; it cuts legitimate sessions too, and does not apply to
  service-linked roles. Identity Center sessions are revoked there. For a user, attach a deny policy.
- An `AWSCompromisedKeyQuarantine` policy on a user means AWS saw the key exposed. Don't remove it and don't take it as
  enough. The newest version also blocks `cloudtrail:LookupEvents`: investigate with another identity.

**Invaded instance:**

1. `--disable-api-termination`; detach it from the Auto Scaling group, which would otherwise replace it and destroy the
   evidence (termination protection doesn't stop the group).
2. Memory first, if there is a tool ready; then `aws ec2 create-snapshot --volume-id V` for each volume. A snapshot has
   no memory (*).
3. Isolate with a security group that allows nothing, and remove the others. **Connections already tracked go on:** a
   network ACL breaks them, but affects the whole subnet.
4. Revoke the sessions of the instance's role: its credentials may be used from outside.
5. Rebuild from a clean image ([harden-server.md](harden-server.md) §The machine may be invaded).

**Agentic tools.** AWS published detection guidance for ARTEX (*): look for resource and session names starting with
`artex` or `artx` and for the tool's user agents in CloudTrail, load balancer, CloudFront and web server logs. Finding
nothing does not prove a clean account.

## Sources

- https://aws.amazon.com/blogs/security/what-to-do-when-you-suspect-a-security-event-in-your-aws-account/ (*)
- https://aws.amazon.com/blogs/security/how-to-detect-and-defend-against-artex-ai-agent-activity-in-your-aws-environment/ (*)
- https://docs.aws.amazon.com/IAM/latest/UserGuide/id_credentials_temp_control-access_disable-perms.html
- https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_use_revoke-sessions.html
- https://docs.aws.amazon.com/aws-managed-policy/latest/reference/AWSCompromisedKeyQuarantineV4.html
- https://docs.aws.amazon.com/guardduty/latest/ug/compromised-ec2.html
- https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/security-group-connection-tracking.html
- https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configuring-IMDS-existing-instances.html
- https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-control-block-public-access.html
- https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/restrict-access-to-load-balancer.html
- https://docs.aws.amazon.com/IAM/latest/UserGuide/root-user-best-practices.html
