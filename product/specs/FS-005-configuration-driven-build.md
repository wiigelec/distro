# FS-005 — Configuration-Driven Build Construction Normative Requirements

Evaluation classifications: **M** mechanical; **S** semantic; **B** both. Requirements are active unless explicitly marked inactive. Initially inactive mechanical/both obligations are activated by Planning in coordination with Build enforcement and exact mechanical evaluation bindings. Inactive requirements do not establish current compliance or Acceptance. Existing active FS-001 through FS-004 requirements remain controlling for their respective functional obligations.

### FS-005-NR-001 — Explicit Configuration Authority
**Classification: B**
**State: Inactive**

Build shall consume explicit static, discovered, resolved and execution-derived configuration through declared interfaces, preserving authoritative manifest requirements and static policy. Generic construction implementation shall not embed selected release values, observed foreign-host identities, or historical execution results in place of configuration, nor rely on undeclared configuration dependencies. Missing, inconsistent or unsupported required configuration shall fail closed.

### FS-005-NR-002 — Common Exact Source Selection
**Classification: B**
**State: Inactive**

Build shall establish equivalent release-specific source and verification selections once in shared non-Bootstrap configuration and allow construction operations to reference them without duplicate registration. Distinct intentional selections remain representable; conflicting source identities or expected verification values shall be rejected. Preserve manifest authority, independently established verification values, supplementary source selection and immutable local-source provenance under the applicable existing source obligations.

### FS-005-NR-003 — Resolved Construction Request
**Classification: B**
**State: Inactive**

All supported construction invocations shall supply the common engine with an explicit resolved request establishing exact operations, source and recipe selections, prerequisite providers, execution environment and inputs, workspace and destination, output disposition, applicable package identity/payload parameters and mandatory verification conditions. Construction shall consume these selections without independently reselecting sources, recipes or versions or reading unrelated stage configuration.

### FS-005-NR-004 — Common Build Selection Resolution
**Classification: B**
**State: Inactive**

Build shall use a common selection-resolution contract for temporary and publishable construction, resolving authoritative manifest requirements against selected operations and verified prerequisite providers. Preserve the separate construction and installed relationship semantics controlled by FS-004-NR-002 and the applicable prerequisite requirements of FS-001/002. Invalid, ambiguous, missing or unsatisfiable selections shall fail; no second dependency declaration authority shall be introduced.

### FS-005-NR-005 — Construction Operation Ordering
**Classification: B**
**State: Inactive**

Resolved requests shall identify distinct construction operations and preserve their required deterministic order and prerequisite relationships, including multiple operations referencing the same package/source selection. The common engine shall execute that order without independently adding stage-specific sequencing policy, and repeated operations shall retain their required separate construction workspaces.

### FS-005-NR-006 — Common Parameterized Construction Engine
**Classification: B**
**State: Inactive**

Stage 1A, Stage 1B, Stage 1C and ordinary production shall use the same underlying construction lifecycle for selected source preparation, workspace preparation, direct recipe execution, output collection and applicable verification. Execution mode, environment source, installation destination and output disposition shall be supplied through explicit parameters; unsupported combinations shall fail without an alternative construction path. Mode-specific capabilities shall preserve the applicable existing isolation, staging and artifact obligations without establishing independent package-construction engines.

### FS-005-NR-007 — Host Qualification Configuration
**Classification: B**
**State: Inactive**

Host qualification shall evaluate discovered host observations against explicit static capability and compatibility requirements and supply the qualified configuration to applicable execution. Preserve the supported host, functional qualification, namespace, environment and host-resource constraints of the existing host-execution contract; native construction shall not consume undeclared host userspace. Changing compatible observed host values shall not require changing generic construction implementation.

### FS-005-NR-008 — Execution-Derived Configuration
**Classification: B**
**State: Inactive**

Build shall communicate required verified artifact identities, prerequisite capabilities, inventories and operation results through explicit execution-derived contracts, retaining existing handoff completion and verification obligations. Generic construction shall not depend on historical execution fingerprints or unavailable preceding workspaces. Temporary filesystem handling shall preserve FS-002-NR-016 and not restore the superseded FS-002-NR-009 ownership-transition mechanism.

### FS-005-NR-009 — Mandatory Verification Authority
**Classification: B**
**State: Inactive**

Resolved configuration shall identify applicable verification behavior and inputs without authorizing omission or weakening of mandatory verification. Build shall enforce the applicable existing source, isolation, artifact, functional and completion gates; an unverified configuration assertion shall not establish successful verification. Negative evaluation shall demonstrate rejection of attempts to bypass required verification through configuration.

### FS-005-NR-010 — Bootstrap Coordination Boundary
**Classification: S**

FS-005 shall realize Bootstrap as configuration and coordination of common Build construction and handoffs, not a parallel selection, source, verification or construction engine. The implementation shall remain no more abstract than necessary and shall not introduce a configurable command language or generated recipe interpreter.

### FS-005-NR-011 — Independent Ordinary Production Configuration
**Classification: B**
**State: Inactive**

Ordinary production shall resolve its package, source, recipe and environment selections without Bootstrap-specific lists, recipes, modules, temporary filesystem artifacts or construction records. It shall use the same common construction engine and verified Manage-installed provider, preserving FS-004-NR-012/018 and existing publication and reuse obligations. Demonstrate production with Bootstrap-specific inputs unavailable.

### FS-005-NR-012 — Existing Component and Construction Boundaries
**Classification: S**

FS-005 shall preserve all applicable active FS-001 through FS-004 obligations, including temporary filesystem versus independent package staging semantics and Build/Manage ownership. Consolidation shall not silently revise existing normative obligations, weaken integrity or transfer Manage responsibilities to Build. Superseded inactive obligations shall not be restored.

### FS-005-NR-013 — Regression and Configuration Variation Evidence
**Classification: B**
**State: Inactive**

At the FS-005 candidate revision, produce new complete clean qualified-host Stage 1 regression evidence without publication reuse and independent ordinary production evidence satisfying the controlling FS-001/002 handoff and FS-004-NR-013/018/019 completion obligations. Record resolved selections, qualified host observations, input/output identities and verification results. Demonstrate configuration variation without modifying generic implementation using valid controlled selections and applicable negative cases; distinguish fixture evidence from full qualified-host functional evidence and preserve historical records.

### FS-005-NR-014 — Mechanical Evaluation Coverage
**Classification: M**
**State: Inactive**

Every active FS-005 requirement classified M or B shall have exact bindings to registered required product mechanical validation tasks; reconcile affected existing active requirement bindings and reject stale or missing coverage. Canonical repository Validation shall fail when an applicable required mechanical task fails.

### FS-005-NR-015 — Scope, Review and Acceptance
**Classification: S**

FS-005 shall remain within the selected configuration-driven construction refactoring scope, excluding dynamic Arch/upstream selection, HMI redesign, general Manage upgrade/removal, Stage 2 and final self-replication. Evaluate the candidate semantically against the exact selected Design, reviewed Planning, applicable existing obligations and new qualified-host evidence. Mechanical Validation or publication of a candidate branch alone shall not constitute Acceptance; Acceptance requires intentional integration into main.
