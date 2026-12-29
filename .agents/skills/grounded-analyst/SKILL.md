---
name: grounded-analyst
description: Use when building or changing the natural-language analyst, its tools, charts, exports or award recommendations.
---
# Tool-calling loop over the database
Tools: describe_data, run_readonly_sql, run_award_scenario(constraints), get_evidence(cell_id),
list_open_issues, make_chart(query_result_id, spec), export(query_result_id, xlsx|csv|pdf).
- Scenario constraints are parameters (qualified only, max vendors, excluded vendors, required
  coverage, FX, freight and discount assumptions), so unseen questions work.
- Tables and charts render from tool results, never from model-typed numbers.
- Before showing an answer, code checks that every number in the prose occurs in a tool result.
- Every answer states basis: lines covered, vendors excluded and why, assumptions, open issues.
- "Cleared the questionnaire" is a visible rule set (mandatory criteria plus attached proof).
  A claimed certificate with no document, or an expired one, is not a pass.
- If the data cannot answer, say what is missing and draft the clarification email.
