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

    
    # validacion para que no se pueda validar un landed cost si no tiene el puerto de entrada y el pedimento solo si es primer costo en destino
    def button_validate(self):
        for cost in self:
            if cost.l10n_mx_edi_customs_number:
                continue
            foreign_pickings = cost.picking_ids.filtered(
                lambda p: p.partner_id.commercial_partner_id.country_id.code not in (False, 'MX')
            )
            if not foreign_pickings:
                continue
            previous = self.search([
                ('id', '!=', cost.id),
                ('state', '=', 'done'),
                ('l10n_mx_edi_customs_number', '!=', False),
                ('picking_ids', 'in', foreign_pickings.ids),
            ], limit=1)
            if not previous:
                raise ValidationError(
                    "Falta capturar el número de pedimento. Es el primer coste en destino de una recepción de proveedor extranjero: %s." % ", ".join(foreign_pickings.mapped('name'))
                )
        return super().button_validate()    