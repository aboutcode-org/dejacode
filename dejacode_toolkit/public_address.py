#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import ipaddress
import socket

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

import requests
import urllib3

# Adapted from ScanCode.io ``scanpipe.pipes.fetch``.

# IPv6 networks with an IPv4 address in the last 32 bits: IPv4-compatible,
# IPv4-translated, and NAT64
IPV4_EMBEDDED_NETWORKS = (
    ipaddress.ip_network("::/96"),
    ipaddress.ip_network("::ffff:0:0:0/96"),
    ipaddress.ip_network("64:ff9b::/96"),
)


def is_unsafe_ip_address(ip_address):
    """
    Return True if ``ip_address`` is not a public unicast address: private,
    loopback, link-local, shared (CGNAT), reserved, or multicast.
    """
    address = ipaddress.ip_address(ip_address)
    # Older Python versions do not classify an IPv4-mapped IPv6 address, such as
    # ``::ffff:127.0.0.1``, from its IPv4 address.
    if ipv4_mapped_address := getattr(address, "ipv4_mapped", None):
        address = ipv4_mapped_address
    elif any(address in network for network in IPV4_EMBEDDED_NETWORKS):
        address = ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)

    # Deprecated private IPv6 addresses, seen as global by ``ipaddress``.
    is_site_local = getattr(address, "is_site_local", False)
    return not address.is_global or address.is_multicast or is_site_local


def parse_allowed_private_host(allowed_entry):
    """
    Return the ``(host, port)`` pair of a ``DEJACODE_ALLOWED_PRIVATE_HOSTS`` entry, the
    port is None for an entry without port.
    Raise ImproperlyConfigured if the entry is not a ``host`` or ``host:port``.
    """
    error_message = (
        f'Invalid DEJACODE_ALLOWED_PRIVATE_HOSTS entry: "{allowed_entry}". '
        f"Use host or host:port entries, without scheme or path."
    )
    # A scheme, path, query, or credentials would be parsed as another host.
    if any(character in allowed_entry for character in "/?#@"):
        raise ImproperlyConfigured(error_message)

    try:
        parsed_entry = urllib3.util.parse_url(f"//{allowed_entry}")
    except urllib3.exceptions.LocationParseError as error:
        raise ImproperlyConfigured(error_message) from error

    if not parsed_entry.host:
        raise ImproperlyConfigured(error_message)

    return parsed_entry.host.strip("[]").lower(), parsed_entry.port


def get_allowed_private_addresses():
    """
    Return the ``(host, port)`` pairs of the ``DEJACODE_ALLOWED_PRIVATE_HOSTS`` setting,
    the port is None for an entry without port.
    """
    return {
        parse_allowed_private_host(allowed_entry)
        for allowed_entry in settings.DEJACODE_ALLOWED_PRIVATE_HOSTS
        if allowed_entry
    }


def is_allowed_private_host(host, port):
    """
    Return True if ``host`` and ``port`` are listed in the
    ``DEJACODE_ALLOWED_PRIVATE_HOSTS`` setting. An entry without port only allows the
    default HTTP and HTTPS ports.
    """
    host = host.strip("[]").lower()
    allowed_addresses = get_allowed_private_addresses()
    if (host, port) in allowed_addresses:
        return True

    is_default_port = port in urllib3.connection.port_by_scheme.values()
    return is_default_port and (host, None) in allowed_addresses


def get_public_ip_addresses(host):
    """
    Return the IP addresses ``host`` resolves to, or an empty list if it does not
    resolve or if any of its addresses is not public.
    """
    # `getaddrinfo` is used instead of `gethostbyname` to also cover IPv6-only
    # records, since a client may connect over either address family.
    try:
        address_infos = socket.getaddrinfo(host.strip("[]"), None)
    except (socket.gaierror, UnicodeError):
        return []

    ip_addresses = list(dict.fromkeys(address_info[4][0] for address_info in address_infos))
    # If any resolved address is unsafe, the host is rejected since the client is
    # free to connect to any of them.
    if any(is_unsafe_ip_address(ip_address) for ip_address in ip_addresses):
        return []

    return ip_addresses


class PublicAddressConnectionMixin:
    """
    Connect only to the public addresses of the host, validated on the same DNS
    resolution as the connection, or to a host of ``DEJACODE_ALLOWED_PRIVATE_HOSTS``.
    Through a proxy, this applies to the proxy address, and the proxy resolves the
    target host.
    """

    def _new_conn(self):
        host = self._dns_host
        if is_allowed_private_host(host, self.port):
            return super()._new_conn()

        ip_addresses = get_public_ip_addresses(host)
        if not ip_addresses:
            raise urllib3.exceptions.NewConnectionError(
                self, f"{host} does not resolve to public addresses only."
            )

        connection_error = None
        for ip_address in ip_addresses:
            # The host name is restored for the TLS SNI, the certificate check, and
            # the Host header.
            self._dns_host = ip_address
            try:
                return super()._new_conn()
            except (
                urllib3.exceptions.NewConnectionError,
                urllib3.exceptions.ConnectTimeoutError,
            ) as error:
                connection_error = error
            finally:
                self._dns_host = host

        raise connection_error


class PublicAddressHTTPConnection(PublicAddressConnectionMixin, urllib3.connection.HTTPConnection):
    pass


class PublicAddressHTTPSConnection(
    PublicAddressConnectionMixin, urllib3.connection.HTTPSConnection
):
    pass


class PublicAddressHTTPConnectionPool(urllib3.connectionpool.HTTPConnectionPool):
    ConnectionCls = PublicAddressHTTPConnection


class PublicAddressHTTPSConnectionPool(urllib3.connectionpool.HTTPSConnectionPool):
    ConnectionCls = PublicAddressHTTPSConnection


PUBLIC_ADDRESS_POOL_CLASSES_BY_SCHEME = {
    "http": PublicAddressHTTPConnectionPool,
    "https": PublicAddressHTTPSConnectionPool,
}


class PublicAddressHTTPAdapter(requests.adapters.HTTPAdapter):
    """Requests adapter connecting only through ``PublicAddressConnectionMixin``."""

    def init_poolmanager(self, *args, **pool_kwargs):
        super().init_poolmanager(*args, **pool_kwargs)
        self.poolmanager.pool_classes_by_scheme = PUBLIC_ADDRESS_POOL_CLASSES_BY_SCHEME

    def proxy_manager_for(self, proxy, **proxy_kwargs):
        proxy_manager = super().proxy_manager_for(proxy, **proxy_kwargs)
        proxy_manager.pool_classes_by_scheme = PUBLIC_ADDRESS_POOL_CLASSES_BY_SCHEME
        return proxy_manager


def get_public_address_session():
    """
    Return a Requests session connecting only to public addresses or to the hosts of
    the ``DEJACODE_ALLOWED_PRIVATE_HOSTS`` setting.
    """
    session = requests.Session()
    public_address_adapter = PublicAddressHTTPAdapter()
    session.mount("http://", public_address_adapter)
    session.mount("https://", public_address_adapter)
    return session
