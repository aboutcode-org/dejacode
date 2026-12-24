#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

"""
Minimal OpenDocument Spreadsheet (.ods) writer: a single table of text cells.
Standard library only, so the module can be reused outside of DejaCode.

See https://docs.oasis-open.org/office/OpenDocument/v1.3/
"""

import io
import re
import zipfile
from xml.etree import ElementTree

MIMETYPE = "application/vnd.oasis.opendocument.spreadsheet"

MANIFEST = f"""<?xml version="1.0" encoding="UTF-8"?>
<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"
                   manifest:version="1.3">
  <manifest:file-entry manifest:full-path="/" manifest:media-type="{MIMETYPE}"/>
  <manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>
</manifest:manifest>
"""

DOCUMENT_ATTRIBUTES = {
    "xmlns:office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
    "xmlns:table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
    "xmlns:text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
    "office:version": "1.3",
}

# Characters not allowed in XML 1.0, even escaped
INVALID_XML_CHARACTER_REGEX = re.compile(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def add_cell(row_element, value):
    """Add `value` as a text cell to `row_element`."""
    cell_text = "" if value is None else str(value)
    cell_text = INVALID_XML_CHARACTER_REGEX.sub("\ufffd", cell_text)

    # The attribute keeps the exact value: whitespace can be collapsed in a paragraph
    cell_attributes = {"office:value-type": "string", "office:string-value": cell_text}
    cell = ElementTree.SubElement(row_element, "table:table-cell", cell_attributes)
    ElementTree.SubElement(cell, "text:p").text = cell_text


def get_content(title, rows):
    """Return the `content.xml` of a single `title` table, the first of `rows` being the headers."""
    document = ElementTree.Element("office:document-content", DOCUMENT_ATTRIBUTES)
    body = ElementTree.SubElement(document, "office:body")
    spreadsheet = ElementTree.SubElement(body, "office:spreadsheet")
    table = ElementTree.SubElement(spreadsheet, "table:table", {"table:name": title})
    column_attributes = {"table:number-columns-repeated": str(len(rows[0]))}
    ElementTree.SubElement(table, "table:table-column", column_attributes)

    for row in rows:
        row_element = ElementTree.SubElement(table, "table:table-row")
        for value in row:
            add_cell(row_element, value)

    return ElementTree.tostring(document, encoding="utf-8", xml_declaration=True)


def get_spreadsheet(title, rows):
    """Return the .ods file of a single `title` table, the first of `rows` being the headers."""
    file_output = io.BytesIO()
    with zipfile.ZipFile(file_output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        # The format requires the mimetype to be the first entry, stored uncompressed
        archive.writestr("mimetype", MIMETYPE, compress_type=zipfile.ZIP_STORED)
        archive.writestr("META-INF/manifest.xml", MANIFEST)
        archive.writestr("content.xml", get_content(title, rows))

    return file_output.getvalue()
