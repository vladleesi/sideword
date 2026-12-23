# Invite, session and conversation lifecycle

Invites authorize admission, sessions authenticate an identity, and memberships grant
chat access. One identity can join several chats. Names are unverified membership labels;
public IDs and keys remain shared across that identity's rooms.

| Action | Effect |
| --- | --- |
| Open an invite | Shows admission UI; consumes no slot. A different invite pauses that tab until activation. |
| Activate | Valid session/key or saved invite resume credential/key reuses the identity. Otherwise creates one; a public key alone cannot recover it. New protected rooms require their password. |
| Consume/seal invite | Stops new joins; authorized reconnects/refresh continue. |
| Revoke/expire/delete invite | Blocks admission, resume and sessions issued through it. Keeps memberships. |
| Revoke/expire session | Blocks that session; other sessions and invite resume credentials survive. |
| Deactivate/delete user | Blocks the identity across chats; deletion also removes server identity/memberships/relay data. |
| Close chat | Blocks joins, sends, delivery, status/viewing and presence. Retains memberships, queues and local history. |
| Reopen chat | Resumes authorized delivery within original deadlines; restores no invalid credentials. |
| Delete chat | Removes server chat/memberships/relay data and tombstones invites; cannot erase local copies. |

## Membership and revocation

Sessions access all of their identity's memberships. Revoking room A's invite does
not remove A membership: a valid session from room B still accesses A. Close A to
stop everyone; deactivate a user to block that identity. Room-specific removal is absent.
Invalid supplied authentication is rejected, never treated as anonymous admission.
Room names survive reconnects; a new room can use a different name.

Closed chats allow archive reconnects, late exact durable ACKs and own-outbox deletion.
Queue expiry continues during closure. Session refresh never extends absolute lifetime.

## Persistence, devices and reconnects

Each origin, browser profile and device has its own keys and participant identity.
Same-origin tabs coordinate renewal using a shared handle and HttpOnly cookie.
Access tokens stay in tab memory. Use a dedicated trusted hostname. Clearing cookies
can prevent recovery, and clearing site storage can permanently lose keys, history
and pending sends. Neither action frees a participant slot.

Verified-key marks belong to one browser profile. They are not shared with other devices
and disappear when device storage is reset.

New members receive only messages addressed to them. Ordinary server restarts retain
pending deliveries. Restoring a logical backup omits them. Closing or deleting a
chat cannot erase a participant’s saved history or downloads.
[Browser admission](API.md#bundled-browser-admission) · [Backups](UPGRADING.md#backups)
