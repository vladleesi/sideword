<p align="center"><img src="docs/mark.svg" alt="Sideword" width="96" height="96"></p>

<h1 align="center">Sideword</h1>

<p align="center">
  <a href="https://github.com/vladleesi/sideword/releases/latest"><img src="https://img.shields.io/github/v/release/vladleesi/sideword?style=flat-square&amp;label=Release" alt="Latest release"></a>
  <a href="https://github.com/vladleesi/sideword/actions/workflows/test.yml?query=branch%3Adevelop"><img src="https://img.shields.io/github/actions/workflow/status/vladleesi/sideword/test.yml?branch=develop&amp;event=push&amp;label=Tests&amp;style=flat-square" alt="Tests on develop"></a>
  <a href="#run-locally"><img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat-square&amp;logo=python&amp;logoColor=white" alt="Python 3.12+"></a>
  <a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/FastAPI-009688?style=flat-square&amp;logo=fastapi&amp;logoColor=white" alt="FastAPI"></a>
  <a href="https://www.sqlite.org/"><img src="https://img.shields.io/badge/SQLite-003B57?style=flat-square&amp;logo=sqlite&amp;logoColor=white" alt="SQLite"></a>
  <a href="#docker"><img src="https://img.shields.io/badge/Docker-2496ED?style=flat-square&amp;logo=docker&amp;logoColor=white" alt="Docker"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-yellow.svg?style=flat-square" alt="License: MIT"></a>
</p>

Sideword is a self-hosted, end-to-end encrypted messenger for individual and group chats.
An administrator shares an invite, and participants join in their browser. The web client,
admin interface and FastAPI/SQLite relay ship together.

Send text, replies, reactions and files up to 1 MiB (less in large groups). The browser
saves encrypted history and retries interrupted sends. WebSocket delivery falls back
to HTTP polling. Optional [link previews](docs/UPGRADING.md#link-preview-service)
disclose the sender’s requested URL to the relay and fetcher.

Compare peer fingerprints through a trusted channel. A stolen recipient key can expose
recorded traffic. Browser keys and history are device-local, and clearing site storage
can permanently lose them. [Security review](docs/SECURITY_REVIEW.md)

## Getting started

### Setup

Use Docker with Compose v2, or Python 3.12+ for a local installation.

```sh
git clone https://github.com/vladleesi/sideword.git
cd sideword
cp .env.example .env
```

Set `SIDEWORD_ADMIN_USERNAME`, `SIDEWORD_ADMIN_PASSWORD` and a random
`SIDEWORD_SECRET_KEY` in `.env`. Generate the signing secret with:

```sh
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

Keep `.env` private. Review [.env.example](.env.example) for configuration.

### Docker

```sh
docker compose up -d --build
```

Loopback **8000** includes administration. Data uses the `sideword-data` volume;
exports use `./exports`. `docker compose down -v` deletes data. Keep the same Compose project name and volume when upgrading.

### Run locally

```sh
python -m venv .venv
# Activate .venv, then:
python -m pip install -r requirements.txt
python -m scripts.serve_shared
```

Loopback **8000** includes administration; **8001** blocks admin/schema routes.

### Open the web app

Open `http://localhost:8000/client` for the messenger and
`http://localhost:8000/admin/links` to create invites. Share invite links and any room
password separately. Local `/docs` provides OpenAPI; `/health` reports health and the
application version.

Create or reset an admin with `python -m scripts.create_admin --username admin`
(Docker: prefix with `docker compose exec sideword`). Passwords are limited to 72 UTF-8
bytes; resets revoke admin sessions. Remove bootstrap credentials after account creation.

### Public access and upgrades

Set `SIDEWORD_PUBLIC_URL=https://chat.example.com` and use an HTTPS/WSS proxy to
restricted port **8001**. Docker's **8000** needs explicit admin/schema blocking over
HTTP and WebSocket paths. Follow the [deployment controls](docs/UPGRADING.md#public-deployment-controls).

Increasing pre-1.0 application versions resets all server state in Actions deployments;
same-version redeployments preserve it. Browser-local keys/history remain. Use matching
server/client assets and read the [upgrade and recovery rules](docs/UPGRADING.md#upgrade)
before changing versions.

## Documentation

- [Access, sessions and devices](docs/SESSION_LIFECYCLE.md)
- [Installation operations, backups, upgrades and recovery](docs/UPGRADING.md)
- [HTTP and WebSocket API](docs/API.md)
- [Encryption, payloads and client requirements](docs/PROTOCOL.md)
- [Security evidence and limitations](docs/SECURITY_REVIEW.md)
- [Changelog](CHANGELOG.md) and [third-party notices](THIRD_PARTY_NOTICES.md)

## Contributing

Use [issues](https://github.com/vladleesi/sideword/issues) for bugs and proposals and
pull requests for focused changes. Read the [development and release guidance](CONTRIBUTING.md)
and [code of conduct](CODE_OF_CONDUCT.md). Report vulnerabilities privately as described
in [SECURITY.md](SECURITY.md).

## License

Sideword is [MIT licensed](LICENSE). Bundled third-party materials retain their
[own notices and licenses](THIRD_PARTY_NOTICES.md).
