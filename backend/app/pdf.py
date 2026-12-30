"""PDF output. One layout serves every document, so they all look like they come from the same company."""
import io
import pathlib
from xml.sax.saxutils import escape

from PIL import Image as Picture
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from . import engine

INK = SOFT = LINE = colors.black  # every paper is printed in black and white only
TINT = colors.white
NAMES = {"incentive": "Incentive statement", "quotation": "Quotation", "order": "Sales order", "invoice": "Tax invoice", "sales_return": "Credit note", "grn": "Goods receipt note", "pick": "Picking list", "pack": "Packing slip", "dispatch": "Delivery challan", "transfer": "Stock transfer", "count": "Stock count",
         "requisition": "Purchase requisition", "rfq": "Request for quotation", "po": "Purchase order", "purchase_return": "Debit note"}


def mono(data):
    """A picture without its colours, on white."""
    im = Picture.open(io.BytesIO(data)).convert("RGBA")
    out = io.BytesIO()
    Picture.alpha_composite(Picture.new("RGBA", im.size, "white"), im).convert("L").save(out, "PNG")
    out.seek(0)
    return out


LOGO = ImageReader(mono(pathlib.Path(__file__).with_name("nexzibyte.png").read_bytes()))
RIGHT = ("money", "qty", "pct")


def st(size=8.5, color=INK, bold=False, align=0, lead=None):
    return ParagraphStyle("x", fontName="Helvetica-Bold" if bold else "Helvetica", fontSize=size, leading=lead or size * 1.35, textColor=color, alignment=align)


def P(v, *a, **k):
    text = escape(str(v if v is not None else "")).encode("cp1252", "replace").decode("cp1252").replace("\n", "<br/>")
    return Paragraph(text, st(*a, **k))


def show(v, kind):
    from .export import cell
    return cell(v, kind) + ("%" if kind == "pct" and v is not None else "")


def grid(cols, rows, width, size=8):
    fixed = {"money": 24 * mm, "qty": 18 * mm, "pct": 18 * mm, "date": 21 * mm, "status": 22 * mm, "datetime": 28 * mm}
    w = [34 * mm if c["key"] == "sku" else fixed.get(c["kind"], 0) for c in cols]
    free = max(width - sum(w), 0)
    loose = [i for i, x in enumerate(w) if x == 0]
    for i in loose:
        w[i] = free / len(loose)
    if min(w) < 12 * mm or not loose:
        w = [width / len(cols)] * len(cols)
    data = [[P(c["label"], size - 0.5, colors.white, True, 2 if c["kind"] in RIGHT else 0) for c in cols]]
    data += [[P(show(r.get(c["key"]), c["kind"]), size, INK, False, 2 if c["kind"] in RIGHT else 0) for c in cols] for r in rows]
    t = Table(data, colWidths=w, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), INK), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, TINT]), ("LINEBELOW", (0, 1), (-1, -1), .4, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return t


def footer(text):
    def draw(c, d):
        c.saveState()
        c.setFont("Helvetica", 7)
        c.setFillColor(SOFT)
        c.drawString(d.leftMargin, 9 * mm, text.encode("cp1252", "replace").decode("cp1252"))
        c.drawRightString(d.pagesize[0] - d.rightMargin, 9 * mm, f"Page {d.page}")
        c.drawRightString(d.pagesize[0] / 2 + 6 * mm, 9 * mm, "Co-powered by")
        c.drawImage(LOGO, d.pagesize[0] / 2 + 7.5 * mm, 6.5 * mm, 22 * mm, 6.5 * mm)
        c.restoreState()
    return draw


def signature(data, width=46 * mm, height=18 * mm):
    from reportlab.platypus import Image
    w, h = ImageReader(io.BytesIO(data)).getSize()
    k = min(width / w, height / h)
    return Image(mono(data), w * k, h * k, hAlign="LEFT")


def document_pdf(company, d, party=None, signed=None):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=17 * mm, title=d["no"], author=company.name)
    W = doc.width
    name = "Debit note" if d["title"].startswith("Debit note") else "Payment advice" if d["type"] == "payment" else NAMES.get(d["type"]) or engine.REG[d["type"]].one
    left = [P(company.name, 14, bold=True), P(company.address or "", 8, SOFT), P(f"GSTIN {company.gstin}" if company.gstin else "", 8, SOFT)]
    right = [P(name, 15, bold=True, align=2), P(d["no"], 9.5, SOFT, align=2), P(d["status"].replace("_", " ").capitalize(), 8.5, SOFT, align=2)]
    out = [Table([[left, right]], colWidths=[W * .58, W * .42], style=[("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 1, INK), ("BOTTOMPADDING", (0, 0), (-1, -1), 8), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]), Spacer(1, 5 * mm)]
    who = []
    if party:
        addr = getattr(party, "address", None) or next((a.line for a in getattr(party, "addresses", []) if a.kind == "billing"), None) or getattr(party, "city", None)
        who = [P("To" if d["type"] not in ("grn",) else "From", 7.5, SOFT), P(party.name, 10, bold=True), P(addr or "", 8.5), P(f"GSTIN {party.gstin}" if party.gstin else "", 8.5), P(party.phone or "", 8.5)]
    hide = {"Customer", "Supplier", "Customer owes", "Overdue", "Largest discount", "GSTIN", "Credit released because"}
    facts = [[P(f["label"], 8, SOFT), P(show(f["value"], f["kind"]), 8.5)] for f in d["facts"] if f["value"] not in (None, "") and f["label"] not in hide]
    ft = Table(facts, colWidths=[W * .17, W * .33], style=[("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5), ("LEFTPADDING", (0, 0), (-1, -1), 0)]) if facts else ""
    out += [Table([[who or "", ft]], colWidths=[W * .5, W * .5], style=[("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]), Spacer(1, 5 * mm)]
    skip = {"free", "waiting", "incoming", "reserved"}
    if d["lines"]:
        # The item code goes under the name: with nine columns there is no room for both side by side.
        out.append(grid([c for c in d["columns"] if c["key"] not in skip | {"sku"}], [{**r, "name": f"{r['name']}\n{r['sku']}"} if r.get("sku") else r for r in d["lines"]], W))
    if d["totals"]:
        rows = [[P(t["label"], 10 if i == len(d["totals"]) - 1 else 8.5, INK, i == len(d["totals"]) - 1), P(show(t["value"], "money"), 10 if i == len(d["totals"]) - 1 else 8.5, INK, i == len(d["totals"]) - 1, 2)] for i, t in enumerate(d["totals"])]
        out += [Spacer(1, 3 * mm), KeepTogether(Table(rows, colWidths=[38 * mm, 34 * mm], hAlign="RIGHT", style=[("LINEABOVE", (0, -1), (-1, -1), .8, INK), ("TOPPADDING", (0, 0), (-1, -1), 2.5)]))]
    if d["type"] in ("quotation", "invoice", "po", "dispatch", "grn"):
        out += [Spacer(1, 16 * mm), KeepTogether(Table([["", [P("Authorised signature", 8, SOFT, align=2), P(f"For {company.name}", 8, SOFT, align=2)]]], colWidths=[W * .6, W * .4]))]
    if signed:
        out += [Spacer(1, 6 * mm), KeepTogether([P("Signed by the customer", 8, SOFT), signature(signed[0]), P(f"{signed[1]:%d %B %Y}", 8, SOFT)])]
    if d.get("qr"):
        from reportlab.graphics.barcode.qr import QrCodeWidget
        from reportlab.graphics.shapes import Drawing
        w = QrCodeWidget(d["qr"], barLevel="M")
        x0, y0, x1, y1 = w.getBounds()
        side = 38 * mm
        box = Drawing(side, side, transform=[side / (x1 - x0), 0, 0, side / (y1 - y0), 0, 0])
        box.add(w)
        out += [Spacer(1, 6 * mm), KeepTogether([P("Signed QR code of the e-invoice", 8, SOFT), box])]
    if d["type"] == "estimate":
        out += [Spacer(1, 5 * mm), P("This is an estimate, not a quotation or an order. Prices are confirmed in the quotation.", 8, SOFT)]
    note = f"{company.name} | {name} {d['no']}" + (" | DEMO COMPANY, NOT A VALID DOCUMENT" if company.is_demo else "")
    doc.build(out, onFirstPage=footer(note), onLaterPages=footer(note))
    return buf.getvalue()


def table_pdf(title, cols, rows, company, _cell):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=15 * mm, title=title)
    meta = [{"key": c.key, "label": c.label, "kind": c.kind.split(":")[0]} for c in cols]
    more = len(rows) > 3000
    out = [P(title, 15, bold=True), P(f"{company} | {len(rows):,} rows" + (" | first 3,000 shown, use Excel for all" if more else ""), 8.5, SOFT), Spacer(1, 5 * mm), grid(meta, [{k: r[k] for k in r} for r in rows[:3000]], doc.width, 7.5)]
    doc.build(out, onFirstPage=footer(f"{company} | {title}"), onLaterPages=footer(f"{company} | {title}"))
    return buf.getvalue()


def labels_pdf(product, n):
    """Sheets of barcode labels, 24 to a page."""
    from reportlab.graphics.barcode import code128
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c, code = canvas.Canvas(buf, pagesize=A4), product.barcode or product.sku
    w, h = A4[0] / 3, A4[1] / 8
    for i in range(min(n, 2400)):
        if i and i % 24 == 0:
            c.showPage()
        x, y = (i % 3) * w, A4[1] - (i % 24 // 3 + 1) * h
        c.setFont("Helvetica-Bold", 8)
        c.drawCentredString(x + w / 2, y + h - 12 * mm, product.name[:38].encode("cp1252", "replace").decode("cp1252"))
        b = code128.Code128(code, barHeight=12 * mm, barWidth=0.3 * mm)
        if b.width > w - 8 * mm:
            b = code128.Code128(code, barHeight=12 * mm, barWidth=0.3 * mm * (w - 8 * mm) / b.width)
        b.drawOn(c, x + (w - b.width) / 2, y + 9 * mm)
        c.setFont("Helvetica", 8)
        c.drawCentredString(x + w / 2, y + 5 * mm, code)
    c.save()
    return buf.getvalue()
