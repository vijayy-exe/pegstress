# External data

## usdc_supply_daily.csv

USDC circulating supply in billions of dollars, daily, 1 Jan 2021 to 31 Dec 2023,
1,095 rows.

Not collected by this project. Copied on 22 Dec 2026 from
`mlassst/stablecoin-depeg-risk`, MIT licensed, copyright 2026 Martin Lassiste,
where it sits at `data/raw/usdc_supply_daily.csv`. That repository's own
`data/README.md` records it as downloaded on 12 December 2026 from the DefiLlama
stablecoins API, `stablecoins.llama.fi/stablecoin/2`.

It is copied rather than fetched because this project's network allowlist does
not reach that host. Fetching it from the source would be better and is the
first thing to do if the allowlist changes.

The MIT licence permits this with attribution, which is what this file is.

## usdc_price_hourly_mar2023.csv

USDC price in dollars, hourly, 7 to 15 March 2023. Same repository, licence and
date of copying. Its own README records the source as the DefiLlama coins API.
