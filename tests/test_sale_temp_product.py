from odoo import Command, fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import new_test_user, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

PNG_1PX = b'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII='


@tagged('post_install', '-at_install')
class TestSaleTempProduct(AccountTestInvoicingCommon):
    """Líneas de producto temporal en cotizaciones de venta."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # El usuario base de AccountTestInvoicingCommon no trae permisos de ventas
        cls.env.user.group_ids += cls.env.ref('sales_team.group_sale_manager')
        cls.placeholder = cls.env.ref('impsa_cylinder_survey.product_temp_placeholder')
        cls.placeholder_variant = cls.placeholder.product_variant_id
        # Vendedor sin administrador de productos ni grupo APU; fabricación
        # es necesaria para que sale_mrp lea listas de materiales al confirmar
        cls.salesman = new_test_user(
            cls.env, login='impsa_temp_salesman',
            groups='sales_team.group_sale_salesman,mrp.group_mrp_user',
            company_id=cls.env.company.id, company_ids=[cls.env.company.id],
        )
        assert not cls.salesman.has_group('product.group_product_manager')
        assert not cls.salesman.has_group('impsa_cylinder_survey.group_apu_user')
        cls.categ = cls.env['product.category'].create({'name': 'Sellos prueba'})
        cls.unspsc = cls.env['product.unspsc.code'].sudo().create({
            'code': '99999999', 'name': 'Clave prueba', 'applies_to': 'product',
        })
        cls.tax = cls.company_data['default_tax_sale']
        cls.product_normal = cls.env['product.product'].create({
            'name': 'Producto normal', 'default_code': 'TEST-NORMAL', 'type': 'consu',
        })

    def _create_order(self, lines, user=None):
        return self.env['sale.order'].with_user(user or self.env.user).create({
            'partner_id': self.partner_a.id,
            'user_id': self.salesman.id,
            'order_line': lines,
        })

    def _temp_line(self, name, price=100.0, **extra):
        return Command.create({
            'product_id': self.placeholder_variant.id,
            'name': name,
            'price_unit': price,
            **extra,
        })

    def _open_wizard(self, order, user=None):
        action = order.with_user(user or self.env.user).action_confirm()
        self.assertIsInstance(action, dict)
        self.assertEqual(action['res_model'], 'impsa.sale.temp.product.wizard')
        return self.env['impsa.sale.temp.product.wizard'].with_user(
            user or self.env.user
        ).browse(action['res_id'])

    def _fill_wizard(self, wizard):
        wizard.line_ids.write({'categ_id': self.categ.id, 'unspsc_code_id': self.unspsc.id})

    def test_parse_temp_name(self):
        order = self._create_order([
            self._temp_line("[E2939] SELLO X\nFABRICACION DE SELLO\nSEGUNDA LINEA"),
            self._temp_line("SELLO SIN CODIGO\nDescripción"),
        ])
        with_code, without_code = order.order_line
        self.assertEqual(with_code._parse_temp_product_name(), {
            'default_code': 'E2939',
            'name': 'SELLO X',
        })
        self.assertEqual(without_code._parse_temp_product_name(), {
            'default_code': False,
            'name': 'SELLO SIN CODIGO',
        })

    def test_temp_line_keeps_name(self):
        text = "[E2939] SELLO X\nFABRICACION DE SELLO"
        order = self._create_order([self._temp_line(text)])
        line = order.order_line
        self.assertTrue(line.is_temp_product)
        self.assertEqual(line.name, text)
        defaults = self.env['sale.order.line'].with_context(impsa_temp_line=True).default_get(['product_id'])
        self.assertEqual(defaults.get('product_id'), self.placeholder_variant.id)

    def test_confirm_opens_wizard(self):
        order = self._create_order([self._temp_line("[E2939] SELLO X\nDesc")])
        wizard = self._open_wizard(order)
        self.assertEqual(order.state, 'draft')
        self.assertEqual(wizard.line_ids.default_code, 'E2939')
        self.assertEqual(wizard.line_ids.name, 'SELLO X')
        with self.assertRaises(ValidationError):
            wizard.action_convert_and_confirm()
        self.assertEqual(order.state, 'draft')

    def test_wizard_creates_product_and_confirms(self):
        text = "[E2939] SELLO X\nFABRICACION DE SELLO"
        order = self._create_order(
            [self._temp_line(text, price=1500.0, discount=10.0, tax_ids=[Command.set(self.tax.ids)])],
            user=self.salesman,
        )
        line = order.order_line
        wizard = self._open_wizard(order, user=self.salesman)
        self._fill_wizard(wizard)
        wizard.action_convert_and_confirm()

        product = line.product_id
        self.assertNotEqual(product, self.placeholder_variant)
        self.assertEqual(product.default_code, 'E2939')
        self.assertEqual(product.name, 'SELLO X')
        # La descripción es propia de cada cotización y no pasa al producto
        self.assertFalse(product.description_sale)
        self.assertEqual(product.categ_id, self.categ)
        self.assertEqual(product.unspsc_code_id, self.unspsc)
        self.assertEqual(product.list_price, 1500.0)
        self.assertEqual(product.taxes_id, self.tax)
        self.assertEqual(product.uom_id, line.product_uom_id)
        self.assertEqual(product.type, 'consu')
        self.assertFalse(product.is_storable)
        self.assertEqual(line.name, text)
        self.assertEqual(line.price_unit, 1500.0)
        self.assertEqual(line.discount, 10.0)
        self.assertEqual(line.tax_ids, self.tax)
        self.assertEqual(order.state, 'sale')

    def test_wizard_existing_code(self):
        order = self._create_order([self._temp_line("[TEST-NORMAL] Otro nombre\nDesc")])
        line = order.order_line
        wizard = self._open_wizard(order)
        self._fill_wizard(wizard)
        row = wizard.line_ids
        self.assertEqual(row.existing_product_id, self.product_normal)
        with self.assertRaises(ValidationError):
            wizard.action_convert_and_confirm()
        row.resolution = 'create'
        with self.assertRaises(ValidationError):
            wizard.action_convert_and_confirm()
        row.resolution = 'use_existing'
        wizard.action_convert_and_confirm()
        self.assertEqual(line.product_id, self.product_normal)
        self.assertEqual(line.name, "[TEST-NORMAL] Otro nombre\nDesc")
        self.assertEqual(order.state, 'sale')

    def test_portal_validate_order_keeps_draft(self):
        order = self._create_order([self._temp_line("[E2939] SELLO X\nDesc")])
        order.require_signature = True
        public = self.env.ref('base.public_user')
        order_sudo = order.with_user(public).sudo()
        order_sudo.write({
            'signed_by': 'Cliente',
            'signed_on': fields.Datetime.now(),
            'signature': PNG_1PX,
        })
        order_sudo._validate_order()
        self.assertEqual(order.state, 'draft')
        self.assertTrue(order.signature)
        activity = order.activity_ids
        self.assertEqual(len(activity), 1)
        self.assertEqual(activity.user_id, self.salesman)
        self.assertEqual(activity.activity_type_id, self.env.ref('mail.mail_activity_data_todo'))

    def test_placeholder_protected(self):
        with self.assertRaises(UserError):
            self.placeholder.unlink()
        with self.assertRaises(UserError):
            self.placeholder.action_archive()
        with self.assertRaises(UserError):
            self.placeholder_variant.action_archive()
        with self.assertRaises(UserError):
            self.placeholder.write({'sale_ok': False})
        with self.assertRaises(UserError):
            self.placeholder.write({'type': 'consu'})
        with self.assertRaises(UserError):
            self.placeholder.write({'company_id': self.env.company.id})

    def test_order_without_temp_lines_unchanged(self):
        order = self._create_order(
            [Command.create({'product_id': self.product_normal.id, 'price_unit': 10.0})],
            user=self.salesman,
        )
        self.assertIs(order.with_user(self.salesman).action_confirm(), True)
        self.assertEqual(order.state, 'sale')
        portal_order = self._create_order(
            [Command.create({'product_id': self.product_normal.id, 'price_unit': 10.0})]
        )
        portal_order.sudo()._validate_order()
        self.assertEqual(portal_order.state, 'sale')
