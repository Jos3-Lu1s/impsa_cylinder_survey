from odoo import models, fields, api, Command, _
from odoo.exceptions import ValidationError
from markupsafe import escape

class ApuSurvey(models.Model):
    _name = "impsa.apu.survey"
    _description = "Análisis de Precios Unitarios"
    _inherit = ["mail.thread", "mail.activity.mixin"]

    name = fields.Char(
        string="Referencia", required=True, copy=False, readonly=True, default="Nuevo"
    )

    @api.depends('name', 'lead_id.selection_type')
    @api.depends_context('impsa_show_type')
    def _compute_display_name(self):
        super()._compute_display_name()
        # En Órdenes de Trabajo el tipo se ve sin desplegar el grupo del APU.
        if not self.env.context.get('impsa_show_type'):
            return
        tipos = dict(self.env['crm.lead']._fields['selection_type']._description_selection(self.env))
        for apu in self:
            tipo = tipos.get(apu.sudo().lead_id.selection_type)
            if tipo:
                apu.display_name = f"{apu.display_name} - {tipo}"

    partner_id = fields.Many2one(
        "res.partner", string="Cliente", required=True, tracking=True, ondelete='restrict', context={'search_by_ref': True}, index=True
    )

    partner_email = fields.Char(
        related='partner_id.email',
        string="Correo del Cliente",
        readonly=True
    )

    cylinder_qty_by_group= fields.Integer(
        related='group_id.quantity',
        store=True,
        string="Cantidad de Cilindros",
        tracking=True
    )
    apu_product_id = fields.Many2one(
        'product.template', string='Cilindro a trabajar',tracking=True, ondelete='restrict', domain=[('categ_id.name', '=', 'FABRICACION Y REPARACION')]
    )

    date = fields.Date(string="Fecha", default=fields.Date.context_today, index=True)
    
    lead_id = fields.Many2one(
        'crm.lead',
        string="Oportunidad",
        ondelete='restrict'
    )
      
    lead_count = fields.Integer(
        string="Oportunidades",
        compute="_compute_lead_count"
    )

    state = fields.Selection([
        ('draft', 'Borrador'),
        ('confirmed', 'Para Cotizar'),
        ('cancel', 'Cancelado'),
    ], string='Estado', default='draft', tracking=True, copy=False, index=True)

    lm_ids = fields.One2many(
        'impsa.apu.survey.line',
        'apu_id',
        string="Registros Relacionados"
    )
    tipo_costo_mo = fields.Selection([
        ('costo_fijo_mo', 'Fijo'),
        ('costo_empleado_mo', 'Por Área')
    ], string='Costo de MO', default='costo_empleado_mo')

    currency_id = fields.Many2one(
        "res.currency",
        string="Moneda",
        default=lambda self: self.env.company.currency_id,
        ondelete='restrict'
    )

    costo_fijo_lm = fields.Monetary(
        string="Costo de Mano de Obra (Fijo)",
        currency_field="currency_id"
    )

    survey_id = fields.Many2one(
        "impsa.cylinder.survey",
        string="Levantamiento",
        ondelete="restrict",
        index=True,
        help="Levantamiento técnico origen de este APU."
    )

    group_id = fields.Many2one(
        "impsa.cylinder.group",
        string="Grupo de Cilindros",
        ondelete="restrict",
        index=True,
        help="Grupo de cilindros específico que se está costeando."
    )

    quote_ids = fields.One2many(
        'sale.order',
        'apu_id',
        string="Cotización",
    )

    bom_id = fields.Many2one(
        'mrp.bom',
        string="Lista de Materiales",
        ondelete='set null',
        copy=False,
        index=True,
    )

    cylinder_survey_count = fields.Integer(
        string="Levantamientos",
        compute="_compute_cylinder_survey_count"
    )

    quote_count = fields.Integer(
        string="Cotizacion",
        compute="_compute_quote_count"
    )

    purchase_order_ids = fields.One2many(
        'purchase.order',
        'apu_id',
        string="Órdenes de Compra",
    )

    purchase_order_count = fields.Integer(
        string="Compras",
        compute="_compute_purchase_order_count",
        compute_sudo=True,
    )

    vendor_bill_ids = fields.One2many(
        'account.move',
        'apu_id',
        string="Facturas de Proveedor",
        domain=[('move_type', '=', 'in_invoice')],
    )

    vendor_bill_count = fields.Integer(
        string="Facturas Proveedor",
        compute="_compute_vendor_bill_count",
        compute_sudo=True,
    )
    
    #Financimiento
    is_financed = fields.Boolean(string="Es financiado", default=False)
    
    porcentaje_gran_subtotal = fields.Float(
        string="Porcentaje (%)",
        digits=(16, 2),
        default=0.0,
        tracking=True
    )

    importe_porcentaje_gran_subtotal = fields.Monetary(
        string="Importe del Porcentaje",
        store=True,
        currency_field="currency_id",
        readonly=True,
        compute='_compute_totales_lm'
    )
    
    subtotal_fin = fields.Monetary(string="Subtotal", store=True, currency_field="currency_id", readonly=True, tracking=True, compute='_compute_totales_lm')
    
    #CAMPOS PARA LOS COSTOS TOTALES DE LOS MATERIALES#
    subtotal_material_lm = fields.Monetary(string="Subtotal Material", store=True, currency_field="currency_id", readonly=True, compute='_compute_totales_lm')
    costos_indirectos_material_lm = fields.Monetary(string="Costos Indirectos Material", store=True, currency_field="currency_id", readonly=True, compute='_compute_totales_lm')
    utilidad_impuestos_material_lm = fields.Monetary(string="Utilidad (A.I.) Material", store=True, currency_field="currency_id", readonly=True, compute='_compute_totales_lm')
    total_material_lm = fields.Monetary(string="Total Material", store=True, currency_field="currency_id", readonly=True, compute='_compute_totales_lm')

    #CAMPOS PARA LOS COSTOS TOTALES DE LA MANO DE OBRA#
    subtotal_mo_lm = fields.Monetary(string="Subtotal M.O.", store=True, currency_field="currency_id", readonly=True, compute='_compute_totales_lm')
    costos_indirectos_mo_lm = fields.Monetary(string="Costos Indirectos M.O.", store=True, currency_field="currency_id", readonly=True, compute='_compute_totales_lm')
    utilidad_impuestos_mo_lm = fields.Monetary(string="Utilidad (A.I.) M.O.", store=True, currency_field="currency_id", readonly=True, compute='_compute_totales_lm')
    total_mo_lm = fields.Monetary(string="Total M.O.", store=True, currency_field="currency_id", readonly=True, compute='_compute_totales_lm')

    #CAMPOS PARA LOS COSTOS TOTALES#
    gran_subtotal_lm = fields.Monetary(string="Gran Subtotal", store=True, currency_field="currency_id", readonly=True, tracking=True, compute='_compute_totales_lm')
    gran_total_lm = fields.Monetary(string="Gran Total", store=True, currency_field="currency_id", readonly=True, tracking=True, compute='_compute_totales_lm')

    porcentaje_cindirectos_material=fields.Many2one(
        'impsa.apu.survey.margins', string='Margen C. Indirectos Mat.',
        tracking=True,
         domain=[('type_cost_margin', '=', 'material'),
         ('type_profit_margin', '=', 'indirect_cost'), ]
    )
    porcentaje_utaimp_material=fields.Many2one(
        'impsa.apu.survey.margins', string='Margen Utilidad Mat.',
        tracking=True,
         domain=[('type_cost_margin', '=', 'material'),
         ('type_profit_margin', '=', 'profit_margin'),]
    )
    porcentaje_cindirectos_mo=fields.Many2one(
        'impsa.apu.survey.margins', string='Margen C. Indirectos M.O.',
        tracking=True,
         domain=[('type_cost_margin', '=', 'labour'),
         ('type_profit_margin', '=', 'indirect_cost'),]
    )
    porcentaje_utaimp_mo=fields.Many2one(
        'impsa.apu.survey.margins', string='Margen Utilidad M.O.',
        tracking=True,
         domain=[('type_cost_margin', '=', 'labour'),
         ('type_profit_margin', '=', 'profit_margin'),]
    )
    
    def _message_get_suggested_recipients(self, **kwargs):
        return []

    @api.onchange('survey_id')
    def _onchange_survey_id_domain(self):
        if not self.survey_id:
            return {'domain': {'apu_product_id': [('categ_id', '=', 'RCH')]}}
        else:
            return {'domain': {'apu_product_id': [('categ_id', '=', 'FCH')]}}

    @api.depends(
        'lm_ids.importe_material_lm', 
        'lm_ids.importe_mo_lm', 
        'costo_fijo_lm',
        'tipo_costo_mo',
        'porcentaje_cindirectos_material',
        'porcentaje_utaimp_material',
        'porcentaje_cindirectos_mo',
        'porcentaje_utaimp_mo',
        'porcentaje_gran_subtotal',
    )
    def _compute_totales_lm(self):
        for order in self:
            subtotal_material = sum(order.lm_ids.mapped('importe_material_lm'))
            subtotal_mo = sum(order.lm_ids.mapped('importe_mo_lm'))
            
            order.subtotal_material_lm = subtotal_material
            order.costos_indirectos_material_lm = subtotal_material * (order.porcentaje_cindirectos_material.percentage or 0.0)
            order.utilidad_impuestos_material_lm = subtotal_material * (order.porcentaje_utaimp_material.percentage or 0.0)
            order.total_material_lm = order.subtotal_material_lm + order.costos_indirectos_material_lm + order.utilidad_impuestos_material_lm

            order.subtotal_mo_lm = subtotal_mo
            order.costos_indirectos_mo_lm = subtotal_mo * (order.porcentaje_cindirectos_mo.percentage or 0.0)
            order.utilidad_impuestos_mo_lm = subtotal_mo * (order.porcentaje_utaimp_mo.percentage or 0.0)
            order.total_mo_lm = order.subtotal_mo_lm + order.costos_indirectos_mo_lm + order.utilidad_impuestos_mo_lm

            order.subtotal_fin = order.total_material_lm + order.total_mo_lm
            
            order.importe_porcentaje_gran_subtotal = (
                order.subtotal_fin * order.porcentaje_gran_subtotal
            )
            
            order.gran_subtotal_lm = order.subtotal_fin + order.importe_porcentaje_gran_subtotal
            order.gran_total_lm = order.gran_subtotal_lm + (order.gran_subtotal_lm*0.16)

    @api.model
    def default_get(self, fields):
        defaults = super().default_get(fields)
        try:
            if not defaults.get('porcentaje_cindirectos_material'):
                defaults['porcentaje_cindirectos_material'] = self.env.ref(
                    'impsa_cylinder_survey.apu_survey_margins_material_indirect_cost'
                ).id
            if not defaults.get('porcentaje_utaimp_material'):
                defaults['porcentaje_utaimp_material'] = self.env.ref(
                    'impsa_cylinder_survey.apu_survey_margins_material_profit'
                ).id
            if not defaults.get('porcentaje_cindirectos_mo'):
                defaults['porcentaje_cindirectos_mo'] = self.env.ref(
                    'impsa_cylinder_survey.apu_survey_margins_labour_indirect_cost'
                ).id
            if not defaults.get('porcentaje_utaimp_mo'):
                defaults['porcentaje_utaimp_mo'] = self.env.ref(
                    'impsa_cylinder_survey.apu_survey_margins_labour_profit'
                ).id
        except ValueError:
            pass
        return defaults

    def _is_manufacturing_or_repair(self):
        """Indica si el APU pertenece a una oportunidad de Fabricación o Reparación."""
        self.ensure_one()
        lead = self.lead_id or (self.survey_id and self.survey_id.lead_id)
        return bool(lead and lead.selection_type in ('manufacturing', 'repair'))

    def _ensure_bom(self):
        """Crea la Lista de Materiales (mrp.bom) si el APU es de Fabricación/Reparación,
        tiene producto y aún no tiene LdM."""
        for apu in self:
            if not apu._is_manufacturing_or_repair() or not apu.apu_product_id or apu.bom_id:
                continue
            qty = float(apu.cylinder_qty_by_group) if apu.cylinder_qty_by_group and apu.cylinder_qty_by_group > 0 else 1.0
            bom = self.env['mrp.bom'].sudo().create({
                'product_tmpl_id': apu.apu_product_id.id,
                'code': apu.name,
                'product_qty': qty,
                'product_uom_id': apu.apu_product_id.uom_id.id,
                'type': 'normal',
            })
            apu.with_context(skip_bom_sync=True).write({'bom_id': bom.id})

    def _sync_bom(self):
        """Sincroniza la cabecera del APU con su Lista de Materiales (APU -> LdM)."""
        for apu in self:
            if not apu._is_manufacturing_or_repair() or not apu.apu_product_id:
                continue
            qty = float(apu.cylinder_qty_by_group) if apu.cylinder_qty_by_group and apu.cylinder_qty_by_group > 0 else 1.0
            if not apu.bom_id:
                apu._ensure_bom()
                lines_to_sync = apu.lm_ids.filtered(lambda l: l.product_id and not l.bom_line_id)
                if lines_to_sync:
                    lines_to_sync._sync_bom_line()
            else:
                bom_vals = {}
                if apu.bom_id.product_tmpl_id.id != apu.apu_product_id.id:
                    bom_vals['product_tmpl_id'] = apu.apu_product_id.id
                    bom_vals['product_uom_id'] = apu.apu_product_id.uom_id.id
                    if apu.bom_id.product_id:
                        bom_vals['product_id'] = False
                if apu.bom_id.code != apu.name:
                    bom_vals['code'] = apu.name
                if apu.bom_id.product_qty != qty:
                    bom_vals['product_qty'] = qty
                if bom_vals:
                    apu.bom_id.sudo().write(bom_vals)
                old_no_aplica = apu.bom_id.sudo().bom_line_ids.filtered(
                    lambda bl: bl.product_id and (bl.product_id.name or '').strip().upper() == 'NO APLICA'
                )
                if old_no_aplica:
                    apu.lm_ids.filtered(lambda l: l.bom_line_id in old_no_aplica).with_context(
                        skip_bom_sync=True
                    ).write({'bom_line_id': False})
                    old_no_aplica.unlink()

    @api.model_create_multi
    def create(self, vals_list):
        manual_qtys = []
        for vals in vals_list:
            if vals.get("name", "Nuevo") == "Nuevo":
                vals["name"] = (
                    self.env["ir.sequence"].next_by_code("impsa.apu.survey")
                    or "Nuevo"
                )
            manual_qtys.append(
                vals.get("cylinder_qty_by_group") if not vals.get("group_id") else None
            )

        records = super().create(vals_list)
        for rec, manual_qty in zip(records, manual_qtys):
            if manual_qty and not rec.group_id and rec.cylinder_qty_by_group != manual_qty:
                rec.with_context(skip_bom_sync=True).write({
                    'cylinder_qty_by_group': manual_qty,
                })

        if not self.env.context.get('skip_bom_sync'):
            records._sync_bom()
        return records

    def action_to_confirmed(self):
        for record in self:
            if not record.lm_ids:
                raise ValidationError(_("Debes agregar al menos una línea en el Cotizador de Materiales."))
            
            lines_without_product = record.lm_ids.filtered(lambda l: not l.product_id)
            if lines_without_product:
                raise ValidationError(_("Todas las líneas del Cotizador de Materiales deben tener un producto seleccionado."))

            lines_without_uom = record.lm_ids.filtered(lambda l: not l.unidad_lm)
            if lines_without_uom:
                raise ValidationError(_("Todas las líneas del Cotizador de Materiales deben tener una unidad de medida seleccionada."))

            order_lines = []
            if record.cylinder_qty_by_group <= 0:
                raise ValidationError(_("Debes colocar un número mayor a 0 en el campo 'Cant. de cilindros'"))
            elif record.gran_total_lm <= 0:
                raise ValidationError(_("El APU: '%s' no puede ser cotizado con total 0, verifica tu lista de materiales") % record.name)

            qty = record.cylinder_qty_by_group or 1.0 
            unit_price = record.gran_subtotal_lm
            product_variant = record.apu_product_id.product_variant_id
            
            lead = record.lead_id or (record.survey_id and record.survey_id.lead_id)

            if not record.quote_ids:
                if not product_variant:
                    raise ValidationError(_("Debes colocar un cilindro a trabajar en el APU: %s") % record.name)
                
                order_lines.append(Command.create({
                    'product_id': product_variant.id,
                    'name': f"Reparación / Fabricación: {product_variant.name} (Ref: {record.name})",
                    'product_uom_qty': qty,
                    'price_unit': unit_price,
                }))

                so_vals = {
                    'partner_id': record.partner_id.id,
                    'opportunity_id': lead.id if lead else False,
                    'apu_id': record.id, 
                    'survey_id': record.survey_id.id,
                    'origin': record.name,  
                    'order_line': order_lines,
                }
                self.env['sale.order'].sudo().create(so_vals)
            else:
                for quote in record.quote_ids:
                    for line in quote.order_line:
                        order_lines.append(Command.update(line.id, {
                            'product_id': product_variant.id,
                            'product_uom_qty': qty,
                            'price_unit': unit_price,
                        }))

                    quote.sudo().write({'order_line': order_lines})
                
            record.write({'state': 'confirmed'})
         
    def action_cancel(self):
        """Cancela el registro"""
        for record in self:
            if not record.survey_id:
                if any(quote.state != 'draft' for quote in record.quote_ids):
                    raise ValidationError(_("No puedes cancelar el %s, ya que tiene cotizaciones fuera de estado 'Borrador'.") % record.name)
            
            record.write({'state': 'cancel'})

    def action_set_draft(self):
        """Permite regresar a borrador desde cualquier estado cancelado o APU"""
        for record in self: 
            record.write({'state': 'draft'})

    @api.depends('survey_id')
    def _compute_cylinder_survey_count(self):
        for record in self:
            record.cylinder_survey_count = 1 if record.survey_id else 0

    @api.depends('quote_ids')
    def _compute_quote_count(self):
        for record in self:
            record.quote_count = len(record.quote_ids)

    @api.depends('purchase_order_ids')
    def _compute_purchase_order_count(self):
        for record in self:
            record.purchase_order_count = len(record.sudo().purchase_order_ids)

    @api.depends('vendor_bill_ids')
    def _compute_vendor_bill_count(self):
        for record in self:
            record.vendor_bill_count = len(record.sudo().vendor_bill_ids)

    def action_view_survey(self):
        self.ensure_one()

        return {
            'type': 'ir.actions.act_window',
            'name': 'Levantamiento',
            'res_model': 'impsa.cylinder.survey',
            'view_mode': 'form',
            'res_id': self.survey_id.id,
        }
    
    def action_view_quote(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Cotizaciones',
            'res_model': 'sale.order',
            'view_mode': 'list,form',
            'domain': [('apu_id', '=', self.id)],
            'context': {
                'default_apu_id': self.id, 
                'default_survey_id': self.survey_id.id,
                'default_partner_id': self.partner_id.id
            }
        }
        
    def _compute_lead_count(self):
        for record in self:
            record.lead_count = 1 if record.lead_id else 0
            
    def action_view_lead(self):
        self.ensure_one()
    
        if not self.lead_id:
            return
    
        return {
            'type': 'ir.actions.act_window',
            'name': 'Oportunidad',
            'res_model': 'crm.lead',
            'view_mode': 'form',
            'res_id': self.lead_id.id,
        }

    def action_view_purchase_orders(self):
        self.ensure_one()
        orders = self.sudo().purchase_order_ids
        if len(orders) == 1:
            return {
                'type': 'ir.actions.act_window',
                'name': 'Orden de Compra',
                'res_model': 'purchase.order',
                'view_mode': 'form',
                'res_id': orders.id,
            }
        return {
            'type': 'ir.actions.act_window',
            'name': 'Órdenes de Compra',
            'res_model': 'purchase.order',
            'view_mode': 'list,form',
            'domain': [('apu_id', '=', self.id)],
            'context': {'default_apu_id': self.id},
        }

    def action_view_vendor_bills(self):
        self.ensure_one()
        bills = self.sudo().vendor_bill_ids
        action = self.env['ir.actions.act_window']._for_xml_id('account.action_move_in_invoice_type')
        if len(bills) == 1:
            action['views'] = [(self.env.ref('account.view_move_form').id, 'form')]
            action['res_id'] = bills.id
        else:
            action['domain'] = [('id', 'in', bills.ids)]
        action['context'] = {
            'default_move_type': 'in_invoice',
            'default_apu_id': self.id,
        }
        return action
        
    def write(self, vals):
        result = super().write(vals)

        if not self.env.context.get('skip_bom_sync') and any(
            k in vals for k in ('apu_product_id', 'cylinder_qty_by_group', 'name', 'group_id', 'state')
        ):
            self._sync_bom()

        if 'state' not in vals:
            return result
    
        mapeo_crm = {
            'confirmed': 'negotiation',
        }
    
        nuevo_state = vals['state']
    
        for apu in self:
            survey = apu.survey_id
    
            if survey:
                # Tras super().write(), los APUs hermanos ya reflejan el nuevo estado
                apus_no_cancelados = survey.sudo().apu_ids.filtered(lambda a: a.state != 'cancel')
                apus_confirmados   = survey.sudo().apu_ids.filtered(lambda a: a.state == 'confirmed')
    
                if nuevo_state == 'confirmed':
                    # Basta con que UN APU esté confirmado para mover el survey a cotización
                    survey.sudo().write({'state': 'quoted'})
    
                elif nuevo_state == 'cancel':
                    if not apus_no_cancelados:
                        # TODOS los APUs están cancelados → cancelar el levantamiento
                        survey.sudo().write({'state': 'cancel'})
                    elif not apus_confirmados:
                        # Quedan APUs activos pero ninguno confirmado → volver a 'apu'
                        survey.sudo().write({'state': 'apu'})
                    # Si todavía hay APUs confirmados, NO tocamos el survey
                    # (sigue en 'quoted' porque aún hay cotización vigente).
    
            # ── Sincronizar CRM ───────────────────────────────────────
            lead = apu.lead_id or (survey and survey.lead_id)
            if lead:
                sync_type = mapeo_crm.get(nuevo_state)
                if sync_type:
                    sync_method = getattr(lead, '_sync_stage_from_type', None)
                    if callable(sync_method):
                        sync_method(sync_type)
    
        return result
    
    @api.onchange('is_financed')
    def _onchange_is_financed(self):
        if not self.is_financed:
            self.porcentaje_gran_subtotal = 0.0


    
    def _duplicate_for_lead(self, lead, apu_product, cylinder_qty=1):
        """Crea una nueva APU en borrador copiando las líneas y márgenes de la actual,
        vinculada a la oportunidad indicada y sin arrastrar levantamiento ni cotizaciones."""
        self.ensure_one()

        if not lead.partner_id:
            raise ValidationError(_("La oportunidad seleccionada debe tener un cliente asignado."))
        if cylinder_qty <= 0:
            raise ValidationError(_("La cantidad de cilindros debe ser mayor a 0."))

        #. Copiar lineas del cotizador de materiales (sin operational_line_id del levantamiento viejo)
        line_commands = [
            Command.create({
                'action_id': line.action_id.id,
                'obs': line.obs,
                'product_id': line.product_id.id,
                'cantidad_lm': line.cantidad_lm,
                'unidad_lm': line.unidad_lm.id,
                'precio_unitario_lm': line.precio_unitario_lm,
                'mo_hrs_lm': line.mo_hrs_lm,
                'empleado_mo_lm': line.empleado_mo_lm.id,
            })
            for line in self.lm_ids
        ]

        # 2. Preparar valores de la nueva APU limpia
        apu_vals = {
            'partner_id': lead.partner_id.id,
            'lead_id': lead.id,
            'apu_product_id': apu_product.id if apu_product else False,
            'survey_id': False,
            'group_id': False,
            'state': 'draft',
            'currency_id': self.currency_id.id,
            'tipo_costo_mo': self.tipo_costo_mo,
            'costo_fijo_lm': self.costo_fijo_lm,
            'porcentaje_cindirectos_material': self.porcentaje_cindirectos_material.id,
            'porcentaje_utaimp_material': self.porcentaje_utaimp_material.id,
            'porcentaje_cindirectos_mo': self.porcentaje_cindirectos_mo.id,
            'porcentaje_utaimp_mo': self.porcentaje_utaimp_mo.id,
            'is_financed': self.is_financed,
            'porcentaje_gran_subtotal': self.porcentaje_gran_subtotal,
            'lm_ids': line_commands,
        }

        new_apu = self.with_context(skip_survey_sync=True).create(apu_vals)
        # Se escribe después de crear porque cylinder_qty_by_group es related a group_id.quantity
        new_apu.write({'cylinder_qty_by_group': cylinder_qty})

        if lead.stage_id.stage_type == 'none' and not lead.stage_id.is_won:
            lead._sync_stage_from_type('apu')
        return new_apu

    def action_open_duplicate_wizard(self):
        """ Abre la ventana para duplicar esta APU desde Ventas -> órdenes -> APU. """
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Duplicar APU'),
            'res_model': 'impsa.apu.duplicate.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_mode': 'from_apu',
                'default_source_apu_id': self.id,
                'default_cylinder_qty': self.cylinder_qty_by_group or 1,
            },
        }


class MrpBomApuInherit(models.Model):
    _inherit = 'mrp.bom'

    apu_ids = fields.One2many(
        'impsa.apu.survey',
        'bom_id',
        string='APUs Vinculados',
    )

    is_apu_locked = fields.Boolean(
        string='Controlado por APU',
        compute='_compute_is_apu_locked',
    )

    apu_actions_html = fields.Html(
        string='Acciones',
        compute='_compute_apu_actions_html',
        sanitize=False,
    )

    @api.depends('apu_ids.lm_ids.action_id', 'apu_ids.lm_ids.obs', 'apu_ids.lm_ids.product_id')
    def _compute_apu_actions_html(self):
        for bom in self:
            lines = bom.sudo().apu_ids.mapped('lm_ids').filtered(lambda l: l.action_id)
            if not lines:
                bom.apu_actions_html = False
                continue
            rows = []
            for line in lines:
                text = escape(line.action_id.name or '')
                if line.obs:
                    text = f"{text} — {escape(line.obs)}"
                rows.append(
                    f'<div class="px-3 py-2 border-bottom fst-italic">{text}</div>'
                )
            bom.apu_actions_html = (
                '<div class="mt-3">'
                '<div class="bg-200 fw-bold px-3 py-2 border-top border-bottom">Acciones</div>'
                f'{"".join(rows)}'
                '</div>'
            )

    @api.depends('apu_ids', 'apu_ids.lead_id.selection_type', 'apu_ids.survey_id.lead_id.selection_type')
    def _compute_is_apu_locked(self):
        for bom in self:
            bom.is_apu_locked = any(
                apu._is_manufacturing_or_repair() for apu in bom.sudo().apu_ids
            )



class MrpBomLineApuInherit(models.Model):
    _inherit = 'mrp.bom.line'

    apu_action_id = fields.Many2one(
        'impsa.apu.survey.actions',
        string='Acción APU',
        ondelete='set null',
        copy=False,
    )

    apu_line_ids = fields.One2many(
        'impsa.apu.survey.line',
        'bom_line_id',
        string='Líneas APU',
    )

    apu_component_display = fields.Text(
        string='Componente',
        compute='_compute_apu_component_display',
    )

    def _get_effective_apu_action(self):
        self.ensure_one()
        return self.apu_action_id or self.sudo().apu_line_ids[:1].action_id

    def _is_no_aplica_product(self):
        self.ensure_one()
        return bool(self.product_id and (self.product_id.name or '').strip().upper() == 'NO APLICA')

    @api.depends(
        'product_id',
        'apu_action_id',
        'apu_line_ids.action_id',
        'sequence',
        'bom_id.bom_line_ids.apu_action_id',
        'bom_id.bom_line_ids.sequence',
    )
    def _compute_apu_component_display(self):
        first_by_line_id = {}
        action_by_line_id = {}
        for bom in self.mapped('bom_id'):
            ordered = bom.bom_line_ids.sorted(key=lambda l: (l.sequence, l.id))
            prev_action_id = None
            for bl in ordered:
                action = bl._get_effective_apu_action()
                action_by_line_id[bl.id] = action
                if bl._is_no_aplica_product():
                    first_by_line_id[bl.id] = True
                    prev_action_id = None
                    continue
                curr_action_id = action.id if action else False
                first_by_line_id[bl.id] = bool(curr_action_id and curr_action_id != prev_action_id)
                prev_action_id = curr_action_id

        for line in self:
            prod_name = line.product_id.display_name or ''
            action = action_by_line_id.get(line.id) or line._get_effective_apu_action()
            if line._is_no_aplica_product():
                line.apu_component_display = action.name if action else ''
            elif action:
                if first_by_line_id.get(line.id):
                    line.apu_component_display = f"{action.name}\n  ↳ {prod_name}"
                else:
                    line.apu_component_display = f"  ↳ {prod_name}"
            else:
                line.apu_component_display = prod_name
