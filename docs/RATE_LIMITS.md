# Rate limits on GET /v1/quote

| Caller | Limit | Counter |
|---|---|---|
| API key (free) | 1,000/day, 100/hour | per key |
| Anonymous API client (no key, no browser) | 20/day, 50/hour | per IP |
| The site's own pages (a browser fetching from coinnect.bot: same-origin fetch metadata, or our Origin/Referer, and no tool or crawler user agent) | 120/hour, 600/day per IP, and 6,000/hour for the whole site | separate from the anonymous one |
| Tailnet, loopback and private addresses (our own agents and monitors) | none | not counted, logged as `source=internal` |

Counters are in memory, per process: a restart of the service on the host that serves coinnect.bot clears them.

A 429 carries `Retry-After` (seconds), `X-RateLimit-Reason` (`hourly_limit`, `daily_limit`, `site_busy`) and `X-RateLimit-Tier`. The home page, on a 429, shows the last answer it got for that corridor (kept in the browser) with a note of when the quota comes back; with no earlier answer it shows a plain message.

Our own tests and monitors must call the private address of the server or use a key, never the public URL: from the public URL they share the visitor's IP quota (they used up the 20 anonymous searches of one office IP on 30-nov).

## Rate alerts (`/v1/alerts`)

Off unless the server has `COINNECT_ALERTS=1`: the page and the endpoints answer 404, nothing is called and the table is not created.

5 new alerts per hour per IP, 3 first calls per hour to one receiving site and 30 to all sites together (counted before the call, whoever asks), 10 active per receiving site, 200 in total. An alert is one row in `rate_alert` (`data/history.db`): address, currencies, amount and rate. The row is deleted when the alert is delivered or cancelled, after 5 failed calls, or after 90 days. Code and the rules for calling an address given by a stranger: `src/coinnect/alerts.py`.
