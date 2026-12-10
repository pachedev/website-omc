import { Component, t, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { FormController } from "@web/views/form/form_controller";
import { DialogSaveConfirmation } from "@pdev_general_utilities/js/dialog/save_confirmation_dialog";

/**
 * Modo de edición explícito en formularios:
 * - el registro abre en solo lectura con un botón "Editar";
 * - en edición se muestran "Guardar" y "Descartar";
 * - al salir, cambiar de registro o ejecutar una acción con cambios sin
 *   guardar se pregunta Guardar / Descartar / Cancelar (no hay autoguardado).
 * No aplica en formularios dentro de diálogos ni en modelos excluidos.
 */

const EXCLUDED_MODELS = ["knowledge.article"];

export class PdevFormStatusIndicator extends Component {
    static template = "pdev_general_utilities.FormStatusIndicator";
    props = useProps({
        isNew: t.boolean(),
        isInEdition: t.boolean(),
        isValid: t.boolean().optional(true),
        edit: t.function(),
        save: t.function(),
        discard: t.function(),
    });

    get canSave() {
        return this.props.isNew || this.props.isValid;
    }
}

patch(FormController, {
    components: { ...FormController.components, PdevFormStatusIndicator },
});

patch(FormController.prototype, {
    /** Modo de edición explícito activo para esta vista. */
    get pdevEditMode() {
        return (
            this.canEdit &&
            !this.env.inDialog &&
            !this.props.readonly &&
            !EXCLUDED_MODELS.includes(this.props.resModel)
        );
    },

    get modelParams() {
        const params = super.modelParams;
        if (this.pdevEditMode) {
            // Los registros nuevos pasan a edición solos (relational_model).
            params.config.mode = "readonly";
        }
        return params;
    },

    get pdevIndicatorProps() {
        const root = this.model.root;
        return {
            isNew: root.isNew,
            isInEdition: root.isInEdition,
            isValid: root.isValid,
            edit: () => this.pdevEdit(),
            save: () => this.pdevSave(),
            discard: () => this.pdevDiscard(),
        };
    },

    async pdevEdit() {
        await this.model.root.switchMode("edit");
    },

    async pdevReadonly() {
        if (!this.model.root.isNew) {
            await this.model.root.switchMode("readonly");
        }
    },

    async pdevSave() {
        const saved = await this.saveButtonClicked();
        if (saved !== false && this.model.root.isValid && !(await this.model.root.isDirty())) {
            await this.pdevReadonly();
        }
        return saved;
    },

    async pdevDiscard() {
        if (this.model.root.isNew) {
            return this.discard();
        }
        await this.model.root.discard();
        await this.pdevReadonly();
    },

    /**
     * Pregunta qué hacer con los cambios sin guardar.
     * @returns {Promise<"save"|"discard"|"cancel">}
     */
    pdevAskSave() {
        return new Promise((resolve) => {
            this.dialogService.add(
                DialogSaveConfirmation,
                {
                    title: _t("Save changes"),
                    body: _t(
                        "The record has been modified. Do you want to save or discard the changes before continuing?"
                    ),
                    confirm: () => resolve("save"),
                    discard: () => resolve("discard"),
                    cancel: () => resolve("cancel"),
                },
                { onClose: () => resolve("cancel") }
            );
        });
    },

    /** true si hay cambios y el usuario decidió; "cancel" corta la acción. */
    async pdevResolveChanges() {
        if (!this.pdevEditMode || !(await this.model.root.isDirty())) {
            return "clean";
        }
        const choice = await this.pdevAskSave();
        if (choice === "discard") {
            await this.model.root.discard();
        }
        return choice;
    },

    async beforeLeave(options = {}) {
        if (!this.pdevEditMode || options.forceLeave || this.skipSaveOnLeave) {
            return super.beforeLeave(...arguments);
        }
        const choice = await this.pdevResolveChanges();
        if (choice === "cancel") {
            return false;
        }
        if (choice === "discard") {
            return true;
        }
        return super.beforeLeave(...arguments);
    },

    async onPagerUpdate() {
        const choice = await this.pdevResolveChanges();
        if (choice === "cancel") {
            return;
        }
        await super.onPagerUpdate(...arguments);
        if (this.pdevEditMode) {
            await this.pdevReadonly();
        }
    },

    async shouldExecuteAction(item) {
        const choice = await this.pdevResolveChanges();
        if (choice === "cancel") {
            return false;
        }
        return super.shouldExecuteAction(...arguments);
    },

    async create() {
        const choice = await this.pdevResolveChanges();
        if (choice === "cancel") {
            return;
        }
        return super.create(...arguments);
    },

    async beforeVisibilityChange() {
        // Sin autoguardado al cambiar de pestaña del navegador.
        if (!this.pdevEditMode) {
            return super.beforeVisibilityChange(...arguments);
        }
    },

    async beforeUnload(ev) {
        // Sin autoguardado al recargar o cerrar: el navegador pide confirmación.
        if (!this.pdevEditMode) {
            return super.beforeUnload(...arguments);
        }
        if (this.model.root?.dirty) {
            ev.preventDefault();
            ev.returnValue = "Unsaved changes";
        }
    },
});
