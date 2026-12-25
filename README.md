# What Belongs in a Semantic Layer? Knowledge Graphs for Enterprise Text-to-SQL Agents

Code for the paper *What Belongs in a Semantic Layer? Knowledge Graphs for Enterprise Text-to-SQL Agents*
(Abir Chakraborty). The paper source is in [`paper/`](paper/); aggregate results are in [`results/`](results/).

A single tool-using SQL agent is run against the same databases with different **semantic layers**. The agent,
tools, prompt and model stay fixed; only what the tools return changes:

| Arm | What the agent's `list/search/describe` tools return |
|---|---|
| `raw` | physical schema: table/column names, types, row counts |
| `prof` | `raw` + data profile (null/distinct counts, categorical values, min/max) + joins inferred from value containment |
| `kg` | `prof` + vendor-published metadata (SAP Business One descriptions on SBOD; MIT Data Warehouse dictionary on BEAVER `dw`) |
| `tkJ` / `tkR` / `tkP` / `tk` | `prof` + a KG mined from BEAVER training questions only: join keys used / domain rules + aliases / retrieved solved examples (BM25) / all three |
| `tkS` | `tk` mined from a *strict* pool that drops training items whose table set equals any test item's |

Each layer is compiled into one SQLite file (nodes, edges and an FTS5 full-text index); the agent queries it through
its tools.

## Layout

```
scripts/   pipeline (prep -> compile layers -> run agent -> score -> report); llm.py = chat-completions client
setup/     MySQL config and loader for BEAVER 2026
paper/     LaTeX source (main.tex, references.bib)
results/   generated reports with every number in the paper
```

`benchmarks/` (downloaded data) and `out/` (layers, runs) are created locally and are git-ignored.

## Requirements

Python 3.11+, then `pip install -r requirements.txt`.
LLM access (any OpenAI-compatible chat-completions endpoint with tool calling):

```
# OpenAI
set OPENAI_API_KEY=...            (optional: OPENAI_BASE_URL)
# or Azure OpenAI (model names = deployment names; Entra ID via `az login` if no key)
set AZURE_OPENAI_ENDPOINT=https://<resource>.openai.azure.com
set AZURE_OPENAI_API_KEY=...
```

The paper used `gpt-4o`, `gpt-4.1` and `gpt-6-sol`.

## 1. SNAILS / SBOD (SAP Business One)

Data: the [SNAILS](https://github.com/KyleLuoma/SNAILS) repository (Apache-2.0) and its SQLite database release.

```
git clone --depth 1 https://github.com/KyleLuoma/SNAILS benchmarks/snails
gdown 16vgE_KCZMdKDKHtXgIQhvWdwO7ufKcjz -O benchmarks/snails_sqlite.tar.gz     # SNAILS SQLite databases
tar -xzf benchmarks/snails_sqlite.tar.gz -C benchmarks/snails_db                 # (create the folder first)
unzip benchmarks/snails/db/queries/snails_sqlite_queries.zip -d benchmarks/snails_q/snails_sqlite_queries
```

(On Windows, files whose names contain `:Zone.Identifier` must be excluded from the SNAILS checkout with a
sparse-checkout rule.) Then:

```
python scripts/snails_prep.py                 # gold questions, Least-level (opaque) DB copies, scope
python scripts/compile_snails.py              # -> out/snails_layers/<DB>_<level>.sqlite
python scripts/agent_snails.py --model gpt-4.1 --dbs SBODemoUS --arms raw,prof,kg --levels native,least
python scripts/rescore_paper.py out/runs/snails-*      # SNAILS paper's automatic scorer
python scripts/zeroshot_snails.py --models gpt-4o,gpt-4.1,gpt-6-sol --runs 3
python scripts/report_sbod.py out/runs/<run_dir> [...] # -> out/sbod_report.md
```

The SNAILS renaming crosswalk is used only to build the opaque (Least) databases, never as layer input.
`snails_paper_scorer.py` is a port of SNAILS' result-set scorer (Apache-2.0, Kyle Luoma).

## 2. BEAVER 2026

Data: gated Hugging Face datasets [`beaverbench/beaver-query`](https://huggingface.co/datasets/beaverbench/beaver-query)
and [`beaverbench/beaver-table`](https://huggingface.co/datasets/beaverbench/beaver-table) (accept the terms, then set `HF_TOKEN`).

```
huggingface-cli download beaverbench/beaver-query --repo-type dataset --local-dir benchmarks/beaver2026/beaver-query
huggingface-cli download beaverbench/beaver-table --repo-type dataset --local-dir benchmarks/beaver2026/beaver-table
unzip benchmarks/beaver2026/beaver-table/beaver_db.zip -d benchmarks/beaver2026/db
git clone --depth 1 https://github.com/peterbaile/beaver-may-2025 benchmarks/beaver   # dw table list for the scraper
```

Start MySQL 8.x with [`setup/mysql.ini`](setup/mysql.ini) (`lower_case_table_names=1`), then:

```
python setup/load_beaver26_mysql.py benchmarks/beaver2026/db/beaver_db   # dw -> dw26, nova, neutron + read-only user
python scripts/prep_beaver26.py               # dev.json, dev_sampled.json (seed 77, 100/split), dev_tables.json
python scripts/scrape_mitdw_meta.py           # public MIT Data Warehouse dictionary -> benchmarks/mitdw_meta/
python scripts/compile_beaver.py --v26        # -> out/beaver26_layers/<db>.sqlite
python scripts/mine_beaver_kg.py              # train-only KG (train = dev minus dev_sampled) -> out/beaver26_trainkg/
python scripts/agent_beaver.py --v26 --model gpt-6-sol --sets dw,nova,neutron,dw_real --arms raw,prof,kg
python scripts/agent_beaver.py --v26 --model gpt-6-sol --sets dw,nova,neutron,dw_real --arms prof,tkJ,tkR,tkP,tk,tkS
python scripts/report_beaver.py out/runs/beaver26-* # -> out/beaver_report.md
```

Connection settings: `BEAVER_MYSQL_HOST` / `BEAVER_MYSQL_PORT` (default 127.0.0.1:3307), admin
`BEAVER_MYSQL_USER` / `BEAVER_MYSQL_PASSWORD`, read-only `BEAVER_MYSQL_RO_USER` / `BEAVER_MYSQL_RO_PASSWORD`.
Scoring uses a port of BEAVER's official `compare_results` (field `official` in each result).

Agent scripts accept `--workers N` (parallel questions), `--limit N` (smoke test) and `--retry RUN_DIR` (re-run only
crashed jobs and merge in place).

## Repeated runs

GPT-6-Sol results in the paper are means over five runs per configuration. `repeat_runs.py` launches N runs of one
configuration, each followed by crash retries; `analyze_repeats.py` computes per-run accuracies, majority-vote McNemar
tests (Holm-corrected), per-question paired permutation tests with bootstrap CIs, and every GPT-6-Sol number quoted in
the paper (`results/repeats_*.json`, `results/paper_numbers_6sol.json`):

```
python scripts/repeat_runs.py --n 5 --tag sbod -- scripts/agent_snails.py --model gpt-6-sol --dbs SBODemoUS
python scripts/repeat_runs.py --n 5 --tag beaver -- scripts/agent_beaver.py --model gpt-6-sol --v26 --sets dw,nova,neutron,dw_real
python scripts/repeat_runs.py --n 5 --tag usage -- scripts/agent_beaver.py --model gpt-6-sol --v26 --sets dw,nova,neutron,dw_real --arms tk,tkS
python scripts/rescore_paper.py out/runs/snails-*
python scripts/analyze_repeats.py [runs.json]   # run-dir lists default to the paper's runs
```

## Citation

```bibtex
@misc{chakraborty2026semanticlayer,
  title  = {What Belongs in a Semantic Layer? Knowledge Graphs for Enterprise Text-to-SQL Agents},
  author = {Chakraborty, Abir},
  year   = {2026}
}
```

## License

MIT (see [LICENSE](LICENSE)). Benchmarks are subject to their own licenses and terms and are not redistributed here.
