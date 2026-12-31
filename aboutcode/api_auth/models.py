#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import hashlib
import hmac
import secrets
from contextlib import suppress

from django.apps import apps as django_apps
from django.conf import settings
from django.contrib.auth.hashers import check_password
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.db import models


class AbstractAPIToken(models.Model):
    """
    API token using a lookup prefix and SHA-256 hash for secure verification.

    The full key is never stored. Only a short plain-text prefix is kept for
    DB lookup, and a hashed version of the full key is stored for verification.
    The plain key is returned once at generation time and must be stored safely
    by the client.
    The key is random, not chosen by the user: unlike a password, it needs no slow hash.
    """

    PREFIX_LENGTH = 8
    KEY_HASH_ALGORITHM = "sha256"
    # Each failed attempt on a key hashed with PBKDF2 by an earlier version costs a slow
    # hash: they are limited per token.
    LEGACY_MAX_FAILED_ATTEMPTS = 10
    LEGACY_FAILED_ATTEMPTS_TIMEOUT = 3600

    key_hash = models.CharField(
        max_length=128,
    )
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        related_name="api_token",
        on_delete=models.CASCADE,
    )
    prefix = models.CharField(
        max_length=PREFIX_LENGTH,
        unique=True,
        db_index=True,
    )
    created = models.DateTimeField(
        auto_now_add=True,
        db_index=True,
    )

    class Meta:
        abstract = True

    def __str__(self):
        return f"APIToken {self.prefix}... ({self.user})"

    @classmethod
    def generate_key(cls):
        """Generate a plain (not encrypted) key."""
        return secrets.token_hex(32)

    @classmethod
    def get_key_hash(cls, plain_key):
        """Return the hash of a plain key, prefixed with its algorithm."""
        digest = hashlib.sha256(plain_key.encode()).hexdigest()
        return f"{cls.KEY_HASH_ALGORITHM}${digest}"

    def set_key(self, plain_key):
        """Set the prefix and hashed key from a plain key. Does not save."""
        self.prefix = plain_key[: self.PREFIX_LENGTH]
        self.key_hash = self.get_key_hash(plain_key)

    def check_key(self, plain_key):
        """Return True if the plain key matches the stored hash."""
        if self.key_hash.startswith(f"{self.KEY_HASH_ALGORITHM}$"):
            return hmac.compare_digest(self.key_hash, self.get_key_hash(plain_key))
        return self.check_legacy_key(plain_key)

    def check_legacy_key(self, plain_key):
        """Check a plain key against a PBKDF2 hash, and replace that hash on success."""
        # Counted before hashing, so concurrent requests cannot exceed the limit.
        cache_key = f"api_token:{self.prefix}:attempts"
        cache.add(cache_key, 0, timeout=self.LEGACY_FAILED_ATTEMPTS_TIMEOUT)
        attempts = 1
        # The entry may expire between both calls.
        with suppress(ValueError):
            attempts = cache.incr(cache_key)
        if attempts > self.LEGACY_MAX_FAILED_ATTEMPTS:
            return False

        if not check_password(plain_key, self.key_hash):
            return False

        self.key_hash = self.get_key_hash(plain_key)
        self.save(update_fields=["key_hash"])
        return True

    @classmethod
    def create_token(cls, user):
        """Generate a new token for the given user and return the plain key once."""
        plain_key = cls.generate_key()
        token = cls(user=user)
        token.set_key(plain_key)
        token.save()
        return plain_key

    @classmethod
    def verify(cls, plain_key):
        """Return the token instance if the plain key is valid, None otherwise."""
        if not plain_key:
            return

        prefix = plain_key[: cls.PREFIX_LENGTH]
        # The token of an inactive user is rejected before the key is hashed.
        token = (
            cls.objects.filter(prefix=prefix, user__is_active=True).select_related("user").first()
        )

        if token and token.check_key(plain_key):
            return token

    @classmethod
    def regenerate(cls, user):
        """Delete any existing token instance for the user and generate a new one."""
        cls.objects.filter(user=user).delete()
        return cls.create_token(user)

    @classmethod
    def revoke(cls, user):
        """Delete any existing token instance for the user."""
        return cls.objects.filter(user=user).delete()


def get_api_token_model():
    """Return the concrete APIToken model from the API_TOKEN_MODEL setting."""
    try:
        return django_apps.get_model(settings.API_TOKEN_MODEL)
    except (ValueError, LookupError):
        raise ImproperlyConfigured("API_TOKEN_MODEL is not properly defined.")
