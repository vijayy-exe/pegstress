# Third party notices

pegstress is under the MIT licence in `LICENSE`. These parts come from elsewhere.

## mlassst/stablecoin-depeg-risk

`data/external/usdc_supply_daily.csv` and `data/external/usdc_price_hourly_mar2023.csv`
are copied from <https://github.com/mlassst/stablecoin-depeg-risk>, whose records give
the DefiLlama APIs as their source. `scenarios/data/usdc_mar2023_outflow.txt` is derived
from the first. The form of the reflexive haircut is also taken from that project. Its
licence:

```
MIT License

Copyright (c) 2026 Martin Lassiste

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Singapore interest rates

`pegstress fetch-data` downloads Current Banks Interest Rates (End Of Period), Monthly
from data.gov.sg, managed by the Singapore Department of Statistics with the Monetary
Authority of Singapore named as its source, under the
[Singapore Open Data Licence](https://data.gov.sg/open-data-licence) version 1.0. The
data is not included here, and no agency endorses this tool.

## United States interest rates

The yearly cost of a suggested change uses three rates for 22 Dec 2026, read from
FRED, Federal Reserve Bank of St. Louis, on 24 Dec 2026: DTB3 and DGS2 from the Board
of Governors H.15 release, and SOFR from the Federal Reserve Bank of New York. The
values and links are in `data/external/yields_2026-12-22.json`, and the page names
the date where it shows a cost. No agency endorses this tool.
