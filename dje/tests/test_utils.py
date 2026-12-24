#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import zipfile
import zoneinfo
from decimal import Decimal
from unittest import mock

from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db.models.functions import Lower
from django.http import QueryDict
from django.test import TestCase
from django.test import override_settings
from django.test.client import RequestFactory
from django.urls import ResolverMatch
from django.urls import resolve
from django.utils import timezone
from django.utils.html import mark_safe

from openpyxl import Workbook

from dejacode_toolkit.download import DEFAULT_TIMEOUT
from dejacode_toolkit.utils import md5
from dejacode_toolkit.utils import sha1
from dje.copier import copy_object
from dje.models import Dataspace
from dje.tests import local_http_server
from dje.tests import make_raw_response
from dje.utils import append_xlsx_row
from dje.utils import class_wrap
from dje.utils import clone_related_objects
from dje.utils import database_re_escape
from dje.utils import escape_csv_formula
from dje.utils import escape_xlsx_control_characters
from dje.utils import extract_name_version
from dje.utils import get_cpe_vuln_link
from dje.utils import get_duplicates
from dje.utils import get_instance_from_referer
from dje.utils import get_instance_from_resolver
from dje.utils import get_object_compare_diff
from dje.utils import get_plain_purl
from dje.utils import get_referer_resolver
from dje.utils import get_safe_referer
from dje.utils import get_zipfile
from dje.utils import group_by_name_version
from dje.utils import is_available
from dje.utils import is_purl_fragment
from dje.utils import is_purl_str
from dje.utils import localized_datetime
from dje.utils import merge_common_non_empty_values
from dje.utils import merge_relations
from dje.utils import natural_sort_key
from dje.utils import normalize_newlines_as_CR_plus_LF
from dje.utils import plain_purls_equal
from dje.utils import remove_field_from_query_dict
from dje.utils import str_to_id_list
from dje.views import get_previous_next

Package = apps.get_model("component_catalog", "package")
Component = apps.get_model("component_catalog", "component")
UsagePolicy = apps.get_model("policy", "usagepolicy")
Owner = apps.get_model("organization", "owner")
License = apps.get_model("license_library", "license")
ExternalReference = apps.get_model("dje", "ExternalReference")
ExternalSource = apps.get_model("dje", "ExternalSource")
Product = apps.get_model("product_portfolio", "Product")
ProductComponent = apps.get_model("product_portfolio", "ProductComponent")


class DJEUtilsTestCase(TestCase):
    def test_normalize_newlines_as_CR_plus_LF(self):
        inputs = [
            # (text, expected)
            ("TMate\nTMate", "TMate\r\nTMate"),
            ("TMate\r\nTMate", "TMate\r\nTMate"),
            ("TMate\n\nTMate", "TMate\r\n\r\nTMate"),
            ("TMate\rTMate", "TMate\rTMate"),
            (
                "Lise\n\n1. PRE\n\n\tThis license [...] \n\tAPI.",
                "Lise\r\n\r\n1. PRE\r\n\r\n\tThis license [...] \r\n\tAPI.",
            ),
        ]

        for text, expected in inputs:
            self.assertEqual(expected, normalize_newlines_as_CR_plus_LF(text))

    def test_utils_sha1(self):
        expected = "a17c9aaa61e80a1bf71d0d850af4e5baa9800bbd"
        self.assertEqual(expected, sha1(b"data"))

    def test_utils_md5(self):
        expected = "8d777f385d3dfec8815d20f7496026dc"
        self.assertEqual(expected, md5(b"data"))

    def test_extract_name_version(self):
        inputs = [
            # (text, expected)
            [":", ("", "")],
            [":::::", ("::::", "")],
            ["a:1.0", ("a", "1.0")],
            ["  a  :  1.0", ("  a  ", "  1.0")],
            ["a:", ("a", "")],
            [":1.0", ("", "1.0")],
            ["a:b:c:1.0", ("a:b:c", "1.0")],
            ["a:b:c:", ("a:b:c", "")],
            ["a:b:c", ("a:b", "c")],
            ["a :: b :: c:1.0", ("a :: b :: c", "1.0")],
        ]

        for text, expected in inputs:
            self.assertEqual(expected, extract_name_version(text))

        for text in [None, "", "a"]:
            with self.assertRaises(SyntaxError):
                extract_name_version(text)

    def test_get_object_compare_diff(self):
        nexb_dataspace = Dataspace.objects.create(name="nexB")
        other_dataspace = Dataspace.objects.create(name="Other")
        nexb_user = get_user_model().objects.create_superuser(
            "nexb_user", "test@test.com", "t3st", nexb_dataspace
        )

        package1 = Package.objects.create(filename="package1", dataspace=nexb_dataspace)

        copied_package = copy_object(package1, other_dataspace, nexb_user)
        copied_package.filename = "new name"
        copied_package.save()

        compare_diff, compare_diff_m2m = get_object_compare_diff(package1, copied_package)
        opts = Package._meta
        expected = {
            opts.get_field("filename"): ["package1", "new name"],
        }
        self.assertEqual(expected, compare_diff)
        self.assertEqual({}, compare_diff_m2m)

    def test_get_object_compare_diff_with_fk_none(self):
        # The purpose is to have one FK set on the source and nothing on the target
        nexb_dataspace = Dataspace.objects.create(name="nexB")

        component_policy = UsagePolicy.objects.create(
            label="ComponentPolicy",
            icon="icon",
            content_type=ContentType.objects.get_for_model(Component),
            dataspace=nexb_dataspace,
        )

        component1 = Component.objects.create(
            name="c1",
            version="1.0",
            dataspace=nexb_dataspace,
            usage_policy=component_policy,
        )

        component2 = Component.objects.create(
            name="c1",
            version="2.0",
            dataspace=nexb_dataspace,
        )

        result = str(get_object_compare_diff(component1, component2))
        self.assertTrue("usage_policy" in result)
        self.assertTrue("[<UsagePolicy: ComponentPolicy>, None]" in result)

    def test_get_object_compare_diff_user_fk_fields_excluded(self):
        nexb_dataspace = Dataspace.objects.create(name="nexB")
        other_dataspace = Dataspace.objects.create(name="Other")
        nexb_user = get_user_model().objects.create_superuser(
            "nexb_user", "test@test.com", "t3st", nexb_dataspace
        )
        other_user = get_user_model().objects.create_superuser(
            "other_user", "test2@test.com", "t3st", other_dataspace
        )

        package1 = Package.objects.create(filename="package1", dataspace=nexb_dataspace)
        package1.created_by = nexb_user
        package1.last_modified_by = nexb_user
        package1.save()

        copied = copy_object(package1, other_dataspace, other_user)
        self.assertEqual(other_user, copied.created_by)
        self.assertEqual(other_user, copied.last_modified_by)

        compare_diff, compare_diff_m2m = get_object_compare_diff(package1, copied)

        self.assertEqual({}, compare_diff)
        self.assertEqual({}, compare_diff_m2m)

    def test_dje_utils_get_duplicates(self):
        nexb_dataspace = Dataspace.objects.create(name="nexB")
        Owner.objects.create(name="owner1", notes="a", dataspace=nexb_dataspace)
        Owner.objects.create(name="OwNer1", notes="a", dataspace=nexb_dataspace)
        Owner.objects.create(name="owner2", notes="b", dataspace=nexb_dataspace)
        queryset = Owner.objects.scope_by_name("nexB")

        self.assertEqual([], get_duplicates(queryset, "name"))
        self.assertEqual(["owner1"], get_duplicates(queryset, "name", Lower))
        self.assertEqual(["a"], get_duplicates(queryset, "notes"))

    def test_dje_utils_merge_relations(self):
        nexb_dataspace = Dataspace.objects.create(name="nexB")
        alternate_dataspace = Dataspace.objects.create(name="Alternate")
        original = Owner.objects.create(name="OwNer1", dataspace=nexb_dataspace)
        duplicate = Owner.objects.create(name="owner1", dataspace=nexb_dataspace)

        component1 = Component.objects.create(name="c1", owner=duplicate, dataspace=nexb_dataspace)
        license1 = License.objects.create(key="l1", owner=duplicate, dataspace=nexb_dataspace)
        external_source = ExternalSource.objects.create(label="Source1", dataspace=nexb_dataspace)
        er1 = ExternalReference.objects.create_for_content_object(duplicate, external_source, "id")

        self.assertEqual(0, original.component_set.count())
        self.assertEqual(0, original.license_set.count())
        self.assertEqual(0, original.external_references.count())

        self.assertEqual(1, duplicate.component_set.count())
        self.assertEqual(1, duplicate.license_set.count())
        self.assertEqual(1, duplicate.external_references.count())

        merge_relations(original, duplicate)

        self.assertEqual(1, original.component_set.count())
        self.assertEqual(1, original.license_set.count())
        self.assertEqual(1, original.external_references.count())

        self.assertEqual(component1, original.component_set.get())
        self.assertEqual(license1, original.license_set.get())
        self.assertEqual(er1, original.external_references.get())

        self.assertEqual(0, duplicate.component_set.count())
        self.assertEqual(0, duplicate.license_set.count())
        self.assertEqual(0, duplicate.external_references.count())

        with self.assertRaises(AssertionError):
            merge_relations(component1, license1)

        alternate_owner = Owner.objects.create(name="OwNer1", dataspace=alternate_dataspace)
        with self.assertRaises(AssertionError):
            merge_relations(original, alternate_owner)

    def test_dje_utils_clone_related_objects(self):
        nexb_dataspace = Dataspace.objects.create(name="nexB")
        product1 = Product.objects.create(name="p1", dataspace=nexb_dataspace)
        product2 = Product.objects.create(name="p2", dataspace=nexb_dataspace)
        component1 = Component.objects.create(name="c1", dataspace=nexb_dataspace)
        relation1 = ProductComponent.objects.create(
            product=product1, component=component1, dataspace=nexb_dataspace
        )

        cloned_pairs = clone_related_objects(ProductComponent, "product", product1.id, product2)

        self.assertEqual(1, product1.productcomponents.count())
        self.assertEqual(relation1, product1.productcomponents.get())
        cloned_relation = product2.productcomponents.get()
        self.assertNotEqual(relation1.pk, cloned_relation.pk)
        self.assertNotEqual(relation1.uuid, cloned_relation.uuid)
        self.assertEqual(component1, cloned_relation.component)
        self.assertEqual(product2.dataspace, cloned_relation.dataspace)

        self.assertEqual([(relation1.pk, cloned_relation)], cloned_pairs)

    def test_dje_utils_group_by_name_version(self):
        test_cases = [
            {
                "input": [
                    "1.2",
                    "1.2rc1",
                    "1.2beta2",
                    "1.2beta",
                    "1.2alpha",
                    "1.2.1",
                    "1.1",
                    "1.3",
                ],
                "expected": [
                    "1.3",
                    "1.2.1",
                    "1.2",
                    "1.2rc1",
                    "1.2beta",
                    "1.2beta2",
                    "1.2alpha",
                    "1.1",
                ],
            },
            {
                "input": [
                    "1.9.9a",
                    "1.11",
                    "1.9.9b",
                    "1.11.4",
                    "1.10.1",
                    "1.11a",
                ],
                "expected": [
                    "1.11.4",
                    "1.11",
                    "1.11a",
                    "1.10.1",
                    "1.9.9b",
                    "1.9.9a",
                ],
            },
            {
                "input": [
                    "1.0",
                    "",
                    "1.0.0",
                ],
                "expected": [
                    "",
                    "1.0.0",
                    "1.0",
                ],
            },
            {
                "input": [
                    "0.9.6",
                    "2.2.10",
                    "2.3.0",
                    "2.2.9",
                    "0.99.3",
                    "1.0.0",
                    "0.99.5",
                    "1.0.1",
                    "0.99.4.2",
                    "0.9.4.pre1",
                    "0.9.4.1",
                    "1.0.0.rc1",
                    "0.99.4",
                ],
                "expected": [
                    "2.3.0",
                    "2.2.10",
                    "2.2.9",
                    "1.0.1",
                    "1.0.0.rc1",
                    "1.0.0",
                    "0.99.5",
                    "0.99.4.2",
                    "0.99.4",
                    "0.99.3",
                    "0.9.6",
                    "0.9.4.pre1",
                    "0.9.4.1",
                ],
            },
            {
                "input": [
                    "4.5.1",
                    "4.4rc2",
                    "4.4rc1",
                    "4.4.2",
                    " ",
                ],
                "expected": [
                    " ",
                    "4.5.1",
                    "4.4.2",
                    "4.4rc2",
                    "4.4rc1",
                ],
            },
            {
                "input": [
                    "1.1.0-rc1",
                    "1.1.0",
                    "1.1.1",
                    "1.1.0-rc2",
                ],
                "expected": [
                    "1.1.1",
                    "1.1.0",
                    "1.1.0-rc2",
                    "1.1.0-rc1",
                ],
            },
        ]

        for test in test_cases:
            object_list = [Component(name="a", version=version) for version in test["input"]]

            results = [
                component.version
                for components in group_by_name_version(object_list)
                for component in components
            ]

            self.assertEqual(test["expected"], results)

    def test_dje_utils_natural_sort_key(self):
        self.assertEqual(["v", 10, ""], natural_sort_key("v10"))
        self.assertEqual(["", 1, ".", 10, "rc"], natural_sort_key("1.10rc"))
        self.assertEqual(["abc"], natural_sort_key("abc"))
        self.assertEqual([""], natural_sort_key(""))

        values = ["v10", "v2", "v1", "v1.10", "v1.9", "a", "10", "9"]
        expected = ["9", "10", "a", "v1", "v1.9", "v1.10", "v2", "v10"]
        self.assertEqual(expected, sorted(values, key=natural_sort_key))

        purls = [
            "pkg:pypi/django@4.2.10",
            "pkg:pypi/django@4.2.9",
            "pkg:pypi/django@4.10.0",
            "pkg:pypi/django@4.2.0",
        ]
        expected = [
            "pkg:pypi/django@4.2.0",
            "pkg:pypi/django@4.2.9",
            "pkg:pypi/django@4.2.10",
            "pkg:pypi/django@4.10.0",
        ]
        self.assertEqual(expected, sorted(purls, key=natural_sort_key))

    def test_remove_field_from_query_dict(self):
        self.assertEqual("", remove_field_from_query_dict({}, "a"))
        self.assertEqual("", remove_field_from_query_dict(QueryDict(), "a"))

        query_string = "q=ORBit2&primary_language=C&primary_language=ABC&keywords=Library"
        query_dict = QueryDict(query_string)

        expected = "q=ORBit2&primary_language=C&primary_language=ABC&keywords=Library"
        self.assertEqual(expected, remove_field_from_query_dict(query_dict, "not_existing"))

        expected = "primary_language=C&primary_language=ABC&keywords=Library"
        self.assertEqual(expected, remove_field_from_query_dict(query_dict, "q"))

        expected = "q=ORBit2&keywords=Library"
        self.assertEqual(expected, remove_field_from_query_dict(query_dict, "primary_language"))

        expected = "q=ORBit2&keywords=Library"
        self.assertEqual(
            expected, remove_field_from_query_dict(query_dict, "primary_language", "bad_value")
        )

        expected = "q=ORBit2&keywords=Library&primary_language=C"
        self.assertEqual(
            expected, remove_field_from_query_dict(query_dict, "primary_language", "ABC")
        )

        expected = "q=ORBit2&keywords=Library"
        self.assertEqual(expected, remove_field_from_query_dict(query_dict, "primary_language", ""))

    def test_database_re_escape(self):
        self.assertEqual("Araújo", database_re_escape("Araújo"))
        self.assertEqual("c\\+\\+", database_re_escape("c++"))
        self.assertEqual("\\y\\$\\^", database_re_escape("\\y$^"))

    def test_get_referer_resolver(self):
        factory = RequestFactory()

        request = factory.request()
        resolver = get_referer_resolver(request)
        self.assertIsNone(resolver)

        request = factory.request(HTTP_REFERER="cannot_be_resolved")
        resolver = get_referer_resolver(request)
        self.assertIsNone(resolver)

        nexb_dataspace = Dataspace.objects.create(name="nexB")
        component1 = Component.objects.create(name="c1", dataspace=nexb_dataspace)
        request = factory.request(HTTP_REFERER=component1.get_absolute_url())
        resolver = get_referer_resolver(request)
        self.assertEqual(ResolverMatch, type(resolver))
        self.assertEqual(resolver.kwargs, {"dataspace": "nexB", "name": "c1"})
        self.assertEqual(resolver.url_name, "component_details")

    def test_get_instance_from_resolver(self):
        instance = get_instance_from_resolver(None)
        self.assertIsNone(instance)

        nexb_dataspace = Dataspace.objects.create(name="nexB")
        component1 = Component.objects.create(name="c1", dataspace=nexb_dataspace)
        resolver = resolve(component1.get_absolute_url())
        instance = get_instance_from_resolver(resolver)
        self.assertIsNone(instance)

        resolver = resolve(component1.get_admin_url())
        instance = get_instance_from_resolver(resolver)
        self.assertEqual(instance, component1)

    def test_get_instance_from_referer(self):
        factory = RequestFactory()

        request = factory.request()
        resolver = get_instance_from_referer(request)
        self.assertIsNone(resolver)

        request = factory.request(HTTP_REFERER="cannot_be_resolved")
        resolver = get_instance_from_referer(request)
        self.assertIsNone(resolver)

        nexb_dataspace = Dataspace.objects.create(name="nexB")
        component1 = Component.objects.create(name="c1", dataspace=nexb_dataspace)
        request = factory.request(HTTP_REFERER=component1.get_absolute_url())
        instance = get_instance_from_referer(request)
        self.assertIsNone(instance)

        request = factory.request(HTTP_REFERER=component1.get_admin_url())
        instance = get_instance_from_referer(request)
        self.assertEqual(instance, component1)

    def test_get_safe_referer(self):
        factory = RequestFactory()
        self.assertIsNone(get_safe_referer(factory.request()))

        test_cases = [
            ("http://testserver/products/?sort=name#inventory", "/products/?sort=name#inventory"),
            ("/products/", "/products/"),
            ("http://testserver//evil.com/page", "/evil.com/page"),
            ("http://testserver", "/"),
            ("https://evil.com/page", None),
            ("//evil.com/page", None),
            ("javascript:alert(1)", None),
        ]
        for referer, expected in test_cases:
            request = factory.request(HTTP_REFERER=referer)
            self.assertEqual(expected, get_safe_referer(request), msg=referer)

    @mock.patch("requests.Session.get")
    @mock.patch("requests.Session.head")
    def test_utils_is_available_download_url(self, mock_head, mock_get):
        url = "https://available.nexb"

        mock_head.return_value = mock.MagicMock(status_code=200)
        mock_get.return_value = mock.MagicMock(status_code=200)
        self.assertTrue(is_available(url))

        mock_head.return_value = mock.MagicMock(status_code=404)
        mock_get.return_value = mock.MagicMock(status_code=404)
        self.assertFalse(is_available(url))

        mock_head.return_value = mock.MagicMock(status_code=403)
        mock_get.return_value = mock.MagicMock(status_code=200)
        self.assertTrue(is_available(url))

    @mock.patch("requests.adapters.HTTPAdapter.send", autospec=True)
    def test_utils_is_available_does_not_download_the_content(self, mock_send):
        raw_responses = []

        def send(adapter, request, **kwargs):
            if request.method == "HEAD":
                status, headers = 405, {}
            elif request.url.endswith("/a.zip"):
                status, headers = 302, {"location": "/b.zip"}
            else:
                status, headers = 200, {}
            raw = make_raw_response(b"\x00" * 1024, status=status, headers=headers)
            raw_responses.append(raw)
            return adapter.build_response(request, raw)

        mock_send.side_effect = send
        self.assertTrue(is_available("http://domain.com/a.zip"))

        self.assertEqual([405, 302, 200], [raw.status for raw in raw_responses])
        for raw_response in raw_responses:
            self.assertEqual(0, raw_response.tell())
            self.assertTrue(raw_response.closed)
        self.assertEqual(DEFAULT_TIMEOUT, mock_send.call_args.kwargs["timeout"])

    def test_utils_is_available_refuses_private_address(self):
        with local_http_server() as server:
            self.assertFalse(is_available(server.url))
        self.assertEqual([], server.request_paths)

        with (
            local_http_server() as server,
            override_settings(DEJACODE_ALLOWED_PRIVATE_HOSTS=[server.allowed_entry]),
        ):
            self.assertTrue(is_available(server.url))
        self.assertEqual(["/"], server.request_paths)

    def test_utils_get_zipfile(self):
        files = [
            ("/ibus-/hangul-1.5.0./tar.gz.ABOUT", "about_resource: ibus-/hangul-1.5.0.//tar.gz\n"),
            ("6rd-init_1.0.tar.gz.NOTICE", "Copyright(c) 6rd Project"),
        ]

        output = get_zipfile(files)
        self.assertTrue(zipfile.is_zipfile(output))

        zip_file = zipfile.ZipFile(output)
        expected_namelist = [
            "_ibus-_hangul-1.5.0._tar.gz.ABOUT",
            "6rd-init_1.0.tar.gz.NOTICE",
        ]
        self.assertEqual(expected_namelist, zip_file.namelist())

    def test_utils_str_to_id_list(self):
        self.assertEqual([], str_to_id_list(None))
        self.assertEqual([], str_to_id_list([]))
        self.assertEqual([], str_to_id_list(""))
        self.assertEqual([], str_to_id_list("a"))

        self.assertEqual([1], str_to_id_list(1))
        self.assertEqual([1], str_to_id_list("1"))
        self.assertEqual([1, 2, 3], str_to_id_list("1,2,3,a"))

    def test_utils_get_previous_next(self):
        self.assertEqual((2, 4), get_previous_next([1, 2, 3, 4], 3))
        self.assertEqual((None, 2), get_previous_next([1, 2, 3, 4], 1))
        self.assertEqual((3, None), get_previous_next([1, 2, 3, 4], 4))
        self.assertEqual((None, None), get_previous_next([1, 2, 3, 4], 8))
        self.assertEqual(("a", "c"), get_previous_next(["a", "b", "c"], "b"))
        self.assertEqual((None, None), get_previous_next(["a", "b", "c"], 2))

    def test_utils_is_purl_str(self):
        self.assertFalse(is_purl_str(""))
        self.assertFalse(is_purl_str("a"))
        self.assertFalse(is_purl_str("not:a/purl"))

        self.assertTrue(is_purl_str("pkg:"))
        self.assertFalse(is_purl_str("pkg:", validate=True))

        self.assertTrue(is_purl_str("pkg:npm/is-npm@1.0.0"))
        self.assertTrue(is_purl_str("pkg:npm/is-npm@1.0.0", validate=True))

    def test_utils_is_purl_fragment(self):
        valid_fragments = [
            "pkg:npm/package@1.0.0",  # Valid full PURL
            "npm/package@1.0.0",  # PURL without pkg: prefix
            "npm/type",  # Fragment with type and namespace
            "name@version",  # Fragment with name and version
            "namespace/name",  # Fragment with namespace and name
            "npm/package",  # Type and package name
            "package@1.0.0",  # Name and version
        ]

        invalid_fragments = [
            "package",  # Just the package name
            "package 1.0.0",  # No connector
        ]

        for fragment in valid_fragments:
            self.assertTrue(is_purl_fragment(fragment), msg=fragment)

        for fragment in invalid_fragments:
            self.assertFalse(is_purl_fragment(fragment), msg=fragment)

    def test_utils_get_plain_purl(self):
        self.assertEqual("", get_plain_purl(None))
        self.assertEqual("", get_plain_purl(""))
        self.assertEqual("not:a/purl", get_plain_purl("not:a/purl"))
        self.assertEqual("not:a/purl", get_plain_purl("not:a/purl"))
        self.assertEqual("pkg:npm/is-npm@1.0.0", get_plain_purl("pkg:npm/is-npm@1.0.0"))
        self.assertEqual(
            "pkg:npm/is-npm@1.0.0", get_plain_purl("pkg:npm/is-npm@1.0.0?qualifier=1#frament")
        )
        self.assertEqual("pkg:npm/is-npm@1.0.0", get_plain_purl("pkg:npm/is-npm@1.0.0#src"))

    def test_utils_plain_purls_equal(self):
        purl1 = "pkg:npm/is-npm@1.0.0"
        purl2 = "pkg:npm/is-npm@1.0.0"
        self.assertTrue(plain_purls_equal(purl1, purl2))

        purl1 = "pkg:npm/is-npm@1.0.0?qual=1#subpath"
        purl2 = "pkg:npm/is-npm@1.0.0"
        self.assertTrue(plain_purls_equal(purl1, purl2))

        purl1 = "pkg:npm/is-npm@1.0.0#subpath"
        purl2 = "pkg:npm/is-npm@1.0.0"
        self.assertTrue(plain_purls_equal(purl1, purl2))

        purl1 = "pkg:npm/is-npm@1.0.0?qual=1"
        purl2 = "pkg:npm/is-npm@1.0.0?qual=2"
        self.assertTrue(plain_purls_equal(purl1, purl2))

        purl1 = "pkg:npm/is-npm@1.0.0"
        purl2 = "pkg:npm/is-npm@2.0.0"
        self.assertFalse(plain_purls_equal(purl1, purl2))

    def test_utils_localized_datetime(self):
        self.assertIsNone(localized_datetime(None))

        timezone.deactivate()
        dt = "2025-01-13T19:11:08.216188"
        self.assertEqual("Jan 13, 2025, 7:11 PM UTC", localized_datetime(dt))
        dt = "2025-01-13T19:11:08.216188+01:00"
        self.assertEqual("Jan 13, 2025, 6:11 PM UTC", localized_datetime(dt))

        timezone.activate(zoneinfo.ZoneInfo("America/Los_Angeles"))
        dt = "2025-01-13T19:11:08.216188"
        self.assertEqual("Jan 13, 2025, 11:11 AM PST", localized_datetime(dt))
        dt = "2025-01-13T19:11:08.216188+01:00"
        self.assertEqual("Jan 13, 2025, 10:11 AM PST", localized_datetime(dt))

    def test_utils_merge_common_non_empty_values(self):
        entry1 = {
            "name": "django",
            "version": "3.0",
            "description": "A web framework",  # present
            "uuid": "1234",  # different
            "empty_field": "",  # empty
            "missing_in_other": "value",
            "keywords": ["Keyword1", "Keyword2"],
            "parties": ["a", "b"],
        }
        entry2 = {
            "name": "django",  # same
            "version": "3.0",  # same
            "description": "",  # empty
            "uuid": "5678",  # different → excluded
            # "missing_in_other" is missing
            "keywords": ["Keyword1"],
            "parties": ["a", "b"],
        }
        expected = {
            "name": "django",
            "version": "3.0",
            "description": "A web framework",
            "missing_in_other": "value",
            "parties": ["a", "b"],
        }
        self.assertEqual(expected, merge_common_non_empty_values([entry1, entry2]))

    def test_utils_get_cpe_vuln_link(self):
        expected = (
            '<a target="_blank" href="https://nvd.nist.gov/vuln/search/results'
            "?adv_search=true&amp;isCpeNameSearch=true"
            '&amp;query=cpe%3A2.3%3Aa%3Avendor%3Aproduct%3A1.0">cpe:2.3:a:vendor:product:1.0</a>'
        )
        self.assertEqual(expected, get_cpe_vuln_link("cpe:2.3:a:vendor:product:1.0"))

        link = get_cpe_vuln_link("<img src=x onerror=alert(1)>")
        self.assertNotIn("<img", link)
        self.assertIn(">&lt;img src=x onerror=alert(1)&gt;</a>", link)
        self.assertIn("query=%3Cimg+src%3Dx+onerror%3Dalert%281%29%3E", link)

    def test_utils_class_wrap(self):
        self.assertEqual('<div class="width200">&lt;b&gt;</div>', class_wrap("<b>", "width200"))
        self.assertEqual(
            '<div class="width200"><b></div>', class_wrap(mark_safe("<b>"), "width200")
        )

    def test_utils_escape_csv_formula(self):
        inputs = [
            # (value, expected)
            ("=1+1", "'=1+1"),
            ("+1+1", "'+1+1"),
            ("-1+1", "'-1+1"),
            ("@SUM(1)", "'@SUM(1)"),
            ("\t=1+1", "'\t=1+1"),
            ("\r=1+1", "'\r=1+1"),
            ("", ""),
            ("a=1", "a=1"),
            (-1, -1),
            (Decimal("-9.5"), Decimal("-9.5")),
            (None, None),
        ]
        for value, expected in inputs:
            self.assertEqual(expected, escape_csv_formula(value))

    def test_utils_escape_xlsx_control_characters(self):
        inputs = [
            # (value, expected)
            ("", ""),
            ("plain text", "plain text"),
            ("tab\tand\nnewline", "tab\tand\nnewline"),
            ("null\x00character", "null_x0000_character"),
            ("page\x0cbreak", "page_x000C_break"),
            ("unit\x1fseparator", "unit_x001F_separator"),
            ("non\ufffecharacter\uffff", "non_xFFFE_character_xFFFF_"),
            ("literal _x0041_ sequence", "literal _x005F_x0041_ sequence"),
            ("=1+1", "=1+1"),
        ]
        for value, expected in inputs:
            self.assertEqual(expected, escape_xlsx_control_characters(value))

    def test_utils_append_xlsx_row(self):
        inputs = [
            # (value, expected_value, expected_data_type)
            ("=1+1", "=1+1", "s"),
            ("#NULL!", "#NULL!", "s"),
            ("page\x0cbreak\ufffe", "page_x000C_break_xFFFE_", "s"),
            ("line1\r\nline2", "line1\nline2", "s"),
            ("", "", "s"),
            (3, 3, "n"),
            (Decimal("9.5"), Decimal("9.5"), "n"),
            (None, None, "n"),
        ]
        worksheet = Workbook().active
        append_xlsx_row(worksheet, ["header"])
        append_xlsx_row(worksheet, [value for value, *_ in inputs])

        self.assertEqual(2, worksheet.max_row)
        cells = [(cell.value, cell.data_type) for cell in worksheet[2]]
        self.assertEqual([tuple(expected) for _, *expected in inputs], cells)
