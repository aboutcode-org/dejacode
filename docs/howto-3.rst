.. _how_to_3:

How To 3 - Download SBOMs for Your Products
===========================================

You can obtain both **CycloneDX and SPDX Software Bill of Materials (SBOM)** documents
either through the web user interface (UI) or via the REST API endpoints.

The CycloneDX SBOM includes the dependency graph from the product :guilabel:`Dependencies`
tab: each package lists the packages it depends on, and the product lists its own
dependencies plus the packages no other package of the product depends on.
The SPDX SBOM includes the same graph as ``DEPENDS_ON`` relationships, with the product
as the package the document describes.

Web User Interface
------------------

1. Navigate to the product details view.
2. Click the :guilabel:`Share` dropdown.
3. Download the desired SBOM format from the available options.

REST API Endpoints
------------------

You can programmatically fetch the SBOMs using the following dedicated endpoint URLs of
the REST API:

- CycloneDX: ``/api/v2/products/{uuid}/cyclonedx_sbom/``
- SPDX: ``/api/v2/products/{uuid}/spdx_document/``

Replace ``{uuid}`` with the unique identifier of your product.

You can also provide your preferred CycloneDX spec version using the ``spec_version``
query argument such as: ``/api/v2/products/{uuid}/cyclonedx_sbom/?spec_version=1.7``
