from odoo import api, fields, models
from odoo.exceptions import ValidationError

class StockLandedCostInherit(models.Model):
    _inherit = 'stock.landed.cost'

    port_of_entry = fields.Char(string="Puerto de Entrada", copy=False, tracking=True, help="Aduana y sección por la que entró la mercancía, como aparece en el pedimento. Ejemplo: 240 NUEVO LAREDO.",)

    @api.constrains('l10n_mx_edi_customs_number', 'port_of_entry')
    def _check_port_of_entry(self):
        for cost in self:
            if cost.l10n_mx_edi_customs_number and not (cost.port_of_entry or '').strip():
                raise ValidationError(
                    "Falta capturar el Puerto de entrada del pedimento %s." % cost.l10n_mx_edi_customs_number
                )