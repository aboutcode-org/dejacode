#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

from __future__ import annotations

from typing import Literal
from typing import NotRequired
from typing import TypedDict


class AggregateSeverity(TypedDict):
    """
    Is a vehicle that is provided by the document producer to convey the urgency and criticality with which the one or more vulnerabilities reported should be addressed. It is a document-level metric and applied to the document as a whole — not any specific vulnerability. The range of values in this field is defined according to the document producer's policies and procedures.
    """

    namespace: NotRequired[str]
    text: str


class Tlp(TypedDict):
    """
    Provides details about the TLP classification of the document.
    """

    label: Literal["AMBER", "GREEN", "RED", "WHITE"]
    url: NotRequired[str]


class Distribution(TypedDict):
    """
    Describe any constraints on how this document might be shared.
    """

    text: NotRequired[str]
    tlp: NotRequired[Tlp]


class Publisher(TypedDict):
    """
    Provides information about the publisher of the document.
    """

    category: Literal["coordinator", "discoverer", "other", "translator", "user", "vendor"]
    contact_details: NotRequired[str]
    issuing_authority: NotRequired[str]
    name: str
    namespace: str


type Alias = str


class Engine(TypedDict):
    """
    Contains information about the engine that generated the CSAF document.
    """

    name: str
    version: NotRequired[str]


class Generator(TypedDict):
    """
    Is a container to hold all elements related to the generation of the document. These items will reference when the document was actually created, including the date it was generated and the entity that generated it.
    """

    date: NotRequired[str]
    engine: Engine


class Cwe(TypedDict):
    """
    Holds the MITRE standard Common Weakness Enumeration (CWE) for the weakness associated.
    """

    id: str
    name: str


class Id(TypedDict):
    """
    Contains a single unique label or tracking ID for the vulnerability.
    """

    system_name: str
    text: str


class Involvement(TypedDict):
    """
    Is a container, that allows the document producers to comment on the level of involvement (or engagement) of themselves or third parties in the vulnerability identification, scoping, and remediation process.
    """

    date: NotRequired[str]
    party: Literal["coordinator", "discoverer", "other", "user", "vendor"]
    status: Literal[
        "completed",
        "contact_attempted",
        "disputed",
        "in_progress",
        "not_contacted",
        "open",
    ]
    summary: NotRequired[str]


type Entitlement = str


class RestartRequired(TypedDict):
    """
    Provides information on category of restart is required by this remediation to become effective.
    """

    category: Literal[
        "connected",
        "dependencies",
        "machine",
        "none",
        "parent",
        "service",
        "system",
        "vulnerable_component",
        "zone",
    ]
    details: NotRequired[str]


type AccessVectorType = Literal["NETWORK", "ADJACENT_NETWORK", "LOCAL"]


type AccessComplexityType = Literal["HIGH", "MEDIUM", "LOW"]


type AuthenticationType = Literal["MULTIPLE", "SINGLE", "NONE"]


type CiaType = Literal["NONE", "PARTIAL", "COMPLETE"]


type ExploitabilityType = Literal[
    "UNPROVEN", "PROOF_OF_CONCEPT", "FUNCTIONAL", "HIGH", "NOT_DEFINED"
]


type RemediationLevelType = Literal[
    "OFFICIAL_FIX", "TEMPORARY_FIX", "WORKAROUND", "UNAVAILABLE", "NOT_DEFINED"
]


type ReportConfidenceType = Literal["UNCONFIRMED", "UNCORROBORATED", "CONFIRMED", "NOT_DEFINED"]


type CollateralDamagePotentialType = Literal[
    "NONE", "LOW", "LOW_MEDIUM", "MEDIUM_HIGH", "HIGH", "NOT_DEFINED"
]


type TargetDistributionType = Literal["NONE", "LOW", "MEDIUM", "HIGH", "NOT_DEFINED"]


type CiaRequirementType = Literal["LOW", "MEDIUM", "HIGH", "NOT_DEFINED"]


type ScoreType = float


type AttackVectorType = Literal["NETWORK", "ADJACENT_NETWORK", "LOCAL", "PHYSICAL"]


type ModifiedAttackVectorType = Literal[
    "NETWORK", "ADJACENT_NETWORK", "LOCAL", "PHYSICAL", "NOT_DEFINED"
]


type AttackComplexityType = Literal["HIGH", "LOW"]


type ModifiedAttackComplexityType = Literal["HIGH", "LOW", "NOT_DEFINED"]


type PrivilegesRequiredType = Literal["HIGH", "LOW", "NONE"]


type ModifiedPrivilegesRequiredType = Literal["HIGH", "LOW", "NONE", "NOT_DEFINED"]


type UserInteractionType = Literal["NONE", "REQUIRED"]


type ModifiedUserInteractionType = Literal["NONE", "REQUIRED", "NOT_DEFINED"]


type ScopeType = Literal["UNCHANGED", "CHANGED"]


type ModifiedScopeType = Literal["UNCHANGED", "CHANGED", "NOT_DEFINED"]


type CiaTypeModel = Literal["NONE", "LOW", "HIGH"]


type ModifiedCiaType = Literal["NONE", "LOW", "HIGH", "NOT_DEFINED"]


type ExploitCodeMaturityType = Literal[
    "UNPROVEN", "PROOF_OF_CONCEPT", "FUNCTIONAL", "HIGH", "NOT_DEFINED"
]


type ConfidenceType = Literal["UNKNOWN", "REASONABLE", "CONFIRMED", "NOT_DEFINED"]


type SeverityType = Literal["NONE", "LOW", "MEDIUM", "HIGH", "CRITICAL"]


type Name = str


class AcknowledgmentsTItem(TypedDict):
    """
    Acknowledges contributions by describing those that contributed.
    """

    names: NotRequired[list[Name]]
    organization: NotRequired[str]
    summary: NotRequired[str]
    urls: NotRequired[list[str]]


type AcknowledgmentsT = list[AcknowledgmentsTItem]
"""
Contains a list of acknowledgment elements.
"""


class FileHash(TypedDict):
    """
    Contains one hash value and algorithm of the file to be identified.
    """

    algorithm: str
    value: str


class Hash(TypedDict):
    """
    Contains all information to identify a file based on its cryptographic hash values.
    """

    file_hashes: list[FileHash]
    filename: str


type ModelNumber = str


type SerialNumber = str


type Sku = str


class XGenericUri(TypedDict):
    """
    Provides a generic extension point for any identifier which is either vendor-specific or derived from a standard not yet supported.
    """

    namespace: str
    uri: str


class ProductIdentificationHelper(TypedDict):
    """
    Provides at least one method which aids in identifying the product in an asset database.
    """

    cpe: NotRequired[str]
    hashes: NotRequired[list[Hash]]
    model_numbers: NotRequired[list[ModelNumber]]
    purl: NotRequired[str]
    sbom_urls: NotRequired[list[str]]
    serial_numbers: NotRequired[list[SerialNumber]]
    skus: NotRequired[list[Sku]]
    x_generic_uris: NotRequired[list[XGenericUri]]


type LangT = str


class NotesTItem(TypedDict):
    """
    Is a place to put all manner of text blobs related to the current context.
    """

    audience: NotRequired[str]
    category: Literal[
        "description",
        "details",
        "faq",
        "general",
        "legal_disclaimer",
        "other",
        "summary",
    ]
    text: str
    title: NotRequired[str]


type NotesT = list[NotesTItem]
"""
Contains notes which are specific to the current context.
"""


type ProductGroupIdT = str


type ProductGroupsT = list[ProductGroupIdT]
"""
Specifies a list of product_group_ids to give context to the parent item.
"""


type ProductIdT = str


type ProductsT = list[ProductIdT]
"""
Specifies a list of product_ids to give context to the parent item.
"""


class ReferencesTItem(TypedDict):
    """
    Holds any reference to conferences, papers, advisories, and other resources that are related and considered related to either a surrounding part of or the entire document and to be of value to the document consumer.
    """

    category: NotRequired[Literal["external", "self"]]
    summary: str
    url: str


type ReferencesT = list[ReferencesTItem]
"""
Holds a list of references.
"""


type VersionT = str


class RevisionHistoryItem(TypedDict):
    """
    Contains all the information elements required to track the evolution of a CSAF document.
    """

    date: str
    legacy_version: NotRequired[str]
    number: VersionT
    summary: str


class Tracking(TypedDict):
    """
    Is a container designated to hold all management attributes necessary to track a CSAF document as a whole.
    """

    aliases: NotRequired[list[Alias]]
    current_release_date: str
    generator: NotRequired[Generator]
    id: str
    initial_release_date: str
    revision_history: list[RevisionHistoryItem]
    status: Literal["draft", "final", "interim"]
    version: VersionT


class Document(TypedDict):
    """
    Captures the meta-data about this document describing a particular set of security advisories.
    """

    acknowledgments: NotRequired[AcknowledgmentsT]
    aggregate_severity: NotRequired[AggregateSeverity]
    category: str
    csaf_version: Literal["2.0"]
    distribution: NotRequired[Distribution]
    lang: NotRequired[LangT]
    notes: NotRequired[NotesT]
    publisher: Publisher
    references: NotRequired[ReferencesT]
    source_lang: NotRequired[LangT]
    title: str
    tracking: Tracking


class ProductGroup(TypedDict):
    """
    Defines a new logical group of products that can then be referred to in other parts of the document to address a group of products with a single identifier.
    """

    group_id: ProductGroupIdT
    product_ids: list[ProductIdT]
    summary: NotRequired[str]


class Flag(TypedDict):
    """
    Contains product specific information in regard to this vulnerability as a single machine readable flag.
    """

    date: NotRequired[str]
    group_ids: NotRequired[ProductGroupsT]
    label: Literal[
        "component_not_present",
        "inline_mitigations_already_exist",
        "vulnerable_code_cannot_be_controlled_by_adversary",
        "vulnerable_code_not_in_execute_path",
        "vulnerable_code_not_present",
    ]
    product_ids: NotRequired[ProductsT]


class ProductStatus(TypedDict):
    """
    Contains different lists of product_ids which provide details on the status of the referenced product related to the current vulnerability.
    """

    first_affected: NotRequired[ProductsT]
    first_fixed: NotRequired[ProductsT]
    fixed: NotRequired[ProductsT]
    known_affected: NotRequired[ProductsT]
    known_not_affected: NotRequired[ProductsT]
    last_affected: NotRequired[ProductsT]
    recommended: NotRequired[ProductsT]
    under_investigation: NotRequired[ProductsT]


class Remediation(TypedDict):
    """
    Specifies details on how to handle (and presumably, fix) a vulnerability.
    """

    category: Literal["mitigation", "no_fix_planned", "none_available", "vendor_fix", "workaround"]
    date: NotRequired[str]
    details: str
    entitlements: NotRequired[list[Entitlement]]
    group_ids: NotRequired[ProductGroupsT]
    product_ids: NotRequired[ProductsT]
    restart_required: NotRequired[RestartRequired]
    url: NotRequired[str]


class Threat(TypedDict):
    """
    Contains the vulnerability kinetic information. This information can change as the vulnerability ages and new information becomes available.
    """

    category: Literal["exploit_status", "impact", "target_set"]
    date: NotRequired[str]
    details: str
    group_ids: NotRequired[ProductGroupsT]
    product_ids: NotRequired[ProductsT]


class FullProductNameT(TypedDict):
    """
    Specifies information about the product and assigns the product_id.
    """

    name: str
    product_id: ProductIdT
    product_identification_helper: NotRequired[ProductIdentificationHelper]


class Relationship(TypedDict):
    """
    Establishes a link between two existing full_product_name_t elements, allowing the document producer to define a combination of two products that form a new full_product_name entry.
    """

    category: Literal[
        "default_component_of",
        "external_component_of",
        "installed_on",
        "installed_with",
        "optional_component_of",
    ]
    full_product_name: FullProductNameT
    product_reference: ProductIdT
    relates_to_product_reference: ProductIdT


class Score(TypedDict):
    """
    Specifies information about (at least one) score of the vulnerability and for which products the given value applies.
    """

    cvss_v2: NotRequired[Field0]
    cvss_v3: NotRequired[Field0_1 | Field1]
    products: ProductsT


class Vulnerability(TypedDict):
    """
    Is a container for the aggregation of all fields that are related to a single vulnerability in the document.
    """

    acknowledgments: NotRequired[AcknowledgmentsT]
    cve: NotRequired[str]
    cwe: NotRequired[Cwe]
    discovery_date: NotRequired[str]
    flags: NotRequired[list[Flag]]
    ids: NotRequired[list[Id]]
    involvements: NotRequired[list[Involvement]]
    notes: NotRequired[NotesT]
    product_status: NotRequired[ProductStatus]
    references: NotRequired[ReferencesT]
    release_date: NotRequired[str]
    remediations: NotRequired[list[Remediation]]
    scores: NotRequired[list[Score]]
    threats: NotRequired[list[Threat]]
    title: NotRequired[str]


class ProductTree(TypedDict):
    """
    Is a container for all fully qualified product names that can be referenced elsewhere in the document.
    """

    branches: NotRequired[BranchesT]
    full_product_names: NotRequired[list[FullProductNameT]]
    product_groups: NotRequired[list[ProductGroup]]
    relationships: NotRequired[list[Relationship]]


class CommonSecurityAdvisoryFramework(TypedDict):
    """
    Representation of security advisory information as a JSON document.
    """

    document: Document
    product_tree: NotRequired[ProductTree]
    vulnerabilities: NotRequired[list[Vulnerability]]


class BranchesTItem(TypedDict):
    """
    Is a part of the hierarchical structure of the product tree.
    """

    branches: NotRequired[BranchesT]
    category: Literal[
        "architecture",
        "host_name",
        "language",
        "legacy",
        "patch_level",
        "product_family",
        "product_name",
        "product_version",
        "product_version_range",
        "service_pack",
        "specification",
        "vendor",
    ]
    name: str
    product: NotRequired[FullProductNameT]


type BranchesT = list[BranchesTItem]
"""
Contains branch elements as children of the current element.
"""


class Field0(TypedDict):
    version: Literal["2.0"]
    vectorString: str
    accessVector: NotRequired[AccessVectorType]
    accessComplexity: NotRequired[AccessComplexityType]
    authentication: NotRequired[AuthenticationType]
    confidentialityImpact: NotRequired[CiaType]
    integrityImpact: NotRequired[CiaType]
    availabilityImpact: NotRequired[CiaType]
    baseScore: ScoreType
    exploitability: NotRequired[ExploitabilityType]
    remediationLevel: NotRequired[RemediationLevelType]
    reportConfidence: NotRequired[ReportConfidenceType]
    temporalScore: NotRequired[ScoreType]
    collateralDamagePotential: NotRequired[CollateralDamagePotentialType]
    targetDistribution: NotRequired[TargetDistributionType]
    confidentialityRequirement: NotRequired[CiaRequirementType]
    integrityRequirement: NotRequired[CiaRequirementType]
    availabilityRequirement: NotRequired[CiaRequirementType]
    environmentalScore: NotRequired[ScoreType]


class Field0_1(TypedDict):
    version: Literal["3.0"]
    vectorString: str
    attackVector: NotRequired[AttackVectorType]
    attackComplexity: NotRequired[AttackComplexityType]
    privilegesRequired: NotRequired[PrivilegesRequiredType]
    userInteraction: NotRequired[UserInteractionType]
    scope: NotRequired[ScopeType]
    confidentialityImpact: NotRequired[CiaTypeModel]
    integrityImpact: NotRequired[CiaTypeModel]
    availabilityImpact: NotRequired[CiaTypeModel]
    baseScore: ScoreType
    baseSeverity: SeverityType
    exploitCodeMaturity: NotRequired[ExploitCodeMaturityType]
    remediationLevel: NotRequired[RemediationLevelType]
    reportConfidence: NotRequired[ConfidenceType]
    temporalScore: NotRequired[ScoreType]
    temporalSeverity: NotRequired[SeverityType]
    confidentialityRequirement: NotRequired[CiaRequirementType]
    integrityRequirement: NotRequired[CiaRequirementType]
    availabilityRequirement: NotRequired[CiaRequirementType]
    modifiedAttackVector: NotRequired[ModifiedAttackVectorType]
    modifiedAttackComplexity: NotRequired[ModifiedAttackComplexityType]
    modifiedPrivilegesRequired: NotRequired[ModifiedPrivilegesRequiredType]
    modifiedUserInteraction: NotRequired[ModifiedUserInteractionType]
    modifiedScope: NotRequired[ModifiedScopeType]
    modifiedConfidentialityImpact: NotRequired[ModifiedCiaType]
    modifiedIntegrityImpact: NotRequired[ModifiedCiaType]
    modifiedAvailabilityImpact: NotRequired[ModifiedCiaType]
    environmentalScore: NotRequired[ScoreType]
    environmentalSeverity: NotRequired[SeverityType]


class Field1(TypedDict):
    version: Literal["3.1"]
    vectorString: str
    attackVector: NotRequired[AttackVectorType]
    attackComplexity: NotRequired[AttackComplexityType]
    privilegesRequired: NotRequired[PrivilegesRequiredType]
    userInteraction: NotRequired[UserInteractionType]
    scope: NotRequired[ScopeType]
    confidentialityImpact: NotRequired[CiaTypeModel]
    integrityImpact: NotRequired[CiaTypeModel]
    availabilityImpact: NotRequired[CiaTypeModel]
    baseScore: ScoreType
    baseSeverity: SeverityType
    exploitCodeMaturity: NotRequired[ExploitCodeMaturityType]
    remediationLevel: NotRequired[RemediationLevelType]
    reportConfidence: NotRequired[ConfidenceType]
    temporalScore: NotRequired[ScoreType]
    temporalSeverity: NotRequired[SeverityType]
    confidentialityRequirement: NotRequired[CiaRequirementType]
    integrityRequirement: NotRequired[CiaRequirementType]
    availabilityRequirement: NotRequired[CiaRequirementType]
    modifiedAttackVector: NotRequired[ModifiedAttackVectorType]
    modifiedAttackComplexity: NotRequired[ModifiedAttackComplexityType]
    modifiedPrivilegesRequired: NotRequired[ModifiedPrivilegesRequiredType]
    modifiedUserInteraction: NotRequired[ModifiedUserInteractionType]
    modifiedScope: NotRequired[ModifiedScopeType]
    modifiedConfidentialityImpact: NotRequired[ModifiedCiaType]
    modifiedIntegrityImpact: NotRequired[ModifiedCiaType]
    modifiedAvailabilityImpact: NotRequired[ModifiedCiaType]
    environmentalScore: NotRequired[ScoreType]
    environmentalSeverity: NotRequired[SeverityType]
