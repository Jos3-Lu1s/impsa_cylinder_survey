from odoo import Command, fields
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install', '-at_install')
class TestPurchaseOrderDefaultCode(AccountTestInvoicingCommon):
    """Validación de código interno al confirmar órdenes de compra."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product_with_code = cls.env['product.product'].create({
            'name': 'Empaque con código',
            'default_code': 'TEST-EMP',
            'type': 'consu',
            'purchase_method': 'purchase',
        })
        cls.product_freight = cls.env['product.product'].create({
            'name': 'Flete',
            'default_code': 'TEST-FLETE',
            'type': 'service',
            'purchase_method': 'purchase',
        })
        cls.product_without_code = cls.env['product.product'].create({
            'name': 'Empaque sin Código',
            'default_code': False,
            'type': 'consu',
            'purchase_method': 'purchase',
        })

    def _create_po(self, extra_lines=None):
        lines = [Command.create({
            'product_id': self.product_with_code.id,
            'product_qty': 5,
            'price_unit': 10.0,
        })]
        return self.env['purchase.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': lines + (extra_lines or []),
        })

    def _create_confirmed_po_with_downpayment(self):
        po = self._create_po()
        po.button_confirm()
        self.assertEqual(po.state, 'purchase')
        # Crea la sección de anticipos y una línea de anticipo sin producto
        po._create_downpayments([{
            'name': 'Anticipo',
            'product_qty': 0.0,
            'is_downpayment': True,
            'price_unit': 100.0,
            'order_id': po.id,
        }])
        self.assertTrue(po.order_line.filtered(lambda l: l.display_type and l.is_downpayment))
        self.assertTrue(po.order_line.filtered(lambda l: not l.display_type and l.is_downpayment and not l.product_id))
        return po

    def _create_bill(self, product):
        return self.env['account.move'].create({
            'move_type': 'in_invoice',
            'partner_id': self.partner_a.id,
            'invoice_date': fields.Date.today(),
            'invoice_line_ids': [Command.create({
                'product_id': product.id,
                'quantity': 1,
                'price_unit': 500.0,
            })],
        })

    def _add_bill_line_to_po(self, bill, po):
        """Agrega la línea de la factura a la OC con bill.to.po.wizard.
        El asistente espera los ids de account.move.line en negativo."""
        aml = bill.invoice_line_ids
        wizard = self.env['bill.to.po.wizard'].with_context(
            active_ids=[-aml.id],
        ).create({'purchase_order_id': po.id})
        wizard.action_add_to_po()
        return aml

    def test_confirm_with_section_and_note(self):
        po = self._create_po(extra_lines=[
            Command.create({'display_type': 'line_section', 'name': 'Sección', 'product_qty': 0.0}),
            Command.create({'display_type': 'line_note', 'name': 'Nota', 'product_qty': 0.0}),
        ])
        po.button_confirm()
        self.assertEqual(po.state, 'purchase')

    def test_confirm_blocks_product_without_code(self):
        po = self._create_po(extra_lines=[Command.create({
            'product_id': self.product_without_code.id,
            'product_qty': 1,
            'price_unit': 10.0,
        })])
        with self.assertRaises(ValidationError) as ctx:
            po.button_confirm()
        message = str(ctx.exception)
        self.assertIn('no tienen código interno (default_code)', message)
        self.assertIn(self.product_without_code.display_name, message)
        self.assertNotEqual(po.state, 'purchase')

    def test_bill_to_po_on_confirmed_order_with_downpayment(self):
        po = self._create_confirmed_po_with_downpayment()
        bill = self._create_bill(self.product_freight)
        aml = self._add_bill_line_to_po(bill, po)

        freight_line = po.order_line.filtered(lambda l: l.product_id == self.product_freight)
        self.assertEqual(len(freight_line), 1)
        self.assertEqual(aml.purchase_line_id, freight_line)
        self.assertEqual(po.state, 'purchase')

    def test_bill_to_po_blocks_product_without_code(self):
        po = self._create_confirmed_po_with_downpayment()
        bill = self._create_bill(self.product_without_code)
        with self.assertRaises(ValidationError) as ctx:
            self._add_bill_line_to_po(bill, po)
        self.assertIn(self.product_without_code.display_name, str(ctx.exception))
