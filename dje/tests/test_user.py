#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

import csv
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth import password_validation
from django.contrib.auth.hashers import get_hasher
from django.contrib.auth.hashers import make_password
from django.contrib.auth.management.commands import changepassword
from django.contrib.auth.models import Group
from django.core import mail
from django.core import signing
from django.core.exceptions import NON_FIELD_ERRORS
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.shortcuts import resolve_url
from django.test import TestCase
from django.test.utils import override_settings
from django.urls import reverse
from django.utils import timezone

from django_registration.backends.activation.views import REGISTRATION_SALT

from dje.filters import DataspaceFilter
from dje.models import Dataspace
from dje.models import History
from dje.registration import DejaCodeActivationView
from dje.tests import add_perms
from dje.tests import create
from dje.tests import create_admin
from dje.tests import create_never_activated_user
from dje.tests import create_superuser
from dje.tests import create_user
from dje.tests import get_activation_key_from_email


class UsersTestCase(TestCase):
    def setUp(self):
        self.nexb_dataspace = Dataspace.objects.create(name="nexB")
        self.other_dataspace = Dataspace.objects.create(name="other_dataspace")
        self.different_dataspace = Dataspace.objects.create(name="different_dataspace")

        self.nexb_user = create_superuser("nexb_user", self.nexb_dataspace)
        self.other_user = create_superuser("other_user", self.other_dataspace)
        self.different_user = create_superuser("different_user", self.different_dataspace)

    def test_limit_qs_to_dataspace(self):
        self.client.login(username="other_user", password="secret")
        url = reverse("admin:dje_dejacodeuser_changelist")
        response = self.client.get(url)
        self.assertContains(response, "other_user")
        self.assertNotContains(response, "nexb_user")

        self.client.login(username="nexb_user", password="secret")
        response = self.client.get(url)
        self.assertContains(response, "other_user")
        self.assertContains(response, "nexb_user")

    def test_limit_dataspace_qs_choices_for_addition(self):
        self.client.login(username="other_user", password="secret")
        url = reverse("admin:dje_dejacodeuser_add")
        response = self.client.get(url)
        expected = f'<option value="{self.other_dataspace.id}" selected>other_dataspace</option>'
        self.assertContains(response, expected, html=True)
        self.assertNotContains(response, "nexB</option>")

        self.client.login(username="nexb_user", password="secret")
        response = self.client.get(url)
        self.assertContains(response, "other_dataspace</option><")
        self.assertContains(response, "nexB</option>")

    def test_limited_dataspace_filter_choices(self):
        self.client.login(username="other_user", password="secret")
        url = reverse("admin:organization_owner_changelist")

        response = self.client.get(url)
        self.assertContains(response, "<label>Dataspace</label>")
        self.assertContains(response, "selected='selected'>other_dataspace</option>")
        self.assertContains(response, "nexB</option>")
        self.assertNotContains(response, "different_dataspace</option>")

        self.client.login(username="nexb_user", password="secret")
        response = self.client.get(url)
        self.assertContains(response, "<label>Dataspace</label>")
        self.assertContains(response, "selected='selected'>nexB</option>")
        self.assertContains(response, "nexB</option>")
        self.assertContains(response, "different_dataspace</option>")

    def test_user_changelist_list_filter_includes_dataspace(self):
        # The dataspace list filter is only available to reference user.
        url = reverse("admin:dje_dejacodeuser_changelist")

        self.assertTrue(self.nexb_dataspace.is_reference)
        self.client.login(username="nexb_user", password="secret")
        response = self.client.get(url)
        self.assertContains(response, DataspaceFilter.parameter_name)

        self.assertFalse(self.other_dataspace.is_reference)
        self.client.login(username="other_user", password="secret")
        response = self.client.get(url)
        self.assertNotContains(response, DataspaceFilter.parameter_name)

    def test_user_admin_changelist_list_filter_is_active(self):
        url = reverse("admin:dje_dejacodeuser_changelist")
        self.different_user.is_active = False
        self.different_user.save()
        self.client.login(username="nexb_user", password="secret")
        response = self.client.get(url)

        expected = """
        <div class="grp-row">
            <label>Active</label>
            <select class="grp-filter-choice" data-field-name="is_active">
                <option value="?" selected='selected'>All</option>
                <option value="?is_active__exact=1">Yes</option>
                <option value="?is_active__exact=0">No</option>
            </select>
        </div>
        """
        self.assertContains(response, expected, html=True)
        queryset = response.context_data["cl"].queryset
        self.assertEqual(3, response.context_data["cl"].result_count)
        self.assertIn(self.nexb_user, queryset)
        self.assertIn(self.other_user, queryset)
        self.assertIn(self.different_user, queryset)

        data = {"is_active__exact": "1"}
        response = self.client.get(url, data)
        queryset = response.context_data["cl"].queryset
        self.assertEqual(2, response.context_data["cl"].result_count)
        self.assertIn(self.nexb_user, queryset)
        self.assertIn(self.other_user, queryset)
        self.assertNotIn(self.different_user, queryset)

        data = {"is_active__exact": "0"}
        response = self.client.get(url, data)
        queryset = response.context_data["cl"].queryset
        self.assertEqual(1, response.context_data["cl"].result_count)
        self.assertNotIn(self.nexb_user, queryset)
        self.assertNotIn(self.other_user, queryset)
        self.assertIn(self.different_user, queryset)

    def test_change_permission_for_non_reference_dataspace(self):
        self.client.login(username="other_user", password="secret")
        owner = create("Owner", self.nexb_dataspace)
        url = owner.get_admin_url()
        response = self.client.get(url)
        self.assertContains(response, "<h1>403 Forbidden</h1>", status_code=403)

        self.client.login(username="nexb_user", password="secret")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_login_as_inactive_user(self):
        login_url = resolve_url("login")
        self.nexb_user.is_active = False
        self.nexb_user.save()
        data = {"username": self.nexb_user.username, "password": "secret"}
        response = self.client.post(login_url, data)
        form = response.context_data["form"]
        expected_error = {
            NON_FIELD_ERRORS: [
                "Please enter a correct username and password. "
                "Note that both fields may be case-sensitive."
            ],
        }
        self.assertEqual(expected_error, form.errors)

    def test_login_missing_data(self):
        login_url = resolve_url("login")
        # First not giving a password
        data = {"username": self.nexb_user.username, "password": ""}
        response = self.client.post(login_url, data)
        form = response.context_data["form"]
        expected_error = {"password": ["This field is required."]}
        self.assertEqual(expected_error, form.errors)

        # And now, missing username
        data = {"username": "", "password": self.nexb_user.password}
        response = self.client.post(login_url, data)
        form = response.context_data["form"]
        expected_error = {"username": ["This field is required."]}
        self.assertEqual(expected_error, form.errors)

    def test_login_with_wrong_credential(self):
        login_url = resolve_url("login")
        data = {
            "username": "i-do-not-exist",
            "password": "p4ssW0rd",
        }
        response = self.client.post(login_url, data)
        self.assertContains(response, "Please enter a correct username and password.")
        self.assertContains(response, "Note that both fields may be case-sensitive.")

    def test_login_with_email(self):
        login_url = resolve_url("login")
        data = {
            "username": "username@domain.com",
            "password": "p4ssW0rd",
        }
        response = self.client.post(login_url, data)
        expected = (
            "Be sure to enter your DejaCode username rather than your email "
            "address to sign in to DejaCode."
        )
        self.assertContains(response, expected)

    def test_user_admin_delete_view(self):
        self.client.login(username="nexb_user", password="secret")
        self.other_user.regenerate_api_key()
        self.other_user.send_internal_notification(verb="Updated")
        History.log_change(self.other_user, self.other_user, "Changed own account.")

        url = reverse("admin:dje_dejacodeuser_delete", args=[self.other_user.pk])
        self.assertContains(
            self.client.get(url), "Are you sure you want to delete the dejacode user"
        )
        response = self.client.post(url, {"post": "yes"})
        self.assertRedirects(response, reverse("admin:dje_dejacodeuser_changelist"))
        self.assertFalse(get_user_model().objects.filter(pk=self.other_user.pk).exists())

    def test_user_admin_delete_selected_action(self):
        self.client.login(username="nexb_user", password="secret")
        url = reverse("admin:dje_dejacodeuser_changelist")
        self.assertContains(self.client.get(url), '<option value="delete_selected">')

        data = {
            "post": "yes",
            "_selected_action": [self.other_user.pk, self.different_user.pk],
            "action": "delete_selected",
        }
        self.assertRedirects(self.client.post(url, data), url)
        self.assertQuerySetEqual([self.nexb_user], get_user_model().objects.all())

    def test_user_admin_delete_refused_for_user_with_history_on_other_objects(self):
        self.client.login(username="nexb_user", password="secret")
        owner = create("Owner", self.other_dataspace)
        History.log_deletion(self.other_user, owner)
        expected = "History entries of changes made on other objects: 1"

        url = reverse("admin:dje_dejacodeuser_delete", args=[self.other_user.pk])
        self.assertContains(self.client.post(url, {"post": "yes"}), expected)

        data = {
            "post": "yes",
            "_selected_action": [self.other_user.pk, self.different_user.pk],
            "action": "delete_selected",
        }
        response = self.client.post(reverse("admin:dje_dejacodeuser_changelist"), data)
        self.assertContains(response, expected)

        self.assertEqual(3, get_user_model().objects.count())
        self.assertTrue(History.objects.filter(user=self.other_user).exists())

    def test_user_admin_delete_refused_for_own_account(self):
        self.client.login(username="nexb_user", password="secret")
        url = reverse("admin:dje_dejacodeuser_delete", args=[self.nexb_user.pk])
        self.assertContains(self.client.post(url, {"post": "yes"}), "Your own account")

        data = {
            "post": "yes",
            "_selected_action": [self.nexb_user.pk, self.other_user.pk],
            "action": "delete_selected",
        }
        response = self.client.post(reverse("admin:dje_dejacodeuser_changelist"), data)
        self.assertContains(response, "Your own account")
        self.assertEqual(3, get_user_model().objects.count())

    def test_user_admin_delete_scoped_to_dataspace(self):
        self.client.login(username="other_user", password="secret")
        url = reverse("admin:dje_dejacodeuser_delete", args=[self.different_user.pk])
        self.client.post(url, {"post": "yes"})
        data = {
            "post": "yes",
            "_selected_action": [self.different_user.pk],
            "action": "delete_selected",
        }
        self.client.post(reverse("admin:dje_dejacodeuser_changelist"), data)
        self.assertTrue(get_user_model().objects.filter(pk=self.different_user.pk).exists())

    def test_user_admin_set_inactive_view(self):
        # A user who created objects cannot be deleted but can be set as inactive.
        create("Owner", self.other_dataspace, created_by=self.other_user)
        self.client.login(username="nexb_user", password="secret")
        url = reverse("admin:dje_dejacodeuser_set_inactive", args=[self.other_user.pk])
        change_url = reverse("admin:dje_dejacodeuser_change", args=[self.other_user.pk])
        self.assertContains(self.client.get(change_url), f'action="{url}"')
        self.assertEqual(405, self.client.get(url).status_code)

        response = self.client.post(url)
        self.assertRedirects(response, reverse("admin:dje_dejacodeuser_changelist"))
        self.other_user.refresh_from_db()
        self.assertFalse(self.other_user.is_active)
        self.assertFalse(self.other_user.has_usable_password())
        history_entry = History.objects.get_for_object(self.other_user).get()
        self.assertEqual("Set as inactive.", history_entry.change_message)
        self.assertNotContains(self.client.get(change_url), f'action="{url}"')

    def test_user_admin_set_inactive_view_scoped_to_dataspace(self):
        self.client.login(username="other_user", password="secret")
        url = reverse("admin:dje_dejacodeuser_set_inactive", args=[self.different_user.pk])
        self.assertEqual(404, self.client.post(url).status_code)
        self.different_user.refresh_from_db()
        self.assertTrue(self.different_user.is_active)

    def test_user_set_inactive_action(self):
        # both *_email_notification will be set to False during the action
        self.nexb_user.data_email_notification = True
        self.nexb_user.workflow_email_notification = True
        self.nexb_user.save()

        self.assertTrue(self.nexb_user.is_active)
        self.assertTrue(self.other_user.is_active)

        self.client.login(username="nexb_user", password="secret")
        url = reverse("admin:dje_dejacodeuser_changelist")

        response = self.client.get(url)
        self.assertContains(response, '<option value="set_inactive">')

        data = {
            "post": "yes",
            "_selected_action": [self.nexb_user.pk, self.other_user.pk],
            "selected_across": 0,
            "action": "set_inactive",
        }
        response = self.client.post(url, data)

        self.assertEqual(response.status_code, 302)

        self.nexb_user.refresh_from_db()
        self.other_user.refresh_from_db()
        self.assertFalse(self.nexb_user.is_active)
        self.assertFalse(self.other_user.is_active)
        self.assertFalse(self.nexb_user.data_email_notification)
        self.assertFalse(self.other_user.data_email_notification)
        self.assertFalse(self.nexb_user.workflow_email_notification)
        self.assertFalse(self.other_user.workflow_email_notification)
        self.assertFalse(self.nexb_user.has_usable_password())
        self.assertFalse(self.other_user.has_usable_password())

    def test_user_export_csv_action(self):
        self.nexb_user.is_superuser = False
        self.nexb_user.save()
        self.client.login(username="nexb_user", password="secret")
        url = reverse("admin:dje_dejacodeuser_changelist")
        response = self.client.get(url)
        self.assertEqual(403, response.status_code)

        self.nexb_user.is_superuser = True
        self.nexb_user.save()
        self.client.login(username="nexb_user", password="secret")
        url = reverse("admin:dje_dejacodeuser_changelist")
        response = self.client.get(url)
        self.assertContains(response, '<option value="export_as_csv">')

        data = {
            "post": "yes",
            "_selected_action": [self.nexb_user.pk],
            "selected_across": 0,
            "action": "export_as_csv",
        }
        response = self.client.post(url, data)
        self.assertEqual("text/csv", response["content-type"])
        self.assertEqual(
            'attachment; filename="dejacode_user_export.csv"', response["content-disposition"]
        )

    def test_user_export_csv_action_formula(self):
        first_name = '=HYPERLINK("http://domain.com","Details")'
        self.other_user.first_name = first_name
        self.other_user.company = "+1+1"
        self.other_user.save()
        self.client.login(username="nexb_user", password="secret")

        data = {
            "_selected_action": [self.other_user.pk],
            "action": "export_as_csv",
        }
        response = self.client.post(reverse("admin:dje_dejacodeuser_changelist"), data)
        rows = list(csv.DictReader(StringIO(response.content.decode())))
        self.assertEqual(1, len(rows))
        self.assertEqual(self.other_user.username, rows[0]["username"])
        self.assertEqual(f"'{first_name}", rows[0]["first_name"])
        self.assertEqual("'+1+1", rows[0]["company"])

    def test_anonymous_user_bypass_login_page(self):
        with override_settings(ANONYMOUS_USERS_DATASPACE=None):
            response = self.client.get("/")
            self.assertRedirects(response, resolve_url("login") + "?next=/")

        with override_settings(ANONYMOUS_USERS_DATASPACE=self.nexb_dataspace):
            response = self.client.get("/")
            # Not using assertRedirects for compatibility across all settings
            self.assertEqual(response.url, resolve_url(settings.LOGIN_REDIRECT_URL))
            self.assertEqual(302, response.status_code)

    def test_save_new_user_from_admin_view_registration(self):
        self.client.login(username="nexb_user", password="secret")
        url = reverse("admin:dje_dejacodeuser_add")

        data = {
            "username": "new_user",
            "dataspace": self.nexb_dataspace.id,
        }

        response = self.client.post(url, data, follow=True)
        expected = {"email": ["This field is required."]}
        self.assertEqual(expected, response.context_data["adminform"].form.errors)

        data["email"] = "user@mail.com"
        response = self.client.post(url, data, follow=True)

        expected = "was added successfully. You may edit it again below.</li>"
        self.assertContains(response, expected)
        expected = "An activation email will be sent shortly to the email address."
        self.assertContains(response, expected)

        user = get_user_model().objects.get(username="new_user")
        self.assertFalse(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertFalse(user.has_usable_password())
        self.assertEqual(len(mail.outbox), 1)

        self.assertEqual("[DejaCode] Please activate your account", mail.outbox[0].subject)
        body = mail.outbox[0].body
        self.assertTrue("/account/activate/" in body)
        self.assertTrue("DejaCode {} account".format(user.dataspace.name) in body)
        self.assertTrue("Username: {}".format(user.username) in body)
        self.assertTrue("{} days to activate".format(settings.ACCOUNT_ACTIVATION_DAYS) in body)

        # Call the url to activate the account
        activation_key = signing.dumps(obj=data["username"], salt=REGISTRATION_SALT)
        activation_url = reverse("django_registration_activate")
        response = self.client.post(
            activation_url,
            data={"activation_key": activation_key},
            follow=True,
        )
        password_reset_form_url = response.redirect_chain[-1][0]

        data = {
            "new_password1": "secret",
            "new_password2": "secret",
        }
        response = self.client.post(password_reset_form_url, data)
        expected = {
            "new_password2": [
                "This password is too short. It must contain at least 8 characters.",
                "Your password must contain at least one special character.",
            ]
        }
        self.assertEqual(expected, response.context["form"].errors)

        data = {
            "new_password1": "Th1s_iS-V4lid",
            "new_password2": "Th1s_iS-V4lid",
        }
        response = self.client.post(password_reset_form_url, data)
        self.assertRedirects(response, reverse("password_reset_complete"))

        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertTrue(user.has_usable_password())
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_user_admin_send_activation_email_view(self):
        self.client.login(username="nexb_user", password="secret")
        self.assertTrue(self.other_user.has_usable_password())
        self.assertTrue(self.other_user.is_active)

        url = reverse("admin:dje_dejacodeuser_send_activation_email", args=[self.other_user.id])
        response = self.client.get(url)
        self.assertEqual(405, response.status_code)
        self.other_user.refresh_from_db()
        self.assertTrue(self.other_user.is_active)
        self.assertEqual(len(mail.outbox), 0)

        change_url = reverse("admin:dje_dejacodeuser_change", args=[self.other_user.id])
        response = self.client.get(change_url)
        self.assertContains(
            response, f'<form id="send-activation-email-form" method="post" action="{url}" hidden>'
        )

        response = self.client.post(url, follow=True)
        expected = "An activation email will be sent shortly to the email address."
        self.assertContains(response, expected)

        self.other_user.refresh_from_db()
        self.assertFalse(self.other_user.is_active)
        self.assertFalse(self.other_user.has_usable_password())
        self.assertEqual(len(mail.outbox), 1)

        self.assertEqual("[DejaCode] Please activate your account", mail.outbox[0].subject)
        body = mail.outbox[0].body
        activation_key = get_activation_key_from_email(body)

        activation_url = reverse("django_registration_activate")
        self.assertTrue("DejaCode {} account".format(self.other_user.dataspace.name) in body)
        self.assertTrue("Username: {}".format(self.other_user.username) in body)
        self.assertTrue("{} days to activate".format(settings.ACCOUNT_ACTIVATION_DAYS) in body)

        response = self.client.post(
            activation_url,
            data={"activation_key": activation_key},
            follow=True,
        )
        self.assertContains(response, "DejaCode Password Assistance")

    def test_user_admin_changeform_group_field_includes_link_to_details(self):
        self.client.login(username="nexb_user", password="secret")
        url = reverse("admin:dje_dejacodeuser_add")
        response = self.client.get(url)
        self.assertContains(response, reverse("admin:auth_group_permission_details"))

    def test_user_admin_changeform_submit_row_delete_button_label(self):
        self.client.login(username="nexb_user", password="secret")
        url = reverse("admin:dje_dejacodeuser_change", args=[self.other_user.pk])
        response = self.client.get(url)
        expected = (
            f'<a href="/admin/dje/dejacodeuser/{self.other_user.pk}/delete/" '
            f'class="grp-button grp-delete-link">Delete</a>'
        )
        self.assertContains(response, expected, html=True)

    def test_user_admin_hide_dataspace_fk_on_addition(self):
        self.client.login(username="nexb_user", password="secret")
        url = reverse("admin:dje_dejacodeuser_add")
        response = self.client.get(url)

        expected1 = "homepage_layout"
        expected2 = "Homepage layout"
        self.assertNotContains(response, expected1)
        self.assertNotContains(response, expected2)

        url = reverse("admin:dje_dejacodeuser_change", args=[self.other_user.pk])
        response = self.client.get(url)
        self.assertContains(response, expected1)
        self.assertContains(response, expected2)

    def test_user_admin_dataspace_fk_read_only_when_other_dataspace(self):
        self.client.login(username=self.nexb_user.username, password="secret")

        expected = "id_homepage_layout"

        url = reverse("admin:dje_dejacodeuser_change", args=[self.other_user.pk])
        response = self.client.get(url)
        self.assertNotContains(response, expected)

        url = reverse("admin:dje_dejacodeuser_change", args=[self.nexb_user.pk])
        response = self.client.get(url)
        self.assertContains(response, expected)

    def test_user_admin_form_scope_homepage_layout_choices(self):
        self.client.login(username=self.nexb_user.username, password="secret")
        url = reverse("admin:dje_dejacodeuser_change", args=[self.nexb_user.pk])

        card_layout_nexb = create("CardLayout", self.nexb_dataspace)
        card_layout_other = create("CardLayout", self.other_dataspace)

        response = self.client.get(url)
        expected = '<label for="id_homepage_layout">Homepage layout</label>'
        self.assertContains(response, expected, html=True)
        self.assertContains(response, card_layout_nexb.name)
        self.assertNotContains(response, card_layout_other.name)

    def test_user_admin_management_restricted_to_superusers(self):
        user_admin = create_admin("user_admin", self.nexb_dataspace)
        codenames = ["view_dejacodeuser", "add_dejacodeuser", "change_dejacodeuser"]
        user_admin = add_perms(user_admin, codenames + ["delete_dejacodeuser"])
        regular_user = create_user("regular_user", self.nexb_dataspace)
        self.client.login(username=user_admin.username, password="secret")

        changelist_url = reverse("admin:dje_dejacodeuser_changelist")
        change_url = reverse("admin:dje_dejacodeuser_change", args=[regular_user.pk])
        delete_url = reverse("admin:dje_dejacodeuser_delete", args=[regular_user.pk])
        send_activation_email_url = reverse(
            "admin:dje_dejacodeuser_send_activation_email", args=[regular_user.pk]
        )
        set_inactive_url = reverse("admin:dje_dejacodeuser_set_inactive", args=[regular_user.pk])

        for url in [changelist_url, change_url, delete_url]:
            response = self.client.get(url)
            self.assertEqual(403, response.status_code, msg=url)

        data = {"username": regular_user.username, "email": "attacker@mail.com"}
        response = self.client.post(change_url, data)
        self.assertEqual(403, response.status_code)

        response = self.client.post(delete_url, {"post": "yes"})
        self.assertEqual(403, response.status_code)

        data = {
            "_selected_action": [self.nexb_user.pk],
            "selected_across": 0,
            "action": "set_inactive",
        }
        response = self.client.post(changelist_url, data)
        self.assertEqual(403, response.status_code)

        response = self.client.post(set_inactive_url)
        self.assertEqual(403, response.status_code)

        response = self.client.post(send_activation_email_url)
        self.assertEqual(403, response.status_code)
        self.assertEqual(0, len(mail.outbox))

        regular_user.refresh_from_db()
        self.nexb_user.refresh_from_db()
        self.assertTrue(regular_user.is_active)
        self.assertEqual("user@email.com", regular_user.email)
        self.assertTrue(self.nexb_user.is_active)

    def test_user_admin_non_superuser_add_user(self):
        legal_group = Group.objects.create(name="Legal")
        data_admin_group = Group.objects.create(name="Data Administration")
        user_admin = create_admin("user_admin", self.nexb_dataspace)
        user_admin = add_perms(user_admin, ["add_dejacodeuser"])
        user_admin.groups.add(data_admin_group)
        add_url = reverse("admin:dje_dejacodeuser_add")

        self.client.login(username=self.nexb_user.username, password="secret")
        response = self.client.get(add_url)
        groups_queryset = response.context_data["adminform"].form.fields["groups"].queryset
        self.assertQuerySetEqual([legal_group, data_admin_group], groups_queryset, ordered=False)

        self.client.login(username=user_admin.username, password="secret")
        response = self.client.get(add_url)
        self.assertEqual(200, response.status_code)
        self.assertNotContains(response, 'name="is_superuser"')
        groups_queryset = response.context_data["adminform"].form.fields["groups"].queryset
        self.assertQuerySetEqual([data_admin_group], groups_queryset)

        data = {
            "username": "new_user",
            "email": "user@mail.com",
            "dataspace": self.nexb_dataspace.id,
            "groups": [legal_group.pk],
        }
        response = self.client.post(add_url, data)
        self.assertEqual(200, response.status_code)
        self.assertIn("groups", response.context_data["adminform"].form.errors)
        self.assertFalse(get_user_model().objects.filter(username="new_user").exists())

        data["groups"] = [data_admin_group.pk]
        data["is_superuser"] = "on"
        response = self.client.post(add_url, data)
        self.assertRedirects(response, reverse("admin:index"))
        new_user = get_user_model().objects.get(username="new_user")
        self.assertFalse(new_user.is_superuser)
        self.assertQuerySetEqual([data_admin_group], new_user.groups.all())
        self.assertEqual(1, len(mail.outbox))

    def test_user_model_send_internal_notification(self):
        notification = self.nexb_user.send_internal_notification(
            verb="Updated", description="details"
        )
        self.assertEqual("Updated", notification.verb)
        self.assertEqual("details", notification.description)
        self.assertEqual("dejacodeuser", notification.actor_content_type.model)
        self.assertEqual(self.nexb_user.id, notification.actor_object_id)


class UsersPasswordTestCase(TestCase):
    def setUp(self):
        self.nexb_dataspace = Dataspace.objects.create(name="nexB")
        self.user = create_superuser("user", self.nexb_dataspace)
        self.strong_password = "wqeSDSA2$"
        self.weak_password = "a"

    def test_password_validation_validate_password(self):
        valid_passwords = [
            "awdrtg1@",
            "wqeSDSA2$",
            "SDJ--EUD1",
            "#sadsa7sd",
            "p4ssw0r__D",
        ]

        invalid_passwords = [
            "wdrtg1@",  # less than 8 chars
            "pssw0rdD",  # missing 1 special char
        ]

        for password in valid_passwords:
            self.assertIsNone(password_validation.validate_password(password))

        for password in invalid_passwords:
            with self.assertRaises(ValidationError):
                password_validation.validate_password(password)

    def test_user_change_password_field_is_strong(self):
        self.client.login(username="user", password="secret")
        url = reverse("password_change")
        response = self.client.get(url)
        self.assertContains(response, password_validation.password_validators_help_text_html())

        data = {
            "old_password": "secret",
            "new_password1": self.weak_password,
            "new_password2": self.weak_password,
        }
        response = self.client.post(url, data)
        expected = {
            "new_password2": [
                "This password is too short. It must contain at least 8 characters.",
                "Your password must contain at least one special character.",
            ]
        }
        self.assertEqual(expected, response.context["form"].errors)

        data["new_password2"] = data["new_password1"] = self.strong_password
        response = self.client.post(url, data)
        self.assertRedirects(response, reverse("password_change_done"))

    def _check_change_password_email_notification(self):
        self.assertEqual(len(mail.outbox), 1)
        subject = mail.outbox[0].subject
        self.assertEqual("Your DejaCode password has been changed.", subject)
        body = mail.outbox[0].body
        self.assertTrue(
            "The password for your DejaCode user account user was recently changed." in body
        )
        self.assertTrue(
            "If you didn't change your password, your account might be compromised." in body
        )
        self.assertTrue("/account/password_reset/" in body)

    def test_user_change_password_view_email_notification(self):
        self.client.login(username="user", password="secret")
        url = reverse("password_change")
        data = {
            "old_password": "secret",
            "new_password1": self.strong_password,
            "new_password2": self.strong_password,
        }
        response = self.client.post(url, data)
        self.assertRedirects(response, reverse("password_change_done"))
        self._check_change_password_email_notification()

    def test_user_model_set_password_email_notification(self):
        self.user.set_password("pass")
        self.user.save()
        self._check_change_password_email_notification()

    def test_user_model_changepassword_command_email_notification(self):
        out = StringIO()
        cmd = changepassword.Command()
        cmd._get_pass = lambda *args: self.strong_password
        call_command(cmd, self.user.username, stdout=out)

        self.assertIn("Changing password for user 'user'", out.getvalue())
        self.assertIn("Password changed successfully for user 'user'", out.getvalue())

        self._check_change_password_email_notification()

    def test_user_model_hash_change_do_not_trigger_email_notification(self):
        # login triggers a `check_password` call that may update the stored password
        # in case the password hasher was changed (like an iterations increase).
        # Since this is not a "real" password change, we do not want to notifiy the user.
        self.client.login(username="user", password="secret")
        self.assertEqual(len(mail.outbox), 0)

        # Forcing a password hash upgrades, this shouldn't be considered password changes.
        hasher = get_hasher()
        with mock.patch.object(hasher, "must_update", return_value=True) as mock_must_update:
            self.client.login(username="user", password="secret")
            self.assertEqual(len(mail.outbox), 0)
            mock_must_update.assert_called()

    def test_user_change_password_in_admin_redirect(self):
        # The view to change your password in the admin redirect to the main one
        self.client.login(username="user", password="secret")
        admin_url = reverse("admin:password_change")
        url = reverse("password_change")
        self.assertRedirects(self.client.get(admin_url), url, status_code=301)

    def test_admin_set_user_password_view_is_not_allowed(self):
        self.client.login(username="user", password="secret")
        change_password_url = reverse("admin:auth_user_password_change", args=(self.user.pk,))
        data = {
            "password1": self.weak_password,
            "password2": self.weak_password,
        }
        response = self.client.post(change_password_url, data)
        self.assertEqual(403, response.status_code)
        response = self.client.get(change_password_url)
        self.assertEqual(403, response.status_code)

    def test_admin_create_user_password_field_not_available(self):
        self.client.login(username="user", password="secret")
        url = reverse("admin:dje_dejacodeuser_add")
        response = self.client.get(url)
        fields = response.context_data["adminform"].form.fields.keys()
        self.assertIn("username", fields)
        self.assertNotIn("password", fields)

    def test_user_password_reset_flow(self):
        # User is not logged in as it do not remember his password
        password_reset_url = reverse("password_reset")
        response = self.client.get(password_reset_url)
        email_input = (
            '<input type="email" class="form-control" name="email" id="id_email" value="">'
        )
        self.assertContains(response, email_input, html=True)

        data = {"email": self.user.email}
        response = self.client.post(password_reset_url, data)
        self.assertRedirects(response, reverse("password_reset_done"))
        # An email is sent with the reset link at this point
        self.assertEqual(len(mail.outbox), 1)
        subject = mail.outbox[0].subject
        self.assertEqual("DejaCode Password Assistance", subject)
        body = mail.outbox[0].body
        self.assertTrue(
            "We received a request to reset the password associated with this e-mail address."
            in body
        )
        self.assertTrue(
            "Click the link below to reset your password using our secure server:" in body
        )
        self.assertTrue("Your username, in case you've forgotten: user" in body)

        reset_confirm_url = DejaCodeActivationView.get_password_reset_confirm_url(self.user)
        response = self.client.get(reset_confirm_url, follow=True)
        self.assertContains(response, password_validation.password_validators_help_text_html())

        password_reset_form_url = response.redirect_chain[-1][0]
        data = {
            "new_password1": self.weak_password,
            "new_password2": self.weak_password,
        }
        response = self.client.post(password_reset_form_url, data)
        expected = {
            "new_password2": [
                "This password is too short. It must contain at least 8 characters.",
                "Your password must contain at least one special character.",
            ]
        }
        self.assertEqual(expected, response.context["form"].errors)

        self.assertTemplateUsed(response, "registration/password_reset_confirm.html")

        data["new_password2"] = data["new_password1"] = self.strong_password
        response = self.client.post(password_reset_form_url, data)
        self.assertRedirects(response, reverse("password_reset_complete"))

        del mail.outbox[0]
        self._check_change_password_email_notification()


class DejaCodeUserModelTestCase(TestCase):
    def setUp(self):
        self.dataspace = Dataspace.objects.create(name="nexB")
        self.alternate_dataspace = Dataspace.objects.create(name="alternate")

    def test_user_model_queryset_manager(self):
        active = create_user("active", self.dataspace)
        superuser = create_superuser("superuser", self.dataspace)
        inactive = create_user("inactive", self.dataspace)
        inactive.is_active = False
        inactive.save()
        self.different_user = create_superuser("different_user", self.dataspace)

        actives_qs = get_user_model().objects.actives()
        self.assertIn(active, actives_qs)
        self.assertIn(superuser, actives_qs)
        self.assertNotIn(inactive, actives_qs)

        standards_qs = get_user_model().objects.standards()
        self.assertIn(active, standards_qs)
        self.assertNotIn(superuser, standards_qs)
        self.assertIn(inactive, standards_qs)

        admins_qs = get_user_model().objects.admins()
        self.assertNotIn(active, admins_qs)
        self.assertIn(superuser, admins_qs)
        self.assertNotIn(inactive, admins_qs)

        actives_standards_qs = get_user_model().objects.actives().standards()
        self.assertIn(active, actives_standards_qs)
        self.assertNotIn(superuser, actives_standards_qs)
        self.assertNotIn(inactive, actives_standards_qs)

        admins_actives_qs = get_user_model().objects.admins().actives()
        self.assertNotIn(active, admins_actives_qs)
        self.assertIn(superuser, admins_actives_qs)
        self.assertNotIn(inactive, admins_actives_qs)

    def test_user_model_queryset_never_activated(self):
        registered = create_never_activated_user("registered", self.dataspace)
        invited = create_never_activated_user(
            "invited", self.dataspace, password=make_password(None)
        )
        user_qs = get_user_model().objects

        self.assertQuerySetEqual([registered], user_qs.never_activated())
        self.assertQuerySetEqual(
            [invited, registered], user_qs.never_activated(include_invited=True)
        )

    def test_user_model_queryset_never_activated_excluded_users(self):
        now = timezone.now()
        activation_period = timedelta(days=settings.ACCOUNT_ACTIVATION_DAYS)
        valid_link_date = now - activation_period + timedelta(minutes=1)
        create_never_activated_user("activated", self.dataspace, is_active=True)
        create_never_activated_user("logged_in", self.dataspace, last_login=now)
        create_never_activated_user("valid_link", self.dataspace, date_joined=valid_link_date)

        user_qs = get_user_model().objects
        self.assertQuerySetEqual([], user_qs.never_activated(include_invited=True))

    def test_user_model_queryset_never_activated_after_new_activation_email(self):
        admin = create_superuser("admin", self.dataspace)
        registered = create_never_activated_user("registered", self.dataspace)
        user_qs = get_user_model().objects
        self.assertQuerySetEqual([registered], user_qs.never_activated())

        self.client.login(username=admin.username, password="secret")
        self.client.post(
            reverse("admin:dje_dejacodeuser_send_activation_email", args=[registered.pk])
        )
        self.assertQuerySetEqual([], user_qs.never_activated())

    def test_user_model_create_api_token(self):
        user = create_user("active", self.dataspace)
        self.assertFalse(hasattr(user, "api_token"))

        user.regenerate_api_key()
        self.assertTrue(hasattr(user, "api_token"))

    def test_user_model_regenerate_api_token(self):
        user = create_user("active", self.dataspace)

        user.regenerate_api_key()
        first_token_prefix = user.api_token.prefix
        self.assertEqual(8, len(first_token_prefix))

        user.regenerate_api_key()
        new_token_prefix = user.api_token.prefix
        self.assertEqual(8, len(new_token_prefix))
        self.assertNotEqual(first_token_prefix, new_token_prefix)

    def test_user_model_regenerate_get_homepage_layout(self):
        user = create_user("active", self.dataspace)
        self.assertIsNone(user.get_homepage_layout())

        card_layout_from_dataspace = create("CardLayout", self.dataspace)
        configuration = create("DataspaceConfiguration", self.dataspace)
        configuration.homepage_layout = card_layout_from_dataspace
        configuration.save()
        self.assertEqual(card_layout_from_dataspace, user.get_homepage_layout())

        card_layout_from_user = create("CardLayout", self.dataspace)
        user.homepage_layout = card_layout_from_user
        user.save()
        self.assertEqual(card_layout_from_user, user.get_homepage_layout())

    def test_user_model_last_active_property(self):
        user = create_user("active", self.dataspace)
        self.assertEqual(user.last_active, user.date_joined)

        user.last_login = timezone.now()
        user.save()
        self.assertEqual(user.last_active, user.last_login)

        user.last_api_access = timezone.now()
        user.save()
        self.assertEqual(user.last_active, user.last_api_access)

    def test_user_model_serialize_user_data(self):
        user = create_user("active", self.dataspace)
        user.date_joined = "2020-09-01 23:13:05.611210Z"
        user.last_login = "2021-09-01 23:13:05.611210Z"
        user.save()

        expected = {
            "email": "user@email.com",
            "first_name": "",
            "last_name": "",
            "username": "active",
            "company": "",
            "last_login": "2021-09-01 23:13:05.611210Z",
            "date_joined": "2020-09-01 23:13:05.611210Z",
            "last_active": "2021-09-01 23:13:05.611210Z",
            "is_superuser": "False",
            "is_staff": "False",
            "is_active": "True",
            "updates_email_notification": "False",
            "dataspace": "nexB",
        }
        self.assertEqual(expected, user.serialize_user_data())

    def test_user_model_foreign_key_validation(self):
        layout_dataspace = create("CardLayout", self.dataspace)
        layout_alternate = create("CardLayout", self.alternate_dataspace)

        expected_message = 'has Dataspace "alternate", expected "nexB"'
        with self.assertRaisesMessage(ValueError, expected_message):
            create_user("active", self.dataspace, homepage_layout=layout_alternate)

        user = create_user("active", self.dataspace, homepage_layout=layout_dataspace)
        self.assertTrue(user.id)

        with self.assertRaisesMessage(ValueError, expected_message):
            user.homepage_layout = layout_alternate
            user.save()
