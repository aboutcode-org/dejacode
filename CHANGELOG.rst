Release notes
=============

### Version 6.3.0

* feat(users): add a cleanupusers command and separate the disable and delete admin actions by @tdruez in https://github.com/aboutcode-org/dejacode/pull/662
* fix(security): prevent formula injection in the XLSX and CSV exports by @tdruez in https://github.com/aboutcode-org/dejacode/pull/664
* fix(security): reject the private addresses embedded in NAT64 addresses by @tdruez in https://github.com/aboutcode-org/dejacode/pull/667
* chore: replace the odfdo and lxml dependencies with a minimal ODS writer by @tdruez in https://github.com/aboutcode-org/dejacode/pull/663

### Version 6.2.1

* fix: UnboundLocalError in unsuccessful scan notifications by @rohanbuildai in https://github.com/aboutcode-org/dejacode/pull/635
* fix(cpe): reject invalid zip archives in the collectcpes command by @tdruez in https://github.com/aboutcode-org/dejacode/pull/643
* fix(download): enforce the package size limit while streaming the content by @tdruez in https://github.com/aboutcode-org/dejacode/pull/644
* fix: correct VEX analysis scope, vulnerability refresh, policy webhooks and purl inference by @tdruez in https://github.com/aboutcode-org/dejacode/pull/650
* fix(openvex): use valid IRIs for the document and vulnerability @id by @tdruez in https://github.com/aboutcode-org/dejacode/pull/652
* fix(purl): strip the subpath from plain PURLs without qualifiers by @tdruez in https://github.com/aboutcode-org/dejacode/pull/653
* fix(download): never read the body of redirect responses and availability checks by @tdruez in https://github.com/aboutcode-org/dejacode/pull/645
* fix(download): bound the package collection time per request and the number of URLs by @tdruez in https://github.com/aboutcode-org/dejacode/pull/656
* fix(security): block requests to private addresses and ignore external primary keys by @tdruez in https://github.com/aboutcode-org/dejacode/pull/657
* docs: align the issue templates with the contribution guidelines by @tdruez in https://github.com/aboutcode-org/dejacode/pull/640
* chore(deps): generate the VEX models as TypedDict and remove pydantic and msgspec by @tdruez in https://github.com/aboutcode-org/dejacode/pull/651
* ci: speed up the test workflows by @tdruez in https://github.com/aboutcode-org/dejacode/pull/655

### Version 6.2.0

* feat(import): add an option to improve packages from PurlDB after a product import by @tdruez in https://github.com/aboutcode-org/dejacode/pull/630
* fix(sbom): export the product dependency graph in CycloneDX by @tdruez in https://github.com/aboutcode-org/dejacode/pull/633
* fix(sbom): export the product dependency graph in SPDX by @tdruez in https://github.com/aboutcode-org/dejacode/pull/637
* fix(import): skip SBOM dependencies resolving to their own package by @tdruez in https://github.com/aboutcode-org/dejacode/pull/631
* fix(import): de-duplicate product-level dependencies on re-import by @tdruez in https://github.com/aboutcode-org/dejacode/pull/636
* fix(ui): use native anchors for in-page links and URL-encode search queries by @tdruez in https://github.com/aboutcode-org/dejacode/pull/629
* fix: check out text files with LF and drop SRI on self-hosted assets by @tdruez in https://github.com/aboutcode-org/dejacode/pull/628

### Version 6.1.1

* fix: clear applied_by_preset on propagated and API-updated analyses by @tdruez in https://github.com/aboutcode-org/dejacode/pull/619
* fix: validate special characters in linear time and limit length to 256 by @tdruez in https://github.com/aboutcode-org/dejacode/pull/623
* docs: document the differences between Components and Packages by @tdruez in https://github.com/aboutcode-org/dejacode/pull/621
* chore: use scancode-action v1.0.0 by @tdruez in https://github.com/aboutcode-org/dejacode/pull/616
* chore: enforce Python style rules with ruff by @tdruez in https://github.com/aboutcode-org/dejacode/pull/617
* chore: upgrade dependencies and remove Cython by @tdruez in https://github.com/aboutcode-org/dejacode/pull/620
* chore: build the image with a builder stage, without build tools and git by @tdruez in https://github.com/aboutcode-org/dejacode/pull/622

### Version 6.1.0

**Upgrade prerequisite:** upgrade to DejaCode 6.0.x and run its migrations before upgrading to this version. The internal notifications app replaces the django-notifications-patched dependency and requires the 6.0.x database schema.

This release removes unused columns from the notifications table: back up the database before upgrading, as a rollback to an earlier version requires a database restore.

**Security:** this release fixes several vulnerabilities.
Upgrading is recommended for all deployments.
See the advisories for details and the actions to take after upgrading: https://github.com/aboutcode-org/dejacode/security/advisories

**After upgrading:**

* Revoke the API keys of the users with two-factor authentication enabled.
* Forgejo and Jira integrations: check the new **Forgejo URL** and **Jira URL** fields of each Dataspace configuration, required when a token is set.

### Version 6.0.1

* fix: relink cloned codebase resources to the cloned inventory #601 by @tdruez in https://github.com/aboutcode-org/dejacode/pull/602
* chore: upgrade certifi, uv, dependencies and service images by @tdruez in https://github.com/aboutcode-org/dejacode/pull/604

### Version 6.0.0

* feat: Add support to search within multiple organisational units in ldap by @nicoklaus in https://github.com/aboutcode-org/dejacode/pull/535
* feat: add ability to clone a Product by @tdruez in https://github.com/aboutcode-org/dejacode/pull/580
* feat: [fedcode-next] Indicate curated advisory and link to curate on VCIO #562 by @tdruez in https://github.com/aboutcode-org/dejacode/pull/581
* feat: link to the latest non-vulnerable package from vulnerability tab by @tdruez in https://github.com/aboutcode-org/dejacode/pull/582
* feat: add a Product REST API action to track the scan status of all packages by @tdruez in https://github.com/aboutcode-org/dejacode/pull/594
* feat: capture the VulnerableCode advisory datasource_id #588 by @tdruez in https://github.com/aboutcode-org/dejacode/pull/596
* feat: add CycloneDX 1.7 export support and make it the default version by @tdruez in https://github.com/aboutcode-org/dejacode/pull/598
* fix: code refinements regarding security and quality by @tdruez in https://github.com/aboutcode-org/dejacode/pull/583
* fix: server-side cross-site scripting issue by @tdruez in https://github.com/aboutcode-org/dejacode/pull/586
* fix: delete only the dataspace licensing cache entry on License save by @tdruez in https://github.com/aboutcode-org/dejacode/pull/587
* fix: require POST and CSRF protection for all state-changing views by @tdruez in https://github.com/aboutcode-org/dejacode/pull/589
* fix: redirect to the referer path only, never to a full URL by @tdruez in https://github.com/aboutcode-org/dejacode/pull/591
* fix: match PurlDB entries by PURL in the package PurlDB tab when the … by @tdruez in https://github.com/aboutcode-org/dejacode/pull/592
* fix: prevent privilege escalation by non-superusers in the user admin by @tdruez in https://github.com/aboutcode-org/dejacode/pull/595
* docs: update, consolidate, and clarify the whole documentation by @tdruez in https://github.com/aboutcode-org/dejacode/pull/593
* chore: upgrade Django to 6.1.x by @tdruez in https://github.com/aboutcode-org/dejacode/pull/578
* chore: upgrade dependencies by @tdruez in https://github.com/aboutcode-org/dejacode/pull/579
* chore: remove the natsort and bleach_allowlist dependencies by @tdruez in https://github.com/aboutcode-org/dejacode/pull/585
* chore: remove unused JavaScript libraries by @tdruez in https://github.com/aboutcode-org/dejacode/pull/590
* chore: upgrade dependencies by @tdruez in https://github.com/aboutcode-org/dejacode/pull/599

### Version 5.9.0

* feat: VCIO v3 advisories migration by @tdruez in https://github.com/aboutcode-org/dejacode/pull/534
* feat: retry on 429 with Retry-After support in VulnerableCode session by @tdruez in https://github.com/aboutcode-org/dejacode/pull/550
* feat: add API action to manage object level permission on Products by @tdruez in https://github.com/aboutcode-org/dejacode/pull/395
* feat: [five-c] AboutCode app for alerts and notifications by @tdruez in https://github.com/aboutcode-org/dejacode/pull/551
* feat: [five-c] Create rules-based engine #409 by @tdruez in https://github.com/aboutcode-org/dejacode/pull/552
* feat: [five-c] Create extended policy rules set #411 by @tdruez in https://github.com/aboutcode-org/dejacode/pull/556
* docs: [five-c] add usage and configuration documentation  #416 by @tdruez in https://github.com/aboutcode-org/dejacode/pull/557
* docs: [five-c] add tutorial and how-to documentation #418 by @tdruez in https://github.com/aboutcode-org/dejacode/pull/558
* [cravex2-reachability] Implement rule tools triaging vulnerabilities by @tdruez in https://github.com/aboutcode-org/dejacode/pull/560
* [cravex2-reachability] Integrate triage rules in CRAVEX API #365 by @tdruez in https://github.com/aboutcode-org/dejacode/pull/564
* [cravex2-reachability] Add documentation for triage rules by @tdruez in https://github.com/aboutcode-org/dejacode/pull/565
* [cravex2-reachability] Enhance the vulnerability-ranking system for trees by @tdruez in https://github.com/aboutcode-org/dejacode/pull/566
* [cravex2-reachability] Consume extended reachability from symbols analysis by @tdruez in https://github.com/aboutcode-org/dejacode/pull/568
* [cravex2-reachability] Process extended reachability by @tdruez in https://github.com/aboutcode-org/dejacode/pull/569
* fix: run "Improve from PurlDB" asynchronously by @tdruez in https://github.com/aboutcode-org/dejacode/pull/570
* feat: add fixed_by_packages data from VCIO API v3 by @tdruez in https://github.com/aboutcode-org/dejacode/pull/571
* fix: revert RQ to working version by @tdruez in https://github.com/aboutcode-org/dejacode/pull/573
* fix: add User-Agent value for data collection HTTP requests by @tdruez in https://github.com/aboutcode-org/dejacode/pull/574

### Version 5.8.1

* fix: improve performances and logging for SCIO importer (#546)
* feat: modernize Docker Compose setup and simplify installation docs (#544)

### Version 5.8.0

* feat: [five-c] Compliance dashboard export/report by @tdruez in https://github.com/aboutcode-org/dejacode/pull/522
* feat: [five-c] Compliance extended report set by @tdruez in https://github.com/aboutcode-org/dejacode/pull/523
* feat: [five-c] User experience (UX) enhancements by @tdruez in https://github.com/aboutcode-org/dejacode/pull/524
* feat: [five-c] Compliance dashboards improved by @tdruez in https://github.com/aboutcode-org/dejacode/pull/532
* feat: [five-c] Compliance dashboards extended by @tdruez in https://github.com/aboutcode-org/dejacode/pull/537
* fix: REQUESTS_TIMEOUT by converting to int by @rogu-beta in https://github.com/aboutcode-org/dejacode/pull/526
* feat: replace pip install by uv and lock file by @tdruez in https://github.com/aboutcode-org/dejacode/pull/529
* chore: upgrade multiple dependencies by @tdruez in https://github.com/aboutcode-org/dejacode/pull/530
* chore: upgrade django-registration to latest version by @tdruez in https://github.com/aboutcode-org/dejacode/pull/531
* chore: upgrade dependencies by @tdruez in https://github.com/aboutcode-org/dejacode/pull/538
* chore: remove the dependency on gitpython by @tdruez in https://github.com/aboutcode-org/dejacode/pull/539
* feat: add create_dependencies option to all import forms by @tdruez in https://github.com/aboutcode-org/dejacode/pull/540
* chore: update seed data and add instructions by @tdruez in https://github.com/aboutcode-org/dejacode/pull/541
* feat: add a set_key method on AbstractAPIToken by @tdruez in https://github.com/aboutcode-org/dejacode/pull/521

### Version 5.7.1

- feat: Product compliance tab
  https://github.com/aboutcode-org/dejacode/issues/507

- feat: Compliance control center dashboard
  https://github.com/aboutcode-org/dejacode/issues/513

- feat: refine package search to display the most recent versions first
  https://github.com/aboutcode-org/dejacode/issues/504

- fix: increase the max_length to 255 for api key fields
  https://github.com/aboutcode-org/dejacode/issues/518

- fix: product is_vulnerable filter on list view
  https://github.com/aboutcode-org/dejacode/issues/516

### Version 5.7.0

- Upgrade Python version to 3.14
  https://github.com/aboutcode-org/dejacode/pull/465

- Update Django to version 6.x
  https://github.com/aboutcode-org/dejacode/pull/466

- Fix parsing of str into timezone aware dates in reporting
  https://github.com/aboutcode-org/dejacode/pull/461

- Set usage policy from license profile
  https://github.com/aboutcode-org/dejacode/pull/463

- Add support for OpenDocument format in report export
  https://github.com/aboutcode-org/dejacode/pull/478

- Form validation on permission protected fields
  https://github.com/aboutcode-org/dejacode/pull/479

- Fix  stream scan results data instead of silencing timeouts
  https://github.com/aboutcode-org/dejacode/pull/481

- Fix upgrade RQ to fix a worker failure
  https://github.com/aboutcode-org/dejacode/pull/483

- Replace plain-text DRF token with PBKDF2-hashed API token
  https://github.com/aboutcode-org/dejacode/pull/484

- Fix rendering of the burger menu as offcanvas
  https://github.com/aboutcode-org/dejacode/pull/486

- Add ability to revoke an API key from profile view
  https://github.com/aboutcode-org/dejacode/pull/491

- Rework the pagination with per-model setting
  https://github.com/aboutcode-org/dejacode/pull/494

- Add generic views for API key management in `aboutcode.api_auth` module
  https://github.com/aboutcode-org/dejacode/pull/500

### Version 5.6.0

- feat: import vulnerability data from ScanCode.io
  https://github.com/aboutcode-org/dejacode/issues/448

- feat: ability to assign and manage vulnerabilities on products
  https://github.com/aboutcode-org/dejacode/issues/439

- feat: add package_content PurlDB field on Package model
  https://github.com/aboutcode-org/dejacode/issues/434

- Fix exclude qualifiers and subpath for PURL comparison in get_purldb_entries
  https://github.com/aboutcode-org/dejacode/issues/453

- Fix update the readthedocs.yml config to fix the build
  https://github.com/aboutcode-org/dejacode/issues/447

- chore: upgrade Django and related libraries to latest version
  https://github.com/aboutcode-org/dejacode/issues/451

- chore: upgrade altcha and django_altcha to latest versions
  https://github.com/aboutcode-org/dejacode/issues/450

### Version 5.5.0

- Add UI to refresh a package scan.
  https://github.com/aboutcode-org/dejacode/issues/423

- Update ProductPackage "unknown" license during "Scan all Packages".
  Only "unknown" licenses are updated.
  Products with a is_locked configuration status are excluded.
  Inactive is_active=False products are excluded.
  https://github.com/aboutcode-org/dejacode/issues/388

- Allow Product "Scan all packages" for users with the "change_product" permission
  on the Product instance.
  Prior to this change only "superusers" could see and use this feature.
  https://github.com/aboutcode-org/dejacode/issues/385

- Add Dataspace FK validation on Dataspace and DejacodeUser models.
  Assigning an object from another Dataspace will raise an error at the ``save()``
  level.
  Do not include the ``homepage_layout`` field on Dataspace "addition" form since the
  Dataspace does not exist yet.
  Display the ``homepage_layout`` field as read-only on the Dataspace and User change
  forms when the currently logged user is not looking at his own Dataspace.
  https://github.com/aboutcode-org/dejacode/issues/428

- Prioritize hashes and download URL for PurlDB mapping.
  https://github.com/aboutcode-org/dejacode/issues/430

- Fix a bug with the scan_status_fields on empty runs.
  https://github.com/aboutcode-org/dejacode/issues/433

- Add option to infer_download_urls on product importers.
  https://github.com/aboutcode-org/dejacode/issues/444

- Add support for PyPI purls in purl resolution.
  https://github.com/aboutcode-org/dejacode/pull/443

- Export OpenVEX VEX document.
  https://github.com/aboutcode-org/dejacode/issues/442

- Migrate from rq-scheduler to new built-in CronScheduler.
  https://github.com/aboutcode-org/dejacode/issues/435

- Update weighted_risk_score on updating the relationship.
  https://github.com/aboutcode-org/dejacode/issues/436

### Version 5.4.2

- Migrate the LDAP testing from using mockldap to slapdtest.
  The mockldap and funcparserlib dependencies has been removed.
  https://github.com/aboutcode-org/dejacode/issues/394

### Version 5.4.1

- Upgrade Django to latest security release 5.2.7
  Also upgrade dependencies to latest releases.
  https://github.com/aboutcode-org/dejacode/pull/389

### Version 5.4.0

- Upgrade Python version to 3.13 and Django to 5.2.x
  https://github.com/aboutcode-org/dejacode/pull/315
  https://github.com/aboutcode-org/dejacode/pull/312

- Replace the setup.py/setup.cfg by pyproject.toml file.
  https://github.com/aboutcode-org/dejacode/pull/329

- Replace the hardcoded ``/var/www/html`` by a ``webroot`` named volume in
  ``docker-compose.yml``.
  In the Docker compose ``nginx`` service, the hardcoded ``/var/www/html`` was declared
  as a volume which would cause issues when the ``/var/`` was not available on the
  local machine.
  The Docker volume directory ``/var/lib/docker/volumes/dejacode_webroot/_data`` can
  now be used in place of ``/var/www/html`` as the ``certbot --webroot-path`` for
  HTTP certificates management.
  https://github.com/aboutcode-org/dejacode/issues/157
  https://github.com/aboutcode-org/dejacode/pull/322

- Add REST API "actions" in package endpoint to track the scan status and fetch results:
  * `/packages/{uuid}/scan_info/` Scan information including the current status.
  * `/packages/{uuid}/scan_results/` Scan results.
  * `/packages/{uuid}/scan_summary/` Scan summary.
  * `/packages/{uuid}/scan_data_download_zip/` Download all scan data: results and
  summary, as a zip file.
  https://github.com/aboutcode-org/dejacode/issues/272

- Add new `is_locked` "Locked inventory" field to the ProductStatus model.
  When a Product is locked through his status, its inventory cannot be modified.
  https://github.com/aboutcode-org/dejacode/issues/189

- Add support for the following fields in ScanCode.io scan results to package:
  download_url, repository_download_url, repository_homepage_url, bug_tracking_url,
  code_view_url, vcs_url, api_data_url, size, md5, sha1, sha256, sha512.
  https://github.com/aboutcode-org/dejacode/issues/255

- Add a Product REST API "action" endpoint to track product imports and their status:
  * `/products/{uuid}/imports/`
  https://github.com/aboutcode-org/dejacode/issues/273

- Add GitHub workflow Request integration.
  Documentation: https://dejacode.readthedocs.io/en/latest/integrations-github.html
  https://github.com/aboutcode-org/dejacode/issues/349

- Add GitLab workflow Request integration.
  Documentation: https://dejacode.readthedocs.io/en/latest/integrations-gitlab.html
  https://github.com/aboutcode-org/dejacode/issues/346

- Add Jira workflow Request integration.
  Documentation: https://dejacode.readthedocs.io/en/latest/integrations-jira.html
  https://github.com/aboutcode-org/dejacode/issues/350

- Add Forgejo workflow Request integration.
  Documentation: https://dejacode.readthedocs.io/en/latest/integrations-forgejo.html
  https://github.com/aboutcode-org/dejacode/issues/347

- Add SourceHut workflow Request integration.
  Documentation: https://dejacode.readthedocs.io/en/latest/integrations-sourcehut.html
  https://github.com/aboutcode-org/dejacode/issues/348

### Version 5.3.0

- Rename ProductDependency is_resolved to is_pinned.
  https://github.com/aboutcode-org/dejacode/issues/189

- Add new fields on the Vulnerability model: `exploitability`, `weighted_severity`,
  `risk_score`. The field are displayed in all relevant part of the UI where
  vulnerability data is available.
  https://github.com/aboutcode-org/dejacode/issues/98

- Introduce a new VulnerabilityAnalysis model based on CycloneDX spec:
  https://cyclonedx.org/docs/1.6/json/#vulnerabilities_items_analysis
  A VulnerabilityAnalysis is always assigned to a Vulnerability object and a
  ProductPackage relation.
  The values for a VulnerabilityAnalysis are display in the Product "Vulnerabilities"
  tab.
  A "Edit" button can be used to open a form in a model to provided analysis data.
  Those new VEX related columns can be sorted and filtered.
  The VulnerabilityAnalysis data is exported in the VEX (only) and SBOM+VEX (combined)
  outputs.
  https://github.com/aboutcode-org/dejacode/issues/98

- Add the ability to propagate vulnerability analysis data to other affected products.
  A new "Propagate analysis to:" section in now displayed the "Vulnerability analysis"
  modal. The list of products containing the same package as the one currently being
  analysed are listed and can be selected for "analysis propagation".
  https://github.com/aboutcode-org/dejacode/issues/105

- Add vulnerabilities REST API endpoint that mimics the content and features of the
  vulnerabilities list view.
  Add `risk_score` and `affected_by_vulnerabilities` fields in Package endpoint.
  Add `vulnerability_analyses` field in Product and ProductPackage endpoints.
  Add `is_vulnerable` and `affected_by` filters in Product, Package, and ProductPackage
  endpoints.
  Add `risk_score` filter in Package endpoint.
  https://github.com/aboutcode-org/dejacode/issues/104

- Add new `is_reachable` field on the VulnerabilityAnalysis model.
  It can be used to declare if a this vulnerability is reachable, not reachable, or
  if this fact is not known in the context of a Product Package.
  Reachability column added in the "Vulnerability" tab.
  Add filter by "Reachability" from the column header.
  The is_reachable value can be set from the "Vulnerability analysis" modal form.
  Add a VulnerabilityAnalysis REST API endpoint.
  https://github.com/aboutcode-org/dejacode/issues/103

- Add `override_unknown` option in `update_from_data` method.
  This is enabled in the context of updating Package data from the PurlDB, a Scan, and
  an import. Fields with "unknown" values will be override with values available in the
  new `data` dict.
  https://github.com/aboutcode-org/dejacode/issues/202

- Add the `vulnerabilities_risk_threshold` field to the Product and
  DataspaceConfiguration models.
  This threshold helps prioritize and control the level of attention to vulnerabilities.
  https://github.com/aboutcode-org/dejacode/issues/97

- Add the `vulnerabilities_risk_threshold` field to the Product and
  DataspaceConfiguration models.
  This threshold helps prioritize and control the level of attention to vulnerabilities.
  https://github.com/aboutcode-org/dejacode/issues/97

- Add the ability to download a CSAF VEX document from the Product details view "Share"
  menu.
  https://github.com/aboutcode-org/dejacode/issues/107

- Add exposure_factor field to the ProductItemPurpose model and a weighted_risk_score
  on the ProductPackage model.
  The weighted_risk_score is computed from the package.risk_score and
  purpose.exposure_factor values.
  https://github.com/aboutcode-org/dejacode/issues/102

- Add the vulnerability icon in Product list view.
  A "Is Vulnerable" filter is also available.
  The count in the Vulnerability tab was improve to include the count of affected
  packages and the count of unique vulnerabilities.
  Note that those count reflect the current risk threshold.
  https://github.com/aboutcode-org/dejacode/issues/102

- Enable the delete_selected action on RequestTemplateAdmin.
  https://github.com/aboutcode-org/dejacode/issues/243

- The data rendering format was simplified for improved readability from
  "Jan. 27, 2025, 07:55:54 a.m. UTC" to "Jan 27, 2025, 7:55 AM UTC".
  The dates are now always rendered using this same format across the app.
  The user timezone is automatically discovered and activated to the whole app using
  the browser JavaScript `timeZone` API
  The user's automatic timezone can be overridden using the new
  ``DejacodeUser.timezone`` database field.
  The timezone value can be defined from the User > "Profile Settings" form.
  This value always takes precedence when defined.
  In case the timezone is not defined by the user, or cannot be detected from the
  browser, the date rendering always fallback to UTC.
  Note: all the "humanized dates" such as "Modified 23 hours ago" have the whole
  date syntax available in their `title` option, available on hovering the text with
  the cursor for a couple seconds.
  https://github.com/aboutcode-org/dejacode/issues/243

- Set the "usage_policy" in update_fields list in SetPolicyFromLicenseMixin.
  The associated package/license policy was properly set on the model in
  SetPolicyFromLicenseMixin but the usage_policy entry was missing from the
  update_fields. As a result the usage_policy value was not included in the UPDATE.
  https://github.com/aboutcode-org/dejacode/issues/200

- Improve the Owner assignment process on a Product/Component form.
  Owner not found in the Dataspace are now automatically created.
  https://github.com/aboutcode-org/dejacode/issues/239

- Updated the label of the following Product actions.
  The labels were updated everywhere in the UI (page title, documentation,
  import log, etc...) for consistency:
  - Import data from Scan -> Import ScanCode scan results
  - Load Packages from SBOMs -> Import SBOM
  - Import Packages from manifests -> Import Package manifests
  - Pull ScanCode.io Project data -> Import ScanCode.io project
  Improve the rendering and layout of the Import related forms for consistency,
  simplicity, and readability.
  https://github.com/aboutcode-org/dejacode/issues/241

- Refine the way the PURL fragments are handled in searches.
  https://github.com/aboutcode-org/dejacode/issues/286

- Fix an issue with ``urlize_target_blank`` when the URL contains curly braces.

- Add the ability to download Product "Imports" input file.
  https://github.com/aboutcode-org/dejacode/issues/156

- Fix a logic issue in the ``ImportPackageFromScanCodeIO.import_package`` that occurs when
  multiple packages with the same PURL, but different download_url or filename,
  are present in the Dataspace.
  https://github.com/aboutcode-org/dejacode/issues/295

- Fix a logic issue in the ``ImportPackageFromScanCodeIO.import_dependencies`` to
  prevent the creation of duplicated "resolved" dependencies.
  https://github.com/aboutcode-org/dejacode/issues/297

- Display the filename/download_url in the Inventory tab.
  https://github.com/aboutcode-org/dejacode/issues/303

- Improve exception support in improve_packages_from_purldb task.
  In case of an exception, the error is properly logged on the Import instance.
  https://github.com/aboutcode-org/dejacode/issues/303

- Refine the ``update_from_purldb`` function to avoid any IntegrityError.
  Also, when multiple entries are returned from the PurlDB, only the common values are
  merged and kept for the data update.
  https://github.com/aboutcode-org/dejacode/issues/303

- Add a new "Package Set" tab to the Package details view.
  This tab displays related packages grouped by their normalized ("plain") Package URL.
  https://github.com/aboutcode-org/dejacode/issues/276

- Refine get_purldb_entries to compare on plain PackageURL.
  Including the qualifiers and subpaths in the comparison was too restrictive.
  https://github.com/aboutcode-org/dejacode/issues/307

### Version 5.2.1

- Fix the models documentation navigation.
  https://github.com/aboutcode-org/dejacode/issues/182

- Fix the validity of SPDX outputs.
  https://github.com/aboutcode-org/dejacode/issues/180

- Add ability to start and delete package scans from the Product inventory tab.
  https://github.com/aboutcode-org/dejacode/pull/281

### Version 5.2.0

- Add visual indicator in hierarchy views, when an object on the far left or far right
  also belong or have a hierarchy (relationship tree).
  https://github.com/aboutcode-org/dejacode/issues/70

- Add search and pagination on the Product Inventory tab.
  https://github.com/aboutcode-org/dejacode/issues/3
  https://github.com/aboutcode-org/dejacode/issues/112

- Fix an issue displaying the "Delete" button in the "Edit Product Relationship"
  modal form.
  https://github.com/aboutcode-org/dejacode/issues/128

- Add support for PURL(s) in the "Add Package" modal.
  If the PURL type is supported by the packageurl_python library, a download URL
  will be generated for creating the package and submitting a scan.
  https://github.com/aboutcode-org/dejacode/issues/131

- Leverage PurlDB during the "Add Package" process.
  DejaCode will look up the PurlDB to retrieve and fetch all available data to
  create the package.
  https://github.com/aboutcode-org/dejacode/issues/131

- Populate the Package notice_text using "*NOTICE*" file content from Scan "key files".
  https://github.com/aboutcode-org/dejacode/issues/136

- Added 2 new license related fields on the Component and Package models:
  * declared_license_expression
  * other_license_expression
  https://github.com/aboutcode-org/dejacode/issues/63

- Added 2 properties on the Component and Package models:
  * declared_license_expression_spdx (computed from declared_license_expression)
  * other_license_expression_spdx (computed from other_license_expression)
  https://github.com/aboutcode-org/dejacode/issues/63

- Removed 2 fields: Package.declared_license and Component.concluded_license
  https://github.com/aboutcode-org/dejacode/issues/63

- The new license fields are automatically populated from the Package scan
  "Update packages automatically from scan".
  The new license fields are pre-filled in the Package form when using the
  "Add Package" from a PurlDB entry.
  The new license fields are pre-filled in the Component form when using the
  "Add Component from Package data".
  The license expression values provided in the form for the new field is now
  properly checked and return a validation error when incorrect.
  https://github.com/aboutcode-org/dejacode/issues/63

- Use the declared_license_expression_spdx value in SPDX outputs.
  https://github.com/aboutcode-org/dejacode/issues/63

- Add new ProductDependency model to support relating Packages in the context of a
  Product.
  https://github.com/aboutcode-org/dejacode/issues/138

- Add a task scheduler service to the Docker Compose stack.
  This service runs a dedicated ``setupcron`` management command to create the
  application's scheduled cron jobs.
  The scheduler is configured to run the daily vulnerabilities update task.
  https://github.com/aboutcode-org/dejacode/issues/94

- Add a new Vulnerability model and all the code logic to fetch and create
  Vulnerability records and assign those to Package/Component through ManyToMany
  relationships.
  A fetchvulnerabilities management command is available to fetch all the relevant
  data from VulnerableCode for a given Dataspace.
  The latest vulnerability data refresh date is displayed in the Admin dashboard in a
  new "Data updates" section in the bottom right corner.
  It is also available in the "Integration Status" page.
  The Package/Component views that display vulnerability information (icon or tab)
  are now using the data from the Vulnerability model in place of calling the
  VulnerableCode API on each request. This results into much better performances as
  we do not depend on the VulnerableCode service to render the DejaCode view anymore.
  Also, this will make Vulnerability data available in the Reporting system.
  The vulnerability icon is displayed next to the Package/Component identifier in the
  Product views: "Inventory", "Hierarchy", "Dependencies" tabs.
  The vulnerability data is available in Reporting either through the is_vulnerable
  property on Package/Component column template or going through the full
  affected_by_vulnerabilities m2m field.
  This is available in both Query and ColumnTemplate.
  The vulnerabilities are fetched each time a Package is created/modified
  (note that a purl is required on the package for the lookup).
  Also, all the Packages of a Product are updated with latest vulnerabilities from
  the VulnerableCode service following importing data in Product using:
  - Import data from Scan
  - Load Packages from SBOMs
  - Import Packages from manifests
  - Pull ScanCode.io Project data
  https://github.com/aboutcode-org/dejacode/issues/94

- Add a new Vulnerabilities list available from the "Tools" menu when
  ``enable_vulnerablecodedb_access`` is enabled on a Dataspace.
  This implementation focuses on ranking/sorting: Vulnerabilities can be sorted and
  filtered by severity score.
  It's also possible to sort by the count of affected packages to help prioritize.
  https://github.com/aboutcode-org/dejacode/issues/94

- Display warning when a "download_url" could not be determined from a PURL in
  "Add Package".
  https://github.com/aboutcode-org/dejacode/issues/163

- Add a Vulnerabilities tab in the Product details view.
  https://github.com/aboutcode-org/dejacode/issues/95

- Add a "Improve Packages from PurlDB" action in the Product details view.
  https://github.com/aboutcode-org/dejacode/issues/45

- Add the ability to download the CycloneDX VEX-only and SBOM+VEX combined outputs.
  https://github.com/aboutcode-org/dejacode/issues/108

### Version 5.1.0

- Upgrade Python version to 3.12 and Django to 5.0.x
  https://github.com/aboutcode-org/dejacode/issues/50

- Replace Celery by RQ for async job queue and worker.
  https://github.com/aboutcode-org/dejacode/issues/6

- Add support for CycloneDX spec version "1.6".
  In the UI and API, older spe version such as "1.4" and "1.5" are also available as
  download.
  https://github.com/aboutcode-org/dejacode/pull/79

- Lookup in PurlDB by purl in Add Package form.
  When a Package URL is available in the context of the "Add Package" form,
  for example when using a link from the Vulnerabilities tab,
  data is fetched from the PurlDB to initialize the form.
  https://github.com/aboutcode-org/dejacode/issues/47

- If you select two versions of the same Product in the Product list, or two different
  Products, and click the Compare button, you can now download the results of the
  comparison to a .xlsx file, making it easy to share the information with your
  colleagues.
  https://github.com/aboutcode-org/dejacode/issues/7

- Add dark theme support in UI.
  https://github.com/aboutcode-org/dejacode/issues/25

- Add "Load Packages from SBOMs", "Import scan results", and
  "Pull ScanCode.io project data" feature as Product action in the REST API.
  https://github.com/aboutcode-org/dejacode/issues/59

- Add REST API endpoints to download SBOMs as CycloneDX and SPDX.
  https://github.com/aboutcode-org/dejacode/issues/60

- Refactor the "Import manifest" feature as "Load SBOMs".
  https://github.com/aboutcode-org/dejacode/issues/61

- Add support to import packages from manifest.
  https://github.com/aboutcode-org/dejacode/issues/65

- Add a vulnerability link to the VulnerableCode app in the Vulnerability tab.
  https://github.com/aboutcode-org/dejacode/issues/4

- Add a DEJACODE_SUPPORT_EMAIL setting for support email address customization.
  https://github.com/aboutcode-org/dejacode/issues/76

- Show the individual PURL fields in the Package details view.
  https://github.com/aboutcode-org/dejacode/issues/83

- Fix the logout link of the admin app.
  https://github.com/aboutcode-org/dejacode/issues/89

- Display full commit in the version displayed in the UI
  https://github.com/aboutcode-org/dejacode/issues/88

- Refine the Product comparison logic for Packages.
  The type and namespace fields are now used along the name field to match similar
  Packages (excluding the version).
  https://github.com/aboutcode-org/dejacode/issues/113

- Refactor the implementation of Keywords on forms to allow more flexibilty.
  Existing Keywords are suggested for consistency but any values is now allowed.
  https://github.com/aboutcode-org/dejacode/issues/48

- Display Product inventory count on the Product list view.
  https://github.com/aboutcode-org/dejacode/issues/81

- Always display the full Package URL in the UI view including the "pkg:" prefix.
  https://github.com/aboutcode-org/dejacode/issues/115

- Add a new AboutCode tab in Package details view.
  https://github.com/aboutcode-org/dejacode/issues/42

- Enhance Package Import to support modifications.
  https://github.com/aboutcode-org/dejacode/issues/84

- Add an option on the "Add to Product" form to to replace any existing relationships
  with a different version of the same object by the selected object.
  https://github.com/aboutcode-org/dejacode/issues/12

### Version 5.0.1

- Improve the stability of the "Check for new Package versions" feature.
  https://github.com/aboutcode-org/dejacode/issues/17

- Improve the support for SourgeForge download URLs.
  https://github.com/aboutcode-org/dejacode/issues/26

### Version 5.0.0

Initial release.
