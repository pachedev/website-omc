# Pachedev - Instance Monitoring

Lets an external monitoring tool tell whether this Odoo instance is healthy —
without tying the instance to any particular product.

Answering HTTP 200 only proves that a worker is alive. This module runs real
checks and reports a status a tool can act on. Everything it speaks is plain
HTTP and JSON, so the tool watching the instance can be replaced without
touching code.

## Inside Odoo

**Monitoring → Configuration** shows the health of the instance right there:
a status, one line per check, and a **Check now** button. No API key, no curl,
no leaving Odoo to find out how things are.

**Connect a monitoring tool** opens a guided setup: pick the tool, pick the
direction, and it hands over every value ready to paste.

## Two directions

They answer different questions, and setting up both is a good idea.

### The tool asks (pull)

| Route | Cost | Suggested interval |
|---|---|---|
| `/pdev/instance/monitoring/ping` | one query | 60 s |
| `/pdev/instance/monitoring` | every enabled check | 5 min |

Authentication: `X-API-KEY` header, `api_key` parameter, or JSON body
`{"api_key": "..."}`.

| Code | Meaning |
|---|---|
| `200` | healthy |
| `503` | degraded or error (configurable, can be forced to `200`) |
| `401` | missing or invalid key — same body for both, on purpose |
| `429` | too many requests from the same source |

```json
{
  "status": "degraded",
  "schema": 2,
  "instance_uuid": "d27845cd-...",
  "server_time": "2026-08-14T18:39:03Z",
  "checks": {
    "db":        {"status": "ok", "ms": 0},
    "filestore": {"status": "ok"},
    "sessions":  {"status": "ok"},
    "cron":      {"status": "ok", "detail": "Last run 7 min ago"},
    "disk":      {"status": "warn", "detail": "89% used, 100.6 GB free"},
    "updates":   {"status": "ok"}
  },
  "database": "admin_pachedev_v19_prod",
  "odoo_version": "19.0-20260609",
  "module_version": "19.0.3.0.0",
  "worker_uptime_s": 212
}
```

### The instance reports (push)

A heartbeat sent on a schedule. It proves the scheduler is alive — which no
external check can see — and works even when the tool cannot reach the
instance.

Destinations are records, not code:

| Tool | Call |
|---|---|
| Uptime Kuma | `GET {url}?status=up\|down&msg=…&ping=…` |
| Healthchecks.io | `GET {url}`, or `{url}/fail` when unhealthy |
| Better Stack | same, with the `/fail` suffix |
| Cronitor | `GET {url}?state=complete\|fail` |
| Generic webhook (JSON) | `POST {url}` with the full report as the body |
| Custom | your method, URL and JSON body, with placeholders |

Placeholders for the custom dialect: `{status}` up/down · `{status_raw}`
ok/degraded/error · `{msg}` failing checks · `{ping}` database time in ms ·
`{instance_uuid}` · `{database}`.

Several tools can be connected at once. That is what makes swapping safe:
connect the new one, check it receives, remove the old one — never going
unmonitored in between. Each records its last send, result and error, so a
tool that silently stopped receiving is visible from Odoo.

## Checks

| Check | What it catches |
|---|---|
| Database | database down or slow |
| Attachments | filestore volume missing or mounted read-only |
| Sessions | session directory not writable — breaks login while HTTP still answers |
| Scheduled actions | dead scheduler, by looking for actions past their due date |
| Disk space | partition about to fill up |
| Pending updates | modules left half installed or half upgraded |
| Mail queue | outgoing mail piling up (needs Discuss, off by default) |

Each can be switched off and has its own limit. One warning leaves the
instance `degraded`; one failure leaves it `error`.

The scheduler check looks for **overdue** actions, not for how long since
anything ran. An instance whose most frequent action is daily stays healthy as
long as nothing is past its due date.

## Notes

- **Internal address**: the public URL of an instance is often useless to a
  tool running next to it. Set it under Connection so the guided setup hands
  out an address the tool can actually reach.
- The rate limit and the report cache live in memory, per worker process. They
  make hammering expensive and keep a fast check from becoming a load source;
  they are not an exact quota.
- `Allowed sources` is a convenience, never the barrier: behind a reverse proxy
  the address comes from a header a client can forge. The API key is what
  protects the endpoint.
- Only status changes are recorded under History, never every probe. A steady
  instance leaves that list empty.
- Advanced settings are visible to the *Monitoring administrator* group only.
- Base language is English; `i18n/es_MX.po` ships the Spanish (Mexico)
  translation.
