#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#


from django.test import TestCase
from django.urls import reverse

from guardian.shortcuts import assign_perm
from rest_framework import status

from component_catalog.tests import make_package
from dje.models import Dataspace
from dje.tests import MaxQueryMixin
from dje.tests import add_perm
from dje.tests import create_superuser
from dje.tests import create_user
from product_portfolio.tests import make_product
from vulnerabilities.models import VulnerabilityAnalysis
from vulnerabilities.tests import make_vulnerability
from vulnerabilities.tests import make_vulnerability_analysis
from vulnerabilities.triage.engine import apply_preset_for_vulnerabilities
from vulnerabilities.triage.models import AnalysisPreset
from vulnerabilities.triage.tests import make_analysis_preset


class VulnerabilitiesAPITestCase(MaxQueryMixin, TestCase):
    def setUp(self):
        self.dataspace = Dataspace.objects.create(name="nexB")
        self.super_user = create_superuser("super_user", self.dataspace)

        self.vulnerabilities_list_url = reverse("api_v2:vulnerability-list")
        self.analysis_list_url = reverse("api_v2:vulnerabilityanalysis-list")

        self.package1 = make_package(self.dataspace)
        self.package2 = make_package(self.dataspace)
        self.product1 = make_product(self.dataspace, inventory=[self.package1, self.package2])
        self.product2 = make_product(self.dataspace, inventory=[self.package2])
        self.product_package1 = self.product1.productpackages.get(package=self.package1)

        self.vulnerability1 = make_vulnerability(
            dataspace=self.dataspace,
            affecting=self.package1,
            risk_score=0.0,
        )
        self.vulnerability2 = make_vulnerability(
            dataspace=self.dataspace,
            affecting=self.package2,
            risk_score=5.0,
        )
        self.vulnerability3 = make_vulnerability(
            dataspace=self.dataspace,
            affecting=[self.package1, self.package2],
            risk_score=10.0,
        )

    def test_api_vulnerabilities_list_endpoint_results(self):
        self.client.login(username="super_user", password="secret")

        with self.assertMaxQueries(11):
            response = self.client.get(self.vulnerabilities_list_url)

        self.assertEqual(3, response.data["count"])
        results = response.data["results"]

        # Ordered by risk_score
        expected = [
            self.vulnerability3.advisory_uid,
            self.vulnerability2.advisory_uid,
            self.vulnerability1.advisory_uid,
        ]
        self.assertEqual(expected, [entry["advisory_uid"] for entry in results])

        self.assertEqual(str(self.package1), results[2]["affected_packages"][0]["display_name"])
        self.assertEqual(str(self.product1), results[2]["affected_products"][0]["display_name"])

    def test_api_vulnerabilities_list_endpoint_search(self):
        self.client.login(username="super_user", password="secret")

        data = {"search": self.vulnerability1.advisory_uid}
        response = self.client.get(self.vulnerabilities_list_url, data)
        self.assertEqual(1, response.data["count"])
        self.assertContains(response, self.vulnerability1.advisory_uid)
        self.assertNotContains(response, self.vulnerability2.advisory_uid)
        self.assertNotContains(response, self.vulnerability3.advisory_uid)

    def test_api_vulnerabilities_list_endpoint_filters(self):
        self.client.login(username="super_user", password="secret")

        data = {"risk_score": "critical"}
        response = self.client.get(self.vulnerabilities_list_url, data)
        self.assertEqual(1, response.data["count"])
        self.assertNotContains(response, self.vulnerability1.advisory_id)
        self.assertNotContains(response, self.vulnerability2.advisory_id)
        self.assertContains(response, self.vulnerability3.advisory_id)

    def test_api_vulnerabilities_detail_endpoint(self):
        self.vulnerability1.fixed_by_packages = ["pkg:pypi/idna@3.7"]
        self.vulnerability1.datasource_id = "ghsa"
        self.vulnerability1.save()
        detail_url = reverse("api_v2:vulnerability-detail", args=[self.vulnerability1.uuid])
        self.client.login(username="super_user", password="secret")

        with self.assertMaxQueries(10):
            response = self.client.get(detail_url)

        self.assertContains(response, detail_url)
        self.assertIn(detail_url, response.data["api_url"])
        self.assertEqual(self.vulnerability1.advisory_uid, response.data["advisory_uid"])
        self.assertEqual("ghsa", response.data["datasource_id"])
        self.assertEqual(str(self.vulnerability1.uuid), response.data["uuid"])
        self.assertEqual("0.0", response.data["risk_score"])
        self.assertEqual(["pkg:pypi/idna@3.7"], response.data["fixed_by_packages"])
        self.assertEqual(1, len(response.data["affected_packages"]))
        self.assertEqual(1, len(response.data["affected_products"]))

    def test_api_vulnerabilities_detail_endpoint_affected_products_permission(self):
        basic_user = create_user("basic_user", self.dataspace)
        detail_url = reverse("api_v2:vulnerability-detail", args=[self.vulnerability1.uuid])
        self.client.login(username=basic_user.username, password="secret")

        response = self.client.get(detail_url)
        self.assertEqual(200, response.status_code)
        self.assertEqual([], response.data["affected_products"])

        assign_perm("view_product", basic_user, self.product1)
        response = self.client.get(detail_url)
        affected_product_uuids = [product["uuid"] for product in response.data["affected_products"]]
        self.assertEqual([str(self.product1.uuid)], affected_product_uuids)

    def test_api_vulnerability_analysis_list_endpoint_results(self):
        self.client.login(username="super_user", password="secret")
        make_vulnerability_analysis(self.product_package1, self.vulnerability1)
        make_vulnerability_analysis(self.product_package1, self.vulnerability2)
        make_vulnerability_analysis(self.product_package1, self.vulnerability3)

        with self.assertMaxQueries(9):
            response = self.client.get(self.analysis_list_url)

        self.assertEqual(3, response.data["count"])

    def test_api_vulnerability_analysis_list_endpoint_filters(self):
        self.client.login(username="super_user", password="secret")
        make_vulnerability_analysis(self.product_package1, self.vulnerability1, is_reachable=True)
        make_vulnerability_analysis(self.product_package1, self.vulnerability2)

        data = {"is_reachable": "yes"}
        response = self.client.get(self.analysis_list_url, data)
        self.assertEqual(1, response.data["count"])
        self.assertContains(response, self.vulnerability1.advisory_id)
        self.assertNotContains(response, self.vulnerability2.advisory_id)

        data = {"is_reachable": "no"}
        response = self.client.get(self.analysis_list_url, data)
        self.assertEqual(0, response.data["count"])
        self.assertNotContains(response, self.vulnerability1.advisory_id)
        self.assertNotContains(response, self.vulnerability2.advisory_id)

    def test_api_vulnerability_analysis_detail_endpoint(self):
        self.client.login(username="super_user", password="secret")

        analysis1 = make_vulnerability_analysis(
            self.product_package1, self.vulnerability1, is_reachable=True
        )
        detail_url = reverse("api_v2:vulnerabilityanalysis-detail", args=[analysis1.uuid])
        make_vulnerability_analysis(self.product_package1, self.vulnerability2)
        make_vulnerability_analysis(self.product_package1, self.vulnerability3)

        with self.assertMaxQueries(7):
            response = self.client.get(detail_url)

        self.assertContains(response, detail_url)
        self.assertIn(detail_url, response.data["api_url"])
        self.assertEqual(self.vulnerability1.advisory_uid, response.data["advisory_uid"])
        self.assertEqual(str(analysis1.uuid), response.data["uuid"])
        self.assertTrue(response.data["is_reachable"])

    def test_api_vulnerability_analysis_detail_endpoint_applied_by_preset_and_authors(self):
        self.client.login(username="super_user", password="secret")

        human_analysis = make_vulnerability_analysis(
            self.product_package1,
            self.vulnerability1,
            created_by=self.super_user,
            last_modified_by=self.super_user,
        )
        detail_url = reverse("api_v2:vulnerabilityanalysis-detail", args=[human_analysis.uuid])
        response = self.client.get(detail_url)
        self.assertIsNone(response.data["applied_by_preset"])
        self.assertEqual(self.super_user.username, response.data["created_by"])
        self.assertEqual(self.super_user.username, response.data["last_modified_by"])

        preset = make_analysis_preset(self.dataspace, state=AnalysisPreset.State.NOT_AFFECTED)
        apply_preset_for_vulnerabilities(preset, self.product1, [self.vulnerability2.pk])
        auto_analysis = VulnerabilityAnalysis.objects.get(vulnerability=self.vulnerability2)
        detail_url = reverse("api_v2:vulnerabilityanalysis-detail", args=[auto_analysis.uuid])

        response = self.client.get(detail_url)
        self.assertEqual(preset.name, response.data["applied_by_preset"])
        self.assertIsNone(response.data["created_by"])
        self.assertIsNone(response.data["last_modified_by"])

    def test_api_vulnerability_analysis_list_endpoint_filters_applied_by_preset(self):
        self.client.login(username="super_user", password="secret")
        make_vulnerability_analysis(self.product_package1, self.vulnerability1)
        preset = make_analysis_preset(self.dataspace, state=AnalysisPreset.State.NOT_AFFECTED)
        apply_preset_for_vulnerabilities(preset, self.product1, [self.vulnerability2.pk])

        data = {"applied_by_preset__isnull": "true"}
        response = self.client.get(self.analysis_list_url, data)
        self.assertEqual(1, response.data["count"])
        self.assertContains(response, self.vulnerability1.advisory_id)
        self.assertNotContains(response, self.vulnerability2.advisory_id)

        data = {"applied_by_preset__isnull": "false"}
        response = self.client.get(self.analysis_list_url, data)
        self.assertEqual(1, response.data["count"])
        self.assertNotContains(response, self.vulnerability1.advisory_id)
        self.assertContains(response, self.vulnerability2.advisory_id)

    def test_api_vulnerability_analysis_endpoint_create_product_permission(self):
        basic_user = add_perm(
            create_user("basic_user", self.dataspace), "add_vulnerabilityanalysis"
        )
        assign_perm("view_product", basic_user, self.product1)
        self.client.login(username=basic_user.username, password="secret")
        product_package1_url = reverse(
            "api_v2:productpackage-detail", args=[self.product_package1.uuid]
        )
        data = {
            "product_package": product_package1_url,
            "vulnerability": reverse(
                "api_v2:vulnerability-detail", args=[self.vulnerability1.uuid]
            ),
            "state": VulnerabilityAnalysis.State.RESOLVED,
        }

        response = self.client.post(self.analysis_list_url, data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("product_package", response.data)

        other_dataspace = Dataspace.objects.create(name="Other")
        other_vulnerability = make_vulnerability(other_dataspace)
        assign_perm("change_product", basic_user, self.product1)
        data["vulnerability"] = reverse(
            "api_v2:vulnerability-detail", args=[other_vulnerability.uuid]
        )
        response = self.client.post(self.analysis_list_url, data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertEqual(["vulnerability"], list(response.data))

        data["vulnerability"] = reverse(
            "api_v2:vulnerability-detail", args=[self.vulnerability1.uuid]
        )
        response = self.client.post(self.analysis_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)

    def test_api_vulnerability_analysis_endpoint_create(self):
        self.client.login(username="super_user", password="secret")
        response = self.client.post(self.analysis_list_url)
        expected = {
            "product_package": ["This field is required."],
            "vulnerability": ["This field is required."],
        }
        self.assertEqual(expected, response.data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

        product_package1_detail_url = reverse(
            "api_v2:productpackage-detail", args=[self.product_package1.uuid]
        )
        vulnerability1_detail_url = reverse(
            "api_v2:vulnerability-detail", args=[self.vulnerability1.uuid]
        )

        data = {
            "product_package": product_package1_detail_url,
            "vulnerability": vulnerability1_detail_url,
            "state": VulnerabilityAnalysis.State.RESOLVED,
            "justification": VulnerabilityAnalysis.Justification.CODE_NOT_PRESENT,
            "responses": [VulnerabilityAnalysis.Response.CAN_NOT_FIX],
            "detail": "detail",
            "is_reachable": True,
        }

        response = self.client.post(self.analysis_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        self.assertIn(product_package1_detail_url, response.data["product_package"])
        self.assertIn(vulnerability1_detail_url, response.data["vulnerability"])
        self.assertEqual(self.vulnerability1.advisory_uid, response.data["advisory_uid"])
        self.assertEqual("resolved", response.data["state"])
        self.assertEqual("code_not_present", response.data["justification"])
        self.assertEqual("detail", response.data["detail"])
        self.assertEqual(["can_not_fix"], response.data["responses"])
        self.assertTrue(response.data["is_reachable"])

    def test_api_vulnerability_analysis_endpoint_patch(self):
        self.client.login(username="super_user", password="secret")
        analysis1 = make_vulnerability_analysis(self.product_package1, self.vulnerability1)
        self.assertIsNone(analysis1.is_reachable)
        detail_url = reverse("api_v2:vulnerabilityanalysis-detail", args=[analysis1.uuid])

        data = {"is_reachable": True}
        response = self.client.patch(detail_url, data, content_type="application/json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertTrue(response.data["is_reachable"])
        analysis1.refresh_from_db()
        self.assertTrue(analysis1.is_reachable)

        data = {"is_reachable": False}
        response = self.client.patch(detail_url, data, content_type="application/json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertFalse(response.data["is_reachable"])
        analysis1.refresh_from_db()
        self.assertFalse(analysis1.is_reachable)

    def test_api_vulnerability_analysis_endpoint_patch_clears_applied_by_preset(self):
        self.client.login(username="super_user", password="secret")
        preset = make_analysis_preset(self.dataspace, state=AnalysisPreset.State.NOT_AFFECTED)
        apply_preset_for_vulnerabilities(preset, self.product1, [self.vulnerability1.pk])
        analysis = VulnerabilityAnalysis.objects.get(vulnerability=self.vulnerability1)
        self.assertEqual(preset, analysis.applied_by_preset)
        detail_url = reverse("api_v2:vulnerabilityanalysis-detail", args=[analysis.uuid])

        data = {"state": VulnerabilityAnalysis.State.EXPLOITABLE}
        response = self.client.patch(detail_url, data, content_type="application/json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertIsNone(response.data["applied_by_preset"])
        analysis.refresh_from_db()
        self.assertIsNone(analysis.applied_by_preset)
        self.assertEqual(VulnerabilityAnalysis.State.EXPLOITABLE, analysis.state)
