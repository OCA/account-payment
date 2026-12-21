# Copyright 2023 ForgeFlow S.L. (http://www.forgeflow.com)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from odoo.addons.account_check_printing_report_base.tests.test_check_printing_report import (  # noqa: E501
    TestAccountCheckPrintingReportBase,
)


class TestCheckPrintSSLM102(TestAccountCheckPrintingReportBase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.layout = "account_check_printing_report_sslm102.action_report_check_sslm102"
        cls.payment.memo = "Check memo SSLM102"

    def test_print_check_sslm102(self):
        self.company.account_check_printing_layout = self.layout
        action = self.payment.do_print_checks()
        # Wrapped by the document layout configurator when no layout is set
        action = action.get("context", {}).get("report_action", action)
        self.assertEqual(action["report_name"], self.env.ref(self.layout).report_name)
        self.assertTrue(self.payment.is_sent)
        html = (
            self.env["ir.actions.report"]
            ._render_qweb_html(self.layout, self.payment.ids)[0]
            .decode()
        )
        self.assertIn("Check Amount", html)
        self.assertIn("Check memo SSLM102", html)
        self.assertIn(self.vendor_bill.name, html)

    def test_journal_layout_sslm102(self):
        journal = self.payment.journal_id
        journal.bank_check_printing_layout = self.layout
        self.assertIn(
            self.layout, [key for key, _label in journal._get_check_printing_layouts()]
        )
        action = self.payment.do_print_checks()
        # Wrapped by the document layout configurator when no layout is set
        action = action.get("context", {}).get("report_action", action)
        self.assertEqual(action["report_name"], self.env.ref(self.layout).report_name)
