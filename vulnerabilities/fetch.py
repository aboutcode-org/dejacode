#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import json
import logging
from timeit import default_timer as timer

from django.contrib.contenttypes.models import ContentType
from django.contrib.humanize.templatetags.humanize import intcomma
from django.utils import timezone

from packageurl import PackageURL

from component_catalog.models import PACKAGE_URL_FIELDS
from component_catalog.models import Package
from component_catalog.models import PackageAffectedByVulnerability
from dejacode_toolkit.vulnerablecode import VulnerableCode
from dejacode_toolkit.vulnerablecode import get_plain_purls
from dje.models import DejacodeUser
from dje.utils import chunked_queryset
from dje.utils import humanize_time
from notification.models import fire_webhooks
from vulnerabilities.models import Vulnerability
from vulnerabilities.models import remove_withdrawn_vulnerabilities

logger = logging.getLogger("dje")


def fetch_from_vulnerablecode(
    dataspace, batch_size, update, timeout, log_func=None, err_func=None, verbosity=1
):
    """Fetch vulnerability data from VulnerableCode for all eligible packages in ``dataspace``."""
    start_time = timer()
    vulnerablecode = VulnerableCode(dataspace)
    if not vulnerablecode.is_configured():
        if log_func:
            log_func("VulnerableCode is not configured.")
        return

    available_types = vulnerablecode.get_package_url_available_types()
    if not available_types:
        raise ValueError("VulnerableCode did not return any supported package types.")

    package_qs = (
        Package.objects.scope(dataspace)
        .has_package_url()
        .only("dataspace", *PACKAGE_URL_FIELDS)
        .filter(type__in=available_types)
        .order_by("-last_modified_date")
    )
    package_count = package_qs.count()
    if log_func:
        log_func(f"{package_count} Packages in the queue.")

    results = fetch_for_packages(
        queryset=package_qs,
        dataspace=dataspace,
        batch_size=batch_size,
        update=update,
        timeout=timeout,
        log_func=log_func,
        err_func=err_func,
        verbosity=verbosity,
    )

    run_time = timer() - start_time
    if log_func:
        log_func(f"+ Created {intcomma(results.get('created', 0))} vulnerabilities")
        log_func(f"+ Updated {intcomma(results.get('updated', 0))} vulnerabilities")
        log_func(f"Completed in {humanize_time(run_time)}")

    if results:
        dataspace.vulnerabilities_updated_at = timezone.now()
        dataspace.save(update_fields=["vulnerabilities_updated_at"])
        log_func("Dataspace.vulnerabilities_updated_at updated")


def fetch_for_packages(
    queryset,
    dataspace,
    batch_size=50,
    update=True,
    timeout=None,
    log_func=None,
    err_func=None,
    verbosity=1,
):
    from product_portfolio.models import ProductPackage

    results = {"created": 0, "updated": 0}

    object_count = queryset.count()
    if object_count < 1:
        return results

    vulnerablecode = VulnerableCode(dataspace)
    # Tracks advisory_uids created during this run to avoid re-updating them in later batches.
    created_advisory_uids = set()

    for index, batch in enumerate(chunked_queryset(queryset, batch_size), start=1):
        batch_start = timer()
        progress_count = min(index * batch_size, object_count)
        if log_func:
            log_func(f"Progress: {intcomma(progress_count)}/{intcomma(object_count)}")

        batch_affected_packages = []
        batch_results = {"created": 0, "updated": 0}

        api_start = timer()
        vc_entries = vulnerablecode.get_vulnerable_purls(batch, details=True, timeout=timeout)
        api_elapsed = timer() - api_start

        if vc_entries is None:
            failed_purls = get_plain_purls(batch)
            payload = json.dumps({"purls": failed_purls, "details": True}, indent=4)
            error_msg = (
                f"VulnerableCode API call failed for batch {index} "
                f"({len(failed_purls)} purls, "
                f"progress: {intcomma(progress_count)}/{intcomma(object_count)}).\n{payload}"
            )
            logger.error(error_msg)
            if err_func:
                err_func(error_msg)
            elif log_func:
                log_func(f"  API call failed for batch {index} - skipping.")
            continue

        if log_func and verbosity >= 2:
            log_func(
                f"  API call: {humanize_time(api_elapsed)} ({len(vc_entries)} vulnerable purls)"
            )

        # One SELECT for all advisory_uids in this batch instead of one per vulnerability.
        all_advisory_uids = [
            vulnerability_data["advisory_uid"]
            for vc_entry in vc_entries
            for vulnerability_data in (vc_entry.get("affected_by_vulnerabilities") or [])
        ]
        vulnerability_cache = {
            vulnerability.advisory_uid: vulnerability
            for vulnerability in Vulnerability.objects.scope(dataspace).filter(
                advisory_uid__in=all_advisory_uids
            )
        }

        for vc_entry in vc_entries:
            affected_packages = process_vc_entry(
                vc_entry,
                queryset,
                dataspace,
                update,
                batch_results,
                vulnerability_cache,
                created_advisory_uids,
                log_func,
                verbosity,
            )
            batch_affected_packages.extend(affected_packages)

        product_package_qs = ProductPackage.objects.filter(package__in=batch_affected_packages)
        product_package_qs.update_weighted_risk_score()

        results["created"] += batch_results["created"]
        results["updated"] += batch_results["updated"]

        if log_func and verbosity >= 2:
            batch_elapsed = timer() - batch_start
            db_elapsed = batch_elapsed - api_elapsed
            log_func(
                f"  Batch done: {batch_results['created']} created, "
                f"{batch_results['updated']} updated "
                f"(API: {humanize_time(api_elapsed)}, processing: {humanize_time(db_elapsed)}, "
                f"total: {humanize_time(batch_elapsed)})"
            )

    return results


def batch_add_affected(affected_packages, vulnerabilities):
    """
    Link all ``vulnerabilities`` to all ``affected_packages`` using two queries:
    one SELECT to find existing relationships, one bulk INSERT for the missing ones.

    Replaces N*M individual ``get_or_create`` calls from ``add_affected_by``.
    """
    existing_pairs = set(
        PackageAffectedByVulnerability.objects.filter(
            package__in=affected_packages,
            vulnerability__in=vulnerabilities,
        ).values_list("package_id", "vulnerability_id")
    )
    to_create = [
        PackageAffectedByVulnerability(
            package=package,
            vulnerability=vulnerability,
            dataspace_id=package.dataspace_id,
            from_vulnerablecode=True,
        )
        for package in affected_packages
        for vulnerability in vulnerabilities
        if (package.pk, vulnerability.pk) not in existing_pairs
    ]
    if to_create:
        PackageAffectedByVulnerability.objects.bulk_create(to_create, ignore_conflicts=True)


def process_vc_entry(
    vc_entry,
    queryset,
    dataspace,
    update,
    results,
    vulnerability_cache,
    created_advisory_uids,
    log_func=None,
    verbosity=1,
):
    """
    Process a single VulnerableCode purl entry: find matching packages, create or update
    linked vulnerabilities, and apply the API-provided risk score and non-vulnerable
    version values.

    Returns the packages of the entry as a list, or an empty list when the entry
    vulnerabilities are not provided. The ``results`` dict is updated in-place.
    """
    affected_by_vulnerabilities = vc_entry.get("affected_by_vulnerabilities")
    # The key is missing when VulnerableCode truncates a long list: nothing to reconcile.
    if affected_by_vulnerabilities is None:
        return []

    purl = PackageURL.from_string(vc_entry.get("purl"))
    # Evaluate to a list immediately: packages_qs.update() below clears the QS cache,
    # which would cause a re-SELECT when the caller iterates the return value.
    packages_qs = queryset.filter(
        type=purl.type,
        namespace=purl.namespace or "",
        name=purl.name,
        version=purl.version,
    )
    affected_packages = list(packages_qs)
    if not affected_packages:
        if log_func:
            log_func(f"  Warning: no packages found for {purl}, skipping.")
        return []

    if log_func and verbosity >= 2:
        advisory_count = len(affected_by_vulnerabilities)
        label = "advisory" if advisory_count == 1 else "advisories"
        log_func(f"  {purl}: {advisory_count} {label}")

    vulnerabilities = []
    for vulnerability_data in affected_by_vulnerabilities:
        advisory_uid = vulnerability_data["advisory_uid"]
        vulnerability = create_or_update_vulnerability(
            vulnerability_data,
            dataspace,
            update,
            results,
            created_advisory_uids,
            vulnerability=vulnerability_cache.get(advisory_uid),
        )
        vulnerability_cache[advisory_uid] = vulnerability
        vulnerabilities.append(vulnerability)

    # Link packages to vulnerabilities: 1 SELECT + 1 bulk INSERT instead of N*M get_or_create.
    batch_add_affected(affected_packages, vulnerabilities)

    advisory_uids = [vulnerability.advisory_uid for vulnerability in vulnerabilities]
    remove_withdrawn_vulnerabilities(packages=affected_packages, advisory_uids=advisory_uids)

    # Update those fields without triggering Package.save() (which carries
    # handle_assigned_licenses).
    package_field_names = (
        "risk_score",
        "next_non_vulnerable_version",
        "latest_non_vulnerable_version",
    )
    package_update_fields = {}
    for field_name in package_field_names:
        if field_value := vc_entry.get(field_name):
            package_update_fields[field_name] = field_value
    # A null recommendation clears a withdrawn one, which may point to an affected version.
    for field_name in ("next_non_vulnerable_version", "latest_non_vulnerable_version"):
        if field_name in vc_entry and not vc_entry[field_name]:
            package_update_fields[field_name] = ""
    if package_update_fields:
        packages_qs.update(**package_update_fields)

    return affected_packages


def create_or_update_vulnerability(
    vulnerability_data, dataspace, update, results, created_advisory_uids, vulnerability=None
):
    """Create or update a Vulnerability from ``vulnerability_data``."""
    advisory_uid = vulnerability_data["advisory_uid"]
    if not vulnerability:
        vulnerability = Vulnerability.create_from_data(
            dataspace=dataspace,
            data=vulnerability_data,
        )
        results["created"] += 1
        created_advisory_uids.add(advisory_uid)
    elif update and advisory_uid not in created_advisory_uids:
        updated_fields = vulnerability.update_from_data(
            user=None,
            data=vulnerability_data,
            override=True,
        )
        if updated_fields:
            results["updated"] += 1

    return vulnerability


def notify_vulnerability_data_update(dataspace):
    """
    Trigger the notifications related to fetching vulnerability data from
    VulnerableCode.
    """
    vulnerability_qs = Vulnerability.objects.scope(dataspace).added_or_updated_today()
    package_qs = (
        Package.objects.scope(dataspace)
        .filter(affected_by_vulnerabilities__in=vulnerability_qs)
        .distinct()
    )

    vulnerability_count = vulnerability_qs.count()
    if not vulnerability_count:
        return

    package_count = package_qs.count()
    subject = "[DejaCode] New vulnerabilities detected!"

    # 1. Webhooks (simple message)
    message = f"{vulnerability_count} vulnerabilities affecting {package_count} packages"
    fire_webhooks(
        "vulnerability.data_update",
        instance=None,
        dataspace=dataspace,
        payload_override={"text": f"{subject}\n{message}"},
    )

    # 2. Internal notifications, the link to the vulnerability list is added on display
    users_to_notify = DejacodeUser.objects.get_vulnerability_notifications_users(dataspace)
    for user in users_to_notify:
        user.send_internal_notification(
            verb="New vulnerabilities detected",
            description=message,
            action_object_content_type=ContentType.objects.get_for_model(Vulnerability),
        )
