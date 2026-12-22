"""Release only a complete validated vintage. Run from the repository root."""

import argparse
import json
import re
import tempfile
from datetime import datetime, timezone
from graphlib import TopologicalSorter
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pandas as pd

from src.analysis import calculate
from src.forecast import VERSION, analyse, select, update_ledger
from src.powerbi import BASE, DEF, MODEL, PROJECT, REPORT, report, write
from src.publication import memo, readme
from src.source import check, collect, digest
from src.workbook import NS, populate


def validation(q, a, p):
    peak = q[["monthly_gap", "cumulative_gap", "ytd_gap"]].abs().max()
    flags = q.set_index("period")["flags"]
    rows = "\n".join(
        f"| {r.year} | {r.amount:,.2f} | {r.wits:,.5f} | {r.gap:+.5f} |"
        if pd.notna(r.gap)
        else f"| {r.year} | {r.amount:,.2f} | unavailable | |"
        for r in a.itertuples()
    )
    return f"""# Release checks through {p["period"]}

The {len(q)} monthly national observations are continuous from January 2018. The selected paired reports contain {q.terms.sum():,} partner rows and {q.positive.sum():,} positive monthly entries. These are displayed observations. Overlapping reports can include different numbers of zero-valued comparison rows.

| Full calendar year | TradeStat USD m | WITS USD m | TradeStat less WITS |
|---|---:|---:|---:|
{rows}

The 2024 difference remains unexplained. WITS uses the older product classification. Its source is UN Comtrade.

The largest absolute national less partner residual was {peak.monthly_gap:.2f}m monthly and {peak.cumulative_gap:.2f}m cumulatively. The largest cumulative less summed monthly difference was {peak.ytd_gap:.2f}m. See the [monthly checks](quality.csv). Known destinations covered {p["coverage"]:.4%} of national value. There were {p["unmatched"]} unmatched labels in the current comparison.

March 2024 had {q.loc[q.period == "2024-03", "positive"].iloc[0]} positive destinations and {flags["2024-03"]} discrepancies above USD 0.01m. April had {flags["2024-04"]} comparisons affected by March. Exclude the March split and its cumulative records. Keep the national total and April levels. Use December cumulative data for year-end rankings.

[Forecast errors](errors.csv) show signed errors, review flags and empirical coverage. [Method selection](selection.json) predates scoring in the build. [Release manifest](manifest.json) records the data vintage and request hashes.
"""


def validate(root):
    # Check cross-file references, geometry and cached financial arithmetic before promotion.
    r = root / "reports"
    ledger = json.loads((r / "ledger.json").read_text())
    manifest = json.loads((r / "manifest.json").read_text())
    read = (root / "README.md").read_text(encoding="utf8")
    for n, item in enumerate(ledger[-3:], 1):
        check(
            item["h"] == n
            and item["fingerprint"] == manifest["fingerprint"]
            and item["target"] in read
            and f"{item['point']:.2f}" in read,
            "Release mismatch",
        )
    check((r / "decision.pdf").read_bytes().startswith(b"%PDF-"), "Bad memo")
    with ZipFile(r / "scenario.xlsx") as z:
        main = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        value = lambda pos: main.findtext(f'.//{NS}c[@r="{pos}"]/{NS}v')
        check(
            value("C6") == manifest["cutoff"]
            and float(value("C8")) == 0.3
            and abs(float(value("F10")) - float(value("F6")) + float(value("F9"))) < 1e-6,
            "Workbook mismatch",
        )
    validate_powerbi(root / "powerbi")


def metadata(path, schema, version=None):
    # Check the generated format offline, including files missing from the directory.
    check(path.is_file(), f"Missing Power BI file: {path}")
    try:
        doc = json.loads(path.read_text(encoding="utf8"))
    except ValueError as exc:
        raise ValueError(f"Invalid Power BI JSON: {path}") from exc
    check(
        isinstance(doc, dict) and doc.get("$schema") == BASE + schema + "/schema.json",
        f"Invalid Power BI schema: {path}",
    )
    if version is not None:
        check(doc.get("version") == version, f"Unsupported Power BI version: {path}")
    return doc


def validate_dax(tables):
    """Check references in the generator's single-line DAX measures before publication."""
    columns = {name: set(re.findall(r"^\tcolumn '([^']+)'", text, re.M)) for name, text in tables.items()}
    names = {name.casefold() for name in columns}
    measures = {}
    for text in tables.values():
        for name, expression in re.findall(r"^\tmeasure '([^']+)' = (.+)$", text, re.M):
            check(name not in measures, f"Duplicate measure: {name}")
            measures[name] = expression

    # Ignore quoted string literals. Table references use 'Table'[Column], measures use [Name].
    tokens = re.compile(r"'([^']+)'(?:\[([^]]+)\])?|\[([^]]+)\]|(\w+)")
    graph = TopologicalSorter()
    for name, expression in measures.items():
        dependencies = set()
        code = re.sub(r'"(?:[^"]|"")*"', "", expression)
        for match in tokens.finditer(code):
            table, column, measure, word = match.groups()
            if table:
                check(table in columns, f"{name}: unknown table {table}")
                check(not column or column in columns[table], f"{name}: unknown column {table}[{column}]")
            elif measure:
                check(measure in measures, f"{name}: unknown measure [{measure}]")
                dependencies.add(measure)
            else:
                check(
                    word.casefold() not in names and not code.startswith("[", match.end()),
                    f"{name}: unquoted DAX table {word}",
                )
        graph.add(name, *dependencies)
    graph.prepare()


def validate_powerbi(bi):
    project = metadata(bi / f"{PROJECT}.pbip", "pbip/pbipProperties/1.0.0", "1.0")
    check(project.get("artifacts") == [{"report": {"path": REPORT}}], "Invalid PBIP report path")
    link = metadata(bi / REPORT / "definition.pbir", "item/report/definitionProperties/2.0.0", "4.0")
    check(link.get("datasetReference") == {"byPath": {"path": "../" + MODEL}}, "Invalid PBIR model path")
    metadata(bi / MODEL / "definition.pbism", "item/semanticModel/definitionProperties/1.0.0", "4.0")
    model = bi / MODEL / "definition"
    check((model / "database.tmdl").is_file() and (model / "model.tmdl").is_file(), "Missing TMDL definition")
    names = re.findall(r"^ref table '([^']+)'$", (model / "model.tmdl").read_text(encoding="utf8"), re.M)
    tables = {f.stem: f.read_text(encoding="utf8") for f in (model / "tables").glob("*.tmdl")}
    check(names and set(names) == tables.keys() and len(names) == len(tables), "Invalid TMDL table references")

    validate_dax(tables)
    definition = bi / REPORT / "definition"
    version = metadata(definition / "version.json", DEF + "versionMetadata/1.0.0", "2.0.0")
    check(set(version) == {"$schema", "version"}, "Unexpected fields in version.json")
    report_doc = metadata(definition / "report.json", DEF + "report/2.1.0")
    theme = report_doc.get("themeCollection", {}).get("customTheme", {})
    package = "RegisteredResources"
    check(theme.get("type") == package and theme.get("name") == "Trade.json", "Invalid report theme")
    item = {"name": theme["name"], "path": theme["name"], "type": "CustomTheme"}
    check(
        any(
            p.get("name") == p.get("type") == package and item in p.get("items", [])
            for p in report_doc.get("resourcePackages", [])
        ),
        "Missing theme registration",
    )
    resource = bi / REPORT / "StaticResources" / package / theme["name"]
    check(
        resource.is_file() and json.loads(resource.read_text(encoding="utf8")).get("name"),
        "Missing report theme",
    )

    pages = definition / "pages"
    index = metadata(pages / "pages.json", DEF + "pagesMetadata/1.0.0")
    order = index.get("pageOrder", [])
    check(
        len(order) == 4
        and set(order) == {p.name for p in pages.iterdir() if p.is_dir()}
        and len(set(order)) == 4
        and index.get("activePageName") in order,
        "Invalid page index",
    )
    for page in order:
        info = metadata(pages / page / "page.json", DEF + "page/2.0.0")
        check(
            info.get("name") == page and info.get("displayName") and info.get("displayOption") == "FitToPage",
            f"Invalid page metadata: {page}",
        )
        boxes = []
        types = []
        for folder in (pages / page / "visuals").iterdir():
            if not folder.is_dir():
                continue
            doc = metadata(folder / "visual.json", DEF + "visualContainer/2.1.0")
            check(doc.get("name") == folder.name, f"Invalid visual identity: {folder.name}")
            b = doc["position"]
            x, y = b["x"], b["y"]
            w, h = x + b["width"], y + b["height"]
            check(0 <= x < w <= info["width"] and 0 <= y < h <= info["height"], "Bounds")
            check(all(x >= c or y >= d or w <= a or h <= b0 for a, b0, c, d in boxes), "Overlap")
            boxes.append((x, y, w, h))
            types.append(doc["visual"]["visualType"])
            for group in doc["visual"].get("query", {}).get("queryState", {}).values():
                for proj in group["projections"]:
                    table, key = proj["queryRef"].split(".")
                    kind, field = next(iter(proj["field"].items()))
                    check(
                        kind in ("Column", "Measure")
                        and field["Expression"]["SourceRef"]["Entity"] == table
                        and field["Property"] == key
                        and f"\t{kind.lower()} '{key}'" in tables.get(table, ""),
                        f"Unresolved field: {table}.{key}",
                    )
        check({"pageNavigator", "actionButton", "slicer", "card"} <= set(types), "Missing controls")


def build(data, root=Path("."), rebuild=False):
    series, q, a, summary, panels = calculate(data)
    reports = root / "reports"

    def previous(key, default):
        path = reports / (key + ".json")
        return json.loads(path.read_text()) if path.exists() else default

    old = previous("ledger", [])
    last = previous("manifest", {})
    check(not last or (old and last["cutoff"] <= series.index[-1]), "Missing ledger or regressing cutoff")
    # A new annual cross-check may lag. Never lose a verified reference already used.
    references = {x["request"][5:] for x in last.get("requests", []) if x["request"].startswith("wits-")}
    check(references <= set(data["wits"]), "Previously verified WITS reference unavailable")
    lock = previous("selection", None)
    check(lock or not last, "Missing forecast selection")
    if not lock:
        lock = select(series)
    check(lock["version"] == VERSION, "Review method version")
    fp = digest([data["records"], data["wits"], lock])
    unchanged = fp == last.get("fingerprint")
    if unchanged and not rebuild:
        validate(root)
        return "No update"
    issued = last["issue"] if unchanged else datetime.now(timezone.utc).isoformat(timespec="seconds")
    with tempfile.TemporaryDirectory(dir=root) as work:
        stage = Path(work)
        r = stage / "reports"
        write(r / "selection.json", lock)
        scores, errors, forecasts = analyse(series, lock, issued)
        ledger = update_ledger(old, series, forecasts, issued, fp)
        write(r / "ledger.json", ledger)
        manifest = (
            last
            if unchanged
            else dict(
                cutoff=series.index[-1],
                issue=issued,
                fingerprint=fp,
                release=data["release"],
                version=VERSION,
                units="USD millions",
                basis="calendar monthly and cumulative",
                reporter="India",
                codes=["300220 through 2022-03", "300241 from 2022-04"],
                requests=data["manifest"],
            )
        )
        write(r / "manifest.json", manifest)
        for name, rows in [("quality", q), ("scores", scores), ("errors", errors), ("concentration", summary)]:
            pd.DataFrame(rows).to_csv(
                r / (name + ".csv"), index=False, float_format="%.8f", lineterminator="\n"
            )
        x = panels[0]
        gap = a.loc[a.year == "2024", "gap"].item()
        (r / "validation.md").write_text(validation(q, a, x), encoding="utf8")
        populate(reports / "scenario.xlsx", r / "scenario.xlsx", panels)
        report(stage / "powerbi", panels, series, q, a, scores, errors, forecasts, ledger, manifest["release"])
        memo(r / "decision.pdf", x, forecasts, issued, gap)
        (stage / "README.md").write_text(
            readme(
                x,
                panels,
                forecasts,
                scores,
                issued,
                gap,
                manifest["release"],
                max(x["read"] for x in manifest["requests"]),
            ),
            encoding="utf8",
        )
        validate(stage)
        # No writes outside the generated paths. Keep a rollback copy until all files land.
        before = {}
        try:
            for path in sorted(stage.rglob("*")):
                if path.is_file():
                    dest = root / path.relative_to(stage)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    before[dest] = dest.read_bytes() if dest.exists() else None
                    path.replace(dest)
        except Exception:
            for path, content in before.items():
                if content is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(content)
            raise
    return "Rebuilt" if unchanged else "Successful refresh"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument("--refresh", action="store_true", help="Recheck all source observations")
    options.add_argument("--resume", action="store_true", help="Use verified cache within the current release")
    options.add_argument("--saved", type=Path, help="Directory containing official HTML reports")
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    try:
        data = collect(args.saved, args.refresh)
        print(build(data, rebuild=args.rebuild), max(data["records"]), len(data["records"]), "months")
    except ConnectionError as exc:
        raise SystemExit("Source unavailable. " + str(exc)) from None
    except ValueError as exc:
        raise SystemExit("Rejected data. " + str(exc)) from None
