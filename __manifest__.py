{
    "name": "IMPSA: Levantamiento y Costeo de Cilindros",
    "summary": """
        Levantamiento técnico, Análisis de Precios Unitarios (APU), Cotizaciones y Suministros.
    """,
    "description": """
Gestión Integral de Taller de Cilindros (IMPSA)
==============================================

Módulo centralizado para el control de ingeniería y flujo comercial de cilindros. 
Optimiza la transición desde el levantamiento físico en taller hasta la generación de suministros y cotizaciones.

Características Principales:
---------------------------
* **Levantamiento Técnico (Survey):** Registro de dimensiones físicas, materiales, sellos y accesorios.
* **Ingeniería y Grupos:** Organización de cilindros por grupos técnicos para estandarización.
* **Análisis de Precios Unitarios (APU):** Motor de costeo detallado con márgenes configurables para materiales y mano de obra.
* **Integración Comercial:** Vinculación directa con CRM (Oportunidades) y Ventas (Sale Orders).
* **Gestión de Suministros:** Generación automática de Órdenes de Compra a proveedores basadas en los sellos detectados en el levantamiento.

Integración con procesos:
-------------------------
1. CRM -> Levantamiento -> APU -> Cotización -> Orden de Compra.
    """,
    "author": "Tekuno",
    "website": "https://tekuno.mx/",
    "category": "Manufacturing/Operations",
    "version": "19.0.1.0.0",
    "depends": [
        "base",
        "crm",
        "mail",
        "purchase",
        "sale_crm",
        "sale_management",
        "sale_stock",
        "mrp",
        "sale_mrp",
        "hr",  #'approvals'
        "account",
        "l10n_mx_edi_landing",
        "product_unspsc",
    ],
    "data": [
        "security/security.xml",
        "security/ir.model.access.csv",
        "data/ir_sequence_data.xml",
        "data/cylinder_data.xml",
        "data/sale_temp_product_data.xml",
        #'data/approval_data.xml',
        #'data/employee_data.xml',
        "report/report_actions.xml",
        "data/paperformat_invoice_cfdi.xml",
        "report/report_invoice_cfdi.xml",
        "views/cylinder_survey_views.xml",
        "views/cylinder_options_views.xml",
        "views/cylinder_materials_views.xml",
        "views/accessory_type_views.xml",
        "views/crm_adition.xml",
        "views/purchase_views.xml",
        # "views/approval_request_views.xml",
        "report/sale_order_reports.xml",
        "report/sale_order_templates.xml",
        "report/report_cut_order.xml",
        "views/apu_survey_views.xml",
        "views/apu_manufacture_views.xml",
        "views/integration_menu.xml",
        "views/saler_view.xml",
        "views/hr_department_inherit_view.xml",
        "views/res_partner_inherit_view.xml",
        "views/apu_survey_actions_views.xml",
        "views/pricelist_access.xml",
        "views/apu_survey_passw_view.xml",
        "views/apu_survey_margins_views.xml",
        "views/crm_stage_change.xml",
        "views/res_partner_bank_views.xml",
        "views/account_move_inherit_view.xml",
        "views/stock_landed_cost_inherit_views.xml",
        "views/product_category_inherit_views.xml",
        "views/mrp_unbuild_control_views.xml",
        "wizard/sale_temp_product_wizard_views.xml",
        "wizard/apu_duplicate_wizard_views.xml",
        'report/purchase_order_templates.xml',
    ],
    "assets": {
        "web.assets_backend": [
            "impsa_cylinder_survey/static/src/css/crm_hide_send.css",
            "impsa_cylinder_survey/static/src/js/date_after_field.js",
            "impsa_cylinder_survey/static/src/js/cut_label_print.js",
            "impsa_cylinder_survey/static/src/views/impsa_mo_group_list.js",
            "impsa_cylinder_survey/static/src/views/impsa_mo_group_list.xml",
            "impsa_cylinder_survey/static/src/js/sale_temp_product_field.js",
            "impsa_cylinder_survey/static/src/js/product_mto_confirm.js",
            "impsa_cylinder_survey/static/src/css/sale_order_line_controls.css",
        ],
        "web.report_assets_common": [
            "impsa_cylinder_survey/static/src/scss/report_sale_order.scss",
            "impsa_cylinder_survey/static/src/scss/report_purchase_order.scss",
        ],
    },
    "installable": True,
    "application": False,
    "license": "LGPL-3",
}
