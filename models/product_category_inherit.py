from odoo import api, fields, models


class ProductCategoryInherit(models.Model):
    _inherit = 'product.category'

    unspsc_code_id = fields.Many2one(
        'product.unspsc.code', string="Clave SAT de productos",
        domain=[('applies_to', '=', 'product')],
        help="Clave de producto SAT que se asigna en automático a los productos de esta categoría "
             "y de sus subcategorías que no tengan una propia.",
    )

    def _get_unspsc_code(self):
        """Clave SAT de la categoría o, si no tiene, la de la categoría padre más cercana."""
        self.ensure_one()
        categ = self
        while categ and not categ.unspsc_code_id:
            categ = categ.parent_id
        return categ.unspsc_code_id

    def action_apply_unspsc_code(self):
        """Pone la clave SAT de la categoría a todos sus productos y los de sus subcategorías."""
        for categ in self:
            products = self.env['product.template'].with_context(active_test=False).search(
                [('categ_id', 'child_of', categ.id)])
            for product in products:
                code = product.categ_id._get_unspsc_code()
                if code and product.unspsc_code_id != code:
                    product.unspsc_code_id = code
        return True


class ProductTemplateUnspscInherit(models.Model):
    _inherit = 'product.template'

    @api.onchange('categ_id')
    def _onchange_categ_id_unspsc_code(self):
        code = self.categ_id._get_unspsc_code() if self.categ_id else False
        if code:
            self.unspsc_code_id = code

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('unspsc_code_id') and vals.get('categ_id'):
                code = self.env['product.category'].browse(vals['categ_id'])._get_unspsc_code()
                if code:
                    vals['unspsc_code_id'] = code.id
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('categ_id') and 'unspsc_code_id' not in vals:
            code = self.env['product.category'].browse(vals['categ_id'])._get_unspsc_code()
            if code:
                vals = dict(vals, unspsc_code_id=code.id)
        return super().write(vals)
