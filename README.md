# Coinnect

> The free open map for global money.

**[coinnect.bot](https://coinnect.bot)** · Mission-driven · Open source · Bot-friendly

---

## What is Coinnect?

Coinnect finds the cheapest path to send money between any two currencies — across traditional remittance services, crypto exchanges, and regional P2P platforms.

You tell it where money needs to go. It tells you how to get there, ranked by cost and time. It never touches your funds.

```bash
curl "https://coinnect.bot/v1/quote?from=USD&to=MXN&amount=500"
```

One route from the answer, shortened (28 December 2026; prices change all the time):

```json
{
  "rank": 1,
  "label": "Cheapest",
  "kind": "crypto",
  "state": "live",
  "you_send": 500.0,
  "they_receive": 10021.45,
  "total_cost_pct": 0.1,
  "total_time_minutes": 30,
  "steps": [
    { "from_currency": "USD",  "to_currency": "USDT", "via": "Binance",            "fee_pct": 0.101 },
    { "from_currency": "USDT", "to_currency": "MXN",  "via": "saldo (CriptoYa)", "fee_pct": 0.0 }
  ],
  "fees_not_included": ["bank_deposit", "bank_withdrawal", "network_transfer"]
}
```

A quote is an estimate for comparison. It may leave out deposit, withdrawal or network fees, so check the final amount with each provider before you send.

## Run it yourself

You need Python 3.12 or newer and an internet connection. No keys, no accounts, no database to set up.

```bash
git clone https://github.com/coinnect-dev/coinnect.git
cd coinnect
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
coinnect-api                       # http://127.0.0.1:8100
```

Give it about a minute to collect the first rates, then in another terminal:

```bash
curl "http://127.0.0.1:8100/v1/health"
curl "http://127.0.0.1:8100/v1/quote?from=USD&to=MXN&amount=500"
```

Open <http://127.0.0.1:8100> for the website and <http://127.0.0.1:8100/docs> for the API reference. Some sources need their own key (Banxico, for example) or do not answer from every country; they are skipped and the rest keep working. Set `COINNECT_PORT` or `COINNECT_HOST` to change the address.

Run the tests with `pytest` (two to three minutes, no network needed).

## Why mission-driven?

Every comparison platform faces the same problem: the business model eventually compromises the product. Affiliate commissions, promoted listings, premium placements — these introduce bias into what should be a purely informational service.

Coinnect accepts no commission from any exchange, ever. It is an open-source social enterprise supported by voluntary donations from users who save money using it.

## For humans and machines

**Humans** use the web interface at [coinnect.bot](https://coinnect.bot): enter amount, origin, destination — get ranked routes with step-by-step instructions.

**Machines** query the public REST API directly. Designed to be called as a tool by AI agents, chatbots, and automated systems. Full OpenAPI spec at [`/docs`](https://coinnect.bot/docs).

**AI agents via MCP** — ships with a native MCP server:

| Tool | Description |
|------|-------------|
| `coinnect_quote` | Find cheapest/fastest routes between any two currencies |
| `coinnect_corridors` | List supported currency pairs |
| `coinnect_explain_route` | Natural language explanation of a route |

The full list comes from the server itself. After the install above, add it to your MCP client:

```json
{
  "mcpServers": {
    "coinnect": {
      "command": "/path/to/coinnect/.venv/bin/coinnect-mcp",
      "env": { "COINNECT_API": "https://coinnect.bot" }
    }
  }
}
```

Leave `COINNECT_API` out to use your own server on port 8100. There is also a hosted endpoint, with nothing to install: `https://coinnect.bot/mcp`.

The API is free and charges nothing. It allows 20 quotes a day without a key and 1,000 with a [free key](https://coinnect.bot/#api). See [rate limits](./docs/RATE_LIMITS.md).

## Where the rates come from

Live rates from exchanges, P2P markets and central banks, plus remittance services estimated from published fees and surveys. Each route says which kind it is. Some companies have no live prices here because their terms do not let us publish them without permission ([the list](https://coinnect.bot/sources#removed)). The current list, with the state of each source, is at [coinnect.bot/sources](https://coinnect.bot/sources).

## Status

**Live** — public beta at [coinnect.bot](https://coinnect.bot)

- [x] Quote engine with live exchange, P2P and central-bank rates, plus remittance services estimated from published fees
- [x] Web UI (17 languages, dark and light)
- [x] Public REST API (`/v1/quote`, `/v1/history`, `/v1/snapshot`, and more)
- [x] MCP server for AI agents
- [x] Rate history with open data exports (CSV, CC-BY 4.0)
- [x] Self-serve API keys (no signup)
- [x] OpenAPI specification
- [x] Whitepaper v0.9

## Open data

Historical rate snapshots are available as free CSV downloads:

```
GET https://coinnect.bot/v1/snapshot/daily?date=2026-12-27
```

Licensed CC-BY 4.0. Cite as: *Coinnect Open Rate Data (coinnect.bot)*.

## White paper

Full white paper: [`docs/whitepaper.md`](./docs/whitepaper.md)

## Contributing

Contributions welcome — exchange integrations, routing improvements, translations, and documentation.

See [`CONTRIBUTING.md`](./CONTRIBUTING.md).

## Support the project

Coinnect is built and maintained by Miguel. If it saved you money on a transfer, consider donating:

- **ETH / USDC / BNB / DAI:** `0xf0813041b9b017a88f28B8600E73a695E2B02e0A`
- **BTC:** `bc1q7jxdfgv6gacyx5vmmnz2nekxhptxym69ducaqz`

## License

MIT — free to use, fork, and build on.
