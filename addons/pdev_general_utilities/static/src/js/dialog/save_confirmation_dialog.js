import { onMounted, t, useProps } from "@odoo/owl";
import {
    ConfirmationDialog,
    confirmationDialogProps,
} from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";

/**
 * Diálogo de tres opciones para cambios sin guardar: Guardar, Descartar o
 * Cancelar (quedarse en el registro). Cerrar con la X equivale a Cancelar.
 */
export class DialogSaveConfirmation extends ConfirmationDialog {
    static template = "pdev_general_utilities.DialogSaveConfirmation";
    props = useProps({
        ...confirmationDialogProps,
        title: t.any().optional(_t("Save changes")),
        size: t.string().optional("md"),
        confirmLabel: t.string().optional(_t("Save")),
        discard: t.function().optional(),
        discardLabel: t.string().optional(_t("Discard")),
        cancelLabel: t.string().optional(_t("Cancel")),
    });

    setup() {
        super.setup();
        onMounted(() => this.modalRef()?.querySelector(".o_pdev_dialog_cancel")?.focus());
    }

    async _discard() {
        return this.execButton(this.props.discard);
    }
}
