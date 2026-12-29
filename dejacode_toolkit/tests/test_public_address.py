#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import socket
from unittest import mock

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase
from django.test import override_settings

import requests
import urllib3

from dejacode_toolkit import public_address


def make_addrinfo(*ip_addresses):
    return [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip_address, 0)) for ip_address in ip_addresses
    ]


def make_addrinfo6(*ip_addresses):
    return [
        (socket.AF_INET6, socket.SOCK_STREAM, 6, "", (ip_address, 0, 0, 0))
        for ip_address in ip_addresses
    ]


class PublicAddressTestCase(SimpleTestCase):
    def test_public_address_is_unsafe_ip_address(self):
        unsafe_ip_addresses = [
            "0.0.0.1",
            "10.0.0.1",
            "100.64.0.1",
            "100.100.100.200",
            "127.0.0.1",
            "169.254.169.254",
            "192.168.1.1",
            "224.0.0.1",
            "255.255.255.255",
            "::1",
            "::ffff:127.0.0.1",
            "::ffff:169.254.169.254",
            "::169.254.169.254",
            "::ffff:0:169.254.169.254",
            "64:ff9b::10.0.0.1",
            "64:ff9b::169.254.169.254",
            "fc00::1",
            "fe80::1",
            "fe80::1%eth0",
            "fec0::1",
            "ff02::1",
        ]
        for ip_address in unsafe_ip_addresses:
            self.assertTrue(public_address.is_unsafe_ip_address(ip_address), msg=ip_address)

        public_ip_addresses = [
            "93.184.216.34",
            "::ffff:93.184.216.34",
            "64:ff9b::93.184.216.34",
            "2606:4700:4700::1111",
        ]
        for ip_address in public_ip_addresses:
            self.assertFalse(public_address.is_unsafe_ip_address(ip_address), msg=ip_address)

    def test_public_address_parse_allowed_private_host(self):
        valid_entries = {
            "artifactory.internal:8081": ("artifactory.internal", 8081),
            "ARTIFACTORY.internal": ("artifactory.internal", None),
            "10.0.0.6": ("10.0.0.6", None),
            "[fd00::1]:8080": ("fd00::1", 8080),
        }
        for allowed_entry, expected in valid_entries.items():
            self.assertEqual(expected, public_address.parse_allowed_private_host(allowed_entry))

        invalid_entries = [
            "artifactory.internal:abc",
            "http://artifactory.internal:8081",
            "artifactory.internal/path",
            "user@artifactory.internal",
            ":8081",
        ]
        for allowed_entry in invalid_entries:
            expected = f'Invalid DEJACODE_ALLOWED_PRIVATE_HOSTS entry: "{allowed_entry}"'
            with self.assertRaisesMessage(ImproperlyConfigured, expected):
                public_address.parse_allowed_private_host(allowed_entry)

    def test_public_address_get_allowed_private_addresses(self):
        allowed_hosts = ["artifactory.internal:8081", "", "10.0.0.6"]
        with override_settings(DEJACODE_ALLOWED_PRIVATE_HOSTS=allowed_hosts):
            expected = {("artifactory.internal", 8081), ("10.0.0.6", None)}
            self.assertEqual(expected, public_address.get_allowed_private_addresses())

        with override_settings(DEJACODE_ALLOWED_PRIVATE_HOSTS=["http://artifactory.internal"]):
            with self.assertRaises(ImproperlyConfigured):
                public_address.get_allowed_private_addresses()

    @mock.patch("dejacode_toolkit.public_address.socket.getaddrinfo")
    def test_public_address_get_public_ip_addresses(self, mock_getaddrinfo):
        mock_getaddrinfo.return_value = make_addrinfo("93.184.216.34", "93.184.216.34")
        self.assertEqual(["93.184.216.34"], public_address.get_public_ip_addresses("example.com"))

        # A host resolving to a public and a private address is refused.
        mock_getaddrinfo.return_value = make_addrinfo("93.184.216.34", "10.0.0.1")
        self.assertEqual([], public_address.get_public_ip_addresses("example.com"))

        mock_getaddrinfo.side_effect = socket.gaierror
        self.assertEqual([], public_address.get_public_ip_addresses("unknown.example"))

        mock_getaddrinfo.side_effect = UnicodeError
        self.assertEqual([], public_address.get_public_ip_addresses(f"{'a' * 64}.example"))

    @override_settings(DEJACODE_ALLOWED_PRIVATE_HOSTS=["artifactory.internal"])
    def test_public_address_is_allowed_private_host_default_ports(self):
        self.assertTrue(public_address.is_allowed_private_host("artifactory.internal", 80))
        self.assertTrue(public_address.is_allowed_private_host("Artifactory.Internal", 443))
        self.assertFalse(public_address.is_allowed_private_host("artifactory.internal", 8081))
        self.assertFalse(public_address.is_allowed_private_host("nexus.internal", 443))

    @mock.patch("urllib3.util.connection.create_connection")
    @mock.patch("dejacode_toolkit.public_address.socket.getaddrinfo")
    def test_public_address_connection_pins_address(self, mock_getaddrinfo, mock_create_connection):
        connected_socket = mock.Mock()
        mock_create_connection.return_value = connected_socket
        mock_getaddrinfo.return_value = make_addrinfo("93.184.216.34")
        connection = public_address.PublicAddressHTTPSConnection("example.com", 443)

        self.assertEqual(connected_socket, connection._new_conn())
        self.assertEqual(("93.184.216.34", 443), mock_create_connection.call_args.args[0])
        # The host name is kept for the TLS SNI, certificate, and Host header.
        self.assertEqual("example.com", connection.host)

    @mock.patch("urllib3.util.connection.create_connection")
    @mock.patch("dejacode_toolkit.public_address.socket.getaddrinfo")
    def test_public_address_connection_rejects_private_address(
        self, mock_getaddrinfo, mock_create_connection
    ):
        mock_getaddrinfo.return_value = make_addrinfo("93.184.216.34", "10.0.0.1")
        connection = public_address.PublicAddressHTTPConnection("example.com", 80)

        with self.assertRaises(urllib3.exceptions.NewConnectionError):
            connection._new_conn()
        mock_create_connection.assert_not_called()

    @mock.patch("urllib3.util.connection.create_connection")
    @mock.patch("dejacode_toolkit.public_address.socket.getaddrinfo")
    def test_public_address_connection_tries_each_address(
        self, mock_getaddrinfo, mock_create_connection
    ):
        connected_socket = mock.Mock()
        mock_create_connection.side_effect = [OSError("unreachable"), connected_socket]
        mock_getaddrinfo.return_value = make_addrinfo6("2606:4700:4700::1111") + make_addrinfo(
            "93.184.216.34"
        )
        connection = public_address.PublicAddressHTTPConnection("example.com", 80)

        self.assertEqual(connected_socket, connection._new_conn())
        connected_addresses = [call.args[0] for call in mock_create_connection.call_args_list]
        expected = [("2606:4700:4700::1111", 80), ("93.184.216.34", 80)]
        self.assertEqual(expected, connected_addresses)
        self.assertEqual("example.com", connection.host)

    @mock.patch("urllib3.util.connection.create_connection")
    @mock.patch("dejacode_toolkit.public_address.socket.getaddrinfo")
    def test_public_address_connection_all_addresses_fail(
        self, mock_getaddrinfo, mock_create_connection
    ):
        mock_create_connection.side_effect = OSError("unreachable")
        mock_getaddrinfo.return_value = make_addrinfo("93.184.216.34", "93.184.216.35")
        connection = public_address.PublicAddressHTTPConnection("example.com", 80)

        with self.assertRaises(urllib3.exceptions.NewConnectionError):
            connection._new_conn()
        self.assertEqual(2, mock_create_connection.call_count)
        self.assertEqual("example.com", connection._dns_host)

    @mock.patch("urllib3.util.connection.create_connection")
    @mock.patch("dejacode_toolkit.public_address.socket.getaddrinfo")
    def test_public_address_connection_allowed_private_host(
        self, mock_getaddrinfo, mock_create_connection
    ):
        connected_socket = mock.Mock()
        mock_create_connection.return_value = connected_socket
        mock_getaddrinfo.return_value = make_addrinfo("10.0.0.5")
        connection = public_address.PublicAddressHTTPConnection("artifactory.internal", 8081)

        allowed_hosts = ["artifactory.internal:8081"]
        with override_settings(DEJACODE_ALLOWED_PRIVATE_HOSTS=allowed_hosts):
            self.assertEqual(connected_socket, connection._new_conn())
        self.assertEqual(("artifactory.internal", 8081), mock_create_connection.call_args.args[0])

        other_port_connection = public_address.PublicAddressHTTPConnection(
            "artifactory.internal", 8082
        )
        with override_settings(DEJACODE_ALLOWED_PRIVATE_HOSTS=allowed_hosts):
            with self.assertRaises(urllib3.exceptions.NewConnectionError):
                other_port_connection._new_conn()
        self.assertEqual(1, mock_create_connection.call_count)

    @mock.patch("urllib3.util.connection.create_connection")
    @mock.patch("dejacode_toolkit.public_address.socket.getaddrinfo")
    def test_public_address_get_public_address_session(
        self, mock_getaddrinfo, mock_create_connection
    ):
        mock_getaddrinfo.return_value = make_addrinfo("127.0.0.1")

        with public_address.get_public_address_session() as session:
            expected = "localhost does not resolve to public addresses only."
            with self.assertRaisesMessage(requests.ConnectionError, expected):
                session.get("http://localhost:8000/", timeout=5)

        mock_create_connection.assert_not_called()

    @mock.patch("urllib3.util.connection.create_connection")
    @mock.patch("dejacode_toolkit.public_address.socket.getaddrinfo")
    def test_public_address_get_public_address_session_checks_proxy(
        self, mock_getaddrinfo, mock_create_connection
    ):
        mock_getaddrinfo.return_value = make_addrinfo("10.0.0.1")
        proxies = {"http": "http://proxy.internal:3128"}

        with public_address.get_public_address_session() as session:
            expected = "proxy.internal does not resolve to public addresses only."
            with self.assertRaisesMessage(requests.ConnectionError, expected):
                session.get("http://example.com/", proxies=proxies, timeout=5)

        mock_create_connection.assert_not_called()
