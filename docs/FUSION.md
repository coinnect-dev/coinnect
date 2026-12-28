# How Coinnect fuses several sources into one answer

Code: `src/coinnect/fusion.py`. Shown on the page under the answer and returned by `GET /v1/quote` as `market_rate` and `market`.

Many sources publish a reference rate for the same pair: central banks (official), the ECB and rate aggregators, our own mid-market feed. They differ by a little, and sometimes by a lot. The rule, per corridor:

1. **Candidates.** Every reference source that has the pair directly, or can cross it through USD (stablecoins count as USD). The base rate the sanity guard already reads (ECB and Banca d'Italia through Frankfurter, `coinnect/base_rates.py`) is one more candidate.
2. **Freshness.** A source counts only if it answered recently: within 2 hours for market feeds, within 72 hours for central banks (they publish once per business day). Older answers are left out.
3. **Which source wins.** None: the headline is the **median** of the fresh candidates, so one wrong feed cannot move it. The most recent central-bank rate is shown next to it as *official*.
4. **Disagreement.** `spread = (max - min) / median`.
   - up to 0.5 %: `agree`, the headline is shown as is.
   - up to 3 %: `differ`, the headline is shown with the band.
   - above 3 %: `conflict`, no single market rate: the band is shown and no "vs market" is computed.
   - ARS, NGN, VES and the other currencies with a parallel market are always `parallel`: the sources are listed, no single rate.
5. **Source shown.** The page says how many sources, and lists each with its rate and age. Each route also carries its own state: `live`, `estimate`, `survey` or `fee table` (`coinnect/annotate.py`).

`market` in the quote response: `rate`, `median`, `n`, `spread_pct`, `agreement`, `official`, `sources[]` (`name`, `rate`, `age_seconds`, `official`).

## Source groups (GET /v1/providers/status)

Each provider carries `group` (`exchange`, `p2p`, `central_bank`, `wise`, `estimate`) and `summary.not_answering` lists sources that are configured or expected and gave nothing.

## Optional feeds

`COINNECT_NEW_SOURCES=1` turns on three public feeds: central banks through Frankfurter (Banxico FIX, BanRep, BCCh, BCP, BCU, BCCR), Mercado Bitcoin (BRL) and the Bank of Canada (attribution required, shown on /sources).
