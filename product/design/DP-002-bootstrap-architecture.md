---
doc_id: DP-002
title: Distro Bootstrap Architecture
depends_on:
  - DP-001
  - DP-003
  - DP-004
---

# Distro Bootstrap Architecture

## Purpose

Bootstrap is the one-time process that establishes Distro's native package-production capability and a minimal bootable Distro system capable of reproducing its foundational build environment.

The final self-replication proof runs the Stage 1 construction sequence on the booted Distro host, generates replacement `distro-buildroot` packages without publishing them, and compares their packaged file lists with those of the published Bootstrap packages. If the file lists are equivalent, the Distro-host-built packages replace the Bootstrap packages on the package server. File-list equivalence is the specified proof criterion; byte-for-byte artifact identity is not required.

Bootstrap is not a fourth permanent Distro component. Build produces package file contents and coordinates package production, Manage owns package creation, publication, and installed package state, and Install owns system installation and configuration, as established by DP-001.

## Bootstrap Implementation Location and Invocation

Bootstrap implementation source resides under `product/src/build/bootstrap/`. Bootstrap is invoked through Build's existing calling script, `product/scripts/build`, using Bootstrap-specific parameters. It does not have a separate top-level `product/scripts/bootstrap` entry point.

The Stage 1 command forms are specified below. Other Build CLI parameters and internal command syntax remain open. Locating Bootstrap within Build does not make it a fourth ongoing primary component.

## Configuration and Coordination

Bootstrap configures and coordinates Build to establish Distro's initial native construction capability. Bootstrap owns the selection and coordination of its construction stages and their required artifact handoffs. It does not implement independent package selection, source acquisition, source verification, recipe execution, or package-construction mechanisms.

Each Bootstrap stage establishes an explicit construction request using the common configuration and execution contracts defined by DP-003. The request identifies the applicable package selections, execution environment, environment inputs, construction destination, output disposition, and verification requirements.

Bootstrap consumes the verified outputs of preceding operations through established interfaces rather than relying on their private workspaces or incidental implementation state.

Bootstrap should remain viable following extended periods of inactivity and compatible evolution of its supported foreign Linux host. Information discovered from that host shall be supplied through dynamic configuration rather than embedded in implementation source or fixed package recipes.

Compatible changes to host package versions, available tool locations, selected upstream releases, and execution-derived filesystem contents should be accommodated through configuration. Changes to actual upstream construction behavior, package requirements, or construction mechanisms may require corresponding modifications to recipes, manifests, or implementation.

This objective does not establish compatibility with arbitrary future foreign-host or upstream changes. Required compatibility, source verification, execution isolation, artifact integrity, and functional verification remain applicable.

## Shared Package Definitions and Selections

Bootstrap uses Build's authoritative package manifests, context-specific package selections, and Bash recipes, as established by DP-003.

Manifests define package identity, source information, verification requirements, and dependencies. Package selection configuration establishes the requested packages, resolved versions, applicable source verification values, and stage-appropriate recipes. Recipes provide package-specific construction commands.

Bootstrap obtains resolved selections through the common selection contract, using the selection policy applicable to its host and construction context. Bootstrap does not maintain a separate package-definition model or independently resolve package dependencies through stage-specific construction mechanisms.

### Foreign-host dynamic source selection

For Bootstrap on the supported foreign Arch Linux host, maintained construction configuration identifies the required package and supplementary source selections and their construction contexts without pinning upstream release versions or version-specific verification values. The installed Arch package database supplies observed package identities and versions through read-only discovery. The synchronized repository database and independently discovered latest upstream releases do not determine these selections. Discovery does not install, upgrade, or otherwise modify host packages.

Build resolves the observed installed versions to compatible upstream release identities using the authoritative manifest discovery information defined in DP-003. Arch packaging epochs, revisions, patchlevels and snapshot identifiers are distinct from upstream release identities; any correspondence other than an exact release match must follow explicit configured normalization policy. Missing required counterparts, ambiguous or unsupported correspondence, and unavailable required upstream verification information prevent successful resolution. Upstream projects, not Arch packaging metadata, supply the authoritative source verification information. Distro-maintained package identities and versions remain Distro-owned and are not derived from the foreign host.

Before cross-toolchain construction begins, Build establishes a complete resolved source selection for the required cross-toolchain, cross-chroot and distro-buildroot construction, including supplementary sources. All three operations consume that consistent selection, including the same resolved source identity and verification values wherever a source is repeated. The verified artifact handoffs convey and bind the applicable resolved selection and its provenance so subsequent operations can consume it independently of preceding private workspaces. Missing, inconsistent or altered selection information prevents successful handoff consumption. A change in the installed host package inventory between operations does not silently change the established source selection; applicable host qualification remains required. A new Bootstrap execution may resolve a new selection.

This foreign-host policy does not establish a permanent Arch dependency for Build, ordinary production, or the eventual Distro-host self-replication proof. Explicit selections remain valid under the common Build contract for other applicable contexts. The source selection policy for Distro-host self-replication remains subject to further Design.

Bootstrap Stages 1A and 1B use controlled host execution. Stage 1C and normal publishable package construction use the common buildroot execution mode. Stage 1C selects a verified local Bootstrap artifact instead of repository packages as the source for establishing its initial buildroot environment. The host may be a foreign Linux distribution or Distro itself.

The execution environment, its source, construction destination, and output disposition are established through explicit configuration. Bootstrap stage identity does not select an independent implementation of package construction.

## Stage 1 — `distro-chroot`

Stage 1 is initially performed on a foreign Linux host and produces the initial published package collection needed to establish Distro's isolated production Build environment. Its three substages have explicit artifact handoffs.

### Temporary filesystem construction boundary

Cross-toolchain and cross-chroot construct private, writable, disposable target filesystems through ordered recipe execution. Selected recipes may install directly into the designated construction root and intentionally replace files installed by earlier recipes. These temporary filesystems are not Manage-installed package collections; per-package payload staging, persistent package ownership tracking, collision authorization and historical file fingerprint matching are not required for their construction. Package-specific installation and integration choices belong in the selected recipes.

Verified input artifacts remain immutable; only their restored working copies are writable. Source verification, safe restoration, controlled host execution, workspace separation, functional verification, independent relocation verification and artifact integrity remain required. A failed or unverified construction must not be published as a complete handoff. Functional verification includes the applicable target tool and runtime dependency checks. Independent verification of a restored candidate archive remains distinct from construction; a separate copy of the construction root solely for ownership transitions is not required.

This boundary does not change the independent package staging, isolated production environment or Manage ownership requirements for Stage 1C and subsequent publishable package construction under DP-004 and DP-006.

### 1A — Cross-toolchain

```sh
./product/scripts/build cross-toolchain --root /path/to/rootdir
```

The `cross-toolchain` command selects host execution and the `cross-toolchain` package list. Build resolves the selected list against the shared manifests and passes the resulting construction request to the common engine for source acquisition, verification, and execution of the selected Bash recipes. `--root` designates the Bootstrap workspace directory. The workspace contains `build/` for source extraction and compilation, `root/` for the installed `/` filesystem hierarchy, and `artifacts/` for archives of the installed filesystem. Build installs the cross-toolchain files into `root/` and archives the contents of `root/` into `artifacts/`. The archive, not the temporary build workspace, is the Stage 1A output consumed by Stage 1B. The archive format, filename, and detailed filesystem contents remain for subsequent Planning.

Linux From Scratch (LFS) Chapter 5, *Compiling a Cross-Toolchain*, is the principal technical reference. The prototype is reference material, not package or implementation authority.

**Output:** cross-toolchain artifact within `--root`, consumed by Stage 1B.

### 1B — Cross-chroot

```sh
./product/scripts/build cross-chroot \
  --root /path/to/rootdir \
  --cross-toolchain /path/to/crosstoolchainartifact
```

The `cross-chroot` command selects host execution and the distinct `cross-chroot` package list. `--cross-toolchain` supplies the Stage 1A artifact. Stage configuration determines how that artifact is extracted into the local `/` hierarchy under `--root` and made available to the selected recipes. Build handles source acquisition and recipe execution without hardcoding package-specific construction commands. The exact stage-configuration interface remains to be defined.

All construction is executed from the host, not by building inside the temporary chroot being created. Linux From Scratch (LFS) Chapter 6, *Cross Compiling Temporary Tools*, is the principal technical reference.

**Output:** cross-chroot artifact within `--root`, consumed by Stage 1C.

### 1C — Distro-buildroot Bootstrap Packages

```sh
./product/scripts/build distro-buildroot \
  --root /path/to/rootdir \
  --cross-chroot /path/to/crosschrootartifact
```

The `distro-buildroot` command selects its own package list and construction inside a `distro-buildroot` environment. Its package list is distinct from the `cross-chroot` list because recipe selections differ, even where package selections overlap. The `--cross-chroot` parameter supplies the Stage 1B artifact. Stage configuration determines how the local artifact supplies the buildroot environment; Build does not contain package-specific construction commands. The exact stage-configuration interface remains to be defined.

Normally the `distro-buildroot` environment is assembled from packages available on the package server. In this initial Bootstrap case, CLI parameters select the local cross-chroot artifact as the source because the initial packages do not yet exist on the server. This is the standard buildroot execution mode with an alternate input source, not a separate Build engine or execution mode.

The configured workflow has Build produce the staged files and invoke Manage to create and publish the initial **Bootstrap packages**, including the `distro-buildroot` metapackage and its required packages. Manage assembles each package from Build's files and publishes it using the standard creation and publication operations defined by DP-004. These are identified as Bootstrap packages independently of whether the host is a foreign Linux system or Distro itself.

`distro-buildroot` is a metapackage defining the requirements for the isolated production Build environment, not a preassembled chroot image. The environment constructed for Stage 1C remains distinct from the temporary cross-chroot artifact.

**Output:** published initial Bootstrap package collection, installable by Manage.

## Stage 2 — `distro-base`

Stage 2 begins on the foreign host. Manage installs the published `distro-buildroot` package collection to establish the isolated production Build environment. Build uses that environment to build and publish the `distro-base` packages required for a minimal bootable Distro system. All published packages built after the initial `distro-buildroot` bootstrap are built within an environment established from `distro-buildroot`.

Manage and Install use the published packages to construct the minimal system. Booting that system transfers execution to Distro's own kernel and userland.

### Self-Replication Proof and Package Replacement

On the booted Distro host, repeat the logical Stage 1 sequence using Distro as the host rather than the original foreign distribution. The repeated process must acquire and extract its own sources, build from source, and package the packages comprising the `distro-buildroot` collection, without relying on the foreign distribution's build tools or libraries.

The resulting Distro-host-built packages are **not** published immediately. Compare each generated package's packaged file list with that of its corresponding published Bootstrap package. If the lists are equivalent for the complete `distro-buildroot` collection, replace the published Bootstrap packages with the Distro-host-built equivalents. The replacement completes the Bootstrap self-replication proof. If the file lists are not equivalent, do not replace the published packages; Bootstrap's proof remains incomplete.

The comparison concerns the package file inventories, not byte-for-byte identity of archive contents. The exact comparison mechanism and publication transaction are left to further Design.

## Package Set and Capability Boundaries

`distro-buildroot` names the metapackage that defines Build's isolated environment. The corresponding package collection includes the dependency closure required to construct that environment and build source packages and their build dependencies as required by Build. The self-replication proof uses reconstruction of this foundational environment to demonstrate that Distro has bootstrapped its native package-production capability; it is not a claim that every possible package has been individually tested.

`distro-base` names the package set required for the minimal bootable Distro system. The exact inventories, dependency relationships, and overlap of these sets remain open.

The cross-toolchain artifact, cross-chroot artifact, production isolated Build environment, published package collections, and bootable Distro system are distinct outputs or environments. Bootstrap establishes the first production Build environment; Build owns subsequent package production through that environment.

## Progressive Decomposition

This document establishes the stage sequence, artifact handoffs, ownership boundaries, initial-package exception, and final proof. Package inventories, dependency resolution, chroot composition, artifact formats, source-selection policies, comparison mechanics, and publication procedures may be refined when needed for bounded Functional Sets. No Functional Set is implied to cover an entire Bootstrap stage.

The earlier `distro-proto` repository and LFS chapters are technical references, not independent authority over Distro Product Design.
