#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import io
import zipfile
from xml.etree import ElementTree

ODS_NAMESPACES = {
    "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
    "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
}
ODS_STRING_VALUE = f"{{{ODS_NAMESPACES['office']}}}string-value"


def load_ods_rows(ods_content):
    """Return the rows of `ods_content`, as lists of cell values."""
    with zipfile.ZipFile(io.BytesIO(ods_content)) as archive:
        document = ElementTree.fromstring(archive.read("content.xml"))

    rows = document.iterfind(".//table:table-row", ODS_NAMESPACES)
    return [[cell.get(ODS_STRING_VALUE) for cell in row] for row in rows]
