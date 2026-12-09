/* License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl). */

import {Component, useProps} from "@odoo/owl";
import {AccountPaymentField} from "@account/components/account_payment_field/account_payment_field";
import {_t} from "@web/core/l10n/translation";
import {localization} from "@web/core/l10n/localization";
import {patch} from "@web/core/utils/patch";
import {usePopover} from "@web/core/popover/popover_hook";

class PaymentReturnPopover extends Component {
    static template = "account.AccountPaymentPopOver";

    // Core's typed props do not expose the return-specific can_unreconcile flag.
    props = useProps();
}

patch(AccountPaymentField.prototype, {
    setup() {
        super.setup(...arguments);
        this.returnPopover = usePopover(PaymentReturnPopover, {
            position: localization.direction === "rtl" ? "bottom" : "left",
        });
    },

    onInfoClick(ev, line) {
        if (line.can_unreconcile !== false) {
            return super.onInfoClick(...arguments);
        }
        this.returnPopover.open(ev.currentTarget, {
            title: _t("Journal Entry Info"),
            ...line,
            _onRemoveMoveReconcile: this.removeMoveReconcile.bind(this),
            _onOpenMove: this.openMove.bind(this),
        });
    },
});
