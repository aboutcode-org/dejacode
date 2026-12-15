#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

from django import forms
from django.contrib import admin
from django.db.models import Exists
from django.db.models import OuterRef
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

import django_filters
from django_filters.conf import settings as django_filters_settings
from packageurl.contrib.django.utils import purl_to_lookups

from component_catalog.filters import IsVulnerableBooleanFilter
from component_catalog.filters import IsVulnerableFilter
from component_catalog.models import ComponentKeyword
from component_catalog.programming_languages import PROGRAMMING_LANGUAGES
from dje.filters import BooleanChoiceFilter
from dje.filters import DataspacedFilterSet
from dje.filters import DefaultOrderingFilter
from dje.filters import HasRelationFilter
from dje.filters import HasValueFilter
from dje.filters import MatchOrderedSearchFilter
from dje.filters import SearchFilter
from dje.widgets import BootstrapSelectMultipleWidget
from dje.widgets import DropDownRightWidget
from dje.widgets import DropDownWidget
from dje.widgets import LabeledBootstrapSelectMultipleWidget
from dje.widgets import LabeledDropDownWidget
from license_library.models import License
from policy.rules import RULE_REGISTRY
from product_portfolio.models import CodebaseResource
from product_portfolio.models import Product
from product_portfolio.models import ProductComponent
from product_portfolio.models import ProductDependency
from product_portfolio.models import ProductPackage
from product_portfolio.models import ProductPolicyViolation
from product_portfolio.models import ProductStatus
from vulnerabilities.filters import ScoreRangeFilter
from vulnerabilities.models import RISK_SCORE_RANGES
from vulnerabilities.models import Vulnerability
from vulnerabilities.models import VulnerabilityAnalysis
from vulnerabilities.models import VulnerabilityAnalysisMixin
from vulnerabilities.triage.models import TriageAction
from vulnerabilities.triage.models import TriageRecord


class HasComplianceIssueFilter(django_filters.BooleanFilter):
    """Filter objects that have a compliance alert (warning or error) on their usage policy."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label", _("Compliance issues"))
        kwargs.setdefault("field_name", "compliance_alert")
        super().__init__(*args, **kwargs)

    def filter(self, qs, value):
        if value is None:
            return qs
        lookup = {f"{self.field_name}__in": ["warning", "error"]}
        if value:
            qs = qs.filter(**lookup)
        else:
            qs = qs.exclude(**lookup)

        return qs.distinct() if self.distinct else qs


class ProductFilterSet(DataspacedFilterSet):
    q = MatchOrderedSearchFilter(
        label=_("Search"),
        match_order_fields=[
            "name",
            "components__name",
            "packages__filename",
        ],
        search_fields=[
            "name",
            "version",
            "components__name",
            "packages__filename",
        ],
        distinct=True,
        widget=forms.widgets.HiddenInput,
    )
    sort = DefaultOrderingFilter(
        label=_("Sort"),
        fields=[
            "name",
            "version",
            "license_expression",
            "primary_language",
            "owner",
            "configuration_status",
            "productinventoryitem_count",
        ],
        field_labels={
            "primary_language": "Language",
            "configuration_status": "Configuration Status",
        },
        empty_label="Default",
    )
    configuration_status = django_filters.ModelMultipleChoiceFilter(
        label=_("Configuration status"),
        field_name="configuration_status__label",
        to_field_name="label",
        queryset=ProductStatus.objects.only("label", "dataspace__id"),
        widget=BootstrapSelectMultipleWidget(
            search=False,
            search_placeholder="Search configuration status",
        ),
    )
    primary_language = django_filters.MultipleChoiceFilter(
        label=_("Language"),
        choices=[(language, language) for language in PROGRAMMING_LANGUAGES],
        widget=BootstrapSelectMultipleWidget(
            search_placeholder="Search languages",
        ),
    )
    licenses = django_filters.ModelMultipleChoiceFilter(
        label=_("License"),
        field_name="licenses__key",
        to_field_name="key",
        queryset=License.objects.only("key", "short_name", "dataspace__id"),
        widget=BootstrapSelectMultipleWidget(
            search_placeholder="Search licenses",
        ),
    )
    keywords = django_filters.ModelMultipleChoiceFilter(
        label=_("Keyword"),
        to_field_name="label",
        lookup_expr="contains",
        queryset=ComponentKeyword.objects.only("label", "dataspace__id"),
        widget=BootstrapSelectMultipleWidget(
            search_placeholder="Search keywords",
        ),
    )
    is_vulnerable = IsVulnerableBooleanFilter(
        label=_("Is Vulnerable"),
        field_name="has_vulnerable_packages",
        widget=DropDownRightWidget(link_content='<i class="fas fa-bug"></i>'),
    )
    affected_by = django_filters.CharFilter(
        field_name="packages__affected_by_vulnerabilities__advisory_id",
        label=_("Affected by"),
    )
    productpackage_licenses = django_filters.CharFilter(
        label=_("Package license"),
        method="filter_productpackage_licenses",
    )
    license_compliance_issues = django_filters.BooleanFilter(
        label=_("License issues"),
        method="filter_license_compliance_issues",
    )
    policy_violations = django_filters.BooleanFilter(
        label=_("Policy violations"),
        method="filter_policy_violations",
    )

    class Meta:
        model = Product
        fields = [
            "q",
            "licenses",
            "primary_language",
            "configuration_status",
            "keywords",
        ]

    def filter_productpackage_licenses(self, queryset, name, value):
        """
        Use an Exists subquery instead of a join to avoid row multiplication and
        the global DISTINCT that made this filter slow.
        """
        if not value:
            return queryset

        license_match = ProductPackage.objects.filter(
            product_id=OuterRef("pk"),
            licenses__key=value,
        )
        return queryset.filter(Exists(license_match))

    def filter_license_compliance_issues(self, queryset, name, value):
        """
        Use an Exists subquery instead of a join to avoid row multiplication and
        the global DISTINCT that made this filter slow.
        """
        if value is None:
            return queryset

        has_alert = ProductPackage.objects.filter(
            product_id=OuterRef("pk"),
            licenses__usage_policy__compliance_alert__in=["warning", "error"],
        )
        condition = Exists(has_alert)
        return queryset.filter(condition if value else ~condition)

    def filter_policy_violations(self, queryset, name, value):
        if value is None:
            return queryset
        has_violation = ProductPolicyViolation.objects.filter(
            product_id=OuterRef("pk"),
            rule_type__in=RULE_REGISTRY.keys(),
        ).unresolved()
        condition = Exists(has_violation)
        return queryset.filter(condition if value else ~condition)


class ProductListFilterSet(ProductFilterSet):
    """Product list: the sort applies to the products grouped by name, not to versions."""

    sort = DefaultOrderingFilter(
        label=_("Sort"),
        fields=[
            "name",
            "last_modified_date",
        ],
        field_labels={
            "last_modified_date": "Modified",
        },
        empty_label="Default",
    )
    filter_bar_labels = {
        "configuration_status": _("Status"),
        "licenses": _("License"),
        "keywords": _("Keyword"),
        "primary_language": _("Language"),
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name, label in self.filter_bar_labels.items():
            widget = self.filters[field_name].extra["widget"]
            self.filters[field_name].extra["widget"] = LabeledBootstrapSelectMultipleWidget(
                label=label,
                search=widget.search,
                search_placeholder=widget.search_placeholder,
            )
        self.filters["is_vulnerable"].extra["widget"] = LabeledDropDownWidget(
            label=_("Vulnerabilities")
        )

    def get_filters_breadcrumbs(self):
        """Exclude the filters already displayed in the filter bar."""
        filter_bar_fields = [*self.filter_bar_labels, "is_vulnerable"]
        return [
            breadcrumb
            for breadcrumb in super().get_filters_breadcrumbs()
            if breadcrumb["field_name"] not in filter_bar_fields
        ]


class BaseProductRelationFilterSet(DataspacedFilterSet):
    dropdown_fields = [
        "is_modified",
        "weighted_risk_score",
    ]
    is_deployed = BooleanChoiceFilter(
        empty_label="All (Inventory)",
        choices=(
            ("yes", _("Yes (BOM)")),
            ("no", _("No (Internal Use Only)")),
        ),
        widget=DropDownWidget(
            anchor="#inventory",
            right_align=True,
        ),
    )
    is_modified = BooleanChoiceFilter()
    object_type = django_filters.CharFilter(
        label=_("Item type"),
        method="filter_object_type",
        widget=DropDownWidget(
            anchor="#inventory",
            choices=(
                ("", _("All")),
                ("catalog", _("Catalog Components")),
                ("custom", _("Custom Components")),
                ("package", _("Packages")),
            ),
        ),
    )
    weighted_risk_score = ScoreRangeFilter(
        label=_("Risk score"),
        score_ranges=RISK_SCORE_RANGES,
    )
    licenses = django_filters.ModelMultipleChoiceFilter(
        label=_("License"),
        field_name="licenses__key",
        to_field_name="key",
        queryset=License.objects.only("key", "short_name", "dataspace__id"),
    )
    has_licenses = HasValueFilter(
        label=_("Has licenses"),
        field_name="license_expression",
    )
    license_compliance_issues = HasComplianceIssueFilter(
        label=_("License compliance issues"),
        field_name="licenses__usage_policy__compliance_alert",
        distinct=True,
    )
    policy_rule = django_filters.CharFilter(
        label=_("Policy rule"),
        method="filter_by_policy_rule",
    )

    def filter_by_policy_rule(self, queryset, name, value):
        """Filter packages that triggered the given policy rule type."""
        if queryset.model is not ProductPackage:
            return queryset.none()
        handler = RULE_REGISTRY.get(value)
        if not handler:
            return queryset
        rules_config = self.dataspace.get_configuration("policy_rules_config") or {}
        parameters = rules_config.get(value, {}).get("parameters", {})
        return handler.filter_queryset(queryset, parameters).distinct()

    @staticmethod
    def filter_object_type(queryset, name, value):
        if not value:
            return queryset

        if queryset.model is ProductComponent:
            if value == "catalog":
                return queryset.catalogs()
            elif value == "custom":
                return queryset.customs()

        elif queryset.model is ProductPackage:
            if value == "package":
                return queryset

        return queryset.none()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.filters["review_status"].extra["to_field_name"] = "label"
        self.filters["review_status"].extra["widget"] = DropDownWidget(anchor=self.anchor)

        self.filters["purpose"].extra["to_field_name"] = "label"
        self.filters["purpose"].extra["widget"] = DropDownWidget(anchor=self.anchor)


class ProductComponentFilterSet(BaseProductRelationFilterSet):
    q = SearchFilter(
        label=_("Search"),
        search_fields=[
            "component__name",
            "component__version",
            "license_expression",
            "notes",
            "extra_attribution_text",
            "feature",
            "issue_ref",
        ],
    )
    sort = DefaultOrderingFilter(
        label=_("Sort"),
        fields=[
            "component",
            "license_expression",
            "review_status",
            "purpose",
            "feature",
            "is_deployed",
            "is_modified",
        ],
    )
    is_vulnerable = IsVulnerableFilter(
        field_name="component__affected_by_vulnerabilities",
        widget=DropDownWidget(
            anchor="#inventory", right_align=True, link_content='<i class="fas fa-bug"></i>'
        ),
    )
    compliance_issues = HasComplianceIssueFilter(
        field_name="component__usage_policy__compliance_alert",
        distinct=True,
    )

    class Meta:
        model = ProductComponent
        fields = [
            "review_status",
            "purpose",
            "object_type",
            "is_deployed",
            "is_modified",
        ]


class ProductPackageFilterSet(BaseProductRelationFilterSet):
    dropdown_fields = [
        "is_modified",
        "weighted_risk_score",
        "triage_action",
        "vulnerability_analyses__state",
        "vulnerability_analyses__justification",
        "responses",
        "is_reachable",
    ]
    q = SearchFilter(
        label=_("Search"),
        search_fields=[
            "package__filename",
            "package__type",
            "package__namespace",
            "package__name",
            "package__version",
            "license_expression",
            "notes",
            "extra_attribution_text",
            "feature",
            "issue_ref",
        ],
    )
    sort = DefaultOrderingFilter(
        label=_("Sort"),
        fields=[
            "package",
            "license_expression",
            "review_status",
            "purpose",
            "feature",
            "is_deployed",
            "is_modified",
            "weighted_risk_score",
        ],
    )
    is_vulnerable = IsVulnerableFilter(
        field_name="package__affected_by_vulnerabilities",
        widget=DropDownWidget(
            anchor="#inventory", right_align=True, link_content='<i class="fas fa-bug"></i>'
        ),
    )
    vulnerability_analyses__state = django_filters.ChoiceFilter(
        label=_("Vulnerability analyses state"),
        choices=VulnerabilityAnalysisMixin.State.choices,
        null_label="(No values)",
        method="filter_analysis_state",
    )
    responses = django_filters.ChoiceFilter(
        field_name="vulnerability_analyses__responses",
        lookup_expr="icontains",
        choices=VulnerabilityAnalysisMixin.Response.choices,
    )
    is_reachable = BooleanChoiceFilter(
        field_name="vulnerability_analyses__is_reachable",
        empty_label="All",
        choices=(
            ("yes", _("Reachable")),
            ("no", _("Not reachable")),
            ("unknown", _("Reachability not known")),
        ),
    )

    triage_action = django_filters.ChoiceFilter(
        label=_("Triage action"),
        choices=TriageAction.choices,
        empty_label=_("All actions"),
        method="filter_triage_action",
    )
    compliance_issues = HasComplianceIssueFilter(
        field_name="package__usage_policy__compliance_alert",
        distinct=True,
    )

    class Meta:
        model = ProductPackage
        fields = [
            "review_status",
            "purpose",
            "object_type",
            "is_deployed",
            "is_modified",
            "vulnerability_analyses__state",
            "vulnerability_analyses__justification",
            "is_reachable",
        ]

    @staticmethod
    def filter_triage_action(queryset, name, value):
        if not value:
            return queryset
        primary_triage = TriageRecord.objects.highest_precedence().filter(
            product=OuterRef("product"),
            vulnerability__affected_packages__productpackages=OuterRef("pk"),
            recommended_action=value,
        )
        return queryset.filter(Exists(primary_triage)).distinct()

    @staticmethod
    def filter_analysis_state(queryset, name, value):
        """
        Filter on the analysis state. The null choice matches the product packages
        with at least one vulnerability that has no analysis state.
        """
        if value != django_filters_settings.NULL_CHOICE_VALUE:
            return queryset.filter(vulnerability_analyses__state=value)

        analyses_with_state = VulnerabilityAnalysis.objects.filter(
            product_package=OuterRef(OuterRef("pk")),
            vulnerability=OuterRef("pk"),
        ).exclude(state="")
        not_analyzed_vulnerabilities = Vulnerability.objects.filter(
            ~Exists(analyses_with_state),
            affected_packages__productpackages=OuterRef("pk"),
        )
        return queryset.filter(Exists(not_analyzed_vulnerabilities))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.filters["vulnerability_analyses__justification"].extra["null_label"] = "(No values)"


class ComponentCompletenessListFilter(admin.SimpleListFilter):
    """
    Scope the ChangeList results by valid ProductComponent.
    A valid ProductComponent references a Component by its ForeignKey.
    """

    title = _("Component completeness")
    parameter_name = "completeness"

    def lookups(self, request, model_admin):
        return (
            ("catalog", _("Catalog Components")),
            ("custom", _("Custom Components")),
        )

    def queryset(self, request, queryset):
        if self.value() == "catalog":
            return queryset.catalogs()
        if self.value() == "custom":
            return queryset.customs()


class ComponentCompletenessAPIFilter(django_filters.ChoiceFilter):
    def filter(self, qs, value):
        if value == "catalog":
            return qs.catalogs()
        if value == "custom":
            return qs.customs()
        return qs


class CodebaseResourceFilterSet(DataspacedFilterSet):
    q = SearchFilter(
        label=_("Search"),
        search_fields=["path"],
    )
    is_deployment_path = BooleanChoiceFilter(
        widget=DropDownWidget(anchor="#codebase"),
    )
    product_component = HasRelationFilter(
        widget=DropDownWidget(anchor="#codebase"),
    )
    product_package = HasRelationFilter(
        widget=DropDownWidget(anchor="#codebase"),
    )
    related_deployed_from = HasRelationFilter(
        widget=DropDownWidget(anchor="#codebase"),
    )
    related_deployed_to = HasRelationFilter(
        widget=DropDownWidget(anchor="#codebase", right_align=True),
    )

    class Meta:
        model = CodebaseResource
        fields = [
            "is_deployment_path",
            "product_component",
            "product_package",
            "related_deployed_from",
            "related_deployed_to",
        ]


class PackageURLSearchFilter(SearchFilter):
    def filter(self, qs, value):
        if value and value.startswith("pkg:"):
            base_lookups = purl_to_lookups(value)
            packages_fk_fields = ["for_package", "resolved_to_package"]

            combined_q = Q()
            for package_fk in packages_fk_fields:
                fk_lookups = {
                    f"{package_fk}__{field}": value for field, value in base_lookups.items()
                }
                combined_q |= Q(**fk_lookups)

            if combined_q:
                return qs.filter(combined_q)

        return super().filter(qs, value)


class DependencyFilterSet(DataspacedFilterSet):
    q = PackageURLSearchFilter(
        label=_("Search"),
        search_fields=[
            "dependency_uid",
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
        ],
    )
    sort = DefaultOrderingFilter(
        label=_("Sort"),
        fields=[
            "dependency_uid",
            "for_package",
            "resolved_to_package",
        ],
    )
    for_package = HasRelationFilter(
        widget=DropDownWidget(anchor="#dependencies"),
    )
    resolved_to_package = HasRelationFilter(
        widget=DropDownWidget(anchor="#dependencies"),
    )
    is_runtime = BooleanChoiceFilter(
        widget=DropDownWidget(anchor="#dependencies"),
    )
    is_optional = BooleanChoiceFilter(
        widget=DropDownWidget(anchor="#dependencies"),
    )
    is_pinned = BooleanChoiceFilter(
        widget=DropDownWidget(anchor="#dependencies"),
    )
    is_direct = BooleanChoiceFilter(
        widget=DropDownWidget(anchor="#dependencies"),
    )

    class Meta:
        model = ProductDependency
        fields = [
            "for_package",
            "for_package__uuid",
            "resolved_to_package",
            "resolved_to_package__uuid",
            "scope",
            "datasource_id",
            "is_runtime",
            "is_optional",
            "is_pinned",
            "is_direct",
        ]
