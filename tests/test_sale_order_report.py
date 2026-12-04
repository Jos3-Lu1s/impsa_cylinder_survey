from datetime import date, datetime

from odoo import Command
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestSaleOrderReport(TransactionCase):
    """Reporte de cotización IMPSA sobre la acción nativa sale.action_report_saleorder."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({'name': 'Cliente Reporte IMPSA'})
        cls.product = cls.env['product.product'].create({
            'name': 'Servicio reporte', 'type': 'service', 'list_price': 100.0,
        })
        cls.mxn = cls.env.ref('base.MXN')
        cls.usd = cls.env.ref('base.USD')
        (cls.mxn | cls.usd).active = True

    def _create_order(self, lines=None, **values):
        return self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': lines or [Command.create({
                'product_id': self.product.id, 'product_uom_qty': 1, 'price_unit': 100.0,
            })],
            **values,
        })

    def _order_with_currency(self, currency):
        pricelist = self.env['product.pricelist'].create({
            'name': f'Lista {currency.name}', 'currency_id': currency.id,
        })
        return self._create_order(pricelist_id=pricelist.id)

    def _render_html(self, order):
        html, _ = self.env['ir.actions.report']._render_qweb_html('sale.action_report_saleorder', order.ids)
        return html.decode()

    def test_report_uses_impsa_template(self):
        order = self._create_order()
        html = self._render_html(order)
        self.assertIn('o_impsa_sale_order', html)
        self.assertIn(order.name, html)
        self.assertIn('Cliente Reporte IMPSA', html)
        self.assertIn('Cotización', html)
        self.assertNotIn('/static/src/img/', html)

    def test_report_paperformat_letter(self):
        report = self.env.ref('sale.action_report_saleorder')
        self.assertEqual(report.report_name, 'sale.report_saleorder')
        self.assertEqual(report.paperformat_id, self.env.ref('impsa_cylinder_survey.paperformat_sale_order_letter'))
        self.assertEqual(report.paperformat_id.format, 'Letter')

    def test_gross_amount_before_discount(self):
        order = self._create_order([Command.create({
            'product_id': self.product.id, 'product_uom_qty': 2, 'price_unit': 100.0,
            'discount': 10.0, 'tax_ids': [Command.clear()],
        })])
        self.assertEqual(order._get_report_gross_amount(), 200.0)
        self.assertEqual(order.amount_untaxed, 180.0)

    def test_validity_days(self):
        order = self._create_order(date_order=datetime(2026, 1, 7, 12, 0), validity_date=date(2026, 2, 6))
        self.assertEqual(order._get_report_validity_days(), 30)
        order.validity_date = False
        self.assertIs(order._get_report_validity_days(), False)

    def test_currency_label(self):
        self.assertEqual(self._order_with_currency(self.mxn)._get_report_currency_label(), 'M.N.')
        self.assertEqual(self._order_with_currency(self.usd)._get_report_currency_label(), 'USD')

    def test_sections_and_notes(self):
        order = self._create_order([
            Command.create({'display_type': 'line_section', 'name': 'SECCION-PRUEBA-IMPSA'}),
            Command.create({'product_id': self.product.id, 'product_uom_qty': 1, 'price_unit': 100.0}),
            Command.create({'display_type': 'line_note', 'name': 'NOTA-PRUEBA-IMPSA'}),
            Command.create({'name': 'ANTICIPO-PRUEBA-IMPSA', 'is_downpayment': True,
                            'product_uom_qty': 0, 'price_unit': 0}),
        ])
        html = self._render_html(order)
        self.assertIn('SECCION-PRUEBA-IMPSA', html)
        self.assertIn('NOTA-PRUEBA-IMPSA', html)
        self.assertNotIn('ANTICIPO-PRUEBA-IMPSA', html)

    def test_footer_address_two_lines(self):
        mexico = self.env.ref('base.mx')
        self.env.company.partner_id.write({
            'street': 'Cam. Real a San Andrés', 'street2': 'No. 2203', 'zip': '72823',
            'city': 'San Andrés Cholula', 'country_id': mexico.id,
            'state_id': self.env['res.country.state'].search([('country_id', '=', mexico.id), ('code', '=', 'PUE')], limit=1).id,
        })
        html = self._render_html(self._create_order())
        self.assertIn('Cam. Real a San Andrés No. 2203, C.P. 72823', html)
        self.assertIn(f'San Andrés Cholula, Puebla, {mexico.name}', html)

    def test_client_order_ref(self):
        order = self._create_order()
        self.assertNotIn('o_impsa_client_ref', self._render_html(order))
        order.client_order_ref = 'OC-PRUEBA-4521'
        html = self._render_html(order)
        self.assertIn('o_impsa_client_ref', html)
        self.assertIn('OC-PRUEBA-4521', html)

    def test_customer_signature(self):
        order = self._create_order()
        self.assertNotIn('Aceptado por el cliente:', self._render_html(order))
        order.write({
            'signature': 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==',
            'signed_by': 'FIRMANTE-PRUEBA-IMPSA',
        })
        html = self._render_html(order)
        self.assertIn('Aceptado por el cliente:', html)
        self.assertIn('FIRMANTE-PRUEBA-IMPSA', html)

    def test_custom_action_removed(self):
        self.assertFalse(self.env.ref('impsa_cylinder_survey.action_report_proforma_custom', raise_if_not_found=False))
