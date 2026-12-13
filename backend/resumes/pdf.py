from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FONTS = Path(__file__).with_name("fonts")
pdfmetrics.registerFont(TTFont("ResumeRegular", FONTS / "DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("ResumeBold", FONTS / "DejaVuSans-Bold.ttf"))

BODY = ParagraphStyle("CV", fontName="ResumeRegular", fontSize=9.6, leading=14, spaceAfter=4)
TITLE = ParagraphStyle("CV name", parent=BODY, fontName="ResumeBold", fontSize=21, leading=26,
                       textColor=colors.HexColor("#4a0d10"), spaceAfter=7)
SECTION = ParagraphStyle("CV section", parent=BODY, fontName="ResumeBold",
                         textColor=colors.HexColor("#7a1c22"), spaceBefore=11, keepWithNext=True)
ENTRY = ParagraphStyle("CV entry", parent=BODY, fontName="ResumeBold", spaceBefore=4)
BULLET = ParagraphStyle("CV bullet", parent=BODY, leftIndent=13, firstLineIndent=-10)
META = ParagraphStyle("CV meta", parent=BODY, textColor=colors.HexColor("#555555"))


def render_pdf(data, photo):
    stream = BytesIO()
    story = []

    def add(text, style=BODY):
        if text:
            safe_text = escape(text).replace("\n", "<br/>")
            story.append(Paragraph(safe_text, style))

    add(data["name"], TITLE)
    add(data["role"], ENTRY)
    add(" · ".join(data[key] for key in ("location", "phone", "email") if data[key]), META)
    if photo:
        image = Image(BytesIO(bytes(photo)), width=66, height=66, kind="proportional")
        header = Table([[image, story]], colWidths=[82, A4[0] - 88 - 82])
        header.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                   ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        story = [header]
    if story:
        story.append(Spacer(1, 8))

    for section in data["sections"]:
        add(section["heading"], SECTION)
        layout = section["layout"]
        if layout == "tags":
            add(" · ".join(entry["title"] for entry in section["entries"]))
            continue

        for entry in section["entries"]:
            if layout == "levels":
                add(" · ".join(filter(None, (entry["title"], entry["subtitle"]))))
            elif layout == "list":
                add(f"• {entry['title']}", BULLET)
            elif layout in {"text", "note"}:
                add(entry["description"])
            else:
                add(entry["period"], META)
                add(entry["title"], ENTRY)
                add(entry["subtitle"], META)
                add(entry["description"])
                for line in entry["bullets"]:
                    add(f"• {line}", BULLET)

    SimpleDocTemplate(
        stream, pagesize=A4, leftMargin=44, rightMargin=44, topMargin=40, bottomMargin=40,
        title=data["name"] or "CV",
    ).build(story)
    return stream.getvalue()
