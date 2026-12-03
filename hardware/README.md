# SVP cartridge diagnostics

The two probe ROMs test whether SVP ports PM2 and PM3 can write to shared DRAM without signalling a command completion to the 68000. The probes passed in Genesis Plus GX and ares in NTSC mode with both tested status-register settings, 0x0020 and 0x0060.

## Physical Sega cartridge

The ROM ends at 0x1FFFFF. The first save byte is at 0x200001 and the first shared DRAM word at 0x300000. A separate 32K×8 memory can use console A1–A15 as its byte index and D0–D7 as its data bus. A board would qualify the 0x20xxxx page with the cartridge cycle and lower-byte read/write controls. Preserve the existing SVP ROM/DRAM interfaces. Persistent storage also needs power-loss write protection and either nonvolatile memory or battery retention. The actual donor board exposes the necessary address, data and control signals. [Board trace and pinout](https://github.com/jdesiloniz/svpdev/wiki/Virtua-Racing-catridge-pinouts-and-layout)

The open electrical question is bus ownership: does the donor SVP drive the data bus, acknowledge the cycle, or mirror ROM during a read at 0x200001? Merely observing a value in software cannot establish that its output drivers are off. Establish chip selects, output enables, data-bus turnaround and acknowledge timing before enabling the extra memory. If the SVP drives that page, the board needs isolation or a bus multiplexer. A bare SRAM wired in parallel is an unverified design. The retail ROM is on the SVP side of the interface, so a programmable donor also needs a replacement ROM path that works for both processors.

The release has bytes `53 56 10 01 00 00 04 00` at 0x1C8. They satisfy the published internal boot ROM checks and point to SSP word 0x0400. Its product ID is a MiSTer loader issue. Original hardware research reports PM2 external-memory access with UP0 active, and leaves the PM3 section unfinished. A hardware capture of both ports and the mailbox would settle the silicon behavior. [Internal boot ROM analysis](https://github.com/jdesiloniz/svpdev/wiki/Internal-ROM) · [External-register experiments](https://github.com/jdesiloniz/svpdev/wiki/External-registers-behaviour)

## Reproduce the probes

Run from a configured development checkout with the usual m68k toolchain and SSP assembler. The probes use original test code and a project smoke-test header. They never touch cartridge save RAM. The Virtua Racing ID in these two diagnostics selects an SVP on stock MiSTer independently of Stunts detection.

```sh
python3 tools/build_resources.py -- python3 tools/build_smoke.py
python3 tools/build_resources.py -- python3 hardware/svp-probe/build.py \
  --smoke-rom build/smoke/stunts-svp-smoke.bin \
  --assembler .cache/tooling/ssp16asm/release/ssp16asm
```

Each output in `build/svp-port-probe/` starts red. Green means both port writes reached the correct DRAM words and no premature mailbox reply occurred. Yellow means PM4 confirmed execution but a tested port or the mailbox failed. Persistent red means the host never saw the PM4 completion marker. Cold-load each diagnostic separately. The words starting at 68000 address 0xFF0010 are PM2 output, PM3 output, the PM4 completion marker and the raw mailbox status.

## Production ROM on the stock SVP logic

The game enables both programmable-memory port groups before configuring a port. Its geometry, menu and raster programs use status value 0x0060 for memory operations, or 0x0061 when the rasterizer also needs its pointer wrap mode. Status zero restores the 68000 mailbox. The release and the corrected ROM both identify the game as product 00000002. A cartridge profile must select the SVP and map the game's independent 32 KiB save RAM.

The regression below loads the finished 2 MiB game ROM into a VHDL bus testbench. It releases the SVP from reset, waits for its boot acknowledgement and submits two transforms through the real dispatcher. The released 1.1-1 ROM returned zero for the first coordinate. The corrected ROM returns (8, 12, 128) for the zero input, then (11, 7, 137) for the signed input (3, −5, 9) with the overlay already resident. Both commands receive the expected acknowledgement. The test covers the processor and memory interfaces. Cartridge detection, persistence, the 68000 and VDP timing require separate tests. The November 2026 upstream fix for simultaneous mailbox writes and status reads is present in the tested MiSTer revision. The same polling test against the source associated with the June 2026 bitstream (7365a137) timed out waiting for the boot acknowledgement. It demonstrates the older core’s read-to-clear race under this polling schedule. The testbench supplies the host bus transactions, so this does not predict a hang on every console boot.

With GHDL installed, run from a configured checkout and supply an unmodified copy of the MiSTer MegaDrive sources at revision `1b3f21f4dc958a3e133c40e1828ba531b87a56f9`.

```sh
python3 tools/build_resources.py -- sh hardware/svp-probe/check-game.sh \
  /path/to/MegaDrive_MiSTer build/menu/game/h40/stunts-svp-h40-menus.bin
```
