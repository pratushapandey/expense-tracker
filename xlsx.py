"""Writes a small Excel workbook without any extra library."""

import io
import re
import zipfile
from datetime import date
from xml.sax.saxutils import escape

TYPES = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
LINKS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE = "http://schemas.openxmlformats.org/package/2006"
# Styles: 0 plain, 1 bold heading, 2 rupees, 3 date.
STYLES = f'''{TYPES}<styleSheet xmlns="{MAIN}"><numFmts count="2"><numFmt numFmtId="164" formatCode="[$₹-4009]#,##0.00"/><numFmt numFmtId="165" formatCode="dd mmm yyyy"/></numFmts>
<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>
<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders>
<cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="4"><xf xfId="0"/><xf fontId="1" applyFont="1" xfId="0"/><xf numFmtId="164" applyNumberFormat="1" xfId="0"/><xf numFmtId="165" applyNumberFormat="1" xfId="0"/></cellXfs></styleSheet>'''


def cell(value, heading):
    if isinstance(value, int):  # paise
        return f'<c s="2"><v>{value / 100:.2f}</v></c>'
    if isinstance(value, date):
        return f'<c s="3"><v>{(value - date(1899, 12, 30)).days}</v></c>'
    # Written as text, so a note such as "=1+1" is never run as a formula.
    clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]", "", str(value))
    return f'<c t="inlineStr"{" s=" + chr(34) + "1" + chr(34) if heading else ""}><is><t xml:space="preserve">{escape(clean)}</t></is></c>'


def workbook(sheets):
    """sheets: {"Name": [heading row, row, ...]}. Whole numbers are paise."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as book:
        count = range(1, len(sheets) + 1)
        book.writestr("[Content_Types].xml", f'{TYPES}<Types xmlns="{PACKAGE}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                      + "".join(f'<Override PartName="/xl/worksheets/sheet{n}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for n in count) + "</Types>")
        book.writestr("_rels/.rels", f'{TYPES}<Relationships xmlns="{PACKAGE}/relationships"><Relationship Id="rId1" Type="{LINKS}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        book.writestr("xl/workbook.xml", f'{TYPES}<workbook xmlns="{MAIN}" xmlns:r="{LINKS}"><sheets>'
                      + "".join(f'<sheet name="{escape(name)}" sheetId="{n}" r:id="rId{n}"/>' for n, name in zip(count, sheets)) + "</sheets></workbook>")
        book.writestr("xl/_rels/workbook.xml.rels", f'{TYPES}<Relationships xmlns="{PACKAGE}/relationships">'
                      + "".join(f'<Relationship Id="rId{n}" Type="{LINKS}/worksheet" Target="worksheets/sheet{n}.xml"/>' for n in count)
                      + f'<Relationship Id="rId{len(sheets) + 1}" Type="{LINKS}/styles" Target="styles.xml"/></Relationships>')
        book.writestr("xl/styles.xml", STYLES)
        for n, rows in zip(count, sheets.values()):
            lines = "".join(f"<row>{''.join(cell(value, i == 0) for value in row)}</row>" for i, row in enumerate(rows))
            book.writestr(f"xl/worksheets/sheet{n}.xml", f'{TYPES}<worksheet xmlns="{MAIN}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols><col min="1" max="6" width="20" customWidth="1"/></cols><sheetData>{lines}</sheetData></worksheet>')
    return out.getvalue()
