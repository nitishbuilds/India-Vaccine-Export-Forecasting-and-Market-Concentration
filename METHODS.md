# Reading the export review

## Sources and boundaries

India reports monthly human vaccine exports including covered re-exports in nominal USD millions. Exclude veterinary vaccines and other pharmaceuticals. The values do not measure doses, Indian manufacturing origin, market share abroad, dependence on India, health outcomes, profits or causes.

- [TradeStat MEIDB](https://tradestat.commerce.gov.in/meidb/commodity_wise_all_countries_export) provides the calendar-year, US dollar million, commodity-wise all countries export reports. Each request in the [manifest](reports/manifest.json) identifies a report month or a WITS year. The hash covers parsed observations. The manifest separates retrieval, source update and issue dates. R means revised final and F means final.
- [India's classification notification](https://apeda.gov.in/sites/default/files/dgft_notifications/Eng_Notification54_dated_9Feb2022_ITC_HS_with_Annexures_1.pdf) documents the product change. Use 300220 through March 2022 and 300241 from April. Require a matching human vaccine description. Read the two years from their headings and discard columns outside the applicable code dates.
- [World Bank WITS](https://wits.worldbank.org/trade/comtrade/en/country/IND/year/2024/tradeflow/Exports/partner/ALL/product/300220) uses the older classification. Select the displayed World row. Preserve thousand USD privately, then divide by 1,000 for the annual comparison. [UN Comtrade for March 2024](https://comtradeapi.un.org/public/v1/preview/C/M/HS?period=202403&reporterCode=699&partnerCode=0&partner2Code=0&flowCode=X&cmdCode=300241&customsCode=C00&motCode=0) reports a national value of 97.49392 million after dividing USD by one million. These references share a source. Neither fills gaps in TradeStat.
- The [Department of Commerce copyright policy](https://www.commerce.gov.in/website-policy/2891) requires permission for reproduction. See also [UN Comtrade reuse guidance](https://uncomtrade.org/docs/re-dissemination-of-data/). This review cites limited results and provides derived analytical tables. Official pages, partner extracts, monthly source series, session material and private data stay outside Git. Obtain any permissions needed before republishing source material.

## How the comparisons work

[DuckDB views](src/views.sql) keep national monthly footers separate from the destination table. Private rows contain the period, HS code, label where applicable, release status, monthly value and calendar cumulative value. The parser distinguishes a missing row, a displayed zero that could be rounded and a suppression marker. Incomplete or suppressed amounts block the release. Review new aliases before combining labels. DR Congo and the Republic of Congo remain distinct.

December cumulative totals support full calendar years. Other windows compare January through the same month one year apart. For periods from April through December 2022, add the old code's March cumulative value once to the new cumulative endpoint. The December calculation for the first release is 181.76 + 758.17 = 939.93 million. Labels appearing in only one segment contribute the amount actually reported in that segment.

**Contribution** is current less prior cumulative value. Growth divides that change by a positive prior base. Other matched covers the remaining signed changes after the ten displayed drivers. One-sided values enter Unmatched. UNSPECIFIED is separate. The remainder to the national change is reported as rounding when within the precision bound. Gross losses sum absolute negative contributions before offsets.

**Concentration** uses all identified destinations before display limits. Top five divides the five largest identified values by national exports. Coverage divides the identified subtotal by national exports. Small departures from 100% can reflect rounding. HHI sums squared percentage shares of the identified subtotal on a 0–10,000 scale. Rankings break ties alphabetically.

**Exposure** multiplies the selected national share by the national total, rounds that value to cents of a million and applies a reduction between 0% and 100%. Other markets stay fixed. The change rate equals negative exposure divided by the national total. The workbook's Shares tab and the portable Power BI model carry the ten largest shares for each displayed window. Their period selector uses the last month of the window. Select a listed destination and rate in Excel or use five-point increments in the report.

**Reconciliation** allows half of 0.01 million per rounded input including the footer. Each partner's monthly value is checked against the change in cumulative values, resetting in January and April 2022. Only this diagnostic treats absence as zero. Differences above 0.01 million trigger review. In 2024 Afghanistan's cumulative value fell from 249.43 million in March to 4.30 million in April. The March split and comparisons using it are quarantined. Possible corrections require review before changing that rule.

## Forecast protocol

Use only national monthly footers. For target t and step h, stop history at t−h. Fit four methods at each expanding origin with at least 36 observations. Last holds the final value, Year ago uses t−12, Mean 6 averages the last six available observations and SES updates a level initialized at the first value with fixed smoothing weight 0.30. For step three the mean spans t−8 through t−3.

[Selection](reports/selection.json) uses January 2023 through December 2024 targets, 24 per step. Among models within 0.50 percentage points of the minimum WAPE, prefer Last, Year ago, Mean 6, then SES. Keep the lock across releases. A rule change requires a new version and a new lock. Refresh levels using only available observations.

[Scores](reports/scores.csv) compare 22 retrospective targets per step from January 2025 through October 2026 on revised history. These results are not a real-time trial. MAE is mean absolute error in USD millions. WAPE is 100 times total absolute error divided by the sum of absolute actuals. Undefined ratios are blank. The full_common and since_2022 columns compare the same March 2025 onward evaluation targets after excluding pre-2022 training data. The selected means depend only on six months and the step-one SES difference is below 0.01 percentage point.

The nominal 80% band adds the empirical 10th and 90th percentiles of earlier resolved actual-minus-estimate errors for that step, with a zero floor. Require 20 errors. The initial issue uses 46 per horizon, including validation errors. Retrospective coverage counts targets within both limits, using only errors resolved at each origin. The shared selection sample can make calibration optimistic. An absolute error above the prior 95th percentile triggers review, with no deletion of genuine spikes.

## Files and filters

| File | Grain and fields |
|---|---|
| [Quality](reports/quality.csv) | Month, flags, displayed row count, positive count, status, national cumulative less monthly sum, and national less partner gaps in USD millions |
| [Concentration](reports/concentration.csv) | Matched endpoint, prior endpoint, amount, base, signed difference, fractional growth, top-five fraction, coverage and HHI |
| [Errors](reports/errors.csv) | Step, target, signed error, coverage indicator, review flag, low and high limits in USD millions and earlier sample size |
| [Ledger](reports/ledger.json) | UTC issue, cutoff, input fingerprint, method version, horizon, target, point, bounds, timing and first observed score when available |
| [Validation](reports/validation.md) | Annual gaps, unresolved exceptions, coverage and residual maxima |

The report uses separate Power Query tables at different grains. Explicit DAX measures transfer the period or step selection across tables. No relationships propagate destination filters to national values. Page one shows monthly year-over-year growth. Page three indexes actuals and estimates to 100 at the last published month and shows level estimates in USD millions. The error chart uses actual minus estimate. Page four compares full calendar years only. A year without an annual reference leaves that comparison blank.

## Refresh

Run the commands in [the README](README.md). The weekly check and manual dispatch both request every release, using paired years to minimize traffic. Allow several minutes for paced downloads. Run the offline tests separately with `python -m pytest -q`.

- `python build.py --refresh` rechecks the source. `python build.py --resume` can reuse checksummed, parsed results for the same published update date after an interruption. Use a full refresh when testing for within-release revisions.
- For saved reports, keep the original official result HTML in a private folder outside Git. Name TradeStat pages YYYY-MM.html and WITS pages wits-YYYY.html. Include the newest form with its data cut-off and enough paired columns to cover January 2018 onward. Run `python build.py --saved ../reports-private`. The read date records local ingestion. Do not commit saved pages.
- Add `--rebuild` to regenerate a verified release without changing its issue date. Keep the versioned Excel form, selection lock and ledger. The build updates input cells and cached values in the form. Preserve any personal scenarios in a separate copy.
- No update preserves the files. An unavailable source or rejected data exits with an error before promotion. Successful refresh stages all generated files and checks references, geometry and totals before replacement. Git history preserves past releases. The ledger keeps the original prediction and first score when actuals change. Only issues made before the target month enter forward performance.
- The workflow has no pull-request trigger. It attempts a normal push and falls back to a review branch and pull request if permitted. A proposed update changes the published issue only after merge. An unchanged check creates no commit. Download the new folder and refresh the desktop model after each published change.
