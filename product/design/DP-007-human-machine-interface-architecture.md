---
doc_id: DP-007
title: Human-Machine Interface Architecture
depends_on:
  - DP-001
  - DP-002
  - DP-003
  - DP-004
  - DP-005
  - DP-006
---

# Human-Machine Interface Architecture

## Purpose and ownership

Distro provides an operator-facing terminal interface through the primary component entry points established in DP-001. An operator can identify the requested activity, understand its inputs and progress, distinguish its outcomes, and locate its products and diagnostics without inspecting implementation source or following verbose construction output.

The HMI is a cross-cutting product concern, not a fourth primary component, a separate execution engine, or an authority over Build, Manage, Install, or Bootstrap. The existing components own their respective behavior, selections, evaluations, state transitions and results. The HMI observes and communicates this information. The same presentation meaning applies to Bootstrap and ordinary product operation, including nested Manage operations invoked by Build.

A component communicates the relevant operational facts and outcomes to presentation through an explicit interface. Presentation does not independently resolve sources, qualify a host, infer package ownership, verify artifacts, decide which work should execute, or reinterpret an operation's result. Shared presentation behavior may be realized by the simplest mechanism consistent with the component and repository ownership boundaries. No particular module location, event model, or additional architectural component is established here.

Human-facing presentation is not a replacement for authoritative machine-readable configuration, handoff metadata, package records, installed state, or other product results. Preserve existing supported command and machine-readable interfaces, verification gates, and operational semantics unless a separate Design decision explicitly changes them.

## Operational presentation

Distro presents operations in a consistent, sectionalized, line-oriented form. The GVE terminal transcript is the visual and organizational reference: operation identification, context, distinct numbered functional sections, subordinate activity sections, and a final summary. GVE's governed execution, task model, authority, and result representation are not imported into Distro.

An execution invocation identifies the component and functional operation immediately, before potentially lengthy qualification, configuration loading, discovery, or construction. Help, invalid invocation diagnostics, and machine-readable interfaces retain their appropriate output contracts and responsiveness.

The context communicates the applicable inputs and parameters needed to understand the operation, including relevant package identity, source selection, target, workspace, repository, or destination. It does not manufacture unavailable information or postpone initial feedback until discovery has completed.

The transcript groups material activities according to their functional meaning and substantially follows their actual execution order. Functional sections are distinguishable from subordinate activities, such as individual construction operations. Section and activity counts represent actual known work; when the total is not yet known, present the known information without an invented total. The convention scales to short commands as well as long or nested operations. Nesting preserves the responsible component and the relationship between each activity and its enclosing operation.

Product terminology identifies the work being performed, not repository Functional Sets, development phases, or Bootstrap stage numbers. Presentation grouping neither changes sequencing nor introduces a second orchestration model. Repeated messages that convey the same information are unnecessary.

## Responsiveness, progress and status

The operator receives immediate feedback for every supported CLI invocation. Material work is announced before execution. During a potentially long-running activity the interface continues to identify the current activity and communicate elapsed time, including when the underlying operation produces no incremental progress information. This applies to qualification, discovery, source acquisition and verification, restoration, compilation, compression, repository verification, installation, and other lengthy work as applicable.

When measurable progress is available, present it in terms appropriate to the activity, such as completed and total selected operations. The interface does not invent percentages, completion estimates, checks, or intermediate progress. Elapsed time indicates the duration of the observed activity, not proof that the underlying subprocess is advancing.

Running activity, completed success, failure, verified reuse, skipped work, warnings, and work not executed are distinguishable where applicable. Report elapsed duration when material timed activities complete. A reused operation is identified as reuse rather than announced or counted as a newly executed construction.

Interactive presentation refreshes running activity in place instead of repeatedly appending timer lines. Redirected and non-interactive presentation remains a readable sequential transcript, provides continuing activity feedback appropriate to that medium, and does not depend on cursor movement, color, or terminal-specific interpretation for meaning. No particular timer cadence, clock representation, visual decoration, or refresh mechanism is prescribed.

## Discovery, qualification, selection and verification

An operator-facing discovery or evaluation communicates the subject, the applicable information or criteria being sought, the actual observations, and the evaluated outcome to the extent relevant to the operation.

Host qualification and host preflight present the required capabilities and actual observations together: applicable system and architecture requirements, tools and accepted version criteria, compatibility, prerequisites, and isolation checks. Identify missing, incompatible, or unavailable capabilities and their evaluation result. An operation that stops on a failure does not present later checks as performed or successful.

The requirement side of this presentation comes from the existing authoritative configuration and evaluation contract; the observation side comes from the actual observation and evaluation. There is no separately maintained HMI inventory of host requirements or version pins.

Source and package selection communicate the actual selected identities and versions and relevant verification information. A frozen selection recovered from a handoff is identified as a recovered selection rather than a new independent discovery. Verification identifies the subject, relevant criteria or observations, and outcome. An authenticity or integrity claim is no stronger than the evaluation that established it.

## Construction presentation and diagnostic logs

For each actual construction operation, the common parameterized Build engine presents the selected package identity/version, construction operation, and sequence when known. Distinct operations that construct the same package, including separate compiler passes, remain distinguishable.

Before recipe execution, establish a dedicated log for that construction operation and identify its location in the primary terminal. The log contains the detailed recipe and construction subprocess output, including standard output and standard error, and is independently observable while construction runs. The operator can follow it from another terminal. Verbose configure, compiler, make, and recipe output is not streamed to the primary terminal.

The primary terminal retains the functional context, running elapsed time and meaningful progress, concise diagnostics, and actual outcome of the work. Preserve the log after successful and failed construction. Different construction operations do not overwrite or conflate one another's diagnostic records within a run.

The construction transcript distinguishes source preparation, recipe execution, Build staging, Manage creation, verification, publication, and verified reuse when those activities occur. It does not transfer the ownership of an activity merely because its result is displayed inside a Build invocation. The same construction presentation contract applies to host-executed Bootstrap construction and native buildroot execution. Ordinary production does not acquire Bootstrap-only presentation or execution dependencies.

A required construction log is an operator-visible result of the construction operation. If it cannot be established before recipe execution, report the failure and do not begin unlogged recipe execution. If logging fails after execution has begun, communicate that failure distinctly from the actual construction outcome; never claim the required log was retained completely when it was not, silently discard diagnostics, or substitute verbose streaming to the primary terminal. Preserve available diagnostic and operational state. The handling mechanism, failure propagation and interactions with existing publication gates are matters for bounded Planning consistent with this meaning.

## Artifacts and operation results

When a material operation produces an artifact, its presentation identifies the actual artifact and location at the appropriate creation boundary. When the operation verifies, publishes, installs, or reuses an artifact, presentation identifies the corresponding actual status and destination or result. Relevant identity, size, integrity information, or other useful metadata is displayed when known and applicable.

This includes source acquisition outputs, construction logs, Bootstrap handoff archives and completion metadata, created package artifacts, published repository artifacts and destinations, installed roots and installed-state locations, and other retained operator-relevant results. It does not require enumerating every transient compiler intermediate or expose unrelated filesystem state.

Distinguish created candidates, verified artifacts, published records, and reused outputs. Their authoritative meanings remain those established by DP-002, DP-003, DP-005 and DP-006. In particular, the HMI does not report a candidate as published before the publication gate, use a printed artifact path as proof of integrity, or describe an independently valid package as evidence that a whole Bootstrap collection completed.

## Completion and failure

Every execution command concludes with a concise summary of its actual outcome. Communicate relevant verification results, elapsed time, completed or reused artifacts and destinations, and diagnostic locations. A failed command identifies the affected activity or package and meaningful available reason, including the applicable log location and failure status where known. Differentiate completed work, failed work, and subsequent work not executed when that distinction matters to understanding the outcome.

Neither presentation of prior success nor the existence of partial outputs establishes success of the encompassing operation. Overall success is reported only once all required operational gates have passed. A presentation or diagnostic failure is not evidence of a construction or verification success or failure that did not actually occur. It must not be silently represented as an unqualified successful operator result when a required presentation or diagnostic outcome is missing.

## Progressive decomposition

This Design establishes the product HMI meaning applicable to Build, Manage and future Install operation. Bootstrap's current cross-toolchain, cross-chroot and distro-buildroot workflows, host preflight, ordinary package production, and standalone and nested Manage operations provide the initial reference cases. Their component boundaries, handoffs, and operational semantics remain unchanged.

Planning selects the bounded work, exact functional section boundaries, message format, log naming and locations, timing and refresh behavior, implementation interfaces and output routing, evaluation obligations, and representative workflows. It determines where existing behavior must be instrumented or adapted to preserve these semantics without introducing unrelated execution changes.

No graphical interface, interactive dashboard, generalized event framework, new package-management operation, Stage 2 functionality, or Install implementation is introduced by this Design. GVE remains a presentation reference rather than a dependency or a source of independent Product Design authority.
