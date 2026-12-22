"""A one-page decision note and a matching browser summary."""

from calendar import month_abbr
from datetime import datetime
from pathlib import Path

import reportlab
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from reportlab.lib.colors import HexColor
from reportlab.lib.utils import simpleSplit

from .powerbi import BLUE, INK, PAPER, RULE, RUST, SLATE


fonts = Path(reportlab.__file__).parent / "fonts"
pdfmetrics.registerFont(TTFont("Vera", str(fonts / "Vera.ttf")))
pdfmetrics.registerFont(TTFont("Vera-Bold", str(fonts / "VeraBd.ttf")))


def date_name(date):
    return datetime.fromisoformat(date[:10]).strftime("%d %b %Y")


def period(d):
    y, m = d.split("-")
    return y if m == "12" else "Jan–" + month_abbr[int(m)] + " " + y


def losses(x):
    return x["top_drop"] / x["gross_drop"] if x["gross_drop"] else 0


def sides(x):
    items = [
        (k, v)
        for k, v in x["drivers"].items()
        if k not in ("Other matched", "Rounding", "Unmatched", "UNSPECIFIED")
    ]
    return sorted(items, key=lambda pair: pair[1])


def in_prose(name):
    return "the Philippines" if name == "Philippines" else name


def memo(file, x, forecasts, issued, gap):
    c = Canvas(str(file), pagesize=(612, 792), invariant=1)
    c.setTitle("India | Human vaccine export review")
    c.setAuthor("Trade analysis")
    c.setCreator("India vaccine export review")
    c.setSubject("Monthly trade decision for " + x["period"])
    c.setDateFormatter(lambda *_: datetime.fromisoformat(issued).strftime("D:%Y%m%d%H%M%SZ"))

    def box(x, y, w, h, color):
        c.setFillColor(HexColor(color))
        c.rect(x, 792 - y - h, w, h, fill=1, stroke=0)

    def txt(x, y, s, size=10, color=INK, bold=False, right=False):
        c.setFillColor(HexColor(color))
        c.setFont("Vera-Bold" if bold else "Vera", size)
        (c.drawRightString if right else c.drawString)(x, 792 - y, s)

    def para(y, text, width=526, size=9.6):
        for line in simpleSplit(text, "Vera", size, width):
            txt(43, y, line, size, SLATE)
            y += size + 4

    box(0, 0, 612, 792, PAPER)
    box(42, 30, 30, 4, RUST)
    txt(42, 55, "INDIA    /    HUMAN VACCINE EXPORTS", 10, BLUE, True)
    txt(570, 55, date_name(issued) + "    /    USD MILLIONS", 9, SLATE, True, True)
    txt(42, 94, f"Export value {'fell' if x['delta'] < 0 else 'rose'} {abs(x['growth']):.2%}", 28, INK, True)
    txt(
        42,
        119,
        f"{period(x['period'])}    /    {x['amount']:,.2f}    vs    {x['base']:,.2f} in {period(x['prior'])}    /    {x['delta']:+,.2f}",
        12,
        BLUE,
        True,
    )
    para(
        145,
        f"{x['declines']} destinations declined and {x['rises']} grew. Five markets accounted for {losses(x):.1%} of gross decreases. The top five markets by current value represent {x['top5']:.2%} of exports.",
    )
    box(42, 183, 528, 1, RULE)
    txt(42, 205, "Which markets moved the total?", 14, INK, True)
    pairs = sides(x)
    for j, part in enumerate([pairs[:4], pairs[::-1][:4]]):
        left = 42 + j * 273
        color = [RUST, BLUE][j]
        txt(left, 225, ["Largest declines", "Largest gains"][j], 10, color, True)
        for i, (k, v) in enumerate(part):
            y = 247 + i * 21
            txt(left, y, k, 10)
            box(left + 94, y - 8, 108 * abs(v) / max(abs(z) for _, z in pairs), 8, color)
            txt(left + 251, y, f"{v:+.2f}", 10, INK, True, True)
    para(
        340,
        f"A 30% reduction in {x['default']}, holding all other markets constant, would reduce national value by {x['value'] * 0.3:.2f} ({0.3 * x['value'] / x['amount']:.2%}) to {x['scenario']:,.2f}. The scenario makes no assumption about likelihood.",
    )
    box(42, 377, 528, 1, RULE)
    txt(42, 402, "How much room should the plan allow?", 14, INK, True)
    box(42, 417, 528, 23, BLUE)
    for pos, v in zip([50, 136, 261, 372, 491], ["Target", "At issue", "Estimate", "80% range", "Hit rate"]):
        txt(pos, 432, v, 9, PAPER, True)
    for i, f in enumerate(forecasts):
        y = 458 + i * 25
        for pos, v in zip(
            [50, 136, 261, 372, 491],
            [
                f["target"],
                f["timing"],
                f"{f['point']:.2f}",
                f"{f['low']:.2f} – {f['high']:.2f}",
                f"{f['coverage']:.1%}",
            ],
        ):
            txt(pos, y, v, 10, INK, pos == 261)
        box(42, y + 7, 528, 0.6, RULE)
    last = forecasts[-1]
    caution = (
        "Stale issue. All targets have elapsed."
        if last["timing"] == "Elapsed estimate"
        else "Leave room beyond both limits."
    )
    para(
        536,
        f"Each band uses the middle 80% of {last['support']} historical errors. At three steps, only {round(last['coverage'] * last['scored'])} of {last['scored']} retrospective targets landed inside the band. {caution} The last actual month is {x['period']}.",
    )
    box(42, 580, 528, 72, "#E8EEF7")
    txt(54, 601, "Next release", 11, BLUE, True)
    txt(
        54,
        621,
        f"Check {pairs[0][0]} and {pairs[1][0]} first. Recalculate their combined drag and compare it with",
        10,
    )
    txt(
        54,
        636,
        f"the gain in {in_prose(pairs[-1][0])}. Revisit the plan if the new total falls outside its range.",
        10,
    )
    txt(42, 681, "Reading the figures", 11, INK, True)
    para(
        700,
        f"March 2024 destination values failed continuity checks. April levels remain usable. UN Comtrade supports the March national figure. TradeStat exceeded WITS by {gap:.5f} million in 2024. The reason remains unresolved. Export values include re-exports and cannot establish doses or demand.",
        size=9.5,
    )
    txt(
        42,
        765,
        "Sources    /    Department of Commerce, India • TradeStat MEIDB     /     World Bank WITS • UN Comtrade",
        8,
        SLATE,
    )
    c.save()


def readme(x, p, fc, scores, issued, gap, release, retrieved):
    pairs = sides(x)
    last = fc[-1]
    rows = "\n".join(
        f"| {period(a['period'])} | {a['amount']:,.2f} | {period(a['prior'])} | {a['base']:,.2f} | {a['delta']:+,.2f} | {a['growth']:+.2%} | {a['top5']:.2%} | {a['hhi']:.2f} |"
        for a in p
    )
    bridge = "\n".join(f"| {k} | {v:+.2f} |" for k, v in x["drivers"].items())
    bands = []
    for f in fc:
        w = {v["method"]: v["wape"] for v in scores if v["h"] == f["h"]}
        method = f["method"]
        bands.append(
            f"| {f['target']} | {f['timing']} | {method} | {f['point']:.2f} | {f['low']:.2f}–{f['high']:.2f} | {f['coverage']:.1%} | {w[method]:.2f}% | {w['Last']:.2f}% | {w['Year ago']:.2f}% |"
        )
    table = "\n".join(bands)
    warning = (
        "All targets had elapsed at issue. Refresh before planning."
        if last["timing"] == "Elapsed estimate"
        else "Keep a contingency outside both limits."
    )
    return f"""# India Vaccine Export Forecasting & Market Concentration Analytics

Indian human vaccine export value {"fell" if x["growth"] < 0 else "rose"} **{abs(x["growth"]):.2%}** in {period(x["period"])} year over year, with five markets accounting for **{losses(x):.1%} of gross declines**.

| Period | USD m | Comparison | USD m | Change, USD m | Growth | Top five | HHI |
|---|---:|---|---:|---:|---:|---:|---:|
{rows}

[Decision memo](reports/decision.pdf) · [Excel stress test](reports/scenario.xlsx) · [Power BI project](powerbi/VaccineExports.pbip) · [Methods and sources](METHODS.md) · [Validation](reports/validation.md)

## What moved the total?

Among matched destinations, {x["declines"]} declined and {x["rises"]} grew. The five largest declines totalled {x["top_drop"]:.2f} million out of {x["gross_drop"]:.2f} million in gross losses. {in_prose(pairs[-1][0])[0].upper() + in_prose(pairs[-1][0])[1:]} led the gains ({pairs[-1][1]:+.2f} million). Export values include re-exports. They cannot establish demand, production, doses or causes.

| Matched contribution | Change, USD m |
|---|---:|
{bridge}

A 30% reduction in {x["default"]} alone would remove **USD {x["value"] * 0.3:.2f} million** ({x["value"] * 0.30 / x["amount"]:.2%}) and leave {x["scenario"]:,.2f} million. This sensitivity test measures exposure within Indian exports.

## Planning range

Issued {date_name(issued)} using data retrieved through {date_name(retrieved)}. The last actual month is **{x["period"]}**. TradeStat lists {release} as its update date. Each row is one further month from the cutoff. USD millions throughout.

| Target | At issue | Method | Estimate | Nominal 80% band | Hit rate | WAPE | Last WAPE | Year ago WAPE |
|---|---|---|---:|---:|---:|---:|---:|---:|
{table}

At three steps the selected method scored {next(r["wape"] for r in scores if r["h"] == 3 and r["selected"]):.2f}% WAPE against {next(r["wape"] for r in scores if r["h"] == 3 and r["method"] == "Last"):.2f}% for the last value. The three-step band covered only {round(last["coverage"] * last["scored"])} of {last["scored"]} retrospective targets. {warning} The revised-history comparison covers January 2025 through October 2026. [Errors and MAE](reports/scores.csv) and the [issue ledger](reports/ledger.json) separate that exercise from subsequent releases.

**Next release** — compare the combined changes in {pairs[0][0]} and {pairs[1][0]} with the gain in {in_prose(pairs[-1][0])}. Revisit the range when the new national figure falls outside it.

## Data boundaries

The March 2024 national value is corroborated by UN Comtrade. The destination split fails continuity checks and is excluded, including April changes that rely on March. December cumulative values support full-year comparisons. The 2024 TradeStat total exceeds WITS by USD {gap:.5f} million for reasons still unresolved.

## Use this release

Download the complete repository ZIP, extract it to a short local folder and open `powerbi/VaccineExports.pbip` in current Power BI Desktop with project and enhanced report support enabled. Choose **Refresh** to load the included derived tables. Clear slicers to restore the latest window, leading market, 30% shock and step three. The two period choices run from January through the displayed month. Excel and Power BI share the same top-ten scope per period. An unavailable combination leaves the impact blank.

The memo, workbook and report describe the same issue. A weekly check can propose or publish a new release. Download the latest complete project again after changes reach main. Desktop refresh alone only reloads the local copy.

### Reproduce on Windows with Python 3.12

```powershell
py -3.12 -m venv .venv
.venv\\Scripts\\python -m pip install -r requirements.txt
.venv\\Scripts\\python -m pytest -q
.venv\\Scripts\\python build.py --refresh
```

See [the release procedure](METHODS.md#refresh) for saved reports, cache recovery and failure states. Source credits belong to the [Department of Commerce, India](https://tradestat.commerce.gov.in/meidb/commodity_wise_all_countries_export) and [World Bank WITS / UN Comtrade](https://wits.worldbank.org/trade/comtrade/en/country/IND/year/2025/tradeflow/Exports/partner/ALL/product/300220).
"""
