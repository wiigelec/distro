---
doc_id: DP-006
title: Buildroot Environment and Stage 1C Transition Architecture
depends_on:
  - DP-001
  - DP-002
  - DP-003
  - DP-004
  - DP-005
---

# Buildroot Environment and Stage 1C Transition Architecture

## Purpose

Stage 1C converts the verified Stage 1B temporary target-native filesystem into independently published ordinary Distro packages from which Manage can install a production package-construction environment. Stage 1C is a Bootstrap configuration of the existing Build engine, not a parallel engine or special package format. The published packages, resolved through their ordinary manifest-derived relationships, supply subsequent production Build operations and Stage 2.

## Stage 1C input and operation

Stage 1C retains the command and stage ownership established by DP-002:

```sh
./product/scripts/build distro-buildroot \
  --root /path/to/rootdir \
  --cross-chroot /path/to/crosschrootartifact
```

Build must consume a matching, verified Stage 1B archive and completion metadata, safely restore it as a temporary construction root, and avoid dependency on the Stage 1B build workspace. The imported filesystem is a bootstrap input, not a collection of already-installed Manage packages. Its presence does not confer package ownership or allow its files to be silently reused as the published package payloads.

## Single production execution model

Stage 1C and normal package construction use the same buildroot execution mode of the common parameterized Build engine established by DP-003.

The resolved construction request establishes the package selections, verified source requirements, selected recipes, buildroot environment input, and independent package staging requirements.

For Stage 1C only, the initial environment's source is the local verified Stage 1B filesystem because the corresponding Distro packages do not yet exist. Once available, the normal environment source is a Manage-resolved package collection.

Environment establishment consumes the explicitly selected input through the common execution contract. This difference in input source does not establish a separate construction engine, package-selection mechanism, or package-production workflow.

Ordinary production construction shall not require Bootstrap-specific package selections, stage configuration, temporary filesystem artifacts, or construction records.

The control-plane Build application may operate outside the isolated environment while the package-construction processes run inside it; placing the controller inside is not a product requirement. The execution contract must prevent undeclared foreign-host tools, runtime libraries and filesystem state from satisfying target-native construction requirements. The construction environment has deliberately bounded mounts, environment, writable build and staging locations, and fails closed when its required isolation cannot be established. The precise namespace technology and mount layout are Planning decisions.

## Native construction and package handoff

Stage 1C establishes its context-specific package selections and directly executed Bash recipe selections through the common configuration resolution contract defined by DP-003.

The common construction engine consumes the resulting resolved configuration and constructs the native package files required by the selected production environment. Every package is staged independently from the temporary construction root and from other package payloads.

Build then invokes the standard Manage creation and publication operations defined by DP-004 and elaborated by DP-005.

Package identities and manifest-derived dependencies are not reconstructed from the temporary root's directory contents. Rebuilding a package already represented by temporary Bootstrap files must not implicitly claim unrelated files or transfer their ownership. Build and Manage retain their separate duties throughout.

## Bootstrap closure and publication outcome

The `distro-buildroot` metapackage declares the intended production environment requirements through the authoritative package model. The published closure must contain the native tools, runtime libraries, headers, executable interpreters and other capabilities necessary to run the chosen Build construction workload, including dependencies needed by the Build executor where that executor runs. The exact package inventory, version selections and representative workload belong to Planning. The Stage 1B baseline alone does not establish this closure.

Stage 1C's product output is the selected ordinary Bootstrap packages created and published through Manage. Successful Stage 1C Build execution requires independently verifying that all selected packages are published and their dependency closure installs into a fresh managed root that can execute the required isolated production workload without importing undeclared files or tools from Stage 1B or the foreign host. A failure of construction, package verification, installation, or representative execution must produce a failing Build result. Build success is evidence for later Semantic Review, not a new package artifact, special collection authority, or substitute for intentional FS-004 Acceptance.

## Independent verification

Verification must distinguish:

1. **Bootstrap-input capability:** the verified Stage 1B environment can execute the selected native construction workload.
2. **Package correctness:** selected package artifacts have valid identity, integrity, dependency and ownership information and can be consumed independently by Manage.
3. **Production-environment closure:** a fresh root assembled by Manage from the selected published packages can execute a representative native package build using the normal production Build environment-assembly and recipe-execution path, with no undeclared host userspace or temporary-bootstrap dependency. The test must use the same Manage-resolved package installation and Build execution behavior required for subsequent production builds, not a Stage 1C-only assembly or execution substitute.

Static dependency/ELF inspection supports the third condition but is not sufficient alone; representative execution is required. Tests must not claim that a successful Stage 1B handoff establishes full Stage 1C readiness or that one representative build establishes universal package buildability.

Stage 1C does **not** perform the final Distro-host generation-to-generation self-replication proof, construct `distro-base`, or install a bootable system. Those remain later Bootstrap and component responsibilities under DP-002.

## Failure and publication boundaries

A failed source verification, native construction, package creation, publication, dependency resolution, fresh Manage installation, or independent managed-root test must cause the Stage 1C Build invocation to fail. Manage's repository index and immutable artifact-integrity rules protect already published individual packages during failed or interrupted publication. Stage 1C must not return success merely because some or all package artifacts have been staged or published; it returns success only after the required installation and functional verification gates pass. No separate completed-collection promotion or selector is required.

## Progressive implementation

Planning may select smaller Functional Sets than the whole Stage 1C workflow, including a first end-to-end Build-to-Manage package slice, provided the slice uses the durable package and buildroot contracts rather than a throwaway implementation. There is no requirement to implement all Manage upgrade/removal behavior or the full later `distro-base` dependency graph merely to demonstrate the initial package-creation path.

The G1 package/Manage prototype and the package-closed buildroot/mount-namespace prototype are technical references to evaluate during Planning. Their discovery-driven selections, JSON command-language recipes, and direct Build-owned package writers are not adopted as Design authority.
