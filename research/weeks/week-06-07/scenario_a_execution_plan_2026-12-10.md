# Scenario A — execution plan (10 December 2026)

**Status:** actionable follow-up to the shared plan sent by Natalia; no new
experiments have been performed by writing this document.
**Baseline:** main at [9986db4](https://github.com/Paperpaperdog/Agent_Sandbox/commit/9986db40c7a0bf8730c4dd93b5e341114a9cdffe).
**Scope:** Scenario A only. This execution checklist complements the
[implementation roadmap](scenario_a_implementation_plan.md),
[measurement contract](scenario_a_measurement_contract.md) and
[benchmark README](../../../benchmark/README.md). Historical evidence and the
original canonical-image protocol remain intact. Proposed ownership below
requires agreement between Bingrui and Natalia.

## 1. Starting point and agreed campaign

| Component | Status at baseline |
| --- | --- |
| Common driver, cumulative verifier, event/resource recorder | Implemented by Bingrui; extended in Natalia's integration |
| Native Pod and Substrate adapters | Implemented; historical four-cell validation passed using the local Path C image |
| SIGs Agent Sandbox adapter | Integrated by Natalia in [52abe8d](https://github.com/Paperpaperdog/Agent_Sandbox/commit/52abe8d46eb02d36d7aefdd16ab19705348d3c63); shared-driver live validation pending |
| Status-API derivative | Published; reported local one-step smoke passed; 27 benchmark unit tests reported passed at integration commit |
| OpenSandbox Batch and Fast | Historical functional PoCs only; separate Scenario A adapters pending |
| New GHCR campaign | No complete cluster runs archived at baseline |
| Historical five-session pilot | Started 7 Dec; complete results not found in repository at baseline |

Freeze the following for all new comparable runs:

- Config: `benchmark/configs/scenario_a_ghcr_status_api.yaml`.
- OCI image: `ghcr.io/natynaro/sweperf-django-11099@sha256:6103c724feecbed5877c3a16637280b2c128f8fbe7be137361af4ae846b1377b`.
- Trace SHA-256: `67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a`.
- Provenance: `ghcr_public_rebuilt_status_api_v1`, regenerated, **not digest-equivalent** to the inaccessible canonical AR image (`7e4baaf6…`). Do not call it canonical or change the provenance label. Do not mix with the local `261fcc3…` or cleaned `bafee0…` campaigns.
- Workload: Django-11099, four inclusive replay ranges 1–4, 5–8, 9–12, 13–15; one logical sandbox per trial, fresh sandbox per trial. No LLM inference. `SWEPERF_DISABLE_INTERNAL_SLEEP=1`.
- Reference: no additional idle. Native idle: three 243 s gaps, with previous cumulative checkpoint re-verified before the next replay. Do not force suspend/resume, reset, recreate or replay preceding commands to recover state. Passive observation only during idle.
- Target effective workload limits: 2 vCPU and 4 GiB; record requests, actual runtime controls, overhead and measurement boundary separately.
- Sequential runs, concurrency 1; keep reference/idle separate; Substrate explicit_suspend_resume is a separate mechanism experiment. Scenarios B/C deferred.

## 2. P0 — Bingrui: synchronize and fix integration before cluster runs

### A0. Synchronize and establish reproducibility

- [ ] Inspect `git status --short`, current branch and uncommitted changes. Preserve local work; fetch and fast-forward only where safe. Record HEAD and config SHA in the campaign metadata. Coordinate shared-file edits with Natalia; use a feature branch for code changes.
- [ ] From repository root, run `PYTHONPATH=. python3 -m unittest discover -s benchmark/tests -v`; also run deployment unit tests if deployment code is touched. Check shell scripts with `bash -n` and ShellCheck when available. Record commands and actual outcomes; do not describe the reported 27 tests as newly executed.
- [ ] Read the driver, base adapter, current three adapters, status shim, configs, verifier, resource sampler and matrix script; compare their contracts. Keep unrelated deployments and historical artifacts untouched.

### A1. Fix the new status-API launch path (blocking)

**Concrete static-code finding:** the [status-API Dockerfile](../../../benchmark/workloads/sweperf/Dockerfile.status-api) sets ENTRYPOINT to `python3 /status_api_shim.py` and CMD to `/trace.json`. However, [Native Pod](../../../benchmark/adapters/native_pod.py) and [Substrate](../../../benchmark/adapters/substrate.py) explicitly launch `python3 /replay.py /trace.json`. These command overrides can bypass the shim and leave the strict driver without the required status fields. This is a source-level incompatibility, not a confirmed cluster failure.

- [ ] Make both adapters launch the derivative through its entrypoint, or explicitly invoke the exact shim command if the runtime requires an override. Prefer explicit config-driven selection and preserve historical launch behavior for old configurations. Verify ActorTemplate is refreshed/validated when image or startup settings differ; do not reuse a stale template.
- [ ] Add offline tests of the rendered Pod and ActorTemplate commands for the new AND historical configurations. Confirm all three adapters use the same published derivative and preserve `SWEPERF_DISABLE_INTERNAL_SLEEP=1`.
- [ ] Inspect strict status handling: for each terminal replay response require COMPLETED, integer exit_code=0 and completed_step matching the requested end step. Reject missing/invalid fields and failures; no fake defaults, silent fallback to success or weakening of checkpoint assertions. For the new campaign, require status-API evidence; historical log fallback must not mask a missing API field. Add negative tests and preserve raw responses.
- [ ] Validate the effective launch command and actual /status response in a fresh sandbox on each runtime. One-step smoke tests must use separate disposable sandboxes, not the four-cycle trial.

### A2. Fix config/provenance and cleanup gaps

- [ ] Agent Sandbox currently relies on the ambient kubectl context; propagate CLI --kubeconfig consistently to all adapter calls including sampling; ensure the benchmark namespace exists on the selected cluster. Add tests. Do not accidentally target another cluster.
- [ ] Verify resource config is consumed consistently (Native Pod currently reads top-level cpu/memory, while the CLI passes a nested resources mapping; Substrate uses fixed template limits). Ensure effective values equal the frozen 2/4Gi target or report a blocked comparison. Record actual image identity/digest and verify /trace.json SHA-256 against the pin outside idle. Record the platform/runtime versions and effective command. Allow for OCI index vs resolved platform manifest; verify provenance rather than blindly comparing unrelated hashes.
- [ ] Make the strict campaign reject mismatched image/config/provenance combinations and accidental image/idle/verification overrides; keep legacy configurations available only as explicitly labeled historical experiments. The current CLI records the configured trace hash rather than proving the runtime content; add evidence or a preflight check.
- [ ] Audit release/acquire paths: driver emits run_success before cleanup; a returned reclaim dict with false/unknown values does not necessarily raise. A process exit code of 0 is not sufficient. Verify logical deletion and physical reclaim separately, distinguish NotFound from API/SSH errors, clean up only resources owned by the trial even when acquire fails, and make validation fail or remain BLOCKED on missing mandatory evidence. For Agent Sandbox, Pod deletion is not proof of cgroup/runtime reclaim. Add focused offline tests.

## 3. P0 — Bingrui: Grid'5000 preflight

Use existing [deployment tutorials](../../../deploy/TUTORIAL.md). Work on the
authorized reservation/control plane, not an arbitrary kubectl context.
Do not start a new reservation, destroy shared resources, deploy to a new
environment or trigger a full campaign without the team's authorization.

- [ ] Record reservation ID, site, node hardware, OS/kernel, Kubernetes and containerd versions, topology, node placement, resource capacity, active platform versions and idle policies. Check enough remaining walltime and disk space; check worker clocks for log correlation.
- [ ] Verify cluster Ready, kubectl context, SSH access to worker nodes for passive cgroup sampling, required CLI tools, controllers/CRDs/namespace and Substrate health. Use reservation-specific registry/config values; do not reuse stale IPs.
- [ ] Verify the exact GHCR image pulls on eligible workers and the runtime trace SHA matches. Record image pull/inspection evidence (not credentials). Keep image-cache conditions and warm pool policy documented and controlled; avoid platform-specific pre-warming that changes the measured acquire path.
- [ ] Select a matched environment. An existing EnOSlib VM cluster is suitable for the initial three-platform engineering gate; Fast requires bare-metal KVM/Firecracker and XFS reflink. Do not pool VM-cluster measurements with bare-metal measurements as one matched five-platform dataset. Before final repeated comparison, use a common compatible environment or define and report separate environment strata and limitations.
- [ ] If no cluster is available, finish offline tasks, report BLOCKED with reason and exact pending commands; do not fabricate results or silently switch images.

## 4. P0 — six-cell validation of existing adapters

Bingrui proposed owner for Native Pod and Substrate; Natalia proposed owner
for Agent Sandbox. Coordinate use of the same cluster and one sequential
run at a time. Reference must pass before idle for each platform.

Once A0–A2 and preflight pass, run from the repository root on the authorized
control plane (example for the two Bingrui platforms; run each command
separately and inspect the gate before continuing):

```bash
export PYTHONPATH=.
CONFIG=benchmark/configs/scenario_a_ghcr_status_api.yaml
OUT_ROOT="results/scenario_a_ghcr_validation_$(date -u +%Y%m%dT%H%M%SZ)"

python3 -m benchmark.run --platform native_pod --mode reference \
  --config "$CONFIG" --run-dir "$OUT_ROOT/native_pod_reference_s1"
# Only after reference passes:
python3 -m benchmark.run --platform native_pod --mode idle \
  --config "$CONFIG" --run-dir "$OUT_ROOT/native_pod_idle_s1"
python3 -m benchmark.run --platform substrate --mode reference \
  --config "$CONFIG" --run-dir "$OUT_ROOT/substrate_reference_s1"
# Only after reference passes:
python3 -m benchmark.run --platform substrate --mode idle \
  --config "$CONFIG" --run-dir "$OUT_ROOT/substrate_idle_s1"
# Natalia / agreed owner (same config, same campaign):
python3 -m benchmark.run --platform agent_sandbox --mode reference \
  --config "$CONFIG" --run-dir "$OUT_ROOT/agent_sandbox_reference_s1"
# Only after reference passes:
python3 -m benchmark.run --platform agent_sandbox --mode idle \
  --config "$CONFIG" --run-dir "$OUT_ROOT/agent_sandbox_idle_s1"
```

Archive stdout/stderr and exit code per attempt (use the matrix runner once
fixed). Keep each failed attempt, diagnose and rerun with a fresh ID; never
overwrite or count a retried attempt twice. Stop on failure; do not proceed
to idle for that platform or repeated experiments before investigation.

### Per-run acceptance checklist

| Gate | Expected evidence |
| --- | --- |
| Provenance | Exact config and derivative digest; trace verified; actual resource controls recorded |
| Replay | Four replay_submit/terminal pairs; ranges 1–4/5–8/9–12/13–15; each terminal COMPLETED, exit_code=0, completed_step=4/8/12/15 |
| Verification | 4 successful cumulative verify events in reference; 7 in idle (4 after replay + 3 previous checkpoints). Assert all still-applicable rules and expected health progress; in-sandbox Django probe when required by verifier (cycle >=2). Missing probe or infrastructure failure must not be accepted as correctness |
| Idle contract | Reference 0 gaps; idle 3 measured ~243 s gaps with monotonic clock; record any deviation and agree tolerance before collecting data. Passive lifecycle/cgroup observations only; no workload HTTP/exec polling, hidden warm-up or forced suspend during idle |
| Identity / lifecycle | One logical sandbox; record physical UID/actor binding and observed changes. Physical replacement may be native behavior, but do not reset logical identity or silently rerun work |
| Latency | Acquire/cleanup and per-cycle durations, common_first_exec_latency; idle has 3 post_idle_checkpoint_verification_latency values and separate post_idle_to_next_replay_completion / post_idle_followup_total |
| Resources | Idle CPU-seconds and memory GiB-seconds with timestamps, sample coverage, source and unavailable reasons; explicit measurement boundary |
| Cleanup | Logical delete plus runtime-specific physical reclaim evidence; no owned workload leaks. Unknown/inaccessible evidence is not success |
| Evidence | run_meta.json, events.jsonl, summary.json if produced, console log, exit status, gate report and sanitized supporting evidence |

Use PASS only for a complete gate. Separate FAIL (observed violation) from
BLOCKED (no access, missing mandatory measurements/evidence), and report
functional correctness separately from resource comparability. Do not rely on
run_success alone; confirm cleanup and resource gates.

## 5. P1 — Bingrui: automate and harden measurements

### A3. Extend the controlled matrix runner (offline work in parallel)

Current [run_controlled_matrix.sh](../../../benchmark/scripts/run_controlled_matrix.sh)
defaults to the old local config, enumerates only four cells, continues after
failures, and can associate exit logs with the wrong run directory when a
prior directory exists. Update narrowly, with tests:

- [ ] Default to the strict GHCR config for the new campaign; provide explicit platform selection (existing three now, all five after adapter registration), modes, phase, repeats, output root, dry-run and explicit historical opt-in. Preserve existing legacy workflows; don't silently change previous archived results.
- [ ] Validate input arguments, supported platform names and config identity. Use unique campaign roots and attempt IDs; no overwriting. Capture per-run console, exit status, run metadata, evidence and final matrix report even on failure. Run sequentially, reference before idle during validation; fail fast on gate violation, classify and preserve any failure.
- [ ] Default validation to one session per cell. Do not automatically start pilot repetitions; require a passed ten-cell gate for the same config/code/environment and explicit approval to run the repeated campaign.
- [ ] Add a machine-readable validation/analysis utility (e.g. `benchmark/metrics/validate_run.py`) or equivalent existing module. Test successful reference/idle fixtures and negative fixtures (missing status, failed assertions, failed cleanup, missing evidence, incorrect idle count, partial logs). Add dry-run tests for 6/10-cell expansion and 50-run plan without cluster access.
- [ ] Produce per-cell and per-attempt status (PASS/FAIL/BLOCKED), artifact path, image and trace, code revision, cluster/measurement metadata; report planned vs executed vs skipped. Never infer PASS from CLI return code alone. Preserve the two separate historical and current campaigns.

### A4. Measurement comparability

- [ ] Keep the primary continuation metric `post_idle_checkpoint_verification_latency` (idle end through successful prior-checkpoint verification). Do not label `common_first_exec_latency` as pure startup or `post_idle_to_next_replay_completion` as pure resume latency. Use monotonic durations; keep actual idle overshoot visible.
- [ ] Compare CPU and memory only with documented accounting boundaries: Native Pod/SIGs Pod cgroups, Substrate worker-pod cgroup (runtime/worker overhead, not isolated actor usage), Batch workload, Fast guest and host VMM overhead. Do not equate guest-only with host-inclusive values. Where scope is different, present separately or mark as not comparable.
- [ ] During idle, collect passive host/control-plane samples and identity/source; confirm instrumentation itself cannot wake the sandbox. Preserve raw timestamped idle samples (the current driver keeps idle resource points in memory and emits aggregate integrals at idle_end), coverage and reasons. Detect counter resets, identity switches and missing intervals; do not integrate across different cgroups or fill missing data with zero. Test arithmetic and missing-data behavior.
- [ ] Summarize per-session and per-cell results with units, sample size, median/range, success/failure counts and resource availability. Treat three gaps from one trial as correlated, not three independent sessions. No final performance claim from single-session engineering validation.

## 6. P1 — Natalia (proposed): finish OpenSandbox integration

- [ ] Implement separate Batch and Fast adapters implementing the common adapter contract (acquire, execute_range, status, health/workspace/Django verification, lifecycle/resource observation, release/reclaim), with CLI/config registration and offline tests. Reuse shared workload/verifier/driver, not a second benchmark. Agree stable CLI names before adding to the matrix (proposed opensandbox_batch and opensandbox_fast).
- [ ] Confirm Batch can use the exact derivative image and Fast template builds from that exact image with the same trace; record template/guest provenance and command, effective resource controls, native idle policy, transport behavior and cleanup. Do not count a historical hello-world PoC as Scenario A validation.
- [ ] For Fast, verify bare-metal /dev/kvm, Firecracker readiness, networking, cgroup v2, XFS reflink, artifact store/template/pool readiness and actual guest limits. Document host-side physical reclaim. If the workload or resource accounting is incompatible, report a blocker instead of substituting a different workload.
- [ ] Run one reference and one idle validation for each adapter after offline tests and preflight; use the same acceptance gates. Coordinate with Bingrui on sampling boundaries and runner integration.

## 7. P2 — joint gate and exploratory campaign

| Platform | Reference validation | Idle validation | Proposed repetitions per mode |
| --- | --- | --- | --- |
| Native Pod | 1 | 1 | 5 |
| Agent Substrate | 1 | 1 | 5 |
| SIGs Agent Sandbox | 1 | 1 | 5 |
| OpenSandbox Batch | 1 | 1 | 5 |
| OpenSandbox Fast | 1 | 1 | 5 |
| Total | 5 | 5 | 50 repeated runs across both modes |

Only after all ten cells pass on the agreed campaign protocol, and after
reviewing environment comparability and measurement quality, approve the
repetitions (five per cell proposed, not irrevocably agreed). This is
10 validation + 50 exploratory runs excluding failures/retries. The 25 idle
runs in the repeated campaign alone schedule 25 × 3 × 243 = 18,225 seconds
of idle; plan sufficient reservation walltime for replay, deployment,
validation and cleanup as well. Use independent fresh sandboxes; record a
predeclared run order/cache policy and avoid overlap. Preserve failures and
report exclusions. If moving to a different environment, repeat the relevant
validation gates before collecting matched results.

Archive under a new, distinct campaign artifact directory (proposed
`artifacts/scenario-a-ghcr-status-api-20261210/` or dated by actual campaign
start), with a manifest, sanitized metadata, gate reports, raw logs/events,
and a short analysis under this week's research folder. Do not move or
overwrite `artifacts/sweperf-regen-20261207/`. Inspect logs for credentials,
tokens, private keys or other sensitive material before committing; keep
large binaries outside Git. Record checksums and locations of external artifacts.

## 8. Proposed ownership and immediate deliverable

| Work | Proposed lead |
| --- | --- |
| A0–A2: shared integration fixes and tests | Bingrui, coordinate shared files with Natalia |
| Grid'5000 preflight, Native Pod/Substrate validation | Bingrui |
| Agent Sandbox validation, published image maintenance | Natalia |
| A3/A4: matrix automation, gates, metrics and evidence | Bingrui |
| Batch/Fast adapters, Fast prerequisites and validation | Natalia, coordinate capacity/deployment with Bingrui |
| Ten-cell sign-off, repeated runs, analysis | Both |

**Immediate deliverable for Bingrui:** a small tested patch resolving the
entrypoint/config/cleanup issues, an auditable validation runner and four
Native Pod/Substrate validation outcomes (or explicit infrastructure blockers).
Share the gate report, commit SHA, tests actually run and remaining blockers
with Natalia. Do not independently implement the OpenSandbox adapters unless
ownership is agreed, launch the 50-run campaign, alter the trace/image,
weaken correctness checks, or extend to Scenarios B/C.

See also [preliminary analysis](scenario_a_preliminary_analysis.md) for
historical Path C evidence; that is not new campaign evidence.
