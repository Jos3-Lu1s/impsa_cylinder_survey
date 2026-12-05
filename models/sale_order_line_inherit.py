import json
import re
from odoo import models, fields, api, _
from datetime import date
from odoo.exceptions import ValidationError

TEMP_TITLE_RE = re.compile(r'^\[([^\]]+)\]\s*(.+)$')


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    product_template_domain = fields.Char(
        compute='_compute_product_template_domain',
        store=False,
    )
    is_temp_product = fields.Boolean(
        string="Producto temporal",
        compute='_compute_is_temp_product',
    )

    @api.model
    def _get_temp_placeholder_variant(self):
        return self.env['product.template']._get_temp_placeholder().product_variant_id

    @api.model
    def default_get(self, fields):
        res = super().default_get(fields)
        if self.env.context.get('impsa_temp_line') and 'product_id' in fields:
            placeholder = self._get_temp_placeholder_variant()
            if placeholder:
                res['product_id'] = placeholder.id
        return res

    @api.depends('product_id')
    def _compute_is_temp_product(self):
        placeholder = self._get_temp_placeholder_variant()
        for line in self:
            line.is_temp_product = bool(placeholder) and line.product_id == placeholder

    @api.depends('product_id', 'linked_line_id', 'linked_line_ids')
    def _compute_name(self):
        # En líneas temporales el usuario captura título y descripción a mano
        temp_lines = self.filtered('is_temp_product')
        super(SaleOrderLine, self - temp_lines)._compute_name()

    def _parse_temp_product_name(self):
        """Separa el título (primera línea de name) en código y nombre."""
        self.ensure_one()
        title = (self.name or '').split('\n', 1)[0].strip()
        match = TEMP_TITLE_RE.match(title)
        return {
            'default_code': match.group(1).strip() if match else False,
            'name': match.group(2).strip() if match else title,
        }

    def _get_report_is_optional(self):
        self.ensure_one()
        if self.display_type == 'line_section':
            return self.is_optional
        if self.display_type == 'line_subsection':
            return self.is_optional or self.parent_id.is_optional
        return self._is_line_optional()

    @api.depends('order_id.pricelist_id')
    def _compute_product_template_domain(self):
        placeholder = self.env['product.template']._get_temp_placeholder()
        for line in self:
            pricelist = line.order_id.pricelist_id
            if pricelist:
                # Buscar los IDs directamente en product.pricelist.item
                template_ids = self.env['product.pricelist.item'].search([
                    ('pricelist_id', '=', pricelist.id),
                    ('product_tmpl_id', '!=', False),
                ]).mapped('product_tmpl_id').ids
                if placeholder:
                    template_ids.append(placeholder.id)

                line.product_template_domain = json.dumps([
                    ('id', 'in', template_ids)
                ])
            else:
                line.product_template_domain = json.dumps([])
    
    @api.onchange('product_template_id','product_uom_qty','product_uom_id','price_unit','tax_ids',)
    def _onchange_order_line(self):
        for line in self:
            apu_related=line.order_id.sudo().apu_id
            if apu_related:
                raise ValidationError(f"No puede cambiar las lineas de orden de venta si cuenta con un APU relacionado. \n Por favor dirigete al {apu_related.name} correspondiente si desea aplicar algún ajuste.")
