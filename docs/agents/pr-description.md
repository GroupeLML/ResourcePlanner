# Living PR description and traceability

Read the [shared governance and role read map](../../AGENTS.md) first. Section numbers retain their original governance meaning.

## 18. Pull requests

A PR should represent one coherent issue or sub-issue.

### Living pull request description and traceability

The opening PR description is the durable living technical delivery record for the authorized WorkItem. Make it sufficiently complete for a Product Owner, Architect, future Developer or maintainer to understand and evaluate the implementation without access to the originating agent conversation. Maintain current authoritative status in place rather than accumulating routine chronological handoffs.

Include, proportionally to the scope and complexity:

- **WorkItem and objective:** associated Issue, requested behavior, implementation scope, relevant accepted ADRs or architectural boundaries, and starting base/ref when relevant.
- **Current delivery state:** exact current or explicitly identified evidence head/base, implementation and phase status, current authorization boundary, outstanding gates and Draft/Ready disposition.
- **Implementation details:** concrete changes organized by affected component, subsystem or functional behavior.
- **Important design decisions:** choices, rationale, edge cases and trade-offs.
- **Changed files:** principal modified files and their responsibilities, with the exact GitHub change inventory when useful.
- **Preserved contracts and exclusions:** business authority, security, persistence, compatibility and unrelated behavior intentionally preserved.
- **Phase acceptance register:** for phased work, concise scoped dispositions, exact published/accepted heads, material findings and closure or outstanding status; distinguish publication, execution, architectural conformance, and WorkItem completion.
- **Validation coverage and actual results:** targeted and regression tests, actual executed results, unavailable/skipped checks, execution mode, deferred validation, exact-head workflow/job/test evidence where available, and significant historical references. Never transfer historical evidence to a later head or imply that a green no-op or skipped job executed a required check.
- **Production impact, rollback and risk:** migrations, configuration, startup, integrations, deployment and rollback considerations, applicable PMRA disposition, limitations and outstanding qualification/activation gates.
- **Durable technical and historical references:** accepted ADRs, implementation contracts, runbooks, immutable commit/blob references, CI runs and relevant review/finding records where applicable.

A small correction may use concise bullets; complex changes require more detailed structured sections. For exceptionally complex PRs, approximately 5,000–8,000 characters is a useful editorial target, not a hard cap, minimum, maximum or acceptance criterion. Preserve material information even when the target must be exceeded. Do not inflate descriptions mechanically or substitute a reference to a chat handoff for the durable record.

Maintain the opening description by updating affected sections and the phase acceptance register when scope, decisions, validation, production impact, findings or handoff status materially change. Do not append routine DEV/Architect/PO handoffs as a chronological transcript. Preserve detailed technical decisions, material historical findings, limitations, actual test results and exact evidence references in appropriate durable repository documentation and GitHub records. Detailed historical findings, superseded evidence and phase history may be kept in linked durable records. A linked historical record must be identifiable, accessible and sufficiently complete; neither a chat-only summary nor a mutable status label is a substitute.

When substantially consolidating an existing description, first verify that all material history is retained in durable repository records. If a verbatim archive is used, preserve its exact content and source identity in an independently verified retained repository reference; identify it as historical, not current implementation or acceptance authority. Link the immutable archive and its metadata from the replacement description. Coordinate with active writers, reread the current description and relevant refs immediately before replacement, stop on unexpected change, and independently reread the persisted replacement. Do not delete the retained archive or introduce historical archive content into application deployment merely to shorten a description.

An early Draft checkpoint must identify outstanding executable validation and must not claim completed acceptance. Keep the description accurate; do not overwrite historical facts, claim tests not run, relax traceability, or waive architectural, security, qualification, production-risk, merge or roadmap gates. The Product Owner checks traceability before merge authorization and may request a bounded description update. The repository remains authoritative over the description and orchestration conversation.

This requirement concerns the opening PR description, not routine PR conversation comments. Preserve existing write-restraint rules for orchestration messages and ordinary read-only reviews. Exceptionally authorized Architect implementation follows the same description standard.

Do not mix unrelated cleanup into the same PR.
