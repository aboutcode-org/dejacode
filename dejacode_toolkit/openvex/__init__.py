#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

from typing import Literal, NotRequired, TypedDict

Vulnerability = TypedDict(
    "Vulnerability",
    {
        "@id": NotRequired[str],
        "name": str,
        "description": NotRequired[str],
        "aliases": NotRequired[list[str]],
    },
    closed=True,
)


class Identifiers1(TypedDict, closed=True):
    purl: str
    cpe22: NotRequired[str]
    cpe23: NotRequired[str]


class Identifiers2(TypedDict, closed=True):
    purl: NotRequired[str]
    cpe22: str
    cpe23: NotRequired[str]


class Identifiers3(TypedDict, closed=True):
    purl: NotRequired[str]
    cpe22: NotRequired[str]
    cpe23: str


type Identifiers = Identifiers1 | Identifiers2 | Identifiers3


Hashes = TypedDict(
    "Hashes",
    {
        "md5": NotRequired[str],
        "sha1": NotRequired[str],
        "sha-256": NotRequired[str],
        "sha-384": NotRequired[str],
        "sha-512": NotRequired[str],
        "sha3-224": NotRequired[str],
        "sha3-256": NotRequired[str],
        "sha3-384": NotRequired[str],
        "sha3-512": NotRequired[str],
        "blake2s-256": NotRequired[str],
        "blake2b-256": NotRequired[str],
        "blake2b-512": NotRequired[str],
    },
    closed=True,
)


Subcomponent1 = TypedDict(
    "Subcomponent1",
    {
        "@id": str,
        "identifiers": NotRequired[Identifiers],
        "hashes": NotRequired[Hashes],
    },
    closed=True,
)


Subcomponent2 = TypedDict(
    "Subcomponent2",
    {
        "@id": NotRequired[str],
        "identifiers": Identifiers,
        "hashes": NotRequired[Hashes],
    },
    closed=True,
)


type Subcomponent = Subcomponent1 | Subcomponent2


Component1 = TypedDict(
    "Component1",
    {
        "@id": str,
        "identifiers": NotRequired[Identifiers],
        "hashes": NotRequired[Hashes],
        "subcomponents": NotRequired[list[Subcomponent]],
    },
    closed=True,
)


Component2 = TypedDict(
    "Component2",
    {
        "@id": NotRequired[str],
        "identifiers": Identifiers,
        "hashes": NotRequired[Hashes],
        "subcomponents": NotRequired[list[Subcomponent]],
    },
    closed=True,
)


type Component = Component1 | Component2


Statement = TypedDict(
    "Statement",
    {
        "@id": NotRequired[str],
        "version": NotRequired[int],
        "vulnerability": Vulnerability,
        "timestamp": NotRequired[str],
        "last_updated": NotRequired[str],
        "products": NotRequired[list[Component]],
        "status": Literal["not_affected", "affected", "fixed", "under_investigation"],
        "supplier": NotRequired[str],
        "status_notes": NotRequired[str],
        "justification": NotRequired[
            Literal[
                "component_not_present",
                "vulnerable_code_not_present",
                "vulnerable_code_not_in_execute_path",
                "vulnerable_code_cannot_be_controlled_by_adversary",
                "inline_mitigations_already_exist",
            ]
        ],
        "impact_statement": NotRequired[str],
        "action_statement": NotRequired[str],
        "action_statement_timestamp": NotRequired[str],
    },
    closed=True,
)


OpenVEX = TypedDict(
    "OpenVEX",
    {
        "@context": str,
        "@id": str,
        "author": str,
        "role": NotRequired[str],
        "timestamp": str,
        "last_updated": NotRequired[str],
        "version": int,
        "tooling": NotRequired[str],
        "statements": list[Statement],
    },
    closed=True,
)
