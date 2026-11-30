/** @odoo-module **/

import { registry } from "@web/core/registry";
import { DateTimeField, dateField } from "@web/views/fields/datetime/datetime_field";

const PREFIX = "after:";

/**
 * Campo de fecha cuyo calendario bloquea los días iguales o anteriores a otra
 * fecha del mismo registro.
 * Uso: widget="date_after" options="{'min_date': 'after:nombre_del_campo'}"
 * El campo de referencia debe estar en la vista.
 */
export class DateAfterField extends DateTimeField {
    parseLimitDate(value) {
        if (value.startsWith(PREFIX)) {
            const base = this.props.record.data[value.slice(PREFIX.length)];
            return base ? base.plus({ days: 1 }) : undefined;
        }
        return super.parseLimitDate(value);
    }
}

registry.category("fields").add("date_after", { ...dateField, component: DateAfterField });
