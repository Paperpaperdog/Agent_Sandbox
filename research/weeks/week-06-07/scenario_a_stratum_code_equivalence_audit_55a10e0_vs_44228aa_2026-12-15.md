# Stratum-specific code equivalence audit — Fast `55a10e0` vs VM `44228aa`

**Date:** 2026-12-15  
**Purpose:** Auditable proposal to retain the preserved bare-metal Fast validation
(`git_sha=55a10e0…`) alongside the unbroken VM eight-cell (`git_sha=44228aa…`)
under a **stratum-specific code-equivalence** provenance policy — without
rewriting either original gate, without modifying
`scenario_a_aggregate_campaign_gate_v1`, and **without declaring aggregate PASS**.

**Authorization scope of this document:** offline audit + proposal only.  
No new OAR, no live experiments, `APPROVE_REPEATS=0`.

---

## 1. Recorded stratum gates (unchanged originals)

| Stratum | Gate artifact | Recorded `git_sha` | `gate_pass` |
| --- | --- | --- | --- |
| Bare-metal (Fast) | `preserve_fast_bm_frozen_20261214T180803Z/bare_metal_stratum_gate.json` | `55a10e0cddec365694a1b29a03ebe07370225184` | **true** |
| VM (NP/Sub/AS/Batch) | `live_deploy_20261214T172606Z/matrix_20261214T215125Z_results/vm_stratum_gate.json` | `44228aa6df6304d5ca80cfd5a739be9f6bf5c1f8` | **true** |

Both gates use schema `scenario_a_stratum_validation_gate_v1`,
`stratum_complete: true`, identical non-git provenance (see §4).

### 1.1 Ten acceptance reports (all PASS)

| # | Cell | Preserve location | Verdict |
| ---: | --- | --- | --- |
| 1 | `opensandbox_fast_reference_s1` | `preserve_fast_bm_frozen_20261214T180803Z/` | PASS |
| 2 | `opensandbox_fast_idle_s1` | `preserve_fast_bm_frozen_20261214T180803Z/` | PASS |
| 3–10 | NP/Sub/AS/Batch × reference+idle | `live_deploy_20261214T172606Z/matrix_20261214T215125Z_results/` | PASS |

Verified 2026-12-15: **10/10** `verdict=PASS`. Do **not** rewrite these files.

---

## 2. Git relationship and complete diff inventory

```text
git merge-base --is-ancestor 55a10e0 44228aa  → true
```

### 2.1 Commits on the path `55a10e0..44228aa`

| Commit | Subject |
| --- | --- |
| `99c8305` | Pin Natalia freeze documents to shared tip 55a10e0. |
| `21066f0` | Record branch-tip freeze SHA alongside content tip 55a10e0. |
| `f2c4c54` | Align freeze docs to pushed branch-tip SHA. |
| `ebd7728` | Stop SHA chase: record current branch tip as shared freeze Git SHA. |
| `e5e0fd1` | Restore shared freeze Git SHA to content tip 55a10e0. |
| `44228aa` | Fix Substrate WorkerPool nodeSelector for ate.dev/v1 CRD schema. |

### 2.2 Net tree change (`git diff --name-status 55a10e0 44228aa`)

| Status | Path | Class |
| --- | --- | --- |
| M | `benchmark/adapters/substrate.py` | **VM-stratum adapter only** |
| M | `benchmark/tests/test_workload_launch.py` | Unit test for Substrate WorkerPool shape |
| M | `…/NATALIA_SHARED_BENCHMARK_FREEZE.md` | Docs (freeze SHA text) |
| M | `scenario_a_five_platform_live_campaign_plan_2026-12-14.md` | Docs (freeze SHA text) |

**No other files differ** between the two content tips.

Docs net delta only corrects freeze-document SHA text toward `55a10e0` (from an
earlier mistaken tip string). Docs do not participate in matrix execution.

---

## 3. Changed-file content hashes (SHA-256 of git blobs)

| Path | @ `55a10e0` | @ `44228aa` |
| --- | --- | --- |
| `benchmark/adapters/substrate.py` | `9588460d6a2304e8709d6968019e1b5afed5d415396ae696d754086dfca11f09` | `9ac71a2e6de36c4e94031aaa8c98459abe58f140c0b45e5b1732f40b6abbd494` |
| `benchmark/tests/test_workload_launch.py` | `abec7fe44a90ba91e0481c147f7772fe30e677945219d509d7458f54ae7557ab` | `457063aa270aeaf5b70af2173e45c312d6511e5613dc4ded4b80047b727e0bab` |

---

## 4. Exact Substrate schema fix (behavioral delta)

**Only executable change** between tips is in
`SubstrateAdapter._ensure_pool_and_template`.

| Before (`55a10e0`) | After (`44228aa`) |
| --- | --- |
| Built empty `worker_pod_spec`, called `apply_node_selector(worker_pod_spec, …)` | Build `template` dict with `resources`, call `apply_node_selector(template, …)` |
| Nested under `spec.template.spec` (PodSpec shape) | Place `nodeSelector` on `spec.template` directly |
| Rejected by CRD strict decode: `unknown field "spec.template.spec"` | Accepted by `workerpools.ate.dev` v1 (`template.nodeSelector` in OpenAPI) |

Unchanged within the same function: `replicas`, `sandboxClasses`,
`template.resources` values (`limits` 3 CPU / 6Gi; `requests` from
`cpu`/`memory` args), `workerImage` discovery, actor-template path.

Added offline regression:
`SubstrateTemplateTests.test_workerpool_manifest_pins_node_selector_on_template`
(asserts `nodeSelector` on template; asserts **no** `template.spec`).

**Stratum impact:** affects **Agent Substrate** WorkerPool apply/scheduling on
the VM stratum only. Fast does not import or execute this code path.

---

## 5. Unchanged Fast execution dependencies (blob-identical)

The following blobs are **byte-identical** at `55a10e0` and `44228aa`
(SHA-256 prefixes shown; full hashes available via `git show <rev>:<path> | sha256sum`):

### 5.1 Fast-specific

| Path | sha256 prefix (both tips) |
| --- | --- |
| `benchmark/adapters/opensandbox_fast.py` | `5c5df4b8b034a074…` |
| `benchmark/adapters/opensandbox_base.py` | `0b6c0e9e712a83b0…` |
| `benchmark/tests/test_opensandbox_fast.py` | `0ffc755db6d62a5f…` |

### 5.2 Shared workload / lock / config

| Artifact | Value (identical both tips) |
| --- | --- |
| Shared config file SHA-256 | `9d490e45fc6ff61f4c2adb5208c5bf9c482fd25fd9ac383e8d7ff43fd65219a6` |
| `benchmark/requirements.txt` SHA-256 | `2c6f964fec32906a34229a607ef19e8eb008151128807c1f82b117958c19a5c9` |
| Workload image (from config + both gates) | `ghcr.io/natynaro/sweperf-django-11099@sha256:12fbe34d…` |
| Trace SHA-256 | `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a` |
| Idle duration | `243` s |
| Resources | cpu `2`, memory `4Gi`, disk `2Gi` |
| Provenance label | `ghcr_public_rebuilt_status_api_fast_nc_v1` |
| Historical config `scenario_a_ghcr_status_api.yaml` | SHA prefix `ed498424…` (unchanged) |

### 5.3 Shared driver / verifier / measurement / acceptance

| Path | Identical? |
| --- | --- |
| `benchmark/scripts/run_controlled_matrix.sh` | yes |
| `benchmark/run.py` | yes |
| `benchmark/scenarios/scenario_a.py` | yes |
| `benchmark/metrics/resources.py` | yes |
| `benchmark/validation/acceptance.py` | yes |
| `benchmark/validation/gate.py` | yes (**including aggregate implementation**) |
| `benchmark/runtime_env.py` | yes |
| `benchmark/verifiers/django_11099.py` | yes |
| `benchmark/verifiers/assertion_manifest.yaml` | yes |
| `benchmark/tests/test_scenario_a_orchestration.py` | yes |
| `benchmark/tests/test_scenario_a_shared_config_freeze.py` | yes |
| `benchmark/adapters/placement.py` | yes |
| `benchmark/adapters/workload_launch.py` | yes |
| `benchmark/adapters/native_pod.py` | yes |
| `benchmark/adapters/agent_sandbox.py` | yes |
| `benchmark/adapters/opensandbox_batch.py` | yes |

---

## 6. Current aggregate gate vs this pair (diagnostic only)

`build_aggregate_campaign_gate_document` (unchanged) requires **identical**
`git_sha` across both stratum gates. Simulating with the two preserved gates
and claimed `git_sha=44228aa…` yields:

```text
gate_pass: false
reasons: ['bare_metal_git_sha_mismatch', 'cross_stratum_git_sha_mismatch']
```

This confirms the **only** blocking cross-stratum mismatch for this pair is
`git_sha`. Image, config, trace, and idle already match. **No aggregate PASS is
declared.** Aggregate implementation was **not** modified.

---

## 7. Proposal — retain Fast via stratum-specific code equivalence

### 7.1 Claim (pending explicit policy approval)

Retain Fast bare-metal gate recorded at `55a10e0` as valid stratum evidence for
aggregate **if and only if** an approved provenance policy recognizes that the
VM tip `44228aa` is **code-equivalent for Fast and for all shared execution
surfaces**, with the sole executable delta confined to the Substrate WorkerPool
manifest shape (VM-only).

### 7.2 Proposed equivalence predicate (auditable)

Define `fast_equivalent(A, B)` for commits A=`55a10e0`, B=`44228aa` when **all** hold:

1. **Ancestry:** A is an ancestor of B (or B of A) with a documented commit list.
2. **Diff allowlist:** every path in `git diff --name-only A B` is in:
   - `benchmark/adapters/substrate.py`
   - `benchmark/tests/test_workload_launch.py` (Substrate-only tests)
   - `research/**` documentation
   - and **no** path under `benchmark/adapters/opensandbox_fast.py`,
     `opensandbox_base.py`, shared driver/verifier/measurement/acceptance/gate,
     shared config, or `requirements.txt`.
3. **Semantic check of Substrate delta:** the patch only relocates WorkerPool
   scheduling fields to CRD-valid `spec.template.nodeSelector` (no change to
   Fast host Firecracker accounting, Batch/Fast SDK create paths, or shared
   idle/measurement logic).
4. **Frozen contract equality:** image digest, `config_sha256`, `trace_sha256`,
   idle seconds, resource targets identical in both preserved gates.
5. **Cell completeness:** both original gates remain `gate_pass=true` with
   expected cell sets (2 Fast + 8 VM) and all ten acceptances PASS.

Under this predicate, Fast validation at A remains valid for behavior exercised
by Fast at B, because Fast’s call graph never loads the modified Substrate
manifest builder.

### 7.3 Distinguishing unrelated adapter changes from shared/Fast-affecting changes

| Change class | Example | Equivalence outcome |
| --- | --- | --- |
| **VM-only adapter (allow)** | Substrate WorkerPool YAML shape; Substrate reclaim SSH path used only by Substrate cells | Fast retainable if allowlisted + semantic review |
| **Other VM platforms** | `native_pod.py`, `agent_sandbox.py`, `opensandbox_batch.py` | **Not** Fast-affecting, but **breaks** “VM tip equivalent to Fast tip for *shared* surfaces” only if those files are shared… they are not Fast-shared; however aggregate still needs a policy for *which* tip is the campaign tip. Prefer: VM tip may advance for VM-only adapters; Fast tip stay put **only if** Fast+shared blobs unchanged |
| **Shared driver / measurement / acceptance / gate** | `scenario_a.py`, `resources.py`, `acceptance.py`, `gate.py`, matrix script | **Fail equivalence** — require Fast re-validation on new tip |
| **Fast-specific** | `opensandbox_fast.py`, Fast host cgroup/Firecracker probes, Fast tests | **Fail equivalence** — require Fast re-validation |
| **Shared freeze config / lock / image pin** | YAML `9d490e45…`, `requirements.txt`, image digest | **Fail equivalence** if bytes differ — require both strata re-run |
| **Docs-only** | research markdown | Ignored for execution equivalence |

**Operational checklist for future tips** (do not implement gate changes here):

```text
git diff --name-only <fast_recorded_sha> <vm_recorded_sha>
→ classify each path: fast_specific | shared | vm_only | docs
→ if any fast_specific or shared → reject Fast retain; re-run Fast on new tip
→ if only vm_only (+ docs) → semantic review of vm_only patch → may retain Fast
```

### 7.4 What this proposal does **not** do

- Does **not** rewrite `bare_metal_stratum_gate.json` or `vm_stratum_gate.json`
- Does **not** modify `build_aggregate_campaign_gate_document` /
  `verify_aggregate_campaign_gate`
- Does **not** emit `aggregate_campaign_gate.json` with `gate_pass=true`
- Does **not** authorize `APPROVE_REPEATS` or new live work

### 7.5 Required explicit approval before any aggregate PASS path

To proceed beyond this audit, Natalia/Bingrui must explicitly approve **one** of:

1. **Policy A — stratum-specific equivalence:** allow aggregate builder inputs
   where bare-metal `git_sha=55a10e0` and VM `git_sha=44228aa` when an attached
   equivalence certificate (this audit) is present; requires a **future**,
   separately authorized change to aggregate provenance rules; **or**
2. **Policy B — single tip:** re-run clean-SHA Fast 2-cell on `44228aa` (or
   re-run VM eight-cell on `55a10e0` — not recommended; Substrate broken there)
   so both gates record the **same** `git_sha` under the **current** aggregate
   implementation.

Until that approval, status remains: **both strata PASS individually;
aggregate blocked solely on `git_sha` mismatch under current code.**

---

## 8. Evidence preservation

| Item | Location |
| --- | --- |
| This audit | `research/weeks/week-06-07/scenario_a_stratum_code_equivalence_audit_55a10e0_vs_44228aa_2026-12-15.md` |
| Fast preserve | `artifacts/.../preserve_fast_bm_frozen_20261214T180803Z/` |
| VM preserve | `~/preserve/scenario_a_vm_eight_cell_20261214T172606Z/` + `live_deploy_20261214T172606Z/matrix_20261214T215125Z_results/` |
| Reproduction | `git diff 55a10e0 44228aa`; `git show <rev>:<path> \| sha256sum` |

---

## 9. Verdict of this audit (not aggregate PASS)

| Check | Result |
| --- | --- |
| Complete diff inventoried | **PASS** (4 paths; 2 code, 2 docs) |
| Substrate fix exactly characterized | **PASS** |
| Fast + shared execution blobs identical | **PASS** |
| Workload image/config/trace/lock/idle match | **PASS** |
| Both stratum gates + 10 acceptances verified | **PASS** |
| Current aggregate would PASS | **FAIL** (`git_sha` only) — expected |
| Aggregate PASS declared | **NO** |
| Gates rewritten / gate.py modified | **NO** |
