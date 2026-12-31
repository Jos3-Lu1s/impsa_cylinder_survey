from odoo import Command, _, api, fields, models
from odoo.exceptions import ValidationError


class ProductCategoryInherit(models.Model):
    _inherit = 'product.category'

    unspsc_code_id = fields.Many2one(
        'product.unspsc.code', string="Clave SAT de productos",
        domain=[('applies_to', '=', 'product')],
        help="Clave de producto SAT que se asigna en automático a los productos de esta categoría "
             "y de sus subcategorías que no tengan una propia.",
    )
    default_is_all = fields.Boolean(string="Todos")  # Conservado solo para compatibilidad al actualizar vistas
    default_is_goods = fields.Boolean(
        string="Bienes",
        help="Marca automáticamente el producto como Bienes al asignar esta categoría.",
    )
    default_is_storable = fields.Boolean(
        string="Rastreo de inventario",
        help="Activa automáticamente el Rastreo de inventario al asignar esta categoría.",
    )

    def _requires_mto_route(self):
        self.ensure_one()
        return bool(self.default_is_goods and self.default_is_storable)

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

    impsa_mto_warning = fields.Boolean(
        string="Requiere ruta MTO",
        compute='_compute_impsa_mto_warning',
    )
    impsa_auto_enable_mto = fields.Boolean(
        string="Activar MTO automáticamente",
        default=False,
        copy=False,
    )

    def _get_mto_route(self):
        mto_route = self.env.ref('stock.route_warehouse0_mto', raise_if_not_found=False)
        if mto_route and mto_route.active:
            return mto_route
        return self.env['stock.route'].search([
            ('product_selectable', '=', True),
            '|', '|',
            ('name', 'ilike', 'mto'),
            ('name', 'ilike', 'sobre pedido'),
            ('name', 'ilike', 'make to order'),
        ], limit=1)

    def _has_mto_route(self):
        self.ensure_one()
        mto_route = self.env.ref('stock.route_warehouse0_mto', raise_if_not_found=False)
        if mto_route and mto_route in self.route_ids:
            return True
        return any(
            any(kw in (route.name or '').lower() for kw in ('mto', 'sobre pedido', 'make to order'))
            for route in self.route_ids
        )

    @api.depends('categ_id', 'categ_id.default_is_goods', 'categ_id.default_is_storable', 'route_ids')
    def _compute_impsa_mto_warning(self):
        for tmpl in self:
            tmpl.impsa_mto_warning = bool(
                tmpl.categ_id
                and tmpl.categ_id._requires_mto_route()
                and not tmpl._has_mto_route()
            )

    @api.onchange('impsa_auto_enable_mto')
    def _onchange_impsa_auto_enable_mto(self):
        if self.impsa_auto_enable_mto:
            mto_route = self._get_mto_route()
            if mto_route and mto_route not in self.route_ids:
                self.route_ids = [Command.link(mto_route.id)]
            self.impsa_auto_enable_mto = False

    @api.onchange('categ_id')
    def _onchange_categ_id_unspsc_code(self):
        if not self.categ_id:
            return
        code = self.categ_id._get_unspsc_code()
        if code:
            self.unspsc_code_id = code

        if self.categ_id.default_is_goods or self.categ_id.default_is_storable:
            self.type = 'consu'
        if self.categ_id.default_is_storable:
            self.is_storable = True

    @api.onchange('route_ids')
    def _onchange_route_ids_sync_mto_flags(self):
        if self.categ_id and self.categ_id._requires_mto_route() and self._has_mto_route():
            self.type = 'consu'
            self.is_storable = True

    @api.constrains('categ_id', 'route_ids', 'type', 'is_storable')
    def _check_mto_route_required(self):
        placeholder = self.env.ref('impsa_cylinder_survey.product_temp_placeholder', raise_if_not_found=False)
        for tmpl in self:
            if placeholder and tmpl == placeholder:
                continue
            if tmpl.categ_id and tmpl.categ_id._requires_mto_route():
                missing = []
                if tmpl.type != 'consu':
                    missing.append(_('Tipo de producto: Bienes'))
                if not tmpl.is_storable:
                    missing.append(_('Rastreo de inventario'))
                if not tmpl._has_mto_route():
                    missing.append(_('Ruta "Reabastecer sobre pedido (MTO)" en la pestaña Inventario'))
                if missing:
                    raise ValidationError(_(
                        'No puedes guardar el producto "%(product)s" con la categoría "%(categ)s" '
                        'porque requiere tener activado:\n- %(missing)s'
                    ) % {
                        'product': tmpl.name or '',
                        'categ': tmpl.categ_id.display_name,
                        'missing': '\n- '.join(missing),
                    })

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('categ_id'):
                categ = self.env['product.category'].browse(vals['categ_id'])
                if not vals.get('unspsc_code_id'):
                    code = categ._get_unspsc_code()
                    if code:
                        vals['unspsc_code_id'] = code.id
                if (categ.default_is_goods or categ.default_is_storable) and 'type' not in vals:
                    vals['type'] = 'consu'
                if categ.default_is_storable and 'is_storable' not in vals:
                    vals['is_storable'] = True
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('categ_id'):
            categ = self.env['product.category'].browse(vals['categ_id'])
            extra = {}
            if 'unspsc_code_id' not in vals:
                code = categ._get_unspsc_code()
                if code:
                    extra['unspsc_code_id'] = code.id
            if (categ.default_is_goods or categ.default_is_storable) and 'type' not in vals:
                extra['type'] = 'consu'
            if categ.default_is_storable and 'is_storable' not in vals:
                extra['is_storable'] = True
            if extra:
                vals = dict(vals, **extra)
        return super().write(vals)
