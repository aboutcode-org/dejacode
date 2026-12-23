#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import http.server
import io
import random
import re
import string
import sys
import threading
from contextlib import contextmanager
from datetime import timedelta
from importlib import reload

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import TemporaryUploadedFile
from django.db import DEFAULT_DB_ALIAS
from django.db import connections
from django.test.runner import DiscoverRunner
from django.test.utils import CaptureQueriesContext
from django.urls import clear_url_caches
from django.utils import timezone

from model_bakery import baker
from urllib3.response import HTTPResponse

from dje.models import History

User = get_user_model()


def make_string(length):
    return "".join(random.choices(string.ascii_letters, k=length))


def create(model, dataspace, **kwargs):
    """Wrap the `model_bakery.baker.make` to add a required `dataspace` argument."""
    return baker.make(model, dataspace=dataspace, **kwargs)


def create_user(username, dataspace, password="secret", email="user@email.com", **extra_fields):
    return User.objects.create_user(username, email, password, dataspace, **extra_fields)


def create_admin(*args, **kwargs):
    kwargs["is_staff"] = True
    return create_user(*args, **kwargs)


def create_superuser(
    username, dataspace, password="secret", email="user@email.com", **extra_fields
):
    return User.objects.create_superuser(username, email, password, dataspace, **extra_fields)


def create_never_activated_user(username, dataspace, added_by=None, **extra_fields):
    """Create a user with an expired activation link, self-registered unless `added_by` is set."""
    user_fields = {
        "username": username,
        "email": f"{username}@email.com",
        "is_active": False,
        "date_joined": timezone.now() - timedelta(days=settings.ACCOUNT_ACTIVATION_DAYS + 1),
        **extra_fields,
    }
    user = create(User, dataspace, **user_fields)
    History.log_addition(added_by or user, user)
    return user


def add_perm(user, codename):
    """Return a refreshed instance of the User with the given Permission added."""
    user.user_permissions.add(Permission.objects.get(codename=codename))
    return User.objects.get(pk=user.pk)


def add_perms(user, codenames):
    """Return a refreshed instance of the User with the given Permissions added."""
    for codename in codenames:
        user.user_permissions.add(Permission.objects.get(codename=codename))
    return User.objects.get(pk=user.pk)


def get_activation_key_from_email(email_body):
    """Return the activation key included in the activation link of the `email_body`."""
    return re.search(r"activation_key=(\S+)", email_body).group(1)


def refresh_url_cache():
    """
    Clear the URLs cache and reloading the URLs module.
    Useful when changing the value of a settings trigger different URLs
    availability.
    """
    clear_url_caches()
    if settings.ROOT_URLCONF in sys.modules:
        reload(sys.modules[settings.ROOT_URLCONF])


class DejaCodeTestRunner(DiscoverRunner):
    """Contain DejaCode customization for running tests."""

    def setup_test_environment(self, **kwargs):
        """Force ScanCode.io integration to be available in test context."""
        super().setup_test_environment(**kwargs)

        from dejacode_toolkit import scancodeio

        scancodeio.is_configured = lambda: True


class _AssertMaxQueriesContext(CaptureQueriesContext):
    """Copy of `_AssertNumQueriesContext` but based on `assertLessEqual`."""

    def __init__(self, test_case, num, connection):
        self.test_case = test_case
        self.num = num
        super().__init__(connection)

    def __exit__(self, exc_type, exc_value, traceback):
        super().__exit__(exc_type, exc_value, traceback)
        if exc_type is not None:
            return
        executed = len(self)
        self.test_case.assertLessEqual(
            executed,
            self.num,
            "{} queries executed, {} max expected\nCaptured queries were:\n{}".format(
                executed,
                self.num,
                "\n".join(
                    "{}. {}".format(i, query["sql"])
                    for i, query in enumerate(self.captured_queries, start=1)
                ),
            ),
        )


class MaxQueryMixin:
    """Copy of `assertNumQueries` but based on `_AssertMaxQueriesContext`."""

    def assertMaxQueries(self, num, func=None, *args, using=DEFAULT_DB_ALIAS, **kwargs):
        conn = connections[using]

        context = _AssertMaxQueriesContext(self, num, conn)
        if func is None:
            return context

        with context:
            func(*args, **kwargs)


def make_raw_response(content, status=200, headers=None):
    """Return a streamed urllib3 response serving the given content, for test purposes."""
    return HTTPResponse(
        body=io.BytesIO(content),
        headers=headers or {},
        status=status,
        preload_content=False,
    )


class LocalHTTPRequestHandler(http.server.BaseHTTPRequestHandler):
    """Answer every request with the status and headers of its server, and record its path."""

    def handle_request(self):
        self.server.request_paths.append(self.path)
        # An unread request body makes the socket close reset the connection.
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.send_response(self.server.response_status)
        for name, value in self.server.response_headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_HEAD = handle_request
    do_GET = handle_request
    do_POST = handle_request

    def log_message(self, format, *args):
        """Keep the test output quiet."""


@contextmanager
def local_http_server(status=200, headers=None):
    """Yield an HTTP server running in a thread on the loopback address."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), LocalHTTPRequestHandler)
    server.response_status = status
    server.response_headers = headers or {}
    server.request_paths = []
    server.url = f"http://127.0.0.1:{server.server_port}"
    server.allowed_entry = f"127.0.0.1:{server.server_port}"
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def wrap_as_temp_uploaded_file(file_path):
    """Wrap an existing file as a Django TemporaryUploadedFile"""
    temp_file = TemporaryUploadedFile(
        name=file_path.name,
        content_type="application/json",
        size=file_path.stat().st_size,
        charset="utf-8",
    )

    # Read and copy file content into the temporary file
    with open(file_path, "rb") as f:
        temp_file.write(f.read())

    temp_file.seek(0)  # Reset pointer after writing
    return temp_file
