#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import csv
import io
import json
from collections import OrderedDict
from collections import defaultdict
from collections import namedtuple
from operator import attrgetter
from urllib.parse import unquote_plus
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.decorators import permission_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.core import signing
from django.core.exceptions import ImproperlyConfigured
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count
from django.db.models import F
from django.db.models import Max
from django.db.models import Min
from django.db.models import OuterRef
from django.db.models import Prefetch
from django.db.models import Q
from django.db.models import Subquery
from django.db.models import Sum
from django.db.models import prefetch_related_objects
from django.db.models.functions import Lower
from django.forms import modelformset_factory
from django.http import FileResponse
from django.http import Http404
from django.http import HttpResponse
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.shortcuts import redirect
from django.shortcuts import render
from django.template.context_processors import csrf
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.html import format_html
from django.utils.html import format_html_join
from django.utils.html import mark_safe
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.views.decorators.http import require_POST
from django.views.generic import DetailView
from django.views.generic import FormView
from django.views.generic import TemplateView
from django.views.generic.detail import BaseDetailView

import odfdo
import saneyaml
from crispy_forms.utils import render_crispy_form
from django_filters.conf import settings as django_filters_settings
from guardian.shortcuts import get_perms as guardian_get_perms
from openpyxl import Workbook

from component_catalog.forms import ComponentAjaxForm
from component_catalog.license_expression_dje import build_licensing
from component_catalog.license_expression_dje import parse_expression
from component_catalog.models import Component
from component_catalog.models import Package
from component_catalog.models import Subcomponent
from dejacode_toolkit.purldb import PurlDB
from dejacode_toolkit.scancodeio import ScanCodeIO
from dejacode_toolkit.scancodeio import get_scan_results_as_file_url
from dejacode_toolkit.utils import sha1
from dejacode_toolkit.vulnerablecode import VulnerableCode
from dje import outputs
from dje.client_data import add_client_data
from dje.filters import BooleanChoiceFilter
from dje.filters import HasCountFilter
from dje.models import DejacodeUser
from dje.models import History
from dje.templatetags.dje_tags import urlize_target_blank
from dje.utils import chunked
from dje.utils import get_help_text
from dje.utils import get_object_compare_diff
from dje.utils import get_safe_referer
from dje.utils import group_by_simple
from dje.utils import is_uuid4
from dje.utils import style_xlsx_worksheet
from dje.views import DataspacedCreateView
from dje.views import DataspacedDeleteView
from dje.views import DataspacedFilterView
from dje.views import DataspacedModelFormMixin
from dje.views import DataspacedUpdateView
from dje.views import DataspaceScopeMixin
from dje.views import ExportCSAFDocumentView
from dje.views import ExportCycloneDXBOMView
from dje.views import ExportOpenVEXView
from dje.views import ExportSPDXDocumentView
from dje.views import GetDataspacedObjectMixin
from dje.views import Header
from dje.views import LicenseDataForBuilderMixin
from dje.views import ObjectDetailsView
from dje.views import PaginationMixin
from dje.views import SendAboutFilesView
from dje.views import TabContentView
from dje.views import TabField
from dje.views import TableHeaderMixin
from dje.views_formset import FormSetView
from dje.widgets import LabeledDropDownWidget
from license_library.filters import LicenseFilterSet
from license_library.models import License
from license_library.models import LicenseAssignedTag
from policy.engine import evaluate_rules
from policy.rules import RULE_REGISTRY
from product_portfolio.filters import CodebaseResourceFilterSet
from product_portfolio.filters import DependencyFilterSet
from product_portfolio.filters import ProductComponentFilterSet
from product_portfolio.filters import ProductFilterSet
from product_portfolio.filters import ProductListFilterSet
from product_portfolio.filters import ProductPackageFilterSet
from product_portfolio.forms import AttributionConfigurationForm
from product_portfolio.forms import BaseProductRelationshipInlineFormSet
from product_portfolio.forms import ComparisonExcludeFieldsForm
from product_portfolio.forms import ImportFromScanForm
from product_portfolio.forms import ImportManifestsForm
from product_portfolio.forms import LoadSBOMsForm
from product_portfolio.forms import ProductCloneForm
from product_portfolio.forms import ProductComponentForm
from product_portfolio.forms import ProductComponentInlineForm
from product_portfolio.forms import ProductCustomComponentForm
from product_portfolio.forms import ProductForm
from product_portfolio.forms import ProductGridConfigurationForm
from product_portfolio.forms import ProductPackageForm
from product_portfolio.forms import ProductPackageInlineForm
from product_portfolio.forms import PullProjectDataForm
from product_portfolio.forms import ScanAllPackagesForm
from product_portfolio.forms import TableInlineFormSetHelper
from product_portfolio.models import RELATION_LICENSE_EXPRESSION_HELP_TEXT
from product_portfolio.models import CodebaseResource
from product_portfolio.models import Product
from product_portfolio.models import ProductComponent
from product_portfolio.models import ProductDependency
from product_portfolio.models import ProductPackage
from product_portfolio.models import ProductRelationshipMixin
from product_portfolio.models import ScanCodeProject
from product_portfolio.tasks import improve_packages_from_purldb_task
from product_portfolio.tasks import pull_project_data_from_scancodeio_task
from vulnerabilities.forms import VulnerabilityAnalysisForm
from vulnerabilities.models import AffectedByVulnerabilityMixin
from vulnerabilities.models import Vulnerability
from vulnerabilities.models import VulnerabilityAnalysis
from vulnerabilities.models import get_risk_level
from vulnerabilities.triage.engine import delete_triage_records_for_assignment
from vulnerabilities.triage.engine import reevaluate_product_rulesets
from vulnerabilities.triage.models import AnalysisPreset
from vulnerabilities.triage.models import ProductTriageRuleset
from vulnerabilities.triage.models import TriageAction
from vulnerabilities.triage.models import TriageRecord
from vulnerabilities.triage.models import TriageRuleset
from vulnerabilities.triage.rules import RULE_REGISTRY as TRIAGE_RULE_REGISTRY
from vulnerabilities.triage.rules import format_rule_parameter_value
from vulnerabilities.triage.rules import rule_parameters_from_config

TRIAGE_ACTION_STYLES = {
    "upgrade": ("bg-danger-subtle text-danger-emphasis", "fa-arrow-circle-up"),
    "apply_patch": ("bg-danger-subtle text-danger-emphasis", "fa-wrench"),
    "replace_package": ("bg-warning-subtle text-warning-emphasis", "fa-exchange-alt"),
    "forensic_analysis": ("bg-warning-subtle text-warning-emphasis", "fa-search"),
    "reachability_analysis": ("bg-warning-subtle text-warning-emphasis", "fa-sitemap"),
    "change_config": ("bg-info-subtle text-info-emphasis", "fa-cog"),
    "notify": ("bg-primary-subtle text-primary-emphasis", "fa-bell"),
    "create_request": ("bg-secondary-subtle text-secondary-emphasis", "fa-file-alt"),
}
TRIAGE_ACTION_DEFAULT_STYLE = (
    "bg-secondary-subtle text-secondary-emphasis",
    "fa-exclamation-circle",
)

ANALYSIS_STATE_STYLES = {
    "exploitable": "bg-danger-subtle text-danger-emphasis",
    "in_triage": "bg-warning-subtle text-warning-emphasis",
    "resolved": "bg-success-subtle text-success-emphasis",
    "resolved_with_pedigree": "bg-success-subtle text-success-emphasis",
    "not_affected": "bg-secondary-subtle text-secondary-emphasis",
    "false_positive": "bg-secondary-subtle text-secondary-emphasis",
}
ANALYSIS_STATE_DEFAULT_STYLE = "bg-secondary-subtle text-secondary-emphasis"


class BaseProductViewMixin:
    model = Product
    slug_url_kwarg = ("name", "version")

    def get_queryset(self):
        return self.model.objects.get_queryset(
            user=self.request.user,
            perms="view_product",
        )


def get_product_list_queryset(user):
    """Return the products the `user` can view, as listed in the product list."""
    return Product.objects.get_queryset(
        user=user,
        perms="view_product",
    ).with_has_vulnerable_packages()


def with_product_list_row_data(queryset):
    """Add the data displayed in a row of the product list."""
    return (
        queryset.select_related(
            "owner",
            "configuration_status",
        )
        .prefetch_related(
            "licenses__usage_policy",
        )
        .with_policy_violation_count()
        .with_product_list_counts()
    )


class ProductListView(
    LoginRequiredMixin,
    DataspacedFilterView,
):
    model = Product
    filterset_class = ProductListFilterSet
    template_name = "product_portfolio/product_list.html"
    template_list_table = "product_portfolio/tables/product_list_table.html"
    put_results_in_session = False
    table_headers = (
        Header("name", "Product name"),
        Header("version", "Version"),
        Header("license_expression", "License"),
        Header("configuration_status", "Status"),
        Header(
            "health",
            "Health",
            help_text=(
                "Highest vulnerability risk score, licenses with compliance alerts, "
                "policy rules triggered"
            ),
        ),
        Header("productinventoryitem_count", "Inventory", help_text="Inventory count"),
        Header("last_modified_date", "Modified"),
    )
    product_ordering = {
        "name": ["name"],
        "-name": ["-name"],
        "last_modified_date": ["last_modified", "name"],
        "-last_modified_date": ["-last_modified", "name"],
    }

    def get_queryset(self):
        return get_product_list_queryset(self.request.user)

    def get_product_groups(self, queryset):
        """Return the product names in the list order, with their matching versions data."""
        groups = (
            queryset.order_by()
            .values("name")
            .annotate(
                matching_version_count=Count("id", distinct=True),
                last_modified=Max("last_modified_date"),
            )
        )
        sort = self.filterset.is_bound and self.filterset.form.cleaned_data.get("sort")
        if sort:
            return groups.order_by(*self.product_ordering[sort[0]])

        # Without a requested sort, the search relevance set by the `q` filter comes first.
        search_annotations = queryset.query.annotations
        if "match_order" in search_annotations:
            return groups.annotate(best_match_order=Min("match_order")).order_by(
                "best_match_order", "name"
            )
        if "rank" in search_annotations:
            return groups.annotate(best_rank=Max("rank")).order_by("-best_rank", "name")
        return groups.order_by("name")

    def paginate_queryset(self, queryset, page_size):
        """Paginate on product names: one row per product, showing its latest matching version."""
        products = self.get_product_groups(queryset)
        paginator, page, page_products, is_paginated = super().paginate_queryset(
            products, page_size
        )

        names = [product["name"] for product in page_products]
        latest_versions = (
            queryset.filter(name__in=names)
            .order_by("name", "-version_sort_key", "id")
            .distinct("name")
            .values("id")
        )
        latest_products = with_product_list_row_data(
            self.get_queryset().filter(id__in=latest_versions)
        )
        latest_product_by_name = {product.name: product for product in latest_products}

        rows = []
        for product in page_products:
            latest_product = latest_product_by_name[product["name"]]
            latest_product.matching_version_count = product["matching_version_count"]
            # The modified date of the product is the latest among its matching versions.
            latest_product.last_modified = product["last_modified"]
            rows.append(latest_product)

        return paginator, page, rows, is_paginated

    def get_context_data(self, **kwargs):
        context_data = super().get_context_data(**kwargs)
        product_count = context_data["paginator"].count
        context_data["results_label"] = ngettext("product", "products", product_count)
        return context_data

    def get_extra_add_urls(self):
        extra_add_urls = super().get_extra_add_urls()
        user = self.request.user

        if user.has_perm("product_portfolio.add_productcomponent"):
            extra_add_urls.append(
                (
                    "Import product components",
                    reverse("admin:product_portfolio_productcomponent_import"),
                )
            )
        if user.has_perm("product_portfolio.add_productpackage"):
            extra_add_urls.append(
                (
                    "Import product packages",
                    reverse("admin:product_portfolio_productpackage_import"),
                )
            )
        if user.has_perm("product_portfolio.add_codebaseresource"):
            extra_add_urls.append(
                (
                    "Import codebase resources",
                    reverse("admin:product_portfolio_codebaseresource_import"),
                )
            )

        return extra_add_urls


class ProductListVersionsView(
    LoginRequiredMixin,
    TemplateView,
):
    """HTMX partial: the other matching versions of a product in the product list."""

    template_name = "product_portfolio/tables/product_list_versions.html"
    limit = 20

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        name = self.request.GET.get("name")
        parent_uuid = self.request.GET.get("parent")
        offset = self.request.GET.get("offset", "1")
        # The length bound keeps the value within the PostgreSQL OFFSET range.
        is_valid_offset = offset.isdecimal() and len(offset) <= 9 and int(offset) >= 1
        if not name or not is_uuid4(parent_uuid) or not is_valid_offset:
            raise Http404

        offset = int(offset)
        product_qs = get_product_list_queryset(self.request.user)
        filterset = ProductListFilterSet(
            self.request.GET,
            queryset=product_qs.filter(name=name),
            dataspace=self.request.user.dataspace,
        )
        matching_versions = product_qs.filter(id__in=filterset.qs.values("id"))
        products = with_product_list_row_data(matching_versions).order_by(
            "-version_sort_key", "id"
        )[offset : offset + self.limit]

        next_offset = offset + self.limit
        remaining_count = max(matching_versions.count() - next_offset, 0)
        load_more_query = self.request.GET.copy()
        load_more_query["offset"] = next_offset
        # The product list filters, kept in the links as on the product list rows
        list_query = self.request.GET.copy()
        for parameter in ("name", "parent", "offset"):
            list_query.pop(parameter, None)
        preserved_filters = ""
        if list_query:
            preserved_filters = urlencode({"_list_filters": list_query.urlencode()})
        context.update(
            {
                "products": products,
                "dataspace": self.request.user.dataspace,
                "opts": Product._meta,
                "preserved_filters": preserved_filters,
                "parent_uuid": parent_uuid,
                "remaining_count": remaining_count,
                "next_count": min(remaining_count, self.limit),
                "load_more_query": load_more_query.urlencode(),
            }
        )
        return context


class ProductDetailsView(
    LoginRequiredMixin,
    BaseProductViewMixin,
    ObjectDetailsView,
):
    template_name = "product_portfolio/product_details.html"
    include_reference_dataspace = False
    show_previous_and_next_object_links = False
    tabset = {
        "essentials": {
            "fields": [
                "display_name",
                "name",
                "version",
                "owner",
                "description",
                "configuration_status",
                "copyright",
                "homepage_url",
                "keywords",
                "primary_language",
                "release_date",
                "contact",
                "vcs_url",
                "code_view_url",
                "bug_tracking_url",
                "dataspace",
            ],
        },
        "compliance": {
            "fields": [
                "packages",
            ],
        },
        "inventory": {
            "fields": [
                "components",
                "packages",
            ],
        },
        "licenses": {
            "fields": [
                "license_expression",
                "licenses",
            ],
        },
        "vulnerabilities": {},
        "codebase": {
            "fields": [
                "path",
                "is_deployment_path",
                "components",
                "packages",
                "deployed_from",
                "deployed_to",
            ],
        },
        "hierarchy": {
            "fields": [
                "components",
                "packages",
            ],
        },
        "terms": {
            "fields": [
                "license_expression",
                "licenses",
                "notice_text",
            ],
        },
        "dependencies": {
            "fields": [
                "dependencies",
            ],
        },
        "activity": {
            "fields": [
                "created_date",
                "created_by",
                "last_modified_date",
                "last_modified_by",
            ],
        },
    }

    def get_queryset(self):
        licenses_prefetch = Prefetch("licenses", License.objects.select_related("usage_policy"))

        productcomponent_qs = ProductComponent.objects.select_related(
            "component__dataspace",
            "component__owner__dataspace",
            "component__usage_policy",
            "review_status",
            "purpose",
        ).prefetch_related(
            "component__packages",
            "component__children",
            licenses_prefetch,
        )

        productpackage_qs = ProductPackage.objects.select_related(
            "package__dataspace",
            "package__usage_policy",
            "review_status",
            "purpose",
        ).prefetch_related(
            licenses_prefetch,
        )

        return (
            super()
            .get_queryset()
            .select_related(
                "owner",
                "configuration_status",
            )
            .prefetch_related(
                "licenses__category",
                "licenses__usage_policy",
                "scancodeprojects",
                LicenseAssignedTag.prefetch_for_license_tab(),
                Prefetch("productcomponents", queryset=productcomponent_qs),
                Prefetch("productpackages", queryset=productpackage_qs),
            )
        )

    def get_tabsets(self):
        self.filter_productpackage = ProductPackageFilterSet(
            self.request.GET,
            queryset=self.object.productpackages,
            dataspace=self.object.dataspace,
            prefix="inventory",
            anchor="#inventory",
        )

        self.filter_productcomponent = ProductComponentFilterSet(
            self.request.GET,
            queryset=self.object.productcomponents,
            dataspace=self.object.dataspace,
            prefix="inventory",
            anchor="#inventory",
        )

        productcomponents_count = self.object.productcomponents.count()
        productpackages_count = self.object.productpackages.count()
        self.inventory_count = productcomponents_count + productpackages_count

        return super().get_tabsets()

    def tab_essentials(self):
        tab_fields = [
            TabField("name"),
            TabField("version"),
            TabField("owner", source="owner.get_absolute_link"),
            TabField("description"),
            TabField("configuration_status"),
            TabField("copyright"),
            TabField("homepage_url", value_func=urlize_target_blank),
            TabField("keywords", source="keywords", value_func=lambda x: "\n".join(x)),
            TabField("primary_language"),
            TabField("release_date"),
            TabField("contact"),
            TabField("vulnerabilities_risk_threshold", condition=bool),
            TabField("vcs_url", value_func=urlize_target_blank),
            TabField("code_view_url", value_func=urlize_target_blank),
            TabField("bug_tracking_url", value_func=urlize_target_blank),
            TabField("dataspace"),
        ]

        return {"fields": self.get_tab_fields(tab_fields)}

    def tab_terms(self):
        tab_data = self.tab_license()

        if self.object.notice_text:
            notice_field = self.get_tab_fields([TabField("notice_text")])[0]
            if tab_data is None:
                tab_data = {"fields": [notice_field]}
            else:
                tab_data["fields"].append(notice_field)

        return tab_data

    def tab_hierarchy(self):
        template = "product_portfolio/tabs/tab_hierarchy.html"
        product = self.object

        productcomponent_qs = (
            product.productcomponents.select_related(
                "component",
            )
            .prefetch_related(
                "component__licenses",
            )
            .annotate(
                children_count=Count("component__children"),
                vulnerability_count=Count("component__affected_by_vulnerabilities"),
            )
            .order_by(
                "feature",
                "component__name",
                "component__version",
                "name",
                "version",
            )
        )

        declared_dependencies_prefetch = Prefetch(
            "package__declared_dependencies", ProductDependency.objects.product(product)
        )

        productpackage_qs = (
            product.productpackages.select_related(
                "package",
            )
            .prefetch_related(
                "package__licenses",
                declared_dependencies_prefetch,
            )
            .annotate(
                vulnerability_count=Count("package__affected_by_vulnerabilities"),
            )
            .order_by(
                "feature",
                "package__type",
                "package__namespace",
                "package__name",
                "package__version",
                "package__filename",
            )
        )

        is_deployed = self.request.GET.get("hierarchy-is_deployed")
        if is_deployed:
            is_deployed_filter = BooleanChoiceFilter(field_name="is_deployed")
            productcomponent_qs = is_deployed_filter.filter(productcomponent_qs, is_deployed)
            productpackage_qs = is_deployed_filter.filter(productpackage_qs, is_deployed)

        is_vulnerable = self.request.GET.get("hierarchy-is_vulnerable")
        if is_vulnerable:
            is_vulnerable_filter = HasCountFilter(field_name="vulnerability")
            productcomponent_qs = is_vulnerable_filter.filter(productcomponent_qs, is_vulnerable)
            productpackage_qs = is_vulnerable_filter.filter(productpackage_qs, is_vulnerable)

        if not (productcomponent_qs or productpackage_qs or is_deployed):
            return

        relations_feature_grouped = defaultdict(list)
        for relation_qs in [productcomponent_qs, productpackage_qs]:
            for feature, relation in relation_qs.group_by("feature").items():
                relations_feature_grouped[feature].extend(relation)

        context = {
            "verbose_name": self.model._meta.verbose_name,
            "verbose_name_plural": self.model._meta.verbose_name_plural,
            "relations_feature_grouped": dict(sorted(relations_feature_grouped.items())),
            "is_deployed": is_deployed,
            "is_vulnerable": is_vulnerable,
        }

        return {"fields": [(None, context, None, template)]}

    def tab_compliance(self):
        if not self.has_packages:
            return

        template = "tabs/tab_async_loader.html"

        # Pass the current request query context to the async request
        tab_view_url = self.object.get_url("tab_compliance")
        if full_query_string := self.request.META["QUERY_STRING"]:
            tab_view_url += f"?{full_query_string}"

        tab_context = {
            "tab_view_url": tab_view_url,
            "tab_object_name": "compliance",
        }

        return {
            "label": "Compliance",
            "fields": [(None, tab_context, None, template)],
        }

    def tab_licenses(self):
        if not self.inventory_count:
            return

        template = "tabs/tab_async_loader.html"

        # Pass the current request query context to the async request
        tab_view_url = self.object.get_url("tab_licenses")
        if full_query_string := self.request.META["QUERY_STRING"]:
            tab_view_url += f"?{full_query_string}"

        tab_context = {
            "tab_view_url": tab_view_url,
            "tab_object_name": "licenses",
        }

        return {
            "label": "Licenses",
            "fields": [(None, tab_context, None, template)],
        }

    def tab_inventory(self):
        if not self.inventory_count:
            return

        label = (
            f'Inventory <span class="badge bg-primary-subtle text-primary-emphasis">'
            f"{self.inventory_count}"
            f"</span>"
        )
        template = "tabs/tab_async_loader.html"

        # Pass the current request query context to the async request
        tab_view_url = self.object.get_url("tab_inventory")
        if full_query_string := self.request.META["QUERY_STRING"]:
            tab_view_url += f"?{full_query_string}"

        tab_context = {
            "tab_view_url": tab_view_url,
            "tab_object_name": "inventory",
        }

        return {
            "label": mark_safe(label),
            "fields": [(None, tab_context, None, template)],
        }

    def tab_dependencies(self):
        dependencies_count = self.object.dependencies.count()
        if not dependencies_count:
            return

        label = (
            f'Dependencies <span class="badge bg-primary-subtle text-primary-emphasis">'
            f"{dependencies_count}"
            f"</span>"
        )
        template = "tabs/tab_async_loader.html"

        # Pass the current request query context to the async request
        tab_view_url = self.object.get_url("tab_dependencies")
        if full_query_string := self.request.META["QUERY_STRING"]:
            tab_view_url += f"?{full_query_string}"

        tab_context = {
            "tab_view_url": tab_view_url,
            "tab_object_name": "dependencies",
        }

        return {
            "label": mark_safe(label),
            "fields": [(None, tab_context, None, template)],
        }

    def tab_vulnerabilities(self):
        if not self.has_packages:
            return

        product = self.object
        dataspace = product.dataspace
        vulnerablecode = VulnerableCode(dataspace)
        display_tab_contions = [
            dataspace.enable_vulnerablecodedb_access,
            vulnerablecode.is_configured(),
        ]
        if not all(display_tab_contions):
            return

        if self.request.GET.get("vulnerabilities-bypass_risk_threshold"):
            risk_threshold = None
        else:
            risk_threshold = product.get_vulnerabilities_risk_threshold()

        vulnerable_packages = product.get_vulnerable_packages(risk_threshold=risk_threshold)
        vulnerable_package_count = vulnerable_packages.count()
        vulnerabilities = Vulnerability.objects.filter(affected_packages__in=vulnerable_packages)
        vulnerability_count = vulnerabilities.distinct().count()

        if not vulnerability_count and risk_threshold is None:
            label = 'Vulnerabilities <span class="badge bg-secondary">0</span>'
            return {
                "label": mark_safe(label),
                "fields": [],
                "disabled": True,
                "tooltip": "No vulnerabilities found in this Product",
            }

        badge_class = "bg-secondary-subtle text-secondary-emphasisy"
        if vulnerability_count > 0:
            badge_class = "bg-danger-subtle text-danger-emphasis"

        label = (
            f"Vulnerabilities"
            f'<span class="badge {badge_class} ps-1 ms-1">'
            f'  <i class="fas fa-archive" style="height: auto"></i>{vulnerable_package_count}'
            f'  <i class="fas fa-bug" style="height: auto"></i>{vulnerability_count}'
            f"</span>"
        )

        # Pass the current request query context to the async request
        tab_view_url = product.get_url("tab_vulnerabilities")
        if full_query_string := self.request.META["QUERY_STRING"]:
            tab_view_url += f"?{full_query_string}"

        template = "tabs/tab_async_loader.html"
        tab_context = {
            "tab_view_url": tab_view_url,
            "tab_object_name": "vulnerabilities",
        }

        return {
            "label": mark_safe(label),
            "fields": [(None, tab_context, None, template)],
        }

    def tab_codebase(self):
        codebaseresources_count = self.object.codebaseresources.count()
        if not codebaseresources_count:
            return

        label = (
            f'Codebase <span class="badge bg-primary-subtle text-primary-emphasis">'
            f"{codebaseresources_count}"
            f"</span>"
        )
        template = "tabs/tab_async_loader.html"

        # Pass the current request query context to the async request
        tab_view_url = self.object.get_url("tab_codebase")
        if full_query_string := self.request.META["QUERY_STRING"]:
            tab_view_url += f"?{full_query_string}"

        tab_context = {
            "tab_view_url": tab_view_url,
            "tab_object_name": "codebase resources",
        }

        return {
            "label": mark_safe(label),
            "fields": [(None, tab_context, None, template)],
        }

    def tab_activity(self):
        template = "tabs/tab_async_loader.html"

        # Pass the current request query context to the async request
        tab_view_url = self.object.get_url("tab_activity")
        if full_query_string := self.request.META["QUERY_STRING"]:
            tab_view_url += f"?{full_query_string}"

        tab_context = {
            "tab_view_url": tab_view_url,
        }

        return {
            "label": "Activity",
            "fields": [(None, tab_context, None, template)],
        }

    def get_context_data(self, **kwargs):
        product = self.object
        user = self.request.user
        dataspace = user.dataspace
        self.has_packages = self.object.productpackages.exists()

        # This behavior does not works well in the context of getting informed about
        # tasks completion on the Product.
        if user.is_authenticated:
            product.mark_all_notifications_as_read(user)

        context = super().get_context_data(**kwargs)
        context["filter_productcomponent"] = self.filter_productcomponent
        context["filter_productpackage"] = self.filter_productpackage
        # The reference data label and help does not make sense in the Product context
        context["is_reference_data"] = None

        perms = guardian_get_perms(user, product)
        context["has_change_permission"] = "change_product" in perms
        context["has_delete_permission"] = "delete_product" in perms

        if not product.is_locked:
            context["has_edit_productpackage"] = all(
                [
                    user.has_perm("product_portfolio.change_productpackage"),
                    context["has_change_permission"],
                ]
            )
            context["has_delete_productpackage"] = user.has_perm(
                "product_portfolio.delete_productpackage"
            )
            context["has_add_productcomponent"] = all(
                [
                    user.has_perm("product_portfolio.add_productcomponent"),
                    context["has_change_permission"],
                ]
            )
            context["has_edit_productcomponent"] = all(
                [
                    user.has_perm("product_portfolio.change_productcomponent"),
                    context["has_change_permission"],
                ]
            )
            context["has_delete_productcomponent"] = user.has_perm(
                "product_portfolio.delete_productcomponent"
            )
            context["has_change_codebaseresource_permission"] = user.has_perm(
                "product_portfolio.change_codebaseresource"
            )

        if context.get("has_edit_productpackage") or context.get("has_edit_productcomponent"):
            all_licenses = License.objects.scope(dataspace).filter(is_active=True)
            add_client_data(self.request, license_data=all_licenses.data_for_expression_builder())

        scancodeio = ScanCodeIO(dataspace)
        include_scancodeio_features = all(
            [
                scancodeio.is_configured(),
                dataspace.enable_package_scanning,
                context["is_user_dataspace"],
                context["has_change_permission"],
            ]
        )
        context["has_scan_all_packages"] = include_scancodeio_features

        if include_scancodeio_features:
            context["pull_project_data_form"] = PullProjectDataForm()
            context["display_scan_features"] = True
            context["scan_all_packages_form"] = ScanAllPackagesForm()

        context["purldb_enabled"] = all(
            [
                PurlDB(user.dataspace).is_enabled(),
                context["is_user_dataspace"],
            ]
        )

        return context


class ProductTabInventoryView(
    LoginRequiredMixin,
    BaseProductViewMixin,
    PaginationMixin,
    TabContentView,
):
    template_name = "product_portfolio/tabs/tab_inventory.html"
    paginate_by = settings.TAB_PAGINATE_BY
    query_dict_page_param = "inventory-page"
    tab_id = "inventory"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        product = self.object
        user = self.request.user
        dataspace = user.dataspace
        context["inventory_count"] = product.productinventoryitem_set.count()

        license_qs = License.objects.select_related("usage_policy")
        declared_dependencies_qs = ProductDependency.objects.product(product)
        package_qs = (
            Package.objects.select_related(
                "dataspace",
                "usage_policy",
            )
            .prefetch_related(Prefetch("declared_dependencies", declared_dependencies_qs))
            .with_vulnerability_count()
        )
        component_qs = Component.objects.select_related(
            "dataspace",
            "owner__dataspace",
            "usage_policy",
        ).with_vulnerability_count()

        productpackage_qs = (
            product.productpackages.select_related(
                "review_status",
                "purpose",
            )
            .prefetch_related(
                Prefetch("licenses", license_qs),
                Prefetch("package", package_qs),
            )
            .order_by(
                "feature",
                "package__type",
                "package__namespace",
                "package__name",
                "package__version",
                "package__filename",
            )
        )

        filter_productpackage = ProductPackageFilterSet(
            self.request.GET,
            queryset=productpackage_qs,
            dataspace=product.dataspace,
            prefix=self.tab_id,
            anchor="#inventory",
        )

        productcomponent_qs = (
            product.productcomponents.select_related(
                "review_status",
                "purpose",
            )
            .prefetch_related(
                Prefetch("component", component_qs),
                Prefetch("licenses", license_qs),
                "component__packages",
                "component__children",
            )
            .order_by(
                "feature",
                "component__name",
                "component__version",
                "name",
                "version",
            )
        )

        filter_productcomponent = ProductComponentFilterSet(
            self.request.GET,
            queryset=productcomponent_qs,
            dataspace=product.dataspace,
            prefix=self.tab_id,
            anchor="#inventory",
        )

        productcomponent_qs = filter_productcomponent.qs
        productpackage_qs = filter_productpackage.qs
        # 1. Combine components and packages into a single list of object
        filtered_inventory_items = list(productcomponent_qs) + list(productpackage_qs)

        display_tab = any(
            [
                filtered_inventory_items,
                filter_productcomponent.is_active(),
                filter_productpackage.is_active(),
            ]
        )
        if not display_tab:
            return

        # 2. Paginate the inventory list
        paginator = Paginator(filtered_inventory_items, self.paginate_by)
        page_number = self.request.GET.get(self.query_dict_page_param)
        page_obj = paginator.get_page(page_number)

        # 3. Group objects by features
        object_list = page_obj.object_list
        objects_by_feature = defaultdict(list)
        for feature, items in group_by_simple(object_list, "feature").items():
            objects_by_feature[feature].extend(items)

        # Sort the dictionary by features, so "no-features" items are first
        objects_by_feature = dict(sorted(objects_by_feature.items()))

        # 4. Inject the Scan data when activated
        scancodeio = ScanCodeIO(dataspace)
        display_scan_features = all(
            [
                scancodeio.is_configured(),
                dataspace.enable_package_scanning,
                productpackage_qs,
            ]
        )
        if display_scan_features:
            context["display_scan_features"] = True
            self.inject_scan_data(scancodeio, objects_by_feature)

        # 5. Display the compliance alert based on license policies
        if self.show_licenses_policy:
            context["show_licenses_policy"] = True
            compliance_alerts = set(
                alert
                for inventory_item in filtered_inventory_items
                for alert in inventory_item.compliance_alerts
            )
            if "error" in compliance_alerts:
                context["compliance_errors"] = True

        context.update(
            {
                "filter_productcomponent": filter_productcomponent,
                "inventory_items": dict(objects_by_feature.items()),
                "page_obj": page_obj,
                "search_query": self.request.GET.get("inventory-q", ""),
            }
        )

        if not product.is_locked:
            perms = guardian_get_perms(user, product)
            has_product_change_permission = "change_product" in perms
            context["has_edit_productcomponent"] = all(
                [
                    has_product_change_permission,
                    user.has_perm("product_portfolio.change_productcomponent"),
                ]
            )
            context["has_edit_productpackage"] = all(
                [
                    has_product_change_permission,
                    user.has_perm("product_portfolio.change_productpackage"),
                ]
            )
            context["has_delete_productpackage"] = user.has_perm(
                "product_portfolio.delete_productpackage"
            )
            context["has_delete_productcomponent"] = user.has_perm(
                "product_portfolio.delete_productcomponent"
            )

        if page_obj:
            previous_url, next_url = self.get_previous_next(page_obj)
            context.update(
                {
                    "previous_url": (previous_url or "") + f"#{self.tab_id}",
                    "next_url": (next_url or "") + f"#{self.tab_id}",
                }
            )

        context["help_texts"] = {
            "purpose": get_help_text(Subcomponent, "purpose"),
            "license_expression": RELATION_LICENSE_EXPRESSION_HELP_TEXT,
            "review_status": get_help_text(ProductRelationshipMixin, "review_status"),
            "is_deployed": get_help_text(ProductRelationshipMixin, "is_deployed"),
            "is_modified": get_help_text(ProductRelationshipMixin, "is_modified"),
            "risk_score": get_help_text(AffectedByVulnerabilityMixin, "risk_score"),
        }

        return context

    @staticmethod
    def inject_scan_data(scancodeio, feature_grouped):
        download_urls = [
            product_package.package.download_url
            for product_packages in feature_grouped.values()
            for product_package in product_packages
            if isinstance(product_package, ProductPackage)
        ]

        # WARNING: Do not trigger a Request for an empty list of download_urls
        if not download_urls:
            return

        scans_by_uri = scancodeio.fetch_scans_by_download_url(download_urls)
        if not scans_by_uri:
            return

        injected_feature_grouped = {}
        for feature_label, productpackages in feature_grouped.items():
            injected_productpackages = []
            for productpackage in productpackages:
                if not isinstance(productpackage, ProductPackage):
                    continue
                package = productpackage.package
                scan = scans_by_uri.get(package.download_url)
                if scan:
                    scan["download_result_url"] = get_scan_results_as_file_url(scan)
                    scan["delete_url"] = reverse(
                        "product_portfolio:scan_delete_htmx", args=[scan.get("uuid"), package.uuid]
                    )
                    productpackage.scan = scan
                injected_productpackages.append(productpackage)

            if injected_productpackages:
                injected_feature_grouped[feature_label] = injected_productpackages

        return injected_feature_grouped


class ProductTabCodebaseView(
    LoginRequiredMixin,
    BaseProductViewMixin,
    PaginationMixin,
    TabContentView,
):
    template_name = "product_portfolio/tabs/tab_codebase.html"
    paginate_by = 25
    query_dict_page_param = "codebase-page"
    tab_id = "codebase"

    def get_context_data(self, **kwargs):
        context_data = super().get_context_data(**kwargs)

        codebaseresource_qs = CodebaseResource.objects.filter(
            product=self.object
        ).default_select_prefetch()

        filter_codebaseresource = CodebaseResourceFilterSet(
            self.request.GET,
            queryset=codebaseresource_qs,
            dataspace=self.object.dataspace,
            prefix=self.tab_id,
        )

        paginator = Paginator(filter_codebaseresource.qs, self.paginate_by)
        page_number = self.request.GET.get(self.query_dict_page_param)
        page_obj = paginator.get_page(page_number)

        fields = [
            "path",
            "is_deployment_path",
            "product_component",
            "product_package",
            "additional_details",
            "deployed_from_paths",
            "deployed_to_paths",
        ]

        codebase_resources = [
            {field: getattr(resource, field, None) for field in fields}
            for resource in page_obj.object_list
        ]

        def has_any_values(field_name):
            filter_is_active = field_name in filter_codebaseresource.form.changed_data
            if filter_is_active:
                return True

            return any(
                [
                    resource.get(field_name)
                    for resource in codebase_resources
                    if resource.get(field_name)
                ]
            )

        context_data.update(
            {
                "filter_codebaseresource": filter_codebaseresource,
                "codebase_resources": codebase_resources,
                "page_obj": page_obj,
                "search_query": self.request.GET.get("codebase-q", ""),
                "has_product_component": has_any_values("product_component"),
                "has_product_package": has_any_values("product_package"),
                "has_deployed_paths": has_any_values("deployed_from_paths"),
            }
        )

        if page_obj:
            previous_url, next_url = self.get_previous_next(page_obj)
            context_data.update(
                {
                    "previous_url": (previous_url or "") + f"#{self.tab_id}",
                    "next_url": (next_url or "") + f"#{self.tab_id}",
                }
            )

        return context_data


class ProductTabDependenciesView(
    LoginRequiredMixin,
    BaseProductViewMixin,
    PaginationMixin,
    TableHeaderMixin,
    TabContentView,
):
    template_name = "product_portfolio/tabs/tab_dependencies.html"
    paginate_by = 50
    table_model = ProductDependency
    filterset_class = DependencyFilterSet
    query_dict_page_param = "dependencies-page"
    tab_id = "dependencies"
    table_headers = (
        Header("for_package", _("For package"), filter="for_package"),
        Header("resolved_to_package", _("Resolved to package"), filter="resolved_to_package"),
        Header("declared_dependency", _("Declared dependency")),
        Header("scope", _("Scope")),
        Header("extracted_requirement", _("Extracted requirement")),
        Header("is_runtime", _("Runtime"), filter="is_runtime"),
        Header("is_optional", _("Optional"), filter="is_optional"),
        Header("is_pinned", _("Pinned"), filter="is_pinned"),
    )

    def get_context_data(self, **kwargs):
        product = self.object
        for_package_qs = Package.objects.only_rendering_fields().with_vulnerability_count()
        resolved_to_package_qs = (
            Package.objects.only_rendering_fields()
            .declared_dependencies_count(product)
            .with_vulnerability_count()
        )
        dependency_qs = product.dependencies.prefetch_related(
            Prefetch("for_package", for_package_qs),
            Prefetch("resolved_to_package", resolved_to_package_qs),
        )

        self.filterset = self.filterset_class(
            self.request.GET,
            queryset=dependency_qs,
            dataspace=product.dataspace,
            prefix=self.tab_id,
        )

        context_data = super().get_context_data(**kwargs)

        filtered_and_ordered_qs = self.filterset.qs.order_by(
            "for_package__type",
            "for_package__namespace",
            "for_package__name",
            "for_package__version",
            "dependency_uid",
        )

        paginator = Paginator(filtered_and_ordered_qs, self.paginate_by)
        page_number = self.request.GET.get(self.query_dict_page_param)
        page_obj = paginator.get_page(page_number)

        context_data.update(
            {
                "filterset": self.filterset,
                "page_obj": page_obj,
                "total_count": product.dependencies.count(),
                "search_query": self.request.GET.get("dependencies-q", ""),
            }
        )

        if page_obj:
            previous_url, next_url = self.get_previous_next(page_obj)
            context_data.update(
                {
                    "previous_url": (previous_url or "") + f"#{self.tab_id}",
                    "next_url": (next_url or "") + f"#{self.tab_id}",
                }
            )

        return context_data


def has_triage_column_condition(view):
    return getattr(view, "has_triage_rulesets", True)


class ProductTabVulnerabilitiesView(
    LoginRequiredMixin,
    BaseProductViewMixin,
    PaginationMixin,
    TableHeaderMixin,
    TabContentView,
):
    template_name = "product_portfolio/tabs/tab_packages_vulnerabilities.html"
    paginate_by = 50
    query_dict_page_param = "vulnerabilities-page"
    tab_id = "vulnerabilities"
    table_model = ProductPackage
    filterset_class = ProductPackageFilterSet
    table_headers = (
        Header(
            "advisory_uid",
            _("Vulnerability"),
            help_text=_("Vulnerability affecting the product package"),
        ),
        Header("risk_score", _("Risk"), help_text=_("Risk score of the vulnerability")),
        Header(
            "exploitability",
            _("Exploitability"),
            help_text=_("Availability of known exploits for the vulnerability"),
        ),
        Header(
            "triage_action",
            _("Recommendation"),
            help_text=_("Action recommended by the triage engine for this vulnerability"),
            condition=has_triage_column_condition,
        ),
        Header(
            "vulnerability_analyses__state",
            _("Analysis"),
            help_text=_(
                "Exploitability analysis: status, justification, responses and reachability."
            ),
        ),
    )

    toolbar_filters = {
        "weighted_risk_score": _("Risk"),
        "triage_action": _("Recommendation"),
        "vulnerability_analyses__state": _("Analysis"),
        "is_reachable": _("Reachability"),
    }

    def setup_toolbar_filters(self):
        for field_name, label in self.toolbar_filters.items():
            toolbar_filter = self.filterset.filters[field_name]
            toolbar_filter.label = label
            toolbar_filter.extra["widget"] = LabeledDropDownWidget(
                label=label, anchor=f"#{self.tab_id}"
            )

        analysis_filter = self.filterset.filters["vulnerability_analyses__state"]
        analysis_filter.extra["null_label"] = _("Not analyzed")

    def attach_vulnerability_analyses(self, page_obj):
        """Set the matching VulnerabilityAnalysis instance on each prefetched vulnerability."""
        response_labels = dict(VulnerabilityAnalysis.Response.choices)

        for product_package in page_obj.object_list:
            for vulnerability in product_package.package.affected_by_vulnerabilities.all():
                for analysis in vulnerability.vulnerability_analyses.all():
                    if analysis.product_package_id == product_package.id:
                        vulnerability.vulnerability_analysis = analysis
                        analysis.state_badge_class = ANALYSIS_STATE_STYLES.get(
                            analysis.state, ANALYSIS_STATE_DEFAULT_STYLE
                        )
                        analysis.response_labels = [
                            response_labels.get(response, response)
                            for response in analysis.responses or []
                        ]
                        break

    def attach_vulnerability_summary(self, page_obj):
        """Set the vulnerability, analyzed, and known exploits counts on each product_package."""
        has_active_filters = self.filterset.is_active()

        for product_package in page_obj.object_list:
            vulnerabilities = product_package.package.affected_by_vulnerabilities.all()
            analyzed_count = sum(
                1
                for vulnerability in vulnerabilities
                if getattr(vulnerability, "vulnerability_analysis", None)
            )

            product_package.vulnerability_count = len(vulnerabilities)
            product_package.analyzed_count = analyzed_count
            # Fully analyzed packages are collapsed, unless filters are active.
            product_package.is_collapsed = (
                analyzed_count == len(vulnerabilities) and not has_active_filters
            )
            product_package.known_exploits_count = sum(
                1
                for vulnerability in vulnerabilities
                if vulnerability.exploitability == Vulnerability.KNOWN_EXPLOITS
            )

    REACHABILITY_FILTER_MAP = {"yes": True, "no": False, "unknown": None}

    def get_vulnerability_display_filters(self):
        """Return the active per-vulnerability filters from the request."""
        params = self.request.GET
        prefix = self.tab_id
        return {
            "triage_action": params.get(f"{prefix}-triage_action", ""),
            "state": params.get(f"{prefix}-vulnerability_analyses__state", ""),
            "justification": params.get(f"{prefix}-vulnerability_analyses__justification", ""),
            "is_reachable": params.get(f"{prefix}-is_reachable", ""),
        }

    @staticmethod
    def value_matches_filter(value, filter_value):
        """Return True if the value matches the filter value, the null choice matching empty."""
        if filter_value == django_filters_settings.NULL_CHOICE_VALUE:
            return not value
        return value == filter_value

    def vulnerability_passes_display_filters(self, vulnerability, display_filters):
        """Return True if the vulnerability matches all active display filters."""
        triage_action = display_filters.get("triage_action")
        if triage_action:
            record = getattr(vulnerability, "triage_record", None)
            if getattr(record, "recommended_action", "") != triage_action:
                return False

        analysis = getattr(vulnerability, "vulnerability_analysis", None)
        state = display_filters.get("state")
        if state:
            if not self.value_matches_filter(getattr(analysis, "state", ""), state):
                return False

        justification = display_filters.get("justification")
        if justification:
            if not self.value_matches_filter(getattr(analysis, "justification", ""), justification):
                return False

        is_reachable_filter = display_filters.get("is_reachable")
        if is_reachable_filter in self.REACHABILITY_FILTER_MAP:
            expected = self.REACHABILITY_FILTER_MAP[is_reachable_filter]
            actual = None if analysis is None else analysis.is_reachable
            if actual != expected:
                return False

        return True

    def attach_triage_data(self, product, page_obj):
        """
        Attach the winning TriageRecord to each vulnerability and build
        display_vulnerabilities on each product_package, filtered by any
        active per-vulnerability filters.
        """
        vulnerability_ids = {
            vulnerability.id
            for product_package in page_obj.object_list
            for vulnerability in product_package.package.affected_by_vulnerabilities.all()
        }
        action_labels = dict(TriageAction.choices)
        triage_records = list(
            TriageRecord.objects.filter(
                product=product,
                vulnerability_id__in=vulnerability_ids,
            )
            .highest_precedence()
            .select_related("ruleset", "request")
        )
        for record in triage_records:
            record.action_label = action_labels.get(
                record.recommended_action, record.recommended_action
            )
            badge_class, icon = TRIAGE_ACTION_STYLES.get(
                record.recommended_action, TRIAGE_ACTION_DEFAULT_STYLE
            )
            record.action_badge_class = badge_class
            record.action_icon = icon

        triage_by_vulnerability = {record.vulnerability_id: record for record in triage_records}
        display_filters = self.get_vulnerability_display_filters()
        has_display_filters = any(display_filters.values())

        for product_package in page_obj.object_list:
            all_vulnerabilities = list(product_package.package.affected_by_vulnerabilities.all())
            for vulnerability in all_vulnerabilities:
                vulnerability.triage_record = triage_by_vulnerability.get(vulnerability.id)
            if has_display_filters:
                product_package.display_vulnerabilities = [
                    vulnerability
                    for vulnerability in all_vulnerabilities
                    if self.vulnerability_passes_display_filters(vulnerability, display_filters)
                ]
            else:
                product_package.display_vulnerabilities = all_vulnerabilities

    def get_context_data(self, **kwargs):
        product = self.object

        if self.request.GET.get("vulnerabilities-bypass_risk_threshold"):
            risk_threshold = None
        else:
            risk_threshold = product.get_vulnerabilities_risk_threshold()

        base_productpackage_qs = product.get_vulnerable_productpackages(risk_threshold)
        vulnerability_analyses_qs = VulnerabilityAnalysis.objects.select_related(
            "created_by", "last_modified_by", "applied_by_preset"
        )
        vulnerability_qs = Vulnerability.objects.prefetch_related(
            Prefetch("vulnerability_analyses", queryset=vulnerability_analyses_qs)
        ).order_by(F("risk_score").desc(nulls_last=True))
        package_qs = (
            Package.objects.all()
            .only_rendering_fields()
            .prefetch_related(
                Prefetch("affected_by_vulnerabilities", vulnerability_qs),
            )
            .with_vulnerability_count()
        )
        productpackage_qs = (
            base_productpackage_qs.select_related(
                "review_status",
                "purpose",
            )
            .prefetch_related(
                Prefetch("package", package_qs),
            )
            .order_by(
                F("weighted_risk_score").desc(nulls_last=True),
                "package__name",
            )
        )

        self.filterset = self.filterset_class(
            self.request.GET,
            queryset=productpackage_qs,
            dataspace=product.dataspace,
            prefix=self.tab_id,
            anchor=f"#{self.tab_id}",
        )
        self.setup_toolbar_filters()

        self.has_triage_rulesets = product.product_triage_rulesets.filter(
            ruleset__enabled=True
        ).exists()

        # The self.filterset needs to be set before calling super()
        context_data = super().get_context_data(**kwargs)

        paginator = Paginator(self.filterset.qs, self.paginate_by)
        page_number = self.request.GET.get(self.query_dict_page_param)
        page_obj = paginator.get_page(page_number)

        self.attach_vulnerability_analyses(page_obj)
        self.attach_vulnerability_summary(page_obj)
        self.attach_triage_data(product, page_obj)

        analysis_presets = list(AnalysisPreset.objects.scope(product.dataspace))
        has_change_permission = "change_product" in guardian_get_perms(self.request.user, product)
        can_manage_triage_rules = (
            has_change_permission and self.request.user.dataspace.enable_vulnerablecodedb_access
        )
        manage_triage_rules_nav_item_template = None
        if can_manage_triage_rules:
            manage_triage_rules_nav_item_template = (
                "product_portfolio/includes/manage_triage_rules_nav_item.html"
            )
        context_data.update(
            {
                "filterset": self.filterset,
                "page_obj": page_obj,
                "total_count": base_productpackage_qs.count(),
                "has_displayed_vulnerabilities": any(
                    product_package.display_vulnerabilities
                    for product_package in page_obj.object_list
                ),
                "search_query": self.request.GET.get("vulnerabilities-q", ""),
                "risk_threshold": risk_threshold,
                "has_triage_rulesets": self.has_triage_rulesets,
                "analysis_presets": analysis_presets,
                "manage_triage_rules_nav_item_template": manage_triage_rules_nav_item_template,
                "vulnerablecode_todos_url": VulnerableCode(product.dataspace).advisory_todos_url,
            }
        )

        if page_obj:
            previous_url, next_url = self.get_previous_next(page_obj)
            context_data.update(
                {
                    "previous_url": (previous_url or "") + f"#{self.tab_id}",
                    "next_url": (next_url or "") + f"#{self.tab_id}",
                }
            )

        return context_data


class ProductTabActivityView(
    LoginRequiredMixin,
    BaseProductViewMixin,
    TabContentView,
):
    template_name = "product_portfolio/tabs/tab_activity.html"

    def get_context_data(self, **kwargs):
        context_data = super().get_context_data(**kwargs)
        self.object.synchronize_scancodeio_imports()
        scancode_projects = self.object.scancodeprojects.all()

        history_entries = (
            History.objects.get_for_object(self.object)
            .select_related("user")
            .order_by("-action_time")
        )

        context_data.update(
            {
                "tab_view_url": self.object.get_url("tab_activity"),
                # Actions
                "scancode_projects": scancode_projects,
                "has_projects_in_progress": scancode_projects.in_progress().exists(),
                # Requests
                "requests": self.object.get_requests(self.request.user),
                # History
                "history_entries": history_entries,
            }
        )

        return context_data


@login_required
def add_customcomponent_ajax_view(request, dataspace, name, version=""):
    user = request.user
    form_class = ProductCustomComponentForm

    qs = Product.objects.get_queryset(user, perms="change_product")
    product = get_object_or_404(qs, name=unquote_plus(name), version=unquote_plus(version))

    if not user.has_perm("product_portfolio.add_productcomponent"):
        return JsonResponse({"error_message": "Permission denied"}, status=403)

    if request.method == "POST":
        form = form_class(user, data=request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Custom Component relationship successfully added.")
            return JsonResponse({"success": "added"}, status=200)
    else:
        form = form_class(user, initial={"product": product})

    rendered_form = render_crispy_form(form)

    return HttpResponse(rendered_form)


@login_required
def edit_productrelation_ajax_view(request, relation_type, relation_uuid):
    user = request.user

    model_class = {
        "component": ProductComponent,
        "custom-component": ProductComponent,
        "package": ProductPackage,
    }.get(relation_type)

    form_class = {
        "component": ProductComponentForm,
        "custom-component": ProductCustomComponentForm,
        "package": ProductPackageForm,
    }.get(relation_type)

    if not (model_class and form_class):
        return JsonResponse({"error_message": "Permission denied"}, status=403)

    related_model_name = relation_type if relation_type != "custom-component" else "component"
    relationship_model_name = model_class._meta.model_name

    qs = model_class.objects.scope(user.dataspace)
    relation_instance = get_object_or_404(qs, uuid=relation_uuid)
    product = relation_instance.product

    has_permissions = all(
        [
            product.can_be_changed_by(user),
            user.has_perm(f"product_portfolio.change_{relationship_model_name}"),
        ]
    )

    if not has_permissions:
        return JsonResponse({"error_message": "Permission denied"}, status=403)

    has_delete_permission = user.has_perm(f"product_portfolio.delete_{relationship_model_name}")
    if request.method == "POST" and request.POST.get("delete"):
        if has_delete_permission:
            History.log_deletion(user, relation_instance)
            relation_verbose_name = relation_type.replace("-", " ")
            message = f'Deleted {relation_verbose_name} "{relation_instance}"'
            History.log_change(user, product, message=message)
            product.last_modified_by = user
            product.save()
            relation_instance.delete()
            msg = (
                f"{related_model_name.title()} relationship {relation_instance} "
                f"successfully deleted."
            )
            messages.success(request, msg)
        return redirect(f"{product.get_absolute_url()}#inventory")

    if request.method == "POST":
        form = form_class(user, instance=relation_instance, data=request.POST)
        if form.is_valid():
            form.save()
            messages.success(
                request, f"{related_model_name.title()} relationship successfully updated."
            )
            return JsonResponse({"success": "updated"}, status=200)
    else:
        form = form_class(user, instance=relation_instance)

    rendered_form = render_crispy_form(form)

    relationship_field = format_html(
        """
    <div class="mb-3">
      <label for="id_relationship_instance" class="col-form-label form-label">
        {label}
      </label>
      <input type="text" value="{value}" class="form-control" disabled
       id="id_relationship_instance">
    </div>
    """,
        label=related_model_name.title(),
        value=relation_instance,
    )

    if relation_type != "custom-component":
        rendered_form = relationship_field + rendered_form

    return HttpResponse(rendered_form)


class ProductAddView(
    LicenseDataForBuilderMixin,
    DataspacedCreateView,
):
    model = Product
    form_class = ProductForm
    permission_required = "product_portfolio.add_product"


class ProductUpdateView(
    LicenseDataForBuilderMixin,
    BaseProductViewMixin,
    DataspacedUpdateView,
):
    form_class = ProductForm
    permission_required = "product_portfolio.change_product"

    def get_queryset(self):
        return self.model.objects.get_queryset(
            user=self.request.user,
            perms="change_product",
        )

    def get_success_url(self):
        if not self.object.is_active:
            return reverse("product_portfolio:product_list")
        return super().get_success_url()


class ProductDeleteView(BaseProductViewMixin, DataspacedDeleteView):
    permission_required = "product_portfolio.delete_product"

    def get_queryset(self):
        return self.model.objects.get_queryset(
            user=self.request.user,
            perms="delete_product",
        )


class ProductTreeComparisonView(
    LoginRequiredMixin,
    TemplateView,
):
    template_name = "product_portfolio/product_tree_comparison.html"

    def get(self, request, *args, **kwargs):
        guarded_qs = Product.objects.get_queryset(self.request.user)
        self.left_product = get_object_or_404(guarded_qs, uuid=self.kwargs["left_uuid"])
        self.right_product = get_object_or_404(guarded_qs, uuid=self.kwargs["right_uuid"])

        if self.request.GET.get("download_xlsx"):
            context = self.get_context_data(**kwargs)
            return self.comparison_download_xlsx(rows=context["rows"])

        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        left_dict = self.get_productrelationship_dict(self.left_product)
        right_dict = self.get_productrelationship_dict(self.right_product)

        left_relationships = set(left_dict.keys())
        right_relationships = set(right_dict.keys())

        removed = list(left_relationships.difference(right_relationships))
        added = list(right_relationships.difference(left_relationships))

        removed_identifiers = [
            self.get_related_object_unique_identifier(left_dict[instance]) for instance in removed
        ]
        added_identifiers = [
            self.get_related_object_unique_identifier(right_dict[instance]) for instance in added
        ]

        # The "update" status is only possible when no more than 2 packages (1 on each side)
        # have the same unique identifier.
        updated = [
            (removed[removed_identifiers.index(name)], added[added_identifiers.index(name)])
            for name in removed_identifiers
            if added_identifiers.count(name) == 1 and removed_identifiers.count(name) == 1
        ]
        for k, v in updated:
            del removed[removed.index(k)]
            del added[added.index(v)]

        unchanged, changed = [], []
        diffs = {}
        excluded = ["product", "uuid"] + self.request.GET.getlist("exclude")

        for k in left_relationships.intersection(right_relationships):
            diff, _ = get_object_compare_diff(left_dict[k], right_dict[k], excluded)
            changed.append(k) if diff else unchanged.append(k)
            diffs[k] = OrderedDict(sorted(diff.items()))

        rows = [("added", None, right_dict[k], None) for k in added]
        rows.extend(("removed", left_dict[k], None, None) for k in removed)
        rows.extend(("updated", left_dict[k], right_dict[v], None) for k, v in updated)
        rows.extend(("changed", left_dict[k], right_dict[k], diffs[k]) for k in changed)
        rows.extend(("unchanged", left_dict[k], right_dict[k], None) for k in unchanged)
        rows.sort(key=self.sort_by_name_version)

        action_filters = [
            {"value": "added", "count": len(added), "checked": True},
            {"value": "changed", "count": len(changed), "checked": True},
            {"value": "updated", "count": len(updated), "checked": True},
            {"value": "removed", "count": len(removed), "checked": True},
            {"value": "unchanged", "count": len(unchanged), "checked": False},
        ]

        context.update(
            {
                "left_product": self.left_product,
                "right_product": self.right_product,
                "action_filters": action_filters,
                "rows": rows,
                "exclude_fields_form": ComparisonExcludeFieldsForm(self.request.GET),
            }
        )

        return context

    @staticmethod
    def get_productrelationship_dict(instance):
        component_qs = instance.productcomponents.select_related(
            "review_status",
            "component__owner",
        ).prefetch_related("licenses")

        package_qs = instance.productpackages.select_related("review_status").prefetch_related(
            "licenses"
        )

        relationship_dict = {}
        for relationship in list(component_qs) + list(package_qs):
            related = relationship.related_component_or_package
            if related:
                key = related.uuid
            elif relationship.name:  # custom component
                key = f"{relationship.name}-{relationship.version}"
            else:
                continue
            relationship_dict[key] = relationship

        return relationship_dict

    @staticmethod
    def get_related_object_unique_identifier(relationship):
        """
        Return a value suitable for identifying object as the same regardless of the
        version.
        - For Component and CustomComponent: using the ``name``.
        - For Package: using the ``type`` + ``namespace`` + ``name`` combination
          from the PackageURL when defined, or the ``filename`` as an alternative.
        """
        related = relationship.related_component_or_package
        if related:
            if isinstance(related, Package):
                if related.type and related.name:
                    return f"{related.type}/{related.namespace}/{related.name}"
                return related.filename  # Use filename for Package without a purl
            return related.name

        return relationship.name  # custom component

    @staticmethod
    def sort_by_name_version(row):
        index = 1 if row[1] else 2
        relationship = row[index]
        related = relationship.related_component_or_package
        if related:
            name = related.name or related.filename
            return name.lower(), related.version
        return relationship.name.lower(), relationship.version

    def comparison_download_xlsx(self, rows):
        wb = Workbook()
        ws = wb.active
        ws.title = "Product comparison"
        header = ["Changes", str(self.left_product), str(self.right_product)]
        compare_data = [header]

        def get_relation_data(relation, diff, is_left):
            if not relation:
                return ""

            data = [
                str(relation),
                "",
                f"Review status: {relation.review_status or ''}",
                f"License: {relation.license_expression or ''}",
            ]
            if relation.purpose:
                data.append(f"Purpose: {relation.purpose or ''}")

            if diff:
                data.append("")
                for field, values in diff.items():
                    diff_line = (
                        f"{'-' if is_left else '+'} {field.verbose_name.title()}: "
                        f"{values[0] if is_left else values[1]}"
                    )
                    data.append(diff_line)

            return "\n".join(data)

        # Iterate over each row and populate the Excel worksheet
        for action, left, right, diff in rows:
            compare_data.append(
                [
                    action,
                    get_relation_data(left, diff, is_left=True),
                    get_relation_data(right, diff, is_left=False),
                ]
            )

        for row in compare_data:
            ws.append(row)

        # Styling
        style_xlsx_worksheet(ws)

        # Columns width
        ws.column_dimensions["B"].width = 40
        ws.column_dimensions["C"].width = 40

        # Prepare response
        xlsx_content_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        response = HttpResponse(content_type=xlsx_content_type)
        response["Content-Disposition"] = "attachment; filename=product_comparison.xlsx"
        wb.save(response)

        return response


AttributionNode = namedtuple(
    "AttributionNode",
    [
        "model_name",
        "display_name",
        "owner",
        "copyright",
        "extra_attribution_text",
        "relationship_expression",
        "component_expression",
        "notice_text",
        "is_displayed",
        "homepage_url",
        "standard_notice",
    ],
)


class AttributionView(
    LoginRequiredMixin,
    DataspaceScopeMixin,
    GetDataspacedObjectMixin,
    BaseProductViewMixin,
    DetailView,
):
    template_name = "product_portfolio/attribution/base.html"

    def get_template_names(self):
        """
        Prepend a Dataspace specific template in the list of template names.
        If that template exists, it will be used first, in place of the common template.

        To Generate the Dataspace hash for the template directory name:
        >>> from dejacode_toolkit.utils import sha1; sha1(b'<Dataspace name>')[:7]
        """
        names = super().get_template_names()
        dataspace_hash = sha1(self.object.dataspace.name.encode("utf-8"))[:7]
        if not self.template_name.endswith("attribution_configuration.html"):
            names.insert(0, f"product_portfolio/attribution/{dataspace_hash}/base.html")
        return names

    def get_queryset(self):
        return super().get_queryset().select_related("owner")

    def is_displayed(self, instance):
        """
        Return True if the instance is allowed for display,
        ie: not excluded by a Component Query.
        """
        return any(
            [
                not isinstance(instance, Component),
                not self.allowed_component_ids,
                instance.pk in self.allowed_component_ids,
            ]
        )

    @staticmethod
    def get_sorted(data, sort_attr="short_name"):
        """
        Return a list sorted by sort_attr.
        Sorts alphabetically ignoring the case.
        """
        return sorted(set(data), key=lambda x: attrgetter(sort_attr)(x).lower())

    @staticmethod
    def apply_productcomponent_query(productcomponents, query, user):
        """
        Limit a ProductComponent QuerySet using the results of a reporting Query.
        ProductComponent instances not returned in the Query results are excluded.
        """
        ids = query.get_qs(user=user).values_list("id", flat=True)
        return [pc for pc in productcomponents if pc.id in ids]

    def as_attribution_node(self, relationship):
        """Return a AttributionNode from a relationship (ProductComponent or Subcomponent)."""
        component = relationship.related_component_or_package

        if not component:
            return AttributionNode(
                model_name="component",
                display_name=str(relationship),
                owner=relationship.owner,
                copyright=relationship.copyright,
                extra_attribution_text=relationship.extra_attribution_text,
                relationship_expression=relationship.license_expression_attribution,
                component_expression=None,
                notice_text=None,
                is_displayed=True,
                homepage_url=relationship.homepage_url if self.include_homepage_url else "",
                standard_notice=(
                    relationship.standard_notice if self.include_standard_notice else ""
                ),
            )

        copyright_ = ""
        if component.copyright and not getattr(component, "is_copyright_notice", False):
            copyright_ = component.copyright

        component_expression = None
        if self.include_all_licenses:
            licensing = build_licensing()
            rel_ex = parse_expression(
                relationship.license_expression, validate_known=False, validate_strict=False
            )
            com_ex = parse_expression(
                component.license_expression, validate_known=False, validate_strict=False
            )
            if not licensing.is_equivalent(rel_ex, com_ex):
                component_expression = component.license_expression_attribution

        return AttributionNode(
            model_name=component._meta.model_name,
            display_name=str(component),
            owner=str(getattr(component, "owner", None) or ""),
            copyright=copyright_,
            extra_attribution_text=relationship.extra_attribution_text,
            relationship_expression=relationship.license_expression_attribution,
            component_expression=component_expression,
            notice_text=component.notice_text,
            is_displayed=self.is_displayed(component),
            homepage_url=component.homepage_url if self.include_homepage_url else "",
            standard_notice=relationship.standard_notice if self.include_standard_notice else "",
        )

    def get_hierarchy(self, relationship_qs, include_subcomponents):
        """
        Return a data structure suitable for the Attribution Generation.

        If a license is only referenced by a Component.license_expression and not by any
        <Relationship>.license_expression then include that license text at the end of the
        document only if "Include all License texts" is checked.
        """
        hierarchy = {}

        for relationship in relationship_qs:
            component = relationship.related_component_or_package

            children_hierarchy = []
            if component and include_subcomponents:
                children_qs = component.related_children.order_by(Lower("child__name"))
                children_hierarchy = self.get_hierarchy(children_qs, include_subcomponents)

            if component and self.is_displayed(component):
                self.hierarchy_licenses.extend(relationship.licenses.all())
                if self.include_all_licenses:
                    self.hierarchy_licenses.extend(component.licenses.all())
            elif not component:  # Custom component
                self.hierarchy_licenses.extend(relationship.licenses.all())

            node = self.as_attribution_node(relationship)
            # Using namedtuples in a set to avoid exact duplicates
            self.unique_component_nodes.add(node)

            feature = getattr(relationship, "feature", "")
            # Not using a defaultdict as not supported by Django templates
            if feature not in hierarchy:
                hierarchy[feature] = []
            hierarchy[feature].append((node, children_hierarchy))

        return hierarchy

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        request = self.request
        product = self.object
        submitted = request.GET.get("submit")

        initial = {}
        if not submitted and product.productpackages.exists():
            initial = {"include_packages": True}

        form = AttributionConfigurationForm(request, data=request.GET or None, initial=initial)

        context.update(
            {
                "is_user_dataspace": product.dataspace == request.user.dataspace,
                "is_reference_data": product.dataspace.is_reference,
                "configuration_form": form,
            }
        )

        if not submitted or not form.is_valid():
            self.template_name = "product_portfolio/attribution_configuration.html"
            return context

        product_licenses = list(product.licenses.order_by("short_name"))
        productcomponents = product.productcomponents.order_by("component", "name", "version")

        group_by_feature = bool(form.cleaned_data.get("group_by_feature"))
        if group_by_feature:
            # Empty string first then alphabetical order
            productcomponents = productcomponents.order_by(
                "feature", "component", "name", "version"
            )

        if form.cleaned_data.get("is_deployed"):
            productcomponents = productcomponents.filter(is_deployed=True)

        pc_query = form.cleaned_data.get("pc_query")
        if pc_query:
            productcomponents = self.apply_productcomponent_query(
                productcomponents, pc_query, user=request.user
            )

        component_query = form.cleaned_data.get("component_query")
        self.allowed_component_ids = []
        if component_query:
            self.allowed_component_ids = component_query.get_qs(user=request.user).values_list(
                "id", flat=True
            )

        self.include_all_licenses = bool(form.cleaned_data.get("all_license_texts"))
        self.include_homepage_url = bool(form.cleaned_data.get("include_homepage_url"))
        self.include_standard_notice = bool(form.cleaned_data.get("include_standard_notice"))

        # self.hierarchy_licenses and self.unique_component_nodes are populated during the
        # self.get_hierarchy() call
        self.hierarchy_licenses = []
        self.unique_component_nodes = set()

        include_subcomponents = bool(form.cleaned_data.get("subcomponent_hierarchy"))
        context["hierarchy"] = self.get_hierarchy(productcomponents, include_subcomponents)

        include_packages = bool(form.cleaned_data.get("include_packages"))
        package_nodes = []
        package_nodes_by_feature = {}
        if include_packages:
            productpackages = product.productpackages.all()
            if group_by_feature:
                # Empty string first then alphabetical order
                productpackages = productpackages.order_by("feature")
            for relationship in productpackages:
                attribution_node = self.as_attribution_node(relationship)
                package_nodes.append(attribution_node)
                self.hierarchy_licenses.extend(relationship.licenses.all())
                if group_by_feature:
                    feature = getattr(relationship, "feature", "")
                    if feature not in package_nodes_by_feature:
                        package_nodes_by_feature[feature] = []
                    package_nodes_by_feature[feature].append(attribution_node)

        context["hierarchy_licenses"] = self.get_sorted(set(self.hierarchy_licenses))
        all_available_licenses = product_licenses + context["hierarchy_licenses"]

        context.update(
            {
                "all_available_licenses": self.get_sorted(set(all_available_licenses)),
                "toc_as_nested_list": bool(form.cleaned_data.get("toc_as_nested_list")),
                "group_by_feature": group_by_feature,
                "unique_component_nodes": self.get_sorted(
                    self.unique_component_nodes, "display_name"
                ),
                "package_nodes": package_nodes,
                "package_nodes_by_feature": package_nodes_by_feature,
            }
        )

        return context


class ProductSendAboutFilesView(BaseProductViewMixin, SendAboutFilesView):
    pass


class ProductExportSPDXDocumentView(BaseProductViewMixin, ExportSPDXDocumentView):
    pass


class ProductExportCycloneDXBOMView(BaseProductViewMixin, ExportCycloneDXBOMView):
    pass


class ProductExportCSAFDocumentView(BaseProductViewMixin, ExportCSAFDocumentView):
    pass


class ProductExportOpenVEXView(BaseProductViewMixin, ExportOpenVEXView):
    pass


@require_POST
@login_required
def scan_all_packages_view(request, dataspace, name, version=""):
    user = request.user
    user_dataspace = user.dataspace

    scancodeio = ScanCodeIO(user_dataspace)
    conditions = [
        scancodeio.is_configured(),
        user_dataspace.enable_package_scanning,
        user_dataspace.name == dataspace,
    ]

    if not all(conditions):
        raise Http404

    guarded_qs = Product.objects.get_queryset(user, perms="change_product")
    product = get_object_or_404(guarded_qs, name=unquote_plus(name), version=unquote_plus(version))
    if not product.all_packages:
        raise Http404("No packages available for this product.")

    scan_all_packages_form = ScanAllPackagesForm(data=request.POST)
    if not scan_all_packages_form.is_valid():
        raise Http404

    infer_download_urls = scan_all_packages_form.cleaned_data.get("infer_download_urls")

    transaction.on_commit(lambda: product.scan_all_packages_task(user, infer_download_urls))

    scan_list_url = reverse("component_catalog:scan_list")
    scancode_msg = format_html(
        'All "{}" packages submitted to ScanCode.io for scanning.'
        ' <a href="{}" target="_blank">Click here to see the Scans list.</a>',
        product.get_absolute_link(),
        scan_list_url,
    )
    messages.success(request, scancode_msg)

    return redirect(product)


@require_POST
@login_required
def evaluate_policy_rules_view(request, dataspace, name, version=""):
    guarded_qs = Product.objects.get_queryset(request.user, perms="change_product")
    product = get_object_or_404(
        guarded_qs,
        name=unquote_plus(name),
        version=unquote_plus(version),
        dataspace__name=dataspace,
    )

    evaluate_rules(product)

    return HttpResponse(headers={"HX-Refresh": "true"})


@require_http_methods(["GET", "POST"])
@login_required
def manage_triage_rulesets_view(request, dataspace, name, version=""):
    guarded_qs = Product.objects.get_queryset(request.user, perms="change_product")
    product = get_object_or_404(
        guarded_qs,
        name=unquote_plus(name),
        version=unquote_plus(version),
        dataspace__name=dataspace,
    )
    available_rulesets = list(
        TriageRuleset.objects.filter(dataspace=product.dataspace, enabled=True)
        .select_related("analysis_preset")
        .order_by("-precedence", "name")
    )

    if request.method == "POST":
        submitted_uuids = set(request.POST.getlist("ruleset_uuids"))
        current_assignments = {
            str(ptr.ruleset.uuid): ptr
            for ptr in ProductTriageRuleset.objects.filter(
                product=product, ruleset__enabled=True
            ).select_related("ruleset")
        }
        with transaction.atomic():
            for ruleset in available_rulesets:
                ruleset_uuid = str(ruleset.uuid)
                if ruleset_uuid in submitted_uuids and ruleset_uuid not in current_assignments:
                    ProductTriageRuleset.objects.create(
                        product=product,
                        ruleset=ruleset,
                        dataspace=product.dataspace,
                    )
            for ruleset_uuid, assignment in current_assignments.items():
                if ruleset_uuid not in submitted_uuids:
                    assignment.delete()
                    delete_triage_records_for_assignment(
                        ruleset=assignment.ruleset, product=product
                    )
            reevaluate_product_rulesets(product)
        return JsonResponse({"success": True})

    assigned_ruleset_ids = set(product.product_triage_rulesets.values_list("ruleset_id", flat=True))
    action_labels = dict(TriageAction.choices)

    for ruleset in available_rulesets:
        ruleset.action_label = action_labels.get(
            ruleset.recommended_action, ruleset.recommended_action
        )
        action_badge_class, action_icon = TRIAGE_ACTION_STYLES.get(
            ruleset.recommended_action, TRIAGE_ACTION_DEFAULT_STYLE
        )
        ruleset.action_badge_class = action_badge_class
        ruleset.action_icon = action_icon
        active_rules = []
        for rule_type, config in ruleset.rules_config.items():
            if rule_type not in TRIAGE_RULE_REGISTRY or not config.get("is_active"):
                continue
            handler = TRIAGE_RULE_REGISTRY[rule_type]
            params = rule_parameters_from_config(config)
            params_str = ", ".join(
                f"{key.replace('_', ' ')}: {format_rule_parameter_value(value)}"
                for key, value in params.items()
            )
            active_rules.append({"label": handler.label, "params_str": params_str})
        ruleset.active_rules = active_rules

    return render(
        request,
        "product_portfolio/modals/manage_triage_rulesets_form.html",
        {
            "available_rulesets": available_rulesets,
            "assigned_ruleset_ids": assigned_ruleset_ids,
        },
    )


@login_required
@permission_required("product_portfolio.change_product", raise_exception=True)
def import_from_scan_view(request, dataspace, name, version=""):
    """
    Import the scan results in a Product.

    If any errors are raised during the import, the transaction is rollbacked
    an no data will be kept to avoid half-imported results.
    """
    user = request.user
    form_class = ImportFromScanForm

    guarded_qs = Product.objects.get_queryset(user, perms="change_product")
    product = get_object_or_404(guarded_qs, name=unquote_plus(name), version=unquote_plus(version))

    if request.method == "POST":
        form = form_class(
            user=request.user,
            data=request.POST,
            files=request.FILES,
        )
        if form.is_valid():
            try:
                warnings, created_counts = form.save(product=product)
            except ValidationError as error:
                messages.error(request, " ".join(error.messages))
                return redirect(product.get_import_from_scan_url())

            if not created_counts:
                messages.warning(request, "Nothing imported.")
            else:
                msg = "Imported from Scan:"
                for key, value in created_counts.items():
                    msg += f"<br> &bull; {value} {key}"
                messages.success(request, mark_safe(msg))
            if warnings:
                warning_lines = ((warning,) for warning in warnings)
                messages.warning(request, format_html_join(mark_safe("<br>"), "{}", warning_lines))
            return redirect(f"{product.get_absolute_url()}#activity")
    else:
        form = form_class(request.user)

    return render(
        request,
        "product_portfolio/import_from_scan.html",
        {
            "form": form,
            "product": product,
        },
    )


class BaseProductManageGridView(
    LoginRequiredMixin,
    LicenseDataForBuilderMixin,
    GetDataspacedObjectMixin,
    PermissionRequiredMixin,
    BaseProductViewMixin,
    FormSetView,
):
    """A base view for managing product relationship through a grid."""

    formset_class = BaseProductRelationshipInlineFormSet
    helper_class = TableInlineFormSetHelper
    template_name = "product_portfolio/object_manage_grid.html"
    related_model = None
    relationship_model = None
    filterset_class = None
    can_delete_permission = None
    configuration_session_key = None
    grid_url_name = None
    base_fields = []

    def get_relationship_queryset(self):
        raise ImproperlyConfigured("`get_relationship_queryset` must be defined.")

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        self.filterset = self.get_filterset()
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()

        if "update-grid-configuration" in request.POST:
            grid_configuration_form = ProductGridConfigurationForm(data=request.POST)
            if grid_configuration_form.is_valid():
                displayed_fields = request.POST.getlist("displayed_fields")
                request.session[self.configuration_session_key] = displayed_fields
                messages.success(request, "Grid configuration updated.")
            return redirect(self.get_success_url())

        self.filterset = self.get_filterset()
        return super().post(request, *args, **kwargs)

    def get_queryset(self):
        return self.model.objects.get_queryset(
            user=self.request.user,
            perms="change_product",
        )

    def get_success_url(self):
        """
        Use the HTTP_REFERER when available allows to keep the request.GET
        state of the view, keeping sort and filters for example.
        """
        return get_safe_referer(self.request) or self.object.get_url(self.grid_url_name)

    def formset_valid(self, formset):
        request = self.request

        if formset.has_changed():
            formset.save()
            messages.success(request, "Product changes saved.")
        else:
            messages.warning(request, "No changes to save.")

        if "save" in request.POST:
            return redirect(self.object)

        return redirect(self.get_success_url())

    def get_filterset(self):
        filterset = self.filterset_class(
            self.request.GET,
            queryset=self.get_relationship_queryset(),
            dataspace=self.object.dataspace,
        )
        return filterset

    def get_formset(self, formset_class=None):
        can_delete = False
        if self.can_delete_permission:
            can_delete = self.request.user.has_perm(self.can_delete_permission)

        FormSet = modelformset_factory(
            self.relationship_model,
            form=self.form_class,
            formset=self.formset_class,
            fields=self.get_fields(),
            extra=0,
            can_delete=can_delete,
        )

        return FormSet(
            **self.get_formset_kwargs(),
            queryset=self.filterset.qs,
            form_kwargs=self.get_form_kwargs(),
        )

    def get_form_kwargs(self):
        form_kwargs = {
            "user": self.request.user,
            "initial": {"product": self.object.id},
            "filterset": self.filterset,
        }
        return form_kwargs

    def get_fields(self):
        default_fields = ProductGridConfigurationForm.get_fields_name()
        configuration_fields = self.request.session.get(
            self.configuration_session_key, default_fields
        )

        if not configuration_fields:
            configuration_fields = default_fields
        else:
            configuration_fields = [
                field
                for field in configuration_fields
                if field in default_fields  # Discard any non-supported fields
            ]

        self.grid_configuration_form = ProductGridConfigurationForm(
            initial={"displayed_fields": configuration_fields}
        )

        fields = self.base_fields + configuration_fields

        return fields

    def get_context_data(self, **kwargs):
        context_data = super().get_context_data(**kwargs)
        context_data.update(
            {
                "helper": self.helper_class(),
                "filterset": self.filterset,
                "product": self.object,
                "verbose_name_plural": self.object._meta.verbose_name_plural,
                "related_verbose_name": self.related_model._meta.verbose_name,
                "grid_configuration_form": self.grid_configuration_form,
            }
        )
        return context_data


class ManageComponentGridView(BaseProductManageGridView):
    related_model = Component
    relationship_model = ProductComponent
    permission_required = "product_portfolio.change_productcomponent"
    can_delete_permission = "product_portfolio.delete_productcomponent"
    form_class = ProductComponentInlineForm
    filterset_class = ProductComponentFilterSet
    configuration_session_key = "component_grid_configuration"
    grid_url_name = "manage_components"
    base_fields = [
        "product",
        "component",
        "object_display",
    ]

    def get_relationship_queryset(self):
        return self.object.productcomponents.catalogs().select_related(
            "component__dataspace",
            "component__owner",
        )

    def get_context_data(self, **kwargs):
        context_data = super().get_context_data(**kwargs)

        user = self.request.user
        can_add_component = user.has_perm("component_catalog.add_component")
        if can_add_component:
            component_add_form = ComponentAjaxForm(user=user)
            context_data["component_add_form"] = component_add_form

        return context_data


class ManagePackageGridView(BaseProductManageGridView):
    related_model = Package
    relationship_model = ProductPackage
    permission_required = "product_portfolio.change_productpackage"
    can_delete_permission = "product_portfolio.delete_productpackage"
    form_class = ProductPackageInlineForm
    filterset_class = ProductPackageFilterSet
    configuration_session_key = "package_grid_configuration"
    grid_url_name = "manage_packages"
    base_fields = [
        "product",
        "package",
        "object_display",
    ]

    def get_relationship_queryset(self):
        return self.object.productpackages.select_related(
            "package__dataspace",
        )


class ProductTabLicensesView(
    LoginRequiredMixin,
    BaseProductViewMixin,
    PaginationMixin,
    TableHeaderMixin,
    TabContentView,
):
    template_name = "product_portfolio/tabs/tab_licenses.html"
    paginate_by = 50
    table_model = License
    filterset_class = LicenseFilterSet
    query_dict_page_param = "licenses-page"
    tab_id = "licenses"
    table_headers = (
        Header("name", _("License"), help_text="License details"),
        Header("usage_policy", _("Usage policy"), filter="usage_policy"),
        Header("package", _("Items"), help_text="Items under this license."),
    )

    def get_context_data(self, **kwargs):
        product = self.object
        items_by_license = self.get_license_index(product=product)

        license_qs = (
            License.objects.filter(id__in=items_by_license.keys())
            .select_related("category", "usage_policy")
            .only(
                "name",
                "short_name",
                "key",
                "spdx_license_key",
                "dataspace",
                "category",
                "category__label",
                "usage_policy",
                "usage_policy__label",
                "usage_policy__icon",
                "usage_policy__color_code",
                "usage_policy__compliance_alert",
            )
            .order_by("usage_policy__compliance_alert", "name")
        )

        self.filterset = self.filterset_class(
            self.request.GET,
            queryset=license_qs,
            dataspace=product.dataspace,
            prefix=self.tab_id,
            anchor=f"#{self.tab_id}",
        )

        context = super().get_context_data(**kwargs)
        filtered_queryset = self.filterset.qs
        paginator = Paginator(filtered_queryset, self.paginate_by)
        page_number = self.request.GET.get(self.query_dict_page_param)
        page_obj = paginator.get_page(page_number)

        license_index = {license: items_by_license.get(license.id, []) for license in page_obj}

        context.update(
            {
                "product": product,
                "license_index": license_index,
                "filterset": self.filterset,
                "page_obj": page_obj,
                "total_count": paginator.count,
                "search_query": self.request.GET.get("licenses-q", ""),
            }
        )

        if page_obj:
            previous_url, next_url = self.get_previous_next(page_obj)
            context.update(
                {
                    "previous_url": (previous_url or "") + f"#{self.tab_id}",
                    "next_url": (next_url or "") + f"#{self.tab_id}",
                }
            )

        return context

    @staticmethod
    def get_license_index(product):
        """Map each product license id to the items that reference it."""
        product_components = product.components.all()
        product_packages = product.packages.all()

        components_hierarchy = set(product_components)
        for component in product_components:
            components_hierarchy.update(component.get_descendants(set_direct_parent=True))

        components = list(components_hierarchy)
        prefetch_related_objects(components, "licenses", "packages__licenses")

        packages_hierarchy = set(product_packages)
        for component in components:
            for package in component.packages.all():
                package.direct_parent = component
                packages_hierarchy.add(package)

        prefetch_related_objects(list(product_packages), "licenses")

        items_by_license = defaultdict(list)
        for item in components + list(packages_hierarchy):
            for license in item.licenses.all():
                items_by_license[license.id].append(item)

        return dict(items_by_license)


@login_required
def check_package_version_ajax_view(request, dataspace, name, version=""):
    user = request.user
    purldb = PurlDB(user.dataspace)

    if not purldb.is_enabled():
        raise Http404

    guarded_qs = Product.objects.get_queryset(user)
    product = get_object_or_404(guarded_qs, name=unquote_plus(name), version=unquote_plus(version))

    purls = []
    packages = product.packages.all()
    for package in packages:
        package_url = package.package_url
        if package_url:
            purls.append(package_url)

    # Chunk into several requests to prevent "Request Line is too large" errors
    max_purls_per_request = 50
    results = []
    for purl_batch in chunked(purls, chunk_size=max_purls_per_request):
        response = purldb.get_package_list(
            page_size=max_purls_per_request,
            extra_payload={"purl": purl_batch},
        )
        if response and response.get("results"):
            results.extend(response["results"])

    def get_latest_version_entry(current_uuid):
        latest_version_entry = request.session.get(current_uuid)
        if latest_version_entry:
            return latest_version_entry

        latest_version_entry = purldb.get_package(f"{current_uuid}/latest_version")
        if latest_version_entry:
            request.session[current_uuid] = latest_version_entry
            return latest_version_entry

    upgrade_available = []
    for purldb_entry in results:
        current_uuid = purldb_entry.get("uuid")
        current_version = purldb_entry.get("version")
        if latest_version_entry := get_latest_version_entry(current_uuid):
            latest_version = latest_version_entry.get("version")
            if current_version != latest_version:
                purldb_entry["latest_version"] = latest_version
                purldb_entry["latest_version_uuid"] = latest_version_entry.get("uuid")
                upgrade_available.append(purldb_entry)

    return JsonResponse({"success": "success", "upgrade_available": upgrade_available})


class BaseProductImportFormView(
    LoginRequiredMixin,
    PermissionRequiredMixin,
    GetDataspacedObjectMixin,
    DataspacedModelFormMixin,
    BaseProductViewMixin,
    FormView,
):
    permission_required = "product_portfolio.change_product"
    success_msg = ""

    def get_queryset(self):
        return self.model.objects.get_queryset(
            user=self.request.user,
            perms="change_product",
        )

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        return super().post(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["object"] = self.object
        return context

    def get_success_url(self):
        return f"{self.object.get_absolute_url()}#activity"

    def form_valid(self, form):
        self.object = self.get_object()

        try:
            form.submit(product=self.object, user=self.request.user)
        except ValidationError as error:
            messages.error(self.request, error)
            return redirect(self.object.get_absolute_url())

        if self.success_msg:
            messages.success(self.request, self.success_msg)

        return super().form_valid(form)


class BaseProductScanCodeIOImportView(BaseProductImportFormView):
    def get_form_kwargs(self):
        form_kwargs = super().get_form_kwargs()
        form_kwargs["user"] = self.request.user
        return form_kwargs


class LoadSBOMsView(BaseProductScanCodeIOImportView):
    template_name = "product_portfolio/load_sboms_form.html"
    form_class = LoadSBOMsForm
    success_msg = "SBOM file submitted to ScanCode.io for inspection."


class ImportManifestsView(BaseProductScanCodeIOImportView):
    template_name = "product_portfolio/import_manifests_form.html"
    form_class = ImportManifestsForm
    success_msg = "Manifest file submitted to ScanCode.io for inspection."


class ProductCloneView(BaseProductImportFormView):
    template_name = "product_portfolio/clone_product_form.html"
    form_class = ProductCloneForm
    permission_required = "product_portfolio.add_product"

    def get_form_kwargs(self):
        form_kwargs = super().get_form_kwargs()
        form_kwargs["user"] = self.request.user
        form_kwargs["source_product"] = self.object
        return form_kwargs

    def form_valid(self, form):
        self.object = self.get_object()
        cloned_product = form.save()

        messages.success(
            self.request,
            f'Product "{self.object}" was successfully cloned into "{cloned_product}".',
        )
        return redirect(cloned_product)


@method_decorator(require_POST, name="dispatch")
class PullProjectDataFromScanCodeIOView(BaseProductImportFormView):
    form_class = PullProjectDataForm
    success_msg = "Packages import from ScanCode.io in progress..."

    def form_invalid(self, form):
        raise Http404


@require_POST
@csrf_exempt
def import_packages_from_scancodeio_view(request, key):
    """
    Import the project scan packages in a Product.
    Used as a callback from ScanCode.io using a webhook on pipeline completion.
    """
    user_uuid = signing.loads(key)
    if not is_uuid4(user_uuid):
        raise Http404("Provided key is not a valid UUID.")

    try:
        json_data = json.loads(request.body.decode("utf-8"))
    except json.JSONDecodeError:
        raise Http404("Request data is invalid.")

    user = get_object_or_404(DejacodeUser, uuid=user_uuid)
    project_uuid = json_data["project"]["uuid"]
    scancode_project = get_object_or_404(ScanCodeProject, project_uuid=project_uuid)

    # Ensure that the user has permission to change the ScanCodeProject related Product.
    product_qs = Product.objects.get_queryset(user, perms="change_product")
    get_object_or_404(product_qs, id=scancode_project.product_id)

    transaction.on_commit(
        lambda: pull_project_data_from_scancodeio_task.delay(
            scancodeproject_uuid=scancode_project.uuid,
        )
    )

    return JsonResponse({"message": "Received, packages import started."})


@login_required
def scancodeio_project_status_view(request, scancodeproject_uuid):
    template = "product_portfolio/scancodeio_project_status.html"
    dataspace = request.user.dataspace
    secured_qs = ScanCodeProject.objects.product_secured(user=request.user)
    scancode_project = get_object_or_404(secured_qs, uuid=scancodeproject_uuid)

    scancodeio = ScanCodeIO(dataspace)
    scan_detail_url = scancodeio.get_scan_detail_url(scancode_project.project_uuid)
    scan_data = scancodeio.fetch_scan_data(scan_detail_url)

    results = scancode_project.results

    # Backward compatibility
    is_old_results_format = any(isinstance(entry, list) for entry in results.values())
    if is_old_results_format:
        results = {key: {"package": value} for key, value in results.items() if value}

    context = {
        "scancode_project": scancode_project,
        "results": results,
        "scan_data": scan_data,
    }

    return TemplateResponse(request, template, context)


@login_required
def scancodeio_project_download_input_view(request, scancodeproject_uuid):
    secured_qs = ScanCodeProject.objects.product_secured(user=request.user)
    scancode_project = get_object_or_404(secured_qs, uuid=scancodeproject_uuid)
    input_file = scancode_project.input_file

    if not input_file or not input_file.storage.exists(input_file.name):
        raise Http404

    return FileResponse(input_file.open("rb"), as_attachment=True)


@login_required
@require_POST
def improve_packages_from_purldb_view(request, dataspace, name, version=""):
    user = request.user
    guarded_qs = Product.objects.get_queryset(user)
    product = get_object_or_404(guarded_qs, name=unquote_plus(name), version=unquote_plus(version))

    perms = guardian_get_perms(user, product)
    has_change_permission = "change_product" in perms

    conditions = [
        PurlDB(user.dataspace).is_enabled(),
        has_change_permission,
        user.dataspace.name == dataspace,
    ]

    if not all(conditions):
        raise Http404

    if not product.packages.count():
        raise Http404("No packages available for this product.")

    improve_in_progress = product.scancodeprojects.in_progress().filter(
        type=ScanCodeProject.ProjectType.IMPROVE_FROM_PURLDB,
    )

    if improve_in_progress.exists():
        messages.error(request, "Improve Packages already in progress...")
    else:
        transaction.on_commit(
            lambda: improve_packages_from_purldb_task.delay(
                product_uuid=product.uuid,
                user_uuid=user.uuid,
            )
        )
        messages.success(request, "Improve Packages from PurlDB in progress...")
    return redirect(f"{product.get_absolute_url()}#activity")


@login_required
def vulnerability_analysis_form_view(request, productpackage_uuid, advisory_uid):
    user = request.user
    dataspace = user.dataspace
    form_class = VulnerabilityAnalysisForm
    perms = "change_product"

    product_qs = Product.objects.get_queryset(user, perms=perms)
    product_package_qs = ProductPackage.objects.product_secured(user, perms=perms)
    vulnerability_qs = Vulnerability.objects.scope(dataspace)
    vulnerability_analysis_qs = VulnerabilityAnalysis.objects.scope(dataspace)

    product_package = get_object_or_404(product_package_qs, uuid=productpackage_uuid)
    vulnerability = get_object_or_404(vulnerability_qs, advisory_uid=advisory_uid)

    # Fetch the existing Analysis values for each affected products
    product_analysis = vulnerability_analysis_qs.filter(
        product=OuterRef("pk"),
        package=OuterRef("packages__pk"),
        vulnerability=OuterRef("packages__affected_by_vulnerabilities__pk"),
    )
    affected_products = (
        product_qs.exclude(pk=product_package.product.pk)
        .filter(
            packages__id=product_package.package_id,
            packages__affected_by_vulnerabilities=vulnerability,
        )
        .annotate(
            analysis_state=Subquery(product_analysis.values("state")[:1]),
            analysis_justification=Subquery(product_analysis.values("justification")[:1]),
            analysis_responses=Subquery(product_analysis.values("responses")[:1]),
            analysis_detail=Subquery(product_analysis.values("detail")[:1]),
        )
    )
    vulnerability_analysis = vulnerability_analysis_qs.get_or_none(
        product_package=product_package,
        vulnerability=vulnerability,
    )

    if request.method == "POST":
        form = form_class(
            user,
            instance=vulnerability_analysis,
            data=request.POST,
            affected_products=affected_products,
        )
        if form.is_valid():
            form.save()
            messages.success(request, "Vulnerability analysis successfully updated.")
            return JsonResponse({"success": "updated"}, status=200)
    else:
        initial = {"product_package": product_package, "vulnerability": vulnerability}
        form = form_class(
            user,
            instance=vulnerability_analysis,
            initial=initial,
            affected_products=affected_products,
        )

    rendered_form = render_crispy_form(form, context=csrf(request))

    return HttpResponse(rendered_form)


@login_required
@require_POST
def apply_analysis_preset_view(request, productpackage_uuid, advisory_uid, preset_id):
    user = request.user
    dataspace = user.dataspace

    product_package_qs = ProductPackage.objects.product_secured(user, perms="change_product")
    product_package = get_object_or_404(product_package_qs, uuid=productpackage_uuid)
    vulnerability = get_object_or_404(
        Vulnerability.objects.scope(dataspace), advisory_uid=advisory_uid
    )
    preset = get_object_or_404(AnalysisPreset.objects.scope(dataspace), pk=preset_id)

    existing = VulnerabilityAnalysis.objects.scope(dataspace).get_or_none(
        product_package=product_package,
        vulnerability=vulnerability,
    )
    if existing:
        return JsonResponse(
            {"error": "An analysis already exists for this vulnerability."}, status=400
        )

    analysis = VulnerabilityAnalysis(
        product_package=product_package,
        vulnerability=vulnerability,
        dataspace=dataspace,
    )
    preset.apply_to_analysis(analysis)
    analysis.applied_by_preset = preset
    analysis.save()

    return JsonResponse({"success": "applied"}, status=200)


@login_required
@require_http_methods(["DELETE"])
def delete_scan_htmx_view(request, project_uuid, package_uuid):
    dataspace = request.user.dataspace
    package = get_object_or_404(Package, uuid=package_uuid, dataspace=dataspace)

    if not dataspace.enable_package_scanning:
        raise Http404

    scancodeio = ScanCodeIO(dataspace)
    if not scancodeio.is_dataspace_project(project_uuid):
        raise Http404("Scan not found.")

    scan_detail_url = scancodeio.get_scan_detail_url(project_uuid)
    deleted = scancodeio.delete_scan(scan_detail_url)

    if not deleted:
        raise Http404("Scan could not be deleted.")

    # Return the rendered scan action cell content.
    template = "product_portfolio/tables/scan_action_cell.html"
    context = {
        "package": package,
        "user": request.user,
    }
    return render(request, template, context)


class ProductTabComplianceView(
    LoginRequiredMixin,
    BaseProductViewMixin,
    TabContentView,
):
    template_name = "product_portfolio/tabs/tab_compliance.html"
    tab_id = "compliance"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        product = self.object
        productpackages = product.productpackages.all()
        licenses = License.objects.filter(productpackage__in=productpackages)
        user_perms = guardian_get_perms(self.request.user, product)

        context.update(
            {
                **self.get_package_compliance_context(productpackages),
                **self.get_license_compliance_context(licenses),
                **self.get_security_compliance_context(product),
                **self.get_policy_compliance_context(product),
                "has_change_permission": "change_product" in user_perms,
            }
        )

        return context

    @staticmethod
    def get_package_compliance_context(productpackages):
        # "Total packages" card: alert at the Package level.
        total_packages = productpackages.count()
        package_issues_count = productpackages.filter(
            package__usage_policy__compliance_alert__in=["warning", "error"]
        ).count()

        # "License compliance" card: alert at the ProductPackage license level.
        packages_with_license_issues = (
            productpackages.filter(
                licenses__usage_policy__compliance_alert__in=["warning", "error"]
            )
            .distinct()
            .count()
        )
        license_compliance_pct = (
            round(((total_packages - packages_with_license_issues) / total_packages) * 100)
            if total_packages
            else 100
        )

        # "License coverage" card: missing license at the ProductPackage level.
        package_without_license_count = productpackages.filter(license_expression="").count()
        license_coverage_pct = (
            round(((total_packages - package_without_license_count) / total_packages) * 100)
            if total_packages
            else 100
        )

        return {
            "total_packages": total_packages,
            "package_issues_count": package_issues_count,
            "packages_with_license_issues": packages_with_license_issues,
            "license_compliance_pct": license_compliance_pct,
            "license_coverage_pct": license_coverage_pct,
            "package_without_license_count": package_without_license_count,
        }

    @staticmethod
    def get_license_compliance_context(licenses, distribution_limit=10):
        license_distribution = list(
            licenses.values("key", "short_name", "spdx_license_key")
            .annotate(
                package_count=Count("productpackage"),
                compliance_alert=F("usage_policy__compliance_alert"),
            )
            .order_by("-package_count")
        )
        license_error_count = sum(
            1 for entry in license_distribution if entry["compliance_alert"] == "error"
        )
        license_warning_count = sum(
            1 for entry in license_distribution if entry["compliance_alert"] == "warning"
        )

        return {
            "license_issues_count": license_error_count + license_warning_count,
            "license_error_count": license_error_count,
            "license_warning_count": license_warning_count,
            "license_distribution": license_distribution[:distribution_limit],
            "license_distribution_limit": distribution_limit,
            "remaining_license_count": max(0, len(license_distribution) - distribution_limit),
        }

    @staticmethod
    def get_policy_compliance_context(product):
        registry_order = list(RULE_REGISTRY)

        def rule_registry_position(violation):
            return registry_order.index(violation.rule_type)

        policy_violations = sorted(
            product.policy_violations.filter(rule_type__in=RULE_REGISTRY.keys()).unresolved(),
            key=rule_registry_position,
        )
        violated_rule_types = {violation.rule_type for violation in policy_violations}

        rules_config = product.dataspace.get_configuration("policy_rules_config") or {}

        all_rules = [
            {
                "label": handler.label,
                "description": handler.description,
                "rule_type": rule_type,
                "severity": handler.severity,
                "is_violated": rule_type in violated_rule_types,
            }
            for rule_type, handler in RULE_REGISTRY.items()
            if rules_config.get(rule_type, {}).get("is_active", False)
        ]
        has_error_violation = any(
            violation.rule_severity == "error" for violation in policy_violations
        )
        return {
            "policy_violations": policy_violations,
            "policy_violation_count": len(policy_violations),
            "has_error_violation": has_error_violation,
            "all_rules": all_rules,
        }

    @staticmethod
    def get_security_compliance_context(product, display_limit=10):
        risk_threshold = product.get_vulnerabilities_risk_threshold()
        risk_threshold_label = get_risk_level(risk_threshold)

        all_vulnerabilities = product.get_vulnerability_qs(risk_threshold=None)
        vulnerability_count = all_vulnerabilities.count()

        if risk_threshold is not None:
            above_threshold_count = all_vulnerabilities.filter(
                risk_score__gte=risk_threshold
            ).count()
        else:
            above_threshold_count = vulnerability_count

        all_vulnerabilities_ordered = all_vulnerabilities.order_by_risk()

        max_vulnerability_severity = None
        first = all_vulnerabilities_ordered.first()
        if first:
            max_vulnerability_severity = first.risk_level

        severity_counts = all_vulnerabilities.aggregate(
            critical_count=Count("id", filter=Q(risk_level="critical")),
            high_count=Count("id", filter=Q(risk_level="high")),
            medium_count=Count("id", filter=Q(risk_level="medium")),
            low_count=Count("id", filter=Q(risk_level="low")),
        )

        return {
            "risk_threshold_number": risk_threshold,
            "risk_threshold": risk_threshold_label,
            "max_vulnerability_severity": max_vulnerability_severity,
            "vulnerability_count": vulnerability_count,
            "above_threshold_count": above_threshold_count,
            "vulnerabilities": all_vulnerabilities_ordered[:display_limit],
            **severity_counts,
        }


class ExportComplianceMixin:
    """Mixin for views that support CSV, XLSX, and JSON export."""

    export_filename = "export"
    export_fields = {}

    def get(self, request, *args, **kwargs):
        export_format = request.GET.get("export")
        if export_format in ("csv", "xlsx", "json", "ods", "yaml"):
            return self.export(export_format)
        return super().get(request, *args, **kwargs)

    def get_export_headers(self):
        return list(self.export_fields.values())

    def get_export_fields(self):
        return list(self.export_fields.keys())

    def get_export_queryset(self):
        return self.get_queryset()

    def get_export_rows(self):
        return self.get_export_queryset().values_list(*self.get_export_fields())

    def build_export_filename(self, extension):
        instance = getattr(self, "object", None)
        if instance:
            dataspace = instance.dataspace
        else:
            dataspace = self.dataspace

        return outputs.get_export_filename(
            dataspace=dataspace,
            report_type=self.export_filename,
            extension=extension,
            instance=instance,
        )

    def get_content_disposition(self, extension):
        return f'attachment; filename="{self.build_export_filename(extension)}"'

    def export(self, export_format):
        if export_format == "csv":
            return self.export_csv()
        if export_format == "xlsx":
            return self.export_xlsx()
        if export_format == "ods":
            return self.export_ods()
        if export_format == "yaml":
            return self.export_yaml()
        return self.export_json()

    @staticmethod
    def normalize_cell_value(value):
        """Convert list values to comma-joined strings for spreadsheet cells."""
        if isinstance(value, list):
            return ", ".join(str(item) for item in value)
        return value

    def export_csv(self):
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = self.get_content_disposition("csv")
        writer = csv.writer(response)
        writer.writerow(self.get_export_headers())
        writer.writerows(
            [self.normalize_cell_value(value) for value in row] for row in self.get_export_rows()
        )
        return response

    def export_xlsx(self):
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.title = self.export_filename.replace("_", " ").title()

        headers = self.get_export_headers()
        worksheet.append(headers)

        for row in self.get_export_rows():
            worksheet.append([self.normalize_cell_value(value) for value in row])

        style_xlsx_worksheet(worksheet, headers)

        response = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        response["Content-Disposition"] = self.get_content_disposition("xlsx")
        workbook.save(response)
        return response

    def export_json(self):
        data = list(self.get_export_queryset().values(*self.get_export_fields()))
        response = HttpResponse(
            json.dumps(data, indent=2, default=str),
            content_type="application/json",
        )
        response["Content-Disposition"] = self.get_content_disposition("json")
        return response

    def export_ods(self):
        title = self.export_filename.replace("_", " ").title()
        table = odfdo.Table(title)

        for row_data in [self.get_export_headers()] + list(self.get_export_rows()):
            row = odfdo.Row()
            for value in row_data:
                normalized = self.normalize_cell_value(value)
                cell_value = str(normalized) if normalized is not None else ""
                row.append(odfdo.Cell(cell_value, cell_type="string"))
            table.append(row)

        document = odfdo.Document("spreadsheet")
        document.body.clear()
        document.body.append(table)

        file_output = io.BytesIO()
        document.save(file_output)

        response = HttpResponse(
            file_output.getvalue(),
            content_type="application/vnd.oasis.opendocument.spreadsheet",
        )
        response["Content-Disposition"] = self.get_content_disposition("ods")
        return response

    def export_yaml(self):
        fields = self.get_export_fields()
        # Round-trip through JSON to convert Decimal and other non-serializable types
        data = json.loads(json.dumps(list(self.get_export_queryset().values(*fields)), default=str))
        response = HttpResponse(
            saneyaml.dump(data),
            content_type="application/x-yaml",
        )
        response["Content-Disposition"] = self.get_content_disposition("yaml")
        return response


def get_viewable_products(user):
    """Return active, unlocked products the user can view."""
    return Product.objects.get_queryset(
        user=user,
        perms="view_product",
        include_inactive=False,
        exclude_locked=True,
    )


class ComplianceDashboardView(LoginRequiredMixin, ExportComplianceMixin, DataspacedFilterView):
    """Compliance control center: overview of all products."""

    template_name = "product_portfolio/compliance/compliance_dashboard.html"
    model = Product
    filterset_class = ProductFilterSet
    paginate_by = settings.DEJACODE_PAGINATE_BY.get("compliance", 50)
    export_filename = "compliance_dashboard"
    export_fields = {
        "name": "Product",
        "version": "Version",
        "package_count": "Packages",
        "license_error_count": "License errors",
        "license_warning_count": "License warnings",
        "max_risk_level": "Max risk level",
        "risk_threshold": "Risk threshold",
        "critical_count": "Critical",
        "high_count": "High",
        "medium_count": "Medium",
        "low_count": "Low",
        "vulnerability_count": "Total vulnerabilities",
        "policy_violation_count": "Policy violations",
    }

    def get_queryset(self):
        return (
            get_viewable_products(self.request.user)
            .with_compliance_data()
            .with_max_risk_level()
            .with_has_vulnerable_packages()
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        products = self.object_list
        products_with_issues = products.with_compliance_issues().count()

        products_with_license_issues = products.filter(
            Q(license_error_count__gt=0) | Q(license_warning_count__gt=0)
        ).count()

        products_with_policy_violations = products.filter(policy_violation_count__gt=0).count()

        products_with_critical_or_high = products.filter(
            Q(critical_count__gt=0) | Q(high_count__gt=0)
        ).count()

        totals = products.aggregate(
            total_vulnerabilities=Sum("vulnerability_count"),
            total_critical=Sum("critical_count"),
            total_high=Sum("high_count"),
            total_medium=Sum("medium_count"),
            total_low=Sum("low_count"),
        )

        context.update(
            {
                "total_products": context["paginator"].count,
                "products_with_issues": products_with_issues,
                "products_with_license_issues": products_with_license_issues,
                "products_with_policy_violations": products_with_policy_violations,
                "products_with_critical_or_high": products_with_critical_or_high,
                "total_vulnerabilities": totals["total_vulnerabilities"] or 0,
                "total_critical": totals["total_critical"] or 0,
                "total_high": totals["total_high"] or 0,
                "total_medium": totals["total_medium"] or 0,
                "total_low": totals["total_low"] or 0,
            }
        )

        return context


class ComplianceWatchlistCardView(
    LoginRequiredMixin,
    BaseProductViewMixin,
    TemplateView,
):
    """HTMX partial: top products with compliance issues for the home dashboard."""

    template_name = "product_portfolio/compliance/compliance_watchlist_card.html"
    limit = 5

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        products_with_issues = (
            get_viewable_products(self.request.user).with_compliance_data().with_compliance_issues()
        )
        context["compliance_qs"] = products_with_issues[: self.limit]
        context["total_products_with_issues"] = products_with_issues.count()
        return context


class ComplianceLicensesCardView(
    LoginRequiredMixin,
    BaseProductViewMixin,
    TemplateView,
):
    """HTMX partial: top licenses causing compliance issues across viewable products."""

    template_name = "product_portfolio/compliance/compliance_licenses_card.html"
    limit = 5

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        viewable_products = get_viewable_products(self.request.user)

        licenses_with_issues = (
            License.objects.scope(self.request.user.dataspace)
            .filter(usage_policy__compliance_alert__in=["error", "warning"])
            .annotate(
                product_count=Count(
                    "productpackage__product",
                    filter=Q(productpackage__product__in=viewable_products),
                    distinct=True,
                ),
            )
            .filter(product_count__gt=0)
            .select_related("usage_policy", "category")
            .order_by("-product_count", "name")
        )

        context["licenses_qs"] = licenses_with_issues[: self.limit]
        context["total_licenses_with_issues"] = licenses_with_issues.count()
        return context


class ComplianceVulnerabilitiesCardView(
    LoginRequiredMixin,
    BaseProductViewMixin,
    TemplateView,
):
    """HTMX partial: top vulnerabilities affecting viewable products."""

    template_name = "product_portfolio/compliance/compliance_vulnerabilities_card.html"
    limit = 5

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        viewable_products = get_viewable_products(self.request.user)

        vulnerabilities = (
            Vulnerability.objects.scope(self.request.user.dataspace)
            .filter(
                affected_packages__productpackages__product__in=viewable_products,
                risk_level__in=["critical", "high"],
            )
            .annotate(
                product_count=Count(
                    "affected_packages__productpackages__product",
                    filter=Q(affected_packages__productpackages__product__in=viewable_products),
                    distinct=True,
                ),
            )
            .filter(product_count__gt=0)
            .order_by("-risk_score", "-product_count", "advisory_id")
        )

        context["vulnerabilities_qs"] = vulnerabilities[: self.limit]
        context["total_vulnerabilities_with_issues"] = vulnerabilities.count()
        return context


class ProductLicenseComplianceExportView(
    LoginRequiredMixin,
    ExportComplianceMixin,
    BaseProductViewMixin,
    DataspaceScopeMixin,
    GetDataspacedObjectMixin,
    BaseDetailView,
):
    """Export license compliance data for a single product."""

    export_filename = "license_compliance"
    export_fields = {
        "spdx_license_key": "SPDX license key",
        "short_name": "Short name",
        "key": "Key",
        "package_count": "Packages",
        "compliance_alert": "Compliance alert",
    }

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        return super().get(request, *args, **kwargs)

    def get_export_queryset(self):
        productpackages = self.object.productpackages.all()
        licenses = License.objects.filter(productpackage__in=productpackages)
        return licenses.annotate(
            package_count=Count("productpackage"),
            compliance_alert=F("usage_policy__compliance_alert"),
        ).order_by("-package_count")


class ProductSecurityComplianceExportView(
    LoginRequiredMixin,
    ExportComplianceMixin,
    BaseProductViewMixin,
    DataspaceScopeMixin,
    GetDataspacedObjectMixin,
    BaseDetailView,
):
    """Export security compliance data for a single product."""

    export_filename = "security_compliance"
    export_fields = {
        "advisory_id": "Vulnerability ID",
        "aliases": "Aliases",
        "summary": "Summary",
        "risk_level": "Risk level",
        "risk_score": "Risk score",
        "exploitability": "Exploitability",
        "weighted_severity": "Weighted severity",
        "affected_package_count": "Affected packages",
        "fixed_by_packages_count": "Fixed packages",
        "resource_url": "Reference URL",
        "advisory_uid": "Advisory UID",
    }

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        return super().get(request, *args, **kwargs)

    def get_export_queryset(self):
        product = self.object
        vulnerabilities = product.get_vulnerability_qs(risk_threshold=None)
        package_ids = product.productpackages.values_list("package_id", flat=True)
        return vulnerabilities.annotate(
            affected_package_count=Count(
                "affected_packages",
                filter=Q(affected_packages__in=package_ids),
                distinct=True,
            ),
        ).order_by_risk()
