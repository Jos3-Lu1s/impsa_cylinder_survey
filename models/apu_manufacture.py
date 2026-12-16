from odoo import models, fields, api


class ApuSurveyManufacture(models.Model):
    _inherit = "impsa.apu.survey"

    manufacturing_order_ref = fields.Char(
        string="Orden de manufactura",
        compute="_compute_manufacturing_order_ref",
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
            # Solo órdenes activas: sin canceladas ni desmanteladas.
            productions = (
                orders.mrp_production_ids
                | Production.search([("origin", "in", origins)])
            ).filtered(lambda m: m.impsa_mo_status == "active")
            apu.manufacturing_order_ref = (
                ", ".join(productions.sorted("name").mapped("name"))
                or "Sin orden de manufactura"
            )
