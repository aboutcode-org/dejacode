#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import logging

from django.apps import apps
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models import Case
from django.db.models import CharField
from django.db.models import Count
from django.db.models import GeneratedField
from django.db.models import Max
from django.db.models import OuterRef
from django.db.models import Subquery
from django.db.models import Value
from django.db.models import When
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from cyclonedx import model as cdx_model
from cyclonedx.model import vulnerability as cdx_vulnerability

from dejacode_toolkit.vulnerablecode import get_plain_purl
from dje.fields import JSONListField
from dje.models import DataspacedManager
from dje.models import DataspacedModel
from dje.models import DataspacedQuerySet
from dje.models import HistoryDateFieldsMixin
from dje.models import HistoryUserFieldsMixin
from dje.models import ProductSecuredQuerySet

logger = logging.getLogger("dje")

RISK_SCORE_RANGES = {
    "low": (0.1, 2.9),
    "medium": (3.0, 5.9),
    "high": (6.0, 7.9),
    "critical": (8.0, 10.0),
}


def get_risk_level(score):
    """Return the risk severity level for a given risk score."""
    if score is None:
        return ""
    score = float(score)
    for label, (low, high) in RISK_SCORE_RANGES.items():
        if low <= score <= high:
            return label
    return ""


class VulnerabilityQuerySet(DataspacedQuerySet):
    def with_affected_products_count(self):
        """Annotate the QuerySet with the affected_products_count."""
        return self.annotate(
            affected_products_count=Count(
                "affected_packages__productpackages__product", distinct=True
            ),
        )

    def with_affected_packages_count(self):
        """Annotate the QuerySet with the affected_packages_count."""
        return self.annotate(
            affected_packages_count=Count("affected_packages", distinct=True),
        )

    def order_by_risk(self):
        return self.order_by(
            models.F("risk_score").desc(nulls_last=True),
            models.F("weighted_severity").desc(nulls_last=True),
            models.F("exploitability").desc(nulls_last=True),
        )

    def added_or_updated_today(self):
        today = timezone.now().replace(hour=0, minute=0, second=0)
        return self.filter(last_modified_date__gte=today)


class Vulnerability(HistoryDateFieldsMixin, DataspacedModel):
    """
    A software vulnerability with a unique identifier and alternate aliases.

    Adapted from the VulnerableCode AdvisoryV2 model at
    https://github.com/nexB/vulnerablecode/blob/main/vulnerabilities/models.py

    Note that this model implements the HistoryDateFieldsMixin but not the
    HistoryUserFieldsMixin as the Vulnerability records are usually created
    automatically on object addition or during schedule tasks.
    """

    advisory_uid = models.CharField(
        max_length=250,
        help_text=_(
            "Unique ID for the datasource used for this advisory ."
            "e.g.: pysec_importer_v2/PYSEC-2020-2233"
        ),
    )
    datasource_id = models.CharField(
        max_length=50,
        blank=True,
        help_text=_("ID of the VulnerableCode datasource of this advisory, such as ghsa or nginx."),
    )
    advisory_id = models.CharField(
        max_length=200,
        help_text=_(
            "An advisory is a vulnerability identifier in some database, such as PYSEC-2020-2233"
        ),
    )
    resource_url = models.URLField(
        _("Resource URL"),
        max_length=1024,
        blank=True,
        help_text=_("URL of the data source for this Vulnerability."),
    )
    summary = models.TextField(
        help_text=_("A brief summary of the vulnerability, outlining its nature and impact."),
        blank=True,
    )
    aliases = JSONListField(
        blank=True,
        help_text=_(
            "A list of aliases for this vulnerability, such as CVE identifiers "
            "(e.g., 'CVE-2017-1000136')."
        ),
    )
    fixed_by_packages = JSONListField(
        blank=True,
        help_text=_("A list of packages that fix this vulnerability."),
    )
    fixed_by_packages_count = models.GeneratedField(
        expression=models.Func(models.F("fixed_by_packages"), function="jsonb_array_length"),
        output_field=models.IntegerField(),
        db_persist=True,
    )
    ssvc_trees = JSONListField(
        blank=True,
        help_text=_("A list of SSVC decision trees for this vulnerability."),
    )
    todo_count = models.PositiveIntegerField(
        default=0,
        help_text=_(
            "Number of open curation ToDos (data issues such as conflicting affected "
            "packages) reported by VulnerableCode for this advisory."
        ),
    )
    is_curation = models.BooleanField(
        default=False,
        help_text=_("Indicates whether this is a curation advisory."),
    )
    curating_advisories = JSONListField(
        blank=True,
        help_text=_("A list of URLs of the advisories curated by this curation advisory."),
    )
    KNOWN_EXPLOITS = 2.0
    EXPLOITABILITY_CHOICES = [
        (0.5, _("No exploits known")),
        (1.0, _("Potential exploits")),
        (KNOWN_EXPLOITS, _("Known exploits")),
    ]
    exploitability = models.DecimalField(
        null=True,
        blank=True,
        max_digits=2,
        decimal_places=1,
        choices=EXPLOITABILITY_CHOICES,
        help_text=_(
            "Exploitability refers to the potential or probability of a software "
            "package vulnerability being exploited by malicious actors to compromise "
            "systems, applications, or networks. "
            "It is determined automatically by discovery of exploits."
        ),
    )
    weighted_severity = models.DecimalField(
        null=True,
        blank=True,
        max_digits=3,
        decimal_places=1,
        help_text=_(
            "Weighted severity is the highest value calculated by multiplying each "
            "severity by its corresponding weight, divided by 10."
        ),
    )
    risk_score = models.DecimalField(
        null=True,
        blank=True,
        max_digits=3,
        decimal_places=1,
        help_text=_(
            "Risk score from 0.0 to 10.0, with higher values indicating greater "
            "vulnerability risk. "
            "This score is the maximum of the weighted severity multiplied by "
            "exploitability, capped at 10."
        ),
    )
    risk_level = GeneratedField(
        expression=Case(
            When(risk_score__gte=8.0, then=Value("critical")),
            When(risk_score__gte=6.0, then=Value("high")),
            When(risk_score__gte=3.0, then=Value("medium")),
            When(risk_score__gte=0.1, then=Value("low")),
            default=Value(""),
            output_field=CharField(max_length=8),
        ),
        output_field=CharField(max_length=8),
        db_persist=True,
    )

    objects = DataspacedManager.from_queryset(VulnerabilityQuerySet)()

    class Meta:
        verbose_name_plural = "Vulnerabilities"
        unique_together = (("dataspace", "advisory_uid"), ("dataspace", "uuid"))
        indexes = [
            models.Index(fields=["advisory_uid"]),
            models.Index(fields=["datasource_id"]),
            models.Index(fields=["advisory_id"]),
            models.Index(fields=["exploitability"]),
            models.Index(fields=["weighted_severity"]),
            models.Index(fields=["risk_score"]),
            models.Index(fields=["risk_level"]),
        ]

    def __str__(self):
        return self.advisory_id

    @property
    def cve(self):
        for alias in self.aliases:
            if alias.startswith("CVE-"):
                return alias

    @property
    def highest_ssvc_decision(self):
        """Return the most severe SSVC decision among this vulnerability's published trees."""
        decisions = {tree.get("decision") for tree in self.ssvc_trees}
        for decision in ("Act", "Attend", "Track*", "Track"):
            if decision in decisions:
                return decision

    @property
    def curating_advisory_links(self):
        """Return (url, label) pairs, the label being the advisory UID from the URL."""
        return [
            (advisory_url, advisory_url.rstrip("/").split("/advisories/")[-1])
            for advisory_url in self.curating_advisories
        ]

    def add_affected(self, instances, update_score=True):
        """Assign the ``instances`` (Package or Product) as affected by this vulnerability."""
        if not isinstance(instances, (list, tuple, models.QuerySet)):
            instances = [instances]

        for instance in instances:
            instance.add_affected_by(vulnerability=self, update_score=update_score)

    @classmethod
    def create_from_data(cls, dataspace, data, validate=False, affecting=None):
        """Create a Vulnerability from provided ``data``."""
        instance = super().create_from_data(user=dataspace, data=data, validate=False)

        if affecting:
            instance.add_affected(affecting)

        return instance

    @classmethod
    def get_or_create_from_data(cls, dataspace, data, validate=False):
        """Get or create a Vulnerability from provided ``data``."""
        vulnerability_qs = Vulnerability.objects.scope(dataspace)

        data = data.copy()
        # CycloneDX uses "id" where we expect advisory_id and advisory_uid.
        if "id" in data:
            cyclonedx_id = data.pop("id")
            data.setdefault("advisory_id", cyclonedx_id)
            data.setdefault("advisory_uid", cyclonedx_id)

        advisory_uid = data.get("advisory_uid")
        if not advisory_uid:
            return

        vulnerability = vulnerability_qs.get_or_none(advisory_uid=advisory_uid)
        if not vulnerability:
            vulnerability = cls.create_from_data(
                dataspace=dataspace,
                data=data,
                validate=validate,
            )

        return vulnerability

    def as_cyclonedx(self, affected_instances, analysis=None):
        affects = [
            cdx_vulnerability.BomTarget(ref=instance.cyclonedx_bom_ref)
            for instance in affected_instances
        ]

        properties = None
        if analysis is not None and analysis.is_reachable is not None:
            properties = [
                cdx_model.Property(
                    name="aboutcode:is_reachable",
                    value="true" if analysis.is_reachable else "false",
                )
            ]

        cdx_analysis = analysis.as_cyclonedx() if analysis else None

        source = cdx_vulnerability.VulnerabilitySource(
            name="VulnerableCode",
            url=self.resource_url,
        )

        return cdx_vulnerability.Vulnerability(
            id=self.advisory_id,
            source=source,
            description=self.summary,
            affects=affects,
            analysis=cdx_analysis,
            properties=properties,
        )


class VulnerabilityAnalysisContentMixin(models.Model):
    """Core analysis content fields, shared with AnalysisPreset. CycloneDX-aligned."""

    # cyclonedx.model.impact_analysis.ImpactAnalysisState
    class State(models.TextChoices):
        RESOLVED = "resolved"
        RESOLVED_WITH_PEDIGREE = "resolved_with_pedigree"
        EXPLOITABLE = "exploitable"
        IN_TRIAGE = "in_triage"
        FALSE_POSITIVE = "false_positive"
        NOT_AFFECTED = "not_affected"

    # cyclonedx.model.impact_analysis.ImpactAnalysisJustification
    class Justification(models.TextChoices):
        CODE_NOT_PRESENT = "code_not_present"
        CODE_NOT_REACHABLE = "code_not_reachable"
        PROTECTED_AT_PERIMETER = "protected_at_perimeter"
        PROTECTED_AT_RUNTIME = "protected_at_runtime"
        PROTECTED_BY_COMPILER = "protected_by_compiler"
        PROTECTED_BY_MITIGATING_CONTROL = "protected_by_mitigating_control"
        REQUIRES_CONFIGURATION = "requires_configuration"
        REQUIRES_DEPENDENCY = "requires_dependency"
        REQUIRES_ENVIRONMENT = "requires_environment"

    # cyclonedx.model.impact_analysis.ImpactAnalysisResponse
    class Response(models.TextChoices):
        CAN_NOT_FIX = "can_not_fix"
        ROLLBACK = "rollback"
        UPDATE = "update"
        WILL_NOT_FIX = "will_not_fix"
        WORKAROUND_AVAILABLE = "workaround_available"

    state = models.CharField(
        max_length=25,
        blank=True,
        choices=State.choices,
        help_text=_(
            "Declares the current state of an occurrence of a vulnerability, "
            "after automated or manual analysis."
        ),
    )
    justification = models.CharField(
        max_length=35,
        blank=True,
        choices=Justification.choices,
        help_text=_("The rationale of why the impact analysis state was asserted."),
    )
    responses = ArrayField(
        models.CharField(
            max_length=20,
            choices=Response.choices,
        ),
        blank=True,
        null=True,
        help_text=_(
            "A response to the vulnerability by the manufacturer, supplier, or project "
            "responsible for the affected component or service. "
            "More than one response is allowed. "
            "Responses are strongly encouraged for vulnerabilities where the analysis "
            "state is exploitable."
        ),
    )
    detail = models.TextField(
        blank=True,
        help_text=_(
            "Detailed description of the impact including methods used during assessment. "
            "If a vulnerability is not exploitable, this field should include specific "
            "details on why the component or service is not impacted by this vulnerability."
        ),
    )

    class Meta:
        abstract = True


class VulnerabilityAnalysisMixin(VulnerabilityAnalysisContentMixin):
    """Aligned with the cyclonedx.model.vulnerability.VulnerabilityAnalysis"""

    first_issued = models.DateTimeField(
        auto_now_add=True,
        help_text=_("The date and time (timestamp) when the analysis was first issued."),
    )
    last_updated = models.DateTimeField(
        auto_now=True,
        help_text=_("The date and time (timestamp) when the analysis was last updated."),
    )

    class Meta:
        abstract = True

    def as_cyclonedx(self):
        if not any([self.state, self.justification, self.responses, self.detail]):
            return None

        state = cdx_vulnerability.ImpactAnalysisState(self.state) if self.state else None
        justification = (
            cdx_vulnerability.ImpactAnalysisJustification(self.justification)
            if self.justification
            else None
        )

        return cdx_vulnerability.VulnerabilityAnalysis(
            state=state,
            justification=justification,
            responses=self.responses,
            detail=self.detail,
        )


class AffectedByVulnerabilityRelationship(DataspacedModel):
    vulnerability = models.ForeignKey(
        to="vulnerabilities.Vulnerability",
        on_delete=models.CASCADE,
    )
    detected_date = models.DateTimeField(
        auto_now_add=True,
        help_text=_(
            "Date and time when this vulnerability was first detected on this object. "
            "Used to measure how long a vulnerability has remained unaddressed. "
            "Defaults to the time the record was created."
        ),
    )

    class Meta:
        abstract = True


class AffectedByVulnerabilityMixin(models.Model):
    """Add the `vulnerability` many to many field."""

    affected_by_vulnerabilities = models.ManyToManyField(
        to="vulnerabilities.Vulnerability",
        related_name="affected_%(class)ss",
        help_text=_("Vulnerabilities affecting this object."),
    )
    # Based on vulnerablecode.vulnerabilities.models.Package
    risk_score = models.DecimalField(
        null=True,
        blank=True,
        max_digits=3,
        decimal_places=1,
        help_text=_(
            "Risk score between 0.0 and 10.0, where higher values "
            "indicate greater vulnerability risk for the package."
        ),
    )

    class Meta:
        abstract = True

    @property
    def is_vulnerable(self):
        return self.affected_by_vulnerabilities.exists()

    def update_risk_score(self):
        """Calculate and save the maximum risk score from all affected vulnerabilities."""
        qs = self.affected_by_vulnerabilities.aggregate(models.Max("risk_score"))
        max_score = qs["risk_score__max"]

        self.risk_score = max_score
        self.save(update_fields=["risk_score"])
        return self.risk_score

    def add_affected_by(self, vulnerability, update_score=True):
        """Add ``vulnerability`` as affecting this instance."""
        through_defaults = {"dataspace_id": self.dataspace_id}
        self.affected_by_vulnerabilities.add(vulnerability, through_defaults=through_defaults)
        if update_score:
            self.update_risk_score()

    def get_entry_for_package(self, vulnerablecode):
        if not self.package_url:
            return

        # Not cached: the links missing from a stale answer would be removed.
        response = vulnerablecode.bulk_search_by_purl(
            purls=[get_plain_purl(self.package_url)],
            timeout=10,
        )

        if response and response.get("results"):
            affected_by_vulnerabilities = response["results"][0].get("affected_by_vulnerabilities")
            return affected_by_vulnerabilities

    def get_entry_from_vulnerablecode(self):
        from component_catalog.models import Package
        from dejacode_toolkit.vulnerablecode import VulnerableCode

        dataspace = self.dataspace
        vulnerablecode = VulnerableCode(dataspace)

        is_vulnerablecode_enabled = all(
            [
                vulnerablecode.is_configured(),
                dataspace.enable_vulnerablecodedb_access,
            ]
        )
        if not is_vulnerablecode_enabled:
            return

        elif isinstance(self, Package):
            return self.get_entry_for_package(vulnerablecode)

    def fetch_vulnerabilities(self):
        affected_by_vulnerabilities = self.get_entry_from_vulnerablecode()
        # None when the package is unknown to VulnerableCode or its list is truncated.
        if affected_by_vulnerabilities is None:
            return

        advisory_uids = [data["advisory_uid"] for data in affected_by_vulnerabilities]
        remove_withdrawn_vulnerabilities(packages=[self], advisory_uids=advisory_uids)
        self.create_vulnerabilities(
            vulnerabilities_data=affected_by_vulnerabilities, from_vulnerablecode=True
        )

    def create_vulnerabilities(self, vulnerabilities_data, from_vulnerablecode=False):
        """Create and assign Vulnerabilities to this Package from provided vulnerabilities_data."""
        from component_catalog.models import Package

        vulnerabilities = []
        for vulnerability_data in vulnerabilities_data:
            vulnerability = Vulnerability.get_or_create_from_data(
                dataspace=self.dataspace,
                data=vulnerability_data,
            )
            # VulnerableCode data overrides an advisory first created by an SBOM import,
            # as the bulk refresh does.
            if from_vulnerablecode:
                vulnerability.update_from_data(user=None, data=vulnerability_data, override=True)
            vulnerabilities.append(vulnerability)

        self.affected_by_vulnerabilities.add(
            *vulnerabilities,
            through_defaults={
                "dataspace_id": self.dataspace_id,
                "from_vulnerablecode": from_vulnerablecode,
            },
        )
        # A vulnerability also declared by another source is kept when VulnerableCode
        # no longer reports it.
        if not from_vulnerablecode:
            self.affected_by_vulnerabilities.through.objects.filter(
                package=self,
                vulnerability__in=vulnerabilities,
                from_vulnerablecode=True,
            ).update(from_vulnerablecode=False)

        self.update_risk_score()
        if isinstance(self, Package):
            self.productpackages.update_weighted_risk_score()

        return vulnerabilities


def remove_withdrawn_vulnerabilities(packages, advisory_uids):
    """
    Unlink from the ``packages`` the vulnerabilities that VulnerableCode no longer
    reports, and update their risk score.
    Only the links created from VulnerableCode are removed, not the imported ones.
    """
    Package = apps.get_model("component_catalog", "Package")
    PackageAffectedByVulnerability = apps.get_model(
        "component_catalog", "PackageAffectedByVulnerability"
    )
    withdrawn_links = PackageAffectedByVulnerability.objects.filter(
        package__in=packages,
        from_vulnerablecode=True,
    ).exclude(vulnerability__advisory_uid__in=advisory_uids)

    unlinked_package_ids = set(withdrawn_links.values_list("package_id", flat=True))
    if not unlinked_package_ids:
        return

    withdrawn_links.delete()
    # A queryset update: Package.save() would also process the assigned licenses.
    max_risk_score = (
        PackageAffectedByVulnerability.objects.filter(package=OuterRef("pk"))
        .values("package")
        .annotate(max_risk_score=Max("vulnerability__risk_score"))
        .values("max_risk_score")
    )
    Package.objects.filter(id__in=unlinked_package_ids).update(risk_score=Subquery(max_risk_score))


class VulnerabilityAnalysis(
    VulnerabilityAnalysisMixin,
    HistoryUserFieldsMixin,
    DataspacedModel,
):
    product_package = models.ForeignKey(
        to="product_portfolio.ProductPackage",
        on_delete=models.CASCADE,
        related_name="vulnerability_analyses",
        help_text=_("The ProductPackage relationship being analyzed."),
    )
    vulnerability = models.ForeignKey(
        to="vulnerabilities.Vulnerability",
        on_delete=models.CASCADE,
        related_name="vulnerability_analyses",
        help_text=_("The vulnerability being analyzed in the context of the ProductPackage."),
    )
    # Shortcut fields to simplify QuerySets filtering
    product = models.ForeignKey(
        to="product_portfolio.Product",
        on_delete=models.CASCADE,
        related_name="vulnerability_analyses",
    )
    package = models.ForeignKey(
        to="component_catalog.Package",
        on_delete=models.CASCADE,
        related_name="vulnerability_analyses",
    )
    # Regular fields
    is_reachable = models.BooleanField(
        null=True,
        help_text=_(
            "Indicates whether the vulnerability is reachable in the context of this "
            "product package."
        ),
    )
    applied_by_preset = models.ForeignKey(
        to="vulnerabilities_triage.AnalysisPreset",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="applied_analyses",
        help_text=_(
            "The analysis preset that automatically created this analysis."
            " Cleared when a user edits the analysis manually."
        ),
    )

    objects = DataspacedManager.from_queryset(ProductSecuredQuerySet)()

    class Meta:
        unique_together = (("product_package", "vulnerability"), ("dataspace", "uuid"))
        indexes = [
            models.Index(fields=["state"]),
            models.Index(fields=["justification"]),
            models.Index(fields=["is_reachable"]),
        ]

    def __str__(self):
        return f"{self.vulnerability} analysis"

    def save(self, *args, **kwargs):
        """Set the product and package fields values from the product_package FK."""
        self.product_id = self.product_package.product_id
        self.package_id = self.product_package.package_id
        super().save(*args, **kwargs)

    def propagate(self, product_uuid, user):
        """Propagate this Analysis to another Product."""
        from product_portfolio.models import ProductPackage

        # Get the equivalent ProductPackage in the target product.
        product_package_qs = ProductPackage.objects.product_secured(user, perms="change_product")
        try:
            product_package = product_package_qs.get(
                product__uuid=product_uuid,
                package=self.package,
                dataspace=self.dataspace,
            )
        except models.ObjectDoesNotExist:
            return

        target_analysis_base_data = {
            "product_package": product_package,
            "vulnerability": self.vulnerability,
            "dataspace": self.dataspace,
        }

        existing_analysis = VulnerabilityAnalysis.objects.filter(**target_analysis_base_data)
        if existing_analysis:  # Update
            target_analysis = existing_analysis[0]
            target_analysis.last_modified_by = user
        else:  # New
            target_analysis = VulnerabilityAnalysis(
                **target_analysis_base_data,
                created_by=user,
                last_modified_by=user,
            )

        fields_to_clone = [
            "state",
            "justification",
            "responses",
            "detail",
            "is_reachable",
        ]
        for field_name in fields_to_clone:
            setattr(target_analysis, field_name, getattr(self, field_name))

        target_analysis.applied_by_preset = None
        target_analysis.save()
        return target_analysis
