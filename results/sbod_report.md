# SNAILS / SBOD (SAP Business One demo) - does vendor-shipped metadata fix opaque ERP schemas?

**SBOD** is the SAP Business One US demo-company database, one of the 9 databases in the SNAILS benchmark (SIGMOD 2025). It contributes 100 of SNAILS' 503 questions, split across 9 SAP functional modules. The physical schema has 2,588 tables with SAP's cryptic names (e.g. `OCTG`, `OINV`, `CardCode`); each question is answered against its module's populated tables only (as in SNAILS).

**Levels.** *Native* = SAP's own identifiers. *Least* = SNAILS' N3 (least natural) renaming, applied physically to a copy of the DB (e.g. `ReconType` -> `RcType`, `PayeeName` -> `Py_nm`).

**Arms** (same tool-using agent, same tools and prompt; only the schema context returned by list/search/describe differs):

- **raw**: names, types, row counts
- **prof**: + data profile & inferred joins
- **kg**: + SAP-shipped table/column descriptions

SAP descriptions come from SAP's published B1 data dictionary (shipped in the SNAILS repo), keyed by native identifier and mapped onto the renamed schema; SNAILS' human-readable renamings are never shown. Scoring: execution match (gold columns as value multisets, equal row count).

## 1. Headline: agent accuracy (%) on the 100 SBOD questions (mean ± sd over repeat runs)

| model | scorer | runs | native raw | native prof | native kg | least raw | least prof | least kg |
|---|---|---|---|---|---|---|---|---|
| gpt-4.1 (agent) | ours | 3 | 53.7 ± 4.6 | 54.3 ± 0.6 | 75.0 ± 0.0 | 40.3 ± 2.5 | 40.7 ± 3.2 | 77.7 ± 0.6 |
| gpt-4.1 (agent) | paper (auto) | 3 | 52.7 ± 4.6 | 54.0 ± 0.0 | 74.7 ± 0.6 | 39.7 ± 2.1 | 40.3 ± 2.9 | 76.7 ± 0.6 |
| gpt-6-sol (agent) | ours | 3 | 75.3 ± 0.6 | 77.0 ± 1.0 | 81.0 ± 2.0 | 68.0 ± 0.0 | 68.7 ± 0.6 | 77.0 ± 1.7 |
| gpt-6-sol (agent) | paper (auto) | 3 | 71.7 ± 0.6 | 73.0 ± 1.0 | 76.3 ± 2.5 | 64.3 ± 0.6 | 65.3 ± 1.2 | 72.3 ± 1.5 |

Paper baselines on the same SBOD questions (zero-shot, full module schema in prompt; from SNAILS' released annotations; *auto* = automatic result-set match only, *auto+manual* = the paper's reported correctness):

| model (SNAILS paper) | native auto | native auto+manual | least (N3) auto | least auto+manual | n |
|---|---|---|---|---|---|
| gpt-4o | 65 | 65 | 44 | 44 | 100 |
| gpt-4-0125-preview | 28 | 28 | 22 | 23 | 100 |
| gemini-1.5-pro-latest | 34 | 34 | 22 | 22 | 100 |
| DINSQL | 47 | 47 | 29 | 29 | 100 |
| gpt-3.5-turbo | 32 | 36 | 21 | 21 | 100 |
| CodeS | 31 | 31 | 9 | 9 | 100 |

## 1b. Paper-setup replication: zero-shot, full module schema in one prompt (SNAILS prompt template)

Same prompt template as SNAILS (`gpt-query-generation.json` + `#Table( col type, ...)` schema block), SQLite dialect. Arms: **zs-raw** = schema only (the paper's setting); **zs-desc** = + SAP table/column descriptions inline; **zs-kg** = + descriptions + inferred join paths. Scored with a port of the paper's automatic scorer (`semantic_compare.compare_gold_to_generated`, validated 91/96 agreement on the paper's own gpt-4o annotations) and with ours. Mean ± sd over runs (temperature 0 / reasoning none).

| model | level | zs-raw (paper scorer) | zs-desc (paper scorer) | zs-kg (paper scorer) | zs-raw (ours) | zs-desc (ours) | zs-kg (ours) | runs |
|---|---|---|---|---|---|---|---|---|
| gpt-4o | native | 57.3 ± 1.5 | 71.0 ± 1.0 | 69.3 ± 2.1 | 58.0 ± 2.0 | 71.0 ± 1.0 | 69.3 ± 2.1 | 3 |
| gpt-4o | least | 42.3 ± 3.1 | 71.3 ± 0.6 | 69.7 ± 0.6 | 42.3 ± 2.9 | 72.0 ± 1.0 | 69.7 ± 0.6 | 3 |
| gpt-4.1 | native | 61.3 ± 0.6 | 74.7 ± 2.5 | 75.0 ± 1.7 | 62.3 ± 0.6 | 75.0 ± 2.0 | 76.0 ± 1.7 | 3 |
| gpt-4.1 | least | 47.7 ± 0.6 | 74.0 ± 1.0 | 77.0 ± 2.0 | 47.7 ± 0.6 | 75.0 ± 1.0 | 78.0 ± 2.0 | 3 |
| gpt-6-sol | native | 74.0 ± 1.0 | 79.7 ± 1.2 | 79.0 ± 0.0 | 74.0 ± 1.0 | 80.3 ± 0.6 | 80.0 ± 0.0 | 3 |
| gpt-6-sol | least | 60.3 ± 3.8 | 78.3 ± 1.2 | 79.7 ± 1.5 | 60.7 ± 4.2 | 78.3 ± 1.2 | 79.7 ± 1.5 | 3 |

SNAILS paper, gpt-4o (earlier model version, MS SQL dialect): native 65 auto-only / 65 auto+manual; least 44 / 44. Our zs-raw gpt-4o row is the like-for-like reproduction of the auto-only number.

Paired test on the majority vote over runs (paper scorer), zero-shot:

| model | level | comparison | b01 | b10 | p |
|---|---|---|---|---|---|
| gpt-4o | native | zs-raw -> zs-desc | 15 | 1 | 0.00052 ** |
| gpt-4o | native | zs-desc -> zs-kg | 4 | 6 | 0.75 |
| gpt-4o | native | zs-raw -> zs-kg | 17 | 5 | 0.017 * |
| gpt-4o | least | zs-raw -> zs-desc | 30 | 1 | 3e-08 ** |
| gpt-4o | least | zs-desc -> zs-kg | 3 | 5 | 0.73 |
| gpt-4o | least | zs-raw -> zs-kg | 29 | 2 | 4.6e-07 ** |
| gpt-4.1 | native | zs-raw -> zs-desc | 16 | 2 | 0.0013 ** |
| gpt-4.1 | native | zs-desc -> zs-kg | 6 | 7 | 1 |
| gpt-4.1 | native | zs-raw -> zs-kg | 17 | 4 | 0.0072 ** |
| gpt-4.1 | least | zs-raw -> zs-desc | 28 | 1 | 1.1e-07 ** |
| gpt-4.1 | least | zs-desc -> zs-kg | 6 | 3 | 0.51 |
| gpt-4.1 | least | zs-raw -> zs-kg | 31 | 1 | 1.5e-08 ** |
| gpt-6-sol | native | zs-raw -> zs-desc | 7 | 2 | 0.18 |
| gpt-6-sol | native | zs-desc -> zs-kg | 0 | 1 | 1 |
| gpt-6-sol | native | zs-raw -> zs-kg | 6 | 2 | 0.29 |
| gpt-6-sol | least | zs-raw -> zs-desc | 19 | 2 | 0.00022 ** |
| gpt-6-sol | least | zs-desc -> zs-kg | 1 | 1 | 1 |
| gpt-6-sol | least | zs-raw -> zs-kg | 20 | 3 | 0.00049 ** |

## 2. Effect of naturalness (native - least, points; lower is better)

| model | raw | prof | kg |
|---|---|---|---|
| gpt-4.1 | +13 | +14 | -3 |
| gpt-6-sol | +7 | +8 | +4 |

## 3. Paired significance, agent (exact McNemar on the majority vote over repeat runs; b01 = only right arm correct, b10 = only left arm correct)

| model | level | comparison | b01 | b10 | p |
|---|---|---|---|---|---|
| gpt-4.1 | native | raw -> prof | 14 | 12 | 0.85 |
| gpt-4.1 | native | prof -> kg | 24 | 3 | 4.9e-05 ** |
| gpt-4.1 | native | raw -> kg | 25 | 2 | 5.6e-06 ** |
| gpt-4.1 | least | raw -> prof | 14 | 11 | 0.69 |
| gpt-4.1 | least | prof -> kg | 41 | 2 | 2.2e-10 ** |
| gpt-4.1 | least | raw -> kg | 43 | 1 | 5.1e-12 ** |
| gpt-6-sol | native | raw -> prof | 5 | 1 | 0.22 |
| gpt-6-sol | native | prof -> kg | 4 | 2 | 0.69 |
| gpt-6-sol | native | raw -> kg | 7 | 1 | 0.07 |
| gpt-6-sol | least | raw -> prof | 5 | 4 | 1 |
| gpt-6-sol | least | prof -> kg | 12 | 3 | 0.035 * |
| gpt-6-sol | least | raw -> kg | 12 | 2 | 0.013 * |

## 4. By SAP module (accuracy %, least level - the opaque setting)

| module | N | tables | gpt-4.1 raw | gpt-4.1 prof | gpt-4.1 kg | gpt-6-sol raw | gpt-6-sol prof | gpt-6-sol kg |
|---|---|---|---|---|---|---|---|---|
| Banking | 10 | 33 | 17 | 13 | 77 | 47 | 43 | 60 |
| Business Partners | 10 | 26 | 40 | 40 | 63 | 47 | 70 | 57 |
| Finance | 10 | 61 | 37 | 30 | 67 | 53 | 53 | 70 |
| General | 10 | 71 | 23 | 47 | 83 | 87 | 93 | 100 |
| Human Resources | 20 | 10 | 57 | 52 | 93 | 78 | 75 | 95 |
| Inventory and Production | 10 | 65 | 27 | 50 | 70 | 63 | 57 | 70 |
| Reports | 10 | 13 | 47 | 37 | 70 | 73 | 70 | 77 |
| Sales Opportunities | 10 | 7 | 30 | 13 | 70 | 63 | 73 | 73 |
| Service | 10 | 13 | 70 | 73 | 90 | 90 | 77 | 73 |

Same, native level:

| module | gpt-4.1 raw | gpt-4.1 prof | gpt-4.1 kg | gpt-6-sol raw | gpt-6-sol prof | gpt-6-sol kg |
|---|---|---|---|---|---|---|
| Banking | 33 | 33 | 70 | 47 | 47 | 70 |
| Business Partners | 53 | 40 | 73 | 63 | 67 | 67 |
| Finance | 23 | 40 | 60 | 60 | 63 | 67 |
| General | 57 | 40 | 93 | 100 | 100 | 100 |
| Human Resources | 75 | 70 | 92 | 95 | 90 | 95 |
| Inventory and Production | 53 | 43 | 60 | 70 | 70 | 70 |
| Reports | 53 | 60 | 53 | 70 | 77 | 77 |
| Sales Opportunities | 40 | 57 | 70 | 70 | 77 | 80 |
| Service | 73 | 90 | 87 | 83 | 90 | 90 |

## 5. Efficiency (mean per question)

| model | level | arm | tool calls | search/list calls | describe calls | run_sql calls | seconds |
|---|---|---|---|---|---|---|---|
| gpt-4.1 | native | raw | 10.9 | 2.7 | 3.6 | 3.6 | 80 |
| gpt-4.1 | native | prof | 9.1 | 2.3 | 3.3 | 2.5 | 67 |
| gpt-4.1 | native | kg | 6.6 | 1.7 | 2.0 | 1.9 | 49 |
| gpt-4.1 | least | raw | 14.7 | 4.1 | 5.3 | 4.3 | 98 |
| gpt-4.1 | least | prof | 11.0 | 3.3 | 3.9 | 2.8 | 74 |
| gpt-4.1 | least | kg | 6.4 | 1.7 | 2.0 | 1.7 | 47 |
| gpt-6-sol | native | raw | 9.1 | 1.6 | 4.2 | 2.3 | 30 |
| gpt-6-sol | native | prof | 7.8 | 1.6 | 3.9 | 1.3 | 26 |
| gpt-6-sol | native | kg | 5.8 | 1.4 | 2.2 | 1.2 | 23 |
| gpt-6-sol | least | raw | 11.5 | 1.8 | 5.2 | 3.4 | 36 |
| gpt-6-sol | least | prof | 8.8 | 1.7 | 4.5 | 1.6 | 28 |
| gpt-6-sol | least | kg | 5.8 | 1.3 | 2.2 | 1.2 | 24 |

## 6. Failure types (least level)

| model | arm | wrong row count | wrong/missing values | SQL error / no SQL |
|---|---|---|---|---|
| gpt-4.1 | raw | 120 | 55 | 4 |
| gpt-4.1 | prof | 106 | 69 | 3 |
| gpt-4.1 | kg | 48 | 19 | 0 |
| gpt-6-sol | raw | 54 | 41 | 1 |
| gpt-6-sol | prof | 52 | 42 | 0 |
| gpt-6-sol | kg | 43 | 26 | 0 |

## 7. Examples where SAP metadata flipped the outcome (least level, prof wrong -> kg right)

**SBODemoUS-Banking#10** (gpt-4.1) - *For the payment term with the term group code 'Net30', show the number of additional days, number of installments, and whether or not value added tax is applied on the first installment.*

- gold (least): `SELECT `ED`, `I_NUM`, `VATF` FROM `OCTG` WHERE `PYGP` = 'Net30'`
- prof SQL (gold column 'I_num' not found): `SELECT ED AS AdditionalDays, Nop AS Installments, VATF AS VAT_on_First_Installment FROM OCTG WHERE PyGp = 'Net30';`
- kg SQL (match): `SELECT ED AS number_of_additional_days, I_num AS number_of_installments, VATF AS VAT_applied_on_first_installment FROM OCTG WHERE PyGp = 'Net30'`

**SBODemoUS-Banking#3** (gpt-4.1) - *What are the account numbers that have checks for payment with more than one line? Include only one entry per account number.*

- gold (least): `SELECT DISTINCT `ACCNUM` FROM `OCHO` O JOIN `CHO1` ON `O`.`CK` = `CHO1`.`CK` GROUP BY `ACCNUM`, `O`.`CK` HAVING COUNT (*) > 1`
- prof SQL (rows gold=1 agent=3): `SELECT DISTINCT cr_A AS AccountNumber FROM CHO1 WHERE CK IN ( SELECT CK FROM CHO1 GROUP BY CK HAVING COUNT(*) > 1 )`
- kg SQL (match): `SELECT DISTINCT accNum FROM OCHO WHERE PmtNum IN (SELECT D_num FROM VPM2 GROUP BY D_num HAVING COUNT(*) > 1)`

**SBODemoUS-Banking#4** (gpt-4.1) - *What are the witholding tax deduction amounts and percents for checks for payment associated with the account with account number '100-3443-7867'?*

- gold (least): `SELECT `DED`, `DDCTPRCNT` FROM `OCHO` WHERE `ACCNUM` = '100-3443-7867'`
- prof SQL (rows gold=6 agent=0): `SELECT DedSm, DdctPrcnt FROM OVPM WHERE BnkAcct = '100-3443-7867' AND PMth = 'Outgoing Checks'`
- kg SQL (match): `SELECT Ded AS witholding_tax_deduction_amount, DdctPrcnt AS witholding_tax_deduction_percent FROM OCHO WHERE accNum = '100-3443-7867'`

**SBODemoUS-Banking#7** (gpt-4.1) - *How many incoming invoices document an applied value added tax of more than 700?*

- gold (least): `SELECT COUNT (*) INVOICECOUNT FROM `RCT2` WHERE `VATAPP` > 700`
- prof SQL (gold column 'INVOICECOUNT' not found): `SELECT COUNT(*) FROM PEX1 WHERE VatApp > 700`
- kg SQL (match): `SELECT COUNT(*) FROM RCT2 WHERE VatApp > 700`

## 8. Caveats

- The agent is a multi-turn tool-using setup; section 1b is the like-for-like zero-shot comparison with the paper. Paper 'auto+manual' includes human validation we cannot replicate; compare automatic numbers.
- 4 of 100 SBOD gold queries return an empty result; an empty agent result matches them.
- SAP descriptions cover SAP's standard tables; they are the vendor's dictionary, not hand-written for this benchmark.
- Sections 2, 4-6 pool all repeat runs per model; section 7 examples come from the first run.
- gpt-4o on the endpoint is version 2024-11-20; the paper used an earlier gpt-4o snapshot.
- Literature check (Dec 2026): no published SNAILS/SBOD results beyond the original paper were found, so the paper's numbers are the reference baseline.