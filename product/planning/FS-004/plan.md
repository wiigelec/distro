# FS-004 — Technical Plan: Stage 1C Native Buildroot Completion

## Objective and starting state

Complete DP-006 Stage 1C, beginning from accepted FS-003 at `2d2f3773c208e7783efa3e2160f2fd524cf5d91a`. FS-003 already supplies validated handoff restoration, target-native recipe isolation, independent staging, fixed identity, Manage create/publish and local index verification for Sed 4.10. Preserve these interfaces and acceptance evidence. The product outcome is a package-derived native production environment, not merely an expanded Stage 1B reconstruction.

## Full package selection and dependency authority

The Stage 1C selection is reconciled from the initial ten Stage 1B selections, two foundational Stage 1A selections, and one Distro-owned filesystem package to nineteen payload-bearing package identities. The six additional Stage 1B-provided native tools are explicitly selected below for review as part of the bounded construction environment; their presence in Stage 1B does not by itself prove their necessity or sufficiency. Preserve the accepted versions, source identities and SHA-256 digests, but use independently reviewed Stage 1C target-native recipes.

| Package | Version | Selection origin |
| --- | --- | --- |
| filesystem | 1 | Distro-owned filesystem definition |
| bash | 5.3 | Stage 1B |
| coreutils | 9.10 | Stage 1B |
| sed | 4.10 | Stage 1B |
| grep | 3.12 | Stage 1B |
| gawk | 5.4.0 | Stage 1B |
| make | 4.4.1 | Stage 1B |
| diffutils | 3.12 | Stage 1B |
| tar | 1.35 | Stage 1B |
| binutils | 2.47 | Stage 1B |
| gcc | 16.2.0 | Stage 1B |
| linux | 7.1.8 | Stage 1A, headers-only payload |
| glibc | 2.44 | Stage 1A, native libc payload |
| findutils | 4.10.0 | Stage 1B native tools |
| rsync | 3.5.2 | Stage 1B native tools |
| gzip | 1.15 | Stage 1B native tools |
| m4 | 1.4.21 | Stage 1B native tools |
| bison | 3.8.2 | Stage 1B native tools |
| python | 3.13.11 | Stage 1B native tools |

The authoritative Stage 1C source-version and checksum selections are recorded in `product/src/build/bootstrap/distro-buildroot/lists/native-sources.yaml`. Their inherited source provenance is checked against Stage 1B `cross-chroot.yaml` and Stage 1A `cross-toolchain.yaml`; in particular, the six added native tools (Findutils, Rsync, Gzip, M4, Bison, and Python) have matching selected versions and SHA-256 checksums in the Stage 1B list. The native source selection does not supply an independent source-location or dependency authority. GCC retains its selected GMP 6.3.0, MPFR 4.2.2 and MPC 1.4.1 supplements. Supplements do not automatically become separate package identities.

Build shall create a distinct Stage 1C selection for these nineteen payload-bearing packages. Linux headers must be available before native Glibc construction. Glibc must be freshly constructed and independently staged, providing the target runtime, dynamic loader and development files required by the managed production environment. Stage 1A recipes are cross-compilation references and shall not be executed unchanged as Stage 1C-native recipes.

The `distro-buildroot` metapackage is a separate, payload-free published identity selecting the reviewed package closure through manifest-owned install relationships. Its archive does not concatenate or contain dependent package payloads; Manage installs and tracks each dependency individually. Do not use a package-list-generated dependency graph as a competing authority.

The representative production workload is rebuilding Sed 4.10 from verified source using the normal Build execution path, with isolated staging and Manage package creation/publication.

The `filesystem` package has initial selected identity `(filesystem, 1, x86_64, 1)` and is a Distro-owned local-source package, not an upstream source archive. Its one authoritative package manifest resides under `product/src/build/packages/`. The Stage 1C list selects version `1` and its directly executed Bash recipe. Build verifies that the selected local source definition and recipe are regular checked-in files from the selected repository revision and records their content digests in the build evidence. Neither a fictitious upstream URL/checksum nor an unverified mutable working-tree input may substitute for this identity. The existing upstream-archive source model remains unchanged for all other selections; introduce an explicit local-source variant in the shared selector, never a `filesystem` name-based exception or parallel recipe engine. The local source variant is a bounded extension for Distro-maintained definitions; if it cannot be represented under DP-003, return to Design before implementing it.

Build's selected `filesystem` recipe deterministically creates a fresh independent DESTDIR payload; it does not execute a package installation through Manage or write package archive bytes. The explicit real directories and their selected modes are: `/etc` 0755, `/usr` 0755, `/usr/bin` 0755, `/usr/lib` 0755, `/usr/include` 0755, `/usr/share` 0755, `/var` 0755, `/var/lib` 0755, `/var/cache` 0755, `/var/log` 0755, `/var/tmp` 1777, `/tmp` 1777, `/run` 0755, `/dev` 0755, `/proc` 0555, and `/sys` 0555. The selected links are `/bin -> usr/bin`, `/sbin -> usr/bin`, `/lib -> usr/lib`, `/lib64 -> usr/lib`, `/usr/sbin -> bin`, and `/usr/lib64 -> lib`. These are target-root-relative links; the package never includes device nodes, mounts, dynamically populated runtime state, or host files. Modes and links must be checked against the staged package bytes and again after installation. Verify the selected `/lib64 -> usr/lib` and other merged-`/usr` links against the actual Glibc dynamic loader, ELF `PT_INTERP` strings, runtime shared-library resolution, and native GCC/binutils execution paths in the fresh managed root. A mismatch is a closure failure; do not silently move a loader, create an unowned workaround link, or import Stage 1B runtime files. This does not purport to establish Stage 2 system policy.

Manage's package format shall preserve explicit directory entries and modes as verifiable metadata. Existing FS-003 archives without directory entries remain readable. Multiple packages may declare the same directory only when its effective mode and type are compatible with the selected filesystem policy; conflicting directory modes are rejected rather than allowing incidental install order to decide them. Only one package may own each regular file or symlink. Resolve canonical target-root paths under the selected merged-`/usr` layout, reject unsafe ancestors and traversal, and never follow a link outside the target root. Manage applies the `filesystem` package before dependent payloads as part of a resolved installation plan, not through a hidden name-based special case. The manifest-derived install relationships of `distro-buildroot` and of the dependent packages must establish the required filesystem selection; installation order alone does not create undeclared dependency meaning.

The selected filesystem directory hierarchy does not by itself
establish every eventual Stage 2 filesystem policy. If an additional
layout decision becomes necessary for Stage 1C, return to Planning.

The nineteen selected payload packages are not automatically proof of dependency closure. Verify executable interpreters, libraries, compiler support files, development headers and all selected build-tool requirements in the fresh Manage-installed root. If independent verification demonstrates an additional necessary package or unresolved filesystem policy, return to Planning rather than copying files from Stage 1B or silently expanding the selection.

Preserve the accepted FS-003 Sed slice and regression checks while consolidating the native production path. The full Stage 1C selection and native recipes shall be consumed by the generic runner; do not retain a parallel Sed-only construction engine.

Build shall resolve concrete selected versions, distinguish build-tool from install-relevant relationships, reject absent, ambiguous or cyclic dependencies, and derive deterministic construction order from authoritative manifests. No parallel dependency authority or package-specific branching is permitted in the Build controller.

## Current invocation reconciliation (Issue #28)

The initial FS-003 Sed-only invocation and selection obligations (FS-003-NR-001 and FS-003-NR-004) are inactive following completion of FS-004. Their normative text, historical Plan and Acceptance evidence are retained. The current Bootstrap invocation is the complete `build distro-buildroot --root <empty-workspace> --cross-chroot <verified-handoff> --publish <package-repository>` operation governed by FS-004-NR-001, NR-004, NR-018 and NR-019. Require the explicit publication destination as the technical refinement of the DP-002/DP-006 command form; the former invocation without `--publish` is retired rather than selecting an incomplete Sed-only operation or inferring an output repository. Do not introduce a second Bootstrap mode. Preserve the remaining applicable FS-003 functional obligations, shared Build/Manage contracts, qualified-host evidence and historical scope and Acceptance records. Reconcile their mechanical checks against the current production path without dropping applicable integrity or isolation checks. The Sed version and verified source selection remain governed by the full native package catalog and its source provenance, not a second Sed-only list.

## Accepted Design amendment and baseline control

The Distro-maintained local-source model and generalized selected-version identity in DP-003/DP-005 were integrated into `main` by PR #13 at `55506eb916345317a5d24853ffcbbba3a9fc5375`. The packages-only DP-005/DP-006 amendment was integrated into `main` by PR #24 at `78dfe0072e6e7f2f6978276b86bd7a7dc16b94e2`. FS-004 selects that exact accepted Design revision without changing the historical FS-003 baseline reference. Semantic Planning Review must assess the complete FS-004 Functional Set, Plan, and normative requirements against this accepted Design before Build activation. Mechanical Validation cannot substitute for semantic review or intentional acceptance.

## Manifest dependency categories and bootstrap resolution

Use the accepted DP-003 categories as distinct manifest-owned fields: `build_tools`, `build_link_dependencies`, and `runtime_dependencies`. The first category affects construction prerequisites but does not enter installed package relationships solely because it was needed to build. Both build-link and runtime categories produce explicitly selected install relationships. Resolve all names to exact selected versions/identities using the current stage list and its verified imported-provider capability set. Missing names, version conflicts, ambiguous selections and dependency cycles are errors. A verified Stage 1B capability can satisfy construction-time prerequisites while bootstrapping, but cannot satisfy any dependency in the separately installed published closure. Construction scheduling may use verified imported capabilities and selected construction results; installation closure uses only published package identities. Treat construction and installation as separate directed graphs. Construction ordering may contain imported Stage 1B capability edges and must reject unresolved dependencies and cycles after accounting for those verified imported providers. The final installed graph must be resolved solely from selected published package identities and independently reject missing edges and cycles; imported capability edges do not become installed relationships. In particular, construction of Glibc using the verified Stage 1B compiler and construction of native GCC against the selected Glibc must not be mistaken for a final GCC/Glibc installation cycle. If the manifest-declared installed graph does contain a true cycle, resolve it explicitly through Planning rather than silently suppressing an edge. Do not infer manifest dependency meaning from package lists, ELF audits, or recipes.

For backward compatibility, the legacy manifest `dependencies` field remains readable by existing Stage 1A/1B/FS-003 code, but Stage 1C publication must require explicit classification of every selected package dependency before production. The migration must not automatically interpret legacy dependencies as install dependencies or silently drop an install-relevant edge. Reject conflicting simultaneous legacy and categorized definitions unless an explicit compatibility rule proves equivalent meaning. The repository-local `filesystem` selection and source-free, empty-payload `distro-buildroot` selection use the same manifest/list/recipe and Build-to-Manage boundaries, with source-kind-appropriate verification rather than fabricated archives. Both execute their selected Bash recipes through the shared native executor. An explicitly declared payload-free selection may stage an empty payload; ordinary payload-bearing selections shall reject empty output. Source kind and payload policy shall be configuration-driven, not inferred from package names.

## Ordinary package publication and dependency resolution

Ordinary `manage publish` writes independently verified immutable artifacts and the authoritative repository package index. The `distro-buildroot` metapackage is itself an ordinary, payload-free package whose manifest-derived relationships select the nineteen published dependencies. There is no additional candidate selector, completed-collection document, or promotion transaction. Manage independently verifies all referenced package records and dependency closure, rejects ambiguity, corruption, ownership conflicts and missing dependencies, and installs into a fresh private root with durable installed state. An incomplete repository may contain valid individual packages, but the Stage 1C Build invocation must fail until its full published package selection and functional verification pass. Existing publisher index atomicity and failure integrity remain in force.

Build verifies the managed production capability using the ordinary `build --package sed` command with a fresh empty output repository, preserving Sed 4.10's unchanged r1 identity without overwriting the bootstrap package. The fresh independent build demonstrates use of the published package-derived toolchain rather than Stage 1B. Different independently verified archive bytes are permitted; verification checks functionality, interpreter/loader closure, identity, package relationships and owned-path layout, without imposing byte reproducibility.

## Generic native package production

Consolidate Bootstrap and ordinary production orchestration around the common selected-package constructor, source verification and `native_recipe_command` execution mode. Package-specific source supplements and recipe choices belong in configuration and recipes, not controller name branches. Fixed FS-004 inventory assertions belong in bounded selection validation rather than generic production policy. Construct each package from a verified Stage 1B provider during initial bootstrap, with isolated build directories and fresh per-package DESTDIR payloads; no output may sweep in imported filesystem content. Supply every package's fixed `(name, version, architecture, revision)` identity and resolved install relationships in the established Build-to-Manage exchange. Retain Build/Manage separation: Build never writes package archives or repository index records itself. The root provider changes at production time, not the recipe execution engine.

## Package model and metapackage

Extend the versioned Manage package model compatibly to support valid empty-payload metapackages without weakening path/member checks for ordinary packages. Represent `distro-buildroot` as an ordinary identity with manifest-owned relationships selecting the complete package closure. Keep path ownership conflicts deterministic and reject unsafe archive members and target escapes. Define and test the required merged-`/usr` layout links and their ownership before installing packages; do not silently create unowned filesystem repair links. The existing versioned repository index continues to authorize individual immutable package identities; no collection-specific schema extension is required.

## Manage dependency resolution and fresh-root installation

Introduce a bounded Manage installation operation with a clear CLI (for example `install --repo <repo> --root <new-root> --package distro-buildroot`) and an installed-state database distinct from the available-package repository index. Resolve an exact, unambiguous collection using authoritative repository records and selected dependencies; verify all archive digests, contents, link targets and ownership before applying any package. Construct the new root privately then atomically promote completion state; never present partial application as installed. Preserve explicit package ownership and record selected identities, dependency relationships, integrity references and owned paths. Handle non-directory conflicts and symlink ancestors without following target-root escapes. For FS-004 a fresh empty installation root is sufficient; upgrades, removals and general rollback are excluded. Manage owns verification of repository records, resolved installed identities, ownership, and installed payload integrity. Build consumes a defined Manage verification interface and fails on unsuccessful verification; it shall not duplicate Manage's installed-state parser, ownership resolver or archive verification internals. Build retains responsibility for native capability and isolation verification.

## Bootstrap execution and closure gate

All publication is ordinary per-package Manage publication. The existing `build distro-buildroot` invocation is the single bootstrap success boundary: it must verify the exact selected package inventory, resolve and install the metapackage dependencies through Manage in a fresh managed root, and execute the representative Sed r1 build through the ordinary production constructor, with an independent verified publication. Only then may it return exit status zero. It shall not create `completed-collection.json`, invoke a special Manage promotion command, or claim FS-004 Acceptance. If any verification fails, Build exits nonzero; valid previously published package artifacts remain valid and independently selectable under the ordinary repository index.

## Production Build consumer and independent proof

The normal production invocation (not a separate proof command) is:

```sh
./product/scripts/build --package sed \
  --root /path/to/empty-workspace \
  --repo /path/to/input-repository \
  --publish /path/to/verification-repository
```

`--root` names an existing, empty Build workspace, not a preinstalled root. `--repo` identifies the verified package repository from which Manage resolves and installs the published, payload-free `distro-buildroot` metapackage and its independently packaged dependencies. `--publish` identifies the destination repository and is the authority for verified reuse: if that repository already contains the exact selected and valid Sed identity, Build skips construction before provisioning a root; corrupt or conflicting records fail closed. For acceptance, use a separate initially empty `--publish` repository to force the unchanged r1 package through the production constructor. Build delegates package creation and publication to Manage and must not use a proof-specific runner. A repository may contain unrelated valid ordinary packages; resolve the requested exact identities without requiring the repository to equal the FS-004 inventory. The bounded FS-004 Bootstrap output must contain all twenty selected identities. General production selection remains explicit and configuration-driven; FS-004 demonstrates Sed, not arbitrary package buildability.

Use the same target-native sandbox and directly executed Bash recipe path in both cases: Stage 1B handoff root provider during bootstrap, Manage-installed root provider during ordinary Build. Execute a representative selected native package build within an independently installed `distro-buildroot` collection, with explicit source and build mounts, clear environment, isolated writable DESTDIR and no host tools/libraries. The host may orchestrate source retrieval and isolation, but must not satisfy native construction requirements. Verify ELF interpreter/dependency closure, staged executable functionality, package creation and repository publication. Perform a fresh-root test from repository bytes alone, with original Stage 1B and construction workspace unavailable.

## Validation and milestone ordering

1. Resolve and review package list/recipes, categorized dependencies, filesystem layout and representative workload. Return to Planning if closure requires a consequential new design decision.
2. Implement generic multi-package Build selection/staging and fail-closed native execution; test independent package outputs and existing FS-003 behavior.
3. Extend Manage package metadata for empty metapackages and implement local dependency resolution, fresh-root safe installation and installed state; integrate automatic provisioning through ordinary `build --package --root --repo --publish`.
4. Integrate published-package closure installation and independent production Sed proof into the existing `distro-buildroot` success path; test corrupt/missing artifacts, ownership conflicts, unsafe links, missing dependencies, cycles, interrupted install/publish and stale locks.
5. Prove a qualified-host full native build into an initially empty repository without reusing published artifacts, recording source revision, input handoff digest, selected identities, output artifact/index digests and results. Independently install and execute a native build from managed package outputs with Stage 1B unavailable; register active mechanical task bindings, run canonical `scripts/validate`, conduct Semantic Build Review and accept only by intentional integration into `main`.

## Decision control

Do not mark closure complete using Stage 1B files, host tools, a package tarball copied into a root without Manage, or an alternate Stage 1C-only install path. Do not silently extend scope to Stage 2 or final self-replication. If native recipe requirements, manifest dependency categories, merged-`/usr` ownership, or ordinary package publication and verification cannot be realized under accepted DP-003 through DP-006 meaning, return to Design/Planning before Build changes.

## Package identity reconciliation (Issue #28)

The current selected identity for the headers-only Linux payload is `linux-headers`, superseding `linux` in the historical package selection table above and matching the reconciled FS-001 manifest identity. Preserve version `7.1.8`, upstream Linux source URL and archive name template, selected source SHA-256, native recipe behavior and header installation paths. Reconcile the native source selection, recipe filename, manifest-owned dependency references (including the `distro-buildroot` metapackage), and mechanical inventory assertions. Newly constructed native packages shall use the identity `(linux-headers, 7.1.8, x86_64, 1)` and corresponding archive basename `linux-headers-7.1.8-x86_64-r1.tar.xz`; newly generated relationships and repository records shall use the reconciled identity. Preserve dependency categories, the nineteen payload-bearing selections plus metapackage, and all existing verification obligations. Do not introduce an alias or migration mechanism for historical artifacts or rewrite their evidence; this reconciliation applies to newly constructed Bootstrap outputs. Require canonical Validation and a fresh qualified-host Stage 1 regression with publication without reuse and independent ordinary Manage-installed Sed production before Acceptance.
