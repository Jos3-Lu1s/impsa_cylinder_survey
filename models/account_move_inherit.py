from odoo import models, fields
from odoo.exceptions import ValidationError

class AccountMoveInherit(models.Model):
    _inherit = 'account.move'

    supplier_number = fields.Char(string="Número de proveedor", copy=False, tracking=True, help="Número de proveedor asignado por el cliente.",)
    customer_po = fields.Char(string="Orden de compra", copy=False, tracking=True, help="Número de la orden de compra del cliente.",)

    def _post(self, soft=True):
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
