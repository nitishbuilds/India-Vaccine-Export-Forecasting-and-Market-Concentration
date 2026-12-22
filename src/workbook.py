"""Refresh the checked-in Excel form without changing its design or formulas."""

from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from .source import check

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
ET.register_namespace("x", NS[1:-1])


def populate(template, dest, panels):
    with ZipFile(template) as z:
        parts = {k: z.read(k) for k in z.namelist()}
    a, b = [f"xl/worksheets/sheet{i}.xml" for i in (1, 2)]
    main, inputs = map(ET.fromstring, [parts[a], parts[b]])

    def put(root, addr, value):
        node = root.find(f'.//{NS}c[@r="{addr}"]')
        check(node is not None, "Missing input " + addr)
        node.find(NS + "v").text = str(value)

    # Update only the ten leading shares in each of the two review windows.
    names = []
    for n, panel in enumerate(panels):
        check(len(panel["markets"]) == 10, "Need ten validated destinations")
        for rank, (name, share) in enumerate(panel["markets"].items(), 1):
            names.append(name)
            for col, value in zip("BCDE", [panel["period"], name, share, panel["amount"]]):
                put(inputs, f"{col}{5 + n * 10 + rank}", value)
    for dv in main.iter(NS + "dataValidation"):
        dv.set("showErrorMessage", "1")
        dv.set("errorStyle", "stop")
        field = dv.get("sqref")
        if field in ("C6", "C7"):
            choices = ",".join([p["period"] for p in panels] if field == "C6" else dict.fromkeys(names))
            check(len(choices) < 253, "Validation list too long")
            dv.find(NS + "formula1").text = '"' + choices + '"'
    # Prime formula caches for readers without calculation support.
    x = panels[0]
    for i, v in enumerate([x["period"], x["default"], 0.3], 6):
        put(main, "C" + str(i), v)
    share = x["markets"][x["default"]]
    for i, v in enumerate([x["amount"], share, x["value"], x["value"] * 0.3, x["scenario"], -share * 0.3], 6):
        put(main, "F" + str(i), v)
    parts[a], parts[b] = ET.tostring(main, encoding="utf-8"), ET.tostring(inputs, encoding="utf-8")
    with ZipFile(dest, "w") as z:
        for key, data in parts.items():
            z.writestr(ZipInfo(key), data, compress_type=ZIP_DEFLATED)
