# Security review

**Sideword 0.27.0 · 2026-12-23.** Engineering assessment: **7.5/10**, unchanged since 0.26.0. This is a qualitative judgment. The largest remaining risk is disclosure of recorded traffic after a recipient key is stolen. [Private reporting](../SECURITY.md)

## Encryption and identity

Each sender encrypts separately to each recipient using RFC 9180 Auth mode with P-256, HKDF-SHA256 and AES-256-GCM. This supports offline delivery in direct and group chats. Work and bandwidth grow with the number of recipients. The browser verifies that its non-exportable encryption and storage keys survive an IndexedDB round trip before claiming an invite. This preserves the P-256 choice in commit `5d25592` after WebKit returned unusable stored X25519 keys. [Wire format](PROTOCOL.md#wire-representation) · [WebKit issue](https://bugs.webkit.org/show_bug.cgi?id=312279)

| Threat | What remains exposed |
| --- | --- |
| Recipient key theft | Recorded and future inbound traffic. An attacker can impersonate senders to that recipient. HPKE has no recipient forward secrecy or post-compromise recovery. |
| First contact or compromised website | A substituted first key or roster can pass first-use checks. Compare full fingerprints through another trusted channel. Malicious served code can read plaintext and use device keys. |
| Traffic observation | The relay sees identities, memberships, routing, timing, sizes and receipts. The relay and preview fetcher see sender-requested URLs, including unsent drafts. |
| Quantum or AI-assisted cryptanalysis | A sufficiently capable quantum computer could recover P-256 secrets from recorded traffic. Published reduced-round AES results do not establish a break of the full suite. [NIST ML-KEM](https://csrc.nist.gov/pubs/fips/203/final) · [AES research](https://assets.claude.com/c88771e1bf5ee8885349eed05e5484c0e5f7e02b.pdf) |

An isolated MLS prototype exercised two- and three-member groups, delayed media, crash retries and old-epoch eviction. Shipping MLS would require authenticated membership changes, atomic key-state and outbox writes, a policy for late messages, and reviewed browser key storage. The tested library serializes private key bytes. [Experiment](../scripts/mls-prototype/experiment.test.js) · [RFC 9420](https://www.rfc-editor.org/rfc/rfc9420.html)

## Admission and sessions

Invite secrets travel in fragments and POST bodies. The TLS terminator and application see submitted credentials. Scrypt-protected room passwords, persistent guess limits and serialized admission protect participant slots. HTTP and WebSocket operations check live session and membership state. [Access and revocation rules](SESSION_LIFECYCLE.md)

Access JWTs stay in tab memory. Browser renewal and recovery require both a stored handle and an HttpOnly device cookie. HTTPS uses a host-only Secure cookie. Plain loopback uses a separate cookie for WebKit. A copied IndexedDB record alone cannot renew a session. A stolen bearer can act within its live session, including deleting queued deliveries. Keep credentials and bodies out of proxy and application logs. Limits per client address bound request rates, slow uploads and open sockets; many addresses together can still exhaust a server. [Browser API](API.md#bundled-browser-admission)

## Delivery, local storage and retention

- The client authenticates, decrypts and saves each message before acknowledging its exact delivery. File bytes have a separate acknowledgement. The relay deletes each recipient’s copy after ACK or expiry (seven days by default). Viewing a card does not prove someone opened its file. [Delivery contract](API.md#acknowledge-server-side-deletion)
- Local history and outboxes use AES-256-GCM. Downloads remain ordinary files. Recently used emoji are stored in plaintext device preferences. Verified-key marks are stored without encryption or authentication, so someone who can write to this browser profile can forge one; they never unblock a changed key. Treat filenames, links, reply excerpts and preview content as sender-provided. The relay cannot inspect encrypted files for malware. [Client requirements](PROTOCOL.md)
- Operational backups and CLI exports are encrypted to an offline recovery recipient. The admin JSON download is plaintext. Restoring older metadata can revive revoked credentials. SQLite deletion cannot guarantee physical erasure from media or external snapshots. [Backup and restore](UPGRADING.md#restore-safely)

## Verification record and gaps

| Checked for 0.26.0 | Evidence |
| --- | --- |
| HPKE interoperability and rejection | JavaScript and PyCryptodome exchanged ciphertext in both directions. macOS CryptoKit opened a JavaScript envelope. Tests reject Base mode, wrong sender/context, tampering and v1 envelopes. [Crypto tests](../tests/client_crypto.test.cjs) · [Independent receiver](../tests/test_attachments.py) |
| Sessions and delivery | Tests cover cookie binding, rotation/replay, revocation, retry after lost replies, exact ACKs, storage failures and separate media delivery. [Admission](../tests/test_invite_protection.py) · [Delivery](../tests/client_delivery.test.cjs) |
| Recovery and build | A disposable restore recovered configuration and delivery evidence with an empty content queue. The HPKE bundle rebuilt byte-for-byte. The checked Python and npm environments had zero reported advisories. Trivy 0.76.2 reported zero High/Critical findings on the local Python 3.15.2 Alpine image. [Restore tests](../tests/test_secure_deletion.py) · [Scan policy](../CONTRIBUTING.md#security-checks) |

| Added for 0.27.0 | Evidence |
| --- | --- |
| Limits and hostile input | Tests cover per-address upload and socket limits, IPv6 grouping, unknown-admin timing work, malformed WebSocket frames and preview encodings. Removing each protection made its test fail. [Limits](../tests/test_service_limits.py) |
| Delivery under load | Tests cover slow WebSocket readers, concurrent pushes, query counts and quota index use. [Relay tests](../tests/test_relay_efficiency.py) |
| Verified keys and new client states | Tests cover marks bound to one exact fingerprint, changed keys staying blocked, and unreadable storage never offering a new join. The redesign has not been viewed in a browser. [Client tests](../tests/client_redesign.test.cjs) |

An independent audit of the shipped integration remains outstanding. Local tests do not verify physical iOS/Android devices, real Safari storage, native browser image decoding, production proxy/IAM/firewall settings or recovery with an operator’s actual keys. Test the offline restore before deployment.
