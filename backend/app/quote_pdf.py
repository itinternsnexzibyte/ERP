"""The quotation as a formal letter: who, what, tax, terms and signatures. Nothing is printed that nobody entered."""
import io
from decimal import Decimal

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Image, KeepTogether, SimpleDocTemplate, Spacer, Table, TableStyle

from .pdf import INK, LINE, LOGO, SOFT, TINT, P, signature

NAVY = colors.HexColor("#1b2a4a")
STATES = {"01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand", "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim", "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura", "17": "Meghalaya", "18": "Assam",
          "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh", "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "29": "Karnataka", "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry", "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh"}
ONES = "Zero One Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve Thirteen Fourteen Fifteen Sixteen Seventeen Eighteen Nineteen".split()
TENS = "- - Twenty Thirty Forty Fifty Sixty Seventy Eighty Ninety".split()


def inr(v):
    """1234567.5 as 12,34,567.50"""
    whole, part = f"{abs(Decimal(v)):.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    while head:
        head, tail = head[:-2], f"{head[-2:]},{tail}"
    return f"{'-' if v < 0 else ''}{tail}.{part}"


def number(n):
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + (f" {ONES[n % 10]}" if n % 10 else "")
    for size, name in ((10 ** 7, "Crore"), (10 ** 5, "Lakh"), (1000, "Thousand"), (100, "Hundred")):
        if n >= size:
            return f"{number(n // size)} {name}" + (f" {number(n % size)}" if n % size else "")


def words(v):
    rupees, paise = divmod(int((Decimal(v) * 100).to_integral_value()), 100)
    return f"Rupees {number(rupees)}" + (f" and {number(paise)} Paise" if paise else "") + " Only"


def plain(v):
    return f"{Decimal(v):f}".rstrip("0").rstrip(".") if "." in f"{Decimal(v):f}" else str(v)


def state(code):
    return f"{STATES[code]} ({code})" if code in STATES else f"Code {code}" if code else ""


class Pages(Canvas):
    """Knows the number of pages, so each foot can say 'Page 1 of 2'."""
    note = ""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.kept = []

    def showPage(self):
        self.kept.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        for page in self.kept:
            self.__dict__.update(page)
            self.foot(len(self.kept))
            super().showPage()
        super().save()

    def foot(self, total):
        w = A4[0]
        self.setFillColor(NAVY)
        self.rect(0, A4[1] - 4 * mm, w, 4 * mm, stroke=0, fill=1)
        self.setStrokeColor(LINE)
        self.line(15 * mm, 15 * mm, w - 15 * mm, 15 * mm)
        self.setFont("Helvetica", 7)
        self.setFillColor(SOFT)
        self.drawString(15 * mm, 9.5 * mm, self.note)
        self.drawRightString(w / 2 + 6 * mm, 9.5 * mm, "Co-powered by")
        self.drawImage(LOGO, w / 2 + 7.5 * mm, 7 * mm, 22 * mm, 6.5 * mm)
        self.drawRightString(w - 15 * mm, 9.5 * mm, f"Page {self._pageNumber} of {total}")


FLAT = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]


def heading(text):
    return P(text.upper(), 7.5, NAVY, True)


def ruled(rows, widths, foot=False, size=8):
    """A table with a dark heading row. The first cell of each column sets its side."""
    t = Table(rows, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("BACKGROUND", (0, 0), (-1, 0), NAVY), ("GRID", (0, 0), (-1, -1), .4, LINE), ("BOX", (0, 0), (-1, -1), .7, NAVY), ("VALIGN", (0, 0), (-1, 0), "MIDDLE"), ("VALIGN", (0, 1), (-1, -1), "TOP"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5), *([("BACKGROUND", (0, -1), (-1, -1), TINT)] if foot else [])]))
    return t


def cells(row, right, size=8, color=INK, bold=False):
    return [v if isinstance(v, list) else P(v, size, color, bold, 2 if i in right else 0) for i, v in enumerate(row)]


def picture(data, box=21 * mm):
    """The photo, fitted into a square."""
    if not data:
        return ""
    im = Image(io.BytesIO(data))
    k = min(box / im.imageWidth, box / im.imageHeight)
    im.drawWidth, im.drawHeight, im.hAlign = im.imageWidth * k, im.imageHeight * k, "CENTER"
    return [im]


def letterhead(company, title, under=()):
    """Our name and details on the left, what the paper is on the right."""
    reach = "  |  ".join(v for v in (f"Phone: {company.phone}" if company.phone else "", f"E-mail: {company.email}" if company.email else "") if v)
    left = [P(company.name, 17, NAVY, True)] + [P(v, 8.5, SOFT) for v in (company.address, reach, f"GSTIN: {company.gstin}" if company.gstin else "") if v]
    W = 180 * mm
    return [Table([[left, [P(title, 17, NAVY, True, 2), *under]]], colWidths=[W * .62, W * .38], style=FLAT), Spacer(1, 3 * mm), Table([[""]], colWidths=[W], rowHeights=[1], style=[("LINEABOVE", (0, 0), (-1, 0), 1.2, NAVY)]), Spacer(1, 3 * mm)]


def foot_note(text):
    return type("Foot", (Pages,), {"note": text.encode("cp1252", "replace").decode("cp1252")})


def quotation_pdf(company, x, customer, seller, products, units, photos, signed=None):
    buf, W = io.BytesIO(), 180 * mm
    no = x.no + (f" Rev {x.revision}" if x.revision else "")
    draft = x.status in ("draft", "pending_approval", "rejected")
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm - 6, rightMargin=15 * mm - 6, topMargin=14 * mm, bottomMargin=20 * mm, title=f"Quotation {no}", author=company.name)
    out = letterhead(company, "QUOTATION", [P("DRAFT, NOT YET APPROVED", 8, colors.HexColor("#b42318"), True, 2)] if draft else [])

    bill = next((a for a in customer.addresses if a.kind == "billing"), None) or next(iter(customer.addresses), None)
    where = ", ".join(v for v in ((bill.line, bill.city, bill.pincode) if bill else (customer.city,)) if v)
    person = next(iter(customer.contacts), None)
    to = [heading("Quotation to"), Spacer(1, 1.2 * mm), P(customer.name, 10.5, bold=True)] + [P(v, 8.5) for v in (
        where, f"Kind attention: {person.name}" + (f", {person.title}" if person.title else "") if person else "", f"Phone: {customer.phone}" if customer.phone else "", f"E-mail: {customer.email}" if customer.email else "",
        f"GSTIN: {customer.gstin}" if customer.gstin else "", f"Place of supply: {state(customer.state_code)}") if v]
    facts = [("Quotation no.", no), ("Date", f"{x.quote_on:%d %B %Y}"), ("Valid until", f"{x.valid_until:%d %B %Y}"), ("Prepared by", seller.name if seller else ""), ("Phone", seller.phone if seller else ""), ("E-mail", seller.email if seller else "")]
    ref = Table([[P(a, 8.5, SOFT), P(b, 8.5, bold=a == "Quotation no.")] for a, b in facts if b], colWidths=[24 * mm, 56 * mm], style=[*FLAT, ("BOTTOMPADDING", (0, 0), (-1, -1), 1.6)])
    out += [Table([[to, [heading("Quotation details"), Spacer(1, 1.2 * mm), ref]]], colWidths=[W * .52, W * .48], style=[("BOX", (0, 0), (-1, -1), .7, NAVY), ("LINEAFTER", (0, 0), (0, 0), .4, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 7), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]), Spacer(1, 5 * mm),
            P("Dear Sir or Madam,", 9), Spacer(1, 1.5 * mm), P("Thank you for your enquiry. We are pleased to submit our quotation for the items below, subject to the terms that follow.", 9), Spacer(1, 4 * mm)]

    off = any(i.discount_pct for i in x.items)
    shown = bool(photos)
    head, widths = ["No.", *(["Photo"] if shown else []), "Item and description", "Qty", "Rate", *(["Disc."] if off else []), "Taxable value", "GST", "Amount"], [9, *([25] if shown else []), 0, 16, 20, *([12] if off else []), 22, 11, 22]
    widths[2 if shown else 1] = 180 - sum(widths)
    side = set(range(3 if shown else 2, len(head)))
    rows, tax = [cells(head, side, 7.5, colors.white, True)], {}
    for n, i in enumerate(x.items, 1):
        p = products[i.product_id]
        about = [P(p.name, 8.5, bold=True)] + [P(v, 7.5, SOFT) for v in (f"Item code: {p.sku}", f"Brand: {p.brand}" if p.brand else "", f"HSN: {p.hsn}" if p.hsn else "") if v] + [P(v, 7.5) for v in [i.description or p.description] if v and v != p.name]
        rows.append(cells([str(n), *([picture(photos.get(p.id))] if shown else []), about, f"{plain(i.qty)} {units.get(p.unit_id, '')}", inr(i.unit_price), *([f"{plain(i.discount_pct)}%" if i.discount_pct else "-"] if off else []), inr(i.amount), f"{plain(i.tax_rate)}%", inr(i.amount + i.tax_amount)], side))
        t = tax.setdefault((p.hsn or "-", i.tax_rate), [Decimal(0), Decimal(0)])
        t[0], t[1] = t[0] + i.amount, t[1] + i.tax_amount
    out += [ruled(rows, [w * mm for w in widths]), Spacer(1, 1 * mm), P("All amounts are in Indian Rupees (INR).", 7.5, SOFT), Spacer(1, 3 * mm)]

    here = customer.state_code == company.state_code
    net, half = sum(t[0] for t in tax.values()), (x.tax / 2).quantize(Decimal("0.01"))
    sums = [*([("Value before discount", net + x.discount), ("Less discount", -x.discount)] if x.discount else []), ("Taxable value", net), *([("CGST", half), ("SGST", x.tax - half)] if here else [("IGST", x.tax)])]
    if gap := x.total - net - x.tax:
        sums.append(("Round off", gap))
    last = len(sums)
    box = Table([[P(a, 8.5), P(inr(b), 8.5, align=2)] for a, b in sums] + [[P("Total amount", 10, colors.white, True), P(inr(x.total), 10, colors.white, True, 2)]], colWidths=[42 * mm, 34 * mm],
                style=[("BOX", (0, 0), (-1, -1), .7, NAVY), ("LINEBELOW", (0, 0), (-1, -2), .4, LINE), ("BACKGROUND", (0, last), (-1, last), NAVY), ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5)])
    out += [KeepTogether([Table([[[heading("Amount in words"), Spacer(1, 1 * mm), P(words(x.total), 9, bold=True)], box]], colWidths=[W - 76 * mm, 76 * mm], style=[*FLAT, ("RIGHTPADDING", (0, 0), (0, 0), 14)]), Spacer(1, 5 * mm)])]

    names = ["HSN", "Taxable value", *(["CGST rate", "CGST", "SGST rate", "SGST"] if here else ["IGST rate", "IGST"]), "Total GST"]
    rows, r = [cells(names, range(1, 9), 7.5, colors.white, True)], range(1, 9)
    run = c_sum = Decimal(0)
    for (hsn, rate), (value, gst) in sorted(tax.items()):
        run += gst
        c = (run / 2).quantize(Decimal("0.01")) - c_sum  # carry the odd paisa, so the column adds up to the total charged
        c_sum += c
        rows.append(cells([hsn, inr(value), *([f"{plain(rate / 2)}%", inr(c), f"{plain(rate / 2)}%", inr(gst - c)] if here else [f"{plain(rate)}%", inr(gst)]), inr(gst)], r))
    rows.append(cells(["Total", inr(net), *(["", inr(half), "", inr(x.tax - half)] if here else ["", inr(x.tax)]), inr(x.tax)], r, bold=True))
    out += [KeepTogether([heading("GST summary"), Spacer(1, 1.2 * mm), ruled(rows, [W / len(names)] * len(names), True)]), Spacer(1, 5 * mm)]

    terms = [f"This quotation is valid until {x.valid_until:%d %B %Y}.", "GST is charged at the rates shown above."]
    terms += [f"Payment: {x.payment_terms}"] if x.payment_terms else []
    terms += [f"Delivery: {x.delivery_terms}"] if x.delivery_terms else []
    terms += [t.strip() for t in str(company.settings.get("quotation_terms") or "").splitlines() if t.strip()]
    out += [heading("Terms and conditions"), Spacer(1, 1.2 * mm), Table([[P(f"{n}.", 8.5), P(t, 8.5)] for n, t in enumerate(terms, 1)], colWidths=[6 * mm, W - 6 * mm], style=[*FLAT, ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)])]
    for title, text in (("Notes", x.notes), ("Bank details", company.settings.get("bank_details"))):
        if text:
            out += [Spacer(1, 4 * mm), KeepTogether([heading(title), Spacer(1, 1.2 * mm), P(text, 8.5)])]
    sign = [("LINEABOVE", (0, 1), (0, 1), .6, INK), ("LINEABOVE", (2, 1), (2, 1), .6, INK), *FLAT, ("TOPPADDING", (0, 1), (-1, 1), 3)]
    out += [Spacer(1, 5 * mm), KeepTogether([P("We look forward to receiving your order.", 9), Spacer(1, 5 * mm), Table([[[P("Accepted by the customer", 8.5, bold=True), *([signature(signed[0], height=13 * mm)] if signed else [])], "", P(f"For {company.name}", 8.5, bold=True)], [P(f"Signed on {signed[1]:%d %B %Y}" if signed else "Name, signature, date and stamp", 8, SOFT), "", P("Authorised signatory", 8, SOFT)]], colWidths=[W * .4, W * .2, W * .4], rowHeights=[20 * mm, None], style=sign)])]
    foot = f"{company.name}  |  Quotation {no}" + ("  |  DEMO, NOT VALID" if company.is_demo else "")
    doc.build(out, canvasmaker=foot_note(foot))
    return buf.getvalue()
