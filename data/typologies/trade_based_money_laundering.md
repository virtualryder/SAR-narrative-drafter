# Typology: Trade-Based Money Laundering (TBML)

**Typology ID:** TBML
**FinCEN Category:** Other suspicious activities — Trade-based money laundering
**References:** FinCEN Advisory FIN-2010-A001; FATF Report on Trade-Based Money Laundering (2006, updated); FFIEC BSA/AML Examination Manual, "Trade Finance Activities."

## Description

Trade-based money laundering disguises illicit value through the use of legitimate-looking commercial transactions. Common techniques include over-invoicing (paying more than the goods are worth, moving value to the seller), under-invoicing (paying less, moving value to the buyer), phantom shipping (paying for goods that don't exist), and multiple invoicing (collecting more than once for the same shipment). Detection relies on cross-referencing trade documents (commercial invoice, bill of lading, packing list, letter of credit) for internal consistency and against external benchmarks (customs data, fair market value of goods).

> **Disclaimer.** Fictional teaching artifact. Paraphrases public FinCEN / FATF guidance.

## Diagnostic Indicators

| Indicator ID | Strength | Description |
|---|---|---|
| TBML-IND-01 | strong | Invoice value significantly above or below the fair market price for the goods (typically >25% variance). |
| TBML-IND-02 | strong | Same shipment financed by multiple wire payments from different counterparties. |
| TBML-IND-03 | strong | Commercial invoice quantities or unit prices materially inconsistent with the bill of lading. |
| TBML-IND-04 | moderate | Goods description in invoice is generic or vague ("merchandise", "goods"). |
| TBML-IND-05 | moderate | Counterparty in one jurisdiction; shipping country in another with no apparent business reason. |
| TBML-IND-06 | moderate | Letter of credit beneficiary is a newly incorporated entity or has no documented operational history. |
| TBML-IND-07 | moderate | Customer's trade volume in a given period is inconsistent with their KYC-stated business size. |
| TBML-IND-08 | weak | Use of free-trade-zone intermediaries with limited transparency. |

## Common Red Flags (Plain Language)

- Invoice price doesn't match what the goods are worth on the open market.
- Bill of lading lists 100 units; commercial invoice lists 1,000 units.
- Two wires from two different companies pay for the same shipment.
- Goods description on the invoice is just "merchandise" or "various goods."
- A new entity is the beneficiary of a $500,000 letter of credit with no business history.

## Investigation Steps the SAR Narrative Should Cover

1. Reconcile the commercial invoice with the bill of lading (quantity, unit price, total).
2. Benchmark the invoice unit price against fair market value where possible.
3. Identify all wires that paid for the shipment; flag any from third parties.
4. Run sanctions screen against the shipping company, freight forwarder, and counterparty.
5. Compare trade volume to the customer's KYC profile.
