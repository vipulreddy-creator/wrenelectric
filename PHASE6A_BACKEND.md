# Wren website backend

This repository is a static HTML/CSS/vanilla-JavaScript site. Its Python WSGI
API and SQLite storage support the waitlist (Phase 6A/6B) and product enquiries
(Phase 6C).

## Local preview

Python 3.10 or newer is sufficient; no package installation or external
credentials are required.

```sh
python3 server.py
```

Open `http://127.0.0.1:8000`. The APIs are available at `POST /api/waitlist`
and `POST /api/enquiries`.
Local records are stored in `data/wren-leads.sqlite3` and are ignored by Git.
Use test data only. `Ctrl+C` stops the local server.

Run the complete isolated test suite with ResourceWarnings treated as failures:

```sh
python3 -W error::ResourceWarning -m unittest discover -s tests -v
```

The `.env.example` file documents optional settings. Copy it to `.env` only if
you need to change the local host, port or database path. Production must set
`APP_ENV=production` and a strong `RATE_LIMIT_SECRET` of at least 32 characters.
The database path must point to persistent writable storage. Serve production
traffic over HTTPS and run the WSGI app behind a production WSGI server and
HTTPS reverse proxy.

For a Python host with a persistent disk, install `requirements.txt` and run
`gunicorn server:application --bind 0.0.0.0:$PORT`. SQLite is intended for a
single app instance on persistent local storage, not an ephemeral filesystem or
multi-instance serverless deployment.
Place the app behind a trusted HTTPS reverse proxy. The proxy must discard
untrusted forwarded headers, set `wsgi.url_scheme=https` only for TLS traffic,
and provide a trustworthy client address in `REMOTE_ADDR`; the application
does not trust client-supplied `X-Forwarded-For` values.

## API

`POST /api/waitlist` accepts JSON:

```json
{
  "full_name": "Example Visitor",
  "email": "visitor@example.com",
  "mobile": "",
  "city": "Example City",
  "product_interest": "vehicle",
  "message": "",
  "updates_consent": true,
  "website": ""
}
```

`product_interest` accepts `vehicle`, `shock_absorber` or `both`.
`updates_consent` is a boolean optional marketing preference; `false` is valid
and the browser checkbox starts unchecked. The `website` field is a honeypot
and must be empty. The API responds with `201` only after the database insert
has completed. A repeated normalized email is not inserted again and cannot
change the existing record or consent preference; the response remains generic
so the endpoint does not reveal whether an email address is already registered.

### Product enquiries (Phase 6C)

`POST /api/enquiries` accepts JSON fields `full_name`, `email`, optional
`mobile` and `company`, `product_interest` (`vehicle`, `shock_absorber` or
`both`), `category`, `message`, `privacy_consent: true`, a client-generated
UUID v4 `submission_key`, and an empty `website` honeypot. Categories are
`electric_vehicle`, `regenerative_shock_absorber`, `business_partnership`,
`manufacturer_collaboration`, `research_development`,
`dealership_distribution`, and `general`.

The server validates and normalizes submissions, verifies the request origin,
applies a separate five-attempt/15-minute per-address limit, and stores the
enquiry before returning `201`, a unique
`WREN-YYMMDD-XXXXXXXXXXXXXXXX` reference and its UTC `created_at` timestamp.
Replaying the same submission key returns the same reference with `200` and
does not create a second row. The public endpoint does not return stored
personal information; there is no public enquiry-list or administrative
endpoint.

## Storage and deployment notes

SQLite stores the waitlist fields, a normalized unique email for duplicate
prevention, the product-updates consent state and an ISO-8601 UTC timestamp.
Rate-limit records contain a keyed hash of the client address rather than its
raw IP. The app validates request size, origin, field values and consent on the
server; submissions are rate limited and bot honeypot input is rejected.
The enquiry table includes a controlled status field and indexes for creation
time, product, category and status. Phase 6D adds administrator-managed status
columns, private note tables, session storage and a minimal audit log. Startup
applies additive migrations to existing databases.

Phase 6B connects the homepage waitlist form to this API and database. Phase
6C connects the vehicle and shock absorber enquiry forms to the enquiry API.
Both forms validate required fields in the browser and the API validates them
again before returning success. Before collecting real customer data in production, Wren must
select a host with persistent writable storage and publish approved privacy,
retention and contact details.

### Administrator access (Phase 6D)

Open `http://127.0.0.1:8000/admin` for the local dashboard. Administrator
credentials are optional in development; the admin API remains unavailable
until all three settings below are configured. There is no public account
registration or built-in default password.

1. Copy `.env.example` to `.env`.
2. Run `python3 admin_password.py` and enter a unique password of at least 12 characters when prompted. Store the printed scrypt hash as `ADMIN_PASSWORD_HASH`; do not store the plaintext password.
3. Set `ADMIN_USERNAME` and generate a separate `ADMIN_SESSION_SECRET`, for example with `python3 -c 'import secrets; print(secrets.token_urlsafe(48))'`.
4. Restart `python3 server.py`, then sign in at `/admin`.

Keep `.env`, database files and backups private. `.env` and `data/*.sqlite3`
are ignored by Git. For production, configure `APP_ENV=production`, a
`RATE_LIMIT_SECRET` and `ADMIN_SESSION_SECRET` of at least 32 characters, all
administrator variables, persistent protected storage, HTTPS, and a WSGI
deployment/reverse proxy that correctly marks HTTPS requests as
`wsgi.url_scheme=https`. Production cookies are `Secure`, `HttpOnly` and
`SameSite=Strict`. Do not expose the SQLite file through static hosting.

All `/api/admin/*` data endpoints require a valid server-side session. Mutating
requests additionally require same-origin and CSRF checks. Admin login is
limited to five attempts per source address and twenty attempts per account in
each 15-minute bucket. Sessions expire
after eight hours maximum or 30 minutes of inactivity. Session tokens are
stored only as keyed hashes; sessions are invalidated if configured account
credentials change. Updates are restricted to administrative statuses and
internal notes; submitted customer fields are not modified.

The dashboard provides the following authenticated endpoints:

- `POST /api/admin/login`, `GET /api/admin/session`, `POST /api/admin/logout`
- `GET /api/admin/overview`
- `GET /api/admin/waitlist`, `GET /api/admin/waitlist/{uuid}`
- `POST /api/admin/waitlist/{uuid}/update`
- `GET /api/admin/enquiries`, `GET /api/admin/enquiries/{uuid}`
- `POST /api/admin/enquiries/{uuid}/update`
- `GET /api/admin/export?type=waitlist|vehicle|shock_absorber|enquiries|partnerships|filtered`

List endpoints accept search (`q`), product, category, status, date range,
sorting and pagination parameters. Updates accept an allowed status and/or an
internal note. Exports include customer details and must be handled as
confidential data; formula-like cells are neutralized for spreadsheet safety.
Important login, logout, record-update and export events are logged without
customer-submitted values.

### Email notifications (Phase 6E)

Email delivery is configured independently of lead storage. The local default
uses the `test` transport: it does not contact an email server and writes
RFC-822 `.eml` previews to `data/email-preview/` with private directory/file
permissions. The directory is ignored by Git because previews contain
recipient details. The outbox stores event metadata and recipient addresses,
not rendered email bodies or enquiry messages.

Local setup after copying `.env.example`:

1. Keep `EMAIL_PROVIDER=test`, `EMAIL_ENABLED=true`, and `PUBLIC_SITE_URL=http://127.0.0.1:8000`.
2. Run `python3 server.py`, submit fictional waitlist/enquiry forms, and review the
   `Captured locally` events in the dashboard's **Email notifications** section.
3. Inspect the corresponding `.eml` files locally to verify the plain-text and
   responsive HTML alternatives. They are not delivered.

For a production SMTP relay, set `APP_ENV=production`, `EMAIL_ENABLED=true`,
`EMAIL_PROVIDER=smtp`, `EMAIL_FROM` to an approved sender identity,
`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, and `SMTP_PASSWORD`. Use either
`SMTP_STARTTLS=true` (normally port 587) or `SMTP_SSL=true` (implicit TLS,
commonly port 465), as required by the selected relay. Set
`ADMIN_NOTIFICATION_EMAIL` only to an authorized WREN team mailbox, and set
`PUBLIC_SITE_URL` to the verified HTTPS website origin. Keep provider secrets
in the deployment environment or secret manager, not in Git or application
logs. Missing email settings do not prevent the web app from starting or
accepting successfully stored leads.

The chosen provider must verify the sender address/domain before production
delivery. When WREN selects a domain and provider, publish their exact DNS
instructions for SPF and DKIM; configure DMARC after validating alignment and
monitoring reports. No production domain, sender address, or provider has been
assumed here. A verified custom domain can later replace the local site URL and
sender without changing the email transport interface.

New registrations and enquiries create unique outbox events in the same
database transaction as their lead record. Delivery is attempted only after
that commit. An email failure leaves the lead successful and is recorded for
authorized dashboard review. Administrators may manually retry a failed event
up to five times. Local captures use `captured`; SMTP acceptance uses `sent`.
SMTP acceptance is not proof of inbox delivery; no provider delivery webhook
is configured. The system does not automatically subscribe enquiry contacts
to marketing: enquiry privacy consent is not marketing consent. Waitlist
product-update consent can be revoked through the signed, one-click
confirmation page; essential registration/enquiry confirmations remain
transactional.

Email endpoints:

- `GET /api/admin/email-events` lists recent event metadata for an authenticated administrator.
- `POST /api/admin/email-events/{uuid}/retry` retries an eligible failed event and requires the normal same-origin CSRF check.
- `POST /api/unsubscribe` accepts a signed record/token pair and changes only the waitlist product-updates consent flag.

Retrying is intentionally administrator-controlled, rather than background
delivery: this single-process SQLite app has no queue worker/scheduler. Delivery
is at-least-once across ambiguous SMTP connection failures; the event key
prevents duplicate queue entries, but SMTP cannot guarantee exactly-once
delivery if the relay accepted a message and the connection failed before
acknowledgement.
An attempt left in `sending` for more than five minutes is marked failed when
an authenticated administrator opens the email-event list; it is not resent
automatically and becomes eligible for the existing controlled retry.

### Database backup and restore

The SQLite online-backup API takes a consistent snapshot, including committed
WAL data. Do not copy only the main `.sqlite3` file while the application is
running. Store backups outside the repository in an owner-only directory; the
maintenance utility refuses a destination directory with group/other
permissions and never overwrites an existing destination.
Replace the sample source path below with the `DATABASE_PATH` configured for
the running environment.

```sh
umask 077
mkdir -m 700 -p "$HOME/wren-private-backups"
chmod 700 "$HOME/wren-private-backups"
python3 database_maintenance.py backup data/wren-leads.sqlite3 \
  "$HOME/wren-private-backups/wren-$(date -u +%Y%m%dT%H%M%SZ).sqlite3"
python3 database_maintenance.py verify \
  "$HOME/wren-private-backups/CHOOSE-BACKUP-FILE.sqlite3"
```

To test restoration, restore to a new, isolated filename in the same private
directory, then verify it. The command refuses to replace an existing file.
Use a fresh filename for each restore test.

```sh
python3 database_maintenance.py restore \
  "$HOME/wren-private-backups/CHOOSE-BACKUP-FILE.sqlite3" \
  "$HOME/wren-private-backups/restore-check.sqlite3"
python3 database_maintenance.py verify \
  "$HOME/wren-private-backups/restore-check.sqlite3"
```

For an approved recovery, stop all application writers, restore to a new path,
verify database integrity and expected records, then have the operator
explicitly configure the application to use that path. Keep the original
database untouched until the recovered service is verified. The utility never
overwrites or deletes the source database.

No retention period or deletion-request contact has been approved. Before
collecting real customer data, Wren must approve those rules. For a verified
deletion request, an authorized operator must check identity and any legal
hold, locate the record by its unique reference, back up first, remove the
record and its internal notes and related email-event/local-preview data from
active storage, then verify integrity and record the completed request. Backup
copies must expire according to the approved retention schedule. There is no
public deletion API or automatic retention job; do not treat this draft
procedure as legal advice or a certified compliance process.
