from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class SaleTempProductWizard(models.TransientModel):
    _name = 'impsa.sale.temp.product.wizard'
    _description = "Convertir líneas temporales en productos"

    order_id = fields.Many2one('sale.order', required=True, readonly=True)
    line_ids = fields.One2many('impsa.sale.temp.product.wizard.line', 'wizard_id')

    @api.model
    def _action_open_for_order(self, order):
        """Crea el asistente con una fila por línea temporal y devuelve la acción."""
        temp_lines = order.order_line.filtered('is_temp_product')
        wizard = self.create({
            'order_id': order.id,
            'line_ids': [
                fields.Command.create(self.env['impsa.sale.temp.product.wizard.line']._prepare_from_sale_line(line))
                for line in temp_lines
            ],
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _("Productos temporales"),
            'res_model': self._name,
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
            'context': self.env.context,
        }

    def _check_lines(self):
        # Se validan aquí porque las filas nacen sin estos datos
        incomplete = self.line_ids.filtered(
            lambda r: not (r.default_code or '').strip() or not r.categ_id or not r.unspsc_code_id
        )
        if incomplete:
            raise ValidationError(_(
                "Completa código interno, categoría y clave SAT en: %s",
                ", ".join(incomplete.mapped('name')),
            ))
        codes = self.line_ids.mapped('default_code')
        duplicated = {code for code in codes if codes.count(code) > 1}
        if duplicated:
            raise ValidationError(_(
                "Hay varias líneas con el mismo código interno: %s", ", ".join(sorted(duplicated))
            ))
        placeholder_code = self.env['product.template']._get_temp_placeholder().default_code
        for row in self.line_ids:
            if placeholder_code and row.default_code == placeholder_code:
                raise ValidationError(_(
                    "El código %s está reservado para el producto comodín.", placeholder_code
                ))
            if not row.existing_product_id:
                continue
            if not row.resolution:
                raise ValidationError(_(
                    "El código %(code)s ya existe en %(product)s. Elige si usas el existente o creas uno nuevo.",
                    code=row.default_code, product=row.existing_product_id.display_name,
                ))
            if row.resolution == 'create':
                raise ValidationError(_(
                    "El código %(code)s ya existe en %(product)s. Cambia el código para crear un producto nuevo.",
                    code=row.default_code, product=row.existing_product_id.display_name,
                ))

    def action_convert_and_confirm(self):
        self.ensure_one()
        self._check_lines()
        for row in self.line_ids:
            row._apply_to_sale_line()
        result = self.order_id.with_context(impsa_temp_converted=True).action_confirm()
        if isinstance(result, dict):
            return result
        return {'type': 'ir.actions.act_window_close'}


class SaleTempProductWizardLine(models.TransientModel):
    _name = 'impsa.sale.temp.product.wizard.line'
    _description = "Línea temporal a convertir en producto"

    wizard_id = fields.Many2one('impsa.sale.temp.product.wizard', required=True, ondelete='cascade')
    sale_line_id = fields.Many2one('sale.order.line', string="Línea", required=True, readonly=True)
    default_code = fields.Char(string="Código interno")
    name = fields.Char(string="Nombre", required=True)
    product_kind = fields.Selection(
        [('goods', 'Bien'), ('service', 'Servicio')],
        string="Tipo", required=True, default='goods',
    )
    categ_id = fields.Many2one('product.category', string="Categoría")
    unspsc_code_id = fields.Many2one(
        'product.unspsc.code', string="Clave SAT",
        domain=[('applies_to', '=', 'product')],
    )
    existing_product_id = fields.Many2one(
        'product.product', string="Producto existente",
        compute='_compute_existing_product_id',
    )
    resolution = fields.Selection(
        [('create', 'Crear nuevo'), ('use_existing', 'Usar existente')],
        string="Acción",
    )

    @api.onchange('categ_id')
    def _onchange_categ_id_unspsc_code(self):
        code = self.categ_id._get_unspsc_code() if self.categ_id else False
        if code:
            self.unspsc_code_id = code

    @api.model
    def _prepare_from_sale_line(self, line):
        parsed = line._parse_temp_product_name()
        return {
            'sale_line_id': line.id,
            'default_code': parsed['default_code'],
            'name': parsed['name'],
        }

    @api.depends('default_code')
    def _compute_existing_product_id(self):
        placeholder = self.env['product.template']._get_temp_placeholder()
        for row in self:
            code = (row.default_code or '').strip()
            row.existing_product_id = code and self.env['product.product'].search([
                ('default_code', '=', code),
                ('product_tmpl_id', '!=', placeholder.id),
            ], limit=1)

    def _create_product(self):
        self.ensure_one()
        line = self.sale_line_id
        template = self.env['product.template'].sudo().create({
            'name': self.name,
            'default_code': self.default_code.strip(),
            'type': 'consu' if self.product_kind == 'goods' else 'service',
            'is_storable': False,
            'categ_id': self.categ_id.id,
            'unspsc_code_id': self.unspsc_code_id.id,
            'list_price': line.price_unit,
            'taxes_id': [fields.Command.set(line.tax_ids.ids)],
            'uom_id': line.product_uom_id.id,
            'sale_ok': True,
            'purchase_ok': True,
        })
        return template.product_variant_id

    def _apply_to_sale_line(self):
        self.ensure_one()
        line = self.sale_line_id
        if self.existing_product_id and self.resolution == 'use_existing':
            product = self.existing_product_id
        else:
            product = self._create_product()
        # Un solo write para que los computes nativos no pisen lo cotizado
        line.write({
            'product_id': product.id,
            'name': line.name,
            'price_unit': line.price_unit,
            'tax_ids': [fields.Command.set(line.tax_ids.ids)],
            'product_uom_id': line.product_uom_id.id,
            'discount': line.discount,
        })
