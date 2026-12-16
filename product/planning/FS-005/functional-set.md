---
functional_set: FS-005
title: Configuration-Driven Build Construction
design_revision: c55e3bddf2a8ce9cc836c3fd04aa1fc804498cc5
---

# FS-005 — Configuration-Driven Build Construction

## Selected Design

Consume the reviewed candidate Design at `c55e3bddf2a8ce9cc836c3fd04aa1fc804498cc5` for issue #26, subject to cumulative Acceptance. DP-001 establishes explicit configuration interfaces; DP-002 establishes Bootstrap coordination, host resilience and temporary filesystem boundaries; DP-003 establishes configuration authority, common selection resolution, construction sequencing, verification authority and the parameterized engine; DP-004 and DP-005 preserve Manage responsibilities; DP-006 establishes common native execution and ordinary production independence. The historical Design bindings and Acceptance evidence of FS-001 through FS-004 remain unchanged.

## Functional Outcome

The existing Stage 1A, 1B, 1C and ordinary production invocations execute through the same parameterized Build construction engine. Bootstrap coordinates stage requests and verified handoffs; ordinary production selects construction independently of Bootstrap-specific configuration or implementation. Compatible changes to explicit source selections and qualified foreign-host observations are consumed through configuration without requiring corresponding changes to generic construction behavior. All applicable existing functional and integrity obligations remain satisfied.

## Included Scope

- Common manifest, exact source-selection, construction-operation and execution-configuration contracts, including explicit verification authority and execution-derived inputs.
- Consolidation of Build selection and dependency resolution, including repeated construction operations, verified prerequisite providers and distinct construction versus installed relationships.
- Common construction engine for controlled host execution and isolated native execution, temporary filesystem and independently staged package outputs, and applicable completion verification.
- Migration of the existing Stage 1 and ordinary production paths, removal of duplicate source registrations and obsolete implementation or evaluation mechanisms, and production independence from Bootstrap-specific configuration.
- Configuration-driven host qualification preserving the existing supported host and functional preflight policy.
- Current active FS-001 through FS-004 obligations, exact mechanical evaluation coverage, complete clean qualified-host Stage 1 regression, and independent ordinary production verification.

## Excluded Scope

Dynamic Arch package/version discovery and autonomous upstream selection; host package installation; HMI or CLI redesign; package inventory or release upgrades merely to modernize selections; new package or repository formats; general Manage upgrades/removal or rollback; Stage 2 and final self-replication; a generalized configurable workflow or command language.

## Completion Boundary

All four invocation paths consume the common resolved construction contract and use the common construction engine. The selected existing package inventory, sources, interfaces and output semantics are preserved. Demonstrate clean Stage 1 construction and publication without reuse, then independent ordinary production from a fresh Manage-installed environment without original Bootstrap workspaces or Bootstrap-specific selections/recipes. The representative workload remains the FS-004 Sed r1 proof. Demonstrate applicable negative cases and configuration variation without modifying generic implementation; complete canonical Validation and Semantic Review against the consumed Design, Plan and active requirements. Acceptance remains intentional integration into `main`.

## Planning and requirement transition

New FS-005 mechanically classified requirements are initially inactive until their corresponding implementation and exact mechanical bindings exist; semantic-only scope and architecture obligations are active. Planning owns activation, coordinated with Build and review. Existing requirement identities, text, classifications and states remain unchanged in this increment; FS-002-NR-009 and FS-003-NR-001/004 remain inactive. The FS-005 Plan explicitly supersedes conflicting historical technical selection-layout and implementation-organization decisions for this refactor, not existing normative obligations or historical evidence. If an existing normative obligation cannot be preserved with the reconciled technical contract, return to Planning to introduce a replacement and coordinate the state and binding transition before removing its enforcement.
