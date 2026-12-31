#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import json
import uuid

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.forms import BaseModelFormSet
from django.forms.formsets import DELETION_FIELD_NAME
from django.urls import reverse_lazy
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from crispy_forms.bootstrap import InlineCheckboxes
from crispy_forms.helper import FormHelper
from crispy_forms.layout import HTML
from crispy_forms.layout import Fieldset
from crispy_forms.layout import Layout
from crispy_forms.layout import Submit
from guardian.shortcuts import assign_perm

from component_catalog.forms import BaseAddToProductForm
from component_catalog.forms import ComponentAddToProductForm
from component_catalog.forms import KeywordsField
from component_catalog.forms import PackageAddToProductForm
from component_catalog.forms import SetKeywordsChoicesFormMixin
from component_catalog.license_expression_dje import LicenseExpressionFormMixin
from component_catalog.models import Component
from component_catalog.programming_languages import PROGRAMMING_LANGUAGES
from dejacode_toolkit.purldb import PurlDB
from dejacode_toolkit.scancodeio import ScanCodeIO
from dje.fields import SmartFileField
from dje.forms import ColorCodeFormMixin
from dje.forms import DataspacedAdminForm
from dje.forms import DataspacedModelForm
from dje.forms import DefaultOnAdditionLabelMixin
from dje.forms import Group
from dje.forms import JSONListField
from dje.forms import OwnerChoiceField
from dje.forms import StrictSubmit
from dje.forms import autocomplete_placeholder
from dje.mass_update import DejacodeMassUpdateForm
from dje.models import History
from dje.permissions import assign_all_object_permissions
from dje.permissions import copy_object_permissions
from dje.utils import clone_related_objects
from dje.widgets import AdminAwesompleteInputWidget
from dje.widgets import AutocompleteInput
from dje.widgets import AwesompleteInputWidget
from dje.widgets import DatePicker
from product_portfolio.models import CodebaseResource
from product_portfolio.models import CodebaseResourceUsage
from product_portfolio.models import Product
from product_portfolio.models import ProductComponent
from product_portfolio.models import ProductComponentAssignedLicense
from product_portfolio.models import ProductDependency
from product_portfolio.models import ProductPackage
from product_portfolio.models import ProductPackageAssignedLicense
from product_portfolio.models import ScanCodeProject
from product_portfolio.tasks import pull_project_data_from_scancodeio_task
from product_portfolio.tasks import scancodeio_submit_project_task
from vulnerabilities.models import VulnerabilityAnalysis
from vulnerabilities.triage.models import ProductTriageRuleset


class NameVersionValidationFormMixin:
    """
    Add unique_together validation.
    This validation is usually handled at the model level during the
    `Model._perform_unique_checks` method.
    Since the secured manager logic is not available there,
    the queryset during unique validation is empty.
    We are duplicating that logic here with the proper `get_queryset` call.
    """

    def clean(self):
        cleaned_data = super().clean()

        model = self._meta.model
        user = self.user if getattr(self, "user", None) else self.request.user
        dataspace_id = self.instance.dataspace_id or user.dataspace_id

        lookup_kwargs = {
            "dataspace_id": dataspace_id,
            "name": cleaned_data.get("name"),
            "version": cleaned_data.get("version", ""),
        }

        # For this validation, we cannot limit the QS only to the user access
        # but we need to validate against the whole Dataspace.
        qs = model.unsecured_objects.filter(**lookup_kwargs)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            unique_check = [field for field in lookup_kwargs.keys() if field != "dataspace_id"]
            raise self.instance.unique_error_message(model, unique_check)


def relink_cloned_codebase_resources(cloned_pairs_by_model):
    """
    Point the cloned codebase resources to the cloned product component and package.
    A link to a relation that was not cloned is cleared, as it belongs to the source product.
    """
    cloned_component_by_original_pk = dict(cloned_pairs_by_model.get(ProductComponent, []))
    cloned_package_by_original_pk = dict(cloned_pairs_by_model.get(ProductPackage, []))

    linked_resources = [
        cloned_resource
        for _, cloned_resource in cloned_pairs_by_model.get(CodebaseResource, [])
        if cloned_resource.product_component_id or cloned_resource.product_package_id
    ]
    for resource in linked_resources:
        resource.product_component = cloned_component_by_original_pk.get(
            resource.product_component_id
        )
        resource.product_package = cloned_package_by_original_pk.get(resource.product_package_id)

    CodebaseResource.objects.bulk_update(
        linked_resources, ["product_component", "product_package"], batch_size=1000
    )


class ProductForm(
    LicenseExpressionFormMixin,
    DefaultOnAdditionLabelMixin,
    NameVersionValidationFormMixin,
    DataspacedModelForm,
):
    default_on_addition_fields = ["configuration_status"]
    save_as = False

    keywords = KeywordsField()

    class Meta:
        model = Product
        fields = [
            "name",
            "version",
            "owner",
            "copyright",
            "notice_text",
            "license_expression",
            "release_date",
            "description",
            "homepage_url",
            "primary_language",
            "is_active",
            "configuration_status",
            "contact",
            "keywords",
            "vulnerabilities_risk_threshold",
        ]
        field_classes = {
            "owner": OwnerChoiceField,
        }
        widgets = {
            "copyright": forms.Textarea(attrs={"rows": 2}),
            "notice_text": forms.Textarea(attrs={"rows": 2}),
            "description": forms.Textarea(attrs={"rows": 2}),
            "owner": AutocompleteInput(
                attrs={
                    "data-api_url": reverse_lazy("api_v2:owner-list"),
                },
                display_link=False,
                display_attribute="name",
            ),
            "release_date": DatePicker,
            "primary_language": AwesompleteInputWidget(
                attrs=autocomplete_placeholder,
                data_list=",".join(PROGRAMMING_LANGUAGES),
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["owner"].user = self.user

    def assign_object_perms(self, user):
        assign_perm("view_product", user, self.instance)

        if user.has_perm("product_portfolio.change_product"):
            assign_perm("change_product", user, self.instance)

        if user.has_perm("product_portfolio.delete_product"):
            assign_perm("delete_product", user, self.instance)

    @property
    def helper(self):
        helper = super().helper

        helper.layout = Layout(
            Fieldset(
                None,
                Group("name", "version", "owner"),
                HTML("<hr>"),
                "license_expression",
                Group("copyright", "notice_text"),
                HTML("<hr>"),
                Group("description", "keywords"),
                Group("primary_language", "homepage_url", "contact"),
                HTML("<hr>"),
                Group("is_active", "configuration_status", "release_date"),
                HTML("<hr>"),
                Group("vulnerabilities_risk_threshold", HTML(""), HTML("")),
                HTML("<hr>"),
                Submit("submit", self.submit_label, css_class="btn-success"),
            ),
        )

        return helper


class ProductCloneForm(NameVersionValidationFormMixin, forms.ModelForm):
    copy_inventory = forms.BooleanField(
        label=_("Components, Packages, and Dependencies"),
        required=False,
        initial=True,
    )
    copy_codebase_resources = forms.BooleanField(
        label=_("Codebase resources"),
        required=False,
        initial=True,
    )
    copy_triage_rulesets = forms.BooleanField(
        label=_("Vulnerability triage rules"),
        required=False,
        initial=True,
    )
    copy_object_permissions = forms.BooleanField(
        label=_("Permissions (view, change, delete grants)"),
        required=False,
        initial=True,
    )

    # Relations to duplicate, grouped by the form field that enables them.
    relations_by_field = {
        "copy_inventory": [ProductComponent, ProductPackage, ProductDependency],
        "copy_codebase_resources": [CodebaseResource],
        "copy_triage_rulesets": [ProductTriageRuleset],
    }
    # Relations carrying their own concluded license expression (`licenses` m2m): cloned
    # with `copy=True` to skip the expensive per-row license re-resolution, their existing
    # license assignments are copied over directly instead through their AssignedLicense model.
    assigned_license_models = {
        ProductComponent: (ProductComponentAssignedLicense, "productcomponent"),
        ProductPackage: (ProductPackageAssignedLicense, "productpackage"),
    }

    class Meta:
        model = Product
        fields = ["name", "version"]

    def __init__(self, user, source_product, *args, **kwargs):
        self.user = user
        self.source_product = source_product

        cloned_instance = Product.unsecured_objects.get(pk=source_product.pk)
        cloned_instance.pk = None
        cloned_instance._state.adding = True
        cloned_instance.uuid = uuid.uuid4()
        if source_product.version:
            cloned_instance.version = f"{source_product.version} (copy)"[:100]
        else:
            cloned_instance.version = "copy"
        cloned_instance.created_by = user
        cloned_instance.last_modified_by = user
        if hasattr(cloned_instance, "request_count"):
            cloned_instance.request_count = None

        kwargs["instance"] = cloned_instance
        super().__init__(*args, **kwargs)

    @property
    def helper(self):
        helper = FormHelper()
        helper.form_method = "post"
        helper.form_id = "product-clone-form"
        helper.attrs = {"autocomplete": "off"}
        helper.layout = Layout(
            Fieldset(
                None,
                Group("name", "version"),
                HTML("<hr>"),
                HTML(f"<p>{_('Data to copy over to the clone:')}</p>"),
                "copy_inventory",
                "copy_codebase_resources",
                "copy_triage_rulesets",
                "copy_object_permissions",
                HTML("<hr>"),
                HTML(
                    format_html(
                        '<a href="{}" class="btn btn-outline-secondary me-2"'
                        ' data-bs-toggle="tooltip" title="{}">{}</a>',
                        self.source_product.get_absolute_url(),
                        _("Back to product"),
                        _("Cancel"),
                    )
                ),
                Submit("submit", _("Clone Product"), css_class="btn-success"),
            ),
        )
        return helper

    def _clone_relations(self, model_class, target_product):
        """
        Clone `model_class` relations from the source product onto `target_product`.

        Return a list of (original_pk, cloned_relation) pairs.
        """
        assigned_license_model = self.assigned_license_models.get(model_class)
        save_kwargs = {"copy": True} if assigned_license_model else None

        cloned_pairs = clone_related_objects(
            model_class, "product", self.source_product.id, target_product, save_kwargs=save_kwargs
        )

        if not assigned_license_model:
            return cloned_pairs

        license_model, license_fk_name = assigned_license_model
        for original_pk, cloned_relation in cloned_pairs:
            clone_related_objects(license_model, license_fk_name, original_pk, cloned_relation)

        return cloned_pairs

    def _clone_vulnerability_analyses(self, cloned_pairs_by_model, target_product):
        cloned_package_by_original_pk = dict(cloned_pairs_by_model.get(ProductPackage, []))
        if not cloned_package_by_original_pk:
            return

        for analysis in VulnerabilityAnalysis.objects.filter(product=self.source_product):
            cloned_product_package = cloned_package_by_original_pk.get(analysis.product_package_id)
            if not cloned_product_package:
                continue

            VulnerabilityAnalysis.objects.create(
                dataspace=target_product.dataspace,
                product_package=cloned_product_package,
                vulnerability=analysis.vulnerability,
                state=analysis.state,
                justification=analysis.justification,
                responses=analysis.responses,
                is_reachable=analysis.is_reachable,
                detail=analysis.detail,
                created_by=self.user,
                last_modified_by=self.user,
            )

    def _clone_deployment_links(self, cloned_pairs_by_model, target_product):
        cloned_resource_by_original_pk = dict(cloned_pairs_by_model.get(CodebaseResource, []))
        if not cloned_resource_by_original_pk:
            return

        original_resource_ids = set(cloned_resource_by_original_pk)
        usages = CodebaseResourceUsage.objects.filter(
            Q(deployed_from_id__in=original_resource_ids)
            | Q(deployed_to_id__in=original_resource_ids)
        )
        for usage in usages:
            deployed_from = cloned_resource_by_original_pk.get(usage.deployed_from_id)
            deployed_to = cloned_resource_by_original_pk.get(usage.deployed_to_id)
            if not deployed_from or not deployed_to:
                continue

            CodebaseResourceUsage.objects.create(
                uuid=uuid.uuid4(),
                dataspace=target_product.dataspace,
                deployed_from=deployed_from,
                deployed_to=deployed_to,
            )

    def save(self, commit=True):
        from product_portfolio.importers import paused_product_package_reevaluation
        from product_portfolio.importers import reevaluate_products

        instance = super().save(commit)

        History.log_addition(self.user, instance)
        assign_all_object_permissions(self.user, instance)

        cloned_pairs_by_model = {}
        with paused_product_package_reevaluation():
            for field_name, model_classes in self.relations_by_field.items():
                if not self.cleaned_data.get(field_name):
                    continue
                for model_class in model_classes:
                    cloned_pairs = self._clone_relations(model_class, instance)
                    cloned_pairs_by_model[model_class] = cloned_pairs

            if self.cleaned_data.get("copy_inventory"):
                self._clone_vulnerability_analyses(cloned_pairs_by_model, instance)

        relink_cloned_codebase_resources(cloned_pairs_by_model)

        if self.cleaned_data.get("copy_codebase_resources"):
            self._clone_deployment_links(cloned_pairs_by_model, instance)

        reevaluate_products([instance])

        if self.cleaned_data.get("copy_object_permissions"):
            copy_object_permissions(self.source_product, instance)

        return instance


class ProductAdminForm(
    LicenseExpressionFormMixin,
    NameVersionValidationFormMixin,
    SetKeywordsChoicesFormMixin,
    DataspacedAdminForm,
):
    keywords = JSONListField(
        required=False,
        widget=AdminAwesompleteInputWidget(attrs=autocomplete_placeholder),
    )

    def __init__(self, *args, **kwargs):
        # Required for SetKeywordsChoicesFormMixin
        self.dataspace = self.request.user.dataspace
        super().__init__(*args, **kwargs)


class ProductComponentLicenseExpressionFormMixin(LicenseExpressionFormMixin):
    relation_fk_field = "component"


class ProductRelatedAdminForm(DataspacedAdminForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # `product` is not in self.fields when used in Inlines
        is_inline = "product" not in self.fields
        if not is_inline:
            product_qs = Product.objects.get_queryset(self.request.user, "change_product")
            self.fields["product"].queryset = product_qs


class ProductComponentAdminForm(
    ProductComponentLicenseExpressionFormMixin,
    ProductRelatedAdminForm,
):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["feature"].widget = AdminAwesompleteInputWidget(data_list="#feature_datalist")


class ProductPackageAdminForm(ProductComponentAdminForm):
    relation_fk_field = "package"


class ProductMassUpdateForm(SetKeywordsChoicesFormMixin, DejacodeMassUpdateForm):
    keywords = JSONListField(
        required=False,
        widget=AwesompleteInputWidget(attrs=autocomplete_placeholder),
    )

    class Meta:
        fields = [
            "version",
            "copyright",
            "notice_text",
            "description",
            "keywords",
            "homepage_url",
            "primary_language",
            "admin_notes",
            "is_active",
            "configuration_status",
            "contact",
            "vcs_url",
            "code_view_url",
            "bug_tracking_url",
            "keywords",
        ]


class ProductComponentMassUpdateForm(DejacodeMassUpdateForm):
    class Meta:
        fields = [
            "review_status",
            "purpose",
            "notes",
            "is_deployed",
            "is_modified",
            "extra_attribution_text",
            "package_paths",
            "feature",
            "reference_notes",
            "issue_ref",
            "name",
            "version",
            "owner",
            "copyright",
            "homepage_url",
            "primary_language",
        ]


class ProductPackageMassUpdateForm(DejacodeMassUpdateForm):
    class Meta:
        fields = [
            "review_status",
            "purpose",
            "notes",
            "is_deployed",
            "is_modified",
            "extra_attribution_text",
            "package_paths",
            "feature",
            "reference_notes",
            "issue_ref",
        ]


class AttributionConfigurationForm(forms.Form):
    pc_query = forms.ModelChoiceField(
        label=_("Product component query"),
        required=False,
        queryset=None,
        help_text="Optionally select a query that will restrict the selected "
        "Product components to those that meet your criteria for attribution "
        "obligations.",
    )

    component_query = forms.ModelChoiceField(
        label=_("Component query"),
        required=False,
        queryset=None,
        help_text="Optionally select a query that will restrict the selected "
        "components to those that meet your criteria for attribution "
        "obligations.",
    )

    is_deployed = forms.BooleanField(
        label=_("Exclude components that are not deployed on the product"),
        required=False,
        initial=True,
        help_text="If checked, only deployed components will be included in the generated "
        "attribution document. If unchecked, all product components will be included "
        "in the generated attribution document, both deployed and not deployed.",
    )

    all_license_texts = forms.BooleanField(
        label=_("Include all component licenses"),
        required=False,
        initial=True,
        help_text="If checked, all licenses associated with a component will be identified in "
        "the attribution document, along with links to the license texts.",
    )

    subcomponent_hierarchy = forms.BooleanField(
        label=_("Include complete subcomponent hierarchy"),
        required=False,
        initial=True,
        help_text="If checked, all subcomponents of the product components will be included "
        "in the generated attribution document. If not checked, only the components "
        "directly assigned to the product will be included.",
    )

    toc_as_nested_list = forms.BooleanField(
        label=_("Display components as hierarchy"),
        required=False,
        initial=True,
        help_text="If checked the components list will be displayed as a hierarchy. "
        "Otherwise as a plain list.",
    )

    include_homepage_url = forms.BooleanField(
        label=_("Include component homepage URL"),
        required=False,
        initial=False,
        help_text="If checked, the homepage URL associated with a component will be printed "
        "before the copyright notice.",
    )

    include_standard_notice = forms.BooleanField(
        label=_("Include standard notice"),
        required=False,
        initial=False,
        help_text="If checked, the standard notice associated with a product component license "
        "will be printed after the license expression.",
    )

    group_by_feature = forms.BooleanField(
        label=_("Group components and packages by feature"),
        required=False,
        initial=False,
        help_text="If checked, the attribution list will group the components and packages of "
        "the product within each feature.",
    )

    include_packages = forms.BooleanField(
        label=_("Include packages"),
        required=False,
        initial=False,
        help_text="If checked, the attribution will include the packages directly assigned "
        "to the product.",
    )

    def __init__(self, request, *args, **kwargs):
        """Scope the Query QuerySet to user dataspace and ContentType."""
        super().__init__(*args, **kwargs)

        from reporting.models import Query

        scoped_queryset = Query.objects.scope(request.user.dataspace)
        self.fields["pc_query"].queryset = scoped_queryset.get_for_model(ProductComponent)
        self.fields["pc_query"].widget.attrs["class"] = "span7"
        self.fields["component_query"].queryset = scoped_queryset.get_for_model(Component)
        self.fields["component_query"].widget.attrs["class"] = "span7"

    def clean(self):
        cleaned_data = super().clean()
        pc_query = cleaned_data.get("pc_query")
        component_query = cleaned_data.get("component_query")

        subcomponent_hierarchy = cleaned_data.get("subcomponent_hierarchy")
        toc_as_nested_list = cleaned_data.get("toc_as_nested_list")
        group_by_feature = cleaned_data.get("group_by_feature")

        if pc_query and component_query:
            raise forms.ValidationError("Only one Query type allowed at once.")

        for query in [pc_query, component_query]:
            if query and not query.is_valid():
                raise forms.ValidationError("Query not valid.")

        if toc_as_nested_list and not subcomponent_hierarchy:
            raise forms.ValidationError(
                'Subcomponent as nested lists requires "Include complete subcomponent hierarchy".'
            )

        if group_by_feature and not toc_as_nested_list:
            raise forms.ValidationError(
                'Grouping components by feature requires "Display components as hierarchy".'
            )

    @property
    def helper(self):
        helper = FormHelper()
        helper.form_method = "get"
        helper.form_id = "attribution-configuration-form"
        helper.attrs = {"autocomplete": "off"}
        helper.add_input(Submit("submit", "Generate Attribution"))
        return helper


class ComparisonExcludeFieldsForm(forms.Form):
    FIELD_CHOICES = (
        ("purpose", "Purpose"),
        ("notes", "Notes"),
        ("is_deployed", "Is Deployed"),
        ("is_modified", "Is Modified"),
        ("extra_attribution_text", "Extra Attribution Text"),
        ("package_paths", "Package Paths"),
        ("license_expression", "License Expression"),
        ("review_status", "Review Status"),
    )

    exclude = forms.MultipleChoiceField(
        label="",
        choices=FIELD_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False,
    )

    @property
    def helper(self):
        helper = FormHelper()
        helper.form_id = "exclude_fields_form"
        helper.form_method = "get"
        helper.attrs = {"autocomplete": "off"}

        helper.layout = Layout(
            HTML('<div class="mb-2">Exclude fields from comparison:</div>'),
            InlineCheckboxes("exclude"),
            Submit("submit", _("Exclude selected")),
        )

        return helper


class ProductItemPurposeForm(ColorCodeFormMixin, DataspacedAdminForm):
    pass


class ProductRelationFormMixin:
    def __init__(self, user, *args, **kwargs):
        super().__init__(user, *args, **kwargs)
        product_field = self.fields["product"]
        product_field.widget = forms.widgets.HiddenInput()

    def get_expression_widget_attrs(self):
        attrs = super().get_expression_widget_attrs()

        if not self.relation_fk_field:
            return

        relation_field = getattr(self.instance, self.relation_fk_field, None)
        if not relation_field:
            return

        licenses_qs = relation_field.licenses.for_expression()
        keys = licenses_qs.values_list("key", flat=True)
        if keys:
            keys = list(keys) + ["AND", "OR", "WITH"]
            attrs["data-list"] = ", ".join(keys)
        return attrs

    @property
    def helper(self):
        helper = FormHelper()
        helper.form_method = "post"
        helper.form_id = "update-productrelation-form"
        helper.form_tag = True
        helper.disable_csrf = True
        # Do not include the media since the form is injected in the
        # HTML content through AJAX request and this may cause browser issues.
        helper.include_media = False
        return helper


class ProductPackageForm(
    ProductRelationFormMixin,
    PackageAddToProductForm,
):
    pass


class ProductComponentForm(
    ProductRelationFormMixin,
    ComponentAddToProductForm,
):
    pass


class ProductCustomComponentForm(
    ProductRelationFormMixin,
    BaseAddToProductForm,
):
    relation_fk_field = None

    class Meta(BaseAddToProductForm.Meta):
        model = ProductComponent
        fields = [
            "name",
            "version",
            "owner",
            "copyright",
            "homepage_url",
            "download_url",
            "primary_language",
            "reference_notes",
        ] + BaseAddToProductForm.Meta.fields


class ImportFromScanForm(forms.Form):
    upload_file = SmartFileField(
        label=_("Scan results JSON file"),
        extensions=["json"],
    )
    create_codebase_resources = forms.BooleanField(
        label=_('Create Codebase Resources (from "files" resources)'),
        required=False,
        initial=False,
        help_text=_(
            "Create Codebase Resources on the Product you are updating to "
            "identify the paths in your codebase that provide the location of "
            "imported Packages."
        ),
    )
    create_dependencies = forms.BooleanField(
        label=_("Create Dependencies"),
        required=False,
        initial=settings.CREATE_DEPENDENCIES_DEFAULT,
        help_text=_(
            "When checked, dependency relationships between packages discovered in the "
            "import will be created on the Product."
        ),
    )
    stop_on_error = forms.BooleanField(
        label=_("Stop and cancel import on data validation error"),
        required=False,
        initial=False,
        help_text=_(
            "When checked, the whole import process will be stopped and "
            "reverted (no objects created) if a data entry is not valid in the "
            "DejaCode context. By default, those validation issues are skipped "
            "and displayed as warnings."
        ),
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        self.dataspace = user.dataspace
        super().__init__(*args, **kwargs)

    @property
    def helper(self):
        helper = FormHelper()
        helper.attrs = {"autocomplete": "off"}
        helper.layout = Layout(
            Fieldset(
                None,
                "upload_file",
                "create_codebase_resources",
                "create_dependencies",
                "stop_on_error",
                StrictSubmit("submit", _("Import"), css_class="btn-success col-2"),
            ),
        )
        return helper

    def save(self, product):
        from product_portfolio.importers import ImportFromScan

        sid = transaction.savepoint_create()
        importer = ImportFromScan(
            product,
            self.user,
            upload_file=self.cleaned_data.get("upload_file"),
            create_codebase_resources=self.cleaned_data.get("create_codebase_resources"),
            create_dependencies=self.cleaned_data.get("create_dependencies"),
            stop_on_error=self.cleaned_data.get("stop_on_error"),
        )

        try:
            warnings, created_counts = importer.save()
        except ValidationError:
            transaction.savepoint_rollback(sid)
            raise

        transaction.savepoint_commit(sid)

        if self.dataspace.enable_vulnerablecodedb_access:
            product.fetch_vulnerabilities()

        return warnings, created_counts


class BaseProductImportFormView(forms.Form):
    project_type = None

    input_file = SmartFileField(
        label=_("file or zip archive"),
        required=True,
    )

    update_existing_packages = forms.BooleanField(
        label=_("Update existing packages with discovered packages data"),
        required=False,
        initial=False,
        help_text=_(
            "If checked, the discovered packages from the manifest that are already "
            "existing in your Dataspace will be updated with ScanCode data. "
            "Note that only the empty fields will be updated. "
            "By default (un-checked), existing packages will be assigned to the product "
            "without any modification."
        ),
    )
    scan_all_packages = forms.BooleanField(
        label=_("Scan all packages of this product post-import"),
        required=False,
        initial=False,
        help_text=_(
            "If checked, multiple scans will be initiated on the ScanCode.io server "
            "for all of the packages assigned to your product."
        ),
    )
    infer_download_urls = forms.BooleanField(
        label=_("Infer missing download URLs"),
        required=False,
        initial=True,
        help_text=_(
            "When a download URL is missing from the input data, attempt to infer it "
            "from the Package URL (purl). A download URL is required for package scanning."
        ),
    )
    create_dependencies = forms.BooleanField(
        label=_("Create Dependencies"),
        required=False,
        initial=settings.CREATE_DEPENDENCIES_DEFAULT,
        help_text=_(
            "When checked, dependency relationships between packages discovered in the "
            "import will be created on the Product."
        ),
    )
    improve_packages_from_purldb = forms.BooleanField(
        label=_("Improve packages from PurlDB post-import"),
        required=False,
        initial=False,
        help_text=_(
            "If checked, the packages of this product will be completed with PurlDB data, "
            "such as missing download URLs, before the post-import scans."
        ),
    )

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.purldb_enabled = PurlDB(user.dataspace).is_enabled()

    def clean_improve_packages_from_purldb(self):
        improve_packages_from_purldb = self.cleaned_data["improve_packages_from_purldb"]
        if improve_packages_from_purldb and not self.purldb_enabled:
            raise ValidationError(_("PurlDB is not available in your Dataspace."))
        return improve_packages_from_purldb

    @property
    def helper(self):
        helper = FormHelper()
        helper.form_method = "post"
        helper.form_id = "import-manifest-form"
        helper.attrs = {"autocomplete": "off"}
        field_names = [
            "input_file",
            "infer_download_urls",
            "update_existing_packages",
            "improve_packages_from_purldb",
            "scan_all_packages",
            "create_dependencies",
        ]
        if not self.purldb_enabled:
            field_names.remove("improve_packages_from_purldb")
        helper.layout = Layout(
            Fieldset(
                None,
                *field_names,
                StrictSubmit("submit", _("Import"), css_class="btn-success col-2"),
            ),
        )
        return helper

    def submit(self, product, user):
        scancode_project = ScanCodeProject.objects.create(
            product=product,
            dataspace=product.dataspace,
            type=self.project_type,
            input_file=self.cleaned_data.get("input_file"),
            update_existing_packages=self.cleaned_data.get("update_existing_packages"),
            scan_all_packages=self.cleaned_data.get("scan_all_packages"),
            infer_download_urls=self.cleaned_data.get("infer_download_urls"),
            import_options={
                "create_dependencies": self.cleaned_data.get("create_dependencies", False),
                "improve_packages_from_purldb": self.cleaned_data.get(
                    "improve_packages_from_purldb", False
                ),
            },
            created_by=user,
        )

        transaction.on_commit(
            lambda: scancodeio_submit_project_task.delay(
                scancodeproject_uuid=scancode_project.uuid,
                user_uuid=user.uuid,
                pipeline_name=self.pipeline_name,
            )
        )


def validate_sbom_file(value):
    """Validate SBOM JSON file content."""
    filename = value.name.lower()
    if not filename.endswith(".json"):
        return

    try:
        file_content = value.read().decode("utf-8")
        json_data = json.loads(file_content)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValidationError(_("Invalid JSON file. Please provide a properly formatted JSON."))
    finally:
        value.seek(0)  # Reset file pointer after reading

    if headers := json_data.get("headers", []):
        tool_name = headers[0].get("tool_name", "")
        if "scan" in tool_name.lower():
            raise ValidationError(
                "Your file appears to be a ScanCode scan results. "
                'You want to use the "Import ScanCode scan results" action instead.'
            )


class LoadSBOMsForm(BaseProductImportFormView):
    project_type = ScanCodeProject.ProjectType.LOAD_SBOMS
    pipeline_name = "load_sbom"

    input_file = SmartFileField(
        label=_("SBOM file or zip archive"),
        extensions=["json", "ABOUT", "zip"],
        validators=[validate_sbom_file],
        required=True,
    )


class ImportManifestsForm(BaseProductImportFormView):
    project_type = ScanCodeProject.ProjectType.IMPORT_FROM_MANIFEST
    pipeline_name = "resolve_dependencies:StaticResolver,DynamicResolver"

    input_file = SmartFileField(
        label=_("Manifest file or zip archive"),
        required=True,
    )


class StrongTextWidget(forms.Widget):
    def render(self, name, value, attrs=None, renderer=None):
        if value:
            return (
                f'<div class="object_display">'
                f"<strong>{value.get_absolute_link(target='_blank')}</strong>"
                f"</div>"
            )


class ProductRelationInlineFormMixin:
    can_add_perm = None

    def __init__(self, filterset, *args, **kwargs):
        self.filterset = filterset

        super().__init__(*args, **kwargs)

        labels = [
            ("notes", "Review notes"),
            ("is_modified", "Modified"),
            ("is_deployed", "Deployed"),
        ]

        for field_name, label in labels:
            field = self.fields.get(field_name)
            if field:
                field.label = label

        instance = kwargs.get("instance")
        object_display = self.fields["object_display"]
        if instance:
            object_display.initial = instance.related_component_or_package
            object_display.widget = StrongTextWidget()
            object_display.disabled = True
        elif self.can_add_perm:
            object_display.widget.can_add = self.user.has_perm(self.can_add_perm)

        # Builds the headers only for the first form entry of the formset.
        # The table headers in `table_inline_formset.html` are loaded from
        # `formset.forms.0`.
        if self.filterset and self.prefix == "form-0":
            self.make_sortable_headers()

    def make_sortable_headers(self):
        """Inject sort and filter links in the field labels to be displayed as table headers."""
        sortable_fields = []
        sort_filter = self.filterset.filters.get("sort")
        if sort_filter:
            sortable_fields = list(sort_filter.param_map.keys())

        query_no_sort = self.filterset.get_query_no_sort()
        current_sort = self.filterset.data.get("sort", "") if self.filterset else "no-sort"

        for field_name in sortable_fields:
            field = self.fields.get(field_name)
            if not field:
                continue

            active = ""
            reverse = ""
            direction = ""

            if field_name in current_sort:
                active = "active"
                direction = "-up"
                if not current_sort.startswith("-"):
                    reverse = "-"
                    direction = "-down"

            params = "?"
            if query_no_sort:
                params += f"{query_no_sort}&"

            sort_link_template = (
                '<a href="{}sort={}{}" class="sort {}" '
                '   aria-label="Sort">'
                '<i class="fas fa-sort{}"></i>'
                "</a>"
            )
            sort_link = format_html(
                sort_link_template, params, reverse, field_name, active, direction
            )

            if field_name in ["component", "package"]:
                field = self.fields["object_display"]

            filter_form = ""
            filterable_fields = [
                "review_status",
                "purpose",
                "is_deployed",
                "is_modified",
            ]
            if field_name in filterable_fields:
                filter_form = self.filterset.form[field_name]

            field.label = format_html("{} {} {}", field.label, sort_link, filter_form)


class ProductComponentInlineForm(
    ProductRelationInlineFormMixin,
    ProductComponentForm,
):
    can_add_perm = "component_catalog.add_component"

    object_display = forms.CharField(
        label="Component",
        required=True,
        widget=AutocompleteInput(
            attrs={
                "data-api_url": reverse_lazy("api_v2:component-list"),
            },
            display_link=False,
            can_add=False,
        ),
    )

    def clean(self):
        component = self.cleaned_data.get("component")
        if not component:
            self.add_error("object_display", "Invalid Component.")


class ProductPackageInlineForm(
    ProductRelationInlineFormMixin,
    ProductPackageForm,
):
    can_add_perm = None  # Package inline addition is not implemented

    object_display = forms.CharField(
        label="Package",
        required=True,
        widget=AutocompleteInput(
            attrs={
                "data-api_url": reverse_lazy("api_v2:package-list"),
            },
            display_link=False,
            can_add=False,
        ),
    )

    def clean(self):
        package = self.cleaned_data.get("package")
        if not package:
            self.add_error("object_display", "Invalid Package.")


class TableInlineFormSetHelper(FormHelper):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.form_tag = False
        self.template = "bootstrap5/table_inline_formset.html"


class BaseProductRelationshipInlineFormSet(BaseModelFormSet):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.set_delete_label_as_icon()

    def set_delete_label_as_icon(self):
        """Replace the default "Delete" label by an icon."""
        icon = "far fa-trash-alt"
        icon_template = (
            '<span title="Delete" data-bs-toggle="tooltip" data-bs-placement="top">'
            '  <i class="{}"></i>'
            "</span>"
        )
        icon_label = format_html(icon_template, icon)

        for form in self.forms:
            deletion_field = form.fields.get(DELETION_FIELD_NAME)
            if deletion_field:
                deletion_field.label = icon_label

    def delete_existing(self, obj, commit=True):
        """Log a deletion in the Product History."""
        user = self.form_kwargs["user"]
        product = obj.product
        related_model_name = obj._meta.model_name.replace("product", "")
        delete_message = f'Deleted {related_model_name}  "{obj}"'

        super().delete_existing(obj, commit)

        History.log_change(user, product, message=delete_message)
        product.last_modified_by = user
        product.save()


class ProductGridConfigurationForm(forms.Form):
    FIELD_CHOICES = (
        ("license_expression", "License expression"),
        ("review_status", "Review status"),
        ("purpose", "Purpose"),
        ("notes", "Review notes"),
        ("is_deployed", "Deployed"),
        ("is_modified", "Modified"),
        ("extra_attribution_text", "Extra attribution text"),
        ("feature", "Feature"),
        ("issue_ref", "Issue ref"),
    )

    displayed_fields = forms.MultipleChoiceField(
        label="Displayed columns:",
        choices=FIELD_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False,
    )

    @classmethod
    def get_fields_name(cls):
        return [field_name for field_name, _ in cls.FIELD_CHOICES]

    @property
    def helper(self):
        helper = FormHelper()
        helper.form_id = "grid_configuration_form"
        helper.form_method = "post"
        helper.attrs = {"autocomplete": "off"}
        helper.form_tag = False
        return helper


class PullProjectDataForm(forms.Form):
    project_name_or_uuid = forms.CharField(
        label=_("Project name or UUID"),
        required=True,
    )
    update_existing_packages = forms.BooleanField(
        label=_("Update existing packages from pulled data"),
        required=False,
        initial=False,
        help_text=_(
            "If checked, the discovered packages from the Project that are already "
            "existing in your Dataspace will be updated with ScanCode.io data. "
            "Note that only the empty fields will be updated. "
            "By default (un-checked), existing packages will be assign to the product "
            "without any modification."
        ),
    )
    create_dependencies = forms.BooleanField(
        label=_("Create Dependencies"),
        required=False,
        initial=settings.CREATE_DEPENDENCIES_DEFAULT,
        help_text=_(
            "When checked, dependency relationships between packages discovered in the "
            "import will be created on the Product."
        ),
    )

    @property
    def helper(self):
        helper = FormHelper()
        helper.form_tag = False
        helper.form_method = "post"
        helper.form_id = "pull-project-data-form"
        helper.attrs = {"autocomplete": "off"}
        return helper

    def get_project_data(self, project_name_or_uuid, user):
        scancodeio = ScanCodeIO(user.dataspace)
        for field_name in ["name", "uuid"]:
            project_data = scancodeio.find_project(**{field_name: project_name_or_uuid})
            if project_data:
                return project_data

    def submit(self, product, user):
        project_name_or_uuid = self.cleaned_data.get("project_name_or_uuid")
        project_data = self.get_project_data(project_name_or_uuid, user)

        if not project_data:
            msg = f'Project "{project_name_or_uuid}" not found on ScanCode.io.'
            raise ValidationError(msg)

        scancode_project = ScanCodeProject.objects.create(
            product=product,
            dataspace=product.dataspace,
            type=ScanCodeProject.ProjectType.PULL_FROM_SCANCODEIO,
            project_uuid=project_data.get("uuid"),
            update_existing_packages=self.cleaned_data.get("update_existing_packages"),
            scan_all_packages=False,
            import_options={
                "create_dependencies": self.cleaned_data.get("create_dependencies", False),
            },
            status=ScanCodeProject.Status.SUBMITTED,
            created_by=user,
        )

        transaction.on_commit(
            lambda: pull_project_data_from_scancodeio_task.delay(
                scancodeproject_uuid=scancode_project.uuid,
            )
        )


class ScanAllPackagesForm(forms.Form):
    infer_download_urls = forms.BooleanField(
        label=_("Infer missing download URLs"),
        required=False,
        initial=True,
        help_text=_(
            "When a download URL is missing for packages, attempt to infer it "
            "from the Package URL (purl). "
            "A download URL is required for package scanning."
        ),
    )

    @property
    def helper(self):
        helper = FormHelper()
        helper.form_method = "post"
        helper.form_id = "scan-all-packages-form"
        helper.attrs = {"autocomplete": "off"}
        helper.layout = Layout("infer_download_urls")
        return helper
