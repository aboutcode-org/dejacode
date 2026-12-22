#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import hashlib
import logging
import time
from contextlib import suppress
from functools import partial
from pathlib import Path
from urllib.parse import unquote
from urllib.parse import urlparse

from django.template.defaultfilters import filesizeformat
from django.utils.http import parse_header_parameters

import requests
import urllib3
from packageurl import PackageURL
from packageurl.contrib import purl2url
from packageurl.contrib import url2purl

from dejacode_toolkit.public_address import get_public_address_session

logger = logging.getLogger("dejacode_toolkit")

CONTENT_MAX_LENGTH = 536870912  # 512 MB
CONTENT_CHUNK_SIZE = 1048576  # 1 MB
CONTENT_MAX_DURATION = 60  # seconds
COLLECT_MAX_URLS = 50
DEFAULT_TIMEOUT = 5

# Some sites (e.g. crates.io) reject requests without an identifying User-Agent.
USER_AGENT = "DejaCode (https://github.com/aboutcode-org/dejacode)"

# The url2purl regular expressions backtrack excessively on long URLs, URLs with
# many path segments, and URLs with control characters once percent-decoded.
PURL_INFERENCE_MAX_URL_LENGTH = 512
PURL_INFERENCE_MAX_SLASH_COUNT = 16


class DataCollectionException(Exception):
    pass


def close_redirect_response(response, **kwargs):
    """Close a redirect response, as requests reads its whole content before following it."""
    if response.is_redirect:
        response.close()


def get_collection_deadline():
    """Return the time after which downloads are stopped, to share across several URLs."""
    return time.monotonic() + CONTENT_MAX_DURATION


def check_deadline(deadline, url):
    if deadline is not None and time.monotonic() > deadline:
        raise DataCollectionException(
            f"Download time limit reached (Max: {CONTENT_MAX_DURATION} seconds): {url}"
        )


def check_redirect_deadline(response, deadline, url, **kwargs):
    """Stop following redirects once the deadline has passed."""
    if response.is_redirect:
        check_deadline(deadline, url)


def read_content(response, deadline, url):
    """Return the size and checksums of the response content, read in chunks up to the limits."""
    hashers = {
        "md5": hashlib.md5(usedforsecurity=False),
        "sha1": hashlib.sha1(usedforsecurity=False),
        "sha256": hashlib.sha256(),
        "sha512": hashlib.sha512(),
    }
    size = 0

    with response:
        # read1() returns as soon as data arrives, unlike iter_content() which waits for a full
        # chunk: the deadline is checked even when the server sends a few bytes at a time.
        # Decoding is disabled as it can loop on compressed data without returning anything.
        while chunk := response.raw.read1(CONTENT_CHUNK_SIZE, decode_content=False):
            check_deadline(deadline, url)
            size += len(chunk)
            # We cannot rely on the 'content-length' header as it is not always available.
            if size > CONTENT_MAX_LENGTH:
                raise DataCollectionException(
                    f"Downloaded content too large (Max: {filesizeformat(CONTENT_MAX_LENGTH)})."
                )
            for hasher in hashers.values():
                hasher.update(chunk)

    checksums = {name: hasher.hexdigest() for name, hasher in hashers.items()}
    return size, checksums


def collect_package_data(url, deadline=None):
    """Return the data of the content downloaded from `url`, stopped at the `deadline` if any."""
    check_deadline(deadline, url)

    headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}

    try:
        with get_public_address_session() as session:
            response = session.get(
                url,
                headers=headers,
                timeout=DEFAULT_TIMEOUT,
                stream=True,
                hooks={
                    "response": [
                        close_redirect_response,
                        partial(check_redirect_deadline, deadline=deadline, url=url),
                    ]
                },
            )
    except (TimeoutError, requests.ConnectionError, requests.Timeout) as error:
        # The error details, returned to the user, would tell which internal hosts and ports
        # are reachable.
        logger.info(f"Could not download content: {error}")
        raise DataCollectionException(f"Could not download content: {url}")
    except requests.RequestException as error:
        raise DataCollectionException(error)

    if response.status_code != 200:
        raise DataCollectionException(f"Could not download content: {url}")

    content_type = response.headers.get("content-type", "").lower()
    if "html" in content_type:
        raise DataCollectionException("Content not downloadable.")

    # Since we use stream=True, exceptions may occur on reading the content.
    try:
        size, checksums = read_content(response, deadline, url)
    except urllib3.exceptions.HTTPError as e:
        raise DataCollectionException(e)

    content_disposition = response.headers.get("content-disposition", "")
    _, params = parse_header_parameters(content_disposition)

    filename = params.get("filename")
    if not filename:
        # Using ``response.url`` in place of provided ``url`` arg since the former
        # will be more accurate in case of HTTP redirect.
        filename = unquote(Path(urlparse(response.url).path).name)

    package_data = {
        "download_url": url,
        "filename": filename,
        "size": size,
        **checksums,
    }

    return package_data


class PyPIFetcher:
    """
    Handle PyPI Package URL (PURL) resolution and download URL retrieval.

    Adapted from fetchcode
    https://github.com/aboutcode-org/fetchcode/issues/190
    """

    purl_pattern = "pkg:pypi/.*"
    base_url = "https://pypi.org/pypi"

    @staticmethod
    def fetch_json_response(url):
        """Fetch a JSON response from the given URL and return the parsed JSON data."""
        response = requests.get(url, timeout=DEFAULT_TIMEOUT)
        if response.status_code != 200:
            raise Exception(f"Failed to fetch {url}: {response.status_code} {response.reason}")

        try:
            return response.json()
        except ValueError as e:
            raise Exception(f"Failed to parse JSON from {url}: {str(e)}")

    @classmethod
    def get_package_data(cls, purl):
        """Fetch package data from PyPI API."""
        parsed_purl = PackageURL.from_string(purl)

        if parsed_purl.version:
            api_url = f"{cls.base_url}/{parsed_purl.name}/{parsed_purl.version}/json"
        else:
            api_url = f"{cls.base_url}/{parsed_purl.name}/json"

        return cls.fetch_json_response(api_url)

    @classmethod
    def get_urls_info(cls, purl):
        """Collect URL info dicts from PyPI API."""
        data = cls.get_package_data(purl)
        return data.get("urls", [])

    @classmethod
    def get_download_url(cls, purl, preferred_type="sdist"):
        """
        Get a single download URL from PyPI API.
        If no version is specified in the PURL, fetches the latest version.
        """
        urls_info = cls.get_urls_info(purl)

        if not urls_info:
            return

        for url_info in urls_info:
            if url_info.get("packagetype") == preferred_type:
                return url_info["url"]

        return urls_info[0]["url"]

    @classmethod
    def get_all_download_urls(cls, purl):
        """
        Get all download URLs from PyPI API.
        If no version is specified in the PURL, fetches the latest version.
        """
        urls_info = cls.get_urls_info(purl)
        return [url_info["url"] for url_info in urls_info if "url" in url_info]


def infer_download_url(purl):
    """
    Infer the download URL for a package from its Package URL (purl).

    Attempts resolution via ``purl2url`` first. Falls back to package-type-specific
    resolvers (which may make HTTP requests) when ``purl2url`` cannot resolve the URL.
    """
    if isinstance(purl, PackageURL):
        purl_data = purl
        purl_str = str(purl)
    else:
        purl_data = PackageURL.from_string(purl)
        purl_str = purl

    if download_url := purl2url.get_download_url(purl_str):
        return download_url

    # PyPI is not supported by ``purl2url``, it requires an API call to resolve download URLs.
    if purl_data.type == "pypi":
        with suppress(Exception):
            return PyPIFetcher.get_download_url(purl_str, preferred_type="sdist")


def infer_package_url(url):
    """Return the PackageURL inferred from ``url``, when simple enough to parse in bounded time."""
    decoded_url = unquote(url)
    is_safe_for_inference = (
        len(url) <= PURL_INFERENCE_MAX_URL_LENGTH
        and decoded_url.count("/") <= PURL_INFERENCE_MAX_SLASH_COUNT
        and decoded_url.isprintable()
    )
    if is_safe_for_inference:
        return url2purl.get_purl(url)
