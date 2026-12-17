# FS-006 — Technical Plan: Dynamic Bootstrap Source Selection

## Objective and baseline

Realize issue #27 using reviewed Design `c5eb249b3a38a4ec6b2ab34fa244575f29f05e53` and FS-005's accepted common engine. Preserve the twenty native identities, ordered cross-toolchain/cross-chroot operations, native dependency closure, recipes, output architecture/revisions and payload policy. Use actual configuration inventory rather than prototype inventories. The prototype at `bf613c13a95b1d7c832367441998c71a529ee9d4` is a technical reference only: adapt installed inventory, version parsing, upstream verification and frozen selection concepts, not its parallel manifest, dependency resolver or source-lock subsystem.

## Source inventory and discovery qualification

The installed inventory and exploratory probes establish the following observed correspondence and implementation targets. These observations are qualification evidence, not maintained release pins. All 21 external archives were acquired and repeated digests matched; probe results are not final trust approval or clean construction evidence.

| Source | Installed counterpart and observation | Selected release/archive | Planned verification |
| --- | --- | --- | --- |
| bash | bash: `5.3.20-1` | `5.3` / `bash-5.3.tar.gz` | OpenPGP; explicit SHA-1 |
| binutils | binutils: `2.47-4` | `2.47` / `binutils-2.47.tar.xz` | Published SHA-512 list |
| bison | bison: `3.8.2-8` | `3.8.2` / `bison-3.8.2.tar.xz` | OpenPGP; explicit SHA-1 (announcement candidate not qualified) |
| coreutils | coreutils: `9.12-3` | `9.12` / `coreutils-9.12.tar.xz` | OpenPGP; strong archive digest |
| diffutils | diffutils: `3.12-2` | `3.12` / `diffutils-3.12.tar.xz` | OpenPGP; strong archive digest |
| findutils | findutils: `4.11.0-1` | `4.11.0` / `findutils-4.11.0.tar.xz` | OpenPGP; strong archive digest |
| gawk | gawk: `5.4.1-1` | `5.4.1` / `gawk-5.4.1.tar.xz` | OpenPGP; strong archive digest |
| gcc | gcc: `16.2.1+r23+gd564253eb6c8-1` | `16.2.0` / `gcc-16.2.0.tar.xz` | Published SHA-512 list |
| gcc/gmp | gmp: `6.3.0-3` | `6.3.0` / `gmp-6.3.0.tar.xz` | OpenPGP; strong archive digest |
| gcc/mpc | libmpc: `1.4.1-1` | `1.4.1` / `mpc-1.4.1.tar.xz` | OpenPGP; strong archive digest |
| gcc/mpfr | mpfr: `4.2.2-1` | `4.2.2` / `mpfr-4.2.2.tar.xz` | OpenPGP; strong archive digest |
| glibc | glibc: `2.44+r95+ga19add984c22-1` | `2.44` / `glibc-2.44.tar.xz` | OpenPGP; strong archive digest |
| grep | grep: `3.12-2` | `3.12` / `grep-3.12.tar.xz` | OpenPGP; strong archive digest |
| gzip | gzip: `1.15-1` | `1.15` / `gzip-1.15.tar.xz` | OpenPGP; strong archive digest |
| linux-headers | linux-api-headers: `7.3-1` | `7.3` / `linux-7.3.tar.xz` | OpenPGP over uncompressed tar |
| m4 | m4: `1.4.21-2` | `1.4.21` / `m4-1.4.21.tar.xz` | OpenPGP; strong archive digest |
| make | make: `4.4.1-3` | `4.4.1` / `make-4.4.1.tar.gz` | OpenPGP; explicit expired credential policy |
| python | python: `3.14.10-1` | `3.14.10` / `Python-3.14.10.tar.xz` | Release page SHA-256 |
| rsync | rsync: `3.5.2-3` | `3.5.2` / `rsync-3.5.2.tar.gz` | OpenPGP; strong archive digest |
| sed | sed: `4.10-2` | `4.10` / `sed-4.10.tar.xz` | OpenPGP; strong archive digest |
| tar | tar: `1.35-5` | `1.35` / `tar-1.35.tar.xz` | Release announcement SHA-256, unpadded Base64 |
| filesystem | none | Distro-owned version | Immutable local Git provenance |
| distro-buildroot | none | Distro-owned version | Immutable local Git provenance |

Normalize Arch epoch and pkgrel separately. For exact release sources accept only manifest-supported numeric release forms; do not silently strip arbitrary suffixes. Bash maps major.minor.patchlevel to major.minor; GCC snapshot `major.minor.patch+rN+gHEX` maps to major.minor.0; Glibc `major.minor+rN+gHEX` maps to major.minor. Ordinary supported release forms retain their exact versions. Use full-match configured patterns with bounded captures and reject unmatched or ambiguous mappings. Kernel major selects the configured `v{major}.x` directory. No Arch patches or Git snapshots are introduced; prove recipe compatibility during Build. Missing installed counterparts fail; host preparation is operator-owned.

GNU archives/signatures use `https://ftpmirror.gnu.org/` with HTTPS-only redirects. GCC uses its release directory at gcc.gnu.org; Binutils uses sourceware.org; Linux uses kernel.org; Python uses python.org; Rsync uses download.samba.org. Preserve the tested compression choices and validate archive layout against recipes. No unconfigured alternate version, location or verification method.

## Configuration and source resolution contract

Extend authoritative YAML manifests with optional closed discovery policy for external primary and supplementary sources. Keep existing source URL, verification scheme, dependencies and local source semantics authoritative. Policy identifies the installed counterpart, supported version normalization, upstream archive naming/location and verification discovery/trust parameters. Use explicit supported methods and bounded data parameters; unknown fields, malformed patterns, unsupported methods, ambiguous matches, duplicate keys and invalid identity references fail. Preserve ordinary manifests' explicit selection compatibility; require complete discovery policy only for dynamically selected external sources. Do not put concrete observed versions or version-specific checksums into discovery policy. Keep trust material in product-owned configuration or explicitly selected trusted keyrings, never establish trust from the downloaded signature alone.

Read installed inventory once using `pacman -Q` in controlled environment with bounded execution; parse unique name/full-version pairs and retain epoch, pkgver and pkgrel separately. Resolve the union of all three configured Bootstrap operation lists and their declared supplements, not the entire host inventory. A dependency identity or discovered host package does not authorize an additional operation. Separate Distro identity, Arch identity/version, upstream version and Distro packaging revision. Use exact normalized release identity and deterministic manifest-derived archive URL; upstream enumeration is optional where required to establish exact correspondence, not a latest-release search. Configured normalization may map patchlevel or snapshot forms to a compatible release, with explicit correspondence recorded. No unconfigured fallback. Preserve one selected source identity and digest per required source throughout the run, with explicit local versions and existing immutable Git provenance for local sources.

Maintain the shared resolved SourceCatalog/SourcePin/SupplementPin and OperationSelection semantics; extend records only as needed to carry verification provenance. Bootstrap maintained lists reference version-independent package and supplement identities, ordered operation IDs, recipe paths and output parameters. Use a distinct Bootstrap native selection if necessary to keep the general native-production list independent; reuse shared recipes, authoritative manifests and generic operation loader. Keep general explicit source catalog available for ordinary production. Avoid duplicate registrations of the same resolved source inside an execution. Materialize exact resolved records before passing to common resolver; no recipe, construction loop or stage-specific engine chooses a version. Preserve distinct operation IDs and fresh build workspaces for repeated passes. Exact schema field names and module decomposition are ordinary Build decisions within these contracts.

## Verification resolution

Resolve expected verification information only from configured authoritative HTTPS locations, with bounded retrieval, timeouts, HTTPS-only redirects and exact archive identity matching. Support SHA-512 checksum lists (GCC and Binutils), SHA-256 HTML release-table entries (Python), and release-announcement checksum records (Tar) including strictly decoded padded or unpadded Base64. Bind announcement lookup to exact release identity, authoritative publisher/location and unique exact filename; the observed Tar 1.35 announcement is https://lists.gnu.org/archive/html/info-gnu/2023-07/msg00005.html. Python checksum extraction must identify the exact archive row and checksum column. Bison announcement checksum was found via a secondary archive but authoritative automated retrieval was not demonstrated; select its tested upstream detached signature with explicit SHA-1 authorization rather than depend on an unqualified endpoint. No runtime fallback on checksum retrieval or signature failure.

Use generic detached OpenPGP verification for the configured sources, including Linux's signature over the uncompressed tar stream. Stream bounded decompression without extracting files before verification; bind the validated stream to the exact compressed archive and resulting SHA-256. Use the existing common acquisition and extraction capabilities. Require gpg/gpgv as applicable qualified-host tools for dynamic discovery; use isolated temporary keyrings, never personal trust stores. Do not introduce these tools as an ordinary explicit-pin construction dependency.

The candidate identities below are observed verification identities, not independently approved trust. Establish source-specific authorization from upstream project documentation or reviewed maintainer identity/key material before enabling each manifest. Keyservers may refresh only already authorized primary fingerprints, with valid binding of actual signing subkeys; never derive authorization from a signature issuer or keyserver UID. Record trust basis and key material identity. Refresh must not erase known revocation information or expand authorization.

| Source | Candidate primary fingerprint | Qualification note |
| --- | --- | --- |
| bash | `7C0135FB088AAF6C66C650B9BB5869F064EA74AB` | SHA-1 exception |
| bison | `7DF84374B1EE1F9764BBE25D0DDCAA3278D5264E` | SHA-1 exception |
| coreutils | `6C37DC12121A5006BC1DB804DF6FD971306037D9` | strong signature; confirm source-specific authorization |
| diffutils | `155D3FC500C834486D1EEA677FD9FCCB000BEEEE` | strong signature; confirm source-specific authorization |
| findutils | `0CF4E8D871593224842832B888DD9E08C5DDACB9` | SHA-512 archive; normal certificate handling |
| gawk | `D1967C63788713177D861ED7DF597815937EC0D2` | SHA-512 archive; normal certificate handling |
| gcc/gmp | `343C2FF0FBEE5EC2EDBEF399F3599FF828C67298` | strong signature; confirm source-specific authorization |
| gcc/mpc | `AD17A21EF8AED8F1CC02DBD9F7D5C9BF765C61E3` | strong signature; confirm source-specific authorization |
| gcc/mpfr | `A534BE3F83E241D918280AEB5831D11A0D4DB02A` | strong signature; confirm source-specific authorization |
| glibc | `35B17DF5752577CA0C541CEB94BFDF4484AD142F` | refreshed certificate; signature-specific status correction |
| grep | `155D3FC500C834486D1EEA677FD9FCCB000BEEEE` | strong signature; confirm source-specific authorization |
| gzip | `155D3FC500C834486D1EEA677FD9FCCB000BEEEE` | strong signature; confirm source-specific authorization |
| linux-headers | `647F28654894E3BD457199BE38DBBDC86092693E` | developer identity must be independently established |
| m4 | `71C2CC22B1C4602927D2F3AAA7A16B4A2527436A` | strong signature; confirm source-specific authorization |
| make | `6D4EEB02AD834703510B117680CB727A20C79BB2` | expiration exception; validity interval must be checked |
| rsync | `C0E1054505704F757D925AB26A64E8AA2EFBCF5D` | strong signature; confirm source-specific authorization |
| sed | `155D3FC500C834486D1EEA677FD9FCCB000BEEEE` | strong signature; confirm source-specific authorization |

Use default GnuPG certificate handling and inspect machine-readable status, require a unique valid signature from an authorized primary and bound signing credential, approved archive digest (SHA-256/384/512 by default), and reject invalid, revoked, unauthorized, missing or expired signatures. Check actual primary and signing-subkey validity and binding; unrelated `KEYEXPIRED` records alone are not a rejection. Findutils and Gawk have SHA-512 archive signatures despite rejection by blanket SHA-1 certificate policy. Do not globally enable weak certificate handling.

Under revised DP-003, explicitly configure SHA-1 archive signatures for Bash and Bison, and expired-credential authorization for Make, scoped to the applicable source and authorized signer. For Make require cryptographically valid signature evidence, no revocation or invalid binding, and asserted signature time inside the actual applicable credential validity interval; do not fake the system clock or infer eligibility from `EXPKEYSIG` or exit zero alone. Asserted time is not independently authenticated. If the configured exception cannot be safely enforced, fail and return to Planning. Strong verification remains the default for every other source. No automatic fallback or global relaxation. Record exception policy, reduced assurance, signer/primary identity, actual digest, validity interval and asserted signing time as applicable, alongside verification evidence identity, selected archive identity and derived SHA-256. Verify all exact source bytes before extraction/recipe execution. No partial or unverified input may be treated as verified.

## Selection persistence and stage integration

Cross-toolchain establishes the complete exact catalog and provenance for all required Bootstrap sources before its first construction recipe. Verify selected manifest/policy and construction list identity and preserve compatible local-source bindings. Bind the frozen selection and its content identity to the verified Stage 1A completion metadata; propagate the same selection through Stage 1B metadata along with parent artifact identity. Retain existing tar.xz filesystem-only artifacts, metadata-last publication, target/mount and functional/relocation checks. Use existing metadata schema with a deliberate version/compatibility transition if necessary; reject handoffs lacking required current selection evidence, including old handoffs that cannot satisfy the new contract. Check catalog integrity and its association with the verified handoff, current required source inventory, applicable manifest/recipe policy and parent provenance before dependent construction. A digest alone is integrity, not independent authentication; retain existing trusted local handoff boundary and actual source checks. No original workspace or mutable host inventory is required to reselect sources. Host qualification remains applicable at each relevant invocation. No implicit re-resolution after a host update, missing cache or changed manifest. New execution begins with fresh discovery; no silent replacement of a completed selection. Preserve CLI forms and existing failure/publication semantics.

## Ordinary production and completion

General explicit production configuration remains independent of Bootstrap modules, lists, handoffs and host discovery. Keep common native executor, Manage-installed provider and general recipe/configuration paths. Stage 1C completion must still independently rebuild the exact selected Sed r1 identity, including dynamically selected version, from fresh Manage-installed inputs in a separate initially empty verification repository. Provide optional paired `--source-catalog PATH` and `--operations PATH` on ordinary `build --package NAME` invocation, using existing general explicit selection formats and common closed loaders. Both supplied or neither; defaults preserve current invocation and tracked lists. These inputs select exact pins and operations, not discovery policy, manifests, recipes outside allowed paths, or alternate dependency authority. Stage 1C completion materializes matching general explicit source and operation documents in its designated verification workspace from the frozen catalog and applicable native selection, then invokes the same ordinary production capability with these explicit paths and fresh managed provider. For standalone proof, prepare matching independent general configuration and execute ordinary CLI with original Bootstrap workspaces and Bootstrap-specific inputs unavailable. No implicit lookup of Bootstrap metadata, Pacman, or tracked configuration mutation. Preserve the Sed identity/closure proof and existing Manage format.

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

### Revision-specific evidence transition

FS-005-NR-013 applies to the FS-005 candidate revision and its qualification obligation has been completed. Inactivate it before FS-006 execution changes, retaining its identity, text, classification, historical evidence and tested revision. Remove its mechanical binding and retire the historical source-correspondence task from current mandatory Validation, including its binding to FS-005-NR-011; preserve NR-011 as active B with its remaining five functional mechanical tasks and independent ordinary production obligation. Reconcile exact FS-005 traceability and task registration accordingly. Historical evidence and its evaluator remain available for historical review; they are not proof of current candidate behavior and must not prohibit future execution changes. FS-006-NR-008 remains inactive until coordinated activation with its required evaluation; new complete qualified-host evidence remains mandatory before FS-006 Acceptance. Other active functional and integrity obligations and their bindings remain in force.

## Implementation increments and evaluation

1. Complete Planning Review before Build. During Build qualify candidate signer authorization, actual endpoints, compatibility and trust handling against the selected matrix; inspect exact handoff, CLI, production and evidence contracts before migration. Return to Planning for any consequential deviation.
2. Extend closed configuration and common source resolution; adapt prototype inventory/parser and reusable verification capabilities. Exercise exact match, alternate compatible observations, unsupported format, missing/duplicate inventory, missing/ambiguous checksums, invalid signature, wrong bytes, unsafe URL/redirect, local-source preservation and supplementary source cases using deterministic fixtures. Exercise unpadded Base64, unrelated expired subkeys, actual expired/revoked signers, authorized and unauthorized SHA-1, expired-credential interval boundaries, invalid key binding, and absence of legacy authorization; verify reduced-assurance provenance and no silent fallback.
3. Configure the complete external collection and supplements; establish resolved catalog/provenance and exercise real upstream verification for each selected source. Record actual host and selected archive identities; fixture success is not live source qualification.
4. Migrate all Bootstrap paths and handoffs; test repeated source selections, mismatched or missing catalog, altered provenance, changed host observation between stages, cross-workspace restoration and failure before completion publication. Preserve recipe ordering, local provenance and common engine.
5. Reconcile general production exact selection and representative Sed r1 proof; exercise ordinary production without Bootstrap-specific inputs. Remove redundant static Bootstrap registrations and superseded paths. Preserve ordinary explicit pins and historical evidence. Coordinate requirement activation/replacement and exact mechanical bindings with Build.
6. Run canonical scripts/validate and focused regression tests. Demonstrate differing compatible host observations with unchanged generic implementation using controlled fixtures and distinguish them from qualified-host functional evidence. On a qualified Arch host run complete clean Stage 1A→1B→1C without publication reuse, independent relocation/functional checks, fresh Manage closure and independent ordinary Sed r1 build and publication from matching exact general configuration with original Bootstrap workspaces and Bootstrap-specific inputs unavailable. Record exact tested revision, config, observations, source verification provenance, commands/results, artifact identities and closure checks in new evidence. Preserve all historical evidence. Reverify affected obligations if implementation/configuration changes after testing.
7. Complete cumulative Semantic Review against exact consumed Design, reviewed Plan, active normative requirements and evidence; Acceptance requires intentional integration into main. Mechanical Validation alone is insufficient.

The matrix and ordinary production interface are selected Planning contracts; live endpoint, signer trust and construction compatibility qualification remain mandatory Build/Validation work. No unqualified identity is automatically approved. Return to Planning for deviations, or Design if new consequential system meaning is required. Ordinary internal file names, data representation and algorithms remain Build decisions.
