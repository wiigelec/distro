---
functional_set: FS-006
title: Dynamic Bootstrap Source Selection
design_revision: c5eb249b3a38a4ec6b2ab34fa244575f29f05e53
---

# FS-006 — Dynamic Bootstrap Source Selection

## Selected Design

Consume reviewed candidate Design at `c5eb249b3a38a4ec6b2ab34fa244575f29f05e53` for issue #27, subject to cumulative Acceptance. DP-002 establishes foreign-host selection and consistent handoffs; DP-003 establishes manifest-owned discovery, upstream verification and common resolved construction, including explicitly authorized reduced-assurance legacy verification for required sources. DP-001 and DP-004 through DP-006 retain their applicable authority. Historical Design bindings and evidence remain unchanged.

## Functional Outcome

On a qualified Arch host, establish exact source selections for the complete existing Stage 1 collection from installed package observations and authoritative upstream verification information before construction. Carry that selection through all Stage 1 operations using verified handoffs. Package-specific discovery is configuration, not application dispatch. Ordinary production remains independently configurable and uses the same construction engine.

## Included Scope

- Read-only installed Arch inventory, configured identity correspondence and version normalization for the existing eighteen upstream packages and three GCC supplementary sources; retain the two Distro-owned package identities.
- Upstream verification resolution (including source-specific legacy policy and recorded reduced assurance), common source acquisition, exact source pins, provenance, closed configuration and consistent handoff consumption.
- Migrate all three Bootstrap construction selections, preserve ordinary production and existing construction, qualification, isolation, Manage and publication behavior; remove redundant Bootstrap-specific static source pins and superseded paths.
- Coordinated historical requirement transition, mechanical coverage, configuration variation and complete clean qualified-host Stage 1 and independent ordinary production evidence.

## Excluded Scope

Additional foreign hosts, host package installation or upgrades, arbitrary latest-upstream selection, ordinary autonomous release discovery, Git snapshot construction, new package inventory, HMI redesign, new package formats, Manage upgrade/removal, Stage 2 and Distro-host self-replication, general workflow or recipe language.

## Completion Boundary

All required external sources are resolved and verified through configured mechanisms; a single exact selection is consumed across the three operations, with no fallback to maintained Bootstrap upstream pins. Existing package inventory, recipe behavior, ordering and output semantics remain except for justified compatibility adjustments. Run complete clean qualified-host construction and publication without reuse, fresh managed closure and independent Sed r1 production using matching exact general production selections. Demonstrate negative cases and differing compatible host observations without generic implementation changes. Complete canonical Validation, Semantic Review and intentional Acceptance into main.

## Planning and requirement transition

New FS-006 B/M requirements initially inactive; S requirements active. Preserve current active requirements and bindings until coordinated replacement and activation with implementation. See Plan for explicit transition inventory; no modification of historical normative text, Design binding or evidence. If further conflicts are discovered, return to Planning before changing enforcement.
