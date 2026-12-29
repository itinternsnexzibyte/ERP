"""Draw the animated pictures used in README.md. Run: python scripts/make_readme_art.py
Plain SVG and CSS, so GitHub plays them. With reduced motion they show the finished picture."""
import math
import pathlib

OUT = pathlib.Path(__file__).resolve().parent.parent / "docs" / "images"
OUT.mkdir(parents=True, exist_ok=True)
FONT = "'Bricolage Grotesque','Segoe UI',system-ui,-apple-system,Helvetica,Arial,sans-serif"
NAVY, ROYAL, LIGHT, VENUS, SKY, CREAM = "#081f5c", "#334eac", "#7096d1", "#bad6eb", "#d0e3ff", "#fff9f0"
INK = {NAVY: "#fff", ROYAL: "#fff", LIGHT: "#06153f"}
CALM = "@media (prefers-reduced-motion:reduce){*{animation:none!important}.move{display:none}}"
GLASS = ('<linearGradient id="sheen" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".34"/><stop offset=".45" stop-color="#fff" stop-opacity=".06"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
         f'<linearGradient id="sky" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{SKY}"/><stop offset=".55" stop-color="#eef4fd"/><stop offset="1" stop-color="{VENUS}"/></linearGradient>')


def svg(w, h, title, css, body, defs=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" role="img" aria-label="{title}"><title>{title}</title>'
            f'<style>text{{font-family:{FONT}}}{css}{CALM}</style><defs>{GLASS}{defs}</defs>{body}</svg>\n')


def save(name, *a):
    (OUT / name).write_text(svg(*a), encoding="utf8")


def wave(y, high, length, w, bottom):
    """A wave wider than the picture by one length, so that moving it by that length is a loop."""
    n = math.ceil(w / length) + 1
    return f"M0 {y}" + "".join(f"q{length / 4:g} {-high} {length / 2:g} 0t{length / 2:g} 0" for _ in range(n)) + f"V{bottom}H0Z"


def panel(x, y, w, h, r, fill, more=""):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" {more}/><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="url(#sheen)" stroke="#fff" stroke-opacity=".4" stroke-width="1.5"/>'


def hero():
    W, H = 1200, 500
    pts = [(80, 340), (250, 340), (420, 290), (590, 340), (760, 290), (930, 340), (1120, 290)]
    names = ["Lead", "Quotation", "Order", "Purchase", "Stock", "Dispatch", "Paid"]
    d = f"M{pts[0][0]} {pts[0][1]}" + "".join(f"C{(a[0] + b[0]) / 2:g} {a[1]} {(a[0] + b[0]) / 2:g} {b[1]} {b[0]} {b[1]}" for a, b in zip(pts, pts[1:]))
    css = (f".draw{{stroke-dasharray:1;animation:draw 11s ease-in-out infinite}}@keyframes draw{{0%{{stroke-dashoffset:1}}78%,100%{{stroke-dashoffset:0}}}}"
           f".move{{offset-path:path('{d}');offset-rotate:0deg;animation:ride 11s ease-in-out infinite}}@keyframes ride{{0%{{offset-distance:0%}}78%,100%{{offset-distance:100%}}}}"
           ".halo{animation:halo 1.4s ease-out infinite;transform-box:fill-box;transform-origin:center}@keyframes halo{from{transform:scale(.6);opacity:.7}to{transform:scale(2);opacity:0}}"
           ".h{font-weight:800;font-size:76px;letter-spacing:-2.5px;fill:#fff}.k{font-size:22px;font-weight:700;letter-spacing:.3px;fill:#bad6eb}.s{font-size:25px;fill:#e6eefa}.l{font-size:20px;font-weight:650;text-anchor:middle;fill:#fff}"
           ".up{animation:up .9s cubic-bezier(.2,1,.3,1) both}@keyframes up{from{opacity:0;transform:translateY(26px)}}")
    body = f'<g clip-path="url(#c)"><rect width="{W}" height="{H}" fill="{NAVY}"/><circle cx="1040" cy="60" r="300" fill="{ROYAL}" opacity=".55"/><circle cx="1130" cy="20" r="170" fill="{LIGHT}" opacity=".4"/>'
    for i, (y, high, long, c, o, t) in enumerate(((395, 46, 600, ROYAL, .75, 16), (425, 38, 480, LIGHT, .55, 12), (455, 28, 400, VENUS, .5, 9))):
        css += f".w{i}{{animation:w{i} {t}s linear infinite}}@keyframes w{i}{{to{{transform:translateX(-{long}px)}}}}"
        body += f'<path class="w{i}" d="{wave(y, high, long, W, H)}" fill="{c}" opacity="{o}"/>'
    body += "</g>"
    body += ('<text class="k up" x="62" y="70">Bhavya Sales Corporation, co-powered by NexziByte</text><text class="h up" x="58" y="150" style="animation-delay:.1s">Every order. Every rupee.</text>'
             '<text class="h up" x="58" y="228" style="animation-delay:.2s">Under control.</text>')
    body += f'<path d="{d}" fill="none" stroke="#fff" stroke-opacity=".22" stroke-width="7" stroke-linecap="round"/><path class="draw" pathLength="1" d="{d}" fill="none" stroke="#fff" stroke-width="7" stroke-linecap="round"/>'
    for i, (n, (x, y)) in enumerate(zip(names, pts)):
        at = i / (len(pts) - 1) * 78
        css += f"@keyframes s{i}{{0%,{max(at - 1.5, 0):.1f}%{{fill:{NAVY};r:10px}}{at + 1:.1f}%{{fill:{CREAM};r:17px}}{at + 5:.1f}%,100%{{fill:{CREAM};r:12px}}}}.s{i}{{animation:s{i} 11s linear infinite}}"
        body += f'<circle class="s{i}" cx="{x}" cy="{y}" r="12" fill="{CREAM}" stroke="#fff" stroke-width="4"/><text class="l" x="{x}" y="{y - 30}">{n}</text>'
    body += '<g class="move"><circle class="halo" r="16" fill="#fff"/><circle r="9" fill="#fff"/></g>'
    save("hero.svg", W, H, "Bhavya Sales Corporation ERP. Every order. Every rupee. Under control. One order travels from lead to paid.", css, body, f'<clipPath id="c"><rect width="{W}" height="{H}" rx="28"/></clipPath>')


def story():
    steps = [(NAVY, "Sales", "An order needs more", "than there is in stock."), (ROYAL, "Purchase", "The shortage goes out", "to suppliers for quotes."), (LIGHT, "Supplier", "They quote and confirm", "in their own portal."),
             (LIGHT, "Warehouse", "Goods are inspected,", "then posted to stock."), (NAVY, "Dispatch", "The waiting order is", "picked, packed and sent."), (ROYAL, "Accounts", "Invoice, receipt and", "payment close the loop.")]
    n, sec = len(steps), 15
    css = ".d{font-size:32px;font-weight:800}.t{font-size:23px}.n{font-size:22px;font-weight:800;text-anchor:middle}.b{transform-origin:left;transform-box:fill-box}"
    body = '<rect width="1200" height="430" rx="28" fill="url(#sky)"/>'
    for i, (c, who, a, b) in enumerate(steps):
        x, y, f, t, ink = 36 + i % 3 * 382, 36 + i // 3 * 186, i * 100 / n, (i + 1) * 100 / n, INK[c]
        css += (f"@keyframes c{i}{{0%,{f:.1f}%{{opacity:.84;transform:none}}{f + 2:.1f}%,{t - 1:.1f}%{{opacity:1;transform:translateY(-6px)}}{min(t + 2, 99.9):.1f}%,100%{{opacity:.84;transform:none}}}}.c{i}{{animation:c{i} {sec}s ease-in-out infinite}}"
                f"@keyframes p{i}{{0%,{f:.1f}%{{transform:scaleX(0)}}{t:.1f}%,97%{{transform:scaleX(1)}}100%{{transform:scaleX(0)}}}}.p{i}{{animation:p{i} {sec}s linear infinite}}")
        body += (f'<g class="c{i}">{panel(x, y, 364, 172, 20, c)}<circle cx="{x + 42}" cy="{y + 44}" r="19" fill="{CREAM}"/><text class="n" x="{x + 42}" y="{y + 52}" fill="{NAVY}">{i + 1}</text><text class="d" x="{x + 76}" y="{y + 55}" fill="{ink}">{who}</text>'
                 f'<text class="t" x="{x + 24}" y="{y + 100}" fill="{ink}">{a}</text><text class="t" x="{x + 24}" y="{y + 130}" fill="{ink}">{b}</text><rect class="b p{i}" x="{x + 24}" y="{y + 149}" width="316" height="6" rx="3" fill="{CREAM}"/></g>')
    save("story.svg", 1200, 430, "Six steps: sales, purchase, supplier, warehouse, dispatch, accounts.", css, body)


def dashboards():
    names = [["Owner Command Centre", "System Administrator", "Sales Manager"], ["Employee and Field Sales", "Dealer Portal", "Marketing and CRM"], ["Purchase", "Accounts", "Banking and Treasury"],
             ["HR and Payroll", "Employee Performance", "Auditor"], ["Inventory and Warehouse", "Manufacturing", "Workshop and Service"]]
    colours, w, h = (NAVY, ROYAL, LIGHT), 364, 96
    css, defs = ".d{font-size:25px;font-weight:750}.in{animation:in .7s cubic-bezier(.2,1,.3,1) both}@keyframes in{from{opacity:0;transform:translateY(18px)}}.a{animation:a 9s linear infinite}.b{animation:a 6s linear infinite reverse}@keyframes a{to{transform:translateX(-240px)}}", f'<clipPath id="k"><rect width="{w}" height="{h}" rx="18"/></clipPath>'
    body = '<rect width="1200" height="684" rx="28" fill="url(#sky)"/>'
    for r, row in enumerate(names):
        for k, name in enumerate(row):
            c = colours[(r + k) % 3]
            body += (f'<g transform="translate({36 + k * 382} {34 + r * 108})"><g class="in" style="animation-delay:{(r * 3 + k) * .06:.2f}s"><g clip-path="url(#k)"><rect width="{w}" height="{h}" fill="{c}"/><path class="a" d="{wave(70, 22, 240, w, h)}" fill="#fff" opacity=".13"/><path class="b" d="{wave(82, 16, 240, w, h)}" fill="#fff" opacity=".15"/>'
                     f'<rect width="{w}" height="{h}" fill="url(#sheen)"/></g><text class="d" x="24" y="44" fill="{INK[c]}">{name}</text></g></g>')
    body += (f'<g transform="translate(36 578)"><g class="in" style="animation-delay:1s">{panel(0, 0, 1128, 74, 18, CREAM)}<text class="d" x="24" y="46" fill="{NAVY}">Supplier Portal</text><text x="250" y="45" font-size="21" fill="#46557f">quotes, confirms, ships and bills, with a ready login of its own</text></g></g>')
    save("dashboards.svg", 1200, 684, "Fifteen dashboards in five rows of three, and the Supplier Portal.", css, body, defs)


def new():
    """The three newest parts: work without internet, the one-time code, workflows drawn by the company."""
    T = 10
    css = (".d{font-size:27px;font-weight:800;fill:#0a1c4d}.t{font-size:20px;fill:#46557f}.m{font-size:18px;font-weight:700;text-anchor:middle}.c{font-size:32px;font-weight:800;fill:#081f5c;text-anchor:middle}"
           f".off{{animation:off {T}s linear infinite}}@keyframes off{{0%,52%{{opacity:1}}56%,96%{{opacity:0}}100%{{opacity:1}}}}.on{{opacity:0;animation:on {T}s linear infinite}}@keyframes on{{0%,52%{{opacity:0}}56%,96%{{opacity:1}}100%{{opacity:0}}}}")
    body = '<rect width="1200" height="470" rx="28" fill="url(#sky)"/>'
    for i, (a, b, c) in enumerate((("Works without internet", "Visits are saved on the phone", "and sent when it is back."), ("One-time code", "Needed for attendance in the", "field. It works once."), ("Your own workflows", "Drag the steps into order.", "Records wait for the yes."))):
        x = 36 + i * 382
        body += panel(x, 34, 364, 402, 24, "#fbfdff") + f'<text class="d" x="{x + 26}" y="352">{a}</text><text class="t" x="{x + 26}" y="385">{b}</text><text class="t" x="{x + 26}" y="411">{c}</text>'
    # phone, waiting visits, office
    body += f'<rect x="66" y="66" width="130" height="236" rx="20" fill="{NAVY}"/><rect x="76" y="80" width="110" height="208" rx="10" fill="#e6eefa"/><g class="off"><rect x="84" y="90" width="94" height="26" rx="13" fill="#fbecd0"/><text class="m" x="131" y="109" fill="#7c5410" font-size="15" style="font-size:15px">No internet</text></g><g class="on"><rect x="84" y="90" width="94" height="26" rx="13" fill="#d5ece6"/><text class="m" x="131" y="109" fill="#1d6656" style="font-size:15px">Sent</text></g>'
    body += f'<rect x="286" y="116" width="86" height="136" rx="12" fill="{ROYAL}"/><rect x="286" y="116" width="86" height="136" rx="12" fill="url(#sheen)"/>' + "".join(f'<rect x="{300 + k * 32}" y="{134 + j * 34}" width="24" height="18" rx="4" fill="#fff" opacity=".85"/>' for j in range(3) for k in range(2)) + '<text class="m" x="329" y="278" fill="#0a1c4d">Office</text><path d="M204 184H278" stroke="#afc3e0" stroke-width="4" stroke-dasharray="2 10" stroke-linecap="round"/>'
    for j in range(3):
        s, g = 8 + j * 12, 58 + j * 7
        css += f".v{j}{{animation:v{j} {T}s ease-in-out infinite}}@keyframes v{j}{{0%,{s}%{{opacity:0;transform:translateY(12px)}}{s + 4}%,{g}%{{opacity:1;transform:none}}{g + 7}%{{opacity:1;transform:translate({212}px,{(1 - j) * 46}px) scale(1)}}{g + 9}%,100%{{opacity:0;transform:translate(212px,{(1 - j) * 46}px)}}}}"
        body += f'<g class="v{j}"><rect x="84" y="{130 + j * 46}" width="94" height="36" rx="9" fill="{LIGHT}"/><circle cx="102" cy="{148 + j * 46}" r="7" fill="{CREAM}"/><rect x="117" y="{144 + j * 46}" width="50" height="8" rx="4" fill="#fff"/></g>'
    # code
    body += f'<g transform="translate(418 0)"><path d="M182 62l74 26v58c0 48-32 78-74 94c-42-16-74-46-74-94V88z" fill="{ROYAL}"/><path d="M182 62l74 26v58c0 48-32 78-74 94c-42-16-74-46-74-94V88z" fill="url(#sheen)" stroke="#fff" stroke-opacity=".5" stroke-width="2"/><path class="tick" pathLength="1" d="M150 150l24 24 44-50" fill="none" stroke="{CREAM}" stroke-width="13" stroke-linecap="round" stroke-linejoin="round"/>'
    css += f".tick{{stroke-dasharray:1;animation:tick {T}s ease-out infinite}}@keyframes tick{{0%,54%{{stroke-dashoffset:1}}62%,94%{{stroke-dashoffset:0}}100%{{stroke-dashoffset:1}}}}"
    for j, n in enumerate("482915"):
        s = 8 + j * 7
        css += f".n{j}{{animation:n{j} {T}s ease-out infinite}}@keyframes n{j}{{0%,{s}%{{opacity:0;transform:translateY(10px)}}{s + 3}%,94%{{opacity:1;transform:none}}100%{{opacity:0}}}}"
        body += f'<rect x="{29 + j * 52}" y="256" width="46" height="54" rx="11" fill="#e6eefa" stroke="#afc3e0" stroke-width="2"/><text class="c n{j}" x="{52 + j * 52}" y="294">{n}</text>'
    body += "</g>"
    # workflow
    for j, (c, name) in enumerate(((NAVY, "Order over limit"), (ROYAL, "Manager approves"), (LIGHT, "Task is done"), (NAVY, "Owner is told"))):
        s, y = 4 + j * 13, 62 + j * 64
        css += f".f{j}{{animation:f{j} {T}s cubic-bezier(.2,1,.3,1) infinite}}@keyframes f{j}{{0%,{s}%{{opacity:0;transform:translateX(70px)}}{s + 7}%,95%{{opacity:1;transform:none}}100%{{opacity:0}}}}"
        body += f'<g class="f{j}">' + (f'<path d="M982 {y - 20}v20" stroke="{LIGHT}" stroke-width="4"/>' if j else "") + panel(858, y, 248, 44, 13, c) + f'<text class="m" x="982" y="{y + 28}" fill="{INK[c]}">{name}</text></g>'
    css += f".run{{offset-path:path('M840 84V276');animation:run {T}s linear infinite}}@keyframes run{{0%,58%{{offset-distance:0%;opacity:0}}60%{{opacity:1;offset-distance:0%}}90%{{offset-distance:100%;opacity:1}}94%,100%{{offset-distance:100%;opacity:0}}}}"
    body += f'<g class="move run"><circle r="8" fill="{ROYAL}"/></g>'
    save("new.svg", 1200, 470, "New: work without internet, a one-time code for field attendance, and workflows you draw yourself.", css, body)


def system():
    boxes = [(36, NAVY, "React", "15 dashboards and", "a supplier portal"), (440, ROYAL, "FastAPI", "Rules, permissions", "and approvals"), (844, LIGHT, "PostgreSQL", "One set of records", "for every team")]
    css = (".d{font-size:36px;font-weight:800;text-anchor:middle}.t{font-size:23px;text-anchor:middle}.go{animation:go 2.4s cubic-bezier(.5,0,.5,1) infinite}.back{animation:back 2.4s cubic-bezier(.5,0,.5,1) infinite}"
           "@keyframes go{0%{transform:translateX(0);opacity:0}15%,85%{opacity:1}100%{transform:translateX(64px);opacity:0}}@keyframes back{0%{transform:translateX(64px);opacity:0}15%,85%{opacity:1}100%{transform:translateX(0);opacity:0}}")
    body = '<rect width="1200" height="260" rx="28" fill="url(#sky)"/>'
    for x, c, name, a, b in boxes:
        m = x + 160
        body += panel(x, 40, 320, 180, 22, c) + f'<g fill="{INK[c]}"><text class="d" x="{m}" y="104">{name}</text><text class="t" x="{m}" y="150">{a}</text><text class="t" x="{m}" y="181">{b}</text></g>'
    for i, x in enumerate((356, 760)):
        body += f'<path d="M{x + 6} 112h68M{x + 6} 150h68" stroke="{LIGHT}" stroke-opacity=".5" stroke-width="4" stroke-linecap="round"/><g class="move">'
        body += "".join(f'<circle class="{k}" style="animation-delay:{-i * .8 - j * 1.2}s" cx="{x + 10}" cy="{y}" r="7" fill="{c}"/>' for k, y, c in (("go", 112, NAVY), ("back", 150, ROYAL)) for j in (0, 1)) + "</g>"
    save("system.svg", 1200, 260, "React talks to FastAPI, and FastAPI talks to PostgreSQL.", css, body)


for draw in (hero, new, dashboards, story, system):
    draw()
print(*(f"{p.name} {p.stat().st_size // 1024 + 1} KB" for p in OUT.glob("*.svg")))
