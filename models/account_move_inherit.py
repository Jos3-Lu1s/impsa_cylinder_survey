from odoo import models, fields, api
from odoo.exceptions import ValidationError

class AccountMoveInherit(models.Model):
    _inherit = 'account.move'

    supplier_number = fields.Char(string="Número de proveedor", compute='_compute_supplier_number', store=True, readonly=True, copy=False, tracking=True, help="Se toma del Número de proveedor del cliente. Para cambiarlo, edite el contacto.",)
    customer_po = fields.Char(string="Orden de compra", copy=False, tracking=True, help="Número de la orden de compra del cliente.",)
    apu_id = fields.Many2one('impsa.apu.survey', string="APU / Orden de Fabricación", ondelete='set null', index=True, copy=False, tracking=True,)
    apu_count = fields.Integer(string="Cantidad de APU", compute='_compute_apu_count', compute_sudo=True,)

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

    @api.depends('partner_id.commercial_partner_id.supplier_number', 'state', 'move_type')
    def _compute_supplier_number(self):
        for move in self:
            if move.state == 'draft' and move.move_type == 'out_invoice':
                move.supplier_number = move.partner_id.commercial_partner_id.supplier_number
            else:
                move.supplier_number = move.supplier_number

    @api.onchange('partner_id')
    def _onchange_partner_id_supplier_number(self):
        if self.env.context.get('import_file'):
            return
        if self.env.user.has_group('impsa_cylinder_survey.group_invoice_without_supplier_number'):
            return
        partner = self.partner_id.commercial_partner_id
        if self.move_type == 'out_invoice' and partner and not partner.supplier_number:
            return {
                'warning': {
                    'title': "Falta el Número de proveedor",
                    'message': (
                        "El cliente %s no tiene Número de proveedor en su contacto.\n\n"
                        "Puede seguir capturando la factura, pero no se podrá confirmar "
                        "hasta que se capture en la ficha del contacto."
                    ) % partner.display_name,
                }
            }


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
            errors = []
            if not move.supplier_number and not self.env.user.has_group('impsa_cylinder_survey.group_invoice_without_supplier_number'):
                errors.append("El cliente %s no tiene Número de proveedor. " "Captúrelo en la ficha del contacto." % move.partner_id.commercial_partner_id.display_name)
            if not move.customer_po and not self.env.user.has_group('impsa_cylinder_survey.group_invoice_without_customer_po'):
                errors.append("Falta capturar la Orden de compra")
            if errors:
                raise ValidationError(
                    "No se puede confirmar la factura. \n\n" + "\n".join(errors)
                )
        return super()._post(soft=soft)


    @api.onchange('purchase_vendor_bill_id', 'purchase_id')
    def _onchange_purchase_auto_complete(self):
        """Conserva la APU / Orden de Fabricación de la factura y avisa si la
        Orden de Compra elegida tiene una diferente."""
    
        previous_apu = self.apu_id
        purchase = self.purchase_vendor_bill_id.purchase_order_id or self.purchase_id
        new_apu = purchase.sudo().apu_id

        res = super()._onchange_purchase_auto_complete()

        if previous_apu and new_apu and previous_apu != new_apu:
            self.apu_id = previous_apu
            new_label = new_apu.with_context(display_apu_with_mo=True).display_name
            prev_label = previous_apu.with_context(display_apu_with_mo=True).display_name
            return {
                'warning': {
                    'title': "APU / Orden de Fabricación diferente",
                    'message': (
                        "Está autocompletando con la Orden de Compra %s, "
                        "que pertenece a la APU / Orden de Fabricación %s.\n\n"
                        "Esta factura tiene la APU / Orden de Fabricación %s, que se conservará.\n\n"
                        "Si no era su intención, use Descartar o elimine las líneas agregadas."
                    ) % (purchase.name, new_label, prev_label),
                }
            }
        if not self.apu_id and new_apu:
            self.apu_id = new_apu
        return res

    
    @api.onchange('apu_id')
    def _onchange_apu_id_check_purchase(self):
        """Avisa si la APU / Orden de Fabricación elegida no coincide con la de
        las Órdenes de Compra de las líneas de la factura."""
        if not self.apu_id or self.move_type != 'in_invoice':
            return
        purchases = self.invoice_line_ids.purchase_line_id.order_id
        purchase_apus = purchases.sudo().apu_id
        if purchase_apus and self.apu_id not in purchase_apus:
            current_label = self.apu_id.with_context(display_apu_with_mo=True).display_name
            purchase_labels = ", ".join(
                purchase_apus.with_context(display_apu_with_mo=True).mapped('display_name')
            )
            return {
                'warning': {
                    'title': "APU / Orden de Fabricación diferente",
                    'message': (
                        "La APU / Orden de Fabricación %s no coincide con la de las Órdenes de Compra "
                        "de esta factura (%s).\n\n"
                        "Si no era su intención, vuelva a seleccionar la APU / Orden de Fabricación anterior "
                        "o use Descartar."
                    ) % (current_label, purchase_labels),
                }
            }

    @api.depends('apu_id')
    def _compute_apu_count(self):
        for move in self:
            move.apu_count = 1 if move.sudo().apu_id else 0

    def action_view_apu(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'APU',
            'res_model': 'impsa.apu.survey',
            'view_mode': 'form',
            'res_id': self.apu_id.id,
        }
