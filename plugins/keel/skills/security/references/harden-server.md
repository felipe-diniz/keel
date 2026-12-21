# Harden a VPS, virtual machine or own server

Read when something runs on a machine the team administers, at any provider or at the customer's site: Linux or Windows,
Docker, reverse proxy, databases, remote access; or when such a machine may have been invaded. Base questions:
[harden.md](harden.md).

Checked in official documentation on 2026-12-21; items marked (*) are common practice not confirmed there. Check the
version installed before proposing a setting. Every command under "Look" only reads.

## Before any change

Keep the provider's console or a second session open. Allow your own access before turning on a firewall. Test the
configuration before the reload. Take a snapshot.

## Remote access

- Linux: `PermitRootLogin no`, `PasswordAuthentication no`, `KbdInteractiveAuthentication no`, `AllowUsers` with names.
  The first value found for a directive wins, so a file in `/etc/ssh/sshd_config.d/` can override yours: read the
  effective result with `sudo sshd -T`, and test with `sudo sshd -t` before restarting.
- Windows: RDP is never open to the internet. VPN or gateway with MFA, network level authentication, account lockout
  (10 attempts is Microsoft's starting point).
- One account per person. Remote support tools count as remote access: list them, MFA, remove the unused.

## Network

- Deny incoming by default; open only the web ports, and remote access only from known addresses or the VPN. The
  provider's firewall comes before the machine's: use both.
- **Docker goes around ufw.** A published port (`-p 3306:3306`) answers from the internet even with ufw denying it.
  Publish on `127.0.0.1:`, or don't publish and use the Docker network; filter in the `DOCKER-USER` chain (it doesn't
  exist with Docker's nftables backend). Before Docker 28, a port published on localhost could be reached by machines on
  the same local network.
- Look: `sudo ss -tulpn`, `sudo ufw status verbose`, `sudo nft list ruleset`, `docker ps` (column PORTS). Then check
  from outside, on your own address only.

## Reverse proxy

- The application listens on localhost or a private network; only the proxy is public.
- Behind a CDN, the origin accepts only the CDN. Its address ranges are shared by every customer of the CDN: add an
  authenticated origin or a tunnel.
- Client address: trust the forwarded header only from the known proxy (Nginx `set_real_ip_from`, `real_ip_header`,
  `real_ip_recursive on`; Caddy `trusted_proxies`, none by default). Otherwise anyone forges the address and escapes the
  limit.
- Limit: Nginx `limit_req_zone` and `limit_req` (answers 503 unless `limit_req_status` changes it). Caddy has no
  limiter in its standard directives: it takes a third-party module in a custom build, or the limit goes in the
  application.

## Docker

- The `docker` group is root on the machine. So is whoever reaches the socket (*): don't mount `/var/run/docker.sock`
  in a container, and never open the daemon port without TLS.
- Run with `--user`, `--read-only`, `--cap-drop ALL` plus what is needed, `--security-opt no-new-privileges`, and
  memory and process limits. Image pinned by digest and rebuilt for updates.

## Databases

- Never on the internet. Defaults differ: MySQL listens on every interface (`bind_address` `*`), and so does Firebird
  (`RemoteBindAddress` empty, port 3050); PostgreSQL and MongoDB start on localhost, until someone changes it.
- MySQL: `mysql_secure_installation`; one user per application, without administrative grants or `%` as host.
- MongoDB: access control on (`security.authorization: enabled` (*)), and `bindIp` limited.
- Firebird: installations carry the known `SYSDBA` default password on old versions and copied setups: change it on
  every one, one password per site. `WireCrypt = Required` on the server encrypts the connection; old clients may force
  it down, so check.
- A desktop system that needs the database from another site goes through a VPN, never through an open port.

## Updates

- Ubuntu and Debian: `unattended-upgrades` on, and a plan to restart (automatic restart is off by default). Look:
  `sudo unattended-upgrade -v --dry-run`.
- Windows: automatic installation, not only download. `Get-HotFix` doesn't list everything.
- A system past its end of support, facing the internet, is replaced or put behind the VPN.

## Record

- Send system, proxy, application and database logs to another machine or service: who takes the server erases the
  local ones.
- Windows: audit policy for sign-in, accounts, services and tasks; PowerShell script block logging (event 4104).
  Events to alert on: 4625 in volume, 4720 (account created), 4732 (added to a local group), 4697 (service), 4698
  (task), 1102 (log cleared).
- Backup leaves the machine, with a credential the machine can't use to delete.

## The machine may be invaded

1. **Isolate, don't turn off.** Cut the network by the provider's firewall or console, in and out, leaving only your
   access, after saving the current rules (the undo). Turning off loses memory and connections; do it only when it can't
   be disconnected. When the whole machine can't stop, or there is no firewall outside it:

| Cut | Step | Undo |
|---|---|---|
| published containers, in and out | `sudo iptables -I DOCKER-USER -i IFACE -j DROP`, and the same with `-o IFACE`; repeat with `ip6tables` if there is IPv6 | the same with `-D` |
| one container | `docker network disconnect NETWORK CONTAINER` (*) | `docker network connect NETWORK CONTAINER` |
| one route | Nginx `location /route { return 503; }`, then `sudo nginx -t` and reload; check that no other port serves it | remove the block and reload |

   ufw does not cut a published container. These leave the machine itself connected: weaker than the provider's firewall.
2. **Copy, most volatile first:** connections and sessions, memory, processes and open files, network configuration,
   then the disk snapshot and the logs. Write the output outside the machine. Tools on an invaded machine may lie:
   compare with the snapshot mounted elsewhere. Names of a container's variables, without values: `docker inspect
   --format '{{range .Config.Env}}{{println .}}{{end}}' CONTAINER | cut -d= -f1`.
3. **Look for what stayed.**

| Linux | Windows |
|---|---|
| `systemctl list-timers --all`, `systemctl list-unit-files --state=enabled`, new files in `/etc/systemd/system` | `Get-Service`, `Get-ScheduledTask` |
| `crontab -l -u USER` for every user, `/etc/cron*` | keys `Run` and `RunOnce` in `HKLM` and `HKCU` |
| `/etc/passwd`, `sudo` rules, every `authorized_keys` | `Get-LocalUser`, `Get-LocalGroupMember` of the administrators group (its name changes with the language) |
| `last -x`, `journalctl -u ssh`, `sudo lastb` (*) | sign-in events above, `Get-MpComputerStatus` |
| `/tmp`, `/var/tmp`, `/dev/shm`, web root, files changed since the first sign (*) | WMI subscriptions in `root/subscription`, Autoruns from Sysinternals |
| `debsums -c` or `rpm -Va` (a good attacker defeats them) | remote access tools and new programs |
| `docker ps -a`, `docker images`, compose files | web root and temporary folders |

4. **Rebuild.** With administrator access taken, the machine is not cleaned: a new one from a clean image, updated
   and closed before going online, data restored from before the first sign, and every secret that was on it rotated,
   keys used to reach other machines included. Then look at those machines.

The full order, the communication and the deliverable are in [respond.md](respond.md).

## Sources

- https://man.openbsd.org/sshd_config and https://ubuntu.com/server/docs/how-to/security/openssh-server/
- https://docs.docker.com/engine/network/packet-filtering-firewalls/ and https://docs.docker.com/engine/network/port-publishing/
- https://docs.docker.com/engine/security/ and https://docs.docker.com/engine/install/linux-postinstall/
- https://nginx.org/en/docs/http/ngx_http_limit_req_module.html and https://caddyserver.com/docs/caddyfile/options
- https://dev.mysql.com/doc/refman/8.4/en/server-system-variables.html
- https://firebirdsql.org/docs/html/en/refdocs/fbconf/firebird-configuration-reference.html
- https://www.mongodb.com/docs/manual/administration/security-checklist/
- https://www.cisa.gov/stopransomware/ransomware-guide and https://www.cisa.gov/news-events/cybersecurity-advisories/aa20-245a
- https://learn.microsoft.com/en-us/windows-server/identity/ad-ds/plan/appendix-l--events-to-monitor
- https://nvlpubs.nist.gov/nistpubs/legacy/sp/nistspecialpublication800-86.pdf
