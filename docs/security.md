# Security notes

## What is protected

| Area | Measure |
|---|---|
| Passwords | bcrypt hashes; 8 to 72 bytes; never returned by the API |
| Sign-in | 10 attempts per email per minute; unknown emails take as long as real ones; one error message for both failure cases |
| Sessions | Signed JWTs that expire after 60 minutes; the user's role is read from the database on every request |
| Access control | Users see only their own tickets (404 for others); staff-only endpoints answer 403; a test proves every non-public route rejects anonymous requests |
| Input | Validated field lengths and allowed values; 1 MB request limit; ticket text is escaped before reaching a model |
| AI | Output must match a fixed schema; ticket text is treated as data; the AI cannot set priority "urgent" by itself; every AI call is logged; low confidence applies nothing |
| Integrations | Webhooks are signed (HMAC with timestamp) and carry a shared token; payloads exclude the ticket description; failures retry and then stop |
| Exports | Ticket text is written to Excel as text, so it cannot run as a formula |
| Configuration | Production mode refuses to start with a weak JWT secret, default database password, or wildcard CORS; secrets live in `.env`, which is not in Git |
| Data | AI logs and finished outbox events can be purged by age (`scripts/purge_old_data.py`) |

## Known limitations

- Rate limits live in memory: they reset on restart and are not shared between server processes.
- Login is limited per email, not per IP. Per-IP limits need trusted proxy settings in deployment.
- The JWT is kept in the browser's `localStorage`. An XSS bug would expose it. React escapes text by default and the app never injects raw HTML, but a Content-Security-Policy should be added at the hosting layer.
- Tokens cannot be revoked before they expire.
- Registration reveals whether an email is already used (409).
- AI logs store the first 2000 characters of ticket text. Use fake data in demos, and run the purge script regularly.
- HTTPS and HSTS are expected to come from the hosting layer or the tunnel, not the app.