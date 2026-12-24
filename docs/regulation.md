# Redemption deadlines in four places

Compiled 24 Dec 2026 from primary texts, each opened on that date. Anything that could
not be confirmed from a primary text is marked unconfirmed and is not used. This is a
summary for modelling, not legal advice, and nothing here is endorsed by any regulator.

| place | text | deadline | reserve assets |
| --- | --- | --- | --- |
| Singapore | MAS framework, media release and response paper, 15 Aug 2023 | five business days | cash, cash equivalents, debt securities of at most three months residual maturity |
| Singapore, proposed | MAS consultation paper P015-2026, September 2026 | "within MAS-prescribed timeframes", no number in the paper | a minimum share in cash or deposits is under consideration, no figure |
| EU | MiCA, Regulation (EU) 2023/1114, Art. 49(4) | "at any time and at par value", no number of days | e-money tokens: at least 30% in bank deposits (Art. 54); for significant tokens issued by electronic money institutions, a floor of 60% in deposits that the technical standards under Art. 45(7)(b) must respect, reached through Art. 58(1)(a) and Art. 45(3); the standards themselves are unconfirmed here |
| US | GENIUS Act, Public Law 119-27, 18 Jul 2025, Sec. 4(a)(1)(B) | "timely redemption", no number of days in the Act | includes Treasury bills, notes or bonds of 93 days or less remaining maturity |
| US, OCC issuers | OCC final rule, 91 FR 67000, 23 Oct 2026, effective 18 Jan 2027, 15.12(c)(1) | at most two business days; above 10% of issuance redeemed in 24 hours the issuer must notify the OCC and may ask it to extend the timeframe (15.12(d)) | as the Act |
| Hong Kong | HKMA Guideline on Supervision of Licensed Stablecoin Issuers, Aug 2025, para 3.3.3 | should be processed within one business day | para 2.3.1: cash, deposits of up to three months, highly liquid government debt of up to one year |

## Sources

- MAS, "MAS Finalises Stablecoin Regulatory Framework", 15 Aug 2023:
  <https://www.mas.gov.sg/news/media-releases/2023/mas-finalises-stablecoin-regulatory-framework>.
- MAS, Response to Feedback Received on Proposed Regulatory Approach for Stablecoin
  Related Activities, 15 Aug 2023, para 4.3 and Annex A:
  <https://www.mas.gov.sg/-/media/mas-media-library/publications/consultations/pd/2023/response-to-consultation-on-stablecoins-regulation_15aug2023.pdf>.
  The five day rule applies to holders who redeem directly with the issuer.
- MAS, Consultation Paper on Proposed Amendments to the Payment Services Act for
  Stablecoins Regulation, P015-2026, September 2026, consultation September to 16 Oct 2026 (para 1.6 gives the close date):
  <https://www.mas.gov.sg/-/media/mas-media-library/publications/consultations/pd/2026/sept-2026%5Fconsultation-paper-on-proposed-amendments-to-ps-act-for-stablecoins-regulation/consultation-paper-on-proposed-amendments-to-ps-act-for-stablecoins-regulation%5Fvfinal.pdf>.
  The paper was read in full in this work, except Annex C, the draft amendments, which
  is a separate attachment and was not read. Para 2.9 refers to MAS prescribed
  timeframes; paras 3.6 and 3.7 discuss a minimum cash or deposit share without a
  figure; para 5.7 requires reserves of at least par across all issuing entities.
  Whether five business days carries into the new law is unconfirmed. It is a
  consultation and is not law.
- Regulation (EU) 2023/1114 (MiCA), EUR-Lex:
  <https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:32023R1114>.
  The technical standards under Art. 36(4) on reserve liquidity are unconfirmed.
- Public Law 119-27, GENIUS Act, GovInfo:
  <https://www.govinfo.gov/content/pkg/PLAW-119publ27/html/PLAW-119publ27.htm>.
- OCC, 91 FR 67000:
  <https://www.occ.treas.gov/news-issuances/federal-register/2026/91fr67000.pdf>.
  It covers issuers the OCC supervises. FDIC and Federal Reserve rules are unconfirmed.
- HKMA, Guideline on Supervision of Licensed Stablecoin Issuers, August 2025:
  <https://www.hkma.gov.hk/media/eng/doc/key-functions/ifc/stablecoin-issuers/Guideline_on_supervision_of_licensed_stablecoin_issuers_eng.pdf>.
  The Stablecoins Ordinance (Cap. 656) itself was not read; its text is unconfirmed here.

## What the model does with this

The window is a parameter. The calibrated scenario uses five business days, the only
fixed number in a Singapore text. `bench/answer.py` also reports the buffer at two and
one business days, the OCC and HKMA figures.
