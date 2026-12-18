from odoo import models, fields, api
from odoo.fields import Domain


class ApuSurveyManufacture(models.Model):
    _inherit = "impsa.apu.survey"

    manufacturing_order_ref = fields.Char(
        string="Orden de manufactura",
        compute="_compute_manufacturing_order_ref",
        compute_sudo=True,
    )

    has_open_mo = fields.Boolean(
        string="Tiene orden de Fabricación abierta",
        compute="_compute_has_open_mo",
        search="_search_has_open_mo",
        compute_sudo=True,
    )

    has_closed_mo = fields.Boolean(
        string="Tiene orden de Fabricación cerrada",
        compute="_compute_has_closed_mo",
        search="_search_has_closed_mo",
        compute_sudo=True,
    )

    @api.depends("quote_ids")
    def _compute_manufacturing_order_ref(self):
        Production = self.env["mrp.production"].sudo()
        for apu in self:
            orders = apu.sudo().quote_ids
            # Las que Odoo genera desde la venta, más las capturadas a mano
            # con la venta o el APU como documento de origen.
            origins = [name for name in orders.mapped("name") + [apu.name] if name]
            productions = orders.mrp_production_ids | Production.search(
                [("origin", "in", origins), ("state", "!=", "cancel")]
            )
            apu.manufacturing_order_ref = (
                ", ".join(productions.sorted("name").mapped("name"))
                or "Sin orden de manufactura"
            )

    def _get_related_productions(self, only_open=False):
        """Obtiene las órdenes de fabricación (mrp.production) ligadas a este APU."""
        self.ensure_one()
        Production = self.env["mrp.production"].sudo()
        apu = self.sudo()
        orders = apu.quote_ids
        origins = [name for name in orders.mapped("name") + [apu.name] if name]

        productions = orders.mrp_production_ids
        if apu.bom_id:
            productions |= Production.search([("bom_id", "=", apu.bom_id.id)])
        if origins:
            productions |= Production.search([("origin", "in", origins)])

        if only_open:
            return productions.filtered(lambda m: m.state not in ("done", "cancel"))
        return productions.filtered(
            lambda m: m.state != "cancel" and m.impsa_mo_status != "unbuilt"
        )

    @api.model
    def _apu_ids_from_productions(self, productions):
        """Devuelve el conjunto de IDs de APU relacionados a un recordset de mrp.production."""
        if not productions:
            return set()
        apu_ids = set(productions.mapped("bom_id.apu_ids").ids)
        origins = [o for o in productions.mapped("origin") if o]
        SaleOrder = self.env["sale.order"].sudo()
        if origins:
            apu_ids.update(
                SaleOrder.search([("name", "in", origins), ("apu_id", "!=", False)])
                .mapped("apu_id").ids
            )
            apu_ids.update(self.sudo().search([("name", "in", origins)]).ids)
        sale_orders = SaleOrder.search([("apu_id", "!=", False), ("state", "=", "sale")])
        for so in sale_orders:
            if so.mrp_production_ids & productions:
                apu_ids.add(so.apu_id.id)
        return apu_ids

    def _compute_has_open_mo(self):
        for apu in self:
            apu.has_open_mo = bool(apu._get_related_productions(only_open=True))

    @api.model
    def _search_has_open_mo(self, operator, value):
        if operator not in ("=", "!=", "in", "not in"):
            return NotImplemented

        open_mos = self.env["mrp.production"].sudo().search([
            ("state", "not in", ("done", "cancel")),
        ])
        apu_ids = list(self._apu_ids_from_productions(open_mos))

        if operator in ("in", "not in"):
            has_true = True in value
            has_false = False in value
            if has_true and has_false:
                return [] if operator == "in" else [("id", "=", False)]
            if not has_true and not has_false:
                return [("id", "=", False)] if operator == "in" else []
            is_positive = (operator == "in" and has_true) or (operator == "not in" and has_false)
        else:
            is_positive = (operator == "=" and bool(value)) or (operator == "!=" and not bool(value))

        return [("id", "in" if is_positive else "not in", apu_ids)]

    def _compute_has_closed_mo(self):
        for apu in self:
            open_mos = apu._get_related_productions(only_open=True)
            all_active_mos = apu._get_related_productions(only_open=False)
            apu.has_closed_mo = not open_mos and bool(all_active_mos)

    @api.model
    def _search_has_closed_mo(self, operator, value):
        if operator not in ("=", "!=", "in", "not in"):
            return NotImplemented

        Production = self.env["mrp.production"].sudo()
        open_mos = Production.search([("state", "not in", ("done", "cancel"))])
        done_mos = Production.search([("state", "=", "done")]).filtered(
            lambda m: m.impsa_mo_status != "unbuilt"
        )
        closed_apu_ids = list(
            self._apu_ids_from_productions(done_mos)
            - self._apu_ids_from_productions(open_mos)
        )

        if operator in ("in", "not in"):
            has_true = True in value
            has_false = False in value
            if has_true and has_false:
                return [] if operator == "in" else [("id", "=", False)]
            if not has_true and not has_false:
                return [("id", "=", False)] if operator == "in" else []
            is_positive = (operator == "in" and has_true) or (operator == "not in" and has_false)
        else:
            is_positive = (operator == "=" and bool(value)) or (operator == "!=" and not bool(value))

        return [("id", "in" if is_positive else "not in", closed_apu_ids)]

    @api.depends("name")
    @api.depends_context("display_apu_with_mo")
    def _compute_display_name(self):
        if not self.env.context.get("display_apu_with_mo"):
            return super()._compute_display_name()

        for apu in self:
            if not apu.id:
                apu.display_name = apu.name or ""
                continue
            mos = (
                apu._get_related_productions(only_open=True)
                or apu._get_related_productions(only_open=False)
            ).sorted("name")
            mo_label = ", ".join(mos.mapped("name")) if mos else "NA"
            apu.display_name = f"{apu.name or ''} - {mo_label}"

    @api.model
    def _search_display_name(self, operator, value):
        domain = super()._search_display_name(operator, value)
        if self.env.context.get("display_apu_with_mo") and value:
            matching_mos = self.env["mrp.production"].sudo().search([("name", operator, value)])
            apu_ids = self._apu_ids_from_productions(matching_mos)
            if apu_ids:
                domain = Domain(domain) | Domain([("id", "in", list(apu_ids))])
        return domain