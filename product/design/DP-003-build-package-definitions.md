---
doc_id: DP-003
title: Build Package Definitions and Selections
depends_on:
  - DP-001
  - DP-004
---

# Build Package Definitions and Selections

## Purpose

Build and Bootstrap share a configuration-driven package model consisting of authoritative package manifests, package selection configuration, and directly executed Bash recipes.

Package manifests define package identity and requirements. Package selection configuration establishes the requested packages, selected versions, source verification values, and recipes. Recipes contain the package-specific commands that construct and install files.

Build resolves construction requirements and selections into explicit construction requests consumed by a common, parameterized construction engine.

Adding a package requires adding its configuration and recipe, not modifying Build application source code. Changing compatible package selections should not require modifications to the construction engine.

## Configuration Authority and Information Flow

Build distinguishes static configuration from dynamic configuration according to the authority and origin of the information.

Static configuration establishes user-maintained requirements, policy, and explicit selections. Authoritative package manifests and user-maintained package selection requirements are static configuration.

Dynamic configuration supplies information obtained through discovery, configuration resolution, and execution.

Discovered configuration represents observed external information, including applicable host capabilities, available tools, package versions, and upstream release information. Discovery does not independently establish package requirements or construction policy.

Resolved configuration establishes the concrete selections and parameters required to execute a construction request. It combines applicable static requirements and selections with discovered information where required. Resolved configuration identifies exact package versions, source verification selections, recipes, dependency selections, and execution parameters before those selections are consumed by construction.

Execution-derived configuration represents information produced by completed operations, including artifact identities, verification results, and filesystem inventories where required. It communicates established results to subsequent operations without embedding historical execution results in implementation source.

These categories describe information authority and flow, not necessarily separate files or implementation modules.

Dynamic configuration shall not override authoritative manifest requirements, weaken applicable verification requirements, or introduce an independent source of package dependency declarations.

Static configuration may establish applicable verification policy within the requirements of Product Design. Resolved configuration identifies the verification behavior and parameters applicable to a construction request. Execution-derived configuration supplies observed verification results and the identities of the objects to which those results apply.

Configuration shall not authorize omission or weakening of verification required by the applicable construction contract. The construction engine shall enforce applicable verification and completion conditions and shall not treat an unverified configuration assertion as evidence that verification has succeeded.

Missing, inconsistent, unsupported, or unsatisfied configuration shall cause the applicable operation to fail rather than silently establish alternate policy or construction behavior.

## Package Manifests — Static Definitions

Package manifests form one authoritative, user-maintained collection under `product/src/build/packages/`. The collection consists of multiple files, which users may organize in subdirectories by functionality or any other scheme. File organization does not determine package identity or behavior. Each package has one authoritative manifest, maintained independently of individual build requests.

Manifests are YAML files defining package identity and characteristics, including the package name, source provenance and verification method, and dependencies. An upstream-source manifest defines the upstream project, release locations and archive naming; an archive name or URL may use `{version}`, resolved from the concrete selected version. Initially, external sources are verified upstream release archives rather than Git checkouts. The manifest declares the source verification scheme (such as SHA-256 or an applicable signature-verification method), not a checksum for any selected upstream release. Package selection configuration owns version-specific verification selections, which Build must validate before construction. This division does not permit selection configuration to redefine source locations, verification schemes, or dependencies.

## Distro-Maintained Package Sources

The shared package model supports both externally sourced packages and **Distro-maintained packages**. A Distro-maintained package may be constructed from versioned repository-local definitions, configuration, scripts, or other checked-in source files rather than a downloaded upstream archive. Examples include an initial `filesystem` package and Distro-specific integration packages. A Distro-maintained package may have no compiled source code; its selected Bash recipe still constructs a separately staged package payload through the common Build engine. A payload-free metapackage uses the same package identity, manifest authority and Build-to-Manage handoff, without requiring fabricated source archives or payload files.

Each manifest declares its source kind and authoritative source location or repository-local definition; it never chooses the package version. For an external archive, resolved selections pin the release version and its expected verification value. For a repository-local source, the resolved selection pins the Distro package version and selects its recipe, while Build binds the selected source files and recipe to an exact immutable repository revision and records their verified content identities. A mutable working tree or an unverified path is not sufficient source provenance. The exact local-source selection schema and revision-binding technique remain bounded Planning decisions; they must fail closed on missing, changed, or non-regular inputs and must not be simulated with fictitious upstream URLs or checksums.

Both kinds use the same authoritative dependency categories, selected recipes, isolated construction and independent staging, fixed package identities, Manage-created artifacts and repository publication. Source kind is not a package-name special case, alternate engine, separate publisher, or authorization for Build to create package archives. Local-source packages must not bypass the host/target isolation appropriate to their selected construction mode.

**Manifests do not select concrete versions or contain build instructions.** They may define package-specific version formats, identity correspondences, normalization and discovery rules needed to resolve source selections. These rules describe how observations are interpreted; they do not independently choose package requirements or establish observed versions.

The manifest collection is the **sole source of package dependency declarations**. Package lists and recipes do not add, replace, or override those declarations.

Dependencies have three categories:

- **Build tools:** needed to construct the package, but not required on the installed target solely because they were build tools.
- **Build link dependencies:** needed to construct the package and declared as requirements of the installed package.
- **Runtime dependencies:** needed by the installed package, regardless of whether they are needed during its construction.

Where dependency requirements vary with build context, that conditional meaning must be expressed by the manifest rather than redefined by a package list or recipe. The condition mechanism remains open.

## Package Lists and Selection Resolution

Package lists identify requested packages and applicable package selection requirements. User-maintained YAML lists may establish explicit versions, source-kind-appropriate verification selections, and Bash recipe selections directly.

Package lists reference authoritative manifests rather than duplicating package identity, source descriptions, verification schemes, or dependency declarations. Version-specific verification values are selections, not manifest-source redefinitions.

A representative explicit selection is:

```yaml
packages:
  - name: binutils
    version: "2.47"
    recipe: binutils/cross-toolchain.sh
```

Package selections may also be established through dynamic configuration resolution. The applicable selection policy determines how discovered information is used to establish concrete versions and verification values.

Explicit and dynamically resolved selections supply the same construction input contract. Construction does not depend on the mechanism by which a valid selection was established.

The selected version determines the version used to resolve source archive references from the authoritative manifest. Dynamic source selection shall preserve the manifest's source provenance and verification requirements. Computing a checksum from an acquired source does not independently verify that source.

Dependency relationships remain exclusively defined by authoritative package manifests. Selection resolution establishes the concrete package and version selections necessary to satisfy those relationships.

Lists and resolved selections identify the appropriate recipe for the construction context. They do not contain package configure, compilation, installation, or other construction commands. The same manifest may be selected with different recipes in different construction contexts.

General package-list storage is under `product/src/build/lists/`; Bootstrap stage-specific lists are stored under `product/src/build/bootstrap/<stage>/lists/` (for Stage 1A, `product/src/build/bootstrap/cross-toolchain/lists/`).

The precise selection policy, discovery mechanisms, dependency-resolution algorithm, configuration schemas, and generated configuration storage remain for bounded Planning and subsequent Design where necessary.

### Dynamic source discovery and verification

The applicable selection policy identifies which observed information determines source versions. For foreign-host Bootstrap, DP-002 establishes the installed Arch package database as that observation authority. The common Build selection capability resolves required source identities from the applicable observations and authoritative manifest information. Package-specific discovery information belongs in the package manifest, including host package counterparts, version correspondence and normalization, upstream release discovery locations and archive naming, verification discovery locations and formats, and applicable signer trust requirements. Supplementary sources follow the same authority model through their parent package manifest. Discovery information is maintained independently of particular observed versions and version-specific verification values.

Build provides reusable discovery, normalization, verification and selection capabilities parameterized by this configuration. Adding or changing compatible package-specific discovery information does not require modifying generic implementation behavior. A genuinely different discovery mechanism may require a new reusable capability; configuration selects established behavior rather than embedding executable construction commands or introducing a configurable programming language. Source discovery does not establish another dependency model, source acquisition engine or construction engine.

For dynamic upstream selection, authoritative upstream verification information must correspond to the exact selected archive or other explicitly supported source input. Build obtains expected checksums from the configured authoritative upstream locations. Applicable signed checksum information must be authenticated according to the configured trust policy. Where the upstream provides a different supported strong checksum or a detached signature rather than a SHA-256 checksum, Build may establish the SHA-256 source pin only after verifying the exact source bytes against that authoritative information. Signature verification uses explicitly established trusted signer identities or trust configuration, not an identity asserted by the acquired source or signature alone. Computing a checksum from unverified downloaded bytes is not source authentication.

Upstream verification policy shall support required packages whose upstream release practices use legacy verification credentials or algorithms. Strong upstream checksums or strong signatures from authorized, currently valid signing credentials are preferred. Where those mechanisms are not available for an applicable source, the authoritative package manifest may explicitly authorize a narrowly scoped legacy signature digest or expired-credential policy for that source. Such authorization is static, reviewed policy, not a fallback inferred from verification failure, a signature-provided identity, or permission to omit verification. A legacy digest authorization applies only to the declared digest and authorized signer; an expired-credential authorization requires a cryptographically valid signature from the authorized signer whose asserted creation time falls within the applicable credential validity period. The asserted signature time is not independently authenticated evidence of signing time, and these exceptions provide reduced assurance; their use and applicable policy shall be recorded in resolved verification provenance. Revoked or unauthorized signing credentials, invalid signatures, missing verification evidence, and checksum mismatches remain failures. Expiration of unrelated historical subkeys does not itself invalidate an otherwise acceptable signature. Verification evaluates the actual signing credential and its authorized primary identity, including the applicable key binding and signature-specific status. Legacy authorization shall not globally weaken verification for other packages or sources.

Resolved selections retain exact source identities, verification values and sufficient provenance to establish how the selections and verification values were obtained. Observed host versions, upstream release versions and Distro packaging revisions remain distinct. Missing, ambiguous, inconsistent or unsupported discovery or verification information fails closed; no unconfigured fallback selects a different release, source location or weaker verification method. The common Build engine continues to enforce applicable source verification before construction. Any source acquisition required for verification resolution uses common Build capabilities rather than an independent Bootstrap downloader.

Explicit ordinary production selections remain independent of foreign-host discovery and Bootstrap-specific configuration or artifacts. The exact configuration schemas, supported normalization and verification mechanisms, trust material handling and selection persistence interfaces remain bounded Planning decisions.

## Package Recipes — Bash Build Instructions

Recipes are user-maintained **Bash scripts** under `product/src/build/recipes/` for general Build operations and `product/src/build/bootstrap/<stage>/recipes/` for Bootstrap stage-specific operations (for Stage 1A, `product/src/build/bootstrap/cross-toolchain/recipes/`). Each recipe is selected through the common selection contract and directly executed by Build. Recipes contain the ordered, package-specific operations needed to configure, compile, and install their package, including fixed compiler flags, configure options, patches, and cleanup where appropriate.

Recipes should remain straightforward to read, run, and modify, resembling upstream or LFS construction instructions. Separate recipes may establish different construction behavior for different contexts rather than requiring one heavily parameterized recipe to support every context.

Fixed options that express package-specific construction behavior may reside in recipes. Foreign-host-derived values, selected package versions, workspace locations, and execution-derived information required by recipes shall be supplied through the applicable construction context rather than embedded as historical assumptions.

Recipes consume the explicitly supplied execution context and shall not depend on undeclared configuration state.

Build prepares the workspace and supplies a small standard execution context, including the extracted source directory, package build directory, installation root, and target triplet where applicable. The exact interface is subject to Functional Set definition. Recipes may use those standard values but should not require Build to parse their internal commands. A recipe is an ordinary Bash script and can be run independently when the required build context is provided.

**Build does not generate another script, translate a recipe language, or maintain a configurable command map.** It invokes the selected Bash recipe directly and records its outcome. The trusted, user-managed environment permits normal Bash recipes; a restricted command language is not a Design requirement.

## Host-Executed Build Isolation

Every Build operation that constructs package files using host-provided tools, including host-executed Bootstrap stages, shall execute its construction recipes within a controlled sandbox rather than in the unrestricted host environment. This host-execution isolation is distinct from the `distro-buildroot` production execution mode; it does not introduce a separate Build engine or a fourth product component.

The sandbox shall provide a deliberately defined construction environment: controlled environment variables, executable search paths, filesystem visibility, and explicitly designated writable build and installation locations. Required host tools and resources may be made accessible intentionally, but incidental host environment state shall not silently determine construction behavior.

Host system files and directories shall be protected against accidental modification by construction recipes. Absolute paths used during construction shall resolve to the intended sandbox-visible filesystem; installation shall be confined to designated writable installation roots rather than the host system. For temporary Bootstrap filesystem construction these are the private construction roots defined by DP-002; for publishable package construction they are independent package staging roots. If the required isolation cannot be established, Build shall fail rather than silently fall back to unrestricted host execution.

Bootstrap filesystem artifacts shall be usable after extraction into a different absolute host workspace location. A stable sandbox-visible target filesystem layout may be used to preserve toolchain path expectations without requiring the same host workspace path in successive stages. Portability means functional use after restoration, not merely successful archive extraction.

The sandbox technology, namespace and mount configuration, resource allowlist, exact environment contract, and verification mechanisms remain for bounded Planning and Build. Isolation protects against accidental host writes and environment leakage; it is not asserted to be a complete security boundary against malicious recipes.

## Parameterized Construction Engine

Build uses one common construction engine for Bootstrap and ordinary package production.

Selection resolution and construction are distinct responsibilities within Build. Selection resolution establishes a complete construction request from authoritative package requirements, applicable selection policy, and discovered configuration. The construction engine consumes the resolved request without independently reselecting packages according to Bootstrap stage or host identity.

Resolved construction requests establish the applicable construction operations and their required execution ordering. Package identity does not imply that a package may be constructed only once within a construction sequence.

A construction sequence may select multiple construction operations for the same package where different construction contexts, recipes, or preceding construction results are required.

The common construction engine shall preserve the applicable ordering and construction dependencies without independently introducing Bootstrap-specific sequencing policy. The representation and resolution of construction ordering remain for bounded Planning.

The construction request establishes the applicable:

- Resolved package selections and dependency relationships.
- Source identities and verification requirements.
- Selected Bash recipes and recipe execution context.
- Execution environment and its input source.
- Construction destination and workspace parameters.
- Construction output and publication disposition.
- Required verification and completion conditions.

The common engine acquires and verifies selected sources, establishes the configured execution environment, prepares construction workspaces, executes selected Bash recipes, collects construction outputs, and performs applicable verification.

Controlled host execution and isolated buildroot execution are supported execution modes of this engine. Verified Bootstrap filesystem artifacts and Manage-installed package collections are supported environment inputs where appropriate.

Construction into a private temporary filesystem and construction into independent package staging roots are distinct output models. Each retains its applicable requirements under DP-002, DP-004, DP-005, and DP-006.

Publishable package construction uses the established Build-to-Manage handoff. Build may coordinate package creation and publication or retain created packages without publication where required by the configured operation. Manage remains the sole authority for package creation, publication, and installed-package state.

The supported configuration parameters do not imply that every combination is valid. Unsupported combinations shall fail rather than silently invoke alternative construction behavior.

The common engine may be composed of independently implemented capabilities with explicit input and output contracts. Commonality does not require a monolithic implementation module, a configurable command language, or arbitrary runtime composition of construction mechanisms.

## Execution and Component Boundaries

Build is one host-agnostic execution engine. It can run on a foreign Linux host (such as Arch) or on a Distro host. Invocation parameters select whether package construction uses host-provided tools in a controlled host-execution sandbox or runs inside an isolated environment established from `distro-buildroot`. For buildroot execution, CLI parameters select the source for constructing that environment: normally the package server, or the local Bootstrap artifact during Stage 1C. Host identity does not determine the execution mode.

Bootstrap is a special Build operation using the shared manifests, resolved selections, and recipes, not a distinct package-building engine. Bootstrap Stages 1A and 1B execute using host-provided tools within the controlled host-execution sandbox. Stage 1C and normal publishable package construction execute inside `distro-buildroot`. Stage 1C selects a local Bootstrap artifact instead of package-server packages because the initial packages are not yet published. This changes the source for establishing the buildroot, not the Build engine or its execution mode.

Build resolves requirements and exact package and recipe selections through the common selection contract. The common construction engine consumes these selections, acquires and verifies sources, prepares the execution context, executes recipes, and installs resulting files into the designated construction or package staging root appropriate to the operation. Package-specific construction commands belong in recipes, not in Build application code or package lists.

Build invokes Manage for package creation and publication. Manage assembles staged files into packages with metadata and publishes them through the interfaces defined in DP-004. This applies to publishable Bootstrap and normal package builds, not to the temporary filesystem handoffs of cross-toolchain and cross-chroot. Manage derives dependency metadata from authoritative manifest information supplied by Build; it does not maintain an independent source of dependency declarations. Install uses Manage for package installation.

The `distro-buildroot` metapackage defines the requirements for Build's isolated build environment, and `distro-base` identifies the minimal bootable package set. They use the common package-definition model; their detailed selection and dependency mechanics remain for subsequent Design.

## Progressive Decomposition

This document establishes authoritative package manifests, explicit and dynamically resolved package selections, independently selected Bash recipes, configuration authority, execution-environment selection, and a common parameterized construction engine.

The separation between selection resolution and construction permits dynamic selection mechanisms to be introduced without establishing an alternative construction engine.

The exact configuration schemas, signature-verification mechanisms, recipe invocation interface, context-dependent dependency expressions, dependency-version resolution mechanics, and implementation module interfaces remain for bounded Planning.

The foreign-host Bootstrap selection policy is established in DP-002 and the common dynamic discovery and verification authority model is established here. Detailed mechanisms remain for bounded Planning. Broader autonomous package-selection policy remains subject to subsequent Design and Planning.
