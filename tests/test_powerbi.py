import json
from pathlib import Path
from shutil import copytree

import pandas as pd
import pytest

from build import validate_powerbi
from src.powerbi import Model, report_metadata, semantic

BI = Path(__file__).resolve().parents[1] / "powerbi"
DEFINITION = Path("VaccineExports.Report/definition")
VERSION = DEFINITION / "version.json"
EXPECTED = {
    "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/versionMetadata/1.0.0/schema.json",
    "version": "2.0.0",
}


def test_generated_and_published_version(tmp_path):
    report_metadata(tmp_path)
    for folder in (tmp_path, BI):
        assert json.loads((folder / VERSION).read_text(encoding="utf8")) == EXPECTED


@pytest.mark.parametrize(
    "content",
    [
        None,
        "{",
        "null",
        "{}",
        json.dumps({"version": "2.0.0"}),
        json.dumps({**EXPECTED, "$schema": "wrong"}),
        json.dumps({**EXPECTED, "version": "4.0"}),
        json.dumps({**EXPECTED, "version": "2.0.1"}),
        json.dumps({**EXPECTED, "extra": True}),
    ],
)
def test_reject_broken_report_version(tmp_path, content):
    project = copytree(BI, tmp_path / "powerbi")
    path = project / VERSION
    if content is None:
        path.unlink()
    else:
        path.write_text(content, encoding="utf8")
    with pytest.raises(ValueError, match="version.json"):
        validate_powerbi(project)


@pytest.mark.parametrize(
    "pattern",
    [
        "VaccineExports.pbip",
        "VaccineExports.Report/definition.pbir",
        "VaccineExports.SemanticModel/definition.pbism",
        "VaccineExports.SemanticModel/definition/tables/Review.tmdl",
        "VaccineExports.Report/StaticResources/RegisteredResources/Trade.json",
        "VaccineExports.Report/definition/report.json",
        "VaccineExports.Report/definition/pages/pages.json",
        "VaccineExports.Report/definition/pages/*/page.json",
        "VaccineExports.Report/definition/pages/*/visuals/*/visual.json",
    ],
)
def test_reject_missing_project_file(tmp_path, pattern):
    project = copytree(BI, tmp_path / "powerbi")
    next(project.glob(pattern)).unlink()
    with pytest.raises(ValueError):
        validate_powerbi(project)


TABLES = Path("VaccineExports.SemanticModel/definition/tables")


@pytest.mark.parametrize(
    "table, original, invalid, error",
    [
        ("Trend", "'Trend'[Growth]", "Trend[Growth]", "unquoted DAX table"),
        ("Checks", "MAXX('Checks',", "MAXX(Checks,", "unquoted DAX table"),
        ("Trend", "'Trend'[Growth]", "'Trend'[Missing]", "unknown column"),
        ("Trend", "'Trend'[Growth]", "'Missing'[Growth]", "unknown table"),
        ("Trend", "[Window end]", "[Missing measure]", "unknown measure"),
        ("Review", "[Window end]", "[Exports]", "cycle"),
    ],
)
def test_reject_invalid_dax(tmp_path, table, original, invalid, error):
    project = copytree(BI, tmp_path / "powerbi")
    path = project / TABLES / f"{table}.tmdl"
    text = path.read_text(encoding="utf8")
    assert original in text
    path.write_text(text.replace(original, invalid), encoding="utf8")
    with pytest.raises(ValueError, match=error):
        validate_powerbi(project)


def test_measure_generator_matches_release(tmp_path):
    # Vary the input period to catch any default date embedded in a measure.
    panel = dict(
        period="2020-12",
        amount=2,
        base=1,
        delta=1,
        top5=1,
        hhi=10000,
        default="A",
        markets={"A": 1},
        drivers={"A": 1},
    )
    series = pd.Series(range(1, 25), index=pd.period_range("2019-01", periods=24, freq="M").astype(str))
    reports = BI.parent / "reports"
    ledger = json.loads((reports / "ledger.json").read_text())
    scores = pd.read_csv(reports / "scores.csv").to_dict("records")
    model = Model(tmp_path / "VaccineExports.SemanticModel")
    semantic(model, [panel], series, pd.DataFrame(), pd.DataFrame(), scores, [], ledger[-3:], ledger)

    def expressions(folder):
        return {
            p.stem: [
                line for line in p.read_text(encoding="utf8").splitlines() if line.startswith("\tmeasure ")
            ]
            for p in (folder / TABLES).glob("*.tmdl")
        }

    generated = expressions(tmp_path)
    assert generated == expressions(BI)
    assert "MAX('Trend'[Growth]), 'Trend'[Ending] = w" in generated["Trend"][0]
    assert "KEEPFILTERS(TREATAS(" in generated["Sources"][0]


def test_control_states():
    pages = BI / DEFINITION / "pages"
    for page in json.loads((pages / "pages.json").read_text())["pageOrder"]:
        controls = set()
        for file in (pages / page).glob("visuals/*/visual.json"):
            visual = json.loads(file.read_text(encoding="utf8"))["visual"]
            kind = visual["visualType"]
            if kind not in {"pageNavigator", "actionButton"}:
                continue
            controls.add(kind)
            states = {v.get("selector", {}).get("id"): v["properties"] for v in visual["objects"]["text"]}
            assert "fontSize" in states["default"]
            if kind == "actionButton":
                assert (
                    states[None]["show"]
                    == states["default"]["show"]
                    == {"expr": {"Literal": {"Value": "true"}}}
                )
                link = visual["visualContainerObjects"]["visualLink"][0]["properties"]
                assert link["type"]["expr"]["Literal"]["Value"] == "'ClearAllSlicers'"
        assert controls == {"pageNavigator", "actionButton"}


def test_forecast_summary_and_quality_axis():
    pages = BI / DEFINITION / "pages"
    order = json.loads((pages / "pages.json").read_text())["pageOrder"]

    def visual(index, kind):
        for file in (pages / order[index]).glob("visuals/*/visual.json"):
            item = json.loads(file.read_text(encoding="utf8"))["visual"]
            if item["visualType"] == kind:
                return item
        pytest.fail(f"Missing {kind} on page {index + 1}")

    paragraphs = visual(2, "textbox")["objects"]["general"][0]["properties"]["paragraphs"]
    header = paragraphs[0]["textRuns"][0]["value"]
    ledger = json.loads((BI.parent / "reports/ledger.json").read_text())
    for step in ledger[-3:]:
        assert f"{step['h']} ({step['coverage']:.2%})" in header

    chart = visual(3, "lineChart")
    assert chart["query"]["queryState"]["Category"]["projections"][0]["queryRef"] == "Checks.Month"
    axis = chart["objects"]["categoryAxis"][0]["properties"]
    assert axis["axisType"]["expr"]["Literal"]["Value"] == "'Scalar'"
    checks = (BI / TABLES / "Checks.tmdl").read_text(encoding="utf8")
    assert "column 'Month'\n\t\tdataType: dateTime" in checks
    assert "Month = date," in checks
    shock = (BI / TABLES / "Shock.tmdl").read_text(encoding="utf8")
    assert "column 'Reduction'\n\t\tdataType: double" in shock
    assert "formatString: 0%\n" in shock
