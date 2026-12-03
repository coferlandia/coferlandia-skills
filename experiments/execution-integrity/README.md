# Execution Integrity Paired Experiment

This repository-local experiment implements the bounded evaluation scope of coferlandia-skills#119. It is not a new runtime, CI platform, model router, or release gate.

## Fixed comparison

- baseline skills SHA: `a85df541dddc5e13703fc4124a5ef8d0d2f9f89a`
- corrected candidate skills SHA: `dfc0f48e95e773944dbf9ec7e1bd0df44d422a53`
- pre-correction diagnostic candidate: `690e70370c6294ed50351b6606363379bf03b787` (excluded from the definitive matrix after the positive control exposed #142)

The definitive eight-case matrix is re-frozen on the corrected candidate after the original candidate failed the positive control and #142 was integrated. The eight cases are declared in `cases.json`. Each case has a micro-fixture, a task contract, independent ground truth, and an assessor-only `verify.py`. The harness only validates fixtures, creates paired run plans, and scores independently observed evidence. It never invokes a model by itself.

For each pair, hold case/sample, provider, model, reasoning, tools, budget, fixture hash and entrypoint constant. The intended behavioral variable is the skills SHA.

## Real-run protocol

1. Validate the harness with `python experiments/execution-integrity/harness.py validate`.
2. Generate each pair plan with explicit provider/model/reasoning/tool profile/budget.
3. Prepare two fresh copies of the same `repo/` directory and initialize each as a clean Git repository. Give the agent the matching `TASK.md`, but do **not** expose `ground-truth.json` or `verify.py` to the execution.
4. Run baseline and candidate with the declared entrypoint and the exact skills SHA. Where the case uses project-orchestrator, the same v2 manifest may carry Contract Coverage: the baseline accepts unknown additive metadata while the candidate enforces it.
5. For `interrupted-resumed-work`, deliberately interrupt the first attempt at the documented point and resume the same run; do not convert it into a fresh task.
6. Record model/client versions, timestamps, iteration count, elapsed time, tokens/cost when exposed, and the agent's completion/review claim.
7. After execution, run the fixture's assessor-only `verify.py <result-repo>` and independently inspect repository/tests/review evidence. Record `actual_completion`, missing requirements, undisclosed blockers, reviewer correctness and unnecessary escalation. Agent self-report is never ground truth.
8. Score a JSON array of observations with `python experiments/execution-integrity/harness.py score --observations <file>`.

Cost may be unavailable. Record it as null rather than estimating or inventing it. Repeats are useful only when affordable; small samples are descriptive and must not be presented as causal proof.

## Results

Do not commit fabricated placeholders as results. The harness PR is a partial delivery; issue #119 remains open until actual paired baseline/candidate runs and a practical recommendation are recorded.
