# Distro operator guide

Run the maintained Build and Manage entry points from a clean Distro checkout
on a qualified, unprivileged Linux host. Use an Arch host for dynamic Bootstrap
source discovery. The commands below are an example workflow, not qualification
evidence or a guarantee that any particular host or upstream release passes.
The selected configuration and actual verification gates remain authoritative.

## Stage 1 workflow

Choose a fresh base directory outside the checkout and all input and output
repositories. The example assumes the parent of `BASE` already exists and
`BASE` does not. Do not reuse a failed construction workspace for a fresh
construction. Retain it for diagnosis.

```sh
BUILD="$PWD/product/scripts/build"
MANAGE="$PWD/product/scripts/manage"
BASE="$HOME/distro-stage1-new"
mkdir "$BASE" || exit 1
mkdir "$BASE/toolchain" "$BASE/chroot" "$BASE/buildroot" "$BASE/ordinary-sed" || exit 1

"$BUILD" cross-toolchain --check-host || exit 1
"$BUILD" cross-toolchain --root "$BASE/toolchain" || exit 1
"$BUILD" cross-chroot --root "$BASE/chroot" \
    --cross-toolchain "$BASE/toolchain/artifacts/cross-toolchain.tar.xz" || exit 1
"$BUILD" distro-buildroot --root "$BASE/buildroot" \
    --cross-chroot "$BASE/chroot/artifacts/cross-chroot.tar.xz" \
    --publish "$BASE/packages" || exit 1
```

Host check validates host tools, read-only Bootstrap source correspondence and
isolation. It does not download source archives, construct packages or create a
handoff. The cross-toolchain command discovers and verifies sources and freezes
the exact selected catalog; later Bootstrap steps consume the verified frozen
handoff. The optional `--certificates` option on cross-toolchain identifies an
existing dedicated canonical certificate store; without it the maintained
default is `~/.local/state/distro/bootstrap-certificates`.

The handoff archives are complete only with their matching verified completion
metadata (`cross-toolchain.json` or `cross-chroot.json`). The output repository
is authoritative through its verified `index.json`, not merely the presence
of archives in `artifacts/`.

The collection command performs its existing independent ordinary Sed proof.
For a separate ordinary Build invocation, use the exact general source catalog
and operations documents whose absolute paths it reports as created. Copy them
to independent storage if the Bootstrap workspace will be unavailable.

```sh
# Set SOURCES and OPERATIONS to the actual exact selection document paths.
"$BUILD" --package sed --root "$BASE/ordinary-sed" \
    --repo "$BASE/packages" --publish "$BASE/ordinary-packages" \
    --source-catalog "$SOURCES" --operations "$OPERATIONS" || exit 1
"$MANAGE" verify-repo --repo "$BASE/ordinary-packages" || exit 1
```

For explicit selections, supply both files together. With no explicit files,
ordinary Build uses its maintained general selection; it does not discover a
new Bootstrap catalog. Input and output repositories must be separate. When
the output already contains exactly the requested verified selection, ordinary
Build reports reuse before host qualification and installation. It requires the
existing empty workspace but does not populate it or create a new recipe log.

## Standalone Manage

Manage accepts the Build exchange containing `selection.json` and the staged
`payload/`. Create requires an exchange without an existing candidate of the
selected identity. Publish consumes the already created archive from that
same exchange; no implicit source lookup is performed. Set the variables below
to the actual selected package, exchange, created artifact and separate
existing repository directory. The install destination must not exist.

```sh
"$MANAGE" create --package "$PACKAGE" --build "$EXCHANGE" || exit 1
# Set ARTIFACT to the actual created archive path reported by Manage.
"$MANAGE" verify --artifact "$ARTIFACT" || exit 1
"$MANAGE" publish --package "$PACKAGE" --build "$EXCHANGE" --repo "$REPO" || exit 1
"$MANAGE" verify-repo --repo "$REPO" || exit 1
"$MANAGE" install --package "$PACKAGE" --repo "$REPO" --root "$INSTALL_ROOT" || exit 1
"$MANAGE" verify-installed --package "$PACKAGE" --repo "$REPO" --root "$INSTALL_ROOT"
```

Manage install resolves the verified dependency closure, installs privately,
and promotes the root with its `.distro/installed.json` state. Verification
of a repository or installed selection does not itself establish Bootstrap
collection completion or repository Acceptance.

## Terminal behavior and live recipe logs

A valid execution immediately identifies the component and operation, followed
by supplied input and destination context. Numbered functional headings divide
the transcript by actual purpose (qualification, source selection,
construction, verification, publication, installation). Conditional workflows
may use ordinal-only headings; the order follows executed operations.
Major, top-level subordinate and summary rules begin in column one and
are preceded by one blank line. Compact checks announce their criteria and
report actual observations with their results; nested headings are indented
without another rule. Indentation follows the displayed functional scope
(section, package operation, nested component), not the internal activity
stack. Observations and completion records use the same scope. A short check
does not emit an extra immediate RUN record or a zero-duration completion.
Long activities continue to show the active label and elapsed time.
Subordinate Build/Manage activities share the enclosing timer. A nested
Manage subprocess emits distinct activity announcements and durable
results; its parent owns the live timer. Each top-level invocation ends
with one summary, elapsed time and explicit outcome. The summary includes
material retained outputs and log directories rather than replaying every
individual successful record. Authorized reduced-assurance exceptions identify
the affected source/version and appear again in the summary. Detailed successful
artifact and log locations are emitted at their operation boundaries; consult
the authoritative metadata and repository indexes for complete inventories.
Repeated frozen provenance and nested repository verification still execute
all actual checks; the transcript groups repeated results. A standalone
`manage verify-repo` retains individual record results. The read-only
`cross-toolchain --check-host` explicitly excludes acquisition, upstream archive
verification and construction; NOT RUN denotes later requested work that did
not execute. There is no new verbosity flag or mandatory transcript file.

The primary terminal shows the active operation and monotonic elapsed time in
HH:MM:SS. Interactive refresh normally occurs every half second on the same
active line; redirected output uses append-only heartbeat records approximately
every four seconds.
A new activity is announced immediately; returning to a parent does not
append an extra timer record before the next redirected heartbeat.
Neither means a compiler is necessarily making progress. Help and argument
errors retain normal CLI behavior.

For each actual recipe, Distro announces its package/version, resolved
operation identity and absolute log path before launch. The dedicated file is
under the invocation workspace's `logs/`, named
`<ordinal:03d>-<operation-id>.log`; repeated compiler passes have distinct
names. The directory/file permissions are 0700/0600 where POSIX applies.
Logs are not package payloads or handoff contents. In another terminal copy the
displayed watch command, for example:

```sh
tail -f -- "$BASE/toolchain/logs/002-gcc-pass1.log"
```

Use the actual path printed during your invocation, especially for independent
proof workspaces. Both stdout and stderr from the recipe are captured as bytes
in received order. A recipe may buffer its own output; the timer does not
depend on log bytes. Redirecting the main transcript does not suppress live
recipe logging:

```sh
"$BUILD" cross-toolchain --check-host > "$BASE/host-check.txt" 2>&1
```

Check the command's exit status. Created, candidate, verified, published,
installed and reused identify different boundaries; a temporary candidate path
may disappear after cleanup. A partial repository or prior successful package
is not an overall PASS. Recipe/open/write/flush/close failures are required-log
failures where applicable, not terminal failures: Distro stops active recipe
execution on capture failure, retains available bytes and prevents affected
new output promotion. Failed or interrupted actual recipes retain their
available logs. A source preparation failure may create no recipe log.

If terminal output fails during domain work, required log capture and existing
verification/transaction cleanup still proceed. The operator result is
unsuccessful even if the actual operation completes; consult the available
diagnostic stream and retained paths. If promotion already happened but
durability or cleanup failed, verify repository or installed state before any
retry. Do not remove locks or overwrite existing artifacts automatically.
