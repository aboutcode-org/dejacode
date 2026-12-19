#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import datetime
import io
import json
from unittest import mock
from unittest.mock import patch
from urllib.parse import quote

from django.contrib.contenttypes.models import ContentType
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.shortcuts import resolve_url
from django.test import Client
from django.test import TestCase
from django.test.utils import override_settings
from django.urls import reverse
from django.utils.encoding import force_str

from guardian.shortcuts import assign_perm
from guardian.shortcuts import get_user_perms
from guardian.shortcuts import remove_perm

from component_catalog.models import Component
from component_catalog.models import ComponentAssignedPackage
from component_catalog.models import ComponentKeyword
from component_catalog.models import Package
from component_catalog.tests import make_package
from dejacode_toolkit import scancodeio
from dje.models import Dataspace
from dje.models import DataspaceConfiguration
from dje.models import History
from dje.outputs import get_spdx_extracted_licenses
from dje.tests import MaxQueryMixin
from dje.tests import add_perms
from dje.tests import create_superuser
from dje.tests import create_user
from internal_notifications.models import Notification
from license_library.models import License
from license_library.tests import make_license
from organization.models import Owner
from policy.models import UsagePolicy
from policy.tests import make_usage_policy
from product_portfolio.forms import ProductForm
from product_portfolio.forms import ProductGridConfigurationForm
from product_portfolio.forms import ProductPackageForm
from product_portfolio.models import CodebaseResource
from product_portfolio.models import Product
from product_portfolio.models import ProductComponent
from product_portfolio.models import ProductItemPurpose
from product_portfolio.models import ProductPackage
from product_portfolio.models import ProductPolicyViolation
from product_portfolio.models import ProductRelationStatus
from product_portfolio.models import ProductStatus
from product_portfolio.models import ScanCodeProject
from product_portfolio.tests import make_product
from product_portfolio.tests import make_product_dependency
from product_portfolio.tests import make_product_package
from product_portfolio.tests import make_product_status
from product_portfolio.views import ManageComponentGridView
from product_portfolio.views import ProductListVersionsView
from product_portfolio.views import ProductTabInventoryView
from vulnerabilities.models import VulnerabilityAnalysis
from vulnerabilities.tests import make_vulnerability
from vulnerabilities.tests import make_vulnerability_analysis
from vulnerabilities.triage.models import AnalysisPreset
from vulnerabilities.triage.models import ProductTriageRuleset
from vulnerabilities.triage.models import TriageAction
from vulnerabilities.triage.models import TriageRuleset
from workflow.models import Request
from workflow.models import RequestTemplate


class ProductPortfolioViewsTestCase(MaxQueryMixin, TestCase):
    def setUp(self):
        self.dataspace = Dataspace.objects.create(name="nexB")
        self.alternate_dataspace = Dataspace.objects.create(name="Alternate")
        self.super_user = create_superuser("nexb_user", self.dataspace)
        self.basic_user = create_user("basic_user", self.dataspace)
        self.alternate_user = create_superuser("alternate_user", self.alternate_dataspace)

        self.product1 = Product.objects.create(
            name="Product1 With Space", version="1.0", dataspace=self.dataspace
        )
        self.product2 = Product.objects.create(
            name="Product2", version="2.0", dataspace=self.dataspace
        )

        self.alternate_product = Product.objects.create(
            name="AlternateProduct", version="1.0", dataspace=self.alternate_dataspace
        )

        self.component1 = Component.objects.create(
            name="Component1", version="1.0", dataspace=self.dataspace
        )

        self.package1 = make_package(self.dataspace, filename="package1")
        self.vulnerability1 = make_vulnerability(self.dataspace, affecting=self.package1)

    @override_settings(ANONYMOUS_USERS_DATASPACE="nexB")
    def test_product_portfolio_security_detail_view_no_cross_dataspace_access(self):
        self.client.login(username=self.super_user.username, password="secret")
        response = self.client.get(self.product1.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        response = self.client.get(self.alternate_product.get_absolute_url())
        self.assertEqual(response.status_code, 404)

        self.client.login(username=self.alternate_user.username, password="secret")
        response = self.client.get(self.product1.get_absolute_url())
        self.assertEqual(response.status_code, 404)
        response = self.client.get(self.alternate_product.get_absolute_url())
        self.assertEqual(response.status_code, 200)

    def test_product_portfolio_detail_view_access_with_space_in_version(self):
        self.client.login(username="nexb_user", password="secret")
        self.product1.name = "Product with spaces"
        self.product1.version = "v 2015-11 beta"
        self.product1.save()
        url = self.product1.get_absolute_url()
        self.assertIn("/Product+with+spaces/v+2015-11+beta/", url)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_product_portfolio_detail_view_secured_queryset(self):
        url = self.product1.get_absolute_url()
        self.client.login(username=self.basic_user.username, password="secret")
        self.assertEqual(404, self.client.get(url).status_code)

        assign_perm("view_product", self.basic_user, self.product1)
        self.assertEqual(200, self.client.get(url).status_code)

    def test_product_portfolio_detail_view_tab_inventory_and_hierarchy_availability(self):
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_absolute_url()
        expected1 = 'id="tab_inventory"'
        expected2 = 'id="tab_hierarchy"'

        response = self.client.get(url)
        self.assertNotContains(response, expected1)
        self.assertNotContains(response, expected2)

        ProductComponent.objects.create(
            product=self.product1, component=self.component1, dataspace=self.dataspace
        )
        with self.assertMaxQueries(28):
            response = self.client.get(url)
        self.assertContains(response, expected1)
        self.assertContains(response, expected2)

        data = {"components-review_status": "non_existing"}
        response = self.client.get(url, data=data)
        self.assertContains(response, expected1)
        self.assertContains(response, expected2)
        self.assertIn("Inventory", response.context["tabsets"])
        self.assertEqual(
            'Inventory <span class="badge bg-primary-subtle text-primary-emphasis">1</span>',
            response.context["tabsets"]["Inventory"]["label"],
        )

    def test_product_portfolio_detail_view_tab_inventory_availability(self):
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_absolute_url()
        expected = 'id="tab_inventory"'

        response = self.client.get(url)
        self.assertNotContains(response, expected)

        ProductPackage.objects.create(
            product=self.product1, package=self.package1, dataspace=self.dataspace
        )
        with self.assertMaxQueries(26):
            response = self.client.get(url)
        self.assertContains(response, expected)

        self.assertIn("Inventory", response.context["tabsets"])
        self.assertEqual(
            'Inventory <span class="badge bg-primary-subtle text-primary-emphasis">1</span>',
            response.context["tabsets"]["Inventory"]["label"],
        )

    def test_product_portfolio_detail_view_tab_permissions(self):
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_url("tab_inventory")
        ProductPackage.objects.create(
            product=self.product1, package=self.package1, dataspace=self.dataspace
        )
        response = self.client.get(url)
        self.assertTrue(response.context["has_edit_productcomponent"])
        self.assertTrue(response.context["has_delete_productcomponent"])
        self.assertTrue(response.context["has_edit_productpackage"])
        self.assertTrue(response.context["has_delete_productpackage"])
        self.assertContains(response, 'data-can-delete="yes"')

    def test_product_portfolio_detail_view_tab_activity(self):
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_absolute_url()
        expected = 'id="tab_activity"'
        response = self.client.get(url)
        self.assertContains(response, expected)
        self.assertIn("Activity", response.context["tabsets"])

    @mock.patch("dejacode_toolkit.scancodeio.ScanCodeIO.fetch_scan_data")
    def test_product_portfolio_scancodeio_project_status_view_product_permission(
        self, mock_fetch_scan_data
    ):
        mock_fetch_scan_data.return_value = {}
        project = ScanCodeProject.objects.create(
            product=self.product1,
            dataspace=self.dataspace,
            type=ScanCodeProject.ProjectType.LOAD_SBOMS,
            status=ScanCodeProject.Status.SUCCESS,
        )
        url = reverse("product_portfolio:scancodeio_project_status", args=[project.uuid])
        assign_perm("view_product", self.basic_user, self.product1)
        self.client.login(username=self.basic_user.username, password="secret")
        self.assertEqual(200, self.client.get(url).status_code)

        remove_perm("view_product", self.basic_user, self.product1)
        self.assertEqual(404, self.client.get(url).status_code)

    def test_product_portfolio_detail_view_tab_activit_view(self):
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_url("tab_activity")

        response = self.client.get(url)
        self.assertContains(response, "No actions yet")
        self.assertContains(response, "No requests yet")
        self.assertContains(response, "No changes yet")

        project = ScanCodeProject.objects.create(
            product=self.product1,
            dataspace=self.product1.dataspace,
            type=ScanCodeProject.ProjectType.LOAD_SBOMS,
            status=ScanCodeProject.Status.SUBMITTED,
        )

        response = self.client.get(url)
        self.assertTrue(response.context["has_projects_in_progress"])
        htmx_refresh = 'hx-trigger="load delay:10s" hx-swap="outerHTML"'
        self.assertContains(response, htmx_refresh)
        self.assertContains(response, "Actions are currently in progress.")
        self.assertContains(response, "Import SBOM")

        project.status = ScanCodeProject.Status.SUCCESS
        project.save()
        response = self.client.get(url)
        self.assertFalse(response.context["has_projects_in_progress"])
        self.assertContains(response, "Import SBOM")
        self.assertNotContains(response, "hx-trigger")
        self.assertNotContains(response, "Actions are currently in progress.")

        expected = "File:"
        download_url = reverse(
            "product_portfolio:scancodeio_project_download_input", args=[str(project.uuid)]
        )
        self.assertNotContains(response, expected)
        self.assertNotContains(response, download_url)
        project.input_file = ContentFile("Data", name="data.json")
        project.save()
        response = self.client.get(url)
        self.assertContains(response, expected)
        self.assertContains(response, download_url)

    def test_product_portfolio_detail_view_tab_activity_in_progress_any_type(self):
        """has_projects_in_progress is not limited to the ScanCode.io submitted types."""
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_url("tab_activity")

        project = ScanCodeProject.objects.create(
            product=self.product1,
            dataspace=self.product1.dataspace,
            type=ScanCodeProject.ProjectType.IMPROVE_FROM_PURLDB,
            status=ScanCodeProject.Status.IMPORT_STARTED,
        )

        response = self.client.get(url)
        self.assertTrue(response.context["has_projects_in_progress"])
        self.assertContains(response, "Actions are currently in progress.")

        project.status = ScanCodeProject.Status.SUCCESS
        project.save()
        response = self.client.get(url)
        self.assertFalse(response.context["has_projects_in_progress"])
        self.assertNotContains(response, "Actions are currently in progress.")

    def test_product_portfolio_detail_view_tab_dependency_view(self):
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_url("tab_dependencies")

        with self.assertMaxQueries(7):
            response = self.client.get(url)
        self.assertContains(response, "0 results")

        package2 = Package.objects.create(filename="package2", dataspace=self.dataspace)
        # Unresolved package dependency
        make_product_dependency(
            product=self.product1,
            for_package=self.package1,
        )
        # Resolved package dependency
        make_product_dependency(
            product=self.product1,
            for_package=self.package1,
            resolved_to_package=package2,
        )
        # Unresolved Product dependency
        make_product_dependency(
            product=self.product1,
            declared_dependency="pkg:type/name",
        )
        # Unresolved Product dependency
        make_product_dependency(
            product=self.product1,
            resolved_to_package=package2,
        )

        with self.assertMaxQueries(10):
            response = self.client.get(url)
        self.assertContains(response, "4 results")
        self.assertContains(response, 'href="/global_search/?q=pkg%3Atype/name"')

    def test_product_portfolio_detail_view_tab_vulnerability_queryset(self):
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_url("tab_vulnerabilities")

        with self.assertMaxQueries(12):
            response = self.client.get(url)
        self.assertContains(response, "0 results")

        p1 = make_package(self.dataspace, is_vulnerable=True)
        p2 = make_package(self.dataspace, is_vulnerable=True)
        p3 = make_package(self.dataspace, is_vulnerable=True)
        p4 = make_package(self.dataspace, is_vulnerable=True)
        product1 = make_product(self.dataspace, inventory=[p1, p2, p3, p4])

        self.assertEqual(4, product1.packages.count())
        self.assertEqual(4, product1.packages.vulnerable().count())

        url = product1.get_url("tab_vulnerabilities")
        with self.assertMaxQueries(16):
            response = self.client.get(url)
        self.assertContains(response, "4 results")

    def test_product_portfolio_tab_vulnerability_view_filters(self):
        self.client.login(username="nexb_user", password="secret")
        # The "Recommendation" column, and its triage_action filter, only render when the
        # product has at least one enabled TriageRuleset assigned to it.
        ruleset = TriageRuleset.objects.create(
            name="Upgrade Ruleset",
            recommended_action=TriageAction.UPGRADE,
            precedence=100,
            dataspace=self.dataspace,
        )
        ProductTriageRuleset.objects.create(
            product=self.product1, ruleset=ruleset, dataspace=self.dataspace
        )

        url = self.product1.get_url("tab_vulnerabilities")
        response = self.client.get(url)
        self.assertContains(response, "?vulnerabilities-triage_action=#vulnerabilities")
        self.assertContains(response, "?vulnerabilities-triage_action=upgrade#vulnerabilities")
        self.assertContains(
            response, "?vulnerabilities-vulnerability_analyses__state=#vulnerabilities"
        )

    def test_product_portfolio_tab_vulnerability_view_filters_toolbar(self):
        self.client.login(username="nexb_user", password="secret")
        package1 = make_package(self.dataspace)
        vulnerability1 = make_vulnerability(self.dataspace, affecting=[package1])
        product1 = make_product(self.dataspace, inventory=[package1])
        product_package1 = product1.productpackages.get(package=package1)
        make_vulnerability_analysis(
            product_package1, vulnerability1, state=VulnerabilityAnalysis.State.IN_TRIAGE
        )
        url = product1.get_url("tab_vulnerabilities")

        response = self.client.get(url)
        self.assertContains(response, '<span class="opacity-75">Risk:</span> All')
        self.assertContains(
            response, "?vulnerabilities-weighted_risk_score=critical#vulnerabilities"
        )
        self.assertContains(response, "?vulnerabilities-is_reachable=yes#vulnerabilities")
        self.assertContains(response, "?vulnerabilities-is_reachable=no#vulnerabilities")
        self.assertNotContains(response, "Clear search and filters")

        response = self.client.get(f"{url}?vulnerabilities-vulnerability_analyses__state=in_triage")
        self.assertContains(response, '<span class="opacity-75">Analysis:</span> In Triage')
        self.assertContains(response, f'href="{product1.get_absolute_url()}#vulnerabilities"')
        # The active filters are displayed in the toolbar in place of the breadcrumbs.
        self.assertNotContains(response, "fa-times-circle")

    def test_product_portfolio_tab_vulnerability_view_not_analyzed_filter(self):
        self.client.login(username="nexb_user", password="secret")
        package1 = make_package(self.dataspace)
        vulnerability1 = make_vulnerability(self.dataspace, affecting=[package1])
        analyzed_vulnerability = make_vulnerability(self.dataspace, affecting=[package1])
        product1 = make_product(self.dataspace, inventory=[package1])
        product_package1 = product1.productpackages.get(package=package1)
        make_vulnerability_analysis(product_package1, analyzed_vulnerability)
        url = product1.get_url("tab_vulnerabilities")

        # A partially analyzed package is included, displaying only its not analyzed entries.
        response = self.client.get(f"{url}?vulnerabilities-vulnerability_analyses__state=null")
        self.assertContains(response, '<span class="opacity-75">Analysis:</span> Not analyzed')
        self.assertContains(response, vulnerability1.advisory_id)
        self.assertNotContains(response, analyzed_vulnerability.advisory_id)
        self.assertNotContains(response, "No results.")

        make_vulnerability_analysis(product_package1, vulnerability1)
        response = self.client.get(f"{url}?vulnerabilities-vulnerability_analyses__state=null")
        self.assertContains(response, "No results.")

    def test_product_portfolio_tab_vulnerability_view_packages_row_rendering(self):
        self.client.login(username="nexb_user", password="secret")
        # Each have a unique vulnerability, and p1 p2 are sharing a common one.
        p1 = make_package(self.dataspace)
        p2 = make_package(self.dataspace)
        vulnerability1 = make_vulnerability(self.dataspace, affecting=[p1, p2])
        make_vulnerability(self.dataspace, affecting=[p1])
        product1 = make_product(self.dataspace, inventory=[p1, p2])
        pp1 = product1.productpackages.get(package=p1)

        url = product1.get_url("tab_vulnerabilities")
        response = self.client.get(url)
        expected = f"""
        <strong>
          <a href="{p1.get_absolute_url()}#vulnerabilities" target="_blank">{p1}</a>
        </strong>
        """
        self.assertContains(response, expected, html=True)

        expected = f"""
        <span data-bs-toggle="modal"
              data-bs-target="#vulnerability-analysis-modal"
              data-advisory-uid="{vulnerability1.advisory_uid}"
              data-package-identifier="{p1}"
              data-edit-url="/products/vulnerability_analysis/{pp1.uuid}/{vulnerability1.advisory_uid}/"
        >
        <button type="button" data-bs-toggle="tooltip" title="Add analysis" class="btn btn-link p-0"
                aria-label="Add analysis">
            <i class="far fa-edit fa-sm"></i>
          </button>
        </span>
        """
        self.assertContains(response, expected, html=True)

    def test_product_portfolio_tab_vulnerability_view_queries(self):
        self.client.login(username="nexb_user", password="secret")
        # Each have a unique vulnerability, and p1 p2 are sharing a common one.
        p1 = make_package(self.dataspace, is_vulnerable=True)
        p2 = make_package(self.dataspace, is_vulnerable=True)
        p3 = make_package(self.dataspace, is_vulnerable=True)
        vulnerability1 = make_vulnerability(self.dataspace, affecting=[p1, p2])
        vulnerability2 = make_vulnerability(self.dataspace, affecting=[p2, p3])
        product1 = make_product(self.dataspace, inventory=[p3])

        product_package1 = make_product_package(product1, package=p1)
        product_package2 = make_product_package(product1, package=p2)
        make_vulnerability_analysis(product_package1, vulnerability1)
        make_vulnerability_analysis(product_package2, vulnerability1)
        make_vulnerability_analysis(product_package2, vulnerability2)

        url = product1.get_url("tab_vulnerabilities")
        with self.assertMaxQueries(15):
            self.client.get(url)

    def test_product_portfolio_tab_vulnerability_risk_threshold(self):
        self.client.login(username="nexb_user", password="secret")

        p1 = make_package(self.dataspace, risk_score=1.0)
        p2 = make_package(self.dataspace, risk_score=5.0)
        vulnerability1 = make_vulnerability(self.dataspace, affecting=[p1], risk_score=1.0)
        vulnerability2 = make_vulnerability(self.dataspace, affecting=[p2], risk_score=5.0)
        product1 = make_product(self.dataspace)
        pp1 = make_product_package(product1, package=p1)
        pp2 = make_product_package(product1, package=p2)
        self.assertEqual(1.0, pp1.weighted_risk_score)
        self.assertEqual(5.0, pp2.weighted_risk_score)

        url = product1.get_url("tab_vulnerabilities")
        response = self.client.get(url)
        self.assertContains(response, vulnerability1.advisory_id)
        self.assertContains(response, vulnerability2.advisory_id)
        self.assertContains(response, "2 results")
        self.assertNotContains(response, "A risk threshold filter at")

        product1.update(vulnerabilities_risk_threshold=3.0)
        response = self.client.get(url)
        self.assertNotContains(response, vulnerability1.advisory_id)
        self.assertContains(response, vulnerability2.advisory_id)
        self.assertContains(response, "1 results")
        self.assertContains(response, 'A risk threshold filter at "3.0" is currently applied.')

    def test_product_portfolio_tab_vulnerability_view_analysis_rendering(self):
        self.client.login(username="nexb_user", password="secret")
        # Each have a unique vulnerability, and p1 p2 are sharing a common one.
        p1 = make_package(self.dataspace, is_vulnerable=True, name="p1")
        p2 = make_package(self.dataspace, is_vulnerable=True, name="p2")
        vulnerability1 = make_vulnerability(self.dataspace, affecting=[p1, p2])
        product1 = make_product(self.dataspace)
        product_package1 = make_product_package(product1, package=p1)
        make_product_package(product1, package=p2)
        make_vulnerability_analysis(product_package1, vulnerability1)

        url = product1.get_url("tab_vulnerabilities")
        response = self.client.get(url)

        expected = """
        <td class="stretch-cell">
          <div class="d-flex flex-column h-100">
            <div class="d-flex align-items-center flex-wrap gap-2">
              <span class="badge bg-success-subtle text-success-emphasis">Resolved</span>
              <span class="small text-body-secondary">Code Not Present</span>
              <span class="badge bg-light text-body-secondary border fw-normal">Can Not Fix</span>
              <span class="badge bg-light text-body-secondary border fw-normal">Rollback</span>
            </div>
            <div class="small text-body-secondary mt-1" data-bs-toggle="popover"
                 data-bs-placement="top" data-bs-trigger="hover focus"
                 data-bs-html="true" data-bs-content="detail">
              <i class="fa-solid fa-circle-info text-muted me-1"></i>detail
            </div>
          </div>
        </td>
        """
        self.assertContains(response, expected, html=True)

    def test_product_portfolio_tab_vulnerability_view_package_card_summary(self):
        self.client.login(username="nexb_user", password="secret")
        package1 = make_package(self.dataspace)
        known_exploit_vulnerability = make_vulnerability(
            self.dataspace, affecting=[package1], exploitability=2.0
        )
        for index in range(5):
            make_vulnerability(self.dataspace, affecting=[package1])
        product1 = make_product(self.dataspace, inventory=[package1])
        product_package1 = product1.productpackages.get(package=package1)
        make_vulnerability_analysis(product_package1, known_exploit_vulnerability)

        response = self.client.get(product1.get_url("tab_vulnerabilities"))
        self.assertContains(response, '<strong class="text-body">6</strong> vulnerabilities')
        self.assertContains(response, "1 known exploit<")
        self.assertContains(response, "1/6 analyzed")
        self.assertContains(response, "Show 1 more vulnerability\n")
        self.assertContains(
            response, f'id="vulnerabilities-{product_package1.id}" class="collapse show"'
        )

    def test_product_portfolio_tab_vulnerability_view_fixed_in_link(self):
        self.client.login(username="nexb_user", password="secret")
        package1 = make_package(
            self.dataspace, package_url="pkg:pypi/django@1.0", latest_non_vulnerable_version="2.0"
        )
        make_vulnerability(self.dataspace, affecting=[package1])
        product1 = make_product(self.dataspace, inventory=[package1])

        response = self.client.get(product1.get_url("tab_vulnerabilities"))
        latest_non_vulnerable_url = package1.get_latest_non_vulnerable_url()
        self.assertContains(response, f'<a href="{latest_non_vulnerable_url}" target="_blank"')
        self.assertContains(response, "Fixed in 2.0")

    def test_product_portfolio_tab_vulnerability_view_fully_analyzed_package_collapsed(self):
        self.client.login(username="nexb_user", password="secret")
        package1 = make_package(self.dataspace)
        vulnerability1 = make_vulnerability(self.dataspace, affecting=[package1])
        product1 = make_product(self.dataspace, inventory=[package1])
        product_package1 = product1.productpackages.get(package=package1)
        make_vulnerability_analysis(product_package1, vulnerability1)
        url = product1.get_url("tab_vulnerabilities")
        collapsed_body = f'id="vulnerabilities-{product_package1.id}" class="collapse"'

        response = self.client.get(url)
        self.assertContains(response, collapsed_body)
        self.assertContains(response, "vulnerabilities-collapse-toggle collapsed")

        # Expanded when a search or filter is active.
        response = self.client.get(f"{url}?vulnerabilities-q={package1.filename}")
        self.assertNotContains(response, collapsed_body)

    def test_product_portfolio_tab_vulnerability_view_aliases_menu(self):
        self.client.login(username="nexb_user", password="secret")
        package1 = make_package(self.dataspace)
        make_vulnerability(self.dataspace, affecting=[package1], aliases=["CVE-2024-0001"])
        product1 = make_product(self.dataspace, inventory=[package1])

        response = self.client.get(product1.get_url("tab_vulnerabilities"))
        expected = (
            '<a class="dropdown-item small" href="https://nvd.nist.gov/vuln/detail/CVE-2024-0001"'
        )
        self.assertContains(response, expected)

    def test_product_portfolio_tab_vulnerability_view_datasource_in_menu(self):
        self.client.login(username="nexb_user", password="secret")
        package1 = make_package(self.dataspace)
        make_vulnerability(self.dataspace, affecting=[package1], datasource_id="ghsa")
        product1 = make_product(self.dataspace, inventory=[package1])

        response = self.client.get(product1.get_url("tab_vulnerabilities"))
        expected = '<span class="dropdown-item-text small"><strong>Source:</strong> ghsa</span>'
        self.assertContains(response, expected)

    def test_product_portfolio_tab_vulnerability_view_curation_badges(self):
        self.client.login(username="nexb_user", password="secret")
        DataspaceConfiguration.objects.update_or_create(
            dataspace=self.dataspace, defaults={"vulnerablecode_url": "https://vcio/"}
        )
        package1 = make_package(self.dataspace)
        make_vulnerability(
            self.dataspace,
            affecting=[package1],
            advisory_id="GHSA-aaaa-bbbb-cccc",
            is_curation=True,
            curating_advisories=["https://vcio/advisories/nvd/CVE-2024-0001"],
            todo_count=2,
        )
        product1 = make_product(self.dataspace, inventory=[package1])

        response = self.client.get(product1.get_url("tab_vulnerabilities"))
        self.assertContains(response, '<i class="fas fa-check me-1"></i>Curated')
        self.assertContains(response, 'href="https://vcio/advisories/nvd/CVE-2024-0001"')
        self.assertContains(response, "nvd/CVE-2024-0001")
        self.assertContains(
            response, 'href="https://vcio/advisories/todos/?search=GHSA-aaaa-bbbb-cccc"'
        )
        self.assertContains(response, "2 ToDos")

    @mock.patch("dejacode_toolkit.vulnerablecode.VulnerableCode.is_configured")
    def test_product_portfolio_detail_view_include_tab_vulnerability_analysis_modal(
        self, mock_is_configured
    ):
        mock_is_configured.return_value = True
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_absolute_url()
        modal_id = 'id="vulnerability-analysis-modal"'
        modal_js = "$('#vulnerability-analysis-modal')"

        self.assertFalse(self.dataspace.enable_vulnerablecodedb_access)
        response = self.client.get(url)
        self.assertNotContains(response, modal_id)
        self.assertNotContains(response, modal_js)

        self.dataspace.enable_vulnerablecodedb_access = True
        self.dataspace.save()
        self.assertEqual(0, self.product1.get_vulnerability_qs().count())
        response = self.client.get(url)
        self.assertNotContains(response, modal_id)
        self.assertNotContains(response, modal_js)

        package1 = make_package(self.dataspace, is_vulnerable=True)
        make_product_package(self.product1, package=package1)
        self.assertEqual(1, self.product1.get_vulnerability_qs().count())
        response = self.client.get(url)
        self.assertContains(response, modal_id)
        self.assertContains(response, modal_js)
        self.assertContains(response, "csrf_header.js")

        # Ensure the CSRF script is present even if product is locked
        locked_status = make_product_status(self.dataspace)
        self.product1.update(configuration_status=locked_status)
        response = self.client.get(url)
        self.assertContains(response, "csrf_header.js")

    @mock.patch("dejacode_toolkit.vulnerablecode.VulnerableCode.is_configured")
    def test_product_portfolio_detail_view_tab_vulnerability_label(self, mock_is_configured):
        mock_is_configured.return_value = True
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_absolute_url()
        response = self.client.get(url)
        self.assertNotContains(response, "tab_vulnerabilities")

        self.dataspace.enable_vulnerablecodedb_access = True
        self.dataspace.save()
        make_product_package(self.product1)
        response = self.client.get(url)
        expected = 'aria-controls="tab_vulnerabilities" aria-selected="false" disabled="disabled"'
        self.assertContains(response, expected)
        expected = 'data-bs-toggle="tooltip" title="No vulnerabilities found in this Product"'
        self.assertContains(response, expected)

        package1 = make_package(self.dataspace, is_vulnerable=True)
        make_product_package(self.product1, package=package1)
        response = self.client.get(url)
        expected = 'Vulnerabilities<span class="badge'
        self.assertContains(response, expected)

    def test_product_portfolio_detail_view_object_type_filter_in_inventory_tab(self):
        self.client.login(username="nexb_user", password="secret")

        pc_valid = ProductComponent.objects.create(
            product=self.product1,
            component=self.component1,
            is_deployed=False,
            dataspace=self.dataspace,
        )
        pc2_custom = ProductComponent.objects.create(
            product=self.product1, name="temporary name", is_modified=True, dataspace=self.dataspace
        )
        self.package1.update(risk_score=1.0)
        pp1 = ProductPackage.objects.create(
            product=self.product1,
            package=self.package1,
            dataspace=self.dataspace,
        )

        response = self.client.get(self.product1.get_absolute_url())
        self.assertContains(response, 'id="tab_inventory"')

        url = self.product1.get_url("tab_inventory")
        response = self.client.get(url)
        pc_filterset = response.context["inventory_items"][""]

        expected = """
        <div class="dropdown-menu" id="id_inventory-object_type">
          <a href="?inventory-object_type=#inventory" class="dropdown-item active">All</a>
          <a href="?inventory-object_type=catalog#inventory" class="dropdown-item">
            Catalog Components
          </a>
          <a href="?inventory-object_type=custom#inventory" class="dropdown-item">
            Custom Components
          </a>
          <a href="?inventory-object_type=package#inventory" class="dropdown-item">
            Packages
          </a>
        </div>
        """
        self.assertIn(pc_valid, pc_filterset)
        self.assertIn(pc2_custom, pc_filterset)
        self.assertIn(pp1, pc_filterset)
        self.assertContains(response, expected, html=True)

        response = self.client.get(url + "?inventory-object_type=catalog")
        pc_filterset = response.context["inventory_items"][""]
        self.assertIn(pc_valid, pc_filterset)
        self.assertNotIn(pc2_custom, pc_filterset)
        self.assertNotIn(pp1, pc_filterset)

        response = self.client.get(url + "?inventory-object_type=custom")
        pc_filterset = response.context["inventory_items"][""]
        self.assertNotIn(pc_valid, pc_filterset)
        self.assertIn(pc2_custom, pc_filterset)
        self.assertNotIn(pp1, pc_filterset)

        response = self.client.get(url + "?inventory-object_type=package")
        pc_filterset = response.context["inventory_items"][""]
        self.assertNotIn(pc_valid, pc_filterset)
        self.assertNotIn(pc2_custom, pc_filterset)
        self.assertIn(pp1, pc_filterset)

        response = self.client.get(url + "?inventory-object_type=ANYTHINGELSE")
        pc_filterset = response.context["inventory_items"]
        self.assertEqual({}, pc_filterset)

        response = self.client.get(url + "?inventory-is_deployed=no")
        pc_filterset = response.context["inventory_items"][""]
        self.assertIn(pc_valid, pc_filterset)
        self.assertNotIn(pc2_custom, pc_filterset)
        self.assertNotIn(pp1, pc_filterset)

        response = self.client.get(url + "?inventory-is_modified=yes")
        pc_filterset = response.context["inventory_items"][""]
        self.assertNotIn(pc_valid, pc_filterset)
        self.assertIn(pc2_custom, pc_filterset)
        self.assertNotIn(pp1, pc_filterset)

        response = self.client.get(url + "?inventory-weighted_risk_score=low")
        pc_filterset = response.context["inventory_items"][""]
        self.assertNotIn(pc_valid, pc_filterset)
        self.assertNotIn(pc2_custom, pc_filterset)
        self.assertIn(pp1, pc_filterset)

    def test_product_portfolio_detail_view_review_status_filter_in_inventory_tab(self):
        self.client.login(username="nexb_user", password="secret")

        status1 = ProductRelationStatus.objects.create(label="s1", dataspace=self.dataspace)
        status2 = ProductRelationStatus.objects.create(label="s2", dataspace=self.dataspace)
        component2 = Component.objects.create(name="component2", dataspace=self.dataspace)
        pc1 = ProductComponent.objects.create(
            product=self.product1,
            component=self.component1,
            review_status=status1,
            dataspace=self.dataspace,
        )
        pc2 = ProductComponent.objects.create(
            product=self.product1,
            component=component2,
            review_status=status2,
            dataspace=self.dataspace,
        )
        pp1 = ProductPackage.objects.create(
            product=self.product1,
            package=self.package1,
            review_status=status1,
            dataspace=self.dataspace,
        )

        url = self.product1.get_url("tab_inventory")
        response = self.client.get(url)

        self.assertContains(response, self.component1.name)
        self.assertContains(response, component2.name)
        self.assertContains(response, self.package1.filename)

        self.assertContains(
            response,
            '<a href="?inventory-review_status=#inventory" class="dropdown-item active">All</a>',
        )
        expected1 = (
            f'<a href="?inventory-review_status={status1.label}#inventory" '
            f'class="dropdown-item">{status1.label}</a>'
        )
        self.assertContains(response, expected1)
        expected2 = (
            f'<a href="?inventory-review_status={status2.label}#inventory" '
            f'class="dropdown-item">{status2.label}</a>'
        )
        self.assertContains(response, expected2)

        response = self.client.get(url, data={"inventory-review_status": status1.label})
        pc_filterset = response.context["inventory_items"][""]
        self.assertIn(pc1, pc_filterset)
        self.assertNotIn(pc2, pc_filterset)
        self.assertIn(pp1, pc_filterset)

    def test_product_portfolio_detail_view_inventory_tab_filters(self):
        self.client.login(username=self.super_user.username, password="secret")

        package2 = Package.objects.create(filename="package2", dataspace=self.dataspace)
        pp1 = ProductPackage.objects.create(
            product=self.product1, package=self.package1, is_modified=True, dataspace=self.dataspace
        )
        pp2 = ProductPackage.objects.create(
            product=self.product1, package=package2, is_modified=False, dataspace=self.dataspace
        )

        url = self.product1.get_url("tab_inventory")
        response = self.client.get(url)
        self.assertContains(response, self.package1.filename)
        self.assertContains(response, package2.filename)

        data = {"inventory-is_modified": "yes"}
        response = self.client.get(url, data=data)
        pp_filterset = response.context["inventory_items"][""]
        self.assertIn(pp1, pp_filterset)
        self.assertNotIn(pp2, pp_filterset)

    def test_product_portfolio_detail_view_inventory_tab_compliance_alerts(self):
        self.client.login(username="nexb_user", password="secret")

        license_policy = UsagePolicy.objects.create(
            label="LicensePolicy",
            icon="icon",
            content_type=ContentType.objects.get_for_model(License),
            compliance_alert=UsagePolicy.Compliance.ERROR,
            dataspace=self.dataspace,
        )
        component_policy = UsagePolicy.objects.create(
            label="ComponentPolicy",
            icon="icon",
            content_type=ContentType.objects.get_for_model(Component),
            compliance_alert=UsagePolicy.Compliance.ERROR,
            dataspace=self.dataspace,
        )
        license1 = License.objects.create(
            key="l1",
            name="L1",
            short_name="L1",
            usage_policy=license_policy,
            owner=Owner.objects.create(name="Owner1", dataspace=self.dataspace),
            dataspace=self.dataspace,
        )
        pc = ProductComponent.objects.create(
            product=self.product1,
            component=self.component1,
            license_expression=license1.key,
            dataspace=self.dataspace,
        )

        self.component1.usage_policy = component_policy
        self.component1.save()
        self.assertEqual("error", pc.inventory_item_compliance_alert)

        self.assertTrue(self.super_user.dataspace.show_usage_policy_in_user_views)
        url = self.product1.get_url("tab_inventory")
        response = self.client.get(url)
        self.assertContains(response, "Compliance errors")
        self.assertContains(response, "table-danger")

    def test_product_portfolio_detail_view_inventory_tab_purpose_icon(self):
        self.client.login(username="nexb_user", password="secret")

        purpose = ProductItemPurpose.objects.create(
            label="Core",
            text="t",
            icon="icon",
            color_code="#123456",
            dataspace=self.dataspace,
        )
        ProductComponent.objects.create(
            product=self.product1,
            component=self.component1,
            purpose=purpose,
            dataspace=self.dataspace,
        )

        url = self.product1.get_url("tab_inventory")
        response = self.client.get(url)
        expected = (
            '<div class="text-nowrap">'
            '<i class="icon" style="color: #123456;"></i>'
            '<span class="ms-1">Core</span>'
            "</div>"
        )
        self.assertContains(response, expected, html=True)

    @mock.patch("dejacode_toolkit.scancodeio.ScanCodeIO.fetch_scan_list")
    @mock.patch("dejacode_toolkit.scancodeio.ScanCodeIO.is_configured")
    def test_product_portfolio_detail_view_inventory_tab_display_scan_features(
        self, mock_is_configured, mock_fetch_scan_list
    ):
        mock_is_configured.return_value = True
        self.client.login(username=self.super_user.username, password="secret")
        self.assertFalse(self.super_user.dataspace.enable_package_scanning)
        mock_fetch_scan_list.return_value = None

        url = self.product1.get_url("tab_inventory")
        expected1 = "#scan-package-modal"
        expected2 = "Submit Scan Request"
        response = self.client.get(url)
        self.assertNotContains(response, expected1)
        self.assertNotContains(response, expected2)

        self.super_user.dataspace.enable_package_scanning = True
        self.super_user.dataspace.save()

        self.assertFalse(self.product1.packages.exists())
        response = self.client.get(url)
        mock_fetch_scan_list.assert_not_called()
        self.assertNotContains(response, expected1)
        self.assertNotContains(response, expected2)

        self.package1.download_url = "https://download_url.value"
        self.package1.save()
        ProductPackage.objects.create(
            product=self.product1, package=self.package1, dataspace=self.dataspace
        )
        response = self.client.get(url)
        mock_fetch_scan_list.assert_called()
        self.assertContains(response, expected1)
        self.assertContains(response, expected2)

    def test_product_portfolio_tab_inventory_view_inject_scan_data(self):
        self.package1.update(download_url="https://download_url.value")
        package2 = make_package(self.dataspace, download_url="https://download_url2.value")
        scanned_product_package = make_product_package(self.product1, package=self.package1)
        unscanned_product_package = make_product_package(self.product1, package=package2)
        feature_grouped = {"": [scanned_product_package, unscanned_product_package]}
        scancodeio = mock.Mock()

        scancodeio.fetch_scans_by_download_url.return_value = {}
        self.assertIsNone(ProductTabInventoryView.inject_scan_data(scancodeio, feature_grouped))
        self.assertFalse(hasattr(scanned_product_package, "scan"))

        scan_uuid = "5f2cdda6-fe86-4587-81f1-4d407d4d2c02"
        scan = {"uuid": scan_uuid, "input_sources": [{"filename": "package1.zip"}]}
        scancodeio.fetch_scans_by_download_url.return_value = {self.package1.download_url: scan}
        injected = ProductTabInventoryView.inject_scan_data(scancodeio, feature_grouped)
        self.assertEqual(feature_grouped, injected)
        scancodeio.fetch_scans_by_download_url.assert_called_with(
            [self.package1.download_url, package2.download_url]
        )

        self.assertEqual(scan, scanned_product_package.scan)
        expected = reverse("component_catalog:scan_data_as_file", args=[scan_uuid, "package1.zip"])
        self.assertEqual(expected, scanned_product_package.scan["download_result_url"])
        expected = reverse(
            "product_portfolio:scan_delete_htmx", args=[scan_uuid, self.package1.uuid]
        )
        self.assertEqual(expected, scanned_product_package.scan["delete_url"])
        self.assertFalse(hasattr(unscanned_product_package, "scan"))

    def test_product_portfolio_detail_view_inventory_tab_display_vulnerabilities(self):
        ProductPackage.objects.create(
            product=self.product1, package=self.package1, dataspace=self.dataspace
        )
        self.client.login(username=self.super_user.username, password="secret")
        url = self.product1.get_url("tab_inventory")
        response = self.client.get(url)

        expected = f"""
        <a href="{self.package1.details_url}#vulnerabilities" class="vulnerability"
           data-bs-toggle="tooltip" title="Vulnerabilities">
          <i class="fas fa-bug"></i>1
        </a>
        """
        self.assertContains(response, expected, html=True)

    def test_product_portfolio_detail_view_feature_field_grouping_in_inventory_tab(self):
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_url("tab_inventory")
        self.client.get(url)

        pc_valid = ProductComponent.objects.create(
            product=self.product1,
            component=self.component1,
            is_deployed=False,
            dataspace=self.dataspace,
            feature="f2",
        )
        pc2_custom = ProductComponent.objects.create(
            product=self.product1,
            name="temporary name",
            is_modified=True,
            dataspace=self.dataspace,
            feature="f1",
        )
        pp1 = ProductPackage.objects.create(
            product=self.product1, package=self.package1, dataspace=self.dataspace, feature="f1"
        )

        response = self.client.get(url)
        feature_grouped = response.context["inventory_items"]
        expected = {
            "f1": [pc2_custom, pp1],
            "f2": [pc_valid],
        }
        self.assertEqual(expected, feature_grouped)

        self.assertContains(
            response, '<td colspan="100" class="sub-header"><strong>f1</strong></td>'
        )
        self.assertContains(
            response, '<td colspan="100" class="sub-header"><strong>f2</strong></td>'
        )

    def test_product_portfolio_detail_view_configuration_status(self):
        self.client.login(username="nexb_user", password="secret")

        configuration_status = ProductStatus.objects.create(
            label="Status1", dataspace=self.dataspace
        )
        self.product1.configuration_status = configuration_status
        self.product1.save()

        url = self.product1.get_absolute_url()
        response = self.client.get(url)

        self.assertContains(response, "Status1")
        self.assertContains(response, "Configuration status")

    def test_product_portfolio_detail_view_exclude_reference_data_label(self):
        url = self.product1.get_absolute_url()
        self.assertTrue(self.product1.dataspace.is_reference)
        self.client.login(username=self.super_user.username, password="secret")
        response = self.client.get(url)
        self.assertNotContains(response, "Reference Data")

    def test_product_portfolio_detail_view_workflow_request(self):
        self.client.login(username="nexb_user", password="secret")
        product_ct = ContentType.objects.get_for_model(Product)
        request_template_product = RequestTemplate.objects.create(
            name="P",
            description="D",
            dataspace=self.super_user.dataspace,
            is_active=True,
            content_type=product_ct,
        )
        product_request = Request.objects.create(
            title="Title",
            request_template=request_template_product,
            requester=self.super_user,
            content_object=self.product1,
            dataspace=self.dataspace,
        )

        component_ct = ContentType.objects.get_for_model(Component)
        request_template_component = RequestTemplate.objects.create(
            name="C",
            description="D",
            dataspace=self.super_user.dataspace,
            is_active=True,
            content_type=component_ct,
        )
        Request.objects.create(
            title="Title",
            request_template=request_template_component,
            requester=self.super_user,
            content_object=self.component1,
            dataspace=self.dataspace,
        )
        ProductComponent.objects.create(
            product=self.product1, component=self.component1, dataspace=self.dataspace
        )

        response = self.client.get(self.product1.get_absolute_url())

        # Request templates button dropdown
        self.assertContains(
            response,
            '<a class="btn btn-request dropdown-toggle" data-bs-toggle="dropdown" '
            '   role="button" href="#">Requests</a>',
            html=True,
        )
        self.assertContains(
            response,
            f'<a class="dropdown-item" href="{request_template_product.get_absolute_url()}'
            f'?content_object_id={self.product1.id}">',
        )

        # Request R icon link in Inventory tab
        expected = (
            f'<a href="{self.component1.get_absolute_url()}#activity" '
            f'data-bs-toggle="tooltip" title="Requests">'
        )
        self.assertContains(response, expected)

        # Activity tab
        self.assertContains(response, 'id="tab_activity"')
        url = self.product1.get_url("tab_activity")
        response = self.client.get(url)
        self.assertContains(response, product_request.get_absolute_url())
        self.assertContains(response, f"{product_request} {product_request.title}")
        self.assertContains(response, "Open")
        self.assertContains(response, request_template_product.name)

    def test_product_portfolio_detail_view_terms_tab(self):
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_absolute_url()

        owner1 = Owner.objects.create(name="Owner1", dataspace=self.dataspace)
        l1 = License.objects.create(
            key="l1",
            name="L1",
            short_name="L1",
            owner=owner1,
            is_active=False,
            dataspace=self.dataspace,
        )
        l2 = License.objects.create(
            key="l2",
            name="L2",
            short_name="L2",
            owner=owner1,
            is_active=False,
            dataspace=self.dataspace,
        )

        self.product1.license_expression = f"{l1.key} AND {l2.key}"
        self.product1.save()

        l1_str = f"{l1.short_name} ({l1.key})"
        l2_str = f"{l2.short_name} ({l2.key})"
        response = self.client.get(url)

        self.assertContains(response, 'id="tab_terms"')

        def no_whitespace(s):
            return "".join(force_str(s).split())

        expected = f"<td>{l1_str}</td><td>{l2_str}</td>"
        self.assertIn(no_whitespace(expected), no_whitespace(response.content))

        self.product1.license_expression = f"{l2.key} AND {l1.key}"
        self.product1.save()
        response = self.client.get(url)
        expected = f"<td>{l2_str}</td><td>{l1_str}</td>"
        self.assertIn(no_whitespace(expected), no_whitespace(response.content))

    def test_product_portfolio_detail_view_hierarchy_tab(self):
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_absolute_url()
        pc1 = ProductComponent.objects.create(
            product=self.product1,
            component=self.component1,
            dataspace=self.dataspace,
            feature="feature1",
        )
        pp1 = ProductPackage.objects.create(
            product=self.product1,
            package=self.package1,
            dataspace=self.dataspace,
            feature="feature2",
        )
        self.assertEqual(1, self.product1.productcomponents.count())
        self.assertEqual(1, self.product1.productpackages.count())

        response = self.client.get(url)
        self.assertIn("Hierarchy", response.context["tabsets"])

        hierarchy_fields = response.context["tabsets"]["Hierarchy"]["fields"]
        feature_grouped = hierarchy_fields[0][1]["relations_feature_grouped"]
        expected = {
            "feature1": [pc1],
            "feature2": [pp1],
        }
        self.assertEqual(expected, feature_grouped)

        expected_in_response = [
            f'<div id="product_{self.product1.id}" class="card bg-body-tertiary mb-2">',
            f'<div id="component_{pc1.id}" class="card bg-body-tertiary mb-2">',
            f'<div id="package_{pp1.id}" class="card bg-body-tertiary mb-2">',
            f"var target_id = 'product_{self.product1.id}'",
            f"var source_id = 'component_{pc1.id}'",
            f"var source_id = 'package_{pp1.id}'",
            f'<h4 class="feature-title text-center">{pc1.feature}</h4>',
            f'<h4 class="feature-title text-center">{pp1.feature}</h4>',
            '<i class="fa fa-briefcase cursor-help"></i>',
            '<i class="fa fa-puzzle-piece cursor-help"></i>',
            '<i class="fa fa-archive cursor-help"></i>',
        ]

        for expected in expected_in_response:
            self.assertContains(response, expected)

    def test_product_portfolio_detail_view_codebase_tab_loader(self):
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_absolute_url()
        response = self.client.get(url)
        self.assertNotIn("Codebase", response.context["tabsets"])

        CodebaseResource.objects.create(
            path="/path1/", product=self.product1, dataspace=self.dataspace
        )
        response = self.client.get(url)
        self.assertIn("Codebase", response.context["tabsets"])
        self.assertContains(response, "Fetching codebase resources...")
        tab_codebase_view_url = self.product1.get_url("tab_codebase")
        self.assertContains(response, tab_codebase_view_url)

    def test_product_portfolio_detail_view_codebase_tab_view(self):
        self.client.login(username="nexb_user", password="secret")
        tab_codebase_view_url = self.product1.get_url("tab_codebase")
        response = self.client.get(tab_codebase_view_url)

        self.assertContains(response, 'id="tab-codebase-search-input"')
        self.assertContains(response, "0 results")
        self.assertContains(response, '<span class="page-link">Page 1 of 1</span>')
        self.assertContains(response, "No results.")

        CodebaseResource.objects.create(
            path="/path1/", product=self.product1, dataspace=self.dataspace
        )
        CodebaseResource.objects.create(
            path="/path2/", product=self.product1, dataspace=self.dataspace
        )
        response = self.client.get(tab_codebase_view_url)
        self.assertContains(response, "2 results")
        self.assertContains(response, "/path1/")
        self.assertContains(response, "/path2/")

        data = {"codebase-q": "path1"}
        response = self.client.get(tab_codebase_view_url, data=data)
        self.assertContains(response, "1 results")
        self.assertContains(response, "/path1/")
        self.assertNotContains(response, "/path2/")

        data = {"codebase-is_deployment_path": "yes"}
        response = self.client.get(tab_codebase_view_url, data=data)
        self.assertContains(response, '<a href="?all=true#codebase">Clear search and filters</a>')
        self.assertContains(response, "0 results")
        self.assertNotContains(response, "/path1/")
        self.assertNotContains(response, "/path2/")

    def test_product_portfolio_detail_edit_productpackage_permissions(self):
        self.client.login(username=self.basic_user.username, password="secret")

        ProductPackage.objects.create(
            product=self.product1, package=self.package1, dataspace=self.dataspace
        )
        url = self.product1.get_absolute_url()

        edit_link = "#edit-productrelation-modal"
        edit_modal = "edit-productrelation-modal"
        delete_button = 'id="update-productrelation-delete"'

        assign_perm("view_product", self.basic_user, self.product1)
        response = self.client.get(url)
        self.assertNotContains(response, edit_link)
        self.assertNotContains(response, edit_modal)
        self.assertNotContains(response, delete_button)

        assign_perm("change_product", self.basic_user, self.product1)
        response = self.client.get(url)
        self.assertNotContains(response, edit_link)
        self.assertNotContains(response, edit_modal)
        self.assertNotContains(response, delete_button)

        add_perms(self.basic_user, ["change_product", "change_productpackage"])
        response = self.client.get(url)
        self.assertContains(response, edit_link)
        self.assertContains(response, edit_modal)
        self.assertNotContains(response, delete_button)

        add_perms(self.basic_user, ["delete_productpackage"])
        response = self.client.get(url)
        self.assertContains(response, delete_button)

    def test_product_portfolio_detail_edit_productcomponent_permissions(self):
        self.client.login(username=self.basic_user.username, password="secret")

        ProductComponent.objects.create(
            product=self.product1, component=self.component1, dataspace=self.dataspace
        )
        url = self.product1.get_absolute_url()

        edit_link = "#edit-productrelation-modal"
        edit_modal = "edit-productrelation-modal"
        delete_button = 'id="update-productrelation-delete"'

        assign_perm("view_product", self.basic_user, self.product1)
        response = self.client.get(url)
        self.assertNotContains(response, edit_link)
        self.assertNotContains(response, edit_modal)
        self.assertNotContains(response, delete_button)

        assign_perm("change_product", self.basic_user, self.product1)
        response = self.client.get(url)
        self.assertNotContains(response, edit_link)
        self.assertNotContains(response, edit_modal)
        self.assertNotContains(response, delete_button)

        add_perms(self.basic_user, ["change_product", "change_productcomponent"])
        response = self.client.get(url)
        self.assertContains(response, edit_link)
        self.assertContains(response, edit_modal)
        self.assertNotContains(response, delete_button)

        add_perms(self.basic_user, ["delete_productcomponent"])
        response = self.client.get(url)
        self.assertContains(response, delete_button)

    @mock.patch("dejacode_toolkit.scancodeio.ScanCodeIO.is_configured")
    def test_product_portfolio_detail_view_has_scan_all_packages(self, mock_is_configured):
        mock_is_configured.return_value = True

        self.client.login(username=self.basic_user.username, password="secret")
        self.assertFalse(self.basic_user.dataspace.enable_package_scanning)

        url = self.product1.get_absolute_url()
        response = self.client.get(url)
        self.assertEqual(404, response.status_code)

        assign_perm("view_product", self.basic_user, self.product1)
        response = self.client.get(url)
        self.assertEqual(200, response.status_code)
        self.assertFalse(response.context.get("has_scan_all_packages"))

        self.basic_user.dataspace.enable_package_scanning = True
        self.basic_user.dataspace.save()
        response = self.client.get(url)
        self.assertEqual(200, response.status_code)
        self.assertFalse(response.context.get("has_scan_all_packages"))

        assign_perm("change_product", self.basic_user, self.product1)
        response = self.client.get(url)
        self.assertEqual(200, response.status_code)
        self.assertTrue(response.context.get("has_scan_all_packages"))

    def test_product_portfolio_detail_view_display_purldb_features(self):
        self.client.login(username=self.super_user.username, password="secret")
        self.assertFalse(self.super_user.dataspace.enable_purldb_access)
        url = self.product1.get_absolute_url()

        expected1 = '<div class="dropdown-header">PurlDB</div>'
        expected2 = "<strong>Improve</strong> Packages from PurlDB"
        expected3 = self.product1.get_url("improve_packages_from_purldb")

        response = self.client.get(url)
        self.assertNotContains(response, expected1)
        self.assertNotContains(response, expected2)
        self.assertNotContains(response, expected3)

        self.dataspace.enable_purldb_access = True
        self.dataspace.save()
        url = self.product1.get_absolute_url()
        response = self.client.get(url)
        self.assertContains(response, expected1)
        self.assertContains(response, expected2)
        self.assertContains(response, expected3)

    def test_product_portfolio_detail_view_status_is_locked(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = self.product1.get_absolute_url()
        expected1 = (
            '<button type="button" class="btn btn-outline-dark dropdown-toggle" disabled>'
            '<i class="fas fa-tasks"></i> Manage'
            "</button>"
        )
        expected2 = (
            '<button type="button" class="btn btn-outline-dark dropdown-toggle" disabled>'
            '<i class="fas fa-toolbox"></i> Actions'
            "</button>"
        )
        expected3 = (
            "This product version is marked as read-only, preventing any modifications "
            "to its inventory."
        )

        locked_status = make_product_status(self.dataspace, is_locked=True)
        self.product1.update(configuration_status=locked_status)
        response = self.client.get(url)
        self.assertContains(response, expected1, html=True)
        self.assertContains(response, expected2, html=True)
        self.assertContains(response, expected3, html=True)

    def test_product_portfolio_list_view_secured_queryset(self):
        self.client.login(username=self.basic_user.username, password="secret")
        url = resolve_url("product_portfolio:product_list")
        response = self.client.get(url)
        self.assertContains(response, "No results.")
        self.assertEqual(0, len(response.context_data["object_list"]))

        assign_perm("view_product", self.basic_user, self.product1)
        response = self.client.get(url)
        self.assertEqual(1, len(response.context_data["object_list"]))
        self.assertIn(self.product1, response.context_data["object_list"])
        self.assertNotIn(self.product2, response.context_data["object_list"])

        self.client.login(username="nexb_user", password="secret")
        response = self.client.get(url)
        self.assertEqual(2, len(response.context_data["object_list"]))
        self.assertIn(self.product1, response.context_data["object_list"])
        self.assertIn(self.product2, response.context_data["object_list"])

    def test_product_portfolio_list_view_admin_links(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = resolve_url("product_portfolio:product_list")
        response = self.client.get(url)

        add_url = reverse("admin:product_portfolio_product_add")
        changelist_url = reverse("admin:product_portfolio_product_changelist")
        import_component_url = reverse("admin:product_portfolio_productcomponent_import")
        import_package_url = reverse("admin:product_portfolio_productpackage_import")
        import_codebaseresource_url = reverse("admin:product_portfolio_codebaseresource_import")
        expected3 = (
            f'<a href="{import_component_url}" class="dropdown-item">Import product components</a>'
        )
        expected4 = (
            f'<a href="{import_package_url}" class="dropdown-item">Import product packages</a>'
        )
        expected5 = (
            f'<a href="{import_codebaseresource_url}" class="dropdown-item">'
            f"Import codebase resources</a>"
        )

        self.assertNotContains(response, add_url, html=True)
        self.assertNotContains(response, changelist_url, html=True)
        self.assertContains(response, expected3, html=True)
        self.assertContains(response, expected4, html=True)
        self.assertContains(response, expected5, html=True)

        self.super_user.is_superuser = False
        self.super_user.is_staff = False
        self.super_user.save()
        response = self.client.get(url)
        self.assertNotContains(response, add_url, html=True)
        self.assertNotContains(response, changelist_url, html=True)
        self.assertNotContains(response, expected3, html=True)
        self.assertNotContains(response, expected4, html=True)
        self.assertNotContains(response, expected5, html=True)

        self.super_user.is_staff = True
        self.super_user.save()
        response = self.client.get(url)
        self.assertNotContains(response, add_url, html=True)
        self.assertNotContains(response, changelist_url, html=True)
        self.assertNotContains(response, expected3, html=True)
        self.assertNotContains(response, expected4, html=True)
        self.assertNotContains(response, expected5, html=True)

        perms = ["add_product", "change_product", "add_productcomponent"]
        self.super_user = add_perms(self.super_user, perms)
        response = self.client.get(url)
        self.assertNotContains(response, add_url, html=True)
        self.assertNotContains(response, changelist_url, html=True)
        self.assertContains(response, expected3, html=True)
        self.assertNotContains(response, expected4, html=True)
        self.assertNotContains(response, expected5, html=True)

        self.super_user = add_perms(self.super_user, ["add_productpackage"])
        response = self.client.get(url)
        self.assertContains(response, expected4, html=True)

        self.super_user = add_perms(self.super_user, ["add_codebaseresource"])
        response = self.client.get(url)
        self.assertContains(response, expected5, html=True)

    def test_product_portfolio_list_view_add_product_link(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = resolve_url("product_portfolio:product_list")
        response = self.client.get(url)

        add_url = reverse("product_portfolio:product_add")
        self.assertContains(response, add_url)

        self.super_user.is_superuser = False
        self.super_user.is_staff = False
        self.super_user.save()
        response = self.client.get(url)
        self.assertNotContains(response, add_url)

        perms = ["add_product"]
        self.super_user = add_perms(self.super_user, perms)
        response = self.client.get(url)
        self.assertContains(response, add_url)

    @mock.patch("dejacode_toolkit.scancodeio.ScanCodeIO.is_configured")
    def test_product_portfolio_details_view_admin_links(self, mock_is_configured):
        mock_is_configured.return_value = True

        self.client.login(username=self.super_user.username, password="secret")
        url = self.product1.get_absolute_url()
        self.super_user.dataspace.enable_package_scanning = True
        self.super_user.dataspace.save()

        manage_components_url = self.product1.get_manage_components_url()
        manage_packages_url = self.product1.get_manage_packages_url()
        expected_scan_all = "Scan all Packages"

        response = self.client.get(url)
        self.assertContains(response, expected_scan_all, html=True)
        self.assertContains(response, manage_components_url)
        self.assertContains(response, manage_packages_url)

        self.super_user.is_superuser = False
        self.super_user.is_staff = False
        self.super_user.save()
        response = self.client.get(url)
        self.assertEqual(404, response.status_code)

        self.super_user.is_staff = True
        self.super_user.save()
        response = self.client.get(url)
        self.assertEqual(404, response.status_code)

        assign_perm("view_product", self.super_user, self.product1)
        response = self.client.get(url)
        self.assertNotContains(response, expected_scan_all, html=True)
        self.assertNotContains(response, manage_components_url)
        self.assertNotContains(response, manage_packages_url)

        perms = ["change_productcomponent"]
        self.super_user = add_perms(self.super_user, perms)
        response = self.client.get(url)
        self.assertNotContains(response, expected_scan_all, html=True)
        self.assertNotContains(response, manage_components_url)
        self.assertNotContains(response, manage_packages_url)

        assign_perm("change_product", self.super_user, self.product1)
        response = self.client.get(url)
        self.assertContains(response, expected_scan_all, html=True)
        self.assertContains(response, manage_components_url)
        self.assertNotContains(response, manage_packages_url)

        self.super_user = add_perms(self.super_user, ["change_productpackage"])
        response = self.client.get(url)
        self.assertContains(response, expected_scan_all, html=True)
        self.assertContains(response, manage_components_url)
        self.assertContains(response, manage_packages_url)

        self.super_user.is_superuser = True
        self.super_user.save()
        response = self.client.get(url)
        self.assertContains(response, expected_scan_all, html=True)

    def test_product_portfolio_list_view_request_links(self):
        self.client.login(username="nexb_user", password="secret")

        product_ct = ContentType.objects.get_for_model(Product)
        request_template_product = RequestTemplate.objects.create(
            name="P",
            description="D",
            dataspace=self.super_user.dataspace,
            is_active=True,
            content_type=product_ct,
        )
        Request.objects.create(
            title="Title",
            request_template=request_template_product,
            requester=self.super_user,
            content_object=self.product1,
            dataspace=self.dataspace,
        )

        response = self.client.get(resolve_url("product_portfolio:product_list"))
        expected = f"""
        <a href="{self.product1.get_absolute_url()}#activity" class="r-link float-end"
           data-bs-toggle="tooltip" data-bs-placement="bottom" title="Request view">
            <span class="badge text-bg-request">R</span>
        </a>"""
        self.assertContains(response, expected, html=True)

    def test_product_portfolio_list_view_license_expression(self):
        self.client.login(username="nexb_user", password="secret")

        owner1 = Owner.objects.create(name="Owner1", dataspace=self.dataspace)
        l1 = License.objects.create(
            key="l1", name="L1", short_name="L1", owner=owner1, dataspace=self.dataspace
        )

        self.product1.license_expression = l1.key
        self.product1.save()
        self.assertIn(l1, self.product1.licenses.all())

        response = self.client.get(resolve_url("product_portfolio:product_list"))
        expected = (
            f'<td><span class="license-expression">'
            f'<a href="{l1.get_absolute_url()}" title="{l1.short_name}">{l1.key}</a>'
            f"</span></td>"
        )
        self.assertContains(response, expected, html=True)

    def test_product_portfolio_list_view_compare_button(self):
        self.client.login(username="nexb_user", password="secret")
        url = resolve_url("product_portfolio:product_list")
        response = self.client.get(url)
        expected = """
        <button id="compare_button" class="btn btn-outline-dark disabled"
          data-href="/products/compare/">
          <i class="fa-solid fa-code-compare"></i> Compare
        </button>
        """
        self.assertContains(response, expected, html=True)

    def test_product_portfolio_list_view_search(self):
        self.client.login(username="nexb_user", password="secret")
        url = resolve_url("product_portfolio:product_list")

        response = self.client.get(url)
        self.assertEqual(2, len(response.context_data["object_list"]))
        self.assertIn(self.product1, response.context_data["object_list"])
        self.assertIn(self.product2, response.context_data["object_list"])

        response = self.client.get(url + f"?q={self.product1.name}")
        self.assertContains(response, f'value="{self.product1.name}">')
        self.assertEqual(1, len(response.context_data["object_list"]))
        self.assertIn(self.product1, response.context_data["object_list"])
        self.assertNotIn(self.product2, response.context_data["object_list"])

        response = self.client.get(url + f"?q={self.product2.version}")
        self.assertEqual(1, len(response.context_data["object_list"]))
        self.assertNotIn(self.product1, response.context_data["object_list"])
        self.assertIn(self.product2, response.context_data["object_list"])

        ProductComponent.objects.create(
            product=self.product1, component=self.component1, dataspace=self.dataspace
        )
        response = self.client.get(url + f"?q={self.component1.name}")
        self.assertEqual(1, len(response.context_data["object_list"]))
        self.assertIn(self.product1, response.context_data["object_list"])
        self.assertNotIn(self.product2, response.context_data["object_list"])

        ProductPackage.objects.create(
            product=self.product1, package=self.package1, dataspace=self.dataspace
        )
        response = self.client.get(url + f"?q={self.package1.filename}")
        self.assertEqual(1, len(response.context_data["object_list"]))
        self.assertIn(self.product1, response.context_data["object_list"])
        self.assertNotIn(self.product2, response.context_data["object_list"])

        filename = self.package1.filename[1:-1]
        response = self.client.get(url + f"?q={filename}")
        self.assertEqual(1, len(response.context_data["object_list"]))
        self.assertIn(self.product1, response.context_data["object_list"])

    def test_product_portfolio_list_view_inventory_count(self):
        self.client.login(username="nexb_user", password="secret")
        url = resolve_url("product_portfolio:product_list")

        response = self.client.get(url)
        self.assertContains(response, "<td>0</td>", html=True)
        product1 = response.context_data["object_list"][0]
        self.assertEqual(0, product1.productinventoryitem_count)

        ProductComponent.objects.create(
            product=self.product1, component=self.component1, dataspace=self.dataspace
        )
        response = self.client.get(url)
        expected = f'<a href="{self.product1.get_absolute_url()}#inventory">1</a>'
        self.assertContains(response, expected, html=True)
        product1 = response.context_data["object_list"][0]
        self.assertEqual(1, product1.productinventoryitem_count)

        ProductPackage.objects.create(
            product=self.product1, package=self.package1, dataspace=self.dataspace
        )
        response = self.client.get(url)
        expected = f'<a href="{self.product1.get_absolute_url()}#inventory">2</a>'
        self.assertContains(response, expected, html=True)
        product1 = response.context_data["object_list"][0]
        self.assertEqual(2, product1.productinventoryitem_count)

    def test_product_portfolio_list_view_health(self):
        self.client.login(username="nexb_user", password="secret")
        url = resolve_url("product_portfolio:product_list")
        product_url = self.product1.get_absolute_url()

        # An empty inventory was never analyzed: no health badge
        response = self.client.get(url)
        self.assertNotContains(response, "</i> OK</span>")

        ProductComponent.objects.create(
            product=self.product1, component=self.component1, dataspace=self.dataspace
        )
        response = self.client.get(url)
        self.assertContains(response, "</i> OK</span>", count=1)

        # Vulnerable packages under the risk threshold are not OK
        self.product2.update(vulnerabilities_risk_threshold=8)
        ProductPackage.objects.create(
            product=self.product2,
            package=make_package(self.dataspace, risk_score=5),
            dataspace=self.dataspace,
        )
        response = self.client.get(url)
        self.assertContains(response, "</i> OK</span>", count=1)
        self.assertContains(response, 'title="Vulnerable packages"', count=1)

        owner = Owner.objects.create(name="Owner", dataspace=self.dataspace)
        license_content_type = ContentType.objects.get_for_model(License)
        for compliance_alert in [UsagePolicy.Compliance.ERROR, UsagePolicy.Compliance.WARNING]:
            usage_policy = UsagePolicy.objects.create(
                label=compliance_alert,
                icon="icon",
                content_type=license_content_type,
                compliance_alert=compliance_alert,
                dataspace=self.dataspace,
            )
            license = License.objects.create(
                key=compliance_alert,
                name=compliance_alert,
                short_name=compliance_alert,
                owner=owner,
                usage_policy=usage_policy,
                dataspace=self.dataspace,
            )
            ProductPackage.objects.create(
                product=self.product1,
                package=make_package(self.dataspace, risk_score=7.5),
                license_expression=license.key,
                dataspace=self.dataspace,
            )
        ProductPolicyViolation.objects.create(
            product=self.product1,
            rule_type="usage_policy_error",
            violation_count=3,
            dataspace=self.dataspace,
        )

        response = self.client.get(url)
        product1 = response.context_data["object_list"][0]
        self.assertEqual(7.5, product1.max_weighted_risk_score)
        self.assertEqual(1, product1.license_error_count)
        self.assertEqual(1, product1.license_warning_count)
        self.assertEqual(1, product1.policy_violation_count)
        self.assertContains(response, f'href="{product_url}#vulnerabilities"')
        expected = (
            '<span class="badge bg-warning-subtle text-warning-emphasis">'
            '<i class="fas fa-bug" aria-hidden="true"></i> 7.5</span>'
        )
        self.assertContains(response, expected, html=True)
        self.assertContains(
            response,
            f'href="{product_url}#compliance" data-bs-toggle="tooltip"'
            ' title="1 license with a compliance error"',
        )
        self.assertContains(
            response,
            f'href="{product_url}#compliance" data-bs-toggle="tooltip"'
            ' title="1 license with a compliance warning"',
        )
        self.assertContains(
            response,
            f'href="{product_url}#compliance" data-bs-toggle="tooltip"'
            ' title="1 policy rule triggered"',
        )
        self.assertNotContains(response, "</i> OK</span>")

        # Packages under the product risk threshold are not counted
        self.product1.update(vulnerabilities_risk_threshold=8)
        response = self.client.get(url)
        self.assertIsNone(response.context_data["object_list"][0].max_weighted_risk_score)
        self.assertContains(
            response,
            f'href="{product_url}#vulnerabilities" data-bs-toggle="tooltip"'
            ' title="Vulnerable packages"',
        )

        self.product1.update(vulnerabilities_risk_threshold=7.5)
        response = self.client.get(url)
        self.assertEqual(7.5, response.context_data["object_list"][0].max_weighted_risk_score)

        # A purpose without exposure weights the risk score to 0.0
        self.product1.update(vulnerabilities_risk_threshold=None)
        ProductPackage.objects.filter(product=self.product1).update(weighted_risk_score=0)
        response = self.client.get(url)
        self.assertContains(
            response,
            f'href="{product_url}#vulnerabilities" data-bs-toggle="tooltip"'
            ' title="Vulnerable packages"',
        )

    def test_product_portfolio_list_view_filter_bar(self):
        self.client.login(username="nexb_user", password="secret")
        url = resolve_url("product_portfolio:product_list")
        ProductStatus.objects.create(label="Released", dataspace=self.dataspace)

        response = self.client.get(url)
        for label in ["Status", "License", "Keyword", "Language"]:
            self.assertContains(response, f'data-filter-label="{label}"')
        self.assertContains(response, '<span class="opacity-75">Vulnerabilities:</span> All')
        self.assertContains(response, 'data-style="btn btn-sm btn-outline-dark"', count=4)
        self.assertNotContains(response, "Clear filters")

        response = self.client.get(url, {"configuration_status": "Released"})
        self.assertContains(response, 'data-style="btn btn-sm btn-outline-dark active"', count=1)
        self.assertContains(response, f'<a class="ms-auto small" href="{url}">Clear filters</a>')

    def test_product_portfolio_list_view_search_relevance_order(self):
        self.client.login(username="nexb_user", password="secret")
        url = resolve_url("product_portfolio:product_list")
        exact_match = make_product(self.dataspace, name="log")
        contains_match = make_product(self.dataspace, name="catalog")

        response = self.client.get(url, {"q": "log"})
        self.assertEqual([exact_match, contains_match], response.context_data["object_list"])

        response = self.client.get(url, {"q": "log", "sort": "name"})
        self.assertEqual([contains_match, exact_match], response.context_data["object_list"])

        # Without a containment match, the search falls back on the rank
        best_rank = make_product(self.dataspace, name="Tracer logger", version="logger")
        other_rank = make_product(self.dataspace, name="Alpha", version="logger")
        response = self.client.get(url, {"q": "loggers"})
        self.assertEqual([best_rank, other_rank], response.context_data["object_list"])

    def test_product_portfolio_list_view_modified_date_of_versions(self):
        self.client.login(username="nexb_user", password="secret")
        url = resolve_url("product_portfolio:product_list")
        latest_version = make_product(self.dataspace, name="Product3", version="2.0")
        recently_modified = make_product(self.dataspace, name="Product3", version="1.0")
        Product.unsecured_objects.filter(pk=latest_version.pk).update(
            last_modified_date=recently_modified.last_modified_date - datetime.timedelta(days=365)
        )

        response = self.client.get(url, {"sort": "-last_modified_date"})
        product3 = response.context_data["object_list"][0]
        self.assertEqual("2.0", product3.version)
        self.assertEqual(recently_modified.last_modified_date, product3.last_modified)

    def test_product_portfolio_list_view_num_queries(self):
        self.client.login(username="nexb_user", password="secret")
        self.make_product3_versions()

        with self.assertMaxQueries(13):
            self.client.get(resolve_url("product_portfolio:product_list"))

        url = resolve_url("product_portfolio:product_list_versions")
        with self.assertMaxQueries(6):
            self.client.get(url, {"name": "Product3", "parent": self.product1.uuid})

    def make_product3_versions(self):
        """Return the latest version, displayed in the product list row."""
        for version in ["1.35.15", "1.37.0", "13.3.3-build180"]:
            latest = make_product(
                self.dataspace, name="Product3", version=version, primary_language="C"
            )
        make_product(self.dataspace, name="Product3", version="1.0")
        make_product(self.alternate_dataspace, name="Product3", version="2.0")
        return latest

    def test_product_portfolio_list_view_locked_status(self):
        self.client.login(username="nexb_user", password="secret")
        url = resolve_url("product_portfolio:product_list")
        status = ProductStatus.objects.create(label="Released", dataspace=self.dataspace)
        self.product1.update(configuration_status=status)

        response = self.client.get(url)
        expected = (
            '<span class="badge d-inline-flex align-items-center gap-1 bg-body-tertiary'
            ' text-body-emphasis border fw-normal">Released</span>'
        )
        self.assertContains(response, expected, html=True)
        self.assertNotContains(response, "Inventory is locked")

        status.is_locked = True
        status.save()
        response = self.client.get(url)
        self.assertContains(response, 'title="Inventory is locked"')
        expected = (
            '<span class="badge d-inline-flex align-items-center gap-1 bg-body-tertiary'
            ' text-body-emphasis border fw-normal"'
            ' data-bs-toggle="tooltip" title="Inventory is locked">'
            '<i class="fas fa-lock fa-xs text-body-secondary h-auto w-auto" aria-hidden="true">'
            "</i>Released"
            "</span>"
        )
        self.assertContains(response, expected, html=True)

    def test_product_portfolio_list_view_filter_breadcrumbs(self):
        self.client.login(username="nexb_user", password="secret")
        url = resolve_url("product_portfolio:product_list")
        status = ProductStatus.objects.create(label="Released", dataspace=self.dataspace)

        response = self.client.get(
            url, {"configuration_status": status.label, "is_vulnerable": "yes"}
        )
        self.assertEqual([], response.context["filter"].get_filters_breadcrumbs())

        response = self.client.get(
            url, {"configuration_status": status.label, "affected_by": "CVE-1"}
        )
        breadcrumbs = response.context["filter"].get_filters_breadcrumbs()
        self.assertEqual(["affected_by"], [breadcrumb["field_name"] for breadcrumb in breadcrumbs])

    @override_settings(DEJACODE_PAGINATE_BY={"product": 2})
    def test_product_portfolio_list_view_one_row_per_product(self):
        self.client.login(username="nexb_user", password="secret")
        url = resolve_url("product_portfolio:product_list")
        self.make_product3_versions()

        response = self.client.get(url)
        self.assertContains(response, "3 products")
        self.assertEqual([self.product1, self.product2], response.context_data["object_list"])

        response = self.client.get(url, {"page": 2})
        product3 = response.context_data["object_list"][0]
        self.assertEqual("13.3.3-build180", product3.version)
        self.assertEqual(4, product3.matching_version_count)
        self.assertContains(response, f'aria-expanded="false" data-uuid="{product3.uuid}"')
        self.assertContains(response, "4 versions")

        response = self.client.get(url, {"primary_language": "C"})
        self.assertEqual("product", response.context["results_label"])
        self.assertEqual(3, response.context_data["object_list"][-1].matching_version_count)
        self.assertContains(response, "3 versions")

        response = self.client.get(url, {"q": "1.0"})
        product3 = response.context_data["object_list"][-1]
        self.assertEqual("1.0", product3.version)
        self.assertNotContains(response, 'hx-get="/products/versions/')

    def test_product_portfolio_list_view_sort_products(self):
        self.client.login(username="nexb_user", password="secret")
        url = resolve_url("product_portfolio:product_list")
        Product.unsecured_objects.filter(pk=self.product1.pk).update(
            last_modified_date="2020-01-01T00:00:00Z"
        )

        response = self.client.get(url, {"sort": "-name"})
        self.assertEqual([self.product2, self.product1], response.context_data["object_list"])

        response = self.client.get(url, {"sort": "last_modified_date"})
        self.assertEqual([self.product1, self.product2], response.context_data["object_list"])

        response = self.client.get(url, {"sort": "-last_modified_date"})
        self.assertEqual([self.product2, self.product1], response.context_data["object_list"])

    def test_product_portfolio_list_view_versions_toggle_url_encoding(self):
        self.client.login(username="nexb_user", password="secret")
        url = resolve_url("product_portfolio:product_list")
        make_product(self.dataspace, name="A&B<script>", version="1.0")
        make_product(self.dataspace, name="A&B<script>", version="2.0")

        response = self.client.get(url, {"q": "A&B<script>"})
        self.assertContains(response, "?name=A%26B%3Cscript%3E&amp;parent=")
        self.assertContains(response, "&amp;_list_filters=q%3DA%2526B%253Cscript%253E")
        self.assertNotContains(response, "A&B<script>")

    def test_product_portfolio_list_versions_view(self):
        self.client.login(username="nexb_user", password="secret")
        url = resolve_url("product_portfolio:product_list_versions")
        latest = self.make_product3_versions()
        data = {"name": "Product3", "parent": latest.uuid}

        response = self.client.get(url, data)
        versions = [product.version for product in response.context_data["products"]]
        self.assertEqual(["1.37.0", "1.35.15", "1.0"], versions)
        self.assertEqual(0, response.context_data["remaining_count"])

        response = self.client.get(url, {**data, "_list_filters": "primary_language=C&page=2"})
        versions = [product.version for product in response.context_data["products"]]
        self.assertEqual(["1.37.0", "1.35.15"], versions)

        # A version created since the list was loaded is not skipped
        make_product(self.dataspace, name="Product3", version="14.0")
        response = self.client.get(url, data)
        versions = [product.version for product in response.context_data["products"]]
        self.assertEqual(["14.0", "1.37.0", "1.35.15", "1.0"], versions)

        with mock.patch.object(ProductListVersionsView, "limit", 3):
            response = self.client.get(url, data)
            versions = [product.version for product in response.context_data["products"]]
            self.assertEqual(["14.0", "1.37.0", "1.35.15"], versions)
            self.assertContains(response, "Show 1 more version (1 remaining)")
            self.assertContains(response, "page=2")

            response = self.client.get(url, {**data, "page": 2})
            versions = [product.version for product in response.context_data["products"]]
            self.assertEqual(["1.0"], versions)
            self.assertEqual(0, response.context_data["remaining_count"])

            # Invalid pages fall back on the first or last page
            for page, expected in [("x", "14.0"), ("9" * 5000, "14.0"), ("9" * 20, "1.0")]:
                response = self.client.get(url, {**data, "page": page})
                self.assertEqual(expected, response.context_data["products"][0].version)

        self.assertEqual(404, self.client.get(url).status_code)
        for parent in ["", "<script>"]:
            response = self.client.get(url, {"name": "Product3", "parent": parent})
            self.assertEqual(404, response.status_code)

    def test_product_portfolio_list_versions_view_same_sort_key(self):
        self.client.login(username="nexb_user", password="secret")
        parent = make_product(self.dataspace, name="Product3", version="1.0")
        make_product(self.dataspace, name="Product3", version="1.00")
        self.assertEqual(
            *Product.unsecured_objects.filter(name="Product3").values_list(
                "version_sort_key", flat=True
            )
        )

        response = self.client.get(resolve_url("product_portfolio:product_list"))
        self.assertIn(parent, response.context_data["object_list"])

        url = resolve_url("product_portfolio:product_list_versions")
        response = self.client.get(url, {"name": "Product3", "parent": parent.uuid})
        versions = [product.version for product in response.context_data["products"]]
        self.assertEqual(["1.00"], versions)

    def test_product_portfolio_list_versions_view_preserved_filters(self):
        self.client.login(username="nexb_user", password="secret")
        self.make_product3_versions()
        url = resolve_url("product_portfolio:product_list_versions")

        response = self.client.get(url, {"name": "Product3", "parent": self.product1.uuid})
        self.assertNotContains(response, "_list_filters")

        list_filters = "primary_language=C&sort=name&page=2"
        data = {"name": "Product3", "parent": self.product1.uuid, "_list_filters": list_filters}
        response = self.client.get(url, data)
        self.assertContains(
            response, '?_list_filters=primary_language%3DC%26sort%3Dname%26page%3D2">1.37.0</a>'
        )

    def test_product_portfolio_list_view_object_permissions(self):
        self.make_product3_versions()
        visible_version = Product.unsecured_objects.get(name="Product3", version="1.37.0")
        assign_perm("view_product", self.basic_user, visible_version)
        self.client.login(username="basic_user", password="secret")

        response = self.client.get(resolve_url("product_portfolio:product_list"))
        self.assertEqual([visible_version], response.context_data["object_list"])
        self.assertEqual(1, response.context_data["object_list"][0].matching_version_count)
        self.assertNotContains(response, 'hx-get="/products/versions/')

        url = resolve_url("product_portfolio:product_list_versions")
        response = self.client.get(url, {"name": "Product3", "parent": visible_version.uuid})
        self.assertEqual([], list(response.context_data["products"]))

    def test_product_portfolio_list_versions_view_secured(self):
        url = resolve_url("product_portfolio:product_list_versions")
        self.make_product3_versions()
        make_product(self.alternate_dataspace, name="Product3", version="1.0")

        response = self.client.get(url, {"name": "Product3"})
        self.assertRedirects(response, f"/login/?next={url}%3Fname%3DProduct3")

        self.client.login(username="alternate_user", password="secret")
        response = self.client.get(url, {"name": "Product3", "parent": self.product1.uuid})
        versions = [product.version for product in response.context_data["products"]]
        self.assertEqual(["2.0", "1.0"], versions)

        self.client.login(username="basic_user", password="secret")
        response = self.client.get(url, {"name": "Product3", "parent": self.product1.uuid})
        self.assertEqual([], list(response.context_data["products"]))

    def test_product_portfolio_product_tree_comparison_view_proper(self):
        self.client.login(username="nexb_user", password="secret")
        url = resolve_url(
            "product_portfolio:product_tree_comparison",
            left_uuid=self.product1.uuid,
            right_uuid=self.product2.uuid,
        )
        response = self.client.get(url)
        expected = f'{self.product1} <i class="fas fa-exchange-alt mx-2"></i> {self.product2}'
        self.assertContains(response, expected)

        purpose = ProductItemPurpose.objects.create(
            label="Core", text="t", dataspace=self.dataspace
        )
        c1 = Component.objects.create(name="C", version="1.0", dataspace=self.dataspace)
        p1_c1 = ProductComponent.objects.create(
            product=self.product1, component=c1, dataspace=self.dataspace
        )
        p2_c1 = ProductComponent.objects.create(
            product=self.product2, component=c1, dataspace=self.dataspace
        )
        pkg1 = Package.objects.create(filename="pkg1", dataspace=self.dataspace)
        p1_pkg1 = ProductPackage.objects.create(
            product=self.product1, package=pkg1, dataspace=self.dataspace
        )
        p2_pkg1 = ProductPackage.objects.create(
            product=self.product2, package=pkg1, dataspace=self.dataspace
        )

        response = self.client.get(url)
        self.assertContains(response, "<td>Unchanged</td>")
        self.assertContains(response, "Unchanged (2)")

        p2_c1.notes = "New Notes"
        p2_c1.purpose = purpose
        p2_c1.save()
        p2_pkg1.feature = "feature"
        p2_pkg1.save()
        response = self.client.get(url)
        self.assertContains(response, "<td>Changed</td>")
        self.assertContains(response, "Changed (2)")
        left_diff_html = """
        <ul class="list-unstyled left-diff">
          <li>-<strong>Notes</strong></li>
          <li>-<strong>Purpose</strong>None</li>
        </ul>
        """
        self.assertContains(response, left_diff_html, html=True)
        right_diff_html = """
        <ul class="list-unstyled right-diff">
          <li>+<strong>Notes</strong>New Notes</li>
          <li>+<strong>Purpose</strong>Core</li>
        </ul>
        """
        self.assertContains(response, right_diff_html, html=True)

        response = self.client.get(url + "?exclude=purpose")
        left_diff_html = """
        <ul class="list-unstyled left-diff">
            <li>-<strong>Notes</strong></li>
        </ul>
        """
        self.assertContains(response, left_diff_html, html=True)
        right_diff_html = """
        <ul class="list-unstyled right-diff">
            <li>+<strong>Notes</strong>New Notes</li>
        </ul>
        """
        self.assertContains(response, right_diff_html, html=True)

        p2_c1.delete()
        p2_pkg1.delete()
        response = self.client.get(url)
        self.assertContains(response, "<td>Removed</td>")
        self.assertContains(response, "Removed (2)")

        p1_c1.delete()
        p1_pkg1.delete()
        ProductComponent.objects.create(
            product=self.product2, component=c1, dataspace=self.dataspace
        )
        ProductPackage.objects.create(product=self.product2, package=pkg1, dataspace=self.dataspace)
        response = self.client.get(url)
        self.assertContains(response, "<td>Added</td>")
        self.assertContains(response, "Added (2)")

        c2 = Component.objects.create(name=c1.name, version="2.0", dataspace=self.dataspace)
        pkg2 = Package.objects.create(
            filename=pkg1.filename, version="1.1", dataspace=self.dataspace
        )
        ProductComponent.objects.create(
            product=self.product1, component=c2, dataspace=self.dataspace
        )
        ProductPackage.objects.create(product=self.product1, package=pkg2, dataspace=self.dataspace)
        response = self.client.get(url)
        self.assertContains(response, "<td>Updated</td>")
        self.assertContains(response, "Updated (2)")

        c3 = Component.objects.create(name="C", version="3.0", dataspace=self.dataspace)
        p1_c3 = ProductComponent.objects.create(
            product=self.product1, component=c3, dataspace=self.dataspace
        )
        response = self.client.get(url)
        self.assertContains(response, "<td>Added</td>")
        self.assertContains(response, "<td>Removed</td>")
        self.assertContains(response, "Updated (1)")
        self.assertContains(response, "Added (1)")
        self.assertContains(response, "Removed (2)")

        p1_c3.delete()
        ProductComponent.objects.create(
            product=self.product2, component=c3, dataspace=self.dataspace
        )
        response = self.client.get(url)
        self.assertContains(response, "<td>Added</td>")
        self.assertContains(response, "<td>Removed</td>")
        self.assertContains(response, "Updated (1)")
        self.assertContains(response, "Added (2)")
        self.assertContains(response, "Removed (1)")

        response = self.client.get(url, data={"download_xlsx": True})
        expected_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        self.assertEqual(expected_type, response.headers.get("Content-Type"))
        expected_disposition = "attachment; filename=product_comparison.xlsx"
        self.assertEqual(expected_disposition, response.headers.get("Content-Disposition"))

    def test_product_portfolio_product_tree_comparison_view_package_identifier(self):
        self.client.login(username="nexb_user", password="secret")
        url = resolve_url(
            "product_portfolio:product_tree_comparison",
            left_uuid=self.product1.uuid,
            right_uuid=self.product2.uuid,
        )

        p1 = Package(dataspace=self.dataspace)
        p1.set_package_url("pkg:bar/baz/pypdf@4.1.0")
        p1.save()
        pp1 = ProductPackage.objects.create(
            product=self.product1, package=p1, dataspace=self.dataspace
        )

        # Same name different type and namespace
        p2 = Package(dataspace=self.dataspace)
        p2.set_package_url("pkg:github/py-pdf/pypdf@4.2.0")
        p2.save()
        pp2 = ProductPackage.objects.create(
            product=self.product2, package=p2, dataspace=self.dataspace
        )

        response = self.client.get(url)
        expected = [("removed", pp1, None, None), ("added", None, pp2, None)]
        self.assertEqual(expected, response.context["rows"])

        # Same type, namespace, name combo
        p2.set_package_url("pkg:bar/baz/pypdf@4.2.0")
        p2.save()
        response = self.client.get(url)
        expected = [("updated", pp1, pp2, None)]
        self.assertEqual(expected, response.context["rows"])

        # More than 2 packages with same unique identifier
        p3 = Package(dataspace=self.dataspace)
        p3.set_package_url("pkg:bar/baz/pypdf@4.3.0")
        p3.save()
        pp3 = ProductPackage.objects.create(
            product=self.product2, package=p3, dataspace=self.dataspace
        )
        response = self.client.get(url)
        expected = [
            ("removed", pp1, None, None),
            ("added", None, pp2, None),
            ("added", None, pp3, None),
        ]
        self.assertEqual(expected, response.context["rows"])

    def test_product_portfolio_product_tree_comparison_view_secured_access(self):
        self.client.login(username=self.basic_user.username, password="secret")
        url = resolve_url(
            "product_portfolio:product_tree_comparison",
            left_uuid=self.product1.uuid,
            right_uuid=self.product2.uuid,
        )

        self.assertEqual(404, self.client.get(url).status_code)

        assign_perm("view_product", self.basic_user, self.product1)
        self.assertEqual(404, self.client.get(url).status_code)

        assign_perm("view_product", self.basic_user, self.product2)
        self.assertEqual(200, self.client.get(url).status_code)

    def test_authenticated_users_can_see_the_generate_attribution_button(self):
        self.client.login(username="nexb_user", password="secret")
        response = self.client.get(self.product1.get_absolute_url())
        expected = (
            f'<a class="btn btn-outline-dark" href="{self.product1.get_attribution_url()}"'
            f' target="_blank" data-bs-toggle="tooltip" title="Generate Attribution">'
        )
        self.assertContains(response, expected, status_code=200)

    @override_settings(REFERENCE_DATASPACE="nexB")
    def test_product_portfolio_list_view_alternate_user_access(self):
        self.client.login(username=self.alternate_user.username, password="secret")
        response = self.client.get(self.alternate_product.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        response = self.client.get(self.product1.get_absolute_url())
        self.assertEqual(response.status_code, 404)

        response = self.client.get(reverse("product_portfolio:product_list"))
        self.assertEqual(response.status_code, 200)

    def test_product_send_about_files_view(self):
        self.assertTrue(" " in self.product1.name)

        about_files_url = self.product1.get_about_files_url()
        self.assertEqual(302, self.client.get(about_files_url).status_code)

        self.client.login(username=self.basic_user.username, password="secret")
        self.assertEqual(404, self.client.get(about_files_url).status_code)

        self.client.login(username=self.super_user.username, password="secret")
        response = self.client.get(self.product1.get_absolute_url())
        self.assertContains(response, about_files_url)

        response = self.client.get(about_files_url)
        package_qs = Package.objects.filter(component__in=self.product1.components.all())
        self.assertEqual(0, package_qs.count())
        self.assertEqual(404, response.status_code)

        ProductComponent.objects.create(
            product=self.product1, component=self.component1, dataspace=self.dataspace
        )
        ComponentAssignedPackage.objects.create(
            component=self.component1, package=self.package1, dataspace=self.dataspace
        )

        response = self.client.get(about_files_url)
        self.assertEqual(200, response.status_code)
        self.assertEqual("application/zip", response["content-type"])
        self.assertEqual("183", response["content-length"])
        self.assertEqual(
            'attachment; filename="Product1_With_Space_1.0_about.zip"',
            response["content-disposition"],
        )

        # 2 Components assigned to same Package, only Package data is included
        component2 = Component.objects.create(name="Component2", dataspace=self.dataspace)
        ComponentAssignedPackage.objects.create(
            component=component2, package=self.package1, dataspace=self.dataspace
        )
        response = self.client.get(about_files_url)
        self.assertEqual(200, response.status_code)
        self.assertEqual("153", response["content-length"])

        ProductPackage.objects.create(
            product=self.product1, package=self.package1, dataspace=self.dataspace
        )
        response = self.client.get(about_files_url)
        self.assertEqual(200, response.status_code)
        self.assertEqual("153", response["content-length"])

        ComponentAssignedPackage.objects.all().delete()
        self.assertEqual(200, response.status_code)
        self.assertEqual("153", response["content-length"])

    @mock.patch("dje.tasks.scancodeio_submit_scan.delay")
    @mock.patch("dejacode_toolkit.scancodeio.ScanCodeIO.is_configured")
    def test_product_scan_all_packages_view(self, mock_is_configured, mock_scancodeio_submit_scan):
        mock_is_configured.return_value = True

        scan_all_packages_url = self.product1.get_scan_all_packages_url()
        response = self.client.get(scan_all_packages_url)
        self.assertEqual(405, response.status_code)
        response = self.client.post(scan_all_packages_url)
        self.assertEqual(302, response.status_code)

        self.client.login(username=self.super_user.username, password="secret")
        response = self.client.post(scan_all_packages_url)
        self.assertEqual(404, response.status_code)

        self.super_user.dataspace.enable_package_scanning = True
        self.super_user.dataspace.save()
        response = self.client.post(scan_all_packages_url)
        self.assertEqual(404, response.status_code)

        self.package1.download_url = "https://proper-url.com"
        self.package1.save()
        ProductPackage.objects.create(
            product=self.product1, package=self.package1, dataspace=self.dataspace
        )
        package2 = Package.objects.create(
            download_url="wrong://url", filename="package2", dataspace=self.dataspace
        )
        ProductPackage.objects.create(
            product=self.product1, package=package2, dataspace=self.dataspace
        )
        self.assertTrue(len(self.product1.all_packages))

        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            response = self.client.post(scan_all_packages_url, follow=True)

        self.assertRedirects(response, self.product1.get_absolute_url())
        self.assertContains(response, "Click here to see the Scans list.")
        self.assertContains(response, reverse("component_catalog:scan_list"))

        self.assertEqual(len(callbacks), 1)
        mock_scancodeio_submit_scan.assert_called_once_with(
            uris=[self.package1.download_url],
            user_uuid=self.super_user.uuid,
            dataspace_uuid=self.super_user.dataspace.uuid,
        )

        self.client.login(username=self.basic_user.username, password="secret")
        response = self.client.post(scan_all_packages_url)
        self.assertEqual(404, response.status_code)

        assign_perm("view_product", self.basic_user, self.product1)
        assign_perm("change_product", self.basic_user, self.product1)
        response = self.client.post(scan_all_packages_url)
        self.assertRedirects(response, self.product1.get_absolute_url())

    def test_product_portfolio_product_add_view_permission_access(self):
        add_url = reverse("product_portfolio:product_add")
        response = self.client.get(add_url)
        self.assertEqual(302, response.status_code)
        self.assertRedirects(response, f"/login/?next={add_url}")

        self.super_user.is_superuser = False
        self.super_user.is_staff = False
        self.super_user.save()
        self.client.login(username=self.super_user.username, password="secret")
        response = self.client.get(add_url)
        self.assertEqual(403, response.status_code)

        perms = ["add_product"]
        self.super_user = add_perms(self.super_user, perms)
        response = self.client.get(add_url)
        self.assertEqual(200, response.status_code)

    def test_product_portfolio_product_update_view_permission_access(self):
        change_url = self.product1.get_change_url()
        response = self.client.get(change_url)
        self.assertEqual(302, response.status_code)
        self.assertRedirects(response, f"/login/?next={quote(change_url)}")

        self.super_user.is_superuser = False
        self.super_user.is_staff = False
        self.super_user.save()
        self.client.login(username=self.super_user.username, password="secret")
        response = self.client.get(change_url)
        self.assertEqual(403, response.status_code)

        perms = ["change_product"]
        self.super_user = add_perms(self.super_user, perms)
        response = self.client.get(change_url)
        self.assertEqual(404, response.status_code)

        assign_perm("change_product", self.super_user, self.product1)
        response = self.client.get(change_url)
        self.assertEqual(200, response.status_code)

    def test_product_portfolio_product_add_view_create_proper(self):
        self.client.login(username=self.super_user.username, password="secret")
        self.assertTrue(self.super_user.is_superuser)
        add_url = reverse("product_portfolio:product_add")

        owner1 = Owner.objects.create(name="Owner1", dataspace=self.dataspace)
        l1 = License.objects.create(
            key="l1", name="L1", short_name="L1", owner=owner1, dataspace=self.dataspace
        )
        configuration_status = ProductStatus.objects.create(
            label="Status1", dataspace=self.dataspace
        )
        keyword = ComponentKeyword.objects.create(label="Keyword1", dataspace=self.dataspace)

        data = {
            "name": "Name",
            "version": "1.0",
            "owner": "Unknown",
            "license_expression": l1.key,
            "copyright": "Copyright",
            "notice_text": "Notice",
            "description": "Description",
            "keywords": keyword.label,
            "primary_language": "Python",
            "homepage_url": "https://nexb.com",
            "contact": "contact@nexb.com",
            "is_active": "on",
            "configuration_status": configuration_status.pk,
            "release_date": "2019-03-01",
            "submit": "Add Product",
        }

        response = self.client.post(add_url, data, follow=True)
        product = Product.objects.get_queryset(self.super_user).get(name="Name", version="1.0")
        self.assertEqual("Unknown", product.owner.name)
        self.assertEqual(configuration_status, product.configuration_status)
        self.assertEqual(l1.key, product.license_expression)
        expected = "Product &quot;Name 1.0&quot; was successfully created."
        self.assertContains(response, expected)

    def test_product_portfolio_product_update_view_proper(self):
        self.client.login(username=self.super_user.username, password="secret")
        self.assertTrue(self.super_user.is_superuser)
        change_url = self.product1.get_change_url()

        owner1 = Owner.objects.create(name="Owner1", dataspace=self.dataspace)
        l1 = License.objects.create(
            key="l1", name="L1", short_name="L1", owner=owner1, dataspace=self.dataspace
        )
        configuration_status = ProductStatus.objects.create(
            label="Status1", dataspace=self.dataspace
        )
        keyword = ComponentKeyword.objects.create(label="Keyword1", dataspace=self.dataspace)

        data = {
            "name": "Name",
            "version": "1.0",
            "owner": owner1.name,
            "license_expression": l1.key,
            "copyright": "Copyright",
            "notice_text": "Notice",
            "description": "Description",
            "keywords": keyword.label,
            "primary_language": "Python",
            "homepage_url": "https://nexb.com",
            "contact": "contact@nexb.com",
            "is_active": "on",
            "configuration_status": configuration_status.pk,
            "release_date": "2019-03-01",
            "submit": "Update Product",
        }

        response = self.client.post(change_url, data, follow=True)
        product = Product.objects.get_queryset(self.super_user).get(name="Name", version="1.0")
        self.assertEqual(owner1, product.owner)
        self.assertEqual(configuration_status, product.configuration_status)
        self.assertEqual(l1.key, product.license_expression)
        self.assertEqual([keyword.label], product.keywords)
        expected = "Product &quot;Name 1.0&quot; was successfully updated."
        self.assertContains(response, expected)

        keyword2 = ComponentKeyword.objects.create(label="Keyword2", dataspace=self.dataspace)
        data["keywords"] = keyword2.label
        change_url = product.get_change_url()
        response = self.client.post(change_url, data, follow=True)
        self.assertContains(response, expected)
        product = Product.objects.get_queryset(self.super_user).get(name="Name", version="1.0")
        self.assertEqual([keyword2.label], product.keywords)

        data["keywords"] = f"{keyword.label}, {keyword2.label}"
        response = self.client.post(change_url, data, follow=True)
        self.assertContains(response, expected)
        product = Product.objects.get_queryset(self.super_user).get(name="Name", version="1.0")
        self.assertEqual(sorted([keyword.label, keyword2.label]), sorted(product.keywords))

        data["keywords"] = ""
        response = self.client.post(change_url, data, follow=True)
        self.assertContains(response, expected)
        product = Product.objects.get_queryset(self.super_user).get(name="Name", version="1.0")
        self.assertEqual(0, len(product.keywords))

    def test_product_portfolio_product_update_view_no_changes(self):
        self.client.login(username=self.super_user.username, password="secret")
        self.assertTrue(self.super_user.is_superuser)
        change_url = self.product1.get_change_url()

        data = {
            "name": self.product1.name,
            "version": self.product1.version,
            "is_active": "on",
            "submit": "Update Product",
        }

        response = self.client.post(change_url, data, follow=True)
        expected = "No fields changed."
        self.assertContains(response, expected)

    def test_product_portfolio_product_update_view_is_active_false(self):
        self.client.login(username=self.super_user.username, password="secret")
        self.assertTrue(self.super_user.is_superuser)
        change_url = self.product1.get_change_url()

        data = {
            "name": self.product1.name,
            "version": self.product1.version,
            "submit": "Update Product",
        }

        response = self.client.post(change_url, data, follow=True)
        product_list_url = resolve_url("product_portfolio:product_list")
        self.assertRedirects(response, product_list_url)
        expected = f"Product &quot;{self.product1}&quot; was successfully updated."
        self.assertContains(response, expected)

    def test_product_portfolio_product_update_save_as_new(self):
        self.client.login(username=self.super_user.username, password="secret")

        self.assertTrue(self.super_user.is_superuser)
        add_url = reverse("product_portfolio:product_add")
        response = self.client.get(add_url)
        expected = 'value="Save as new"'
        self.assertNotContains(response, expected)

        self.super_user.is_superuser = False
        self.super_user.is_staff = False
        self.super_user.save()
        self.super_user = add_perms(self.super_user, ["change_product"])
        assign_perm("change_product", self.super_user, self.product1)
        change_url = self.product1.get_change_url()
        response = self.client.get(change_url)
        self.assertNotContains(response, expected)

        self.super_user = add_perms(self.super_user, ["add_product"])
        response = self.client.get(change_url)
        self.assertContains(response, expected)

        product_component = ProductComponent.objects.create(
            product=self.product1, component=self.component1, dataspace=self.dataspace
        )
        product_package = ProductPackage.objects.create(
            product=self.product1, package=self.package1, dataspace=self.dataspace
        )
        CodebaseResource.objects.create(
            path="/path1/",
            product=self.product1,
            product_component=product_component,
            product_package=product_package,
            dataspace=self.dataspace,
        )
        ruleset = TriageRuleset.objects.create(
            name="Upgrade Ruleset", precedence=100, dataspace=self.dataspace
        )
        ProductTriageRuleset.objects.create(
            product=self.product1, ruleset=ruleset, dataspace=self.dataspace
        )
        initial_product_count = Product.objects.get_queryset(self.super_user).count()

        data = {
            "name": self.product1.name,
            "version": "new version",
            "is_active": "on",
            "save_as_new": "Save as new",
        }

        response = self.client.post(change_url, data, follow=True)

        new_count = Product.objects.get_queryset(self.super_user).count()
        self.assertEqual(new_count, initial_product_count + 1)
        cloned_product = Product.objects.get_queryset(self.super_user).latest("id")
        self.assertRedirects(response, cloned_product.get_absolute_url())
        self.assertContains(response, "was successfully cloned.")

        self.assertNotEqual(self.product1.id, cloned_product.id)
        self.assertEqual(1, cloned_product.productcomponents.count())
        self.assertEqual(1, cloned_product.productpackages.count())
        self.assertEqual(1, cloned_product.codebaseresources.count())
        self.assertEqual(1, cloned_product.product_triage_rulesets.count())

        cloned_resource = cloned_product.codebaseresources.get()
        self.assertEqual(cloned_product.productcomponents.get(), cloned_resource.product_component)
        self.assertEqual(cloned_product.productpackages.get(), cloned_resource.product_package)
        cloned_resource.full_clean()

    def test_product_portfolio_product_clone_view(self):
        clone_url = self.product1.get_clone_url()
        self.client.login(username=self.basic_user.username, password="secret")

        assign_perm("view_product", self.basic_user, self.product1)
        response = self.client.get(clone_url)
        self.assertEqual(403, response.status_code)

        assign_perm("change_product", self.basic_user, self.product1)
        response = self.client.get(clone_url)
        self.assertEqual(403, response.status_code)

        self.basic_user = add_perms(self.basic_user, ["add_product"])
        response = self.client.get(clone_url)
        self.assertEqual(200, response.status_code)
        self.assertEqual(self.product1.name, response.context["form"]["name"].value())
        self.assertEqual("1.0 (copy)", response.context["form"]["version"].value())

        license1 = make_license(self.dataspace, key="license1")
        ProductComponent.objects.create(
            product=self.product1,
            component=self.component1,
            license_expression=license1.key,
            dataspace=self.dataspace,
        )
        ProductPackage.objects.create(
            product=self.product1,
            package=self.package1,
            license_expression=license1.key,
            dataspace=self.dataspace,
        )
        CodebaseResource.objects.create(
            path="/path1/", product=self.product1, dataspace=self.dataspace
        )
        make_product_dependency(self.product1)
        ruleset = TriageRuleset.objects.create(
            name="Upgrade Ruleset", precedence=100, dataspace=self.dataspace
        )
        ProductTriageRuleset.objects.create(
            product=self.product1, ruleset=ruleset, dataspace=self.dataspace
        )
        assign_perm("view_product", self.super_user, self.product1)
        initial_product_count = Product.objects.get_queryset(self.basic_user).count()

        data = {
            "name": self.product1.name,
            "version": "2.0",
            "copy_inventory": "on",
            "copy_codebase_resources": "on",
            "copy_triage_rulesets": "on",
            "copy_object_permissions": "on",
        }
        response = self.client.post(clone_url, data, follow=True)

        new_count = Product.objects.get_queryset(self.basic_user).count()
        self.assertEqual(new_count, initial_product_count + 1)
        cloned_product = Product.objects.get_queryset(self.basic_user).get(version="2.0")
        self.assertRedirects(response, cloned_product.get_absolute_url())
        self.assertContains(response, "was successfully cloned into")

        self.assertNotEqual(self.product1.id, cloned_product.id)
        self.assertEqual(1, cloned_product.productcomponents.count())
        self.assertEqual(1, cloned_product.productpackages.count())
        self.assertEqual(1, cloned_product.codebaseresources.count())
        self.assertEqual(1, cloned_product.dependencies.count())
        self.assertEqual(1, cloned_product.product_triage_rulesets.count())
        self.assertIn("view_product", get_user_perms(self.super_user, cloned_product))

        cloned_productcomponent = cloned_product.productcomponents.get()
        self.assertEqual(license1.key, cloned_productcomponent.license_expression)
        self.assertEqual([license1], list(cloned_productcomponent.licenses.all()))
        cloned_productpackage = cloned_product.productpackages.get()
        self.assertEqual(license1.key, cloned_productpackage.license_expression)
        self.assertEqual([license1], list(cloned_productpackage.licenses.all()))

        # Submitting the same name/version again is rejected.
        response = self.client.post(clone_url, data)
        self.assertEqual(200, response.status_code)
        expected = "Product with this Name and Version already exists."
        self.assertContains(response, expected)

        # Unchecking every option only creates the base Product.
        data["version"] = "3.0"
        data["copy_inventory"] = ""
        data["copy_codebase_resources"] = ""
        data["copy_triage_rulesets"] = ""
        data["copy_object_permissions"] = ""
        response = self.client.post(clone_url, data, follow=True)
        empty_clone = Product.objects.get_queryset(self.basic_user).get(version="3.0")
        self.assertEqual(0, empty_clone.productcomponents.count())
        self.assertEqual(0, empty_clone.productpackages.count())
        self.assertEqual(0, empty_clone.codebaseresources.count())
        self.assertEqual(0, empty_clone.dependencies.count())
        self.assertEqual(0, empty_clone.product_triage_rulesets.count())
        self.assertNotIn("view_product", get_user_perms(self.super_user, empty_clone))

    def test_product_portfolio_product_clone_view_relinks_codebase_resources(self):
        clone_url = self.product1.get_clone_url()
        self.client.login(username=self.super_user.username, password="secret")

        product_component = ProductComponent.objects.create(
            product=self.product1, component=self.component1, dataspace=self.dataspace
        )
        product_package = ProductPackage.objects.create(
            product=self.product1, package=self.package1, dataspace=self.dataspace
        )
        CodebaseResource.objects.create(
            path="/path1/",
            product=self.product1,
            product_component=product_component,
            product_package=product_package,
            dataspace=self.dataspace,
        )

        data = {
            "name": self.product1.name,
            "version": "2.0",
            "copy_inventory": "on",
            "copy_codebase_resources": "on",
        }
        self.client.post(clone_url, data)
        cloned_product = Product.unsecured_objects.get(name=self.product1.name, version="2.0")
        cloned_resource = cloned_product.codebaseresources.get()
        self.assertEqual(cloned_product.productcomponents.get(), cloned_resource.product_component)
        self.assertEqual(cloned_product.productpackages.get(), cloned_resource.product_package)
        cloned_resource.full_clean()

        # Without the inventory, the links to the source product relations are cleared.
        data["version"] = "3.0"
        data["copy_inventory"] = ""
        self.client.post(clone_url, data)
        cloned_product = Product.unsecured_objects.get(name=self.product1.name, version="3.0")
        cloned_resource = cloned_product.codebaseresources.get()
        self.assertIsNone(cloned_resource.product_component)
        self.assertIsNone(cloned_resource.product_package)
        cloned_resource.full_clean()

        source_resource = self.product1.codebaseresources.get()
        self.assertEqual(product_component, source_resource.product_component)
        self.assertEqual(product_package, source_resource.product_package)

    def test_product_portfolio_product_delete_view(self):
        delete_url = self.product1.get_delete_url()
        details_url = self.product1.get_absolute_url()
        self.client.login(username=self.basic_user.username, password="secret")

        assign_perm("view_product", self.basic_user, self.product1)
        response = self.client.get(details_url)
        self.assertEqual(200, response.status_code)
        self.assertNotContains(response, delete_url)

        response = self.client.get(delete_url)
        self.assertEqual(403, response.status_code)

        self.basic_user = add_perms(self.basic_user, ["delete_product"])
        assign_perm("delete_product", self.basic_user, self.product1)
        response = self.client.get(details_url)
        self.assertEqual(200, response.status_code)
        self.assertContains(response, delete_url)

        ProductComponent.objects.create(
            product=self.product1, component=self.component1, dataspace=self.dataspace
        )
        ProductPackage.objects.create(
            product=self.product1, package=self.package1, dataspace=self.dataspace
        )
        self.assertTrue(Product.objects.get_queryset(self.basic_user).exists())
        self.assertTrue(self.product1.components.exists())
        self.assertTrue(self.product1.packages.exists())

        response = self.client.get(delete_url)
        self.assertEqual(200, response.status_code)
        self.assertContains(response, f"Delete {self.product1}")
        expected = f'Are you sure you want to delete "{self.product1}"?'
        self.assertContains(response, expected, html=True)
        expected = '<input type="submit" class="btn btn-danger" value="Confirm deletion">'
        self.assertContains(response, expected, html=True)
        response = self.client.post(delete_url, follow=True)
        self.assertRedirects(response, reverse("product_portfolio:product_list"))
        self.assertContains(response, "was successfully deleted.")
        self.assertFalse(Product.objects.get_queryset(self.basic_user).exists())
        self.assertFalse(ProductComponent.objects.exists())
        self.assertFalse(ProductPackage.objects.exists())

    def test_product_portfolio_product_form_add(self):
        self.super_user.is_superuser = False
        self.super_user.is_staff = False
        self.super_user.save()
        perms = ["add_product"]
        self.super_user = add_perms(self.super_user, perms)

        owner = Owner.objects.create(name="Owner1", dataspace=self.dataspace)
        status = ProductStatus.objects.create(label="Status1", dataspace=self.dataspace)
        keyword = ComponentKeyword.objects.create(label="Keyword1", dataspace=self.dataspace)
        license1 = License.objects.create(
            key="l1",
            name="L1",
            short_name="L1",
            owner=owner,
            is_active=False,
            dataspace=self.dataspace,
        )

        alternate_owner = Owner.objects.create(name="Owner1", dataspace=self.alternate_dataspace)
        alternate_status = ProductStatus.objects.create(
            label="Status1", dataspace=self.alternate_dataspace
        )
        ComponentKeyword.objects.create(label="Alternate", dataspace=self.alternate_dataspace)

        form = ProductForm(user=self.super_user)

        # Dataspace scoping
        self.assertEqual(1, len(form.fields["owner"].queryset))
        self.assertIn(owner, form.fields["owner"].queryset)
        self.assertNotIn(alternate_owner, form.fields["owner"].queryset)

        self.assertEqual(1, len(form.fields["configuration_status"].queryset))
        self.assertIn(status, form.fields["configuration_status"].queryset)
        self.assertNotIn(alternate_status, form.fields["configuration_status"].queryset)

        # NameVersionValidationFormMixin
        data = {
            "name": self.product1.name,
            "version": self.product1.version,
        }
        form = ProductForm(user=self.super_user, data=data)
        self.assertFalse(form.is_valid())
        errors = {"__all__": ["Product with this Name and Version already exists."]}
        self.assertEqual(errors, form.errors)

        # Save
        data = {
            "name": "Name",
            "version": "1.0",
            "owner": owner.name,
            "license_expression": license1.key,
            "copyright": "Copyright",
            "notice_text": "Notice",
            "description": "Description",
            "keywords": keyword.label,
            "primary_language": "Python",
            "homepage_url": "https://nexb.com",
            "contact": "contact@nexb.com",
            "is_active": "on",
            "configuration_status": status.pk,
            "release_date": "2019-03-01",
            "submit": "Add Product",
        }
        form = ProductForm(user=self.super_user, data=data)
        self.assertTrue(form.is_valid())
        product = form.save()
        self.assertEqual(owner, product.owner)
        self.assertEqual(status, product.configuration_status)
        self.assertEqual(license1.key, product.license_expression)

        expected = ["view_product"]
        self.assertEqual(expected, list(get_user_perms(self.super_user, product)))

        perms = ["change_product", "delete_product"]
        self.super_user = add_perms(self.super_user, perms)
        form = ProductForm(user=self.super_user, data={"name": "p1"})
        p1 = form.save()
        expected = ["change_product", "delete_product", "view_product"]
        self.assertEqual(expected, list(get_user_perms(self.super_user, p1)))

    def test_product_portfolio_productpackage_form(self):
        productpackage = ProductPackage.objects.create(
            product=self.product1, package=self.package1, dataspace=self.dataspace
        )

        purpose = ProductItemPurpose.objects.create(
            label="Core", text="t", dataspace=self.dataspace
        )
        alternate_purpose = ProductItemPurpose.objects.create(
            label="Core", text="t", dataspace=self.alternate_dataspace
        )
        status = ProductRelationStatus.objects.create(label="Status1", dataspace=self.dataspace)
        alternate_status = ProductRelationStatus.objects.create(
            label="Status1", dataspace=self.alternate_dataspace
        )

        # Dataspace scoping
        form = ProductPackageForm(self.super_user, instance=productpackage)
        self.assertEqual(1, len(form.fields["review_status"].queryset))
        self.assertIn(status, form.fields["review_status"].queryset)
        self.assertNotIn(alternate_status, form.fields["review_status"].queryset)

        self.assertEqual(1, len(form.fields["purpose"].queryset))
        self.assertIn(purpose, form.fields["purpose"].queryset)
        self.assertNotIn(alternate_purpose, form.fields["purpose"].queryset)

        # Change status permission
        form = ProductPackageForm(self.basic_user, instance=productpackage)
        self.assertIn('<select name="review_status" disabled', str(form))

        self.basic_user = add_perms(self.basic_user, ["change_review_status_on_productpackage"])
        form = ProductPackageForm(self.basic_user, instance=productpackage)
        expected = (
            '<select name="review_status" aria-describedby="id_review_status_helptext" '
            'id="id_review_status">'
        )
        self.assertIn(expected, str(form))

        data = {
            "product": productpackage.product.pk,
            "package": productpackage.package.pk,
            "purpose": purpose.pk,
        }
        form = ProductPackageForm(self.super_user, instance=productpackage, data=data)
        self.assertTrue(form.is_valid())
        productpackage = form.save()
        self.assertEqual(purpose, productpackage.purpose)

    def test_product_portfolio_edit_productrelation_ajax_view_package(self):
        purpose = ProductItemPurpose.objects.create(
            label="Core", text="t", dataspace=self.dataspace
        )
        productpackage = ProductPackage.objects.create(
            product=self.product1, package=self.package1, dataspace=self.dataspace
        )
        edit_url = reverse(
            "product_portfolio:edit_productrelation_ajax", args=["package", productpackage.uuid]
        )
        product_url = self.product1.get_absolute_url()

        self.client.login(username=self.basic_user.username, password="secret")
        response = self.client.get(edit_url)
        self.assertEqual(403, response.status_code)
        self.assertEqual("application/json", response["content-type"])

        assign_perm("view_product", self.basic_user, self.product1)
        assign_perm("change_product", self.basic_user, self.product1)
        add_perms(self.basic_user, ["change_product", "change_productpackage"])
        response = self.client.get(edit_url)
        self.assertEqual(200, response.status_code)
        self.assertEqual("text/html; charset=utf-8", response["content-type"])
        self.assertContains(response, 'id="update-productrelation-form"')

        data = {
            "product": productpackage.product.pk,
            "package": productpackage.package.pk,
            "purpose": purpose.pk,
        }
        response = self.client.post(edit_url, data=data)
        self.assertEqual(200, response.status_code)
        self.assertEqual("application/json", response["content-type"])
        self.assertEqual(b'{"success": "updated"}', response.content)

        productpackage.refresh_from_db()
        self.assertEqual(purpose, productpackage.purpose)

        history_entries = History.objects.get_for_object(productpackage.product)
        expected_messages = ['Changed package "package1" purpose, is_deployed']
        self.assertEqual(expected_messages, [entry.change_message for entry in history_entries])
        self.assertEqual(self.basic_user, productpackage.product.last_modified_by)

        response = self.client.post(edit_url, data={"delete": 1})
        self.assertRedirects(response, product_url + "#inventory")

        add_perms(self.basic_user, ["delete_productpackage"])
        response = self.client.get(f"{edit_url}?delete=1")
        self.assertEqual(200, response.status_code)
        self.assertTrue(ProductPackage.objects.filter(pk=productpackage.pk).exists())

        response = self.client.post(edit_url, data={"delete": 1}, follow=True)
        self.assertRedirects(response, product_url + "#inventory")
        msg = f"Package relationship {productpackage} successfully deleted."
        self.assertContains(response, msg)
        self.assertFalse(ProductPackage.objects.filter(pk=productpackage.pk).exists())
        history_entries = History.objects.get_for_object(productpackage.product)
        expected_messages = 'Deleted package "package1"'
        self.assertEqual(expected_messages, history_entries.latest("id").change_message)

        wrong_url = reverse(
            "product_portfolio:edit_productrelation_ajax", args=["wrong_url", productpackage.uuid]
        )
        response = self.client.get(wrong_url)
        self.assertEqual(403, response.status_code)
        self.assertEqual("application/json", response["content-type"])

    @mock.patch("dejacode_toolkit.scancodeio.ScanCodeIO.is_configured")
    @mock.patch("dejacode_toolkit.scancodeio.ScanCodeIO.delete_scan")
    @mock.patch("dejacode_toolkit.scancodeio.ScanCodeIO.fetch_scan_list")
    def test_product_portfolio_delete_scan_htmx_view_csrf(
        self, mock_fetch_scan_list, mock_delete, mock_is_configured
    ):
        mock_is_configured.return_value = True
        self.dataspace.enable_package_scanning = True
        self.dataspace.save()
        mock_fetch_scan_list.return_value = {"count": 1}
        mock_delete.return_value = True
        project_uuid = "348df847-f48f-4ac7-b864-5785b44c65e2"
        delete_url = reverse(
            "product_portfolio:scan_delete_htmx", args=[project_uuid, self.package1.uuid]
        )

        client = Client(enforce_csrf_checks=True)
        client.login(username=self.super_user.username, password="secret")

        response = client.get(delete_url)
        self.assertEqual(405, response.status_code)

        response = client.delete(delete_url)
        self.assertEqual(403, response.status_code)
        mock_delete.assert_not_called()

        response = client.get(self.product1.get_absolute_url())
        self.assertContains(response, 'hx-headers=\'{"X-CSRFToken": "')
        csrf_token = client.cookies["csrftoken"].value
        response = client.delete(delete_url, headers={"X-CSRFToken": csrf_token})
        self.assertEqual(200, response.status_code)
        mock_delete.assert_called_once()

    def test_product_portfolio_edit_productrelation_ajax_view_escape_relation_instance(self):
        package = make_package(self.dataspace, filename='"><script>alert(1)</script>')
        productpackage = ProductPackage.objects.create(
            product=self.product1, package=package, dataspace=self.dataspace
        )
        edit_url = reverse(
            "product_portfolio:edit_productrelation_ajax", args=["package", productpackage.uuid]
        )

        self.client.login(username=self.super_user.username, password="secret")
        response = self.client.get(edit_url)
        self.assertEqual(200, response.status_code)
        self.assertNotContains(response, "<script>alert(1)</script>")
        expected = 'value="&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt;"'
        self.assertContains(response, expected)

    def test_product_portfolio_edit_productrelation_ajax_view_component(self):
        purpose = ProductItemPurpose.objects.create(
            label="Core", text="t", dataspace=self.dataspace
        )
        productcomponent = ProductComponent.objects.create(
            product=self.product1, component=self.component1, dataspace=self.dataspace
        )
        edit_url = reverse(
            "product_portfolio:edit_productrelation_ajax", args=["component", productcomponent.uuid]
        )
        product_url = self.product1.get_absolute_url()

        self.client.login(username=self.basic_user.username, password="secret")
        response = self.client.get(edit_url)
        self.assertEqual(403, response.status_code)
        self.assertEqual("application/json", response["content-type"])

        assign_perm("view_product", self.basic_user, self.product1)
        assign_perm("change_product", self.basic_user, self.product1)
        add_perms(self.basic_user, ["change_product", "change_productcomponent"])
        response = self.client.get(edit_url)
        self.assertEqual(200, response.status_code)
        self.assertEqual("text/html; charset=utf-8", response["content-type"])
        self.assertContains(response, 'id="update-productrelation-form"')

        data = {
            "product": productcomponent.product.pk,
            "component": productcomponent.component.pk,
            "purpose": purpose.pk,
        }
        response = self.client.post(edit_url, data=data)
        self.assertEqual(200, response.status_code)
        self.assertEqual("application/json", response["content-type"])
        self.assertEqual(b'{"success": "updated"}', response.content)

        productcomponent.refresh_from_db()
        self.assertEqual(purpose, productcomponent.purpose)

        history_entries = History.objects.get_for_object(productcomponent.product)
        expected_messages = ['Changed component "Component1 1.0" purpose, is_deployed']
        self.assertEqual(expected_messages, [entry.change_message for entry in history_entries])
        self.assertEqual(self.basic_user, productcomponent.product.last_modified_by)

        response = self.client.post(edit_url, data={"delete": 1})
        self.assertRedirects(response, product_url + "#inventory")

        add_perms(self.basic_user, ["delete_productcomponent"])
        response = self.client.post(edit_url, data={"delete": 1}, follow=True)
        self.assertRedirects(response, product_url + "#inventory")
        msg = f"Component relationship {productcomponent} successfully deleted."
        self.assertContains(response, msg)
        self.assertFalse(ProductComponent.objects.filter(pk=productcomponent.pk).exists())
        history_entries = History.objects.get_for_object(productcomponent.product)
        expected_messages = 'Deleted component "Component1 1.0"'
        self.assertEqual(expected_messages, history_entries.latest("id").change_message)

    def test_product_portfolio_edit_productrelation_ajax_view_custom_component(self):
        purpose = ProductItemPurpose.objects.create(
            label="Core", text="t", dataspace=self.dataspace
        )
        productcomponent = ProductComponent.objects.create(
            product=self.product1, name="Custom", version="1.2", dataspace=self.dataspace
        )
        edit_url = reverse(
            "product_portfolio:edit_productrelation_ajax",
            args=["custom-component", productcomponent.uuid],
        )
        product_url = self.product1.get_absolute_url()

        self.client.login(username=self.basic_user.username, password="secret")
        response = self.client.get(edit_url)
        self.assertEqual(403, response.status_code)
        self.assertEqual("application/json", response["content-type"])

        assign_perm("view_product", self.basic_user, self.product1)
        assign_perm("change_product", self.basic_user, self.product1)
        add_perms(self.basic_user, ["change_product", "change_productcomponent"])
        response = self.client.get(edit_url)
        self.assertEqual(200, response.status_code)
        self.assertEqual("text/html; charset=utf-8", response["content-type"])
        self.assertContains(response, 'id="update-productrelation-form"')

        data = {
            "product": productcomponent.product.pk,
            "purpose": purpose.pk,
            "owner": "owner",
            "copyright": "copyright",
        }
        response = self.client.post(edit_url, data=data)
        self.assertEqual(200, response.status_code)
        self.assertEqual("application/json", response["content-type"])
        self.assertEqual(b'{"success": "updated"}', response.content)

        productcomponent.refresh_from_db()
        self.assertEqual(purpose, productcomponent.purpose)
        self.assertEqual(data["copyright"], productcomponent.copyright)
        self.assertEqual(data["owner"], productcomponent.owner)

        history_entries = History.objects.get_for_object(productcomponent.product)
        expected_messages = [
            'Changed custom component "(Component data missing)" name, version, owner,'
            " copyright, purpose, is_deployed"
        ]
        self.assertEqual(expected_messages, [entry.change_message for entry in history_entries])
        self.assertEqual(self.basic_user, productcomponent.product.last_modified_by)

        response = self.client.post(edit_url, data={"delete": 1})
        self.assertRedirects(response, product_url + "#inventory")

        add_perms(self.basic_user, ["delete_productcomponent"])
        response = self.client.post(edit_url, data={"delete": 1}, follow=True)
        self.assertRedirects(response, product_url + "#inventory")
        msg = f"Component relationship {productcomponent} successfully deleted."
        self.assertContains(response, msg)
        self.assertFalse(ProductComponent.objects.filter(pk=productcomponent.pk).exists())

        history_entries = History.objects.get_for_object(productcomponent.product)
        expected_messages = 'Deleted custom component "(Component data missing)"'
        self.assertEqual(expected_messages, history_entries.latest("id").change_message)

    def test_product_portfolio_add_customcomponent_ajax_view(self):
        add_customcomponent_url = self.product1.get_add_customcomponent_ajax_url()
        self.client.login(username=self.basic_user.username, password="secret")
        response = self.client.get(add_customcomponent_url)
        self.assertEqual(404, response.status_code)

        purpose = ProductItemPurpose.objects.create(
            label="Core", text="t", dataspace=self.dataspace
        )
        assign_perm("view_product", self.basic_user, self.product1)
        assign_perm("change_product", self.basic_user, self.product1)
        add_perms(self.basic_user, ["change_product", "add_productcomponent"])
        response = self.client.get(add_customcomponent_url)
        self.assertEqual(200, response.status_code)
        self.assertEqual("text/html; charset=utf-8", response["content-type"])
        self.assertContains(response, 'id="update-productrelation-form"')

        data = {
            "product": self.product1.pk,
            "name": "custom1",
            "purpose": purpose.pk,
            "owner": "owner",
            "copyright": "copyright",
        }
        response = self.client.post(add_customcomponent_url, data=data)
        self.assertEqual(200, response.status_code)
        self.assertEqual("application/json", response["content-type"])
        self.assertEqual(b'{"success": "added"}', response.content)

        productcomponent = ProductComponent.objects.latest("id")
        self.assertEqual(data["product"], productcomponent.product.id)
        self.assertEqual(data["name"], productcomponent.name)
        self.assertEqual(purpose, productcomponent.purpose)
        self.assertEqual(data["copyright"], productcomponent.copyright)
        self.assertEqual(data["owner"], productcomponent.owner)

        history_entries = History.objects.get_for_object(productcomponent.product)
        expected_messages = ['Added custom component "custom1 "']
        self.assertEqual(expected_messages, [entry.change_message for entry in history_entries])
        self.assertEqual(self.basic_user, productcomponent.product.last_modified_by)

    def test_product_portfolio_product_manage_grid_configuration(self):
        self.client.login(username=self.super_user.username, password="secret")
        manage_url = self.product1.get_manage_components_url()
        session_key = ManageComponentGridView.configuration_session_key

        default_fields = [
            "license_expression",
            "review_status",
            "purpose",
            "notes",
            "is_deployed",
            "is_modified",
            "extra_attribution_text",
            "feature",
            "issue_ref",
        ]

        response = self.client.get(manage_url)
        configuration_form = response.context["grid_configuration_form"]
        self.assertEqual(default_fields, configuration_form.initial["displayed_fields"])
        self.assertEqual(default_fields, ProductGridConfigurationForm.get_fields_name())
        self.assertNotIn(session_key, self.client.session)

        displayed_fields = [
            "license_expression",
            "review_status",
        ]
        data = {
            "update-grid-configuration": True,
            "displayed_fields": displayed_fields,
        }
        response = self.client.post(manage_url, data, follow=True)
        self.assertRedirects(response, manage_url)
        self.assertContains(response, "Grid configuration updated.")
        self.assertEqual(displayed_fields, self.client.session[session_key])

        data["displayed_fields"] = ["not_existing"]
        response = self.client.post(manage_url, data, follow=True)
        self.assertNotContains(response, "Grid configuration updated.")
        self.assertEqual(default_fields, configuration_form.initial["displayed_fields"])

        # To modify the session and then save it, it must be stored in a variable first
        # (because a new SessionStore is created every time this property is accessed)
        # https://docs.djangoproject.com/en/dev/topics/testing/tools/#django.test.Client.session
        session = self.client.session
        session[session_key] = ["not_existing", "notes"]
        session.save()
        response = self.client.get(manage_url)
        configuration_form = response.context["grid_configuration_form"]
        self.assertEqual(["notes"], configuration_form.initial["displayed_fields"])

    def test_product_portfolio_product_details_view_manage_components_permissions(self):
        product_url = self.product1.get_absolute_url()
        manage_components_url = self.product1.get_manage_components_url()
        self.client.login(username=self.basic_user.username, password="secret")

        assign_perm("view_product", self.basic_user, self.product1)
        response = self.client.get(product_url)
        self.assertNotContains(response, manage_components_url)

        assign_perm("change_product", self.basic_user, self.product1)
        response = self.client.get(product_url)
        self.assertNotContains(response, manage_components_url)

        add_perms(self.basic_user, ["change_productcomponent"])
        response = self.client.get(product_url)
        self.assertContains(response, manage_components_url)

    def test_product_portfolio_product_manage_components_grid_view_permissions(self):
        manage_url = self.product1.get_manage_components_url()

        response = self.client.get(manage_url)
        self.assertRedirects(response, f"/login/?next={quote(manage_url)}")

        self.client.login(username=self.basic_user.username, password="secret")
        response = self.client.get(manage_url)
        self.assertEqual(403, response.status_code)

        assign_perm("view_product", self.basic_user, self.product1)
        response = self.client.get(manage_url)
        self.assertEqual(403, response.status_code)

        add_perms(self.basic_user, ["change_productcomponent"])
        response = self.client.get(manage_url)
        self.assertEqual(404, response.status_code)

        assign_perm("change_product", self.basic_user, self.product1)
        response = self.client.get(manage_url)
        self.assertEqual(200, response.status_code)

    def test_product_portfolio_product_manage_components_grid_view_delete(self):
        self.client.login(username=self.basic_user.username, password="secret")

        manage_url = self.product1.get_manage_components_url()
        assign_perm("change_product", self.basic_user, self.product1)
        add_perms(self.basic_user, ["change_productcomponent"])

        pc1 = ProductComponent.objects.create(
            product=self.product1, component=self.component1, dataspace=self.dataspace
        )

        expected = "id_form-0-DELETE"
        response = self.client.get(manage_url)
        self.assertNotContains(response, expected)

        add_perms(self.basic_user, ["delete_productcomponent"])
        response = self.client.get(manage_url)
        self.assertContains(response, expected)

        data = {
            "form-TOTAL_FORMS": 1,
            "form-INITIAL_FORMS": 1,
            "form-MIN_NUM_FORMS": 0,
            "form-MAX_NUM_FORMS": 1000,
            "form-0-id": pc1.id,
            "form-0-DELETE": "on",
        }
        response = self.client.post(manage_url, data, follow=True)
        self.assertContains(response, "Product changes saved.")
        self.assertEqual(0, ProductComponent.objects.count())

    def test_product_portfolio_product_manage_components_grid_view_get(self):
        self.client.login(username=self.super_user.username, password="secret")
        manage_url = self.product1.get_manage_components_url()
        ProductComponent.objects.create(
            product=self.product1, component=self.component1, dataspace=self.dataspace
        )

        response = self.client.get(manage_url)
        self.assertEqual(self.product1, response.context["product"])

        forms = response.context["formset"].forms
        self.assertEqual(1, len(forms))
        self.assertEqual(self.component1.pk, forms[0].initial["component"])

    def test_product_portfolio_product_manage_components_grid_view_component_add_form(self):
        self.client.login(username=self.basic_user.username, password="secret")
        manage_url = self.product1.get_manage_components_url()
        assign_perm("change_product", self.basic_user, self.product1)
        add_perms(self.basic_user, ["change_productcomponent"])

        modal_id = 'id="create-component-modal"'
        modal_open_link = 'data-bs-target="#create-component-modal"'

        response = self.client.get(manage_url)
        self.assertNotIn("component_add_form", response.context)
        self.assertNotContains(response, modal_id)
        self.assertNotContains(response, modal_open_link)

        add_perms(self.basic_user, ["add_component"])
        response = self.client.get(manage_url)
        component_add_form = response.context["component_add_form"]
        self.assertEqual("ComponentAjaxForm", type(component_add_form).__name__)
        self.assertContains(response, modal_id)
        self.assertContains(response, modal_open_link)

    def test_product_portfolio_product_manage_components_grid_view_post(self):
        self.client.login(username=self.super_user.username, password="secret")
        manage_url = self.product1.get_manage_components_url()

        data = {
            "form-TOTAL_FORMS": 1,
            "form-INITIAL_FORMS": 0,
            "form-MIN_NUM_FORMS": 0,
            "form-MAX_NUM_FORMS": 1000,
            "form-0-product": self.product1.pk,
            "form-0-component": self.component1.pk,
            "form-0-object_display": str(self.component1),
            "form-0-license_expression": "",
            "form-0-review_status": "",
            "form-0-purpose": "",
            "form-0-notes": "Some notes",
        }
        response = self.client.post(manage_url, data, follow=True)
        self.assertContains(response, "Product changes saved.")
        self.assertRedirects(response, manage_url)

        pc1 = ProductComponent.objects.get(product=self.product1, component=self.component1)
        self.assertEqual(data["form-0-notes"], pc1.notes)

        history_entry = History.objects.get_for_object(self.product1).get()
        expected_messages = 'Added component "Component1 1.0"'
        self.assertEqual(expected_messages, history_entry.change_message)
        self.product1.refresh_from_db()
        self.assertEqual(self.super_user, self.product1.last_modified_by)

        data["form-0-id"] = pc1.pk
        data["form-INITIAL_FORMS"] = 1
        data["save"] = True
        response = self.client.post(manage_url, data, follow=True)
        self.assertContains(response, "No changes to save.")
        self.assertRedirects(response, self.product1.get_absolute_url())

    def test_product_portfolio_product_manage_components_grid_filterset(self):
        self.client.login(username=self.super_user.username, password="secret")
        manage_url = self.product1.get_manage_components_url()

        component2 = Component.objects.create(name="component2", dataspace=self.dataspace)
        pc1 = ProductComponent.objects.create(
            product=self.product1,
            component=self.component1,
            dataspace=self.dataspace,
            is_deployed=False,
            is_modified=True,
        )
        pc2 = ProductComponent.objects.create(
            product=self.product1,
            component=component2,
            dataspace=self.dataspace,
            is_deployed=True,
            is_modified=False,
        )

        response = self.client.get(manage_url)
        self.assertEqual(2, len(response.context["formset"].forms))
        filterset_qs = response.context["filterset"].qs
        self.assertEqual(2, len(filterset_qs))
        self.assertIn(pc1, filterset_qs)
        self.assertIn(pc2, filterset_qs)

        response = self.client.get(manage_url + "?is_deployed=yes")
        self.assertEqual(1, len(response.context["formset"].forms))
        filterset_qs = response.context["filterset"].qs
        self.assertEqual(1, len(filterset_qs))
        self.assertNotIn(pc1, filterset_qs)
        self.assertIn(pc2, filterset_qs)

        response = self.client.get(manage_url + "?is_modified=yes")
        self.assertEqual(1, len(response.context["formset"].forms))
        filterset_qs = response.context["filterset"].qs
        self.assertEqual(1, len(filterset_qs))
        self.assertIn(pc1, filterset_qs)
        self.assertNotIn(pc2, filterset_qs)

        response = self.client.get(manage_url + f"?q={self.component1.name}")
        self.assertEqual(1, len(response.context["formset"].forms))
        filterset_qs = response.context["filterset"].qs
        self.assertEqual(1, len(filterset_qs))
        self.assertIn(pc1, filterset_qs)
        self.assertNotIn(pc2, filterset_qs)

        response = self.client.get(manage_url + "?q=NORESULTS")
        self.assertEqual(0, len(response.context["formset"].forms))
        filterset_qs = response.context["filterset"].qs
        self.assertEqual(0, len(filterset_qs))

    def test_product_portfolio_product_details_view_manage_packages_permissions(self):
        product_url = self.product1.get_absolute_url()
        manage_packages_url = self.product1.get_manage_packages_url()
        self.client.login(username=self.basic_user.username, password="secret")

        assign_perm("view_product", self.basic_user, self.product1)
        response = self.client.get(product_url)
        self.assertNotContains(response, manage_packages_url)

        assign_perm("change_product", self.basic_user, self.product1)
        response = self.client.get(product_url)
        self.assertNotContains(response, manage_packages_url)

        add_perms(self.basic_user, ["change_productpackage"])
        response = self.client.get(product_url)
        self.assertContains(response, manage_packages_url)

    def test_product_portfolio_product_manage_packages_grid_view_permissions(self):
        manage_url = self.product1.get_manage_packages_url()

        response = self.client.get(manage_url)
        self.assertRedirects(response, f"/login/?next={quote(manage_url)}")

        self.client.login(username=self.basic_user.username, password="secret")
        response = self.client.get(manage_url)
        self.assertEqual(403, response.status_code)

        assign_perm("view_product", self.basic_user, self.product1)
        response = self.client.get(manage_url)
        self.assertEqual(403, response.status_code)

        add_perms(self.basic_user, ["change_productpackage"])
        response = self.client.get(manage_url)
        self.assertEqual(404, response.status_code)

        assign_perm("change_product", self.basic_user, self.product1)
        response = self.client.get(manage_url)
        self.assertEqual(200, response.status_code)

    def test_product_portfolio_product_manage_packages_grid_fields_permissions(self):
        add_perms(self.basic_user, ["change_productpackage"])
        assign_perm("view_product", self.basic_user, self.product1)
        assign_perm("change_product", self.basic_user, self.product1)
        self.client.login(username=self.basic_user.username, password="secret")

        make_product_package(self.product1)
        manage_url = self.product1.get_manage_packages_url()
        response = self.client.get(manage_url)

        self.assertEqual(200, response.status_code)
        expected = (
            '<select name="form-0-review_status" class="select form-select" disabled'
            ' aria-describedby="id_form-0-review_status_helptext" id="id_form-0-review_status">'
            ' <option value="" selected>- Select an option -</option>'
            "</select>"
        )
        self.assertContains(response, expected, html=True)
        form = response.context["formset"].forms[0]
        self.assertIn("review_status", form.fields)
        self.assertTrue(form.fields["review_status"].disabled)

        data = {
            "form-TOTAL_FORMS": 1,
            "form-INITIAL_FORMS": 0,
            "form-MIN_NUM_FORMS": 0,
            "form-MAX_NUM_FORMS": 1000,
            "form-0-product": self.product1.pk,
            "form-0-package": self.package1.pk,
            "form-0-object_display": str(self.package1),
            "form-0-review_status": "PROTECTED FIELD",
            "form-0-notes": "Some notes",
        }
        response = self.client.post(manage_url, data, follow=True)
        self.assertContains(response, "Product changes saved.")
        self.assertRedirects(response, manage_url)
        pp2 = ProductPackage.objects.get(product=self.product1, package=self.package1.pk)
        self.assertIsNone(pp2.review_status)

    def test_product_portfolio_product_manage_packages_grid_view_delete(self):
        self.client.login(username=self.basic_user.username, password="secret")

        manage_url = self.product1.get_manage_packages_url()
        assign_perm("change_product", self.basic_user, self.product1)
        add_perms(self.basic_user, ["change_productpackage"])

        pp1 = ProductPackage.objects.create(
            product=self.product1, package=self.package1, dataspace=self.dataspace
        )

        expected = "id_form-0-DELETE"
        response = self.client.get(manage_url)
        self.assertNotContains(response, expected)

        add_perms(self.basic_user, ["delete_productpackage"])
        response = self.client.get(manage_url)
        self.assertContains(response, expected)

        data = {
            "form-TOTAL_FORMS": 1,
            "form-INITIAL_FORMS": 1,
            "form-MIN_NUM_FORMS": 0,
            "form-MAX_NUM_FORMS": 1000,
            "form-0-id": pp1.id,
            "form-0-DELETE": "on",
        }
        response = self.client.post(manage_url, data, follow=True)
        self.assertContains(response, "Product changes saved.")
        self.assertEqual(0, ProductPackage.objects.count())

    def test_product_portfolio_product_manage_packages_grid_view_get(self):
        self.client.login(username=self.super_user.username, password="secret")
        manage_url = self.product1.get_manage_packages_url()
        ProductPackage.objects.create(
            product=self.product1, package=self.package1, dataspace=self.dataspace
        )

        response = self.client.get(manage_url)
        self.assertEqual(self.product1, response.context["product"])

        forms = response.context["formset"].forms
        self.assertEqual(1, len(forms))
        self.assertEqual(self.package1.pk, forms[0].initial["package"])

    def test_product_portfolio_product_package_components_grid_view_post(self):
        self.client.login(username=self.super_user.username, password="secret")
        manage_url = self.product1.get_manage_packages_url()

        data = {
            "form-TOTAL_FORMS": 1,
            "form-INITIAL_FORMS": 0,
            "form-MIN_NUM_FORMS": 0,
            "form-MAX_NUM_FORMS": 1000,
            "form-0-product": self.product1.pk,
            "form-0-package": self.package1.pk,
            "form-0-object_display": str(self.package1),
            "form-0-license_expression": "",
            "form-0-review_status": "",
            "form-0-purpose": "",
            "form-0-notes": "Some notes",
        }
        response = self.client.post(manage_url, data, follow=True)
        self.assertContains(response, "Product changes saved.")
        self.assertRedirects(response, manage_url)

        pp1 = ProductPackage.objects.get(product=self.product1, package=self.package1)
        self.assertEqual(data["form-0-notes"], pp1.notes)

        history_entry = History.objects.get_for_object(self.product1).get()
        expected_messages = 'Added package "package1"'
        self.assertEqual(expected_messages, history_entry.change_message)
        self.product1.refresh_from_db()
        self.assertEqual(self.super_user, self.product1.last_modified_by)

        data["form-0-id"] = pp1.pk
        data["form-INITIAL_FORMS"] = 1
        data["save"] = True
        response = self.client.post(manage_url, data, follow=True)
        self.assertContains(response, "No changes to save.")
        self.assertRedirects(response, self.product1.get_absolute_url())

    def test_product_portfolio_product_manage_packages_grid_filterset(self):
        self.client.login(username=self.super_user.username, password="secret")
        manage_url = self.product1.get_manage_packages_url()

        package2 = Package.objects.create(filename="package2", dataspace=self.dataspace)
        pp1 = ProductPackage.objects.create(
            product=self.product1,
            package=self.package1,
            dataspace=self.dataspace,
            is_deployed=False,
            is_modified=True,
        )
        pp2 = ProductPackage.objects.create(
            product=self.product1,
            package=package2,
            dataspace=self.dataspace,
            is_deployed=True,
            is_modified=False,
        )

        response = self.client.get(manage_url)
        self.assertEqual(2, len(response.context["formset"].forms))
        filterset_qs = response.context["filterset"].qs
        self.assertEqual(2, len(filterset_qs))
        self.assertIn(pp1, filterset_qs)
        self.assertIn(pp2, filterset_qs)

        response = self.client.get(manage_url + "?is_deployed=yes")
        self.assertEqual(1, len(response.context["formset"].forms))
        filterset_qs = response.context["filterset"].qs
        self.assertEqual(1, len(filterset_qs))
        self.assertNotIn(pp1, filterset_qs)
        self.assertIn(pp2, filterset_qs)

        response = self.client.get(manage_url + "?is_modified=yes")
        self.assertEqual(1, len(response.context["formset"].forms))
        filterset_qs = response.context["filterset"].qs
        self.assertEqual(1, len(filterset_qs))
        self.assertIn(pp1, filterset_qs)
        self.assertNotIn(pp2, filterset_qs)

        response = self.client.get(manage_url + f"?q={self.package1.filename}")
        self.assertEqual(1, len(response.context["formset"].forms))
        filterset_qs = response.context["filterset"].qs
        self.assertEqual(1, len(filterset_qs))
        self.assertIn(pp1, filterset_qs)
        self.assertNotIn(pp2, filterset_qs)

        response = self.client.get(manage_url + "?q=NORESULTS")
        self.assertEqual(0, len(response.context["formset"].forms))
        filterset_qs = response.context["filterset"].qs
        self.assertEqual(0, len(filterset_qs))

    def test_product_portfolio_product_tab_licenses_view(self):
        owner1 = Owner.objects.create(name="Owner1", dataspace=self.dataspace)
        license1 = License.objects.create(
            key="l1", name="L1", short_name="L1", owner=owner1, dataspace=self.dataspace
        )

        self.package1.license_expression = license1.key
        self.package1.save()
        ProductPackage.objects.create(
            product=self.product1, package=self.package1, dataspace=self.dataspace
        )

        self.component1.license_expression = license1.key
        self.component1.save()
        ProductComponent.objects.create(
            product=self.product1, component=self.component1, dataspace=self.dataspace
        )

        self.client.login(username=self.super_user.username, password="secret")
        url = self.product1.get_url("tab_licenses")
        response = self.client.get(url)

        expected = {license1: [self.component1, self.package1]}
        self.assertEqual(expected, response.context["license_index"])

        self.assertContains(response, str(license1.key))
        self.assertContains(response, str(self.package1))
        self.assertContains(response, str(self.component1))

    def test_product_portfolio_product_export_spdx_view(self):
        self.client.login(username=self.super_user.username, password="secret")
        export_spdx_url = self.product1.get_export_spdx_url()
        response = self.client.get(export_spdx_url)
        self.assertEqual(
            "dejacode_nexb_product_product1_with_space_1.0.spdx.json", response.filename
        )
        self.assertEqual("application/json", response.headers["Content-Type"])

    def test_product_portfolio_product_export_spdx_get_spdx_extracted_licenses(self):
        owner1 = Owner.objects.create(name="Owner1", dataspace=self.dataspace)
        license1 = License.objects.create(
            key="l1",
            name="L1",
            short_name="L1",
            owner=owner1,
            full_text="A",
            dataspace=self.dataspace,
        )
        license2 = License.objects.create(
            key="l2",
            name="L2",
            short_name="L2",
            owner=owner1,
            full_text="B",
            dataspace=self.dataspace,
        )

        self.component1.license_expression = f"{license1.key} OR {license2.key}"
        self.component1.save()
        ProductComponent.objects.create(
            product=self.product1,
            component=self.component1,
            license_expression=license1.key,
            dataspace=self.dataspace,
        )

        spdx_packages = self.product1.get_spdx_packages()
        extracted_licenses = get_spdx_extracted_licenses(spdx_packages)
        extracted_licenses_as_dict = [
            licensing_info.as_dict() for licensing_info in extracted_licenses
        ]
        expected = [
            {
                "licenseId": "LicenseRef-dejacode-l1",
                "extractedText": "A",
                "name": "L1",
                "seeAlsos": [
                    "https://github.com/nexB/scancode-toolkit/tree/develop/src/"
                    "licensedcode/data/licenses/l1.LICENSE",
                    "https://scancode-licensedb.aboutcode.org/l1",
                ],
            },
            {
                "licenseId": "LicenseRef-dejacode-l2",
                "extractedText": "B",
                "name": "L2",
                "seeAlsos": [
                    "https://github.com/nexB/scancode-toolkit/tree/develop/src/"
                    "licensedcode/data/licenses/l2.LICENSE",
                    "https://scancode-licensedb.aboutcode.org/l2",
                ],
            },
        ]

        self.assertEqual(
            sorted(expected, key=lambda x: x["licenseId"]),
            sorted(extracted_licenses_as_dict, key=lambda x: x["licenseId"]),
        )

        self.package1.license_expression = license2.key
        self.package1.save()
        spdx_packages = self.package1.get_spdx_packages()
        extracted_licenses = get_spdx_extracted_licenses(spdx_packages)
        extracted_licenses_as_dict = [
            licensing_info.as_dict() for licensing_info in extracted_licenses
        ]
        expected = [
            {
                "extractedText": "B",
                "licenseId": "LicenseRef-dejacode-l2",
                "name": "L2",
                "seeAlsos": [
                    "https://github.com/nexB/scancode-toolkit/tree/develop/src/"
                    "licensedcode/data/licenses/l2.LICENSE",
                    "https://scancode-licensedb.aboutcode.org/l2",
                ],
            }
        ]
        self.assertEqual(expected, extracted_licenses_as_dict)

    def test_product_portfolio_product_details_view_cyclonedx_links(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = self.product1.get_absolute_url()

        export_cyclonedx_url = self.product1.get_export_cyclonedx_url()
        sbom_link = f"{export_cyclonedx_url}?spec_version=1.7"
        vex_link = f"{export_cyclonedx_url}?spec_version=1.7&content=vex"
        combined_link = f"{export_cyclonedx_url}?spec_version=1.7&content=combined"

        response = self.client.get(url)
        self.assertContains(response, "SBOM")
        self.assertContains(response, sbom_link)
        self.assertNotContains(response, "VEX (only)")
        self.assertNotContains(response, vex_link)
        self.assertNotContains(response, "SBOM+VEX (combined)")
        self.assertNotContains(response, combined_link)

        self.dataspace.enable_vulnerablecodedb_access = True
        self.dataspace.save()
        response = self.client.get(url)
        self.assertContains(response, "SBOM")
        self.assertContains(response, sbom_link)
        self.assertContains(response, "VEX (only)")
        self.assertContains(response, vex_link)
        self.assertContains(response, "SBOM+VEX (combined)")
        self.assertContains(response, combined_link)

    def test_product_portfolio_product_export_cyclonedx_view(self):
        owner1 = Owner.objects.create(name="Owner1", dataspace=self.dataspace)
        license1 = License.objects.create(
            key="l1",
            name="L1",
            short_name="L1",
            owner=owner1,
            full_text="A",
            dataspace=self.dataspace,
        )
        license2 = License.objects.create(
            key="l2",
            name="L2",
            short_name="L2",
            owner=owner1,
            full_text="B",
            dataspace=self.dataspace,
        )

        self.component1.license_expression = f"{license1.key} OR {license2.key}"
        self.component1.save()
        ProductComponent.objects.create(
            product=self.product1,
            component=self.component1,
            license_expression=license1.key,
            dataspace=self.dataspace,
        )

        package = Package.objects.create(
            filename="package.zip",
            type="deb",
            namespace="debian",
            name="curl",
            version="7.50.3-1",
            md5="md5",
            sha1="sha1",
            sha256="sha256",
            sha512="sha512",
            download_url="https://download.url",
            primary_language="Python",
            dataspace=self.dataspace,
        )
        ProductPackage.objects.create(
            product=self.product1, package=package, dataspace=self.dataspace
        )
        vulnerability1 = make_vulnerability(self.dataspace, affecting=[package])

        self.client.login(username=self.super_user.username, password="secret")
        export_cyclonedx_url = self.product1.get_export_cyclonedx_url()
        response = self.client.get(export_cyclonedx_url)
        self.assertEqual("dejacode_nexb_product1_with_space_1.0.cdx.json", response.filename)
        self.assertEqual("application/json", response.headers["Content-Type"])

        content = io.BytesIO(b"".join(response.streaming_content))
        bom_as_dict = json.loads(content.read().decode("utf-8"))
        del bom_as_dict["serialNumber"]
        del bom_as_dict["dependencies"]  # unstable ordering
        del bom_as_dict["metadata"]["timestamp"]
        del bom_as_dict["metadata"]["tools"][0]["version"]

        # Fails on the CI
        # expected = {
        #     "$schema": "http://cyclonedx.org/schema/bom-1.6.schema.json",
        #     "bomFormat": "CycloneDX",
        #     "specVersion": "1.6",
        #     "version": 1,
        #     "metadata": {
        #         "authors": [{"name": " "}],
        #         "component": {
        #             "bom-ref": str(self.product1.uuid),
        #             "copyright": "",
        #             "description": "",
        #             "name": "Product1 With Space",
        #             "type": "application",
        #             "version": "1.0",
        #         },
        #         "tools": [{"name": "DejaCode", "vendor": "nexB"}],
        #     },
        #     "components": [
        #         {
        #             "bom-ref": str(self.component1.uuid),
        #             "copyright": "",
        #             "cpe": "",
        #             "description": "",
        #             "licenses": [{"expression": "LicenseRef-dejacode-l1"}],
        #             "name": "Component1",
        #             "type": "library",
        #             "version": "1.0",
        #         },
        #         {
        #             "author": "",
        #             "bom-ref": "pkg:deb/debian/curl@7.50.3-1",
        #             "copyright": "",
        #             "cpe": "",
        #             "description": "",
        #             "hashes": [
        #                 {"alg": "MD5", "content": "md5"},
        #                 {"alg": "SHA-1", "content": "sha1"},
        #                 {"alg": "SHA-256", "content": "sha256"},
        #                 {"alg": "SHA-512", "content": "sha512"},
        #             ],
        #             "name": "curl",
        #             "properties": [
        #                 {"name": "aboutcode:download_url", "value": "https://download.url"},
        #                 {"name": "aboutcode:filename", "value": "package.zip"},
        #                 {"name": "aboutcode:primary_language", "value": "Python"},
        #             ],
        #             "purl": "pkg:deb/debian/curl@7.50.3-1",
        #             "type": "library",
        #             "version": "7.50.3-1",
        #         },
        #     ],
        # }
        # self.assertDictEqual(expected, bom_as_dict)

        self.assertEqual("http://cyclonedx.org/schema/bom-1.7.schema.json", bom_as_dict["$schema"])

        # Old spec version
        response = self.client.get(export_cyclonedx_url, data={"spec_version": "1.6"})
        self.assertIn('"specVersion": "1.6"', str(response.getvalue()))

        response = self.client.get(export_cyclonedx_url, data={"spec_version": "10.10"})
        self.assertEqual(404, response.status_code)

        response = self.client.get(export_cyclonedx_url, data={"content": "vex"})
        response_str = str(response.getvalue())
        self.assertIn("vulnerabilities", response_str)
        self.assertIn(vulnerability1.advisory_id, response_str)

    def test_product_portfolio_product_export_openvex_view(self):
        self.client.login(username=self.super_user.username, password="secret")
        export_openvex_url = self.product1.get_export_openvex_url()
        response = self.client.get(export_openvex_url)
        self.assertEqual("dejacode_nexb_product1_with_space_1.0.openvex.json", response.filename)
        self.assertEqual("application/json", response.headers["Content-Type"])

        content = io.BytesIO(b"".join(response.streaming_content))
        bom_as_dict = json.loads(content.read().decode("utf-8"))
        self.assertEqual("https://openvex.dev/ns/v0.2.0", bom_as_dict["@context"])
        self.assertEqual(self.dataspace.name, bom_as_dict["author"])

    @mock.patch("dejacode_toolkit.scancodeio.ScanCodeIO.submit_project")
    def test_product_portfolio_load_sbom_view(self, mock_submit):
        mock_submit.return_value = None
        self.client.login(username=self.super_user.username, password="secret")
        url = self.product1.get_load_sboms_url()
        response = self.client.get(url)
        expected = "Import SBOM"
        self.assertContains(response, expected)

        data = {"input_file": ContentFile('{"data": "data"}', name="file.json")}
        response = self.client.post(url, data=data, follow=True)
        expected = "SBOM file submitted to ScanCode.io for inspection."
        self.assertContains(response, expected)
        self.assertEqual(1, ScanCodeProject.objects.count())

        data = {"input_file": ContentFile('{"data": "data"}', name="file2.json")}
        with override_settings(CLAMD_ENABLED=True):
            with mock.patch("dje.fields.SmartFileField.scan_file_for_virus") as scan:
                response = self.client.post(url, data=data, follow=True)
                scan.assert_called_once()

    @mock.patch("dejacode_toolkit.purldb.PurlDB.is_configured")
    @mock.patch("dejacode_toolkit.scancodeio.ScanCodeIO.submit_project")
    def test_product_portfolio_load_sbom_view_improve_packages_from_purldb(
        self, mock_submit, mock_is_configured
    ):
        mock_submit.return_value = None
        mock_is_configured.return_value = True
        self.client.login(username=self.super_user.username, password="secret")
        url = self.product1.get_load_sboms_url()
        field_html = 'name="improve_packages_from_purldb"'

        response = self.client.get(url)
        self.assertNotContains(response, field_html)

        self.dataspace.enable_purldb_access = True
        self.dataspace.save()
        response = self.client.get(url)
        self.assertContains(response, field_html)

        data = {
            "input_file": ContentFile('{"data": "data"}', name="file.json"),
            "improve_packages_from_purldb": True,
        }
        self.client.post(url, data=data, follow=True)
        project = ScanCodeProject.objects.get()
        self.assertTrue(project.import_options["improve_packages_from_purldb"])

    @mock.patch("dejacode_toolkit.scancodeio.ScanCodeIO.submit_project")
    def test_product_portfolio_import_manifest_view(self, mock_submit):
        mock_submit.return_value = None
        self.client.login(username=self.super_user.username, password="secret")
        url = self.product1.get_import_manifests_url()
        response = self.client.get(url)
        expected = "Import Package manifests"
        self.assertContains(response, expected)

        data = {"input_file": ContentFile("Data")}
        response = self.client.post(url, data=data, follow=True)
        expected = "Manifest file submitted to ScanCode.io for inspection."
        self.assertContains(response, expected)
        self.assertEqual(1, ScanCodeProject.objects.count())

        with override_settings(CLAMD_ENABLED=True):
            with mock.patch("dje.fields.SmartFileField.scan_file_for_virus") as scan:
                data = {"input_file": ContentFile("Data")}
                self.client.post(url, data=data, follow=True)
                scan.assert_called_once()

    @mock.patch("dejacode_toolkit.scancodeio.ScanCodeIO.fetch_project_dependencies")
    @mock.patch("dejacode_toolkit.scancodeio.ScanCodeIO.fetch_project_packages")
    def test_product_portfolio_import_packages_from_scancodeio_view(
        self,
        mock_fetch_packages,
        mock_fetch_dependencies,
    ):
        self.client.login(username=self.super_user.username, password="secret")
        mock_fetch_packages.return_value = [
            {
                "type": "maven",
                "namespace": "org.apache.activemq",
                "name": "activemq-camel",
                "version": "5.11.0",
                "primary_language": "Java",
            }
        ]
        mock_fetch_dependencies.return_value = [
            {
                "purl": "pkg:pypi/aboutcode-toolkit@10",
            }
        ]

        scancodeproject = ScanCodeProject.objects.create(
            product=self.product1,
            dataspace=self.product1.dataspace,
            type=ScanCodeProject.ProjectType.LOAD_SBOMS,
            created_by=self.super_user,
            import_options={"create_dependencies": True},
        )

        view_name = "product_portfolio:import_packages_from_scancodeio"
        webhook_url = scancodeio.get_webhook_url(view_name, "wrong_uuid")
        self.assertIn("/products/import_packages_from_scancodeio/", webhook_url)
        response = self.client.get(webhook_url)
        self.assertEqual(405, response.status_code)

        response = self.client.post(webhook_url)
        self.assertEqual(404, response.status_code)

        data = {
            "project": {
                "uuid": "5f2cdda6-fe86-4587-81f1-4d407d4d2c02",
            },
            "run": {
                "status": "success",
            },
        }
        response = self.client.post(webhook_url, data=data, content_type="application/json")
        self.assertEqual(404, response.status_code)

        webhook_url = scancodeio.get_webhook_url(view_name, self.super_user.uuid)
        response = self.client.post(webhook_url, data=data, content_type="application/json")
        self.assertEqual(404, response.status_code)

        data["project"]["uuid"] = scancodeproject.project_uuid

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(webhook_url, data=data, content_type="application/json")

        self.assertEqual(200, response.status_code)
        purl = "pkg:maven/org.apache.activemq/activemq-camel@5.11.0"
        self.assertEqual([purl], [package.package_url for package in self.product1.packages.all()])
        self.assertEqual(b'{"message": "Received, packages import started."}', response.content)

        notif = Notification.objects.get()
        self.assertTrue(notif.unread)
        self.assertEqual(self.super_user, notif.actor)
        self.assertEqual("Import SBOM", notif.verb)
        self.assertEqual(self.product1, notif.action_object)
        self.assertEqual(self.super_user, notif.recipient)
        expected_message = "- Imported 1 package.\n- 1 dependency error occurred during import."
        self.assertEqual(expected_message, notif.description)

        scancodeproject.refresh_from_db()
        self.assertEqual("success", scancodeproject.status)
        self.assertEqual(expected_message.split("\n"), scancodeproject.import_log)

    @mock.patch("dejacode_toolkit.scancodeio.ScanCodeIO.find_project")
    def test_product_portfolio_pull_project_data_from_scancodeio_view(self, mock_find_project):
        self.client.login(username=self.super_user.username, password="secret")

        url = self.product1.get_pull_project_data_url()
        response = self.client.get(url)
        self.assertEqual(405, response.status_code)

        response = self.client.post(url)
        self.assertEqual(404, response.status_code)

        form_data = {
            "project_name_or_uuid": "",
            "update_existing_packages": False,
        }
        response = self.client.post(url, data=form_data)
        self.assertEqual(404, response.status_code)

        project_uuid = "4545f46c-af06-4b6e-a094-ff929cef1a67"
        form_data = {
            "project_name_or_uuid": project_uuid,
            "update_existing_packages": False,
        }
        mock_find_project.return_value = None
        response = self.client.post(url, data=form_data, follow=True)
        self.assertRedirects(response, self.product1.get_absolute_url())
        self.assertContains(response, "<strong>Error:</strong>")
        self.assertContains(response, "not found on ScanCode.io.")

        mock_find_project.return_value = {
            "uuid": project_uuid,
        }
        response = self.client.post(url, data=form_data, follow=True)
        self.assertRedirects(response, f"{self.product1.get_absolute_url()}#activity")
        project = ScanCodeProject.objects.get(project_uuid=project_uuid)
        self.assertEqual(self.product1, project.product)
        self.assertEqual(ScanCodeProject.ProjectType.PULL_FROM_SCANCODEIO, project.type)
        self.assertFalse(project.update_existing_packages)
        self.assertEqual(ScanCodeProject.Status.SUBMITTED, project.status)
        self.assertEqual(self.super_user, project.created_by)

    @mock.patch("dejacode_toolkit.purldb.PurlDB.is_configured")
    def test_product_portfolio_improve_packages_from_purldb_view(self, mock_is_configured):
        mock_is_configured.return_value = True
        self.dataspace.enable_purldb_access = True
        self.dataspace.save()
        make_product_package(self.product1)

        self.assertFalse(self.basic_user.has_perm("change_product", self.product1))
        self.client.login(username=self.basic_user.username, password="secret")
        url = self.product1.get_url("improve_packages_from_purldb")
        response = self.client.post(url)
        self.assertEqual(404, response.status_code)

        self.assertTrue(self.super_user.has_perm("change_product", self.product1))
        self.client.login(username=self.super_user.username, password="secret")
        url = self.product1.get_url("improve_packages_from_purldb")
        response = self.client.get(self.product1.get_absolute_url())
        self.assertContains(response, f'<form method="post" action="{url}">')

        response = self.client.get(url)
        self.assertEqual(405, response.status_code)

        response = self.client.post(url, follow=True)
        self.assertEqual(200, response.status_code)
        self.assertContains(response, "Improve Packages from PurlDB in progress...")

        ScanCodeProject.objects.create(
            product=self.product1,
            dataspace=self.product1.dataspace,
            type=ScanCodeProject.ProjectType.IMPROVE_FROM_PURLDB,
            status=ScanCodeProject.Status.IMPORT_STARTED,
        )
        response = self.client.post(url, follow=True)
        self.assertEqual(200, response.status_code)
        self.assertContains(response, "Improve Packages already in progress...")

    def test_product_portfolio_scancodeio_project_download_input_view(self):
        test_file_content = b"dummy input file content"
        test_file = SimpleUploadedFile(
            "input.zip", test_file_content, content_type="application/zip"
        )

        # Create a ScanCodeProject with file
        scancode_project = ScanCodeProject.objects.create(
            product=self.product1,
            dataspace=self.product1.dataspace,
            input_file=test_file,
            type=ScanCodeProject.ProjectType.LOAD_SBOMS,
            status=ScanCodeProject.Status.SUCCESS,
        )

        download_url = reverse(
            "product_portfolio:scancodeio_project_download_input", args=[str(scancode_project.uuid)]
        )

        # No permission initially
        self.client.login(username=self.basic_user.username, password="secret")
        response = self.client.get(download_url)
        self.assertEqual(response.status_code, 404)

        # Grant permission
        assign_perm("view_product", self.basic_user, self.product1)
        response = self.client.get(download_url)
        self.assertEqual(response.status_code, 200)
        downloaded_content = b"".join(response.streaming_content)
        self.assertEqual(test_file_content, downloaded_content)
        self.assertEqual(
            response["Content-Disposition"], f'attachment; filename="{test_file.name}"'
        )

        # Remove the file and test for 404
        scancode_project.input_file.delete(save=True)
        response = self.client.get(download_url)
        self.assertEqual(response.status_code, 404)

    def test_product_portfolio_vulnerability_analysis_form_view(self):
        self.client.login(username=self.super_user.username, password="secret")

        package1 = make_package(self.dataspace)
        vulnerability1 = make_vulnerability(self.dataspace, affecting=[package1])
        product1 = make_product(self.dataspace, inventory=[package1])
        pp1 = product1.productpackages.get()

        url = reverse(
            "product_portfolio:vulnerability_analysis_form",
            args=[pp1.uuid, vulnerability1.advisory_uid],
        )

        response = self.client.get(url)
        self.assertContains(response, 'name="csrfmiddlewaretoken')
        self.assertContains(response, 'name="product_package"')
        self.assertContains(response, 'name="state"')
        self.assertContains(response, 'name="justification"')
        self.assertEqual(0, VulnerabilityAnalysis.objects.count())

        product_package = ProductPackage.objects.get(product=product1, package=package1)
        data = {
            "product_package": product_package.pk,
            "vulnerability": vulnerability1.pk,
            "state": "resolved",
        }
        response = self.client.post(url, data=data)
        self.assertEqual(b'{"success": "updated"}', response.content)
        self.assertEqual(1, VulnerabilityAnalysis.objects.count())
        analysis = VulnerabilityAnalysis.objects.get()
        self.assertEqual(product_package, analysis.product_package)
        self.assertEqual(vulnerability1, analysis.vulnerability)
        self.assertEqual("resolved", analysis.state)

    def test_product_portfolio_apply_analysis_preset_view(self):
        self.client.login(username=self.super_user.username, password="secret")

        package1 = make_package(self.dataspace)
        vulnerability1 = make_vulnerability(self.dataspace, affecting=[package1])
        product1 = make_product(self.dataspace, inventory=[package1])
        product_package = ProductPackage.objects.get(product=product1, package=package1)
        preset = AnalysisPreset.objects.create(
            name="Preset1",
            state="not_affected",
            detail="Not deployed",
            dataspace=self.dataspace,
        )

        url = reverse(
            "product_portfolio:apply_analysis_preset",
            args=[product_package.uuid, preset.pk, vulnerability1.advisory_uid],
        )
        response = self.client.post(url)
        self.assertEqual(200, response.status_code)
        self.assertEqual(b'{"success": "applied"}', response.content)
        analysis = VulnerabilityAnalysis.objects.get()
        self.assertEqual(product_package, analysis.product_package)
        self.assertEqual(vulnerability1, analysis.vulnerability)
        self.assertEqual("not_affected", analysis.state)
        self.assertEqual(preset, analysis.applied_by_preset)

    def test_product_portfolio_apply_analysis_preset_view_existing_analysis(self):
        self.client.login(username=self.super_user.username, password="secret")

        package1 = make_package(self.dataspace)
        vulnerability1 = make_vulnerability(self.dataspace, affecting=[package1])
        product1 = make_product(self.dataspace, inventory=[package1])
        product_package = ProductPackage.objects.get(product=product1, package=package1)
        make_vulnerability_analysis(product_package, vulnerability1, state="exploitable")
        preset = AnalysisPreset.objects.create(
            name="Preset1", state="not_affected", dataspace=self.dataspace
        )

        url = reverse(
            "product_portfolio:apply_analysis_preset",
            args=[product_package.uuid, preset.pk, vulnerability1.advisory_uid],
        )
        response = self.client.post(url)
        self.assertEqual(400, response.status_code)
        self.assertEqual(1, VulnerabilityAnalysis.objects.count())
        self.assertEqual("exploitable", VulnerabilityAnalysis.objects.get().state)

    def test_product_portfolio_tab_compliance_view_empty(self):
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_url("tab_compliance")
        response = self.client.get(url)
        self.assertEqual(200, response.status_code)
        self.assertEqual(0, response.context["total_packages"])
        self.assertEqual(100, response.context["license_compliance_pct"])
        self.assertEqual(100, response.context["license_coverage_pct"])
        self.assertEqual(0, response.context["vulnerability_count"])

    def test_product_portfolio_tab_compliance_view_package_compliance(self):
        self.client.login(username="nexb_user", password="secret")

        owner1 = Owner.objects.create(name="Owner1", dataspace=self.dataspace)
        license1 = License.objects.create(
            key="l1", name="L1", short_name="L1", owner=owner1, dataspace=self.dataspace
        )
        package_policy = UsagePolicy.objects.create(
            label="PackagePolicy",
            icon="icon",
            content_type=ContentType.objects.get_for_model(Package),
            compliance_alert=UsagePolicy.Compliance.ERROR,
            dataspace=self.dataspace,
        )

        package2 = make_package(self.dataspace, usage_policy=package_policy)
        package3 = make_package(self.dataspace)

        # package2 has a policy issue, package3 does not
        ProductPackage.objects.create(
            product=self.product1,
            package=package2,
            dataspace=self.dataspace,
            license_expression=license1.key,
        )
        ProductPackage.objects.create(
            product=self.product1,
            package=package3,
            dataspace=self.dataspace,
        )

        url = self.product1.get_url("tab_compliance")
        response = self.client.get(url)
        self.assertEqual(2, response.context["total_packages"])
        self.assertEqual(1, response.context["package_issues_count"])
        # One package without license expression
        self.assertEqual(1, response.context["package_without_license_count"])
        self.assertEqual(50, response.context["license_coverage_pct"])

    def test_product_portfolio_tab_compliance_view_license_compliance(self):
        self.client.login(username="nexb_user", password="secret")

        owner1 = Owner.objects.create(name="Owner1", dataspace=self.dataspace)
        license_policy_error = UsagePolicy.objects.create(
            label="LicensePolicyError",
            icon="icon",
            content_type=ContentType.objects.get_for_model(License),
            compliance_alert=UsagePolicy.Compliance.ERROR,
            dataspace=self.dataspace,
        )
        license_policy_warning = UsagePolicy.objects.create(
            label="LicensePolicyWarning",
            icon="icon",
            content_type=ContentType.objects.get_for_model(License),
            compliance_alert=UsagePolicy.Compliance.WARNING,
            dataspace=self.dataspace,
        )
        license1 = License.objects.create(
            key="l1",
            name="L1",
            short_name="L1",
            owner=owner1,
            usage_policy=license_policy_error,
            dataspace=self.dataspace,
        )
        license2 = License.objects.create(
            key="l2",
            name="L2",
            short_name="L2",
            owner=owner1,
            usage_policy=license_policy_warning,
            dataspace=self.dataspace,
        )

        package2 = make_package(self.dataspace)
        package3 = make_package(self.dataspace)
        ProductPackage.objects.create(
            product=self.product1,
            package=package2,
            dataspace=self.dataspace,
            license_expression=license1.key,
        )
        ProductPackage.objects.create(
            product=self.product1,
            package=package3,
            dataspace=self.dataspace,
            license_expression=license2.key,
        )

        url = self.product1.get_url("tab_compliance")
        response = self.client.get(url)
        self.assertEqual(2, response.context["license_issues_count"])
        self.assertEqual(1, response.context["license_error_count"])
        self.assertEqual(1, response.context["license_warning_count"])
        # Both packages have license issues, so 0% compliance
        self.assertEqual(0, response.context["license_compliance_pct"])

    def test_product_portfolio_tab_compliance_view_security_compliance(self):
        self.client.login(username="nexb_user", password="secret")

        p1 = make_package(self.dataspace)
        p2 = make_package(self.dataspace)
        p3 = make_package(self.dataspace)
        make_vulnerability(self.dataspace, affecting=[p1], risk_score=9.0)
        make_vulnerability(self.dataspace, affecting=[p2], risk_score=6.5)
        make_vulnerability(self.dataspace, affecting=[p3], risk_score=2.0)

        product1 = make_product(self.dataspace, inventory=[p1, p2, p3])
        url = product1.get_url("tab_compliance")
        response = self.client.get(url)

        self.assertEqual(3, response.context["vulnerability_count"])
        self.assertEqual(3, response.context["above_threshold_count"])
        self.assertEqual("critical", response.context["max_vulnerability_severity"])
        self.assertEqual(1, response.context["critical_count"])
        self.assertEqual(1, response.context["high_count"])
        self.assertEqual(0, response.context["medium_count"])
        self.assertEqual(1, response.context["low_count"])

    def test_product_portfolio_tab_compliance_view_security_with_risk_threshold(self):
        self.client.login(username="nexb_user", password="secret")

        p1 = make_package(self.dataspace)
        p2 = make_package(self.dataspace)
        make_vulnerability(self.dataspace, affecting=[p1], risk_score=9.0)
        make_vulnerability(self.dataspace, affecting=[p2], risk_score=2.0)

        product1 = make_product(self.dataspace, inventory=[p1, p2])
        product1.update(vulnerabilities_risk_threshold=6.0)

        url = product1.get_url("tab_compliance")
        response = self.client.get(url)

        self.assertEqual(2, response.context["vulnerability_count"])
        self.assertEqual(1, response.context["above_threshold_count"])
        self.assertEqual("high", response.context["risk_threshold"])
        self.assertEqual(6.0, response.context["risk_threshold_number"])

    def test_product_portfolio_compliance_dashboard_view_access(self):
        url = reverse("product_portfolio:compliance_dashboard")
        response = self.client.get(url)
        self.assertRedirects(response, f"/login/?next={url}")

        self.client.login(username=self.basic_user.username, password="secret")
        response = self.client.get(url)
        self.assertEqual(200, response.status_code)
        self.assertContains(response, "Compliance Control Center")

    def test_product_portfolio_compliance_dashboard_view_empty(self):
        self.client.login(username=self.basic_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")
        response = self.client.get(url)
        self.assertEqual(0, response.context["total_products"])
        self.assertEqual(0, response.context["products_with_issues"])
        self.assertEqual(0, response.context["total_vulnerabilities"])
        self.assertContains(response, "No active products")

    def test_product_portfolio_compliance_dashboard_view_product_visibility(self):
        self.client.login(username=self.basic_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        response = self.client.get(url)
        self.assertEqual(0, response.context["total_products"])

        assign_perm("view_product", self.basic_user, self.product1)
        response = self.client.get(url)
        self.assertEqual(1, response.context["total_products"])

    def test_product_portfolio_compliance_dashboard_view_excludes_inactive(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        response = self.client.get(url)
        self.assertIn(self.product1, response.context["object_list"])

        self.product1.is_active = False
        self.product1.save()
        response = self.client.get(url)
        self.assertNotIn(self.product1, response.context["object_list"])

    def test_product_portfolio_compliance_dashboard_view_excludes_locked(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        response = self.client.get(url)
        self.assertIn(self.product1, response.context["object_list"])

        locked_status = make_product_status(self.dataspace, is_locked=True)
        self.product1.update(configuration_status=locked_status)
        response = self.client.get(url)
        self.assertNotIn(self.product1, response.context["object_list"])

    def test_product_portfolio_compliance_dashboard_view_license_issues(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        owner1 = Owner.objects.create(name="Owner1", dataspace=self.dataspace)
        license_policy = UsagePolicy.objects.create(
            label="LicensePolicy",
            icon="icon",
            content_type=ContentType.objects.get_for_model(License),
            compliance_alert=UsagePolicy.Compliance.ERROR,
            dataspace=self.dataspace,
        )
        license1 = License.objects.create(
            key="l1",
            name="L1",
            short_name="L1",
            owner=owner1,
            usage_policy=license_policy,
            dataspace=self.dataspace,
        )
        package1 = make_package(self.dataspace)
        ProductPackage.objects.create(
            product=self.product1,
            package=package1,
            dataspace=self.dataspace,
            license_expression=license1.key,
        )

        response = self.client.get(url)
        self.assertEqual(1, response.context["products_with_license_issues"])
        self.assertEqual(1, response.context["products_with_issues"])

    def test_product_portfolio_compliance_dashboard_view_vulnerability_counts(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        p1 = make_package(self.dataspace)
        p2 = make_package(self.dataspace)
        make_vulnerability(self.dataspace, affecting=[p1], risk_score=9.0)
        make_vulnerability(self.dataspace, affecting=[p2], risk_score=6.5)

        make_product(self.dataspace, inventory=[p1, p2])

        response = self.client.get(url)
        self.assertEqual(1, response.context["products_with_critical_or_high"])
        self.assertEqual(2, response.context["total_vulnerabilities"])
        self.assertEqual(1, response.context["total_critical"])
        self.assertEqual(1, response.context["total_high"])
        self.assertEqual(0, response.context["total_medium"])
        self.assertEqual(0, response.context["total_low"])

    def test_product_portfolio_compliance_dashboard_view_ordering(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        p1 = make_package(self.dataspace)
        p2 = make_package(self.dataspace)
        make_vulnerability(self.dataspace, affecting=[p1], risk_score=9.0)
        make_vulnerability(self.dataspace, affecting=[p2], risk_score=3.0)

        product_critical = make_product(self.dataspace, inventory=[p1])
        product_medium = make_product(self.dataspace, inventory=[p2])

        response = self.client.get(url)
        products = list(response.context["object_list"])
        critical_index = products.index(product_critical)
        medium_index = products.index(product_medium)
        self.assertLess(critical_index, medium_index)

    def test_product_portfolio_compliance_dashboard_view_pagination(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        response = self.client.get(url)
        self.assertFalse(response.context["is_paginated"])

        for index in range(55):
            Product.objects.create(
                name=f"PaginationProduct{index}",
                version="1.0",
                dataspace=self.dataspace,
            )

        response = self.client.get(url)
        self.assertTrue(response.context["is_paginated"])
        self.assertEqual(50, len(response.context["object_list"]))

        response = self.client.get(url + "?page=2")
        self.assertEqual(7, len(response.context["object_list"]))

    def test_product_portfolio_compliance_dashboard_view_risk_threshold_product(self):
        """Vulnerability counts respect per-product risk threshold."""
        self.client.login(username=self.super_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        p1 = make_package(self.dataspace)
        p2 = make_package(self.dataspace)
        p3 = make_package(self.dataspace)
        make_vulnerability(self.dataspace, affecting=[p1], risk_score=9.0)
        make_vulnerability(self.dataspace, affecting=[p2], risk_score=6.5)
        make_vulnerability(self.dataspace, affecting=[p3], risk_score=2.0)

        product1 = make_product(self.dataspace, inventory=[p1, p2, p3])

        # No threshold: all 3 vulns count
        response = self.client.get(url)
        product_in_list = [p for p in response.context["object_list"] if p.pk == product1.pk][0]
        self.assertEqual(3, product_in_list.vulnerability_count)
        self.assertEqual(1, product_in_list.critical_count)
        self.assertEqual(1, product_in_list.high_count)
        self.assertEqual(0, product_in_list.medium_count)
        self.assertEqual(1, product_in_list.low_count)

        # Set threshold to 6.0: only critical and high count
        product1.update(vulnerabilities_risk_threshold=6.0)
        response = self.client.get(url)
        product_in_list = [p for p in response.context["object_list"] if p.pk == product1.pk][0]
        self.assertEqual(2, product_in_list.vulnerability_count)
        self.assertEqual(1, product_in_list.critical_count)
        self.assertEqual(1, product_in_list.high_count)
        self.assertEqual(0, product_in_list.medium_count)
        self.assertEqual(0, product_in_list.low_count)

        # Set threshold to 8.0: only critical counts
        product1.update(vulnerabilities_risk_threshold=8.0)
        response = self.client.get(url)
        product_in_list = [p for p in response.context["object_list"] if p.pk == product1.pk][0]
        self.assertEqual(1, product_in_list.vulnerability_count)
        self.assertEqual(1, product_in_list.critical_count)
        self.assertEqual(0, product_in_list.high_count)

    def test_product_portfolio_compliance_dashboard_view_risk_threshold_dataspace(self):
        """Vulnerability counts fall back to dataspace threshold."""
        from dje.models import DataspaceConfiguration

        self.client.login(username=self.super_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        p1 = make_package(self.dataspace)
        p2 = make_package(self.dataspace)
        make_vulnerability(self.dataspace, affecting=[p1], risk_score=9.0)
        make_vulnerability(self.dataspace, affecting=[p2], risk_score=2.0)

        make_product(self.dataspace, inventory=[p1, p2])

        # No threshold anywhere: all vulns count
        response = self.client.get(url)
        self.assertEqual(2, response.context["total_vulnerabilities"])

        # Set dataspace threshold to 6.0: only critical counts
        DataspaceConfiguration.objects.create(
            dataspace=self.dataspace,
            vulnerabilities_risk_threshold=6.0,
        )
        response = self.client.get(url)
        self.assertEqual(1, response.context["total_vulnerabilities"])
        self.assertEqual(1, response.context["total_critical"])
        self.assertEqual(0, response.context["total_low"])

    def test_product_portfolio_compliance_dashboard_view_risk_threshold_product_overrides_dataspace(
        self,
    ):
        """Product threshold takes precedence over dataspace threshold."""
        from dje.models import DataspaceConfiguration

        self.client.login(username=self.super_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        p1 = make_package(self.dataspace)
        p2 = make_package(self.dataspace)
        p3 = make_package(self.dataspace)
        make_vulnerability(self.dataspace, affecting=[p1], risk_score=9.0)
        make_vulnerability(self.dataspace, affecting=[p2], risk_score=5.0)
        make_vulnerability(self.dataspace, affecting=[p3], risk_score=2.0)

        product1 = make_product(self.dataspace, inventory=[p1, p2, p3])

        # Dataspace threshold at 6.0
        DataspaceConfiguration.objects.create(
            dataspace=self.dataspace,
            vulnerabilities_risk_threshold=6.0,
        )
        response = self.client.get(url)
        product_in_list = [p for p in response.context["object_list"] if p.pk == product1.pk][0]
        self.assertEqual(1, product_in_list.vulnerability_count)

        # Product threshold at 3.0 overrides dataspace
        product1.update(vulnerabilities_risk_threshold=3.0)
        response = self.client.get(url)
        product_in_list = [p for p in response.context["object_list"] if p.pk == product1.pk][0]
        self.assertEqual(2, product_in_list.vulnerability_count)

    def test_product_portfolio_compliance_dashboard_view_risk_threshold_totals(self):
        """Summary totals respect per-product thresholds."""
        self.client.login(username=self.super_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        p1 = make_package(self.dataspace)
        p2 = make_package(self.dataspace)
        p3 = make_package(self.dataspace)
        p4 = make_package(self.dataspace)
        make_vulnerability(self.dataspace, affecting=[p1], risk_score=9.0)
        make_vulnerability(self.dataspace, affecting=[p2], risk_score=2.0)
        make_vulnerability(self.dataspace, affecting=[p3], risk_score=8.5)
        make_vulnerability(self.dataspace, affecting=[p4], risk_score=1.0)

        # Product A: threshold 6.0, only p1 (9.0) counts
        product_a = make_product(self.dataspace, inventory=[p1, p2])
        product_a.update(vulnerabilities_risk_threshold=6.0)

        # Product B: no threshold, both p3 (8.5) and p4 (1.0) count
        make_product(self.dataspace, inventory=[p3, p4])

        response = self.client.get(url)
        # Product A: 1 (critical), Product B: 2 (critical + low)
        self.assertEqual(3, response.context["total_vulnerabilities"])
        self.assertEqual(2, response.context["total_critical"])
        self.assertEqual(0, response.context["total_high"])
        self.assertEqual(1, response.context["total_low"])

    def test_product_portfolio_compliance_dashboard_view_risk_threshold_display(self):
        """Risk threshold value is displayed in the template."""
        self.client.login(username=self.super_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        p1 = make_package(self.dataspace)
        make_vulnerability(self.dataspace, affecting=[p1], risk_score=9.0)
        product1 = make_product(self.dataspace, inventory=[p1])
        product1.update(vulnerabilities_risk_threshold=7.0)

        response = self.client.get(url)
        self.assertContains(response, "7.0")
        self.assertContains(response, "Risk threshold")

    def test_product_portfolio_compliance_dashboard_view_export_csv(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        p1 = make_package(self.dataspace)
        make_vulnerability(self.dataspace, affecting=[p1], risk_score=9.0)
        make_product(self.dataspace, inventory=[p1])

        response = self.client.get(url + "?export=csv")
        self.assertEqual(200, response.status_code)
        self.assertEqual("text/csv", response["Content-Type"])
        self.assertIn("compliance_dashboard_", response["Content-Disposition"])
        self.assertIn(".csv", response["Content-Disposition"])

        content = response.content.decode()
        self.assertIn("Product,Version,Packages", content)
        self.assertIn("critical", content)

    def test_product_portfolio_compliance_dashboard_view_export_xlsx(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        make_product_package(self.product1)

        response = self.client.get(url + "?export=xlsx")
        self.assertEqual(200, response.status_code)
        expected_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        self.assertEqual(expected_type, response["Content-Type"])
        self.assertIn("compliance_dashboard_", response["Content-Disposition"])
        self.assertIn(".xlsx", response["Content-Disposition"])

    def test_product_portfolio_compliance_dashboard_view_export_json(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        p1 = make_package(self.dataspace)
        make_vulnerability(self.dataspace, affecting=[p1], risk_score=9.0)
        product1 = make_product(self.dataspace, inventory=[p1])

        response = self.client.get(url + "?export=json")
        self.assertEqual(200, response.status_code)
        self.assertEqual("application/json", response["Content-Type"])
        self.assertIn("compliance_dashboard_", response["Content-Disposition"])
        self.assertIn(".json", response["Content-Disposition"])

        data = json.loads(response.content)
        self.assertTrue(len(data) > 0)
        first = next(entry for entry in data if entry["name"] == product1.name)
        self.assertEqual(1, first["critical_count"])

    def test_product_portfolio_compliance_dashboard_view_export_ods(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        make_product_package(self.product1)

        response = self.client.get(url + "?export=ods")
        self.assertEqual(200, response.status_code)
        expected_type = "application/vnd.oasis.opendocument.spreadsheet"
        self.assertEqual(expected_type, response["Content-Type"])
        self.assertIn("compliance_dashboard_", response["Content-Disposition"])
        self.assertIn(".ods", response["Content-Disposition"])

    def test_product_portfolio_compliance_dashboard_view_export_yaml(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        p1 = make_package(self.dataspace)
        make_vulnerability(self.dataspace, affecting=[p1], risk_score=9.0)
        product1 = make_product(self.dataspace, inventory=[p1])

        response = self.client.get(url + "?export=yaml")
        self.assertEqual(200, response.status_code)
        self.assertEqual("application/x-yaml", response["Content-Type"])
        self.assertIn("compliance_dashboard_", response["Content-Disposition"])
        self.assertIn(".yaml", response["Content-Disposition"])

        content = response.content.decode()
        self.assertIn(product1.name, content)
        self.assertIn("critical_count", content)

    def test_product_portfolio_compliance_dashboard_view_export_respects_permissions(self):
        self.client.login(username=self.basic_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        p1 = make_package(self.dataspace)
        make_vulnerability(self.dataspace, affecting=[p1], risk_score=9.0)
        product1 = make_product(self.dataspace, inventory=[p1])

        # Without permission, export should return empty data
        response = self.client.get(url + "?export=json")
        self.assertEqual(200, response.status_code)
        data = json.loads(response.content)
        product_names = [entry["name"] for entry in data]
        self.assertNotIn(product1.name, product_names)

        # With permission, product should appear
        assign_perm("view_product", self.basic_user, product1)
        response = self.client.get(url + "?export=json")
        data = json.loads(response.content)
        product_names = [entry["name"] for entry in data]
        self.assertIn(product1.name, product_names)

    def test_product_portfolio_compliance_dashboard_view_export_invalid_format(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        response = self.client.get(url + "?export=pdf")
        self.assertEqual(200, response.status_code)
        # Invalid format falls through to normal HTML view
        self.assertContains(response, "Compliance Control Center")

    def test_product_portfolio_compliance_dashboard_view_export_filename_has_timestamp(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        response = self.client.get(url + "?export=csv")
        disposition = response["Content-Disposition"]
        # Format: compliance_dashboard_YYYY-MM-DD_HHMMSS.csv
        self.assertRegex(
            disposition,
            r"compliance_dashboard_\d{4}-\d{2}-\d{2}_\d{6}\.csv",
        )

    def test_product_portfolio_compliance_dashboard_view_export_risk_threshold(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = reverse("product_portfolio:compliance_dashboard")

        p1 = make_package(self.dataspace)
        p2 = make_package(self.dataspace)
        make_vulnerability(self.dataspace, affecting=[p1], risk_score=9.0)
        make_vulnerability(self.dataspace, affecting=[p2], risk_score=2.0)

        product1 = make_product(self.dataspace, inventory=[p1, p2])
        product1.update(vulnerabilities_risk_threshold=6.0)

        response = self.client.get(url + "?export=json")
        data = json.loads(response.content)
        product_data = next(entry for entry in data if entry["name"] == product1.name)
        # Only the critical vulnerability (9.0) should count, low (2.0) is below threshold
        self.assertEqual(1, product_data["vulnerability_count"])
        self.assertEqual(1, product_data["critical_count"])
        self.assertEqual(0, product_data["low_count"])

    def test_product_portfolio_product_license_compliance_export_view_csv(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = self.product1.get_export_license_compliance_url()

        usage_policy = make_usage_policy(
            self.dataspace,
            model=License,
            compliance_alert="error",
        )
        license1 = make_license(
            self.dataspace,
            key="mit",
            short_name="MIT",
            spdx_license_key="MIT",
            usage_policy=usage_policy,
        )
        make_product_package(self.product1, license_expression=license1.key)

        response = self.client.get(url + "?export=csv")
        self.assertEqual(200, response.status_code)
        self.assertEqual("text/csv", response["Content-Type"])
        self.assertIn("license_compliance_", response["Content-Disposition"])
        self.assertIn(".csv", response["Content-Disposition"])
        # Filename includes the product since the view carries a detail object
        self.assertIn("product1_with_space", response["Content-Disposition"])

        content = response.content.decode()
        self.assertIn("SPDX license key,Short name,Key,Packages,Compliance alert", content)
        self.assertIn("MIT,MIT,mit,1,error", content)

    def test_product_portfolio_product_license_compliance_export_view_json(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = self.product1.get_export_license_compliance_url()

        license1 = make_license(self.dataspace, key="mit", short_name="MIT")
        license2 = make_license(self.dataspace, key="apache-2.0", short_name="Apache 2.0")
        make_product_package(self.product1, license_expression=license1.key)
        make_product_package(self.product1, license_expression=f"{license1.key} AND {license2.key}")

        response = self.client.get(url + "?export=json")
        self.assertEqual(200, response.status_code)
        self.assertEqual("application/json", response["Content-Type"])
        self.assertIn("license_compliance_", response["Content-Disposition"])

        data = json.loads(response.content)
        self.assertEqual(2, len(data))
        # Ordered by package_count desc: MIT (2 packages) before Apache (1 package)
        self.assertEqual("mit", data[0]["key"])
        self.assertEqual(2, data[0]["package_count"])
        self.assertEqual("apache-2.0", data[1]["key"])
        self.assertEqual(1, data[1]["package_count"])

    def test_product_portfolio_product_license_compliance_export_view_xlsx(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = self.product1.get_export_license_compliance_url()

        license1 = make_license(self.dataspace, key="mit", short_name="MIT")
        make_product_package(self.product1, license_expression=license1.key)
        response = self.client.get(url + "?export=xlsx")

        self.assertEqual(200, response.status_code)
        expected_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        self.assertEqual(expected_type, response["Content-Type"])
        self.assertIn("license_compliance_", response["Content-Disposition"])
        self.assertIn(".xlsx", response["Content-Disposition"])

    def test_product_portfolio_product_license_compliance_export_view_ods(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = self.product1.get_export_license_compliance_url()

        license1 = make_license(self.dataspace, key="mit", short_name="MIT")
        make_product_package(self.product1, license_expression=license1.key)

        response = self.client.get(url + "?export=ods")
        self.assertEqual(200, response.status_code)
        expected_type = "application/vnd.oasis.opendocument.spreadsheet"
        self.assertEqual(expected_type, response["Content-Type"])
        self.assertIn("license_compliance_", response["Content-Disposition"])
        self.assertIn(".ods", response["Content-Disposition"])

    def test_product_portfolio_product_license_compliance_export_view_yaml(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = self.product1.get_export_license_compliance_url()

        license1 = make_license(self.dataspace, key="mit", short_name="MIT")
        make_product_package(self.product1, license_expression=license1.key)

        response = self.client.get(url + "?export=yaml")
        self.assertEqual(200, response.status_code)
        self.assertEqual("application/x-yaml", response["Content-Type"])
        self.assertIn("license_compliance_", response["Content-Disposition"])
        self.assertIn(".yaml", response["Content-Disposition"])

        content = response.content.decode()
        self.assertIn("mit", content)
        self.assertIn("package_count", content)

    def test_product_portfolio_product_license_compliance_export_view_respects_permissions(self):
        self.client.login(username=self.basic_user.username, password="secret")
        url = self.product1.get_export_license_compliance_url()

        license1 = make_license(self.dataspace, key="mit", short_name="MIT")
        make_product_package(self.product1, license_expression=license1.key)

        # Without permission, the detail lookup should 404
        response = self.client.get(url + "?export=json")
        self.assertEqual(404, response.status_code)

        # With permission, the export is returned
        assign_perm("view_product", self.basic_user, self.product1)
        response = self.client.get(url + "?export=json")
        self.assertEqual(200, response.status_code)
        data = json.loads(response.content)
        self.assertEqual("mit", data[0]["key"])

    def test_product_portfolio_product_security_compliance_export_view_csv(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = self.product1.get_export_security_compliance_url()

        package = make_package(self.dataspace, filename="isolated")
        vulnerability = make_vulnerability(
            self.dataspace,
            affecting=package,
            aliases=["CVE-2024-42005", "GHSA-pv4p-cwwg-4rph", "PYSEC-2024-70"],
        )
        make_product_package(self.product1, package=package)

        response = self.client.get(url + "?export=csv")
        self.assertEqual(200, response.status_code)
        self.assertEqual("text/csv", response["Content-Type"])
        self.assertIn("security_compliance_", response["Content-Disposition"])
        self.assertIn(".csv", response["Content-Disposition"])
        self.assertIn("product1_with_space", response["Content-Disposition"])

        content = response.content.decode()
        expected_header = (
            "Vulnerability ID,Aliases,Summary,Risk level,Risk score,"
            "Exploitability,Weighted severity,Affected packages,Fixed packages,"
            "Reference URL"
        )
        self.assertIn(expected_header, content)
        self.assertIn(vulnerability.advisory_id, content)
        # Aliases must be flattened to a comma-joined string, not a Python list repr.
        self.assertIn('"CVE-2024-42005, GHSA-pv4p-cwwg-4rph, PYSEC-2024-70"', content)
        self.assertNotIn("['CVE-2024-42005'", content)

    def test_product_portfolio_product_security_compliance_export_view_json(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = self.product1.get_export_security_compliance_url()

        package = make_package(self.dataspace, filename="isolated")
        vulnerability = make_vulnerability(
            self.dataspace,
            affecting=package,
            aliases=["CVE-2024-42005", "GHSA-pv4p-cwwg-4rph", "PYSEC-2024-70"],
        )
        make_product_package(self.product1, package=package)

        response = self.client.get(url + "?export=json")
        self.assertEqual(200, response.status_code)
        self.assertEqual("application/json", response["Content-Type"])
        self.assertIn("security_compliance_", response["Content-Disposition"])

        data = json.loads(response.content)
        self.assertEqual(1, len(data))
        self.assertEqual(vulnerability.advisory_uid, data[0]["advisory_uid"])
        # Aliases stay a real list in JSON, not a comma-joined string.
        self.assertEqual(
            ["CVE-2024-42005", "GHSA-pv4p-cwwg-4rph", "PYSEC-2024-70"],
            data[0]["aliases"],
        )
        self.assertEqual(1, data[0]["affected_package_count"])

    def test_product_portfolio_product_security_compliance_export_view_xlsx(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = self.product1.get_export_security_compliance_url()

        make_vulnerability(
            self.dataspace,
            affecting=self.package1,
            aliases=["CVE-2024-42005", "GHSA-pv4p-cwwg-4rph", "PYSEC-2024-70"],
        )
        make_product_package(self.product1, package=self.package1)

        response = self.client.get(url + "?export=xlsx")
        self.assertEqual(200, response.status_code)
        expected_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        self.assertEqual(expected_type, response["Content-Type"])
        self.assertIn("security_compliance_", response["Content-Disposition"])
        self.assertIn(".xlsx", response["Content-Disposition"])

    def test_product_portfolio_product_security_compliance_export_view_ods(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = self.product1.get_export_security_compliance_url()

        make_vulnerability(
            self.dataspace,
            affecting=self.package1,
            aliases=["CVE-2024-42005", "GHSA-pv4p-cwwg-4rph", "PYSEC-2024-70"],
        )
        make_product_package(self.product1, package=self.package1)

        response = self.client.get(url + "?export=ods")
        self.assertEqual(200, response.status_code)
        expected_type = "application/vnd.oasis.opendocument.spreadsheet"
        self.assertEqual(expected_type, response["Content-Type"])
        self.assertIn("security_compliance_", response["Content-Disposition"])
        self.assertIn(".ods", response["Content-Disposition"])

    def test_product_portfolio_product_security_compliance_export_view_yaml(self):
        self.client.login(username=self.super_user.username, password="secret")
        url = self.product1.get_export_security_compliance_url()

        vulnerability = make_vulnerability(
            self.dataspace,
            affecting=self.package1,
            aliases=["CVE-2024-42005", "GHSA-pv4p-cwwg-4rph", "PYSEC-2024-70"],
        )
        make_product_package(self.product1, package=self.package1)

        response = self.client.get(url + "?export=yaml")
        self.assertEqual(200, response.status_code)
        self.assertEqual("application/x-yaml", response["Content-Type"])
        self.assertIn("security_compliance_", response["Content-Disposition"])
        self.assertIn(".yaml", response["Content-Disposition"])

        content = response.content.decode()
        self.assertIn(vulnerability.advisory_uid, content)
        self.assertIn("advisory_uid", content)

    def test_product_portfolio_product_security_compliance_export_view_respects_permissions(self):
        self.client.login(username=self.basic_user.username, password="secret")
        url = self.product1.get_export_security_compliance_url()

        package = make_package(self.dataspace, filename="isolated")
        vulnerability = make_vulnerability(
            self.dataspace,
            affecting=package,
            aliases=["CVE-2024-42005", "GHSA-pv4p-cwwg-4rph", "PYSEC-2024-70"],
        )
        make_product_package(self.product1, package=package)

        # Without permission, the detail lookup should 404
        response = self.client.get(url + "?export=json")
        self.assertEqual(404, response.status_code)

        # With permission, the export is returned
        assign_perm("view_product", self.basic_user, self.product1)
        response = self.client.get(url + "?export=json")
        self.assertEqual(200, response.status_code)
        data = json.loads(response.content)
        advisory_ids = [entry["advisory_id"] for entry in data]
        self.assertIn(vulnerability.advisory_id, advisory_ids)


class EvaluatePolicyRulesViewTestCase(TestCase):
    def setUp(self):
        self.dataspace = Dataspace.objects.create(name="nexB")
        self.super_user = create_superuser("nexb_user", self.dataspace)
        self.basic_user = create_user("basic_user", self.dataspace)
        self.product1 = Product.objects.create(
            name="Product1", version="1.0", dataspace=self.dataspace
        )

    def test_get_returns_405(self):
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_evaluate_policy_rules_url()
        response = self.client.get(url)
        self.assertEqual(405, response.status_code)

    def test_post_without_login_redirects(self):
        url = self.product1.get_evaluate_policy_rules_url()
        response = self.client.post(url)
        self.assertEqual(302, response.status_code)

    def test_post_without_change_perm_returns_404(self):
        self.client.login(username="basic_user", password="secret")
        url = self.product1.get_evaluate_policy_rules_url()
        response = self.client.post(url)
        self.assertEqual(404, response.status_code)

    @patch("product_portfolio.views.evaluate_rules")
    def test_post_with_change_perm_evaluates_and_returns_hx_refresh(self, mock_evaluate):
        mock_evaluate.return_value = ([], 0)
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_evaluate_policy_rules_url()
        response = self.client.post(url)
        self.assertEqual(200, response.status_code)
        self.assertEqual("true", response.headers["HX-Refresh"])
        mock_evaluate.assert_called_once_with(self.product1)


class ManageTriageRulesetsViewTestCase(TestCase):
    def setUp(self):
        self.dataspace = Dataspace.objects.create(name="nexB")
        self.super_user = create_superuser("nexb_user", self.dataspace)
        self.basic_user = create_user("basic_user", self.dataspace)
        self.product1 = Product.objects.create(
            name="Product1", version="1.0", dataspace=self.dataspace
        )
        self.ruleset = TriageRuleset.objects.create(
            name="Upgrade Ruleset",
            recommended_action=TriageAction.UPGRADE,
            precedence=100,
            dataspace=self.dataspace,
        )

    def test_get_without_login_redirects(self):
        url = self.product1.get_manage_triage_rulesets_url()
        response = self.client.get(url)
        self.assertEqual(302, response.status_code)

    def test_get_without_change_perm_returns_404(self):
        self.client.login(username="basic_user", password="secret")
        url = self.product1.get_manage_triage_rulesets_url()
        response = self.client.get(url)
        self.assertEqual(404, response.status_code)

    def test_get_with_change_perm_renders_available_rulesets(self):
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_manage_triage_rulesets_url()
        response = self.client.get(url)
        self.assertEqual(200, response.status_code)
        self.assertContains(response, self.ruleset.name)
        self.assertNotContains(response, "checked")

    def test_get_displays_the_ruleset_analysis_preset(self):
        preset = AnalysisPreset.objects.create(
            name="Auto-Close Preset", state="not_affected", dataspace=self.dataspace
        )
        self.ruleset.analysis_preset = preset
        self.ruleset.save()
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_manage_triage_rulesets_url()
        response = self.client.get(url)
        self.assertContains(response, preset.name)

    def test_get_displays_a_list_rule_parameter_as_comma_separated_values(self):
        self.ruleset.rules_config = {
            "advisory_source": {"is_active": True, "datasource_ids": ["ghsa", "nvd"]},
        }
        self.ruleset.save()
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_manage_triage_rulesets_url()
        response = self.client.get(url)
        self.assertContains(response, "Advisory Source (datasource ids: ghsa, nvd)")

    def test_get_marks_the_assigned_rulesets_as_checked(self):
        ProductTriageRuleset.objects.create(
            product=self.product1, ruleset=self.ruleset, dataspace=self.dataspace
        )
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_manage_triage_rulesets_url()
        response = self.client.get(url)
        self.assertContains(response, "checked")

    def test_post_without_change_perm_returns_404(self):
        self.client.login(username="basic_user", password="secret")
        url = self.product1.get_manage_triage_rulesets_url()
        response = self.client.post(url)
        self.assertEqual(404, response.status_code)

    @patch("product_portfolio.views.reevaluate_product_rulesets")
    def test_post_assigns_the_submitted_rulesets(self, mock_reevaluate):
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_manage_triage_rulesets_url()
        response = self.client.post(url, {"ruleset_uuids": [str(self.ruleset.uuid)]})
        self.assertEqual(b'{"success": true}', response.content)
        self.assertTrue(
            ProductTriageRuleset.objects.filter(
                product=self.product1, ruleset=self.ruleset
            ).exists()
        )
        mock_reevaluate.assert_called_once_with(self.product1)

    @patch("product_portfolio.views.delete_triage_records_for_assignment")
    @patch("product_portfolio.views.reevaluate_product_rulesets")
    def test_post_unassigns_the_deselected_rulesets(self, mock_reevaluate, mock_delete):
        ProductTriageRuleset.objects.create(
            product=self.product1, ruleset=self.ruleset, dataspace=self.dataspace
        )
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_manage_triage_rulesets_url()
        response = self.client.post(url, {"ruleset_uuids": []})
        self.assertEqual(b'{"success": true}', response.content)
        self.assertFalse(
            ProductTriageRuleset.objects.filter(
                product=self.product1, ruleset=self.ruleset
            ).exists()
        )
        mock_delete.assert_called_once_with(ruleset=self.ruleset, product=self.product1)
        mock_reevaluate.assert_called_once_with(self.product1)


class TabCompliancePolicyContextTestCase(TestCase):
    def setUp(self):
        self.dataspace = Dataspace.objects.create(name="nexB")
        self.super_user = create_superuser("nexb_user", self.dataspace)
        self.product1 = Product.objects.create(
            name="Product1", version="1.0", dataspace=self.dataspace
        )

    def test_no_violations_context_is_empty(self):
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_url("tab_compliance")
        response = self.client.get(url)
        self.assertEqual(200, response.status_code)
        self.assertEqual([], response.context["policy_violations"])
        self.assertEqual(0, response.context["policy_violation_count"])

    def test_active_violation_appears_in_context(self):
        ProductPolicyViolation.objects.create(
            product=self.product1,
            dataspace=self.dataspace,
            rule_type="usage_policy_error",
            violation_count=3,
        )
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_url("tab_compliance")
        response = self.client.get(url)
        self.assertEqual(1, response.context["policy_violation_count"])
        self.assertEqual(1, len(response.context["policy_violations"]))

    def test_stale_rule_type_filtered_from_context(self):
        ProductPolicyViolation.objects.create(
            product=self.product1,
            dataspace=self.dataspace,
            rule_type="removed_rule",
            violation_count=1,
        )
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_url("tab_compliance")
        response = self.client.get(url)
        self.assertEqual(0, response.context["policy_violation_count"])

    def test_all_rules_context_only_includes_active_rules(self):
        DataspaceConfiguration.objects.create(
            dataspace=self.dataspace,
            policy_rules_config={"usage_policy_error": {"is_active": True}},
        )
        self.client.login(username="nexb_user", password="secret")
        url = self.product1.get_url("tab_compliance")
        response = self.client.get(url)
        rule_types = [rule["rule_type"] for rule in response.context["all_rules"]]
        self.assertIn("usage_policy_error", rule_types)
        self.assertNotIn("license_coverage_gap", rule_types)


class ComplianceDashboardPolicyViolationsTestCase(TestCase):
    def setUp(self):
        self.dataspace = Dataspace.objects.create(name="nexB")
        self.super_user = create_superuser("nexb_user", self.dataspace)
        self.product1 = Product.objects.create(
            name="Product1", version="1.0", dataspace=self.dataspace
        )

    def test_products_with_policy_violations_count(self):
        ProductPolicyViolation.objects.create(
            product=self.product1,
            dataspace=self.dataspace,
            rule_type="usage_policy_error",
            violation_count=2,
        )
        self.client.login(username="nexb_user", password="secret")
        url = reverse("product_portfolio:compliance_dashboard")
        response = self.client.get(url)
        self.assertEqual(1, response.context["products_with_policy_violations"])
        self.assertEqual(1, response.context["products_with_issues"])
