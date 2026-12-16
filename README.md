# DeepEye-SQL, instrumented for energy measurement

This fork of [DeepEye-SQL](https://arxiv.org/abs/2510.17586) adds energy, time and resource measurement to every phase of its pipeline. It was built for **"Paying Once or Paying per Query: The Energy Cost of Text-to-SQL"**, Ece Goksu's COMP 400 Honours project at McGill University's DISCS Lab, supervised by Dr. Oana Balmau and Shubham Vashisth (December 2026).

The project compares DeepEye-SQL, an agentic pipeline that pays for its accuracy on every query, with [OmniSQL](https://github.com/RUCKBReasoning/OmniSQL), a fine-tuned model that pays once up front. The OmniSQL side lives in a separate repository.

The original DeepEye-SQL README follows unchanged below the line.

## What this fork adds

| File | Purpose |
| --- | --- |
| `run_ece.sh` | Runs the full pipeline for any config: `bash run_ece.sh <config.toml>`. Reads the dataset type and split from the config, labels each phase, and runs the resource monitor alongside. |
| `run.sh` | The upstream script, with the same phase labels and resource monitor added. |
| `app/services/resource_profile.py` | Samples all 8 GPUs by default (was 4). Override with `RESOURCE_PROFILE_GPU_INDICES`. |
| `script/monitor_resource_profile.py` | Background sampler for the whole pipeline, every 5 s, tagged with the current phase. |
| `script/plot_resource_profile.py`, `script/plot_resource_profile_end_to_end.py` | Per-phase and end-to-end resource timelines. |
| `script/rebuild_end_to_end.py` | Rebuilds `end_to_end_samples.csv` from the per-phase samples. |
| `script/report_carbon_emissions.py` | Summarises CodeCarbon output per phase. |
| `script/make_breakdown.py` | Writes `breakdown.csv`: time and energy per phase. |
| `script/export_predictions.py` | Writes `predictions.csv`: question, gold SQL, predicted SQL, time per phase and tokens. |

Energy is measured with [CodeCarbon](https://github.com/mlco2/codecarbon): CPU through RAPL, GPU through NVML, memory estimated. CodeCarbon reads the whole node, so every run ran alone.

## Results

All runs used Qwen3-Coder-30B-A3B-Instruct served by vLLM with tensor parallelism 8, on one node of 8× NVIDIA V100-SXM2 32 GB.

| Run | Questions | Execution accuracy | Energy (kWh) | Wall time |
| --- | --- | --- | --- | --- |
| `spider_100` | 100 | 93.0% | 7.23 | 7.4 h |
| `bird_100` | 100 | 68.0% | 20.44 | 20.4 h |
| `spider_500` | 500 | 92.0% | 26.334 | 25.8 h |
| `bird_250` | 250 | 67.6% | 43.995 | 43.5 h |

Each run's folder in `energy_results/deepeye/<run>/` holds:

- `config.toml`: the exact config used
- `logs/run.log`: the full log; the accuracy line is near the end
- `codecarbon/<phase>/emissions.csv`: energy per phase
- `breakdown.csv`: time and energy per phase
- `resource_profile/`: per-phase summaries, `end_to_end_samples.csv` and the timeline plots
- `predictions.csv`: one row per question

## Reproducing a run

1. Set up DeepEye-SQL and serve the model with vLLM as described in the original README below.
2. Copy a config from `config/template/` into `config/local/` and set your paths. For a local vLLM server, `api_key = "EMPTY"`.
3. Run and export:

```bash
bash run_ece.sh config/local/<model>/<config>.toml
python script/make_breakdown.py workspace/<run>
python script/export_predictions.py workspace/<run> energy_results/deepeye/<run>
```

Run outputs go to `workspace/<run>/`, which is gitignored because its vector indexes are hundreds of MB.

---

<div align="center">

<h1>DeepEye-SQL</h1>
<p><strong>SIGMOD 2026 · Software-Engineering-Inspired Text-to-SQL</strong></p>

<p>
  <a href="https://deepeyesql-hahwwmgj.manus.space"><img src="https://img.shields.io/badge/Homepage-Visit-0ea5e9" alt="Homepage"></a>
  <a href="https://doi.org/10.1145/3802035"><img src="https://img.shields.io/badge/Paper-DOI%2010.1145%2F3802035-b31b1b" alt="Paper"></a>
  <img src="https://img.shields.io/badge/Task-Text--to--SQL-0f766e" alt="Task">
  <img src="https://img.shields.io/badge/Benchmarks-BIRD%20%7C%20Spider%20%7C%20Spider2-7c3aed" alt="Benchmarks">
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-1f6feb" alt="License"></a>
</p>

<p>
  <a href="https://deepeyesql-hahwwmgj.manus.space">Homepage</a> ·
  <a href="https://doi.org/10.1145/3802035">Paper</a> ·
  <a href="#results">Results</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#runbooks">Runbooks</a> ·
  <a href="#citation">Citation</a>
</p>

</div>

---

## Overview

DeepEye-SQL treats Text-to-SQL as a software engineering process rather than a single-shot generation task.
It decomposes the problem into grounding, schema linking, implementation, debugging, and final selection, then coordinates those stages with structured snapshots and execution-aware checks.

The repository contains the research pipeline used for our SIGMOD 2026 paper, with support for BIRD, Spider, and Spider2. From-scratch reproduction instructions live in the dataset-specific runbooks under [docs/](docs/README.md).

## Highlights

| Capability | What it provides |
| --- | --- |
| Software-engineering pipeline | A staged workflow for grounding, linking, generation, revision, and selection. |
| Dynamic few-shot retrieval | Automatic training-set indexing with LLM-based question/SQL masking and preliminary-SQL-guided retrieval. |
| Checker-based SQL revision | Syntax, execution, and result-level repair before final selection. |
| Execution-aware selection | Candidate SQLs are compared with database feedback instead of relying only on model preference. |
| Structured snapshots | Long-running experiments are resumable, inspectable, and exportable. |

## News

| Date | Update |
| --- | --- |
| 2026-07-02 | Added dynamic few-shot retrieval, model-organized config templates, unified dataset wrappers, and public runbooks for BIRD, Spider, and Spider2. |

## Results

| Benchmark | Metric | Score | Model | Public Output |
| --- | --- | ---: | --- | --- |
| BIRD-Dev | EX | **74.5** | Qwen3.6-27B | [prediction JSON](results/bird-dev/qwen3.6-27b.json) |
| BIRD-Test | EX | **75.1** | Qwen3-Coder-30B-A3B | not released |
| Spider2-Lite | official score | **38.2** | DeepSeek-R1 | [outputs](results/spider2-lite/deepseek-r1) |
| Spider2-Snow | official score | **50.5** | DeepSeek-R1 | [outputs](results/spider2-snow/deepseek-r1) |

## Architecture

<p align="center">
  <img src="assets/DeepEye-SQL.png" alt="DeepEye-SQL architecture" width="100%">
</p>

## Runbooks

The root README is intentionally kept as a project overview. Use the runbooks for setup, config edits, dataset preparation, execution commands, inspection, export, and evaluation.

| Dataset | Runbook | Template families |
| --- | --- | --- |
| BIRD | [docs/bird.md](docs/bird.md) | `config/template/*/config-bird-dev.toml`, `config-bird-test.toml` |
| Spider | [docs/spider.md](docs/spider.md) | `config/template/*/config-spider-test.toml` |
| Spider2 | [docs/spider2.md](docs/spider2.md) | `config/template/*/config-spider2-lite.toml`, `config-spider2-snow.toml` |

Tracked config templates are grouped by model under [config/template](config/template/). Local experiment configs should be copied under `config/local/<model>/`, which is ignored by git.

## Repository Map

| Path | Purpose |
| --- | --- |
| [app/](app) | Core config, dataset, database, LLM, prompt, service, vector index, and pipeline code. |
| [app/few_shot/](app/few_shot) | Dynamic few-shot masking, indexing, retrieval, and runtime preparation. |
| [config/template/](config/template) | Public model-organized TOML templates. |
| [docs/](docs) | Dataset-specific runbooks for fresh-checkout reproduction. |
| [runner/](runner) | Python entry points for individual stages, export, inspection, and evaluation. |
| [script/](script) | Shell wrappers for dataset-level runs. |
| [results/](results) | Released predictions and benchmark outputs. |
| `workspace/` | Generated local snapshots and intermediate outputs. Ignored by git. |

## Citation

If you find DeepEye-SQL useful in your research, please cite:

Paper: [https://doi.org/10.1145/3802035](https://doi.org/10.1145/3802035)

```bibtex
@article{10.1145/3802035,
author = {Li, Boyan and Chen, Chong and Xue, Zhujun and Mei, Yinan and Luo, Yuyu},
title = {DeepEye-SQL: A Software-Engineering-Inspired Text-to-SQL Framework},
year = {2026},
issue_date = {June 2026},
publisher = {Association for Computing Machinery},
address = {New York, NY, USA},
volume = {4},
number = {3},
url = {https://doi.org/10.1145/3802035},
doi = {10.1145/3802035},
journal = {Proc. ACM Manag. Data},
month = may,
articleno = {158},
numpages = {28},
keywords = {text-to-sql, databases, large language models}
}
```

## License

This project is released under the MIT License. See [LICENSE](LICENSE).

## Acknowledgement

DeepEye-SQL builds on public benchmark ecosystems and OpenAI-compatible LLM serving stacks. We thank the maintainers of Spider, BIRD, Spider2, ChromaDB, OpenAI-compatible serving frameworks, and the broader Text-to-SQL research community.
