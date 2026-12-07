#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import pathlib
from importlib.util import find_spec
from unittest import TestCase
from unittest import mock
from unittest import skipUnless

from dejacode_toolkit import spdx

JSONSCHEMA_INSTALLED = find_spec("jsonschema") is not None


class SPDXTestCase(TestCase):
    def setUp(self):
        spdx_module_location = pathlib.Path(spdx.__file__).parent
        spdx_schema_location = spdx_module_location / spdx.SPDX_JSON_SCHEMA_LOCATION
        self.schema = spdx_schema_location.read_text()

        self.creation_info_data = {
            "person_name": "John Doe",
            "person_email": "john@starship.space",
            "organization_name": "Starship",
            "tool": "SPDXCode-1.0",
            "comment": "Generated with SPDXCode",
            "created": "2022-09-21T13:50:20Z",
        }
        self.checksum_sha1_data = {
            "algorithm": "SHA1",
            "value": "10c72b88de4c5f3095ebe20b4d8afbedb32b8f",
        }
        self.checksum_md5_data = {
            "algorithm": "MD5",
            "value": "56770c1a2df6e0dc51c491f0a5b9d865",
        }
        self.external_ref_purl_data = {
            "category": "PACKAGE-MANAGER",
            "type": "purl",
            "locator": "pkg:pypi/lxml@3.3.5",
        }
        self.licensing_info_data = {
            "license_id": "LicenseRef-1",
            "extracted_text": "License Text",
            "name": "License 1",
            "see_alsos": [
                "https://license1.text",
                "https://license1.homepage",
            ],
        }
        self.package_data = {
            "spdx_id": "SPDXRef-package1",
            "name": "lxml",
            "version": "3.3.5",
            "license_concluded": "LicenseRef-1",
            "release_date": "2000-01-01",
            "checksums": [
                spdx.Checksum(**self.checksum_sha1_data),
                spdx.Checksum(**self.checksum_md5_data),
            ],
            "external_refs": [spdx.ExternalRef(**self.external_ref_purl_data)],
        }
        self.file_data = {
            "spdx_id": "SPDXRef-file1",
            "name": "file.txt",
            "license_concluded": "LicenseRef-1",
            "checksums": [
                spdx.Checksum(**self.checksum_sha1_data),
            ],
            "types": ["TEXT"],
            "comment": "comment",
            "license_comments": "license_comments",
        }
        self.relationship_data = {
            "spdx_id": self.package_data["spdx_id"],
            "related_spdx_id": self.file_data["spdx_id"],
            "relationship": "CONTAINS",
        }
        self.document_data = {
            "name": "Document name",
            "namespace": "https://[CreatorWebsite]/[DocumentName]-[UUID]",
            "creation_info": spdx.CreationInfo(**self.creation_info_data),
            "packages": [
                spdx.Package(**self.package_data),
            ],
            "extracted_licenses": [
                spdx.ExtractedLicensingInfo(**self.licensing_info_data),
            ],
            "files": [
                spdx.File(**self.file_data),
            ],
            "relationships": [
                spdx.Relationship(**self.relationship_data),
            ],
            "comment": "This document was created using SPDXCode-1.0",
        }

    def test_spdx_creation_info_as_dict(self):
        creation_info = spdx.CreationInfo(**self.creation_info_data)
        expected = {
            "created": "2022-09-21T13:50:20Z",
            "creators": [
                "Person: John Doe (john@starship.space)",
                "Organization: Starship ()",
                "Tool: SPDXCode-1.0",
            ],
            "licenseListVersion": "3.18",
            "comment": "Generated with SPDXCode",
        }
        assert expected == creation_info.as_dict()

    def test_spdx_creation_info_missing_data(self):
        creation_info = spdx.CreationInfo()
        with self.assertRaises(ValueError) as error:
            creation_info.as_dict()
        assert "Missing values to build `creators` list." == str(error.exception)

    def test_spdx_checksum_as_dict(self):
        checksum = spdx.Checksum(**self.checksum_sha1_data)
        expected = {
            "algorithm": "SHA1",
            "checksumValue": "10c72b88de4c5f3095ebe20b4d8afbedb32b8f",
        }
        assert expected == checksum.as_dict()

    def test_spdx_external_ref_as_dict(self):
        external_ref = spdx.ExternalRef(**self.external_ref_purl_data)
        expected = {
            "referenceCategory": "PACKAGE-MANAGER",
            "referenceType": "purl",
            "referenceLocator": "pkg:pypi/lxml@3.3.5",
        }
        assert expected == external_ref.as_dict()

    def test_spdx_extracted_licensing_info_as_dict(self):
        licensing_info = spdx.ExtractedLicensingInfo(**self.licensing_info_data)
        expected = {
            "licenseId": "LicenseRef-1",
            "extractedText": "License Text",
            "name": "License 1",
            "seeAlsos": [
                "https://license1.text",
                "https://license1.homepage",
            ],
        }
        assert expected == licensing_info.as_dict()

    def test_spdx_package_as_dict(self):
        package = spdx.Package(**self.package_data)
        expected = {
            "name": "lxml",
            "SPDXID": "SPDXRef-package1",
            "downloadLocation": "NOASSERTION",
            "licenseConcluded": "LicenseRef-1",
            "copyrightText": "NOASSERTION",
            "filesAnalyzed": False,
            "versionInfo": "3.3.5",
            "licenseDeclared": "NOASSERTION",
            "releaseDate": "2000-01-01T00:00:00Z",
            "checksums": [
                {
                    "algorithm": "SHA1",
                    "checksumValue": "10c72b88de4c5f3095ebe20b4d8afbedb32b8f",
                },
                {
                    "algorithm": "MD5",
                    "checksumValue": "56770c1a2df6e0dc51c491f0a5b9d865",
                },
            ],
            "externalRefs": [
                {
                    "referenceCategory": "PACKAGE-MANAGER",
                    "referenceType": "purl",
                    "referenceLocator": "pkg:pypi/lxml@3.3.5",
                }
            ],
        }
        assert expected == package.as_dict()

    def test_spdx_package_date_to_iso(self):
        date_to_iso = spdx.Package.date_to_iso
        assert None is date_to_iso(None)
        assert None is date_to_iso("")
        assert "2000-01-01T00:00:00Z" == date_to_iso("2000-01-01")
        assert "2000-01-01T10:00:00Z" == date_to_iso("2000-01-01 10")
        assert "2000-01-01T10:20:00Z" == date_to_iso("2000-01-01 10:20")
        assert "2000-01-01T10:20:30Z" == date_to_iso("2000-01-01 10:20:30")

        with self.assertRaises(ValueError) as error:
            date_to_iso("not_a_date")
        assert "Invalid isoformat string: 'not_a_date'" == str(error.exception)

    def test_spdx_file_as_dict(self):
        spdx_file = spdx.File(**self.file_data)
        expected = {
            "SPDXID": "SPDXRef-file1",
            "fileName": "file.txt",
            "checksums": [
                {
                    "algorithm": "SHA1",
                    "checksumValue": "10c72b88de4c5f3095ebe20b4d8afbedb32b8f",
                }
            ],
            "fileTypes": ["TEXT"],
            "copyrightText": "NOASSERTION",
            "licenseConcluded": "LicenseRef-1",
            "comment": "comment",
            "licenseComments": "license_comments",
        }
        assert expected == spdx_file.as_dict()

    def test_spdx_relationship_as_dict(self):
        relationship = spdx.Relationship(**self.relationship_data)
        expected = {
            "spdxElementId": "SPDXRef-package1",
            "relatedSpdxElement": "SPDXRef-file1",
            "relationshipType": "CONTAINS",
        }
        assert expected == relationship.as_dict()

    def test_spdx_document_as_dict(self):
        document = spdx.Document(**self.document_data)
        expected = {
            "spdxVersion": "SPDX-2.3",
            "dataLicense": "CC0-1.0",
            "SPDXID": "SPDXRef-DOCUMENT",
            "name": "document_name",
            "documentNamespace": "https://[CreatorWebsite]/[DocumentName]-[UUID]",
            "creationInfo": {
                "created": "2022-09-21T13:50:20Z",
                "creators": [
                    "Person: John Doe (john@starship.space)",
                    "Organization: Starship ()",
                    "Tool: SPDXCode-1.0",
                ],
                "licenseListVersion": "3.18",
                "comment": "Generated with SPDXCode",
            },
            "packages": [
                {
                    "name": "lxml",
                    "SPDXID": "SPDXRef-package1",
                    "downloadLocation": "NOASSERTION",
                    "licenseConcluded": "LicenseRef-1",
                    "copyrightText": "NOASSERTION",
                    "filesAnalyzed": False,
                    "versionInfo": "3.3.5",
                    "licenseDeclared": "NOASSERTION",
                    "releaseDate": "2000-01-01T00:00:00Z",
                    "checksums": [
                        {
                            "algorithm": "SHA1",
                            "checksumValue": "10c72b88de4c5f3095ebe20b4d8afbedb32b8f",
                        },
                        {
                            "algorithm": "MD5",
                            "checksumValue": "56770c1a2df6e0dc51c491f0a5b9d865",
                        },
                    ],
                    "externalRefs": [
                        {
                            "referenceCategory": "PACKAGE-MANAGER",
                            "referenceType": "purl",
                            "referenceLocator": "pkg:pypi/lxml@3.3.5",
                        }
                    ],
                }
            ],
            "files": [
                {
                    "SPDXID": "SPDXRef-file1",
                    "fileName": "file.txt",
                    "checksums": [
                        {
                            "algorithm": "SHA1",
                            "checksumValue": "10c72b88de4c5f3095ebe20b4d8afbedb32b8f",
                        }
                    ],
                    "fileTypes": ["TEXT"],
                    "copyrightText": "NOASSERTION",
                    "licenseConcluded": "LicenseRef-1",
                    "comment": "comment",
                    "licenseComments": "license_comments",
                }
            ],
            "documentDescribes": ["SPDXRef-package1"],
            "hasExtractedLicensingInfos": [
                {
                    "licenseId": "LicenseRef-1",
                    "extractedText": "License Text",
                    "name": "License 1",
                    "seeAlsos": ["https://license1.text", "https://license1.homepage"],
                }
            ],
            "relationships": [
                {
                    "spdxElementId": "SPDXRef-package1",
                    "relatedSpdxElement": "SPDXRef-file1",
                    "relationshipType": "CONTAINS",
                }
            ],
            "comment": "This document was created using SPDXCode-1.0",
        }
        assert expected == document.as_dict()

    def test_spdx_document_as_json(self):
        document = spdx.Document(**self.document_data)
        assert isinstance(document.as_json(), str)
        assert '{\n  "spdxVersion": "SPDX-2.3",' == document.as_json()[0:30]

    def test_spdx_document_safe_document_name(self):
        assert "upper_1_2_3_" == spdx.Document.safe_document_name("UPPER@1-2-3^&*")

    @skipUnless(JSONSCHEMA_INSTALLED, "Requires the jsonschema library.")
    def test_spdx_document_validate(self):
        document = spdx.Document(**self.document_data)
        document.validate(self.schema)

    @skipUnless(JSONSCHEMA_INSTALLED, "Requires the jsonschema library.")
    def test_spdx_validate_document(self):
        document = spdx.Document(**self.document_data)
        spdx.validate_document(document, self.schema)

    def test_spdx_validate_document_without_jsonschema(self):
        document = spdx.Document(**self.document_data)
        expected = "The `jsonschema` library is required to run the validation."
        with mock.patch.dict("sys.modules", {"jsonschema": None}):
            with self.assertRaisesRegex(ModuleNotFoundError, expected):
                spdx.validate_document(document, self.schema)
