Application Settings
====================

Settings file
-------------

DejaCode is configured with environment variables stored in a ``.env`` file.

The ``.env`` file is created during the installation: in ``~/.dejacode/`` when using
the installer (see :ref:`run_with_docker`), or at the root of the DejaCode codebase
for a local development installation.
You can configure your preferences using the following settings in the ``.env``
file.

.. note::
    DejaCode is based on the Django web framework and its settings system.
    The list of settings available in Django is documented at
    `Django Settings <https://docs.djangoproject.com/en/dev/ref/settings/>`_.

.. tip::
    Most settings specific to DejaCode are prefixed with ``DEJACODE_``.

**Restarting the services is required following any changes to .env:**

.. code-block:: bash

    dejacode restart web worker

DATABASE
^^^^^^^^

The database can be configured using the following settings::

    DATABASE_HOST=localhost
    DATABASE_NAME=dejacode_db
    DATABASE_USER=user
    DATABASE_PASSWORD=password
    DATABASE_PORT=5432

ALLOWED_HOSTS
^^^^^^^^^^^^^

A list of strings representing the host/domain names that this application can serve.

To enable this setting you need to have a proper host and domain name configured
for your DejaCode installation.

This setting is a security measure to prevent an attacker from poisoning caches
and password reset emails with links to malicious hosts by submitting requests
with a fake HTTP Host header, which is possible even under many seemingly-safe
webserver configurations.

Values in this list can be fully qualified names (e.g. 'www.example.com'), in
which case they will be matched against the request's Host header exactly
(case-insensitive, not including port).

A value beginning with a period can be used as a subdomain wildcard:
'.example.com' will match example.com, www.example.com, and any other subdomain
of example.com. A value of '*' will match anything; in this case you are
responsible to provide your own validation of the Host header.

.. code-block:: python

    ALLOWED_HOSTS=*

EMAIL
^^^^^

These settings enable the email notification feature in DejaCode.
If set, the provided username, password and email/SMTP server details are used
to send email notifications to your DejaCode users.

.. code-block:: python

    # The SMTP user used for authentication on your SMTP server.
    EMAIL_HOST_USER=''
    # Password to use for the SMTP server defined in EMAIL_HOST.
    # Can be empty on non-secured, test servers.
    EMAIL_HOST_PASSWORD=''
    # The SMTP server host to use to send emails.
    EMAIL_HOST=''
    # Port to use for the SMTP server defined in EMAIL_HOST.
    EMAIL_PORT=587
    # Default "FROM" email address to use when sending email notifications
    DEFAULT_FROM_EMAIL=''
    # Whether to use a TLS (secure) connection when talking to the SMTP server
    # You should always use a secure connection.
    EMAIL_USE_TLS=True

SITE_URL
^^^^^^^^

The base URL of this DejaCode installation. This setting is required to build URLs that
reference objects in the application. It is also used when including URLs in email
notifications.

.. code-block:: python

    SITE_URL=http://www.yourdomain.com/

DEJACODE_SUPPORT_EMAIL
^^^^^^^^^^^^^^^^^^^^^^

An optional email address to reach the support team of this instance.
When defined, it will be displayed in various views and emails related to account
registration, activation, and password reset.

.. code-block:: python

    DEJACODE_SUPPORT_EMAIL=support@nexb.com

.. _dejacode_settings_account_activation_days:

ACCOUNT_ACTIVATION_DAYS
^^^^^^^^^^^^^^^^^^^^^^^

The number of days during which the activation link sent to a new User is valid.
The default value is 10 days. A new value also applies to the links already sent.

.. code-block:: python

    ACCOUNT_ACTIVATION_DAYS=10

ANONYMOUS_USERS_DATASPACE
^^^^^^^^^^^^^^^^^^^^^^^^^

One Dataspace can be designated as accessible to anyone in a view-only mode.
Set this with an existing Dataspace name to enable view-only access to anonymous, non
logged-in users.

.. code-block:: python

    ANONYMOUS_USERS_DATASPACE=DATASPACE_NAME

REFERENCE_DATASPACE
^^^^^^^^^^^^^^^^^^^

An administrative User in the Reference Dataspace can see and copy data from every
Dataspace; otherwise, the User can only see data from their assigned Dataspace
and copy from the Reference Dataspace. An administrative User in the Reference
Dataspace can also maintain User definitions for all Dataspaces.

The default Reference Dataspace is always 'nexB' unless the following setting is
set to another existing Dataspace. If set to an empty value or a non-existent
Dataspace, 'nexB' will be considered the Reference Dataspace.

Caution: be careful when changing this setting as you may no longer have access
to nexB-provided reference data.

.. code-block:: python

    REFERENCE_DATASPACE=nexB

SESSION
^^^^^^^

You can control whether the DejaCode session framework uses web browser-lifetime
sessions vs. persistent sessions with the ``SESSION_EXPIRE_AT_BROWSER_CLOSE`` setting.
If ``SESSION_EXPIRE_AT_BROWSER_CLOSE`` is set to True, DejaCode cookies will expire as
soon as a user closes their web browser.
Use this if you want the user to have to log in every time they open a browser.

.. code-block:: python

    SESSION_EXPIRE_AT_BROWSER_CLOSE=True

The ``SESSION_COOKIE_AGE`` setting is the maximum age of DejaCode session cookies, in
seconds.
The DejaCode user session will expire if the user is "inactive" in the application for
longer than this value.

.. code-block:: python

    # 1 hour, in seconds.
    SESSION_COOKIE_AGE=3600

.. _dejacode_settings_paginate_by:

DEJACODE_PAGINATE_BY
^^^^^^^^^^^^^^^^^^^^

The number of objects displayed per page for each object type can be customized with the
following setting::

    DEJACODE_PAGINATE_BY=product=20,package=100,license=100,report=50,request=50,scan=50

On the product list, the ``product`` value is a number of products: each row is a
product name, and its other versions are displayed on expand.

DEJACODE_LOG_LEVEL
^^^^^^^^^^^^^^^^^^

By default, only a minimum of logging messages is displayed in the console, mostly
to provide some progress about background task execution.

Default: ``INFO``

The ``DEBUG`` value can be provided to this setting to see all DejaCode debug
messages to help track down configuration issues for example.
This mode can be enabled globally through the ``.env`` file::

    DEJACODE_LOG_LEVEL=DEBUG

.. _clamd-settings:

CLAMD_ENABLED
^^^^^^^^^^^^^

When enabled, DejaCode will perform virus scanning on any and all files that a
user attempts to import in the various places where data imports are supported.
A file with a detected virus will be blocked from upload, and DejaCode will
present a pertinent error message to the user when this occurs.

To enable anti-virus scan on file upload, set the ``CLAMD_ENABLED`` setting to
True.

.. code-block:: python

    CLAMD_ENABLED=True

.. _dejacode_settings_allowed_private_hosts:

DEJACODE_ALLOWED_PRIVATE_HOSTS
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Package downloads from a Download URL, their availability check before a scan, and
webhook deliveries only connect to public addresses, including after a redirect.
Private, loopback, link-local, and other non-public addresses are refused.

To download packages from a repository on your private network, such as an internal
Artifactory or Nexus, or to deliver webhooks to an internal service, list its host,
optionally followed by a port, separated by commas::

    DEJACODE_ALLOWED_PRIVATE_HOSTS=artifactory.internal,10.0.0.5:8081

An entry without port only allows the default HTTP and HTTPS ports (80 and 443).

.. warning::
    The users of all Dataspaces can reach a listed host, with any path, through
    the Download URL of a package. List the most specific address: a service that
    requires authentication, rather than a reverse proxy serving several
    applications on the same host and port.

.. note::
    When a proxy is configured with the ``HTTP_PROXY`` and ``HTTPS_PROXY``
    environment variables, the connection check applies to the proxy address: list
    the proxy host when it is private. The proxy resolves the target host itself,
    so its own policy must block the private addresses.

The AboutCode integrations (ScanCode.io, PurlDB, VulnerableCode) and the issue tracker
integrations are not affected by this setting.

TIME_ZONE
^^^^^^^^^

A string representing the time zone for the current DejaCode installation. By
default the ``UTC`` time zone is used. For example::

    TIME_ZONE=US/Pacific

Scheduled tasks, such as the daily vulnerabilities update, run according to
this time zone.

.. note::
    You can view a detailed list of time zones `here.
    <https://en.wikipedia.org/wiki/List_of_tz_database_time_zones>`_

.. _dejacode_settings_job_queue_and_workers:

Job Queue and Workers
---------------------

DejaCode leverages the RQ (Redis Queue) Python library for job queuing and background
processing with workers.

By default, it is configured to use the "redis" service in the Docker Compose stack.

For deployments where Redis is hosted on a separate system
(e.g., a cloud-based deployment or a remote Redis server),
the Redis instance used by RQ can be customized using the following settings::

    DEJACODE_RQ_REDIS_HOST=localhost
    DEJACODE_RQ_REDIS_PORT=6379
    DEJACODE_RQ_REDIS_DB=0
    DEJACODE_RQ_REDIS_USERNAME=<username>
    DEJACODE_RQ_REDIS_PASSWORD=<password>
    DEJACODE_RQ_REDIS_DEFAULT_TIMEOUT=360

To enhance security, it is recommended to enable SSL for Redis connections.
SSL is disabled by default but can be enabled with the following configuration::

    DEJACODE_RQ_REDIS_SSL=True

.. _dejacode_settings_aboutcode_integrations:

AboutCode integrations
----------------------

The following settings define the URL and API key of the AboutCode services for
**all Dataspaces** of your DejaCode instance.

Each Dataspace still needs to enable the service, and can define its own URL and
API key, which take precedence over these settings. See
:ref:`integrations_aboutcode`.

.. _dejacode_settings_scancodeio:

SCANCODEIO
^^^^^^^^^^

Provide the URL and API key of your `ScanCode.io <https://github.com/aboutcode-org/scancode.io>`_
instance.

.. code-block:: python

    SCANCODEIO_URL=https://your_scancodeio.url/
    SCANCODEIO_API_KEY=insert_your_api_key_here

.. note::
    You have the option to define and set those settings directly on your Dataspace.
    For detailed instructions, refer to :ref:`dejacode_dataspace_scancodeio`.

.. _dejacode_settings_purldb:

PURLDB
^^^^^^

Provide the URL and API key of your `PurlDB <https://github.com/aboutcode-org/purldb>`_ instance.

.. code-block:: python

    PURLDB_URL=https://your-purldb.url/
    PURLDB_API_KEY=insert_your_api_key_here

.. note::
    You have the option to define and set those settings directly on your Dataspace.
    For detailed instructions, refer to :ref:`dejacode_dataspace_purldb`.

.. _dejacode_settings_vulnerablecode:

VULNERABLECODE
^^^^^^^^^^^^^^

You can either run your own instance of
`VulnerableCode <https://github.com/aboutcode-org/vulnerablecode>`_
or connect to the public one https://public.vulnerablecode.io/.

.. note:: Providing an API key is optional when using the public VulnerableCode instance.

.. code-block:: python

    VULNERABLECODE_URL=https://public.vulnerablecode.io/
    VULNERABLECODE_API_KEY=insert_your_api_key_here

.. note::
    You have the option to define and set those settings directly on your Dataspace.
    For detailed instructions, refer to :ref:`dejacode_dataspace_vulnerablecode`.

LDAP Integration
----------------

AUTHENTICATION_BACKENDS
^^^^^^^^^^^^^^^^^^^^^^^

This setting enables users to authenticate against an LDAP server.

To enable the LDAP authentication, set the following value for the
``AUTHENTICATION_BACKENDS`` setting.

.. code-block:: python

    AUTHENTICATION_BACKENDS=dje.ldap_backend.DejaCodeLDAPBackend

An alternative setup is to allow the authentication in the system first using
LDAP, and then using a DejaCode user account if the authentication through LDAP
was not successful.
For example, this can be useful if the LDAP server is down.

.. code-block:: python

    AUTHENTICATION_BACKENDS=dje.ldap_backend.DejaCodeLDAPBackend,django.contrib.auth.backends.ModelBackend

SERVER_URI
^^^^^^^^^^

The URI of the LDAP server.

.. code-block:: python

    AUTH_LDAP_SERVER_URI=ldap://ldap.server.com:389

START_TLS
^^^^^^^^^

By default, LDAP connections are unencrypted.
If you need a secure connection to the LDAP server, you can either use an
``ldaps://`` URI or enable the StartTLS extension.

To enable StartTLS, set ``AUTH_LDAP_START_TLS`` to True.

.. code-block:: python

    AUTH_LDAP_START_TLS=True

BIND
^^^^

``AUTH_LDAP_BIND_DN`` and ``AUTH_LDAP_BIND_PASSWORD`` should be set with the
distinguished name, and password to use when binding to the LDAP server.

.. note:: Use empty strings (the default) for an anonymous bind.

.. code-block:: python

    AUTH_LDAP_BIND_DN=""
    AUTH_LDAP_BIND_PASSWORD=""

USER_DN
^^^^^^^

The following setting is required to locate a user in the LDAP directory.
The filter parameter should contain the placeholder %(user)s for the username.
It must return exactly one result for authentication to succeed.

.. code-block:: python

    AUTH_LDAP_USER_DN="ou=users,dc=example,dc=com"
    AUTH_LDAP_USER_FILTERSTR="(uid=%(user)s)"

USER_SEARCHES
^^^^^^^^^^^^^

When users are stored in several locations of the LDAP directory, for example in
different organizational units, use ``AUTH_LDAP_USER_SEARCHES`` instead of
``AUTH_LDAP_USER_DN``.

The value is a JSON list with one entry per location:

- ``base``: the distinguished name of the location.
- ``filter``: the filter to find the user, including the ``%(user)s`` placeholder.

The following example searches users in both ``employees`` and ``contractors``:

.. code-block:: python

    AUTH_LDAP_USER_SEARCHES=[{"base": "ou=employees,dc=example,dc=com", "filter": "(uid=%(user)s)"}, {"base": "ou=contractors,dc=example,dc=com", "filter": "(uid=%(user)s)"}]

All locations are searched, and the username must match exactly one user across
them for authentication to succeed.
When set, ``AUTH_LDAP_USER_DN`` and ``AUTH_LDAP_USER_FILTERSTR`` are ignored.

.. note:: The value must be written on a single line.

AUTOCREATE_USER
^^^^^^^^^^^^^^^

When ``AUTH_LDAP_AUTOCREATE_USER`` is True (default), a new DejaCode user will
be created in the database with the minimum permission (a read-only user).

Enabling this setting also requires a valid dataspace name for the
``AUTH_LDAP_DATASPACE`` setting.
New DejaCode users created on the first LDAP authentication will be located in
this Dataspace.

.. code-block:: python

    AUTH_LDAP_AUTOCREATE_USER=True
    AUTH_LDAP_DATASPACE=your_dataspace

.. note:: Set ``AUTH_LDAP_AUTOCREATE_USER`` to False in order to limit
 authentication to users that already exist in the database only, in which case
 new users must be manually created by a DejaCode administrator using the
 application.

.. code-block:: python

    AUTH_LDAP_AUTOCREATE_USER=False

USER_ATTR_MAP
^^^^^^^^^^^^^

``AUTH_LDAP_USER_ATTR_MAP`` is used to copy LDAP directory information into
DejaCode user objects, at creation time (see ``AUTH_LDAP_AUTOCREATE_USER``) or
during updates (see ``AUTH_LDAP_ALWAYS_UPDATE_USER``).
This dictionary maps DejaCode user fields to (case-insensitive) LDAP attribute
names.

.. code-block:: python

    AUTH_LDAP_USER_ATTR_MAP=first_name=givenName,last_name=sn,email=mail

ALWAYS_UPDATE_USER
^^^^^^^^^^^^^^^^^^

By default, all mapped user fields will be updated each time the user logs in.
To disable this, set ``AUTH_LDAP_ALWAYS_UPDATE_USER`` to False.

.. code-block:: python

    AUTH_LDAP_ALWAYS_UPDATE_USER=False

Group permissions
^^^^^^^^^^^^^^^^^

User's LDAP group memberships can be used with the DejaCode group permissions system.

The LDAP groups that a user belongs to will be mapped with existing DejaCode groups
using the Group ``name`` attribute.
The permissions defined for each of the mapped DejaCode groups will be loaded for the
LDAP user.

To enable and configure DejaCode to use LDAP groups you need to enable LDAP as
explained above and also do these additional tasks:

* In the reference nexB Dataspace, create the DejaCode groups and associated
  permissions through
  the DejaCode admin interface. From the :guilabel:`Admin Dashboard`:
  :guilabel:`Administration > Groups`.
* Configure DejaCode settings to enable LDAP groups retrieval by adding these lines to
  your DejaCode settings file.
  Set the proper ``AUTH_LDAP_GROUP_SEARCH`` values matching your LDAP
  configuration.

.. code-block:: python

    AUTH_LDAP_FIND_GROUP_PERMS=True
    AUTH_LDAP_GROUP_DN="ou=groups,dc=example,dc=com"
    AUTH_LDAP_GROUP_FILTERSTR="(objectClass=groupOfNames)"

Configuration examples
----------------------

Configuration 1
^^^^^^^^^^^^^^^

* LDAP as the only way to log in to DejaCode.
* Unencrypted connections with the LDAP server.
* Anonymous bind to the LDAP server.
* Users need to be manually created in DejaCode by an administrator first.
* No mapping for users attributes is defined.
* Users field values in the database are not updated at authentication time.
* Users are located using the ``uid`` attribute with the
  ``ou=users,dc=example,dc=com`` distinguished name.

.. code-block:: python

    AUTHENTICATION_BACKENDS=dje.ldap_backend.DejaCodeLDAPBackend
    AUTH_LDAP_SERVER_URI=ldap://ldap.server.com:389
    AUTH_LDAP_USER_DN="ou=users,dc=example,dc=com"
    AUTH_LDAP_USER_FILTERSTR="(uid=%(user)s)"
    AUTH_LDAP_AUTOCREATE_USER=False
    AUTH_LDAP_ALWAYS_UPDATE_USER=False

Configuration 2
^^^^^^^^^^^^^^^

* LDAP as the first way to log in, and then using a DejaCode user account if
  the authentication through LDAP was not successful.
* Encrypted connections with the LDAP server.
* Binding to the LDAP server using ``cn=admin,ou=users,dc=example,dc=com`` for
  the distinguished name and ``pw`` the password.
* Users are located using the ``cn`` attribute with the
  ``ou=users,dc=example,dc=com`` distinguished name.
* Users will be automatically created or updated. New users will be located in
  the "nexB" dataspace.
* Users attributes will be mapped according to the ``AUTH_LDAP_USER_ATTR_MAP``
  values.

.. code-block:: python

    AUTHENTICATION_BACKENDS=dje.ldap_backend.DejaCodeLDAPBackend,django.contrib.auth.backends.ModelBackend
    AUTH_LDAP_SERVER_URI=ldaps://ldap.server.com:636
    AUTH_LDAP_BIND_DN=cn=admin,ou=users,dc=example,dc=com
    AUTH_LDAP_BIND_PASSWORD=pw
    AUTH_LDAP_USER_DN="ou=users,dc=example,dc=com"
    AUTH_LDAP_USER_FILTERSTR="(cn=%(user)s)"
    AUTH_LDAP_AUTOCREATE_USER=True
    AUTH_LDAP_DATASPACE=nexB
    AUTH_LDAP_ALWAYS_UPDATE_USER=True
    AUTH_LDAP_USER_ATTR_MAP=first_name=givenName,last_name=sn,email=mail
