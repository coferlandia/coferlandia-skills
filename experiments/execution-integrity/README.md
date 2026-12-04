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

Two product defects discovered by the experiment remain independently tracked:

- #146: semantic no-progress detection across equivalent incomplete results;
- #150: interrupted completion-verification recovery re-enters runaway coding/fix loops instead of converging.
