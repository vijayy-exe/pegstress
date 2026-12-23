# What it costs to sell reserve assets quickly

Compiled 24 Dec 2026. Each figure names its source. Sources were opened on that date;
where a page would not open, nothing from it is used. The model charges a haircut, a
share of face lost on any forced sale, plus a square root price impact that grows
with the share of an asset sold.

## Evidence

**Treasury bills in normal times.** Fleming, "Measuring Treasury Market Liquidity",
Federal Reserve Bank of New York Economic Policy Review, September 2003,
<https://www.newyorkfed.org/medialibrary/media/research/epr/03v09n3/0309flempdf.pdf>.
Table 3 gives a mean interdealer bid ask spread of 0.71 basis points of yield on the
three month bill, from data for December 1996 to March 2000. On a three month bill a
yield spread converts to a price spread of about a quarter of it, so 0.18 basis
points of price across the spread and about 0.09 one way. This is old data.

**Bills, a second measure.** Fleming, "Are Larger Treasury Issues More Liquid?", Staff
Report 145, 2002, <https://resources.newyorkfed.org/medialibrary/media/research/staff_reports/sr145.pdf>.
Bill spreads of 1.8 to 2.2 basis points of yield for 26 week bills and 4.2 to 5.7 for
13 week bills, 1996 to 2000, wider off the run.

**Stress, March 2020.** Fleming and Ruela, "Treasury Market Liquidity during the
COVID-19 Crisis", Liberty Street Economics, 17 Apr 2020,
<https://libertystreeteconomics.newyorkfed.org/2020/04/treasury-market-liquidity-during-the-covid-19-crisis>.
Notes and bonds only, no bills. Price impact per unit of order flow peaked at five to
six times its average. Duffie, "Still the World's Safe Haven?", Hutchins Center Working
Paper 62, June 2020, <https://www.brookings.edu/wp-content/uploads/2020/05/wp62_duffie_v2.pdf>,
reports dealer to customer spreads rising by a multiple of over ten; the series is not
specific to bills.

**Disclosed losses are mostly interest rate losses.** Silicon Valley Bank sold securities
with a book value of about 23.97 billion dollars for about 21.45 billion in March 2023,
at an after tax loss of about 1.8 billion
(Form 8-K, <https://www.sec.gov/Archives/edgar/data/719739/000119312523070254/d487554d8k.htm>).
Silvergate sold 5.2 billion of debt securities in the fourth quarter of 2022 at a loss
of 751.4 million (earnings release of 17 Jan 2023,
<https://www.sec.gov/Archives/edgar/data/1312109/000131210923000020/ex991si4q22earningsrelease.htm>).
Both losses came from holding longer securities while rates rose. They are what an
asset that has fallen in value loses when sold, not the cost of selling in a hurry, so
they set the haircut on such assets in the replays and not the bill haircut.

## Values used

| input | low | central | high | basis |
| --- | --- | --- | --- | --- |
| bill haircut | 0.1 bp | 1 bp | 10 bp | low from Fleming 2003; central is that times the stress multiple of ten in Duffie 2020, applied to bills by assumption; high is an assumption |
| bill price impact, square root coefficient | 0.0003 | 0.0016 | 0.016 | assumption: selling a tenth of the bills costs 1, 5 or 50 bp |
| impact half life | 0 days | 1 day | 5 days | assumption |

No source found tests a square root impact on Treasury bills. The only bill impact
estimate found, Fleming 2003 Table 9, is linear in the number of trades. The impact
coefficient is therefore the weakest input, and `docs/answer.md` measures how much the
answer depends on it.

Not found: bill spreads for March 2020, current normal times bill spreads, and any
figure for the cost of redeeming money market fund shares or moving bank deposits in
a hurry.
