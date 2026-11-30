from odoo import models, fields, api
from odoo.exceptions import ValidationError

class AccountMoveInherit(models.Model):
    _inherit = 'account.move'

    supplier_number = fields.Char(string="Número de proveedor", copy=False, tracking=True, help="Número de proveedor asignado por el cliente.",)
    customer_po = fields.Char(string="Orden de compra", copy=False, tracking=True, help="Número de la orden de compra del cliente.",)

    x_is_foreign_customer = fields.Boolean(
        string="Cliente extranjero",
        compute='_compute_x_is_foreign_customer',
        help="Verdadero cuando el país del cliente es distinto de México.",
    )

    @api.depends('partner_id.country_id')
    def _compute_x_is_foreign_customer(self):
        for move in self:
            country = move.partner_id.country_id
            move.x_is_foreign_customer = bool(country and country.code != 'MX')

    def _post(self, soft=True):
        for move in self.filtered(lambda m: m.move_type == 'out_invoice' and m.x_is_foreign_customer):
            missing = []
            if not move.invoice_incoterm_id:
                missing.append("Incoterm")
            if not move.l10n_mx_edi_external_trade_type:
                missing.append("Comercio exterior")
            if missing:
                raise ValidationError(
                    "El cliente es extranjero. Falta capturar en la pestaña Otra información: %s." % ", ".join(missing)
                )
        for move in self.filtered(lambda m: m.move_type == 'out_invoice'):
            missing = []
            if not move.supplier_number:
                missing.append("Número de proveedor")
            if not move.customer_po:
                missing.append("Orden de compra")
            if missing:
                raise ValidationError(
                    "No se puede confirmar la factura. Falta capturar: %s." % ", ".join(missing)
                )
        return super()._post(soft=soft)
