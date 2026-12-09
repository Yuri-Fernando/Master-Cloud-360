"""Build (and optionally execute) the ten study notebooks of the Azure & Databricks Engineering Lab.

  py -3.10 -B -m cloud360.data_engineering.notebooks              # write notebooks/de_lab/*.ipynb
  py -3.10 -B -m cloud360.data_engineering.notebooks --execute    # also execute them on the host (nbclient)

Every cell says what kind of output it shows:
  MEDIDO EM CONTÊINER   numbers produced by `cloud360.de_proof` (Spark 3.5.3 + Delta 3.2.1, --network none),
                        read from docs/labs/de_lab/DE_DETAILS.json (sanitised, public)
  RUN REAL LOCAL        code executed now, on the host (REST mock on loopback, ADF runner, git sandbox, grants)
  CÓDIGO                the real job source, read from the file the container runs
Spark itself is not started on the host: the container is the Spark runtime of this lab (no Java on the host).
Nothing here touches Azure, Databricks or any account.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "notebooks" / "de_lab"
GUIDE = "../../docs/labs/de_lab/ESTUDO_DE_AZURE_DATABRICKS.md"

SETUP = """import sys, json, pathlib, warnings
warnings.filterwarnings("ignore")
ROOT = pathlib.Path.cwd()
while not (ROOT / "cloud360").is_dir():
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))
import pandas as pd
import matplotlib.pyplot as plt
pd.set_option("display.width", 140); pd.set_option("display.max_columns", 14)
DETAILS = json.loads((ROOT / "docs/labs/de_lab/DE_DETAILS.json").read_text(encoding="utf-8"))
STAGE = lambda name: DETAILS["stages"][name]["result"]
print("Prova", DETAILS["run_id"], "· escala", DETAILS["scale"], "· commit", (DETAILS["source_commit"] or "")[:7])
def source(job, start, stop=None):
    lines = (ROOT / "cloud360/data_engineering" / job).read_text(encoding="utf-8").splitlines()
    i = next(n for n, l in enumerate(lines) if start in l)
    j = next((n for n, l in enumerate(lines[i + 1:], i + 1) if stop and stop in l), min(len(lines), i + 40))
    print("\\n".join(lines[i:j]))"""


def header(number: str, title: str, kinds: str, goals: list[str], section: str) -> str:
    bullets = "\n".join(f"- {g}" for g in goals)
    return (f"# {number} · {title}\n\n**Saídas:** {kinds}\n\n**Objetivos**\n{bullets}\n\n"
            f"Leitura complementar: guia de estudo local, {section} (fora do repositório público). Gerado por `cloud360/data_engineering/notebooks.py`.")


def perf_table(names: str) -> str:
    return (f'runs = STAGE("spark_performance_broadcast_skew_aqe")["runs"]\n'
            f'rows = []\nfor size, exp in runs.items():\n'
            f'    for name in {names}:\n'
            f'        x = exp[name]; m = x["metrics"]\n'
            f'        rows.append({{"linhas": int(size), "experimento": name, "cold_s": x["cold_s"], "warm_mediana_s": x["warm_median_s"],\n'
            f'                     "tasks": m.get("tasks"), "shuffle_read_MB": round(m.get("shuffle_read_bytes", 0) / 2**20, 3),\n'
            f'                     "task_p95_ms": m.get("task_ms_p95_max_stage"), "task_max_ms": m.get("task_ms_max"),\n'
            f'                     "spill_disk_MB": round(m.get("spill_disk_bytes", 0) / 2**20, 1)}})\n'
            f'pd.DataFrame(rows)')


NOTEBOOKS = {
    "01_pandas_pandas_on_spark_dataframe_rdd": [
        ("md", header("01", "pandas, pandas API on Spark, DataFrame e RDD", "CÓDIGO · MEDIDO EM CONTÊINER · RUN REAL LOCAL",
                      ["separar `import pandas as pd` (driver, memória de uma máquina) de `import pyspark.pandas as ps` (API pandas, execução distribuída)",
                       "ler driver/executors, lazy evaluation, ação × transformação, job/stage/task, narrow × wide, shuffle, Catalyst, Arrow",
                       "comparar as quatro APIs na MESMA agregação e no MESMO resultado",
                       "saber quando RDD ainda faz sentido (quase nunca para dado tabular)"], "§1 e ficha F2/F11")),
        ("md", "**Modelo mental.** O *driver* monta o plano; os *executors* executam *tasks* sobre *partições*. Transformações "
               "(`select`, `filter`, `groupBy`) são preguiçosas: só uma *ação* (`count`, `write`, `collect`) dispara um *job*, "
               "que o Catalyst otimiza e divide em *stages* nas fronteiras de *shuffle* (dependência *wide*: `groupBy`, `join`). "
               "pandas-on-Spark mantém a sintaxe do pandas, mas cada operação vira plano Spark; operações que precisam de índice "
               "global ou alinhamento entre frames custam shuffle. RDD não passa pelo Catalyst do mesmo jeito: você escreve o "
               "plano à mão, e ele não existe em Spark Connect/serverless."),
        ("code", SETUP),
        ("code", "# CÓDIGO: a mesma agregação nas quatro APIs (arquivo executado no contêiner)\n"
                 "source('jobs/pandas_apis.py', 'def via_pandas', 'def pandas_on_spark_agg_list_supported')"),
        ("code", "# MEDIDO EM CONTÊINER: tempo frio/quente e concordância dos resultados\n"
                 "r = STAGE('spark_pandas_pandas_on_spark_rdd')\n"
                 "print('linhas:', r['rows'], '· resultados iguais:', r['agreement'])\n"
                 "pd.DataFrame({k: {'cold_s': v['cold_s'], 'warm_mediana_s': v['warm_median_s'], 'avisos': len(v.get('warnings', []))}\n"
                 "              for k, v in r['apis'].items()}).T"),
        ("code", "print('Limitação registrada:', r['limitations'])\nfor n in r['notes']:\n    print('-', n)"),
        ("code", "# RUN REAL LOCAL: o perigo de trazer tudo para o driver é memória, não sintaxe\n"
                 "import numpy as np\nrows = 1_000_000\n"
                 "frame = pd.DataFrame({'customer_id': np.random.default_rng(1).integers(0, 100_000, rows),\n"
                 "                      'amount': np.random.default_rng(2).gamma(2, 300, rows).round(2)})\n"
                 "print(f'1 milhão de linhas, 2 colunas, em pandas: {frame.memory_usage(deep=True).sum() / 2**20:.1f} MB no driver')\n"
                 "print('Regra: agregar/limitar no Spark antes de toPandas()/collect(); nunca coletar milhões para olhar.')"),
        ("md", "**Leitura dos números.** Em 1 milhão de linhas e 4 núcleos locais, o pandas pode ganhar do Spark (tudo cabe "
               "na memória e não há agendamento de tasks); a vantagem do Spark aparece quando os dados não cabem numa máquina. "
               "Não extrapole tempo local para cluster. RDD foi o mais lento: sem Catalyst, sem codegen, serialização Python."),
    ],
    "02_filtro_transacoes_30_dias": [
        ("md", header("02", "Transações acima de R$ 1.000 nos últimos 30 dias", "CÓDIGO · MEDIDO EM CONTÊINER · RUN REAL LOCAL",
                      ["fixar `data_ref` e a janela inclusiva [data_ref−29, data_ref] (30 datas de calendário)",
                       "usar `DecimalType` para dinheiro e testar as bordas (exatamente 1000, data mínima, futuro, nulos)",
                       "conferir DataFrame API = SQL = pandas por checksum; ler `EXPLAIN FORMATTED`"], "ficha F5")),
        ("code", SETUP),
        ("code", "r = STAGE('spark_filter_sql_explain')\nprint('Regra:', r['rule'])\nprint('data_ref (BRT):', r['as_of_brt'], '· linhas:', r['rows'])"),
        ("code", "source('jobs/filter_sql.py', 'api = src.where', 'plan_facts')"),
        ("code", "# MEDIDO EM CONTÊINER: as três implementações dão o mesmo resultado\n"
                 "pd.DataFrame({k: r[k] for k in ('dataframe_api', 'spark_sql', 'pandas')}).T"),
        ("code", "pd.DataFrame(r['edge_cases'])"),
        ("code", "print('Pruning de partição:', r['partitions_read_vs_total'], '· fatos do plano:', r['plan_facts'])\n"
                 "print(r['explain_formatted'][:1500])"),
        ("code", "print('decimal × double:', r['decimal_vs_double'])\nprint('checks:', r['checks'])"),
        ("code", "# RUN REAL LOCAL: a mesma regra em pandas, com Decimal, sobre as bordas\n"
                 "from decimal import Decimal\nimport datetime as dt\n"
                 "ref = dt.date(2025, 6, 30); start = ref - dt.timedelta(days=29)\n"
                 "edge = pd.DataFrame({'amount': [Decimal('1000.00'), Decimal('1000.01'), Decimal('5000'), None, Decimal('2000')],\n"
                 "                     'date': [ref, start, start - dt.timedelta(days=1), ref, ref + dt.timedelta(days=1)]})\n"
                 "edge['keep'] = [a is not None and a > Decimal('1000') and start <= d <= ref for a, d in zip(edge.amount, edge.date)]\n"
                 "edge"),
        ("md", "Variante por cliente: `groupBy(customer_id).agg(sum(amount)) > 1000` depois do mesmo filtro de janela — "
               "a pergunta muda (soma, não transação) e o resultado também. Partition pruning só acontece quando o filtro "
               "atinge a coluna de partição com expressão que o Spark consegue avaliar; não prometa pushdown para todo filtro."),
    ],
    "03_rest_medalhao_cdc": [
        ("md", header("03", "Ingestão REST, medalhão Bronze/Silver/Gold e CDC", "RUN REAL LOCAL · CÓDIGO · MEDIDO EM CONTÊINER",
                      ["paginação, 429 com Retry-After, 500 com backoff+jitter, página idempotente, checkpoint depois do commit",
                       "Bronze (payload original + metadados), Silver (tipado, dedup, quarentena, MERGE), Gold (features point-in-time)",
                       "CDC com sequência: MERGE condicional × carga ingênua por chegada; reconciliação com o oráculo"], "fichas F6/F10/F12")),
        ("code", SETUP),
        ("code", "# RUN REAL LOCAL: fontes sintéticas + API mock com falhas injetadas, ingestão real em diretório temporário\n"
                 "import tempfile\nfrom cloud360.data_engineering import sources, rest_ingest as ri\n"
                 "tmp = pathlib.Path(tempfile.mkdtemp())\n"
                 "manifest = sources.build(tmp, months=1, rows_per_month=1500, page_size=200)\n"
                 "pages = json.loads((tmp / 'sources/rest_pages.json').read_text())\n"
                 "with ri.MockApi(pages) as api:\n    first = ri.ingest(api.url, tmp / 'landing')\n"
                 "with ri.MockApi(pages) as api:\n    again = ri.ingest(api.url, tmp / 'landing')\n"
                 "pd.DataFrame([first, again], index=['primeira', 'reexecução']).T"),
        ("code", "source('jobs/medallion.py', 'SILVER: payments via CDC MERGE', 'GOLD: point-in-time')"),
        ("code", "# MEDIDO EM CONTÊINER: Gold × oráculo (features recompostas a partir das fontes)\n"
                 "g = STAGE('gold_vs_oracle')\n"
                 "print({k: g[k] for k in ('oracle_rows', 'quarantined_by_design', 'gold_rows', 'missing_in_gold', 'unexpected_in_gold', 'label_mismatches')})\n"
                 "pd.DataFrame(g['features']).T"),
        ("code", "src = STAGE('sources_rest_cdc_build')\nprint('defeitos injetados na REST:', src['rest'])\nprint('CDC:', src['payments_cdc'])"),
        ("md", "Camadas são definidas por **qualidade e finalidade**, não por extensão de arquivo. Em Azure o destino seria "
               "ADLS Gen2 (`abfss://`), aqui um volume local: a semântica de Delta (log, MERGE, versões) é a mesma, a rede e "
               "a identidade não. `autoMerge` foi ligado só no MERGE que recebe a coluna nova compatível."),
    ],
    "04_spark_performance": [
        ("md", header("04", "Performance Spark: join, skew, AQE, cache, pruning", "MEDIDO EM CONTÊINER",
                      ["broadcast × sort-merge join e o shuffle que cada um gera",
                       "skew: AQE desligado × ligado × salting; ler p95/máx de task",
                       "coalesce de partições pelo AQE, cache frio/quente, partition pruning"], "ficha F4")),
        ("code", SETUP),
        ("code", perf_table("['join_broadcast', 'join_sort_merge', 'skew_aqe_off', 'skew_aqe_on', 'skew_salted']")),
        ("code", perf_table("['shuffle_200_no_aqe', 'shuffle_200_aqe_coalesce', 'cache_cold', 'cache_warm', 'partitioned_read_pruned', 'full_scan_no_pruning']")),
        ("code", "for size, exp in STAGE('spark_performance_broadcast_skew_aqe')['runs'].items():\n"
                 "    print(size, 'perfil de skew:', exp['skew_profile'])"),
        ("md", "**Como ler.** Broadcast elimina o shuffle do lado grande quando a dimensão cabe na memória dos executors. "
               "Skew aparece no **máximo** de task, não na média. O AQE junta partições pequenas depois do shuffle e divide "
               "partições enviesadas no join (só quando o plano mostra `skew=true`). Cache só compensa se o resultado é reusado: "
               "a primeira materialização custa mais. Ganho pequeno ou negativo também é resultado — está na tabela."),
    ],
    "05_spill_memoria_particoes": [
        ("md", header("05", "Spill, memória e número de partições", "MEDIDO EM CONTÊINER",
                      ["provocar spill com driver de 1 GB e uma partição", "comparar com 32 partições (sem spill)",
                       "repartition (shuffle completo) × coalesce (reduz sem shuffle completo)"], "ficha F4")),
        ("code", SETUP),
        ("code", "sp = STAGE('spark_spill_1g_driver')\nrows = []\nfor size, exp in sp['runs'].items():\n"
                 "    for name, x in exp.items():\n        m = x['metrics']\n"
                 "        rows.append({'linhas': int(size), 'experimento': name, 'warm_mediana_s': x['warm_median_s'], 'tasks': m.get('tasks'),\n"
                 "                     'spill_mem_MB': round(m.get('spill_memory_bytes', 0) / 2**20, 1), 'spill_disco_MB': round(m.get('spill_disk_bytes', 0) / 2**20, 1),\n"
                 "                     'task_p95_ms': m.get('task_ms_p95_max_stage')})\n"
                 "pd.DataFrame(rows)"),
        ("md", "Spill é o executor gravando em disco o que não coube na memória de execução: aparece como `spill (disk)` "
               "na Spark UI e alonga a task. Mais partições = menos dados por task = menos spill, até o custo de agendar "
               "milhares de tasks pequenas. Ajuste `spark.sql.shuffle.partitions` com medida, ou deixe o AQE coalescer."),
    ],
    "06_formatos_e_delta": [
        ("md", header("06", "CSV, JSON, Parquet, ORC, Avro e Delta", "MEDIDO EM CONTÊINER",
                      ["mesmo dado, mesmos tipos: bytes, escrita, scan completo, projeção, filtro",
                       "schema preservado ou perdido (CSV/JSON)", "Delta = Parquet + `_delta_log` (ACID, versões), e o custo físico de um overwrite"], "ficha F14")),
        ("code", SETUP),
        ("code", "f = STAGE('spark_formats_benchmark')\nt = pd.DataFrame(f['formats']).T[['bytes', 'size_vs_csv', 'write_s', 'full_scan_s', 'projection_2cols_s', 'filter_s', 'schema_preserved']]\nt"),
        ("code", "ax = t['size_vs_csv'].astype(float).plot.barh(title='tamanho relativo ao CSV (menor = melhor)'); ax.set_xlabel('× CSV'); plt.tight_layout()"),
        ("code", "print('Delta depois de 1 overwrite:', f['formats']['delta'].get('after_one_overwrite'))\n"
                 "print('Escrita de 64 arquivos, volume Docker × bind mount do Windows (s):', f['io_locality_64_files_write_s'])"),
        ("md", "Formato menor não é sempre mais rápido: compressão custa CPU na escrita, e Delta adiciona commit. O overwrite "
               "dobra os bytes físicos até o VACUUM — por isso a retenção importa para custo e para time travel. A diferença "
               "volume × bind mount é localidade de I/O desta máquina, não propriedade do formato."),
    ],
    "07_delta_recuperacao": [
        ("md", header("07", "Managed × External, DROP × DELETE, Time Travel, RESTORE e VACUUM", "CÓDIGO · MEDIDO EM CONTÊINER",
                      ["DROP de tabela External preserva dados e `_delta_log`: recriar com LOCATION",
                       "DELETE errado em Managed: DESCRIBE HISTORY, VERSION AS OF, MERGE cirúrgico × RESTORE (RTO/RPO)",
                       "por que VACUUM encerra o time travel e por que `count()` depois dele não prova nada"], "ficha F13")),
        ("code", SETUP),
        ("code", "source('jobs/delta_recovery.py', '# C. bad DELETE', '# D. ')"),
        ("code", "d = STAGE('delta_time_travel_restore_vacuum')\nprint('catálogo:', d['catalog'], '· linhas:', d['rows'])\n"
                 "for name, inc in d['incidents'].items():\n    print('\\n==', name)\n"
                 "    for k, v in inc.items():\n        if k != 'history_tail':\n            print(f'  {k}: {v}')"),
        ("md", "No Unity Catalog real existe `UNDROP TABLE` para Managed dentro da janela de retenção e com permissão; aqui "
               "o catálogo é o da sessão Spark e isso **não** foi testado. RESTORE é reversível (vira nova versão) e pode "
               "reaparecer para consumidores de streaming como novas mudanças: reconciliar offsets e deduplicar."),
    ],
    "08_unity_catalog_governanca": [
        ("md", header("08", "Unity Catalog: metastore → catalog → schema → table, grants, lineage, máscara", "RUN REAL LOCAL · MEDIDO EM CONTÊINER",
                      ["nomes de três níveis, owner, steward, classificação", "grants de menor privilégio como código (e o teste negativo)",
                       "lineage até a fonte REST e propagação de alerta; mascaramento de identificador"], "ficha F9")),
        ("code", SETUP),
        ("code", "# RUN REAL LOCAL: grants como código checados contra a classificação\n"
                 "import yaml\nfrom cloud360.data_engineering import uc_governance as ug\n"
                 "base = ROOT / 'cloud360/data_engineering/governance'\n"
                 "spec = yaml.safe_load((base / 'uc_grants.yaml').read_text(encoding='utf-8'))\n"
                 "meta = yaml.safe_load((base / 'catalog_metadata.yaml').read_text(encoding='utf-8'))\n"
                 "print(json.dumps(spec, indent=1, ensure_ascii=False)[:900])"),
        ("code", "u = STAGE('unity_catalog_governance')\nprint(u['label'])\nprint('checks:', json.dumps(u['checks'], indent=1))"),
        ("code", "print('lacunas de metadado:', u['metadata_issues'])\nprint('lineage upstream do gold:', u['lineage']['upstream_of_gold'])\n"
                 "print('alerta propagado:', u['lineage']['alert_propagation_from_bronze_payments'])\nprint('máscara:', u['masking'])"),
        ("md", "Provider do Argus + **cliente mock** sobre metadados reais locais: prova o mapeamento e as regras, **não** "
               "o enforcement do Unity Catalog. Enforcement real exige workspace (Free Edition ou Azure Databricks), com autorização."),
    ],
    "09_workflow_adf_databricks": [
        ("md", header("09", "Orquestração: ADF e Databricks Workflows", "RUN REAL LOCAL · MEDIDO EM CONTÊINER",
                      ["linked service, dataset, IR, pipeline, trigger, activities; dependências Succeeded/Failed/Skipped",
                       "02:00 America/Sao_Paulo = 05:00 UTC; retry limitado, backoff com jitter, Retry-After, falha permanente não repete",
                       "watermark só avança depois do commit; reexecução idempotente; bundle validado offline"], "fichas F7/F8")),
        ("code", SETUP),
        ("code", "# RUN REAL LOCAL: o runner interpreta o MESMO JSON do pipeline, com handlers de teste\n"
                 "from cloud360.data_engineering import adf_runner, orchestration\n"
                 "pipelines, triggers = orchestration.load_adf()\n"
                 "print([a['name'] for a in pipelines['pl_credit_lakehouse']['properties']['activities']])\n"
                 "fires = adf_runner.schedule_fire_times(triggers['tr_daily_0200_brt'], adf_runner.datetime(2025, 6, 29, 12, 0, tzinfo=adf_runner.timezone.utc), 3)\n"
                 "pd.DataFrame(fires)"),
        ("code", "# MEDIDO EM CONTÊINER: cenários S1-S4 (medalhão real em Spark/Delta)\n"
                 "a = STAGE('adf_pipeline_S1_S4_medallion')\n"
                 "pd.DataFrame({n: {'status': s['status'], 'watermark_depois': s['watermark_after'], 'alertas': len(s['alerts']),\n"
                 "                  'execucoes_conteiner': s['container_runs']} for n, s in a['scenarios'].items()}).T"),
        ("code", "w = STAGE('databricks_workflow_local_A_B')\nprint('A:', w['A']['tasks'], w['A']['run_status'])\nprint('B:', w['B']['tasks'], w['B']['run_status'], 'notificação:', w['B']['notifications'])\n"
                 "b = STAGE('databricks_bundle_offline_validate')\nprint('bundle:', b['schema_validation'], '·', b['bundle_validate_with_workspace'])"),
        ("code", "from cloud360.data_engineering import rest_ingest as ri\nimport random\nrng = random.Random(0)\n"
                 "print('backoff (s) por tentativa, full jitter:', [round(ri.backoff_delay(k, rng), 3) for k in range(5)])\n"
                 "print('com Retry-After=1.5:', round(ri.backoff_delay(0, rng, retry_after=1.5), 3))"),
        ("md", "Runner local ≠ ADF real: ele executa o subconjunto declarado das atividades e expressões, sem Integration "
               "Runtime, sem Managed Identity, sem monitoramento do serviço. Copy Activity serve para mover; transformação "
               "com regra de negócio vai para Notebook/Job; Mapping Data Flow só quando a equipe quer transformação visual."),
    ],
    "10_git_disaster_recovery": [
        ("md", header("10", "Git DR: force push, reflog, lease, revert, bundle e proteção de branch", "RUN REAL LOCAL",
                      ["recuperar o commit apagado por force push a partir do reflog do origin",
                       "ver `--force-with-lease` recusar quando o remoto mudou", "revert × reset, cherry-pick -x, rebase com conflito, tag, worktree, bundle",
                       "proteção de branch como código (hook pre-receive gerado da política)"], "ficha F3")),
        ("code", SETUP),
        ("code", "# RUN REAL LOCAL: tudo num diretório temporário; as guardas recusam caminho fora dele e remoto de rede\n"
                 "import tempfile\nfrom cloud360.data_engineering import git_dr\n"
                 "res = git_dr.run(pathlib.Path(tempfile.mkdtemp()) / 'lab')\n"
                 "print(res['git_version'], '·', res['commands_run'], 'comandos · ok:', res['ok'])\n"
                 "pd.DataFrame([{'incidente': k, **{kk: vv for kk, vv in v.items() if isinstance(vv, (bool, str))}} for k, v in res['incidents'].items()]).set_index('incidente')"),
        ("code", "print(git_dr.pre_receive_hook(git_dr.POLICY))"),
        ("code", "print(json.dumps(git_dr.github_payload(git_dr.POLICY), indent=1))  # gerado, nunca enviado"),
        ("md", "Ordem em incidente real: **congelar** pushes e automações; achar o SHA bom (reflog do servidor, CI, outros "
               "clones); criar `rescue/*` antes de mexer; preferir revert/merge a reescrever; se reescrever, só com "
               "`--force-with-lease=<ref>:<sha-ruim-confirmado>` e acordo do time. Reflog é local e expira — não é backup."),
    ],
}


def build(only: str | None = None) -> list[Path]:
    import nbformat

    OUT.mkdir(parents=True, exist_ok=True)
    written = []
    for name, cells in NOTEBOOKS.items():
        if only and not name.startswith(only):
            continue
        nb = nbformat.v4.new_notebook()
        nb.metadata = {"kernelspec": {"name": "python3", "display_name": "Python 3 (3.10)", "language": "python"},
                       "language_info": {"name": "python"}}
        nb.cells = [nbformat.v4.new_markdown_cell(src) if kind == "md" else nbformat.v4.new_code_cell(src) for kind, src in cells]
        path = OUT / f"{name}.ipynb"
        nbformat.write(nb, path)
        written.append(path)
    return written


def execute(paths: list[Path]) -> dict:
    import nbformat
    from nbclient import NotebookClient

    from cloud360.credit_risk.notebooks import output_text
    from cloud360.credit_risk_proof import privacy_findings

    results = {}
    for path in paths:
        nb = nbformat.read(path, as_version=4)
        client = NotebookClient(nb, timeout=900, kernel_name="python3", resources={"metadata": {"path": str(OUT)}})
        try:
            client.execute()
            status = "PASS"
        except Exception as error:
            status = f"FAIL: {type(error).__name__}"
        leaks = privacy_findings(output_text(nb))
        if leaks:
            status = f"FAIL: privacy {leaks}"
            for cell in nb.cells:
                if cell.cell_type == "code":
                    cell.outputs = []
        for cell in nb.cells:
            cell.get("metadata", {}).pop("execution", None)
        nbformat.write(nb, path)
        results[path.name] = status
        print(f"[{status}] {path.name}", flush=True)
    return results


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--only")
    args = parser.parse_args(argv)
    paths = build(args.only)
    print(f"{len(paths)} notebook(s) em notebooks/de_lab/")
    if not args.execute:
        return 0
    from datetime import datetime, timezone
    from hashlib import sha256
    import json
    import subprocess
    from uuid import uuid4

    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    results = execute(paths)
    git = lambda *a: subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True).stdout.strip()
    record = {"run_id": f"cloud360-de-notebooks-{uuid4().hex[:12]}", "started_utc": started,
              "finished_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "status": "PASS" if all(v == "PASS" for v in results.values()) else "FAIL",
              "source_commit": git("rev-parse", "HEAD"), "worktree_dirty": bool(git("status", "--porcelain")),
              "scope": "build + host execution of the ten DE study notebooks (nbclient, python3 kernel)",
              "results": results, "sha256": {p.name: sha256(p.read_bytes()).hexdigest() for p in paths}, "real_cloud_spend_brl": 0}
    evidence = ROOT / "_private/cloud360/evidence/de_lab_notebooks"
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / f"{record['run_id']}.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    print(json.dumps({"run_id": record["run_id"], "status": record["status"]}))
    return 0 if record["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
