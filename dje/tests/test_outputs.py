#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import json
from datetime import UTC
from datetime import datetime
from pathlib import Path
from unittest import mock

from django.test import TestCase

from cyclonedx.model import bom as cyclonedx_bom

from component_catalog.tests import make_component
from component_catalog.tests import make_package
from dejacode import __version__ as dejacode_version
from dje import outputs
from dje.models import Dataspace
from dje.tests import create_superuser
from dje.tests import create_user
from product_portfolio.models import Product
from product_portfolio.tests import make_product_component
from product_portfolio.tests import make_product_dependency
from product_portfolio.tests import make_product_package
from vulnerabilities.tests import VulnerabilityAnalysis
from vulnerabilities.tests import make_vulnerability
from vulnerabilities.tests import make_vulnerability_analysis


class OutputsTestCase(TestCase):
    data = Path(__file__).parent / "testfiles" / "outputs"

    def setUp(self):
        self.dataspace = Dataspace.objects.create(name="nexB")
        self.super_user = create_superuser("nexb_user", self.dataspace)
        self.basic_user = create_user("basic_user", self.dataspace)

        self.product1 = Product.objects.create(
            name="Product1 With Space",
            version="1.0",
            uuid="b2561aa6-1092-44ef-afe2-b0b331514bab",
            dataspace=self.dataspace,
        )

        package1 = make_package(self.dataspace, package_url="pkg:type/name@1.0")
        package2 = make_package(self.dataspace, package_url="pkg:type/name@2.0")
        package3 = make_package(self.dataspace, package_url="pkg:type/name@3.0")
        product_package1 = make_product_package(self.product1, package1)
        product_package2 = make_product_package(self.product1, package2)
        make_product_package(self.product1, package3)
        vulnerability1 = make_vulnerability(
            self.dataspace,
            advisory_id="ID-0001",
            resource_url="https://public.vulnerablecode.io/vulnerabilities/ID-0001",
            aliases=["CVE-1984-1010"],
            affecting=[package1],
        )
        vulnerability2 = make_vulnerability(
            self.dataspace,
            advisory_id="ID-0002",
            resource_url="https://public.vulnerablecode.io/vulnerabilities/ID-0002",
            affecting=[package2],
        )
        make_vulnerability(self.dataspace, advisory_id="ID-0003", affecting=[package3])

        make_vulnerability_analysis(
            product_package1,
            vulnerability1,
            state=VulnerabilityAnalysis.State.NOT_AFFECTED,
            justification=VulnerabilityAnalysis.Justification.CODE_NOT_PRESENT,
            detail="Code is not present",
        )
        make_vulnerability_analysis(
            product_package2,
            vulnerability2,
            state=VulnerabilityAnalysis.State.EXPLOITABLE,
            responses=[VulnerabilityAnalysis.Response.UPDATE],
            is_reachable=True,
            detail="Need an update",
        )

    def test_outputs_safe_filename(self):
        self.assertEqual("low_-_up_", outputs.safe_filename("low -_UP*&//"))

    def test_outputs_get_attachment_response(self):
        response = outputs.get_attachment_response(
            file_content="AAA", filename="file.txt", content_type="application/json"
        )
        expected = 'attachment; filename="file.txt"'
        self.assertEqual(expected, response["Content-Disposition"])
        self.assertEqual("application/json", response["Content-Type"])

    def test_outputs_get_spdx_document(self):
        product = Product.objects.create(
            name="Product With Space",
            version="2.0",
            dataspace=self.dataspace,
        )
        package = make_package(self.dataspace, package_url="pkg:type/name")
        make_product_package(product, package)

        document = outputs.get_spdx_document(product, self.super_user)
        document.creation_info.created = "2000-01-01T01:02:03Z"
        expected = {
            "spdxVersion": "SPDX-2.3",
            "dataLicense": "CC0-1.0",
            "SPDXID": "SPDXRef-DOCUMENT",
            "name": "dejacode_nexb_product_product_with_space_2.0",
            "documentNamespace": f"https://dejacode.com/spdxdocs/{product.uuid}",
            "creationInfo": {
                "created": "2000-01-01T01:02:03Z",
                "creators": [
                    "Person:   (user@email.com)",
                    "Organization: nexB ()",
                    f"Tool: DejaCode-{dejacode_version}",
                ],
                "licenseListVersion": "3.18",
            },
            "packages": [
                {
                    "name": "Product With Space",
                    "SPDXID": f"SPDXRef-dejacode-product-{product.uuid}",
                    "downloadLocation": "NOASSERTION",
                    "licenseConcluded": "NOASSERTION",
                    "copyrightText": "NOASSERTION",
                    "filesAnalyzed": False,
                    "versionInfo": "2.0",
                    "licenseDeclared": "NOASSERTION",
                },
                {
                    "name": "name",
                    "SPDXID": f"SPDXRef-dejacode-package-{package.uuid}",
                    "downloadLocation": "NOASSERTION",
                    "licenseConcluded": "NOASSERTION",
                    "copyrightText": "NOASSERTION",
                    "filesAnalyzed": False,
                    "externalRefs": [
                        {
                            "referenceCategory": "PACKAGE-MANAGER",
                            "referenceType": "purl",
                            "referenceLocator": "pkg:type/name",
                        }
                    ],
                },
            ],
            "documentDescribes": [f"SPDXRef-dejacode-product-{product.uuid}"],
            "relationships": [
                {
                    "spdxElementId": f"SPDXRef-dejacode-product-{product.uuid}",
                    "relatedSpdxElement": f"SPDXRef-dejacode-package-{package.uuid}",
                    "relationshipType": "DEPENDS_ON",
                }
            ],
        }
        self.assertEqual(expected, document.as_dict())

    def test_outputs_get_spdx_filename(self):
        document = outputs.get_spdx_document(self.product1, self.super_user)
        self.assertEqual(
            "dejacode_nexb_product_product1_with_space_1.0.spdx.json",
            outputs.get_spdx_filename(document),
        )

    def test_outputs_get_cyclonedx_bom(self):
        bom = outputs.get_cyclonedx_bom(instance=self.product1, user=self.super_user)
        self.assertIsInstance(bom, cyclonedx_bom.Bom)

    def get_cyclonedx_dependencies(self, instance):
        bom = outputs.get_cyclonedx_bom(instance=instance, user=self.super_user)
        bom_as_dict = json.loads(outputs.get_cyclonedx_bom_json(bom))
        return {entry["ref"]: entry.get("dependsOn", []) for entry in bom_as_dict["dependencies"]}

    def make_dependency_graph_product(self):
        product = Product.objects.create(name="Product", dataspace=self.dataspace)
        package_a = make_package(self.dataspace, package_url="pkg:npm/a@1.0")
        package_b = make_package(self.dataspace, package_url="pkg:npm/b@1.0")
        package_c = make_package(self.dataspace, package_url="pkg:npm/c@1.0")
        package_not_in_product = make_package(self.dataspace, package_url="pkg:npm/d@1.0")
        for package in [package_a, package_b, package_c]:
            make_product_package(product, package)
        component = make_component(self.dataspace)
        make_product_component(product, component)

        make_product_dependency(product, resolved_to_package=package_a)
        make_product_dependency(product, for_package=package_b, resolved_to_package=package_a)
        make_product_dependency(product, for_package=package_b, resolved_to_package=package_c)
        make_product_dependency(
            product, for_package=package_c, resolved_to_package=package_not_in_product
        )
        make_product_dependency(product, for_package=package_c)
        make_product_dependency(
            product, for_package=package_not_in_product, resolved_to_package=package_b
        )
        return product, package_a, package_b, package_c, component

    def test_outputs_get_spdx_document_dependencies(self):
        product, package_a, package_b, package_c, component = self.make_dependency_graph_product()

        document_as_dict = outputs.get_spdx_document(product, self.super_user).as_dict()
        product_spdx_id = f"SPDXRef-dejacode-product-{product.uuid}"
        self.assertEqual([product_spdx_id], document_as_dict["documentDescribes"])
        relationships = [
            (
                relationship["spdxElementId"],
                relationship["relatedSpdxElement"],
                relationship["relationshipType"],
            )
            for relationship in document_as_dict["relationships"]
        ]
        expected = [
            (product_spdx_id, component.spdx_id, "DEPENDS_ON"),
            (product_spdx_id, package_a.spdx_id, "DEPENDS_ON"),
            (product_spdx_id, package_b.spdx_id, "DEPENDS_ON"),
            (package_b.spdx_id, package_a.spdx_id, "DEPENDS_ON"),
            (package_b.spdx_id, package_c.spdx_id, "DEPENDS_ON"),
        ]
        self.assertEqual(sorted(expected), sorted(relationships))

        document_as_dict = outputs.get_spdx_document(package_a, self.super_user).as_dict()
        self.assertEqual([package_a.spdx_id], document_as_dict["documentDescribes"])
        self.assertNotIn("relationships", document_as_dict)

    def test_outputs_get_cyclonedx_bom_dependencies(self):
        product, package_a, package_b, package_c, component = self.make_dependency_graph_product()

        dependencies = self.get_cyclonedx_dependencies(product)
        expected = {
            str(product.uuid): sorted(["pkg:npm/a@1.0", "pkg:npm/b@1.0", str(component.uuid)]),
            "pkg:npm/a@1.0": [],
            "pkg:npm/b@1.0": ["pkg:npm/a@1.0", "pkg:npm/c@1.0"],
            "pkg:npm/c@1.0": [],
            str(component.uuid): [],
        }
        self.assertEqual(expected, dependencies)

        product_without_dependencies = Product.objects.create(
            name="Product without dependencies", dataspace=self.dataspace
        )
        for package in [package_a, package_b]:
            make_product_package(product_without_dependencies, package)
        dependencies = self.get_cyclonedx_dependencies(product_without_dependencies)
        expected = {
            str(product_without_dependencies.uuid): ["pkg:npm/a@1.0", "pkg:npm/b@1.0"],
            "pkg:npm/a@1.0": [],
            "pkg:npm/b@1.0": [],
        }
        self.assertEqual(expected, dependencies)

        bom = outputs.get_cyclonedx_bom(instance=package_a, user=self.super_user)
        self.assertEqual(0, len(bom.dependencies))

        bom = outputs.get_cyclonedx_bom(
            instance=product, user=self.super_user, include_components=False
        )
        self.assertEqual(0, len(bom.components))
        self.assertEqual(0, len(bom.dependencies))

    def test_outputs_get_cyclonedx_bom_include_vex(self):
        package_in_product = make_package(self.dataspace, package_url="pkg:type/name")
        product_package1 = make_product_package(self.product1, package_in_product)
        package_not_in_product = make_package(self.dataspace)
        vulnerability1 = make_vulnerability(
            self.dataspace, affecting=[package_in_product, package_not_in_product]
        )
        make_vulnerability(self.dataspace, affecting=[package_not_in_product])

        bom = outputs.get_cyclonedx_bom(
            instance=self.product1,
            user=self.super_user,
            include_vex=True,
        )
        self.assertIsInstance(bom, cyclonedx_bom.Bom)
        self.assertEqual(4, len(bom.vulnerabilities))
        self.assertEqual(vulnerability1.advisory_id, bom.vulnerabilities[0].id)
        self.assertIsNone(bom.vulnerabilities[0].analysis)

        analysis1 = make_vulnerability_analysis(product_package1, vulnerability1)
        bom = outputs.get_cyclonedx_bom(
            instance=self.product1,
            user=self.super_user,
            include_vex=True,
        )
        analysis = bom.vulnerabilities[0].analysis
        expected = {
            "detail": analysis1.detail,
            "justification": str(analysis1.justification),
            "response": [str(response) for response in analysis1.responses],
            "state": str(analysis1.state),
        }
        self.assertEqual(expected, json.loads(analysis.as_json()))

    def test_outputs_vex_analysis_not_applied_to_unreviewed_affected_packages(self):
        package1 = make_package(self.dataspace, package_url="pkg:type/reviewed@1.0")
        package2 = make_package(self.dataspace, package_url="pkg:type/unreviewed@1.0")
        product_package1 = make_product_package(self.product1, package1)
        make_product_package(self.product1, package2)
        vulnerability = make_vulnerability(
            self.dataspace, advisory_id="ID-0004", affecting=[package1, package2]
        )
        make_vulnerability_analysis(
            product_package1,
            vulnerability,
            state=VulnerabilityAnalysis.State.NOT_AFFECTED,
        )
        vulnerability = self.product1.get_vulnerability_qs(prefetch_related_packages=True).get(
            advisory_id="ID-0004"
        )

        self.assertIsNone(outputs.get_vulnerability_analysis(vulnerability))

        vulnerability.affected_packages.remove(package1)
        vulnerability = self.product1.get_vulnerability_qs(prefetch_related_packages=True).get(
            advisory_id="ID-0004"
        )
        self.assertIsNone(outputs.get_vulnerability_analysis(vulnerability))

        bom = outputs.get_cyclonedx_bom(self.product1, self.super_user, include_vex=True)
        cyclonedx_vulnerability = [
            bom_vulnerability
            for bom_vulnerability in bom.vulnerabilities
            if bom_vulnerability.id == "ID-0004"
        ][0]
        self.assertIsNone(cyclonedx_vulnerability.analysis)

        product_status, _, _ = outputs.get_csaf_vulnerability_product_status(vulnerability)
        expected = {"under_investigation": ["CSAFPID-0001"]}
        self.assertEqual(expected, product_status)

        statement = outputs.get_openvex_statement(vulnerability)
        self.assertEqual("under_investigation", statement["status"])

    def test_outputs_get_cyclonedx_bom_json(self):
        bom = outputs.get_cyclonedx_bom(instance=self.product1, user=self.super_user)
        bom_json = outputs.get_cyclonedx_bom_json(bom)
        self.assertIn('"bomFormat": "CycloneDX"', bom_json)

    def test_outputs_get_filename(self):
        self.assertEqual(
            "dejacode_nexb_product1_with_space_1.0.cdx.json",
            outputs.get_filename(instance=self.product1, extension="cdx.json"),
        )

    def test_outputs_get_export_filename(self):
        mock_now = datetime(2024, 10, 10, 12, 0, 0, tzinfo=UTC)
        with mock.patch("dje.outputs.timezone") as mock_timezone:
            mock_timezone.now.return_value = mock_now

            filename_without_instance = outputs.get_export_filename(
                dataspace=self.dataspace,
                report_type="vulnerabilities",
                extension="csv",
            )
            self.assertEqual(
                "dejacode_nexb_vulnerabilities_2024-10-10_120000.csv",
                filename_without_instance,
            )

            filename_with_instance = outputs.get_export_filename(
                dataspace=self.dataspace,
                report_type="vulnerabilities",
                extension="csv",
                instance=self.product1,
            )
            self.assertEqual(
                "dejacode_nexb_product1_with_space_1.0_vulnerabilities_2024-10-10_120000.csv",
                filename_with_instance,
            )

    def test_outputs_get_csaf_security_advisory(self):
        mock_now = datetime(2024, 12, 19, 12, 0, 0, tzinfo=UTC)
        with mock.patch("dje.outputs.datetime") as mock_datetime:
            mock_datetime.now.return_value = mock_now
            mock_datetime.side_effect = lambda *args, **kwargs: datetime(*args, **kwargs)
            security_advisory = outputs.get_csaf_security_advisory(self.product1)

        security_advisory_json = json.dumps(security_advisory, indent=2, ensure_ascii=False)

        expected_location = self.data / "csaf_security_advisory.csaf.json"
        # if True:
        #     expected_location.write_text(security_advisory_json)

        self.assertJSONEqual(security_advisory_json, expected_location.read_text())

    def test_outputs_get_openvex_vulnerability_without_resource_url(self):
        vulnerability = make_vulnerability(self.dataspace, advisory_id="ID-0005", resource_url="")
        openvex_vulnerability = outputs.get_openvex_vulnerability(vulnerability)
        expected = {"name": "ID-0005", "description": "", "aliases": []}
        self.assertEqual(expected, openvex_vulnerability)

    @mock.patch("dje.outputs.dejacode_version", "1000")
    def test_outputs_get_openvex_document_json(self):
        mock_now = datetime(2024, 12, 19, 12, 0, 0, tzinfo=UTC)
        with mock.patch("dje.outputs.datetime") as mock_datetime:
            mock_datetime.now.return_value = mock_now
            mock_datetime.side_effect = lambda *args, **kwargs: datetime(*args, **kwargs)
            openvex_document_json = outputs.get_openvex_document_json(self.product1)

        expected_location = self.data / "openvex_document.json"
        # if True:
        #     expected_location.write_text(openvex_document_json)

        self.assertJSONEqual(openvex_document_json, expected_location.read_text())
