"""Draw the animated pictures used in README.md. Run: python scripts/make_readme_art.py
Plain SVG and CSS, so GitHub plays them. With reduced motion they show the finished picture."""
import math
import pathlib

OUT = pathlib.Path(__file__).resolve().parent.parent / "docs" / "images"
OUT.mkdir(parents=True, exist_ok=True)
FONT = "'Red Hat Display','Segoe UI',system-ui,-apple-system,Helvetica,Arial,sans-serif"
SALES, BUY, STOCK, MONEY, SUPPLY = "#a47dff", "#ff8a4c", "#2fd0b8", "#f0bd4f", "#6aa8ff"
CALM = "@media (prefers-reduced-motion:reduce){*{animation:none!important}.move{display:none}}"


def svg(w, h, title, css, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" role="img" aria-label="{title}"><title>{title}</title>'
            f'<style>text{{font-family:{FONT};fill:#fff}}{css}{CALM}</style>{body}</svg>\n')


def hero():
    legs = [(SALES, [(70, 380), (230, 380), (300, 310)]), (BUY, [(300, 310), (430, 310), (500, 240), (590, 240)]),
            (SUPPLY, [(590, 240), (700, 240), (740, 280)]), (STOCK, [(740, 280), (770, 310), (960, 310)]), (MONEY, [(960, 310), (1030, 380), (1130, 380)])]
    stops = [("Order", 70, 380, SALES), ("Shortage", 230, 380, SALES), ("RFQ", 370, 310, BUY), ("Approval", 530, 240, BUY), ("Shipment", 660, 240, SUPPLY),
             ("Receipt", 820, 310, STOCK), ("Dispatch", 930, 310, STOCK), ("Paid", 1130, 380, MONEY)]
    pts = [legs[0][1][0]] + [p for _, leg in legs for p in leg[1:]]
    length = [math.dist(a, b) for a, b in zip(pts, pts[1:])]
    total = sum(length)

    def along(x, y):
        run = 0
        for a, b, n in zip(pts, pts[1:], length):
            if abs(math.dist(a, (x, y)) + math.dist((x, y), b) - n) < .01:
                return (run + math.dist(a, (x, y))) / total
            run += n
        raise ValueError((x, y))

    ride = 76  # percent of the loop spent travelling; the rest is a pause at the end
    d = "M" + " L".join(f"{x} {y}" for x, y in pts)
    css = (f".draw{{stroke-dasharray:1;animation:draw 12s linear infinite}}@keyframes draw{{0%{{stroke-dashoffset:1}}{ride}%,100%{{stroke-dashoffset:0}}}}"
           f".move{{offset-path:path('{d}');offset-rotate:0deg;animation:ride 12s linear infinite}}@keyframes ride{{0%{{offset-distance:0%}}{ride}%,100%{{offset-distance:100%}}}}"
           ".halo{animation:halo 1.4s ease-out infinite;transform-box:fill-box;transform-origin:center}@keyframes halo{from{transform:scale(.6);opacity:.7}to{transform:scale(2);opacity:0}}"
           ".h{font-weight:800;font-size:68px;letter-spacing:-2px}.s{font-size:27px;opacity:.86}.l{font-size:21px;font-weight:650;text-anchor:middle}"
           ".up{animation:up .9s cubic-bezier(.2,1,.3,1) both}@keyframes up{from{opacity:0;transform:translateY(26px)}}")
    body = '<defs><clipPath id="c"><rect width="1200" height="460" rx="28"/></clipPath><mask id="m"><path class="draw" pathLength="1" d="%s" fill="none" stroke="#fff" stroke-width="16"/></mask></defs><g clip-path="url(#c)"><rect width="1200" height="460" fill="#2b0c61"/>' % d
    body += '<path d="M760 -40V60L1240 540" fill="none" stroke="#3b1180" stroke-width="110"/><path d="M960 -40V20L1300 360" fill="none" stroke="#4a1a9c" stroke-width="60"/></g>'
    body += '<text class="h up" x="58" y="112">NexziByte ERP</text><text class="s up" x="62" y="160" style="animation-delay:.12s">Follow one order from enquiry to paid.</text>'
    body += f'<path d="{d}" fill="none" stroke="#fff" stroke-opacity=".16" stroke-width="11" stroke-linejoin="round" stroke-linecap="round"/><g mask="url(#m)">'
    body += "".join(f'<path d="M{" L".join(f"{x} {y}" for x, y in leg)}" fill="none" stroke="{c}" stroke-width="11" stroke-linejoin="round" stroke-linecap="round"/>' for c, leg in legs) + "</g>"
    for i, (name, x, y, c) in enumerate(stops):
        at = along(x, y) * ride
        css += f"@keyframes s{i}{{0%,{max(at - .6, 0):.1f}%{{fill:#2b0c61;r:13px}}{at + 1:.1f}%{{fill:{c};r:19px}}{at + 4:.1f}%,100%{{fill:{c};r:14px}}}}.s{i}{{animation:s{i} 12s linear infinite}}"
        body += f'<circle class="s{i}" cx="{x}" cy="{y}" r="14" fill="{c}" stroke="#fff" stroke-width="5"/><text class="l" x="{x}" y="{y + 44}">{name}</text>'
    body += '<g class="move"><circle class="halo" r="17" fill="#fff"/><circle r="10" fill="#fff"/></g>'
    (OUT / "hero.svg").write_text(svg(1200, 460, "NexziByte ERP. One order travels through sales, purchase, supplier, inventory and accounts.", css, body), encoding="utf8")


def story():
    steps = [(SALES, "Sales", "An order needs more", "than there is in stock."), (BUY, "Purchase", "The shortage goes out", "to suppliers for quotes."), (SUPPLY, "Supplier", "They quote and confirm", "in their own portal."),
             (STOCK, "Warehouse", "Goods are inspected,", "then posted to stock."), (STOCK, "Dispatch", "The waiting order is", "picked, packed and sent."), (MONEY, "Accounts", "Invoice, receipt and", "payment close the loop.")]
    n, sec = len(steps), 15
    css = f".d{{font-size:32px;font-weight:800}}.t{{font-size:24px;opacity:.85}}.n{{font-size:22px;font-weight:800;text-anchor:middle;fill:#17102a}}.b{{transform-origin:left;transform-box:fill-box}}"
    body = '<rect width="1200" height="430" rx="28" fill="#17102a"/>'
    for i, (c, who, a, b) in enumerate(steps):
        x, y, f, t = 36 + i % 3 * 382, 36 + i // 3 * 186, i * 100 / n, (i + 1) * 100 / n
        css += (f"@keyframes c{i}{{0%,{f:.1f}%{{fill-opacity:.07;stroke-opacity:.15}}{f + 2:.1f}%,{t - 1:.1f}%{{fill-opacity:.24;stroke-opacity:1}}{min(t + 2, 99.9):.1f}%,100%{{fill-opacity:.07;stroke-opacity:.15}}}}.c{i}{{animation:c{i} {sec}s linear infinite}}"
                f"@keyframes p{i}{{0%,{f:.1f}%{{transform:scaleX(0)}}{t:.1f}%,97%{{transform:scaleX(1)}}100%{{transform:scaleX(0)}}}}.p{i}{{animation:p{i} {sec}s linear infinite}}")
        body += (f'<rect class="c{i}" x="{x}" y="{y}" width="364" height="172" rx="20" fill="{c}" fill-opacity=".12" stroke="{c}" stroke-opacity=".5" stroke-width="2.5"/>'
                 f'<circle cx="{x + 42}" cy="{y + 44}" r="19" fill="{c}"/><text class="n" x="{x + 42}" y="{y + 52}">{i + 1}</text><text class="d" x="{x + 76}" y="{y + 55}">{who}</text>'
                 f'<text class="t" x="{x + 24}" y="{y + 100}">{a}</text><text class="t" x="{x + 24}" y="{y + 130}">{b}</text><rect class="b p{i}" x="{x + 24}" y="{y + 149}" width="316" height="6" rx="3" fill="{c}"/>')
    (OUT / "story.svg").write_text(svg(1200, 430, "Six steps: sales, purchase, supplier, warehouse, dispatch, accounts.", css, body), encoding="utf8")


def system():
    boxes = [(36, SALES, "React", "Staff screens and", "supplier portal"), (440, STOCK, "FastAPI", "Rules, permissions", "and approvals"), (844, MONEY, "PostgreSQL", "One set of records", "for every team")]
    css = (".d{font-size:36px;font-weight:800;text-anchor:middle}.t{font-size:23px;opacity:.85;text-anchor:middle}.go{animation:go 2.4s cubic-bezier(.5,0,.5,1) infinite}.back{animation:back 2.4s cubic-bezier(.5,0,.5,1) infinite}"
           "@keyframes go{0%{transform:translateX(0);opacity:0}15%,85%{opacity:1}100%{transform:translateX(64px);opacity:0}}@keyframes back{0%{transform:translateX(64px);opacity:0}15%,85%{opacity:1}100%{transform:translateX(0);opacity:0}}"
           ".box{animation:glow 4.8s ease-in-out infinite}@keyframes glow{50%{stroke-opacity:1}}")
    body = '<rect width="1200" height="260" rx="28" fill="#17102a"/>'
    for i, (x, c, name, a, b) in enumerate(boxes):
        m = x + 160
        body += f'<rect class="box" style="animation-delay:{i * .8}s" x="{x}" y="40" width="320" height="180" rx="22" fill="{c}" fill-opacity=".14" stroke="{c}" stroke-opacity=".45" stroke-width="3"/><text class="d" x="{m}" y="104">{name}</text><text class="t" x="{m}" y="150">{a}</text><text class="t" x="{m}" y="181">{b}</text>'
    for i, x in enumerate((356, 760)):
        body += f'<path d="M{x + 6} 112h68M{x + 6} 150h68" stroke="#fff" stroke-opacity=".22" stroke-width="4" stroke-linecap="round"/><g class="move">'
        body += "".join(f'<circle class="{k}" style="animation-delay:{-i * .8 - j * 1.2}s" cx="{x + 10}" cy="{y}" r="7" fill="{c}"/>' for k, y, c in (("go", 112, "#fff"), ("back", 150, STOCK)) for j in (0, 1)) + "</g>"
    (OUT / "system.svg").write_text(svg(1200, 260, "React talks to FastAPI, and FastAPI talks to PostgreSQL.", css, body), encoding="utf8")


hero()
story()
system()
print(*(f"{p.name} {p.stat().st_size // 1024 + 1} KB" for p in OUT.glob("*.svg")))
