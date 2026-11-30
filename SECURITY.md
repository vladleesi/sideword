# Security policy

Security fixes target the latest `main` code; Sideword is pre-1.0.

## Report a vulnerability

Use GitHub **Security → Report a vulnerability** when available. Otherwise request
a private contact channel without sharing details publicly. Include the affected
version, reproduction steps and impact in your private report. Expect an initial
acknowledgement within seven days.

## Security limits

Sideword’s current HPKE envelope provides no recipient forward secrecy or
post-compromise recovery. Verify first-contact fingerprints separately. See the
[versioned security review](docs/SECURITY_REVIEW.md) for evidence and remaining risks.
