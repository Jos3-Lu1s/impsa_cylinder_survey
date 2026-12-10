from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestCrmLeadName(TransactionCase):
    """Las oportunidades nacen sin nombre: ni automático ni con espacio."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({'name': 'Cliente Nombre Oportunidad'})
        cls.other_partner = cls.env['res.partner'].create({'name': 'Otro Cliente'})
        cls.stage = cls.env['crm.stage'].create({'name': 'Oportunidad Test', 'stage_type': 'none'})
        cls.Lead = cls.env['crm.lead'].with_context(default_type='opportunity')

    def test_default_get_sin_nombre(self):
        defaults = self.Lead.with_context(default_stage_id=self.stage.id).default_get(['name', 'partner_id'])
        self.assertFalse(defaults.get('name'))

    def test_cliente_no_rellena_nombre(self):
        form = Form(self.Lead.with_context(default_stage_id=self.stage.id))
        form.partner_id = self.partner
        self.assertFalse(form.name)

    def test_create_conserva_nombre(self):
        lead = self.Lead.create({
            'name': 'Cilindro de prueba',
            'partner_id': self.partner.id,
            'stage_id': self.stage.id,
        })
        self.assertEqual(lead.name, 'Cilindro de prueba')

    def test_cambio_de_cliente_conserva_nombre(self):
        form = Form(self.Lead.with_context(default_stage_id=self.stage.id))
        form.name = 'Reparación de vástago'
        form.partner_id = self.partner
        lead = form.save()
        with Form(lead) as edit:
            edit.partner_id = self.other_partner
        self.assertEqual(lead.name, 'Reparación de vástago')
