/** @odoo-module **/

import { onWillStart, onWillUpdateProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { listView } from "@web/views/list/list_view";
import { ListRenderer } from "@web/views/list/list_renderer";

// Columnas que se llenan en el renglón del APU aunque el grupo esté comprimido
const GROUP_COLUMNS = {
    impsa_cylinder_type: "tipo",
    impsa_survey_label: "levantamiento",
};

export class ImpsaMoGroupRenderer extends ListRenderer {
    static groupRowTemplate = "impsa_cylinder_survey.MoGroupRow";

    setup() {
        super.setup();
        this.orm = useService("orm");
        this.apuInfo = {};
        onWillStart(() => this.loadApuInfo(this.props.list));
        onWillUpdateProps((nextProps) => this.loadApuInfo(nextProps.list));
    }

    async loadApuInfo(list) {
        if (!list.isGrouped || list.groupByField.name !== "impsa_apu_id") {
            return;
        }
        const ids = list.groups.map((group) => group.value).filter(Boolean);
        if (ids.length) {
            this.apuInfo = await this.orm.call("impsa.apu.survey", "impsa_group_info", [ids]);
        }
    }

    // Primera columna de GROUP_COLUMNS que queda antes de los totales
    impsaStartIndex(group) {
        if (group?.groupByField?.name !== "impsa_apu_id") {
            return -1;
        }
        const first = this.getFirstAggregateIndex(group);
        const index = this.columns.findIndex((column) => column.name in GROUP_COLUMNS);
        return index > 0 && (first === -1 || index < first) ? index : -1;
    }

    getImpsaColumns(group) {
        const start = this.impsaStartIndex(group);
        if (start === -1) {
            return [];
        }
        const first = this.getFirstAggregateIndex(group);
        return this.columns.slice(start, first === -1 ? this.columns.length : first);
    }

    getImpsaValue(group, column) {
        const key = GROUP_COLUMNS[column.name];
        return (key && this.apuInfo[group.value]?.[key]) || "";
    }

    getGroupNameCellColSpan(group) {
        const start = this.impsaStartIndex(group);
        if (start === -1) {
            return super.getGroupNameCellColSpan(group);
        }
        return start + (this.hasSelectors ? 1 : 0);
    }
}

registry.category("views").add("impsa_mo_group_list", {
    ...listView,
    Renderer: ImpsaMoGroupRenderer,
});
