"""
J.L. FinCore web layer - file format conversion (beyond the CBSE syllabus).

CSV is the one format the application really works with:

    Import:  uploaded file -> checked -> converted to CSV text -> core/analysis.py validates it
    Export:  database rows -> core/analysis.py makes CSV text  -> converted to the chosen format

So there is only one set of validation rules and one set of data-processing
code, however many file formats are supported. Uploaded files stay in memory:
they are never saved to disk and never executed.
"""

import io
import json
import textwrap
import zipfile

import numpy as np
import pandas as pd
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_UNZIPPED_BYTES = 50 * 1024 * 1024  # protects against "zip bomb" Excel files
SUPPORTED_IMPORTS = ".csv, .tsv, .xlsx, .xls, .json, .npy"
MISSING_EXCEL_TOOLS = ("Excel files need extra software that is not installed yet. "
                       "Run: pip install -r requirements.txt, then restart the app.")

IMPORT_TEMPLATE = """# J.L. FinCore import template. Lines starting with # are instructions and are ignored.
# Replace the example rows below with your own records. Keep the heading row exactly as it is.
# REQUIRED columns: transaction_name / amount / transaction_type / transaction_date
# OPTIONAL columns: transaction_time / description (leave empty if not needed)
# transaction_name: up to 100 characters
# amount: a positive number with at most 2 decimal places. Example: 1250.50
# transaction_type: income or expense
# transaction_date: YYYY-MM-DD. Example: 2026-10-31
# transaction_time: 24-hour HH:MM. Example: 18:30. If empty 00:00 is used
# description: up to 500 characters
transaction_name,amount,transaction_type,transaction_date,transaction_time,description
Monthly salary,52000.00,income,2026-10-01,09:00,Example of an income record
Groceries,1840.50,expense,2026-10-02,18:30,Example of an expense record
Bus pass,450,expense,2026-10-03,,Example with no time
"""


# ---------------------------------------------------------------------------
# Import: any supported file -> CSV text
# ---------------------------------------------------------------------------

def _decode_text(data):
    """Turn uploaded bytes into text, or reject the file if it is not text."""
    if b"\x00" in data:
        raise ValueError("This file does not contain plain text. Check that it is really the type its name says.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")  # how Excel usually saves CSV files


def _without_instruction_lines(text):
    """Drop the lines of the template that start with # ."""
    lines = [line for line in text.splitlines() if not line.lstrip('"').startswith("#")]
    return "\n".join(lines) + "\n"


def _table_to_csv(table):
    if table.empty:
        raise ValueError("The file has no records.")
    return table.to_csv(index=False)


def _read_csv(data):
    text = _without_instruction_lines(_decode_text(data))
    if text.strip() == _without_instruction_lines(IMPORT_TEMPLATE).strip():
        raise ValueError("This is the unchanged template. Replace the example rows with your own records first.")
    return text


def _read_tsv(data):
    text = _without_instruction_lines(_decode_text(data))
    try:
        table = pd.read_csv(io.StringIO(text), sep="\t", dtype=str, keep_default_na=False)
    except (pd.errors.ParserError, pd.errors.EmptyDataError):
        raise ValueError("The file could not be read as tab-separated data.")
    return _table_to_csv(table)


def _excel_sheet_to_csv(file, engine):
    """Read the first sheet. The first row that is not an instruction is the heading."""
    try:
        sheet = pd.read_excel(file, engine=engine, header=None, dtype=str, keep_default_na=False)
    except ImportError:
        raise ValueError(MISSING_EXCEL_TOOLS)
    except Exception:  # the Excel libraries raise many error types for damaged files
        raise ValueError("The Excel file could not be read. It may be damaged or password protected.")

    is_instruction = sheet[0].astype(str).str.startswith("#")
    sheet = sheet[~is_instruction]
    if len(sheet) < 2:
        raise ValueError("The file has no records.")
    # Excel stores dates with a time part: keep only the date when the time is midnight.
    sheet = sheet.replace(r"^(\d{4}-\d{2}-\d{2}) 00:00:00$", r"\1", regex=True)
    table = pd.DataFrame(sheet.iloc[1:].values, columns=sheet.iloc[0].values)
    return _table_to_csv(table)


def _read_xlsx(data):
    if not data.startswith(b"PK\x03\x04"):
        raise ValueError("This file is not a real .xlsx workbook.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            parts = archive.infolist()
    except zipfile.BadZipFile:
        raise ValueError("The Excel file is damaged.")
    names = [part.filename for part in parts]
    if "xl/workbook.xml" not in names:
        raise ValueError("This file is not a real .xlsx workbook.")
    if "xl/vbaProject.bin" in names:
        raise ValueError("Workbooks containing macros are not accepted.")
    if sum(part.file_size for part in parts) > MAX_UNZIPPED_BYTES:
        raise ValueError("The Excel file is too large once unpacked.")
    return _excel_sheet_to_csv(io.BytesIO(data), "openpyxl")


def _read_xls(data):
    if not data.startswith(b"\xd0\xcf\x11\xe0"):
        raise ValueError("This file is not a real .xls workbook.")
    return _excel_sheet_to_csv(io.BytesIO(data), "xlrd")


def _read_json(data):
    try:
        content = json.loads(_decode_text(data))
    except (json.JSONDecodeError, RecursionError):
        raise ValueError("The file is not valid JSON.")
    if isinstance(content, dict):
        content = content.get("transactions")
    if not isinstance(content, list) or not all(isinstance(item, dict) for item in content):
        raise ValueError('The JSON must be a list of records, or an object with a "transactions" list. '
                         'Example: [{"transaction_name": "Rent", "amount": 15000, ...}]')
    rows = []
    for item in content:
        row = {}
        for key, value in item.items():
            if isinstance(value, (dict, list)):
                raise ValueError(f'The value of "{key}" must be a single value, not a list or object.')
            row[key] = "" if value is None else str(value)
        rows.append(row)
    return _table_to_csv(pd.DataFrame(rows, dtype=object).fillna(""))


def _read_npy(data):
    """Accept only arrays that are clearly tables: named fields, or a 2-D text
    array whose first row holds the headings. allow_pickle=False means an
    uploaded file can never run code."""
    not_a_table = ("This NumPy file does not hold a table. Use a structured array with named fields, "
                   "or a 2-D text array whose first row holds the column headings.")
    file = io.BytesIO(data)
    try:
        version = np.lib.format.read_magic(file)
        if version == (1, 0):
            shape, _, dtype = np.lib.format.read_array_header_1_0(file)
        elif version == (2, 0):
            shape, _, dtype = np.lib.format.read_array_header_2_0(file)
        else:
            raise ValueError("This NumPy file version is not supported.")
        if dtype.hasobject:
            raise ValueError("NumPy files containing Python objects are not accepted, because they are unsafe.")
        if int(np.prod(shape)) * dtype.itemsize > len(data):
            raise ValueError("The NumPy file is damaged: it is smaller than its header says.")
        file.seek(0)
        array = np.load(file, allow_pickle=False)
    except ValueError as problem:
        if "NumPy file" in str(problem):
            raise
        raise ValueError("This is not a valid NumPy .npy file.")
    except (OSError, EOFError, MemoryError):
        raise ValueError("This is not a valid NumPy .npy file.")

    if array.dtype.names and array.ndim == 1:
        table = {}
        for name in array.dtype.names:
            if array[name].ndim != 1:
                raise ValueError(not_a_table)
            table[name] = array[name].astype(str)
        return _table_to_csv(pd.DataFrame(table))
    if array.ndim == 2 and array.dtype.kind in "US" and array.shape[0] >= 1:
        text = array.astype(str)
        return _table_to_csv(pd.DataFrame(text[1:], columns=text[0]))
    raise ValueError(not_a_table)


IMPORT_READERS = {".csv": _read_csv, ".tsv": _read_tsv, ".xlsx": _read_xlsx,
                  ".xls": _read_xls, ".json": _read_json, ".npy": _read_npy}


def upload_to_csv(filename, data):
    """Check an uploaded file and return its contents as CSV text.
    Raises ValueError with a message the user can understand."""
    extension = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension not in IMPORT_READERS:
        raise ValueError(f"This file type is not supported. Please upload one of: {SUPPORTED_IMPORTS}.")
    if not data:
        raise ValueError("The file is empty.")
    return IMPORT_READERS[extension](data)


# ---------------------------------------------------------------------------
# Export: CSV text -> the chosen format
# ---------------------------------------------------------------------------

def _csv_table(csv_text):
    return pd.read_csv(io.StringIO(csv_text.lstrip("﻿")), dtype=str, keep_default_na=False)


def _to_tsv(csv_text):
    return _csv_table(csv_text).to_csv(sep="\t", index=False).encode("utf-8")


def _to_json(csv_text):
    records = _csv_table(csv_text).to_dict("records")
    for record in records:
        record["Transaction ID"] = int(record["Transaction ID"])
        record["Amount"] = float(record["Amount"])
    return json.dumps(records, ensure_ascii=False, indent=2).encode("utf-8")


def _to_xlsx(csv_text):
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except ImportError:
        raise ValueError(MISSING_EXCEL_TOOLS)

    table = _csv_table(csv_text)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Transactions"
    sheet.append(list(table.columns))
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for row in table.itertuples(index=False):
        values = list(row)
        values[0] = int(values[0])    # Transaction ID
        values[2] = float(values[2])  # Amount
        sheet.append(values)
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"  # text starting with "=" must never become a formula
    for column, width in zip("ABCDEFG", (15, 32, 14, 10, 12, 8, 60)):
        sheet.column_dimensions[column].width = width

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


PDF_COLUMNS = [("Transaction ID", 0.04, 8), ("Name", 0.10, 28), ("Amount", 0.36, 14), ("Type", 0.40, 8),
               ("Date", 0.47, 11), ("Time", 0.56, 6), ("Description", 0.62, 52)]
PDF_LINE_HEIGHT = 0.021
PDF_TOP = 0.86
PDF_BOTTOM = 0.07


def _new_pdf_page(subtitle, page_number):
    page = Figure(figsize=(11.69, 8.27), facecolor="white")
    page.text(0.04, 0.945, "J.L. FinCore", fontsize=16, fontweight="bold", color="#111111", parse_math=False)
    page.text(0.04, 0.915, subtitle, fontsize=9.5, color="#444444", parse_math=False)
    page.text(0.96, 0.03, f"Page {page_number}", fontsize=8.5, color="#444444", ha="right")
    for heading, x, _ in PDF_COLUMNS:
        align = "right" if heading == "Amount" else "left"
        position = x + 0.03 if heading == "Amount" else x
        label = "ID" if heading == "Transaction ID" else heading
        page.text(position, 0.885, label, fontsize=9, fontweight="bold", color="#111111", ha=align)
    page.add_artist(_line(0.875))
    return page


def _line(y):
    from matplotlib.lines import Line2D
    return Line2D([0.04, 0.96], [y, y], color="#999999", linewidth=0.7)


def build_pdf_pages(csv_text, subtitle):
    """Lay the records out as a table; long text wraps and rows flow across pages."""
    table = _csv_table(csv_text)
    pages = []
    page = _new_pdf_page(subtitle, 1)
    y = PDF_TOP
    for record in table.to_dict("records"):
        cells = {}
        for heading, _, width in PDF_COLUMNS:
            cells[heading] = textwrap.wrap(record[heading], width=width) or [""]
        lines_needed = max(len(lines) for lines in cells.values())
        if y - lines_needed * PDF_LINE_HEIGHT < PDF_BOTTOM:
            pages.append(page)
            page = _new_pdf_page(subtitle, len(pages) + 1)
            y = PDF_TOP
        for heading, x, _ in PDF_COLUMNS:
            for number, line in enumerate(cells[heading]):
                align = "right" if heading == "Amount" else "left"
                position = x + 0.03 if heading == "Amount" else x
                page.text(position, y - (number + 1) * PDF_LINE_HEIGHT, line, fontsize=8.5,
                          color="#111111", ha=align, parse_math=False)
        y -= lines_needed * PDF_LINE_HEIGHT + 0.007
    pages.append(page)
    return pages


def _to_pdf(csv_text, subtitle):
    buffer = io.BytesIO()
    with PdfPages(buffer) as pdf:
        for page in build_pdf_pages(csv_text, subtitle):
            pdf.savefig(page)
    return buffer.getvalue()


EXPORT_FORMATS = {
    "csv": ("CSV (.csv)", "csv", "text/csv; charset=utf-8"),
    "xlsx": ("Excel (.xlsx)", "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "json": ("JSON (.json)", "json", "application/json; charset=utf-8"),
    "tsv": ("TSV (.tsv)", "tsv", "text/tab-separated-values; charset=utf-8"),
    "pdf": ("PDF (.pdf)", "pdf", "application/pdf"),
}


def convert_export(csv_text, export_format, subtitle):
    """Turn the canonical CSV text into the bytes of the chosen file format."""
    if export_format == "csv":
        return csv_text.encode("utf-8")
    if export_format == "xlsx":
        return _to_xlsx(csv_text)
    if export_format == "json":
        return _to_json(csv_text)
    if export_format == "tsv":
        return _to_tsv(csv_text)
    return _to_pdf(csv_text, subtitle)
