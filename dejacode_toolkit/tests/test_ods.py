#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import io
import zipfile

from django.test import SimpleTestCase

from dejacode_toolkit import ods
from dejacode_toolkit.tests import load_ods_rows


class ODSTestCase(SimpleTestCase):
    def test_ods_get_spreadsheet_archive(self):
        spreadsheet = ods.get_spreadsheet("Report", [["name"]])

        with zipfile.ZipFile(io.BytesIO(spreadsheet)) as archive:
            entries = archive.infolist()
            mimetype = archive.read("mimetype").decode()

        expected = ["mimetype", "META-INF/manifest.xml", "content.xml"]
        self.assertEqual(expected, [entry.filename for entry in entries])
        self.assertEqual("application/vnd.oasis.opendocument.spreadsheet", mimetype)
        # The file type is read from the first bytes: no compression, no extra field
        self.assertEqual(zipfile.ZIP_STORED, entries[0].compress_type)
        self.assertEqual(b"", entries[0].extra)

    def test_ods_get_content(self):
        content = ods.get_content('A & "B"', [["<b>", "line1\nline2"], ["", None]])
        expected = (
            "<?xml version='1.0' encoding='utf-8'?>\n"
            "<office:document-content"
            ' xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"'
            ' xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"'
            ' xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"'
            ' office:version="1.3">'
            "<office:body><office:spreadsheet>"
            '<table:table table:name="A &amp; &quot;B&quot;">'
            '<table:table-column table:number-columns-repeated="2" />'
            "<table:table-row>"
            '<table:table-cell office:value-type="string" office:string-value="&lt;b&gt;">'
            "<text:p>&lt;b&gt;</text:p>"
            "</table:table-cell>"
            '<table:table-cell office:value-type="string" office:string-value="line1&#10;line2">'
            "<text:p>line1\nline2</text:p>"
            "</table:table-cell>"
            "</table:table-row>"
            "<table:table-row>"
            '<table:table-cell office:value-type="string" office:string-value=""><text:p />'
            "</table:table-cell>"
            '<table:table-cell office:value-type="string" office:string-value=""><text:p />'
            "</table:table-cell>"
            "</table:table-row>"
            "</table:table>"
            "</office:spreadsheet></office:body></office:document-content>"
        )
        self.assertEqual(expected, content.decode())

    def test_ods_get_spreadsheet_cell_values(self):
        values = [
            (None, ""),
            ("", ""),
            (0, "0"),
            (9.5, "9.5"),
            ("0012", "0012"),
            ("=1+1", "=1+1"),
            ("  two  spaces ", "  two  spaces "),
            ("tab\there", "tab\there"),
            ("line1\n\nline3", "line1\n\nline3"),
            ("é漢😀", "é漢😀"),
            ("page\x0cbreak", "page\ufffdbreak"),
            ("\x00\x1b\ud800\ufffe", "\ufffd\ufffd\ufffd\ufffd"),
            ("</text:p><x>&amp;", "</text:p><x>&amp;"),
        ]
        for value, expected in values:
            with self.subTest(value=value):
                spreadsheet = ods.get_spreadsheet("Report", [[value]])
                self.assertEqual([[expected]], load_ods_rows(spreadsheet))
