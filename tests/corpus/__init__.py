"""Made-up documents with the terms a careful reader would list, to measure how well terms are found.

The same content is written as a Word file and as a PDF, so both readers are measured. `GOLD` holds, per
document, the terms that should be found; `NOT_TERMS` some phrases that should not."""
from __future__ import annotations

import io
import re
import zipfile

EN = [
    ("h1", "Lending Policy of the Riverbend Library Network"),
    ("p", "This policy describes how items are lent to members across all branches of the Riverbend Library Network. It replaces the earlier circular and applies from the first day of the coming year."),
    ("h2", "1 Definitions"),
    ("p", "**Member** means a person who holds a valid library card and is allowed to borrow items."),
    ("p", "**Loan period** means the number of days for which an item may be kept before it has to be returned."),
    ("p", "A **hold request** is a request by a member to reserve an item that is currently on loan to someone else."),
    ("p", "Interlibrary loan (ILL) refers to the lending of an item between two library networks on behalf of a member."),
    ("p", "The lending branch is the branch that owns the item and hands it out."),
    ("p", "An overdue fee, also known as a late fee, is a charge raised for each day an item is kept beyond its loan period."),
    ("h2", "2 Borrowing"),
    ("p", "Every member may borrow up to twelve items at a time. The loan period depends on the item type. Item types such as books, audio books and board games have different loan periods, as shown in the table below."),
    ("table", [["Item type", "Loan period", "Renewals"], ["Book", "28 days", "2"], ["Audio book", "21 days", "2"], ["Board game", "14 days", "1"], ["Reference work", "not lent", "0"]]),
    ("p", "A reference work is an item that may only be used inside the reading room. The circulation desk records each loan in the library management system (LMS). When a loan is recorded, the due date is printed on the receipt."),
    ("h2", "3 Renewals and Holds"),
    ("p", "A member may ask for a renewal before the due date. A renewal extends the loan period once more by its original length. A renewal is refused when another member has placed a hold request on the item."),
    ("li", "The hold request is placed at the circulation desk or in the online catalogue."),
    ("li", "When the item comes back, the member is told by a pickup notice."),
    ("li", "The pickup notice is valid for seven days; after that the hold request lapses."),
    ("p", "The hold shelf is the place in each branch where reserved items wait for their member. Items that were not collected go back to the open shelves on the next working day."),
    ("h2", "4 Fees"),
    ("p", "An overdue fee is raised per item and per day. The overdue fee stops growing when it reaches the replacement cost of the item. The replacement cost is the amount needed to buy the item again, as set in the acquisition record."),
    ("p", "A member with unpaid fees above the borrowing limit is blocked from further loans until the fees are settled. The borrowing limit is set by the network board once a year. A fee waiver may be granted by the branch manager in cases of hardship; every fee waiver is noted in the member record."),
    ("h2", "5 Interlibrary Loans"),
    ("p", "An interlibrary loan is requested through the circulation desk. The requesting branch sends the request to the partner network, and the lending branch of the partner ships the item. For an interlibrary loan the loan period is set by the partner network, and renewals need its consent. Costs of shipping are carried by the requesting branch."),
    ("p", "Members should plan ahead, because an interlibrary loan usually takes more than a week. In most cases the item arrives within ten working days, and a pickup notice is sent as usual."),
    ("h2", "6 Lost and Damaged Items"),
    ("p", "An item that is not returned sixty days after its due date is treated as a lost item. For a lost item the member is charged the replacement cost and a processing fee. A damaged item is assessed by the branch manager, who decides whether a repair is possible."),
]

GOLD_EN = ["member", "loan period", "hold request", "interlibrary loan", "lending branch", "overdue fee", "item type", "reference work", "circulation desk",
           "library management system", "due date", "renewal", "pickup notice", "hold shelf", "replacement cost", "borrowing limit", "fee waiver", "branch manager",
           "requesting branch", "partner network", "lost item", "processing fee", "damaged item", "member record", "audio book", "board game", "library card",
           "acquisition record", "network board", "online catalogue", "reading room", "item", "branch", "loan", "fee"]
NOT_TERMS_EN = ["first day", "coming year", "table below", "most cases", "next working day", "earlier circular", "working days", "week", "seven days", "original length"]
ALSO_EN = {"interlibrary loan": "ILL", "library management system": "LMS", "overdue fee": "late fee"}
DEFINED_EN = ["member", "loan period", "hold request", "interlibrary loan", "lending branch", "overdue fee", "reference work", "hold shelf", "replacement cost"]

DE = [
    ("h1", "Richtlinie zur Fernleihe im Bibliotheksverbund Auental"),
    ("p", "Diese Richtlinie regelt die Fernleihe zwischen den Zweigstellen des Bibliotheksverbunds Auental und seinen Partnerverbünden. Sie gilt ab dem ersten Tag des kommenden Jahres."),
    ("h2", "1 Begriffe"),
    ("p", "Unter einer **Fernleihe** versteht man die Ausleihe eines Mediums aus einem anderen Bibliotheksverbund im Auftrag eines Mitglieds."),
    ("p", "Der Begriff **Leihfrist** bezeichnet die Anzahl der Tage, für die ein Medium behalten werden darf."),
    ("p", "Eine Vormerkung ist ein Auftrag eines Mitglieds, ein derzeit ausgeliehenes Medium für es zurückzulegen."),
    ("p", "Die gebende Zweigstelle ist die Zweigstelle, der das Medium gehört und die es ausgibt."),
    ("p", "Die Mahngebühr, auch Säumnisgebühr genannt, ist ein Entgelt für jeden Tag, den ein Medium über die Leihfrist hinaus behalten wird."),
    ("p", "Das Bibliotheksverwaltungssystem (BVS) ist die Software, in der jede Ausleihe verbucht wird."),
    ("h2", "2 Ablauf"),
    ("p", "Eine Fernleihe wird an der Ausleihtheke beantragt. Die anfragende Zweigstelle leitet den Antrag an den Partnerverbund weiter, und die gebende Zweigstelle des Partners versendet das Medium. Die Leihfrist legt bei einer Fernleihe der Partnerverbund fest. Eine Verlängerung ist nur mit seiner Zustimmung möglich."),
    ("li", "Trifft das Medium ein, erhält das Mitglied eine Abholbenachrichtigung."),
    ("li", "Die Abholbenachrichtigung gilt sieben Tage; danach verfällt die Vormerkung."),
    ("p", "Medienarten wie Bücher, Hörbücher und Brettspiele haben unterschiedliche Leihfristen. Ein Präsenzbestand ist ein Bestand, der nur im Lesesaal benutzt werden darf und von der Fernleihe ausgenommen ist."),
    ("table", [["Medienart", "Leihfrist", "Verlängerungen"], ["Buch", "28 Tage", "2"], ["Hörbuch", "21 Tage", "2"], ["Brettspiel", "14 Tage", "1"]]),
    ("h2", "3 Gebühren"),
    ("p", "Die Mahngebühr wird je Medium und Tag erhoben. Sie steigt nicht weiter, sobald sie die Wiederbeschaffungskosten des Mediums erreicht. Die Wiederbeschaffungskosten sind der Betrag, der nötig ist, um das Medium erneut zu kaufen."),
    ("p", "Ein Mitglied mit offenen Gebühren über der Ausleihgrenze wird für weitere Ausleihen gesperrt. Ein Gebührenerlass kann von der Zweigstellenleitung in Härtefällen gewährt werden; jeder Gebührenerlass wird im Mitgliedskonto vermerkt."),
    ("p", "Die Versandkosten trägt die anfragende Zweigstelle. In den meisten Fällen trifft das Medium innerhalb von zehn Werktagen ein."),
]
GOLD_DE = ["fernleihe", "leihfrist", "vormerkung", "gebende zweigstelle", "mahngebühr", "bibliotheksverwaltungssystem", "ausleihtheke", "anfragende zweigstelle",
           "partnerverbund", "verlängerung", "abholbenachrichtigung", "medienart", "präsenzbestand", "wiederbeschaffungskosten", "ausleihgrenze", "gebührenerlass",
           "zweigstellenleitung", "mitgliedskonto", "versandkosten", "medium", "mitglied", "zweigstelle", "ausleihe", "lesesaal", "hörbuch", "brettspiel", "bibliotheksverbund"]
NOT_TERMS_DE = ["ersten tag", "kommenden jahres", "meisten fällen", "zehn werktagen", "zustimmung", "tag", "anzahl"]
ALSO_DE = {"bibliotheksverwaltungssystem": "BVS", "mahngebühr": "Säumnisgebühr"}
DEFINED_DE = ["fernleihe", "leihfrist", "vormerkung", "gebende zweigstelle", "mahngebühr", "bibliotheksverwaltungssystem", "präsenzbestand", "wiederbeschaffungskosten"]


def _runs(text: str) -> list[tuple[str, bool]]:
    return [(part, i % 2 == 1) for i, part in enumerate(re.split(r"\*\*", text)) if part]


def docx(content: list) -> bytes:
    """The content as a small Word file: heading styles, bold runs, list paragraphs and a table."""
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")      # noqa: E731
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = []
    for kind, value in content:
        if kind == "table":
            rows = "".join("<w:tr>" + "".join(f"<w:tc><w:p><w:r><w:t>{esc(c)}</w:t></w:r></w:p></w:tc>" for c in row) + "</w:tr>" for row in value)
            body.append(f"<w:tbl>{rows}</w:tbl>")
            continue
        ppr = {"h1": '<w:pPr><w:pStyle w:val="Heading1"/></w:pPr>', "h2": '<w:pPr><w:pStyle w:val="Heading2"/></w:pPr>',
               "li": '<w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>'}.get(kind, "")
        runs = "".join(f'<w:r>{"<w:rPr><w:b/></w:rPr>" if bold else ""}<w:t xml:space="preserve">{esc(t)}</w:t></w:r>' for t, bold in _runs(value))
        body.append(f"<w:p>{ppr}{runs}</w:p>")
    document = f'<?xml version="1.0" encoding="UTF-8"?><w:document {w}><w:body>{"".join(body)}</w:body></w:document>'
    styles = (f'<?xml version="1.0" encoding="UTF-8"?><w:styles {w}><w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/></w:style>'
              '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/></w:style></w:styles>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("word/document.xml", document)
        z.writestr("word/styles.xml", styles)
    return buf.getvalue()


GLOSSARY = [
    ("h1", "Reading Room Glossary"),
    ("p", "The reading room uses a few words of its own. They are listed here for new staff."),
    ("table", [["Term", "Meaning"],
               ["Reading slip", "A paper form on which a member asks for a reference work."],
               ["Carrel", "A small desk in the reading room that a member may reserve for one day."],
               ["Stack request", "An order for an item kept in the closed stacks, fetched by staff within the hour and brought to the issue desk of the reading room."],
               ["Issue desk", "The counter where stack requests are handed out."]]),
    ("p", "Questions about these words go to the reading room supervisor."),
]
GLOSSARY_TERMS = ["reading slip", "carrel", "stack request", "issue desk"]


def scanned(data: bytes, dpi: int = 200) -> bytes:
    """A PDF turned into a scan: every page a picture, no text left in it."""
    import pypdfium2
    doc = pypdfium2.PdfDocument(data)
    try:
        images = [page.render(scale=dpi / 72).to_pil().convert("RGB") for page in doc]
    finally:
        doc.close()
    out = io.BytesIO()
    images[0].save(out, format="PDF", save_all=True, append_images=images[1:], resolution=dpi)
    return out.getvalue()


def pdf(content: list, running: str = "Internal circular", columns: int = 1, ruled: bool = True) -> bytes:
    """The content as a small PDF written by hand: two fonts, larger headings, a table, and on every page a
    running title and a page number. With `columns` above 1 the text is set in columns; with `ruled=False` a table
    has no lines around its cells, only space between them."""
    width, height, margin = 595.0, 842.0, 56.0
    col_w = (width - 2 * margin - (18 if columns == 2 else 0)) / columns
    pages: list[list[str]] = [[]]
    state = {"x": margin, "y": height - 90, "col": 0}
    enc = lambda s: s.encode("cp1252", "replace").decode("latin-1").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")      # noqa: E731

    def new_column():
        if state["col"] + 1 < columns:
            state["col"] += 1
            state["x"], state["y"] = margin + (col_w + 18) * state["col"], height - 90
        else:
            pages.append([])
            state.update({"x": margin, "y": height - 90, "col": 0})

    def line(parts: list[tuple[str, bool]], size: float, indent: float = 0):
        if state["y"] < 70:
            new_column()
        ops = [f"BT {state['x'] + indent:.1f} {state['y']:.1f} Td"]
        for text, bold in parts:
            ops.append(f"/F{2 if bold else 1} {size} Tf ({enc(text)}) Tj")
        ops.append("ET")
        pages[-1].append(" ".join(ops))
        state["y"] -= size * 1.35

    def para(runs: list[tuple[str, bool]], size: float, indent: float = 0, bullet: str = ""):
        limit = int((col_w - indent) / (size * 0.5))
        words = [(w, bold) for text, bold in runs for w in re.findall(r"\s*\S+\s*", text)]      # a space at the start of a run is part of the text
        cur: list[tuple[str, bool]] = [(bullet, False)] if bullet else []
        n = len(bullet)
        for w, bold in words:
            if n + len(w) > limit and n > len(bullet):
                line(cur, size, indent)
                cur, n = [], 0
            if cur and cur[-1][1] == bold:
                cur[-1] = (cur[-1][0] + w, bold)
            else:
                cur.append((w, bold))
            n += len(w)
        if cur:
            line(cur, size, indent)
        state["y"] -= size * 0.9

    for kind, value in content:
        if kind == "h1":
            para([(value, True)], 16)
        elif kind == "h2":
            state["y"] -= 4
            para([(value, True)], 12.5)
        elif kind == "li":
            para(_runs(value), 10, indent=12, bullet="• ")
        elif kind == "table":
            cw = col_w / len(value[0])
            limit = max(8, int((cw - 10) / 5.0))
            wrapped = []
            for row in value:                         # a long cell runs over several lines inside its column
                cells = []
                for cell in row:
                    lines, cur = [], ""
                    for word in cell.split():
                        if cur and len(cur) + 1 + len(word) > limit:
                            lines.append(cur)
                            cur = word
                        else:
                            cur = (cur + " " + word).strip()
                    cells.append(lines + [cur])
                wrapped.append(cells)
            heights = [13 * max(len(c) for c in cells) + 5 for cells in wrapped]
            if state["y"] < 70 + sum(heights):
                new_column()
            top = state["y"] + 10
            y = top
            for r, cells in enumerate(wrapped):
                y -= heights[r]
                for c, lines in enumerate(cells):
                    x = state["x"] + cw * c
                    if ruled:
                        pages[-1].append(f"{x:.1f} {y:.1f} {cw:.1f} {heights[r]} re S")
                    for n, text in enumerate(lines):
                        pages[-1].append(f"BT {x + 4:.1f} {y + heights[r] - 13 * (n + 1) + 1:.1f} Td /F{2 if r == 0 else 1} 10 Tf ({enc(text)}) Tj ET")
            state["y"] = y - 16
        else:
            para(_runs(value), 10)
    objs: list[bytes] = []
    kids = []
    fonts = "<< /F1 3 0 R /F2 4 0 R >>"
    for n, ops in enumerate(pages, 1):
        ops = [f"BT {margin} {height - 40} Td /F1 8 Tf ({enc(running)}) Tj ET", f"BT {width / 2 - 20} 30 Td /F1 8 Tf (Page {n} of {len(pages)}) Tj ET", *ops]
        stream = "\n".join(ops).encode("latin-1")
        kids.append((len(objs) + 5, stream))
        objs.append(stream)
    out = io.BytesIO()
    offsets = []

    def obj(number: int, body: bytes):
        offsets.append((number, out.tell()))
        out.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    out.write(b"%PDF-1.4\n")
    page_ids = [5 + 2 * i for i in range(len(pages))]
    obj(1, b"<< /Type /Catalog /Pages 2 0 R >>")
    obj(2, f"<< /Type /Pages /Kids [{' '.join(f'{i} 0 R' for i in page_ids)}] /Count {len(pages)} >>".encode())
    obj(3, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    obj(4, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    for i, stream in enumerate(objs):
        obj(page_ids[i], f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] /Resources << /Font {fonts} >> /Contents {page_ids[i] + 1} 0 R >>".encode())
        obj(page_ids[i] + 1, f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream")
    xref = out.tell()
    offsets.sort()
    out.write(f"xref\n0 {len(offsets) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for _, o in offsets))
    out.write(f"trailer\n<< /Size {len(offsets) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


def picture(content: list) -> bytes:
    """The content as one PNG picture: what a screenshot of a page would be."""
    import pypdfium2
    doc = pypdfium2.PdfDocument(pdf(content, running=""))
    try:
        img = doc[0].render(scale=150 / 72).to_pil().convert("RGB")
    finally:
        doc.close()
    w, h = img.size
    img = img.crop((int(w * 0.06), int(h * 0.08), int(w * 0.94), int(h * 0.42)))      # the part of the page that holds the text
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def docx_with_picture(paragraphs: list[str], png: bytes) -> bytes:
    """A Word file with some paragraphs and one picture after the first of them."""
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    para = lambda s: f"<w:p><w:r><w:t>{s}</w:t></w:r></w:p>"      # noqa: E731
    pic = '<w:p><w:r><w:drawing><a:graphic><a:graphicData><a:blip r:embed="rId5"/></a:graphicData></a:graphic></w:drawing></w:r></w:p>'
    body = para(paragraphs[0]) + pic + "".join(para(s) for s in paragraphs[1:])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", f'<?xml version="1.0"?><w:document {w}><w:body>{body}</w:body></w:document>')
        z.writestr("word/_rels/document.xml.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId5" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/image1.png"/></Relationships>')
        z.writestr("word/media/image1.png", png)
    return buf.getvalue()


def pptx_with_picture(title: str, png: bytes) -> bytes:
    """A presentation of two slides: a title with one line of text, then a slide that is one picture."""
    ns = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    one = f'<p:sld {ns}><p:cSld><p:spTree><p:sp><p:nvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr><p:txBody><a:p><a:r><a:t>{title}</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>'
    two = f'<p:sld {ns}><p:cSld><p:spTree><p:pic><p:blipFill><a:blip r:embed="rId2"/></p:blipFill></p:pic></p:spTree></p:cSld></p:sld>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("ppt/slides/slide1.xml", one)
        z.writestr("ppt/slides/slide2.xml", two)
        z.writestr("ppt/slides/_rels/slide2.xml.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/shot.png"/></Relationships>')
        z.writestr("ppt/media/shot.png", png)
    return buf.getvalue()


def deck() -> bytes:
    """A presentation of three slides that has what real ones have: boxes placed out of their order in the file, a
    footer and a slide number, a group, a table, a diagram, a chart, speaker's notes, and a hidden slide."""
    ns = ('xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram" '
          'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"')
    text = lambda *lines: "<p:txBody>" + "".join(f"<a:p><a:r><a:t>{s}</a:t></a:r></a:p>" for s in lines) + "</p:txBody>"      # noqa: E731
    box = lambda y, x, *lines, ph="": (f'<p:sp><p:nvSpPr><p:nvPr>{f"<p:ph type={chr(34)}{ph}{chr(34)}/>" if ph else ""}</p:nvPr></p:nvSpPr>'      # noqa: E731
                                        + (f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/></a:xfrm></p:spPr>' if y is not None else "") + text(*lines) + "</p:sp>")
    slide = lambda body, hidden=False: f'<p:sld {ns}{" show=" + chr(34) + "0" + chr(34) if hidden else ""}><p:cSld><p:spTree>{body}</p:spTree></p:cSld></p:sld>'      # noqa: E731
    rel = lambda *items: ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'      # noqa: E731
                          + "".join(f'<Relationship Id="{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/{kind}" Target="{target}"/>' for i, kind, target in items) + "</Relationships>")
    one = slide(
        box(4000000, 500000, "A hold request is kept on the hold shelf for seven days.")          # lower on the slide, first in the file
        + box(None, 0, "Riverbend Library Network", ph="ftr") + box(None, 0, "7", ph="sldNum")
        + box(None, 0, "Holds at the branch desk", ph="title")
        + box(1500000, 500000, "The pickup notice tells a member that an item is ready.")           # higher on the slide, later in the file
        + '<p:grpSp><p:grpSpPr><a:xfrm><a:off x="500000" y="2600000"/></a:xfrm></p:grpSpPr>' + box(None, 0, "Courier run") + box(None, 0, "Branch desk") + "</p:grpSp>")
    two = slide(
        box(None, 0, "How a hold moves", ph="title")
        + '<p:graphicFrame><p:xfrm><a:off x="500000" y="1500000"/></p:xfrm><a:graphic><a:graphicData><dgm:relIds r:dm="rId3"/></a:graphicData></a:graphic></p:graphicFrame>'
        + '<p:graphicFrame><p:xfrm><a:off x="500000" y="3800000"/></p:xfrm><a:graphic><a:graphicData><c:chart r:id="rId4"/></a:graphicData></a:graphic></p:graphicFrame>'
        + '<p:graphicFrame><p:xfrm><a:off x="500000" y="5200000"/></p:xfrm><a:graphic><a:graphicData><a:tbl>'
          "<a:tr><a:tc><a:txBody><a:p><a:r><a:t>Step</a:t></a:r></a:p></a:txBody></a:tc><a:tc><a:txBody><a:p><a:r><a:t>Done by</a:t></a:r></a:p></a:txBody></a:tc></a:tr>"
          "<a:tr><a:tc><a:txBody><a:p><a:r><a:t>Shelf check</a:t></a:r></a:p></a:txBody></a:tc><a:tc><a:txBody><a:p><a:r><a:t>Branch desk</a:t></a:r></a:p></a:txBody></a:tc></a:tr>"
          "</a:tbl></a:graphicData></a:graphic></p:graphicFrame>")
    three = slide(box(None, 0, "Old fee table", ph="title") + box(1500000, 500000, "The stamp fee was dropped last year."), hidden=True)
    diagram = f'<dgm:dataModel {ns}><dgm:ptLst><dgm:pt><dgm:t><a:p><a:r><a:t>Hold request</a:t></a:r></a:p></dgm:t></dgm:pt><dgm:pt><dgm:t><a:p><a:r><a:t>Shelf check</a:t></a:r></a:p></dgm:t></dgm:pt><dgm:pt><dgm:t><a:p><a:r><a:t>Pickup notice</a:t></a:r></a:p></dgm:t></dgm:pt></dgm:ptLst></dgm:dataModel>'
    chart = (f'<c:chartSpace {ns}><c:chart><c:title><c:tx><c:rich><a:p><a:r><a:t>Holds per branch</a:t></a:r></a:p></c:rich></c:tx></c:title><c:plotArea><c:barChart><c:ser>'
             "<c:tx><c:strRef><c:strCache><c:pt><c:v>Open holds</c:v></c:pt></c:strCache></c:strRef></c:tx>"
             "<c:cat><c:strRef><c:strCache><c:pt><c:v>Mill Lane branch</c:v></c:pt><c:pt><c:v>Harbour branch</c:v></c:pt></c:strCache></c:strRef></c:cat>"
             "<c:val><c:numRef><c:numCache><c:pt><c:v>12</c:v></c:pt><c:pt><c:v>30</c:v></c:pt></c:numCache></c:numRef></c:val></c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>")
    notes = (f'<p:notes {ns}><p:cSld><p:spTree><p:sp><p:nvSpPr><p:nvPr><p:ph type="sldImg"/></p:nvPr></p:nvSpPr></p:sp>'
             + '<p:sp><p:nvSpPr><p:nvPr><p:ph type="body"/></p:nvPr></p:nvSpPr>' + text("A hold request is a request by a member to reserve an item that is on loan.", "Say that the courier run leaves twice a week.") + "</p:sp>"
             + '<p:sp><p:nvSpPr><p:nvPr><p:ph type="sldNum"/></p:nvPr></p:nvSpPr>' + text("1") + "</p:sp></p:spTree></p:cSld></p:notes>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("ppt/slides/slide1.xml", one)
        z.writestr("ppt/slides/slide2.xml", two)
        z.writestr("ppt/slides/slide3.xml", three)
        z.writestr("ppt/slides/_rels/slide1.xml.rels", rel(("rId2", "notesSlide", "../notesSlides/notesSlide1.xml")))
        z.writestr("ppt/slides/_rels/slide2.xml.rels", rel(("rId3", "diagramData", "../diagrams/data1.xml"), ("rId4", "chart", "../charts/chart1.xml")))
        z.writestr("ppt/notesSlides/notesSlide1.xml", notes)
        z.writestr("ppt/diagrams/data1.xml", diagram)
        z.writestr("ppt/charts/chart1.xml", chart)
    return buf.getvalue()


# sheets: one row per thing, with a column of descriptions and a column that repeats a few kinds
RECORDS = [
    ["Requests at the branch desk, spring"], [],
    ["Request no", "Member", "Request kind", "What happened", "Handled by", "Days open"],
    ["R-001", "M-2041", "Hold request", "The hold request was placed at the branch desk and the item sat on the hold shelf for six days.", "ana.lopez@example.org", "6"],
    ["R-002", "M-1187", "Fee waiver", "A fee waiver was granted by the branch manager because the overdue fee was raised in error.", "ben.okafor@example.org", "2"],
    ["R-003", "M-2041", "Interlibrary loan", "The interlibrary loan arrived with the courier run; a pickup notice was sent the same day.", "ana.lopez@example.org", "9"],
    ["R-004", "M-0930", "Hold request", "The pickup notice lapsed, so the hold request was closed and the item went back to the open shelves.", "ben.okafor@example.org", "8"],
    ["R-005", "M-0412", "Fee waiver", "The overdue fee had reached the replacement cost; the fee waiver covered half of it.", "cy.tran@example.org", "1"],
    ["R-006", "M-1187", "Lost item report", "A lost item report was opened sixty days after the due date and the replacement cost was charged.", "cy.tran@example.org", "30"],
    ["R-007", "M-3310", "Interlibrary loan", "The partner network refused the renewal of the interlibrary loan.", "ana.lopez@example.org", "4"],
    ["R-008", "M-0930", "Hold request", "Second hold request for the same item; the courier run brought it from the lending branch.", "ben.okafor@example.org", "5"],
]
FORM = [
    ["Check of the hold shelf"], [],
    ["Branch", "Harbour branch"], ["Checked by", "Ana Lopez"], ["Check date", "2031-03-04"], ["Shelf capacity", "40"],
    ["Hold period", "Seven days"], ["Finding", "Three items sat on the hold shelf past the hold period because no pickup notice had been sent."],
    ["Follow-up", "The branch manager reviews the pickup notice run every Monday."], ["Result", "Passed with remarks"],
]
GLOSS_SHEET = [
    ["Words of the branch desk"], ["Kept by the network board"], [],
    ["Term", "Definition", "Kept since"],
    ["Hold shelf", "The place in each branch where reserved items wait for their member.", "2029"],
    ["Courier run", "The van round that carries items between branches twice a week.", "2030"],
    ["Stack request", "An order for an item kept in the closed stacks.", "2030"],
]


def csv_of(rows: list[list[str]]) -> bytes:
    import csv as _csv
    out = io.StringIO()
    _csv.writer(out, delimiter=";").writerows(rows)
    return out.getvalue().encode("utf-8")


def xlsx_of(sheets: dict[str, list[list[str]]], hidden: tuple = ()) -> bytes:
    """A workbook with the given sheets; the ones named in `hidden` are hidden."""
    import openpyxl
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
        if name in hidden:
            ws.sheet_state = "hidden"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
