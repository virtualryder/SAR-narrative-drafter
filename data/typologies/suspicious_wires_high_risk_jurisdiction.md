# Typology: Suspicious Wires to High-Risk Jurisdiction

**Typology ID:** WIRE_HIGH_RISK_JURISDICTION
**FinCEN Category:** Other suspicious activities — Movement of funds to / from high-risk jurisdiction
**References:** FinCEN Advisory FIN-2020-A006; FATF "High-Risk Jurisdictions subject to a Call for Action"; OFAC sanctions program guidance; FFIEC BSA/AML Examination Manual, "International Wire Transfers."

## Description

Wire activity to or from jurisdictions that are FATF-listed, OFAC-sanctioned, or otherwise designated high-risk warrants enhanced scrutiny. Suspicion is heightened when wires are: (a) round-dollar amounts inconsistent with commercial activity, (b) to jurisdictions with no apparent business connection for the customer, (c) routed through correspondent banks that are themselves on watch lists, or (d) accompanied by adverse media on the counterparty.

> **Disclaimer.** Fictional teaching artifact. Paraphrases public FATF and FinCEN guidance.

## Diagnostic Indicators

| Indicator ID | Strength | Description |
|---|---|---|
| WIRE-IND-01 | strong | Outbound wires to a FATF-listed jurisdiction or an OFAC-sanctioned country, where the customer has no documented business connection. |
| WIRE-IND-02 | strong | Round-dollar wire amounts ($25,000, $50,000, $100,000) inconsistent with commercial invoicing patterns. |
| WIRE-IND-03 | strong | Beneficiary counterparty matches an OFAC SDN list, EU consolidated list, or UN 1267 list (any strength). |
| WIRE-IND-04 | moderate | Counterparty named in adverse media for sanctions evasion, fraud, or trafficking. |
| WIRE-IND-05 | moderate | Wire routed through a correspondent bank in a high-risk jurisdiction with no apparent business reason. |
| WIRE-IND-06 | moderate | Wire purpose field is generic ("services", "consulting") with no supporting invoice on file. |
| WIRE-IND-07 | moderate | Multiple wires of similar amounts within a short window to the same beneficiary, inconsistent with the customer's stated business activity. |
| WIRE-IND-08 | weak | Wire to a free-trade-zone shell company. |

## Common Red Flags (Plain Language)

- A customer with a domestic-only stated business wires $50,000 round-dollar amounts to a country they have no business in.
- Wire purpose is vague ("services rendered") with no invoice backup.
- Beneficiary entity name comes up in adverse-media searches.
- Sudden change in wire activity pattern after a long history of stable behavior.

## Investigation Steps the SAR Narrative Should Cover

1. Identify the destination jurisdictions and confirm FATF / OFAC status.
2. Run sanctions screen against the counterparty name and account.
3. Run adverse-media search against the counterparty.
4. Compare wire activity to the customer's expected business pattern from KYC.
5. Note whether supporting invoices or contracts are on file.
