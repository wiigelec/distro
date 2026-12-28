# FS-007 — Human-Machine Interface Normative Requirements

Evaluation classifications: **M** mechanical; **S** semantic; **B** both. Requirements are active unless explicitly marked inactive. New M/B requirements are initially inactive and require Planning-owned activation coordinated with Build enforcement and exact mechanical evaluation bindings. Inactive requirements do not establish current compliance or Acceptance. Semantic-only obligations are active; they are evaluated against the realized candidate, not deemed satisfied by specification publication.

Selected authority: DP-007 and applicable DP-001 through DP-006 at `d87cabd28d01b2a47e5db3b267faaf50652b8ea1`; FS-007 selected at `89c41557d871f1d3081638b9dae78921d5771942`; FS-007 Plan at `cc6e8d49a75ef65238c59e02d6a6c74effbd2222`. Preserve existing FS-001 through FS-006 active/inactive states, exact bindings and historical evidence. No existing requirement is superseded by this specification increment.

### FS-007-NR-001 — Presentation Ownership and Scope
**Classification: S**

Distro shall realize DP-007 as a cross-cutting presentation capability across maintained Build and Manage operations. Components remain authoritative for their respective selections, qualifications, verification, sequencing, construction, publication, installation, state and outcomes; presentation shall consume explicitly communicated operational facts without independently making or reinterpreting those decisions. Reuse a common presentation convention and the existing common parameterized Build construction engine in host and native contexts. Preserve ordinary production independence, Bootstrap coordination and component boundaries. Do not introduce a fourth component, parallel execution engine, generalized logging/event/workflow framework, GVE runtime dependency, new Manage operation, Stage 2 or Install implementation. Remain within the selected FS-007 scope.

### FS-007-NR-002 — Immediate Invocation Feedback and CLI Coverage
**Classification: B**
**State: Inactive**

All maintained execution forms shall identify the responsible component and requested functional operation with flushed human-facing output before potentially blocking domain work, including host checks, workspace/configuration loading, Git queries, discovery, acquisition, verification and construction. On an otherwise responsive qualified host, the first identifying line shall be observable within one second of invocation. Cover Build cross-toolchain host check, cross-toolchain construction, cross-chroot, distro-buildroot and ordinary package production (including supported explicit source catalog/operations), and Manage create, verify, publish, verify-repo, install and verify-installed, including their maintained arguments. Help and invalid invocation diagnostics shall respond promptly according to their existing contracts; machine-readable interfaces shall remain responsive without corrupting their payloads.

### FS-007-NR-003 — Sectionalized Operational Presentation
**Classification: B**
**State: Inactive**

Execution transcripts shall use the reviewed Plan's GVE-inspired convention: an operation start, context with applicable supplied or subsequently resolved inputs and destinations, separated numbered functional sections in actual execution order, subordinate activities and a final summary. Apply the selected functional section mapping to all maintained execution forms; group combined or nested operations without changing their execution order or presenting inapplicable work as performed. Use product functional nomenclature rather than repository Functional Set identifiers, development phases, governed task/phase terminology or Bootstrap stage numbers in presentation headings. Use known section and operation totals only; show an ordinal without an invented total when unknown. Clearly distinguish operation announcements, RUN, PASS, FAIL, REUSED, SKIP, WARN and NOT RUN as applicable; do not duplicate equivalent messages. Distinguish supplied and requested values from actual observations and completed outputs. Preserve the readability of short, lengthy and nested transcripts.

### FS-007-NR-004 — Continuing Activity and Elapsed Time
**Classification: B**
**State: Inactive**

Announce each material uncertain-duration activity before execution and display current activity and elapsed monotonic wall time while it runs, independent of underlying output. In interactive terminals refresh the active line at least once per second under normal host scheduling, in place rather than adding timer lines. In non-interactive or redirected output emit a readable append-only heartbeat at least every five seconds during a continuing silent activity, without carriage-return redraws or terminal-control dependence. Use the Plan's HH:MM:SS duration convention (hours do not wrap); identify actual completed/total progress when available and report elapsed duration upon completion, failure or verified reuse as applicable, including top-level elapsed time. Do not invent percent progress, completion estimates or claim that elapsed time proves underlying work is advancing. Short activities may complete before a periodic refresh; timings are responsiveness bounds, not execution timeouts. Serialize durable lines with current activity and stop/finalize refresh on completion, failure and interruption; leave no competing or orphaned redraw mechanism.

### FS-007-NR-005 — Nested Component Presentation
**Classification: B**
**State: Inactive**

Standalone and nested Manage operations, including existing in-process calls and the Manage installation subprocess, and the independent nested ordinary Build proof shall remain identifiable with responsible component, operation and enclosing activity. Preserve actual call boundaries, controlled execution environment, exit checks and verification. Coordinate nested human output with one active interactive presentation owner; avoid competing redraws, duplicate continuous timers for the same work, and redundant messages. Retain actual child diagnostics and outcomes without interpreting terminal prose as operational authority. The top-level invocation shall produce exactly one final top-level summary; subordinate boundaries shall not masquerade as overall command completion.

### FS-007-NR-006 — Authoritative Host Qualification and Preflight
**Classification: B**
**State: Inactive**

Host qualification and existing preflight shall identify each applicable requirement or capability before an expensive check, the actual observation (including missing, incompatible or unavailable values) and evaluated outcome as checks execute, including failures before a full qualification result can be returned. Use the actual existing policy and evaluated criteria for platform, architecture, kernel, privilege, allowed executable locations, required tools/commands and observed paths, version banners and applicable version floors including GNU/uutils distinctions, shell/awk linkage, yacc availability, native compiler triplet and compilation/execution probes, discovery tools and required manifest capabilities, and applicable Bubblewrap isolation checks. Do not maintain a duplicate HMI inventory or repeat probes solely for presentation. Preserve existing fail-fast order and read-only check-host semantics; distinguish preflight correspondence/configuration observations from network acquisition, upstream verification and construction not performed. Do not report an unexecuted later check as successful.

### FS-007-NR-007 — Source Discovery, Selection and Verification Observations
**Classification: B**
**State: Inactive**

Identify actual discovery and selected source/package identities, versions, installed counterpart observations and configured correspondence/normalization, supplements and Distro-owned local provenance as applicable. Distinguish freshly resolved selections, exact explicit ordinary production selections and frozen selections recovered from verified handoffs. Report source acquisition, cache reuse, verification subject, applicable verification criteria/method, actual result and relevant existing digest and provenance, including authorized reduced-assurance exceptions under FS-006. Do not report recovered selections as a new discovery or select/verify sources independently in presentation. Do not infer authenticity from a path, local checksum or candidate existence; incomplete acquisition shall not imply complete verified catalog readiness. Retain existing source selection, trust, integrity and verification policy.

### FS-007-NR-008 — Operational Verification and Progress Observations
**Classification: B**
**State: Inactive**

For material verification and evaluation activities, identify the subject, applicable criterion or required relation, actual observations/results and the evaluated outcome to the extent relevant and known. Apply this to source preparation, restored handoffs and imported prerequisites, functional/relocation tests, staged payload and provider integrity, Manage artifacts, repository records, resolved dependency closure and installed-state verification, including repeated mandatory checks. Report completed and total verified records/operations when actually known. Do not duplicate verification authority, introduce new operational checks merely to display results, or use successful subchecks or printed paths as proof of wider completion. Preserve actual fail-fast behavior, gates and failure propagation.

### FS-007-NR-009 — Construction Operation Identity and Dedicated Log Establishment
**Classification: B**
**State: Inactive**

For each actual construction operation, the common Build lifecycle shall identify selected package and version, operation identity and resolved sequence (including distinct repeated package operations), and relevant output architecture/revision where applicable. Establish an exclusive dedicated regular log under the validated host-visible invocation workspace's logs directory, using the reviewed Plan's ordinal-and-operation-identity naming convention, before recipe execution; announce its actual absolute path and associated construction identity before launch. Independent proof work uses its own fresh workspace/log directory. Use actual validated operation identifiers, reject symlink traversal, collisions and overwrite, and retain user-owned restrictive directory/file permissions (0700/0600 where POSIX applies). Keep logs outside sandbox-mapped build and target/provider trees, staged payloads, archives, repository and installed-state outputs; do not expand writable sandbox mounts or change required workspace freshness. Do not create a new construction log or mutate an otherwise unmodified workspace for verified reuse. Distinguish an operation failing before recipe preparation from failure to establish its required log.

### FS-007-NR-010 — Live Construction Log and Primary Terminal Separation
**Classification: B**
**State: Inactive**

During each actual host or native recipe execution, retain both stdout and stderr incrementally in its dedicated log, with byte content preserved as received and data made readable promptly to an independent concurrent reader from another terminal. Do not buffer the full recipe output in memory, imply stronger cross-stream ordering than received, or stream verbose recipe, configure, compiler or make output to the primary terminal. Independently display running recipe elapsed time and concise actual status in the primary transcript. Present recipe completion and elapsed duration separately from preparation, staging, publication and whole-operation timing. Preserve logs after success, failure and interruption, including available partial diagnostic content. Preserve existing sandbox command construction, execution environment, applicable stdin policy, isolation, process/exception behavior and provider integrity checks; no separate construction engine, recipe-specific buffering wrapper or unrestricted fallback.

### FS-007-NR-011 — Required Construction Log Failure Handling
**Classification: B**
**State: Inactive**

If a required log cannot be established and opened, report the affected operation, intended log path and diagnostic failure, and do not launch the recipe. If the log fails during write, flush or close after execution starts, preserve available diagnostic bytes and communicate logging failure distinctly from actual recipe outcome. Safely stop an actively running recipe within the existing process cleanup/isolation boundary and reap it; do not leave orphan processes, pipes or timers. If the child has already completed, report its actual result when known rather than manufacture a recipe failure. Fail the encompassing invocation and prevent new output promotion for the affected unlogged operation, retaining required provider integrity and cleanup checks and reporting prior verified or promoted outputs accurately. Do not silently discard diagnostics, claim complete log retention, fall back to verbose primary-terminal streaming, or roll back previously verified outputs solely because of HMI failure.

### FS-007-NR-012 — Construction Lifecycle and Verified Reuse
**Classification: B**
**State: Inactive**

Use the common construction lifecycle to present actual source preparation, recipe execution, Build staging, Manage creation, verification, publication and reuse as applicable. Decide reuse only through the existing owning verification/selection gates; announce reuse and identify the actual existing verified artifact and package identity instead of announcing unexecuted preparation, recipe work or new artifact creation. Preserve ordinary production's early verified reuse before host qualification/workspace mutation and native collection reuse checks at their existing points. Distinguish staged, created, verified and published outputs; count actual constructed versus reused operations separately from known work not executed. Present the independent native Sed proof as ordinary Build with nested Manage operations rather than a new construction or publication path.

### FS-007-NR-013 — Artifact and Destination Identification
**Classification: B**
**State: Inactive**

At actual creation, verification, publication, installation or reuse boundaries, identify operator-relevant artifacts and results, their true host-visible locations and applicable existing identity, size, digest or verification information when known. Cover verified source/cache and generated certificate-store results, materialized general selection documents, construction logs, retained staging/exchange and selection records, handoff candidate/archive and completion metadata, package artifacts and repository/index destinations, installed root/state, and independent production proof outputs as applicable. Identify existing verified cache/package reuse, distinguish temporary candidates from retained outputs and accurately identify removed or unpublished candidates when relevant. Do not claim file creation for in-memory selections or enumerate irrelevant compiler intermediates; do not infer publication or integrity from a printed path. Report actual paths from owning results, including historical names where present. Preserve metadata-last handoff publication, Manage atomic promotion, installed-state authority and applicable final verification/publication gates.

### FS-007-NR-014 — Final Summary and Truthful Failure Reporting
**Classification: B**
**State: Inactive**

Every execution invocation shall conclude with a concise final top-level summary of its actual outcome, elapsed duration, relevant verification results, completed/reused/failed/not-executed work, actual retained artifacts/destinations and applicable diagnostic locations. On failure identify affected activity/package/check, actual available reason, relevant observations and log location, including whether a diagnostic log was not established or incomplete. Report failure after a completed promotion accurately without claiming rollback, successful completion or safe retry. Overall PASS shall occur only after required operational and diagnostic obligations have succeeded; prior successful work and partial outputs are not sufficient. A presentation or diagnostic failure shall be distinguishable from the actual operational result and shall not yield an unqualified successful operator result when required feedback or diagnostics are missing. Preserve available operational and diagnostic evidence and existing cleanup/failure behavior.

### FS-007-NR-015 — Command, Data and Functional Integrity Preservation
**Classification: B**
**State: Inactive**

Maintain existing supported CLI syntax, argument semantics, appropriate help and error contracts, exit-code conventions, programmatic result contracts and authoritative machine-readable data structures/streams. Human presentation shall not be inserted into machine-readable payloads or become a replacement record of authoritative selection, handoff, verification, artifact, repository or installed state. Retain appropriate stdout/stderr routing, flushed/synchronized human output and actual subprocess return/exception handling. Do not change source selection, ordering, recipe or dependency authority, isolation, verification, publication or installation semantics, artifact schemas or established failure handling to implement presentation except the expressly selected diagnostic obligation under DP-007 and this Plan. Preserve all applicable active historical requirements and their evaluation coverage.

### FS-007-NR-016 — FS-007 Functional and Responsiveness Evidence
**Classification: B**
**State: Inactive**

At an identified clean tested FS-007 candidate revision, demonstrate all maintained public invocation forms and applicable positive, reuse, negative and interrupted paths. Demonstrate actual flushed startup and heartbeat timing against the selected bounds using controlled delays, monotonic timing, genuine interactive/PTY and redirected/pipe captures before process completion, and deterministic tests of applicable failure/cleanup boundaries. Demonstrate the independent live reader and primary terminal log separation in both construction execution modes, path/identity safety, failed open and simulated write/flush failure, and unchanged functional/integrity effects. Provide a new complete clean qualified Arch-host Stage 1A through 1C construction/publication without reuse, verified dynamic selection and handoffs, required relocation and functional checks, standalone/nested Manage create/verify/publish/repository verification/install/verify-installed, fresh installed closure and independent ordinary Sed r1 production with matching exact general selections, separate output repository and original Bootstrap workspaces/Bootstrap-specific inputs unavailable. Exercise ordinary and representative collection verified reuse and safe negative cases. During actual lengthy construction demonstrate live log reading from a second terminal and visible primary elapsed feedback; exercise actual redirected CLI output. Record tested revision, host observations, selection/verification provenance, commands, statuses, transcripts and actual log paths/content evidence, artifact identities, repository/installation and proof results. Distinguish controlled fixture evidence from qualified-host functional evidence, preserve historical records and re-evaluate affected obligations after candidate changes.

### FS-007-NR-017 — Exact Mechanical Evaluation Coverage
**Classification: M**
**State: Inactive**

Every active M/B FS-007 normative requirement shall have exact mechanical bindings to registered required product validation tasks. Mechanical evaluations shall exercise applicable behavior through public invocations and actual operation boundaries, including controlled fixtures and revision-bound evidence consistency as appropriate; source-string matching or final transcript-only assertions are insufficient to establish responsiveness or actual operational behavior. Coordinate activation of initially inactive M/B requirements with corresponding Build enforcement and exact bindings; do not bind inactive or semantic-only requirements. Preserve other active coverage and historical obligation identities, classifications and states unless an explicitly reviewed coordinated transition maintains enforcement without a gap. Canonical Validation shall fail on any applicable required task failure.

### FS-007-NR-018 — Cumulative Semantic Review and Acceptance
**Classification: S**

Evaluate the complete realized candidate against the exact selected DP-007 Design revision, applicable DP-001 through DP-006 meaning, selected FS-007 Functional Set, reviewed Plan, active normative obligations and current qualified-host evidence. Review clarity, sectional organization, naming and context, immediate/continuing feedback, readable interactive and redirected presentation, meaningful failure/reuse distinctions, live diagnostic usability and truthful output locations, preservation of component responsibilities and existing operational behavior, and adherence to bounded scope. Complete Planning Review before Build. Route consequential Design defects to Design, scope/requirement/classification defects to Planning and implementation or enforcement defects to Build. Mechanical Validation or branch publication alone shall not constitute Acceptance; intentional integration of a satisfactory candidate into main is required.
