#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import json
import uuid
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import Group
from django.core import mail
from django.core.files.base import ContentFile
from django.test import TestCase
from django.urls import reverse

from guardian.shortcuts import assign_perm
from guardian.shortcuts import get_perms
from rest_framework import status
from rest_framework.exceptions import ErrorDetail

from component_catalog.models import Component
from component_catalog.models import ComponentKeyword
from component_catalog.models import Package
from component_catalog.tests import make_package
from dje.models import Dataspace
from dje.models import History
from dje.tests import MaxQueryMixin
from dje.tests import add_perm
from dje.tests import create_admin
from dje.tests import create_superuser
from dje.tests import create_user
from license_library.models import License
from license_library.models import LicenseChoice
from organization.models import Owner
from product_portfolio.api import CodebaseResourceViewSet
from product_portfolio.api import ProductComponentViewSet
from product_portfolio.api import ProductPackageViewSet
from product_portfolio.models import CodebaseResource
from product_portfolio.models import CodebaseResourceUsage
from product_portfolio.models import Product
from product_portfolio.models import ProductComponent
from product_portfolio.models import ProductItemPurpose
from product_portfolio.models import ProductPackage
from product_portfolio.models import ProductPolicyViolation
from product_portfolio.models import ProductRelationStatus
from product_portfolio.models import ProductStatus
from product_portfolio.models import ScanCodeProject
from product_portfolio.tests import make_product_package
from vulnerabilities.tests import make_vulnerability
from vulnerabilities.tests import make_vulnerability_analysis
from vulnerabilities.triage.engine import evaluate_ruleset
from vulnerabilities.triage.models import ProductTriageRuleset
from vulnerabilities.triage.models import TriageAction
from vulnerabilities.triage.tests import make_product_triage_ruleset
from vulnerabilities.triage.tests import make_triage_ruleset


class ProductAPITestCase(MaxQueryMixin, TestCase):
    testfiles_path = Path(__file__).parent / "testfiles"

    def setUp(self):
        self.dataspace = Dataspace.objects.create(name="nexB")
        self.alternate_dataspace = Dataspace.objects.create(name="Alternate")

        self.base_user = create_user("base_user", self.dataspace)
        self.admin_user = create_admin("admin_user", self.dataspace)
        self.super_user = create_superuser("super_user", self.dataspace)

        self.product_list_url = reverse("api_v2:product-list")

        self.product1 = Product.objects.create(name="p1", dataspace=self.dataspace)
        self.product1_detail_url = reverse("api_v2:product-detail", args=[self.product1.uuid])

        self.product2 = Product.objects.create(name="p2", dataspace=self.dataspace)
        self.product2_detail_url = reverse("api_v2:product-detail", args=[self.product2.uuid])

    def test_api_product_list_endpoint_results(self):
        self.client.login(username="super_user", password="secret")
        with self.assertMaxQueries(12):
            response = self.client.get(self.product_list_url)

        self.assertContains(response, '"count":2,')
        self.assertContains(response, self.product1_detail_url)
        self.assertContains(response, self.product2_detail_url)
        self.assertEqual(2, response.data["count"])

    def test_api_secured_product_list_endpoint_results(self):
        self.client.login(username="base_user", password="secret")
        response = self.client.get(self.product_list_url)
        self.assertContains(response, '"count":0,')
        self.assertNotContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)
        self.assertEqual(0, response.data["count"])

        assign_perm("view_product", self.base_user, self.product1)
        response = self.client.get(self.product_list_url)
        self.assertContains(response, '"count":1,')
        self.assertContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)
        self.assertEqual(1, response.data["count"])

        self.client.login(username="admin_user", password="secret")
        response = self.client.get(self.product_list_url)
        self.assertContains(response, '"count":0,')
        self.assertNotContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)
        self.assertEqual(0, response.data["count"])

        assign_perm("view_product", self.admin_user, self.product1)
        response = self.client.get(self.product_list_url)
        self.assertContains(response, '"count":1,')
        self.assertContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)
        self.assertEqual(1, response.data["count"])

    def test_api_product_list_endpoint_search(self):
        self.client.login(username="super_user", password="secret")
        data = {"search": self.product1.name}
        response = self.client.get(self.product_list_url, data)
        self.assertEqual(1, response.data["count"])
        self.assertContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)

        # Search is case in-sensitive
        data = {"search": self.product1.name.upper()}
        response = self.client.get(self.product_list_url, data)
        self.assertEqual(1, response.data["count"])
        self.assertContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)

    def test_api_product_detail_endpoint(self):
        owner = Owner.objects.create(name="Owner1", dataspace=self.dataspace)
        self.product1.owner = owner
        self.product1.save()
        owner_detail_url = reverse("api_v2:owner-detail", args=[owner.uuid])
        self.client.login(username="super_user", password="secret")

        # with self.assertNumQueries(7):
        response = self.client.get(self.product1_detail_url)

        self.assertContains(response, self.product1_detail_url)
        self.assertIn(self.product1_detail_url, response.data["api_url"])
        self.assertEqual(str(self.product1), response.data["display_name"])
        self.assertEqual(str(self.product1.uuid), response.data["uuid"])
        self.assertEqual(self.product1.name, response.data["name"])
        self.assertIn(owner_detail_url, response.data["owner"])

    def test_api_secured_product_detail_endpoint(self):
        self.client.login(username="base_user", password="secret")
        response = self.client.get(self.product1_detail_url)
        self.assertEqual(404, response.status_code)

        assign_perm("view_product", self.base_user, self.product1)
        response = self.client.get(self.product1_detail_url)
        self.assertContains(response, self.product1_detail_url)
        self.assertIn(self.product1_detail_url, response.data["api_url"])
        self.assertEqual(str(self.product1.uuid), response.data["uuid"])
        self.assertEqual(self.product1.name, response.data["name"])

        self.client.login(username="admin_user", password="secret")
        response = self.client.get(self.product1_detail_url)
        self.assertEqual(404, response.status_code)

        assign_perm("view_product", self.admin_user, self.product1)
        response = self.client.get(self.product1_detail_url)
        self.assertContains(response, self.product1_detail_url)
        self.assertIn(self.product1_detail_url, response.data["api_url"])
        self.assertEqual(str(self.product1.uuid), response.data["uuid"])
        self.assertEqual(self.product1.name, response.data["name"])

    def test_api_product_endpoint_create_minimal(self):
        self.client.login(username=self.super_user.username, password="secret")
        data = {"name": "Product"}
        response = self.client.post(self.product_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)

        p1 = Product.unsecured_objects.latest("id")
        self.assertTrue(p1.created_date)
        self.assertTrue(p1.last_modified_date)
        self.assertEqual(self.super_user, p1.created_by)
        self.assertEqual(self.super_user, p1.last_modified_by)

    def test_api_product_endpoint_create_update_keywords(self):
        keyword1 = ComponentKeyword.objects.create(label="Keyword1", dataspace=self.dataspace)
        keyword2 = ComponentKeyword.objects.create(label="Keyword2", dataspace=self.dataspace)
        # For scoping sanity check
        ComponentKeyword.objects.create(label=keyword1.label, dataspace=self.alternate_dataspace)

        self.client.login(username="super_user", password="secret")
        data = {
            "name": "Prod1",
            "keywords": [keyword1.label, keyword2.label],
        }
        response = self.client.post(self.product_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        p1 = Product.unsecured_objects.get(name="Prod1")
        self.assertEqual([keyword1.label, keyword2.label], p1.keywords)

        data = {
            "name": "Prod2",
            "keywords": ["non-existing"],
        }
        response = self.client.post(self.product_list_url, data)
        self.assertEqual(201, response.status_code)
        new_keyword = ComponentKeyword.objects.get(label="non-existing")
        self.assertTrue(new_keyword)
        self.assertEqual([new_keyword.label], Product.unsecured_objects.get(name="Prod2").keywords)

        # No keywords
        data = {
            "name": "Prod3",
            "keywords": [],
        }
        response = self.client.post(self.product_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        p3 = Product.unsecured_objects.get(name="Prod3")
        self.assertEqual([], p3.keywords)

        data = {
            "name": "Prod4",
            "keywords": "",
        }
        response = self.client.post(self.product_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        self.assertEqual([], Product.unsecured_objects.get(name=data["name"]).keywords)

        # Update
        data = json.dumps({"keywords": [keyword1.label]})
        p3_api_url = reverse("api_v2:product-detail", args=[p3.uuid])
        response = self.client.patch(p3_api_url, data=data, content_type="application/json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        p3 = Product.unsecured_objects.get(name="Prod3")
        self.assertEqual([keyword1.label], p3.keywords)

        data = json.dumps({"keywords": [keyword2.label]})
        response = self.client.patch(p3_api_url, data=data, content_type="application/json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        p3 = Product.unsecured_objects.get(name="Prod3")
        self.assertEqual([keyword2.label], p3.keywords)

        data = json.dumps({"keywords": [keyword1.label, keyword2.label]})
        response = self.client.patch(p3_api_url, data=data, content_type="application/json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        p3 = Product.unsecured_objects.get(name="Prod3")
        self.assertEqual([keyword1.label, keyword2.label], p3.keywords)

    def test_api_product_endpoint_create_permissions(self):
        data = {"name": "Product"}

        self.client.login(username=self.base_user.username, password="secret")
        response = self.client.post(self.product_list_url, data)
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

        self.client.login(username=self.admin_user.username, password="secret")
        response = self.client.post(self.product_list_url, data)
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

        add_perm(self.admin_user, "add_product")
        response = self.client.post(self.product_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)

        # Object permissions are added for the creator at save time
        added_product = Product.unsecured_objects.latest("id")
        expected = sorted(["change_product", "view_product", "delete_product"])
        self.assertEqual(expected, sorted(get_perms(self.admin_user, added_product)))

    def test_api_product_endpoint_create_full(self):
        self.client.login(username="super_user", password="secret")

        owner = Owner.objects.create(name="Owner1", dataspace=self.dataspace)
        license1 = License.objects.create(
            key="license1", name="License1", short_name="L1", owner=owner, dataspace=self.dataspace
        )
        license2 = License.objects.create(
            key="license2", name="License2", short_name="L2", owner=owner, dataspace=self.dataspace
        )
        self.pc_status1 = ProductStatus.objects.create(
            label="S1", text="Status1", default_on_addition=True, dataspace=self.dataspace
        )

        data = {
            "name": "Product",
            "version": "1.0",
            "owner": owner.name,
            "configuration_status": self.pc_status1.label,
            "license_expression": "{} AND {}".format(license1.key, license2.key),
            "release_date": "1984-10-10",
            "description": "Description",
            "copyright": "Copyright (C)",
            "contact": "contact",
            "homepage_url": "http://nexb.com",
            "vcs_url": "http://nexb.com",
            "code_view_url": "http://nexb.com",
            "bug_tracking_url": "http://nexb.com",
            "primary_language": "Python",
            "admin_notes": "Notes for admins",
            "notice_text": "notice",
        }

        response = self.client.post(self.product_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        product = Product.unsecured_objects.latest("id")

        self.assertFalse(History.objects.get_for_object(product).exists())
        self.assertEqual(self.super_user, product.created_by)
        self.assertTrue(product.created_date)

        for field_name, value in data.items():
            self.assertEqual(str(value), str(getattr(product, field_name)), msg=field_name)

        # No email notifications on Product.
        self.assertEqual(0, len(mail.outbox))

    def test_api_product_endpoint_update_put(self):
        self.client.login(username="super_user", password="secret")

        put_data = json.dumps({"name": "Updated Name"})
        response = self.client.put(
            self.product1_detail_url, data=put_data, content_type="application/json"
        )
        self.assertEqual(status.HTTP_200_OK, response.status_code)

        history = History.objects.get_for_object(self.product1, action_flag=History.CHANGE).latest(
            "id"
        )
        self.assertEqual("Changed name.", history.get_change_message())

        # No email notifications on Product.
        self.assertEqual(0, len(mail.outbox))

        product1 = Product.unsecured_objects.get(pk=self.product1.pk)
        self.assertEqual("Updated Name", product1.name)

    def test_api_product_endpoint_update_permissions(self):
        put_data = json.dumps({"name": "Updated Name"})

        self.client.login(username=self.base_user.username, password="secret")
        response = self.client.put(
            self.product1_detail_url, data=put_data, content_type="application/json"
        )
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

        self.client.login(username=self.admin_user.username, password="secret")
        response = self.client.put(
            self.product1_detail_url, data=put_data, content_type="application/json"
        )
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

        add_perm(self.admin_user, "change_product")
        assign_perm("view_product", self.admin_user, self.product1)
        assign_perm("change_product", self.admin_user, self.product1)
        response = self.client.put(
            self.product1_detail_url, data=put_data, content_type="application/json"
        )
        self.assertEqual(status.HTTP_200_OK, response.status_code)

        product1 = Product.unsecured_objects.get(pk=self.product1.pk)
        self.assertEqual("Updated Name", product1.name)

    def test_api_product_endpoint_update_requires_object_change_permission(self):
        patch_data = json.dumps({"name": "Updated Name"})
        add_perm(self.admin_user, "change_product")
        assign_perm("view_product", self.admin_user, self.product1)
        self.client.login(username=self.admin_user.username, password="secret")

        response = self.client.patch(
            self.product1_detail_url, data=patch_data, content_type="application/json"
        )
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)
        product1 = Product.unsecured_objects.get(pk=self.product1.pk)
        self.assertEqual(self.product1.name, product1.name)

        assign_perm("change_product", self.admin_user, self.product1)
        response = self.client.patch(
            self.product1_detail_url, data=patch_data, content_type="application/json"
        )
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        product1 = Product.unsecured_objects.get(pk=self.product1.pk)
        self.assertEqual("Updated Name", product1.name)

    def test_api_product_endpoint_imports_action(self):
        url = reverse("api_v2:product-imports", args=[self.product1.uuid])

        self.client.login(username=self.base_user.username, password="secret")
        response = self.client.get(url)
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

        # Required permissions
        add_perm(self.base_user, "add_product")
        assign_perm("view_product", self.base_user, self.product1)

        response = self.client.get(url)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual(0, self.product1.scancodeprojects.count())
        self.assertEqual([], response.data)

        ScanCodeProject.objects.create(
            product=self.product1,
            dataspace=self.product1.dataspace,
            type=ScanCodeProject.ProjectType.LOAD_SBOMS,
            status=ScanCodeProject.Status.SUCCESS,
            input_file=ContentFile("Data", name="data.json"),
        )

        response = self.client.get(url)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual(1, self.product1.scancodeprojects.count())
        self.assertEqual(1, len(response.data))
        entry = response.data[0]
        self.assertEqual(ScanCodeProject.ProjectType.LOAD_SBOMS, entry["type"])
        self.assertEqual("data.json", entry["input_filename"])
        self.assertEqual(ScanCodeProject.Status.SUCCESS, entry["status"])
        self.assertEqual([], entry["import_log"])
        self.assertEqual({}, entry["results"])

    @mock.patch("dejacode_toolkit.scancodeio.ScanCodeIO.fetch_scan_data")
    def test_api_product_endpoint_imports_action_synchronize_scancodeio_status(
        self, mock_fetch_scan_data
    ):
        url = reverse("api_v2:product-imports", args=[self.product1.uuid])
        self.client.login(username=self.super_user.username, password="secret")
        ScanCodeProject.objects.create(
            product=self.product1,
            dataspace=self.product1.dataspace,
            type=ScanCodeProject.ProjectType.LOAD_SBOMS,
            status=ScanCodeProject.Status.SUBMITTED,
        )

        mock_fetch_scan_data.return_value = {"runs": [{"status": "stopped"}]}
        response = self.client.get(url)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual(ScanCodeProject.Status.FAILURE, response.data[0]["status"])

    @mock.patch("dejacode_toolkit.scancodeio.ScanCodeIO.fetch_scans_by_download_url")
    @mock.patch("dejacode_toolkit.scancodeio.ScanCodeIO.is_available")
    def test_api_product_endpoint_scans_action(self, mock_is_available, mock_fetch_scans):
        url = reverse("api_v2:product-scans", args=[self.product1.uuid])

        self.client.login(username=self.base_user.username, password="secret")
        response = self.client.get(url)
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

        self.client.login(username=self.super_user.username, password="secret")
        mock_is_available.return_value = False
        response = self.client.get(url)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        expected = "The ScanCode.io service is not available"
        self.assertEqual(expected, str(response.data["detail"]))

        mock_is_available.return_value = True
        mock_fetch_scans.return_value = {}
        response = self.client.get(url)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        expected = {"status_counts": {}, "packages": []}
        self.assertEqual(expected, response.data)

        scanned_package = make_package(
            self.dataspace,
            package_url="pkg:pypi/django@5.2.1",
            download_url="https://url.com/django-5.2.1.tar.gz",
        )
        unscanned_package = make_package(
            self.dataspace,
            package_url="pkg:pypi/requests@2.32.0",
            download_url="https://url.com/requests-2.32.0.tar.gz",
        )
        not_scannable_package = make_package(self.dataspace, package_url="pkg:pypi/idna@3.10")
        for package in [scanned_package, unscanned_package, not_scannable_package]:
            make_product_package(self.product1, package=package)

        running_scan_run = {
            "status": "running",
            "task_start_date": "2026-10-07T14:02:11Z",
            "task_end_date": None,
            "execution_time": None,
        }
        mock_fetch_scans.return_value = {
            scanned_package.download_url: {"runs": [running_scan_run]},
        }
        response = self.client.get(url)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertCountEqual(
            [scanned_package.download_url, unscanned_package.download_url],
            mock_fetch_scans.call_args.args[0],
        )
        expected = {"running": 1, "no_scan": 1, "not_scannable": 1}
        self.assertEqual(expected, response.data["status_counts"])

        package_scans = {entry["uuid"]: entry for entry in response.data["packages"]}
        scan_results_path = reverse("api_v2:package-scan-results", args=[scanned_package.uuid])
        expected = {
            "uuid": str(scanned_package.uuid),
            "api_url": "http://testserver"
            + reverse("api_v2:package-detail", args=[scanned_package.uuid]),
            "purl": "pkg:pypi/django@5.2.1",
            "download_url": "https://url.com/django-5.2.1.tar.gz",
            "scan_status": "running",
            "scan_start_date": "2026-10-07T14:02:11Z",
            "scan_end_date": None,
            "scan_execution_time": None,
            "scan_results_url": f"http://testserver{scan_results_path}",
        }
        self.assertEqual(expected, package_scans[str(scanned_package.uuid)])

        expected = {
            "uuid": str(unscanned_package.uuid),
            "api_url": "http://testserver"
            + reverse("api_v2:package-detail", args=[unscanned_package.uuid]),
            "purl": "pkg:pypi/requests@2.32.0",
            "download_url": "https://url.com/requests-2.32.0.tar.gz",
            "scan_status": "no_scan",
            "scan_start_date": None,
            "scan_end_date": None,
            "scan_execution_time": None,
            "scan_results_url": None,
        }
        self.assertEqual(expected, package_scans[str(unscanned_package.uuid)])

        not_scannable_entry = package_scans[str(not_scannable_package.uuid)]
        self.assertEqual("not_scannable", not_scannable_entry["scan_status"])
        self.assertEqual("", not_scannable_entry["download_url"])
        self.assertIsNone(not_scannable_entry["scan_results_url"])

        success_scan_run = {
            "status": "success",
            "task_start_date": "2026-10-07T14:02:11Z",
            "task_end_date": "2026-10-07T14:05:48Z",
            "execution_time": 217,
        }
        mock_fetch_scans.return_value = {
            scanned_package.download_url: {"runs": [success_scan_run]},
        }
        response = self.client.get(url, {"summary_only": "true"})
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        expected = {"status_counts": {"success": 1, "no_scan": 1, "not_scannable": 1}}
        self.assertEqual(expected, response.data)

        response = self.client.get(url, {"summary_only": "invalid"})
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertEqual(["Must be a valid boolean."], response.data["summary_only"])

    def test_api_product_endpoint_load_sboms_action(self):
        url = reverse("api_v2:product-load-sboms", args=[self.product1.uuid])

        self.client.login(username=self.base_user.username, password="secret")
        response = self.client.get(url)
        self.assertEqual(status.HTTP_405_METHOD_NOT_ALLOWED, response.status_code)
        response = self.client.post(url, data={})
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

        # Required permissions: the object view permission alone is not enough
        add_perm(self.base_user, "add_product")
        assign_perm("view_product", self.base_user, self.product1)
        response = self.client.post(url, data={})
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)
        assign_perm("change_product", self.base_user, self.product1)

        response = self.client.post(url, data={})
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        expected = {"input_file": ["This field is required."]}
        self.assertEqual(expected, response.data)

        data = {
            "input_file": ContentFile("{}", name="sbom.json"),
            "infer_download_urls": True,
            "update_existing_packages": False,
            "scan_all_packages": False,
        }
        response = self.client.post(url, data)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        expected = {"status": "SBOM file submitted to ScanCode.io for inspection."}
        self.assertEqual(expected, response.data)
        self.assertEqual(1, ScanCodeProject.objects.count())

        data["input_file"] = ContentFile("{}", name="sbom.json")
        data["improve_packages_from_purldb"] = True
        response = self.client.post(url, data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        expected = {"improve_packages_from_purldb": ["PurlDB is not available in your Dataspace."]}
        self.assertEqual(expected, response.data)

        self.dataspace.enable_purldb_access = True
        self.dataspace.save()
        data["input_file"] = ContentFile("{}", name="sbom.json")
        with mock.patch("dejacode_toolkit.purldb.PurlDB.is_configured", return_value=True):
            response = self.client.post(url, data)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        project = ScanCodeProject.objects.latest("id")
        self.assertTrue(project.import_options["improve_packages_from_purldb"])

    def test_api_product_endpoint_import_manifests_action(self):
        url = reverse("api_v2:product-import-manifests", args=[self.product1.uuid])

        self.client.login(username=self.base_user.username, password="secret")
        response = self.client.get(url)
        self.assertEqual(status.HTTP_405_METHOD_NOT_ALLOWED, response.status_code)
        response = self.client.post(url, data={})
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

        # Required permissions: the object view permission alone is not enough
        add_perm(self.base_user, "add_product")
        assign_perm("view_product", self.base_user, self.product1)
        response = self.client.post(url, data={})
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)
        assign_perm("change_product", self.base_user, self.product1)

        response = self.client.post(url, data={})
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        expected = {"input_file": ["This field is required."]}
        self.assertEqual(expected, response.data)

        data = {
            "input_file": ContentFile("Content", name="requirements.txt"),
            "infer_download_urls": True,
            "update_existing_packages": False,
            "scan_all_packages": False,
        }
        response = self.client.post(url, data)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        expected = {"status": "Manifest file submitted to ScanCode.io for inspection."}
        self.assertEqual(expected, response.data)
        self.assertEqual(1, ScanCodeProject.objects.count())

    def test_api_product_endpoint_clone_action(self):
        url = reverse("api_v2:product-clone", args=[self.product1.uuid])
        product_package = make_product_package(self.product1)
        make_product_triage_ruleset(self.product1)
        vulnerability = make_vulnerability(
            self.product1.dataspace, affecting=[product_package.package]
        )
        source_analysis = make_vulnerability_analysis(product_package, vulnerability)
        deployed_from = CodebaseResource.objects.create(
            product=self.product1, path="/src/", dataspace=self.product1.dataspace
        )
        deployed_to = CodebaseResource.objects.create(
            product=self.product1,
            path="/deploy/",
            is_deployment_path=True,
            dataspace=self.product1.dataspace,
        )
        source_usage = CodebaseResourceUsage.objects.create(
            dataspace=self.product1.dataspace,
            deployed_from=deployed_from,
            deployed_to=deployed_to,
        )

        self.client.login(username=self.base_user.username, password="secret")
        response = self.client.get(url)
        self.assertEqual(status.HTTP_405_METHOD_NOT_ALLOWED, response.status_code)
        response = self.client.post(url, data={})
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

        # The global `add_product` permission alone is not enough: object-level
        # `change_product` on the source Product is also required.
        add_perm(self.base_user, "add_product")
        assign_perm("view_product", self.base_user, self.product1)
        response = self.client.post(url, data={"name": self.product1.name, "version": "2.0"})
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

        assign_perm("change_product", self.base_user, self.product1)

        response = self.client.post(url, data={})
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        expected = {"name": ["This field is required."]}
        self.assertEqual(expected, response.data)

        # The copy_* flags default to true when omitted from the payload
        data = {"name": self.product1.name, "version": "2.0"}
        response = self.client.post(url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)

        cloned_product = Product.objects.get_queryset(self.base_user).get(version="2.0")
        self.assertEqual(str(cloned_product.uuid), response.data["uuid"])
        self.assertEqual(1, cloned_product.productpackages.count())
        self.assertEqual(1, cloned_product.product_triage_rulesets.count())
        cloned_analysis = cloned_product.vulnerability_analyses.get()
        self.assertEqual(cloned_product.productpackages.get(), cloned_analysis.product_package)
        self.assertEqual(source_analysis.state, cloned_analysis.state)
        self.assertEqual(source_analysis.justification, cloned_analysis.justification)
        self.assertEqual(source_analysis.responses, cloned_analysis.responses)
        self.assertEqual(source_analysis.detail, cloned_analysis.detail)
        cloned_usage = CodebaseResourceUsage.objects.get(deployed_from__product=cloned_product)
        self.assertNotEqual(source_usage.deployed_from_id, cloned_usage.deployed_from_id)
        self.assertNotEqual(source_usage.deployed_to_id, cloned_usage.deployed_to_id)

        # Submitting the same name/version again is rejected
        response = self.client.post(url, data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

        # Explicitly opting out of a copy flag is honored
        data = {
            "name": self.product1.name,
            "version": "3.0",
            "copy_inventory": False,
            "copy_codebase_resources": False,
            "copy_triage_rulesets": False,
        }
        response = self.client.post(url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        empty_clone = Product.objects.get_queryset(self.base_user).get(version="3.0")
        self.assertEqual(0, empty_clone.productpackages.count())
        self.assertEqual(0, empty_clone.product_triage_rulesets.count())
        self.assertEqual(0, empty_clone.vulnerability_analyses.count())
        self.assertEqual(0, empty_clone.codebaseresources.count())
        self.assertEqual(
            0, CodebaseResourceUsage.objects.filter(deployed_from__product=empty_clone).count()
        )

    def test_api_product_endpoint_import_from_scan_action(self):
        url = reverse("api_v2:product-import-from-scan", args=[self.product1.uuid])

        self.client.login(username=self.base_user.username, password="secret")
        response = self.client.get(url)
        self.assertEqual(status.HTTP_405_METHOD_NOT_ALLOWED, response.status_code)
        response = self.client.post(url, data={})
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

        # Required permissions: the object view permission alone is not enough
        add_perm(self.base_user, "add_product")
        assign_perm("view_product", self.base_user, self.product1)
        response = self.client.post(url, data={})
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)
        assign_perm("change_product", self.base_user, self.product1)

        response = self.client.post(url, data={})
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        expected = {"upload_file": ["This field is required."]}
        self.assertEqual(expected, response.data)

        data = {
            "upload_file": ContentFile("Content", name="scan_results.json"),
            "create_codebase_resources": False,
            "stop_on_error": False,
        }
        response = self.client.post(url, data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        expected = ["Invalid JSON file: Expecting value: line 1 column 1 (char 0)"]
        self.assertEqual(expected, response.data)

        scan_input_location = self.testfiles_path / "import_from_scan.json"
        with scan_input_location.open() as upload_file:
            data = {
                "upload_file": upload_file,
                "create_codebase_resources": True,
                "stop_on_error": False,
            }
            response = self.client.post(url, data)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        expected = {
            "status": "Imported from Scan: 1 Packages, 1 Product Packages, 3 Codebase Resources"
        }
        self.assertEqual(1, self.product1.productpackages.count())
        self.assertEqual(1, self.product1.packages.count())
        self.assertEqual(3, self.product1.codebaseresources.count())

    @mock.patch("product_portfolio.forms.PullProjectDataForm.get_project_data")
    def test_api_product_endpoint_pull_scancodeio_project_data_action(self, mock_get_project_data):
        url = reverse("api_v2:product-pull-scancodeio-project-data", args=[self.product1.uuid])

        self.client.login(username=self.base_user.username, password="secret")
        response = self.client.get(url)
        self.assertEqual(status.HTTP_405_METHOD_NOT_ALLOWED, response.status_code)
        response = self.client.post(url, data={})
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

        # Required permissions: the object view permission alone is not enough
        add_perm(self.base_user, "add_product")
        assign_perm("view_product", self.base_user, self.product1)
        response = self.client.post(url, data={})
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)
        assign_perm("change_product", self.base_user, self.product1)

        response = self.client.post(url, data={})
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        expected = {"project_name_or_uuid": ["This field is required."]}
        self.assertEqual(expected, response.data)

        mock_get_project_data.return_value = None
        data = {
            "project_name_or_uuid": "project_name",
            "update_existing_packages": False,
        }
        response = self.client.post(url, data)
        expected = ['Project "project_name" not found on ScanCode.io.']
        self.assertEqual(expected, response.data)

        mock_get_project_data.return_value = {"uuid": uuid.uuid4()}
        response = self.client.post(url, data)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        expected = {"status": "Packages import from ScanCode.io in progress..."}
        self.assertEqual(expected, response.data)
        self.assertEqual(1, ScanCodeProject.objects.count())

    def test_api_product_endpoint_aboutcode_files_action(self):
        url = reverse("api_v2:product-aboutcode-files", args=[self.product1.uuid])

        self.client.login(username=self.base_user.username, password="secret")
        response = self.client.get(url)
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

        # Required permissions
        add_perm(self.base_user, "add_product")
        assign_perm("view_product", self.base_user, self.product1)

        response = self.client.get(url)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        expected = 'attachment; filename="p1_about.zip"'
        self.assertEqual(expected, response["Content-Disposition"])
        self.assertEqual("application/zip", response["Content-Type"])

    def test_api_product_endpoint_spdx_document_action(self):
        url = reverse("api_v2:product-spdx-document", args=[self.product1.uuid])

        self.client.login(username=self.base_user.username, password="secret")
        response = self.client.get(url)
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

        # Required permissions
        add_perm(self.base_user, "add_product")
        assign_perm("view_product", self.base_user, self.product1)

        response = self.client.get(url)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        expected = 'attachment; filename="dejacode_nexb_product_p1.spdx.json"'
        self.assertEqual(expected, response["Content-Disposition"])
        self.assertEqual("application/json", response["Content-Type"])

    def test_api_product_endpoint_cyclonedx_sbom_action(self):
        url = reverse("api_v2:product-cyclonedx-sbom", args=[self.product1.uuid])

        self.client.login(username=self.base_user.username, password="secret")
        response = self.client.get(url)
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

        # Required permissions
        add_perm(self.base_user, "add_product")
        assign_perm("view_product", self.base_user, self.product1)

        response = self.client.get(url)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        expected = 'attachment; filename="dejacode_nexb_p1.cdx.json"'
        self.assertEqual(expected, response["Content-Disposition"])
        self.assertEqual("application/json", response["Content-Type"])
        self.assertIn('"specVersion": "1.7"', str(response.getvalue()))

        # Old spec version
        response = self.client.get(url, data={"spec_version": "1.6"})
        self.assertIn('"specVersion": "1.6"', str(response.getvalue()))

        response = self.client.get(url, data={"spec_version": "10.10"})
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertEqual("Spec version 10.10 not supported", response.data)

    def test_api_product_endpoint_manage_permissions_excludes_other_dataspace_users(self):
        team = Group.objects.create(name="shared-team")
        local_user = create_user("local_user", self.dataspace)
        local_user.groups.add(team)
        other_dataspace = Dataspace.objects.create(name="Other Dataspace")
        other_user = create_user("other_user", other_dataspace)
        other_user.groups.add(team)
        assign_perm("view_product", team, self.product1)

        self.client.login(username=self.super_user.username, password="secret")
        url = reverse("api_v2:product-manage-permissions", args=[self.product1.uuid])
        response = self.client.get(url)

        self.assertEqual(status.HTTP_200_OK, response.status_code)
        usernames = [user["username"] for user in response.data["users"]]
        self.assertIn(local_user.username, usernames)
        self.assertNotIn(other_user.username, usernames)
        self.assertEqual([team.name], [group["name"] for group in response.data["groups"]])

    def test_api_product_endpoint_manage_permissions_action(self):
        from django.contrib.auth.models import Group

        url = reverse("api_v2:product-manage-permissions", args=[self.product1.uuid])

        # Unauthenticated access is rejected with 403
        self.client.logout()
        response = self.client.get(url)
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

        # User without view_product gets 404 (object not in secured queryset)
        self.client.login(username=self.base_user.username, password="secret")
        response = self.client.get(url)
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

        # User with view_product but not owner gets 403
        assign_perm("view_product", self.base_user, self.product1)
        response = self.client.get(url)
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

        # Superuser GET: response has "users" and "groups" keys
        self.client.login(username=self.super_user.username, password="secret")
        response = self.client.get(url)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertIn("users", response.data)
        self.assertIn("groups", response.data)
        # base_user has view_product at this point
        self.assertEqual(1, len(response.data["users"]))
        self.assertEqual(self.base_user.username, response.data["users"][0]["username"])
        self.assertEqual(self.dataspace.name, response.data["users"][0]["dataspace"])
        self.assertIn("view_product", response.data["users"][0]["object_permissions"])
        self.assertEqual([], response.data["groups"])

        # Superuser can POST to assign multiple permissions to a user at once
        data = {
            "user": self.admin_user.username,
            "permissions": ["view_product", "change_product"],
        }
        response = self.client.post(url, data, format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual({"status": "permissions assigned"}, response.data)
        self.assertIn("view_product", get_perms(self.admin_user, self.product1))
        self.assertIn("change_product", get_perms(self.admin_user, self.product1))

        # Superuser can DELETE to remove user permissions
        data = {"user": self.admin_user.username, "permissions": ["view_product", "change_product"]}
        response = self.client.delete(url, data, content_type="application/json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual({"status": "permissions removed"}, response.data)
        self.assertNotIn("view_product", get_perms(self.admin_user, self.product1))
        self.assertNotIn("change_product", get_perms(self.admin_user, self.product1))

        # Superuser can POST to assign permissions to a group
        team = Group.objects.create(name="backend-team")
        data = {"group": team.name, "permissions": ["view_product", "change_product"]}
        response = self.client.post(url, data, format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual({"status": "permissions assigned"}, response.data)
        self.assertIn("view_product", get_perms(team, self.product1))
        self.assertIn("change_product", get_perms(team, self.product1))

        # GET lists the group with its permissions
        response = self.client.get(url)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual(1, len(response.data["groups"]))
        self.assertEqual(team.name, response.data["groups"][0]["name"])
        self.assertIn("view_product", response.data["groups"][0]["object_permissions"])

        # Superuser can DELETE to remove group permissions
        data = {"group": team.name, "permissions": ["view_product", "change_product"]}
        response = self.client.delete(url, data, content_type="application/json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertNotIn("view_product", get_perms(team, self.product1))

        # Product creator (created_by) can GET, POST, and DELETE
        self.product1.created_by = self.admin_user
        self.product1.save()
        assign_perm("view_product", self.admin_user, self.product1)
        self.client.login(username=self.admin_user.username, password="secret")

        response = self.client.get(url)
        self.assertEqual(status.HTTP_200_OK, response.status_code)

        data = {"user": self.base_user.username, "permissions": ["change_product"]}
        response = self.client.post(url, data, format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertIn("change_product", get_perms(self.base_user, self.product1))

        response = self.client.delete(url, data, content_type="application/json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertNotIn("change_product", get_perms(self.base_user, self.product1))

        # Invalid permission codename on POST returns 400
        self.client.login(username=self.super_user.username, password="secret")
        data = {"user": self.base_user.username, "permissions": ["nonexistent_perm"]}
        response = self.client.post(url, data, format="json")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("errors", response.data)
        # DELETE with unknown codename is a no-op (guardian remove_perm is idempotent)
        response = self.client.delete(url, data, content_type="application/json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)

        # Neither user nor group returns 400
        response = self.client.post(url, {"permissions": ["view_product"]}, format="json")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("errors", response.data)

        # Both user and group returns 400
        data = {
            "user": self.base_user.username,
            "group": team.name,
            "permissions": ["view_product"],
        }
        response = self.client.post(url, data, format="json")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("errors", response.data)

        # Empty permissions list returns 400
        data = {"user": self.base_user.username, "permissions": []}
        response = self.client.post(url, data, format="json")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("errors", response.data)

        # User from another dataspace is rejected (dataspace scoping)
        other_dataspace_user = create_user("other_ds_user", self.alternate_dataspace)
        data = {"user": other_dataspace_user.username, "permissions": ["view_product"]}
        response = self.client.post(url, data, format="json")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("errors", response.data)

    def test_api_product_endpoint_policy_violations_action(self):
        url = reverse("api_v2:product-policy-violations", args=[self.product1.uuid])

        self.client.login(username=self.base_user.username, password="secret")
        response = self.client.get(url)
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

        add_perm(self.base_user, "add_product")
        assign_perm("view_product", self.base_user, self.product1)

        response = self.client.get(url)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual([], response.data)

        violation = ProductPolicyViolation.objects.create(
            product=self.product1,
            dataspace=self.dataspace,
            rule_type="usage_policy_error",
            violation_count=5,
        )

        response = self.client.get(url)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual(1, len(response.data))
        entry = response.data[0]
        self.assertEqual("usage_policy_error", entry["rule_type"])
        self.assertEqual(5, entry["violation_count"])
        self.assertFalse(entry["resolved"])
        self.assertIsNone(entry["resolved_date"])
        self.assertIn("rule_label", entry)
        self.assertIn("rule_description", entry)
        self.assertIn("rule_severity", entry)
        self.assertIn("detected_date", entry)

        violation.resolved = True
        violation.save()

        response = self.client.get(url)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual([], response.data)

    def test_api_product_endpoint_triage_records_action(self):
        url = reverse("api_v2:product-triage-records", args=[self.product1.uuid])

        self.client.login(username=self.base_user.username, password="secret")
        response = self.client.get(url)
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

        add_perm(self.base_user, "add_product")
        assign_perm("view_product", self.base_user, self.product1)

        response = self.client.get(url)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual([], response.data)

        package = make_package(self.dataspace)
        make_product_package(self.product1, package=package)
        vulnerability = make_vulnerability(self.dataspace, affecting=package, risk_score=9.0)
        ruleset = make_triage_ruleset(
            self.dataspace,
            recommended_action=TriageAction.UPGRADE,
            rules_config={"risk_score": {"is_active": True, "min_risk_score": 8.0}},
        )
        make_product_triage_ruleset(self.product1, ruleset=ruleset)
        evaluate_ruleset(ruleset, self.product1)

        response = self.client.get(url)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual(1, len(response.data))
        entry = response.data[0]
        self.assertEqual(vulnerability.advisory_id, entry["advisory_id"])
        self.assertEqual(ruleset.name, entry["ruleset"])
        self.assertEqual(TriageAction.UPGRADE, entry["recommended_action"])
        self.assertEqual(["risk_score"], entry["matched_rules"])
        self.assertIsNone(entry["request"])
        self.assertIn("detected_date", entry)
        self.assertIn("last_checked", entry)

    def test_api_product_endpoint_manage_triage_rulesets_get(self):
        url = reverse("api_v2:product-manage-triage-rulesets", args=[self.product1.uuid])
        self.client.login(username=self.base_user.username, password="secret")
        response = self.client.get(url)
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

        add_perm(self.base_user, "add_product")
        assign_perm("view_product", self.base_user, self.product1)

        assigned_ruleset = make_triage_ruleset(self.dataspace, name="Assigned Ruleset")
        make_product_triage_ruleset(self.product1, ruleset=assigned_ruleset)
        unassigned_ruleset = make_triage_ruleset(self.dataspace, name="Unassigned Ruleset")
        make_triage_ruleset(self.dataspace, name="Disabled Ruleset", enabled=False)

        response = self.client.get(url)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual(2, len(response.data))
        entries_by_name = {entry["name"]: entry for entry in response.data}
        self.assertTrue(entries_by_name[assigned_ruleset.name]["assigned"])
        self.assertFalse(entries_by_name[unassigned_ruleset.name]["assigned"])
        self.assertNotIn("Disabled Ruleset", entries_by_name)

    def test_api_product_endpoint_manage_triage_rulesets_post_requires_change(self):
        url = reverse("api_v2:product-manage-triage-rulesets", args=[self.product1.uuid])
        self.client.login(username=self.base_user.username, password="secret")
        add_perm(self.base_user, "add_product")
        assign_perm("view_product", self.base_user, self.product1)
        ruleset = make_triage_ruleset(self.dataspace)

        self.assertEqual(status.HTTP_200_OK, self.client.get(url).status_code)
        data = {"ruleset": str(ruleset.uuid), "assigned": True}
        response = self.client.post(url, data=data, content_type="application/json")
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)
        self.assertFalse(ProductTriageRuleset.objects.filter(product=self.product1).exists())

    def test_api_product_endpoint_manage_triage_rulesets_post_assigns(self):
        url = reverse("api_v2:product-manage-triage-rulesets", args=[self.product1.uuid])
        self.client.login(username=self.base_user.username, password="secret")
        add_perm(self.base_user, "add_product")
        assign_perm("view_product", self.base_user, self.product1)
        assign_perm("change_product", self.base_user, self.product1)

        package = make_package(self.dataspace)
        make_product_package(self.product1, package=package)
        vulnerability = make_vulnerability(self.dataspace, affecting=package, risk_score=9.0)
        ruleset = make_triage_ruleset(
            self.dataspace,
            recommended_action=TriageAction.UPGRADE,
            rules_config={"risk_score": {"is_active": True, "min_risk_score": 8.0}},
        )

        data = {"ruleset": str(ruleset.uuid), "assigned": True}
        response = self.client.post(url, data=data, content_type="application/json")

        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertTrue(
            ProductTriageRuleset.objects.filter(product=self.product1, ruleset=ruleset).exists()
        )
        triage_record = self.product1.triage_records.get()
        self.assertEqual(vulnerability, triage_record.vulnerability)

    def test_api_product_endpoint_manage_triage_rulesets_post_unassigns(self):
        url = reverse("api_v2:product-manage-triage-rulesets", args=[self.product1.uuid])
        self.client.login(username=self.base_user.username, password="secret")
        add_perm(self.base_user, "add_product")
        assign_perm("view_product", self.base_user, self.product1)
        assign_perm("change_product", self.base_user, self.product1)

        ruleset = make_triage_ruleset(self.dataspace)
        make_product_triage_ruleset(self.product1, ruleset=ruleset)

        data = {"ruleset": str(ruleset.uuid), "assigned": False}
        response = self.client.post(url, data=data, content_type="application/json")

        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertFalse(
            ProductTriageRuleset.objects.filter(product=self.product1, ruleset=ruleset).exists()
        )

    def test_api_product_endpoint_manage_triage_rulesets_post_unassigns_form_encoded(self):
        # Regression: a form-encoded "false" string must not be treated as truthy.
        url = reverse("api_v2:product-manage-triage-rulesets", args=[self.product1.uuid])
        self.client.login(username=self.base_user.username, password="secret")
        add_perm(self.base_user, "add_product")
        assign_perm("view_product", self.base_user, self.product1)
        assign_perm("change_product", self.base_user, self.product1)

        ruleset = make_triage_ruleset(self.dataspace)
        make_product_triage_ruleset(self.product1, ruleset=ruleset)

        data = {"ruleset": str(ruleset.uuid), "assigned": "false"}
        response = self.client.post(url, data=data)

        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertFalse(
            ProductTriageRuleset.objects.filter(product=self.product1, ruleset=ruleset).exists()
        )

    def test_api_product_endpoint_manage_triage_rulesets_post_requires_both_fields(self):
        url = reverse("api_v2:product-manage-triage-rulesets", args=[self.product1.uuid])
        self.client.login(username=self.base_user.username, password="secret")
        add_perm(self.base_user, "add_product")
        assign_perm("view_product", self.base_user, self.product1)
        assign_perm("change_product", self.base_user, self.product1)

        response = self.client.post(url, data={}, content_type="application/json")

        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

    def test_api_product_endpoint_manage_triage_rulesets_post_rejects_non_dict_body(self):
        url = reverse("api_v2:product-manage-triage-rulesets", args=[self.product1.uuid])
        self.client.login(username=self.base_user.username, password="secret")
        add_perm(self.base_user, "add_product")
        assign_perm("view_product", self.base_user, self.product1)
        assign_perm("change_product", self.base_user, self.product1)

        response = self.client.post(url, data=[], content_type="application/json")

        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

    def test_api_product_endpoint_manage_triage_rulesets_post_rejects_disabled_ruleset(self):
        url = reverse("api_v2:product-manage-triage-rulesets", args=[self.product1.uuid])
        self.client.login(username=self.base_user.username, password="secret")
        add_perm(self.base_user, "add_product")
        assign_perm("view_product", self.base_user, self.product1)
        assign_perm("change_product", self.base_user, self.product1)

        ruleset = make_triage_ruleset(self.dataspace, enabled=False)
        data = {"ruleset": str(ruleset.uuid), "assigned": True}
        response = self.client.post(url, data=data, content_type="application/json")

        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)


class ProductRelatedAPITestCase(TestCase):
    def setUp(self):
        self.dataspace = Dataspace.objects.create(name="nexB")
        self.alternate_dataspace = Dataspace.objects.create(name="Alternate")

        self.base_user = create_user("base_user", self.dataspace)
        self.admin_user = create_admin("admin_user", self.dataspace)
        self.super_user = create_superuser("super_user", self.dataspace)

        self.product_list_url = reverse("api_v2:product-list")
        self.productcomponent_list_url = reverse("api_v2:productcomponent-list")
        self.productpackage_list_url = reverse("api_v2:productpackage-list")

        self.product1 = Product.objects.create(
            name="Starship Widget Framework", dataspace=self.dataspace
        )
        self.product1_detail_url = reverse("api_v2:product-detail", args=[self.product1.uuid])

        self.product2 = Product.objects.create(name="p2", dataspace=self.dataspace)
        self.product2_detail_url = reverse("api_v2:product-detail", args=[self.product2.uuid])

        self.component1 = Component.objects.create(
            name="c1", version="1.0", dataspace=self.dataspace
        )
        self.component1_detail_url = reverse("api_v2:component-detail", args=[self.component1.uuid])
        self.component2 = Component.objects.create(
            name="c2", version="2.0", dataspace=self.dataspace
        )
        self.component2_detail_url = reverse("api_v2:component-detail", args=[self.component2.uuid])

        self.pc_status1 = ProductRelationStatus.objects.create(
            label="S1", text="Status1", dataspace=self.dataspace
        )

        self.pc1_valid = ProductComponent.objects.create(
            product=self.product1, component=self.component1, dataspace=self.dataspace
        )
        self.pc1_valid_detail_url = reverse(
            "api_v2:productcomponent-detail", args=[self.pc1_valid.uuid]
        )

        self.pc_custom = ProductComponent.objects.create(
            product=self.product1, name="CustomComponent", dataspace=self.dataspace
        )
        self.pc_custom_detail_url = reverse(
            "api_v2:productcomponent-detail", args=[self.pc_custom.uuid]
        )

        self.pc2_valid = ProductComponent.objects.create(
            product=self.product2, component=self.component1, dataspace=self.dataspace
        )
        self.pc2_valid_detail_url = reverse(
            "api_v2:productcomponent-detail", args=[self.pc2_valid.uuid]
        )

        self.package1 = Package.objects.create(filename="package1", dataspace=self.dataspace)
        self.package1_detail_url = reverse("api_v2:package-detail", args=[self.package1.uuid])

        self.pp1 = ProductPackage.objects.create(
            product=self.product1, package=self.package1, dataspace=self.dataspace
        )
        self.pp1_detail_url = reverse("api_v2:productpackage-detail", args=[self.pp1.uuid])

        self.owner = Owner.objects.create(name="Owner1", dataspace=self.dataspace)
        self.license1 = License.objects.create(
            key="license1",
            name="License1",
            short_name="L1",
            owner=self.owner,
            dataspace=self.dataspace,
        )
        self.license2 = License.objects.create(
            key="license2",
            name="License2",
            short_name="L2",
            owner=self.owner,
            dataspace=self.dataspace,
        )

        self.codebase_resource_list_url = reverse("api_v2:codebaseresource-list")
        self.codebase_resource1 = CodebaseResource.objects.create(
            path="/path1/", product=self.product1, dataspace=self.dataspace
        )
        self.codebase_resource2 = CodebaseResource.objects.create(
            path="/path2/", product=self.product1, dataspace=self.dataspace
        )
        self.codebase_resource1_detail_url = reverse(
            "api_v2:codebaseresource-detail", args=[self.codebase_resource1.uuid]
        )
        self.codebase_resource2_detail_url = reverse(
            "api_v2:codebaseresource-detail", args=[self.codebase_resource2.uuid]
        )

    def test_api_productcomponent_list_endpoint_results(self):
        self.client.login(username="super_user", password="secret")
        # with self.assertNumQueries():
        response = self.client.get(self.productcomponent_list_url)

        self.assertEqual(3, response.data["count"])
        self.assertContains(response, self.pc1_valid_detail_url)
        self.assertContains(response, self.pc_custom_detail_url)

    def test_api_secured_productcomponent_list_endpoint_results(self):
        self.client.login(username="base_user", password="secret")
        response = self.client.get(self.productcomponent_list_url)
        self.assertEqual(0, response.data["count"])
        self.assertNotContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)

        assign_perm("view_product", self.base_user, self.product1)
        response = self.client.get(self.productcomponent_list_url)
        self.assertEqual(2, response.data["count"])
        self.assertContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)

        self.client.login(username="admin_user", password="secret")
        response = self.client.get(self.productcomponent_list_url)
        self.assertEqual(0, response.data["count"])
        self.assertNotContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)

        assign_perm("view_product", self.admin_user, self.product1)
        response = self.client.get(self.productcomponent_list_url)
        self.assertEqual(2, response.data["count"])
        self.assertContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)

    def test_api_productcomponent_list_endpoint_filters(self):
        self.client.login(username="super_user", password="secret")
        self.assertEqual(3, ProductComponent.objects.count())

        data = {"product": "{}:{}".format(self.product2.name, self.product2.version)}
        response = self.client.get(self.productcomponent_list_url, data)
        self.assertEqual(1, response.data["count"])
        self.assertContains(response, self.product2_detail_url)
        self.assertNotContains(response, self.product1_detail_url)

        p1_c2 = ProductComponent.objects.create(
            product=self.product1, component=self.component2, dataspace=self.dataspace
        )
        data = {"component": "{}:{}".format(self.component2.name, self.component2.version)}
        response = self.client.get(self.productcomponent_list_url, data)
        self.assertEqual(1, response.data["count"])
        self.assertContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)

        # Syntax error in name:version value, filters ignored
        data = {"product": "wrongvalue"}
        response = self.client.get(self.productcomponent_list_url, data)
        self.assertEqual(4, response.data["count"])

        # Empty value, filters ignored
        data = {"product": ""}
        response = self.client.get(self.productcomponent_list_url, data)
        self.assertEqual(4, response.data["count"])

        p1_c2.review_status = self.pc_status1
        p1_c2.save()
        data = {"review_status": self.pc_status1.label}
        response = self.client.get(self.productcomponent_list_url, data)
        self.assertEqual(1, response.data["count"])

        data = {"completeness": "catalog"}
        response = self.client.get(self.productcomponent_list_url, data)
        self.assertEqual(3, response.data["count"])
        data = {"completeness": "custom"}
        response = self.client.get(self.productcomponent_list_url, data)
        self.assertEqual(1, response.data["count"])
        data = {"completeness": "wrong_value"}
        response = self.client.get(self.productcomponent_list_url, data)
        expected = {
            "completeness": [
                ErrorDetail(
                    string="Select a valid choice."
                    " wrong_value is not one of the available choices.",
                    code="invalid_choice",
                )
            ]
        }
        self.assertEqual(expected, response.data)

        purpose1 = ProductItemPurpose.objects.create(
            label="Core", text="t", dataspace=self.dataspace
        )
        p1_c2.purpose = purpose1
        p1_c2.save()
        data = {"purpose": purpose1}
        response = self.client.get(self.productcomponent_list_url, data)
        self.assertEqual(1, response.data["count"])

    def test_api_productcomponent_detail_endpoint(self):
        self.client.login(username="super_user", password="secret")

        # with self.assertNumQueries():
        response = self.client.get(self.pc1_valid_detail_url)

        self.assertContains(response, self.product1_detail_url)
        self.assertIn(self.pc1_valid_detail_url, response.data["api_url"])
        self.assertIn(self.product1_detail_url, response.data["product"])
        self.assertIn(self.component1_detail_url, response.data["component"])
        self.assertEqual(str(self.pc1_valid.uuid), response.data["uuid"])

    def test_api_secured_productcomponent_detail_endpoint(self):
        self.client.login(username="base_user", password="secret")
        response = self.client.get(self.pc1_valid_detail_url)
        self.assertEqual(404, response.status_code)

        self.client.login(username="admin_user", password="secret")
        response = self.client.get(self.pc1_valid_detail_url)
        self.assertEqual(404, response.status_code)

        assign_perm("view_product", self.admin_user, self.product1)
        response = self.client.get(self.pc1_valid_detail_url)
        self.assertContains(response, self.product1_detail_url)
        self.assertIn(self.pc1_valid_detail_url, response.data["api_url"])
        self.assertEqual(str(self.pc1_valid.uuid), response.data["uuid"])

    def test_api_productcomponent_endpoint_create_minimal(self):
        self.client.login(username="super_user", password="secret")
        response = self.client.post(self.productcomponent_list_url)
        expected = {
            "product": ["This field is required."],
        }
        self.assertEqual(expected, response.data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

        data = {
            "product": self.product1_detail_url,
        }

        response = self.client.post(self.productcomponent_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        self.assertIn(self.product1_detail_url, response.data["product"])
        self.assertTrue(response.data["is_deployed"])
        self.assertFalse(response.data["is_modified"])

    def test_api_productcomponent_endpoint_create_name_version_support(self):
        self.client.login(username="super_user", password="secret")
        self.assertFalse(self.product1.version)
        self.assertTrue(self.component2.version)

        data = {
            "product": "{}:{}".format(self.product1.name, self.product1.version),
            "component": "{}:{}".format(self.component2.name, self.component2.version),
        }

        response = self.client.post(self.productcomponent_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        self.assertIn(self.product1_detail_url, response.data["product"])
        self.assertIn(self.component2_detail_url, response.data["component"])

    def test_api_productcomponent_endpoint_create_license_expression_from_choice(self):
        self.client.login(username="super_user", password="secret")

        data = {
            "product": self.product1_detail_url,
            "component": self.component2_detail_url,
            "license_expression": "non-existing-license",
        }
        expected = {"license_expression": ["Unknown license key(s): non-existing-license"]}
        response = self.client.post(self.productcomponent_list_url, data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertEqual(expected, response.data)

        self.assertFalse(self.component2.licenses.exists())
        data["license_expression"] = self.license2.key
        response = self.client.post(self.productcomponent_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)

        ProductComponent.objects.latest("id").delete()
        self.component2.license_expression = self.license1.key
        self.component2.save()
        license_choice = LicenseChoice.objects.create(
            from_expression=self.license1.key,
            to_expression=self.license2.key,
            dataspace=self.dataspace,
        )

        data["license_expression"] = self.license1.key
        response = self.client.post(self.productcomponent_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        productcomponent = ProductComponent.objects.latest("id")
        self.assertEqual(1, productcomponent.licenses.count())
        self.assertEqual(self.license1, productcomponent.licenses.get())

        ProductComponent.objects.latest("id").delete()
        license_choice.delete()
        data["license_expression"] = self.license2.key
        expected = {
            "license_expression": [
                "Unknown license key(s): license2<br>Available licenses: license1"
            ]
        }
        response = self.client.post(self.productcomponent_list_url, data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertEqual(expected, response.data)

    def test_api_productcomponent_endpoint_create_permissions(self):
        data = {"product": self.product1_detail_url}

        self.client.login(username=self.base_user.username, password="secret")
        response = self.client.post(self.productcomponent_list_url, data)
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

        self.client.login(username=self.admin_user.username, password="secret")
        response = self.client.post(self.productcomponent_list_url, data)
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

        add_perm(self.admin_user, "add_productcomponent")
        response = self.client.post(self.productcomponent_list_url, data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

        # The object-level view permission on the Product is not enough
        assign_perm("view_product", self.admin_user, self.product1)
        add_perm(self.admin_user, "add_productcomponent")
        response = self.client.post(self.productcomponent_list_url, data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

        assign_perm("change_product", self.admin_user, self.product1)
        response = self.client.post(self.productcomponent_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)

    def test_api_productcomponent_endpoint_create_full(self):
        self.client.login(username="super_user", password="secret")

        self.component2.license_expression = self.license1.key
        self.component2.save()

        purpose = ProductItemPurpose.objects.create(
            label="Core", text="t", dataspace=self.dataspace
        )

        data = {
            "product": self.product2_detail_url,
            "component": self.component2_detail_url,
            "review_status": self.pc_status1.label,
            "license_expression": self.license1.key,
            "purpose": purpose.label,
            "notes": "Notes",
            "is_deployed": False,
            "is_modified": False,
            "extra_attribution_text": "Attrib",
            "feature": "Feature1",
            "package_paths": "Paths",
            "name": "Component",
            "version": "1.0",
            "owner": "Owner",
            "copyright": "Copyright (C)",
            "homepage_url": "http://nexb.com",
            "download_url": "http://nexb.com",
            "primary_language": "Java",
            "reference_notes": "Reference notes",
            "issue_ref": "abc123",
        }

        response = self.client.post(self.productcomponent_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        pc = ProductComponent.objects.latest("id")

        self.assertFalse(History.objects.get_for_object(pc).exists())
        self.assertEqual(self.super_user, pc.created_by)
        self.assertTrue(pc.created_date)

        self.assertIn(self.product2_detail_url, data.pop("product"))
        self.assertIn(self.component2_detail_url, data.pop("component"))
        for field_name, value in data.items():
            self.assertEqual(str(value), str(getattr(pc, field_name)), msg=field_name)

        # No email notifications on ProductComponent.
        self.assertEqual(0, len(mail.outbox))

    def test_api_productcomponent_endpoint_update_put(self):
        self.client.login(username="super_user", password="secret")

        put_data = json.dumps(
            {
                "product": self.product1_detail_url,
                "component": self.component1_detail_url,
                "copyright": "Copyright (C)",
            }
        )
        response = self.client.put(
            self.pc1_valid_detail_url, data=put_data, content_type="application/json"
        )
        self.assertEqual(status.HTTP_200_OK, response.status_code)

        history = History.objects.get_for_object(self.pc1_valid, action_flag=History.CHANGE).latest(
            "id"
        )
        self.assertEqual("Changed copyright.", history.get_change_message())

        # No email notifications on ProductComponent.
        self.assertEqual(0, len(mail.outbox))

        pc1 = ProductComponent.objects.get(pk=self.pc1_valid.pk)
        self.assertEqual("Copyright (C)", pc1.copyright)

    def test_api_productcomponent_endpoint_update_permissions(self):
        put_data = json.dumps(
            {
                "product": self.product1_detail_url,
                "component": self.component1_detail_url,
                "copyright": "Copyright (C)",
            }
        )

        self.client.login(username=self.base_user.username, password="secret")
        response = self.client.put(
            self.pc1_valid_detail_url, data=put_data, content_type="application/json"
        )
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

        self.client.login(username=self.admin_user.username, password="secret")
        response = self.client.put(
            self.pc1_valid_detail_url, data=put_data, content_type="application/json"
        )
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

        add_perm(self.admin_user, "change_productcomponent")
        assign_perm("view_product", self.admin_user, self.product1)
        response = self.client.put(
            self.pc1_valid_detail_url, data=put_data, content_type="application/json"
        )
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

        assign_perm("change_product", self.admin_user, self.product1)
        response = self.client.put(
            self.pc1_valid_detail_url, data=put_data, content_type="application/json"
        )
        self.assertEqual(status.HTTP_200_OK, response.status_code)

        pc1 = ProductComponent.objects.get(pk=self.pc1_valid.pk)
        self.assertEqual("Copyright (C)", pc1.copyright)

    def test_api_productcomponent_endpoint_permission_protected_fields(self):
        data = {
            "product": self.product1_detail_url,
            "review_status": self.pc_status1.label,
        }

        self.client.login(username=self.admin_user.username, password="secret")
        response = self.client.post(self.productcomponent_list_url, data)
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

        assign_perm("view_product", self.admin_user, self.product1)
        assign_perm("change_product", self.admin_user, self.product1)
        add_perm(self.admin_user, "add_productcomponent")
        response = self.client.post(self.productcomponent_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        self.assertIsNone(ProductComponent.objects.latest("id").review_status)

        self.admin_user = add_perm(self.admin_user, "change_review_status_on_productcomponent")
        response = self.client.post(self.productcomponent_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        self.assertEqual(self.pc_status1, ProductComponent.objects.latest("id").review_status)

    def test_api_productrelation_endpoints_tab_permission(self):
        from dje.api_custom import TabPermission  # Prevent circular import

        self.assertEqual((TabPermission,), ProductComponentViewSet.extra_permissions)
        self.assertEqual((TabPermission,), ProductPackageViewSet.extra_permissions)

    def test_api_productpackage_list_endpoint_results(self):
        self.client.login(username="super_user", password="secret")
        response = self.client.get(self.productpackage_list_url)

        self.assertEqual(1, response.data["count"])
        self.assertContains(response, self.pp1_detail_url)

    def test_api_secured_productpackage_list_endpoint_results(self):
        self.client.login(username="base_user", password="secret")
        response = self.client.get(self.productpackage_list_url)
        self.assertEqual(0, response.data["count"])
        self.assertNotContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)

        assign_perm("view_product", self.base_user, self.product1)
        response = self.client.get(self.productpackage_list_url)
        self.assertEqual(1, response.data["count"])
        self.assertContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)

        self.client.login(username="admin_user", password="secret")
        response = self.client.get(self.productpackage_list_url)
        self.assertEqual(0, response.data["count"])
        self.assertNotContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)

        assign_perm("view_product", self.admin_user, self.product1)
        response = self.client.get(self.productpackage_list_url)
        self.assertEqual(1, response.data["count"])
        self.assertContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)

    def test_api_productpackage_detail_endpoint(self):
        self.client.login(username="super_user", password="secret")

        response = self.client.get(self.pp1_detail_url)

        self.assertContains(response, self.product1_detail_url)
        self.assertIn(self.pp1_detail_url, response.data["api_url"])
        self.assertIn(self.product1_detail_url, response.data["product"])
        self.assertIn(self.package1_detail_url, response.data["package"])
        self.assertEqual(str(self.pp1.uuid), response.data["uuid"])

    def test_api_secured_productpackage_detail_endpoint(self):
        self.client.login(username="base_user", password="secret")
        response = self.client.get(self.pp1_detail_url)
        self.assertEqual(404, response.status_code)

        self.client.login(username="admin_user", password="secret")
        response = self.client.get(self.pp1_detail_url)
        self.assertEqual(404, response.status_code)

        assign_perm("view_product", self.admin_user, self.product1)
        response = self.client.get(self.pp1_detail_url)
        self.assertContains(response, self.product1_detail_url)
        self.assertIn(self.pp1_detail_url, response.data["api_url"])
        self.assertEqual(str(self.pp1.uuid), response.data["uuid"])

    def test_api_productpackage_endpoint_create_minimal(self):
        self.pp1.delete()

        self.client.login(username="super_user", password="secret")
        response = self.client.post(self.productpackage_list_url)
        expected = {
            "product": ["This field is required."],
            "package": ["This field is required."],
        }
        self.assertEqual(expected, response.data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

        data = {
            "product": self.product1_detail_url,
            "package": self.package1_detail_url,
        }

        response = self.client.post(self.productpackage_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        self.assertIn(self.product1_detail_url, response.data["product"])
        self.assertTrue(response.data["is_deployed"])
        self.assertFalse(response.data["is_modified"])

    def test_api_productpackage_endpoint_create_permissions(self):
        self.pp1.delete()

        data = {
            "product": self.product1_detail_url,
            "package": self.package1_detail_url,
        }

        self.client.login(username=self.base_user.username, password="secret")
        response = self.client.post(self.productpackage_list_url, data)
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

        self.client.login(username=self.admin_user.username, password="secret")
        response = self.client.post(self.productpackage_list_url, data)
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

        add_perm(self.admin_user, "add_productpackage")
        response = self.client.post(self.productpackage_list_url, data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

        # The object-level view permission on the Product is not enough
        assign_perm("view_product", self.admin_user, self.product1)
        add_perm(self.admin_user, "add_productpackage")
        response = self.client.post(self.productpackage_list_url, data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

        assign_perm("change_product", self.admin_user, self.product1)
        response = self.client.post(self.productpackage_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)

    def test_api_productpackage_endpoint_vulnerabilities_features(self):
        self.client.login(username="super_user", password="secret")
        vulnerability1 = make_vulnerability(self.dataspace, affecting=self.package1)
        vulnerability2 = make_vulnerability(self.dataspace)
        analysis1 = make_vulnerability_analysis(self.pp1, vulnerability1)

        response = self.client.get(self.pp1_detail_url)
        response_analysis = response.data["vulnerability_analyses"][0]
        self.assertEqual(vulnerability1.advisory_uid, response_analysis["advisory_uid"])
        self.assertEqual(analysis1.state, response_analysis["state"])
        self.assertEqual(analysis1.justification, response_analysis["justification"])

        data = {"is_vulnerable": "no"}
        response = self.client.get(self.productpackage_list_url, data)
        self.assertEqual(0, response.data["count"])
        self.assertNotContains(response, self.pp1_detail_url)

        data = {"is_vulnerable": "yes"}
        response = self.client.get(self.productpackage_list_url, data)
        self.assertEqual(1, response.data["count"])
        self.assertContains(response, self.pp1_detail_url)

        data = {"affected_by": vulnerability1.advisory_id}
        response = self.client.get(self.productpackage_list_url, data)
        self.assertEqual(1, response.data["count"])
        self.assertContains(response, self.pp1_detail_url)

        data = {"affected_by": vulnerability2.advisory_id}
        response = self.client.get(self.productpackage_list_url, data)
        self.assertEqual(0, response.data["count"])
        self.assertNotContains(response, self.pp1_detail_url)

    def test_api_product_endpoint_vulnerabilities_features(self):
        self.client.login(username="super_user", password="secret")
        vulnerability1 = make_vulnerability(self.dataspace, affecting=self.package1)
        vulnerability2 = make_vulnerability(self.dataspace)
        analysis1 = make_vulnerability_analysis(self.pp1, vulnerability1)

        response = self.client.get(self.product1_detail_url)
        response_analysis = response.data["vulnerability_analyses"][0]
        self.assertEqual(vulnerability1.advisory_uid, response_analysis["advisory_uid"])
        self.assertEqual(analysis1.state, response_analysis["state"])
        self.assertEqual(analysis1.justification, response_analysis["justification"])

        data = {"is_vulnerable": "no"}
        response = self.client.get(self.product_list_url, data)
        self.assertEqual(1, response.data["count"])
        self.assertNotContains(response, self.product1_detail_url)
        self.assertContains(response, self.product2_detail_url)

        data = {"is_vulnerable": "yes"}
        response = self.client.get(self.product_list_url, data)
        self.assertEqual(1, response.data["count"])
        self.assertContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)

        data = {"affected_by": vulnerability1.advisory_id}
        response = self.client.get(self.product_list_url, data)
        self.assertEqual(1, response.data["count"])
        self.assertContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)

        data = {"affected_by": vulnerability2.advisory_id}
        response = self.client.get(self.product_list_url, data)
        self.assertEqual(0, response.data["count"])
        self.assertNotContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)

    def test_api_productpackage_has_reachable_vulnerability_filter(self):
        self.client.login(username="super_user", password="secret")
        vulnerability = make_vulnerability(self.dataspace, affecting=self.package1)
        make_vulnerability_analysis(self.pp1, vulnerability, is_reachable=True)

        data = {"has_reachable_vulnerability": "true"}
        response = self.client.get(self.productpackage_list_url, data)
        self.assertEqual(1, response.data["count"])
        self.assertContains(response, self.pp1_detail_url)

        data = {"has_reachable_vulnerability": "false"}
        response = self.client.get(self.productpackage_list_url, data)
        self.assertEqual(0, response.data["count"])

    def test_api_product_has_reachable_vulnerability_filter(self):
        self.client.login(username="super_user", password="secret")
        vulnerability = make_vulnerability(self.dataspace, affecting=self.package1)
        make_vulnerability_analysis(self.pp1, vulnerability, is_reachable=True)

        data = {"has_reachable_vulnerability": "true"}
        response = self.client.get(self.product_list_url, data)
        self.assertEqual(1, response.data["count"])
        self.assertContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)

        data = {"has_reachable_vulnerability": "false"}
        response = self.client.get(self.product_list_url, data)
        self.assertEqual(0, response.data["count"])

    def test_api_product_has_reachable_vulnerability_filter_no_duplicates(self):
        self.client.login(username="super_user", password="secret")
        vulnerability1 = make_vulnerability(self.dataspace, affecting=self.package1)
        vulnerability2 = make_vulnerability(self.dataspace, affecting=self.package1)
        make_vulnerability_analysis(self.pp1, vulnerability1, is_reachable=True)
        make_vulnerability_analysis(self.pp1, vulnerability2, is_reachable=True)

        data = {"has_reachable_vulnerability": "true"}
        response = self.client.get(self.product_list_url, data)
        self.assertEqual(1, response.data["count"])

    def test_api_productpackage_has_reachable_vulnerability_filter_no_duplicates(self):
        self.client.login(username="super_user", password="secret")
        vulnerability1 = make_vulnerability(self.dataspace, affecting=self.package1)
        vulnerability2 = make_vulnerability(self.dataspace, affecting=self.package1)
        make_vulnerability_analysis(self.pp1, vulnerability1, is_reachable=True)
        make_vulnerability_analysis(self.pp1, vulnerability2, is_reachable=True)

        data = {"has_reachable_vulnerability": "true"}
        response = self.client.get(self.productpackage_list_url, data)
        self.assertEqual(1, response.data["count"])

    def test_api_codebaseresource_list_endpoint_results(self):
        self.client.login(username="super_user", password="secret")
        response = self.client.get(self.codebase_resource_list_url)
        self.assertEqual(2, response.data["count"])
        self.assertContains(response, self.codebase_resource1)
        self.assertContains(response, self.codebase_resource2)

    def test_api_secured_codebaseresource_list_endpoint_results(self):
        self.client.login(username="base_user", password="secret")
        response = self.client.get(self.codebase_resource_list_url)
        self.assertEqual(0, response.data["count"])
        self.assertNotContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)

        assign_perm("view_product", self.base_user, self.product1)
        response = self.client.get(self.codebase_resource_list_url)
        self.assertEqual(2, response.data["count"])
        self.assertContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)

        self.client.login(username="admin_user", password="secret")
        response = self.client.get(self.codebase_resource_list_url)
        self.assertEqual(0, response.data["count"])
        self.assertNotContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)

        assign_perm("view_product", self.admin_user, self.product1)
        response = self.client.get(self.codebase_resource_list_url)
        self.assertEqual(2, response.data["count"])
        self.assertContains(response, self.product1_detail_url)
        self.assertNotContains(response, self.product2_detail_url)

    def test_api_codebaseresource_detail_endpoint(self):
        codebase_resource3 = CodebaseResource.objects.create(
            path="/path3/", product=self.product1, dataspace=self.dataspace
        )
        CodebaseResourceUsage.objects.create(
            deployed_from=self.codebase_resource1,
            deployed_to=self.codebase_resource2,
            dataspace=self.dataspace,
        )
        CodebaseResourceUsage.objects.create(
            deployed_from=codebase_resource3,
            deployed_to=self.codebase_resource1,
            dataspace=self.dataspace,
        )

        self.client.login(username="super_user", password="secret")
        response = self.client.get(self.codebase_resource1_detail_url)
        self.assertContains(response, self.product1_detail_url)
        self.assertIn(self.codebase_resource1_detail_url, response.data["api_url"])
        self.assertIn(self.product1_detail_url, response.data["product"])
        self.assertIn(self.codebase_resource1.path, response.data["path"])
        self.assertEqual(str(self.codebase_resource1.uuid), response.data["uuid"])
        self.assertEqual(
            [codebase_resource3.path],
            response.data["deployed_from"],
        )
        self.assertEqual([self.codebase_resource2.path], response.data["deployed_to"])

    def test_api_secured_codebaseresource_detail_endpoint(self):
        self.client.login(username="base_user", password="secret")
        response = self.client.get(self.codebase_resource1_detail_url)
        self.assertEqual(404, response.status_code)

        self.client.login(username="admin_user", password="secret")
        response = self.client.get(self.codebase_resource1_detail_url)
        self.assertEqual(404, response.status_code)

        assign_perm("view_product", self.admin_user, self.product1)
        response = self.client.get(self.codebase_resource1_detail_url)
        self.assertContains(response, self.product1_detail_url)
        self.assertIn(self.codebase_resource1_detail_url, response.data["api_url"])
        self.assertEqual(str(self.codebase_resource1.uuid), response.data["uuid"])

    def test_api_codebaseresource_endpoint_create_minimal(self):
        self.client.login(username="super_user", password="secret")
        response = self.client.post(self.codebase_resource_list_url)
        expected = {
            "product": ["This field is required."],
            "path": ["This field is required."],
        }
        self.assertEqual(expected, response.data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

        data = {
            "product": self.product1_detail_url,
            "path": "/new_path/",
        }

        response = self.client.post(self.codebase_resource_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        self.assertIn(self.product1_detail_url, response.data["product"])
        self.assertEqual("/new_path/", response.data["path"])
        self.assertFalse(response.data["is_deployment_path"])
        self.assertIsNone(response.data["product_component"])
        self.assertIsNone(response.data["product_package"])
        self.assertEqual({}, response.data["additional_details"])

    def test_api_codebaseresource_endpoint_create_name_version_support(self):
        self.client.login(username="super_user", password="secret")
        self.assertFalse(self.product1.version)

        data = {
            "product": "{}:{}".format(self.product1.name, self.product1.version),
            "path": "/new_path/",
        }

        response = self.client.post(self.codebase_resource_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        self.assertIn(self.product1_detail_url, response.data["product"])

    def test_api_codebaseresource_endpoint_create_deployed_from_support(self):
        self.client.login(username="super_user", password="secret")

        data = {
            "product": self.product1_detail_url,
            "path": "/new_path/",
            "deployed_to": "not_a_list",
        }
        response = self.client.post(self.codebase_resource_list_url, data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        expected = {"deployed_to": ["Object with path=not_a_list does not exist."]}
        self.assertEqual(expected, response.data)

        data["deployed_to"] = self.codebase_resource1.path
        response = self.client.post(self.codebase_resource_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        resource = CodebaseResource.objects.get(path=data["path"])
        self.assertEqual([data["deployed_to"]], resource.deployed_to_paths)

        data.update(
            {
                "path": "/another_path/",
                "deployed_to": [
                    self.codebase_resource1.path,
                    "not_available",
                ],
            }
        )
        response = self.client.post(self.codebase_resource_list_url, data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        expected = {"deployed_to": ["Object with path=not_available does not exist."]}
        self.assertEqual(expected, response.data)

        data["deployed_to"] = [
            self.codebase_resource1.path,
            self.codebase_resource2.path,
        ]
        response = self.client.post(self.codebase_resource_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        resource = CodebaseResource.objects.get(path=data["path"])
        self.assertEqual(data["deployed_to"], resource.deployed_to_paths)

    def test_api_codebaseresource_endpoint_create_permissions(self):
        data = {
            "product": self.product1_detail_url,
            "path": "/new_path/",
        }

        self.client.login(username=self.base_user.username, password="secret")
        response = self.client.post(self.codebase_resource_list_url, data)
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

        self.client.login(username=self.admin_user.username, password="secret")
        response = self.client.post(self.codebase_resource_list_url, data)
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

        add_perm(self.admin_user, "add_codebaseresource")
        response = self.client.post(self.codebase_resource_list_url, data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

        # The object-level view permission on the Product is not enough
        assign_perm("view_product", self.admin_user, self.product1)
        add_perm(self.admin_user, "add_codebaseresource")
        response = self.client.post(self.codebase_resource_list_url, data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

        assign_perm("change_product", self.admin_user, self.product1)
        response = self.client.post(self.codebase_resource_list_url, data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)

    def test_api_codebaseresource_endpoint_update_to_view_only_product(self):
        add_perm(self.admin_user, "change_codebaseresource")
        assign_perm("view_product", self.admin_user, self.product1)
        assign_perm("change_product", self.admin_user, self.product1)
        assign_perm("view_product", self.admin_user, self.product2)
        self.client.login(username=self.admin_user.username, password="secret")

        product2_detail_url = reverse("api_v2:product-detail", args=[self.product2.uuid])
        patch_data = json.dumps({"product": product2_detail_url})
        response = self.client.patch(
            self.codebase_resource1_detail_url, data=patch_data, content_type="application/json"
        )
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.codebase_resource1.refresh_from_db()
        self.assertEqual(self.product1, self.codebase_resource1.product)

    def test_api_codebaseresource_endpoint_create_full(self):
        self.client.login(username="super_user", password="secret")

        data = {
            "product": self.product1_detail_url,
            "path": "/new_path/",
            "is_deployment_path": True,
            "product_component": self.pc1_valid_detail_url,
            "product_package": self.pp1_detail_url,
            "additional_details": {"key": "value"},
            "deployed_to": [
                self.codebase_resource1.path,
                self.codebase_resource2.path,
            ],
        }

        response = self.client.post(
            self.codebase_resource_list_url, json.dumps(data), content_type="application/json"
        )
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        resource = CodebaseResource.objects.get(path=data["path"])

        self.assertFalse(History.objects.get_for_object(resource).exists())
        self.assertEqual(self.super_user, resource.created_by)
        self.assertTrue(resource.created_date)

        self.assertIn(self.product1_detail_url, data.pop("product"))
        self.assertIn(self.pc1_valid_detail_url, data.pop("product_component"))
        self.assertIn(self.pp1_detail_url, data.pop("product_package"))
        self.assertEqual(2, resource.deployed_to.count())
        self.assertEqual(resource.deployed_to_paths, data.pop("deployed_to"))

        for field_name, value in data.items():
            self.assertEqual(str(value), str(getattr(resource, field_name)), msg=field_name)

        # No email notifications on CodebaseResource.
        self.assertEqual(0, len(mail.outbox))

    def test_api_codebaseresource_endpoints_tab_permission(self):
        from dje.api_custom import TabPermission  # Prevent circular import

        self.assertEqual((TabPermission,), CodebaseResourceViewSet.extra_permissions)
