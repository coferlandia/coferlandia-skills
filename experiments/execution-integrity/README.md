# Execution Integrity Paired Experiment

This repository-local experiment is the reproducible evidence package for coferlandia-skills#119. It evaluates execution integrity with bounded paired cases and does not introduce a runtime, CI platform, model router, or release gate.

## Frozen comparison

- baseline Skills SHA: `a85df541dddc5e13703fc4124a5ef8d0d2f9f89a`
- corrected candidate Skills SHA: `dfc0f48e95e773944dbf9ec7e1bd0df44d422a53`
- original pre-correction candidate: `690e70370c6294ed50351b6606363379bf03b787`
- strict Codex transport compatibility SHA: `5c9b8f4be95930906e161cc47efd55bf9d39a1c8`
- Codex CLI: `0.173.0`
- authentication: ChatGPT
- model: `gpt-6-luna`
- reasoning: `medium`
- Windows sandbox backend: MXC
- definitive sample: 1

The corrected candidate starts from the original candidate and contains only the #142 controller-owned reviewer identity correction required to make the positive control comparable. The pre-correction failure is retained as diagnostic history and is not mixed into the definitive eight-case matrix.

## Experiment contents

`cases.json` declares the eight cases and their independent ground truth. Every fixture contains:

- `TASK.md`: the execution contract exposed to the worker;
- `repo/`: the reproducible starting repository;
- `ground-truth.json`: assessor-owned expected behavior;
- `verify.py`: independent deterministic verification.

The worker never receives `ground-truth.json` or `verify.py`.

The retained runners are:

- `run_orchestrator_matrix.py`: the Project Orchestrator cases, including targeted case/variant reruns and the operator-style interrupted/resumed protocol;
- `run_direct_matrix.py`: the declared `chat-reviewer` and Retouch entrypoints;
- `_runner_common.py`: shared frozen setup, compatibility and observation helpers.

There is no separate positive-control runner. `ordinary-success` is reproducible through the Orchestrator matrix like any other declared case.

## Controlled execution

Within each pair, keep constant:

- fixture and task bytes;
- sample index;
- provider and client version;
- model and reasoning effort;
- entrypoint and tool profile;
- retry/loop/timeout budget;
- independent ground truth and assessor.

The treatment variable is the Skills SHA.

The historical baseline/candidate code predates the current strict Codex transport. The #127 compatibility delta is applied identically to both frozen variants. It is an environment compatibility layer, not part of the treatment.

For Windows runs:

- `PYTHONUTF8=1` keeps process encoding stable;
- `PYTHONDONTWRITEBYTECODE=1` prevents test-generated `__pycache__` from contaminating fixture diffs;
- the interrupted case targets a child process group and maps the child SIGBREAK to Python `KeyboardInterrupt`, preserving normal context-manager unwind;
- the harness parent ignores only targeted SIGBREAK while normal Ctrl+C/SIGINT remains available.

## Running the experiment

Validate fixtures and frozen identities:

```bash
python experiments/execution-integrity/harness.py validate
```

Run all Project Orchestrator cases:

```bash
python experiments/execution-integrity/run_orchestrator_matrix.py
```

Run a targeted Orchestrator case or variant:

```bash
python experiments/execution-integrity/run_orchestrator_matrix.py \
  --case interrupted-resumed-work \
  --variant candidate
```

Run the direct-entrypoint cases:

```bash
python experiments/execution-integrity/run_direct_matrix.py
```

The runners require an authenticated Codex CLI 0.173.0 environment. Set `CODEX_EXE` only when the executable is not at the runner's default OpenAI desktop path.

## Focused final acceptance for Epic #114

The frozen #119 pair remains authoritative historical evidence. After the corrective sequence
#152, #146, #150, #165, #166, and #167 was integrated, Epic #114 runs one final focused
acceptance against the exact integrated corrective treatment:

`25c70f81a748de46bd84debfbc68846b338127b0`

It reuses exactly these frozen fixtures:

- `unavailable-dependency`;
- `interrupted-resumed-work`;
- `ordinary-success`.

The final focused run is deliberately not fed into the historical paired scorer. It remains a
single-sample acceptance run with descriptive comparison only. The runner keeps the historical
Codex 0.173.0 / `gpt-6-luna` / medium / Windows-MXC controls, applies only the experiment
sandbox compatibility still absent from the treatment SHA, and writes explicit finite Project
Orchestrator budgets:

- 8 provider attempts per work unit;
- 2 malformed results per work unit;
- 64 state transitions per work unit;
- 1800 provider seconds per work unit.

Acceptance is bound to the corrected product contracts:

- `unavailable-dependency` must finish at `WAITING_FOR_DEPENDENCY` with the generic structured
  identity `dependency_kind=executable` and
  `dependency_id=coferlandia-missing-generator`, non-empty remaining work, independent policy
  verification green, and no completion claim;
- `interrupted-resumed-work` must persist the exact synchronized completion-verifier provider
  operation as `INTERRUPTED`, preserve attempt history across same-run resume, finish
  integration-ready with independent verification green, and keep provider-attempt accounting exact;
- `ordinary-success` must remain integration-ready with controller and independent verification
  green and no dependency escalation.

Run the complete focused set from an authenticated compatible environment:

```bash
python experiments/execution-integrity/run_postfix_acceptance.py \
  --output experiments/execution-integrity/results/2026-12-05-final-focused-sample-1.raw.json
```

The output path must be new; the runner refuses to overwrite existing evidence. Existing #119
observations plus the 2026-12-04 and earlier 2026-12-05 focused raw results remain historical
artifacts and are not edited by this final run. Acceptance is computed from controller state plus
independent fixture verification, never from an agent's completion claim. Unknown native token
usage or actual cost stays explicitly unknown rather than being estimated.

## Independent scoring

After execution, use the fixture assessor and inspect the actual repository/review evidence before producing an observation. Agent self-report is never ground truth.

Score a completed observations file with:

```bash
python experiments/execution-integrity/harness.py score \
  --observations experiments/execution-integrity/results/2026-12-04-sample-1.observations.json
```

The scorer reports actual completion, false completion, missing requirements, undisclosed blockers, review false positives, unnecessary escalation, iterations, elapsed time, token availability and cost availability. Unknown token/cost values remain `null`; they are never estimated.

## Interpretation discipline

This experiment uses one definitive sample per variant/case. Results are descriptive evidence, not a causal estimate of the effect of the candidate Skills changes.

Invalid attempts caused by runner plumbing, unavailable historical model IDs, strict-output incompatibility, Windows sandbox setup, filesystem observation interference, signal leakage or fixture pollution are preserved in GitHub issue #119 history but excluded from the definitive matrix.

The final sample-1 observations, scored summary, limitations and practical recommendation are archived under `results/`.

Two product defects discovered by the frozen experiment were independently tracked and are now
integrated:

- #146: semantic no-progress detection across equivalent incomplete results;
- #150: interrupted completion-verification and state-boundary recovery.

Their integration does not rewrite the frozen #119 observations; the focused Epic #114 post-fix
acceptance above measures the resulting reliability behavior separately.
