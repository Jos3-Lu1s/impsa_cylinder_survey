/** @odoo-module **/

import { useEffect } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { useService } from "@web/core/utils/hooks";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { FormController } from "@web/views/form/form_controller";

const MTO_HIGHLIGHT_CLASSES = [
    "border",
    "border-danger",
    "border-2",
    "rounded",
    "p-2",
    "text-danger",
];

function toggleMtoRouteHighlight(highlight) {
    const apply = () => {
        const routeField = document.querySelector('.o_form_view [name="route_ids"]');
        if (!routeField) {
            return;
        }
        for (const cls of MTO_HIGHLIGHT_CLASSES) {
            routeField.classList.toggle(cls, Boolean(highlight));
        }
    };
    apply();
    window.requestAnimationFrame(apply);
}

patch(FormController.prototype, {
    setup() {
        super.setup();
        if (this.props.resModel === "product.template") {
            this._impsaDialog = useService("dialog");
            this._impsaLastCategId = undefined;
            this._impsaLastResId = undefined;
            this._impsaDialogOpen = false;

            useEffect(
                (categId, needsMto, resId) => {
                    toggleMtoRouteHighlight(needsMto);

                    // Al abrir o navegar entre registros distintos, sincronizamos estado sin disparar popup
                    if (this._impsaLastCategId === undefined || resId !== this._impsaLastResId) {
                        this._impsaLastResId = resId;
                        this._impsaLastCategId = categId;
                        return;
                    }

                    const categChanged = categId !== this._impsaLastCategId;
                    this._impsaLastCategId = categId;

                    if (categChanged && needsMto && !this._impsaDialogOpen) {
                        const record = this.model.root;
                        const categ = record.data.categ_id;
                        const categName = Array.isArray(categ)
                            ? categ[1]
                            : categ?.display_name || "";
                        this._impsaDialogOpen = true;
                        this._impsaDialog.add(
                            ConfirmationDialog,
                            {
                                title: "Ruta MTO requerida",
                                body: `Para la categoría "${categName}" se requiere activar la ruta "Reabastecer sobre pedido (MTO)". ¿Estás de acuerdo en activarla automáticamente?`,
                                confirmLabel: "Sí, activar MTO",
                                cancelLabel: "No",
                                confirm: async () => {
                                    this._impsaDialogOpen = false;
                                    await record.update({ impsa_auto_enable_mto: true });
                                    toggleMtoRouteHighlight(false);
                                },
                                cancel: () => {
                                    this._impsaDialogOpen = false;
                                    const invTab = document.querySelector(
                                        '.o_notebook a[name="inventory"]'
                                    );
                                    if (invTab) {
                                        invTab.click();
                                        window.setTimeout(() => toggleMtoRouteHighlight(true), 50);
                                    }
                                },
                            },
                            {
                                onClose: () => {
                                    this._impsaDialogOpen = false;
                                },
                            }
                        );
                    }
                },
                () => {
                    const root = this.model.root;
                    const categ = root?.data?.categ_id;
                    const categId = Array.isArray(categ) ? categ[0] : categ?.id || false;
                    return [
                        categId,
                        Boolean(root?.data?.impsa_mto_warning),
                        root?.resId || false,
                    ];
                }
            );
        }
    },
});
