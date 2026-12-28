"""Turns a usage report into a PDF or an Excel file."""

from io import BytesIO

from fpdf import FPDF
from openpyxl import Workbook
from openpyxl.styles import Font

from report.repository import Count, Filters, UsageReport


def _describe(filters: Filters) -> str:
    period = f"{filters.first_day or 'the beginning'} to {filters.last_day or 'today'}"
    return f"Period: {period}. Topic: {filters.topic or 'all'}."


def _summary(report: UsageReport) -> list[Count]:
    return [
        Count(name="Questions asked", count=report.total_questions),
        Count(name="Not found in the materials", count=report.not_found),
        Count(name="Rated helpful", count=report.helpful),
        Count(name="Rated not helpful", count=report.not_helpful),
    ]


def _tables(report: UsageReport) -> list[tuple[str, str, list[Count]]]:
    """Title, name of the first column, and rows. Used by both formats."""
    return [
        ("Summary", "Measure", _summary(report)),
        ("Questions by topic", "Topic", report.by_topic),
        ("Tool usage", "Tool", report.by_tool),
        ("Questions by day", "Day", report.by_day),
    ]


def to_xlsx(report: UsageReport, filters: Filters) -> bytes:
    book = Workbook()
    book.remove(book.active)
    for title, heading, rows in _tables(report):
        sheet = book.create_sheet(title)
        sheet.append([heading, "Count"])
        for row in rows:
            sheet.append([row.name, row.count])
            # A topic starting with "=" must stay text, not become a formula
            sheet.cell(sheet.max_row, 1).data_type = "s"
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        sheet.column_dimensions["A"].width = 45
        sheet.freeze_panes = "A2"
    book["Summary"].append([])
    book["Summary"].append([_describe(filters)])
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def _printable(text: str) -> str:
    """The PDF's built-in font only has Latin letters. Others become "?"."""
    return text.encode("latin-1", "replace").decode("latin-1")


def to_pdf(report: UsageReport, filters: Filters) -> bytes:
    pdf = FPDF()
    pdf.set_title("Usage report")
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 18)
    pdf.cell(0, 10, "AI Course Assistant: usage report", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=10)
    pdf.multi_cell(0, 6, _printable(_describe(filters)), new_x="LMARGIN", new_y="NEXT")
    for title, heading, rows in _tables(report):
        pdf.ln(5)
        pdf.set_font("Helvetica", "B", 13)
        pdf.cell(0, 8, title, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", size=10)
        if not rows:
            pdf.cell(0, 7, "Nothing in this period.", new_x="LMARGIN", new_y="NEXT")
            continue
        with pdf.table(col_widths=(4, 1), text_align=("LEFT", "RIGHT")) as table:
            table.row([heading, "Count"])
            for row in rows:
                table.row([_printable(row.name), str(row.count)])
    return bytes(pdf.output())
