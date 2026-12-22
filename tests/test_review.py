import json
from copy import deepcopy
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest

from build import validate
from src.analysis import SQL, label, scenario
from src.forecast import analyse, band, metrics, rolling, select, timing, update_ledger
from src.source import combine, digest, fetch, hs, number, read_report, world

ROOT = Path(__file__).resolve().parents[1]


def fixture():
    return """Export :: Commodity wise all Countries
    <select name="cwacexReportYear"><option selected value="2">Calendar Year</option></select>
    Commodity: 300241 VACCINES FOR HUMAN MEDICINE Values in US $ Million
    <table id="example1"><thead><tr><th>S.No.</th><th>Country</th><th>Apr-2021 (R)</th>
    <th>Apr-2022 (F)</th><th>%Growth</th><th>Jan-Apr2021 (R)</th>
    <th>Jan-Apr2022 (F)</th><th>%Growth</th></tr></thead>
    <tbody><tr><td>1</td><td>A</td><td>0.00</td><td>1.00</td><td>-</td>
    <td>0.00</td><td>1.00</td><td>-</td></tr></tbody>
    <tfoot><tr><td></td><td>Total</td><td>0.00</td><td>1.00</td><td>-</td>
    <td>0.00</td><td>1.00</td><td>-</td></tr></tfoot></table>"""


def test_transition_and_overlaps():
    assert (hs("2022-03"), hs("2022-04")) == ("300220", "300241")
    items = read_report(fixture(), pd.Period("2022-04"))
    assert list(items) == ["2022-04"]
    older = deepcopy(items)
    combine(items, older)
    older["2022-04"]["partners"]["A"][0] = 4
    with pytest.raises(ValueError):
        combine(items, older)
    assert items["2022-04"]["partners"]["A"][0] == 1
    assert number("-") == "unavailable" and number("*") == "suppressed" and number("0.00") == 0
    assert label("CONGO D. REP.") != label("CONGO P REP")


@pytest.mark.parametrize(
    "key", ["Country", "Apr-2021", "Jan-Apr2022", "Million", "Calendar Year", "HUMAN", "Total", "300241"]
)
def test_bad_report(key):
    with pytest.raises(ValueError):
        read_report(fixture().replace(key, "bad"), pd.Period("2022-04"))


def test_world():
    html = (
        "<table>"
        + "".join(
            "<tr>" + "".join("<td>" + c + "</td>" for c in row) + "</tr>"
            for row in [
                [""] * 6 + ["1000USD"],
                ["India", "Export", "300220", "Vaccines for human medicine", "2024", "World", "4,000.00"],
            ]
        )
        + "</table>"
    )
    assert world(html, 2024) == 4000


def test_reconciliations():
    dates = ["2021-12", "2022-03", "2022-04", "2022-12", "2023-12", "2024-03", "2024-04", "2024-12"]
    national = pd.DataFrame(
        {"period": dates, "total": [8.0, 2.0, 1.0, 5.0, 9.0, 2.0, 3.0, 10.0], "monthly": 1.0}
    )
    partners = pd.DataFrame(
        [
            (d, k, 1.0, v * f)
            for d, v in zip(dates, national.total)
            for k, f in [("A", 0.6), ("B", 0.3), ("UNSPECIFIED", 0.1)]
        ],
        columns=["period", "label", "monthly", "cumulative"],
    )
    with duckdb.connect() as db:
        db.register("national", national)
        db.register("partners", partners)
        db.execute(SQL.read_text())
        assert db.execute("select amount, delta from comparison where period='2022-12'").fetchone() == (
            7.0,
            -1.0,
        )
        assert db.execute("select count(*) from clean where period='2024-03'").fetchone() == (0,)
        assert db.execute("select count(*) from clean where period='2024-04'").fetchone() == (3,)
        five, coverage, hhi = db.execute(
            "select top5,coverage,hhi from concentration where period='2024-12'"
        ).fetchone()
        assert (five, coverage, hhi) == pytest.approx((0.9, 0.9, 10000 * 5 / 9))
        assert db.execute("select count(*) from changes where period='2024-12'").fetchone() == (3,)


@pytest.mark.parametrize("shock,answer", [(0, 100), (0.30, 94), (1, 80), (1.01, None), (-0.1, None)])
def test_scenario(shock, answer):
    if answer is None:
        with pytest.raises(ValueError):
            scenario(100, 20, shock)
    else:
        assert scenario(100, 20, shock) == answer
    with pytest.raises(ValueError):
        scenario(100, None, shock)


def test_cutoffs_and_baselines():
    s = pd.Series(
        10 + np.arange(106) % 17,
        index=pd.period_range("2018-01", periods=106, freq="M").astype(str),
        dtype=float,
    )
    lock = select(s)
    r = rolling(s)
    for row in r.to_dict("records"):
        k = s.index.get_loc(row["target"])
        assert row["Mean 6"] == pytest.approx(s.iloc[k - row["h"] - 5 : k - row["h"] + 1].mean())
        assert row["Year ago"] == s.iloc[k - 12]
    revised = s.copy()
    revised.iloc[-2:] += 100
    assert select(revised) == lock
    other = rolling(revised)
    pd.testing.assert_frame_equal(
        r[r.origin < "2026-09"].drop(columns="actual"), other[other.origin < "2026-09"].drop(columns="actual")
    )
    assert band(1, [1])["low"] is None
    assert metrics(np.zeros(2), np.ones(2))["wape"] is None
    _, e, f = analyse(s, lock, "2026-12-20")
    assert [x["timing"] for x in f] == ["Elapsed estimate", "Current month", "Forward forecast"]
    assert len(e) == 66 and timing("2027-01", "2027-02-01") == "Elapsed estimate"


def test_new_month_and_revision():
    first = pd.Series([3.0], index=["2026-01"])
    issue = [dict(target="2026-02", point=4, h=1)]
    ledger = update_ledger([], first, issue, "2026-01-31", "a")
    assert update_ledger(ledger, first, issue, "2026-02-01", "a") == ledger
    first["2026-02"] = 6.0
    new = update_ledger(ledger, first, [], "2026-03-01", "b")
    first["2026-02"] = 8.0
    revised = update_ledger(new, first, [], "2026-04-01", "c")
    assert revised[0]["error"] == 2.0 and revised[0]["first_actual"] == 6.0
    assert "error" not in ledger[0] and digest({"x": 1}) != digest({"x": 2})


def test_failed_fetch_and_retry(monkeypatch):
    import requests

    from src import source

    monkeypatch.setattr(source.time, "sleep", lambda _: None)

    def fail(*args, **kwargs):
        raise requests.Timeout()

    monkeypatch.setattr(requests.Session, "get", fail)
    with pytest.raises(ConnectionError):
        fetch()
    from src.analysis import audit

    with pytest.raises(ValueError, match="Month missing"):
        audit({"2018-01": {}, "2018-03": {}})


def test_published_release():
    validate(ROOT)
    ledger = json.loads((ROOT / "reports/ledger.json").read_text())
    assert len({(v["issue"], v["h"]) for v in ledger}) == len(ledger)
    quality = pd.read_csv(ROOT / "reports/quality.csv")
    assert not quality.period.duplicated().any()
    assert set(quality[quality["flags"] > 0].period) == {"2024-03", "2024-04"}
    assert quality.period.tolist() == list(
        pd.period_range("2018-01", ledger[-1]["cutoff"], freq="M").astype(str)
    )


def test_model_numbers_and_window_alignment():
    """Read the generated Power Query rows back, independent of the build objects."""
    import re
    from zipfile import ZipFile
    from xml.etree import ElementTree as ET
    from src.workbook import NS

    def rows(name):
        table = ROOT / "powerbi/VaccineExports.SemanticModel/definition/tables" / (name + ".tmdl")
        text = table.read_text(encoding="utf8")
        if name == "Checks":
            text = re.sub(
                r"#date\((\d{4}), (\d{1,2}), 1\)",
                lambda m: f'"{m[1]}-{int(m[2]):02d}"',
                text,
            )
        return [json.loads("[" + s + "]") for s in re.findall(r"^\s*\{([^{}]+)\},?$", text, re.M)]

    assert rows("Shock") == [[v / 100] for v in range(0, 101, 5)]
    reviews = rows("Review")
    concentration = pd.read_csv(ROOT / "reports/concentration.csv").set_index("period")
    markets = rows("Markets")
    ledger = json.loads((ROOT / "reports/ledger.json").read_text())
    with ZipFile(ROOT / "reports/scenario.xlsx") as book:
        sheet = ET.fromstring(book.read("xl/worksheets/sheet2.xml"))
        for i, (period, country, fraction) in enumerate(markets, 6):

            def cell(col):
                return sheet.findtext(f'.//{NS}c[@r="{col}{i}"]/{NS}v')

            assert (cell("B"), cell("C")) == (period, country)
            assert float(cell("D")) == pytest.approx(fraction, abs=1e-9)
    for ending, total, prior, delta, top5, hhi, leader in reviews:
        compare = concentration.loc[ending]
        assert [total, prior, delta, hhi] == pytest.approx(
            [compare.amount, compare.base, compare.delta, compare.hhi]
        )
        selected = [(country, fraction) for period, country, fraction in markets if period == ending]
        assert len(selected) == 10 and selected[0][0] == leader
        assert sum(x[1] for x in selected[:5]) == pytest.approx(top5)
    for row, issue in zip(rows("Steps"), ledger[-3:], strict=True):
        assert row[:2] == [str(issue["h"]), issue["method"]]
        assert row[-1] == pytest.approx(issue["coverage"])
        assert row[2:5] == pytest.approx([issue["point"], issue["low"], issue["high"]])
    checks = rows("Checks")
    quality = pd.read_csv(ROOT / "reports/quality.csv")
    for row, actual in zip(checks, quality.itertuples(), strict=True):
        assert row[0] == actual.period and row[2] == actual.flags
        assert row[3] == pytest.approx(actual.monthly_gap)
    results = rows("Sources")
    assert len({r[0] for r in results}) == len(results)
