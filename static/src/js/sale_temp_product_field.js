/** @odoo-module **/

import { useEffect } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { SaleOrderLineProductField } from "@sale/js/sale_product_field";

/**
 * Líneas de producto temporal: el título (primera línea de name) se muestra
 * en lugar del producto comodín y el resto como descripción. Al editar, el
 * área de texto contiene el name completo.
 */
patch(SaleOrderLineProductField.prototype, {
    setup() {
        super.setup();
        useEffect(
            (isTemp) => {
                if (isTemp) {
                    this.labelVisibility.value = true;
                }
            },
            () => [this.isTempProduct]
        );
    },

    get isTempProduct() {
        return Boolean(this.props.record.data.is_temp_product);
    },

    get tempNameParts() {
        const [title, ...rest] = (this.props.record.data.name || "").split("\n");
        return { title: title.trim(), description: rest.join("\n").trim() };
    },

    get productName() {
        if (this.isTempProduct) {
            return this.tempNameParts.title;
        }
        return super.productName;
    },

    get label() {
        if (this.isTempProduct) {
            return this.props.readonly
                ? this.tempNameParts.description
                : this.props.record.data.name || "";
        }
        return super.label;
    },

    parseLabel(value) {
        if (this.isTempProduct) {
            return value || "";
        }
        return super.parseLabel(value);
    },
});
