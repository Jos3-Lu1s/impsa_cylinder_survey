from odoo import _, api, models
from odoo.exceptions import UserError, ValidationError


class ProductProductInherit(models.Model):
    _inherit = 'product.product'

    def _get_temp_placeholder_variants(self):
        return self.env['product.template']._get_temp_placeholder().with_context(
            active_test=False
        ).product_variant_ids

    @api.ondelete(at_uninstall=False)
    def _unlink_except_temp_placeholder(self):
        if self & self._get_temp_placeholder_variants():
            raise UserError(_("El producto comodín de líneas temporales no se puede eliminar."))

    def write(self, vals):
        if 'active' in vals and not vals['active'] and self & self._get_temp_placeholder_variants():
            raise UserError(_("El producto comodín de líneas temporales no se puede archivar."))
        return super().write(vals)

    @api.model
    def name_create(self, name):
        if not self.env.context.get('default_categ_id'):
            raise ValidationError(_("Debes seleccionar una categoría para crear el producto."))
        return super().name_create(name)
