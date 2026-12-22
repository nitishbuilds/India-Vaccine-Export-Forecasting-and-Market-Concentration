import json
from pathlib import Path
from shutil import copytree

import pytest

from build import validate_powerbi
from src.powerbi import report_metadata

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
