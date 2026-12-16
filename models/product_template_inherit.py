from odoo import _, api, models
from odoo.exceptions import UserError, ValidationError

PLACEHOLDER_XMLID = 'impsa_cylinder_survey.product_temp_placeholder'


class ProductTemplateInherit(models.Model):
    _inherit = 'product.template'

    def _get_temp_placeholder(self):
        return self.env.ref(PLACEHOLDER_XMLID, raise_if_not_found=False) or self.browse()

    @api.ondelete(at_uninstall=False)
    def _unlink_except_temp_placeholder(self):
        if self._get_temp_placeholder() in self:
            raise UserError(_("El producto comodín de líneas temporales no se puede eliminar."))

    def write(self, vals):
        placeholder = self._get_temp_placeholder()
        if placeholder and placeholder in self:
            blocked = (
                ('active' in vals and not vals['active'])
                or ('sale_ok' in vals and not vals['sale_ok'])
                or ('type' in vals and vals['type'] != placeholder.type)
                or ('company_id' in vals and (vals['company_id'] or False) != placeholder.company_id.id)
            )
            if blocked:
                raise UserError(_(
                    "El producto comodín de líneas temporales no se puede archivar, "
                    "dejar de vender ni cambiar de tipo o empresa."
                ))
        return super().write(vals)

    @api.model
    def name_create(self, name):
        if not self.env.context.get('default_categ_id'):
            raise ValidationError(_("Debes seleccionar una categoría para crear el producto."))
        return super().name_create(name)
