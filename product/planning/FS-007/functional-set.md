---
functional_set: FS-007
title: Human-Machine Interface
design_revision: d87cabd28d01b2a47e5db3b267faaf50652b8ea1
---

# FS-007 — Human-Machine Interface

## Selected Design

Consume the reviewed candidate Design at `d87cabd28d01b2a47e5db3b267faaf50652b8ea1` for issue #29, subject to cumulative Acceptance. DP-007 establishes common operator-facing presentation as a cross-cutting concern. DP-001 through DP-006 retain their authority over product components, Bootstrap coordination, source selection and verification, construction, Manage operations, artifact semantics and native execution. Preserve the accepted FS-001 through FS-006 functional behavior, applicable active requirements, historical Design bindings and evidence.

## Functional Outcome

An operator invoking any maintained Distro CLI operation receives immediate appropriate feedback, understands the operation and its context, sees the current activity and elapsed time during lengthy work, and can distinguish success, failure, reuse and work not executed. Human-facing execution transcripts use consistent GVE-inspired functional sections, subordinate activities and final summaries without importing GVE's execution model. Host qualification and other evaluations expose actual requirements, observations and outcomes. Each actual package construction identifies its selected package/version, construction operation and independently monitorable diagnostic log before recipe execution; detailed build output stays in that log, not the primary terminal. Artifact-producing operations identify actual outputs and locations, with truthful creation, verification, publication and reuse statuses. Existing operational meaning and authoritative machine-readable results remain intact.

## Included Scope

- Common immediate invocation feedback, operation identification, applicable context, numbered functional sections, subordinate activities, truthful progress and elapsed-time indication, status and concise final summaries. Use product functional nomenclature, not repository development phases or Bootstrap stage numbers, for presentation.
- Interactive in-place activity refresh and readable redirected/non-interactive transcripts with continuing feedback; retain appropriate help, argument-error and machine-readable output contracts.
- Authoritative discovery and evaluation presentation, including host qualification and preflight requirements versus actual observations, source/package identities and exact selected versions, verified/recovered selections and verification outcomes, including applicable reduced-assurance information.
- Per-construction-operation readable, live-monitorable logs for detailed recipe/subprocess stdout and stderr; distinct repeated package operations, log location before execution, elapsed timer, concise diagnostics, retention on success/failure, prevention of unlogged recipe execution when a required log cannot be established and truthful reporting of logging failure after execution begins.
- Explicit identification of operator-relevant source outputs, construction logs, handoff archives and completion metadata, package artifacts, repository publication destinations, installed roots and installed state at their actual creation, verification, publication, installation or reuse boundaries. Do not enumerate transient compiler intermediates or imply overall success from partial outputs.
- Consistent presentation across host and native execution through the existing parameterized Build engine; preserve Bootstrap coordination, independent ordinary production and standalone/nested Manage ownership. Consolidate repeated presentation behavior where appropriate without adding an orchestration engine.
- All maintained execution forms listed below, supporting options and applicable success, failure, reuse and no-work paths. Update affected operator documentation and mechanical evaluation coverage; demonstrate the representative workflows and preservation of existing semantics.

## Maintained CLI Scope

| Component | Invocation or operation |
| --- | --- |
| Build | `cross-toolchain --check-host` |
| Build | `cross-toolchain --root PATH` |
| Build | `cross-chroot --root PATH --cross-toolchain ARTIFACT` |
| Build | `distro-buildroot --root PATH --cross-chroot ARTIFACT --publish REPO` |
| Build | `--package NAME --root PATH --repo REPO --publish REPO`, including supported explicit source catalog/operations |
| Manage | `create` |
| Manage | `verify` |
| Manage | `publish` |
| Manage | `verify-repo` |
| Manage | `install` |
| Manage | `verify-installed` |

These are existing functional invocation forms, not new syntax. Preserve supported options and argument semantics; standalone and nested Manage activities remain identifiable with their actual ownership. Help, invalid invocation diagnostics and authoritative machine-readable interfaces receive appropriate responsive output without corruption of their existing contracts.

## Excluded Scope

Graphical or dashboard interfaces; generalized logging/event or workflow frameworks; GVE as a runtime dependency; new component or execution engine; changes to source selection, package inventory, recipes, dependency authority, sequencing, verification policy, artifact formats or publication/installation semantics unrelated to DP-007; consequential CLI syntax or machine-readable contract changes without separate Design authority; unrelated cleanup or optimization under issue #28; additional foreign-host support; new Manage operations; Stage 2, Install implementation and Distro-host self-replication.

## Completion Boundary

All maintained CLI forms exhibit the selected common presentation contract. Announce material work before it begins, provide visible continuing activity and elapsed duration without relying on subprocess output, and display actual outcomes and output locations. Demonstrate host qualification requirements and observations, including missing or incompatible capabilities. Demonstrate live independent monitoring of dedicated construction logs while the primary terminal remains concise, distinct logs for repeated operations, retention on success/failure, and explicit failure when a required log is unavailable. Distinguish candidate, verified, published and reused artifacts, preserve true failure propagation and all applicable verification/publication gates, and do not present work not executed as successful.

Demonstrate a complete clean qualified-host Stage 1A through 1C workflow using the accepted dynamic selection and verified handoffs; demonstrate standalone Manage creation, verification, publication, repository verification, installation and installed-state verification, nested Manage activities, and independent ordinary production using matching exact general selections with Bootstrap-specific inputs unavailable. Use the established Sed r1 proof as the representative ordinary production workload. Exercise verified reuse, negative cases, interactive and redirected output, and delayed/silent activities; record actual commands, tested revision, relevant transcripts, observations, log and artifact paths/results, and evidence of preserved behavior. Controlled fixtures supplement rather than replace applicable qualified-host functional evidence. Preserve historical evidence without rewriting previous transcripts.

Complete canonical Validation and cumulative Semantic Review against the exact selected Design, reviewed Planning, applicable active requirements and current functional evidence. Mechanical Validation alone does not establish usability or Acceptance; Acceptance requires intentional integration into `main`.

## Planning and requirement transition

This Functional Set selects the bounded scope and completion outcome. Subsequent Planning establishes the Plan, individually identifiable normative requirements and evaluation classifications, including the exact terminal organization, functional section boundaries, responsiveness and timing criteria, log paths/naming and lifecycle, output routing, failure handling consistent with DP-007, documentation and evidence obligations. Ordinary internal mechanisms remain Build decisions within reviewed contracts.

New mechanically classified requirements are initially inactive until coordinated implementation and exact registered mechanical bindings are available; semantic-only requirements are active when established. Preserve all existing active and inactive requirement states and bindings at Functional Set selection. No historical implementation evidence is reclassified as evidence of FS-007 behavior. If Planning identifies a conflict with an earlier normative obligation, return to Planning for explicit coordinated transition before changing enforcement; return to Design if a consequential decision beyond the selected Design is required. Complete Planning Review before Build.
