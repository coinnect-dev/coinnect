# Changelog

All notable changes to Coinnect are documented here.
Versions follow [Semantic Versioning](https://semver.org/): `MAJOR.MINOR.PATCH`.

---

## Unreleased

### Removed
- Sources whose terms do not allow publishing their rates without permission are no longer read: Bitget, Kraken, OKX (and OKX P2P), KuCoin, HTX, Bybit, Crypto.com, Bitstamp, CoinDCX, Buda, Foxbit, TCMB, TGJU and open.er-api.com. Their prices are also dropped when another feed (CriptoYa) carries them. One list, `coinnect/removed.py`. Saved history that used them is left out when read (history, daily CSV, permalinks, quests, dataset export); nothing stored is changed. `/v1/providers/status` and `/v1/exchanges` list them under `removed`.
- `wise.com/rates/live` is no longer read. Wise and Yellow Card are estimates.

### Changed
- Base rate: European Central Bank and Banca d'Italia through Frankfurter; a few currencies from FloatRates and fawazahmed0 (`coinnect/base_rates.py`). A currency without a rate has no estimate; 1.0 is never assumed.

### Added
- Third tab, "All", and the default: apps, banks, crypto and P2P together in the API's order, each with its kind in words. `?tab=` links keep working.
- Choosing the same currency twice says so, without asking the API.
- Price check on every open route: "Price is right" and "I got a different price". `POST /v1/verify` takes `verdict`, `shown_amount`, `shown_for`, `received_amount`, `fee_amount`, `route`, `quoted_at` and `note`, all optional; a failed save now answers 503. Reports never change a price or the order. `scripts/price_reports.py` lists them.
- `/v1/quote`, all additive: `fee_status`, `fee_note`, `quoted_for` and `access` on each step; `fees_not_included` and `time_not_included` on each route; `not_offered` on the answer. Bank deposit and withdrawal are in neither the cost nor the minutes of an exchange route.

### Changed
- New look, "Transit map of money": the home page opens on a route map. Every route of the quote is a line, the chosen one is shared by the calculator, the map and the list, and `?way=` keeps it in the link. Map outlines: Natural Earth 1:110m (public domain).
- Routes keep the order of the API. "Most arrives" and "Fastest" are the real maximum and minimum of each tab, and "Fewer steps" marks a simpler first route; exchange routes say that some fees and the bank's own time are not included.
- About page: no paid-access links, MCP server runs from source.

### Fixed
- Venue fees read again at each venue's own page or API: Mexc (0 % was the maker fee), Kraken (0.20 % stablecoin and currency pairs, 0.80 % crypto), Bitso, Foxbit, Mercado Bitcoin, VALR, Buda. Expect a step in the recorded series at the deploy date.
- Venues that do not serve the United States are no longer offered for USD (`routing/fiat_access.py`, with sources).
- Access is checked on every step the sender takes, coin to coin included, and exchanges that only take residents of some countries (BtcTurk, Luno, Indodax, WazirX, Bithumb, Bitvavo, bitFlyer, Mercado Bitcoin, SatoshiTango, Independent Reserve) or refuse some (VALR, Coins.ph, Bitso, Uphold, Gate) are only offered where they serve. USD to MXN opened with Gate > BtcTurk > saldo.
- A route with an exchange we could not confirm for the sender's country is first only when it delivers 1 % more than the best confirmed one; otherwise the confirmed one goes first ("Sender access confirmed"). "Cheapest" stays on the maximum.
- Confirmed exchanges have their own places in the search: Coinbase was crowded out by Gate.
- Gemini: USDT and USDC markets are read (0.01 % fee), and its coin fee is 1.20 %, not 0.35 %.
- "Cheapest" is the route that delivers the most among all the data, not only among the lowest fees; one "Cheapest" and one "Fastest" per answer; no route passes twice through a currency.
- A step's limits are measured against what reaches that step, in its own currency.
- P2P prices asked for 100 USDT are used up to 1,000 USDT and say so.
- A route has to deliver 0.3 % more for each extra step to go before a simpler one (each one costs a withdrawal and a network fee that are not counted); the simpler one says "Fewer steps" (or "Fastest"), and "Cheapest" stays on the one that delivers the most.
- SatoshiTango, Uphold and the CriptoYa ARS reference sold at the ask (what the venue charges a buyer) instead of the bid: ARS routes looked 1 to 3 % better than they are.
- Bitso, Buda, VALR, CoinDCX, WazirX and Bithumb used the last trade for both directions; now the bid to sell and the ask to buy.
- `/send/...` and `/rates/...` pages take their routes from the same search as the home page, so they show the same best one.
- One failing source no longer stops the refresh of all the others; a source down for over an hour gives no price; a price that is not a positive number never enters.
- `/v1/snapshot/meta` answered 422; NaN in a form answered 500; size and rate limits on public forms; a quest claim needs its own matching report.
- `rates_age_seconds` and `stale` on `/v1/quote`.
- History snapshots now record the routes users are offered (`build_public_quote`), not the raw quote that could pick a reference provider such as Banxico at 0% as `best_via`. Series recorded before this change keep the old behaviour: expect a step in best cost / `best_via` at the deploy date (also in the Hugging Face dataset). Old rows are not rewritten.

---

## [0.3.1] — 2026-03-22

### Added
- Rotating tagline under hero headline (15 languages) — "A navigation app for your money", "Your money's GPS", etc.
- Personal note card in pricing section (Miguel's note + forestry P.S., translated per language)
- Comparison table view toggle (☰/⊞) for all routes side-by-side
- Bug report and corridor suggestion buttons with modal and `/v1/suggestions` endpoint
- `/llms.txt` — machine-readable API description for AI agents and crawlers
- `docs/PROTOCOL.md` — Money Routing Protocol (MRP) v0.1 draft specification
- `docs/GOVERNANCE.md` — participation guide for developers, exchanges, researchers, funders
- `docs/LISTING_STANDARD.md` — requirements and process for exchange listing
- `docs/CONTRIBUTING.md` — developer guide for adding adapters and translations

### Changed
- Spanish hero title: "La capa de enrutamiento abierta" → "La forma más barata de enviar dinero" (accessible to non-technical users)
- Pricing section title now shown with strikethrough (~~Pricing~~) to signal it's free
- Removed brand-name comparisons from taglines (Waze, Skyscanner, Google Maps) → generic category descriptions; no trademark risk
- Brand references replaced with "navigation app", "routing map", "flight search engine"
- T&C updated with comparative advertising clause
- Whitepaper: removed specific infrastructure details (OS, hosting provider)
- Whitepaper: version reset to 0.1; roadmap cleaned to forward-looking only

### Fixed
- Forest P.S. and taglines not rendering — Cloudflare was caching old `i18n.js`; fixed via versioned URL (`?v=0.3.1`)
- `min_amount`/`max_amount` field ordering in `Step` dataclass (Python dataclass default value error)

### Providers
- Added: Global66, Strike, XE, Atlantic Money, Intermex, CurrencyFair
- Deferred: AirTM (scheduled for May 1, 2026)
- Added `PROVIDER_LIMITS` dict — per-provider min/max send amounts; edges filtered by amount before routing

### Languages
- Removed: Russian (ru), Chinese (zh)
- Added: Indonesian (id), German (de), Filipino (tl), Vietnamese (vi), Thai (th), Swahili (sw), Urdu (ur)
- Total: 15 languages
- Geo-detection: visitor's country → dominant language auto-set on first visit
- Spanish flag adapts to visitor's country (🇲🇽 Mexico, 🇦🇷 Argentina, etc.)

---

## [0.3.0] — 2026-03-15

### Added
- API key system (`POST /v1/keys`, `GET /v1/keys/{key}/usage`) — free tier, no signup
- Rate history time-series (`GET /v1/history`) with SQLite backend
- Admin dashboard (internal) — search analytics, top corridors, 7-day trend
- Dark mode support
- MCP server (`python -m coinnect.mcp_server`) for Claude/MCP-compatible agents
- Yellow Card adapter (Africa crypto-to-fiat)

### Changed
- Route labels: removed "Balanced" → now Cheapest + Fastest + Option 1, 2, …
- Background rate refresh every 3 minutes
- Edge schema: added `min_amount`, `max_amount`, `live` flag

---

## [0.2.0] — 2026-03-08

### Added
- Wise live rate adapter
- Traditional bank estimates (SWIFT wire, SEPA)
- i18n system — English, Spanish, Portuguese, French, Arabic, Hindi, Bengali
- `/v1/corridors` endpoint
- Pricing section with tier comparison

---

## [0.1.0] — 2026-03-01

### Added
- Initial MVP: FastAPI quote engine, CCXT crypto adapter
- Dijkstra-based multi-hop routing (up to 3 steps)
- Static remittance provider list (Remitly, Wise, OFX, WorldRemit, MoneyGram, Western Union, Xoom, Ria, Sendwave, TransferGo, Paysend, Azimo)
- Web UI (vanilla JS + Tailwind)
- `/v1/quote`, `/v1/exchanges`, `/v1/health`
