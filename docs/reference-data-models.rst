.. _data_model:

Data Models
===========

.. _data_model_product:

Product model
-------------

* **Name** - Your product name. Required field (the only required field).

* **Version** - Your product version. Recommended field.
  For example, ``4.1.3``

* **Owner** - Your owner name. Recommended field.
  If you have defined an Owner for your organization, enter it here.
  You can enter ``Unspecified`` and update it later.

* **License expression** - The license that applies to your product.
  If you have defined a license for your organization products, enter it here.
  You can enter ``commercial-license`` or ``proprietary-license`` and update it later.

* **Copyright** - Your product copyright statement. Recommended field.
  For example, ``Copyright (c) Starship LLC``

* **Notice text** - Your product notice.
  For example, ``Licensed by Starship LLC``

* **Description** - A concise description of your product.

* **Keywords** - Use the autocomplete feature to enter and select keywords.
  For example, ``Framework, Web Service``

* **Primary language** - Use the autocomplete feature to enter and select a
  primary language. For example, ``Python``

* **Homepage URL** - The URL of the home page for your product.
  This must be a valid URL.

* **Contact** - Contact name for your product.

* **Active** - Leave this checked (True) for an Active product.

* **Configuration status** - Keep the ``New`` default value.

* **Release date** - Use the date picker to specify your product release date.

* **Vulnerabilities risk threshold** - A risk value between 0.0 and 10.0 used to
  prioritize and control the level of attention to vulnerabilities.

.. _data_model_component_package:

Components and Packages
-----------------------

A **Package** is a specific software file, such as a source archive, a Python wheel or
a Maven JAR. It is identified by its filename, its download URL, and its Package URL
(purl).

A **Component** is a software project at a given version, for example ``Django 5.2``.
Its name and version are unique in a Dataspace. A Component can contain
Subcomponents.

The main differences are:

* **Scope** - A Package is one concrete file. A Component is a logical unit, usually
  released as several files: it can group the source and binary Packages of the same
  release.

* **Data** - A Package holds file-level data: size, checksums, release date, and the
  values detected by a scan. A Component holds project-level data, reviewed once for
  all its Packages: owner, type, legal review, and acceptable linkages.

* **Scans and vulnerabilities** - ScanCode.io scans a Package from its download URL,
  and VulnerableCode reports the vulnerabilities of a Package from its purl.

* **Product inventory** - Both can be added to a Product inventory. The
  :guilabel:`Add custom Component` action adds a Component known only by its name and
  version, without a matching Component in the catalog.

The :guilabel:`Import SBOM` and :guilabel:`Import Package manifests` actions create
Packages. Create a Component when a project needs to be documented once and reused across its
Packages and Products.

.. _data_model_package:

Package model
-------------

* **Filename** - The exact filename of the package.

* **Download URL** - The download URL for obtaining the package.

* **Package URL Type** - A short code to identify the type of this package.
  For example: gem for a Rubygem, docker for a container, pypi for a Python Wheel or Egg,
  maven for a Maven Jar, deb for a Debian package, etc.

* **Package URL Namespace** - Package name prefix, such as Maven groupid,
  Docker image owner, GitHub user or organization, etc.

* **Package URL Name** - Name of the package.

* **Package URL Version** - Version of the package.

* **Package URL Qualifiers** - Extra qualifying data.

* **Package URL Subpath** - Extra subpath within a package, relative to the package root.

* **License expression** - The license expression that applies to the package.
  You can enter a placeholder such as ``other-permissive`` and update it later.

* **Copyright** - The package copyright statement. Recommended field.
  For example, ``Copyright (c) Starship LLC``

* **Notice text** - The notice provided by the package authors.
  For (a very simple) example, ``Licensed by Starship LLC under Apache 2.0``

* **Holder** - The name(s) of the copyright holder(s) of a package,
  as documented in the code.

* **Author** - The name(s) of the author(s) of a package as documented in the code.

* **Description** - Free form description, preferably as provided by the author(s).

* **Homepage URL** - The homepage URL of the project responsible for the package.
  This must be a valid URL.

* **Primary language** - Use the autocomplete feature to enter and select a
  primary language. For example, ``Python``
