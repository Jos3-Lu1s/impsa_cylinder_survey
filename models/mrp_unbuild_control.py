import copy
from lxml import etree

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError
from odoo.tools.float_utils import float_compare, float_is_zero
from odoo.tools.misc import clean_context


class MrpProductionUnbuildControl(models.Model):
    _inherit = 'mrp.production'

    unbuilt_qty = fields.Float(
        string='Cantidad Desmantelada',
        compute='_compute_unbuild_quantities',
    )

    remaining_unbuild_qty = fields.Float(
        string='Disponible para Desmantelar',
        compute='_compute_unbuild_quantities',
    )

    impsa_mo_status = fields.Selection([
        ('active', 'Activa'),
        ('unbuilt', 'Desmantelada (Cancelada)'),
        ('cancel', 'Cancelada'),
    ], string='Estatus', compute='_compute_impsa_mo_status')

    apu_id = fields.Many2one(
        'impsa.apu.survey',
        string='APU',
        compute='_compute_apu_info',
    )

    is_apu_mo = fields.Boolean(
        string='Fabricación de APU',
        compute='_compute_apu_info',
    )

    apu_selection_type = fields.Selection([
        ('manufacturing', 'Fabricación'),
        ('repair', 'Reparación'),
        ('material', 'Material de línea'),
    ], string='Tipo de Cilindro', compute='_compute_apu_info')

    apu_actions_html = fields.Html(
        string='Acciones',
        related='bom_id.apu_actions_html',
        readonly=True,
    )

    apu_action_line_ids = fields.One2many(
        'impsa.mo.action.line',
        'production_id',
        string='Acciones',
    )

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for mo in records:
            if mo.is_apu_mo and mo.apu_id and not mo.apu_action_line_ids:
                action_lines = mo.apu_id.sudo().lm_ids.filtered(lambda l: l.action_id)
                if action_lines:
                    self.env['impsa.mo.action.line'].sudo().create([
                        {
                            'production_id': mo.id,
                            'sequence': idx * 10,
                            'action_id': line.action_id.id,
                            'obs': line.obs or False,
                        }
                        for idx, line in enumerate(action_lines, start=1)
                    ])
        return records

    # APU al que pertenece la orden; almacenado para poder agrupar por APU en el menú Manufacturas.
    impsa_apu_id = fields.Many2one(
        'impsa.apu.survey',
        string='APU',
        compute='_compute_impsa_apu_id',
        compute_sudo=True,
        store=True,
        index=True,
    )

    impsa_survey_id = fields.Many2one(
        'impsa.cylinder.survey',
        string='Levantamiento',
        related='impsa_apu_id.survey_id',
    )

    # Texto para la lista: las fabricaciones no llevan levantamiento.
    impsa_survey_label = fields.Char(
        string='Levantamiento',
        compute='_compute_impsa_survey_label',
        compute_sudo=True,
    )

    @api.depends('impsa_apu_id.survey_id')
    def _compute_impsa_survey_label(self):
        for mo in self:
            mo.impsa_survey_label = mo.impsa_apu_id.survey_id.display_name or 'N/A'

    impsa_cylinder_type = fields.Selection(
        related='impsa_apu_id.lead_id.selection_type',
        string='Tipo de cilindro',
    )

    @api.depends('bom_id.apu_ids', 'origin')
    def _compute_impsa_apu_id(self):
        Apu = self.env['impsa.apu.survey'].sudo()
        Sale = self.env['sale.order'].sudo()
        for mo in self:
            apu = mo.bom_id.sudo().apu_ids[:1]
            if not apu and mo.origin:
                # Órdenes capturadas a mano con la venta o el APU como origen.
                apu = (
                    Sale.search([('name', '=', mo.origin), ('apu_id', '!=', False)], limit=1).apu_id
                    or Apu.search([('name', '=', mo.origin)], limit=1)
                )
            mo.impsa_apu_id = apu

    @api.depends(
        'bom_id',
        'bom_id.apu_ids',
        'bom_id.is_apu_locked',
        'bom_id.apu_ids.lead_id.selection_type',
        'bom_id.apu_ids.survey_id.lead_id.selection_type',
        'impsa_apu_id',
    )
    def _compute_apu_info(self):
        for mo in self:
            bom = mo.sudo().bom_id
            apu = (bom.apu_ids[:1] if bom and bom.apu_ids else self.env['impsa.apu.survey']) or mo.sudo().impsa_apu_id
            mo.apu_id = apu.id if apu else False
            mo.is_apu_mo = bool((bom and bom.is_apu_locked) or (apu and apu._is_manufacturing_or_repair()))
            lead = (apu.lead_id or (apu.survey_id and apu.survey_id.lead_id)) if apu else False
            mo.apu_selection_type = lead.selection_type if lead else False

    @api.depends('qty_produced', 'unbuild_ids.state', 'unbuild_ids.product_qty', 'state')
    def _compute_unbuild_quantities(self):
        for mo in self:
            done_unbuilds = mo.unbuild_ids.filtered(lambda u: u.state == 'done')
            unbuilt = sum(done_unbuilds.mapped('product_qty'))
            mo.unbuilt_qty = unbuilt
            if mo.state == 'done':
                mo.remaining_unbuild_qty = max(mo.qty_produced - unbuilt, 0.0)
            else:
                mo.remaining_unbuild_qty = 0.0

    @api.depends('state', 'qty_produced', 'unbuild_ids.state', 'unbuild_ids.product_qty')
    def _compute_impsa_mo_status(self):
        for mo in self:
            rounding = mo.product_uom_id.rounding or 0.0001
            if mo.state == 'cancel':
                mo.impsa_mo_status = 'cancel'
            elif (
                mo.state == 'done'
                and float_compare(mo.qty_produced, 0.0, precision_rounding=rounding) > 0
                and float_compare(mo.remaining_unbuild_qty, 0.0, precision_rounding=rounding) <= 0
            ):
                mo.impsa_mo_status = 'unbuilt'
            else:
                mo.impsa_mo_status = 'active'

    def button_unbuild(self):
        self.ensure_one()
        rounding = self.product_uom_id.rounding or 0.0001
        if float_compare(self.remaining_unbuild_qty, 0.0, precision_rounding=rounding) <= 0:
            raise ValidationError(_(
                "Todas las unidades producidas de %s ya fueron desmanteladas."
            ) % self.name)
        action = super().button_unbuild()
        ctx = dict(action.get('context') or {})
        ctx['default_product_qty'] = self.remaining_unbuild_qty
        # En 2 pasos Odoo regresaría los materiales a Pre-Producción; van a almacén.
        warehouse = self.picking_type_id.warehouse_id
        if warehouse.pbm_loc_id and self.location_src_id._child_of(warehouse.pbm_loc_id):
            ctx['default_location_dest_id'] = warehouse.lot_stock_id.id
        action['context'] = ctx
        return action

    def _check_pending_returns_before_apu_unbuild(self):
        """Valida que no existan devoluciones (WH/IN) sin validar ni entregas
        pendientes de devolver en las órdenes de venta del APU antes de desmantelar
        para regresar al APU."""
        self.ensure_one()
        if not self.is_apu_mo or not self.apu_id:
            return
        for quote in self.apu_id.sudo().quote_ids:
            if quote.state != 'sale':
                continue
            pending_returns = quote.picking_ids.filtered(
                lambda p: p.picking_type_code == 'incoming'
                and p.state not in ('done', 'cancel')
            )
            if pending_returns:
                raise ValidationError(_(
                    "Tienes una devolución pendiente sin validar (%(returns)s) en la orden %(order)s.\n"
                    "Primero entra a %(returns)s y presiona 'Validar' hasta que quede en 'Hecho' antes de desmantelar."
                ) % {
                    'returns': ", ".join(pending_returns.mapped('name')),
                    'order': quote.name,
                })

            delivered_lines = quote.order_line.filtered(
                lambda l: not l.display_type
                and float_compare(
                    l.qty_delivered, 0.0,
                    precision_rounding=l.product_uom_id.rounding or 0.0001,
                ) > 0
            )
            if delivered_lines:
                raise ValidationError(_(
                    "La orden %(order)s aún tiene productos marcados como Entregados.\n"
                    "Primero devuelve la entrega y valida la devolución (WH/IN) hasta que quede en 'Hecho' "
                    "antes de desmantelar y regresar al APU."
                ) % {'order': quote.name})

    def _open_update_apu_wizard_if_applicable(self):
        """Abre el asistente para ir al APU solo si esta fabricación es de un APU
        de Fabricación/Reparación y ya no quedan órdenes de fabricación activas."""
        if len(self) != 1 or self.env.context.get('skip_apu_update_wizard'):
            return False
        if not self.is_apu_mo or not self.apu_id or not self.bom_id:
            return False

        mos = self.env['mrp.production'].sudo().search([('bom_id', '=', self.bom_id.id)])
        active_mos = mos.filtered(lambda m: m.impsa_mo_status == 'active')
        if active_mos:
            return False

        wizard = self.env['impsa.mo.update.apu.wizard'].create({
            'apu_id': self.apu_id.id,
            'mo_id': self.id,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Actualizar Lista de Materiales (APU)'),
            'res_model': 'impsa.mo.update.apu.wizard',
            'view_mode': 'form',
            'res_id': wizard.id,
            'target': 'new',
        }

    @staticmethod
    def _get_stock_record_uom(record, product):
        for fname in ('product_uom_id', 'product_uom', 'uom_id'):
            if fname in record._fields and record[fname]:
                return record[fname]
        return product.uom_id

    @staticmethod
    def _convert_to_product_uom(qty, uom, product):
        if not uom or uom == product.uom_id:
            return qty
        return uom._compute_quantity(qty, product.uom_id, rounding_method='HALF-UP')

    def _get_on_hand_qty_in_location(self, product, location, lot=False):
        domain = [
            ('product_id', '=', product.id),
            ('location_id', 'child_of', location.id),
            ('location_id.usage', '=', 'internal'),
        ]
        if lot:
            domain.append(('lot_id', '=', lot.id))
        quants = self.env['stock.quant'].sudo().search(domain)
        return sum(quants.mapped('quantity'))

    def _check_raw_materials_stock_availability(self, include_unpicked=False):
        """Impide cerrar/producir la Orden de Fabricación si la cantidad a consumir
        de algún material almacenable supera la existencia física real en almacén
        (evitando dejar inventario en números negativos)."""
        required_by_key = {}

        for mo in self:
            if mo.state in ('done', 'cancel'):
                continue
            mo_rounding = mo.product_uom_id.rounding or 0.0001
            qty_producing = mo.qty_producing if 'qty_producing' in mo._fields else 0.0
            producing_zero = float_is_zero(qty_producing, precision_rounding=mo_rounding)

            raw_moves = mo.move_raw_ids.filtered(
                lambda m: m.state not in ('done', 'cancel')
                and not ('scrapped' in m._fields and m.scrapped)
                and not (
                    m.location_dest_id
                    and 'scrap_location' in m.location_dest_id._fields
                    and m.location_dest_id.scrap_location
                )
            )
            for move in raw_moves:
                product = move.product_id
                if not product:
                    continue
                is_storable = (
                    product.is_storable
                    if 'is_storable' in product._fields
                    else product.type == 'product'
                )
                if not is_storable:
                    continue
                prod_rounding = product.uom_id.rounding or 0.0001
                is_picked = move.picked if 'picked' in move._fields else True

                if is_picked:
                    if move.move_line_ids:
                        for ml in move.move_line_ids:
                            loc = ml.location_id or move.location_id
                            if not loc or loc.usage != 'internal':
                                continue
                            ml_uom = self._get_stock_record_uom(ml, product)
                            qty_base = self._convert_to_product_uom(ml.quantity, ml_uom, product)
                            if float_compare(qty_base, 0.0, precision_rounding=prod_rounding) > 0:
                                key = (product, loc, ml.lot_id or False)
                                required_by_key[key] = required_by_key.get(key, 0.0) + qty_base
                    else:
                        loc = move.location_id
                        if loc and loc.usage == 'internal':
                            mv_uom = self._get_stock_record_uom(move, product)
                            qty_base = self._convert_to_product_uom(move.quantity, mv_uom, product)
                            if float_compare(qty_base, 0.0, precision_rounding=prod_rounding) > 0:
                                key = (product, loc, False)
                                required_by_key[key] = required_by_key.get(key, 0.0) + qty_base
                elif include_unpicked and producing_zero:
                    loc = move.location_id
                    if loc and loc.usage == 'internal':
                        mv_uom = self._get_stock_record_uom(move, product)
                        qty_base = self._convert_to_product_uom(move.product_uom_qty, mv_uom, product)
                        if float_compare(qty_base, 0.0, precision_rounding=prod_rounding) > 0:
                            key = (product, loc, False)
                            required_by_key[key] = required_by_key.get(key, 0.0) + qty_base

        shortages = []
        for (product, location, lot), req_qty in required_by_key.items():
            rounding = product.uom_id.rounding or 0.0001
            on_hand = self._get_on_hand_qty_in_location(product, location, lot=lot)
            available_non_neg = max(on_hand, 0.0)
            if float_compare(req_qty, available_non_neg, precision_rounding=rounding) > 0:
                missing = req_qty - available_non_neg
                uom_name = product.uom_id.name or ''
                lot_label = _(" (Lote/Serie: %s)") % lot.name if lot else ""
                shortages.append(_(
                    "• %(product)s%(lot)s en %(location)s: se intenta consumir %(req).2f %(uom)s, "
                    "pero solo hay %(avail).2f %(uom)s en existencia (faltan %(missing).2f %(uom)s)."
                ) % {
                    'product': product.display_name,
                    'lot': lot_label,
                    'location': location.display_name,
                    'req': req_qty,
                    'avail': on_hand,
                    'missing': missing,
                    'uom': uom_name,
                })

        if shortages:
            raise ValidationError(_(
                "No se puede registrar la producción porque no hay suficiente stock disponible "
                "para los siguientes materiales:\n\n%s"
            ) % "\n".join(shortages))

    def _auto_set_aside_components(self):
        """Valida solo el traslado a Pre-Producción con lo que haya libre en almacén.
        Lo que falte queda en un traslado pendiente, para validarse a mano."""
        # sudo: quien confirma la venta puede no tener permisos de inventario.
        for mo in self.sudo().with_context(clean_context(self.env.context)):
            pre_location = mo.picking_type_id.warehouse_id.pbm_loc_id
            if not pre_location or mo.state in ('draft', 'done', 'cancel'):
                continue
            pickings = mo.picking_ids.filtered(
                lambda p: p.state not in ('draft', 'done', 'cancel')
                and p.move_ids
                and p.location_dest_id._child_of(pre_location)
            )
            for picking in pickings:
                picking.action_assign()
                has_reserved = any(
                    not move.product_uom.is_zero(move.quantity)
                    for move in picking.move_ids
                    if move.state in ('assigned', 'partially_available')
                )
                if has_reserved:
                    # Con skip_backorder no pregunta: deja lo que falta en otro traslado.
                    picking.with_context(skip_backorder=True).button_validate()

    def _return_set_aside_components(self, transfers_by_mo):
        """Regresa a almacén lo apartado en Pre-Producción que la orden ya no usa: todo
        al cancelar, o solo el sobrante si se bajó un material o se consumió menos."""
        for mo in self.sudo().with_context(clean_context(self.env.context)):
            pre_location = mo.picking_type_id.warehouse_id.pbm_loc_id
            if not pre_location or mo.state == 'draft':
                continue
            transfers = transfers_by_mo[mo.id].filtered(
                lambda m: m.location_dest_id._child_of(pre_location)
            )
            transfers.filtered(
                lambda m: m.state not in ('done', 'cancel')
                and all(dest.state == 'cancel' for dest in m.move_dest_ids)
            )._action_cancel()

            qty_by_move = {}
            for product, moves in transfers.filtered(
                lambda m: m.state == 'done' and m.product_id.is_storable
            ).grouped('product_id').items():
                # Sale de lo apartado: lo devuelto, lo consumido y lo que use otra orden activa.
                used_moves = moves.move_dest_ids.filtered(
                    lambda m: m.state != 'cancel' and m.location_id._child_of(pre_location)
                )
                to_return = sum(moves.move_line_ids.mapped('quantity_product_uom'))
                for used in used_moves:
                    used_qty = sum(used.move_line_ids.mapped('quantity_product_uom'))
                    if used.state != 'done':
                        used_qty = max(used.product_qty, used_qty if used.picked else 0.0)
                    to_return -= used_qty
                for move in moves:
                    returned = sum(
                        m.product_uom._compute_quantity(m.quantity, move.product_uom)
                        for m in move.returned_move_ids if m.state != 'cancel'
                    )
                    available = move.product_uom._compute_quantity(move.quantity - returned, product.uom_id)
                    qty = min(available, to_return)
                    if product.uom_id.compare(qty, 0.0) > 0:
                        qty_by_move[move] = product.uom_id._compute_quantity(qty, move.product_uom)
                        to_return -= qty

            for picking in self.env['stock.picking'].union(*[m.picking_id for m in qty_by_move]):
                wizard = self.env['stock.return.picking'].sudo().with_context(
                    active_id=picking.id, active_ids=picking.ids, active_model='stock.picking',
                ).create({'picking_id': picking.id})
                for line in wizard.product_return_moves:
                    line.quantity = qty_by_move.get(line.move_id, 0.0)
                return_picking = wizard._create_return()
                return_picking.with_context(skip_backorder=True).button_validate()
                mo.message_post(body=_(
                    "El material apartado que ya no se usa regresó a %(location)s con el traslado %(picking)s.",
                    location=return_picking.location_dest_id.display_name,
                    picking=return_picking.name,
                ))
            if qty_by_move and mo.state != 'done':
                # La devolución suelta la reserva; se vuelve a tomar lo que sí se usa.
                mo.move_raw_ids.filtered(lambda m: m.state not in ('done', 'cancel'))._action_assign()

    def _request_missing_components(self):
        """Tras devolver a mano material de una orden activa (por ejemplo, para cederlo
        a otra), le crea un traslado pendiente nuevo para que pueda volver a apartarlo."""
        for mo in self.sudo().with_context(clean_context(self.env.context)):
            pre_location = mo.picking_type_id.warehouse_id.pbm_loc_id
            if not pre_location or mo.state in ('draft', 'done', 'cancel'):
                continue
            raw_moves = mo.move_raw_ids.filtered(
                lambda m: m.state not in ('done', 'cancel')
                and m.product_id.is_storable
                and m.location_id._child_of(pre_location)
            )
            previous_pickings = mo.picking_ids
            procurements = []
            for product, moves in raw_moves.grouped('product_id').items():
                transfers = moves.move_orig_ids.filtered(
                    lambda m: m.state != 'cancel' and m.location_dest_id._child_of(pre_location)
                )
                taken = (transfers.move_dest_ids - moves).filtered(
                    lambda m: m.state == 'done' and m.location_id._child_of(pre_location)
                )
                # Lo ya apartado o en camino, menos lo que salió.
                covered = sum(
                    sum(m.move_line_ids.mapped('quantity_product_uom')) if m.state == 'done' else m.product_qty
                    for m in transfers
                ) - sum(taken.move_line_ids.mapped('quantity_product_uom'))
                missing = sum(moves.mapped('product_qty')) - max(covered, 0.0)
                for move in moves:
                    qty = min(missing, move.product_qty)
                    if product.uom_id.compare(qty, 0.0) <= 0:
                        continue
                    missing -= qty
                    procurements.append(self.env['stock.rule'].Procurement(
                        product, product.uom_id._compute_quantity(qty, move.product_uom), move.product_uom,
                        move.location_id, move.reference, move.origin, move.company_id,
                        move._prepare_procurement_values(),
                    ))
            if procurements:
                self.env['stock.rule'].sudo().run(procurements)
                mo.invalidate_recordset(['picking_ids'])
                # No debe volver a tomar la pieza que se acaba de devolver.
                (mo.picking_ids - previous_pickings).filtered(
                    lambda p: p.state not in ('done', 'cancel')
                ).do_unreserve()

    def _get_set_aside_transfers(self):
        return {mo.id: mo.sudo().move_raw_ids.move_orig_ids for mo in self}

    def action_confirm(self):
        res = super().action_confirm()
        self._auto_set_aside_components()
        return res

    def _check_components_set_aside(self):
        """Impide producir si algún material almacenable no está apartado completo
        para esta orden. Solo cuenta lo que llegó a Pre-Producción con los traslados
        de la propia orden, menos lo devuelto. Las piezas que estén ahí para otras
        órdenes no cuentan."""
        shortages = []
        for mo in self.sudo():
            if mo.state in ('done', 'cancel'):
                continue
            pre_location = mo.picking_type_id.warehouse_id.pbm_loc_id
            if not pre_location:
                continue
            # Solo lo que se consume desde Pre-Producción (fabricación en 2 pasos).
            raw_moves = mo.move_raw_ids.filtered(
                lambda m: m.state not in ('done', 'cancel')
                and m.product_id.is_storable
                and m.location_id._child_of(pre_location)
            )
            for product, moves in raw_moves.grouped('product_id').items():
                required = 0.0
                for move in moves:
                    consumed = move.quantity if move.picked else 0.0
                    required += self._convert_to_product_uom(
                        max(move.product_uom_qty, consumed), move.product_uom, product,
                    )

                transfers = moves.move_orig_ids
                received = transfers.filtered(
                    lambda m: m.state == 'done' and m.location_dest_id._child_of(pre_location)
                )
                # Lo que ya salió de lo apartado: devoluciones y consumos anteriores.
                taken = (transfers.move_dest_ids - moves).filtered(
                    lambda m: m.state == 'done' and m.location_id._child_of(pre_location)
                )
                set_aside = max(
                    sum(received.move_line_ids.mapped('quantity_product_uom'))
                    - sum(taken.move_line_ids.mapped('quantity_product_uom')),
                    0.0,
                )
                if product.uom_id.compare(set_aside, required) < 0:
                    shortages.append(_(
                        "• %(mo)s - %(product)s: requiere %(req).2f %(uom)s, "
                        "apartado %(aside).2f, falta %(missing).2f.",
                        mo=mo.name,
                        product=product.display_name,
                        req=required,
                        uom=product.uom_id.name,
                        aside=set_aside,
                        missing=required - set_aside,
                    ))

        if shortages:
            raise ValidationError(_(
                "No se puede producir porque falta material por apartar para esta orden:\n\n%s\n\n"
                "Valida el traslado pendiente de la orden cuando haya existencia en almacén.",
                "\n".join(shortages),
            ))

    def _get_linked_apu(self):
        self.ensure_one()
        if self.is_apu_mo or self.apu_id or self.impsa_apu_id:
            return self.apu_id or self.impsa_apu_id
        return self.env['impsa.apu.survey']

    @staticmethod
    def _is_whole_number(value):
        return abs((value or 0.0) - round(value or 0.0)) <= 1e-6

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == 'form':
            change_qty_action = self.env.ref(
                'mrp.action_change_production_qty', raise_if_not_found=False
            )
            change_qty_action_id = str(change_qty_action.id) if change_qty_action else None

            # 1. Neutralizar cualquier botón/enlace que abra el modal "Cambiar cantidad por producir"
            #    (en arch %(mrp.action_change_production_qty)d ya viene resuelto a su ID numérico).
            for btn in list(arch.xpath("//button | //a[@type]")):
                if btn.xpath("ancestor::field"):
                    continue
                btn_name = (btn.get('name') or '').strip()
                inner_fields = btn.xpath(".//field[@name='product_qty']")
                is_change_qty_btn = (
                    bool(inner_fields)
                    or 'change_production_qty' in btn_name
                    or 'update_quantity' in btn_name
                    or (change_qty_action_id and btn_name == change_qty_action_id)
                )
                if not is_change_qty_btn:
                    continue
                existing_inv = (btn.get('invisible') or '').strip()
                if 'is_apu_mo' in existing_inv:
                    continue
                new_inv = f"({existing_inv}) or is_apu_mo" if existing_inv else "is_apu_mo"
                span_inv = f"({existing_inv}) or not is_apu_mo" if existing_inv else "not is_apu_mo"
                if inner_fields:
                    span = etree.Element('span', {
                        'invisible': span_inv,
                        'class': 'oe_inline',
                        'data-apu-ro-qty': '1',
                    })
                    ro_field = copy.deepcopy(inner_fields[0])
                    ro_field.set('readonly', '1')
                    ro_field.attrib.pop('widget', None)
                    span.append(ro_field)
                    btn.addnext(span)
                btn.set('invisible', new_inv)

            # 2. Bloquear todas las apariciones directas de product_qty (y si usa un widget
            #    que abre el modal al hacer clic, sustituirlo por texto plano de solo lectura).
            for node in list(arch.xpath("//field[@name='product_qty']")):
                if (
                    node.xpath("ancestor::field")
                    or node.xpath("ancestor::button")
                    or node.xpath("ancestor::a[@type]")
                    or node.xpath("ancestor::span[@data-apu-ro-qty]")
                ):
                    continue
                if node.get('widget'):
                    existing_inv = (node.get('invisible') or '').strip()
                    if 'is_apu_mo' in existing_inv:
                        continue
                    new_inv = f"({existing_inv}) or is_apu_mo" if existing_inv else "is_apu_mo"
                    ro_inv = f"({existing_inv}) or not is_apu_mo" if existing_inv else "not is_apu_mo"
                    ro_field = copy.deepcopy(node)
                    ro_field.attrib.pop('widget', None)
                    ro_field.set('readonly', '1')
                    ro_field.set('invisible', ro_inv)
                    node.addnext(ro_field)
                    node.set('invisible', new_inv)
                else:
                    existing_ro = (node.get('readonly') or '').strip()
                    if existing_ro in ('1', 'True', 'true') or 'is_apu_mo' in existing_ro:
                        continue
                    new_ro = f"({existing_ro}) or is_apu_mo" if existing_ro else "is_apu_mo"
                    node.set('readonly', new_ro)
        return arch, view

    @api.onchange('qty_producing')
    def _onchange_apu_qty_producing_rules(self):
        if not self or self.state in ('done', 'cancel'):
            return
        apu = self._get_linked_apu()
        if not apu:
            return

        rounding = self.product_uom_id.rounding or 0.0001
        max_qty = self.product_qty or 0.0
        qty = self.qty_producing or 0.0

        if float_compare(qty, 0.0, precision_rounding=rounding) < 0:
            self.qty_producing = max_qty
            if hasattr(self, '_set_qty_producing'):
                self._set_qty_producing()
            return {
                'warning': {
                    'title': _('Cantidad no permitida'),
                    'message': _('La cantidad de cilindros a producir no puede ser negativa.'),
                }
            }

        if not self._is_whole_number(qty):
            bad_qty = qty
            corrected = (
                float(min(max(int(round(bad_qty)), 1), int(round(max_qty))))
                if max_qty >= 1.0
                else max_qty
            )
            self.qty_producing = corrected
            if hasattr(self, '_set_qty_producing'):
                self._set_qty_producing()
            return {
                'warning': {
                    'title': _('Solo cantidades enteras'),
                    'message': _(
                        "Esta orden pertenece al APU %(apu)s y solo permite cantidades enteras "
                        "de cilindros (no se permite %(bad)g)."
                    ) % {'apu': apu.name, 'bad': bad_qty},
                }
            }

        if float_compare(qty, max_qty, precision_rounding=rounding) > 0:
            bad_qty = qty
            self.qty_producing = max_qty
            if hasattr(self, '_set_qty_producing'):
                self._set_qty_producing()
            return {
                'warning': {
                    'title': _('Cantidad excede lo requerido'),
                    'message': _(
                        "Esta orden pertenece al APU %(apu)s y no puedes producir más cilindros "
                        "(%(bad)g) de los requeridos en la orden (%(max)g)."
                    ) % {'apu': apu.name, 'bad': bad_qty, 'max': max_qty},
                }
            }

    @api.constrains('qty_producing', 'product_qty')
    def _check_apu_mo_quantities(self):
        for mo in self:
            if mo.state in ('done', 'cancel'):
                continue
            apu = mo._get_linked_apu()
            if not apu:
                continue

            rounding = mo.product_uom_id.rounding or 0.0001
            qty_producing = mo.qty_producing if 'qty_producing' in mo._fields else 0.0

            if not self._is_whole_number(mo.product_qty):
                raise ValidationError(_(
                    "En la orden %(mo)s (vinculada al APU %(apu)s) la cantidad total de cilindros "
                    "debe ser un número entero (no se permite %(qty)g)."
                ) % {'mo': mo.name, 'apu': apu.name, 'qty': mo.product_qty})

            if float_compare(qty_producing, 0.0, precision_rounding=rounding) < 0:
                raise ValidationError(_(
                    "En la orden %(mo)s (vinculada al APU %(apu)s) la cantidad a producir "
                    "no puede ser negativa."
                ) % {'mo': mo.name, 'apu': apu.name})

            if not self._is_whole_number(qty_producing):
                raise ValidationError(_(
                    "En la orden %(mo)s (vinculada al APU %(apu)s) solo se permiten cantidades "
                    "enteras de cilindros a producir (no se permite %(qty)g)."
                ) % {'mo': mo.name, 'apu': apu.name, 'qty': qty_producing})

            if float_compare(qty_producing, mo.product_qty, precision_rounding=rounding) > 0:
                raise ValidationError(_(
                    "En la orden %(mo)s (vinculada al APU %(apu)s) no puedes producir más "
                    "cilindros (%(qty)g) de los requeridos en la orden (%(max)g)."
                ) % {
                    'mo': mo.name,
                    'apu': apu.name,
                    'qty': qty_producing,
                    'max': mo.product_qty,
                })

    def write(self, vals):
        if 'product_qty' in vals and not self.env.context.get('allow_apu_mo_qty_split'):
            new_qty = vals['product_qty']
            for mo in self:
                apu = mo._get_linked_apu()
                if not apu:
                    continue
                rounding = mo.product_uom_id.rounding or 0.0001
                if float_compare(new_qty, mo.product_qty, precision_rounding=rounding) != 0:
                    raise ValidationError(_(
                        "No puedes modificar la cantidad total de cilindros (de %(old)g a %(new)g) "
                        "en la orden %(mo)s porque está vinculada al APU %(apu)s. "
                        "La cantidad de cilindros solo se define desde el APU."
                    ) % {
                        'old': mo.product_qty,
                        'new': new_qty,
                        'mo': mo.name,
                        'apu': apu.name,
                    })
        res = super().write(vals)
        if 'move_raw_ids' in vals:
            # Si cambiaron los materiales: aparta lo que falte y regresa lo que sobre.
            self._auto_set_aside_components()
            self._return_set_aside_components(self._get_set_aside_transfers())
        return res

    def _split_productions(self, *args, **kwargs):
        return super(
            MrpProductionUnbuildControl,
            self.with_context(allow_apu_mo_qty_split=True),
        )._split_productions(*args, **kwargs)

    def button_mark_done(self):
        self._check_apu_mo_quantities()
        self._check_components_set_aside()
        self._check_raw_materials_stock_availability(include_unpicked=True)
        transfers_by_mo = self._get_set_aside_transfers()
        res = super().button_mark_done()
        # Si se consumió menos de lo apartado, el sobrante regresa a almacén.
        self.filtered(lambda mo: mo.state == 'done')._return_set_aside_components(transfers_by_mo)
        return res

    def _post_inventory(self, *args, **kwargs):
        self._check_apu_mo_quantities()
        self._check_components_set_aside()
        self._check_raw_materials_stock_availability(include_unpicked=False)
        return super()._post_inventory(*args, **kwargs)

    def action_cancel(self):
        # Odoo borra la liga con los traslados al cancelar; hay que leerla antes.
        transfers_by_mo = self._get_set_aside_transfers()
        res = super().action_cancel()
        self._return_set_aside_components(transfers_by_mo)
        if self.env.context.get('skip_sale_reset_on_mo_cancel'):
            return res

        MrpProduction = self.env['mrp.production'].sudo()
        for mo in self:
            if not mo.is_apu_mo or not mo.apu_id or not mo.bom_id:
                continue
            mos = MrpProduction.search([('bom_id', '=', mo.bom_id.id)])
            if mos.filtered(lambda m: m.impsa_mo_status == 'active'):
                continue
            for quote in mo.apu_id.sudo().quote_ids:
                if quote.state == 'sale' and not quote.picking_ids.filtered(lambda p: p.state == 'done'):
                    quote.with_context(
                        skip_apu_update_wizard=True,
                        skip_sale_reset_on_mo_cancel=True,
                    )._action_cancel()
                    quote.action_draft()

                    warning_type = self.env.ref('mail.mail_activity_data_warning', raise_if_not_found=False)
                    if warning_type:
                        cancelled_pickings = quote.picking_ids.filtered(lambda p: p.state == 'cancel')
                        warning_activities = cancelled_pickings.sudo().activity_ids.filtered(
                            lambda a: a.activity_type_id == warning_type
                        )
                        if warning_activities:
                            warning_activities.action_feedback(
                                feedback=_("Cerrada automáticamente al cancelar la fabricación %s.") % mo.name
                            )
        return res


class MrpUnbuildControl(models.Model):
    _inherit = 'mrp.unbuild'

    available_unbuild_qty = fields.Float(
        string='Disponible para desmantelar',
        related='mo_id.remaining_unbuild_qty',
        readonly=True,
    )

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        mo_id = res.get('mo_id') or self.env.context.get('default_mo_id')
        if mo_id:
            mo = self.env['mrp.production'].browse(mo_id)
            if mo.exists() and mo.remaining_unbuild_qty > 0:
                res['product_qty'] = mo.remaining_unbuild_qty
        return res

    @api.onchange('mo_id')
    def _onchange_mo_id_remaining_qty(self):
        if self.mo_id and self.mo_id.remaining_unbuild_qty > 0:
            self.product_qty = self.mo_id.remaining_unbuild_qty

    def _check_unbuild_qty_limit(self):
        for unbuild in self:
            if not unbuild.mo_id:
                continue
            rounding = unbuild.product_uom_id.rounding or 0.0001
            available = unbuild.mo_id.remaining_unbuild_qty
            if float_compare(available, 0.0, precision_rounding=rounding) <= 0:
                raise ValidationError(_(
                    "La orden de fabricación %s ya no tiene unidades disponibles para desmantelar."
                ) % unbuild.mo_id.name)
            if float_compare(unbuild.product_qty, 0.0, precision_rounding=rounding) <= 0:
                raise ValidationError(_(
                    "La cantidad a desmantelar debe ser mayor a 0."
                ))
            if float_compare(unbuild.product_qty, available, precision_rounding=rounding) > 0:
                raise ValidationError(_(
                    "No puedes desmantelar %(qty)s unidades de %(mo)s. "
                    "Solo hay %(avail)s unidades disponibles para desmantelar."
                ) % {
                    'qty': unbuild.product_qty,
                    'mo': unbuild.mo_id.name,
                    'avail': available,
                })

    def action_validate(self):
        self._check_unbuild_qty_limit()
        if (
            not self.env.context.get('skip_apu_update_wizard')
            and len(self) == 1
            and self.mo_id
            and self.mo_id.is_apu_mo
            and self.mo_id.apu_id
            and self.mo_id.bom_id
        ):
            rounding = self.product_uom_id.rounding or 0.0001
            will_complete = float_compare(
                self.product_qty,
                self.mo_id.remaining_unbuild_qty,
                precision_rounding=rounding,
            ) >= 0
            if will_complete:
                other_mos = self.env['mrp.production'].sudo().search([
                    ('bom_id', '=', self.mo_id.bom_id.id),
                    ('id', '!=', self.mo_id.id),
                ])
                if not other_mos.filtered(lambda m: m.impsa_mo_status == 'active'):
                    self.mo_id._check_pending_returns_before_apu_unbuild()
                    wizard = self.env['impsa.mo.update.apu.wizard'].create({
                        'apu_id': self.mo_id.apu_id.id,
                        'mo_id': self.mo_id.id,
                        'unbuild_id': self.id,
                    })
                    return {
                        'type': 'ir.actions.act_window',
                        'name': _('Actualizar Lista de Materiales (APU)'),
                        'res_model': 'impsa.mo.update.apu.wizard',
                        'view_mode': 'form',
                        'res_id': wizard.id,
                        'target': 'new',
                    }
        return super().action_validate()

    def action_unbuild(self):
        self._check_unbuild_qty_limit()
        return super().action_unbuild()


class SaleOrderMrpTableView(models.Model):
    _inherit = 'sale.order'

    def _check_no_active_apu_manufacturing_orders(self):
        MrpProduction = self.env['mrp.production'].sudo()
        for order in self:
            apu = order.sudo().apu_id
            if not apu or not apu._is_manufacturing_or_repair() or not apu.bom_id:
                continue
            mos = MrpProduction.search([('bom_id', '=', apu.bom_id.id)])
            active_mos = mos.filtered(lambda m: m.impsa_mo_status == 'active')
            if not active_mos:
                continue

            done_active = active_mos.filtered(lambda m: m.state == 'done')
            open_active = active_mos - done_active
            details = []
            if done_active:
                details.append(_(
                    "Desmantela todas las piezas de: %s"
                ) % ", ".join(done_active.mapped('name')))
            if open_active:
                details.append(_(
                    "Cancela las órdenes de fabricación activas: %s"
                ) % ", ".join(open_active.mapped('name')))

            pending_returns = order.picking_ids.filtered(
                lambda p: p.picking_type_code == 'incoming'
                and p.state not in ('done', 'cancel')
            )
            has_delivered = bool(order.order_line.filtered(
                lambda l: not l.display_type
                and float_compare(
                    l.qty_delivered, 0.0,
                    precision_rounding=l.product_uom_id.rounding or 0.0001,
                ) > 0
            ))

            if pending_returns or has_delivered:
                if pending_returns:
                    step1 = _(
                        "1. Valida la devolución pendiente (%(returns)s) hasta que quede en 'Hecho'."
                    ) % {'returns': ", ".join(pending_returns.mapped('name'))}
                else:
                    step1 = _(
                        "1. Devuelve los productos de la entrega y valida la devolución (WH/IN) hasta que quede en 'Hecho'."
                    )
                step2 = _("2. %s") % "\n".join(details)
                raise ValidationError(_(
                    "No puedes cancelar la orden %(order)s porque ya tiene productos entregados y el APU %(apu)s tiene órdenes de fabricación activas.\n"
                    "Sigue este orden:\n%(step1)s\n%(step2)s"
                ) % {
                    'order': order.name,
                    'apu': apu.name,
                    'step1': step1,
                    'step2': step2,
                })

            raise ValidationError(_(
                "No puedes cancelar la orden %(order)s porque el APU %(apu)s aún tiene órdenes de fabricación activas.\n"
                "Primero debes cancelar o desmantelar para poder editar la Lista de Materiales:\n%(details)s"
            ) % {
                'order': order.name,
                'apu': apu.name,
                'details': "\n".join(details),
            })

    def action_cancel(self):
        self._check_no_active_apu_manufacturing_orders()
        return super().action_cancel()

    def _get_all_related_mrp_productions(self):
        """Incluye las órdenes de fabricación (activas, desmanteladas y canceladas)
        asociadas por origen o por la Lista de Materiales del APU de esta venta."""
        self.ensure_one()
        MrpProduction = self.env['mrp.production'].sudo()
        domain = [('origin', '=', self.name)]
        apu = self.sudo().apu_id
        if apu and apu._is_manufacturing_or_repair() and apu.bom_id:
            domain = ['|', ('origin', '=', self.name), ('bom_id', '=', apu.bom_id.id)]
        return MrpProduction.search(domain)

    def _compute_mrp_production_ids(self):
        super()._compute_mrp_production_ids()
        for order in self:
            if not order.name:
                continue
            apu = order.sudo().apu_id
            if not (apu and apu._is_manufacturing_or_repair()):
                continue
            all_mos = order.mrp_production_ids | order._get_all_related_mrp_productions()
            order.mrp_production_ids = all_mos
            order.mrp_production_count = len(all_mos)

    def action_view_mrp_production(self):
        self.ensure_one()
        apu = self.sudo().apu_id
        if apu and apu._is_manufacturing_or_repair():
            all_mos = self.mrp_production_ids | self._get_all_related_mrp_productions()
            if all_mos:
                return {
                    'type': 'ir.actions.act_window',
                    'name': _('Órdenes de fabricación generadas por %s') % self.name,
                    'res_model': 'mrp.production',
                    'view_mode': 'list,form',
                    'domain': [('id', 'in', all_mos.ids)],
                    'context': {
                        'default_origin': self.name,
                        'create': True,
                        'edit': True,
                        'delete': True,
                    },
                }
        action = super().action_view_mrp_production()
        if isinstance(action, dict) and action.get('res_model') == 'mrp.production' and action.get('res_id'):
            res_id = action.pop('res_id')
            action.pop('views', None)
            action['view_mode'] = 'list,form'
            action['domain'] = [('id', '=', res_id)]
        return action


class StockRuleApuBom(models.Model):
    _inherit = 'stock.rule'

    def _get_apu_bom_from_values(self, product_id, values):
        if not values:
            return self.env['mrp.bom']

        sale_order = False
        sale_line_id = values.get('sale_line_id')
        if sale_line_id:
            sale_line = self.env['sale.order.line'].sudo().browse(sale_line_id)
            if sale_line.exists():
                sale_order = sale_line.order_id

        if not sale_order and values.get('move_dest_ids'):
            sale_lines = values['move_dest_ids'].sudo().mapped('sale_line_id')
            if sale_lines:
                sale_order = sale_lines[:1].order_id

        if not sale_order and values.get('group_id'):
            group = values['group_id']
            if hasattr(group, 'sale_id') and group.sale_id:
                sale_order = group.sudo().sale_id

        if sale_order and sale_order.sudo().apu_id and sale_order.sudo().apu_id.bom_id:
            bom = sale_order.sudo().apu_id.bom_id
            if bom.product_tmpl_id == product_id.product_tmpl_id and (
                not bom.product_id or bom.product_id == product_id
            ):
                return bom
        return self.env['mrp.bom']

    def _get_matching_bom(self, product_id, company_id, values):
        apu_bom = self._get_apu_bom_from_values(product_id, values)
        if apu_bom:
            return apu_bom
        return super()._get_matching_bom(product_id, company_id, values)


class ApuSurveyMrpLock(models.Model):
    _inherit = 'impsa.apu.survey'

    def _check_no_active_manufacturing_orders(self, action_label):
        """Impide cancelar, regresar a borrador o confirmar un APU de Fabricación/Reparación
        mientras existan órdenes de fabricación activas asociadas a su Lista de Materiales."""
        MrpProduction = self.env['mrp.production'].sudo()
        for apu in self:
            if not apu._is_manufacturing_or_repair() or not apu.bom_id:
                continue
            mos = MrpProduction.search([('bom_id', '=', apu.bom_id.id)])
            active_mos = mos.filtered(lambda m: m.impsa_mo_status == 'active')
            if not active_mos:
                continue

            done_active = active_mos.filtered(lambda m: m.state == 'done')
            open_active = active_mos - done_active
            details = []
            if done_active:
                details.append(_(
                    "Desmantela todas las piezas de: %s"
                ) % ", ".join(done_active.mapped('name')))
            if open_active:
                details.append(_(
                    "Cancela las órdenes en proceso/confirmadas: %s"
                ) % ", ".join(open_active.mapped('name')))

            raise ValidationError(_(
                "No puedes %(action)s el APU %(apu)s porque aún tiene órdenes de fabricación activas.\n%(details)s"
            ) % {
                'action': action_label,
                'apu': apu.name,
                'details': "\n".join(details),
            })

    def action_cancel(self):
        self._check_no_active_manufacturing_orders(_("cancelar"))
        return super().action_cancel()

    def action_set_draft(self):
        self._check_no_active_manufacturing_orders(_("regresar a borrador"))
        return super().action_set_draft()

    def action_to_confirmed(self):
        self._check_no_active_manufacturing_orders(_("confirmar"))
        return super().action_to_confirmed()


class ImpsaMoUpdateApuWizard(models.TransientModel):
    _name = 'impsa.mo.update.apu.wizard'
    _description = 'Confirmar desmantelamiento y actualización de APU'

    apu_id = fields.Many2one('impsa.apu.survey', string='APU', readonly=True)
    mo_id = fields.Many2one('mrp.production', string='Orden de Fabricación', readonly=True)
    unbuild_id = fields.Many2one('mrp.unbuild', string='Orden de Desmantelamiento', readonly=True)

    def action_go_to_apu(self):
        """Primero ejecuta el desmantelamiento (regresando componentes al almacén).
        Solo si el desmantelamiento se completa, regresa la Orden de Venta a
        Cotización, pasa el APU a Borrador y redirige al APU."""
        self.ensure_one()

        if self.mo_id:
            self.mo_id._check_pending_returns_before_apu_unbuild()

        if self.unbuild_id and self.unbuild_id.state != 'done':
            res = self.unbuild_id.with_context(skip_apu_update_wizard=True).action_validate()
            if self.unbuild_id.state != 'done':
                return res or {'type': 'ir.actions.act_window_close'}

        apu = self.apu_id.sudo()
        if not apu:
            return {'type': 'ir.actions.act_window_close'}

        for quote in apu.quote_ids:
            if quote.state == 'sale':
                quote.with_context(
                    skip_apu_update_wizard=True,
                    skip_sale_reset_on_mo_cancel=True,
                )._action_cancel()
            if quote.state == 'cancel':
                quote.action_draft()

        if apu.state != 'draft':
            apu.action_set_draft()

        return {
            'type': 'ir.actions.act_window',
            'name': _('Análisis de Precios Unitarios'),
            'res_model': 'impsa.apu.survey',
            'view_mode': 'form',
            'res_id': apu.id,
            'views': [(False, 'form')],
            'context': {
                'create': True,
                'edit': True,
                'delete': True,
            },
            'target': 'current',
        }

    def action_cancel_wizard(self):
        """Cancela sin ejecutar el desmantelamiento ni modificar inventario, venta o APU."""
        self.ensure_one()
        if self.unbuild_id and self.unbuild_id.state == 'draft':
            self.unbuild_id.sudo().unlink()
        return {'type': 'ir.actions.act_window_close'}



class StockMoveApuComponentDisplay(models.Model):
    _inherit = 'stock.move'

    apu_component_display = fields.Text(
        string='Producto',
        compute='_compute_apu_component_display',
    )

    @api.depends(
        'product_id',
        'bom_line_id',
        'bom_line_id.apu_action_id',
        'bom_line_id.apu_line_ids.action_id',
        'sequence',
        'raw_material_production_id.move_raw_ids.bom_line_id',
        'raw_material_production_id.move_raw_ids.sequence',
    )
    def _compute_apu_component_display(self):
        first_by_move_id = {}
        action_by_move_id = {}
        for mo in self.mapped('raw_material_production_id'):
            ordered = mo.move_raw_ids.sorted(
                key=lambda m: (
                    1 if (m.product_id and (m.product_id.name or '').strip().upper() == 'NO APLICA') else 0,
                    m.sequence,
                    m.bom_line_id.sequence if m.bom_line_id else 0,
                    m.id,
                )
            )
            prev_action_id = None
            for mv in ordered:
                action = mv.bom_line_id._get_effective_apu_action() if mv.bom_line_id else False
                action_by_move_id[mv.id] = action
                is_no_aplica = bool(mv.product_id and (mv.product_id.name or '').strip().upper() == 'NO APLICA')
                if is_no_aplica:
                    first_by_move_id[mv.id] = True
                    prev_action_id = None
                    continue
                curr_action_id = action.id if action else False
                first_by_move_id[mv.id] = bool(curr_action_id and curr_action_id != prev_action_id)
                prev_action_id = curr_action_id

        for move in self:
            prod_name = move.product_id.display_name or ''
            action = action_by_move_id.get(move.id)
            if action is None and move.bom_line_id:
                action = move.bom_line_id._get_effective_apu_action()
            is_no_aplica = bool(move.product_id and (move.product_id.name or '').strip().upper() == 'NO APLICA')
            if is_no_aplica:
                move.apu_component_display = action.name if action else ''
            elif action:
                if first_by_move_id.get(move.id):
                    move.apu_component_display = f"{action.name}\n  ↳ {prod_name}"
                else:
                    move.apu_component_display = f"  ↳ {prod_name}"
            else:
                move.apu_component_display = prod_name



class ImpsaMoActionLine(models.Model):
    _name = 'impsa.mo.action.line'
    _description = 'Acciones de la Orden de Fabricación'
    _order = 'sequence, id'

    production_id = fields.Many2one(
        'mrp.production',
        string='Orden de Fabricación',
        required=True,
        ondelete='cascade',
        index=True,
    )
    sequence = fields.Integer(default=10)
    action_id = fields.Many2one(
        'impsa.apu.survey.actions',
        string='Acción',
        required=True,
        ondelete='restrict',
    )
    obs = fields.Char(string='Observaciones')


class ApuSurveyLostRibbon(models.Model):
    _inherit = 'impsa.apu.survey'

    is_crm_lost = fields.Boolean(
        string='Oportunidad Perdida',
        compute='_compute_is_crm_lost',
        compute_sudo=True,
    )

    @api.depends('lead_id', 'lead_id.stage_id', 'lead_id.stage_id.stage_type')
    def _compute_is_crm_lost(self):
        for rec in self:
            rec.is_crm_lost = bool(rec.lead_id and rec.lead_id.sudo().stage_id.stage_type == 'lost')


class SaleOrderLostRibbon(models.Model):
    _inherit = 'sale.order'

    is_crm_lost = fields.Boolean(
        string='Oportunidad Perdida',
        compute='_compute_is_crm_lost',
        compute_sudo=True,
    )

    @api.depends(
        'opportunity_id', 'opportunity_id.stage_id', 'opportunity_id.stage_id.stage_type',
        'apu_id', 'apu_id.lead_id', 'apu_id.lead_id.stage_id', 'apu_id.lead_id.stage_id.stage_type',
    )
    def _compute_is_crm_lost(self):
        for order in self:
            lead = order.opportunity_id or order.apu_id.lead_id
            order.is_crm_lost = bool(lead and lead.sudo().stage_id.stage_type == 'lost')


class CylinderSurveyLostRibbon(models.Model):
    _inherit = 'impsa.cylinder.survey'

    is_crm_lost = fields.Boolean(
        string='Oportunidad Perdida',
        compute='_compute_is_crm_lost',
        compute_sudo=True,
    )

    @api.depends('lead_id', 'lead_id.stage_id', 'lead_id.stage_id.stage_type')
    def _compute_is_crm_lost(self):
        for rec in self:
            rec.is_crm_lost = bool(rec.lead_id and rec.lead_id.sudo().stage_id.stage_type == 'lost')




class StockPickingSetAside(models.Model):
    _inherit = 'stock.picking'

    def _check_set_aside_real_stock(self):
        """Impide que un traslado de fabricación (almacén -> Pre-Producción) mueva
        más piezas de las que hay libres, aunque la cantidad se escriba a mano."""
        requested = {}
        for picking in self.sudo():
            pre_location = picking.picking_type_id.warehouse_id.pbm_loc_id
            if not pre_location or picking.state in ('done', 'cancel'):
                continue
            lines = picking.move_line_ids.filtered(
                lambda l: l.state not in ('done', 'cancel')
                and l.product_id.is_storable
                and l.location_id.usage == 'internal'
                and l.location_dest_id._child_of(pre_location)
                and not l.location_id._child_of(pre_location)
            )
            # Si hay líneas marcadas, Odoo solo mueve esas.
            for line in lines.filtered('picked') or lines:
                key = (line.product_id, line.location_id, line.lot_id, line.package_id, line.owner_id)
                requested[key] = requested.get(key, 0.0) + line.quantity_product_uom

        shortages = []
        for (product, location, lot, package, owner), qty in requested.items():
            quants = self.env['stock.quant'].sudo()._gather(
                product, location, lot_id=lot, package_id=package, owner_id=owner, strict=True,
            )
            # Lo reservado incluye a estos mismos traslados; se suma para no contarlos en contra.
            free = sum(quants.mapped('quantity')) - sum(quants.mapped('reserved_quantity')) + qty
            if product.uom_id.compare(qty, free) > 0:
                shortages.append(_(
                    "• %(product)s%(lot)s: quieres mover %(qty).2f %(uom)s y solo hay %(free).2f libres en %(location)s.",
                    product=product.display_name,
                    lot=_(" (Lote/Serie: %s)", lot.name) if lot else "",
                    qty=qty,
                    uom=product.uom_id.name,
                    free=max(free, 0.0),
                    location=location.display_name,
                ))
        if shortages:
            raise ValidationError(_(
                "No se puede validar el traslado porque no hay existencia suficiente:\n\n%s\n\n"
                "Si el material ya está físicamente, registra primero su entrada al inventario.",
                "\n".join(shortages),
            ))

    def _action_done(self):
        self._check_set_aside_real_stock()
        res = super()._action_done()
        # Si se devolvió material de una orden activa, se le pide de nuevo.
        returned_moves = self.sudo().move_ids.filtered(
            lambda m: m.state == 'done' and m.origin_returned_move_id
        )
        returned_moves.origin_returned_move_id.move_dest_ids.raw_material_production_id._request_missing_components()
        return res
