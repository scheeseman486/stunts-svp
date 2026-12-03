# Stunts SVP cartridge feasibility

This hardware prototype investigates the complete 1.1-1 cartridge on the MiSTer MegaDrive core and on a prospective physical Mega Drive cartridge. The production game image is the input, including its full 128 KiB of SVP working DRAM, 32 KiB of persistent storage, and the original game logic. The MiSTer design is an RTL prototype. FPGA fit, timing closure, end-to-end gameplay and operation on Sega silicon are open.

## MiSTer design

Apply `mister/MegaDrive.patch` to MiSTer-devel/MegaDrive_MiSTer commit `1b3f21f4dc958a3e133c40e1828ba531b87a56f9`. That revision includes the upstream status-read collision fix. The target is the Nuked-MD MegaDrive core. The legacy Genesis core uses a different cartridge implementation.

| Cartridge function | Implementation |
| --- | --- |
| Detect Stunts | The download logic checks the product ID and the SVP signature/configuration at byte offsets 0x1C8 and 0x1CA. This works with the existing region variants. |
| Render through PM2/PM3 | The Stunts profile routes bit 5 of ST to the PM2/PM3 enable as well as the existing PM0/PM1 enable. Zero restores the ordinary mailbox. Other cartridges keep the upstream routing. This models the behavior used by the released game. |
| Save tracks, replays and scores | A separate dual-port RAM supplies 32 KiB on the low byte lane at 0x200001–0x20FFFF. The SD backup interface packs two bytes per word, pads its upper half with 0xFF and ignores writes there. The SVP retains the entire original DRAM. Downloads initialize the independent save memory, and the normal MiSTer backup loader restores its contents. |
| Avoid lost replies | The pinned base gives an SSP write priority over a simultaneous host status read. The upstream directed regression sweeps 24 phase offsets. |

The independent RAM adds 262,144 data bits before FPGA block packing. Quartus placement and timing reports are needed to establish whether it fits in the available fabric at the target frequencies. A complete run must also verify cold reload through MiSTer's SD stack, cartridge DMA, menus, a race and the original saves across power cycles in both video standards.

## Physical Sega cartridge

The ROM ends at 0x1FFFFF. The first save byte is at 0x200001 and the first shared DRAM word at 0x300000. A separate 32K×8 memory can use console A1–A15 as its byte index and D0–D7 as its data bus. A board would qualify the 0x20xxxx page with the cartridge cycle and lower-byte read/write controls. Preserve the existing SVP ROM/DRAM interfaces. Persistent storage also needs power-loss write protection and either nonvolatile memory or battery retention. The actual donor board exposes the necessary address, data and control signals. [Board trace and pinout](https://github.com/jdesiloniz/svpdev/wiki/Virtua-Racing-catridge-pinouts-and-layout)

The open electrical question is bus ownership: does the donor SVP drive the data bus, acknowledge the cycle, or mirror ROM during a read at 0x200001? Merely observing a value in software cannot establish that its output drivers are off. Establish chip selects, output enables, data-bus turnaround and acknowledge timing before enabling the extra memory. If the SVP drives that page, the board needs isolation or a bus multiplexer. A bare SRAM wired in parallel is an unverified design. The retail ROM is on the SVP side of the interface, so a programmable donor also needs a replacement ROM path that works for both processors.

The release has bytes `53 56 10 01 00 00 04 00` at 0x1C8. They satisfy the published internal boot ROM checks and point to SSP word 0x0400. Its product ID is a MiSTer loader issue. Original hardware research reports PM2 external-memory access with UP0 active, and leaves the PM3 section unfinished. The Stunts-specific FPGA behavior is a testable compatibility choice. A hardware capture of both ports and the mailbox would settle the silicon behavior. [Internal boot ROM analysis](https://github.com/jdesiloniz/svpdev/wiki/Internal-ROM) · [External-register experiments](https://github.com/jdesiloniz/svpdev/wiki/External-registers-behaviour)

## Reproduce the probes

Run from a configured development checkout with the usual m68k toolchain and SSP assembler. The probes use original test code and a project smoke-test header. They never touch cartridge save RAM. The Virtua Racing ID in these two diagnostics selects an SVP on stock MiSTer independently of Stunts detection.

```sh
python3 tools/build_resources.py -- python3 tools/build_smoke.py
python3 tools/build_resources.py -- python3 hardware/svp-probe/build.py \
  --smoke-rom build/smoke/stunts-svp-smoke.bin \
  --assembler .cache/tooling/ssp16asm/release/ssp16asm
```

Each output in `build/svp-port-probe/` starts red. Green means both port writes reached the correct DRAM words and no premature mailbox reply occurred. Yellow means PM4 confirmed execution but a tested port or the mailbox failed. Persistent red means the host never saw the PM4 completion marker. Cold-load each diagnostic separately. The words starting at 68000 address 0xFF0010 are PM2 output, PM3 output, the PM4 completion marker and the raw mailbox status.

For the core simulation, use GHDL and Icarus Verilog in addition to Git. Keep a separate checkout for the upstream source.

```sh
git clone https://github.com/MiSTer-devel/MegaDrive_MiSTer.git .cache/MegaDrive
git -C .cache/MegaDrive checkout --detach 1b3f21f4dc958a3e133c40e1828ba531b87a56f9
git -C .cache/MegaDrive apply "$PWD/hardware/mister/MegaDrive.patch"
python3 tools/build_resources.py -- sh hardware/mister/check.sh \
  .cache/MegaDrive build/svp-port-probe/ports.bin
```

| Tested model | ST=0x0020 | ST=0x0060 |
| --- | --- | --- |
| Genesis Plus GX and ares, NTSC | Both writes arrived, no false reply | Both writes arrived, no false reply |
| MiSTer SVP RTL, original port routing | Both words stayed zero, false reply | Both writes arrived, no false reply |
| MiSTer SVP RTL, Stunts port routing | Both writes arrived, no false reply | Both writes arrived, no false reply |

The VHDL test runs the assembled SSP program. The separate SystemVerilog test drives the cartridge loader, CPU strobes and backup-file interface with a behavioral memory model. It writes all 32,768 bytes from the CPU side, verifies the packed backup data, restores a different pattern and verifies every byte on the CPU side. It also checks that a Virtua Racing header still selects the ordinary SVP profile. It does not model SD media, analog bus timing or the complete console.
