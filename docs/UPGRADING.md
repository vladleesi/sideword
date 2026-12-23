# Backups, upgrades and recovery

[Setup](../README.md#setup) · [Changelog](../CHANGELOG.md) · [Security](SECURITY_REVIEW.md)

## Upgrade

**Upgrading to 0.27.0 from any older release requires a fresh database, new invites
and matching client assets.** Only configuration bundle v3 is accepted.
Browser keys and history from 0.26.0 stay readable. Releases before 0.26.0 used
another browser store: their history stays there and pending v1 messages cannot be delivered. Keep the old database and matching application
offline if you need that state.

| Deployment | Server state |
| --- | --- |
| Actions upgrade to a higher pre-1.0 version | Resets all users, memberships, invites, queues, sessions, delivery evidence and admin accounts. Recreate admins and issue new invites. |
| Same-version redeploy | Preserves the database and creates an encrypted logical backup during replacement. |
| Stable release (1.0+) | Preserves data and rejects incompatible schemas. Downgrades are blocked. |
| Manual pre-1.0 upgrade | Stop writers and select fresh persistent storage. SQLite 3.35+ is required and startup rejects WAL. |

Keep the Compose project name, volume, database path and secrets consistent. Stop
external writers. The deployer keeps the original database and image recoverable
until health, image and public-route isolation checks pass. Successful reset removes
the original files and inventoried backups. Manage external copies separately.

If verification fails, preserve recovery records and files. Retry the same deployment
to restore the previous state or finish verified cleanup. Uncertain recovery leaves
the service offline. A non-reset activation failure retains the backup and previous
image. Inspect unversioned data or a missing rollback image before proceeding.
Browser-local state survives relay resets. Never replay an old outbox into a recreated room.

## Backups

Use OpenSSL 3+ and Python 3.11+ with SQLite serialization. Generate a passphrase-protected
RSA recovery key (3072 bits or more) offline. Keep a tested second offline copy.
Verify the public certificate fingerprint separately, then install it as
`backup-recipient.pem` beside the host Compose file. Only the deployer should be
able to change it. Same-version deployments require it before stopping the service.

```sh
# On the offline recovery machine. OpenSSL prompts for a private-key passphrase.
openssl req -x509 -newkey rsa:3072 -sha256 -days 3650 -subj /CN=Sideword-recovery -keyout recovery-key.pem -out backup-recipient.pem
openssl x509 -in backup-recipient.pem -noout -fingerprint -sha256

# On the backup host
python -m scripts.deploy backup --source data/sideword.sqlite3 --recipient backup-recipient.pem --destination backup.sqlite3.cms
python -m scripts.export_config --recipient backup-recipient.pem --output configuration.json.cms
```

| Copy | Contents |
| --- | --- |
| Encrypted SQLite backup | Configuration, credentials and retry/ACK evidence. Queued content and deleted free pages are omitted. Allow RAM for the logical image. |
| Encrypted CLI export | Configuration JSON without sessions or delivery evidence. Decrypt offline before importing. |
| Admin **Download JSON** | Plaintext configuration including invite credentials. Protect and remove the download after use. |

The CLI writes new CMS archives using AES-256-GCM and RSA-OAEP/SHA-256. Anyone
with the public certificate can create an archive. Track its provenance separately.
Retain old recovery keys for their archives and test a restore when rotating keys.
Exclude live SQLite files and journals from snapshot jobs if queued content must
not survive there. Browser history and existing external copies have separate retention.

## Restore safely

In a new private offline directory, decrypt to a temporary file. OpenSSL may write
plaintext before it verifies the tag. Use the output only on success and discard a
partial file on failure.

```sh
(umask 077 && openssl cms -decrypt -binary -inform DER -in backup.sqlite3.cms -recip backup-recipient.pem -inkey recovery-key.pem -out restore.tmp && mv restore.tmp restored.sqlite3)
```

Snapshots can revive revoked credentials and undo later policy changes:

1. Stop writers and block external access. Check SQLite integrity and restore matching code, assets and data.
2. Rotate `SIDEWORD_SECRET_KEY` on every worker.
3. In one transaction delete `refresh_uses`, then `client_sessions`, then `admin_sessions`.
4. Reapply invite revocations, closures, deactivations and password resets made since backup.
5. Verify old JWTs/refresh credentials fail and test recovery before reopening access.

Invite resume credentials/passwords survive key rotation; revoke/change them separately.
Backups retain delivery IDs/evidence but omit pending content; affected sends show
unavailable. Older snapshots also lose later retry evidence: verify before resending.

## Rollback

Use the target release's matching code/assets/backup, test offline and follow
[credential invalidation](#restore-safely). Newer data/protections may be lost.

## Public deployment controls

- Require HTTPS/WSS. Block `/admin` and descendants, `/docs`, `/redoc`, `/openapi.json`
  over HTTP **and WS**. Proxy restricted **8001**; Docker's **8000** includes admin.
- Route aliases to one process/database. Independent workers do not share connections;
  disable presence across them. Trust only actual proxy IPs in `SIDEWORD_TRUSTED_PROXY_IPS`
  (shared runner) or `FORWARDED_ALLOW_IPS` (Uvicorn/Docker), never `*`.
- Limits apply per client address, so the proxy must pass the real one. If every user
  appears under the proxy's address, or many share one NAT, they share
  `SIDEWORD_MAX_UPLOADS_PER_PEER` (3) and `SIDEWORD_MAX_WS_PER_PEER` (32); buffer request
  bodies at the proxy or raise both. One IPv6 `/64` counts as one address.
- Redact invite URLs, request bodies, Authorization, cookies and WS auth at every layer.
  Use `--no-access-log --log-level warning`; WS URLs otherwise reach INFO logs.
- Set gateway/time/resource limits. Allow send bodies up to 10 MiB, other bodies 2 MiB,
  outbound WS 4 MiB. Group copies multiply resources; four HTTP operations can hold
  40 MiB of bodies before additional JSON/base64/ORM/WS copies. Measure runtime memory
  and set host budgets; wire limits are not RSS guarantees. Lower limits may reject files.
- Preserve transport ping/pong, TLS certificate checks and private no-store protections.
  See [API limits](API.md#send-retries-and-capacity) and [.env.example](../.env.example).

### Link-preview service

Previews are off unless the relay has `SIDEWORD_LINK_PREVIEW_SERVICE_URL` and
`SIDEWORD_LINK_PREVIEW_TOKEN` (32+ random characters). The relay authenticates and
rate-limits users, then forwards to a separate fetcher; it never fetches URLs itself. Only
senders request previews; recipients receive them inside encrypted messages.
Previews use their own concurrency limit, not the message request slots.

Run the fetcher with [docker-compose.link-preview.yml](../docker-compose.link-preview.yml):
same image, no database, volumes, `.env` or published ports, read-only and resource-limited.
The Actions deployer starts only `sideword`; recreate `link-preview` after image updates.

The fetcher's address checks are not a network boundary. Restrict its `sw-preview0` bridge
on the host to DNS at your resolver and TCP 443 to public addresses:

```sh
iptables -N SIDEWORD-PREVIEW
iptables -A SIDEWORD-PREVIEW -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
iptables -A SIDEWORD-PREVIEW -d RESOLVER_IP -p udp --dport 53 -j RETURN
iptables -A SIDEWORD-PREVIEW -d RESOLVER_IP -p tcp --dport 53 -j RETURN
iptables -A SIDEWORD-PREVIEW -d 0.0.0.0/8,10.0.0.0/8,100.64.0.0/10,127.0.0.0/8,169.254.0.0/16,172.16.0.0/12,192.0.0.0/24,192.168.0.0/16,198.18.0.0/15,224.0.0.0/3 -j DROP
iptables -A SIDEWORD-PREVIEW -p tcp --dport 443 -j RETURN
iptables -A SIDEWORD-PREVIEW -j DROP
iptables -I DOCKER-USER -i sw-preview0 -j SIDEWORD-PREVIEW
```

Persist the rules. With IPv6 enabled, apply equivalent `ip6tables` rules (TCP 443 to global
unicast only); host `INPUT` filtering on the bridge must still allow ICMPv6 neighbor discovery,
or IPv6 connections fail. Verify that private, metadata and non-443 destinations fail from the
container. Fetched sites see the fetcher's address; the relay can link accounts to requested URLs.
Neither component logs or stores them.

### Public asset transfers

Cache/compress only public `/static/` GET/HEAD responses; retain gzip, ETag/Last-Modified,
query-string cache keys and `public, max-age=3600, must-revalidate`. Deploy templates/assets
together and advance revisions; old revision URLs serve current files. Purge reused revisions
on rollback. Keep client/invite/API/admin/redirect/error responses `no-store`, uncompressed,
and preserve WS/private buffering rules. Verify proxy/CDN behavior after deployment.
