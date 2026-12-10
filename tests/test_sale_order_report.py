import re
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

    # Personalizaciones de sección (SPEC 04)

    def _line(self, name, price, qty=1, **values):
        return Command.create({
            'product_id': self.product.id, 'name': name, 'product_uom_qty': qty, 'price_unit': price, **values,
        })

    def _section(self, name, display_type='line_section', **values):
        return Command.create({'display_type': display_type, 'name': name, **values})

    def _section_row(self, html, name):
        rows = re.findall(r'<tr[^>]*name="tr_section".*?</tr>', html, re.S)
        return next(row for row in rows if name in row)

    def test_collapse_prices(self):
        order = self._create_order([
            self._section('SECCION-SIN-PRECIOS', collapse_prices=True),
            self._line('PARTIDA-SIN-PRECIO', 61.50, qty=2),
        ])
        html = self._render_html(order)
        self.assertIn('PARTIDA-SIN-PRECIO', html)
        self.assertIn('123.00', self._section_row(html, 'SECCION-SIN-PRECIOS'))
        self.assertNotIn('61.50', html)

    def test_subsection_inherits_collapse_prices(self):
        order = self._create_order([
            self._section('SECCION-OCULTA', collapse_prices=True),
            self._section('SUB-HEREDADA', 'line_subsection'),
            self._line('PARTIDA-HEREDADA', 41.30),
            self._section('SECCION-NORMAL'),
            self._section('SUB-OCULTA', 'line_subsection', collapse_prices=True),
            self._line('PARTIDA-OCULTA', 52.40),
            self._section('SUB-HERMANA', 'line_subsection'),
            self._line('PARTIDA-HERMANA', 63.70),
        ])
        html = self._render_html(order)
        # Las bandas sí muestran el subtotal; el precio se busca fuera de ellas.
        without_bands = re.sub(r'<tr[^>]*name="tr_section".*?</tr>', '', html, flags=re.S)
        self.assertNotIn('41.30', without_bands)
        self.assertNotIn('o_impsa_section_total', self._section_row(html, 'SUB-HEREDADA'))
        self.assertNotIn('52.40', without_bands)
        # Una subsección hermana no hereda Ocultar precios de la anterior.
        product_rows = re.findall(r'<tr[^>]*name="tr_product".*?</tr>', html, re.S)
        sibling_row = next(row for row in product_rows if 'PARTIDA-HERMANA' in row)
        self.assertIn('63.70', sibling_row)

    def test_collapse_composition(self):
        order = self._create_order([
            self._section('SECCION-COMPUESTA', collapse_composition=True),
            self._line('PARTIDA-COMPUESTA-A', 100.0),
            self._line('PARTIDA-COMPUESTA-B', 25.0, qty=2),
        ])
        html = self._render_html(order)
        self.assertNotIn('PARTIDA-COMPUESTA-A', html)
        self.assertNotIn('PARTIDA-COMPUESTA-B', html)
        # Una sola fila, como el core: sin banda aparte.
        self.assertNotIn('name="tr_section"', html)
        summaries = re.findall(r'<tr[^>]*name="tr_section_summary".*?</tr>', html, re.S)
        self.assertEqual(len(summaries), 1)
        summary = summaries[0]
        self.assertIn('o_impsa_section', summary)
        self.assertIn('SECCION-COMPUESTA', summary)
        self.assertIn('Unidades', summary)
        self.assertIn('150.00', summary)

    def test_section_subtotals(self):
        order = self._create_order([
            self._section('SECCION-UNO'),
            self._line('PARTIDA-UNO', 210.0),
            self._section('SECCION-DOS'),
            self._line('PARTIDA-DOS', 330.0),
        ])
        html = self._render_html(order)
        for name, amount in (('SECCION-UNO', '210.00'), ('SECCION-DOS', '330.00')):
            total = re.search(r'o_impsa_section_total.*?</td>', self._section_row(html, name), re.S).group()
            self.assertIn(amount, total)

    def test_optional_section(self):
        order = self._create_order([
            self._section('SECCION-OPCIONAL', is_optional=True),
            self._line('PARTIDA-OPCIONAL', 77.70, qty=0),
        ])
        html = self._render_html(order)
        band = self._section_row(html, 'SECCION-OPCIONAL')
        self.assertIn('(OPCIONAL)', band)
        self.assertNotIn('o_impsa_section_total', band)
        self.assertIn('77.70', html)

    def test_unsupported_warning(self):
        self.assertFalse(self._create_order().report_unsupported_warning)

        order = self._create_order([self._line('PARTIDA-DESCUENTO', 100.0, discount=10.0)])
        self.assertIn('descuentos', order.report_unsupported_warning)

        country = self.env.company.account_fiscal_country_id
        taxes = self.env['account.tax'].create([{
            'name': f'Impuesto prueba {amount}', 'amount': amount, 'type_tax_use': 'sale',
            'country_id': country.id,
            'tax_group_id': self.env['account.tax.group'].create({
                'name': f'Grupo prueba {amount}', 'country_id': country.id,
            }).id,
        } for amount in (16.0, 8.0)])
        order = self._create_order([self._line('PARTIDA-IMPUESTOS', 100.0, tax_ids=[Command.set(taxes.ids)])])
        self.assertIn('varios impuestos', order.report_unsupported_warning)

        order = self._create_order([self._line('PARTIDA-DOCENA', 100.0, product_uom_id=self.env.ref('uom.product_uom_dozen').id)])
        self.assertIn('unidades de medida', order.report_unsupported_warning)
