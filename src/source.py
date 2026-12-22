"""Read only the public export form and the annual World row."""

import json
import re
import time
from calendar import month_abbr
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

import pandas as pd
import requests
from bs4 import BeautifulSoup

TRADE = "https://tradestat.commerce.gov.in/meidb/commodity_wise_all_countries_export"
WITS = "https://wits.worldbank.org/trade/comtrade/en/country/IND/year/{}/tradeflow/Exports/partner/ALL/product/300220"
START = pd.Period("2018-01", "M")
CACHE = Path(".cache")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def hs(date):
    return "300220" if str(date) < "2022-04" else "300241"


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def clean(node):
    return " ".join(node.get_text(" ", strip=True).split())


def latest(soup):
    # Reject form changes before sending any request parameters.
    form = soup.select_one('form[method="POST" i]')
    check(
        form and form.get("action") == TRADE and "Export :: Commodity wise all Countries" in clean(soup),
        "Unexpected TradeStat form",
    )
    for field in ["HSCODE", "Month", "Year", "ReportVal", "ReportYear"]:
        check(form.select_one("[name=cwacex" + field + "]"), "Form field changed")
    for field, key, label in [("ReportVal", 1, "US $ Million"), ("ReportYear", 2, "Calendar Year")]:
        opt = form.select_one(f'[name=cwacex{field}] option[value="{key}"]')
        check(opt and clean(opt) == label, "Form units or year type changed")
    found = re.search(r"Data available:.*? to (\w{3} \d{4}).*?Data last updated on: ([\d/]+)", clean(soup))
    check(found, "Missing data cutoff")
    return pd.Period(found[1], "M"), found[2]


def number(x):
    if x in ("-", "", "NA", "...", "*"):
        return "suppressed" if x in ("*", "...") else "unavailable"
    check(re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)\.\d{2}", x), "Unexpected numeric precision")
    return float(x.replace(",", ""))


def read_report(html, date):
    soup = BeautifulSoup(html, "html.parser")
    text = clean(soup)
    code = hs(date)
    check(
        re.search(r"Commodity: " + code + r"\s*\*?VACCINES FOR HUMAN MEDICINE\b", text)
        and "Values in US $ Million" in text
        and "Export :: Commodity wise all Countries" in text,
        f"Wrong report for {date}",
    )
    check(
        soup.select_one('[name=cwacexReportYear] option[selected][value="2"]') and "Calendar Year" in text,
        "Calendar basis required",
    )
    table = soup.select_one("table#example1")
    check(table and table.tbody and table.tfoot, "Incomplete report")
    head = [clean(x) for x in table.select("thead th")]
    check(len(head) == 8 and head[1] == "Country" and head[4] == head[7] == "%Growth", "Unexpected columns")
    rows = [[clean(x) for x in r.select("td")] for r in table.select("tbody > tr")]
    foot = [clean(x) for x in table.select("tfoot td")]
    check(
        rows and len(foot) == 8 and foot[1] == "Total" and all(len(r) == 8 and r[1] for r in rows),
        "Missing values or footer",
    )
    check(len(set(r[1] for r in rows)) == len(rows), "Duplicate destination")
    records = {}
    for col, period in [(2, date - 12), (3, date)]:
        # Do not carry the other code across the classification boundary.
        month = month_abbr[period.month]
        header = re.fullmatch(rf"{month}-{period.year}\s*\(([RF])\)", head[col])
        check(
            header and re.fullmatch(rf"Jan-{month}{period.year}\s*\({header[1]}\)", head[col + 3]),
            "Wrong paired date",
        )
        if period < START or hs(period) != code:
            continue
        total = [number(foot[i]) for i in (col, col + 3)]
        check(all(isinstance(x, float) for x in total) and total[0] > 0, "Missing national observation")
        records[str(period)] = dict(
            code=code,
            status=header[1],
            total=total,
            partners={r[1]: [number(r[col]), number(r[col + 3])] for r in rows},
        )
    return records


def world(html, year):
    soup = BeautifulSoup(html, "html.parser")
    rows = [[clean(c) for c in r.select("td, th")] for r in soup.select("tr")]
    match = [
        r
        for r in rows
        if len(r) >= 7
        and r[5] == "World"
        and r[:5] == ["India", "Export", "300220", "Vaccines for human medicine", str(year)]
    ]
    check(any(len(r) > 6 and "1000USD" in r[6] for r in rows) and len(match) == 1, "Missing WITS World row")
    value = number(match[0][6])
    check(isinstance(value, float), "WITS total unavailable")
    return value


def fetch(date=None, year=None):
    for attempt in range(3):
        try:
            time.sleep((1.5, 4, 10)[attempt])
            with requests.Session() as session:
                r = session.get(TRADE if year is None else WITS.format(year), timeout=45)
                r.raise_for_status()
                if year is not None:
                    return world(r.content, year)
                soup = BeautifulSoup(r.content, "html.parser")
                cutoff = latest(soup)
                if date is None:
                    return cutoff
                token = soup.select_one("input[name=_token]")
                check(token, "Form token missing")
                data = dict(
                    _token=token["value"],
                    cwacexHSCODE=hs(date),
                    cwacexYear=date.year,
                    cwacexMonth=date.month,
                    cwacexReportVal=1,
                    cwacexReportYear=2,
                )
                r = session.post(TRADE, data=data, headers={"Referer": TRADE}, timeout=45)
                r.raise_for_status()
                return read_report(r.content, date)
        except requests.RequestException as exc:
            if attempt == 2:
                raise ConnectionError(f"Source unavailable for {date or year or 'cutoff'}") from exc


def combine(records, group):
    for date, obs in group.items():
        if date in records:
            prior = records[date]
            # Comparison tables can contain extra displayed zeros for other years.
            check(
                prior["total"] == obs["total"] and prior["status"] == obs["status"],
                "Conflicting totals or status " + date,
            )
            for key in prior["partners"].keys() | obs["partners"].keys():
                check(
                    prior["partners"].get(key, [0, 0]) == obs["partners"].get(key, [0, 0]),
                    "Conflicting split " + date,
                )
        else:
            records[date] = obs


def collect(saved=None, fresh=False):
    # Only parsed observations are cached. Keep previous versions by content hash.
    CACHE.mkdir(exist_ok=True)
    if saved:
        paths = sorted(Path(saved).glob("????-??.html"), reverse=True)
        check(paths, "No saved reports")
        end, release = latest(BeautifulSoup(paths[0].read_bytes(), "html.parser"))
        order = [pd.Period(p.stem, "M") for p in paths]
    else:
        end, release = fetch()
        order = [pd.Period(d, "M") for d in ["2018-01", "2022-03", "2022-04", "2024-03", "2024-04"]] + [end]
    check(end < pd.Period(datetime.now(timezone.utc).strftime("%Y-%m"), "M"), "Partial calendar month")
    folder = CACHE / release.replace("/", "-")
    folder.mkdir(exist_ok=True)
    records, refs, manifest = {}, {}, []

    def get(key, loader):
        file = folder / (key + ".json")
        if not saved and not fresh and file.exists():
            item = json.loads(file.read_text())
        else:
            value = loader()
            item = {
                "data": value,
                "hash": digest(value),
                "retrieved": datetime.now(timezone.utc).date().isoformat(),
            }
            (CACHE / (item["hash"] + ".json")).write_text(json.dumps(item))
            if not saved:
                file.write_text(json.dumps(item))
        check(digest(item["data"]) == item["hash"], "Cache corruption")
        manifest.append(dict(request=key, sha256=item["hash"], read=item["retrieved"]))
        return item["data"]

    for date in order + ([] if saved else list(pd.period_range(START, end)[::-1])):
        if str(date) in records and date not in order:
            continue
        if str(date) in records and not saved:
            continue
        group = get(
            str(date),
            lambda: read_report((Path(saved) / f"{date}.html").read_bytes(), date) if saved else fetch(date),
        )
        combine(records, group)
    check(sorted(records) == list(pd.period_range(START, end).astype(str)), "Incomplete monthly series")
    for year in range(2018, end.year + int(end.month == 12)):
        path = Path(saved or ".") / f"wits-{year}.html"
        if saved and not path.exists() and year > 2025:
            continue
        try:
            refs[str(year)] = get(
                "wits-" + str(year), lambda: world(path.read_bytes(), year) if saved else fetch(year=year)
            )
        except ValueError:
            if year <= 2025:
                raise
    if not saved:
        check((end, release) == fetch(), "Release changed during download")
    return dict(records=records, wits=refs, release=release, manifest=manifest)
