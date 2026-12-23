#!/usr/bin/env bash
set -euo pipefail
: "${DISTRO_SOURCE_DIR:?}" "${DISTRO_BUILD_DIR:?}" "${DISTRO_ROOT_DIR:?}" "${DISTRO_TARGET:?}" "${DISTRO_JOBS:?}"
# Gawk 5.4.1 without MPFR/GMP produces incorrect GCC option definitions.
# Apply Arnold D. Robbins' upstream awk.h fix to the verified extracted source.
# Upstream: https://cgit.git.savannah.gnu.org/cgit/gawk.git/commit/?id=bf85f8a3175af703597082d4c7e0abc2066a44d3
# Reviewed mirror: Buildroot 8a01c8eba9935dfc8f487bed50b5b695aca6077f.
# Mirror patch SHA-256: 9648c6fc4a41a3c7417c7f874c8c1f073c6f3c0a2aa92559a7736eb699ba9e8f
# Bash-only exact hunk replacement avoids requiring patch or a new build dependency.
: "${DISTRO_PACKAGE_VERSION:?missing selected Gawk release}"
if [[ "$DISTRO_PACKAGE_VERSION" == 5.4.1 ]]; then
    header_path="$DISTRO_SOURCE_DIR/awk.h"
    [[ -f "$header_path" && ! -L "$header_path" ]]
    IFS= read -r -d '' header < "$header_path" || :
    replace_gawk_hunk() {
        local old="$1" new="$2" suffix
        if [[ "$header" != *"$old"* ]]; then
            echo "Gawk 5.4.1 patch: expected source hunk missing" >&2
            return 1
        fi
        suffix=${header#*"$old"}
        if [[ "$suffix" == *"$old"* ]]; then
            echo "Gawk 5.4.1 patch: ambiguous source hunk" >&2
            return 1
        fi
        header="${header%%"$old"*}$new$suffix"
    }
    IFS= read -r -d '' old <<'GAWK_OLD_1' || :
		} nodep;

		struct {
#ifdef HAVE_MPFR
			union {
				AWKNUM fltnum;
				mpfr_t mpnum;
				mpz_t mpi;
			} nm;
			int rndmode;
#else
			AWKNUM fltnum;
			int for_alignment_only;	// especially on 32-bit
#endif
			char *sp;
			size_t slen;
			int idx;
GAWK_OLD_1
    IFS= read -r -d '' new <<'GAWK_NEW_1' || :
		} nodep;

		struct {
			union {
				AWKNUM fltnum;
#ifdef HAVE_MPFR
				mpfr_t mpnum;
				mpz_t mpi;
#else
				// 7/2026:
				// This is a workaround for systems that build
				// gawk without MPFR and GMP.  The NODE struct
				// desperately needs to be refactored.
#if SIZEOF_VOID_P == 4
				char alignment[28];
#else	// SIZEOF_VOID_P != 4
				char alignment[48];
#endif	// SIZEOF_VOID_P != 4
#endif	// HAVE_MPFR
			} nm;
			int rndmode;	// only used for MPFR.
			char *sp;
			size_t slen;
			int idx;
GAWK_NEW_1
    replace_gawk_hunk "$old" "$new"
    IFS= read -r -d '' old <<'GAWK_OLD_2' || :
#ifdef HAVE_MPFR
#define mpg_numbr	sub.val.nm.mpnum
#define mpg_i		sub.val.nm.mpi
#define numbr		sub.val.nm.fltnum
#else
#define numbr		sub.val.fltnum
#endif
#define typed_re	sub.val.typre

/*
GAWK_OLD_2
    IFS= read -r -d '' new <<'GAWK_NEW_2' || :
#ifdef HAVE_MPFR
#define mpg_numbr	sub.val.nm.mpnum
#define mpg_i		sub.val.nm.mpi
#endif
#define numbr		sub.val.nm.fltnum
#define typed_re	sub.val.typre

/*
GAWK_NEW_2
    replace_gawk_hunk "$old" "$new"
    # Commit the transformation only after both preimage checks succeeded.
    printf '%s' "$header" > "$header_path"
    unset -f replace_gawk_hunk
    unset header header_path old new
fi
export CC="/toolchain/tools/bin/${DISTRO_TARGET}-gcc --sysroot=/toolchain -fno-link-libatomic"
export CXX="/toolchain/tools/bin/${DISTRO_TARGET}-g++ --sysroot=/toolchain -fno-link-libatomic"
export AR="/toolchain/tools/bin/${DISTRO_TARGET}-ar"
export RANLIB="/toolchain/tools/bin/${DISTRO_TARGET}-ranlib"
export CFLAGS=-O2
export LDFLAGS='-B/toolchain/usr/lib64/ -L/toolchain/usr/lib64 -L/toolchain/lib64'
"$DISTRO_SOURCE_DIR/configure" --host="$DISTRO_TARGET" --build=x86_64-pc-linux-gnu --prefix=/usr --disable-nls --without-mpfr
make -j"$DISTRO_JOBS"
make install DESTDIR="$DISTRO_ROOT_DIR"
