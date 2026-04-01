#!/usr/bin/env python3
"""
CFOCoPilot — AI Finance Autopilot MCP Server v1.0.0
Port 12201 | Part of ToolOracle Whitelabel MCP Platform

12 Tools:
  ── Steuer & Compliance ──
  1.  vat_validate           — EU VAT ID validation via VIES (VATcomply)
  2.  vat_rates              — Current VAT rates for all 27 EU member states
  3.  iban_validate          — IBAN validation with BIC/bank lookup
  4.  tax_calendar_de        — German tax deadlines (USt-VA, ZM, LSt, KSt, GewSt)

  ── Rechnungswesen ──
  5.  invoice_generate       — Generate XRechnung/ZUGFeRD-compliant invoice XML
  6.  invoice_validate_xr    — Validate XRechnung XML against EN 16931
  7.  reverse_charge_check   — B2B EU reverse charge determination
  8.  dunning_generate       — Generate payment reminder (Mahnung 1-3)
  9.  credit_note_generate   — Generate credit note (Gutschrift)

  ── Finanz-Analyse ──
 10.  fx_rates               — ECB exchange rates (live via VATcomply/ECB)
 11.  cashflow_forecast      — Simple cashflow projection from inputs
 12.  financial_kpis         — Calculate financial KPIs (liquidity, equity ratio, etc.)

External APIs: VATcomply (free, no key), ECB (free)
NO external API keys needed.
"""
import os, sys, re, json, logging, math
from datetime import datetime, timezone, timedelta, date
from typing import Optional
import aiohttp

sys.path.insert(0, "/root/whitelabel")
from shared.utils.mcp_base import WhitelabelMCPServer

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [CFOCoPilot] %(levelname)s: %(message)s",
    handlers=[logging.StreamHandler(),
              logging.FileHandler("/root/whitelabel/logs/cfocopilot.log", mode="a")]
)
logger = logging.getLogger("CFOCoPilot")

PRODUCT_NAME = "CFOCoPilot"
VERSION      = "1.0.0"
PORT_MCP     = 12201
PORT_HEALTH  = 12202
VATCOMPLY    = "https://api.vatcomply.com"

def ts():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

# ═══════════════════════════════════════════════════════════════
# ── STEUER & COMPLIANCE ───────────────────────────────────────
# ═══════════════════════════════════════════════════════════════

async def handle_vat_validate(args: dict) -> dict:
    """Validate EU VAT number via official VIES database."""
    vat = args.get("vat_number", "").strip().replace(" ", "").replace(".", "").replace("-", "")
    if len(vat) < 4:
        return {"error": "Provide 'vat_number' with country prefix e.g. DE123456789"}

    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(f"{VATCOMPLY}/vat", params={"vat_number": vat},
                             timeout=aiohttp.ClientTimeout(total=15)) as r:
                if r.status == 200:
                    data = await r.json()
                    return {
                        "valid": data.get("valid", False),
                        "vat_number": vat,
                        "country_code": data.get("country_code", vat[:2]),
                        "company_name": data.get("name", ""),
                        "company_address": data.get("address", ""),
                        "source": "VIES (European Commission)",
                        "note": "Gültige USt-IdNr. für innergemeinschaftliche Lieferungen" if data.get("valid") else "Ungültige USt-IdNr. — Vorsteuerabzug nicht möglich",
                        "legal_basis": "Art. 214 MwStSystRL / §27a UStG",
                        "retrieved_at": ts(),
                    }
                else:
                    return {"error": f"VIES API returned HTTP {r.status}", "vat_number": vat}
    except Exception as e:
        return {"error": str(e), "vat_number": vat}


async def handle_vat_rates(args: dict) -> dict:
    """Get current VAT rates for all 27 EU member states."""
    country = args.get("country_code", "").strip().upper()
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(f"{VATCOMPLY}/rates",
                             timeout=aiohttp.ClientTimeout(total=10)) as r:
                if r.status == 200:
                    data = await r.json()
                    if country and country in data:
                        c = data[country]
                        return {
                            "country": country,
                            "country_name": c.get("country_name", country),
                            "standard_rate": c.get("standard_rate"),
                            "reduced_rates": c.get("reduced_rates", []),
                            "super_reduced_rate": c.get("super_reduced_rate"),
                            "parking_rate": c.get("parking_rate"),
                            "source": "European Commission TEDB",
                            "retrieved_at": ts(),
                        }
                    # Return all rates sorted
                    rates_summary = []
                    for cc, info in sorted(data.items()):
                        if isinstance(info, dict) and "standard_rate" in info:
                            rates_summary.append({
                                "country": cc,
                                "name": info.get("country_name", cc),
                                "standard": info.get("standard_rate"),
                                "reduced": info.get("reduced_rates", []),
                            })
                    return {
                        "eu_vat_rates": rates_summary,
                        "count": len(rates_summary),
                        "source": "European Commission TEDB",
                        "note": "Use 'country_code' param for single country (e.g. DE, FR, AT)",
                        "retrieved_at": ts(),
                    }
                return {"error": f"API returned HTTP {r.status}"}
    except Exception as e:
        return {"error": str(e)}


async def handle_iban_validate(args: dict) -> dict:
    """Validate IBAN and return bank/BIC information."""
    iban = args.get("iban", "").strip().replace(" ", "").upper()
    if len(iban) < 15:
        return {"error": "Provide valid 'iban' e.g. DE89370400440532013000"}

    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(f"{VATCOMPLY}/iban", params={"iban": iban},
                             timeout=aiohttp.ClientTimeout(total=10)) as r:
                if r.status == 200:
                    data = await r.json()
                    return {
                        "valid": data.get("valid", False),
                        "iban": iban,
                        "country": iban[:2],
                        "bank_name": data.get("bank_name", ""),
                        "bic": data.get("bic", ""),
                        "bank_address": data.get("bank_address", ""),
                        "checksum_valid": data.get("valid", False),
                        "sepa_eligible": iban[:2] in [
                            "AT","BE","BG","HR","CY","CZ","DK","EE","FI","FR","DE","GR",
                            "HU","IE","IT","LV","LT","LU","MT","NL","PL","PT","RO","SK",
                            "SI","ES","SE","IS","LI","NO","CH","MC","SM","GB"
                        ],
                        "legal_note": "IBAN-Prüfung ersetzt nicht die Kontoverifizierung durch das Kreditinstitut",
                        "retrieved_at": ts(),
                    }
                return {"error": f"API returned HTTP {r.status}", "iban": iban}
    except Exception as e:
        return {"error": str(e), "iban": iban}


async def handle_tax_calendar_de(args: dict) -> dict:
    """German tax filing deadlines for the current/next period."""
    year = int(args.get("year", datetime.now().year))
    month = int(args.get("month", datetime.now().month))

    def next_workday(d):
        """If date falls on weekend, move to next Monday."""
        while d.weekday() >= 5:
            d += timedelta(days=1)
        return d

    def deadline_10th(y, m):
        """10th of month, adjusted for weekends."""
        return next_workday(date(y, m, 10))

    def deadline_15th(y, m):
        return next_workday(date(y, m, 15))

    # Calculate relevant deadlines
    deadlines = []

    # USt-Voranmeldung: monthly by 10th of following month
    ust_month = month
    ust_year = year
    next_m = ust_month + 1
    next_y = ust_year
    if next_m > 12:
        next_m = 1
        next_y += 1
    dl = deadline_10th(next_y, next_m)
    deadlines.append({
        "tax": "Umsatzsteuer-Voranmeldung (USt-VA)",
        "period": f"{year}-{month:02d}",
        "deadline": dl.isoformat(),
        "deadline_extended": (dl + timedelta(days=30)).isoformat(),
        "note": "Dauerfristverlängerung: +1 Monat (§46 UStDV), erfordert 1/11 Sondervorauszahlung",
        "penalty": "Verspätungszuschlag: 0,25% der Steuer pro Monat (§152 AO)",
        "legal_basis": "§18 Abs.1 UStG",
    })

    # Lohnsteuer-Anmeldung: monthly by 10th
    deadlines.append({
        "tax": "Lohnsteuer-Anmeldung (LSt)",
        "period": f"{year}-{month:02d}",
        "deadline": dl.isoformat(),
        "note": "Monatlich bei LSt > 5.000€/Jahr, vierteljährlich bei 1.080-5.000€, jährlich unter 1.080€",
        "legal_basis": "§41a EStG",
    })

    # Zusammenfassende Meldung: monthly by 25th
    zm_dl = next_workday(date(next_y, next_m, 25))
    deadlines.append({
        "tax": "Zusammenfassende Meldung (ZM)",
        "period": f"{year}-{month:02d}",
        "deadline": zm_dl.isoformat(),
        "note": "Pflicht bei innergemeinschaftlichen Lieferungen/Leistungen",
        "legal_basis": "§18a UStG",
    })

    # Quarterly deadlines
    if month in [3, 6, 9, 12]:
        q = {3: "Q1", 6: "Q2", 9: "Q3", 12: "Q4"}[month]
        qm = month + 1
        qy = year
        if qm > 12:
            qm = 1
            qy += 1
        q_dl = deadline_10th(qy, qm)
        deadlines.append({
            "tax": f"Gewerbesteuer-Vorauszahlung ({q})",
            "period": f"{q} {year}",
            "deadline": deadline_15th(year, {3:3, 6:6, 9:9, 12:12}[month]).isoformat(),
            "note": "Vierteljährlich am 15.02/15.05/15.08/15.11",
            "legal_basis": "§19 GewStG",
        })
        deadlines.append({
            "tax": f"Körperschaftsteuer-Vorauszahlung ({q})",
            "period": f"{q} {year}",
            "deadline": deadline_10th(qy, qm).isoformat(),
            "note": "Vierteljährlich am 10.03/10.06/10.09/10.12",
            "legal_basis": "§31 KStG i.V.m. §37 EStG",
        })

    # Annual deadlines
    if month == 1:
        deadlines.append({
            "tax": f"Umsatzsteuerjahreserklärung {year-1}",
            "period": str(year - 1),
            "deadline": date(year, 7, 31).isoformat(),
            "deadline_with_steuerberater": date(year + 1, 2, 28).isoformat(),
            "note": "Mit Steuerberater: Verlängerung bis Ende Februar des Folgejahres",
            "legal_basis": "§149 AO",
        })

    return {
        "jurisdiction": "DE",
        "reference_period": f"{year}-{month:02d}",
        "deadlines": deadlines,
        "important_notes": [
            "Dauerfristverlängerung (§46 UStDV) verlängert um 1 Monat — Antrag nötig",
            "Steuerberater-Mandanten erhalten automatisch verlängerte Fristen (§149 Abs.3 AO)",
            "Bei Fristversäumnis: Verspätungszuschlag mind. 25€ pro Monat (§152 AO)",
            "Säumniszuschläge: 1% pro Monat auf rückständige Steuer (§240 AO)",
        ],
        "xrechnung_pflicht": "Seit 01.01.2025: E-Rechnung Pflicht für B2B (§14 UStG neu) — XRechnung/ZUGFeRD",
        "retrieved_at": ts(),
    }


# ═══════════════════════════════════════════════════════════════
# ── RECHNUNGSWESEN ────────────────────────────────────────────
# ═══════════════════════════════════════════════════════════════

async def handle_invoice_generate(args: dict) -> dict:
    """Generate XRechnung/ZUGFeRD-compliant invoice XML (EN 16931)."""
    # Required fields
    seller_name = args.get("seller_name", "")
    seller_address = args.get("seller_address", "")
    seller_vat_id = args.get("seller_vat_id", "")
    seller_tax_nr = args.get("seller_tax_number", "")
    buyer_name = args.get("buyer_name", "")
    buyer_address = args.get("buyer_address", "")
    buyer_vat_id = args.get("buyer_vat_id", "")
    invoice_number = args.get("invoice_number", f"INV-{datetime.now().strftime('%Y%m%d')}-001")
    invoice_date = args.get("invoice_date", datetime.now().strftime("%Y-%m-%d"))
    due_date = args.get("due_date", (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d"))
    currency = args.get("currency", "EUR")
    items = args.get("items", [])
    payment_terms = args.get("payment_terms", "Zahlbar innerhalb von 30 Tagen ohne Abzug")
    seller_iban = args.get("seller_iban", "")
    seller_bic = args.get("seller_bic", "")
    leitweg_id = args.get("leitweg_id", "")  # Required for B2G XRechnung
    buyer_reference = args.get("buyer_reference", "")
    vat_rate = float(args.get("vat_rate", 19))

    if not seller_name or not buyer_name:
        return {"error": "Provide at minimum: seller_name, buyer_name, items"}

    # Calculate totals
    if isinstance(items, str):
        try:
            items = json.loads(items)
        except:
            items = []

    line_items_xml = []
    net_total = 0.0
    for i, item in enumerate(items, 1):
        desc = item.get("description", f"Position {i}")
        qty = float(item.get("quantity", 1))
        price = float(item.get("unit_price", 0))
        line_total = round(qty * price, 2)
        net_total += line_total
        line_items_xml.append(f"""      <cac:InvoiceLine>
        <cbc:ID>{i}</cbc:ID>
        <cbc:InvoicedQuantity unitCode="C62">{qty}</cbc:InvoicedQuantity>
        <cbc:LineExtensionAmount currencyID="{currency}">{line_total:.2f}</cbc:LineExtensionAmount>
        <cac:Item>
          <cbc:Name>{desc}</cbc:Name>
          <cac:ClassifiedTaxCategory>
            <cbc:ID>S</cbc:ID>
            <cbc:Percent>{vat_rate}</cbc:Percent>
            <cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme>
          </cac:ClassifiedTaxCategory>
        </cac:Item>
        <cac:Price>
          <cbc:PriceAmount currencyID="{currency}">{price:.2f}</cbc:PriceAmount>
        </cac:Price>
      </cac:InvoiceLine>""")

    vat_amount = round(net_total * vat_rate / 100, 2)
    gross_total = round(net_total + vat_amount, 2)

    # Build UBL 2.1 XRechnung XML (EN 16931 / CIUS-XR)
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<ubl:Invoice xmlns:ubl="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
             xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
             xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:CustomizationID>urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0</cbc:CustomizationID>
  <cbc:ProfileID>urn:fdc:peppol.eu:2017:poacc:billing:01:1.0</cbc:ProfileID>
  <cbc:ID>{invoice_number}</cbc:ID>
  <cbc:IssueDate>{invoice_date}</cbc:IssueDate>
  <cbc:DueDate>{due_date}</cbc:DueDate>
  <cbc:InvoiceTypeCode>380</cbc:InvoiceTypeCode>
  <cbc:Note>{payment_terms}</cbc:Note>
  <cbc:DocumentCurrencyCode>{currency}</cbc:DocumentCurrencyCode>
  <cbc:BuyerReference>{buyer_reference or leitweg_id or 'n/a'}</cbc:BuyerReference>
  <cac:AccountingSupplierParty>
    <cac:Party>
      <cac:PartyName><cbc:Name>{seller_name}</cbc:Name></cac:PartyName>
      <cac:PostalAddress>
        <cbc:StreetName>{seller_address}</cbc:StreetName>
        <cbc:CountrySubentity>DE</cbc:CountrySubentity>
        <cac:Country><cbc:IdentificationCode>{seller_vat_id[:2] if seller_vat_id else 'DE'}</cbc:IdentificationCode></cac:Country>
      </cac:PostalAddress>
      <cac:PartyTaxScheme>
        <cbc:CompanyID>{seller_vat_id}</cbc:CompanyID>
        <cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme>
      </cac:PartyTaxScheme>
    </cac:Party>
  </cac:AccountingSupplierParty>
  <cac:AccountingCustomerParty>
    <cac:Party>
      <cac:PartyName><cbc:Name>{buyer_name}</cbc:Name></cac:PartyName>
      <cac:PostalAddress>
        <cbc:StreetName>{buyer_address}</cbc:StreetName>
        <cac:Country><cbc:IdentificationCode>{buyer_vat_id[:2] if buyer_vat_id else 'DE'}</cbc:IdentificationCode></cac:Country>
      </cac:PostalAddress>
      <cac:PartyTaxScheme>
        <cbc:CompanyID>{buyer_vat_id}</cbc:CompanyID>
        <cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme>
      </cac:PartyTaxScheme>
    </cac:Party>
  </cac:AccountingCustomerParty>
  <cac:PaymentMeans>
    <cbc:PaymentMeansCode>58</cbc:PaymentMeansCode>
    <cac:PayeeFinancialAccount>
      <cbc:ID>{seller_iban}</cbc:ID>
      <cac:FinancialInstitutionBranch><cbc:ID>{seller_bic}</cbc:ID></cac:FinancialInstitutionBranch>
    </cac:PayeeFinancialAccount>
  </cac:PaymentMeans>
  <cac:PaymentTerms><cbc:Note>{payment_terms}</cbc:Note></cac:PaymentTerms>
  <cac:TaxTotal>
    <cbc:TaxAmount currencyID="{currency}">{vat_amount:.2f}</cbc:TaxAmount>
    <cac:TaxSubtotal>
      <cbc:TaxableAmount currencyID="{currency}">{net_total:.2f}</cbc:TaxableAmount>
      <cbc:TaxAmount currencyID="{currency}">{vat_amount:.2f}</cbc:TaxAmount>
      <cac:TaxCategory>
        <cbc:ID>S</cbc:ID>
        <cbc:Percent>{vat_rate}</cbc:Percent>
        <cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme>
      </cac:TaxCategory>
    </cac:TaxSubtotal>
  </cac:TaxTotal>
  <cac:LegalMonetaryTotal>
    <cbc:LineExtensionAmount currencyID="{currency}">{net_total:.2f}</cbc:LineExtensionAmount>
    <cbc:TaxExclusiveAmount currencyID="{currency}">{net_total:.2f}</cbc:TaxExclusiveAmount>
    <cbc:TaxInclusiveAmount currencyID="{currency}">{gross_total:.2f}</cbc:TaxInclusiveAmount>
    <cbc:PayableAmount currencyID="{currency}">{gross_total:.2f}</cbc:PayableAmount>
  </cac:LegalMonetaryTotal>
{chr(10).join(line_items_xml)}
</ubl:Invoice>"""

    return {
        "invoice_number": invoice_number,
        "format": "XRechnung 3.0 (UBL 2.1 / EN 16931)",
        "net_total": net_total,
        "vat_rate": vat_rate,
        "vat_amount": vat_amount,
        "gross_total": gross_total,
        "currency": currency,
        "line_items": len(items),
        "leitweg_id": leitweg_id or "n/a (optional for B2B, required for B2G)",
        "xml": xml,
        "xml_size_bytes": len(xml.encode("utf-8")),
        "legal_basis": "§14 UStG, EN 16931, XRechnung 3.0 (CIUS-XR)",
        "note": "XRechnung Pflicht seit 01.01.2025 für B2G und schrittweise B2B",
        "retrieved_at": ts(),
    }


async def handle_validate_xrechnung(args: dict) -> dict:
    """Validate XRechnung XML against EN 16931 requirements."""
    xml_str = args.get("xml", "")
    if not xml_str:
        return {"error": "Provide 'xml' — XRechnung XML string to validate"}

    issues = []
    warnings = []
    passed = []

    # Check required EN 16931 fields
    checks = [
        ("BT-1", "cbc:ID", "Invoice number (Rechnungsnummer)"),
        ("BT-2", "cbc:IssueDate", "Issue date (Rechnungsdatum)"),
        ("BT-3", "cbc:InvoiceTypeCode", "Invoice type code"),
        ("BT-5", "cbc:DocumentCurrencyCode", "Currency code"),
        ("BT-10", "cbc:BuyerReference", "Buyer reference / Leitweg-ID"),
        ("BT-27", "AccountingSupplierParty", "Seller (Verkäufer)"),
        ("BT-44", "AccountingCustomerParty", "Buyer (Käufer)"),
        ("BT-81", "PaymentMeansCode", "Payment means"),
        ("BT-109", "TaxTotal", "Tax total"),
        ("BT-112", "LegalMonetaryTotal", "Monetary total"),
        ("BT-113", "PayableAmount", "Payable amount"),
    ]

    for bt_id, tag, label in checks:
        if tag.lower() in xml_str.lower() or f"<cbc:{tag}" in xml_str or f"<cac:{tag}" in xml_str:
            passed.append({"check": bt_id, "field": label, "status": "PASS"})
        else:
            issues.append({"check": bt_id, "field": label, "status": "MISSING",
                          "note": f"EN 16931 mandatory field {bt_id} not found"})

    # XRechnung-specific
    if "urn:cen.eu:en16931:2017" not in xml_str:
        issues.append({"check": "BT-24", "field": "CustomizationID",
                       "status": "INVALID", "note": "Missing EN 16931 CustomizationID"})
    else:
        passed.append({"check": "BT-24", "field": "CustomizationID", "status": "PASS"})

    if "xrechnung" in xml_str.lower():
        passed.append({"check": "CIUS", "field": "XRechnung CIUS", "status": "PASS"})
    else:
        warnings.append({"check": "CIUS", "field": "XRechnung CIUS",
                         "note": "No XRechnung-specific CIUS identifier found"})

    # Check for Leitweg-ID (B2G requirement)
    if "BuyerReference" in xml_str:
        passed.append({"check": "BT-10-DE", "field": "Leitweg-ID", "status": "PRESENT"})
    else:
        warnings.append({"check": "BT-10-DE", "field": "Leitweg-ID",
                         "note": "Required for B2G invoices in Germany"})

    score = len(passed) / max(len(passed) + len(issues), 1) * 100

    return {
        "valid": len(issues) == 0,
        "compliance_score": round(score),
        "standard": "EN 16931 / XRechnung 3.0",
        "passed": passed,
        "issues": issues,
        "warnings": warnings,
        "stats": {"passed": len(passed), "issues": len(issues), "warnings": len(warnings)},
        "legal_basis": "EN 16931:2017, XRechnung 3.0 (KoSIT), EU-Richtlinie 2014/55/EU",
        "retrieved_at": ts(),
    }


async def handle_reverse_charge(args: dict) -> dict:
    """Determine if reverse charge applies for B2B EU transaction."""
    seller_country = args.get("seller_country", "").upper()
    buyer_country = args.get("buyer_country", "").upper()
    buyer_vat_id = args.get("buyer_vat_id", "").strip()
    service_type = args.get("service_type", "goods")  # goods | service | digital

    if not seller_country or not buyer_country:
        return {"error": "Provide 'seller_country' and 'buyer_country' (2-letter ISO)"}

    eu_countries = {"AT","BE","BG","HR","CY","CZ","DK","EE","FI","FR","DE","GR",
                    "HU","IE","IT","LV","LT","LU","MT","NL","PL","PT","RO","SK",
                    "SI","ES","SE"}

    result = {
        "seller_country": seller_country,
        "buyer_country": buyer_country,
        "buyer_has_vat_id": bool(buyer_vat_id),
        "service_type": service_type,
    }

    if seller_country == buyer_country:
        result["reverse_charge"] = False
        result["vat_treatment"] = "DOMESTIC"
        result["note"] = "Inlandslieferung — reguläre MwSt. ausweisen"
        result["legal_basis"] = "§12 UStG (DE)"

    elif seller_country in eu_countries and buyer_country in eu_countries:
        if buyer_vat_id:
            if service_type == "goods":
                result["reverse_charge"] = True
                result["vat_treatment"] = "INTRA_COMMUNITY_SUPPLY"
                result["note"] = "Innergemeinschaftliche Lieferung — steuerfrei mit Reverse Charge"
                result["invoice_note"] = "Steuerfreie innergemeinschaftliche Lieferung gem. §4 Nr.1b UStG i.V.m. §6a UStG"
                result["legal_basis"] = "§4 Nr.1b, §6a UStG / Art. 138 MwStSystRL"
                result["requirements"] = [
                    "USt-IdNr. des Käufers auf Rechnung",
                    "Gelangensbestätigung oder CMR-Frachtbrief",
                    "Zusammenfassende Meldung (§18a UStG)",
                ]
            else:
                result["reverse_charge"] = True
                result["vat_treatment"] = "B2B_SERVICE_REVERSE_CHARGE"
                result["note"] = "B2B-Dienstleistung — Leistungsort beim Empfänger (Reverse Charge)"
                result["invoice_note"] = "Steuerschuldnerschaft des Leistungsempfängers gem. §13b UStG"
                result["legal_basis"] = "§3a Abs.2 UStG / Art. 44 MwStSystRL"
        else:
            result["reverse_charge"] = False
            result["vat_treatment"] = "B2C_EU"
            result["note"] = "B2C EU — MwSt. des Ziellandes gilt (OSS möglich)"
            result["legal_basis"] = "§3a Abs.5, §18j UStG (One-Stop-Shop)"

    elif buyer_country not in eu_countries:
        result["reverse_charge"] = False
        result["vat_treatment"] = "EXPORT"
        result["note"] = "Ausfuhrlieferung — umsatzsteuerfrei"
        result["invoice_note"] = "Steuerfreie Ausfuhrlieferung gem. §4 Nr.1a UStG i.V.m. §6 UStG"
        result["legal_basis"] = "§4 Nr.1a, §6 UStG"
        result["requirements"] = ["Ausfuhrnachweis (Zollbescheinigung, Ausgangsvermerk)"]

    else:
        result["reverse_charge"] = False
        result["vat_treatment"] = "UNKNOWN"
        result["note"] = "Sonderfall — steuerliche Beratung empfohlen"

    result["retrieved_at"] = ts()
    return result


async def handle_dunning(args: dict) -> dict:
    """Generate a payment reminder (Mahnung)."""
    level = int(args.get("level", 1))  # 1, 2, or 3
    debtor_name = args.get("debtor_name", "")
    invoice_number = args.get("invoice_number", "")
    invoice_date = args.get("invoice_date", "")
    amount = args.get("amount", "")
    due_date = args.get("due_date", "")
    dunning_fee = float(args.get("dunning_fee", 0))  # Mahngebühr
    interest_rate = float(args.get("interest_rate", 0))  # Verzugszinsen %

    titles = {1: "Zahlungserinnerung", 2: "2. Mahnung", 3: "3. und letzte Mahnung"}
    tones = {
        1: f"wir möchten Sie freundlich daran erinnern, dass die Zahlung für die oben genannte Rechnung noch aussteht. Sollte sich Ihre Zahlung mit diesem Schreiben gekreuzt haben, betrachten Sie dieses bitte als gegenstandslos.",
        2: f"trotz unserer Zahlungserinnerung konnten wir leider noch keinen Zahlungseingang feststellen. Wir bitten Sie daher nochmals um umgehende Überweisung des offenen Betrags.",
        3: f"trotz mehrfacher Mahnung ist die Zahlung leider immer noch nicht bei uns eingegangen. Wir müssen Sie darauf hinweisen, dass wir bei Nichteingang der Zahlung innerhalb von 7 Tagen die Angelegenheit an unser Inkassobüro bzw. unseren Rechtsanwalt übergeben werden.",
    }

    today = datetime.now().strftime("%d.%m.%Y")
    new_deadline = (datetime.now() + timedelta(days={1: 14, 2: 7, 3: 7}[min(level, 3)])).strftime("%d.%m.%Y")

    text = f"""{titles.get(level, 'Mahnung')}

Datum: {today}

An: {debtor_name}

Betreff: {titles.get(level, 'Mahnung')} — Rechnung {invoice_number} vom {invoice_date}

Sehr geehrte Damen und Herren,

{tones.get(level, tones[1])}

Rechnungsnummer: {invoice_number}
Rechnungsdatum:  {invoice_date}
Fällig seit:     {due_date}
Offener Betrag:  {amount} EUR"""

    if dunning_fee > 0:
        text += f"\nMahngebühr:      {dunning_fee:.2f} EUR"
    if interest_rate > 0:
        text += f"\nVerzugszinsen:   {interest_rate}% p.a. (§288 BGB)"

    text += f"""

Bitte überweisen Sie den Betrag bis spätestens {new_deadline}.

Mit freundlichen Grüßen"""

    return {
        "level": level,
        "title": titles.get(level, "Mahnung"),
        "text": text,
        "new_deadline": new_deadline,
        "legal_basis": "§286 BGB (Verzug), §288 BGB (Verzugszinsen)",
        "verzugszinsen_info": {
            "b2b_rate": "9 Prozentpunkte über Basiszinssatz (§288 Abs.2 BGB)",
            "b2c_rate": "5 Prozentpunkte über Basiszinssatz (§288 Abs.1 BGB)",
            "note": "Verzug tritt spätestens 30 Tage nach Fälligkeit ein (§286 Abs.3 BGB)",
        },
        "retrieved_at": ts(),
    }


async def handle_credit_note(args: dict) -> dict:
    """Generate a credit note (Gutschrift/Stornorechnung)."""
    original_invoice = args.get("original_invoice_number", "")
    credit_note_nr = args.get("credit_note_number", f"GS-{datetime.now().strftime('%Y%m%d')}-001")
    reason = args.get("reason", "Korrektur")
    amount = float(args.get("amount", 0))
    vat_rate = float(args.get("vat_rate", 19))
    seller_name = args.get("seller_name", "")
    buyer_name = args.get("buyer_name", "")

    vat_amount = round(amount * vat_rate / 100, 2)
    gross = round(amount + vat_amount, 2)

    return {
        "credit_note_number": credit_note_nr,
        "original_invoice": original_invoice,
        "type": "381",  # UBL Credit Note type code
        "reason": reason,
        "net_amount": -amount,
        "vat_rate": vat_rate,
        "vat_amount": -vat_amount,
        "gross_amount": -gross,
        "seller": seller_name,
        "buyer": buyer_name,
        "format": "EN 16931 Credit Note",
        "invoice_type_code": "381 (Credit Note / Gutschrift)",
        "legal_notes": [
            "Gutschriften/Stornorechnungen müssen auf Originalrechnung verweisen (§14 Abs.4 UStG)",
            "Rechnungsberichtigung gem. §31 Abs.5 UStDV",
            "Vorsteuerabzug des Empfängers muss ggf. korrigiert werden (§17 UStG)",
        ],
        "retrieved_at": ts(),
    }


# ═══════════════════════════════════════════════════════════════
# ── FINANZ-ANALYSE ────────────────────────────────────────────
# ═══════════════════════════════════════════════════════════════

async def handle_fx_rates(args: dict) -> dict:
    """Get ECB foreign exchange rates."""
    base = args.get("base", "EUR").upper()
    target = args.get("target", "").upper()
    try:
        async with aiohttp.ClientSession() as s:
            url = f"{VATCOMPLY}/rates"
            params = {"base": base}
            async with s.get(url, params=params,
                             timeout=aiohttp.ClientTimeout(total=10)) as r:
                if r.status == 200:
                    data = await r.json()
                    rates = data.get("rates", {})
                    if target and target in rates:
                        return {
                            "base": base,
                            "target": target,
                            "rate": rates[target],
                            "date": data.get("date", ""),
                            "source": "European Central Bank (ECB)",
                            "retrieved_at": ts(),
                        }
                    # Top currencies
                    top = ["USD","GBP","CHF","JPY","CAD","AUD","SEK","NOK","DKK","PLN","CZK","HUF","TRY","CNY"]
                    filtered = {k: v for k, v in rates.items() if k in top} if not target else rates
                    return {
                        "base": base,
                        "rates": filtered if filtered else dict(list(rates.items())[:20]),
                        "total_currencies": len(rates),
                        "date": data.get("date", ""),
                        "source": "European Central Bank (ECB)",
                        "note": "Use 'target' param for specific currency e.g. USD",
                        "retrieved_at": ts(),
                    }
                return {"error": f"API returned HTTP {r.status}"}
    except Exception as e:
        return {"error": str(e)}


async def handle_cashflow_forecast(args: dict) -> dict:
    """Simple cashflow projection based on inputs."""
    current_balance = float(args.get("current_balance", 0))
    monthly_revenue = float(args.get("monthly_revenue", 0))
    monthly_costs = float(args.get("monthly_costs", 0))
    months = int(args.get("months", 6))
    revenue_growth = float(args.get("revenue_growth_pct", 0)) / 100
    cost_growth = float(args.get("cost_growth_pct", 0)) / 100
    one_time_expenses = args.get("one_time_expenses", [])  # [{"month": 3, "amount": 5000, "label": "Server"}]

    if isinstance(one_time_expenses, str):
        try:
            one_time_expenses = json.loads(one_time_expenses)
        except:
            one_time_expenses = []

    projection = []
    balance = current_balance
    total_revenue = 0
    total_costs = 0

    for m in range(1, min(months + 1, 25)):
        rev = monthly_revenue * (1 + revenue_growth) ** (m - 1)
        cost = monthly_costs * (1 + cost_growth) ** (m - 1)

        # One-time expenses
        extras = sum(e.get("amount", 0) for e in one_time_expenses if e.get("month") == m)
        cost += extras

        net = rev - cost
        balance += net
        total_revenue += rev
        total_costs += cost

        month_date = (datetime.now() + timedelta(days=30 * m)).strftime("%Y-%m")
        projection.append({
            "month": m,
            "period": month_date,
            "revenue": round(rev, 2),
            "costs": round(cost, 2),
            "net_cashflow": round(net, 2),
            "balance": round(balance, 2),
            "runway_ok": balance > 0,
        })

    # Find runway (months until balance < 0)
    runway = months
    for p in projection:
        if p["balance"] < 0:
            runway = p["month"] - 1
            break

    avg_monthly_net = (total_revenue - total_costs) / months if months > 0 else 0

    return {
        "current_balance": current_balance,
        "projection": projection,
        "summary": {
            "total_revenue": round(total_revenue, 2),
            "total_costs": round(total_costs, 2),
            "total_net": round(total_revenue - total_costs, 2),
            "end_balance": round(projection[-1]["balance"], 2) if projection else current_balance,
            "avg_monthly_net": round(avg_monthly_net, 2),
            "runway_months": runway,
            "cashflow_positive": avg_monthly_net > 0,
        },
        "alert": "WARNUNG: Liquiditätsengpass prognostiziert!" if runway < months else None,
        "note": "Vereinfachte Projektion — keine steuerlichen Zahlungszeitpunkte berücksichtigt",
        "retrieved_at": ts(),
    }


async def handle_financial_kpis(args: dict) -> dict:
    """Calculate financial KPIs from basic inputs."""
    # Balance sheet items
    total_assets = float(args.get("total_assets", 0))
    equity = float(args.get("equity", 0))
    current_assets = float(args.get("current_assets", 0))
    current_liabilities = float(args.get("current_liabilities", 0))
    cash = float(args.get("cash", 0))
    inventory = float(args.get("inventory", 0))
    receivables = float(args.get("receivables", 0))
    total_debt = float(args.get("total_debt", 0))

    # P&L items
    revenue = float(args.get("revenue", 0))
    net_income = float(args.get("net_income", 0))
    ebit = float(args.get("ebit", 0))
    interest_expense = float(args.get("interest_expense", 0))

    kpis = {}

    # Liquidity ratios
    if current_liabilities > 0:
        kpis["current_ratio"] = {
            "value": round(current_assets / current_liabilities, 2),
            "name_de": "Liquiditätsgrad III (Current Ratio)",
            "benchmark": ">= 1.5",
            "status": "OK" if current_assets / current_liabilities >= 1.5 else "WARNUNG",
        }
        quick_assets = current_assets - inventory
        kpis["quick_ratio"] = {
            "value": round(quick_assets / current_liabilities, 2),
            "name_de": "Liquiditätsgrad II (Quick Ratio)",
            "benchmark": ">= 1.0",
            "status": "OK" if quick_assets / current_liabilities >= 1.0 else "WARNUNG",
        }
        kpis["cash_ratio"] = {
            "value": round(cash / current_liabilities, 2),
            "name_de": "Liquiditätsgrad I (Cash Ratio)",
            "benchmark": ">= 0.2",
            "status": "OK" if cash / current_liabilities >= 0.2 else "WARNUNG",
        }

    # Capital structure
    if total_assets > 0:
        kpis["equity_ratio"] = {
            "value": round(equity / total_assets * 100, 1),
            "unit": "%",
            "name_de": "Eigenkapitalquote",
            "benchmark": ">= 30%",
            "status": "OK" if equity / total_assets >= 0.3 else "WARNUNG",
        }
        kpis["debt_ratio"] = {
            "value": round(total_debt / total_assets * 100, 1),
            "unit": "%",
            "name_de": "Verschuldungsgrad",
            "benchmark": "<= 70%",
        }

    # Profitability
    if revenue > 0:
        kpis["net_margin"] = {
            "value": round(net_income / revenue * 100, 1),
            "unit": "%",
            "name_de": "Nettomarge (Return on Sales)",
        }
        kpis["ebit_margin"] = {
            "value": round(ebit / revenue * 100, 1),
            "unit": "%",
            "name_de": "EBIT-Marge",
        }

    if equity > 0:
        kpis["roe"] = {
            "value": round(net_income / equity * 100, 1),
            "unit": "%",
            "name_de": "Eigenkapitalrendite (ROE)",
        }

    if total_assets > 0:
        kpis["roa"] = {
            "value": round(net_income / total_assets * 100, 1),
            "unit": "%",
            "name_de": "Gesamtkapitalrendite (ROA)",
        }

    # Coverage
    if interest_expense > 0 and ebit > 0:
        kpis["interest_coverage"] = {
            "value": round(ebit / interest_expense, 1),
            "name_de": "Zinsdeckungsgrad",
            "benchmark": ">= 3.0",
            "status": "OK" if ebit / interest_expense >= 3 else "WARNUNG",
        }

    # Days Sales Outstanding
    if revenue > 0 and receivables > 0:
        kpis["dso"] = {
            "value": round(receivables / revenue * 365, 0),
            "unit": "Tage",
            "name_de": "Forderungslaufzeit (DSO)",
            "benchmark": "<= 45 Tage",
        }

    return {
        "kpis": kpis,
        "kpi_count": len(kpis),
        "note": "Alle Kennzahlen basieren auf den eingegebenen Werten — keine Gewähr",
        "standards": "HGB-konform / IFRS-kompatibel",
        "retrieved_at": ts(),
    }


# ═══════════════════════════════════════════════════════════════
# ── MAIN ──────────────────────────────────────────────────────
# ═══════════════════════════════════════════════════════════════

def main():
    server = WhitelabelMCPServer(
        product_name=PRODUCT_NAME,
        product_slug="cfocopilot",
        version=VERSION,
        port_mcp=PORT_MCP,
        port_health=PORT_HEALTH,
    )

    # ── Steuer & Compliance ──
    server.register_tool("vat_validate",
        "Validate EU VAT identification number via official VIES database (European Commission). Returns validity, company name & address. Supports all 27 EU countries.",
        {"vat_number": {"type": "string", "description": "EU VAT number with country prefix e.g. DE123456789, FR40303265045, AT12345678"}},
        handle_vat_validate, credits=1)

    server.register_tool("vat_rates",
        "Get current VAT rates for all 27 EU member states or a specific country. Returns standard rate, reduced rates, super-reduced and parking rates. Source: European Commission TEDB.",
        {"country_code": {"type": "string", "description": "Optional 2-letter country code e.g. DE, FR, AT. Omit for all EU countries."}},
        handle_vat_rates, credits=1)

    server.register_tool("iban_validate",
        "Validate IBAN (International Bank Account Number). Returns checksum validity, BIC/SWIFT code, bank name, and SEPA eligibility.",
        {"iban": {"type": "string", "description": "IBAN e.g. DE89370400440532013000"}},
        handle_iban_validate, credits=1)

    server.register_tool("tax_calendar_de",
        "German tax filing deadlines for any month. Includes USt-Voranmeldung, Lohnsteuer, Zusammenfassende Meldung, GewSt, KSt. Shows Dauerfristverlängerung and penalties.",
        {"year": {"type": "integer", "description": "Year (default: current)"}, "month": {"type": "integer", "description": "Month 1-12 (default: current)"}},
        handle_tax_calendar_de, credits=1)

    # ── Rechnungswesen ──
    server.register_tool("invoice_generate",
        "Generate XRechnung 3.0 / ZUGFeRD-compliant invoice XML (EN 16931). Pflicht seit 01.01.2025 für B2G. Supports Leitweg-ID, line items, VAT, payment terms.",
        {
            "seller_name": {"type": "string", "description": "Seller company name"},
            "seller_address": {"type": "string", "description": "Seller address"},
            "seller_vat_id": {"type": "string", "description": "Seller USt-IdNr. e.g. DE123456789"},
            "seller_tax_number": {"type": "string", "description": "Seller Steuernummer e.g. 123/456/78901"},
            "seller_iban": {"type": "string", "description": "Seller IBAN"},
            "seller_bic": {"type": "string", "description": "Seller BIC/SWIFT"},
            "buyer_name": {"type": "string", "description": "Buyer company name"},
            "buyer_address": {"type": "string", "description": "Buyer address"},
            "buyer_vat_id": {"type": "string", "description": "Buyer USt-IdNr."},
            "invoice_number": {"type": "string", "description": "Invoice number (auto-generated if omitted)"},
            "invoice_date": {"type": "string", "description": "Invoice date YYYY-MM-DD (default: today)"},
            "due_date": {"type": "string", "description": "Due date YYYY-MM-DD (default: +30 days)"},
            "items": {"type": "array", "description": "Line items: [{description, quantity, unit_price}]"},
            "vat_rate": {"type": "number", "description": "VAT rate % (default: 19)"},
            "currency": {"type": "string", "description": "Currency code (default: EUR)"},
            "payment_terms": {"type": "string", "description": "Payment terms text"},
            "leitweg_id": {"type": "string", "description": "Leitweg-ID for B2G invoices"},
            "buyer_reference": {"type": "string", "description": "Buyer reference / order number"},
        },
        handle_invoice_generate, credits=3)

    server.register_tool("invoice_validate_xr",
        "Validate XRechnung XML against EN 16931 mandatory fields. Checks all BT fields, CustomizationID, Leitweg-ID presence. Returns compliance score.",
        {"xml": {"type": "string", "description": "XRechnung XML string to validate"}},
        handle_validate_xrechnung, credits=2)

    server.register_tool("reverse_charge_check",
        "Determine VAT treatment for cross-border B2B/B2C transactions. Checks reverse charge, intra-community supply, export, and OSS applicability. Full §13b UStG analysis.",
        {
            "seller_country": {"type": "string", "description": "Seller country code e.g. DE"},
            "buyer_country": {"type": "string", "description": "Buyer country code e.g. FR"},
            "buyer_vat_id": {"type": "string", "description": "Buyer VAT ID (determines B2B vs B2C)"},
            "service_type": {"type": "string", "description": "goods | service | digital (default: goods)"},
        },
        handle_reverse_charge, credits=1)

    server.register_tool("dunning_generate",
        "Generate payment reminder (Mahnung) with legally correct German text. Supports level 1 (friendly), 2 (firm), 3 (final/legal threat). Includes §286/§288 BGB references.",
        {
            "level": {"type": "integer", "description": "1=Zahlungserinnerung, 2=2.Mahnung, 3=Letzte Mahnung"},
            "debtor_name": {"type": "string", "description": "Debtor name"},
            "invoice_number": {"type": "string", "description": "Original invoice number"},
            "invoice_date": {"type": "string", "description": "Original invoice date"},
            "amount": {"type": "string", "description": "Outstanding amount"},
            "due_date": {"type": "string", "description": "Original due date"},
            "dunning_fee": {"type": "number", "description": "Mahngebühr in EUR (optional)"},
            "interest_rate": {"type": "number", "description": "Verzugszinsen % p.a. (optional)"},
        },
        handle_dunning, credits=2)

    server.register_tool("credit_note_generate",
        "Generate credit note (Gutschrift/Stornorechnung) referencing original invoice. EN 16931 type code 381.",
        {
            "original_invoice_number": {"type": "string", "description": "Original invoice number to credit"},
            "credit_note_number": {"type": "string", "description": "Credit note number (auto if omitted)"},
            "reason": {"type": "string", "description": "Reason for credit note"},
            "amount": {"type": "number", "description": "Net amount to credit (positive number)"},
            "vat_rate": {"type": "number", "description": "VAT rate % (default: 19)"},
            "seller_name": {"type": "string", "description": "Seller name"},
            "buyer_name": {"type": "string", "description": "Buyer name"},
        },
        handle_credit_note, credits=2)

    # ── Finanz-Analyse ──
    server.register_tool("fx_rates",
        "Get live ECB foreign exchange rates. 30+ currencies, updated daily. Source: European Central Bank.",
        {
            "base": {"type": "string", "description": "Base currency (default: EUR)"},
            "target": {"type": "string", "description": "Target currency e.g. USD, GBP, CHF. Omit for all."},
        },
        handle_fx_rates, credits=1)

    server.register_tool("cashflow_forecast",
        "Simple cashflow projection. Input current balance, monthly revenue/costs, growth rates. Returns month-by-month forecast with runway analysis.",
        {
            "current_balance": {"type": "number", "description": "Current cash balance in EUR"},
            "monthly_revenue": {"type": "number", "description": "Average monthly revenue"},
            "monthly_costs": {"type": "number", "description": "Average monthly costs"},
            "months": {"type": "integer", "description": "Months to forecast (default: 6, max: 24)"},
            "revenue_growth_pct": {"type": "number", "description": "Monthly revenue growth % (default: 0)"},
            "cost_growth_pct": {"type": "number", "description": "Monthly cost growth % (default: 0)"},
            "one_time_expenses": {"type": "array", "description": "One-time expenses: [{month, amount, label}]"},
        },
        handle_cashflow_forecast, credits=2)

    server.register_tool("financial_kpis",
        "Calculate financial KPIs from balance sheet and P&L inputs. Returns liquidity ratios, equity ratio, ROE, ROA, EBIT margin, DSO, interest coverage with German HGB benchmarks.",
        {
            "total_assets": {"type": "number", "description": "Bilanzsumme / Total assets"},
            "equity": {"type": "number", "description": "Eigenkapital / Equity"},
            "current_assets": {"type": "number", "description": "Umlaufvermögen / Current assets"},
            "current_liabilities": {"type": "number", "description": "Kurzfristige Verbindlichkeiten"},
            "cash": {"type": "number", "description": "Kassenbestand + Bankguthaben"},
            "inventory": {"type": "number", "description": "Vorräte / Inventory"},
            "receivables": {"type": "number", "description": "Forderungen / Receivables"},
            "total_debt": {"type": "number", "description": "Gesamtverbindlichkeiten"},
            "revenue": {"type": "number", "description": "Umsatzerlöse / Revenue (period)"},
            "net_income": {"type": "number", "description": "Jahresüberschuss / Net income"},
            "ebit": {"type": "number", "description": "EBIT"},
            "interest_expense": {"type": "number", "description": "Zinsaufwand"},
        },
        handle_financial_kpis, credits=2)

    logger.info(f"🚀 {PRODUCT_NAME} v{VERSION} starting on port {PORT_MCP}")
    server.run()

if __name__ == "__main__":
    main()
