/** @odoo-module **/

import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";

const CUT_REPORT = "impsa_cylinder_survey.report_cut_order_sale";
const LABEL_REPORT = "impsa_cylinder_survey.report_cut_label_sale";
const FRAME_ID = "impsa_cut_label_frame";

let labelUrl;

/** Genera la etiqueta en un marco oculto y abre la ventana de impresión del navegador. */
async function printLabel(orderIds, notification) {
    const openLabel = {
        name: _t("Abrir etiqueta"),
        primary: true,
        onClick: () => window.open(labelUrl || `/report/pdf/${LABEL_REPORT}/${orderIds}`),
    };
    const warn = () =>
        notification.add(_t("No se pudo abrir la impresión de la etiqueta."), {
            type: "warning",
            sticky: true,
            buttons: [openLabel],
        });
    try {
        document.getElementById(FRAME_ID)?.remove();
        if (labelUrl) {
            URL.revokeObjectURL(labelUrl);
            labelUrl = undefined;
        }
        const response = await fetch(`/report/pdf/${LABEL_REPORT}/${orderIds}`);
        const type = response.headers.get("Content-Type") || "";
        if (!response.ok || !type.includes("application/pdf")) {
            throw new Error(`La etiqueta no se generó (${response.status})`);
        }
        labelUrl = URL.createObjectURL(await response.blob());
        const frame = document.createElement("iframe");
        frame.id = FRAME_ID;
        frame.style.cssText =
            "position:fixed; right:0; bottom:0; width:1px; height:1px; border:0; opacity:0;";
        frame.onload = () =>
            // El visor de PDF necesita un momento antes de poder imprimir.
            setTimeout(() => {
                try {
                    frame.contentWindow.focus();
                    frame.contentWindow.print();
                } catch (error) {
                    console.error(error);
                    warn();
                }
            }, 500);
        frame.src = labelUrl;
        document.body.appendChild(frame);
    } catch (error) {
        console.error(error);
        warn();
    }
}

// Al generar el formato de corte, además se manda a imprimir la etiqueta.
// Devuelve false para que Odoo siga con la descarga normal del formato.
// Solo las cotizaciones de Material de línea llevan etiqueta.
registry.category("ir.actions.report handlers").add("impsa_cut_label", (action, options, env) => {
    const ids = action.context?.active_ids;
    if (action.report_name === CUT_REPORT && action.report_type === "qweb-pdf" && ids?.length) {
        env.services.orm
            .call("sale.order", "impsa_cut_label_order_ids", [ids])
            .then((labelIds) => {
                if (labelIds.length) {
                    printLabel(labelIds.join(","), env.services.notification);
                }
            })
            .catch((error) => console.error(error));
    }
    return false;
});
