# FS-006 — Technical Plan: Dynamic Bootstrap Source Selection

## Objective and baseline

Realize issue #27 using reviewed Design `c9837357ea042360e7f874b136ec5e1e48de6a7a` and FS-005's accepted common engine. Preserve the twenty native identities, ordered cross-toolchain/cross-chroot operations, native dependency closure, recipes, output architecture/revisions and payload policy. Use actual configuration inventory rather than prototype inventories. The prototype at `bf613c13a95b1d7c832367441998c71a529ee9d4` is a technical reference only: adapt installed inventory, version parsing, upstream verification and frozen selection concepts, not its parallel manifest, dependency resolver or source-lock subsystem.

## Source inventory and discovery qualification

Before implementing package discovery configuration, inventory every selected manifest and supplement, the actual installed Arch observations on the qualified host, exact upstream archive names and authoritative verification endpoints. Establish and review a concrete source-by-source matrix with observed version, normalization, selected archive, verification method, trust material and verification evidence. The following is the initial mapping inventory, not evidence that the host or endpoints currently satisfy it.

| Distro source | Candidate installed counterpart | Initial normalization consideration |
| --- | --- | --- |
| bash | bash | base release versus patchlevel |
| binutils | binutils | exact or configured release correspondence |
| bison | bison | exact |
| coreutils | coreutils | exact |
| diffutils | diffutils | exact |
| findutils | findutils | exact |
| gawk | gawk | exact |
| gcc | gcc | release train versus snapshot |
| glibc | glibc | release versus snapshot |
| grep | grep | exact |
| gzip | gzip | exact |
| linux-headers | linux-api-headers | upstream kernel release; verify counterpart |
| m4 | m4 | exact |
| make | make | exact |
| python | python | exact |
| rsync | rsync | exact |
| sed | sed | exact |
| tar | tar | exact |
| gcc/gmp | gmp | exact |
| gcc/mpfr | mpfr | exact |
| gcc/mpc | libmpc | exact |
| filesystem | none | Distro-owned |
| distro-buildroot | none | Distro-owned |

The mapping candidates are not final registration values. Verify against actual host and upstream evidence; do not infer verification availability from a filename or from prototype tests. For compatible release correspondence, explicitly configure and document normalization and reject unsupported cases. Do not add a patch ingestion mechanism merely to replicate Arch patches: if base-release correspondence cannot satisfy existing construction behavior, return to Planning, or Design if new semantic policy is needed. Likewise verify the source archive compression and layout against recipe/extraction assumptions. Investigate upstream archive URLs that embed a fixed release major (including kernel headers); make applicable release-derived components configuration, not generic package-name branches. Missing required installed counterparts block discovery; do not install host packages automatically. Required host preparation remains an operator action.

## Configuration and source resolution contract

Extend authoritative YAML manifests with optional closed discovery policy for external primary and supplementary sources. Keep existing source URL, verification scheme, dependencies and local source semantics authoritative. Policy identifies the installed counterpart, supported version normalization, upstream archive naming/location and verification discovery/trust parameters. Use explicit supported methods and bounded data parameters; unknown fields, malformed patterns, unsupported methods, ambiguous matches, duplicate keys and invalid identity references fail. Preserve ordinary manifests' explicit selection compatibility; require complete discovery policy only for dynamically selected external sources. Do not put concrete observed versions or version-specific checksums into discovery policy. Keep trust material in product-owned configuration or explicitly selected trusted keyrings, never establish trust from the downloaded signature alone.

Read installed inventory once using `pacman -Q` in controlled environment with bounded execution; parse unique name/full-version pairs and retain epoch, pkgver and pkgrel separately. Resolve the union of all three configured Bootstrap operation lists and their declared supplements, not the entire host inventory. A dependency identity or discovered host package does not authorize an additional operation. Separate Distro identity, Arch identity/version, upstream version and Distro packaging revision. Use exact normalized release identity and deterministic manifest-derived archive URL; upstream enumeration is optional where required to establish exact correspondence, not a latest-release search. Configured normalization may map patchlevel or snapshot forms to a compatible release, with explicit correspondence recorded. No unconfigured fallback. Preserve one selected source identity and digest per required source throughout the run, with explicit local versions and existing immutable Git provenance for local sources.

Maintain the shared resolved SourceCatalog/SourcePin/SupplementPin and OperationSelection semantics; extend records only as needed to carry verification provenance. Bootstrap maintained lists reference version-independent package and supplement identities, ordered operation IDs, recipe paths and output parameters. Use a distinct Bootstrap native selection if necessary to keep the general native-production list independent; reuse shared recipes, authoritative manifests and generic operation loader. Keep general explicit source catalog available for ordinary production. Avoid duplicate registrations of the same resolved source inside an execution. Materialize exact resolved records before passing to common resolver; no recipe, construction loop or stage-specific engine chooses a version. Preserve distinct operation IDs and fresh build workspaces for repeated passes. Exact schema field names and module decomposition are ordinary Build decisions within these contracts.

## Verification resolution

Resolve expected checksum information only from configured authoritative upstream HTTPS sources. Support exact filename matching and strict digest parsing with no ambiguous entries. Determine required mechanisms from the qualified source matrix: direct SHA-256, SHA-512 followed by verification and SHA-256 derivation, authenticated signed checksum manifests, or detached signature verification followed by SHA-256 derivation. Implement only mechanisms needed for the bounded collection. An applicable signature must be verified with explicit trusted signer identities/key material; parsing armored checksum text is not signature authentication. Record upstream evidence identity, method, expected digest or signer, exact archive identity and resulting SHA-256. Support bounded metadata retrieval, HTTPS transport including redirect policy, explicit timeouts and streaming archive verification. Use existing common source acquisition and safe extraction capabilities, factoring reusable functions as needed; no separate Bootstrap downloader. For signatures over uncompressed tar rather than compressed bytes, establish a verified binding to the exact acquired archive using the documented upstream method; never treat a signature over unrelated bytes as archive authentication. Verify actual source bytes before extraction and recipe execution; derived SHA-256 pins are valid only after successful authoritative verification. No stale, unverified or partial file is treated as a verified input. Do not silently weaken verification on missing metadata, invalid signatures or changed key material.

## Selection persistence and stage integration

Cross-toolchain establishes the complete exact catalog and provenance for all required Bootstrap sources before its first construction recipe. Verify selected manifest/policy and construction list identity and preserve compatible local-source bindings. Bind the frozen selection and its content identity to the verified Stage 1A completion metadata; propagate the same selection through Stage 1B metadata along with parent artifact identity. Retain existing tar.xz filesystem-only artifacts, metadata-last publication, target/mount and functional/relocation checks. Use existing metadata schema with a deliberate version/compatibility transition if necessary; reject handoffs lacking required current selection evidence, including old handoffs that cannot satisfy the new contract. Check catalog integrity and its association with the verified handoff, current required source inventory, applicable manifest/recipe policy and parent provenance before dependent construction. A digest alone is integrity, not independent authentication; retain existing trusted local handoff boundary and actual source checks. No original workspace or mutable host inventory is required to reselect sources. Host qualification remains applicable at each relevant invocation. No implicit re-resolution after a host update, missing cache or changed manifest. New execution begins with fresh discovery; no silent replacement of a completed selection. Preserve CLI forms and existing failure/publication semantics.

## Ordinary production and completion

General explicit production configuration remains independent of Bootstrap modules, lists, handoffs and host discovery. Keep common native executor, Manage-installed provider and general recipe/configuration paths. Stage 1C completion must still independently rebuild the exact selected Sed r1 identity, including dynamically selected version, from fresh Manage-installed inputs in a separate initially empty verification repository. Reconcile the representative general explicit production selections with the published closure and selected Sed source through the common configuration interface: supply matching exact general source/operation selections, without making ordinary Build read Bootstrap-specific metadata or use Pacman. For the standalone proof, prepare an independent general production configuration containing matching exact selections, remove Bootstrap workspaces and Bootstrap-specific inputs from its view, and execute the ordinary invocation. Preserve existing general explicit configuration support; do not introduce ordinary autonomous upstream discovery or mutate tracked production configuration as a hidden build side effect. Planning review of integration must confirm both automatic Stage 1C completion and independent ordinary invocation use the same production capability and that all required inputs are explicit. If an external configuration option is required, preserve existing invocation compatibility and return to Planning for the exact interface before implementation. Do not weaken the existing Sed identity/closure proof or alter Manage package format to avoid this reconciliation.

## Historical requirement transition

The following obligations explicitly encode superseded selection policy or representation. Keep their identity, text and classification unchanged; retain active state and bindings until the corresponding FS-006 replacements and exact checks are available. In one coordinated transition, mark the old requirements inactive and remove their exact bindings; activate the replacements and add their exact bindings. No interim gap in active integrity or source verification enforcement is acceptable.

| Existing requirement | Replacement | Reason |
| --- | --- | --- |
| FS-001-NR-004 | FS-006-NR-001/002/003 | User-maintained list no longer supplies expected digests |
| FS-001-NR-005 | FS-006-NR-004 | Maintained list selects identities, resolved list supplies exact values |
| FS-001-NR-008 | FS-006-NR-003/004 | Explicit prohibition on Stage 1A discovery superseded |
| FS-002-NR-005 | FS-006-NR-004 | Exact selections derive from frozen catalog |
| FS-004-NR-001 | FS-006-NR-004/006 | Dynamic native collection with exact resolved pins |
| FS-005-NR-002 | FS-006-NR-004 | Common exact catalog remains, but dynamic Bootstrap catalog is not a maintained general list |

FS-005-NR-015 is a historical bounded-scope obligation, not a permanent prohibition on later increments. Preserve it and the FS-005 Acceptance evidence. Preserve remaining active obligations and inactive states, including FS-002-NR-009 and FS-003-NR-001/004. FS-006 supersedes historical technical decisions requiring maintained exact Bootstrap lists, static source catalog selection and list-local source comparison; not historic normative text or evidence. Inspect complete FS-001 through FS-005 specs and affected validation tasks before transition; any further actual conflict returns to Planning. Reconcile checks that currently exercise legacy selectors or fixed versions to the controlling behavior, not obsolete internal representation. Preserve negative cases, independent relocation, imported capability checks, native staging, Manage and qualified-host proof.

## Implementation increments and evaluation

1. Complete the qualified source matrix and review actual normalization, verification and trust requirements; resolve any compatibility/policy blockers before committing package discovery behavior. Inspect exact handoff, CLI, production and evidence contracts; settle the matching general production configuration interface before migration.
2. Extend closed configuration and common source resolution; adapt prototype inventory/parser and reusable verification capabilities. Exercise exact match, alternate compatible observations, unsupported format, missing/duplicate inventory, missing/ambiguous checksums, invalid signature, wrong bytes, unsafe URL/redirect, local-source preservation and supplementary source cases using deterministic fixtures.
3. Configure the complete external collection and supplements; establish resolved catalog/provenance and exercise real upstream verification for each selected source. Record actual host and selected archive identities; fixture success is not live source qualification.
4. Migrate all Bootstrap paths and handoffs; test repeated source selections, mismatched or missing catalog, altered provenance, changed host observation between stages, cross-workspace restoration and failure before completion publication. Preserve recipe ordering, local provenance and common engine.
5. Reconcile general production exact selection and representative Sed r1 proof; exercise ordinary production without Bootstrap-specific inputs. Remove redundant static Bootstrap registrations and superseded paths. Preserve ordinary explicit pins and historical evidence. Coordinate requirement activation/replacement and exact mechanical bindings with Build.
6. Run canonical scripts/validate and focused regression tests. Demonstrate differing compatible host observations with unchanged generic implementation using controlled fixtures and distinguish them from qualified-host functional evidence. On a qualified Arch host run complete clean Stage 1A→1B→1C without publication reuse, independent relocation/functional checks, fresh Manage closure and independent ordinary Sed r1 build and publication from matching exact general configuration with original Bootstrap workspaces and Bootstrap-specific inputs unavailable. Record exact tested revision, config, observations, source verification provenance, commands/results, artifact identities and closure checks in new evidence. Preserve all historical evidence. Reverify affected obligations if implementation/configuration changes after testing.
7. Complete Planning Review and subsequent cumulative Semantic Review against exact consumed Design, reviewed Plan, active normative requirements and evidence; Acceptance requires intentional integration into main. Mechanical Validation alone is insufficient.

The source matrix and exact production interface are unresolved technical investigation gates, not authorization for Build to invent consequential policy. Return to Planning to settle them before affected implementation; return to Design if new consequential system meaning is required. Ordinary internal file names, data representation and algorithms remain Build decisions.
