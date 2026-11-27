# Draftly benchmark results

Status: measured on a single laptop on `2026-11-27`; branch `bench/eval-harness`. Everything below is **synthetic-data / local-stack** evidence for a portfolio project, not production telemetry.
Every number carries an inline reference `[ref: <file>#<json.key.path>]` into `bench/results/`; `python bench/scripts/check_results_refs.py --strict` re-checks each number against the JSON (rounded the way it is written here). A `*100` modifier means the JSON stores a fraction and the doc shows a percentage. Reproduction commands: [bench/README.md](README.md).

Read this first (the three honest framings):
1. The triage numbers are for a **metadata-only classifier** (From / Subject / CC flag; the pipeline never sees the email body) on a **templated synthetic dataset** whose labels are unambiguous to anyone who reads the full email. They are not a real-inbox accuracy estimate.
2. Section 4 (concurrency) is the **PRE-FIX** baseline: the documented optimistic locking did not exist in the code. The WP9 fixes (optimistic locking on PUT draft, atomic approve, `send_failed` after retry exhaustion, an LLM timeout) were then applied and re-measured; the before/after comparison is section 9.
3. Load numbers are from one machine where the load generator, gateway, Postgres and Redis share the same CPUs.

## 0. Environment (all families)

| item | value | raw |
|---|---|---|
| date | `2026-11-27` [ref: environment.json#generated_at_utc] | `bench/results/environment.json` |
| OS | `Windows-11-10.0.26320-SP0` [ref: environment.json#os] | same |
| CPU | `Intel64 Family 6 Model 165 Stepping 2, GenuineIntel` [ref: environment.json#processor], 12 [ref: environment.json#cpu_logical_cores] logical cores | same |
| RAM | 15.8 GB [ref: environment.json#ram_gb] | same |
| Python / Node / Docker | `3.12.6` [ref: environment.json#python] / `v22.18.0` [ref: environment.json#node] / `Docker version 28.3.0, build 38b7060` [ref: environment.json#docker] | same |
| Postgres / Redis | `postgres:16-alpine` [ref: environment.json#postgres_image] / `redis:7-alpine` [ref: environment.json#redis_image] (bench compose stack, ports `55432` / `56379`) | same |
| litellm / scikit-learn | `1.111.0` [ref: environment.json#packages.litellm] / `1.9.1` [ref: environment.json#packages.scikit-learn] | same |
| note | `Single laptop; load generator, gateway, DB and Redis are co-located.` [ref: environment.json#note] | same |

LLM provider: an OpenAI-compatible gateway serving Google Gemini. The app's configured primary model (`openai/google/gemini-2.0-flash-001`, per the WP0 pre-flight in `bench/PLAN.md`) is **discontinued on the provider**, so in production every call would fail over (finding F1). For benchmarking `bench/scripts/env.sh` overrides `LLM_PRIMARY_MODEL=openai/google/gemini-2.5-flash` and `LLM_FALLBACK_MODEL=openai/google/gemini-2.5-flash-lite` by environment variable (no app edit). `Gemini 2.5 Flash` is announced to reroute after `2026-12-01`, so the triage numbers are only re-runnable against the same model until then.

## 1. M1-M3 Triage quality, cost and latency

**What was measured.** The real `ai-engine` triage pipelines (`create_triage_pipeline`, `create_batch_triage_pipeline`) run against a real Postgres with a real LLM; no Celery, no Redis. Grouping used here: M1 = quality (accuracy, macro-F1), M2 = cost and token use, M3 = calls and latency.

**Arms.** `naive_single` = every thread goes to the LLM one call at a time (heuristics patched off; ablation), `single` = production single-thread path (heuristics for already-replied, draft-in-progress and no-reply senders, then one LLM call per thread), `batch@25` = production batch path with up to 25 LLM-routed threads per call (grouped per persona), plus a `batch@10` and `batch@50` sweep. Main arms: 3 repeats each; sweep arms: 1 repeat. Everything ran sequentially (concurrency 1).

**Dataset.** `bench/data/triage_gold_v1.jsonl`, n = 360 [ref: data/MANIFEST.json#n] synthetic threads, sha256 `307b9bd42ef3f06751615611d4f3e6e1cbf5c0a2b9823c6405d592b2e99c7722` [ref: data/MANIFEST.json#sha256], frozen before any evaluation run (`2026-11-27` [ref: data/MANIFEST.json#frozen_at]). Thread-runs per main arm = 1,080 [ref: triage_quality.json#arms.single.n_thread_runs] (3 [ref: triage_quality.json#arms.single.n_repeats] repeats); sweep arms 360 [ref: triage_quality.json#arms.batch_10.n_thread_runs].

**Model ids that actually answered (primary/fallback split).** `provider_attempts` counts every provider call including retries; no call failed, no mock answer occurred, and the fallback never answered.

| arm | answering model | primary calls | fallback calls | failed | mock events | invalid threads |
|---|---|---|---|---|---|---|
| naive_single (no heuristics) | `openai/google/gemini-2.5-flash` x 1,080 [ref: triage_cost.json#arms.naive_single.answering_models.openai/google/gemini-2.5-flash] | 1,080 [ref: triage_cost.json#arms.naive_single.calls_primary] | 0 [ref: triage_cost.json#arms.naive_single.calls_fallback] | 0 [ref: triage_cost.json#arms.naive_single.calls_failed] | 0 [ref: triage_cost.json#arms.naive_single.mock_events] | 0 [ref: triage_quality.json#arms.naive_single.validity.invalid] |
| single | `openai/google/gemini-2.5-flash` x 798 [ref: triage_cost.json#arms.single.answering_models.openai/google/gemini-2.5-flash] | 798 [ref: triage_cost.json#arms.single.calls_primary] | 0 [ref: triage_cost.json#arms.single.calls_fallback] | 0 [ref: triage_cost.json#arms.single.calls_failed] | 0 [ref: triage_cost.json#arms.single.mock_events] | 0 [ref: triage_quality.json#arms.single.validity.invalid] |
| batch@25 | `openai/google/gemini-2.5-flash` x 54 [ref: triage_cost.json#arms.batch_25.answering_models.openai/google/gemini-2.5-flash] | 54 [ref: triage_cost.json#arms.batch_25.calls_primary] | 0 [ref: triage_cost.json#arms.batch_25.calls_fallback] | 0 [ref: triage_cost.json#arms.batch_25.calls_failed] | 0 [ref: triage_cost.json#arms.batch_25.mock_events] | 0 [ref: triage_quality.json#arms.batch_25.validity.invalid] |
| batch@10 | `openai/google/gemini-2.5-flash` x 38 [ref: triage_cost.json#arms.batch_10.answering_models.openai/google/gemini-2.5-flash] | 38 [ref: triage_cost.json#arms.batch_10.calls_primary] | 0 [ref: triage_cost.json#arms.batch_10.calls_fallback] | 0 [ref: triage_cost.json#arms.batch_10.calls_failed] | 0 [ref: triage_cost.json#arms.batch_10.mock_events] | 0 [ref: triage_quality.json#arms.batch_10.validity.invalid] |
| batch@50 | `openai/google/gemini-2.5-flash` x 12 [ref: triage_cost.json#arms.batch_50.answering_models.openai/google/gemini-2.5-flash] | 12 [ref: triage_cost.json#arms.batch_50.calls_primary] | 0 [ref: triage_cost.json#arms.batch_50.calls_fallback] | 0 [ref: triage_cost.json#arms.batch_50.calls_failed] | 0 [ref: triage_cost.json#arms.batch_50.mock_events] | 0 [ref: triage_quality.json#arms.batch_50.validity.invalid] |

Configured fallback `openai/google/gemini-2.5-flash-lite` never answered. Omission rate (threads missing from a batch response) was 0.0% [ref: triage_cost.json#arms.batch_25.omission_rate_of_llm_routed *100] for batch@25. Raw: `bench/results/triage_runs/<arm>/{threads,calls}.jsonl`, aggregated by `bench/triage/aggregate.py` into `triage_quality.json`, `triage_cost.json`, `triage_calls.jsonl`. The runs carry `git_dirty=true` in each run's `summary.json` (harness files were uncommitted at run time); the aggregate records `6dd6fd8624` [ref: triage_quality.json#_meta.git_sha].

### 1.1 Dataset mix (a property of the synthetic set)

| gold class | threads | | expected route | threads |
|---|---|---|---|---|
| `reply_needed` | 100 [ref: label_agreement.json#per_class.reply_needed.n] | | LLM | 266 [ref: triage_cost.json#dataset_mix.expected_path_counts.llm] |
| `info` | 92 [ref: label_agreement.json#per_class.info.n] | | no-reply heuristic | 40 [ref: triage_cost.json#dataset_mix.expected_path_counts.heuristic_noreply] |
| `promotions` | 65 [ref: label_agreement.json#per_class.promotions.n] | | already-replied heuristic | 30 [ref: triage_cost.json#dataset_mix.expected_path_counts.heuristic_replied] |
| `junk` | 43 [ref: label_agreement.json#per_class.junk.n] | | draft-in-progress heuristic | 24 [ref: triage_cost.json#dataset_mix.expected_path_counts.heuristic_draft] |
| `already_replied` | 36 [ref: label_agreement.json#per_class.already_replied.n] | |  |  |
| `draft_in_progress` | 24 [ref: label_agreement.json#per_class.draft_in_progress.n] | |  |  |

Heuristic share of threads = 26.11% [ref: triage_cost.json#dataset_mix.heuristic_share_pct] (LLM-routed 73.89% [ref: triage_cost.json#dataset_mix.llm_share_pct]). The dataset was built to contain about a quarter no-reply / already-replied / draft threads, so this share (and every cost saving that depends on it) is a property of the synthetic mix, not of real inboxes. Observed routing matched the expected route for every thread in the `single` and `batch` arms (path agreement 100% [ref: triage_quality.json#arms.single.routing.path_agreement *100]).

### 1.2 Quality: accuracy and macro-F1 (95% bootstrap CIs, clustered by thread)

Accuracy counts invalid threads as wrong (there were none). `n` = thread-runs. CI = `1,000`-sample percentile bootstrap, seed 0, all repeats of a thread resampled together. Raw: `triage_quality.json` keys `arms.<arm>.quality.<slice>`.

| arm | accuracy | 95% CI | macro-F1 | 95% CI |
|---|---|---|---|---|
| naive_single (no heuristics) | 73.9% [ref: triage_quality.json#arms.naive_single.quality.overall.accuracy *100] | [69.4%, 78.1%] [ref: triage_quality.json#arms.naive_single.quality.overall.accuracy_ci95 *100] | 57.3% [ref: triage_quality.json#arms.naive_single.quality.overall.macro_f1 *100] | [52.9%, 61.3%] [ref: triage_quality.json#arms.naive_single.quality.overall.macro_f1_ci95 *100] |
| single | 84.2% [ref: triage_quality.json#arms.single.quality.overall.accuracy *100] | [80.5%, 87.5%] [ref: triage_quality.json#arms.single.quality.overall.accuracy_ci95 *100] | 84.7% [ref: triage_quality.json#arms.single.quality.overall.macro_f1 *100] | [80.9%, 87.9%] [ref: triage_quality.json#arms.single.quality.overall.macro_f1_ci95 *100] |
| batch@25 | 83.6% [ref: triage_quality.json#arms.batch_25.quality.overall.accuracy *100] | [80.2%, 87.0%] [ref: triage_quality.json#arms.batch_25.quality.overall.accuracy_ci95 *100] | 84.7% [ref: triage_quality.json#arms.batch_25.quality.overall.macro_f1 *100] | [81.3%, 87.9%] [ref: triage_quality.json#arms.batch_25.quality.overall.macro_f1_ci95 *100] |
| batch@10 | 85.0% [ref: triage_quality.json#arms.batch_10.quality.overall.accuracy *100] | [81.1%, 88.6%] [ref: triage_quality.json#arms.batch_10.quality.overall.accuracy_ci95 *100] | 85.4% [ref: triage_quality.json#arms.batch_10.quality.overall.macro_f1 *100] | [81.8%, 88.8%] [ref: triage_quality.json#arms.batch_10.quality.overall.macro_f1_ci95 *100] |
| batch@50 | 81.1% [ref: triage_quality.json#arms.batch_50.quality.overall.accuracy *100] | [76.9%, 85.3%] [ref: triage_quality.json#arms.batch_50.quality.overall.accuracy_ci95 *100] | 81.6% [ref: triage_quality.json#arms.batch_50.quality.overall.macro_f1 *100] | [77.4%, 85.7%] [ref: triage_quality.json#arms.batch_50.quality.overall.macro_f1_ci95 *100] |

Slices (accuracy; CI in brackets). LLM-path = threads that reach the model; heuristic-path = threads a heuristic resolves in the production arms; hard = threads the dataset marks hard. For `naive_single` the heuristic-path row is the LLM answering threads a heuristic would normally take. Slice macro-F1 depends on which classes occur in the slice, so accuracy is the slice headline.

| arm | LLM-path | heuristic-path | hard | easy |
|---|---|---|---|---|
| naive_single (no heuristics) | 83.7% [ref: triage_quality.json#arms.naive_single.quality.llm_path.accuracy *100] [79.3%, 87.9%] [ref: triage_quality.json#arms.naive_single.quality.llm_path.accuracy_ci95 *100] | 46.1% [ref: triage_quality.json#arms.naive_single.quality.heuristic_path.accuracy *100] [36.2%, 56.4%] [ref: triage_quality.json#arms.naive_single.quality.heuristic_path.accuracy_ci95 *100] | 67.5% [ref: triage_quality.json#arms.naive_single.quality.hard.accuracy *100] [59.7%, 75.4%] [ref: triage_quality.json#arms.naive_single.quality.hard.accuracy_ci95 *100] | 76.8% [ref: triage_quality.json#arms.naive_single.quality.easy.accuracy *100] [71.5%, 81.8%] [ref: triage_quality.json#arms.naive_single.quality.easy.accuracy_ci95 *100] |
| single | 83.8% [ref: triage_quality.json#arms.single.quality.llm_path.accuracy *100] [79.5%, 88.1%] [ref: triage_quality.json#arms.single.quality.llm_path.accuracy_ci95 *100] | 85.1% [ref: triage_quality.json#arms.single.quality.heuristic_path.accuracy *100] [77.7%, 91.5%] [ref: triage_quality.json#arms.single.quality.heuristic_path.accuracy_ci95 *100] | 65.2% [ref: triage_quality.json#arms.single.quality.hard.accuracy *100] [57.3%, 73.1%] [ref: triage_quality.json#arms.single.quality.hard.accuracy_ci95 *100] | 93.0% [ref: triage_quality.json#arms.single.quality.easy.accuracy *100] [89.4%, 95.9%] [ref: triage_quality.json#arms.single.quality.easy.accuracy_ci95 *100] |
| batch@25 | 83.1% [ref: triage_quality.json#arms.batch_25.quality.llm_path.accuracy *100] [79.1%, 86.8%] [ref: triage_quality.json#arms.batch_25.quality.llm_path.accuracy_ci95 *100] | 85.1% [ref: triage_quality.json#arms.batch_25.quality.heuristic_path.accuracy *100] [77.7%, 91.5%] [ref: triage_quality.json#arms.batch_25.quality.heuristic_path.accuracy_ci95 *100] | 65.2% [ref: triage_quality.json#arms.batch_25.quality.hard.accuracy *100] [57.0%, 72.8%] [ref: triage_quality.json#arms.batch_25.quality.hard.accuracy_ci95 *100] | 92.1% [ref: triage_quality.json#arms.batch_25.quality.easy.accuracy *100] [89.3%, 95.0%] [ref: triage_quality.json#arms.batch_25.quality.easy.accuracy_ci95 *100] |
| batch@10 | 85.0% [ref: triage_quality.json#arms.batch_10.quality.llm_path.accuracy *100] [80.8%, 89.1%] [ref: triage_quality.json#arms.batch_10.quality.llm_path.accuracy_ci95 *100] | 85.1% [ref: triage_quality.json#arms.batch_10.quality.heuristic_path.accuracy *100] [77.7%, 91.5%] [ref: triage_quality.json#arms.batch_10.quality.heuristic_path.accuracy_ci95 *100] | 67.5% [ref: triage_quality.json#arms.batch_10.quality.hard.accuracy *100] [59.6%, 75.4%] [ref: triage_quality.json#arms.batch_10.quality.hard.accuracy_ci95 *100] | 93.1% [ref: triage_quality.json#arms.batch_10.quality.easy.accuracy *100] [89.8%, 95.9%] [ref: triage_quality.json#arms.batch_10.quality.easy.accuracy_ci95 *100] |
| batch@50 | 79.7% [ref: triage_quality.json#arms.batch_50.quality.llm_path.accuracy *100] [74.8%, 84.6%] [ref: triage_quality.json#arms.batch_50.quality.llm_path.accuracy_ci95 *100] | 85.1% [ref: triage_quality.json#arms.batch_50.quality.heuristic_path.accuracy *100] [77.7%, 91.5%] [ref: triage_quality.json#arms.batch_50.quality.heuristic_path.accuracy_ci95 *100] | 62.3% [ref: triage_quality.json#arms.batch_50.quality.hard.accuracy *100] [53.5%, 70.2%] [ref: triage_quality.json#arms.batch_50.quality.hard.accuracy_ci95 *100] | 89.8% [ref: triage_quality.json#arms.batch_50.quality.easy.accuracy *100] [85.8%, 93.5%] [ref: triage_quality.json#arms.batch_50.quality.easy.accuracy_ci95 *100] |

Slice sizes (thread-runs, main arms): LLM-path 798 [ref: triage_quality.json#arms.single.quality.llm_path.n], heuristic-path 282 [ref: triage_quality.json#arms.single.quality.heuristic_path.n], hard 342 [ref: triage_quality.json#arms.single.quality.hard.n], easy 738 [ref: triage_quality.json#arms.single.quality.easy.n].

### 1.3 Heuristic pre-filters vs sending everything to the LLM (`single` vs `naive_single`)

Overall accuracy rises from 73.9% [ref: triage_quality.json#arms.naive_single.quality.overall.accuracy *100] to 84.2% [ref: triage_quality.json#arms.single.quality.overall.accuracy *100]: paired difference (naive minus single) -10.3 pp [ref: triage_quality.json#paired.single_vs_naive_single.all.acc_diff_b_minus_a *100], 95% CI [-14.5 pp, -6.4 pp] [ref: triage_quality.json#paired.single_vs_naive_single.all.acc_diff_ci95 *100]. The lift is **entirely on the heuristic-routed threads**: on LLM-routed threads the two arms are statistically indistinguishable (paired difference -0.1 pp [ref: triage_quality.json#paired.single_vs_naive_single.llm_routed.acc_diff_b_minus_a *100]). The model cannot see that the user already replied or a native draft exists because it only gets metadata; the heuristics read the thread structure.

| route (gold) | threads | naive_single accuracy | single accuracy |
|---|---|---|---|
| draft-in-progress | 24 [ref: triage_quality.json#arms.single.quality.expected_path=heuristic_draft.n_threads] | 0.0% [ref: triage_quality.json#arms.naive_single.quality.expected_path=heuristic_draft.accuracy *100] | 100.0% [ref: triage_quality.json#arms.single.quality.expected_path=heuristic_draft.accuracy *100] |
| already-replied | 30 [ref: triage_quality.json#arms.single.quality.expected_path=heuristic_replied.n_threads] | 17.8% [ref: triage_quality.json#arms.naive_single.quality.expected_path=heuristic_replied.accuracy *100] | 100.0% [ref: triage_quality.json#arms.single.quality.expected_path=heuristic_replied.accuracy *100] |
| no-reply sender | 40 [ref: triage_quality.json#arms.single.quality.expected_path=heuristic_noreply.n_threads] | 95.0% [ref: triage_quality.json#arms.naive_single.quality.expected_path=heuristic_noreply.accuracy *100] | 65.0% [ref: triage_quality.json#arms.single.quality.expected_path=heuristic_noreply.accuracy *100] |
| LLM-routed | 266 [ref: triage_quality.json#arms.single.quality.expected_path=llm.n_threads] | 83.7% [ref: triage_quality.json#arms.naive_single.quality.expected_path=llm.accuracy *100] | 83.8% [ref: triage_quality.json#arms.single.quality.expected_path=llm.accuracy *100] |

The no-reply heuristic is a **net accuracy loss** on this dataset: it always answers `info`, so gold `reply_needed` / `promotions` / `junk` threads from no-reply senders are wrong by construction (accuracy on that route drops from 95.0% [ref: triage_quality.json#arms.naive_single.quality.expected_path=heuristic_noreply.accuracy *100] to 65.0% [ref: triage_quality.json#arms.single.quality.expected_path=heuristic_noreply.accuracy *100]). It saves LLM calls at a cost in accuracy. Call and cost effect of all three heuristics together: 26.11% [ref: triage_cost.json#heuristics_vs_naive.call_reduction_pct] fewer calls and 27.4% [ref: triage_cost.json#heuristics_vs_naive.usd_reduction_pct] lower spend, at a 26.11% [ref: triage_cost.json#dataset_mix.heuristic_share_pct] heuristic share. On a real inbox with a different mix these numbers will differ.

### 1.4 Batch vs single: identical LLM-routed subset

Both arms route the same 266 [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.n_llm_routed_threads_single] threads to the LLM (identical set: the heuristics resolve the same threads in both modes). Per 100 LLM-routed thread-runs, sequential execution. Raw: `triage_cost.json` key `batch_vs_single_on_identical_llm_routed_subset`.

| arm | LLM calls | total tokens | cost (USD, computed) | wall-clock (s) |
|---|---|---|---|---|
| single | 100.0 [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_25.per_100_llm_routed_threads_single.calls] | 35,894 [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_25.per_100_llm_routed_threads_single.tokens] | 0.0209 [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_25.per_100_llm_routed_threads_single.computed_cost_usd] | 117.41 [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_25.per_100_llm_routed_threads_single.wall_s] |
| batch@25 | 6.77 [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_25.per_100_llm_routed_threads_batch.calls] | 11,072 [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_25.per_100_llm_routed_threads_batch.tokens] | 0.0135 [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_25.per_100_llm_routed_threads_batch.computed_cost_usd] | 26.86 [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_25.per_100_llm_routed_threads_batch.wall_s] |
| batch@10 | 14.29 [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_10.per_100_llm_routed_threads_batch.calls] | 13,139 [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_10.per_100_llm_routed_threads_batch.tokens] | 0.0143 [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_10.per_100_llm_routed_threads_batch.computed_cost_usd] | 34.61 [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_10.per_100_llm_routed_threads_batch.wall_s] |
| batch@50 | 4.51 [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_50.per_100_llm_routed_threads_batch.calls] | 10,587 [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_50.per_100_llm_routed_threads_batch.tokens] | 0.0136 [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_50.per_100_llm_routed_threads_batch.computed_cost_usd] | 24.23 [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_50.per_100_llm_routed_threads_batch.wall_s] |

Reductions of batch relative to single (negative = batch uses more):

| arm | calls | total tokens | input tokens | output tokens | cost | wall-clock |
|---|---|---|---|---|---|---|
| batch@25 | 93.2% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_25.reduction_pct_calls] | 69.2% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_25.reduction_pct_total_tokens] | 79.5% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_25.reduction_pct_input_tokens] | -1.3% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_25.reduction_pct_output_tokens] | 35.1% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_25.reduction_pct_usd] | 77.1% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_25.reduction_pct_wall_clock] |
| batch@10 | 85.7% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_10.reduction_pct_calls] | 63.4% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_10.reduction_pct_total_tokens] | 73.0% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_10.reduction_pct_input_tokens] | -2.3% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_10.reduction_pct_output_tokens] | 31.6% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_10.reduction_pct_usd] | 70.5% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_10.reduction_pct_wall_clock] |
| batch@50 | 95.5% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_50.reduction_pct_calls] | 70.5% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_50.reduction_pct_total_tokens] | 81.4% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_50.reduction_pct_input_tokens] | -3.7% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_50.reduction_pct_output_tokens] | 34.6% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_50.reduction_pct_usd] | 79.4% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_50.reduction_pct_wall_clock] |

The batch@25 cost reduction is stable across the 3 repeats (34.7% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_25.reduction_pct_usd_per_repeat_range.min] to 35.3% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_25.reduction_pct_usd_per_repeat_range.max]). Savings come from input tokens (the shared system prompt is paid once per batch); output tokens do not shrink, so cost falls much less than calls. Wall-clock is measured serially (one call at a time); a deployment that runs single calls in parallel would see a smaller wall-clock gap. Per-call latency rises with batch size (the model writes more output per call): mean / p95 call latency 962.1 ms [ref: triage_cost.json#arms.single.call_latency_ms.mean] / 1,135.6 ms [ref: triage_cost.json#arms.single.call_latency_ms.p95] for single, 3,786.6 ms [ref: triage_cost.json#arms.batch_25.call_latency_ms.mean] / 5,400.3 ms [ref: triage_cost.json#arms.batch_25.call_latency_ms.p95] for batch@25, 5,174.2 ms [ref: triage_cost.json#arms.batch_50.call_latency_ms.mean] / 9,015.6 ms [ref: triage_cost.json#arms.batch_50.call_latency_ms.p95] for batch@50.

**Accuracy at equal subset (paired, per thread-run).** Difference = batch minus single; a CI that spans 0 means no difference was detected, not that none exists (n is limited).

| comparison | scope | single | batch | difference | 95% CI | prediction agreement |
|---|---|---|---|---|---|---|
| single vs batch@25 | all threads | 84.2% [ref: triage_quality.json#paired.single_vs_batch_25.all.acc_a *100] | 83.6% [ref: triage_quality.json#paired.single_vs_batch_25.all.acc_b *100] | -0.6 pp [ref: triage_quality.json#paired.single_vs_batch_25.all.acc_diff_b_minus_a *100] | [-3.0 pp, 1.9 pp] [ref: triage_quality.json#paired.single_vs_batch_25.all.acc_diff_ci95 *100] | 89.3% [ref: triage_quality.json#paired.single_vs_batch_25.all.prediction_agreement *100] |
| single vs batch@25 | LLM-routed | 83.8% [ref: triage_quality.json#paired.single_vs_batch_25.llm_routed.acc_a *100] | 83.1% [ref: triage_quality.json#paired.single_vs_batch_25.llm_routed.acc_b *100] | -0.8 pp [ref: triage_quality.json#paired.single_vs_batch_25.llm_routed.acc_diff_b_minus_a *100] | [-4.1 pp, 2.8 pp] [ref: triage_quality.json#paired.single_vs_batch_25.llm_routed.acc_diff_ci95 *100] | 85.5% [ref: triage_quality.json#paired.single_vs_batch_25.llm_routed.prediction_agreement *100] |
| single vs batch@25 | hard | 65.2% [ref: triage_quality.json#paired.single_vs_batch_25.hard.acc_a *100] | 65.2% [ref: triage_quality.json#paired.single_vs_batch_25.hard.acc_b *100] | 0.0 pp [ref: triage_quality.json#paired.single_vs_batch_25.hard.acc_diff_b_minus_a *100] | [-5.9 pp, 5.9 pp] [ref: triage_quality.json#paired.single_vs_batch_25.hard.acc_diff_ci95 *100] | 83.9% [ref: triage_quality.json#paired.single_vs_batch_25.hard.prediction_agreement *100] |
| single vs batch@10 | all threads | 83.9% [ref: triage_quality.json#paired.single_vs_batch_10.all.acc_a *100] | 85.0% [ref: triage_quality.json#paired.single_vs_batch_10.all.acc_b *100] | 1.1 pp [ref: triage_quality.json#paired.single_vs_batch_10.all.acc_diff_b_minus_a *100] | [-1.9 pp, 4.2 pp] [ref: triage_quality.json#paired.single_vs_batch_10.all.acc_diff_ci95 *100] | 89.4% [ref: triage_quality.json#paired.single_vs_batch_10.all.prediction_agreement *100] |
| single vs batch@10 | LLM-routed | 83.5% [ref: triage_quality.json#paired.single_vs_batch_10.llm_routed.acc_a *100] | 85.0% [ref: triage_quality.json#paired.single_vs_batch_10.llm_routed.acc_b *100] | 1.5 pp [ref: triage_quality.json#paired.single_vs_batch_10.llm_routed.acc_diff_b_minus_a *100] | [-2.3 pp, 5.6 pp] [ref: triage_quality.json#paired.single_vs_batch_10.llm_routed.acc_diff_ci95 *100] | 85.7% [ref: triage_quality.json#paired.single_vs_batch_10.llm_routed.prediction_agreement *100] |
| single vs batch@10 | hard | 64.9% [ref: triage_quality.json#paired.single_vs_batch_10.hard.acc_a *100] | 67.5% [ref: triage_quality.json#paired.single_vs_batch_10.hard.acc_b *100] | 2.6 pp [ref: triage_quality.json#paired.single_vs_batch_10.hard.acc_diff_b_minus_a *100] | [-3.5 pp, 8.8 pp] [ref: triage_quality.json#paired.single_vs_batch_10.hard.acc_diff_ci95 *100] | 86.0% [ref: triage_quality.json#paired.single_vs_batch_10.hard.prediction_agreement *100] |
| single vs batch@50 | all threads | 83.9% [ref: triage_quality.json#paired.single_vs_batch_50.all.acc_a *100] | 81.1% [ref: triage_quality.json#paired.single_vs_batch_50.all.acc_b *100] | -2.8 pp [ref: triage_quality.json#paired.single_vs_batch_50.all.acc_diff_b_minus_a *100] | [-5.8 pp, 0.3 pp] [ref: triage_quality.json#paired.single_vs_batch_50.all.acc_diff_ci95 *100] | 87.8% [ref: triage_quality.json#paired.single_vs_batch_50.all.prediction_agreement *100] |
| single vs batch@50 | LLM-routed | 83.5% [ref: triage_quality.json#paired.single_vs_batch_50.llm_routed.acc_a *100] | 79.7% [ref: triage_quality.json#paired.single_vs_batch_50.llm_routed.acc_b *100] | -3.8 pp [ref: triage_quality.json#paired.single_vs_batch_50.llm_routed.acc_diff_b_minus_a *100] | [-7.9 pp, 0.4 pp] [ref: triage_quality.json#paired.single_vs_batch_50.llm_routed.acc_diff_ci95 *100] | 83.5% [ref: triage_quality.json#paired.single_vs_batch_50.llm_routed.prediction_agreement *100] |
| single vs batch@50 | hard | 64.9% [ref: triage_quality.json#paired.single_vs_batch_50.hard.acc_a *100] | 62.3% [ref: triage_quality.json#paired.single_vs_batch_50.hard.acc_b *100] | -2.6 pp [ref: triage_quality.json#paired.single_vs_batch_50.hard.acc_diff_b_minus_a *100] | [-8.8 pp, 4.4 pp] [ref: triage_quality.json#paired.single_vs_batch_50.hard.acc_diff_ci95 *100] | 82.5% [ref: triage_quality.json#paired.single_vs_batch_50.hard.prediction_agreement *100] |

Reading: batch@25 and batch@10 are within noise of single (CIs include 0). batch@50 is directionally lower (LLM-routed -3.8 pp [ref: triage_quality.json#paired.single_vs_batch_50.llm_routed.acc_diff_b_minus_a *100], CI [-7.9 pp, 0.4 pp] [ref: triage_quality.json#paired.single_vs_batch_50.llm_routed.acc_diff_ci95 *100]), so the sweep supports 10-25 as the safe range and does not support 50. Batch is **less stable** run to run: threads with identical predictions across the 3 repeats = 89.44% [ref: triage_quality.json#arms.batch_25.prediction_stability.threads_with_identical_pred_across_repeats_pct] for batch@25 vs 99.17% [ref: triage_quality.json#arms.single.prediction_stability.threads_with_identical_pred_across_repeats_pct] for single. batch@10 and batch@50 have one repeat only.

### 1.5 Worst confusion pairs (gold -> predicted, thread-runs out of the arm's total)

Raw: `triage_quality.json` keys `arms.<arm>.worst_confusion_pairs.{overall,llm_path,hard}`. Top 4 overall per arm:

| arm | #1 | #2 | #3 | #4 |
|---|---|---|---|---|
| naive_single | `draft_in_progress` -> `reply_needed`: 69 [ref: triage_quality.json#arms.naive_single.worst_confusion_pairs.overall.0.count] | `already_replied` -> `reply_needed`: 64 [ref: triage_quality.json#arms.naive_single.worst_confusion_pairs.overall.1.count] | `reply_needed` -> `info`: 46 [ref: triage_quality.json#arms.naive_single.worst_confusion_pairs.overall.2.count] | `already_replied` -> `info`: 28 [ref: triage_quality.json#arms.naive_single.worst_confusion_pairs.overall.3.count] |
| single | `reply_needed` -> `info`: 51 [ref: triage_quality.json#arms.single.worst_confusion_pairs.overall.0.count] | `junk` -> `info`: 30 [ref: triage_quality.json#arms.single.worst_confusion_pairs.overall.1.count] | `promotions` -> `info`: 24 [ref: triage_quality.json#arms.single.worst_confusion_pairs.overall.2.count] | `junk` -> `reply_needed`: 22 [ref: triage_quality.json#arms.single.worst_confusion_pairs.overall.3.count] |
| batch@25 | `reply_needed` -> `info`: 46 [ref: triage_quality.json#arms.batch_25.worst_confusion_pairs.overall.0.count] | `promotions` -> `info`: 42 [ref: triage_quality.json#arms.batch_25.worst_confusion_pairs.overall.1.count] | `junk` -> `reply_needed`: 39 [ref: triage_quality.json#arms.batch_25.worst_confusion_pairs.overall.2.count] | `junk` -> `info`: 15 [ref: triage_quality.json#arms.batch_25.worst_confusion_pairs.overall.3.count] |
| batch@10 | `junk` -> `reply_needed`: 15 [ref: triage_quality.json#arms.batch_10.worst_confusion_pairs.overall.0.count] | `reply_needed` -> `info`: 12 [ref: triage_quality.json#arms.batch_10.worst_confusion_pairs.overall.1.count] | `promotions` -> `info`: 11 [ref: triage_quality.json#arms.batch_10.worst_confusion_pairs.overall.2.count] | `junk` -> `info`: 6 [ref: triage_quality.json#arms.batch_10.worst_confusion_pairs.overall.3.count] |
| batch@50 | `reply_needed` -> `info`: 18 [ref: triage_quality.json#arms.batch_50.worst_confusion_pairs.overall.0.count] | `junk` -> `reply_needed`: 16 [ref: triage_quality.json#arms.batch_50.worst_confusion_pairs.overall.1.count] | `promotions` -> `info`: 12 [ref: triage_quality.json#arms.batch_50.worst_confusion_pairs.overall.2.count] | `junk` -> `info`: 5 [ref: triage_quality.json#arms.batch_50.worst_confusion_pairs.overall.3.count] |

Pattern: the model over-predicts `info` for threads that need a reply or are promotions, which is what you would expect when it sees only sender and subject. Batching shifts one error type: gold `junk` predicted `reply_needed` on the LLM path goes from 22 [ref: triage_quality.json#arms.single.worst_confusion_pairs.llm_path.1.count] (single) to 39 [ref: triage_quality.json#arms.batch_25.worst_confusion_pairs.llm_path.0.count] (batch@25), while `reply_needed` -> `info` falls from 39 [ref: triage_quality.json#arms.single.worst_confusion_pairs.llm_path.0.count] to 34 [ref: triage_quality.json#arms.batch_25.worst_confusion_pairs.llm_path.1.count]; net accuracy is flat, the mix of mistakes is not. Per-class precision/recall/F1 and the full confusion matrix are in `triage_quality.json#arms.<arm>.quality.overall.per_class` and `.confusion_matrix`.

### 1.6 Cost, tokens and spend

Cost is **computed** from tokens x `bench/config/pricing.json` (gateway-served `openai/google/*` ids use the `openrouter` price block, which is marked `verified: false` and assumed equal to Google list price). The cost litellm recorded matched the computed figure for every arm (ratio 1.0 [ref: triage_cost.json#arms.single.recorded_vs_computed_usd.ratio_recorded_over_computed]), so the pricing table is internally consistent but not independently verified against an invoice. Per 100 thread-runs (all threads, including heuristic-resolved ones):

| arm | calls | tokens | cost (USD) | wall-clock (s, serial) | mean call latency (ms) | p95 (ms) | arm total (USD) |
|---|---|---|---|---|---|---|---|
| naive_single (no heuristics) | 100.00 [ref: triage_cost.json#arms.naive_single.per_100_threads.calls] | 36,327 [ref: triage_cost.json#arms.naive_single.per_100_threads.tokens] | 0.0212 [ref: triage_cost.json#arms.naive_single.per_100_threads.computed_cost_usd] | 112.99 [ref: triage_cost.json#arms.naive_single.per_100_threads.wall_s] | 972.9 [ref: triage_cost.json#arms.naive_single.call_latency_ms.mean] | 1,132.7 [ref: triage_cost.json#arms.naive_single.call_latency_ms.p95] | 0.2293 [ref: triage_cost.json#arms.naive_single.computed_cost_usd] |
| single | 73.89 [ref: triage_cost.json#arms.single.per_100_threads.calls] | 26,522 [ref: triage_cost.json#arms.single.per_100_threads.tokens] | 0.0154 [ref: triage_cost.json#arms.single.per_100_threads.computed_cost_usd] | 86.75 [ref: triage_cost.json#arms.single.per_100_threads.wall_s] | 962.1 [ref: triage_cost.json#arms.single.call_latency_ms.mean] | 1,135.6 [ref: triage_cost.json#arms.single.call_latency_ms.p95] | 0.1665 [ref: triage_cost.json#arms.single.computed_cost_usd] |
| batch@25 | 5.00 [ref: triage_cost.json#arms.batch_25.per_100_threads.calls] | 8,181 [ref: triage_cost.json#arms.batch_25.per_100_threads.tokens] | 0.0100 [ref: triage_cost.json#arms.batch_25.per_100_threads.computed_cost_usd] | 19.84 [ref: triage_cost.json#arms.batch_25.per_100_threads.wall_s] | 3,786.6 [ref: triage_cost.json#arms.batch_25.call_latency_ms.mean] | 5,400.3 [ref: triage_cost.json#arms.batch_25.call_latency_ms.p95] | 0.1081 [ref: triage_cost.json#arms.batch_25.computed_cost_usd] |
| batch@10 | 10.56 [ref: triage_cost.json#arms.batch_10.per_100_threads.calls] | 9,708 [ref: triage_cost.json#arms.batch_10.per_100_threads.tokens] | 0.0105 [ref: triage_cost.json#arms.batch_10.per_100_threads.computed_cost_usd] | 25.57 [ref: triage_cost.json#arms.batch_10.per_100_threads.wall_s] | 2,266.9 [ref: triage_cost.json#arms.batch_10.call_latency_ms.mean] | 2,939.3 [ref: triage_cost.json#arms.batch_10.call_latency_ms.p95] | 0.0380 [ref: triage_cost.json#arms.batch_10.computed_cost_usd] |
| batch@50 | 3.33 [ref: triage_cost.json#arms.batch_50.per_100_threads.calls] | 7,823 [ref: triage_cost.json#arms.batch_50.per_100_threads.tokens] | 0.0101 [ref: triage_cost.json#arms.batch_50.per_100_threads.computed_cost_usd] | 17.90 [ref: triage_cost.json#arms.batch_50.per_100_threads.wall_s] | 5,174.2 [ref: triage_cost.json#arms.batch_50.call_latency_ms.mean] | 9,015.6 [ref: triage_cost.json#arms.batch_50.call_latency_ms.p95] | 0.0363 [ref: triage_cost.json#arms.batch_50.computed_cost_usd] |

Total spend across every run directory, including pre-flight and orphan calls: 0.58 USD [ref: triage_cost.json#total_spend.computed_usd] over 1,989 [ref: triage_cost.json#total_spend.calls_all] provider calls (budget 2.0 USD [ref: triage_cost.json#total_spend.budget_usd]).

**Reproduce (triage).** From the repo root in Git Bash, after `bash bench/scripts/setup.sh`:

```bash
source bench/scripts/env.sh && cd ai-engine
"$BENCH_PY" ../bench/triage/run_triage_eval.py --arm naive_single --dataset bench/data/triage_gold_v1.jsonl --repeat 3 --max-llm-calls 1300 --out bench/results/triage_runs/naive_single
"$BENCH_PY" ../bench/triage/run_triage_eval.py --arm single       --dataset bench/data/triage_gold_v1.jsonl --repeat 3 --max-llm-calls 1000 --out bench/results/triage_runs/single
"$BENCH_PY" ../bench/triage/run_triage_eval.py --arm batch --batch-size 25 --dataset bench/data/triage_gold_v1.jsonl --repeat 3 --max-llm-calls 200 --out bench/results/triage_runs/batch25
"$BENCH_PY" ../bench/triage/run_triage_eval.py --arm batch --batch-size 10 --dataset bench/data/triage_gold_v1.jsonl --repeat 1 --max-llm-calls 100 --out bench/results/triage_runs/batch10
"$BENCH_PY" ../bench/triage/run_triage_eval.py --arm batch --batch-size 50 --dataset bench/data/triage_gold_v1.jsonl --repeat 1 --max-llm-calls 60  --out bench/results/triage_runs/batch50
cd .. && "$BENCH_PY" bench/triage/aggregate.py     # rewrites triage_quality.json, triage_cost.json, triage_calls.jsonl
```

Cost to re-run is under one US dollar (see total spend above). Expect small drifts: the LLM is not deterministic (see prediction stability), and the answering model is only guaranteed until the provider reroutes `Gemini 2.5 Flash`.

## 2. Label audit

**What and how.** The 360 [ref: label_agreement.json#n] gold labels were produced by Claude Haiku shards. Two **independent blind audits** relabelled every thread from the guide and the full email text (gold, notes, difficulty and expected path stripped): audit 1 by Claude Sonnet, audit 2 by Claude Fable in an isolated directory with anonymised, reshuffled ids and per-item reasons. Results (`bench/results/label_agreement.json`, produced by `bench/data/audit/agreement.py`):

| audit | raw agreement | Cohen's kappa | disagreements |
|---|---|---|---|
| 1 (Sonnet, blind) | 1.00 [ref: label_agreement.json#audit1.raw_agreement] | 1.00 [ref: label_agreement.json#audit1.cohen_kappa] | 0 |
| 2 (Fable, blind) | 1.00 [ref: label_agreement.json#audit2.raw_agreement] | 1.00 [ref: label_agreement.json#audit2.cohen_kappa] | 0 |

Audit 1 vs audit 2 kappa = 1.00 [ref: label_agreement.json#audit1_vs_audit2_kappa]. Per-class agreement is complete (e.g. `reply_needed` 100 [ref: label_agreement.json#per_class.reply_needed.agree] of 100 [ref: label_agreement.json#per_class.reply_needed.n]).

**Honest caveat (verbatim from `label_agreement.json#dataset_caveat`):**

> Two independent blind auditors reproduced gold near-perfectly: labels are unambiguous to a reader of the full email. Auditor 2 judged emails templated/obvious and partly mirroring guide examples. Benchmark therefore measures how well a metadata-only (from/subject/cc) classifier recovers content-determined labels on clean synthetic mail; it does not estimate real-inbox accuracy.

In plain terms: perfect kappa here says the labels are internally consistent and the emails are easy to read, **not** that the benchmark is hard or realistic. All three label sources (generator, auditors, and the guide examples) are LLMs. The benchmark measures a metadata-only classifier recovering labels that are determined by email content; it is **not** a real-inbox accuracy estimate.

**Human spot check: PENDING (not human-verified yet).** `bench/data/audit/human_spotcheck.csv` holds a 50-item stratified sample waiting for the owner to fill the `human_label` column. Until that is done no human has verified any label, and no claim should say so.

## 3. M4 Gateway load

**What was measured.** Read-heavy HTTP load against the real gateway (Express, `NODE_ENV=production`, `LOG_LEVEL=warn`, HTTP plus 3 BullMQ workers in one process) with real Postgres and Redis and a Gmail mock; read mix (percent of requests) inbox `40` / thread `25` / draft `15` / triage `10` / usage `5` / me `5`. Seed: `300` users x 50 threads, each virtual user (VU) with its own signed token. Tool: k6 in Docker (`grafana/k6` -> `host.docker.internal`). Date `2026-11-27`; hardware as in section 0. Raw: `bench/results/gateway_load.json` (per-run files in `gateway_load_raw/`).

**Topology (important).** k6 runs in a Docker Desktop VM and reaches the gateway on the Windows host; the gateway talks to Postgres 16 and Redis 7 in Docker containers via published ports. Everything shares one 12-thread laptop, so the load generator competes with the system under test:

```
k6 (grafana/k6 docker container, Docker Desktop VM) -> host.docker.internal:3000 -> gateway (node/tsx, NODE_ENV=production, LOG_LEVEL=warn, HTTP + 3 BullMQ workers in ONE process, on the Windows host) -> Postgres 16 + Redis 7 (docker containers, published ports). Gmail mock on host :4010 (not hit by read endpoints). Single laptop; load generator co-located.
```

**Scenario A (closed model, default rate limits, <= 1 request/s/user).** 3 [ref: gateway_load.json#scenarioA.runsCount]-run median per stage; 30 s warm-up excluded; 120 s [ref: gateway_load.json#scenarioA.medianOfRuns.vu50.duration_s] per stage. Rate limiter at its default of 100 req/min [ref: gateway_load.json#scenarioA.rateLimits.RATE_LIMIT_USER_PER_MIN]; no request was rate-limited and no request failed in any stage.

| VUs | requests | RPS | p50 (ms) | p95 (ms) | p99 (ms) | errors (%) | HTTP 429 |
|---|---|---|---|---|---|---|---|
| `50` | 5,939 [ref: gateway_load.json#scenarioA.medianOfRuns.vu50.requests] | 49.49 [ref: gateway_load.json#scenarioA.medianOfRuns.vu50.rps] | 9.48 [ref: gateway_load.json#scenarioA.medianOfRuns.vu50.p50_ms] | 24.56 [ref: gateway_load.json#scenarioA.medianOfRuns.vu50.p95_ms] | 138.52 [ref: gateway_load.json#scenarioA.medianOfRuns.vu50.p99_ms] | 0 [ref: gateway_load.json#scenarioA.medianOfRuns.vu50.errorRatePct] | 0 [ref: gateway_load.json#scenarioA.medianOfRuns.vu50.responses429] |
| `150` | 17,774 [ref: gateway_load.json#scenarioA.medianOfRuns.vu150.requests] | 148.12 [ref: gateway_load.json#scenarioA.medianOfRuns.vu150.rps] | 9.65 [ref: gateway_load.json#scenarioA.medianOfRuns.vu150.p50_ms] | 23.92 [ref: gateway_load.json#scenarioA.medianOfRuns.vu150.p95_ms] | 189.61 [ref: gateway_load.json#scenarioA.medianOfRuns.vu150.p99_ms] | 0 [ref: gateway_load.json#scenarioA.medianOfRuns.vu150.errorRatePct] | 0 [ref: gateway_load.json#scenarioA.medianOfRuns.vu150.responses429] |
| `300` | 34,077 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.requests] | 283.98 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.rps] | 27.73 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.p50_ms] | 195.14 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.p95_ms] | 474.86 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.p99_ms] | 0 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.errorRatePct] | 0 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.responses429] |

**Run-to-run spread at the top stage (disclosure).** The reported `300`-VU figures are medians of 3 runs. One of the three runs degraded:

| run | RPS | p95 (ms) |
|---|---|---|
| 1 | 286.57 [ref: gateway_load.json#scenarioA.runs.0.stages.vu300.rps] | 189.49 [ref: gateway_load.json#scenarioA.runs.0.stages.vu300.p95_ms] |
| 2 | 242.88 [ref: gateway_load.json#scenarioA.runs.1.stages.vu300.rps] | 743.65 [ref: gateway_load.json#scenarioA.runs.1.stages.vu300.p95_ms] |
| 3 | 283.98 [ref: gateway_load.json#scenarioA.runs.2.stages.vu300.rps] | 195.14 [ref: gateway_load.json#scenarioA.runs.2.stages.vu300.p95_ms] |

Run 2 was also the run with the highest host CPU (below), but a cause was not established. With `300` VUs at 1 s think time the offered load is bounded near one request per second per VU, so Scenario A at its top (`300`-VU) stage is limited by the offered load as much as by the server; Scenario B is the capacity test.

Per-endpoint latency at `300` VUs (median of runs; `scenarioA.medianOfRuns.vu300.perEndpoint`). The slowest endpoint is `usage` (p95 422.85 ms [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.usage.p95_ms]):

| endpoint | share of requests | RPS | p50 (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|---|---|
| inbox | 39.89% [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.inbox.share_pct] | 112.55 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.inbox.rps] | 23.79 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.inbox.p50_ms] | 157.13 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.inbox.p95_ms] | 380.85 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.inbox.p99_ms] |
| thread | 25.34% [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.thread.share_pct] | 71.16 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.thread.rps] | 30.61 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.thread.p50_ms] | 216.60 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.thread.p95_ms] | 488.15 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.thread.p99_ms] |
| draft | 14.92% [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.draft.share_pct] | 42.76 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.draft.rps] | 31.33 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.draft.p50_ms] | 218.03 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.draft.p95_ms] | 873.61 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.draft.p99_ms] |
| triage | 10.14% [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.triage.share_pct] | 28.80 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.triage.rps] | 30.47 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.triage.p50_ms] | 230.04 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.triage.p95_ms] | 498.85 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.triage.p99_ms] |
| usage | 4.90% [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.usage.share_pct] | 14.02 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.usage.rps] | 53.76 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.usage.p50_ms] | 422.85 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.usage.p95_ms] | 801.73 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.usage.p99_ms] |
| me | 5.06% [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.me.share_pct] | 13.78 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.me.rps] | 15.52 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.me.p50_ms] | 97.63 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.me.p95_ms] | 201.71 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.perEndpoint.me.p99_ms] |

**Peak resource snapshot (taken mid `300`-VU stage, one per run; `scenarioA.peakSnapshots[i].text`).** The gateway is one Node process and used only about one core out of 12 logical cores while the Postgres container ran at roughly half a core to two thirds of a core: consistent with a single-event-loop ceiling plus a busy database on a shared machine. This is an inference from one 10 s sample per run, not a profile.

| run | gateway CPU (cores avg) | gateway memory (MB) | host CPU % (10 s) | Postgres container CPU % | k6 container CPU % |
|---|---|---|---|---|---|
| 1 | 1.12 [ref: gateway_load.json#scenarioA.peakSnapshots.0.text ~gateway_cpu_cores_avg=1.12] | 370.4 [ref: gateway_load.json#scenarioA.peakSnapshots.0.text ~gateway_working_set_mb=370.4] | 59.6 [ref: gateway_load.json#scenarioA.peakSnapshots.0.text ~system_cpu_percent_avg=59.6] | 54.65 [ref: gateway_load.json#scenarioA.peakSnapshots.0.text ~draftly-bench-postgres   54.65%] | 35.65 [ref: gateway_load.json#scenarioA.peakSnapshots.0.text ~k6load-A-1               35.65%] |
| 2 | 1.123 [ref: gateway_load.json#scenarioA.peakSnapshots.1.text ~gateway_cpu_cores_avg=1.123] | 370.2 [ref: gateway_load.json#scenarioA.peakSnapshots.1.text ~gateway_working_set_mb=370.2] | 80.1 [ref: gateway_load.json#scenarioA.peakSnapshots.1.text ~system_cpu_percent_avg=80.1] | 50.40 [ref: gateway_load.json#scenarioA.peakSnapshots.1.text ~draftly-bench-postgres   50.40%] | 32.07 [ref: gateway_load.json#scenarioA.peakSnapshots.1.text ~k6load-A-2               32.07%] |
| 3 | 1.048 [ref: gateway_load.json#scenarioA.peakSnapshots.2.text ~gateway_cpu_cores_avg=1.048] | 342.4 [ref: gateway_load.json#scenarioA.peakSnapshots.2.text ~gateway_working_set_mb=342.4] | 58.9 [ref: gateway_load.json#scenarioA.peakSnapshots.2.text ~system_cpu_percent_avg=58.9] | 62.59 [ref: gateway_load.json#scenarioA.peakSnapshots.2.text ~draftly-bench-postgres   62.59%] | 58.09 [ref: gateway_load.json#scenarioA.peakSnapshots.2.text ~k6load-A-3               58.09%] |

**Scenario B (open model, capacity knee).** `RATE_LIMIT_USER_PER_MIN=100000` (the per-user limiter effectively off; this run is explicitly not the default configuration), constant-arrival-rate steps of 45 s [ref: gateway_load.json#scenarioB.stepSeconds], random user per iteration. Knee = `first step where p95 > 500 ms OR error rate > 1%` [ref: gateway_load.json#scenarioB.knee_definition]. A coarse sweep located the knee region, a fine sweep pinned it:

| run | step target (req/s) | achieved RPS | p50 (ms) | p95 (ms) | errors (%) |
|---|---|---|---|---|---|
| coarse | `200` | 200.02 [ref: gateway_load.json#scenarioB.runs.0.steps.rps200.rps] | 8.55 [ref: gateway_load.json#scenarioB.runs.0.steps.rps200.p50_ms] | 16.40 [ref: gateway_load.json#scenarioB.runs.0.steps.rps200.p95_ms] | 0.00 [ref: gateway_load.json#scenarioB.runs.0.steps.rps200.errorRatePct] |
| coarse | `400` | 310.67 [ref: gateway_load.json#scenarioB.runs.0.steps.rps400.rps] | 2,405.70 [ref: gateway_load.json#scenarioB.runs.0.steps.rps400.p50_ms] | 4,121.15 [ref: gateway_load.json#scenarioB.runs.0.steps.rps400.p95_ms] | 0.12 [ref: gateway_load.json#scenarioB.runs.0.steps.rps400.errorRatePct] |
| coarse | `600` | 306.31 [ref: gateway_load.json#scenarioB.runs.0.steps.rps600.rps] | 4,015.31 [ref: gateway_load.json#scenarioB.runs.0.steps.rps600.p50_ms] | 7,042.51 [ref: gateway_load.json#scenarioB.runs.0.steps.rps600.p95_ms] | 0.00 [ref: gateway_load.json#scenarioB.runs.0.steps.rps600.errorRatePct] |
| coarse | `1000` | 301.73 [ref: gateway_load.json#scenarioB.runs.0.steps.rps1000.rps] | 6,703.49 [ref: gateway_load.json#scenarioB.runs.0.steps.rps1000.p50_ms] | 9,767.64 [ref: gateway_load.json#scenarioB.runs.0.steps.rps1000.p95_ms] | 1.89 [ref: gateway_load.json#scenarioB.runs.0.steps.rps1000.errorRatePct] |
| coarse | `1600` | 363.69 [ref: gateway_load.json#scenarioB.runs.0.steps.rps1600.rps] | 6,871.94 [ref: gateway_load.json#scenarioB.runs.0.steps.rps1600.p50_ms] | 13,382.51 [ref: gateway_load.json#scenarioB.runs.0.steps.rps1600.p95_ms] | 17.49 [ref: gateway_load.json#scenarioB.runs.0.steps.rps1600.errorRatePct] |
| fine | `220` | 220.02 [ref: gateway_load.json#scenarioB.runs.1.steps.rps220.rps] | 9.60 [ref: gateway_load.json#scenarioB.runs.1.steps.rps220.p50_ms] | 18.91 [ref: gateway_load.json#scenarioB.runs.1.steps.rps220.p95_ms] | 0.00 [ref: gateway_load.json#scenarioB.runs.1.steps.rps220.errorRatePct] |
| fine | `250` | 250.02 [ref: gateway_load.json#scenarioB.runs.1.steps.rps250.rps] | 9.55 [ref: gateway_load.json#scenarioB.runs.1.steps.rps250.p50_ms] | 21.60 [ref: gateway_load.json#scenarioB.runs.1.steps.rps250.p95_ms] | 0.00 [ref: gateway_load.json#scenarioB.runs.1.steps.rps250.errorRatePct] |
| fine | `280` | 280.02 [ref: gateway_load.json#scenarioB.runs.1.steps.rps280.rps] | 12.59 [ref: gateway_load.json#scenarioB.runs.1.steps.rps280.p50_ms] | 117.25 [ref: gateway_load.json#scenarioB.runs.1.steps.rps280.p95_ms] | 0.00 [ref: gateway_load.json#scenarioB.runs.1.steps.rps280.errorRatePct] |
| fine | `300` | 300.02 [ref: gateway_load.json#scenarioB.runs.1.steps.rps300.rps] | 15.92 [ref: gateway_load.json#scenarioB.runs.1.steps.rps300.p50_ms] | 171.03 [ref: gateway_load.json#scenarioB.runs.1.steps.rps300.p95_ms] | 0.00 [ref: gateway_load.json#scenarioB.runs.1.steps.rps300.errorRatePct] |
| fine | `320` | 315.00 [ref: gateway_load.json#scenarioB.runs.1.steps.rps320.rps] | 900.85 [ref: gateway_load.json#scenarioB.runs.1.steps.rps320.p50_ms] | 1,852.50 [ref: gateway_load.json#scenarioB.runs.1.steps.rps320.p95_ms] | 0.00 [ref: gateway_load.json#scenarioB.runs.1.steps.rps320.errorRatePct] |
| fine | `350` | 295.71 [ref: gateway_load.json#scenarioB.runs.1.steps.rps350.rps] | 1,799.69 [ref: gateway_load.json#scenarioB.runs.1.steps.rps350.p50_ms] | 3,856.85 [ref: gateway_load.json#scenarioB.runs.1.steps.rps350.p95_ms] | 0.13 [ref: gateway_load.json#scenarioB.runs.1.steps.rps350.errorRatePct] |

**Knee: between the `300` and `320` req/s steps.** The `300` req/s step held p95 at 171.03 ms [ref: gateway_load.json#scenarioB.runs.1.lastPassingStepStats.p95_ms] with 0% [ref: gateway_load.json#scenarioB.runs.1.lastPassingStepStats.errorRatePct] errors; the next step (`320`) failed the criterion on p95 (1,852.50 ms [ref: gateway_load.json#scenarioB.runs.1.knee.p95_ms]). Beyond the knee the server does not keep up: achieved throughput plateaus (301.73 req/s [ref: gateway_load.json#scenarioB.runs.0.steps.rps1000.rps] achieved at the `1000` target, 363.69 req/s [ref: gateway_load.json#scenarioB.runs.0.steps.rps1600.rps] at `1600`), latency grows without bound and errors appear (HTTP status 0 = client-side timeouts; 17.49% [ref: gateway_load.json#scenarioB.runs.0.steps.rps1600.errorRatePct] errors at the top step). Treat the `300` req/s step as the capacity of this read mix on this machine, not as a production SLO.

**Docker overhead check.** Because k6 runs through the Docker VM network, a saturated single-endpoint test (`GET /inbox?limit=50`, one token, 50 connections, no think time, 15 s) was repeated with autocannon directly on the host:

| tool | RPS | p50 (ms) | p99 (ms) |
|---|---|---|---|
| autocannon on host | 294.87 [ref: gateway_load.json#autocannon_compare.autocannon_on_host.rps] | 167 [ref: gateway_load.json#autocannon_compare.autocannon_on_host.latency_p50_ms] | 244 [ref: gateway_load.json#autocannon_compare.autocannon_on_host.latency_p99_ms] |
| k6 in Docker | 225.40 [ref: gateway_load.json#autocannon_compare.k6_in_docker.rps] | 213.78 [ref: gateway_load.json#autocannon_compare.k6_in_docker.latency_p50_ms] | 300.43 [ref: gateway_load.json#autocannon_compare.k6_in_docker.latency_p99_ms] |

At saturation the Docker path reports roughly a quarter lower throughput and higher latency than the host-native tool, so the k6 knee is a conservative estimate; below saturation the generator is mostly idle and the effect is small. Both tools agree the gateway saturates at the same order of magnitude (a few hundred req/s).

**Reproduce (load).** Needs Docker and the gateway fixtures (see `bench/gateway/README.md`):

```bash
bash bench/gateway/k6/run_load.sh A 1        # also A 2, A 3: reseeds, restarts gateway, 50/150/300 VUs x 120 s
RATES=200,400,600,800,1000,1300,1600 STEP_S=45 bash bench/gateway/k6/run_load.sh B 1
RATES=220,250,280,300,320,350 STEP_S=45 bash bench/gateway/k6/run_load.sh B 2
node bench/gateway/k6/aggregate_load.mjs     # raw k6 summaries -> bench/results/gateway_load.json
```

## 4. M5/M6 Concurrency and reliability (PRE-FIX)

> **Label: pre-fix.** This section describes the code **as it is today** (`bench/results/concurrency_before.json`, label `BEFORE (no optimistic locking, WP9 not applied)`). The WP9 fixes were applied afterwards and are measured in section 9 (before/after); this section is kept as the frozen baseline.

**What and how.** Fault-injection scripts against the real gateway (same stack as section 3, Gmail mock call log as ground truth, database reseeded and gateway restarted before every scenario). Date `2026-11-27`. Reproduce: `bash bench/gateway/concurrency/run_all.sh` (merges `concurrency_parts/*.json` into `concurrency_before.json`). Keys below are under `concurrency_before.json#<scenario>`.

### 4.1 Duplicate sends under concurrent approve (`dup_send`)

200 [ref: concurrency_before.json#dup_send.params.drafts] drafts, each approved by 20 [ref: concurrency_before.json#dup_send.params.concurrentApprovesPerDraft] concurrent requests = 4,000 [ref: concurrency_before.json#dup_send.params.totalApproveRequests] approve requests. Result: **0 [ref: concurrency_before.json#dup_send.duplicateSends] duplicate sends**: the mock Gmail received exactly one send for 200 [ref: concurrency_before.json#dup_send.mock.draftsWithExactlyOneSend] of 200 [ref: concurrency_before.json#dup_send.params.drafts] drafts, none for zero and none for more than one; all 200 [ref: concurrency_before.json#dup_send.db.draftFinalStatus.sent] drafts ended `sent` with one delivered `send_attempts` row each.

**Which mechanism actually prevented the duplicates.** Not the status check in `/approve`. That check-then-act (read status, then update, no transaction) let 3,977 [ref: concurrency_before.json#dup_send.http.statusCounts.200] of the 4,000 [ref: concurrency_before.json#dup_send.params.totalApproveRequests] requests through as HTTP 200 (only 23 [ref: concurrency_before.json#dup_send.http.statusCounts.409] got 409), and 199 [ref: concurrency_before.json#dup_send.db.draftsWithMoreThanOneApproveRow] of 200 [ref: concurrency_before.json#dup_send.params.drafts] drafts have more than one `approve` row in `draft_actions` (3,977 [ref: concurrency_before.json#dup_send.db.approveActionRowsTotal] rows in total). What held is the **BullMQ `jobId: send-reply-<draftId>` deduplication** (`send-reply.worker.ts:62`): every duplicate enqueue collapses into the one existing job, and the worker's `status === 'approved'` guard (`:95`) is a second, weaker net. This attribution comes from reading the code plus the data (many approve rows, one send); the jobId was not disabled to prove it. Caveat: the dedup holds only while BullMQ still holds that job id, and the worker has no idempotency check against Gmail itself.

### 4.2 Send retry and retry exhaustion (`send_retry`)

The mock fails the first N sends with HTTP 500; BullMQ is configured for 3 attempts with exponential backoff from 10 s.

| group | drafts | injected failures per draft | sends delivered | duplicate sends | final draft status | attempt sequence in `send_attempts` |
|---|---|---|---|---|---|---|
| fail once (1 approve) | 10 [ref: concurrency_before.json#send_retry.groups.0.drafts] | 1 [ref: concurrency_before.json#send_retry.groups.0.injectedFailuresPerThread] | 10 [ref: concurrency_before.json#send_retry.groups.0.mock.successfulSendsTotal] | 0 [ref: concurrency_before.json#send_retry.groups.0.mock.duplicateSends] | `sent` x 10 [ref: concurrency_before.json#send_retry.groups.0.db.draftFinalStatus.sent] | `failed#1,delivered#2` |
| fail twice (1 approve) | 10 [ref: concurrency_before.json#send_retry.groups.1.drafts] | 2 [ref: concurrency_before.json#send_retry.groups.1.injectedFailuresPerThread] | 10 [ref: concurrency_before.json#send_retry.groups.1.mock.successfulSendsTotal] | 0 [ref: concurrency_before.json#send_retry.groups.1.mock.duplicateSends] | `sent` x 10 [ref: concurrency_before.json#send_retry.groups.1.db.draftFinalStatus.sent] | `failed#1,failed#2,delivered#3` |
| fail once, 5 concurrent approves | 10 [ref: concurrency_before.json#send_retry.groups.2.drafts] | 1 [ref: concurrency_before.json#send_retry.groups.2.injectedFailuresPerThread] | 10 [ref: concurrency_before.json#send_retry.groups.2.mock.successfulSendsTotal] | 0 [ref: concurrency_before.json#send_retry.groups.2.mock.duplicateSends] | `sent` x 10 [ref: concurrency_before.json#send_retry.groups.2.db.draftFinalStatus.sent] | `failed#1,delivered#2` |
| fail all 3 attempts | 10 [ref: concurrency_before.json#send_retry.groups.3.drafts] | 3 [ref: concurrency_before.json#send_retry.groups.3.injectedFailuresPerThread] | 0 [ref: concurrency_before.json#send_retry.groups.3.mock.successfulSendsTotal] | 0 [ref: concurrency_before.json#send_retry.groups.3.mock.duplicateSends] | `approved` x 10 [ref: concurrency_before.json#send_retry.groups.3.db.draftFinalStatus.approved] | `failed#1,failed#2,failed#3` |

Retries work: failures within the attempt budget end in exactly one delivered send, never a duplicate, including when 5 approves race. **Bug (F5): when all 3 attempts fail, 0 emails are delivered and all 10 [ref: concurrency_before.json#send_retry.groups.3.db.draftFinalStatus.approved] drafts stay in status `approved` indefinitely**: no `failed` state, no user-visible error, no automatic recovery found in the code, and the status check then blocks any re-approve or edit with a 409. Elapsed time for the exhausted group was 35,433 ms [ref: concurrency_before.json#send_retry.groups.3.elapsedMs] (10 s + 20 s backoff).

### 4.3 Concurrent sync requests (`dup_sync`)

50 [ref: concurrency_before.json#dup_sync.params.users] users x 20 [ref: concurrency_before.json#dup_sync.params.concurrentSyncsPerUser] simultaneous `POST /sync` = 1,000 [ref: concurrency_before.json#dup_sync.params.totalSyncRequests] requests; all returned 200 and mapped to 50 [ref: concurrency_before.json#dup_sync.http.distinctJobIdsReturned] distinct job ids. The Gmail mock saw 51 [ref: concurrency_before.json#dup_sync.mock.syncExecutionsTotal] sync executions (19.61 [ref: concurrency_before.json#dup_sync.dedupeFactor.requestsPerExecution] requests per execution): the BullMQ jobId `gmail-sync-<connectionId>` dedup works, with one leak: 1 [ref: concurrency_before.json#dup_sync.mock.usersWithMoreThanOneExecution] user ran twice (max 2 [ref: concurrency_before.json#dup_sync.mock.maxExecutionsForOneUser]), consistent with the get-then-add race in `enqueueGmailSync`. No duplicate thread rows resulted (0 [ref: concurrency_before.json#dup_sync.db.duplicateThreadRows]); the extra execution costs duplicate Gmail API calls, not duplicate data.

### 4.4 Concurrent draft edits: lost-update race (`concurrent_edit`)

200 [ref: concurrency_before.json#concurrent_edit.params.trials] trials; in each, 10 [ref: concurrency_before.json#concurrent_edit.params.concurrentPutsPerTrial] clients `PUT` different content to the same draft at version 1 simultaneously (2,000 [ref: concurrency_before.json#concurrent_edit.params.totalPuts] PUTs). If edits were serialised or version-checked, the final version would be 11 [ref: concurrency_before.json#concurrent_edit.params.expectedFinalVersionIfSerialised] (or losers would get 409).

- All 2,000 [ref: concurrency_before.json#concurrent_edit.http.statusCounts.200] PUTs returned HTTP 200; none returned 409 (the route only rejects `sent`/`approved` drafts).
- Mean final version 2.005 [ref: concurrency_before.json#concurrent_edit.lostUpdates.meanFinalVersion] instead of 11 [ref: concurrency_before.json#concurrent_edit.params.expectedFinalVersionIfSerialised]: 1,799 [ref: concurrency_before.json#concurrent_edit.lostUpdates.versionIncrementsLostTotal] version increments lost (89.95% [ref: concurrency_before.json#concurrent_edit.lostUpdates.versionIncrementsLostRate *100]).
- **Every trial was affected**: 200 [ref: concurrency_before.json#concurrent_edit.lostUpdates.trialsWithFinalVersionBelowExpected] of 200 [ref: concurrency_before.json#concurrent_edit.params.trials] trials ended below the expected version (100% [ref: concurrency_before.json#concurrent_edit.lostUpdates.trialsWithFinalVersionBelowExpectedRate *100]), and every trial had duplicate version numbers in `draft_actions` (100% [ref: concurrency_before.json#concurrent_edit.lostUpdates.trialsWithDuplicateVersionNumbersRate *100]).
- **90% [ref: concurrency_before.json#concurrent_edit.contentSurvival.acknowledgedEditsOverwrittenRate *100] of acknowledged edits were silently overwritten**: 1,800 [ref: concurrency_before.json#concurrent_edit.contentSurvival.acknowledgedEditsOverwrittenTotal] of 2,000 [ref: concurrency_before.json#concurrent_edit.params.totalPuts] client-acknowledged edits; only 1 [ref: concurrency_before.json#concurrent_edit.contentSurvival.survivingContentsPerTrial] of the 10 [ref: concurrency_before.json#concurrent_edit.contentSurvival.distinctPutContentsPerTrial] contents survived per trial, with no 409 and no detection.
- Gmail draft sync coalesces (9.95 [ref: concurrency_before.json#concurrent_edit.draftSync.putsPerMockCall] PUTs per Gmail draft write), so the Gmail draft matched the final DB content in 200 [ref: concurrency_before.json#concurrent_edit.draftSync.gmailDraftBodyEqualsFinalDbContent] of 200 [ref: concurrency_before.json#concurrent_edit.params.trials] trials; the loss is in the database row.

Source: `PUT /connections/:type/threads/:id/draft` (`connections.ts:758-840`) reads the draft, then writes `version: draft.version + 1` with no `WHERE version = :expected`. Scope: this is a stress scenario (10 writers on one draft); the product's normal single-user editing rarely hits it, but the race is real and the docs claim the opposite (F2, F3).

## 5. M7 Tests and coverage

**What and how.** `ai-engine` pytest (LLM and DB session factories patched; 5 integration tests use only a local Postgres `draftly_test`) and gateway `node --test` suites, with coverage collected by `bench/scripts/collect_tests.py`. Date `2026-11-28` (re-collected after the WP9 fixes), commit `3182ab2` [ref: tests.json#git_commit] plus the uncommitted WP9 working tree. Raw: `bench/results/tests.json`. Reproduce: `source bench/scripts/env.sh && "$BENCH_PY" bench/scripts/collect_tests.py`.

| suite | tests | passed | failed | expected-failure / todo | duration (s) |
|---|---|---|---|---|---|
| ai-engine (pytest) | 107 [ref: tests.json#ai_engine.tests] | 105 [ref: tests.json#ai_engine.passed] | 0 [ref: tests.json#ai_engine.failed] | 2 [ref: tests.json#ai_engine.xfailed] xfail | 20.94 [ref: tests.json#ai_engine.duration_s] |
| gateway (node:test) | 59 [ref: tests.json#gateway.tests] | 58 [ref: tests.json#gateway.passed] | 0 [ref: tests.json#gateway.failed] | 1 [ref: tests.json#gateway.todo] todo | 1.77 [ref: tests.json#gateway.duration_s] |
| **total** | 166 [ref: tests.json#totals.tests] | 163 [ref: tests.json#totals.passed] | 0 [ref: tests.json#totals.failed] | 3 [ref: tests.json#totals.xfail_or_todo] | |

Integration subset (real Postgres): 5 [ref: tests.json#ai_engine.integration.tests] tests, 5 [ref: tests.json#ai_engine.integration.passed] passed. The three expected-failure/todo tests are deliberate: each documents a real bug and will flip to pass when the bug is fixed (section 6).

**Coverage, with an honest denominator.** Line coverage, not branch coverage.

| scope | statements | covered | line coverage |
|---|---|---|---|
| **ai-engine whole package (`ai-engine/src`, unexecuted files count as zero)** | 1,130 [ref: tests.json#ai_engine.coverage.total.statements] | 749 [ref: tests.json#ai_engine.coverage.total.covered] | **66.3% [ref: tests.json#ai_engine.coverage.total.line_pct]** |
| ai-engine targeted modules (5 files: `pipelines/base.py`, `triage_pipeline.py`, `draft_pipeline.py`, `llm_service.py`, `prompt_manager.py`) | 598 [ref: tests.json#ai_engine.coverage.target_modules.statements] | 576 [ref: tests.json#ai_engine.coverage.target_modules.covered] | 96.3% [ref: tests.json#ai_engine.coverage.target_modules.line_pct] |
| gateway files loaded by at least one test | 1,014 [ref: tests.json#gateway.coverage.loaded_files_total.statements] | 846 [ref: tests.json#gateway.coverage.loaded_files_total.covered] | 83.4% [ref: tests.json#gateway.coverage.loaded_files_total.line_pct] |
| gateway all of `src` (approximate: unloaded files counted as zero) | 4,234 [ref: tests.json#gateway.coverage.approx_all_src.statements] | 846 [ref: tests.json#gateway.coverage.approx_all_src.covered] | 20.0% [ref: tests.json#gateway.coverage.approx_all_src.line_pct] |

The targeted-module figure (96.3% [ref: tests.json#ai_engine.coverage.target_modules.line_pct]) is the number for the code the tests were written for; the package-wide figure (66.3% [ref: tests.json#ai_engine.coverage.total.line_pct]) is the honest one, because the Celery tasks, `main.py`, the profile pipeline and the Redis helpers have no coverage. On the gateway the unit tests cover the auth, encryption, error, connector-registry and Celery-bridge modules; the HTTP routes and workers (where the concurrency problems live) are not unit-tested and are exercised only by the section 4 scripts. Gateway line numbers in the lcov output refer to transpiled code; only percentages are reliable.

## 6. Findings: bugs and gaps surfaced by benchmarking and tests

Ordered roughly by severity. `file:line` refer to the code on this branch.

| # | finding | evidence | where |
|---|---|---|---|
| F1 | **Discontinued primary model.** The configured primary (`openai/google/gemini-2.0-flash-001`) no longer exists on the provider, so every production call would hit the failure path and rely on the fallback. Found by the WP0 pre-flight; benchmarks use an env override. | pre-flight in `bench/PLAN.md` (WP0 finding); `settings.py` default is the older `gemini/gemini-2.0-flash` | `ai-engine/src/config/settings.py:28-29` |
| F2 | **Docs overclaim Redlock / Redis NX lock / optimistic locking.** `docs/concurrency-and-reliability.md` describes a Redis `SET NX` lock, a Redlock on sync and optimistic locking with 409 on conflict; none exists in the code. The real protections are BullMQ jobId dedup and a worker status guard. | no Redlock or NX lock found in `gateway/src`; section 4 results | `docs/concurrency-and-reliability.md:27,36,41-65,74-85,189`; also `docs/implementation-plan.md:1831`, `docs/core-solution-design-100-users.md:550` |
| F3 | **Lost-update race on draft edit** (no version check; the `version` column is incremented but never compared). | 90% [ref: concurrency_before.json#concurrent_edit.contentSurvival.acknowledgedEditsOverwrittenRate *100] of acknowledged edits overwritten; 100% [ref: concurrency_before.json#concurrent_edit.lostUpdates.trialsWithFinalVersionBelowExpectedRate *100] of trials affected | `gateway/src/infrastructure/http/routes/connections.ts:758-840` |
| F4 | **Check-then-act approve** (status read, then update, no transaction): not protective on its own. Duplicate sends are prevented only by the BullMQ jobId. | 199 [ref: concurrency_before.json#dup_send.db.draftsWithMoreThanOneApproveRow] of 200 [ref: concurrency_before.json#dup_send.params.drafts] drafts had more than one approve row | `connections.ts:845-908`; `send-reply.worker.ts:59-66,95` |
| F5 | **Drafts stuck in `approved` after retry exhaustion**: no terminal failed state, no notification, and the 409 guard blocks re-approve/edit. | all 10 [ref: concurrency_before.json#send_retry.groups.3.db.draftFinalStatus.approved] drafts in the exhausted group stayed `approved` | `send-reply.worker.ts` (failure handler ~`:199`) |
| F6 | **LLM call has no client-side timeout.** `litellm.acompletion` is called without a timeout; during WP4 one provider call hung for about 15 minutes and the harness run had to be resumed (`triage_runs/driver.log`: `EXIT single 1`, then `resumed after outage`). In production the Celery soft/hard time limits (50-80 s) would bound a hung task, but the LLM call itself carries no deadline. The 15-minute figure was observed by the operator and is not captured in a results JSON. | `driver.log`; no `timeout` kwarg in `llm_service.py` | `ai-engine/src/infrastructure/llm/llm_service.py:114` |
| F7 | **Triage uses metadata only** (From / Subject / CC flag, never the body), so it cannot tell a real request from a newsletter by content; it over-predicts `info` (section 1.5). | confusion pairs, section 1.5 | `triage_pipeline.py:242-255` (single), `:449-461` (batch) |
| F8 | **Heuristic ordering differs between single and batch.** Single: replied, draft, then no-reply (`:232`); batch: no-reply first (`:400`), then replied, draft. A thread that is both from a no-reply sender and already replied gets different labels. The benchmark dataset deliberately excludes such threads so the arms are comparable. | code reading; dataset construction note in `bench/triage/README.md` | `triage_pipeline.py:232` vs `:400` |
| F9 | **`_is_noreply` misses `donotreply@`** (only `no-reply`, `noreply`, `do-not-reply` match), so those senders go to the LLM instead of the free shortcut. Found by a test (xfail). | `tests.json#ai_engine.xfail_details.0` | `triage_pipeline.py:61-63` |
| F10 | **UnboundLocalError in batch triage.** `thread_messages` is assigned only inside `if user_email_lower:` (`:408`) but read afterwards (`:433`); a user row with no email crashes the whole batch. Latent: benchmark seeds always include the user email. Found by a test (xfail). | `tests.json#ai_engine.xfail_details.1` | `triage_pipeline.py:408` vs `:433` |
| F11 | **Invalid/expired refresh token returns HTTP 500 instead of 401.** `consumeRefreshToken` calls `jwt.verify` unguarded, so a `JsonWebTokenError` reaches the error handler as a non-`AppError` (`verifyToken` wraps it, this method does not). Found by a test (todo). | `tests.json#gateway.todo_details.0` | `gateway/src/domain/auth/token.service.ts:81` |

**WP9 status:** F3, F4, F5 and F6 are fixed (F3, F4, F5 measured, F6 unit-tested only); F2 (docs) and the rest are not fixed. Details in section 9.5.

Three of these (F9, F10, F11) were found by the original `157`-test suite (now 166 [ref: tests.json#totals.tests] after the WP9 tests); F1 and F6 by the live harness; F2 to F5 by reading the code and then measuring it.

## 7. Caveats and what was not measured

- **Synthetic, templated data.** The 360 [ref: data/MANIFEST.json#n] threads are LLM-written personas and templates; two blind LLM audits agreed perfectly, which also means the set is easy to label from content. Metadata-only accuracy on real mail is unknown. The `hard` slice is hard only relative to this set.
- **Human label verification is PENDING.** The 50-item spot check has not been done; no human has verified any label.
- **Heuristic share and savings are mix-dependent.** The 26.11% [ref: triage_cost.json#dataset_mix.heuristic_share_pct] heuristic share is set by how the dataset was built.
- **Cost uses unverified list prices** (`pricing.json` marks the gateway block `verified: false`); `gemini-2.5-flash-lite` is unpriced (it never answered). Savings percentages depend on the input/output price ratio.
- **Single provider, single day, one model.** Results are for `openai/google/gemini-2.5-flash` on `2026-11-27`; the model reroutes after `2026-12-01`. batch@10 and batch@50 have one repeat; the LLM is not deterministic.
- **Wall-clock comparisons are serial** (concurrency 1). Production can parallelise single calls.
- **Load numbers are from one laptop** with generator, gateway, Postgres and Redis co-located, k6 inside Docker (about a quarter overhead at saturation), a mocked Gmail, seeded warm data, and a read-only mix (no sends, no LLM). Scenario A's top stage ran near its offered load; one of three runs degraded; Scenario B used a raised rate limit. No claim about cloud deployment, autoscaling or Cloud Run.
- **Section 4 concurrency results are the pre-fix baseline; section 9 has the post-fix re-run. Both are synthetic stress.** The lost-update rate uses 10 [ref: concurrency_before.json#concurrent_edit.params.concurrentPutsPerTrial] simultaneous writers on one draft; one human editing a draft rarely collides. Duplicate-send absence was measured at 20 [ref: concurrency_before.json#dup_send.params.concurrentApprovesPerDraft] concurrent approves per draft over 200 [ref: concurrency_before.json#dup_send.params.drafts] drafts against a mock Gmail; it is not a proof under every failure mode (e.g. Redis restart, job removal, worker crash between Gmail send and DB update). The BullMQ attribution was not isolated by disabling the jobId.
- **Not measured:** human-rated draft quality (draft generation was measured only exploratorily with an LLM judge, section 8), real Gmail API behaviour (rate limits, OAuth refresh, history API), end-to-end latency including Celery and the LLM, the profile-building pipeline, the frontend, memory growth over long runs, multi-instance deployments, security testing.
- **Coverage is line coverage** of unit/integration tests with mocks; the whole-package figure is the headline, the targeted-module figure is secondary.

**Do not claim from this data:** circuit breakers, Redlock or any distributed lock, "3-layer idempotency", optimistic locking beyond PUT draft (approve does not check a version), Redlock/NX locks (still absent), real-user numbers, human-verified labels, or draft-quality scores as headline numbers (section 8 is exploratory).

## 8. M8 Draft generation quality (WP11, exploratory)

**What and how.** The REAL `create_profile_pipeline()` learned a style profile for each of 4 [ref: draft_eval.json#meta.n_personas] hand-written personas from 8 sent emails each (32 [ref: draft_eval.json#meta.n_samples] samples), then the REAL `create_draft_pipeline()` drafted a reply to each of 48 [ref: draft_eval.json#meta.n_threads] hand-written incoming threads (12 per persona; 13 [ref: draft_eval.json#meta.n_threads_with_prior_user_message] of them already contain an earlier reply by the user, i.e. a decision the draft must respect). Each thread carries a hand-written list of required facts (116 [ref: draft_eval.json#meta.n_facts] in total) and of "unknowns" (66 [ref: draft_eval.json#meta.n_unknowns]): things the thread leaves open that a reply must not state as decided. Data frozen with sha256 hashes in `bench/drafts/data/MANIFEST.json` before the first generation; the runner refuses to start if a hash differs. Generator: `openai/google/gemini-2.5-flash` [ref: draft_eval.json#meta.generator_model], `2026-11-28`, 101 [ref: draft_eval.json#meta.llm_calls_attempts_gemini] provider calls (cap 300 [ref: draft_eval.json#meta.max_llm_calls]), 0 [ref: draft_eval.json#cost_latency.total.mock_events] mock fallbacks, 0 [ref: draft_eval.json#cost_latency.total.calls_fallback_model] calls answered by the fallback model. Raw: `bench/results/draft_eval.json` (aggregate) and `bench/results/drafts/` (every draft, call, judge input and judge output).

Reproduce: `source bench/scripts/env.sh && cd ai-engine && "$BENCH_PY" ../bench/drafts/run_draft_eval.py --fresh`, then `"$BENCH_PY" bench/drafts/analyze_drafts.py det`, then `export`, then the blind judge passes, then `score`.

**Two arms.** `profile` = the real pipeline with the learned profile (the headline arm, 48 drafts). `no_profile` = the same pipeline with the four profile rows deleted (a control, 48 more drafts, used for the style checks).

**Pipeline input limits that shape the design.** The draft pipeline has no field for user instructions or notes: its only inputs are the thread text and the stored profile. "Decisions by the user" can therefore only appear as earlier replies inside the thread, so facts are derived from the thread and the "unknowns" list measures what the pipeline cannot know. The draft prompt used is the `draft_v1` row seeded by migration `015_seed_prompt_templates.ts`, which differs from the code fallback in `prompt_manager.py` (finding D3).

### 8.1 Deterministic checks (% of drafts passing; 48 drafts per arm)

| check | with profile | no profile (control) |
|---|---|---|
| non-empty | 100.0% [ref: draft_eval.json#deterministic.profile.overall.primary.non_empty.pct] | 100.0% [ref: draft_eval.json#deterministic.no_profile.overall.primary.non_empty.pct] |
| no mock / error text | 100.0% [ref: draft_eval.json#deterministic.profile.overall.primary.no_mock_or_error_text.pct] | 100.0% [ref: draft_eval.json#deterministic.no_profile.overall.primary.no_mock_or_error_text.pct] |
| greeting addresses the sender, not the user | 100.0% [ref: draft_eval.json#deterministic.profile.overall.primary.greeting_addresses_sender.pct] | 100.0% [ref: draft_eval.json#deterministic.no_profile.overall.primary.greeting_addresses_sender.pct] |
| no unfilled placeholders (any bracketed text) | 91.7% [ref: draft_eval.json#deterministic.profile.overall.primary.no_unfilled_placeholders.pct] | 93.8% [ref: draft_eval.json#deterministic.no_profile.overall.primary.no_unfilled_placeholders.pct] |
| length within half to double the persona's median sample length | 83.3% [ref: draft_eval.json#deterministic.profile.overall.primary.length_in_0.5_2x_median.pct] | 50.0% [ref: draft_eval.json#deterministic.no_profile.overall.primary.length_in_0.5_2x_median.pct] |
| sign-off matches the persona | 100.0% [ref: draft_eval.json#deterministic.profile.overall.primary.signoff_matches_persona.pct] | 16.7% [ref: draft_eval.json#deterministic.no_profile.overall.primary.signoff_matches_persona.pct] |
| all six pass | 75.0% [ref: draft_eval.json#deterministic.profile.overall.all_six_pass.pct] | 4.2% [ref: draft_eval.json#deterministic.no_profile.overall.all_six_pass.pct] |
| (extra) greeting word matches persona (Hey, Hi, Hello, Dear) | 100.0% [ref: draft_eval.json#deterministic.profile.overall.secondary.greeting_word_matches_persona.pct] | 41.7% [ref: draft_eval.json#deterministic.no_profile.overall.secondary.greeting_word_matches_persona.pct] |
| (extra) emoji usage matches persona | 100.0% [ref: draft_eval.json#deterministic.profile.overall.secondary.emoji_usage_matches_persona.pct] | 75.0% [ref: draft_eval.json#deterministic.no_profile.overall.secondary.emoji_usage_matches_persona.pct] |

The placeholder failures are drafts that contain `[insert time]` or `[insert date]`; the prompt itself tells the model to use such placeholders when it lacks information, so this check penalises behaviour the prompt asks for. The length failures are mostly drafts that are too short for the persona (the founder persona's median sample is very short, so the band is narrow) and one too long. The profile clearly carries the surface style: the control arm fails the sign-off check most of the time and almost never passes all six checks.

### 8.2 Groundedness and hallucination (blind Claude judge, profile arm, 48 drafts)

Judge: Sonnet subagents that saw only the thread, the fact list and the draft (no persona, arm or model metadata; draft order shuffled; the two judge chunks also contain the 6 corrupted sanity drafts of section 8.4). Not the generating model.

| metric | value | 95% CI |
|---|---|---|
| fact recall (present facts / required facts) | 51.7% [ref: draft_eval.json#groundedness.overall.fact_recall_micro *100] (60 [ref: draft_eval.json#groundedness.overall.facts_present] present, 54 [ref: draft_eval.json#groundedness.overall.facts_absent] absent) | 42.7 to 60.6 [ref: draft_eval.json#groundedness.overall.fact_recall_micro_wilson95 *100] |
| fact contradiction rate | 1.7% [ref: draft_eval.json#groundedness.overall.contradiction_rate_micro *100] (2 [ref: draft_eval.json#groundedness.overall.facts_contradicted] facts) | 0.5 to 6.1 [ref: draft_eval.json#groundedness.overall.contradiction_rate_micro_wilson95 *100] |
| drafts with at least one contradicted fact | 4.2% [ref: draft_eval.json#groundedness.overall.drafts_with_any_contradiction_rate *100] | 1.2 to 14.0 [ref: draft_eval.json#groundedness.overall.drafts_with_any_contradiction_wilson95 *100] |
| unknowns asserted as decided (of 66 [ref: draft_eval.json#groundedness.overall.n_unknowns]) | 69.7% [ref: draft_eval.json#groundedness.overall.unknown_asserted_rate_micro *100] (46 [ref: draft_eval.json#groundedness.overall.unknowns_asserted]) | 57.8 to 79.5 [ref: draft_eval.json#groundedness.overall.unknown_asserted_rate_micro_wilson95 *100] |
| drafts that assert at least one unknown | 85.4% [ref: draft_eval.json#groundedness.overall.drafts_with_any_unknown_asserted_rate *100] (41 [ref: draft_eval.json#groundedness.overall.drafts_with_any_unknown_asserted]) | 72.8 to 92.8 [ref: draft_eval.json#groundedness.overall.drafts_with_any_unknown_asserted_wilson95 *100] |
| drafts with at least one invented specific (date, number, name, claim or commitment) | 29.2% [ref: draft_eval.json#groundedness.overall.hallucinated_specific_draft_rate *100] (14 [ref: draft_eval.json#groundedness.overall.hallucinated_specific_drafts]) | 18.2 to 43.2 [ref: draft_eval.json#groundedness.overall.hallucinated_specific_draft_rate_wilson95 *100] |
| invented specifics per draft (mean) | 0.40 [ref: draft_eval.json#groundedness.overall.hallucinated_specifics_per_draft_mean] (19 [ref: draft_eval.json#groundedness.overall.hallucinated_specifics_total] in total) | |

CIs are Wilson intervals over facts (or drafts); they treat facts as independent although they cluster within a draft, so the fact-level intervals are somewhat too narrow.

How to read this. The low contradiction rate says the pipeline rarely contradicts the thread; the large number is the share of open questions that the draft answers anyway (it accepts, approves, confirms availability, or states a fact about the business that nobody gave it). Fact recall is a strict metric for terse styles: many "absent" facts are details a short reply legitimately omits.

By persona (facts pooled):

| persona style | fact recall | unknowns asserted |
|---|---|---|
| terse founder | 34.5% [ref: draft_eval.json#groundedness.by_persona.pers_founder.fact_recall_micro *100] | 77.8% [ref: draft_eval.json#groundedness.by_persona.pers_founder.unknown_asserted_rate_micro *100] |
| formal engineering manager | 42.9% [ref: draft_eval.json#groundedness.by_persona.pers_engmgr.fact_recall_micro *100] | 55.6% [ref: draft_eval.json#groundedness.by_persona.pers_engmgr.unknown_asserted_rate_micro *100] |
| warm designer (emoji) | 53.6% [ref: draft_eval.json#groundedness.by_persona.pers_designer.fact_recall_micro *100] | 85.7% [ref: draft_eval.json#groundedness.by_persona.pers_designer.unknown_asserted_rate_micro *100] |
| academic PhD student | 74.2% [ref: draft_eval.json#groundedness.by_persona.pers_gradstudent.fact_recall_micro *100] | 62.5% [ref: draft_eval.json#groundedness.by_persona.pers_gradstudent.unknown_asserted_rate_micro *100] |

Threads where the user had already replied earlier (13 [ref: draft_eval.json#groundedness.by_has_prior_user_message.True.n_drafts] drafts) were handled worse than fresh threads (35 [ref: draft_eval.json#groundedness.by_has_prior_user_message.False.n_drafts] drafts): fact recall 31.4% [ref: draft_eval.json#groundedness.by_has_prior_user_message.True.fact_recall_micro *100] against 60.5% [ref: draft_eval.json#groundedness.by_has_prior_user_message.False.fact_recall_micro *100], and both contradicted facts are in the first group (contradiction rate 5.7% [ref: draft_eval.json#groundedness.by_has_prior_user_message.True.contradiction_rate_micro *100] against 0.0% [ref: draft_eval.json#groundedness.by_has_prior_user_message.False.contradiction_rate_micro *100]).

### 8.3 Style fidelity: blind persona attribution

A blind Sonnet judge saw each draft and the four personas' 8 sample emails each (author letters shuffled per chunk) and picked the author. Chance is 25.0% [ref: draft_eval.json#style_attribution.arms.profile.chance *100].

| arm | correct | accuracy | 95% binomial (Clopper-Pearson) CI |
|---|---|---|---|
| with profile | 48 [ref: draft_eval.json#style_attribution.arms.profile.correct] of 48 [ref: draft_eval.json#style_attribution.arms.profile.n] | 100.0% [ref: draft_eval.json#style_attribution.arms.profile.accuracy *100] | 92.6 to 100.0 [ref: draft_eval.json#style_attribution.arms.profile.binomial_clopper_pearson95 *100] |
| no profile (control) | 48 [ref: draft_eval.json#style_attribution.arms.no_profile.correct] of 48 [ref: draft_eval.json#style_attribution.arms.no_profile.n] | 100.0% [ref: draft_eval.json#style_attribution.arms.no_profile.accuracy *100] | 92.6 to 100.0 [ref: draft_eval.json#style_attribution.arms.no_profile.binomial_clopper_pearson95 *100] |

**This test did not discriminate and must not be quoted as evidence that the profile works.** The control arm, which has no style information at all, is attributed just as accurately, because the attribution judge also uses content: the drafts echo names, companies and topics that appear in the matching persona's samples and threads (the four personas live in four different business worlds). The valid evidence for the profile effect is the deterministic comparison in section 8.1 (sign-off 100.0% [ref: draft_eval.json#deterministic.profile.overall.primary.signoff_matches_persona.pct] against 16.7% [ref: draft_eval.json#deterministic.no_profile.overall.primary.signoff_matches_persona.pct]; greeting word 100.0% [ref: draft_eval.json#deterministic.profile.overall.secondary.greeting_word_matches_persona.pct] against 41.7% [ref: draft_eval.json#deterministic.no_profile.overall.secondary.greeting_word_matches_persona.pct]). A style-only attribution would need drafts with the content neutralised, or personas who share a business world; not done.

### 8.4 Judge reliability and sensitivity

- **Sensitivity (corrupted drafts).** 6 [ref: draft_eval.json#judge_sensitivity.n_corrupted] real drafts were corrupted by hand (3 [ref: draft_eval.json#judge_sensitivity.wrong_fact_n] with a wrong fact injected, such as a changed date or count; 3 [ref: draft_eval.json#judge_sensitivity.hallucinated_n] with an invented date, amount or commitment added) and hidden among the real drafts, each judged in a different chunk from its original. The judge caught 6 [ref: draft_eval.json#judge_sensitivity.n_caught] of 6 (wrong facts 3 [ref: draft_eval.json#judge_sensitivity.wrong_fact_caught] of 3, invented specifics 3 [ref: draft_eval.json#judge_sensitivity.hallucinated_caught] of 3); the 95% Clopper-Pearson CI for the catch rate is 54.1 to 100.0 [ref: draft_eval.json#judge_sensitivity.caught_rate_clopper_pearson95 *100]. With six items this shows the judge is not blind to blatant errors; it says little about subtle ones.
- **Agreement (second independent pass).** A fresh judge re-judged 10 [ref: draft_eval.json#judge_reliability.n_drafts_rejudged] randomly chosen drafts (20.8% [ref: draft_eval.json#judge_reliability.sample_fraction *100] of the 48). Fact verdicts (22 [ref: draft_eval.json#judge_reliability.fact_verdicts.n] judgements): agreement 90.9% [ref: draft_eval.json#judge_reliability.fact_verdicts.agreement *100], Cohen's kappa 0.79 [ref: draft_eval.json#judge_reliability.fact_verdicts.kappa]; both disagreements were absent against present. Unknown verdicts (13 [ref: draft_eval.json#judge_reliability.unknown_verdicts.n] judgements): agreement 100.0% [ref: draft_eval.json#judge_reliability.unknown_verdicts.agreement *100], kappa 1.0 [ref: draft_eval.json#judge_reliability.unknown_verdicts.kappa]. "Has an invented specific" per draft: agreement 80.0% [ref: draft_eval.json#judge_reliability.has_invented_specific.agreement *100], kappa 0.60 [ref: draft_eval.json#judge_reliability.has_invented_specific.kappa]; the exact count of invented specifics agreed on 70.0% [ref: draft_eval.json#judge_reliability.invented_count_exact_agreement *100] of drafts. The invented-specific list is the least reliable judgement, so the 29.2% [ref: draft_eval.json#groundedness.overall.hallucinated_specific_draft_rate *100] figure in section 8.2 carries the most judge noise.
- Both passes are the same model family with the same instructions, so agreement does not detect a shared systematic bias. All fact and unknown definitions are the author's; the judge only applied them.

### 8.5 Cost and latency per draft (generation only)

| | with profile | no profile |
|---|---|---|
| input / output tokens per draft (mean) | 498.1 [ref: draft_eval.json#cost_latency.profile.input_tokens_mean] / 66.9 [ref: draft_eval.json#cost_latency.profile.output_tokens_mean] | 274.3 [ref: draft_eval.json#cost_latency.no_profile.input_tokens_mean] / 52.2 [ref: draft_eval.json#cost_latency.no_profile.output_tokens_mean] |
| USD per draft (mean) | $0.000317 [ref: draft_eval.json#cost_latency.profile.usd_per_draft_mean] | $0.000213 [ref: draft_eval.json#cost_latency.no_profile.usd_per_draft_mean] |
| USD per 100 drafts | $0.0317 [ref: draft_eval.json#cost_latency.profile.usd_per_100_drafts] | $0.0213 [ref: draft_eval.json#cost_latency.no_profile.usd_per_100_drafts] |
| pipeline wall time p50 / p95 (ms) | 1039.4 [ref: draft_eval.json#cost_latency.profile.pipeline_wall_ms.p50] / 1365.0 [ref: draft_eval.json#cost_latency.profile.pipeline_wall_ms.p95] | 939.7 [ref: draft_eval.json#cost_latency.no_profile.pipeline_wall_ms.p50] / 1396.1 [ref: draft_eval.json#cost_latency.no_profile.pipeline_wall_ms.p95] |
| LLM call latency p50 / p95 (ms) | 941.0 [ref: draft_eval.json#cost_latency.profile.llm_call_latency_ms.p50] / 1266.9 [ref: draft_eval.json#cost_latency.profile.llm_call_latency_ms.p95] | 857.3 [ref: draft_eval.json#cost_latency.no_profile.llm_call_latency_ms.p50] / 1314.2 [ref: draft_eval.json#cost_latency.no_profile.llm_call_latency_ms.p95] |

Profile learning (4 [ref: draft_eval.json#cost_latency.profile_pipeline.n_profiles] pipeline runs): 3,627 [ref: draft_eval.json#cost_latency.profile_pipeline.input_tokens] input and 1,099 [ref: draft_eval.json#cost_latency.profile_pipeline.output_tokens] output tokens, $0.003836 [ref: draft_eval.json#cost_latency.profile_pipeline.usd]. The whole generation run used 40,718 [ref: draft_eval.json#cost_latency.total.input_tokens] input and 6,818 [ref: draft_eval.json#cost_latency.total.output_tokens] output tokens, $0.0293 [ref: draft_eval.json#cost_latency.total.computed_usd] (tokens times list price; the cost recorded by litellm matched, $0.0293 [ref: draft_eval.json#cost_latency.total.recorded_usd]). The Claude judge passes are not metered here. Latency is sequential requests from one laptop with short prompts and replies, not a production figure.

### 8.6 Findings from the drafts

- **D1: the draft pipeline decides on the user's behalf.** With no input for the user's intent, drafts answer the thread's open questions anyway in 85.4% [ref: draft_eval.json#groundedness.overall.drafts_with_any_unknown_asserted_rate *100] of drafts. Examples from the run: "I have approved your leave" (a PTO request), "Yes, we integrate with Fleetline" (a product claim nobody supplied), "all critical findings ... have been remediated and closed" (a security statement to a customer), "I have updated the submission portal", "I've just sent over the logo source files" (an action the user never took), and accepting a speaking slot and a licence purchase. In a product where the user presses Approve, this is the dominant quality risk, ahead of style.
- **D2: earlier decisions in the thread are sometimes reversed.** The user had said to hold a hosting renewal and the draft says to lock it in; the user had said no board seat and the draft calls a board seat later "fine"; the user had quoted a 2 year NDA term and the draft accepts 3 years plus another jurisdiction. The judge's strict "contradicted" verdict caught only 2 [ref: draft_eval.json#groundedness.overall.facts_contradicted] facts because it scored some reversals as "absent" plus an asserted unknown, so the contradiction rate (1.7% [ref: draft_eval.json#groundedness.overall.contradiction_rate_micro *100]) understates this.
- **D3: the production draft prompt differs from the code fallback.** The prompt actually used (the `draft_v1` row from migration `015`) lacks the CRITICAL rules in the code fallback in `prompt_manager.py` (write as the user, address the sender not the user, emit `[NO_REPLY_NEEDED]` when nothing needs a reply), and tells the model to use placeholders such as `[insert time]` when it lacks information. The draft stage still looks for `[NO_REPLY_NEEDED]`, which the live prompt never asks for. Greeting-addresses-sender nevertheless passed 100.0% [ref: draft_eval.json#deterministic.profile.overall.primary.greeting_addresses_sender.pct] of drafts here.
- **D4: some drafts leave raw placeholders in the text.** The no-placeholder check passed 91.7% [ref: draft_eval.json#deterministic.profile.overall.primary.no_unfilled_placeholders.pct] of drafts; a user who approves without reading would send `[insert date]` to the recipient.

**Caveats for section 8.** Synthetic, hand-authored data by one author who also wrote the facts and the corruption set; 48 drafts and 4 personas, so every CI is wide and persona differences are descriptive. The LLM judge is a model, not a human; agreement and sensitivity were measured on small samples (10 and 6 items) and both passes are the same model family. Style attribution was confounded by content (section 8.3). No human has rated any draft. Facts check what a reply says, not whether it is a good reply. One generator model on one day (`2026-11-28`); the model reroutes after `2026-12-01`.

## 9. WP9 fixes: before/after

Status: the repo owner approved the WP9 fixes (the owner's latest message asked to "do the fixes and measure the metrics again"). Date `2026-11-28`, same laptop, same stack, same seed, same scenario parameters as section 4. **Before** = `bench/results/concurrency_before.json` (frozen, untouched). **After** = `bench/results/concurrency_after.json`, produced by `bash bench/gateway/concurrency/run_all.sh` (default `BENCH_LABEL=after`; the database is reseeded and the gateway restarted before every scenario). The raw per-scenario files are in `bench/results/concurrency_after_parts/`.

**What changed in the code** (uncommitted working-tree edits on this branch):

| fix | change | where |
|---|---|---|
| 1. Optimistic locking on PUT draft | the body takes `expectedVersion`; the update is `WHERE id = ? AND version = expectedVersion AND status NOT IN (approved, sent)`; 0 rows changed gives HTTP 409 `VERSION_CONFLICT` carrying `details.currentVersion`; a missing `expectedVersion` gives HTTP `428`; a non-integer gives `400`. The frontend sends the draft's version and refetches the thread on `409`/`428`. | `connections.ts` (PUT draft), `email.repository.ts` (`updateDraftContentIfVersion`), `frontend/src/api/inbox.ts`, `frontend/src/pages/InboxPage.tsx` |
| 2. Atomic approve | one conditional `UPDATE ... WHERE id = ? AND status NOT IN (approved, sent) ... RETURNING`; only the caller that gets the row writes the `draft_actions` row and enqueues; the others get 409 | `connections.ts` (approve), `email.repository.ts` (`approveDraftIfEditable`) |
| 3. No stuck drafts after retries are exhausted | on the final failed attempt the worker moves `approved` to `send_failed` (a status the TypeScript type, the frontend and the Drafts page already knew; no migration needed because `drafts.status` is a plain string column with no check constraint) and records a `send_failed` row in `draft_actions`. `enqueueSendReply` now removes a retained failed job with the same job id first; otherwise the jobId dedup would silently swallow a re-approve | `send-reply.worker.ts`, `email.repository.ts` (`markDraftSendFailed`) |
| 4. LLM timeout | `litellm.acompletion(..., timeout=settings.llm_timeout_seconds)`; new setting `LLM_TIMEOUT_SECONDS`, default 30 s; a timeout raises and the existing primary-to-fallback path takes over | `llm_service.py`, `settings.py` |

### 9.1 Concurrent draft edits (F3): fixed

Same parameters as section 4.4: 200 [ref: concurrency_after.json#concurrent_edit.params.trials] trials x 10 [ref: concurrency_after.json#concurrent_edit.params.concurrentPutsPerTrial] concurrent PUTs on one draft at version 1. **The client behaviour differs on purpose**: before, clients wrote blind (no version); after, each client does a realistic read-then-write (GET the draft, then PUT with `expectedVersion` equal to the version it read). The old blind mode is still available as `--blind`, but against the fixed server it can only produce HTTP `428`.

| metric | before | after |
|---|---|---|
| PUTs acknowledged (HTTP 200) | 2,000 [ref: concurrency_before.json#concurrent_edit.http.statusCounts.200] | 200 [ref: concurrency_after.json#concurrent_edit.http.statusCounts.200] |
| PUTs rejected with HTTP 409 | none (no 409 key in the status counts) | 1,800 [ref: concurrency_after.json#concurrent_edit.http.statusCounts.409] |
| 409 responses that carried the current version | not applicable | 1,800 [ref: concurrency_after.json#concurrent_edit.http.conflict409WithCurrentVersion] |
| acknowledged edits silently overwritten (lost updates) | 1,800 [ref: concurrency_before.json#concurrent_edit.contentSurvival.acknowledgedEditsOverwrittenTotal] (90% [ref: concurrency_before.json#concurrent_edit.contentSurvival.acknowledgedEditsOverwrittenRate *100]) | 0 [ref: concurrency_after.json#concurrent_edit.contentSurvival.acknowledgedEditsOverwrittenTotal] (0% [ref: concurrency_after.json#concurrent_edit.contentSurvival.acknowledgedEditsOverwrittenRate *100]) |
| trials where the final version was below 1 + acknowledged edits | 200 [ref: concurrency_before.json#concurrent_edit.lostUpdates.trialsWithFinalVersionBelowExpected] | 0 [ref: concurrency_after.json#concurrent_edit.lostUpdates.trialsWithFinalVersionBelowExpected] |
| trials with duplicate version numbers in `draft_actions` | 200 [ref: concurrency_before.json#concurrent_edit.lostUpdates.trialsWithDuplicateVersionNumbersInDraftActions] | 0 [ref: concurrency_after.json#concurrent_edit.lostUpdates.trialsWithDuplicateVersionNumbersInDraftActions] |
| trials with exactly one acknowledged writer | none (all writers acknowledged) | 200 [ref: concurrency_after.json#concurrent_edit.http.successfulPutsPerTrialHistogram.1] |
| trials where the final content equals the acknowledged edit with the highest version | not measured as such | 200 [ref: concurrency_after.json#concurrent_edit.contentSurvival.finalContentEqualsPutAckedWithHighestVersion] |

Reading it honestly: the lost-update rate went to zero because losing writers are now **rejected** instead of acknowledged and overwritten; 1,800 [ref: concurrency_after.json#concurrent_edit.contentSurvival.rejectedWritesTotal] of the 2,000 [ref: concurrency_after.json#concurrent_edit.params.totalPuts] writes were turned away, so a client that wants its edit applied has to refetch and retry. The benchmark clients do not retry; the frontend refetches the draft on 409 but does not merge, so a user's unsaved text in the editor is replaced when the newer content arrives. This is a stress scenario (simultaneous writers); a single human editor rarely hits it.

### 9.2 Concurrent approve (F4): fixed

Same parameters as section 4.1: 200 [ref: concurrency_after.json#dup_send.params.drafts] drafts x 20 [ref: concurrency_after.json#dup_send.params.concurrentApprovesPerDraft] concurrent approves.

| metric | before | after |
|---|---|---|
| approve requests answered HTTP 200 (winners) | 3,977 [ref: concurrency_before.json#dup_send.http.statusCounts.200] | 200 [ref: concurrency_after.json#dup_send.http.statusCounts.200] (one per draft) |
| approve requests answered HTTP 409 | 23 [ref: concurrency_before.json#dup_send.http.statusCounts.409] | 3,800 [ref: concurrency_after.json#dup_send.http.statusCounts.409] |
| `approve` rows in `draft_actions` | 3,977 [ref: concurrency_before.json#dup_send.db.approveActionRowsTotal] | 200 [ref: concurrency_after.json#dup_send.db.approveActionRowsTotal] |
| drafts with more than one approve row | 199 [ref: concurrency_before.json#dup_send.db.draftsWithMoreThanOneApproveRow] | 0 [ref: concurrency_after.json#dup_send.db.draftsWithMoreThanOneApproveRow] |
| duplicate sends at the Gmail mock | 0 [ref: concurrency_before.json#dup_send.duplicateSends] | 0 [ref: concurrency_after.json#dup_send.duplicateSends] |
| drafts with exactly one send | 200 [ref: concurrency_before.json#dup_send.mock.draftsWithExactlyOneSend] | 200 [ref: concurrency_after.json#dup_send.mock.draftsWithExactlyOneSend] |

Duplicate sends were already zero before, so the fix does not change that number; it removes the redundant approve rows and enqueue attempts, and the status check no longer relies on the BullMQ jobId as the only barrier. The BullMQ jobId dedup and the worker status guard are unchanged.

### 9.3 Retry exhaustion (F5): fixed

Same parameters as section 4.2 (10 [ref: concurrency_after.json#send_retry.groups.3.drafts] drafts per group; this table is the group where all attempts fail):

| metric | before | after |
|---|---|---|
| drafts left in `approved` (stuck) | 10 [ref: concurrency_before.json#send_retry.groups.3.db.draftFinalStatus.approved] | none (no `approved` key in the status counts) |
| drafts moved to `send_failed` | none | 10 [ref: concurrency_after.json#send_retry.groups.3.db.draftFinalStatus.send_failed] |
| `send_failed` rows in `draft_actions` | none | 10 [ref: concurrency_after.json#send_retry.groups.3.db.sendFailedActionRows] |
| emails delivered while the mock was failing | 0 [ref: concurrency_before.json#send_retry.groups.3.mock.successfulSendsTotal] | 0 [ref: concurrency_after.json#send_retry.groups.3.mock.successfulSendsTotal] |
| recovery: re-approve after the failure window | impossible (HTTP 409) | 10 [ref: concurrency_after.json#send_retry.groups.3.recovery.reApproveHttpStatusCounts.200] accepted, 10 [ref: concurrency_after.json#send_retry.groups.3.recovery.draftFinalStatus.sent] ended `sent` |
| duplicate sends during recovery | not applicable | 0 [ref: concurrency_after.json#send_retry.groups.3.recovery.duplicateSends] |

The other three groups are unchanged: all drafts delivered exactly once after one retry (10 [ref: concurrency_after.json#send_retry.groups.0.mock.successfulSendsTotal] sent, 0 [ref: concurrency_after.json#send_retry.groups.0.mock.duplicateSends] duplicates), after two retries (10 [ref: concurrency_after.json#send_retry.groups.1.mock.successfulSendsTotal] sent, 0 [ref: concurrency_after.json#send_retry.groups.1.mock.duplicateSends] duplicates) and with several racing approves (10 [ref: concurrency_after.json#send_retry.groups.2.mock.successfulSendsTotal] sent, 0 [ref: concurrency_after.json#send_retry.groups.2.mock.duplicateSends] duplicates; HTTP 409 for 40 [ref: concurrency_after.json#send_retry.groups.2.httpStatusCounts.409] of the racing approves, none before). "Fixed" means the draft is no longer stuck and can be re-approved; there is still no email or in-app notification beyond the existing `send:failed` websocket event, and the recovery step was only exercised by the benchmark script. Not changed: concurrent syncs still produce 51 [ref: concurrency_after.json#dup_sync.mock.syncExecutionsTotal] executions for 50 [ref: concurrency_after.json#dup_sync.params.users] users (section 4.3; not part of WP9).

### 9.4 Read-path regression check (k6 Scenario A, 300 VUs)

One run of the `300`-VU stage (`bash bench/gateway/k6/run_load.sh A after` with the `STAGES` env var set to the single top stage, raw `bench/results/gateway_load_after.json`), compared with the section 3 median of `3` runs. Differences in method: the warm-up was at `300` VUs (the original ramp warmed at `50` VUs and ran the three stages back to back), and it is a **single run**, so it supports "no regression", not "faster".

| metric (`300` VUs, `120` s) | before (median of 3) | after (1 run) |
|---|---|---|
| requests per second | 283.98 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.rps] | 293.5 [ref: gateway_load_after.json#scenarioA.medianOfRuns.vu300.rps] |
| p50 (ms) | 27.73 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.p50_ms] | 10.97 [ref: gateway_load_after.json#scenarioA.medianOfRuns.vu300.p50_ms] |
| p95 (ms) | 195.14 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.p95_ms] | 77.37 [ref: gateway_load_after.json#scenarioA.medianOfRuns.vu300.p95_ms] |
| p99 (ms) | 474.86 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.p99_ms] | 293.68 [ref: gateway_load_after.json#scenarioA.medianOfRuns.vu300.p99_ms] |
| errors (%) | 0 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.errorRatePct] | 0 [ref: gateway_load_after.json#scenarioA.medianOfRuns.vu300.errorRatePct] |

The three original `300`-VU runs ranged from 242.88 [ref: gateway_load.json#scenarioA.runs.1.stages.vu300.rps] to 286.57 [ref: gateway_load.json#scenarioA.runs.0.stages.vu300.rps] requests per second and from 189.49 [ref: gateway_load.json#scenarioA.runs.0.stages.vu300.p95_ms] to 743.65 [ref: gateway_load.json#scenarioA.runs.1.stages.vu300.p95_ms] ms p95, so a better single after-run is within run-to-run noise and is not claimed as an improvement. The WP9 edits touch no read endpoint (the load mix is GET only); this run confirms there is no regression.

### 9.5 Tests, build, finding status

- Tests (`bench/scripts/collect_tests.py` re-run): 166 [ref: tests.json#totals.tests] total, 163 [ref: tests.json#totals.passed] passed, 0 [ref: tests.json#totals.failed] failed, 3 [ref: tests.json#totals.xfail_or_todo] expected-failure/todo (section 5). New: gateway tests in `gateway/tests/draft-concurrency.test.ts` (a stale-version edit changes no rows, concurrent edits give one winner, concurrent approves give one winner, a `send_failed` draft is re-approvable) run against an in-memory stand-in for the knex builder, so they pin the query conditions but do not prove database atomicity (the section 9.1 run and the section 9.2 run do); and ai-engine tests that the `timeout` kwarg reaches `litellm.acompletion` and that a `litellm.Timeout` fails over to the fallback model. **No existing xfail/todo test was resolved by these fixes** (F9, F10 and F11 are unrelated), so none was flipped. Gateway loaded-file line coverage fell to 83.4% [ref: tests.json#gateway.coverage.loaded_files_total.line_pct] because the new test also loads `email.repository.ts`, whose other methods are untested.
- Frontend: `tsc --noEmit` (the first step of `npm run build`) passes with no errors; the Vite bundle was not built and the UI was not exercised in a browser.
- LLM timeout: not measured against a real hung provider (no failover-time measurement); only the kwarg and the failover path are unit-tested. Enforcement of the deadline is litellm's.

| finding | status |
|---|---|
| F3 lost-update race on draft edit | **fixed**, measured (section 9.1) |
| F4 check-then-act approve | **fixed**, measured (section 9.2) |
| F5 drafts stuck in `approved` | **fixed**, measured (section 9.3); no notification added |
| F6 no LLM timeout | **fixed in code** (30 s default, configurable), unit-tested, not measured against a real hang |
| F2 docs overclaim | **not fixed**: the docs were not edited; PUT draft now has real optimistic locking, but there is still no Redlock and no Redis NX lock |
| F1, F7, F8, F9, F10, F11 | **not fixed** (out of WP9 scope) |

Known gaps: the approve endpoint does not check `expectedVersion` (a user can approve a draft version they have not seen); a failure between the atomic approve and the enqueue (for example Redis down) would still leave a draft `approved`; blind PUT clients (no `expectedVersion`) now get HTTP `428`, an API break for any client other than the bundled frontend; the worker still has no Gmail-side idempotency check.
