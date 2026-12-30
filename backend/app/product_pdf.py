"""The product list to print or send: letterhead, a photo for each product, grouped by category."""
import io
from datetime import date
from decimal import Decimal

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Spacer, Table, TableStyle

from .pdf import INK, LINE, SOFT, TINT, P
from .quote_pdf import NAVY, cells, foot_note, inr, letterhead, picture, plain

MOST = 2000


def product_pdf(company, rows, pics, price="list_price", supplier=None, buyer=None):
    """Prices are before GST. A dealer's copy carries the prices agreed for that dealer. The supplier's copy shows its own rate and nothing about our selling price or stock."""
    buf, total = io.BytesIO(), len(rows)
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm - 6, rightMargin=15 * mm - 6, topMargin=14 * mm, bottomMargin=20 * mm, title="Product list", author=company.name)
    groups = {}
    for r in rows[:MOST]:
        groups.setdefault(r["category"] or "Other products", []).append(r)
    count = f"{total} product{'' if total == 1 else 's'}" + (f", first {MOST} shown" if total > MOST else "")
    out = letterhead(company, "PRODUCT LIST", [P(f"{date.today():%d %B %Y}", 8.5, SOFT, align=2), P(count, 8.5, SOFT, align=2)])
    if buyer:
        out += [P(f"Prices for: {buyer}", 10, bold=True), Spacer(1, 3 * mm)]
    if supplier:
        out += [P(f"Supplier: {supplier}", 10, bold=True), Spacer(1, 3 * mm)]
    head = ["No.", "Photo", "Item and description", "Unit", *(["Your rate"] if supplier else ["Price"]), "GST", "Price with GST"]
    widths, side = [10, 27, 74, 15, 22, 12, 20], range(4, 7)
    body, style, n = [cells(head, side, 7.5, colors.white, True)], [], 0
    for name in sorted(groups, key=lambda g: (g == "Other products", g.lower())):
        at = len(body)
        body.append([P(f"{name} ({len(groups[name])})", 9, NAVY, True), *[""] * 6])
        style += [("SPAN", (0, at), (-1, at)), ("BACKGROUND", (0, at), (-1, at), TINT), ("NOSPLIT", (0, at), (0, at + 1))]
        for r in groups[name]:
            n += 1
            about = [P(r["name"], 9, bold=True)] + [P(v, 7.5, SOFT) for v in (f"Item code: {r['sku']}", f"Brand: {r['brand']}" if r["brand"] else "", f"HSN: {r['hsn']}" if r["hsn"] else "") if v]
            if r["description"] and r["description"] != r["name"]:
                about.append(P(r["description"][:600], 7.5, INK))
            net, gst = Decimal(r[price] or 0), Decimal(r["tax_rate"] or 0)
            money = [inr(net), f"{plain(gst)}%", inr((net * (1 + gst / 100)).quantize(Decimal("0.01")))] if net else ["On request", f"{plain(gst)}%", "-"]
            body.append(cells([str(n), picture(pics.get(r["id"]), 23 * mm) or P("No photo", 7.5, SOFT, align=1), about, r["unit"] or "-", *money], side))
    t = Table(body, colWidths=[w * mm for w in widths], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), NAVY), ("GRID", (0, 0), (-1, -1), .4, LINE), ("BOX", (0, 0), (-1, -1), .7, NAVY), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5), *style]))
    out += [t if rows else P("No products match.", 9), Spacer(1, 2 * mm), P("Prices are in Indian Rupees (INR). GST is added at the rate shown.", 7.5, SOFT)]
    doc.build(out, canvasmaker=foot_note(f"{company.name}  |  Product list"))
    return buf.getvalue()
