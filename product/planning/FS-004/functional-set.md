---
functional_set: FS-004
title: Stage 1C Native Buildroot Completion
design_revision: 55506eb916345317a5d24853ffcbbba3a9fc5375
---

# FS-004 — Stage 1C Native Buildroot Completion

## Selected Design

The exact accepted Design state selected for reconciled Planning is `55506eb916345317a5d24853ffcbbba3a9fc5375`, integrating PR #13 after FS-003 Acceptance at `2d2f3773c208e7783efa3e2160f2fd524cf5d91a`. This includes the accepted DP-003/DP-005 Distro-maintained source and package-version amendments. Selected Product Design is `product/design/DP-001` through `DP-006`, especially DP-003 (shared manifests, dependency categories and recipe authority), DP-004 (Manage installed package operations), DP-005 (artifact, repository, installed-state and metapackage semantics) and DP-006 (complete native buildroot closure and verification).

## Functional Outcome

On a qualified foreign Linux host, Build consumes the verified Stage 1B handoff and produces the explicitly selected Stage 1C packages through the shared native recipe executor. Manage creates, publishes, verifies and installs each ordinary package, including the payload-free `distro-buildroot` metapackage whose manifest-defined relationships select its dependencies. Normal production `build --package` automatically installs those published dependencies into a fresh workspace and uses the same native executor. No special completed-collection object, selector, publisher, or Build completion subcommand is introduced.

## Included Scope

- The exact ten Stage 1B package names and versions, plus Linux headers 7.1.8 and Glibc 2.44 inherited as source selections from Stage 1A, rebuilt with Stage 1C-native recipes. The nineteen payload-bearing package identities, including the Distro-owned `filesystem` package, plus the separate payload-free `distro-buildroot` metapackage, must pass independent production-environment closure verification. The six additional Stage 1B-provided native capabilities selected for Stage 1C are Findutils 4.10.0, Rsync 3.5.2, Gzip 1.15, M4 1.4.21, Bison 3.8.2, and Python 3.13.11; this selection expansion requires Semantic Planning Review.
- Shared-manifest dependency semantics and selected relationship resolution; dependency-aware build order, per-package independent staging, and fixed package identities.
- Manage support for metadata-only metapackages, verified dependency closure, safe package installation into a designated fresh target root, installed-state authority, and rejection of missing, conflicting or corrupt package records.
- Correct handling of required filesystem layout links and owned path collisions in the package model and managed root.
- One production Build native execution path whose root provider can be verified Stage 1B handoff during bootstrap or a Manage-installed package collection later.
- Independent closure verification and representative native execution in the fresh managed environment, plus failure and no-host-userspace negative evidence.
- Exact mechanical bindings and qualified-host evidence, Semantic Build Review and intentional Acceptance into `main` only after all gates pass.

## Excluded Scope

- Stage 2 `distro-base`, bootable OS installation and general system configuration.
- Final Distro-host generation-to-generation self-replication proof (expressly excluded by DP-006).
- Remote repository service, dynamic upstream version discovery, package scripting hooks, arbitrary upgrade/downgrade/removal policies, and general multi-operation rollback beyond the Stage 1C completion integrity requirements.
- A second Build engine, package writer, publisher, interpreter, or Stage 1C-specific managed-root assembler.

## Completion Boundary

The existing `build distro-buildroot --root ... --cross-chroot ... --publish ...` invocation shall return success only after all selected ordinary package artifacts are verified in the output Manage repository, their manifest-derived dependencies resolve and install safely into a fresh root, and the ordinary production `build --package sed --root ... --repo ... --publish ...` path independently produces and verifies Sed r1 in a separate initially empty repository. Errors in any stage produce a failing Build result. A successful Build invocation provides verification evidence, not a special collection publication or automatic FS-004 Acceptance. The Stage 1B construction root cannot substitute for the independently installed root.

## Planning State

The previously selected accepted Design baseline `55506eb916345317a5d24853ffcbbba3a9fc5375` remains recorded in `design_revision` for historical provenance. The packages-only DP-005/DP-006 amendment is presently on the FS-004 working branch at `3a7177e7353e167754a50a3d354d6ba74e555f7e`, **not yet accepted into `main`**. Its selection and exact accepted revision must be reconciled through Semantic Design and Planning Review before activation and acceptance; do not silently repoint `design_revision` to an unaccepted branch commit. All FS-004 requirements remain inactive pending registered mechanical bindings, qualified-host checks and intentional integration.
