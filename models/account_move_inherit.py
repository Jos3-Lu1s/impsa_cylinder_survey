from odoo import models, fields, api
from odoo.exceptions import ValidationError

class AccountMoveInherit(models.Model):
    _inherit = 'account.move'

    supplier_number = fields.Char(string="Número de proveedor", compute='_compute_supplier_number', store=True, readonly=True, copy=False, tracking=True, help="Se toma del Número de proveedor del cliente. Para cambiarlo, edite el contacto.",)
    customer_po = fields.Char(string="Orden de compra", copy=False, tracking=True, help="Número de la orden de compra del cliente.",)
    survey_id = fields.Many2one('impsa.cylinder.survey', string="Orden de Trabajo", domain=[('state', '=', 'confirmed')], ondelete='set null', index=True, copy=False, tracking=True,)
    cylinder_survey_count = fields.Integer(string="Cantidad de Órdenes de Trabajo", compute='_compute_cylinder_survey_count', compute_sudo=True,)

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
        """Conserva la Orden de Trabajo de la factura y avisa si la
        Orden de Compra elegida tiene una diferente."""
        # 1. Antes: lo que hay ahora y lo que trae la compra
        previous_survey = self.survey_id
        purchase = self.purchase_vendor_bill_id.purchase_order_id or self.purchase_id
        new_survey = purchase.sudo().survey_id

        # 2. Autocompletado original de Odoo
        res = super()._onchange_purchase_auto_complete()

        # 3. Después: si son distintas, se conserva la anterior y se avisa
        if previous_survey and new_survey and previous_survey != new_survey:
            self.survey_id = previous_survey
            return {
                'warning': {
                    'title': "Orden de Trabajo diferente",
                    'message': (
                        "Está autocompletando con la Orden de Compra %s, "
                        "que pertenece a la Orden de Trabajo %s.\n\n"
                        "Esta factura tiene la Orden de Trabajo %s, que se conservará.\n\n"
                        "Si no era su intención, use Descartar o elimine las líneas agregadas."
                    ) % (purchase.name, new_survey.display_name, previous_survey.display_name),
                }
            }
        return res

    
    @api.onchange('survey_id')
    def _onchange_survey_id_check_purchase(self):
        """Avisa si la Orden de Trabajo elegida no coincide con la de
        las Órdenes de Compra de las líneas de la factura."""
        if not self.survey_id or self.move_type != 'in_invoice':
            return
        purchases = self.invoice_line_ids.purchase_line_id.order_id
        purchase_surveys = purchases.sudo().survey_id
        if purchase_surveys and self.survey_id not in purchase_surveys:
            return {
                'warning': {
                    'title': "Orden de Trabajo diferente",
                    'message': (
                        "La Orden de Trabajo %s no coincide con la de las Órdenes de Compra "
                        "de esta factura (%s).\n\n"
                        "Si no era su intención, vuelva a seleccionar la Orden de Trabajo anterior "
                        "o use Descartar."
                    ) % (self.survey_id.display_name, ", ".join(purchase_surveys.mapped('display_name'))),
                }
            }

    @api.depends('survey_id')
    def _compute_cylinder_survey_count(self):
        for move in self:
            move.cylinder_survey_count = 1 if move.survey_id else 0

    def action_view_survey(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Orden de Trabajo',
            'res_model': 'impsa.cylinder.survey',
            'view_mode': 'form',
            'res_id': self.survey_id.id,
        }
