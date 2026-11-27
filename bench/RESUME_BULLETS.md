# Resume bullets (Google XYZ) for the Draftly benchmark

Rules used: every figure comes from `bench/results/*.json` (the source table at the bottom is machine-checked by `python bench/scripts/check_results_refs.py`); figures are rounded **down** where larger is better; the words "synthetic" or "benchmark" appear wherever the data is synthetic; nothing on the DO-NOT-claim list is used (no circuit breakers, Redlock or distributed locks, "3-layer idempotency", optimistic locking, real-user numbers, draft-quality scores, human-verified labels). Edit the leading verb to match what you personally built: the batch path and the heuristics already existed in the app, so bullets 1 and 2 claim the **measurement and evaluation**, not the implementation.

---

**1. Batch triage: fewer calls, lower cost, same accuracy (synthetic benchmark)**
> Cut LLM triage calls by 93%, token use by 69%, spend by 35% and serial wall-clock by 77% with no detectable accuracy change (83.1% vs 83.8% on LLM-routed threads, paired 95% CI -4.1 to +2.8 pp), as measured on a 360-thread synthetic benchmark (3 repeats, real Gemini 2.5 Flash), by benchmarking batched classification (25 threads per call) against per-thread calls in a reproducible harness that drives the production pipeline.

*Interview defense:* Same 266 LLM-routed threads in both arms, per-call tokens and latency logged from the provider, cost computed from tokens x list price, accuracy from bootstrap CIs and a paired comparison. Caveat: the model sees only sender/subject/CC (no body) on templated synthetic mail, wall-clock was measured serially, and "no detectable change" is not "proven equal" (the CI spans zero, and batch@50 was directionally worse).

**2. Heuristic pre-filters ahead of the LLM (synthetic benchmark)**
> Lifted triage accuracy by about 10 pp (73.9% to 84.2%, paired 95% CI 6.4 to 14.5 pp) and cut LLM calls by 26% and spend by 27% on a 360-thread synthetic benchmark, as measured by a naive-vs-production ablation (3 repeats each, bootstrap CIs), by evaluating rule-based pre-filters (already-replied, draft-in-progress, no-reply senders) ahead of the model.

*Interview defense:* Two arms over the identical dataset, one with the heuristics patched off; the lift is entirely on threads the heuristics resolve, because a metadata-only model cannot see that the user already replied. Caveat: the 26% heuristic share is a property of how the synthetic set was built, and the no-reply rule is a net accuracy loss on its own route (95% to 65%), so the claim is about the combined filters on this mix, not about real inboxes.

**3. Zero duplicate sends under concurrent approvals (fault injection)**
> Verified 0 duplicate email sends across 4,000 concurrent approve requests (200 drafts x 20 simultaneous approves) and exactly-once delivery for retries within the 3-attempt budget (including 5 racing approves), as measured by Gmail-mock call logs and database send-attempt rows, by building a seeded fault-injection harness against the real gateway, Postgres and Redis; traced the protection to BullMQ job-id deduplication rather than the documented locks.

*Interview defense:* Ground truth is the mock Gmail's call log, not the app's own logs, and the database was reseeded for every scenario. Caveat: it is a mock Gmail on one machine, the approve status check is not itself protective (199 of 200 drafts had several approve rows), the attribution to the job id comes from code plus data (not an ablation), and a draft that exhausts its retries is stuck in `approved`.

**4. Gateway load test (single laptop)**
> Load-tested the Node/Express gateway to about 280 RPS at p95 under 200 ms with 0 errors at 300 virtual users (median of 3 runs; 6-endpoint read mix over 300 seeded users) and located the capacity knee between 300 and 320 req/s, as measured by k6 closed-loop and open-loop scenarios, by building the seeded fixtures, Gmail mock and k6 scripts.

*Interview defense:* Per-user tokens, 1 s think time, default rate limits for the headline run, a separate raised-limit run for capacity, k6 per-endpoint p50/p95/p99, and a host-native autocannon cross-check. Caveat: generator, gateway, Postgres and Redis share one 12-thread laptop, k6 runs inside Docker (lower throughput at saturation than host-native), one of the three 300-VU runs degraded to p95 744 ms (the median is reported), and it is a read-only mix with a mocked Gmail, so it says nothing about cloud capacity.

**5. Concurrency defects diagnosed (pre-fix)**
> Diagnosed a draft-edit lost-update race in which 90% of client-acknowledged concurrent edits were silently overwritten (every one of 200 trials affected) and a stuck-state bug leaving every draft in `approved` after send retries were exhausted, as measured by 2,000 concurrent PUTs and injected-failure sends against the real gateway, by writing reproducible concurrency experiments (a fix with a before/after comparison is pending).

*Interview defense:* Each trial fires 10 simultaneous PUTs at one draft at version 1; the final version should be 11 and was 2 in all but one trial, with no 409s. Caveat: it is a stress scenario (one human rarely produces 10 simultaneous edits), the documented optimistic locking does not exist in the code, and nothing is claimed as fixed until the WP9 fix is measured.

**6. Test suite and bug discovery**
> Built 157 offline unit and integration tests (154 passing, 3 deliberately expected-failure tests that document known bugs) with 96% line coverage of the targeted triage and LLM modules (66% of the whole ai-engine package), surfacing 3 latent code bugs (`donotreply@` missed by the no-reply rule, an UnboundLocalError in batch triage, refresh-token errors returned as HTTP 500 instead of 401), as measured by pytest and node:test with coverage, by writing tests with the LLM and database patched.

*Interview defense:* `bench/results/tests.json` is generated by one script from real pytest and node runs; the three bug tests are marked expected-failure so the suite stays green and flips when the bug is fixed. Caveat: the 96% covers five chosen modules while the whole-package figure is 66%, the gateway routes and workers have no unit tests, and line coverage is not branch coverage.

---

## Source values (machine-checked)

| bullet | quantity | raw value | figure used |
|---|---|---|---|
| 1 | call reduction % | 93.23% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_25.reduction_pct_calls] | 93% |
| 1 | total-token reduction % | 69.15% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_25.reduction_pct_total_tokens] | 69% |
| 1 | cost reduction % | 35.07% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_25.reduction_pct_usd] | 35% |
| 1 | wall-clock reduction % | 77.12% [ref: triage_cost.json#batch_vs_single_on_identical_llm_routed_subset.batch_25.reduction_pct_wall_clock] | 77% |
| 1 | single accuracy, LLM-routed | 83.8% [ref: triage_quality.json#paired.single_vs_batch_25.llm_routed.acc_a *100] | 83.8% |
| 1 | batch@25 accuracy, LLM-routed | 83.1% [ref: triage_quality.json#paired.single_vs_batch_25.llm_routed.acc_b *100] | 83.1% |
| 1 | paired accuracy difference CI | [-4.1 pp, 2.8 pp] [ref: triage_quality.json#paired.single_vs_batch_25.llm_routed.acc_diff_ci95 *100] | -4.1 to +2.8 pp |
| 1 | dataset size | 360 [ref: data/MANIFEST.json#n] | 360 |
| 2 | naive accuracy | 73.9% [ref: triage_quality.json#arms.naive_single.quality.overall.accuracy *100] | 73.9% |
| 2 | single accuracy | 84.2% [ref: triage_quality.json#arms.single.quality.overall.accuracy *100] | 84.2% |
| 2 | paired difference (naive minus single) | -10.3 pp [ref: triage_quality.json#paired.single_vs_naive_single.all.acc_diff_b_minus_a *100] | about 10 pp |
| 2 | paired CI (naive minus single) | [-14.5 pp, -6.4 pp] [ref: triage_quality.json#paired.single_vs_naive_single.all.acc_diff_ci95 *100] | 6.4 to 14.5 pp |
| 2 | call reduction % | 26.11% [ref: triage_cost.json#heuristics_vs_naive.call_reduction_pct] | 26% |
| 2 | spend reduction % | 27.4% [ref: triage_cost.json#heuristics_vs_naive.usd_reduction_pct] | 27% |
| 2 | no-reply route accuracy, naive | 95.0% [ref: triage_quality.json#arms.naive_single.quality.expected_path=heuristic_noreply.accuracy *100] | 95% |
| 2 | no-reply route accuracy, single | 65.0% [ref: triage_quality.json#arms.single.quality.expected_path=heuristic_noreply.accuracy *100] | 65% |
| 3 | approve requests | 4,000 [ref: concurrency_before.json#dup_send.params.totalApproveRequests] | 4,000 |
| 3 | drafts | 200 [ref: concurrency_before.json#dup_send.params.drafts] | 200 |
| 3 | concurrent approves per draft | 20 [ref: concurrency_before.json#dup_send.params.concurrentApprovesPerDraft] | 20 |
| 3 | duplicate sends | 0 [ref: concurrency_before.json#dup_send.duplicateSends] | 0 |
| 3 | drafts with more than one approve row | 199 [ref: concurrency_before.json#dup_send.db.draftsWithMoreThanOneApproveRow] | 199 |
| 4 | 300-VU median RPS | 283.98 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.rps] | about 280 |
| 4 | 300-VU median p95 (ms) | 195.14 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.p95_ms] | under 200 ms |
| 4 | 300-VU error rate % | 0 [ref: gateway_load.json#scenarioA.medianOfRuns.vu300.errorRatePct] | 0 |
| 4 | degraded run p95 (ms) | 743.65 [ref: gateway_load.json#scenarioA.runs.1.stages.vu300.p95_ms] | 744 ms |
| 4 | highest passing step, req/s (fine sweep) | 300 [ref: gateway_load.json#scenarioB.runs.1.lastPassingStepStats.targetRps] | 300 |
| 4 | first failing step, req/s (fine sweep) | 320 [ref: gateway_load.json#scenarioB.runs.1.knee.targetRps] | 320 |
| 5 | acknowledged edits overwritten | 90% [ref: concurrency_before.json#concurrent_edit.contentSurvival.acknowledgedEditsOverwrittenRate *100] | 90% |
| 5 | trials affected (fraction) | 100% [ref: concurrency_before.json#concurrent_edit.lostUpdates.trialsWithFinalVersionBelowExpectedRate *100] | 100% |
| 5 | trials | 200 [ref: concurrency_before.json#concurrent_edit.params.trials] | 200 |
| 5 | total PUTs | 2,000 [ref: concurrency_before.json#concurrent_edit.params.totalPuts] | 2,000 |
| 5 | drafts left in approved after retry exhaustion | 10 [ref: concurrency_before.json#send_retry.groups.3.db.draftFinalStatus.approved] | all 10 |
| 6 | tests | 157 [ref: tests.json#totals.tests] | 157 |
| 6 | passed | 154 [ref: tests.json#totals.passed] | 154 |
| 6 | expected-failure / todo | 3 [ref: tests.json#totals.xfail_or_todo] | 3 |
| 6 | targeted-module line coverage | 96.32% [ref: tests.json#ai_engine.coverage.target_modules.line_pct] | 96% |
| 6 | whole-package line coverage | 66.25% [ref: tests.json#ai_engine.coverage.total.line_pct] | 66% |

The `figure used` column is hand-rounded (down where larger is better) and is deliberately not machine-checked; the `raw value` column is.
