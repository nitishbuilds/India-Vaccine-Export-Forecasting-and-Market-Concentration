"""Generate portable Power BI Project files from derived review tables."""

import json
import math
from datetime import date
from hashlib import sha256

BASE = "https://developer.microsoft.com/json-schemas/fabric/"
DEF = "item/report/definition/"
BLUE, INK, SLATE, RUST, PAPER, RULE = "#24539B", "#20242B", "#586574", "#B34B25", "#FCFBF7", "#DADDE1"
FMT = "#,0.00"
PCT = "0.00%"
PROJECT = "VaccineExports"
REPORT = PROJECT + ".Report"
MODEL = PROJECT + ".SemanticModel"


def write(path, doc, schema=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    if schema:
        doc = {"$schema": BASE + schema + "/schema.json", **doc}
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


def identifier(key):
    return sha256(key.encode()).hexdigest()[:20]


def literal(value):
    if isinstance(value, str):
        value = "'" + value.replace("'", "''") + "'"
    elif isinstance(value, bool):
        value = str(value).lower()
    else:
        value = str(value) + "D"
    return {"expr": {"Literal": {"Value": value}}}


def obj(**kwargs):
    return [
        dict(
            properties={
                k: ({"solid": {"color": literal(v)}} if k in ("fontColor", "color") else literal(v))
                for k, v in kwargs.items()
            }
        )
    ]


def control_text(**properties):
    # Desktop reads button and navigator labels from the default state.
    state = {"selector": {"id": "default"}, **obj(**properties)[0]}
    # An action button also needs its visibility switch outside the state.
    return [*obj(show=properties["show"]), state] if "show" in properties else [state]


def mvalue(x):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "null"
    if isinstance(x, date):
        return f"#date({x.year}, {x.month}, {x.day})"
    if isinstance(x, str):
        return '"' + x.replace('"', '""') + '"'
    return str(round(float(x), 10))


class Model:
    def __init__(self, folder):
        self.folder = folder / "definition"
        (self.folder / "tables").mkdir(parents=True, exist_ok=True)
        self.fields = {}
        self.tables = []
        write(
            folder / "definition.pbism",
            dict(version="4.0", settings={}),
            "item/semanticModel/definitionProperties/1.0.0",
        )
        (self.folder / "database.tmdl").write_text("database\n\tcompatibilityLevel: 1601\n")

    def table(self, name, columns, rows, measures=(), *, formats=None):
        # Disconnected grains prevent a destination filter changing a national metric.
        self.tables.append(name)
        body = [f"table '{name}'"]
        cols = columns.split()
        for key, dax, fmt, note in measures:
            self.fields[key] = name, "Measure"
            body.extend(["", "\t/// " + note, f"\tmeasure '{key}' = {dax}"])
            if fmt:
                body.append("\t\tformatString: " + fmt)
        types = []
        for j, col in enumerate(cols):
            self.fields[name + "." + col] = name, "Column"
            if any(isinstance(r[j], date) for r in rows):
                m_type, model_type = "date", "dateTime"
            elif any(isinstance(r[j], (int, float)) for r in rows):
                m_type, model_type = "nullable number", "double"
            else:
                m_type, model_type = "text", "string"
            types.append(col + " = " + m_type)
            body.extend(
                [
                    "",
                    f"\tcolumn '{col}'",
                    "\t\tdataType: " + model_type,
                    "\t\tsummarizeBy: none",
                    "\t\tsourceColumn: " + col,
                ]
            )
            if formats and col in formats:
                body.append("\t\tformatString: " + formats[col])
        records = ",\n".join("\t\t\t\t\t{" + ", ".join(map(mvalue, r)) + "}" for r in rows)
        body.extend(
            [
                "",
                f"\tpartition '{name}' = m",
                "\t\tmode: import",
                "\t\tsource =",
                "\t\t\t\t#table(type table [" + ", ".join(types) + "], {",
                records,
                "\t\t\t\t})",
            ]
        )
        (self.folder / "tables" / f"{name}.tmdl").write_text("\n".join(body) + "\n", encoding="utf8")

    def finish(self):
        refs = "".join(f"ref table '{x}'\n" for x in self.tables)
        (self.folder / "model.tmdl").write_text(
            "model Model\n\tculture: en-US\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n"
            "\tsourceQueryCulture: en-US\n\tdataAccessOptions\n\t\tlegacyRedirects\n"
            "\t\treturnErrorValuesAsNull\n\n" + refs
        )

    def project(self, key):
        table, kind = self.fields[key]
        col = key.split(".")[-1]
        field = {kind: {"Expression": {"SourceRef": {"Entity": table}}, "Property": col}}
        return dict(field=field, queryRef=table + "." + col, nativeQueryRef=col)


def measure(name, expr, fmt=FMT, note=None):
    return name, expr, fmt, note or name + " for the selected review window."


def semantic(m, p, s, q, a, scores, errors, forecasts, ledger):
    m.table(
        "Review",
        "Ending Total Prior Net Five Concentration Leader",
        [[x["period"], x["amount"], x["base"], x["delta"], x["top5"], x["hhi"], x["default"]] for x in p],
        [
            measure(
                "Window end",
                "IF(ISFILTERED('Review'[Ending]), SELECTEDVALUE('Review'[Ending]), MAX('Review'[Ending]))",
                None,
                "With cleared slicers the latest comparable period is active.",
            ),
            *[
                measure(
                    key,
                    f"VAR w = [Window end] RETURN CALCULATE(MAX('Review'[{col}]), 'Review'[Ending] = w)",
                    fmt,
                )
                for key, col, fmt in [
                    ("Exports", "Total", FMT),
                    ("Prior year", "Prior", FMT),
                    ("Net change", "Net", FMT),
                    ("Top five", "Five", PCT),
                    ("HHI", "Concentration", FMT),
                    ("Leader name", "Leader", None),
                ]
            ],
        ],
    )
    m.table(
        "Bridge",
        "Ending Market Change",
        [
            [x["period"], k, v]
            for x in p
            for k, v in x["drivers"].items()
            if k not in ("Rounding", "Other matched", "Unmatched", "UNSPECIFIED")
        ],
        [
            measure(
                "Contribution",
                "VAR w = [Window end] RETURN CALCULATE(SUM('Bridge'[Change]), 'Bridge'[Ending] = w)",
            )
        ],
    )
    m.table(
        "Trend",
        "Month Ending Growth",
        [[d, x["period"], v] for x in p for d, v in s.pct_change(12).loc[: x["period"]].tail(12).items()],
        [
            measure(
                "Monthly YoY",
                "VAR w = [Window end] RETURN CALCULATE(MAX('Trend'[Growth]), 'Trend'[Ending] = w)",
                PCT,
            )
        ],
    )
    m.table(
        "Choice",
        "Destination",
        [[n] for n in sorted(set().union(*(x["markets"] for x in p)))],
        [
            measure(
                "Focus",
                "IF(ISFILTERED('Choice'[Destination]), SELECTEDVALUE('Choice'[Destination]), [Leader name])",
                None,
                "The leading destination is the default. Multiple choices give a blank.",
            )
        ],
    )
    m.table(
        "Shock",
        "Reduction",
        [[v / 100] for v in range(0, 101, 5)],
        [
            measure(
                "Rate",
                "IF(ISFILTERED('Shock'[Reduction]), SELECTEDVALUE('Shock'[Reduction]), 0.30)",
                PCT,
                "The default reduction is 30 percent.",
            )
        ],
        formats={"Reduction": "0%"},
    )
    m.table(
        "Markets",
        "Ending Destination Fraction",
        [[x["period"], k, v] for x in p for k, v in x["markets"].items()],
        [
            measure(
                "Share",
                "VAR w = [Window end] RETURN CALCULATE(MAX('Markets'[Fraction]), 'Markets'[Ending] = w)",
                PCT,
            ),
            measure(
                "Selected share",
                "VAR dest = [Focus] RETURN CALCULATE([Share], REMOVEFILTERS('Markets'[Destination]), 'Markets'[Destination] = dest)",
                PCT,
                "Ranking selections never change the national denominator.",
            ),
            measure(
                "Exposure",
                "IF(NOT ISBLANK([Selected share]) && NOT ISBLANK([Rate]), ROUND([Exports]*[Selected share], 2)*[Rate])",
            ),
            measure("Scenario total", "IF(NOT ISBLANK([Exposure]), [Exports]-[Exposure])"),
        ],
    )
    m.table(
        "CaseList",
        "CaseName",
        [["Published"], ["Scenario"]],
        [
            measure(
                "National value",
                """SWITCH(SELECTEDVALUE('CaseList'[CaseName]), "Published", [Exports], "Scenario", [Scenario total])""",
            )
        ],
    )
    m.table(
        "Steps",
        "Horizon Method PointValue LowerBound UpperBound Wape LastError AnnualError HitRate",
        [
            [
                str(f["h"]),
                f["method"],
                f["point"],
                f["low"],
                f["high"],
                *[
                    next(x["wape"] / 100 for x in scores if x["h"] == f["h"] and x["method"] == name)
                    for name in [f["method"], "Last", "Year ago"]
                ],
                f["coverage"],
            ]
            for f in forecasts
        ],
        [
            measure(
                "Active step",
                """IF(ISFILTERED('Steps'[Horizon]), SELECTEDVALUE('Steps'[Horizon]), "3")""",
                None,
                "Cards and errors default to step three.",
            ),
            *[
                measure(
                    key,
                    f"VAR h = [Active step] RETURN CALCULATE(MAX('Steps'[{col}]), 'Steps'[Horizon] = h)",
                    fmt,
                )
                for key, col, fmt in [
                    ("Estimate", "PointValue", FMT),
                    ("Range low", "LowerBound", FMT),
                    ("Range high", "UpperBound", FMT),
                    ("Chosen WAPE", "Wape", PCT),
                    ("Last WAPE", "LastError", PCT),
                    ("Year ago WAPE", "AnnualError", PCT),
                    ("Band coverage", "HitRate", PCT),
                ]
            ],
        ],
    )
    # Show the last observed point as the join between actual and estimate series.
    base = s.iloc[-1]
    series = [[d, 100 * v / base, None, None, None] for d, v in s.tail(9).items()]
    series[-1][2] = 100.0
    series.extend(
        [[f["target"], None, *[100 * f[k] / base for k in ["point", "low", "high"]]] for f in forecasts]
    )
    m.table(
        "Outlook",
        "Month Observed Projected P10 P90",
        series,
        [
            measure(k, f"MAX('Outlook'[{col}])", FMT, "Index where the last actual month is 100.")
            for k, col in [
                ("Actual", "Observed"),
                ("Estimate index", "Projected"),
                ("Lower", "P10"),
                ("Upper", "P90"),
            ]
        ],
    )
    m.table(
        "History",
        "Target Step Difference",
        [[e["target"], str(e["h"]), e["error"]] for e in errors],
        [
            measure(
                "Signed error",
                "VAR h = [Active step] RETURN CALCULATE(MAX('History'[Difference]),'History'[Step]=h)",
                FMT,
                "Actual less the selected estimate in USD millions.",
            )
        ],
    )
    m.table(
        "Checks",
        "Month YearKey FlagCount Residual Gap CountPositive",
        [
            [date.fromisoformat(r.period + "-01"), r.period[:4], r.flags, r.monthly_gap, r.ytd_gap, r.positive]
            for r in q.itertuples()
        ],
        [
            measure("Flags", "SUM('Checks'[FlagCount])", "0", "Includes April comparisons that use March."),
            measure("Peak residual", "MAXX('Checks', ABS('Checks'[Residual]))"),
            measure("Month gap", "MAX('Checks'[Residual])"),
            measure("Cumulative gap", "MAX('Checks'[Gap])"),
            measure("Flagged months", "SUMX('Checks', IF('Checks'[FlagCount] > 0, 1, 0))", "0"),
        ],
        formats={"Month": "yyyy-MM"},
    )
    m.table(
        "Sources",
        "YearKey Gap",
        [[r.year, r.gap] for r in a.itertuples()],
        [
            measure(
                "Source difference",
                "CALCULATE(MAX('Sources'[Gap]), KEEPFILTERS(TREATAS(VALUES('Checks'[YearKey]), 'Sources'[YearKey])))",
                "0.00000",
                "Intersect the selected years with the axis year for each TradeStat less WITS gap.",
            )
        ],
    )
    real = [r for r in ledger if r["timing"] == "Forward forecast" and "error" in r]
    if real:
        m.table(
            "Live",
            "Step AbsoluteError",
            [[str(r["h"]), abs(r["error"])] for r in real],
            [
                measure(
                    "Live MAE",
                    "VAR h = [Active step] RETURN CALCULATE(AVERAGE('Live'[AbsoluteError]),'Live'[Step]=h)",
                )
            ],
        )
    m.finish()


class Page:
    def __init__(self, model, root, title):
        self.model = model
        self.name = identifier(title)
        self.folder = root / "pages" / self.name
        self.count = 0
        write(
            self.folder / "page.json",
            dict(
                name=self.name,
                displayName=title,
                width=1360,
                height=790,
                displayOption="FitToPage",
                objects={"background": obj(color=PAPER, transparency=0)},
            ),
            DEF + "page/2.0.0",
        )
        self.add(
            "pageNavigator", "", (24, 10, 1130, 48), objects={"text": control_text(fontSize=12, fontColor=INK)}
        )
        self.add(
            "actionButton",
            "",
            (1170, 10, 166, 48),
            objects={"text": control_text(show=True, text="Clear slicers", fontSize=12)},
            link=obj(show=True, type="ClearAllSlicers"),
        )

    def add(self, kind, title, box, roles=None, objects=None, link=None, sort=None):
        self.count += 1
        name = identifier(self.name + str(self.count))
        containers = {"background": obj(show=False), "border": obj(show=False)}
        if title:
            containers["title"] = obj(show=True, text=title, fontSize=12, fontColor=INK, alignment="left")
        if link:
            containers["visualLink"] = link
        visual = dict(visualType=kind, visualContainerObjects=containers, objects=objects or {})
        if roles:
            state = {
                k: dict(projections=[self.model.project(key) for key in fields]) for k, fields in roles.items()
            }
            visual["query"] = dict(queryState=state)
            if sort:
                visual["query"]["sortDefinition"] = dict(
                    sort=[dict(field=self.model.project(sort[0])["field"], direction=sort[1])]
                )
        x, y, w, h = box
        position = dict(x=x, y=y, width=w, height=h, z=self.count, tabOrder=self.count)
        write(
            self.folder / "visuals" / name / "visual.json",
            dict(name=name, position=position, visual=visual),
            DEF + "visualContainer/2.1.0",
        )

    def header(self, summary, slicers):
        width = 1312 - 208 * len(slicers)
        self.add(
            "textbox",
            "",
            (24, 72, width, 82),
            objects={
                "general": [
                    {
                        "properties": {
                            "paragraphs": [
                                {
                                    "textRuns": [
                                        {
                                            "value": text,
                                            "textStyle": {
                                                "fontSize": size,
                                                "color": color,
                                                "fontFamily": "Segoe UI",
                                            },
                                        }
                                    ]
                                }
                                for text, size, color in [
                                    (summary[0], "16pt", BLUE),
                                    (summary[1], "11pt", SLATE),
                                ]
                            ]
                        }
                    }
                ]
            },
        )
        for i, (title, key) in enumerate(slicers):
            self.add(
                "slicer",
                title,
                (36 + width + i * 208, 72, 196, 82),
                {"Values": [key]},
                {
                    "data": obj(mode="Dropdown"),
                    "selection": obj(
                        singleSelect=False, selectAllCheckboxEnabled=False, strictSingleSelect=False
                    ),
                },
            )

    def cards(self, fields, y=168):
        step = 1320 // len(fields)
        for i, (title, key) in enumerate(fields):
            self.add(
                "card",
                title,
                (24 + i * step, y, step - 12, 102),
                {"Values": [key]},
                {
                    "labels": obj(labelDisplayUnits=1, fontSize=23, color=BLUE),
                    "categoryLabels": obj(show=False),
                },
            )

    def chart(self, side, kind, title, axis, values, sort=None, short=False, tools=None, continuous=False):
        roles = {"Category": [axis], "Y": values}
        if tools:
            roles["Tooltips"] = tools
        props = {
            "legend": obj(show=len(values) > 1, position="Top"),
            "categoryAxis": obj(show=True, fontSize=10),
            "valueAxis": obj(show=True, labelDisplayUnits=1, fontSize=10),
        }
        if continuous:
            props["categoryAxis"] = obj(show=True, fontSize=10, axisType="Scalar")
        if kind == "lineChart":
            props["lineStyles"] = obj(showMarker=not continuous, strokeWidth=2)
            if len(values) > 1:
                props["lineStyles"] += [
                    dict(
                        selector={"metadata": self.model.project(key)["queryRef"]},
                        **obj(lineStyle="dashed" if j == 1 else "dotted", showMarker=not continuous)[0],
                    )
                    for j, key in enumerate(values[1:], 1)
                ]
        self.add(
            kind,
            title,
            (24 + side * 664, 290, 648, 360 if short else 470),
            roles,
            props,
            sort=sort or (axis, "Ascending"),
        )


def report_metadata(folder):
    root = folder / REPORT / "definition"
    write(
        folder / (PROJECT + ".pbip"),
        dict(version="1.0", artifacts=[{"report": {"path": REPORT}}], settings={"enableAutoRecovery": True}),
        "pbip/pbipProperties/1.0.0",
    )
    write(
        root.parent / "definition.pbir",
        dict(version="4.0", datasetReference={"byPath": {"path": "../" + MODEL}}),
        "item/report/definitionProperties/2.0.0",
    )
    # PBIR stores the report format version separately from the project link version.
    write(root / "version.json", {"version": "2.0.0"}, DEF + "versionMetadata/1.0.0")
    theme = "Trade.json"
    write(
        root.parent / "StaticResources" / "RegisteredResources" / theme,
        dict(
            name="Trade",
            background=PAPER,
            foreground=INK,
            tableAccent=BLUE,
            dataColors=[BLUE, RUST, SLATE, INK, RULE],
            good=BLUE,
            bad=RUST,
            neutral=SLATE,
        ),
    )
    resource = dict(name=theme, path=theme, type="CustomTheme")
    write(
        root / "report.json",
        dict(
            themeCollection=dict(
                customTheme=dict(name=theme, type="RegisteredResources", reportVersionAtImport="5.55")
            ),
            resourcePackages=[dict(name="RegisteredResources", type="RegisteredResources", items=[resource])],
        ),
        DEF + "report/2.1.0",
    )
    return root


def report(folder, p, s, q, a, scores, errors, forecasts, ledger, release):
    model = Model(folder / MODEL)
    semantic(model, p, s, q, a, scores, errors, forecasts, ledger)
    root = report_metadata(folder)
    pages = [
        Page(model, root, title)
        for title in [
            "01  Export overview",
            "02  Destination exposure",
            "03  Forecast performance",
            "04  Data quality and exceptions",
        ]
    ]
    write(
        root / "pages" / "pages.json",
        dict(pageOrder=[x.name for x in pages], activePageName=pages[0].name),
        DEF + "pagesMetadata/1.0.0",
    )
    overview, exposure, outlook, quality = pages
    x = p[0]
    periods = [("Period ending", "Review.Ending")]
    overview.header(
        [
            f"Through {x['period']}  |  Exports {'fell' if x['growth'] < 0 else 'rose'} {abs(x['growth']):.2%} year over year",
            "India   /   Human vaccines   •   January through selection vs prior year. December covers the full year.",
        ],
        periods,
    )
    overview.cards(
        [
            ("Exports  /  USD m", "Exports"),
            ("Prior year  /  USD m", "Prior year"),
            ("Change  /  USD m", "Net change"),
            ("Top five share", "Top five"),
        ]
    )
    overview.chart(0, "lineChart", "Monthly export growth vs a year earlier", "Trend.Month", ["Monthly YoY"])
    overview.chart(
        1,
        "barChart",
        "Largest offsets and declines  /  USD m",
        "Bridge.Market",
        ["Contribution"],
        ("Contribution", "Descending"),
    )
    exposure.header(
        [
            f"Default   /   {x['default']} at 30% cuts exports by {x['value'] * 0.3:.2f}m",
            "Each window covers its top ten. Unlisted combinations return blank.",
        ],
        periods + [("Destination", "Choice.Destination"), ("Reduction", "Shock.Reduction")],
    )
    exposure.cards(
        [
            ("Market share", "Selected share"),
            ("Top five share", "Top five"),
            ("HHI  /  10,000", "HHI"),
            ("Exposure  /  USD m", "Exposure"),
            ("Scenario  /  USD m", "Scenario total"),
        ]
    )
    exposure.chart(
        0,
        "barChart",
        "Top destinations  /  share of national value",
        "Markets.Destination",
        ["Share"],
        ("Share", "Descending"),
    )
    exposure.chart(
        1,
        "clusteredColumnChart",
        "Holding other markets fixed  /  USD m",
        "CaseList.CaseName",
        ["National value"],
    )
    last = forecasts[-1]
    coverage = "    ".join(f"{f['h']} ({f['coverage']:.2%})" for f in forecasts)
    outlook.header(
        [
            f"Coverage by step    {coverage}  |  "
            + (
                "All targets elapsed at issue"
                if last["timing"] == "Elapsed estimate"
                else "Use a broad range for planning"
            ),
            f"Last actual {s.index[-1]}   /   Issued {ledger[-1]['issue'][:10]}   /   Steps 1 to 3  •  "
            + "   ".join(f["target"] for f in forecasts),
        ],
        [("Step (default 3)", "Steps.Horizon")],
    )
    outlook.cards(
        [
            ("Estimate  /  USD m", "Estimate"),
            ("Low  /  USD m", "Range low"),
            ("High  /  USD m", "Range high"),
            ("Observed coverage", "Band coverage"),
        ]
    )
    outlook.chart(
        0,
        "lineChart",
        "Actual and planning bounds  /  last actual = 100",
        "Outlook.Month",
        ["Actual", "Estimate index", "Lower", "Upper"],
        short=True,
    )
    outlook.chart(
        1,
        "clusteredColumnChart",
        "Retrospective error  /  actual less estimate, USD m",
        "History.Target",
        ["Signed error"],
        short=True,
    )
    rates = [
        ("Chosen WAPE", "Chosen WAPE"),
        ("Last value WAPE", "Last WAPE"),
        ("Year ago WAPE", "Year ago WAPE"),
    ]
    if "Live MAE" in model.fields:
        rates.append(("Forward MAE  /  USD m", "Live MAE"))
    outlook.cards(rates, 666)
    quality.header(
        [
            "March 2024   /   Exclude the partner split. Keep the national total.",
            f"April comparisons inherit the March defect. April levels remain usable.   •   TradeStat updated {release}",
        ],
        [("Calendar year", "Checks.YearKey")],
    )
    quality.cards(
        [
            ("Flagged months", "Flagged months"),
            ("Partner checks flagged", "Flags"),
            ("Peak absolute gap  /  USD m", "Peak residual"),
        ]
    )
    quality.chart(
        0,
        "lineChart",
        "National less partner sum and YTD check  /  USD m",
        "Checks.Month",
        ["Month gap", "Cumulative gap"],
        tools=["Flags"],
        continuous=True,
    )
    quality.chart(
        1,
        "clusteredColumnChart",
        "TradeStat less WITS  /  full years, USD m",
        "Sources.YearKey",
        ["Source difference"],
    )
