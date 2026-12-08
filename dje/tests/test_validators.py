#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import time

from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError
from django.test import TestCase

from dje.validators import MaximumLengthPasswordValidator
from dje.validators import SpecialCharacterPasswordValidator
from dje.validators import generic_uri_validator


class DJEValidatorsTestCase(TestCase):
    def test_generic_uri_validator(self):
        valid_values = [
            "http://a",
            "https://a",
            "git://a",
            "git+https://a",
            "git-https://a",
            "git_https://a",
            "https://github.com/django/django.git",
            "git://codeaurora.org/quic/qsdk/oss/boot/bootdrv"
            "@528551389b5979010764aba410a240344e1f8458ec47ff32b",
        ]

        invalid_values = [
            "",
            " ",
            "http ://a",
            "git://",
            "git@github.com:django/django.git",
            "git:///bootdrv@5285513 89b59",
        ]

        for value in valid_values:
            try:
                generic_uri_validator(value)
            except ValidationError:
                self.fail("{} raised when validating '{}'".format(ValidationError.__name__, value))

        for value in invalid_values:
            try:
                generic_uri_validator(value)
            except ValidationError:
                pass
            else:
                self.fail(
                    "{} not raised when validating '{}'".format(ValidationError.__name__, value)
                )

    def test_special_character_password_validator(self):
        validator = SpecialCharacterPasswordValidator()

        for password in ["abc!", "a-b", "a^b", "a.b", "a\nb!"]:
            validator.validate(password)

        for password in ["abc", "a\\b", "a]b", "a|b"]:
            with self.assertRaises(ValidationError):
                validator.validate(password)

    def test_special_character_password_validator_long_password_linear_time(self):
        validator = SpecialCharacterPasswordValidator()
        start = time.perf_counter()
        with self.assertRaises(ValidationError):
            validator.validate("a" * 100_000)
        self.assertLess(time.perf_counter() - start, 1)

    def test_maximum_length_password_validator(self):
        validator = MaximumLengthPasswordValidator()
        validator.validate("a!" * 128)

        with self.assertRaises(ValidationError) as context:
            validator.validate("a!" * 128 + "a")
        self.assertEqual("password_too_long", context.exception.code)
        self.assertEqual(
            ["Your password must contain at most 256 characters."], context.exception.messages
        )

    def test_maximum_length_password_validator_in_settings(self):
        with self.assertRaises(ValidationError) as context:
            password_validation.validate_password("a!" * 200)
        self.assertEqual(
            ["Your password must contain at most 256 characters."], context.exception.messages
        )
