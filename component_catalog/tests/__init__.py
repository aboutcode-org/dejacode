#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import requests
from requests.structures import CaseInsensitiveDict

from component_catalog.models import Component
from component_catalog.models import Package
from dejacode_toolkit.download import CONTENT_MAX_DURATION
from dje.tests import make_raw_response
from dje.tests import make_string
from vulnerabilities.tests import make_vulnerability


def make_package(dataspace, package_url=None, is_vulnerable=False, **data):
    """Create a package for test purposes."""
    if not package_url and "filename" not in data:
        data["filename"] = f"package-{make_string(10)}"

    package = Package(dataspace=dataspace, **data)
    if package_url:
        package.set_package_url(package_url)
    package.save()

    if is_vulnerable:
        make_vulnerability(dataspace, affecting=package)

    return package


def make_download_response(content, headers=None, url="http://domain.com/a.zip"):
    """Return a streamed HTTP 200 response serving the given content, for test purposes."""
    headers = headers or {}
    response = requests.Response()
    response.status_code = 200
    response.headers = CaseInsensitiveDict(headers)
    response.url = url
    response.raw = make_raw_response(content, headers=headers)
    return response


def make_slow_download(mock_time):
    """Return a `requests.get` side effect that moves the mocked clock past the deadline."""
    mock_time.monotonic.return_value = 0

    def slow_get(url, **kwargs):
        mock_time.monotonic.return_value = CONTENT_MAX_DURATION + 1
        return make_download_response(b"", url=url)

    return slow_get


def make_component(dataspace, is_vulnerable=False, **data):
    """Create a component for test purposes."""
    if "name" not in data:
        data["name"] = f"component-{make_string(10)}"

    component = Component.objects.create(
        dataspace=dataspace,
        **data,
    )

    if is_vulnerable:
        make_vulnerability(dataspace, affecting=component)

    return component
