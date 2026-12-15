from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

class ApuDuplicateWizard(models.TransientModel):
    _name = 'impsa.apu.duplicate.wizard'
    _description = 'Asistente para crear o duplicar APU'

    mode = fields.Selection([
        ('from_apu', 'Desde APU'),
        ('from_crm', 'Desde CRM'),
    ], string='Modo', default='from_apu', required=True )

    crm_action = fields.Selection([
        ('new', 'Crear nueva APU'),
        ('duplicate', 'Duplicar una APU existente'),
    ], string='¿Qué deseas hacer?', default='new', required=True)

    source_apu_id = fields.Many2one(
        'impsa.apu.survey',
        string='APU a duplicar',
        domain="[('state', '=', 'confirmed')]",
    )

    available_lead_ids = fields.Many2many(
        'crm.lead',
        compute='_compute_available_lead_ids',
    )

    lead_id = fields.Many2one(
        'crm.lead',
        string='Oportunidad',
        domain="[('id', 'in', available_lead_ids)]",
    )

    lead_has_partner = fields.Boolean(
        compute='_compute_lead_has_partner',
    )

    partner_id = fields.Many2one(
        'res.partner',
        string='Cliente',
    )

    apu_product_id = fields.Many2one(
        'product.template',
        string='Cilindro a trabajar',
        domain="[('categ_id.name', '=', 'FABRICACION Y REPARACION')]",
    )

    cylinder_qty = fields.Integer(
        string='Cantidad de cilindros',
        default=1,
    )

    @api.depends('mode')
    def _compute_available_lead_ids(self):
        etapa_apu = self.env['crm.stage'].search([('stage_type', '=', 'apu')], limit=1)
        usuario_autorizado_apu = (
            not etapa_apu
            or not etapa_apu.authorized_user_ids
            or self.env.user in etapa_apu.authorized_user_ids
        )
        leads = self.env['crm.lead'].search([
            ('type', '=', 'opportunity'),
            ('selection_type', '=', 'manufacturing'),
            ('stage_id.stage_type', 'in', ('none', 'apu')),
            ('stage_id.is_won', '=', False),
            ('final_lap', '=', False),
            ('active', '=', True),
        ])
        valid_leads = leads.filtered(
            lambda l: not l.sudo().apu_survey_ids and (
                l.is_user_authorized
                if l.stage_id.stage_type == 'apu'
                else usuario_autorizado_apu
            )
        )
        for rec in self:
            rec.available_lead_ids = valid_leads

    @api.depends('lead_id', 'lead_id.partner_id')
    def _compute_lead_has_partner(self):
        for rec in self:
            rec.lead_has_partner = bool(rec.lead_id.partner_id)

    @api.onchange('lead_id')
    def _onchange_lead_id(self):
        if self.lead_id:
            self.partner_id = self.lead_id.partner_id

    @api.onchange('source_apu_id')
    def _onchange_source_apu_id(self):
        if self.source_apu_id:
            self.cylinder_qty = self.source_apu_id.cylinder_qty_by_group or 1

    def action_confirm(self):
        self.ensure_one()

        # Caso CRM -> Crear nueva APU desde cero (flujo original)
        if self.mode == 'from_crm' and self.crm_action == 'new':
            if not self.lead_id:
                raise ValidationError(_("No se encontró la oportunidad."))
            return {
                'type': 'ir.actions.act_window',
                'name': _('Nueva APU'),
                'res_model': 'impsa.apu.survey',
                'view_mode': 'form',
                'target': 'current',
                'context': {
                    'default_lead_id': self.lead_id.id,
                    'default_partner_id': self.partner_id.id if self.partner_id else False,
                },
            }

        # Caso Duplicar APU (desde Ventas -> APU o desde CRM eligiendo 'duplicate')
        if not self.source_apu_id:
            raise ValidationError(_("Debes seleccionar la APU que deseas duplicar."))
        if not self.lead_id:
            raise ValidationError(_("Debes seleccionar la oportunidad a la que irá relacionada la APU."))
        if not self.lead_id.partner_id:
            if not self.partner_id:
                raise ValidationError(_("La oportunidad no tiene cliente; selecciona un cliente para continuar."))
            self.lead_id.sudo().partner_id = self.partner_id
        if not self.apu_product_id:
            raise ValidationError(_("Debes seleccionar el cilindro a trabajar."))
        if self.cylinder_qty <= 0:
            raise ValidationError(_("La cantidad de cilindros debe ser mayor a 0."))

        new_apu = self.source_apu_id._duplicate_for_lead(
            lead=self.lead_id,
            apu_product=self.apu_product_id,
            cylinder_qty=self.cylinder_qty,
        )

        return {
            'type': 'ir.actions.act_window',
            'name': _('APU'),
            'res_model': 'impsa.apu.survey',
            'res_id': new_apu.id,
            'view_mode': 'form',
            'target': 'current',
        }

