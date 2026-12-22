from pathlib import Path

import duckdb
import pandas as pd

from .source import START, check, hs

SQL = Path(__file__).with_name("views.sql")
LABELS = {
    "BANGLADESH PR": "Bangladesh",
    "PAKISTAN IR": "Pakistan",
    "CONGO D. REP.": "DR Congo",
    "CONGO P REP": "Republic of Congo",
    "U S A": "USA",
    "U K": "UK",
    "UNSPECIFIED": "UNSPECIFIED",
}


def label(x):
    return LABELS.get(x, x.title())


def audit(records):
    dates = sorted(records)
    check(dates == list(pd.period_range(START, dates[-1]).astype(str)), "Month missing")
    national, partners, quality = [], [], []
    for date in dates:
        obs = records[date]
        p = obs["partners"]
        a, b = obs["total"]
        check(obs["code"] == hs(date) and obs["status"] in ("R", "F") and a > 0 and b > 0, "Invalid footer")
        check(p and len(set(map(label, p))) == len(p), "Review country labels")
        check(
            all(isinstance(x, (float, int)) and x >= 0 for pair in p.values() for x in pair),
            "Missing or suppressed value",
        )
        national.append((date, a, b))
        partners.extend((date, k, *v) for k, v in p.items())
        if date.endswith("-01") or date == "2022-04":
            previous, acc, count = {}, 0, 0
        acc += a
        count += 1
        # Absence counts as zero only for this consecutive cumulative diagnostic.
        flags = [
            k
            for k in p.keys() | previous.keys()
            if abs(p.get(k, [0, 0])[1] - previous.get(k, [0, 0])[1] - p.get(k, [0, 0])[0]) > 0.010001
        ]
        if flags:
            check(date in ("2024-03", "2024-04"), "Investigate partner continuity " + date)
        gap = round(b - acc, 2)
        check(abs(gap) <= (count + 1) * 0.005 + 1e-8, "National cumulative mismatch " + date)
        quality.append(
            dict(
                period=date,
                flags=len(flags),
                terms=len(p),
                positive=sum(x[0] > 0 for x in p.values()),
                ytd_gap=gap,
                status=obs["status"],
            )
        )
        previous = p
    check(
        next(x["flags"] for x in quality if x["period"] == "2024-03") > 0,
        "Review possible correction of the March 2024 split",
    )
    return (
        pd.DataFrame(national, columns=["period", "monthly", "total"]),
        pd.DataFrame(partners, columns=["period", "label", "monthly", "cumulative"]),
        pd.DataFrame(quality),
    )


def scenario(total, value, shock):
    check(value is not None and 0 <= value <= total and 0 <= shock <= 1, "Invalid scenario")
    return total - value * shock


def calculate(data):
    national, partners, quality = audit(data["records"])
    series = national.set_index("period").monthly
    with duckdb.connect() as db:
        db.register("national", national)
        db.register("partners", partners)
        db.execute(SQL.read_text())

        def query(sql, *args):
            return db.execute(sql, args).df()

        quality = quality.merge(query("select * from residuals"), validate="1:1")
        check(
            (
                quality[["monthly_gap", "cumulative_gap"]].abs().max(axis=1)
                <= (quality.terms + 1) * 0.005 + 1e-8
            ).all(),
            "Partner reconciliation failed",
        )
        annual = query("select * from endpoints where right(period,2)='12' order by period")
        annual["year"] = annual.period.str[:4]
        annual["wits"] = annual.year.map(data["wits"]) / 1000
        annual["gap"] = (annual.amount - annual.wits).round(5)
        summaries = query("select * from comparison join concentration using(period) order by period")
        latest = series.index[-1]
        check(latest == summaries.period.iloc[-1], "Unsupported comparison")
        periods = [latest] + [
            d for d in reversed(summaries.period.tolist()) if d.endswith("12") and d != latest
        ][:1]
        panels = []
        for date in periods:
            x = summaries[summaries.period == date].to_dict("records")[0]
            ranks = query("select * from ranked where period=? order by position", date)
            changes = query("select * from changes where period=? order by delta,country", date)
            check(changes.country.is_unique and ranks.country.is_unique, "Non-unique joins")
            known = changes[(changes.country != "UNSPECIFIED") & changes.delta.notna()]
            missing = changes[changes.delta.isna()]
            # Separate unmatched contributions, unknowns and rounding from the two tails.
            tails = pd.concat([known[known.delta < 0].head(5), known[known.delta > 0].tail(5).iloc[::-1]])
            drivers = {label(r.country): r.delta for r in tails.itertuples()}
            drivers["Other matched"] = round(known.delta.sum() - tails.delta.sum(), 2)
            drivers["UNSPECIFIED"] = round(changes.loc[changes.country == "UNSPECIFIED", "delta"].sum(), 2)
            drivers["Unmatched"] = round(missing.exports.sum() - missing.previous.sum(), 2)
            drivers["Rounding"] = round(x["delta"] - sum(drivers.values()), 2)
            x.update(
                drivers=drivers,
                unmatched=len(missing),
                declines=int((known.delta < 0).sum()),
                rises=int((known.delta > 0).sum()),
                gross_drop=round(-known[known.delta < 0].delta.sum(), 2),
                top_drop=round(-known[known.delta < 0].head(5).delta.sum(), 2),
            )
            # Independently recompute shares and ranks from the published endpoint.
            raw = data["records"][date]
            vals = sorted([pair[1] for k, pair in raw["partners"].items() if k != "UNSPECIFIED"], reverse=True)
            check(
                abs(x["hhi"] - sum((100 * v / sum(vals)) ** 2 for v in vals)) < 1e-7
                and abs(x["top5"] - sum(vals[:5]) / raw["total"][1]) < 1e-8,
                "Concentration mismatch",
            )
            check(abs(sum(drivers.values()) - x["delta"]) < 1e-8, "Contribution mismatch")
            check(abs(drivers["Rounding"]) <= (2 + 2 * len(changes)) * 0.005, "Change unexplained")
            x["markets"] = {label(r.country): r.share for r in ranks.head(10).itertuples() if r.exports > 0}
            x["default"] = next(iter(x["markets"]))
            x["value"] = round(x["markets"][x["default"]] * x["amount"], 2)
            x["scenario"] = scenario(x["amount"], x["value"], 0.30)
            sql_total = query(
                "select amount-0.30*exports as stress from ranked where period=? and position=1", date
            )
            check(abs(sql_total.stress.iloc[0] - x["scenario"]) < 1e-7, "Scenario mismatch")
            panels.append(x)
    return series, quality, annual, summaries, panels
