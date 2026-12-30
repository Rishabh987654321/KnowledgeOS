"""Made-up documents that look like real ones, built when a test needs them."""

import io
import zipfile
from datetime import date

from docx import Document
from openpyxl import Workbook
from PIL import Image
from reportlab.lib import pagesizes, pdfencrypt
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

FILLER = (
    "Managers approve requests within three working days. If a request is refused, the reason is"
    " given in writing and the employee may ask for a review. "
)


def handbook_pdf(*, password: str | None = None) -> bytes:
    """Three pages. Annual leave is on page 2 and remote work on page 3."""
    styles = getSampleStyleSheet()
    body = styles["BodyText"]
    buffer = io.BytesIO()
    encrypt = pdfencrypt.StandardEncryption(password) if password else None
    SimpleDocTemplate(buffer, pagesize=pagesizes.A4, encrypt=encrypt).build(
        [
            Paragraph("Employee Handbook", styles["Title"]),
            Paragraph("Welcome to Northwind. This handbook explains how we work.", body),
            Paragraph(FILLER * 4, body),
            PageBreak(),
            Paragraph("Leave Policy", styles["Heading1"]),
            Paragraph("Annual Leave", styles["Heading2"]),
            Paragraph("Employees receive twenty working days of annual leave each year.", body),
            Spacer(1, 12),
            Paragraph(FILLER * 5, body),
            Paragraph("Sick Leave", styles["Heading2"]),
            Paragraph("A doctor's note is needed after three days of sick leave.", body),
            PageBreak(),
            Paragraph("Remote Work", styles["Heading1"]),
            Paragraph("Staff may work remotely up to three days a week.", body),
        ]
    )
    return buffer.getvalue()


def scanned_pdf() -> bytes:
    buffer = io.BytesIO()
    canvas = Canvas(buffer)
    canvas.drawImage(ImageReader(Image.new("RGB", (200, 200), "white")), 50, 50)
    canvas.drawString(50, 20, "1")
    canvas.save()
    return buffer.getvalue()


def policy_docx() -> bytes:
    document = Document()
    document.add_heading("Travel Policy", 0)
    document.add_paragraph("This policy applies to all staff.")
    document.add_heading("Expenses", 1)
    document.add_paragraph("Keep every receipt.", style="List Bullet")
    table = document.add_table(rows=3, cols=2)
    for row, cells in enumerate([("City", "Daily limit"), ("London", "90"), ("Paris", "85")]):
        for column, value in enumerate(cells):
            table.cell(row, column).text = value
    document.add_heading("Flights", 2)
    document.add_paragraph("Book economy class for flights under six hours.")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def budget_xlsx(rows: int = 3) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Marketing"
    sheet["A1"] = "Budget 2026"
    sheet.append([])
    sheet.append(["Item", "Approved", "Cost", "Due"])
    for number in range(rows):
        sheet.append([f"Campaign {number + 1}", True, 1250.5 + number, date(2026, 3, 1)])
    hidden = workbook.create_sheet("Drafts")
    hidden.append(["secret", "draft"])
    hidden.sheet_state = "hidden"
    workbook.create_sheet("Empty")
    notes = workbook.create_sheet("Notes")
    notes.append(["Prices exclude tax."])
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def zip_bomb(main_part: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<x/>")
        archive.writestr(main_part, b"0" * (201 * 1024 * 1024))
    return buffer.getvalue()


HANDBOOK_MARKDOWN = """---
owner: People team
---
# Leave Policy

Everyone can take leave.

## Annual Leave

Employees receive twenty days.
Ask your manager first.

- Book early
- Tell your team

| Years | Days |
|---|---|
| 1 | 20 |
| 5 | 25 |

## Codes

```
LEAVE-20

LEAVE-25
```
"""
