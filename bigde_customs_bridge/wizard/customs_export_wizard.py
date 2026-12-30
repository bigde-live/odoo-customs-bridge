import base64
import io
import json
import urllib.error
import urllib.request
import zipfile
from xml.sax.saxutils import escape

from odoo import fields, models
from odoo.exceptions import UserError

TARGET_FORMATS = [
    ("asycuda_sad", "SIDUNEA / ASYCUDAWorld SAD XML"),
    ("wco_dec_dms2", "OMA / WCO v3.6 DEC-DMS:2 (CAMCIS / UK CDS)"),
    ("unipass_cdes", "UNI-PASS CDES SOAP (CAMCIS / TANCIS / ECUAPASS)"),
    ("eu_ncts_p5", "UE / CTC NCTS Fase 5 (CC015C)"),
    ("cargowise_universal", "CargoWise UniversalShipment v1.1"),
    ("edifact_cusdec", "UN/EDIFACT CUSDEC D.96B"),
]

STEP_ROLES = [
    ("auto", "Automático según documento"),
    ("transit_t1", "Tránsito suspensivo (T1 / IM8)"),
    ("final_home_use", "Destino final (Consumo IM4)"),
    ("erp_copy", "Copia para ERP"),
]


class CustomsExportWizard(models.TransientModel):
    _name = "bigde.customs.export.wizard"
    _description = "Exportar Cadena XML Aduanero via CustomsBridge"

    res_model = fields.Char(required=True)
    res_id = fields.Integer(required=True)
    target_format = fields.Selection(selection=TARGET_FORMATS, string="Salida 1 (Sistema)", default="asycuda_sad", required=True)
    step_role_1 = fields.Selection(selection=STEP_ROLES, string="Rol Salida 1", default="auto", required=True)
    target_format_2 = fields.Selection(selection=TARGET_FORMATS, string="Salida 2 (Opcional)")
    step_role_2 = fields.Selection(selection=STEP_ROLES, string="Rol Salida 2", default="auto")
    target_format_3 = fields.Selection(selection=TARGET_FORMATS, string="Salida 3 (Opcional)")
    step_role_3 = fields.Selection(selection=STEP_ROLES, string="Rol Salida 3", default="auto")
    regime_code = fields.Selection(
        selection=[
            ("TR", "TR / T1 — Tránsito Suspensivo (8000)"),
            ("IM4", "IM4 — Despacho a Consumo (4000)"),
        ],
        string="Régimen Origen",
        default="TR",
        required=True,
    )
    guarantee_reference = fields.Char(
        string="Referencia Garantía (Acquit / GRN)",
        default="ACQUIT-TRANSIT-2026-PENDING",
    )
    audit_status = fields.Char(string="Estado Escudo T1", readonly=True)
    audit_summary = fields.Text(string="Auditoría Antidoble Imposición", readonly=True)
    output_filename = fields.Char(readonly=True)
    output_file = fields.Binary(string="Fichero / Paquete ZIP", readonly=True)

    def _build_cargowise_payload(self):
        record = self.env[self.res_model].browse(self.res_id)
        if not record.exists():
            raise UserError("Registro de origen no encontrado.")

        company = record.company_id or self.env.company
        partner = record.partner_id
        exp_country = (company.country_id.code or "ES").upper()
        dst_country = (partner.country_id.code or "TD").upper()
        currency = (
            record.currency_id.name
            if hasattr(record, "currency_id") and record.currency_id
            else company.currency_id.name
        ) or "EUR"

        lines = []
        if self.res_model == "account.move":
            for l in record.invoice_line_ids.filtered(lambda x: x.display_type == "product"):
                qty = max(1, int(l.quantity or 1))
                wt = max(1.0, float(l.product_id.weight or 10.0) * qty)
                hs = (getattr(l.product_id, "hs_code", "") or "84295200").replace(".", "")[:8]
                lines.append((qty, l.name or l.product_id.name or "GOODS", hs, wt, float(l.price_subtotal or 0.0)))
        else:
            for m in record.move_ids_without_package:
                qty = max(1, int(m.product_uom_qty or 1))
                wt = max(1.0, float(m.product_id.weight or 10.0) * qty)
                hs = (getattr(m.product_id, "hs_code", "") or "84295200").replace(".", "")[:8]
                lines.append((qty, m.product_id.name or "GOODS", hs, wt, float((m.product_id.list_price or 100.0) * qty)))

        if not lines:
            lines.append((1, "GENERAL CARGO", "84295200", 100.0, 1000.0))

        total_packs = sum(x[0] for x in lines)
        total_weight = sum(x[3] for x in lines)
        total_value = sum(x[4] for x in lines)
        proc_code = "8000" if self.regime_code == "TR" else "4000"
        duty_susp = "true" if self.regime_code == "TR" else "false"

        packing_xml = "\n".join(
            f"""          <PackingLine>
            <PackQty>{qty}</PackQty>
            <PackType><Code>PK</Code></PackType>
            <GoodsDescription>{escape(desc)}</GoodsDescription>
            <HarmonisedCode>{escape(hs)}</HarmonisedCode>
            <Weight>{wt:.2f}</Weight>
            <NetWeight>{wt:.2f}</NetWeight>
            <Price>{val:.2f}</Price>
          </PackingLine>"""
            for qty, desc, hs, wt, val in lines
        )

        return f"""<?xml version="1.0" encoding="UTF-8"?>
<UniversalInterchange xmlns="http://www.cargowise.com/Schemas/Universal/2011/11" version="1.1">
  <Header><SenderID>ODOO_BIGDE_CONNECTOR</SenderID><RecipientID>CUSTOMSBRIDGE</RecipientID></Header>
  <Body>
    <UniversalShipment xmlns="http://www.cargowise.com/Schemas/Universal/2011/11" version="1.1">
      <Shipment>
        <WayBillNumber>{escape(record.name or "ODOO-DOC")}</WayBillNumber>
        <PortOfLoading><Code>{escape(exp_country)}</Code></PortOfLoading>
        <PortOfDischarge><Code>{escape(exp_country)}PRT</Code></PortOfDischarge>
        <PortOfDestination><Code>{escape(dst_country)}</Code></PortOfDestination>
        <TotalOuterPacks>{total_packs}</TotalOuterPacks>
        <TotalWeight>{total_weight:.2f}</TotalWeight>
        <TotalWeightUnit><Code>KG</Code></TotalWeightUnit>
        <GoodsValue>{total_value:.2f}</GoodsValue>
        <GoodsValueCurrency><Code>{escape(currency)}</Code></GoodsValueCurrency>
        <OrganizationAddressCollection>
          <OrganizationAddress>
            <AddressType>ConsignorDocumentaryAddress</AddressType>
            <CompanyName>{escape(company.name)}</CompanyName>
            <RegistrationNumber>{escape(company.vat or "EXPORTER")}</RegistrationNumber>
            <Country><Code>{escape(exp_country)}</Code></Country>
          </OrganizationAddress>
          <OrganizationAddress>
            <AddressType>ConsigneeDocumentaryAddress</AddressType>
            <CompanyName>{escape(partner.name or "CONSIGNEE")}</CompanyName>
            <RegistrationNumber>{escape(partner.vat or "CONSIGNEE")}</RegistrationNumber>
            <Country><Code>{escape(dst_country)}</Code></Country>
          </OrganizationAddress>
        </OrganizationAddressCollection>
        <PackingLineCollection>
{packing_xml}
        </PackingLineCollection>
        <NoteCollection>
          <Note><Description>CB_DOSSIER_ID</Description><NoteText>{escape(record.name or "ODOO-DOC")}</NoteText></Note>
          <Note><Description>CB_DECL_CODE</Description><NoteText>{escape(self.regime_code)}</NoteText></Note>
          <Note><Description>CB_PROC_CODE</Description><NoteText>{proc_code}</NoteText></Note>
          <Note><Description>CB_DUTY_SUSPENDED</Description><NoteText>{duty_susp}</NoteText></Note>
          <Note><Description>CB_GUARANTEE_REF</Description><NoteText>{escape(self.guarantee_reference or "")}</NoteText></Note>
        </NoteCollection>
      </Shipment>
    </UniversalShipment>
  </Body>
</UniversalInterchange>"""

    def action_export_customs_xml(self):
        icp = self.env["ir.config_parameter"].sudo()
        api_key = (icp.get_param("bigde_customs_bridge.api_key") or "").strip()
        endpoint_base = (
            icp.get_param("bigde_customs_bridge.endpoint_url")
            or "https://customs.bigde.live"
        ).rstrip("/")

        targets = [self.target_format]
        roles = [self.step_role_1 or "auto"]
        if self.target_format_2:
            targets.append(self.target_format_2)
            roles.append(self.step_role_2 or "auto")
        if self.target_format_3:
            targets.append(self.target_format_3)
            roles.append(self.step_role_3 or "auto")

        path = "/v1/translate" if api_key else "/v1/demo-translate"
        payload_xml = self._build_cargowise_payload()
        req_body = json.dumps(
            {
                "sourceFormat": "auto",
                "targetFormats": targets,
                "stepRoles": roles,
                "payload": payload_xml,
            }
        ).encode("utf-8")

        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        req = urllib.request.Request(f"{endpoint_base}{path}", data=req_body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            detail = err.read().decode("utf-8", errors="ignore")
            raise UserError(f"CustomsBridge API error ({err.code}): {detail}")
        except Exception as err:
            raise UserError(f"CustomsBridge connection failed: {err}")

        audit = data.get("transitAudit", {})
        alerts = "\n".join(f"[{a.get('severity')}] {a.get('code')}: {a.get('message')}" for a in audit.get("alerts", []))
        outputs = data.get("outputs") or []

        if len(outputs) > 1:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for out in outputs:
                    fname = out.get("suggestedFilename") or f"paso_{out.get('stepNumber', 1)}.xml"
                    zf.writestr(fname, out.get("translatedPayload", "").encode("utf-8"))
            raw_bytes = buf.getvalue()
            filename = "customsbridge_paquete_aduanero.zip"
        else:
            ext = data.get("fileExtension", "xml")
            raw_bytes = (data.get("translatedPayload") or "").encode("utf-8")
            filename = f"customs_{self.target_format}.{ext}"

        self.write(
            {
                "audit_status": audit.get("status", "UNKNOWN"),
                "audit_summary": alerts or "OK",
                "output_filename": filename,
                "output_file": base64.b64encode(raw_bytes),
            }
        )
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }
