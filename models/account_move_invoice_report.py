"""Valores para el PDF de factura CFDI personalizado.

TODO el mapeo "campo del diseño -> dato de Odoo" vive en `_impsa_report_values()`.
La plantilla QWeb (report/report_invoice_cfdi.xml) solo pinta lo que este método
devuelve, así que para cambiar de dónde sale un dato solo se toca este archivo.
"""

from datetime import date, datetime

from odoo import models

try:
    from num2words import num2words
except ImportError:  # num2words es dependencia de Odoo, pero por si acaso
    num2words = None


TIPO_COMPROBANTE = {
    "out_invoice": ("Factura", "I - Ingreso"),
    "out_refund": ("Nota de crédito", "E - Egreso"),
}

METODO_PAGO = {
    "PUE": "PUE - Pago en una sola exhibición",
    "PPD": "PPD - Pago en parcialidades o diferido",
}

UNIDADES_SAT = {
    "H87": "Pieza", "EA": "Elemento", "XUN": "Unidad", "E48": "Unidad de servicio",
    "ACT": "Actividad", "SET": "Conjunto", "KT": "Kit", "PR": "Par", "XLT": "Lote",
    "XBX": "Caja", "XPK": "Paquete", "MTR": "Metro", "CMT": "Centímetro",
    "MMT": "Milímetro", "INH": "Pulgada", "FOT": "Pie", "MTK": "Metro cuadrado",
    "MTQ": "Metro cúbico", "KGM": "Kilogramo", "GRM": "Gramo", "TNE": "Tonelada",
    "LBR": "Libra", "LTR": "Litro", "MLT": "Mililitro", "GLL": "Galón",
    "HUR": "Hora", "DAY": "Día",
}

LEYENDA_PAGO = {
    "PUE": "*** PAGO EN UNA SOLA EXHIBICIÓN ***",
    "PPD": "*** PAGO EN PARCIALIDADES O DIFERIDO ***",
}


class AccountMove(models.Model):
    _inherit = "account.move"

    # ------------------------------------------------------------------
    # Enganche: hace que "Imprimir", "PDF de la factura" y "PDF sin pago"
    # usen nuestro diseño en facturas y notas de crédito de cliente.
    # ------------------------------------------------------------------
    def _get_name_invoice_report(self):
        self.ensure_one()
        if self.move_type in TIPO_COMPROBANTE:
            return "impsa_cylinder_survey.report_invoice_document_cfdi"
        return super()._get_name_invoice_report()

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------
    @staticmethod
    def _impsa_get(record, fname, default=False):
        """Lee un campo solo si existe (algunos vienen de l10n_mx_edi)."""
        if record and fname in record._fields:
            return record[fname] or default
        return default

    @classmethod
    def _impsa_sel_label(cls, record, fname):
        """Etiqueta legible de un campo selection."""
        value = cls._impsa_get(record, fname)
        if not value:
            return ""
        field = record._fields[fname]
        if field.type != "selection":
            return str(value)
        try:
            options = field._description_selection(record.env)
        except Exception:  # noqa: BLE001 - por si cambia la API interna
            options = (
                field.selection if isinstance(field.selection, (list, tuple)) else []
            )
        return dict(options).get(value, value)

    @classmethod
    def _impsa_code_label(cls, record, fname):
        """'601 - General de Ley Personas Morales' a partir de un selection."""
        code = cls._impsa_get(record, fname)
        if not code:
            return ""
        label = cls._impsa_sel_label(record, fname)
        return code if label == code else f"{code} - {label}"

    def _impsa_money(self, amount):
        cur = self.currency_id
        return f'{cur.symbol or "$"}{amount:,.{cur.decimal_places}f}'

    @staticmethod
    def _impsa_split_dt(value):
        """Devuelve (dd/mm/aaaa, hh:mm:ss) a partir de str/date/datetime."""
        if not value:
            return "", ""
        if isinstance(value, str):
            txt = value.strip().replace("T", " ")
            for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
                try:
                    value = datetime.strptime(txt[:19] if " " in txt else txt[:10], fmt)
                    break
                except ValueError:
                    continue
            else:
                return txt, ""
        if isinstance(value, datetime):
            return value.strftime("%d/%m/%Y"), value.strftime("%H:%M:%S")
        if isinstance(value, date):
            return value.strftime("%d/%m/%Y"), ""
        return str(value), ""

    def _impsa_amount_to_text(self):
        if hasattr(self, "_l10n_mx_edi_cfdi_amount_to_text"):
            try:
                return self._l10n_mx_edi_cfdi_amount_to_text()
            except Exception:  # noqa: BLE001 - si falla usamos el nuestro
                pass
        total = self.amount_total
        entero = int(total)
        centavos = int(round((total - entero) * 100))
        moneda = (
            "PESOS"
            if self.currency_id.name == "MXN"
            else (self.currency_id.currency_unit_label or "").upper()
        )
        sufijo = "M.N." if self.currency_id.name == "MXN" else self.currency_id.name
        letras = num2words(entero, lang="es").upper() if num2words else str(entero)
        return f"{letras} {moneda} {centavos:02d}/100 {sufijo}"

    @staticmethod
    def _impsa_breakable(text):
        """Inserta espacios de ancho cero para que el motor PDF pueda partir
        cadenas largas sin espacios (sellos, cadena original)."""
        if not text:
            return ""
        return "\u200b".join(text[i : i + 2] for i in range(0, len(text), 2))

    def _impsa_condiciones_pago(self):
        """Texto de condiciones de pago a partir del plazo de pago de Odoo.
        '30 días' -> 'Pago a 30 días'; 'Fin del siguiente mes' -> 'Pago a fin del
        siguiente mes'; los demás ('Pago inmediato', '2/7 neto 30'...) tal cual."""
        import re
        name = (self.invoice_payment_term_id.name or '').strip()
        if not name:
            if self.invoice_date_due:
                return f'Vence el {self.invoice_date_due.strftime("%d/%m/%Y")}'
            return ''
        if re.match(r'^\d+\s*d[ií]as', name, re.IGNORECASE):
            return f'Pago a {name}'
        if name.lower().startswith('fin del'):
            return f'Pago a {name[0].lower()}{name[1:]}'
        return name
    
    
    def _impsa_pedimentos(self, line):
        """Pedimentos de la línea con su Fecha (la misma que usa Odoo en su PDF)
        y su Aduana (Puerto de Entrada del Costo en destino)."""
        import re
        # Números de pedimento de la línea, igual que el PDF estándar de Odoo
        if hasattr(line, "_l10n_mx_edi_get_custom_numbers"):
            numeros = line._l10n_mx_edi_get_custom_numbers() or []
        else:
            customs = self._impsa_get(line, "l10n_mx_edi_customs_number", "")
            numeros = [n.strip() for n in customs.split(",") if n.strip()]
        if not numeros:
            return []
        # Fechas por pedimento, mismo método que usa Odoo ("Fecha de Pedimento")
        fechas = {}
        if hasattr(self, "_l10n_mx_edi_get_formatted_date_per_customs_number"):
            try:
                fechas = self._l10n_mx_edi_get_formatted_date_per_customs_number() or {}
            except Exception:  # noqa: BLE001
                fechas = {}
        # Aduana: campo "Puerto de Entrada" del Costo en destino
        LC = self.env["stock.landed.cost"].sudo() if "stock.landed.cost" in self.env else None
        num_field = "l10n_mx_edi_customs_number"
        aduana_field = None
        if LC is not None:
            aduana_field = next(
                (n for n, f in LC._fields.items() if f.string == "Puerto de Entrada"), None
            )
        result = []
        for numero in numeros:
            fecha, _hora = self._impsa_split_dt(fechas.get(numero) or "")
            aduana = ""
            digits = re.sub(r"\D", "", numero)
            if LC is not None and aduana_field and num_field in LC._fields and digits:
                costs = LC.search([(num_field, "ilike", digits[-7:])], order="date desc")
                cost = costs.filtered(
                    lambda c: re.sub(r"\D", "", c[num_field] or "") == digits
                ).sorted(lambda c: c.state != "done")[:1]
                if cost:
                    fld = cost._fields[aduana_field]
                    val = cost[aduana_field]
                    if fld.type == "many2one":
                        val = val.display_name
                    elif fld.type == "selection":
                        val = dict(fld._description_selection(cost.env)).get(val, val)
                    aduana = val or ""
            result.append({"numero": numero, "aduana": aduana, "fecha": fecha})
        return result
    
    @staticmethod
    def _impsa_partner_address(partner):
        street = ", ".join(p for p in [partner.street, partner.street2] if p)
        city_line = ", ".join(
            p
            for p in [partner.city, partner.state_id.name, partner.country_id.name]
            if p
        )
        if partner.zip:
            city_line = f"{city_line} CP: {partner.zip}"
        return street, city_line

    # ------------------------------------------------------------------
    # Todos los valores que pinta el diseño
    # ------------------------------------------------------------------
    def _impsa_spanish_lang(self):
        """Código de idioma español instalado (es_MX, es_419, es_ES...)."""
        installed = [code for code, _name in self.env["res.lang"].get_installed()]
        for code in ("es_MX", "es_419", "es_ES"):
            if code in installed:
                return code
        return next(
            (code for code in installed if code.startswith("es")), self.env.lang
        )

    @staticmethod
    def _impsa_line_name(line):
        """Devuelve la descripción de la línea sin la referencia interna [default_code]."""
        raw = line.name or line.product_id.name or ""
        code = line.product_id.default_code
        if code and raw:
            prefix = f"[{code}]"
            if raw.startswith(prefix):
                raw = raw[len(prefix):].lstrip()
            else:
                raw = raw.replace(f"{prefix} ", "").replace(prefix, "").strip()
        return raw

    def _impsa_report_values(self):
        self.ensure_one()
        # Todos los textos (unidades SAT, régimen, plazos...) en español
        self = self.with_context(lang=self._impsa_spanish_lang())  # noqa: PLW0642
        company = self.company_id
        emisor_p = company.partner_id
        receptor_p = self.partner_id
        receptor_c = self.commercial_partner_id

        # Datos del CFDI timbrado (XML adjunto) que ya calcula l10n_mx_edi
        cfdi = {}
        if hasattr(self, "_l10n_mx_edi_get_extra_invoice_report_values"):
            try:
                cfdi = self._l10n_mx_edi_get_extra_invoice_report_values() or {}
            except Exception:  # noqa: BLE001
                cfdi = {}

        titulo, tipo_comprobante = TIPO_COMPROBANTE.get(self.move_type, ("Factura", ""))
        policy = self._impsa_get(self, "l10n_mx_edi_payment_policy", "")
        forma = self._impsa_get(self, "l10n_mx_edi_payment_method_id")

        emi_street, emi_city = self._impsa_partner_address(emisor_p)
        fecha_cert, hora_cert = self._impsa_split_dt(cfdi.get("stamp_date"))
        fecha_emi, hora_emi = self._impsa_split_dt(
            cfdi.get("emission_date_str")
            or self._impsa_get(self, "l10n_mx_edi_post_time")
            or self.invoice_date
        )

        country = receptor_c.country_id
        country_code = "MEX" if country.code == "MX" else (country.code or "")

        # ---- Conceptos ----
        lines = []
        for line in self.invoice_line_ids:
            if line.display_type in ("line_section", "line_note"):
                lines.append({"kind": line.display_type, "name": line.name or ""})
                continue
            if line.display_type != "product":
                continue
            uom = line.product_uom_id
            prod_sat = self._impsa_get(line.product_id, "unspsc_code_id")
            uom_sat = self._impsa_get(uom, "unspsc_code_id")
            customs = self._impsa_get(line, "l10n_mx_edi_customs_number", "")
            lines.append(
                {
                    "kind": "product",
                    "qty": f"{line.quantity:,.2f}",
                    "uom": uom.name or "",
                    "uom_sat": (UNIDADES_SAT.get(uom_sat.code) or uom_sat.name) if uom_sat else "",
                    "sat_code": prod_sat.code if prod_sat else "",
                    "name": self._impsa_line_name(line),
                    "desc": " ".join(p for p in [prod_sat.code if prod_sat else "", self._impsa_line_name(line)] if p),
                    "customs": customs,
                    "pedimentos": self._impsa_pedimentos(line),
                    "discount": f"{line.discount:g}%" if line.discount else "",
                    "price_unit": self._impsa_money(line.price_unit),
                    "subtotal": self._impsa_money(line.price_subtotal),
                }
            )

        # ---- Impuestos (trasladados y retenidos) agrupados ----
        taxes = {}
        for tl in self.line_ids.filtered("tax_line_id"):
            key = tl.tax_line_id.tax_group_id.name or tl.tax_line_id.name
            taxes[key] = taxes.get(key, 0.0) + tl.amount_currency * self.direction_sign
        tax_rows = [
            {"name": k, "amount": self._impsa_money(v)} for k, v in taxes.items()
        ]

        return {
            "titulo": titulo,
            "folio": self.name if self.name != "/" else "",
            "logo": company.logo,
            "emisor": {
                "name": company.name,
                "rfc": company.vat or "",
                "street": emi_street,
                "city": emi_city,
                "phone": emisor_p.phone or "",
                "email_web": ", ".join(
                    p for p in [emisor_p.email, company.website] if p
                ),
                "regimen": self._impsa_code_label(company, "l10n_mx_edi_fiscal_regime"),
            },
            "receptor": {
                "name": receptor_c.name or "",
                "contact": receptor_p.name if receptor_p != receptor_c else "",
                "rfc": receptor_c.vat or "",
                "street": receptor_c.street or "",
                "street2": receptor_c.street2 or "",
                "city": ", ".join(
                    p for p in [receptor_c.city, receptor_c.state_id.name] if p
                ),
                "zip": receptor_c.zip or "",
                "country": country_code,
                "regimen_code": self._impsa_get(
                    receptor_c, "l10n_mx_edi_fiscal_regime", ""
                ),
                "regimen_name": self._impsa_sel_label(
                    receptor_c, "l10n_mx_edi_fiscal_regime"
                ),
            },
            "uuid": cfdi.get("uuid")
            or self._impsa_get(self, "l10n_mx_edi_cfdi_uuid", ""),
            "lugar_expedicion": cfdi.get("expedition")
            or " - ".join(
                p
                for p in [
                    company.zip,
                    ", ".join(
                        x for x in [company.city, company.state_id.name] if x
                    ).upper(),
                ]
                if p
            ),
            "fecha_cert": fecha_cert,
            "hora_cert": hora_cert,
            "num_proveedor": self._impsa_get(self, "supplier_number", ""),
            "orden_compra": self._impsa_get(self, "customer_po", ""),
            "uso_cfdi": self._impsa_code_label(self, "l10n_mx_edi_usage"),
            "condiciones_pago": self._impsa_condiciones_pago(),
            "metodo_pago": METODO_PAGO.get(policy, policy),
            "forma_pago": f"{forma.code} - {forma.name}" if forma else "",
            "fecha_emision": fecha_emi,
            "hora_emision": hora_emi,
            "cert_emisor": cfdi.get("certificate_number", ""),
            "cert_sat": cfdi.get("certificate_sat_number", ""),
            "tipo_comprobante": tipo_comprobante,
            "lines": lines,
            "subtotal": self._impsa_money(self.amount_untaxed),
            "taxes": tax_rows,
            "total": self._impsa_money(self.amount_total),
            "total_letra": self._impsa_amount_to_text(),
            "cadena": self._impsa_breakable(cfdi.get("cadena", "")),
            "sello": self._impsa_breakable(cfdi.get("sello", "")),
            "sello_sat": self._impsa_breakable(cfdi.get("sello_sat", "")),
            "qr_src": cfdi.get("barcode_src", ""),
            "leyenda_pago": LEYENDA_PAGO.get(policy, ""),
            "timbrado": bool(
                cfdi.get("uuid") or self._impsa_get(self, "l10n_mx_edi_cfdi_uuid")
            ),
        }
