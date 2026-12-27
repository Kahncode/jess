"""Invented files of each kind, made in code: what someone might add to Jess."""

import zipfile
from email.message import EmailMessage
from io import BytesIO

import openpyxl

_OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_TYPES = "application/vnd.openxmlformats-officedocument"
_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_P = f'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://a" xmlns:r="{_OFFICE}"'


def zipped(files: dict[str, str | bytes]) -> bytes:
    made = BytesIO()
    with zipfile.ZipFile(made, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return made.getvalue()


def links(**targets: str) -> str:
    """Each named by its kind: a digit after it tells two apart."""
    listed = "".join(
        f'<Relationship Id="{name}" Type="{_OFFICE}/{name.rstrip("0123456789")}" Target="{target}"/>'
        for name, target in targets.items()
    )
    return f'<Relationships xmlns="http://links">{listed}</Relationships>'


def _types(main: str, kind: str) -> str:
    return f'<Types xmlns="http://types"><Override PartName="/{main}" ContentType="{_TYPES}.{kind}.main+xml"/></Types>'


def word(body: str) -> bytes:
    """`body`: the XML of its paragraphs."""
    return zipped(
        {
            "[Content_Types].xml": _types("word/document.xml", "wordprocessingml.document"),
            "_rels/.rels": links(officeDocument="word/document.xml"),
            "word/_rels/document.xml.rels": links(footnotes="footnotes.xml"),
            "word/document.xml": f"<w:document {_W}><w:body>{body}</w:body></w:document>",
            "word/footnotes.xml": f"<w:footnotes {_W}>{paragraph('Without tax')}</w:footnotes>",
        }
    )


def paragraph(text: str) -> str:
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


def slides() -> bytes:
    def slide(text: str) -> str:
        return f"<p:sld {_P}><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:sld>"

    return zipped(
        {
            "[Content_Types].xml": _types("ppt/presentation.xml", "presentationml.presentation"),
            "_rels/.rels": links(officeDocument="ppt/presentation.xml"),
            # The second file is the first shown
            "ppt/presentation.xml": f'<p:presentation {_P}><p:sldId r:id="slide2"/><p:sldId r:id="slide1"/></p:presentation>',
            "ppt/_rels/presentation.xml.rels": links(slide1="slides/slide1.xml", slide2="slides/slide2.xml"),
            "ppt/slides/slide1.xml": slide("Thank you"),
            "ppt/slides/slide2.xml": slide("Our offer"),
            "ppt/slides/_rels/slide2.xml.rels": links(notesSlide="../notesSlides/notes1.xml"),
            "ppt/notesSlides/notes1.xml": slide("Say hello first"),
        }
    )


def workbook() -> bytes:
    book, made = openpyxl.Workbook(), BytesIO()
    assert book.active is not None
    book.active.title = "Budget"
    book.active.append(["Rent", 950.5])
    book.active.append([None, "Zürich"])
    book.save(made)
    return made.getvalue()


def pdf(*pages: str | None, protect: str | None = None) -> bytes:
    """Each page with its text; None: a black square alone, as a scan has no text."""
    from pypdf import PdfReader, PdfWriter  # noqa: PLC0415

    count = len(pages)
    objects = [
        "<</Type/Catalog/Pages 2 0 R>>",
        f"<</Type/Pages/Count {count}/Kids[{' '.join(f'{4 + 2 * at} 0 R' for at in range(count))}]>>",
        "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    for at, text in enumerate(pages):
        drawn = "50 50 100 100 re f" if text is None else f"BT /F 24 Tf 20 100 Td ({text}) Tj ET"
        objects += [
            f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]/Resources<</Font<</F 3 0 R>>>>/Contents {5 + 2 * at} 0 R>>",
            f"<</Length {len(drawn)}>>stream\n{drawn}\nendstream",
        ]
    made, starts = b"%PDF-1.4\n", []
    for number, each in enumerate(objects, start=1):
        starts.append(len(made))
        made += f"{number} 0 obj\n{each}\nendobj\n".encode()
    table = "".join(f"{start:010} 00000 n \n" for start in starts)
    size = len(objects) + 1
    made += f"xref\n0 {size}\n0000000000 65535 f \n{table}trailer<</Size {size}/Root 1 0 R>>\nstartxref\n{len(made)}\n%%EOF".encode()
    if protect is None:
        return made
    writer, out = PdfWriter(PdfReader(BytesIO(made))), BytesIO()
    writer.encrypt(protect, algorithm="AES-256")
    writer.write(out)
    return out.getvalue()


def email(*attached: tuple[str, bytes]) -> bytes:
    message = EmailMessage()
    message["From"], message["To"] = "Ada Example <ada@example.com>", "sam@example.org"
    message["Subject"], message["Date"] = "The offer for Zürich", "Tue, 05 Jan 2027 10:00:00 +0100"
    message.set_content("Here it is.\n")
    message.add_alternative("<p>Here it is, in HTML.</p>", subtype="html")
    for name, content in attached:
        # What it says of its type is of no use
        message.add_attachment(content, maintype="application", subtype="x-anything", filename=name)
    return message.as_bytes()
