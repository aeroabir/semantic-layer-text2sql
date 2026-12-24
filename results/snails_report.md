# SNAILS: does an ontology layer recover accuracy lost to opaque identifiers?


Agent: same tool-using SQL agent in every arm (list/search/describe/run_sql, <=20 turns). Levels: Native identifiers vs Least (SNAILS N3 abbreviations, DB physically renamed). Scoring: execution match (gold columns as value multisets, equal row count) - stricter/looser in places than the paper's manually validated scoring, so paper numbers are indicative only.


## gpt-4.1  (2212 agent runs, `snails-20261213-121317-gpt-4.1`)

Execution accuracy (%) by database, naturalness level and context arm. kg = prof + SAP vendor descriptions (SBOD only).

| DB | N | native raw | native prof | native kg | least raw | least prof | least kg |
|---|---|---|---|---|---|---|---|
| ASIS | 40 | 67.5 | 60.0 | =prof | 52.5 | 40.0 | =prof |
| ATBI | 40 | 65.0 | 62.5 | =prof | 67.5 | 70.0 | =prof |
| CWO | 40 | 65.0 | 62.5 | =prof | 67.5 | 65.0 | =prof |
| KIS | 40 | 85.0 | 80.0 | =prof | 62.5 | 52.5 | =prof |
| NTSB | 100 | 43.0 | 43.0 | =prof | 39.0 | 37.0 | =prof |
| NYSED | 63 | 38.1 | 44.4 | =prof | 27.0 | 36.5 | =prof |
| NPFM | 40 | 77.5 | 85.0 | =prof | 67.5 | 87.5 | =prof |
| PILB | 40 | 67.5 | 67.5 | =prof | 60.0 | 70.0 | =prof |
| **SBOD (SAP B1)** | 100 | 59.0 | 55.0 | 75.0 | 38.0 | 37.0 | 78.0 |
| non-SBOD (8 DBs) | 403 | 59.1 | 59.1 | =prof | 51.4 | 53.1 | =prof |
| **ALL** | 503 | 59.0 | 58.3 | 75.0 | 48.7 | 49.9 | 78.0 |

Best-available-context arm (kg on SBOD, prof elsewhere) vs raw, 503 questions:

| level | raw | ontology layer | paper GPT-4o (zero-shot) |
|---|---|---|---|
| native | 59.0 | 62.2 | ~58 |
| least | 48.7 | 58.1 | ~39 |

Opacity penalty (native - least, percentage points):

| arm | all | non-SBOD | SBOD |
|---|---|---|---|
| raw | +10.3 | +7.7 | +21.0 |
| prof | +8.4 | +6.0 | +18.0 |
| kg | -3.0 | - | -3.0 |

Paired McNemar (exact) - b01 = only the second arm correct, b10 = only the first:

| comparison | level | scope | b01 | b10 | p |
|---|---|---|---|---|---|
| raw -> prof | native | all | 56 | 60 | 0.781 |
| raw -> prof | least | all | 58 | 52 | 0.634 |
| raw -> prof | native | non-SBOD | 47 | 47 | 1 |
| raw -> prof | least | non-SBOD | 48 | 41 | 0.525 |
| raw -> prof | native | SBOD | 9 | 13 | 0.523 |
| raw -> prof | least | SBOD | 10 | 11 | 1 |
| prof -> kg | native | SBOD | 24 | 4 | 0.00018 * |
| prof -> kg | least | SBOD | 42 | 1 | 1e-11 * |
| raw -> kg | native | SBOD | 19 | 3 | 0.000855 * |
| raw -> kg | least | SBOD | 41 | 1 | 1.96e-11 * |
| raw -> best-available | native | all 503 | 66 | 50 | 0.163 |
| raw -> best-available | least | all 503 | 89 | 42 | 4.92e-05 * |

Efficiency (mean per question):

| level | arm | tool calls | seconds | crashes |
|---|---|---|---|---|
| native | raw | 8.3 | 54 | 0 |
| native | prof | 7.3 | 45 | 0 |
| native | kg | 6.3 | 45 | 0 |
| least | raw | 12.2 | 71 | 0 |
| least | prof | 9.3 | 57 | 0 |
| least | kg | 6.4 | 49 | 0 |

Failure types: rows 532, gold column 'VEHCOUNT' not found 40, gold column 'CRASHCOUNT' not found 18, gold column 'VEHICLECOUNT' not found 10, gold column 'ENTITY_NAME' not found 9, gold column 'SCHOOLCOUNT' not found 8, gold column 'EN' not found 7, gold column 'ACCIDENTCOUNT' not found 6, gold column 'RECFRONT1' not found 5, no sql 5, agent sql error 4, gold column 'SSMA_TimeStamp' not found 4, gold column 'obsCount' not found 4, gold column 'TYPECOUNT' not found 4, gold column 'schoolCount' not found 4, gold column 'AVGRATE' not found 4, gold column 'L1' not found 4, gold column 'mk' not found 4, gold column 'SPECIESCOUNT' not found 3, gold column 'genus' not found 3, gold column 'SD' not found 3, gold column 'OBSCOUNT' not found 3, gold column 'VEHICLE_COUNT' not found 3, gold column 'DISTRACTACCIDENTCOUNT' not found 3, gold column 'CORE_COHORT' not found 3, gold column 'SUBJECTCOUNT' not found 3, gold column 'avgRate' not found 3, gold column 'SchoolCount' not found 3, gold column 'DEBITSUM' not found 3, gold column 'debitSum' not found 3, gold column 'HIGHYEAR' not found 3, gold column 'HighYear' not found 3, gold column 'SOP' not found 3, gold column 'AVGVOLUME' not found 3, gold column 'avgVolume' not found 3, gold column 'DataSource' not found 3, gold column 'ENTRYCOUNT' not found 3, gold column 'OCCCOUNT' not found 3, gold column 'AVGDEPTIME' not found 3, gold column 'CMAX' not found 3, gold column 'minnowCountSum' not found 2, gold column 'MINNOWCOUNTSUM' not found 2, gold column 'avgTemp' not found 2, gold column 'AVGTEMP' not found 2, gold column 'AVGTEMPC' not found 2, gold column 'avgTempC' not found 2, gold column 'Plot_ID' not found 2, gold column 'Pl_ID' not found 2, gold column 'Decay' not found 2, gold column 'Year' not found 2, gold column 'Yr' not found 2, gold column 'LcNm' not found 2, gold column 'Loc_Name' not found 2, gold column 'LocCount' not found 2, gold column 'LOCCOUNT' not found 2, gold column 'Xc' not found 2, gold column 'Xcoord' not found 2, gold column 'AVGLENGTH' not found 2, gold column 'Make' not found 2, gold column 'PVALUE' not found 2, gold column 'NOBELTCOUNT' not found 2, gold column 'WINDSHIELD_DAMAGE_COUNT' not found 2, gold column 'DVBARRIER' not found 2, gold column 'COUNT (*)' not found 2, gold column 'EQUIP' not found 2, gold column 'VEHNO' not found 2, gold column 'noPartCount' not found 2, gold column 'ELL_COUNT' not found 2, gold column 'subjectCount' not found 2, gold column 'NOPARTCOUNT' not found 2, gold column 'HSCount' not found 2, gold column 'HSCOUNT' not found 2, gold column 'avgEnt' not found 2, gold column 'avgScore' not found 2, gold column 'AVGENT' not found 2, gold column 'princLow' not found 2, gold column 'ENT_CD' not found 2, gold column 'PRINCLOW' not found 2, gold column 'DISTRICT_NAME' not found 2, gold column 'NTch' not found 2, gold column 'OOCCount' not found 2, gold column 'TC' not found 2, gold column 'Common_Name' not found 2, gold column 'obs_count' not found 2, gold column 'Cm_Nm' not found 2, gold column 'perc_stations' not found 2, gold column 'PERC_STATIONS' not found 2, gold column 'invoiceCount' not found 2, gold column 'InstNum' not found 2, gold column 'INVOICECOUNT' not found 2, gold column 'DepNum' not found 2, gold column 'FIRSTPMTAVG' not found 2, gold column 'queryCount' not found 2, gold column 'JTC' not found 2, gold column 'SoE' not found 2, gold column 'QCtg' not found 2, gold column 'MkRd' not found 2, gold column 'REALPROFSYS' not found 2, gold column 'AVGLOCPROFIT' not found 2, gold column 'CALLCOUNT' not found 2, gold column 'callCount' not found 2, gold column 'INJCOUNT' not found 2, gold column 'AVGNOTIFICATIONTIME' not found 2, gold column 'AVGARRIVALTIME' not found 2, gold column 'AVGMEDARRIVE' not found 2, gold column 'EQ' not found 2, gold column 'PUPIL_COUNT_TOT' not found 2, gold column 'FNSP' not found 2, gold column 'TRAPCOUNT' not found 1, gold column 'TURTLEWEIGHT' not found 1, gold column 'COUNT (DISTINCT `RC_ID`)' not found 1, gold column 'avgCarLen' not found 1, gold column 'AvgDBH' not found 1, gold column 'P_Tp' not found 1, gold column 'AVGDBH' not found 1, gold column 'gns' not found 1, gold column 'Deadwood_Count' not found 1, gold column 'CNum' not found 1, gold column 'deerCount' not found 1, gold column 'errorCount' not found 1, gold column 'ERRORCOUNT' not found 1, gold column 'MAMMALCOUNT' not found 1, gold column 'Svy' not found 1, gold column 'mammalCount' not found 1, gold column 'avgSlope' not found 1, gold column 'EVENTCOUNT' not found 1, gold column 'avgSoilDisturbance' not found 1, gold column 'Reason' not found 1, gold column 'AVGSOILDISTURBANCE' not found 1, gold column 'AVGSLOPE' not found 1, gold column 'Rsn' not found 1, gold column 'LIdx' not found 1, gold column 'TrCond' not found 1, gold column 'ECENTROID' not found 1, gold column 'DcStgDescr' not found 1, gold column 'CPN' not found 1, gold column 'CanPos_Name' not found 1, gold column 'L_ID' not found 1, gold column 'S_C' not found 1, gold column 'Mon' not found 1, gold column 'RECORDEDEVENTCOUNT' not found 1, gold column "STRFTIME ('%m', `E_DT`)" not found 1, gold column 'CASECOUNT' not found 1, gold column 'COUNT(DISTINCT CASEID)' not found 1, gold column 'AVGDIFF' not found 1, gold column 'DISTRACTION_COUNT' not found 1, gold column 'entryCount' not found 1, gold column 'ENR' not found 1, gold column 'PCT' not found 1, gold column 'SBJCT' not found 1, gold column 'SUBJECT' not found 1, gold column 'entCount' not found 1, gold column 'ELLAVG' not found 1, gold column 'ELLAvg' not found 1, gold column 'AVGSCORE' not found 1, gold column 'L2' not found 1, gold column 'COHORT_COUNT' not found 1, gold column 'STUDENTCOUNT' not found 1, gold column 'TOTAL_COUNT' not found 1, gold column 'TEST_COUNT' not found 1, gold column 'SITE_COUNT' not found 1, gold column 'OOCCOUNT' not found 1, gold column 'DST_NM' not found 1, gold column 'station_count' not found 1, gold column 'STATIONCOUNT' not found 1, gold column 'Datum' not found 1, gold column 'STATION_COUNT' not found 1, gold column 'Isl' not found 1, gold column 'NumObservations' not found 1, gold column 'Ln_final' not found 1, gold column 'Island' not found 1, gold column 'CardCode' not found 1, gold column 'RctAbs' not found 1, gold column 'kingfisher_count' not found 1, gold column 'GroupName' not found 1, gold column 'PARTNERCOUNT' not found 1, gold column 'QUERYCOUNT' not found 1, gold column 'avgCapacity' not found 1, gold column 'AVGCAPACITY' not found 1, gold column 'Nm' not found 1, gold column 'HIN' not found 1, gold column 'StatusOfP' not found 1, gold column 'AVG (`VCY`)' not found 1, gold column 'QCategory' not found 1, gold column 'Itms_GN' not found 1, gold column 'MrkrRed' not found 1, gold column 'AUTHGRPN' not found 1, gold column 'Op_ID' not found 1, gold column 'avgLocProfit' not found 1, gold column 'WGT3AVG' not found 1, gold column 'C_ID' not found 1, gold column 'CASEID' not found 1, gold column 'COUNT(*)' not found 1, gold column 'PNTST' not found 1, gold column 'ENTITY_CD' not found 1, gold column 'numTypes' not found 1, gold column 'KINGFISHER_COUNT' not found 1, gold column 'I_num' not found 1, gold column 'ct_dt' not found 1, gold column 'T_Nm' not found 1, gold column 'JTCode' not found 1, gold column 'RsNm' not found 1, gold column 'Csg' not found 1, gold column 'OnHand' not found 1, gold column 'Consig' not found 1, gold column 'OH' not found 1, gold column 'CstmrName' not found 1


## gpt-6-sol  (2212 agent runs, `snails-20261213-121322-gpt-6-sol`)

Execution accuracy (%) by database, naturalness level and context arm. kg = prof + SAP vendor descriptions (SBOD only).

| DB | N | native raw | native prof | native kg | least raw | least prof | least kg |
|---|---|---|---|---|---|---|---|
| ASIS | 40 | 60.0 | 60.0 | =prof | 57.5 | 47.5 | =prof |
| ATBI | 40 | 62.5 | 60.0 | =prof | 57.5 | 62.5 | =prof |
| CWO | 40 | 62.5 | 60.0 | =prof | 57.5 | 47.5 | =prof |
| KIS | 40 | 80.0 | 87.5 | =prof | 82.5 | 85.0 | =prof |
| NTSB | 100 | 64.0 | 63.0 | =prof | 68.0 | 65.0 | =prof |
| NYSED | 63 | 52.4 | 57.1 | =prof | 44.4 | 50.8 | =prof |
| NPFM | 40 | 82.5 | 87.5 | =prof | 77.5 | 80.0 | =prof |
| PILB | 40 | 67.5 | 70.0 | =prof | 55.0 | 62.5 | =prof |
| **SBOD (SAP B1)** | 100 | 75.0 | 78.0 | 81.0 | 68.0 | 68.0 | 76.0 |
| non-SBOD (8 DBs) | 403 | 65.3 | 66.7 | =prof | 62.3 | 62.3 | =prof |
| **ALL** | 503 | 67.2 | 69.0 | 81.0 | 63.4 | 63.4 | 76.0 |

Best-available-context arm (kg on SBOD, prof elsewhere) vs raw, 503 questions:

| level | raw | ontology layer | paper GPT-4o (zero-shot) |
|---|---|---|---|
| native | 67.2 | 69.6 | ~58 |
| least | 63.4 | 65.0 | ~39 |

Opacity penalty (native - least, percentage points):

| arm | all | non-SBOD | SBOD |
|---|---|---|---|
| raw | +3.8 | +3.0 | +7.0 |
| prof | +5.6 | +4.4 | +10.0 |
| kg | +5.0 | - | +5.0 |

Paired McNemar (exact) - b01 = only the second arm correct, b10 = only the first:

| comparison | level | scope | b01 | b10 | p |
|---|---|---|---|---|---|
| raw -> prof | native | all | 32 | 23 | 0.281 |
| raw -> prof | least | all | 34 | 34 | 1 |
| raw -> prof | native | non-SBOD | 27 | 21 | 0.471 |
| raw -> prof | least | non-SBOD | 26 | 26 | 1 |
| raw -> prof | native | SBOD | 5 | 2 | 0.453 |
| raw -> prof | least | SBOD | 8 | 8 | 1 |
| prof -> kg | native | SBOD | 5 | 2 | 0.453 |
| prof -> kg | least | SBOD | 12 | 4 | 0.0768 |
| raw -> kg | native | SBOD | 7 | 1 | 0.0703 |
| raw -> kg | least | SBOD | 12 | 4 | 0.0768 |
| raw -> best-available | native | all 503 | 34 | 22 | 0.141 |
| raw -> best-available | least | all 503 | 38 | 30 | 0.396 |

Efficiency (mean per question):

| level | arm | tool calls | seconds | crashes |
|---|---|---|---|---|
| native | raw | 8.2 | 43 | 0 |
| native | prof | 6.7 | 39 | 0 |
| native | kg | 5.8 | 41 | 0 |
| least | raw | 10.5 | 52 | 0 |
| least | prof | 8.0 | 42 | 0 |
| least | kg | 5.8 | 43 | 0 |

Failure types: rows 388, gold column 'VEHCOUNT' not found 13, gold column 'CRASHCOUNT' not found 9, gold column 'VEHICLE_COUNT' not found 8, gold column 'EN' not found 7, gold column 'L1' not found 7, gold column 'ACCIDENTCOUNT' not found 5, gold column 'C_ID' not found 5, gold column 'ENTITY_NAME' not found 5, gold column 'LID' not found 4, gold column 'LocationID' not found 4, gold column 'SSMA_TimeStamp' not found 4, gold column 'LcNm' not found 4, gold column 'Loc_Name' not found 4, gold column 'CASEID' not found 4, gold column 'SCHOOLCOUNT' not found 4, gold column 'AVGRATE' not found 4, gold column 'Wth' not found 3, gold column 'Weather' not found 3, agent sql error 3, gold column 'obsCount' not found 3, gold column 'OBSCOUNT' not found 3, gold column 'AVGARRIVALTIME' not found 3, gold column 'AVGFRONT' not found 3, gold column 'RECFRONT1' not found 3, gold column 'avgRate' not found 3, gold column 'schoolCount' not found 3, gold column 'SBJCT' not found 3, gold column 'DEBITSUM' not found 3, gold column 'debitSum' not found 3, gold column 'HighYear' not found 3, gold column 'HIGHYEAR' not found 3, gold column 'SOP' not found 3, gold column 'AVGVOLUME' not found 3, gold column 'avgVolume' not found 3, gold column 'D_src' not found 3, gold column 'DataSource' not found 3, gold column 'callCount' not found 3, gold column 'CALLCOUNT' not found 3, gold column 'DISTRACTACCIDENTCOUNT' not found 3, gold column 'Sex' not found 2, gold column 'avgTempC' not found 2, gold column 'AVGTEMPC' not found 2, gold column 'Agency/Title' not found 2, gold column 'A/T' not found 2, gold column 'SPECIESCOUNT' not found 2, gold column 'avgCarLen' not found 2, gold column 'genus' not found 2, gold column 'Plot_ID' not found 2, gold column 'Nest_Count' not found 2, gold column 'AVGCARLEN' not found 2, gold column 'TT' not found 2, gold column 'Pl_ID' not found 2, gold column 'gns' not found 2, gold column 'CNum' not found 2, gold column 'maxMPD' not found 2, gold column 'Year' not found 2, gold column 'Yr' not found 2, gold column 'OT' not found 2, gold column 'Dt' not found 2, gold column 'ERRORCOUNT' not found 2, gold column 'OBS_TYPE' not found 2, gold column 'LocCount' not found 2, gold column 'LOCCOUNT' not found 2, gold column 'spcode' not found 2, gold column 'Dir' not found 2, gold column 'Xc' not found 2, gold column "STRFTIME ('%m', `E_DT`)" not found 2, gold column 'CASECOUNT' not found 2, gold column 'Make' not found 2, gold column 'mk' not found 2, gold column 'CRASHMONTH' not found 2, gold column 'NOBELTCOUNT' not found 2, gold column 'VEHICLECOUNT' not found 2, gold column 'CrCh' not found 2, gold column 'subjectCount' not found 2, gold column 'SUBJECTCOUNT' not found 2, gold column 'SUBJECT' not found 2, gold column 'entCount' not found 2, gold column 'HSCount' not found 2, gold column 'HSCOUNT' not found 2, gold column 'AVGSCORE' not found 2, gold column 'avgScore' not found 2, gold column 'avgEnt' not found 2, gold column 'DISTRICT_NAME' not found 2, gold column 'PRINCLOW' not found 2, gold column 'DST_NM' not found 2, gold column 'princLow' not found 2, gold column 'TC' not found 2, gold column 'TOTAL_COUNT' not found 2, gold column 'Org' not found 2, gold column 'SITE_COUNT' not found 2, gold column 'perc_stations' not found 2, gold column 'Island' not found 2, gold column 'PERC_STATIONS' not found 2, gold column 'KINGFISHER_COUNT' not found 2, gold column 'kingfisher_count' not found 2, gold column 'INVOICECOUNT' not found 2, gold column 'InstNum' not found 2, gold column 'DepNum' not found 2, gold column 'invoiceCount' not found 2, gold column 'DpN' not found 2, gold column 'I_num' not found 2, gold column 'AsDt' not found 2, gold column 'EQ' not found 2, gold column 'Lt_f' not found 2, gold column 'turtleCount' not found 1, gold column 'TURTLEWEIGHT' not found 1, gold column 'TURTLECOUNT' not found 1, gold column 'Sx' not found 1, gold column 'TreeTag' not found 1, gold column 'NEST_COUNT' not found 1, gold column 'Cond_Num' not found 1, gold column 'MAXMPD' not found 1, gold column 'SpeciesCount' not found 1, gold column 'S_C' not found 1, gold column 'Xcoord' not found 1, gold column 'TreeCond' not found 1, gold column "strftime('%m', Event_Date)" not found 1, gold column 'CmNm' not found 1, gold column 'RMBL_RD' not found 1, gold column 'OCCCOUNT' not found 1, gold column 'RUMBROAD' not found 1, gold column 'LIGHTCOND' not found 1, gold column 'AVGNOTIFICATIONTIME' not found 1, gold column 'AVGYEAR' not found 1, gold column 'C_M' not found 1, gold column 'CORE_COHORT' not found 1, gold column 'ELL_COUNT' not found 1, gold column 'ENTCOUNT' not found 1, gold column 'ELLAVG' not found 1, gold column 'AVGENT' not found 1, gold column 'site_count' not found 1, gold column 'TEST_COUNT' not found 1, gold column 'Hb' not found 1, gold column 'Habitat' not found 1, gold column 'St_dt' not found 1, gold column 'Organization' not found 1, gold column 'St' not found 1, gold column 'crd_c' not found 1, gold column 'ct_dt' not found 1, gold column 'CtTm' not found 1, gold column 'E_ml' not found 1, gold column 'QUERYCOUNT' not found 1, gold column 'Nm' not found 1, gold column 'JTCode' not found 1, gold column 'JTC' not found 1, gold column 'HIT' not found 1, gold column 'Rnw' not found 1, gold column 'PVALUE' not found 1, gold column 'EQUIP' not found 1, gold column 'DVBARRIER' not found 1, gold column 'SchoolCount' not found 1, gold column 'Isl' not found 1, gold column 'CntctDate' not found 1, gold column 'AssignDate' not found 1, gold column 'Csg' not found 1, gold column 'U_dt' not found 1
