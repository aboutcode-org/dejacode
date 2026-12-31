#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

from collections import Counter

from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.urls import reverse

import django_filters
from rest_framework import permissions
from rest_framework import serializers
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import SAFE_METHODS
from rest_framework.response import Response

from component_catalog.api import KeywordsField
from component_catalog.api import PackageEmbeddedSerializer
from component_catalog.api import ScanCodeUnavailable
from component_catalog.api import ValidateLicenseExpressionMixin
from component_catalog.filters import IsVulnerableFilter
from component_catalog.license_expression_dje import clean_related_expression
from dejacode_toolkit.scancodeio import ScanCodeIO
from dje.api import AboutCodeFilesActionMixin
from dje.api import CreateRetrieveUpdateListViewSet
from dje.api import CycloneDXSOMActionMixin
from dje.api import DataspacedAPIFilterSet
from dje.api import DataspacedHyperlinkedRelatedField
from dje.api import DataspacedSerializer
from dje.api import DataspacedSlugRelatedField
from dje.api import NameVersionHyperlinkedRelatedField
from dje.api import ProductRelatedViewSet
from dje.api import SPDXDocumentActionMixin
from dje.api_permissions import ObjectPermissionsMixin
from dje.filters import LastModifiedDateFilter
from dje.filters import MultipleCharFilter
from dje.filters import MultipleUUIDFilter
from dje.filters import NameVersionFilter
from dje.permissions import assign_all_object_permissions
from dje.views import SendAboutFilesMixin
from product_portfolio.filters import ComponentCompletenessAPIFilter
from product_portfolio.forms import ImportFromScanForm
from product_portfolio.forms import ImportManifestsForm
from product_portfolio.forms import LoadSBOMsForm
from product_portfolio.forms import ProductCloneForm
from product_portfolio.forms import PullProjectDataForm
from product_portfolio.models import CodebaseResource
from product_portfolio.models import Product
from product_portfolio.models import ProductComponent
from product_portfolio.models import ProductDependency
from product_portfolio.models import ProductPackage
from product_portfolio.models import ProductPolicyViolation
from product_portfolio.models import ScanCodeProject
from vulnerabilities.api import VulnerabilityAnalysisSerializer
from vulnerabilities.triage.engine import delete_triage_records_for_assignment
from vulnerabilities.triage.engine import reevaluate_product_rulesets
from vulnerabilities.triage.models import ProductTriageRuleset
from vulnerabilities.triage.models import TriageRecord
from vulnerabilities.triage.models import TriageRuleset

base_extra_kwargs = {
    "licenses": {
        "view_name": "api_v2:license-detail",
        "lookup_field": "uuid",
    },
    "component": {
        "view_name": "api_v2:component-detail",
        "lookup_field": "uuid",
    },
    "components": {
        "view_name": "api_v2:component-detail",
        "lookup_field": "uuid",
    },
    "package": {
        "view_name": "api_v2:package-detail",
        "lookup_field": "uuid",
    },
    "packages": {
        "view_name": "api_v2:package-detail",
        "lookup_field": "uuid",
    },
    "product": {
        "view_name": "api_v2:product-detail",
        "lookup_field": "uuid",
    },
    "product_component": {
        "view_name": "api_v2:productcomponent-detail",
        "lookup_field": "uuid",
    },
    "product_package": {
        "view_name": "api_v2:productpackage-detail",
        "lookup_field": "uuid",
    },
}


class ProductSerializer(ValidateLicenseExpressionMixin, DataspacedSerializer):
    display_name = serializers.ReadOnlyField(source="__str__")
    absolute_url = serializers.SerializerMethodField()
    owner = DataspacedHyperlinkedRelatedField(
        view_name="api_v2:owner-detail",
        lookup_field="uuid",
        allow_null=True,
        required=False,
        html_cutoff=10,
        slug_field="name",
    )
    configuration_status = DataspacedSlugRelatedField(
        slug_field="label",
        allow_null=True,
        required=False,
    )
    keywords = KeywordsField(
        required=False,
    )
    vulnerability_analyses = VulnerabilityAnalysisSerializer(
        read_only=True,
        many=True,
    )

    class Meta:
        model = Product
        fields = (
            "display_name",
            "api_url",
            "absolute_url",
            "uuid",
            "name",
            "version",
            "owner",
            "configuration_status",
            "license_expression",
            "licenses",
            "components",
            "packages",
            "vulnerability_analyses",
            "keywords",
            "release_date",
            "description",
            "copyright",
            "contact",
            "homepage_url",
            "vcs_url",
            "code_view_url",
            "bug_tracking_url",
            "primary_language",
            "admin_notes",
            "notice_text",
            "vulnerabilities_risk_threshold",
            "created_date",
            "last_modified_date",
        )
        extra_kwargs = {
            **base_extra_kwargs,
            "api_url": {
                "view_name": "api_v2:product-detail",
                "lookup_field": "uuid",
            },
        }


class ProductFilterSet(DataspacedAPIFilterSet):
    id = django_filters.NumberFilter(
        help_text="Exact id.",
    )
    uuid = MultipleUUIDFilter()
    name = MultipleCharFilter(
        help_text="Exact name. Multi-value supported.",
    )
    version = django_filters.CharFilter(
        help_text="Exact version.",
    )
    version__lt = django_filters.CharFilter(
        field_name="version",
        lookup_expr="lt",
        help_text="Version is lower than.",
    )
    version__gt = django_filters.CharFilter(
        field_name="version",
        lookup_expr="gt",
        help_text="Version is greater than.",
    )
    primary_language = django_filters.CharFilter(
        help_text="Exact primary language.",
    )
    owner = MultipleCharFilter(
        field_name="owner__name",
        help_text="Exact owner name. Multi-value supported.",
    )
    configuration_status = django_filters.CharFilter(
        field_name="configuration_status__label",
        help_text="Exact configuration status label.",
    )
    license_expression = django_filters.CharFilter(
        lookup_expr="icontains",
        help_text="License expression contains (case-insensitive).",
    )
    keywords = django_filters.CharFilter(
        lookup_expr="icontains",
        help_text="Keyword label contains (case-insensitive)",
    )
    last_modified_date = LastModifiedDateFilter()
    is_vulnerable = IsVulnerableFilter(
        field_name="packages__affected_by_vulnerabilities",
    )
    affected_by = django_filters.CharFilter(
        field_name="packages__affected_by_vulnerabilities__advisory_id",
        label="Affected by (advisory_id)",
    )
    has_reachable_vulnerability = django_filters.BooleanFilter(
        field_name="vulnerability_analyses__is_reachable",
        label="Has reachable vulnerability",
        distinct=True,
    )

    class Meta:
        model = Product
        fields = (
            # id is required for the add_to_product feature
            "id",
            "uuid",
            "name",
            "version",
            "version__lt",
            "version__gt",
            "primary_language",
            "owner",
            "configuration_status",
            "license_expression",
            "last_modified_date",
            "is_vulnerable",
            "affected_by",
            "has_reachable_vulnerability",
        )


class LoadSBOMsFormSerializer(serializers.Serializer):
    """Serializer equivalent of LoadSBOMsForm, used for API documentation."""

    input_file = serializers.FileField(
        required=True,
        help_text=LoadSBOMsForm.base_fields["input_file"].label,
    )
    infer_download_urls = serializers.BooleanField(
        required=False,
        initial=True,
        default=True,
        help_text=LoadSBOMsForm.base_fields["infer_download_urls"].help_text,
    )
    update_existing_packages = serializers.BooleanField(
        required=False,
        default=False,
        help_text=LoadSBOMsForm.base_fields["update_existing_packages"].help_text,
    )
    scan_all_packages = serializers.BooleanField(
        required=False,
        default=False,
        help_text=LoadSBOMsForm.base_fields["scan_all_packages"].help_text,
    )
    create_dependencies = serializers.BooleanField(
        required=False,
        default=False,
        help_text=LoadSBOMsForm.base_fields["create_dependencies"].help_text,
    )
    improve_packages_from_purldb = serializers.BooleanField(
        required=False,
        default=False,
        help_text=LoadSBOMsForm.base_fields["improve_packages_from_purldb"].help_text,
    )


class ImportManifestsFormSerializer(serializers.Serializer):
    """Serializer equivalent of ImportManifestsForm, used for API documentation."""

    input_file = serializers.FileField(
        required=True,
        help_text=ImportManifestsForm.base_fields["input_file"].label,
    )
    infer_download_urls = serializers.BooleanField(
        required=False,
        initial=True,
        default=True,
        help_text=ImportManifestsForm.base_fields["infer_download_urls"].help_text,
    )
    update_existing_packages = serializers.BooleanField(
        required=False,
        default=False,
        help_text=ImportManifestsForm.base_fields["update_existing_packages"].help_text,
    )
    scan_all_packages = serializers.BooleanField(
        required=False,
        default=False,
        help_text=ImportManifestsForm.base_fields["scan_all_packages"].help_text,
    )
    create_dependencies = serializers.BooleanField(
        required=False,
        default=False,
        help_text=ImportManifestsForm.base_fields["create_dependencies"].help_text,
    )
    improve_packages_from_purldb = serializers.BooleanField(
        required=False,
        default=False,
        help_text=ImportManifestsForm.base_fields["improve_packages_from_purldb"].help_text,
    )


class ImportFromScanSerializer(serializers.Serializer):
    """Serializer equivalent of ImportFromScanForm, used for API documentation."""

    upload_file = serializers.FileField(
        required=True,
    )
    create_codebase_resources = serializers.BooleanField(
        required=False,
        default=False,
        help_text=ImportFromScanForm.base_fields["create_codebase_resources"].help_text,
    )
    create_dependencies = serializers.BooleanField(
        required=False,
        default=False,
        help_text=ImportFromScanForm.base_fields["create_dependencies"].help_text,
    )
    stop_on_error = serializers.BooleanField(
        required=False,
        default=False,
        help_text=ImportFromScanForm.base_fields["stop_on_error"].help_text,
    )


class PullProjectDataSerializer(serializers.Serializer):
    """Serializer equivalent of PullProjectDataForm, used for API documentation."""

    project_name_or_uuid = serializers.CharField(
        required=True,
        help_text=PullProjectDataForm.base_fields["project_name_or_uuid"].label,
    )
    update_existing_packages = serializers.BooleanField(
        required=False,
        default=False,
        help_text=PullProjectDataForm.base_fields["update_existing_packages"].help_text,
    )
    create_dependencies = serializers.BooleanField(
        required=False,
        default=False,
        help_text=PullProjectDataForm.base_fields["create_dependencies"].help_text,
    )


class ScanCodeProjectSerializer(DataspacedSerializer):
    input_filename = serializers.ReadOnlyField(source="input_file_filename")

    class Meta:
        model = ScanCodeProject
        fields = (
            "uuid",
            "type",
            "project_uuid",
            "input_filename",
            "update_existing_packages",
            "scan_all_packages",
            "status",
            "import_log",
            "results",
            "created_date",
            "last_modified_date",
        )


class ProductPolicyViolationSerializer(serializers.ModelSerializer):
    rule_label = serializers.ReadOnlyField()
    rule_description = serializers.ReadOnlyField()
    rule_severity = serializers.ReadOnlyField()

    class Meta:
        model = ProductPolicyViolation
        fields = (
            "rule_type",
            "rule_label",
            "rule_description",
            "rule_severity",
            "violation_count",
            "detected_date",
            "resolved",
            "resolved_date",
        )


class TriageRecordSerializer(serializers.ModelSerializer):
    advisory_id = serializers.ReadOnlyField(source="vulnerability.advisory_id")
    ruleset = serializers.ReadOnlyField(source="ruleset.name")
    request = serializers.StringRelatedField()

    class Meta:
        model = TriageRecord
        fields = (
            "advisory_id",
            "ruleset",
            "recommended_action",
            "matched_rules",
            "request",
            "detected_date",
            "last_checked",
        )


class TriageRulesetAssignmentSerializer(serializers.Serializer):
    uuid = serializers.UUIDField(read_only=True)
    name = serializers.CharField(read_only=True)
    recommended_action = serializers.CharField(read_only=True)
    precedence = serializers.IntegerField(read_only=True)
    assigned = serializers.BooleanField(read_only=True)


class AssignTriageRulesetSerializer(serializers.Serializer):
    ruleset = serializers.UUIDField()
    assigned = serializers.BooleanField()


class ProductScansQuerySerializer(serializers.Serializer):
    summary_only = serializers.BooleanField(
        default=False,
        help_text="Exclude the Packages list from the response.",
    )


def get_package_scan_status(package, scan):
    if not package.download_url:
        return "not_scannable"
    if not scan:
        return "no_scan"
    return ScanCodeIO.get_status_from_scan_results(scan)


def get_package_scan_entry(package, scan, request):
    scan_run = {}
    scan_results_url = None
    if scan:
        scan_run = next(iter(scan.get("runs", [])), {})
        scan_results_path = reverse("api_v2:package-scan-results", args=[package.uuid])
        scan_results_url = request.build_absolute_uri(scan_results_path)

    package_api_path = reverse("api_v2:package-detail", args=[package.uuid])
    return {
        "uuid": str(package.uuid),
        "api_url": request.build_absolute_uri(package_api_path),
        "purl": package.package_url,
        "download_url": package.download_url,
        "scan_status": get_package_scan_status(package, scan),
        "scan_start_date": scan_run.get("task_start_date"),
        "scan_end_date": scan_run.get("task_end_date"),
        "scan_execution_time": scan_run.get("execution_time"),
        "scan_results_url": scan_results_url,
    }


class CanChangeProduct(permissions.BasePermission):
    """Allows the action only if the user has the `change_product` object permission."""

    def has_object_permission(self, request, view, obj):
        return request.user.has_perm("product_portfolio.change_product", obj)


class ProductCloneSerializer(serializers.Serializer):
    name = serializers.CharField(
        required=True,
        help_text=ProductCloneForm.base_fields["name"].help_text,
    )
    version = serializers.CharField(
        required=False,
        allow_blank=True,
        help_text=ProductCloneForm.base_fields["version"].help_text,
    )
    copy_inventory = serializers.BooleanField(
        required=False,
        default=True,
        help_text=str(ProductCloneForm.base_fields["copy_inventory"].label),
    )
    copy_codebase_resources = serializers.BooleanField(
        required=False,
        default=True,
        help_text=str(ProductCloneForm.base_fields["copy_codebase_resources"].label),
    )
    copy_triage_rulesets = serializers.BooleanField(
        required=False,
        default=True,
        help_text=str(ProductCloneForm.base_fields["copy_triage_rulesets"].label),
    )
    copy_object_permissions = serializers.BooleanField(
        required=False,
        default=True,
        help_text=str(ProductCloneForm.base_fields["copy_object_permissions"].label),
    )


class ProductViewSet(
    ObjectPermissionsMixin,
    SendAboutFilesMixin,
    AboutCodeFilesActionMixin,
    SPDXDocumentActionMixin,
    CycloneDXSOMActionMixin,
    CreateRetrieveUpdateListViewSet,
):
    queryset = Product.objects.none()
    serializer_class = ProductSerializer
    filterset_class = ProductFilterSet
    lookup_field = "uuid"
    # `IsAuthenticated` and `DjangoModelPermissions` are the default values
    # set in the `DEFAULT_PERMISSION_CLASSES` settings.
    search_fields = (
        "name",
        "version",
        "copyright",
        "homepage_url",
    )
    search_fields_autocomplete = (
        "name",
        "version",
    )
    ordering_fields = (
        "name",
        "version",
        "configuration_status",
        "license_expression",
        "release_date",
        "copyright",
        "created_date",
        "last_modified_date",
    )

    def get_queryset(self):
        perms = ["view_product"]
        # The permissions action has its own rules, which allow the Product creator.
        if self.request.method not in SAFE_METHODS and self.action != "manage_permissions":
            perms.append("change_product")

        return (
            Product.objects.get_queryset(self.request.user, perms=perms)
            .select_related(
                "owner",
                "configuration_status",
            )
            .prefetch_related(
                "components",
                "packages",
                "licenses",
                "vulnerability_analyses__vulnerability",
                "vulnerability_analyses__product_package",
            )
        )

    def perform_create(self, serializer):
        """Add view/change/delete Object permissions to the Product creator."""
        super().perform_create(serializer)
        assign_all_object_permissions(self.request.user, serializer.instance)

    @action(
        detail=True,
        methods=["post"],
        serializer_class=ProductCloneSerializer,
        permission_classes=[
            permissions.IsAuthenticated,
            permissions.DjangoModelPermissions,
            CanChangeProduct,
        ],
    )
    def clone(self, request, *args, **kwargs):
        """
        Clone this Product into a new one.

        Always copies the base Product fields under the given name/version.
        Optionally copies the inventory (Components, Packages, Dependencies, and
        vulnerability analyses), Codebase resources and deployment links, Vulnerability
        triage rules, and object Permissions,
        depending on the submitted flags (all default to true).
        """
        product = self.get_object()

        clone_serializer = ProductCloneSerializer(data=request.data)
        if not clone_serializer.is_valid():
            return Response(clone_serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        form = ProductCloneForm(
            user=request.user,
            source_product=product,
            data=clone_serializer.validated_data,
        )
        if not form.is_valid():
            return Response(form.errors, status=status.HTTP_400_BAD_REQUEST)

        cloned_product = form.save()
        serializer = ProductSerializer(cloned_product, context=self.get_serializer_context())
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True)
    def imports(self, request, uuid):
        """
        List of Product Imports, including their current status, log, and results.

        Statuses: "submitted", "importing", "success", "failure", "warning".
        """
        product = self.get_object()
        product.synchronize_scancodeio_imports()
        scancode_projects = product.scancodeprojects.all()
        projects_data = ScanCodeProjectSerializer(scancode_projects, many=True).data
        return Response(projects_data)

    @action(detail=True)
    def scans(self, request, uuid):
        """
        Scan status of all the Packages of this Product, with counts by status.

        Statuses: the ScanCode.io run statuses ("not_started", "queued", "running",
        "success", "failure", "stopped", "stale"), "no_scan" for a Package never
        scanned, and "not_scannable" for a Package without a download URL.

        Use `?summary_only=true` to exclude the Packages list.
        """
        query_serializer = ProductScansQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)

        product = self.get_object()
        scancodeio = ScanCodeIO(request.user.dataspace)
        if not scancodeio.is_available():
            raise ScanCodeUnavailable()

        packages = product.packages.all()
        download_urls = [package.download_url for package in packages if package.download_url]
        scans_by_download_url = scancodeio.fetch_scans_by_download_url(download_urls)
        package_scans = [
            get_package_scan_entry(
                package, scans_by_download_url.get(package.download_url), request
            )
            for package in packages
        ]

        scan_statuses = [package_scan["scan_status"] for package_scan in package_scans]
        scans_data = {"status_counts": Counter(scan_statuses)}
        if not query_serializer.validated_data["summary_only"]:
            scans_data["packages"] = package_scans

        return Response(scans_data)

    @action(detail=True, url_path="policy_violations")
    def policy_violations(self, request, uuid):
        """List active policy violations for this product, with rule details and counts."""
        product = self.get_object()
        violations = product.policy_violations.unresolved()
        serializer = ProductPolicyViolationSerializer(violations, many=True)
        return Response(serializer.data)

    @action(detail=True, url_path="triage_records")
    def triage_records(self, request, uuid):
        """List active triage recommendations for this product, one per vulnerability."""
        product = self.get_object()
        records = product.triage_records.highest_precedence().select_related(
            "vulnerability", "ruleset", "request"
        )
        serializer = TriageRecordSerializer(records, many=True)
        return Response(serializer.data)

    @action(
        detail=True,
        methods=["get", "post"],
        url_path="manage_triage_rulesets",
        serializer_class=AssignTriageRulesetSerializer,
    )
    def manage_triage_rulesets(self, request, uuid):
        """
        GET: list every enabled triage ruleset in this product's dataspace, each flagged
        with whether it is currently assigned to this product.

        POST: assign or unassign a single ruleset for this product.
        Body: {"ruleset": "<uuid>", "assigned": true}
        """
        product = self.get_object()

        if request.method == "POST":
            serializer = AssignTriageRulesetSerializer(data=request.data)
            if not serializer.is_valid():
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

            ruleset = get_object_or_404(
                TriageRuleset.objects.scope(product.dataspace).filter(enabled=True),
                uuid=serializer.validated_data["ruleset"],
            )
            assigned = serializer.validated_data["assigned"]

            with transaction.atomic():
                assignment = ProductTriageRuleset.objects.filter(
                    product=product, ruleset=ruleset
                ).first()
                if assigned and not assignment:
                    ProductTriageRuleset.objects.create(
                        product=product, ruleset=ruleset, dataspace=product.dataspace
                    )
                    reevaluate_product_rulesets(product)
                elif not assigned and assignment:
                    assignment.delete()
                    delete_triage_records_for_assignment(ruleset=ruleset, product=product)
                    reevaluate_product_rulesets(product)
            return Response(status=status.HTTP_200_OK)

        assigned_ruleset_ids = set(
            product.product_triage_rulesets.values_list("ruleset_id", flat=True)
        )
        rulesets = TriageRuleset.objects.filter(dataspace=product.dataspace, enabled=True).order_by(
            "-precedence", "name"
        )
        for ruleset in rulesets:
            ruleset.assigned = ruleset.id in assigned_ruleset_ids
        serializer = TriageRulesetAssignmentSerializer(rulesets, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=["post"], serializer_class=LoadSBOMsFormSerializer)
    def load_sboms(self, request, *args, **kwargs):
        """
        Import SBOM.

        DejaCode supports the following SBOM formats:
        * CycloneDX BOM as JSON bom.json and .cdx.json,
        * SPDX document as JSON .spdx.json,
        * AboutCode .ABOUT files,

        Multiple SBOMs: You can provide multiple SBOMs by packaging them into a zip
        archive. DejaCode will process them accordingly.
        """
        product = self.get_object()

        form = LoadSBOMsForm(user=request.user, data=request.POST, files=request.FILES)
        if not form.is_valid():
            return Response(form.errors, status=status.HTTP_400_BAD_REQUEST)

        form.submit(product=product, user=request.user)
        return Response({"status": "SBOM file submitted to ScanCode.io for inspection."})

    @action(detail=True, methods=["post"], serializer_class=ImportManifestsFormSerializer)
    def import_manifests(self, request, *args, **kwargs):
        """
        Import Packages from Manifests.

        Multiple Manifests: You can provide multiple files by packaging them into a zip
        archive. DejaCode will process them accordingly.
        """
        product = self.get_object()

        form = ImportManifestsForm(user=request.user, data=request.POST, files=request.FILES)
        if not form.is_valid():
            return Response(form.errors, status=status.HTTP_400_BAD_REQUEST)

        form.submit(product=product, user=request.user)
        return Response({"status": "Manifest file submitted to ScanCode.io for inspection."})

    @action(detail=True, methods=["post"], serializer_class=ImportFromScanSerializer)
    def import_from_scan(self, request, *args, **kwargs):
        """
        Import the scan results in the Product.

        Upload a ScanCode.io or ScanCode-toolkit JSON output file.
        """
        product = self.get_object()

        form = ImportFromScanForm(user=request.user, data=request.POST, files=request.FILES)
        if not form.is_valid():
            return Response(form.errors, status=status.HTTP_400_BAD_REQUEST)

        try:
            warnings, created_counts = form.save(product=product)
        except ValidationError as error:
            return Response(error.messages, status=status.HTTP_400_BAD_REQUEST)

        if not created_counts:
            msg = "Nothing imported."
        else:
            msg = "Imported from Scan: "
            msg += ", ".join([f"{value} {key}" for key, value in created_counts.items()])
        return Response({"status": msg})

    @action(detail=True, methods=["post"], serializer_class=PullProjectDataSerializer)
    def pull_scancodeio_project_data(self, request, *args, **kwargs):
        """
        Pull data from a ScanCode.io Project to import all its Discovered Packages.
        Imported Packages will be assigned to this Product.
        """
        product = self.get_object()

        form = PullProjectDataForm(data=request.POST)
        if not form.is_valid():
            return Response(form.errors, status=status.HTTP_400_BAD_REQUEST)

        try:
            form.submit(product=product, user=request.user)
        except ValidationError as error:
            return Response(error.messages, status=status.HTTP_400_BAD_REQUEST)

        return Response({"status": "Packages import from ScanCode.io in progress..."})


class BaseProductRelationSerializer(ValidateLicenseExpressionMixin, DataspacedSerializer):
    product = NameVersionHyperlinkedRelatedField(
        view_name="api_v2:product-detail",
        lookup_field="uuid",
        allow_null=False,
        perms=["view_product", "change_product"],
    )
    review_status = DataspacedSlugRelatedField(
        slug_field="label",
        allow_null=True,
        required=False,
    )
    purpose = DataspacedSlugRelatedField(
        slug_field="label",
        allow_null=True,
        required=False,
    )

    def validate(self, attrs):
        """Add support for LicenseChoice to the `license_expression` field validation."""
        attrs = super().validate(attrs)

        related_field = self.Meta.relation_fk_field
        license_expression = attrs.get("license_expression")
        related_object = attrs.get(related_field)

        if license_expression and related_object and related_object.license_expression:
            try:
                expression = clean_related_expression(license_expression, related_object)
            except ValidationError as e:
                errors = {"license_expression": [e.message]}
                raise serializers.ValidationError(errors, code="invalid")
            attrs["license_expression"] = expression

        return attrs


class ProductComponentSerializer(BaseProductRelationSerializer):
    component = NameVersionHyperlinkedRelatedField(
        view_name="api_v2:component-detail",
        lookup_field="uuid",
        allow_null=True,
        required=False,
        # Required to bypass the ('product', 'component') unique_together validation
        # when component value is not provided (custom component)
        default=None,
    )

    class Meta:
        model = ProductComponent
        relation_fk_field = "component"
        fields = (
            "api_url",
            "uuid",
            "product",
            "component",
            "review_status",
            "license_expression",
            "licenses",
            "purpose",
            "notes",
            "is_deployed",
            "is_modified",
            "extra_attribution_text",
            "feature",
            "package_paths",
            "name",
            "version",
            "owner",
            "copyright",
            "homepage_url",
            "download_url",
            "primary_language",
            "reference_notes",
            "issue_ref",
            "created_date",
            "last_modified_date",
        )
        extra_kwargs = {
            **base_extra_kwargs,
            # The `default` value set on the model field is not accounted by DRF
            # https://github.com/encode/django-rest-framework/issues/7469
            "is_deployed": {"default": True},
            "api_url": {
                "view_name": "api_v2:productcomponent-detail",
                "lookup_field": "uuid",
            },
        }


class ProductComponentFilterSet(DataspacedAPIFilterSet):
    uuid = MultipleUUIDFilter()
    product = NameVersionFilter(
        name_field_name="product__name",
        version_field_name="product__version",
    )
    component = NameVersionFilter(
        name_field_name="component__name",
        version_field_name="component__version",
    )
    review_status = django_filters.CharFilter(
        field_name="review_status__label",
        help_text="Exact review status label.",
    )
    purpose = django_filters.CharFilter(
        field_name="purpose__label",
        help_text="Exact purpose label.",
    )
    feature = django_filters.CharFilter(
        help_text="Exact feature label.",
    )
    completeness = ComponentCompletenessAPIFilter(
        label="Component completeness",
        choices=[("catalog", "Catalog"), ("custom", "Custom")],
        help_text='Supported values: "catalog", "custom".',
    )
    last_modified_date = LastModifiedDateFilter()
    is_vulnerable = IsVulnerableFilter(
        field_name="component__affected_by_vulnerabilities",
    )

    class Meta:
        model = ProductComponent
        fields = (
            "uuid",
            "product",
            "component",
            "review_status",
            "purpose",
            "feature",
            "is_deployed",
            "is_modified",
            "completeness",
            "last_modified_date",
            "is_vulnerable",
        )


class ProductRelationViewSet(ProductRelatedViewSet):
    relation_fk_field = None

    def get_queryset(self):
        perms = ["view_product"]
        if self.request.method not in SAFE_METHODS:
            perms.append("change_product")

        return (
            super()
            .get_queryset()
            .select_related(
                f"{self.relation_fk_field}__dataspace",
                "review_status",
                "purpose",
            )
            .prefetch_related(
                "licenses",
                "product",
            )
        )


class ProductComponentViewSet(ProductRelationViewSet):
    relation_fk_field = "component"
    queryset = ProductComponent.objects.none()
    serializer_class = ProductComponentSerializer
    filterset_class = ProductComponentFilterSet
    search_fields = ("notes",)
    ordering_fields = (
        "component",
        "review_status",
        "license_expression",
        "created_date",
        "last_modified_date",
    )


class ProductPackageSerializer(BaseProductRelationSerializer):
    package = DataspacedHyperlinkedRelatedField(
        view_name="api_v2:package-detail",
        lookup_field="uuid",
        allow_null=False,
        required=True,
        html_cutoff=10,
        slug_field="filename",
    )
    package_abcd = PackageEmbeddedSerializer(
        source="package",
        read_only=True,
    )
    vulnerability_analyses = VulnerabilityAnalysisSerializer(
        many=True,
        read_only=True,
        exclude_fields=["product_package"],
    )

    class Meta:
        model = ProductPackage
        relation_fk_field = "package"
        fields = (
            "api_url",
            "uuid",
            "product",
            "package",
            "package_abcd",
            "review_status",
            "license_expression",
            "licenses",
            "purpose",
            "notes",
            "is_deployed",
            "is_modified",
            "extra_attribution_text",
            "feature",
            "package_paths",
            "reference_notes",
            "issue_ref",
            "vulnerability_analyses",
            "created_date",
            "last_modified_date",
        )
        extra_kwargs = {
            **base_extra_kwargs,
            # The `default` value set on the model field is not accounted by DRF
            # https://github.com/encode/django-rest-framework/issues/7469
            "is_deployed": {"default": True},
            "api_url": {
                "view_name": "api_v2:productpackage-detail",
                "lookup_field": "uuid",
            },
        }


class ProductPackageFilterSet(DataspacedAPIFilterSet):
    uuid = MultipleUUIDFilter()
    product = NameVersionFilter(
        name_field_name="product__name",
        version_field_name="product__version",
    )
    package = MultipleUUIDFilter(
        field_name="package__uuid",
    )
    review_status = django_filters.CharFilter(
        field_name="review_status__label",
        help_text="Exact review status label.",
    )
    purpose = django_filters.CharFilter(
        field_name="purpose__label",
        help_text="Exact purpose label.",
    )
    feature = django_filters.CharFilter(
        help_text="Exact feature label.",
    )
    last_modified_date = LastModifiedDateFilter()
    is_vulnerable = IsVulnerableFilter(
        field_name="package__affected_by_vulnerabilities",
    )
    affected_by = django_filters.CharFilter(
        field_name="package__affected_by_vulnerabilities__advisory_id",
        label="Affected by (advisory_id)",
    )
    has_reachable_vulnerability = django_filters.BooleanFilter(
        field_name="vulnerability_analyses__is_reachable",
        label="Has reachable vulnerability",
        distinct=True,
    )

    class Meta:
        model = ProductPackage
        fields = (
            "uuid",
            "product",
            "package",
            "review_status",
            "purpose",
            "feature",
            "last_modified_date",
            "is_vulnerable",
            "affected_by",
            "has_reachable_vulnerability",
        )


class ProductPackageViewSet(ProductRelationViewSet):
    relation_fk_field = "package"
    queryset = ProductPackage.objects.none()
    serializer_class = ProductPackageSerializer
    filterset_class = ProductPackageFilterSet
    search_fields = ("notes",)
    ordering_fields = (
        "package",
        "review_status",
        "license_expression",
        "created_date",
        "last_modified_date",
    )

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .prefetch_related(
                "vulnerability_analyses__vulnerability",
            )
        )


class CodebaseResourceSerializer(DataspacedSerializer):
    product = NameVersionHyperlinkedRelatedField(
        view_name="api_v2:product-detail",
        lookup_field="uuid",
        allow_null=False,
        perms=["view_product", "change_product"],
    )
    deployed_to = DataspacedSlugRelatedField(
        many=True,
        slug_field="path",
        required=False,
    )
    deployed_from = serializers.SerializerMethodField()

    class Meta:
        model = CodebaseResource
        fields = (
            "api_url",
            "uuid",
            "product",
            "path",
            "is_deployment_path",
            "product_component",
            "product_package",
            "additional_details",
            "admin_notes",
            "deployed_to",
            "deployed_from",
            "created_date",
            "last_modified_date",
        )
        extra_kwargs = {
            **base_extra_kwargs,
            "api_url": {
                "view_name": "api_v2:codebaseresource-detail",
                "lookup_field": "uuid",
            },
        }

    def get_deployed_from(self, obj):
        return obj.deployed_from_paths


class CodebaseResourceFilterSet(DataspacedAPIFilterSet):
    uuid = MultipleUUIDFilter()
    product = NameVersionFilter(
        name_field_name="product__name",
        version_field_name="product__version",
    )
    last_modified_date = LastModifiedDateFilter()

    class Meta:
        model = CodebaseResource
        fields = (
            "uuid",
            "product",
            "is_deployment_path",
            "last_modified_date",
        )


class CodebaseResourceViewSet(ProductRelatedViewSet):
    queryset = CodebaseResource.objects.none()
    serializer_class = CodebaseResourceSerializer
    filterset_class = CodebaseResourceFilterSet
    search_fields = ("path",)
    ordering_fields = (
        "path",
        "is_deployment_path",
        "created_date",
        "last_modified_date",
    )

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .select_related(
                "product_component__component",
                "product_package__package",
            )
            .prefetch_related(
                "related_deployed_from__deployed_from",
                # This one is different from the `default_select_prefetch` as its using the m2m
                "deployed_to__deployed_to",
                "product",
            )
        )


class ProductDependencyFilterSet(DataspacedAPIFilterSet):
    uuid = MultipleUUIDFilter()
    product = NameVersionFilter(
        name_field_name="product__name",
        version_field_name="product__version",
    )
    last_modified_date = LastModifiedDateFilter()

    class Meta:
        model = ProductDependency
        fields = (
            "uuid",
            "product",
            "dependency_uid",
            "declared_dependency",
            "scope",
            "datasource_id",
            "is_runtime",
            "is_optional",
            "is_pinned",
            "is_direct",
            "last_modified_date",
        )


class ProductDependencySerializer(DataspacedSerializer):
    product = NameVersionHyperlinkedRelatedField(
        view_name="api_v2:product-detail",
        lookup_field="uuid",
        allow_null=False,
        perms=["view_product", "change_product"],
    )
    for_package = DataspacedHyperlinkedRelatedField(
        view_name="api_v2:package-detail",
        lookup_field="uuid",
        html_cutoff=10,
        slug_field="filename",
    )
    resolved_to_package = DataspacedHyperlinkedRelatedField(
        view_name="api_v2:package-detail",
        lookup_field="uuid",
        html_cutoff=10,
        slug_field="filename",
    )

    class Meta:
        model = ProductDependency
        fields = (
            "api_url",
            "uuid",
            "product",
            "dependency_uid",
            "for_package",
            "resolved_to_package",
            "declared_dependency",
            "extracted_requirement",
            "scope",
            "datasource_id",
            "is_runtime",
            "is_optional",
            "is_pinned",
            "is_direct",
            "created_date",
            "last_modified_date",
        )
        extra_kwargs = {
            **base_extra_kwargs,
            "api_url": {
                "view_name": "api_v2:productdependency-detail",
                "lookup_field": "uuid",
            },
        }


class ProductDependencyViewSet(ProductRelatedViewSet):
    queryset = ProductDependency.objects.none()
    serializer_class = ProductDependencySerializer
    filterset_class = ProductDependencyFilterSet
    search_fields = (
        "for_package__filename",
        "for_package__type",
        "for_package__namespace",
        "for_package__name",
        "for_package__version",
        "resolved_to_package__filename",
        "resolved_to_package__type",
        "resolved_to_package__namespace",
        "resolved_to_package__name",
        "resolved_to_package__version",
    )
    ordering_fields = (
        "for_package",
        "resolved_to_package",
    )

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .select_related(
                "for_package__dataspace",
                "resolved_to_package__dataspace",
            )
        )
