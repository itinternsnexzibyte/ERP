"""Turn table rows into CSV, Excel or PDF."""
import csv
import io
import re
from datetime import date, datetime
from decimal import Decimal

from fastapi import Response


def cell(v, kind):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, datetime):
        return v.astimezone().strftime("%d %b %Y %H:%M")
    if isinstance(v, date):
        return v.strftime("%d %b %Y")
    if kind == "status":
        return str(v).replace("_", " ").capitalize()
    if kind == "money":
        return f"{float(v):,.2f}"
    if isinstance(v, (Decimal, float)):
        return f"{float(v):,.3f}".rstrip("0").rstrip(".")
    return str(v)


def safe(v):
    """Stop a spreadsheet from running text that starts like a formula."""
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") and not re.fullmatch(r"[+-]?[\d,. ]+", v) else v


def attach(data, name, mime):
    return Response(data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{name}"'})


def table_file(title, cols, rows, fmt, company="", pics=None):
    """pics: pictures by row id, for an Excel file with a photo column."""
    name = re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-").lower() + f"-{date.today()}"
    if fmt == "csv":
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow([c.label for c in cols])
        w.writerows([[safe(cell(r[c.key], "text" if c.kind == "money" else c.kind)) for c in cols] for r in rows])
        return attach("\ufeff" + out.getvalue(), name + ".csv", "text/csv; charset=utf-8")
    if fmt == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
        wb = Workbook()
        ws = wb.active
        ws.title = title[:31].replace("/", " ")
        ws.append([c.label for c in cols])
        for x in ws[1]:
            x.font, x.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="000000")
        for r in rows:
            ws.append([float(v) if isinstance(v := r[c.key], Decimal) else v.astimezone().replace(tzinfo=None) if isinstance(v, datetime) else v
                       if isinstance(v, (int, float, date)) else safe(cell(v, c.kind)) for c in cols])
        for i, c in enumerate(cols, 1):
            letter = get_column_letter(i)
            ws.column_dimensions[letter].width = max(12, len(c.label) + 3, *[min(44, len(cell(r[c.key], c.kind)) + 2) for r in rows[:200]] or [0])
            fmt_ = {"money": "#,##0.00", "qty": "#,##0.###", "pct": "0.0", "date": "dd mmm yyyy", "datetime": "dd mmm yyyy hh:mm"}.get(c.kind)
            if fmt_:
                for x in ws[letter][1:]:
                    x.number_format = fmt_
        if pics:
            from openpyxl.drawing.image import Image

            from .pdf import mono
            ws.insert_cols(1)
            ws["A1"], ws["A1"].font, ws["A1"].fill = "Photo", Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="000000")
            for i in range(len(cols), 0, -1):  # widths stay with the letter, not with the moved column
                ws.column_dimensions[get_column_letter(i + 1)].width = ws.column_dimensions[get_column_letter(i)].width
            ws.column_dimensions["A"].width = 14
            for n, r in enumerate(rows, 2):
                if data := pics.get(r["id"]):
                    im = Image(mono(data))
                    k = 84 / max(im.width, im.height)
                    im.width, im.height = im.width * k, im.height * k
                    ws.add_image(im, f"A{n}")
                    ws.row_dimensions[n].height = 66
            for row in ws.iter_rows(min_row=2):
                for x in row:
                    x.alignment = Alignment(vertical="center")
        ws.freeze_panes, ws.auto_filter.ref = "A2", ws.dimensions
        buf = io.BytesIO()
        wb.save(buf)
        return attach(buf.getvalue(), name + ".xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    from .pdf import table_pdf
    return attach(table_pdf(title, cols, rows, company, cell), name + ".pdf", "application/pdf")
