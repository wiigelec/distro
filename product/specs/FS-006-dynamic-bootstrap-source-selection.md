# FS-006 — Dynamic Bootstrap Source Selection Normative Requirements

Evaluation classifications: **M** mechanical; **S** semantic; **B** both. Requirements are active unless explicitly marked inactive. Initially inactive M/B requirements require Planning-owned activation coordinated with Build enforcement and exact mechanical bindings. Historical obligations remain active until coordinated replacement; inactive requirements do not establish compliance.

### FS-006-NR-001 — Installed Host Observation
**Classification: B**
**State: Inactive**

For foreign-host Bootstrap, Build shall read the installed Arch package database without changing host packages, retain complete observed versions and resolve only configured required counterparts, rejecting missing, malformed or ambiguous observations. Neither synchronized repository versions nor latest upstream releases shall determine selection.

### FS-006-NR-002 — Authoritative Discovery Configuration
**Classification: B**
**State: Inactive**

Unique authoritative package manifests shall define source provenance, verification requirements, package identity, dependencies and applicable primary/supplementary discovery policy. Configured correspondence and normalization shall establish compatible upstream release identities from installed observations; concrete selected versions and digests shall reside in resolved selections, not maintained discovery policy. Unsupported or ambiguous policy shall fail closed. Manifests shall not contain construction commands or select concrete versions.

### FS-006-NR-003 — Upstream Verification Resolution
**Classification: B**
**State: Inactive**

Build shall establish exact source verification values from configured authoritative upstream information, authenticate applicable signatures with established trust, and derive SHA-256 from other verified source bytes only after successful authoritative verification. Verify all selected primary and supplementary bytes before extraction or recipe execution. Reject missing, ambiguous, inconsistent, unsupported or invalid verification information and bytes; no unconfigured fallback or checksum of unverified bytes shall establish authenticity. Retain verification provenance.

### FS-006-NR-004 — Complete Exact Resolved Selection
**Classification: B**
**State: Inactive**

Before initial cross-toolchain construction, establish one complete exact resolved catalog for all selected Stage 1 operations and supplements. Maintained Bootstrap lists shall select source identities, distinct ordered operations and Bash recipes without maintained upstream release pins or version-specific digests; resolved selections shall supply exact versions, verification values and required dependency identity selections through the common contract. Deduplicate equivalent selections and reject conflicts. Preserve prescribed ordering, manifest dependency authority, distinct intentional ordinary selections and immutable local provenance. Construction shall not independently discover or substitute versions.

### FS-006-NR-005 — Consistent Verified Handoffs
**Classification: B**
**State: Inactive**

The verified Stage 1A and Stage 1B handoffs shall convey and bind the same exact resolved catalog and discovery/verification provenance, rejecting missing, altered or inconsistent selection information before dependent construction. Later stages shall not reselect sources from changed host observations or depend on preceding private workspaces. Preserve applicable host qualification, source verification, artifact integrity, portability and completion checks.

### FS-006-NR-006 — Native Collection and Independent Production
**Classification: B**
**State: Inactive**

Preserve the existing complete native package inventory, exact selected identities, independent package staging, authoritative dependency closure and ordinary production independence. Distro-maintained identities and versions shall remain Distro-owned with immutable local-source provenance. Demonstrate the FS-004-NR-013/018/019 proof using matching exact general production selections, including the selected Sed version and r1, without ordinary production requiring Arch discovery or Bootstrap-specific inputs.

### FS-006-NR-007 — Generic Discovery and Construction Boundary
**Classification: S**

Package-specific discovery information shall be maintained in configuration; reusable mechanisms shall interpret it without package-name-specific dispatch for supported discovery behavior. Bootstrap shall coordinate common selection, acquisition, verification and construction capabilities, not introduce a parallel engine, dependency authority, publisher or configurable programming language. Preserve applicable historical active obligations and component boundaries.

### FS-006-NR-008 — Dynamic Selection Regression Evidence
**Classification: B**
**State: Inactive**

At the tested FS-006 revision, demonstrate compatible variation in installed observations without generic implementation changes, rejection of invalid discovery, verification and handoff inputs, and new complete clean qualified-host Stage 1 construction/publication with actual upstream verification for all required sources and independent ordinary production proof. Record resolved selections, provenance, host observations, commands/results, artifacts and tested revision; distinguish fixtures from functional evidence and preserve historical evidence.

### FS-006-NR-009 — Mechanical Evaluation Coverage
**Classification: M**
**State: Inactive**

Every active mechanically classified FS-006 requirement shall have exact bindings to registered required product validation tasks. Coordinate superseded requirement inactivation and binding removal with replacement activation and enforcement; preserve other active coverage. Canonical Validation shall fail when an applicable required task fails.

### FS-006-NR-010 — Scope Review and Acceptance
**Classification: S**

FS-006 shall remain within its selected scope, excluding ordinary autonomous discovery, additional foreign hosts, host package installation, HMI redesign, Stage 2 and Distro-host self-replication. Evaluate the complete candidate semantically against its exact reviewed Design, Planning, applicable active requirements and new qualified-host evidence. Mechanical Validation alone shall not constitute Acceptance; intentional integration into main is required.

### FS-006-NR-011 — Scoped Legacy Verification and Provenance
**Classification: B**
**State: Inactive**

Where authoritative upstream verification requires a legacy digest or expired signing credential, Build shall enforce explicit source-specific manifest authorization scoped to the authorized signer and applicable exception. An expired-credential exception shall require cryptographically valid signature evidence with asserted signature creation time within the applicable credential validity period; record the reduced assurance of that asserted time. Reject revoked, unauthorized, invalid or improperly bound credentials and signatures, unauthorized weak digests and expiration exceptions, missing verification evidence and mismatched bytes. Unrelated expired historical subkeys shall not alone invalidate an otherwise acceptable signature. Record applicable authorization, verification evidence and reduced-assurance provenance without globally weakening verification or silently falling back.
