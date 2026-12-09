# Azure & Databricks Engineering Lab · resultados da prova

Execução `cloud360-de-lab-ec029137d55d` · status **PASS** · escala `full` · commit `93a15bb` (árvore com alterações) · 2026-12-09T15:25:02+00:00

Gerado por `py -3.10 -B -m cloud360.de_proof`. Cada etapa declara o nível de execução: Spark/Delta reais em contêiner local; ADF e Workflows por executores locais equivalentes; Unity Catalog por cliente mock; NoSQL por equivalente OSS. **Nenhuma etapa usou Azure, Databricks ou AWS reais; gasto R$ 0.**

| Etapa | Nível | Status | s | Checks |
|---|---|---|---|---|
| sources_rest_cdc_build | A_LOCAL_PROCESS | PASS | 95.2 | 0/0 |
| adf_pipeline_S1_S4_medallion | SEMANTIC_EQUIVALENT + A_LOCAL_SPARK_DELTA | PASS | 826.1 | 9/9 |
| gold_vs_oracle | A_LOCAL_PROCESS | PASS | 0.3 | 0/0 |
| databricks_bundle_offline_validate | OFFLINE_SCHEMA_VALIDATION | PASS | 1.7 | 0/0 |
| databricks_workflow_local_A_B | SEMANTIC_EQUIVALENT + A_LOCAL_SPARK_DELTA | PASS | 344.2 | 4/4 |
| unity_catalog_governance | MOCK_CLIENT + A_LOCAL_SPARK_DELTA | PASS | 83.2 | 8/8 |
| credit_bridge_gold_to_lab | A_LOCAL_PROCESS | PASS | 624.9 | 11/11 |
| spark_filter_sql_explain | A_LOCAL_SPARK_DELTA | PASS | 42.5 | 4/4 |
| spark_pandas_pandas_on_spark_rdd | A_LOCAL_SPARK_DELTA | PASS | 72.1 | 0/0 |
| spark_formats_benchmark | A_LOCAL_SPARK_DELTA | PASS | 114.0 | 0/0 |
| delta_time_travel_restore_vacuum | A_LOCAL_SPARK_DELTA | PASS | 120.2 | 0/0 |
| structured_streaming_watermark_merge | A_LOCAL_SPARK_DELTA | PASS | 72.2 | 5/5 |
| spark_performance_broadcast_skew_aqe | A_LOCAL_SPARK_DELTA | PASS | 223.7 | 0/0 |
| spark_spill_1g_driver | A_LOCAL_SPARK_DELTA | PASS | 66.4 | 0/0 |
| nosql_access_patterns_two_layouts | OSS_EQUIVALENT | PASS | 96.6 | 4/4 |
| git_disaster_recovery | A_LOCAL_PROCESS | PASS | 47.7 | 30/30 |

Números completos por etapa: [DE_RESULTS.json](DE_RESULTS.json). Leitura guiada: [ESTUDO_DE_AZURE_DATABRICKS.md](ESTUDO_DE_AZURE_DATABRICKS.md).
