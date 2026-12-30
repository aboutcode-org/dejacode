#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import io
import json
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.test import TestCase

from component_catalog.models import Package
from component_catalog.tests import make_package
from dje.models import Dataspace
from dje.tests import create_user
from internal_notifications.models import Notification
from product_portfolio.tests import make_product
from product_portfolio.tests import make_product_item_purpose
from product_portfolio.tests import make_product_package
from vulnerabilities.fetch import fetch_for_packages
from vulnerabilities.fetch import fetch_from_vulnerablecode
from vulnerabilities.fetch import notify_vulnerability_data_update
from vulnerabilities.tests import make_vulnerability


class VulnerabilitiesFetchTestCase(TestCase):
    data = Path(__file__).parent / "data"

    def setUp(self):
        self.dataspace = Dataspace.objects.create(name="nexB")

    @mock.patch("vulnerabilities.fetch.fetch_for_packages")
    @mock.patch("dejacode_toolkit.vulnerablecode.VulnerableCode.get_package_url_available_types")
    @mock.patch("dejacode_toolkit.vulnerablecode.VulnerableCode.is_configured")
    def test_vulnerabilities_fetch_from_vulnerablecode(
        self, mock_is_configured, mock_get_available_types, mock_fetch_for_packages
    ):
        buffer = io.StringIO()
        make_package(self.dataspace, package_url="pkg:pypi/idna@3.6")
        make_package(self.dataspace, package_url="pkg:pypi/idna@2.0")
        mock_is_configured.return_value = True
        mock_get_available_types.return_value = ["pypi"]
        mock_fetch_for_packages.return_value = {"created": 2, "updated": 0}
        fetch_from_vulnerablecode(
            self.dataspace, batch_size=1, update=True, timeout=None, log_func=buffer.write
        )
        expected = (
            "2 Packages in the queue."
            "+ Created 2 vulnerabilities"
            "+ Updated 0 vulnerabilities"
            "Completed in 0 seconds"
            "Dataspace.vulnerabilities_updated_at updated"
        )
        self.assertEqual(expected, buffer.getvalue())
        self.dataspace.refresh_from_db()
        self.assertIsNotNone(self.dataspace.vulnerabilities_updated_at)

        buffer = io.StringIO()
        dataspace_empty = Dataspace.objects.create(name="empty")
        mock_fetch_for_packages.return_value = {}
        fetch_from_vulnerablecode(
            dataspace_empty, batch_size=1, update=True, timeout=None, log_func=buffer.write
        )
        expected = (
            "0 Packages in the queue."
            "+ Created 0 vulnerabilities"
            "+ Updated 0 vulnerabilities"
            "Completed in 0 seconds"
        )
        self.assertEqual(expected, buffer.getvalue())

    @mock.patch("dejacode_toolkit.vulnerablecode.VulnerableCode.bulk_search_by_purl")
    def test_vulnerabilities_fetch_for_packages_ignores_id(self, mock_bulk_search_by_purl):
        other_dataspace = Dataspace.objects.create(name="other")
        other_vulnerability = make_vulnerability(dataspace=other_dataspace, summary="other")
        package1 = make_package(self.dataspace, package_url="pkg:pypi/idna@3.6")
        mock_bulk_search_by_purl.return_value = {
            "results": [
                {
                    "purl": "pkg:pypi/idna@3.6",
                    "affected_by_vulnerabilities": [
                        {
                            "id": other_vulnerability.id,
                            "created_date": "2024-01-01T00:00:00Z",
                            "advisory_id": "PYSEC-2024-60",
                            "advisory_uid": "pypa/idna/PYSEC-2024-60",
                            "summary": "summary",
                        }
                    ],
                }
            ]
        }

        queryset = Package.objects.scope(self.dataspace)
        fetch_for_packages(queryset, self.dataspace, batch_size=1, update=True)

        vulnerability = package1.affected_by_vulnerabilities.get()
        self.assertNotEqual(other_vulnerability.id, vulnerability.id)
        self.assertEqual(self.dataspace, vulnerability.dataspace)
        other_vulnerability.refresh_from_db()
        self.assertEqual(other_dataspace, other_vulnerability.dataspace)
        self.assertEqual("other", other_vulnerability.summary)

    @mock.patch("dejacode_toolkit.vulnerablecode.VulnerableCode.bulk_search_by_purl")
    def test_vulnerabilities_fetch_for_packages(self, mock_bulk_search_by_purl):
        buffer = io.StringIO()
        package1 = make_package(self.dataspace, package_url="pkg:pypi/idna@3.6")
        product1 = make_product(self.dataspace)
        pp1 = make_product_package(product1, package=package1)
        queryset = Package.objects.scope(self.dataspace)
        response_file = self.data / "vulnerabilities" / "idna_3.6_response.json"
        response_json = json.loads(response_file.read_text())
        mock_bulk_search_by_purl.return_value = response_json

        with self.assertNumQueries(14):
            results = fetch_for_packages(
                queryset, self.dataspace, batch_size=1, update=True, log_func=buffer.write
            )
        self.assertEqual(results, {"created": 3, "updated": 0})

        self.assertEqual("Progress: 1/1", buffer.getvalue())
        self.assertEqual(3, package1.affected_by_vulnerabilities.count())
        vulnerability = package1.affected_by_vulnerabilities.filter(
            advisory_uid="pypa/idna/PYSEC-2024-60"
        ).get()
        self.assertEqual("PYSEC-2024-60", vulnerability.advisory_id)
        self.assertEqual("pypa", vulnerability.datasource_id)
        self.assertEqual(Decimal("0.5"), vulnerability.exploitability)
        self.assertEqual(Decimal("6.8"), vulnerability.weighted_severity)
        self.assertEqual(Decimal("3.4"), vulnerability.risk_score)
        self.assertEqual(["pkg:pypi/idna@3.7"], vulnerability.fixed_by_packages)
        self.assertEqual(1, vulnerability.todo_count)
        self.assertFalse(vulnerability.is_curation)
        self.assertEqual([], vulnerability.curating_advisories)
        curation_vulnerability = package1.affected_by_vulnerabilities.filter(
            advisory_uid="pypa/idna/PYSEC-2026-215"
        ).get()
        self.assertEqual(0, curation_vulnerability.todo_count)
        self.assertTrue(curation_vulnerability.is_curation)
        expected_curating_advisories = [
            "http://public.vulnerablecode.io/advisories/gitlab/pypi/idna/CVE-2026-45409"
        ]
        self.assertEqual(expected_curating_advisories, curation_vulnerability.curating_advisories)
        package1.refresh_from_db()
        pp1.refresh_from_db()
        self.assertEqual(Decimal("3.4"), package1.risk_score)
        self.assertEqual(Decimal("3.4"), pp1.weighted_risk_score)
        self.assertEqual("3.15", package1.next_non_vulnerable_version)
        self.assertEqual("3.15", package1.latest_non_vulnerable_version)

        purpose1 = make_product_item_purpose(self.dataspace, exposure_factor=0.5)
        pp1.raw_update(purpose=purpose1)
        response_json["results"][0]["affected_by_vulnerabilities"][0]["risk_score"] = 10.0
        response_json["results"][0]["affected_by_vulnerabilities"][0]["todo_count"] = 0
        mock_bulk_search_by_purl.return_value = response_json
        with self.assertNumQueries(11):
            results = fetch_for_packages(
                queryset, self.dataspace, batch_size=1, update=True, log_func=buffer.write
            )
        self.assertEqual(results, {"created": 0, "updated": 2})
        vulnerability = package1.affected_by_vulnerabilities.filter(
            advisory_uid="pypa/idna/PYSEC-2024-60"
        ).get()
        self.assertEqual(Decimal("10.0"), vulnerability.risk_score)
        self.assertEqual(0, vulnerability.todo_count)
        package1.refresh_from_db()
        pp1.refresh_from_db()
        self.assertEqual(Decimal("3.4"), package1.risk_score)
        self.assertEqual(Decimal("1.7"), pp1.weighted_risk_score)
        self.assertEqual("3.15", package1.next_non_vulnerable_version)

        response_json["results"][0]["next_non_vulnerable_version"] = None
        response_json["results"][0]["latest_non_vulnerable_version"] = None
        mock_bulk_search_by_purl.return_value = response_json
        fetch_for_packages(queryset, self.dataspace, batch_size=1, update=True)
        package1.refresh_from_db()
        self.assertEqual("", package1.next_non_vulnerable_version)
        self.assertEqual("", package1.latest_non_vulnerable_version)

    @mock.patch("dejacode_toolkit.vulnerablecode.VulnerableCode.bulk_search_by_purl")
    def test_vulnerabilities_fetch_for_packages_removes_withdrawn_advisories(
        self, mock_bulk_search_by_purl
    ):
        package1 = make_package(self.dataspace, package_url="pkg:pypi/idna@3.6")
        product1 = make_product(self.dataspace)
        pp1 = make_product_package(product1, package=package1)
        sbom_vulnerability = package1.create_vulnerabilities(
            [{"advisory_uid": "sbom/VCID-0001", "risk_score": 1.0}]
        )[0]
        queryset = Package.objects.scope(self.dataspace)
        response_file = self.data / "vulnerabilities" / "idna_3.6_response.json"
        response_json = json.loads(response_file.read_text())
        mock_bulk_search_by_purl.return_value = response_json
        fetch_for_packages(queryset, self.dataspace, batch_size=1, update=True)
        self.assertEqual(4, package1.affected_by_vulnerabilities.count())

        affected_by_vulnerabilities = response_json["results"][0]["affected_by_vulnerabilities"]
        withdrawn_advisory_uid = affected_by_vulnerabilities.pop(0)["advisory_uid"]
        fetch_for_packages(queryset, self.dataspace, batch_size=1, update=True)
        advisory_uids = package1.affected_by_vulnerabilities.values_list("advisory_uid", flat=True)
        self.assertEqual(3, len(advisory_uids))
        self.assertNotIn(withdrawn_advisory_uid, advisory_uids)
        self.assertIn(sbom_vulnerability.advisory_uid, advisory_uids)

        # The key is missing when the list is truncated: the links are kept.
        del response_json["results"][0]["affected_by_vulnerabilities"]
        fetch_for_packages(queryset, self.dataspace, batch_size=1, update=True)
        self.assertEqual(3, package1.affected_by_vulnerabilities.count())

        response_json["results"][0]["affected_by_vulnerabilities"] = []
        response_json["results"][0]["risk_score"] = None
        fetch_for_packages(queryset, self.dataspace, batch_size=1, update=True)
        self.assertEqual([sbom_vulnerability], list(package1.affected_by_vulnerabilities.all()))
        package1.refresh_from_db()
        pp1.refresh_from_db()
        self.assertEqual(Decimal("1.0"), package1.risk_score)
        self.assertEqual(Decimal("1.0"), pp1.weighted_risk_score)

    @mock.patch("dejacode_toolkit.vulnerablecode.VulnerableCode.bulk_search_by_purl")
    def test_vulnerabilities_fetch_for_packages_cross_batch_no_spurious_update(
        self, mock_bulk_search_by_purl
    ):
        # Two packages affected by the same advisory_uid, processed in separate batches.
        # The vulnerability must be created once and never "updated" within the same run.
        make_package(self.dataspace, package_url="pkg:pypi/idna@3.6")
        make_package(self.dataspace, package_url="pkg:pypi/idna@3.7")
        queryset = Package.objects.scope(self.dataspace)
        response_file = self.data / "vulnerabilities" / "idna_3.6_response.json"
        response_36 = json.loads(response_file.read_text())
        # Minimal response for idna@3.7: same advisory_uid as idna@3.6's first vulnerability.
        shared_vuln = response_36["results"][0]["affected_by_vulnerabilities"][0]
        response_37 = {
            "count": 1,
            "next": None,
            "previous": None,
            "results": [
                {
                    "purl": "pkg:pypi/idna@3.7",
                    "affected_by_vulnerabilities": [shared_vuln],
                    "risk_score": 3.4,
                }
            ],
        }
        mock_bulk_search_by_purl.side_effect = [response_36, response_37]

        results = fetch_for_packages(queryset, self.dataspace, batch_size=1, update=True)
        # 3 vulnerabilities created from response_36; the shared one is NOT re-updated
        # when encountered in response_37's batch, because created_advisory_uids guards it.
        self.assertEqual(results, {"created": 3, "updated": 0})

    @mock.patch("vulnerabilities.fetch.fire_webhooks")
    def test_vulnerabilities_fetch_notify_vulnerability_data_update(self, mock_fire_hook):
        notify_vulnerability_data_update(self.dataspace)
        mock_fire_hook.assert_not_called()
        self.assertEqual(0, Notification.objects.count())

        make_package(self.dataspace, is_vulnerable=True)
        create_user("test", self.dataspace, vulnerability_impact_notification=True)
        notify_vulnerability_data_update(self.dataspace)
        mock_fire_hook.assert_called_once()
        self.assertEqual(1, Notification.objects.count())
        notification = Notification.objects.get()
        self.assertEqual("New vulnerabilities detected", notification.verb)
        self.assertEqual("1 vulnerabilities affecting 1 packages", notification.description)
