"""Products in and out as files: the list with photos, and many new products from one Excel sheet."""
import csv
import io
import re

from sqlalchemy import select

from . import models as m, photos
from .core import fail
from .export import attach, table_file

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# heading: (field, other headings that mean the same, such as those of the downloaded list)
HEADS = {"SKU": ("sku", "item code"), "Name": ("name", "product"), "Category": ("category",), "Brand": ("brand",), "HSN": ("hsn", "hsn code"), "Unit": ("unit",), "GST %": ("tax_rate", "gst"),
         "Price before GST": ("list_price", "list price", "selling price"), "Cost": ("standard_cost", "standard cost"), "Description": ("description",), "Photo": ("photo",)}


def exporter(ctx, price="list_price", supplier=None):
    """For listing(): PDF and Excel carry the photos. CSV is plain text, so it cannot."""
    def make(title, cols, rows, fmt):
        if fmt not in ("pdf", "xlsx"):
            return None
        pics = photos.small(ctx.db, [r["id"] for r in rows[:2000] if r["photo"]])
        if fmt == "xlsx":
            return table_file(title, cols, rows, fmt, ctx.company.name, pics)
        from .product_pdf import product_pdf
        return attach(product_pdf(ctx.company, rows, pics, price, supplier), "product-list.pdf", "application/pdf")
    return make


def template(ctx):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws, tips = wb.active, wb.create_sheet("How to fill it")
    ws.title = "Products"
    ws.append(list(HEADS))
    for x, width in zip(ws[1], (20, 40, 20, 16, 12, 10, 10, 18, 14, 40, 16)):
        x.font, x.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="000000")
        ws.column_dimensions[x.column_letter].width = width
    ws.freeze_panes = "A2"
    units = ", ".join(ctx.db.scalars(select(m.ProductUnit.code).order_by(m.ProductUnit.code)))
    for t in ("Write one product on each row of the Products sheet.", "SKU and Name are needed. The rest can stay empty.", "SKU is your item code: letters, numbers, dot, dash, slash or underscore, without spaces.",
              f"Unit is one of: {units}. Empty means NOS.", "GST % is a number such as 18. Empty means 18.", "Price before GST and Cost are plain numbers. GST is added on quotations and invoices.", "A category that does not exist yet is created.",
              "Photo: use Insert, Pictures, Place over Cells, and put the picture's top left corner inside the product's own row.", "A product whose SKU is already in the app is left as it is and listed after the upload."):
        tips.append([t])
    tips.column_dimensions["A"].width = 110
    buf = io.BytesIO()
    wb.save(buf)
    return attach(buf.getvalue(), "new-products.xlsx", XLSX)


def read(name, raw):
    """Rows as lists of values, and the picture that starts in each row."""
    pics = {}
    if name.lower().endswith(".xlsx"):
        from openpyxl import load_workbook
        try:
            book = load_workbook(io.BytesIO(raw), data_only=True)
            ws = book["Products"] if "Products" in book.sheetnames else book.worksheets[0]
            table = [["" if v is None else str(int(v)) if isinstance(v, float) and v.is_integer() else str(v).strip() for v in row] for row in ws.iter_rows(max_row=2002, max_col=40, values_only=True)]
            for im in ws._images:
                pics.setdefault(im.anchor._from.row + 1, im._data())
        except Exception:
            fail("This Excel file could not be read. Save it as .xlsx and try again.")
    else:
        table = [[v.strip() for v in r] for r in csv.reader(io.StringIO(raw.decode("utf-8-sig", "replace")))]
    return table, pics


def load(ctx, name, raw, save):
    table, pics = read(name, raw)
    means = {w: f for h, (f, *more) in HEADS.items() for w in (h.lower(), f, *more)}
    head = [means.get(h.lower()) for h in table[0]] if table else []
    if "sku" not in head or "name" not in head:
        fail("The first row must have the headings SKU and Name. Download the empty sheet to see them all.")
    units = {u.code.upper(): u.id for u in ctx.db.scalars(select(m.ProductUnit))}
    kinds = {c.name.lower(): c.id for c in ctx.db.scalars(select(m.ProductCategory))}
    made, errors = 0, []
    for n, row in enumerate(table[1:2001], 2):
        r = {k: v for k, v in zip(head, row) if k and v}
        if not r:
            continue
        try:
            unit = units.get(r.pop("unit", "NOS").upper()) or fail("This unit does not exist in the app.")
            kind = r.pop("category", None)
            for k in ("tax_rate", "list_price", "standard_cost"):
                if k in r:
                    r[k] = re.sub(r"[,\s₹%]", "", r[k])
            if 0 < float(r.get("tax_rate", 18)) < 1:
                fail("Write GST % as a number such as 18.")
            r.pop("photo", None)
            with ctx.db.begin_nested():
                fresh = None
                if kind and kind.lower() not in kinds:
                    fresh = m.ProductCategory(name=kind[:80])
                    ctx.db.add(fresh)
                    ctx.db.flush()
                p = save({**r, "unit_id": unit, "category_id": fresh.id if fresh else kinds.get(kind.lower()) if kind else None})
                if n in pics and not photos.put(ctx.db, p, pics[n]):
                    fail("Its photo is not a JPG, PNG or WebP picture.")
                ctx.db.flush()
            if fresh:
                kinds[kind.lower()] = fresh.id
            made += 1
        except Exception as e:
            d = getattr(e, "detail", None)
            bad = [str(x["loc"][0]) for x in e.errors()] if hasattr(e, "errors") else []
            label = {f: h for h, (f, *_) in HEADS.items()}
            errors.append({"row": n, "name": r.get("name") or r.get("sku"), "reason": d["message"] if isinstance(d, dict) else f"Check {', '.join(label.get(b, b) for b in bad)}." if bad else "A value is missing or not valid."})
    if any(any(r) for r in table[2001:]):
        errors.append({"row": 2002, "name": "Later rows", "reason": "Only 2,000 rows are read at a time. Put the rest in a second file."})
    return {"created": made, "errors": errors}
