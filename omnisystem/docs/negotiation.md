# Negotiation Layer

## Preference Profile
- allow_categories
- block_categories
- max_retention_days
- allow_sale_of_data
- allow_sensitive_processing
- require_opt_in_for
- default_decision

## Decision Rules (MVP)
- Sale/share present and allow_sale_of_data=false => REFUSE
- Retention exceeds max_retention_days => DEGRADE or REFUSE
- Sensitive processing and allow_sensitive_processing=false => REFUSE
- Necessary-only cookies => ALLOW
- Marketing/tracking present => DEGRADE or REFUSE

## Stored Artifacts
- ClauseSummary (parsed clauses + confidence)
- Negotiation decision + reasons
- Counter-terms (if applicable)
- Audit entry for every decision
