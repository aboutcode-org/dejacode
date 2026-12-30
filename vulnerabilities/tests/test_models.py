#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import datetime
import json
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.test import TestCase
from django.utils.timezone import make_aware

from component_catalog.models import Package
from component_catalog.tests import make_component
from component_catalog.tests import make_package
from dejacode_toolkit.vulnerablecode import VulnerableCode
from dje.models import Dataspace
from dje.tests import create_superuser
from product_portfolio.tests import make_product
from product_portfolio.tests import make_product_package
from vulnerabilities.models import Vulnerability
from vulnerabilities.models import VulnerabilityAnalysis
from vulnerabilities.models import get_risk_level
from vulnerabilities.tests import make_vulnerability
from vulnerabilities.tests import make_vulnerability_analysis
from vulnerabilities.triage.engine import apply_preset_for_vulnerabilities
from vulnerabilities.triage.tests import make_analysis_preset


# Command used to regenerate the idna_3.6_response.json test fixture:
# curl -s -X POST "https://public.vulnerablecode.io/api/v3/packages" \
# -H "Content-Type: application/json" \
# -H "User-Agent: VCIO_API_AGENT" \
# -d '{"purls": ["pkg:pypi/idna@3.6"], "details": true}' | jq .
class VulnerabilitiesModelsTestCase(TestCase):
    data = Path(__file__).parent / "data"

    def setUp(self):
        self.dataspace = Dataspace.objects.create(name="nexB")
        self.super_user = create_superuser("super_user", self.dataspace)

    @mock.patch("dejacode_toolkit.vulnerablecode.VulnerableCode.bulk_search_by_purl")
    def test_vulnerability_mixin_get_entry_for_package(self, mock_bulk_search):
        vulnerablecode = VulnerableCode(self.dataspace)
        package1 = make_package(self.dataspace, package_url="pkg:composer/guzzlehttp/psr7@1.9.0")
        response_file = self.data / "vulnerabilities" / "idna_3.6_response.json"
        mock_bulk_search.return_value = json.loads(response_file.read_text())

        affected_by_vulnerabilities = package1.get_entry_for_package(vulnerablecode)
        self.assertEqual(3, len(affected_by_vulnerabilities))
        self.assertEqual("pypa/idna/PYSEC-2024-60", affected_by_vulnerabilities[0]["advisory_uid"])
        self.assertEqual(["pkg:pypi/idna@3.7"], affected_by_vulnerabilities[0]["fixed_by_packages"])

    @mock.patch("vulnerabilities.models.AffectedByVulnerabilityMixin.get_entry_for_package")
    @mock.patch("dejacode_toolkit.vulnerablecode.VulnerableCode.is_configured")
    def test_vulnerability_mixin_get_entry_from_vulnerablecode(
        self, mock_is_configured, mock_get_entry_for_package
    ):
        package1 = make_package(self.dataspace, package_url="pkg:pypi/idna@3.6")
        self.assertIsNone(package1.get_entry_from_vulnerablecode())

        mock_get_entry_for_package.return_value = None
        self.dataspace.enable_vulnerablecodedb_access = True
        self.dataspace.save()
        mock_is_configured.return_value = True
        package1.get_entry_from_vulnerablecode()
        mock_get_entry_for_package.assert_called_once()

    @mock.patch("dejacode_toolkit.vulnerablecode.VulnerableCode.bulk_search_by_purl")
    @mock.patch("dejacode_toolkit.vulnerablecode.VulnerableCode.is_configured")
    def test_vulnerability_mixin_fetch_vulnerabilities(self, mock_is_configured, mock_bulk_search):
        mock_is_configured.return_value = True
        self.dataspace.enable_vulnerablecodedb_access = True
        self.dataspace.save()
        response_file = self.data / "vulnerabilities" / "idna_3.6_response.json"
        mock_bulk_search.return_value = json.loads(response_file.read_text())

        package1 = make_package(self.dataspace, package_url="pkg:pypi/idna@3.6")
        package1.fetch_vulnerabilities()

        self.assertEqual(3, Vulnerability.objects.scope(self.dataspace).count())
        self.assertEqual(3, package1.affected_by_vulnerabilities.count())
        vulnerability = package1.affected_by_vulnerabilities.filter(
            advisory_uid="pypa/idna/PYSEC-2024-60"
        ).get()
        self.assertEqual("PYSEC-2024-60", vulnerability.advisory_id)
        self.assertEqual(["pkg:pypi/idna@3.7"], vulnerability.fixed_by_packages)

        # This code path (single-package fetch) does not go through
        # vulnerabilities.fetch.process_vc_entry, so the purl-level fields are not set.
        package1.refresh_from_db()
        self.assertEqual("", package1.next_non_vulnerable_version)
        self.assertEqual("", package1.latest_non_vulnerable_version)

    @mock.patch("dejacode_toolkit.vulnerablecode.VulnerableCode.bulk_search_by_purl")
    @mock.patch("dejacode_toolkit.vulnerablecode.VulnerableCode.is_configured")
    def test_vulnerability_mixin_fetch_vulnerabilities_updates_imported_advisory(
        self, mock_is_configured, mock_bulk_search
    ):
        mock_is_configured.return_value = True
        self.dataspace.enable_vulnerablecodedb_access = True
        self.dataspace.save()
        response_file = self.data / "vulnerabilities" / "idna_3.6_response.json"
        mock_bulk_search.return_value = json.loads(response_file.read_text())
        imported_vulnerability = make_vulnerability(
            self.dataspace,
            advisory_id="PYSEC-2024-60",
            advisory_uid="pypa/idna/PYSEC-2024-60",
            risk_score=None,
        )

        package1 = make_package(self.dataspace, package_url="pkg:pypi/idna@3.6")
        package1.fetch_vulnerabilities()

        imported_vulnerability.refresh_from_db()
        self.assertEqual(Decimal("3.4"), imported_vulnerability.risk_score)
        package1.refresh_from_db()
        self.assertEqual(Decimal("3.4"), package1.risk_score)

    @mock.patch("vulnerabilities.models.AffectedByVulnerabilityMixin.get_entry_from_vulnerablecode")
    def test_vulnerability_mixin_fetch_vulnerabilities_removes_withdrawn_advisories(
        self, mock_get_entry
    ):
        package1 = make_package(self.dataspace, package_url="pkg:pypi/idna@3.6")
        product1 = make_product(self.dataspace, inventory=[package1])
        package1.create_vulnerabilities([{"advisory_uid": "sbom/VCID-0001", "risk_score": 1.0}])
        mock_get_entry.return_value = [
            {"advisory_uid": "VCID-0001", "risk_score": 5.0},
            {"advisory_uid": "VCID-0002", "risk_score": 8.0},
        ]
        package1.fetch_vulnerabilities()
        self.assertEqual(3, package1.affected_by_vulnerabilities.count())
        self.assertEqual("8.0", str(package1.risk_score))

        # None when the package is unknown to VulnerableCode: the links are kept.
        mock_get_entry.return_value = None
        package1.fetch_vulnerabilities()
        self.assertEqual(3, package1.affected_by_vulnerabilities.count())

        mock_get_entry.return_value = [{"advisory_uid": "VCID-0001", "risk_score": 5.0}]
        package1.fetch_vulnerabilities()
        self.assertEqual(2, package1.affected_by_vulnerabilities.count())
        self.assertEqual("5.0", str(package1.risk_score))

        # Also declared by an import: kept when VulnerableCode no longer reports it.
        package1.create_vulnerabilities([{"advisory_uid": "VCID-0001"}])
        mock_get_entry.return_value = []
        package1.fetch_vulnerabilities()
        advisory_uids = package1.affected_by_vulnerabilities.values_list("advisory_uid", flat=True)
        self.assertEqual(["VCID-0001", "sbom/VCID-0001"], sorted(advisory_uids))
        self.assertEqual("5.0", str(package1.risk_score))
        self.assertEqual("5.0", str(product1.productpackages.get().weighted_risk_score))

    def test_vulnerability_mixin_create_vulnerabilities(self):
        response_file = self.data / "vulnerabilities" / "idna_3.6_response.json"
        response_json = json.loads(response_file.read_text())
        vulnerabilities_data = response_json["results"][0]["affected_by_vulnerabilities"]
        vulnerabilities_data.append({"advisory_uid": "VCID-0002", "risk_score": 5.0})

        package1 = make_package(self.dataspace, package_url="pkg:pypi/idna@3.6")
        product1 = make_product(self.dataspace, inventory=[package1])
        package1.create_vulnerabilities(vulnerabilities_data)

        self.assertEqual(4, Vulnerability.objects.scope(self.dataspace).count())
        self.assertEqual("5.0", str(package1.risk_score))
        self.assertEqual("5.0", str(product1.productpackages.get().weighted_risk_score))

    def test_vulnerability_mixin_update_risk_score(self):
        package1 = make_package(self.dataspace)

        # Test with no vulnerabilities
        package1.update_risk_score()
        self.assertIsNone(package1.risk_score)

        # Test with one vulnerability with risk score
        vulnerability1 = make_vulnerability(dataspace=self.dataspace, risk_score=7.5)
        vulnerability1.add_affected(package1)
        package1.update_risk_score()
        self.assertEqual("7.5", str(package1.risk_score))

        # Test with multiple vulnerabilities, should use max
        vulnerability2 = make_vulnerability(dataspace=self.dataspace, risk_score=9.2)
        vulnerability2.add_affected(package1)
        package1.update_risk_score()
        self.assertEqual("9.2", str(package1.risk_score))

        # Test with vulnerability with lower risk score, should keep max
        vulnerability3 = make_vulnerability(dataspace=self.dataspace, risk_score=3.1)
        vulnerability3.add_affected(package1)
        package1.update_risk_score()
        self.assertEqual("9.2", str(package1.risk_score))

        # Test with all vulnerabilities having NULL risk scores
        package2 = make_package(self.dataspace)
        vulnerability4 = make_vulnerability(dataspace=self.dataspace, risk_score=None)
        vulnerability5 = make_vulnerability(dataspace=self.dataspace, risk_score=None)
        vulnerability4.add_affected(package2)
        vulnerability5.add_affected(package2)
        package2.update_risk_score()
        self.assertIsNone(package2.risk_score)

    def test_vulnerability_mixin_add_affected_by(self):
        package1 = make_package(self.dataspace)

        vulnerability1 = make_vulnerability(self.dataspace, risk_score=1.0)
        vulnerability2 = make_vulnerability(self.dataspace, risk_score=10.0)
        vulnerability3 = make_vulnerability(self.dataspace, risk_score=5.0)

        package1.add_affected_by(vulnerability1)
        package1.refresh_from_db()
        self.assertEqual("1.0", str(package1.risk_score))

        package1.add_affected_by(vulnerability2)
        package1.refresh_from_db()
        self.assertEqual("10.0", str(package1.risk_score))

        package1.add_affected_by(vulnerability3)
        package1.refresh_from_db()
        self.assertEqual("10.0", str(package1.risk_score))

        self.assertEqual(package1, vulnerability1.affected_packages.get())
        self.assertEqual(package1, vulnerability2.affected_packages.get())
        self.assertEqual(package1, vulnerability3.affected_packages.get())
        self.assertEqual(3, package1.affected_by_vulnerabilities.count())

        # update_score=False must not trigger risk score recalculation
        package2 = make_package(self.dataspace)
        vulnerability4 = make_vulnerability(self.dataspace, risk_score=9.9)
        package2.add_affected_by(vulnerability4, update_score=False)
        package2.refresh_from_db()
        self.assertIsNone(package2.risk_score)
        self.assertEqual(1, package2.affected_by_vulnerabilities.count())

    def test_vulnerability_model_affected_packages_m2m(self):
        package1 = make_package(self.dataspace)
        vulnerability1 = make_vulnerability(dataspace=self.dataspace, affecting=package1)
        self.assertEqual(package1, vulnerability1.affected_packages.get())
        self.assertEqual(vulnerability1, package1.affected_by_vulnerabilities.get())

    def test_vulnerability_model_affected_by_vulnerability_relationship_delete(self):
        package1 = make_package(self.dataspace)
        vulnerability1 = make_vulnerability(dataspace=self.dataspace, affecting=package1)
        package1.delete()
        self.assertEqual(vulnerability1, Vulnerability.objects.get())
        self.assertEqual(0, Package.objects.count())

        package1 = make_package(self.dataspace)
        vulnerability1.add_affected(package1)
        vulnerability1.delete()
        self.assertEqual(package1, Package.objects.get())
        self.assertEqual(0, Vulnerability.objects.count())

    def test_vulnerability_model_add_affected(self):
        vulnerability1 = make_vulnerability(dataspace=self.dataspace)
        package1 = make_package(self.dataspace)
        package2 = make_package(self.dataspace)
        vulnerability1.add_affected(package1)
        vulnerability1.add_affected([package2])
        self.assertEqual(2, vulnerability1.affected_packages.count())

        vulnerability2 = make_vulnerability(dataspace=self.dataspace)
        component1 = make_component(self.dataspace)
        vulnerability2.add_affected([component1, package1])
        self.assertQuerySetEqual(vulnerability2.affected_packages.all(), [package1])
        self.assertQuerySetEqual(vulnerability2.affected_components.all(), [component1])

    def test_vulnerability_model_fixed_by_packages_count_generated_field(self):
        vulnerability1 = make_vulnerability(dataspace=self.dataspace)
        self.assertEqual(0, vulnerability1.fixed_by_packages_count)

        vulnerability1.fixed_by_packages = [
            "pkg:pypi/gitpython@3.1.41",
            "pkg:pypi/gitpython@3.2",
        ]
        vulnerability1.save()
        vulnerability1.refresh_from_db()
        self.assertEqual(2, vulnerability1.fixed_by_packages_count)

    def test_vulnerability_model_create_from_data(self):
        package1 = make_package(self.dataspace)
        vulnerability_data = {
            "advisory_id": "GHSA-7h2j-956f-4vf2",
            "advisory_uid": "github_osv/GHSA-7h2j-956f-4vf2",
            "aliases": ["CVE-2026-25547"],
            "summary": "@isaacs/brace-expansion has Uncontrolled Resource Consumption",
            "weighted_severity": 7.8,
            "exploitability": 0.5,
            "risk_score": 3.9,
            "resource_url": "http://vulnerablecode.io/.../GHSA-7h2j-956f-4vf2",
            "ssvc_trees": [{"id": "tree1", "value": "Attend"}],
        }

        vulnerability1 = Vulnerability.create_from_data(
            dataspace=self.dataspace,
            data=vulnerability_data,
            affecting=package1,
        )
        self.assertEqual(vulnerability_data["advisory_uid"], vulnerability1.advisory_uid)
        self.assertEqual(vulnerability_data["summary"], vulnerability1.summary)
        self.assertEqual(vulnerability_data["aliases"], vulnerability1.aliases)
        self.assertEqual(vulnerability_data["resource_url"], vulnerability1.resource_url)
        self.assertEqual(vulnerability_data["ssvc_trees"], vulnerability1.ssvc_trees)
        self.assertQuerySetEqual(vulnerability1.affected_packages.all(), [package1])

    def test_vulnerability_model_get_or_create_from_data(self):
        vulnerability_data = {
            "id": "ID-q4q6-yfng-aaag",
            "summary": "In Django 3.2 before 3.2.25, 4.2 before 4.2.11, and 5.0.",
        }

        vulnerability1 = Vulnerability.get_or_create_from_data(
            dataspace=self.dataspace,
            data=vulnerability_data,
        )
        self.assertEqual(vulnerability_data["id"], vulnerability1.advisory_uid)
        self.assertEqual(vulnerability_data["id"], vulnerability1.advisory_id)
        self.assertEqual(vulnerability_data["summary"], vulnerability1.summary)

        vulnerability_data["advisory_uid"] = vulnerability1.advisory_uid
        vulnerability2 = Vulnerability.get_or_create_from_data(
            dataspace=self.dataspace,
            data=vulnerability_data,
        )
        self.assertEqual(vulnerability1.id, vulnerability2.id)

    def test_vulnerability_model_queryset_count_methods(self):
        package1 = make_package(self.dataspace)
        package2 = make_package(self.dataspace)
        vulnerability1 = make_vulnerability(dataspace=self.dataspace)
        vulnerability1.add_affected([package1, package2])
        make_product(self.dataspace, inventory=[package1, package2])

        qs = (
            Vulnerability.objects.scope(self.dataspace)
            .with_affected_products_count()
            .with_affected_packages_count()
        )
        self.assertEqual(2, qs[0].affected_packages_count)
        self.assertEqual(1, qs[0].affected_products_count)

    def test_vulnerability_model_queryset_added_or_updated_today(self):
        base_qs = Vulnerability.objects.scope(self.dataspace)

        vulnerability1 = make_vulnerability(dataspace=self.dataspace)
        self.assertEqual(1, base_qs.added_or_updated_today().count())

        older_date = make_aware(datetime.datetime(2018, 6, 21, 3, 38, 24, 139528))
        vulnerability1.raw_update(last_modified_date=older_date)
        self.assertEqual(0, base_qs.added_or_updated_today().count())

    def test_vulnerability_model_as_cyclonedx(self):
        response_file = self.data / "vulnerabilities" / "idna_3.6_response.json"
        json_data = json.loads(response_file.read_text())
        affected_by_vulnerabilities = json_data["results"][0]["affected_by_vulnerabilities"]
        vulnerability1 = Vulnerability.create_from_data(
            dataspace=self.dataspace,
            data=affected_by_vulnerabilities[0],
        )
        package1 = make_package(
            self.dataspace,
            package_url="pkg:type/name@1.9.0",
            uuid="dd0afd00-89bd-46d6-b1f0-57b553c44d32",
        )

        vulnerability1_as_cdx = vulnerability1.as_cyclonedx(affected_instances=[package1])
        as_dict = json.loads(vulnerability1_as_cdx.as_json())
        as_dict.pop("ratings", None)  # The sorting is inconsistent
        results = json.dumps(as_dict, indent=2)

        expected_location = self.data / "vulnerabilities" / "idna_3.6_as_cyclonedx.json"
        # Uncomment to regen the expected results
        # if True:
        #     expected_location.write_text(results)

        self.assertJSONEqual(results, expected_location.read_text())

        product1 = make_product(self.dataspace)
        product_package1 = make_product_package(product1, package=package1)
        analysis1 = make_vulnerability_analysis(product_package1, vulnerability1)
        vulnerability1_as_cdx = vulnerability1.as_cyclonedx(
            affected_instances=[package1], analysis=analysis1
        )
        as_dict = json.loads(vulnerability1_as_cdx.as_json())
        expected = {
            "detail": "detail",
            "justification": "code_not_present",
            "response": ["can_not_fix", "rollback"],
            "state": "resolved",
        }
        self.assertEqual(expected, as_dict["analysis"])

    def test_vulnerability_model_as_cyclonedx_is_reachable_property(self):
        vulnerability = make_vulnerability(self.dataspace)
        package = make_package(self.dataspace)
        product_package = make_product_package(make_product(self.dataspace), package=package)

        def make_analysis(is_reachable):
            return VulnerabilityAnalysis(
                product_package=product_package,
                vulnerability=vulnerability,
                dataspace=self.dataspace,
                state=VulnerabilityAnalysis.State.IN_TRIAGE,
                is_reachable=is_reachable,
            )

        cdx = vulnerability.as_cyclonedx(affected_instances=[package], analysis=make_analysis(True))
        as_dict = json.loads(cdx.as_json())
        self.assertEqual(
            [{"name": "aboutcode:is_reachable", "value": "true"}], as_dict["properties"]
        )

        cdx = vulnerability.as_cyclonedx(
            affected_instances=[package], analysis=make_analysis(False)
        )
        as_dict = json.loads(cdx.as_json())
        self.assertEqual(
            [{"name": "aboutcode:is_reachable", "value": "false"}], as_dict["properties"]
        )

        cdx = vulnerability.as_cyclonedx(affected_instances=[package], analysis=make_analysis(None))
        as_dict = json.loads(cdx.as_json())
        self.assertNotIn("properties", as_dict)

    def test_vulnerability_model_vulnerability_analysis_save(self):
        vulnerability1 = make_vulnerability(dataspace=self.dataspace)
        product_package1 = make_product_package(make_product(self.dataspace))

        analysis = VulnerabilityAnalysis(
            product_package=product_package1,
            vulnerability=vulnerability1,
            dataspace=self.dataspace,
            state=VulnerabilityAnalysis.State.RESOLVED,
        )
        analysis.save()

        # Refresh from db
        analysis = VulnerabilityAnalysis.objects.get(pk=analysis.pk)
        self.assertEqual(vulnerability1, analysis.vulnerability)
        self.assertEqual(product_package1, analysis.product_package)
        self.assertEqual(product_package1.product, analysis.product)
        self.assertEqual(product_package1.package, analysis.package)
        self.assertEqual(VulnerabilityAnalysis.State.RESOLVED, analysis.state)

    def test_vulnerability_model_vulnerability_propagate(self):
        vulnerability1 = make_vulnerability(dataspace=self.dataspace)
        product_package1 = make_product_package(make_product(self.dataspace))
        analysis1 = make_vulnerability_analysis(product_package1, vulnerability1)

        product2 = make_product(self.dataspace)
        new_analysis = analysis1.propagate(product2.uuid, self.super_user)
        self.assertIsNone(new_analysis)

        new_product_package = make_product_package(product2, package=product_package1.package)
        new_analysis = analysis1.propagate(product2.uuid, self.super_user)
        self.assertIsNotNone(new_analysis)
        self.assertNotEqual(analysis1.pk, new_analysis.pk)
        self.assertEqual(vulnerability1, new_analysis.vulnerability)
        self.assertEqual(new_product_package, new_analysis.product_package)
        self.assertEqual(product2, new_analysis.product)
        self.assertEqual(new_product_package.package, new_analysis.package)
        self.assertEqual(self.super_user, new_analysis.created_by)
        self.assertEqual(self.super_user, new_analysis.last_modified_by)
        self.assertEqual(analysis1.state, new_analysis.state)
        self.assertEqual(analysis1.justification, new_analysis.justification)
        self.assertEqual(analysis1.detail, new_analysis.detail)
        self.assertEqual(analysis1.responses, new_analysis.responses)

        # Update
        analysis1.update(state=VulnerabilityAnalysis.State.EXPLOITABLE)
        new_analysis = analysis1.propagate(product2.uuid, self.super_user)
        self.assertEqual(VulnerabilityAnalysis.State.EXPLOITABLE, new_analysis.state)

    def test_vulnerability_model_vulnerability_propagate_clears_applied_by_preset(self):
        product_package1 = make_product_package(make_product(self.dataspace))
        package = product_package1.package
        vulnerability1 = make_vulnerability(dataspace=self.dataspace, affecting=package)
        analysis1 = make_vulnerability_analysis(
            product_package1, vulnerability1, state=VulnerabilityAnalysis.State.EXPLOITABLE
        )

        product2 = make_product(self.dataspace)
        make_product_package(product2, package=package)
        preset = make_analysis_preset(self.dataspace)
        apply_preset_for_vulnerabilities(preset, product2, [vulnerability1.pk])
        target_analysis = VulnerabilityAnalysis.objects.get(product=product2)
        self.assertEqual(preset, target_analysis.applied_by_preset)

        propagated_analysis = analysis1.propagate(product2.uuid, self.super_user)
        self.assertEqual(target_analysis.pk, propagated_analysis.pk)
        propagated_analysis.refresh_from_db()
        self.assertIsNone(propagated_analysis.applied_by_preset)
        self.assertEqual(self.super_user, propagated_analysis.last_modified_by)

        # The propagated analysis is now user-owned: triage leaves it untouched.
        apply_preset_for_vulnerabilities(preset, product2, [vulnerability1.pk])
        propagated_analysis.refresh_from_db()
        self.assertEqual(VulnerabilityAnalysis.State.EXPLOITABLE, propagated_analysis.state)

    def test_vulnerability_model_vulnerability_propagate_clears_empty_fields(self):
        product_package1 = make_product_package(make_product(self.dataspace))
        vulnerability1 = make_vulnerability(dataspace=self.dataspace)
        analysis1 = make_vulnerability_analysis(
            product_package1, vulnerability1, responses=None, is_reachable=None
        )

        product2 = make_product(self.dataspace)
        product_package2 = make_product_package(product2, package=product_package1.package)
        make_vulnerability_analysis(
            product_package2,
            vulnerability1,
            responses=[VulnerabilityAnalysis.Response.WILL_NOT_FIX],
            is_reachable=False,
        )

        propagated_analysis = analysis1.propagate(product2.uuid, self.super_user)
        propagated_analysis.refresh_from_db()
        self.assertIsNone(propagated_analysis.responses)
        self.assertIsNone(propagated_analysis.is_reachable)

    def test_vulnerability_model_get_risk_level(self):
        self.assertEqual("", get_risk_level(None))
        self.assertEqual("", get_risk_level(0.0))
        self.assertEqual("low", get_risk_level(0.1))
        self.assertEqual("low", get_risk_level(2.9))
        self.assertEqual("medium", get_risk_level(3.0))
        self.assertEqual("medium", get_risk_level(5.9))
        self.assertEqual("high", get_risk_level(6.0))
        self.assertEqual("high", get_risk_level(7.9))
        self.assertEqual("critical", get_risk_level(8.0))
        self.assertEqual("critical", get_risk_level(10.0))
        self.assertEqual("", get_risk_level(10.1))
        self.assertEqual("high", get_risk_level("7.5"))

    def test_vulnerability_model_risk_level_generated_field(self):
        vulnerability1 = make_vulnerability(dataspace=self.dataspace, risk_score=None)
        self.assertEqual("", vulnerability1.risk_level)

        vulnerability1.risk_score = 0.0
        vulnerability1.save()
        vulnerability1.refresh_from_db()
        self.assertEqual("", vulnerability1.risk_level)

        vulnerability1.risk_score = 0.1
        vulnerability1.save()
        vulnerability1.refresh_from_db()
        self.assertEqual("low", vulnerability1.risk_level)

        vulnerability1.risk_score = 2.9
        vulnerability1.save()
        vulnerability1.refresh_from_db()
        self.assertEqual("low", vulnerability1.risk_level)

        vulnerability1.risk_score = 3.0
        vulnerability1.save()
        vulnerability1.refresh_from_db()
        self.assertEqual("medium", vulnerability1.risk_level)

        vulnerability1.risk_score = 5.9
        vulnerability1.save()
        vulnerability1.refresh_from_db()
        self.assertEqual("medium", vulnerability1.risk_level)

        vulnerability1.risk_score = 6.0
        vulnerability1.save()
        vulnerability1.refresh_from_db()
        self.assertEqual("high", vulnerability1.risk_level)

        vulnerability1.risk_score = 7.9
        vulnerability1.save()
        vulnerability1.refresh_from_db()
        self.assertEqual("high", vulnerability1.risk_level)

        vulnerability1.risk_score = 8.0
        vulnerability1.save()
        vulnerability1.refresh_from_db()
        self.assertEqual("critical", vulnerability1.risk_level)

        vulnerability1.risk_score = 10.0
        vulnerability1.save()
        vulnerability1.refresh_from_db()
        self.assertEqual("critical", vulnerability1.risk_level)

    def test_vulnerability_highest_ssvc_decision(self):
        vulnerability1 = make_vulnerability(self.dataspace)
        self.assertIsNone(vulnerability1.highest_ssvc_decision)

        vulnerability1.ssvc_trees = [{"decision": "Track"}]
        self.assertEqual("Track", vulnerability1.highest_ssvc_decision)

        vulnerability1.ssvc_trees = [{"decision": "Track"}, {"decision": "Act"}]
        self.assertEqual("Act", vulnerability1.highest_ssvc_decision)

        vulnerability1.ssvc_trees = [{"decision": "Attend"}, {"decision": "Track*"}]
        self.assertEqual("Attend", vulnerability1.highest_ssvc_decision)

    def test_vulnerability_curating_advisory_links(self):
        vulnerability1 = make_vulnerability(self.dataspace)
        self.assertEqual([], vulnerability1.curating_advisory_links)

        vulnerability1.curating_advisories = [
            "https://vcio/advisories/nvd_importer/CVE-2024-0001/",
            "https://vcio/advisories/gitlab/pypi/idna/CVE-2026-45409",
        ]
        expected = [
            ("https://vcio/advisories/nvd_importer/CVE-2024-0001/", "nvd_importer/CVE-2024-0001"),
            (
                "https://vcio/advisories/gitlab/pypi/idna/CVE-2026-45409",
                "gitlab/pypi/idna/CVE-2026-45409",
            ),
        ]
        self.assertEqual(expected, vulnerability1.curating_advisory_links)
