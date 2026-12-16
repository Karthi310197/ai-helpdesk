# Power Automate integration

The helpdesk sends ticket events to a webhook. A Power Automate flow can turn them into
Outlook notifications and Excel rows. **Status: the app side is built and tested. The flows
below are designed but have not been run, because no Microsoft 365 tenant was available.**

## How events reach a flow

```
ticket change ─► outbox_events (same DB transaction) ─► worker ─► POST WEBHOOK_URL
```

- Delivery is **at-least-once**. Every payload has a unique `event_id` so a flow can ignore duplicates.
- Failed deliveries retry after 30 s, 1, 2, 4 and 8 minutes, then are marked `failed`.
  Any 2xx response counts as success (an HTTP-triggered flow normally answers 202).
- Events: `ticket.created`, `ticket.updated`, `ticket.resolved`, `ticket.urgent`, `ticket.commented`,`ticket.self_resolved`, `ticket.escalated`.
  `ticket.updated` lists what changed in `changes` as `{field: {from, to}}`.
  A priority set by the AI triage carries `"by": "ai"`, so a flow can treat it cautiously.
- Payloads **never contain the ticket description**. They do contain the requester's name and email,
  so use fake data in demos. Schema: `payload-schema.json`. Example: `sample-ticket-created.json`.

## Security

Each request carries:

| Header | Purpose |
|---|---|
| `X-Webhook-Token` | A shared secret. **The flow checks this** and stops if it differs |
| `X-Signature` + `X-Timestamp` | HMAC-SHA256 over `timestamp.body`. Verified by `scripts/webhook_receiver.py`. Power Automate has no easy HMAC check, so the flow relies on the token |
| `X-Event-Id`, `X-Event-Type` | For logging and deduplication |

The flow's URL contains its own access key. Keep the URL and token in `.env` (`WEBHOOK_URL`,
`WEBHOOK_TOKEN`), never in Git.

## Flow 1: Ticket created

1. **Trigger:** When an HTTP request is received (this is a premium trigger, so check your licence or trial).
   Request body JSON schema: paste `payload-schema.json`. If the designer rejects the
   `["string", "null"]` types, use "Generate from sample" with `sample-ticket-created.json` instead.
2. **Condition:** `triggerOutputs()?['headers']?['X-Webhook-Token']` is equal to your token.
   If not, **Terminate** with status Failed.
3. **Add a row into a table** (Excel Online, Business): file on OneDrive for Business or SharePoint,
   table `TicketTable`, mapping the columns below.
4. **Send an email (V2)** (Outlook): to `ticket requester_email`, subject `Ticket #id received`.

## Flow 2: Ticket updated or resolved

1. Same trigger and token check.
2. **Update a row** (Excel): Key Column `Ticket ID`, Key Value `ticket id`, writing the full current state
   from the payload. Writing the whole row means a retried or reordered event cannot corrupt it.
3. If `event_type` is `ticket.resolved`, send the requester an email.
4. The row may not exist yet if the "created" event is still retrying. Use **Configure run after**
   or a "List rows present in a table" lookup, and add the row if it is missing.

## Flow 3: Urgent ticket

1. Same trigger and token check.
2. Email (or Teams message) the manager. If `changes.priority.by` is `ai`, say that the AI suggested
   the priority and a person should confirm it.

## Excel table

Use the report from the app as the starting file: **Download Excel report** on the ticket list gives
a workbook with a table named `TicketTable`. Upload it to OneDrive for Business or SharePoint.

| Column | Payload field |
|---|---|
| Ticket ID | `ticket.id` (the key) |
| Title | `ticket.title` |
| Status | `ticket.status` |
| Priority | `ticket.priority` |
| Category | `ticket.category` |
| Requester | `ticket.requester_name` |
| Assignee | `ticket.assignee_name` |
| Created (UTC) | `ticket.created_at` |
| Resolved (UTC) | `ticket.resolved_at` |

## Testing a flow without the app

```bash
curl -X POST "<flow url>" -H "Content-Type: application/json" \
  -H "X-Webhook-Token: <your token>" -d @docs/power-automate/sample-ticket-created.json
```

Then set `WEBHOOK_URL` in `.env` to the flow URL, set `WEBHOOK_TOKEN` to the same token, and recreate the
`api` and `worker` containers.

## Not covered

- **Email to ticket** (an inbound flow). It needs a stable public address for the API, and the HTTP action is also premium.
- Licensing changes often. Check the current terms before relying on any trial.