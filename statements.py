"""Reads bank and UPI statements: CSV, Excel (.xlsx), PDF or pasted text. Nothing is saved here."""

import csv
import io
import re
import zipfile
from datetime import date, datetime, timedelta
from xml.etree import ElementTree

MAX_ROWS = 500
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"
FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d-%m-%y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y", "%d %b %y",
           "%b %d %Y", "%B %d %Y")
HEADINGS = {
    "date": ("date", "txn date", "transaction date", "tran date", "value date", "date time", "date and time"),
    "out": ("debit", "withdrawal", "withdrawals", "withdrawal amt", "withdrawal amount", "debit amount", "paid out", "dr", "dr amount"),
    "in": ("credit", "deposit", "deposits", "deposit amt", "deposit amount", "credit amount", "paid in", "cr", "cr amount"),
    "amount": ("amount", "transaction amount", "txn amount"),
    "type": ("type", "dr cr", "cr dr", "debit credit", "transaction type", "txn type"),
    "name": ("description", "narration", "particulars", "transaction details", "details", "transaction remarks", "remarks",
             "name", "paid to", "to", "merchant", "note", "comment", "activity"),
}


class Unreadable(Exception):
    """The message is shown to the person who chose the file."""


def read_date(text):
    if isinstance(text, (int, float)) or re.fullmatch(r"\d{5}(\.\d+)?", str(text).strip()):
        return date(1899, 12, 30) + timedelta(days=int(float(text)))  # how Excel stores dates
    text = re.sub(r"[T ,]*\d{1,2}:\d{2}.*$", "", str(text).strip())
    text = re.sub(r"\s+", " ", re.sub(r"(?<=[A-Za-z])-|-(?=[A-Za-z])|,", " ", text)).strip()
    text = re.sub(r"\bSept\b", "Sep", text)
    for pattern in FORMATS:
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            pass
    return None


def read_money(text):
    """(paise, sign) where sign is "in", "out" or None when the text doesn't say."""
    text = str(text).strip()
    match = re.search(r"\d[\d,]*(?:\.\d+)?", text)
    if not match:
        return 0, None
    paise = round(float(match[0].replace(",", "")) * 100)
    if re.search(r"\bcr\b", text, re.I) or text.startswith("+"):
        return paise, "in"
    if re.search(r"\bdr\b", text, re.I) or re.match(r"[₹RsINR.\s]*-|\(", text):
        return paise, "out"
    return paise, None


def tidy_name(text):
    """Shorten "UPI-SWIGGY-swiggy@ybl-HDFC0001-4123456789-Payment" to "SWIGGY"."""
    text = re.sub(r"\s+", " ", str(text)).strip()
    parts = [part.strip() for part in re.split(r"[-/]", text)]
    if len(parts) > 2 and re.fullmatch(r"upi|neft|imps|rtgs|pos|ach|nach|upiout|upiar", parts[0], re.I):
        skip = r"upi|dr|cr|p2m|p2a|neft|imps|\d*|[a-z]{4}0\w{6}"
        text = next((part for part in parts[1:] if not re.fullmatch(skip, part, re.I) and not re.fullmatch(r"[A-Z]*\d{6,}", part)), text)
    return text[:80]


def from_table(table):
    """Find the heading row, then read the rows under it."""
    for start, line in enumerate(table[:60]):
        names = [re.sub(r"[^a-z]+", " ", re.sub(r"\(.*?\)", "", str(cell).lower())).strip() for cell in line]
        columns = {}
        for field, options in HEADINGS.items():
            place = next((names.index(option) for option in options if option in names), None)
            if place is not None:
                columns[field] = place
        if "date" in columns and columns.keys() & {"out", "in", "amount"}:
            break
    else:
        raise Unreadable("We couldn't find the date and amount columns in that file.")

    rows = []
    for line in table[start + 1:]:
        def cell(field):
            place = columns.get(field)
            return line[place] if place is not None and place < len(line) else ""
        day = read_date(cell("date"))
        if not day:
            continue
        out, into = read_money(cell("out"))[0], read_money(cell("in"))[0]
        if "amount" in columns and not (out or into):
            paise, sign = read_money(cell("amount"))
            kind = str(cell("type")).lower()
            if re.search(r"\bcr|credit|received|deposit", kind):
                sign = "in"
            elif re.search(r"\bdr|debit|paid|sent|withdraw", kind):
                sign = "out"
            # Card exports often list plain spending with no sign at all.
            out, into = (0, paise) if sign == "in" else (paise, 0)
        if out or into:
            rows.append({"date": day.isoformat(), "name": tidy_name(cell("name")), "amount": out or into, "kind": "out" if out else "in"})
    return rows


def from_text(text):
    """UPI app statements: each payment starts with a date and says "Paid to" or "Received from"."""
    starts = [match.start() for match in re.finditer(
        rf"\b(?:\d{{1,2}}\s+{MONTH},?\s+\d{{4}}|{MONTH}\s+\d{{1,2}},?\s+\d{{4}}|\d{{1,2}}[/-]\d{{1,2}}[/-]\d{{4}})\b", text, re.I)]
    rows = []
    for start, end in zip(starts, starts[1:] + [len(text)]):
        block = text[start:end]
        when = re.match(rf"\d{{1,2}}\s+{MONTH},?\s+\d{{4}}|{MONTH}\s+\d{{1,2}},?\s+\d{{4}}|\d{{1,2}}[/-]\d{{1,2}}[/-]\d{{4}}", block, re.I)
        day = when and read_date(when[0])
        who = re.search(r"\b(paid to|payment to|sent to|money sent to|received from|payment from)\s*:?\s+(.+?)"
                        r"(?=\s*(?:\n|₹|\bRs\.?\s*\d|\bINR\b|\bDEBIT\b|\bCREDIT\b|\bUPI\b|\bTransaction ID\b|$))", block, re.I)
        money = re.search(r"(?:₹|\bRs\.?|\bINR)\s*(\d[\d,]*(?:\.\d{1,2})?)", block, re.I)
        if day and who and money:
            rows.append({"date": day.isoformat(), "name": who[2].strip()[:80], "amount": read_money(money[1])[0],
                         "kind": "in" if "from" in who[1].lower() else "out"})
    return rows


def from_xlsx(data):
    space = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as book:
            if sum(part.file_size for part in book.infolist()) > 40_000_000:
                raise Unreadable("That spreadsheet is too large. Export fewer months.")
            names = book.namelist()
            shared = []
            if "xl/sharedStrings.xml" in names:
                shared = ["".join(node.text or "" for node in item.iter(space + "t"))
                          for item in ElementTree.fromstring(book.read("xl/sharedStrings.xml"))]
            sheet = min(name for name in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name))
            table = []
            for line in ElementTree.fromstring(book.read(sheet)).iter(space + "row"):
                cells = []
                for cell in line.iter(space + "c"):
                    letters = re.match(r"[A-Z]{1,3}", cell.get("r", ""))
                    place = 0
                    for letter in letters[0] if letters else "":
                        place = place * 26 + ord(letter) - 64
                    if place > 200:
                        break
                    cells += [""] * (place - 1 - len(cells))
                    value = cell.findtext(space + "v") or "".join(node.text or "" for node in cell.iter(space + "t"))
                    cells.append(shared[int(value)] if cell.get("t") == "s" and value else value)
                table.append(cells)
            return table
    except (zipfile.BadZipFile, ElementTree.ParseError, ValueError, KeyError, IndexError, RuntimeError):
        raise Unreadable("That Excel file couldn't be opened. Save it as CSV and try again.") from None


def from_pdf(data, password):
    from pypdf import PdfReader
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(password):
            raise Unreadable("That PDF is locked. Type its password and choose the file again.")
        if len(reader.pages) > 80:
            raise Unreadable("That PDF is over 80 pages. Export fewer months.")
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except Unreadable:
        raise
    except Exception:  # damaged PDFs fail in many different ways
        raise Unreadable("That PDF couldn't be read. Copy its text and paste it instead.") from None


def read(filename="", data=b"", text="", password=""):
    """Return payments, newest first, as dicts with date, name, amount and kind ("in" or "out")."""
    ending = filename.lower().rsplit(".", 1)[-1]
    if data[:4] == b"%PDF":
        rows = from_text(from_pdf(data, password))
    elif data[:2] == b"PK":
        rows = from_table(from_xlsx(data))
    elif ending == "xls":
        raise Unreadable("Old .xls files can't be read. Open it in Excel and save it as CSV or .xlsx.")
    else:
        if data:
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = data.decode("cp1252", "replace")
        rows = from_text(text)
        if not rows:
            counts = {mark: text.count(mark) for mark in ",;\t|"}
            rows = from_table(list(csv.reader(io.StringIO(text), delimiter=max(counts, key=counts.get))))
    today = date.today().isoformat()
    rows = [row for row in rows if 0 < row["amount"] <= 10_000_000_00 and "2000-01-01" <= row["date"] <= today]
    if not rows:
        raise Unreadable("We couldn't find any payments in that. A CSV file from your bank works best.")
    return sorted(rows, key=lambda row: row["date"], reverse=True)
