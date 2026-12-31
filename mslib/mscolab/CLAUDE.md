# mslib.mscolab — collaboration server

Purpose: Flask + Flask-SocketIO server for shared flight-track operations:
auth, permissions, chat, versioned waypoint storage.
Global map: ../../ARCHITECTURE.md

## Layout

- `server.py` — thin assembly: `create_server_app()` adds db migration, CORS,
  HTTP basic auth and the socket.io managers to the app
- `app/__init__.py` — `create_app()` factory (config, extensions, blueprints)
  and `initialise_db()`; there is no module level app instance
- `mail.py` — `send_email` through the app's Flask-Mail (`current_app.mail`);
  it lives here, not in `mslib.utils`, so that utils needs no Flask. It returns
  False when the send fails — callers must tell the user, never report success.
  `create_app` refuses to start with `MAIL_ENABLED` but without `PUBLIC_URL` or
  `MAIL_DEFAULT_SENDER`. With `MAIL_ENABLED` an unconfirmed account can't log in;
  `/resend_confirmation` sends a new confirmation link, and a password reset
  confirms the address too (`User.reset_password`). Accounts created without
  mail stay unconfirmed on purpose: they confirm once mail is switched on.
- `blueprints/{operation,auth,chat,user,docs,admin}/` — all ~50 REST routes; keep
  handlers thin, business logic belongs in the managers. `admin` is
  token-authenticated (`ADMIN_TOKEN`) and localhost-only, not per-user — it's the
  CLI's only way to trigger a socket.io event on the live server (see `cli_notify.py`).
  Behind a same-host proxy the localhost check passes for everyone, so the token is
  the real protection
- `file_manager.py` — operations/permissions/versioning (git-backed) — core
- `chat_manager.py`, `sockets_manager.py` — chat + socket.io event handlers;
  `_setup_managers(app)` builds a SocketIO instance per app, never a shared one
- `models.py` — SQLAlchemy models; `migrations/` — Alembic. Never edit the migration of a
  released version; model changes go into the one migration of the next major release
  (docs/development.rst), currently 3a1c5e2b9d47 for 12.0.0. Development databases already
  stamped with that revision don't run a later added change: make the change idempotent in
  `migrations/schema_repair.py` and add it to `app.repair_schema()` (server start, `mscolab db`; it acts only
  on a database at the latest revision). One exception was made: the 9.0.0 migration failed on PostgreSQL for
  every database with users, so it got a temporary server default (see its comment). On SQLite, rebuild
  `users`/`operations` only through `schema_repair.batch_alter_table`, which keeps AUTOINCREMENT and its counter
- `api/schemas.py` + `api/endpoints.py` — the typed client/server contract
  (request/response dataclasses, endpoint-name registry); `api/events.py`
  (`SocketEvents`) + `api/message_type.py` (`MessageType`) — socket
  vocabulary. `api/` is the ONLY subtree the GUI client may import from
- `conf.py` — `DefaultSettings`; overridden by a `mscolab_settings` module
- `mscolab.py` — CLI (`mscolab start|db --seed|--reset|...|settings --init`); `settings --init` writes a
  `mscolab_settings.py` with random keys (mode 600 on POSIX, on Windows the permissions of its directory; never
  overwrites; on POSIX refuses a directory or existing file others own or can write to, or could replace from a
  directory above, links resolved; the user's private group counts as the user); `seed.py` — demo data
- `cli_notify.py` — best-effort HTTP call from CLI actions in `seed.py` to the
  running server's `admin` blueprint, so connected clients get the same socket.io
  events a REST-triggered equivalent action would emit; no-ops if the server isn't
  reachable (e.g. `db --seed` before any server has started)

## May import

`mslib.utils` only (plus stdlib/Flask stack). Never `mslib.msui` or
`mslib.mswms`, and never Qt. Enforced by the `gui-isolation`, `wms-isolation`
and `servers-without-qt` contracts in setup.cfg.

## Invariants

- The favicon and logo of the server pages
  (`blueprints/docs/static/icons/{favicon.ico,mss-logo.png}`) are copies of
  `mslib/msui/icons/{16x16/favicon.ico,64x64/mss-logo.png}`, the server must
  not import `mslib.msui` for them; change the copies in mswms, mscolab and
  msui together (`tests/test_meta.py` checks it).
- Every REST payload has a mirror-image consumer in `mslib/msui/mscolab.py` —
  change both sides in the same commit and grep the endpoint name. For a
  route migrated to `api/schemas.py`, change the dataclass instead and both
  sides pick it up; run `pixi run -e dev test-api` (schema round-trips) and
  `tests/_test_mscolab/test_api_contract.py` (schemas against real routes).
- Socket event names come from `SocketEvents`; never emit a bare string.
- Tokens are validated per request; don't cache auth state in handlers.
- Login tokens carry the user's random `token_nonce`; `User.revoke_tokens()` (password reset,
  `logout_everywhere`) sets a new one and invalidates all earlier tokens. Email-link tokens use
  `generate_confirmation_token(email, purpose)` with their own salt per purpose, and
  links in emails are built with `public_url_for` from `PUBLIC_URL`, never `_external=True`.
- A SAML login is accepted by the linked `IdpIdentity` (IdP entity id + configured `user_id_attribute` or
  persistent NameID), never by email alone, and never changes a password. Only responses to a request in
  `saml_logins` are accepted, once, at most `MAX_SAML_LOGINS` open at a time; msui exchanges the one-time code at
  `idp_login_auth` (see `auth.idp_login`). The issuer is the one of the signed assertion (of an unsigned one only if
  the signed response has the same issuer). A pre-12 account is linked by email only for the IdP the request went
  to. The code is used up in the same transaction that creates or links the account, so a failure leaves it valid.
  The ACS routes are added to the app in `init_saml`: a blueprint can't change after its first registration.
- No module level state that belongs to one app (app, db engine, SocketIO,
  HTTPBasicAuth, managers). It lives on the app: `app.config` or
  `app.extensions['sockio' | 'cm' | 'fm' | 'basic_auth']`, read via `current_app`.
  Two apps must be able to exist side by side, that is what the tests rely on.
- DB schema changes require an Alembic migration (see docs/development.rst).
- Foreign keys are enforced on SQLite too (`PRAGMA foreign_keys=ON` for every connection of the app's
  engine, `app/__init__.py`), as PostgreSQL does. Schema changes that recreate tables on SQLite (alembic batch
  mode, `app.repair_schema`) run inside `migrations.schema_repair.sqlite_foreign_keys_off`, which
  checks the foreign keys before its commit and rolls back, leftover `_alembic_tmp_*` tables included.
  Delete dependent rows before their parent row.
- A user is deleted only through `FileManager.delete_user` (REST, and `seed.delete_user` for the CLI),
  which calls `User.prepare_deletion()`: an admin becomes creator of the user's operations (system message in
  the chat, without the deleted user's name), an operation without other members is deleted, messages and
  changes stay with `u_id` NULL, shown as from a deleted user.
- An operation's rows are deleted only by `Operation.delete_with_dependent_rows`. Its directory is moved
  aside before the commit (`utils.set_aside_operation_dir`, a failure aborts the deletion: the directory would
  block the name), after the commit `utils.remove_operation_files` removes it and the attachments
  (`UPLOAD_FOLDER/<op_id>`).
  Ids of users and operations are never reused (`sqlite_autoincrement` on SQLite,
  `schema_repair.AUTOINCREMENT_TABLES`): tokens, sockets and attachments refer to them.
- Rows referring to deleted users or operations are repaired only by the 12.0.0 migration and
  `mscolab db --repair_references` (`schema_repair.remove_dangling_references`, logs every row id);
  `repair_schema()` on a server start only warns, it never deletes rows.
- The MSColab tests also run on PostgreSQL (`MSCOLAB_TEST_POSTGRES_URL`, `tests/database.py`), in CI
  in the job `test-mscolab-postgres`.

## Verify

`pixi run -e dev test-mscolab`; client-side effects:
`pixi run -e dev env QT_QPA_PLATFORM=offscreen pytest tests/_test_msui/test_mscolab.py -q`.
The test server (`mscolab_session_server` in `tests/fixtures.py`, not autouse)
is forked once per session, first thing and only when a collected test needs it,
by the autouse hook `_ensure_mscolab_server_if_needed` in the root `conftest.py`.
Two app fixtures exist in `tests/fixtures.py`: `mscolab_app` builds a fresh app with an empty database of its own for
every test, `mscolab_server_app` is the shared app the forked server runs — use
the latter only together with `mscolab_server`.
With only the dependencies of `mss-mscolab` (incl. psycopg): `pixi run -e mscolab test-mscolab`,
also with `MSCOLAB_TEST_POSTGRES_URL`. A new dependency goes into the `mscolab` feature of `pixi.toml`,
or `server`/`werkzeug`/`saml` when MSWMS or msidp share it.
