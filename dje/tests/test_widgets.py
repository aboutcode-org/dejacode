#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

from django.test import TestCase

from dje.widgets import DropDownWidget
from dje.widgets import LabeledBootstrapSelectMultipleWidget
from dje.widgets import LabeledDropDownWidget


class WidgetsTestCase(TestCase):
    def test_widgets_dropdown_widget_render_option_escapes_label(self):
        widget = DropDownWidget()
        widget.data = {}

        option = widget.render_option("status", [], "1", "<b>Label</b>")
        self.assertEqual(
            '<a href="?status=1" class="dropdown-item">&lt;b&gt;Label&lt;/b&gt;</a>', option
        )

    def test_widgets_labeled_bootstrap_select_multiple_widget_attrs(self):
        widget = LabeledBootstrapSelectMultipleWidget(label="Status", choices=[("1", "New")])

        attrs = widget.get_context("status", [], {})["widget"]["attrs"]
        self.assertEqual("bootstrap-select-filter show-tick", attrs["class"])
        self.assertEqual("Status", attrs["title"])
        self.assertEqual("Status", attrs["data-filter-label"])
        self.assertEqual("btn btn-sm btn-outline-dark", attrs["data-style"])

        attrs = widget.get_context("status", ["1"], {})["widget"]["attrs"]
        self.assertEqual("bootstrap-select-filter show-tick", attrs["class"])
        self.assertEqual("btn btn-sm btn-outline-dark active", attrs["data-style"])

    def test_widgets_labeled_dropdown_widget_render(self):
        widget = LabeledDropDownWidget(label="Risk", choices=[("", "All"), ("high", "<b>High</b>")])
        widget.data = {}

        html = widget.render("risk", "", attrs={})
        self.assertIn('aria-label="Risk filter">\n        Risk\n', html)
        self.assertNotIn("opacity-75", html)

        html = widget.render("risk", "high", attrs={})
        self.assertIn('<span class="opacity-75">Risk:</span> &lt;b&gt;High&lt;/b&gt;', html)
