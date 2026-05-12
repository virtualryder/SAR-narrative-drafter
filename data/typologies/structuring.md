# Typology: Structuring (CTR Evasion)

**Typology ID:** STRUCTURING
**FinCEN Category:** Structuring
**References:** FinCEN Advisory FIN-2012-A001; 31 USC § 5324; 31 CFR § 1010.311; FFIEC BSA/AML Examination Manual, "Structuring"

## Description

Structuring is the act of breaking up a financial transaction into smaller transactions in order to avoid the $10,000 currency transaction reporting (CTR) threshold under 31 USC § 5324. The underlying activity may be legitimate (a small business owner who has heard CTRs are intrusive) or illicit (proceeds of crime), but the *act of structuring itself* is a federal felony separate from the underlying source of funds. A SAR is required when the institution has reason to suspect structuring, regardless of whether the source of funds is otherwise explained.

> **Disclaimer.** This typology card is a fictional teaching artifact created for portfolio demonstration. It paraphrases public FinCEN / FATF guidance and is not legal advice or a substitute for an institution's BSA officer's judgment.

## Diagnostic Indicators

| Indicator ID | Strength | Description |
|---|---|---|
| STRUCT-IND-01 | strong | Multiple cash deposits of $9,000-$9,999 by the same customer across **different branches** on the same business day. |
| STRUCT-IND-02 | strong | Cash transactions consistently and unusually just under $10,000, with no apparent business reason. |
| STRUCT-IND-03 | strong | Cash deposits aggregating to >$10,000 across **consecutive business days** by the same customer when the customer's account activity does not normally include large cash. |
| STRUCT-IND-04 | moderate | Customer asks teller about CTR thresholds, or asks how to make a deposit "without paperwork." |
| STRUCT-IND-05 | moderate | Customer requests teller to break a large deposit into smaller deposits. |
| STRUCT-IND-06 | moderate | Customer abandons or reduces a transaction when informed a CTR will be filed. |
| STRUCT-IND-07 | moderate | Cash deposits inconsistent with stated occupation, expected activity, or business type. |
| STRUCT-IND-08 | weak | Multiple ATM cash deposits aggregating near the CTR threshold. |

## Common Red Flags (Plain Language)

- Customer drives to multiple branches in one day to deposit cash.
- Deposit amounts cluster in the $9,000s without a reason.
- New customer's first activity is a string of near-threshold cash deposits.
- Cash deposits don't match the customer's stated occupation (e.g., a salaried W-2 employee depositing $9,500 cash daily).

## Investigation Steps the SAR Narrative Should Cover

1. Aggregate the customer's cash activity over the look-back window (typically 30–90 days).
2. Identify the dates on which aggregated cash exceeded the CTR threshold.
3. Cross-reference branch locations and counterparties.
4. Compare actual activity against the customer's expected activity from KYC.
5. Note any teller interactions documented in the alert.
