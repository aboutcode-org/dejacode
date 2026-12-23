#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

from dje.management.commands import DataspacedCommand
from dje.models import DejacodeUser


class Command(DataspacedCommand):
    help = (
        "Delete the self-registered users of a given Dataspace who did not activate their "
        "account before the activation link expired."
    )

    def add_arguments(self, parser):
        super().add_arguments(parser)
        parser.add_argument(
            "--include-invited",
            action="store_true",
            help=(
                "Also delete the users invited or set as inactive by an administrator, "
                "who never logged in. "
                "An activation link sent again recently may still be valid."
            ),
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="List the users without deleting them.",
        )
        parser.add_argument(
            "--noinput",
            "--no-input",
            action="store_false",
            dest="interactive",
            help="Tells Django to NOT prompt the user for input of any kind.",
        )

    def handle(self, *args, **options):
        super().handle(*args, **options)

        users = DejacodeUser.objects.scope(self.dataspace).never_activated(
            include_invited=options["include_invited"]
        )
        user_count = users.count()
        if not user_count:
            self.stdout.write("No users to delete.")
            return

        for user in users.iterator():
            # The email validator accepts control characters: escaped for the terminal.
            self.stdout.write(f"{user.username} {user.email!r} {user.date_joined:%Y-%m-%d}")

        if options["dry_run"]:
            self.stdout.write(f"{user_count} user(s) would be deleted.")
            return

        if options["interactive"]:
            confirm = input(
                f'This will delete {user_count} user(s) of the "{self.dataspace}" Dataspace.\n'
                "Are you sure you want to do this?\n\n"
                "    Type 'yes' to continue, or 'no' to cancel: "
            )
            if confirm != "yes":
                self.stdout.write("Cleanup cancelled.")
                return

        _, deleted_by_model = users.delete()
        deleted_count = deleted_by_model.get(DejacodeUser._meta.label, 0)
        self.stdout.write(self.style.SUCCESS(f"{deleted_count} user(s) deleted."))
