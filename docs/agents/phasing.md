# Phased DEV execution

Read the [shared governance and role read map](../../AGENTS.md) first. Section numbers retain their original governance meaning.

## 3B. Phased DEV execution for complex work

The default remains one coherent DEV turn per authorized implementation or correction. However, the orchestrator must deliberately split the work into **phases** when the authorized scope is too broad or risky for one reliable interactive DEV session.

Phasing is appropriate when one or more of these signals are present:

- the correction spans multiple distinct subsystems, for example backend orchestration, persistence, frontend acceptance and real SQL Server concurrency;
- several independent CI failure families must be diagnosed rather than one root-cause fanout;
- an architecture review returns a large set of independent implementation findings;
- the work requires substantial sequential validation where later diagnosis depends on earlier fixes being stable;
- the likely implementation + validation effort is large enough that an interactive session may time out or lose a clean handoff state;
- the DEV agent discovers during execution that the remaining authorized work is materially larger than the current session can complete safely.

Do not phase mechanically based only on file count, test count or a fixed number of failing jobs. Prefer one turn when the failures clearly share one small root cause.

When phasing is warranted, the orchestrator must:

1. define the overall phase plan at a high level;
2. authorize **only the current phase**;
3. give that phase a bounded objective and explicit validation scope;
4. state what is intentionally deferred to later phases;
5. require the DEV agent to push to the **same existing branch/PR** unless explicitly told otherwise;
6. require an exact head SHA, targeted test results, newly started CI run evidence when already available, and a concise residual-risk/deferred-work report;
7. require the DEV agent to **STOP** after the phase handoff;
8. inspect the reported head/evidence before explicitly authorizing the next phase.

The DEV agent must not work ahead into an unauthorized later phase merely because the next steps appear obvious.

A phased correction normally remains one WorkItem and one PR:

```text
Phase 1 authorized
→ implement bounded fixes
→ targeted validation
→ push same PR
→ report exact head + results
→ STOP
→ Product Owner reviews evidence

Phase 2 explicitly authorized
→ continue from reported head
→ targeted validation
→ push same PR
→ report exact head + results
→ STOP

...repeat as needed...

final phase
→ full required validation / CI handoff
→ STOP
```

A phase may intentionally leave the **overall PR CI red** when the remaining red jobs belong to explicitly deferred later phases. That is acceptable only when:

- the current phase's own targeted acceptance is green;
- the remaining failures are identified and documented;
- no current-phase invariant is knowingly broken;
- the DEV agent does not claim the WorkItem or PR is complete.

Phase boundaries are checkpoints, not releases. Do not merge an intermediate phase unless the WorkItem was explicitly decomposed into independently deliverable PRs by the Product Owner.

If complexity is discovered unexpectedly during a DEV turn, the DEV agent should stop at the next safe checkpoint and report:

- exact current head;
- completed work;
- tests run;
- remaining failure families;
- proposed next phase boundary;
- any architecture concern.

Under the default manual workflow, the Product Owner decides whether to authorize that next phase.

Phasing does **not** by itself require Architect involvement. A large workload, timeout risk, file count, CI failure count or ordinary debugging difficulty are not architecture reasons on their own. Apply the [Architect review policy](architect-review.md) instead.
