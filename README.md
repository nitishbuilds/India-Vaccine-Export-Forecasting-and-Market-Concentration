# India Vaccine Export Forecasting & Market Concentration Analytics

Indian human vaccine export value fell **9.41%** in Jan–Oct 2026 year over year, with five markets accounting for **59.2% of gross declines**.

| Period | USD m | Comparison | USD m | Change, USD m | Growth | Top five | HHI |
|---|---:|---|---:|---:|---:|---:|---:|
| Jan–Oct 2026 | 1,155.50 | Jan–Oct 2025 | 1,275.55 | -120.05 | -9.41% | 30.61% | 305.67 |
| 2025 | 1,567.34 | 2024 | 1,094.35 | +472.99 | +43.22% | 32.11% | 367.80 |

[Decision memo](reports/decision.pdf) · [Excel stress test](reports/scenario.xlsx) · [Power BI project](powerbi/VaccineExports.pbip) · [Methods and sources](METHODS.md) · [Validation](reports/validation.md)

## What moved the total?

Among matched destinations, 81 declined and 85 grew. The five largest declines totalled 218.72 million out of 369.52 million in gross losses. The Philippines led the gains (+43.90 million). Export values include re-exports. They cannot establish demand, production, doses or causes.

| Matched contribution | Change, USD m |
|---|---:|
| Nigeria | -59.29 |
| Bangladesh | -43.08 |
| Kenya | -41.64 |
| Pakistan | -38.67 |
| Brazil | -36.04 |
| Philippines | +43.90 |
| Turkey | +34.60 |
| Indonesia | +26.38 |
| Uganda | +15.25 |
| Burkina Faso | +13.29 |
| Other matched | -34.79 |
| UNSPECIFIED | +0.00 |
| Unmatched | +0.00 |
| Rounding | +0.04 |

A 30% reduction in Nigeria alone would remove **USD 23.63 million** (2.04%) and leave 1,131.87 million. This sensitivity test measures exposure within Indian exports.

## Planning range

Issued 22 Dec 2026 using data retrieved through 22 Dec 2026. The last actual month is **2026-10**. TradeStat lists 18/12/2026 as its update date. Each row is one further month from the cutoff. USD millions throughout.

| Target | At issue | Method | Estimate | Nominal 80% band | Hit rate | WAPE | Last WAPE | Year ago WAPE |
|---|---|---|---:|---:|---:|---:|---:|---:|
| 2026-11 | Elapsed estimate | SES | 110.04 | 82.76–146.40 | 72.7% | 19.46% | 19.45% | 32.00% |
| 2026-12 | Current month | Mean 6 | 115.49 | 85.05–162.59 | 68.2% | 20.62% | 22.63% | 32.00% |
| 2027-01 | Forward forecast | Mean 6 | 115.49 | 93.47–168.12 | 63.6% | 20.29% | 27.64% | 32.00% |

At three steps the selected method scored 20.29% WAPE against 27.64% for the last value. The three-step band covered only 14 of 22 retrospective targets. Keep a contingency outside both limits. The revised-history comparison covers January 2025 through October 2026. [Errors and MAE](reports/scores.csv) and the [issue ledger](reports/ledger.json) separate that exercise from subsequent releases.

**Next release** — compare the combined changes in Nigeria and Bangladesh with the gain in the Philippines. Revisit the range when the new national figure falls outside it.

## Data boundaries

The March 2024 national value is corroborated by UN Comtrade. The destination split fails continuity checks and is excluded, including April changes that rely on March. December cumulative values support full-year comparisons. The 2024 TradeStat total exceeds WITS by USD 17.19455 million for reasons still unresolved.

## Use this release

Download the complete repository ZIP, extract it to a short local folder and open `powerbi/VaccineExports.pbip` in current Power BI Desktop with project and enhanced report support enabled. Choose **Refresh** to load the included derived tables. Clear slicers to restore the latest window, leading market, 30% shock and step three. The two period choices run from January through the displayed month. Excel and Power BI share the same top-ten scope per period. An unavailable combination leaves the impact blank.

The memo, workbook and report describe the same issue. A weekly check can propose or publish a new release. Download the latest complete project again after changes reach main. Desktop refresh alone only reloads the local copy.

### Reproduce on Windows with Python 3.12

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest -q
.venv\Scripts\python build.py --refresh
```

See [the release procedure](METHODS.md#refresh) for saved reports, cache recovery and failure states. Source credits belong to the [Department of Commerce, India](https://tradestat.commerce.gov.in/meidb/commodity_wise_all_countries_export) and [World Bank WITS / UN Comtrade](https://wits.worldbank.org/trade/comtrade/en/country/IND/year/2025/tradeflow/Exports/partner/ALL/product/300220).
