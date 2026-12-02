# Third-party licenses and source code

Original source code written for Stunts SVP is licensed under [BSD 3-Clause](LICENSE).
Third-party code and material retain their own terms, including when copied,
adapted, or linked into the project. Users build the ROM locally from their own
DOS installation or floppy images. The project will not publish a prebuilt ROM.
The GitHub source staging tree includes artwork deltas and project additions.
Packaging fetches the pinned upstream tools. The executable derives data from
users’ DOS files when they build the ROM. Rights to DOS-derived material are separate from the
license on Stunts SVP code.

This inventory covers the standalone Linux x86-64 ROM builder with SHA-256
`09faa24e9bce29bb48275c870bc7483e31dcafd9c24f28f8d1fcd2808039dc85`
and identifies the external code used to build its ROM. The
[dependency manifest](tools/dependencies.json) records the packaging pins.
The [README](README.md) describes the build and media inputs.

## ReStunts and recovered game code

Get the upstream source from [CommonLoon102/restunts-bb11](https://github.com/CommonLoon102/restunts-bb11)
and the older reference from [4d-stunts/restunts](https://github.com/4d-stunts/restunts).
Use the pinned revisions below to reproduce the build.

| Component | Source and use | License status |
| --- | --- | --- |
| CommonLoon102/restunts-bb11 (Chocolate Stunts) | [Pinned revision `a6df00b9fc0c9b24ea5330ab301a183099c018ce`](https://github.com/CommonLoon102/restunts-bb11/commit/a6df00b9fc0c9b24ea5330ab301a183099c018ce). The builder includes the C tree and CMake file. The ROM compiles selected simulation code through the [Stunts SVP alignment and runtime overlay](tools/build_aligned_simulation.py). The same revision supplies the [headless replay dumper](https://github.com/CommonLoon102/restunts-bb11/blob/a6df00b9fc0c9b24ea5330ab301a183099c018ce/src/restunts/repldump/repldump.c) and the objects used by the builder's intro trace utility. | License review at this revision found component-specific notices. The upstream [third-party notices](https://raw.githubusercontent.com/CommonLoon102/restunts-bb11/a6df00b9fc0c9b24ea5330ab301a183099c018ce/THIRD-PARTY-NOTICES.txt) document specific components. Permission to redistribute the recovered Stunts code and its adaptations remains unresolved. |
| 4d-stunts/restunts | [Pinned revision `5c38f258f482e7d28f1ccce73da8992dccbbee89`](https://github.com/4d-stunts/restunts/commit/5c38f258f482e7d28f1ccce73da8992dccbbee89). The builder includes [`seg003.asm`](https://github.com/4d-stunts/restunts/blob/5c38f258f482e7d28f1ccce73da8992dccbbee89/src/restunts/asm/seg003.asm) as a reference for the [perimeter-fence converter](tools/perimeter_fence.py). | Redistribution terms for this file remain unverified. |
| Nuked OPL2 Lite | Nuke.YKT, [revision `f3209b087da9117a5cd0e6db2fb8bea4df4e181a`](https://github.com/nukeykt/Nuked-OPL2-Lite/tree/f3209b087da9117a5cd0e6db2fb8bea4df4e181a). The builder includes the ReStunts copy as a shared library for [converting the supplied DOS music](tools/prepare_music.py) during ROM creation. | GNU LGPL v2.1 or later, as documented in the [ReStunts component notice](https://raw.githubusercontent.com/CommonLoon102/restunts-bb11/a6df00b9fc0c9b24ea5330ab301a183099c018ce/THIRD-PARTY-NOTICES.txt). |

## Bundled build tools

| Component | Version or revision and source | License |
| --- | --- | --- |
| stunpack | Daniel Stien's DOS resource unpacker. [Source at `ee616c4b3bfa122d44f56782121b6dabe9504ecb`](https://github.com/dstien/stunpack/tree/ee616c4b3bfa122d44f56782121b6dabe9504ecb). | GPL-2.0-or-later according to its [source headers](https://github.com/dstien/stunpack/blob/ee616c4b3bfa122d44f56782121b6dabe9504ecb/src/lib/dsi.c). [GPL v2 text supplied upstream](https://github.com/dstien/stunpack/blob/ee616c4b3bfa122d44f56782121b6dabe9504ecb/COPYING). |
| SSP16 assembler (`ssp16asm`) | Javier de Silóniz Sandino's assembler, version 0.2.1. [Source at `043ea7211d2dc416eaf6d826b448f06802f8158a`](https://github.com/jdesiloniz/svpdev/tree/043ea7211d2dc416eaf6d826b448f06802f8158a/tools/ssp16asm). The project uses the [pinned Cargo lockfile](tools/ssp16asm.Cargo.lock). | [MIT](https://github.com/jdesiloniz/svpdev/blob/043ea7211d2dc416eaf6d826b448f06802f8158a/LICENSE). Rust dependencies have their own terms below. |
| Motorola 68000 GCC and GNU Binutils | GCC 7.1.0 and GNU Binutils 2.28 from the [NewOS binary SDK](https://newos.org/toolchains/m68k-elf-7.1.0-Linux-x86_64.tar.xz). The SDK checksum is in the [dependency pins](tools/dependencies.json). [GCC 7.1.0 source](https://ftp.gnu.org/gnu/gcc/gcc-7.1.0/) and [Binutils 2.28 source](https://ftp.gnu.org/gnu/binutils/binutils-2.28.tar.xz). | GNU GPL v3 or later for GCC and Binutils programs. The [GCC Runtime Library Exception v3.1](https://www.gnu.org/licenses/gcc-exception-3.1.html) applies to eligible GCC runtime files, including applicable target `libgcc` files. SDK manuals and other files carry their own terms. |
| SDCC, ASxxxx tools, and device libraries | SDCC 4.2.0 build 13081. The bundle includes Debian's `sdcc` and `sdcc-libraries` packages at `4.2.0+dfsg-1`. [Debian source and build files](https://sources.debian.org/src/sdcc/4.2.0%2Bdfsg-1/). Binary hashes and download URLs are recorded in [`setup_sdcc.py`](tools/setup_sdcc.py). | GPL-2.0-or-later for most of the compiler and GPL-3.0-or-later for the ASxxxx assemblers. The device libraries use a mixture of GPL, GPL with a linking exception, LGPL, and file-specific licenses. [Debian package copyright and exceptions](https://sources.debian.org/src/sdcc/4.2.0%2Bdfsg-1/debian/copyright/). |

The Linux `ssp16asm` build uses Rust 1.99.1 at [`58cf8f9c35b355199727627d07ae34a4e2846d67`](https://github.com/rust-lang/rust/tree/58cf8f9c35b355199727627d07ae34a4e2846d67).
Rust's standard library uses the [MIT or Apache-2.0 terms and accompanying third-party notices](https://github.com/rust-lang/rust/blob/58cf8f9c35b355199727627d07ae34a4e2846d67/COPYRIGHT).
The Linux build records the following crates. The source links are the exact crates.io archives referenced by Cargo.

| License | Crate sources |
| --- | --- |
| MIT | [ansi_term 0.12.1](https://static.crates.io/crates/ansi_term/ansi_term-0.12.1.crate), [atty 0.2.14](https://static.crates.io/crates/atty/atty-0.2.14.crate), [clap 2.34.0](https://static.crates.io/crates/clap/clap-2.34.0.crate), [strsim 0.8.0](https://static.crates.io/crates/strsim/strsim-0.8.0.crate), [textwrap 0.11.0](https://static.crates.io/crates/textwrap/textwrap-0.11.0.crate) |
| MIT or Apache-2.0 | [bitflags 1.3.2](https://static.crates.io/crates/bitflags/bitflags-1.3.2.crate), [libc 0.2.191](https://static.crates.io/crates/libc/libc-0.2.191.crate), [unicode-width 0.1.14](https://static.crates.io/crates/unicode-width/unicode-width-0.1.14.crate), [vec_map 0.8.2](https://static.crates.io/crates/vec_map/vec_map-0.8.2.crate), [yaml-rust 0.3.5](https://static.crates.io/crates/yaml-rust/yaml-rust-0.3.5.crate) |

## Bundled Linux runtimes and libraries

The [packager](tools/package_rom_builder.py) copies the following runtimes and
shared libraries from its packaging host. The versions below identify the
packages associated with the audited bytes, including distribution release
suffixes. Upstream links identify the projects that supply the source. For
distribution patches and build recipes, consult the [CachyOS packaging
repository](https://github.com/CachyOS/CachyOS-PKGBUILDS) and the [Arch Linux
package sources](https://gitlab.archlinux.org/archlinux/packaging/packages).
Exact historical packaging revisions for all host packages remain to be recorded.
Package-wide license labels can cover documentation or optional files as well
as the bundled libraries. The original per-file notices determine the applicable
terms.

| Package | Host package version | License or notice | Upstream source or project |
| --- | --- | --- | --- |
| `abseil-cpp` | `20260817.0-2.1` | Apache-2.0 | [Upstream](https://abseil.io) |
| `ada` | `4.1.1-1.1` | Apache-2.0 | [Upstream](https://github.com/ada-url/ada) |
| `aom` | `3.15.3-1.1` | BSD-3-Clause | [Upstream](https://aomedia.org/) |
| `blas` | `3.12.1-2.1` | BSD-3-Clause (Reference LAPACK notice) | [Upstream](https://github.com/Reference-LAPACK/lapack/tree/v3.12.1) |
| `brotli` | `1.2.1-1.1` | MIT | [Upstream](https://github.com/google/brotli) |
| `bzip2` | `1.0.8-6.1` | bzip2 license (BSD-style) | [Upstream](https://sourceware.org/bzip2/) |
| `c-ares` | `1.34.9-1.1` | MIT | [Upstream](https://c-ares.org/) |
| `cblas` | `3.12.1-2.1` | BSD-3-Clause (Reference LAPACK notice) | [Upstream](https://github.com/Reference-LAPACK/lapack/tree/v3.12.1) |
| `dav1d` | `1.5.5-1.1` | BSD-2-Clause | [Upstream](https://code.videolan.org/videolan/dav1d) |
| `expat` | `2.10.0-1.1` | MIT | [Upstream](https://libexpat.github.io/) |
| `fontconfig` | `2:2.18.4-1.1` | HPND AND Unicode-DFS-2016 | [Upstream](https://www.freedesktop.org/wiki/Software/fontconfig/) |
| `freetype2` | `2.15.0-1.1` | FTL OR GPL-2.0-or-later | [Upstream](https://www.freetype.org/) |
| `fribidi` | `1.0.18-1.1` | LGPL-2.1-or-later | [Upstream](https://github.com/fribidi/fribidi) |
| `gdbm` | `1.26-2.1` | GPL-3.0-or-later | [Upstream](https://www.gnu.org/software/gdbm/gdbm.html) |
| `glib2` | `2.90.2-1.1` | LGPL-2.1-or-later | [Upstream](https://gitlab.gnome.org/GNOME/glib) |
| `glibc` | `2.44+r78+gfcfb867c58ab-1` | Library and loader mainly LGPL-2.1-or-later, with file-specific exceptions. Also linked statically into the native launcher. | [Upstream](https://sourceware.org/git/?p=glibc.git;a=commit;h=fcfb867c58ab) |
| `graphite` | `1:1.3.15-1` | LGPL-2.1-or-later OR MPL-2.0 OR GPL-2.0-or-later | [Upstream](https://graphite.sil.org/) |
| `harfbuzz` | `15.2.0-1.1` | MIT | [Upstream](https://harfbuzz.github.io/) |
| `icu` | `78.3-1.1` | LicenseRef-Unicode-3.0, BSD-2-Clause, BSD-3-Clause, NAIST-2003 | [Upstream](https://icu.unicode.org) |
| `jbigkit` | `2.2-1.1` | GPL-2.0-or-later | [Upstream](https://www.cl.cam.ac.uk/~mgk25/jbigkit/) |
| `lapack` | `3.12.1-2.1` | BSD-3-Clause (Reference LAPACK notice) | [Upstream](https://github.com/Reference-LAPACK/lapack/tree/v3.12.1) |
| `lcms2` | `2.20-1.1` | MIT | [Upstream](http://www.littlecms.com/) |
| `libavif` | `1.4.2-1.1` | BSD-2-Clause and third-party notices | [Upstream](https://github.com/AOMediaCodec/libavif/tree/v1.4.2) |
| `libdeflate` | `1.26-1.1` | MIT | [Upstream](https://github.com/ebiggers/libdeflate) |
| `libffi` | `3.8.1-1.1` | MIT | [Upstream](https://sourceware.org/libffi/) |
| `libgcc` | `16.2.1+r501+g4c5507b1d4e9-1` | GPL-3.0-or-later with GCC Runtime Library Exception v3.1 | [Upstream](https://gcc.gnu.org/git/?p=gcc.git;a=commit;h=4c5507b1d4e9) |
| `libgfortran` | `16.2.1+r501+g4c5507b1d4e9-1` | GPL-3.0-or-later with GCC Runtime Library Exception v3.1 | [Upstream](https://gcc.gnu.org/git/?p=gcc.git;a=commit;h=4c5507b1d4e9) |
| `libgomp` | `16.2.1+r501+g4c5507b1d4e9-1` | GPL-3.0-or-later with GCC Runtime Library Exception v3.1 | [Upstream](https://gcc.gnu.org/git/?p=gcc.git;a=commit;h=4c5507b1d4e9) |
| `libimagequant` | `4.4.1-2` | GPL-3.0-or-later, ISC, BSD-2-Clause | [Upstream](https://pngquant.org/lib/) |
| `libjpeg-turbo` | `3.2.1-1` | BSD-3-Clause, IJG | [Upstream](https://libjpeg-turbo.org/) |
| `libnghttp2` | `1.71.0-1.1` | MIT | [Upstream](https://nghttp2.org/) |
| `libpng` | `1.6.59-1.1` | libpng-2.0 | [Upstream](http://www.libpng.org/pub/png/libpng.html) |
| `libraqm` | `0.11.0-1.1` | MIT | [Upstream](https://github.com/HOST-Oman/libraqm/) |
| `libstdc++` | `16.2.1+r501+g4c5507b1d4e9-1` | GPL-3.0-or-later with GCC Runtime Library Exception v3.1 | [Upstream](https://gcc.gnu.org/git/?p=gcc.git;a=commit;h=4c5507b1d4e9) |
| `libtiff` | `4.7.2-2.1` | libtiff | [Upstream](http://www.simplesystems.org/libtiff/) |
| `libuv` | `1.53.0-1.1` | MIT, BSD-2-Clause, ISC, CC-BY-4.0 | [Upstream](https://github.com/libuv/libuv) |
| `libwebp` | `1.6.0-2.1` | BSD-3-Clause | [Upstream](https://developers.google.com/speed/webp/) |
| `libx11` | `1.8.14-1.1` | MIT AND X11 | [Upstream](https://gitlab.freedesktop.org/xorg/lib/libx11) |
| `libxau` | `1.0.12-1.1` | MIT-open-group | [Upstream](https://xorg.freedesktop.org/) |
| `libxcb` | `1.17.0-1.2` | X11 | [Upstream](https://gitlab.freedesktop.org/xorg/lib/libxcb) |
| `libxdmcp` | `1.1.5-2.1` | MIT-open-group | [Upstream](https://gitlab.freedesktop.org/xorg/lib/libxdmcp) |
| `libxext` | `1.3.7-1.1` | X11 and file-specific notices | [Upstream](https://gitlab.freedesktop.org/xorg/lib/libxext) |
| `libxft` | `2.3.9-1.2` | HPND-sell-variant | [Upstream](https://xorg.freedesktop.org/) |
| `libxrender` | `0.9.13-1.1` | HPND-sell-variant | [Upstream](https://xorg.freedesktop.org/) |
| `libxss` | `1.2.5-1.1` | X11 | [Upstream](https://gitlab.freedesktop.org/xorg/lib/libxscrnsaver) |
| `libyuv` | `r2921+644251f25-1.1` | BSD-3-Clause and patent grant | [Upstream](https://chromium.googlesource.com/libyuv/libyuv/+/644251f25) |
| `mpdecimal` | `4.0.1-3.1` | BSD-2-Clause | [Upstream](https://www.bytereef.org/mpdecimal/index.html) |
| `ncurses` | `6.6-2.1` | MIT-open-group | [Upstream](https://invisible-island.net/ncurses/ncurses.html) |
| `nodejs` | `26.13.1-3` | MIT and bundled third-party notices | [Upstream](https://github.com/nodejs/node/tree/v26.13.1) |
| `openjpeg2` | `2.5.4-1.1` | BSD-2-Clause, MIT | [Upstream](https://github.com/uclouvain/openjpeg) |
| `openssl` | `4.1.0-1` | Apache-2.0 | [Upstream](https://www.openssl.org) |
| `openssl-3` | `3.5.9-2.1` | Apache-2.0 | [Upstream](https://www.openssl.org) |
| `pcre2` | `10.49-1.1` | BSD-2-Clause, BSD-3-Clause WITH PCRE2-exception | [Upstream](https://github.com/PCRE2Project/pcre2) |
| `python` | `3.14.10-3` | PSF-2.0 and bundled third-party notices | [Upstream](https://github.com/python/cpython/tree/v3.14.10) |
| `python-numpy` | `2.5.5-1.1` | BSD-3-Clause and bundled third-party notices | [Upstream](https://github.com/numpy/numpy/tree/v2.5.5) |
| `python-pillow` | `13.0.0-1` | MIT-CMU and bundled third-party notices | [Upstream](https://github.com/python-pillow/Pillow/tree/13.0.0) |
| `rav1e` | `0.8.1-3.1` | BSD-2-Clause | [Upstream](https://github.com/xiph/rav1e/) |
| `readline` | `8.3.6-1.1` | GPL-3.0-or-later | [Upstream](https://tiswww.case.edu/php/chet/readline/rltop.html) |
| `sdl3` | `3.4.20-2.1` | Zlib | [Upstream](https://www.libsdl.org) |
| `simdjson` | `2:5.2.0-1.1` | Apache-2.0 | [Upstream](https://github.com/simdjson/simdjson) |
| `sqlite` | `3.54.1-1` | Public-domain dedication and distribution notice | [Upstream](https://www.sqlite.org/src/tarball/sqlite.tar.gz?r=version-3.54.1) |
| `svt-av1` | `4.3.0-1` | BSD-style license and AOM patent license | [Upstream](https://gitlab.com/AOMediaCodec/SVT-AV1) |
| `tcl` | `8.6.16-1.1` | Tcl license | [Upstream](https://core.tcl-lang.org/tcl/) |
| `tk` | `8.6.16-1.1` | Tcl/Tk license | [Upstream](https://core.tcl-lang.org/tk/) |
| `util-linux-libs` | `2.42.4-1.1` | BSD-2-Clause, BSD-3-Clause, BSD-4-Clause-UC, GPL-2.0-only, GPL-2.0-or-later, GPL-3.0-or-later, ISC, LGPL-2.1-or-later, LicenseRef-PublicDomain | [Upstream](https://github.com/util-linux/util-linux) |
| `xz` | `5.8.4-2` | Mixed terms including 0BSD, GPL, and LGPL. See COPYING. | [Upstream](https://github.com/tukaani-project/xz/tree/v5.8.4) |
| `zlib-ng-compat` | `2.3.3-2` | Zlib | [Upstream](https://github.com/zlib-ng/zlib-ng) |
| `zstd` | `1.6.0-1` | BSD-3-Clause, GPL-2.0-only | [Upstream](https://facebook.github.io/zstd/) |

## Windows x64 builder

The [Windows dependency manifest](tools/windows_builder_dependencies.json)
pins the downloaded packages by SHA-256. The release packaging scripts build
Windows-hosted GCC 7.1.0 and GNU Binutils 2.28 from the sources listed above.
They use the pinned 68000 target libraries and the project's stable-sort
adapter for deterministic compiler output. The Windows SDCC 4.2.0 binaries
come from the upstream installer. [Windows toolchain recipe](tools/prepare_windows_builder.py) · [SDCC Windows release](https://sourceforge.net/projects/sdcc/files/sdcc-win64/4.2.0/)

| Component | Source | License |
| --- | --- | --- |
| CPython 3.12.10 embeddable distribution | [CPython source](https://github.com/python/cpython/tree/v3.12.10) | PSF-2.0 with bundled notices |
| Tkinter and Tcl/Tk 8.6 for CPython 3.12.10 | [CPython Windows installer source](https://github.com/python/cpython/tree/v3.12.10/Tools/msi/tcltk) · [Tcl/Tk source archives](https://www.tcl-lang.org/software/tcltk/download.html) | PSF-2.0 for Tkinter and the Tcl/Tk license for Tcl and Tk |
| NumPy 2.2.6 Windows wheel | [NumPy source](https://github.com/numpy/numpy/tree/v2.2.6) | BSD 3-Clause with bundled notices |
| Pillow 13.0.0 Windows wheel | [Pillow source and notices](https://github.com/python-pillow/Pillow/tree/13.0.0) | MIT-CMU with bundled notices, including its zlib-ng dependency |
| Node.js 22.15.0 Windows executable | [Node.js source and notices](https://github.com/nodejs/node/tree/v22.15.0) | MIT with bundled notices |
| SDL 3.4.0 MinGW runtime | [SDL source](https://github.com/libsdl-org/SDL/tree/release-3.4.0) | Zlib |
| MinGW runtime libraries | [MinGW-w64 runtime](https://www.mingw-w64.org/), [GNU libiconv](https://www.gnu.org/software/libiconv/), [GCC runtime source](https://gcc.gnu.org/) | Component-specific notices and runtime exceptions |

## Linux AppImage packaging

The AppImage wraps the standalone Linux builder using the
[AppImage Type 2 runtime, release 20251108](https://github.com/AppImage/type2-runtime/tree/20251108),
including its libfuse dependency. The runtime's
[license and component notices](https://github.com/AppImage/type2-runtime/blob/20251108/LICENSE)
cover this layer. [appimagetool 1.9.1](https://github.com/AppImage/appimagetool/tree/1.9.1)
is used on the packaging host.

The Ubuntu 24.04 AppImage build uses the distribution C runtime, Python and
Tcl/Tk, [NumPy 2.2.6](https://github.com/numpy/numpy/tree/v2.2.6),
[Pillow 13.0.0](https://github.com/python-pillow/Pillow/tree/13.0.0) and
[SDL 3.4.0](https://github.com/libsdl-org/SDL/tree/release-3.4.0), and
[zlib-ng 2.3.3](https://github.com/zlib-ng/zlib-ng/tree/2.3.3), under the zlib license.
The bundled upstream [Node.js 22.15.0](https://github.com/nodejs/node/tree/v22.15.0)
binary uses the [Node.js and bundled dependency licenses](https://github.com/nodejs/node/blob/v22.15.0/LICENSE).
The exact build inputs are in `tools/appimage-build.Dockerfile` and
`tools/linux_appimage_dependencies.json`.

## Standalone builder redistribution

This section concerns the builder executable. The audited bundle contains
ReStunts source files and compiled ReStunts-based utilities. Linking to the
upstream repositories provides provenance. Redistribution permission for the
embedded ReStunts material remains unresolved.

If the builder executable is distributed, its release materials still need
the exact distributor source revisions, patches, and build recipes for the
binaries copied from the host, and confirmation of the matching source and
build scripts for the NewOS SDK. Preserve the license and copyright notices for
the bundled versions, including nested notices for Node.js, CPython, NumPy,
and Pillow.

For GPL- and LGPL-covered binaries, provide the applicable notices and the
complete corresponding source through a method permitted by each component's
license. The Linux launcher statically links glibc, so include a way to
relink the launcher with a modified compatible glibc as required by the
applicable terms. The [FSF guide to distributing binaries and relinking LGPL
libraries](https://www.gnu.org/licenses/gpl-faq.html#LGPLStaticVsDynamic)
explains the distinction between statically linked and dynamically linked
libraries.

The project build instructions and source-side adaptations are in the
[README](README.md), [builder packager](tools/package_rom_builder.py), and
[native simulation setup](tools/setup_simulation.py).
