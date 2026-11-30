"""Logo y dirección del encabezado según el país del cliente.

Regla:
  - Cliente de México (o sin país) -> logo negro + dirección normal de la compañía.
  - Cliente de cualquier otro país -> logo amarillo + la dirección DEL CLIENTE
    (la que tiene capturada en su contacto: calle, colonia, ciudad, estado,
    país y CP).

Los logos viven dentro del módulo, en static/src/img/.
Este archivo NO cambia el diseño ni otros datos: solo reemplaza el logo y
las dos líneas de dirección que ya calcula _impsa_report_values().
"""
import base64
import logging

from odoo import models
from odoo.tools import file_open

_logger = logging.getLogger(__name__)

MODULO = 'impsa_cylinder_survey'
LOGO_MEXICO = 'static/src/img/logo_impsa_mexico.png'
LOGO_INTERNACIONAL = 'static/src/img/logo_impsa_internacional.png'


class AccountMove(models.Model):
    _inherit = 'account.move'

    @staticmethod
    def _impsa_logo_modulo(ruta):
        """Lee un logo de static/src/img y lo regresa en base64 (o False)."""
        try:
            with file_open(f'{MODULO}/{ruta}', 'rb') as f:
                return base64.b64encode(f.read())
        except Exception as e:  # noqa: BLE001
            _logger.warning('IMPSA LOGO: no pude leer %s/%s -> %s', MODULO, ruta, e)
            return False

    @staticmethod
    def _impsa_formatear_direccion(addr):
        """Dos líneas de dirección, con el mismo formato que la de México."""
        street = ', '.join(p for p in (addr.street, addr.street2) if p)
        lugar = ', '.join(p for p in (addr.city, addr.state_id.name, addr.country_id.name) if p)
        if addr.zip:
            lugar = f'{lugar} CP: {addr.zip}' if lugar else f'CP: {addr.zip}'
        return street, lugar

    def _impsa_report_values(self):
        values = super()._impsa_report_values()
        cliente = self.partner_id
        country = cliente.country_id or cliente.commercial_partner_id.country_id
        _logger.info('IMPSA LOGO: factura %s, cliente %s, pais %s',
                     self.name, cliente.display_name, country.code or 'SIN PAIS')

        # México o sin país: logo negro, dirección sin cambios.
        if not country or country.code == 'MX':
            values['logo'] = self._impsa_logo_modulo(LOGO_MEXICO) or values.get('logo')
            return values

        # Internacional: logo amarillo + dirección del cliente.
        values['logo'] = self._impsa_logo_modulo(LOGO_INTERNACIONAL) or values.get('logo')
        emisor = dict(values.get('emisor') or {})
        emisor['street'], emisor['city'] = self._impsa_formatear_direccion(cliente)
        values['emisor'] = emisor
        return values
