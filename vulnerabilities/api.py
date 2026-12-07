#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#


from django.db.models import Prefetch

import django_filters
from rest_framework import serializers
from rest_framework import viewsets

from component_catalog.models import Package
from dje.api import DataspacedAPIFilterSet
from dje.api import DataspacedHyperlinkedRelatedField
from dje.api import DataspacedSerializer
from dje.api import ExtraPermissionsViewSetMixin
from dje.api import ProductRelatedViewSet
from dje.api_custom import TabPermission
from dje.filters import LastModifiedDateFilter
from dje.filters import MultipleUUIDFilter
from product_portfolio.models import ProductPackage
from vulnerabilities.filters import ScoreRangeFilter
from vulnerabilities.models import RISK_SCORE_RANGES
from vulnerabilities.models import Vulnerability
from vulnerabilities.models import VulnerabilityAnalysis


class VulnerabilitySerializer(DataspacedSerializer):
    # Using SerializerMethodField to workaround circular imports
    affected_packages = serializers.SerializerMethodField()
    affected_products = serializers.SerializerMethodField()

    class Meta:
        model = Vulnerability
        fields = (
            "api_url",
            "uuid",
            "advisory_uid",
            "datasource_id",
            "advisory_id",
            "resource_url",
            "summary",
            "aliases",
            "exploitability",
            "weighted_severity",
            "risk_score",
            "risk_level",
            "fixed_by_packages",
            "ssvc_trees",
            "affected_packages",
            "affected_products",
        )
        extra_kwargs = {
            "api_url": {
                "view_name": "api_v2:vulnerability-detail",
                "lookup_field": "uuid",
            },
        }

    def get_affected_packages(self, obj):
        from component_catalog.api import PackageSerializer

        packages = obj.affected_packages.all()
        fields = [
            "display_name",
            "api_url",
            "uuid",
        ]
        return PackageSerializer(packages, many=True, context=self.context, fields=fields).data

    def get_affected_products(self, obj):
        from product_portfolio.api import ProductSerializer

        products = (
            product_package.product
            for package in obj.affected_packages.all()
            for product_package in package.productpackages.all()
        )
        fields = [
            "display_name",
            "api_url",
            "uuid",
        ]
        return ProductSerializer(products, many=True, context=self.context, fields=fields).data


class VulnerabilityFilterSet(DataspacedAPIFilterSet):
    uuid = MultipleUUIDFilter()
    last_modified_date = LastModifiedDateFilter()
    weighted_severity = ScoreRangeFilter(score_ranges=RISK_SCORE_RANGES)
    risk_score = ScoreRangeFilter(score_ranges=RISK_SCORE_RANGES)

    class Meta:
        model = Vulnerability
        fields = (
            "uuid",
            "exploitability",
            "weighted_severity",
            "risk_score",
            "created_date",
            "last_modified_date",
        )


class VulnerabilityViewSet(ExtraPermissionsViewSetMixin, viewsets.ReadOnlyModelViewSet):
    queryset = Vulnerability.objects.all()
    serializer_class = VulnerabilitySerializer
    lookup_field = "uuid"
    filterset_class = VulnerabilityFilterSet
    extra_permissions = (TabPermission,)
    search_fields = ("advisory_uid", "aliases")
    ordering_fields = (
        "exploitability",
        "weighted_severity",
        "risk_score",
        "created_date",
        "last_modified_date",
    )

    def get_queryset(self):
        user = self.request.user
        package_qs = Package.objects.only_rendering_fields()
        productpackage_qs = ProductPackage.objects.product_secured(user).select_related("product")

        return (
            super()
            .get_queryset()
            .scope(user.dataspace)
            .prefetch_related(
                Prefetch("affected_packages", queryset=package_qs),
                Prefetch("affected_packages__productpackages", queryset=productpackage_qs),
            )
            .order_by_risk()
        )


class EditableProductPackageField(serializers.HyperlinkedRelatedField):
    """Accept only the ProductPackages of the Products that the user can change."""

    def get_queryset(self):
        user = self.context["request"].user
        return ProductPackage.objects.product_secured(
            user, perms=["view_product", "change_product"]
        )


class VulnerabilityAnalysisSerializer(DataspacedSerializer, serializers.ModelSerializer):
    product_package = EditableProductPackageField(
        view_name="api_v2:productpackage-detail",
        lookup_field="uuid",
    )
    vulnerability = DataspacedHyperlinkedRelatedField(
        view_name="api_v2:vulnerability-detail",
        lookup_field="uuid",
    )
    advisory_uid = serializers.ReadOnlyField(source="vulnerability.advisory_uid")
    applied_by_preset = serializers.ReadOnlyField(source="applied_by_preset.name", allow_null=True)
    created_by = serializers.StringRelatedField()
    last_modified_by = serializers.StringRelatedField()

    class Meta:
        model = VulnerabilityAnalysis
        fields = (
            "api_url",
            "uuid",
            "product_package",
            "vulnerability",
            "advisory_uid",
            "state",
            "justification",
            "responses",
            "detail",
            "is_reachable",
            "applied_by_preset",
            "created_by",
            "last_modified_by",
            "first_issued",
            "last_updated",
        )
        extra_kwargs = {
            "api_url": {
                "view_name": "api_v2:vulnerabilityanalysis-detail",
                "lookup_field": "uuid",
            },
        }

    def update(self, instance, validated_data):
        instance.applied_by_preset = None
        return super().update(instance, validated_data)


class VulnerabilityAnalysisFilterSet(DataspacedAPIFilterSet):
    uuid = MultipleUUIDFilter()
    last_updated = LastModifiedDateFilter()
    applied_by_preset__isnull = django_filters.BooleanFilter(
        field_name="applied_by_preset", lookup_expr="isnull"
    )

    class Meta:
        model = VulnerabilityAnalysis
        fields = (
            "uuid",
            "state",
            "justification",
            "detail",
            "is_reachable",
            "first_issued",
            "last_updated",
        )


class VulnerabilityAnalysisViewSet(ProductRelatedViewSet):
    queryset = VulnerabilityAnalysis.objects.none()
    serializer_class = VulnerabilityAnalysisSerializer
    filterset_class = VulnerabilityAnalysisFilterSet
    ordering_fields = (
        "product",
        "product_package",
        "state",
        "last_updated",
    )

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .order_by("product", "product_package", "state")
            .select_related(
                "vulnerability",
                "product_package",
                "applied_by_preset",
                "created_by",
                "last_modified_by",
            )
        )
