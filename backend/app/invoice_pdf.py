"""The printed tax invoice, one ruled frame: title, company, number and dates, bill to and ship to, the lines, then terms, payment mode and signature beside the totals.

Nothing is printed that nobody entered: a box without a value stays empty."""
import io
from decimal import Decimal as D

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, SimpleDocTemplate, Table, TableStyle

from .pdf import INK, SOFT, P, footer
from .quote_pdf import inr, plain, words

BAR = EDGE = colors.black
PALE = ZEBRA = WHITE = colors.white
ROWS = 11  # a short invoice still fills the ruled table
TIGHT = [("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5), ("VALIGN", (0, 0), (-1, -1), "TOP")]
SIDES = [("LINEBEFORE", (0, 0), (0, -1), 1.1, INK), ("LINEAFTER", (-1, 0), (-1, -1), 1.1, INK)]


def on(v):
    return f"{v:%d %b %Y}" if v else ""


def sums(d):
    """Lines before discount, the discount, and the tax with its rate when all lines share one."""
    gross = [(D(l["qty"]) * D(l["rate"])).quantize(D("0.01")) for l in d["lines"]]
    rates = {D(l["tax"] or 0) for l in d["lines"]}
    rate = rates.pop() if len(rates) == 1 else None
    pct = lambda t: "" if rate is None else f" @ {plain(rate if t == 'IGST' else rate / 2)}%"
    return gross, sum(gross) - D(d["subtotal"]), [(t["label"] + pct(t["label"]), t["value"]) for t in d["taxes"]]


def invoice_pdf(company, d, qr=None, irn=None):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm, bottomMargin=16 * mm, title=d["no"], author=company.name)
    W, c = doc.width, d["company"]
    frame = lambda rows, widths, *more, **k: Table(rows, colWidths=widths, style=TableStyle([*TIGHT, *SIDES, *more]), **k)
    note = d["title"] == "DEBIT NOTE"
    out = [frame([[P(d["title"].title(), 21, BAR, True, 1, 27)], [P(c["name"], 16, BAR)], *[[P(v, 9, SOFT)] for v in (c["address"], c["email"], c["phone"]) if v], *([[P(f"GSTIN NO.: {c['gstin']}", 9, bold=True)]] if c["gstin"] else [])], [W], ("LINEABOVE", (0, 0), (-1, 0), 1.1, INK), ("TOPPADDING", (0, 1), (-1, -1), 1), ("BOTTOMPADDING", (0, 1), (-1, -1), 2))]
    small = [P(f"{a}: {b}", 8.5, bold=True, align=2) for a, b in (("Note Date" if note else "Invoice Date", on(d["date"])), ("Due Date", on(d["due"]))) if b]
    refs = ", ".join(f"{a} {b}" for a, b in (("Order", d["order_no"]), ("E-way bill", d["eway"]), ("Sent by", d["ship_via"])) if b)
    out.append(frame([[[P(f"{'NOTE' if note else 'INVOICE'} NO.: {d['no']}", 11, bold=True), *([P(refs, 8, SOFT)] if refs else [])], small]], [W * .6, W * .4], ("LINEABOVE", (0, 0), (-1, 0), 1.2, BAR), ("LINEBELOW", (0, 0), (-1, 0), 1.2, BAR), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")))
    who = lambda t, x: [P(t, 10, BAR, True), P(x["name"], 9.5, bold=True), P(x["address"] or "", 8.5), *([P(f"Phone {x['phone']}", 8.5)] if x["phone"] else []), *([P(f"GSTIN NO.: {x['gstin']}", 8.5)] if x.get("gstin") else [])]
    out.append(frame([[who("BILL TO", d["bill_to"]), who("SHIP TO", d["ship_to"])]], [W * .56, W * .44], ("BOTTOMPADDING", (0, 0), (-1, -1), 7)))
    gross, off, taxes = sums(d)
    wide = [W * .44, W * .14, W * .2, W * .22]
    rows = [[P(t, 8, WHITE, True, 1) for t in ("DESCRIPTION", "QTY", "UNIT PRICE", "TOTAL")]]
    for l, g in zip(d["lines"], gross):
        under = ", ".join(v for v in (l["sku"], l["hsn"] and f"HSN {l['hsn']}", f"GST {plain(l['tax'] or 0)}%", l["discount"] and f"less {plain(l['discount'])}%") if v)
        rows.append([[P(l["name"], 9), P(under, 7, SOFT)], P(f"{plain(l['qty'])} {l['unit'] or ''}".strip(), 9, align=1), P(inr(l["rate"]), 9, align=2), P(inr(g), 9, align=2)])
    rows += [["", "", "", ""]] * max(0, ROWS - len(d["lines"]) * 2 + 1)
    out.append(frame(rows, wide, ("BACKGROUND", (0, 0), (-1, 0), BAR), ("INNERGRID", (0, 1), (-1, -1), .5, EDGE), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, ZEBRA]), ("LINEBELOW", (0, -1), (-1, -1), .8, INK), repeatRows=1))

    got = D(d["paid"]) + D(d["credited"])
    right = [("SUBTOTAL", sum(gross)), ("DISCOUNT", off), ("SUBTOTAL LESS DISCOUNT", d["subtotal"]), *taxes, ("Received Balance", got), ("Balance Due", d["owed"]), ("GRAND TOTAL", d["total"])]
    n, big = len(right), {len(right) - 2: 11, len(right) - 1: 14}
    money = Table([[P(a, big.get(i, 8), BAR if i in big else SOFT, True, 2), P(inr(v), min(big.get(i, 9), 12), bold=i in big, align=2)] for i, (a, v) in enumerate(right)], colWidths=[W * .27, W * .22],
                  style=[*TIGHT, ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BOX", (1, 0), (1, -1), .8, INK), ("INNERGRID", (1, 0), (1, -1), .8, INK), ("BACKGROUND", (1, n - 2), (1, n - 2), ZEBRA), ("BACKGROUND", (1, n - 1), (1, n - 1), PALE), ("TOPPADDING", (0, n - 1), (-1, n - 1), 9), ("BOTTOMPADDING", (0, n - 1), (-1, n - 1), 9)])
    code = ""
    if qr:
        from reportlab.graphics.barcode.qr import QrCodeWidget
        from reportlab.graphics.shapes import Drawing
        w = QrCodeWidget(qr, barLevel="M")
        x0, y0, x1, y1 = w.getBounds()
        side = 30 * mm
        code = Drawing(side, side, transform=[side / (x1 - x0), 0, 0, side / (y1 - y0), 0, 0])
        code.add(w)
    bank = company.settings.get("bank_details")
    left = Table([[P("Terms & Instructions", 9, BAR, True)], [[*[P(t, 8.5) for t in d["notes"]], P(f"In words: {words(d['total'])}", 8.5)]], [P(f"Payment Mode: {d['payment_mode'] or ('Bank transfer' if bank else '')}", 9, bold=True)],
                  [[*([P(bank, 8.5)] if bank else []), *([code, P(f"IRN {irn}", 6.5, SOFT)] if qr else [P(f"IRN {irn}", 6.5, SOFT)] if irn else [])] or ""], [[P(f"For {c['name']}", 8, SOFT, align=1), P(" ", 20), P("Seal & Signature", 9, bold=True, align=1)]]],
                 colWidths=[W * .51], style=[*TIGHT, ("LINEBELOW", (0, 0), (0, 2), .8, INK), ("LINEABOVE", (0, 2), (0, 2), .8, INK)])
    out.append(KeepTogether(Table([[left, money]], colWidths=[W * .51, W * .49], style=[*SIDES, ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEAFTER", (0, 0), (0, 0), .8, INK), ("LINEBELOW", (0, 0), (-1, -1), 1.1, INK)])))
    foot = f"{c['name']} | {d['title'].capitalize()} {d['no']}" + (" | DEMO COMPANY, NOT A VALID DOCUMENT" if company.is_demo else "")
    doc.build(out, onFirstPage=footer(foot), onLaterPages=footer(foot))
    return buf.getvalue()
