from odoo import models, fields, api
import logging
_logger = logging.getLogger(__name__)

class SaleOrderLM(models.Model):
    _name='impsa.apu.survey.line'
    _description='Lista de Materiales de Cotización'
    #CAMPOS RELACIONALES#
    currency_id = fields.Many2one("res.currency",string="Moneda",default=lambda self: self.env.company.currency_id)
    apu_id = fields.Many2one('impsa.apu.survey',string='Cotización',ondelete='cascade')
    product_id=fields.Many2one('product.template',string='Material', domain=[('categ_id.name', 'not in', ['FABRICACION Y REPARACION', 'Acciones', 'ACCIONES'])])

    #CAMPOS DEL COTIZADOR DE MATERIALES#
    mo_hrs_lm = fields.Float(string="Tiempo MO",digits=(16, 2))
    unidad_lm = fields.Many2one('uom.uom',string='Unidad',)
    precio_unitario_lm = fields.Float(string='Precio Unitario',store=True)
    cantidad_lm = fields.Float(string="Cantidad", default=1.0)
    importe_material_lm = fields.Monetary(string="Imp. Material", compute='_compute_importe_material', store=True,currency_field="currency_id")
    importe_mo_lm = fields.Monetary(string="Imp. MO", compute='_compute_importe_mo', currency_field="currency_id")
    empleado_mo_lm = fields.Many2one('hr.department',string="Área")
    
    action_id = fields.Many2one(
        'impsa.apu.survey.actions',   # modelo al que apunta
        string='Acciones a cotizar',        # etiqueta en la vista
        required=False          # opcional
    )

    obs = fields.Text(string='Dimensiones / Observaciones')

    operational_line_id = fields.Many2one(
        'impsa.operational.record.line',
        string='Línea Operativa Origen',
        ondelete='cascade',
        index=True,
        help="Enlace técnico para sincronización automática con el levantamiento."
    )

    bom_line_id = fields.Many2one(
        'mrp.bom.line',
        string='Línea de Lista de Materiales',
        ondelete='set null',
        copy=False,
        index=True,
        help="Enlace técnico para sincronización automática con la Lista de Materiales."
    )
    
    #MÉTODOS PARA EL COMPORTAMIENTO DINÁMICO DEL COTIZADOR#
    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id:
            self.unidad_lm = self.product_id.uom_id
            self.precio_unitario_lm = self.product_id.list_price

    @api.depends('cantidad_lm','precio_unitario_lm')
    def _compute_importe_material(self):
        for line in self:
            line.importe_material_lm = line.cantidad_lm * line.precio_unitario_lm
            if line.unidad_lm.id == 4:
                line.mo_hrs_lm= line.cantidad_lm

    @api.depends('mo_hrs_lm','apu_id.costo_fijo_lm','apu_id.tipo_costo_mo','empleado_mo_lm.hourly_cost')
    def _compute_importe_mo(self):
        for line in self:
            """ if line.apu_id.tipo_costo_mo == 'costo_fijo_mo':
                line.importe_mo_lm=line.mo_hrs_lm*line.apu_id.costo_fijo_lm
                if line.unidad_lm.id == 4:
                    line.cantidad_lm=line.mo_hrs_lm """
            if line.apu_id.tipo_costo_mo == 'costo_empleado_mo':
                line.importe_mo_lm=line.mo_hrs_lm*line.empleado_mo_lm.hourly_cost
                if line.unidad_lm.id == 4:
                    line.cantidad_lm=line.mo_hrs_lm
            else:
                 line.importe_mo_lm=0
                 if line.unidad_lm.id == 4:
                    line.cantidad_lm=line.mo_hrs_lm
            
    """ @api.onchange('cantidad_lm')
    def _onchange_cantidad_lm(self):
        for record in self:
            if record.apu_id.cylinder_qty_by_group > 0:            
                record.cantidad_lm=(record.cantidad_lm*1)*record.apu_id.cylinder_qty_by_group """

    def _sync_bom_line(self):
        """Sincroniza esta línea del APU con su componente en mrp.bom.line (APU -> LdM)."""
        for line in self:
            apu = line.apu_id
            if not apu or not apu._is_manufacturing_or_repair():
                continue

            if not apu.bom_id and apu.apu_product_id:
                apu._ensure_bom()

            bom = apu.bom_id
            if not bom:
                continue

            product_variant = line.product_id.product_variant_id if line.product_id else False
            if product_variant and (line.product_id.name or '').strip().upper() == 'NO APLICA':
                product_variant = False
            if not product_variant:
                if line.bom_line_id:
                    old_bom_line = line.bom_line_id
                    line.with_context(skip_bom_sync=True).write({'bom_line_id': False})
                    old_bom_line.sudo().unlink()
                continue

            uom = line.unidad_lm or product_variant.uom_id
            vals_bom_line = {
                'bom_id': bom.id,
                'product_id': product_variant.id,
                'product_qty': line.cantidad_lm,
                'product_uom_id': uom.id,
                'apu_action_id': line.action_id.id if line.action_id else False,
            }
            if line.bom_line_id:
                line.bom_line_id.sudo().write(vals_bom_line)
            else:
                bom_line = self.env['mrp.bom.line'].sudo().create(vals_bom_line)
                line.with_context(skip_bom_sync=True).write({'bom_line_id': bom_line.id})

        # Reordenar líneas de la LdM por Acción para agrupar visualmente sin repetir el título
        boms_to_order = self.mapped('apu_id.bom_id').filtered(lambda b: b.is_apu_locked)
        for bom in boms_to_order:
            ordered = bom.bom_line_ids.sudo().sorted(
                key=lambda bl: (
                    1 if bl._is_no_aplica_product() else 0,
                    0 if bl._get_effective_apu_action() else 1,
                    (bl._get_effective_apu_action().name or '').lower() if bl._get_effective_apu_action() else '',
                    bl.id,
                )
            )
            for idx, bl in enumerate(ordered, start=1):
                new_seq = idx * 10
                if bl.sequence != new_seq:
                    bl.write({'sequence': new_seq})

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        
        if not self.env.context.get('skip_survey_sync'):
            for line in lines:
                if line.action_id and line.apu_id.group_id and not line.operational_line_id:
                    op_line = self.env['impsa.operational.record.line'].with_context(skip_apu_sync=True).create({
                        'group_id': line.apu_id.group_id.id,
                        'action_id': line.action_id.id,
                        'obs': line.obs,
                    })
                    line.with_context(skip_survey_sync=True).write({'operational_line_id': op_line.id})

        if not self.env.context.get('skip_bom_sync'):
            lines._sync_bom_line()
                    
        return lines

    def write(self, vals):
        res = super().write(vals)
        
        if ('action_id' in vals or 'obs' in vals) and not self.env.context.get('skip_survey_sync'):
            for line in self:
                if line.operational_line_id:
                    vals_to_sync = {}
                    if 'action_id' in vals:
                        vals_to_sync['action_id'] = line.action_id.id
                    if 'obs' in vals:
                        vals_to_sync['obs'] = line.obs
                    
                    if vals_to_sync:
                        line.operational_line_id.with_context(skip_apu_sync=True).write(vals_to_sync)

        if not self.env.context.get('skip_bom_sync') and any(
            k in vals for k in ('product_id', 'cantidad_lm', 'unidad_lm', 'apu_id', 'action_id')
        ):
            self._sync_bom_line()

        return res

    def unlink(self):
        op_lines = self.mapped('operational_line_id')
        bom_lines = self.mapped('bom_line_id')
        
        res = super().unlink()
        
        if op_lines and not self.env.context.get('skip_survey_sync'):
            op_lines.with_context(skip_apu_sync=True).unlink()

        if bom_lines and not self.env.context.get('skip_bom_sync'):
            bom_lines.sudo().unlink()
            
        return res