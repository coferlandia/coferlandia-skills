# Coferlandia architecture assessment method

Use a lightweight QAW/ATAM-inspired method, not a standards checklist.

1. Establish business goals, constraints, critical flows and stakeholders.
2. Prioritize three to six quality attributes.
3. Express critical scenarios as source, stimulus, environment, response and measurable response.
4. Trace scenarios to decisions and implementation/operational evidence.
5. Identify sensitivity points, trade-off points, risks and risk themes.
6. Score likelihood and impact from 1–5 only as prioritization support.
7. Record confidence (`low|medium|high`) and trend (`improving|stable|worsening`).
8. Add economic context: remediation effort, recurring interest, change frequency and leverage.
   For material security/trust-boundary findings, read `security-proportionality.md` and compare
   the simplest sufficient control with additional complexity and its lifecycle risk/cost.
9. Apply Materiality Gate and treatment (`act-now|plan-soon|monitor|accept|no-action`).
10. Produce a maintenance Epic candidate only for `act-now`/`plan-soon` work with net value.

Qualitative health states are `healthy`, `attention`, `at-risk`, and `unknown`. Never create an
aggregate architecture-health percentage.
