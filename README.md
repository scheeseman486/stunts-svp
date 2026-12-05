# Stunts SVP

Stunts SVP is an unofficial port of the DOS driving game **Stunts** to the
Sega Mega Drive and Genesis. It uses the Sega Virtua Processor (SVP), the
coprocessor in the Mega Drive/Genesis version of Virtua Racing, to render the 3D
track and cars (among other things). It has been tested to run in ares and Genesis
Plus GX (the RetroArch core specifically) however it has not been tested with an FPGA
implementation of the SVP (and is unlikely to work without patches to the core to
support an SVP+Cart RAM configuration), nor an actual SVP chip. It isn't likely
to work in most other emulators, even those that can run Virtua Racing, as they
only emulate a subset of the SVP's functionality.

It uses 32KB of cartridge save RAM, which means if one were to create a cartridge
a new PCB would have to be designed to accomodate this, so verification on real
hardware is probably a little ways off. Because of that, I'm not comfortable saying
that this is truly a fully working port until it happens.

Almost everything is implemented, with some nips and tucks. There's no rolling demo,
the replay format has been trimmed to reduce simulation states and as a result there's
no arbitrary seeking, though you can flip through bookmarks spread around 30-60 seconds
apart, with a maximum of 4 states per replay. A single 10 minute replay can be saved.

The game has the original suite of tracks and cars, opponents and simulation model
running at 20hz with framerate usually hitting somewhere in that ballpark, though
opponents are simulated at 10hz and interpolated. LODs are also a bit more aggressive.
The cockpits were modified to conform to 256px wide (from 320) and a de-duplicated
tilemap, no genAI was used to create or transform graphics, though some tooling was
used to assist in implementing them into the game and to assist in palette conversion.
Probably a thin distinction, but I did spend a lot of time in GIMP.

Bug reports are welcome, though keep in mind the physics behaviour in Stunts
1.1 is pretty wacky and bugged and that has been carried over.

This project is based off chocolate stunts and re-stunts, [third-party.md](third-party.md) contains
attributions. 

## Why

For fun and I was curious if it were possible. I love the game, I love Virtua Racing
and the Mega Drive and I've long wondered what else the SVP could do outside of the
one game that it shipped with.

## Compatibility
 
The ROM builder is compatible with clean Stunts 1.1 360k disk images, as well as loose
files for a common version of the game. If you have a version of Stunts 1.1 that
doesn't work, file a bug report and I'll get into contact with you.

## How to play

1. Download the standalone builder for Windows x64 or Linux x86-64 from this
   project's **Releases** tab. The project distributes the builder. The game
   ROM is built locally from your own copy of **Stunts 1.1 for DOS**.
2. Use the [ROM builder](#rom-builder) to create `stunts-svp.bin`.
3. Open the ROM in a Mega Drive or Genesis emulator with SVP support. The port
   has been tested with Genesis Plus GX and ares in NTSC and PAL.

### Controls

| Mega Drive control | Action |
| --- | --- |
| D-pad Left / Right | Steer |
| A | Accelerate |
| B | Brake |
| C | Cycle the available cameras |
| D-pad Up / Down | Shift up or down with manual transmission |
| Start | Pause |

Choose **Track → New/Edit Tracks** to open the track editor. In the editor,
**C** switches between the map, piece picker, and buttons. **A** places or
selects, **B** erases or cancels, and **Start** finishes editing.

To use a mouse in the menus, track editor, and replay controls, use controller
port 2 with a Mega Mouse. The mouse can't be used for steering, however.

### ROM builder

Run the downloaded builder with your Stunts files and an unused output path.

On 64-bit Windows 10 or 11, double-click `stunts-rom-builder.exe` to open the
GUI. Choose your Stunts files, ROM region, and destination, then select
**Build ROM**. Expand **Console output** to follow the build log. The
executable includes Python and Tkinter.

To build from the Windows command line, run this in PowerShell.

```powershell
.\stunts-rom-builder.exe "C:\Games\Stunts" stunts-svp.bin
```

On Linux x86-64, make the AppImage executable and open it to use the bundled
GUI. Pass your Stunts files and an output path to use the command line.

```sh
chmod +x ./stunts-rom-builder-x86_64.AppImage
./stunts-rom-builder-x86_64.AppImage
./stunts-rom-builder-x86_64.AppImage "/path/to/Stunts disk images" stunts-svp.bin
```

If FUSE is unavailable, use `--appimage-extract-and-run` as the first argument.

Use `--region pal`, `--region ntsc-u`, or `--region ntsc-j` to target a
specific console region. For example, build the Japanese NTSC ROM with:

```sh
./stunts-rom-builder-x86_64.AppImage --region ntsc-j "/path/to/Stunts disk images" stunts-svp-j.bin
```

PAL and NTSC-J use the Mega Drive boot logo. NTSC-U uses the Genesis boot
logo. The default `auto` builds the universal ROM and lets the emulator or
console determine the video standard.

You can supply an installed Stunts folder, a ZIP archive, or a complete set
of original floppy images. You can select any one floppy image if all the
disks are in the same folder. The builder finds the other images there and
identifies game resources by SHA-256. The downloaded builder runs offline and
carries its compiler and runtime dependencies.

Choose the game files, **ROM region**, and destination, then select **Build ROM**.
Expand **Console output** to follow the build log.

#### Build the builder from source

`release-inputs/patches/cockpits/` contains the cockpit artwork deltas.
The build reconstructs the cockpit layouts from your Stunts files and derives
the pose and instrument data needed by the ROM compiler.


Packaging the Linux executable requires a glibc-based x86-64 Linux machine
with Python 3.12 or later, NumPy, Pillow 13.0.0 with zlib-ng, the upstream Node.js 22.15.0 binary, Git,
GNU make, GCC with static libc development files, GNU binutils, GDB with
Python support, CMake, Ninja, Rust and Cargo, patchelf, pkg-config, and SDL3 3.4 or later
with development headers. Packaging fetches pinned build dependencies.
Supply original Stunts files when you run the finished builder.

```sh
python3 tools/build_release_builder.py \
  --output ./stunts-rom-builder-linux-x86_64
```

To package the Linux AppImage, use the Ubuntu 24.04 packaging environment
defined in `tools/appimage-build.Dockerfile`. It installs the required host
tools and supplies the runtime libraries bundled into the AppImage.

```sh
cpu=$(python3 -c 'import os; print(min(os.sched_getaffinity(0)))')
docker build --target appimage -t stunts-svp-appimage:noble \
  -f tools/appimage-build.Dockerfile tools
docker run --rm --cpuset-cpus "$cpu" --user "$(id -u):$(id -g)" \
  --mount "type=bind,source=$PWD,target=/source,readonly" \
  --mount "type=bind,source=$PWD,target=/out" \
  -w /source stunts-svp-appimage:noble \
  python3 tools/build_release_builder.py --platform appimage \
    --output /out/stunts-rom-builder-x86_64.AppImage
```

To cross-package the Windows x64 executable on Linux, install the x86-64
MinGW-w64 C and C++ toolchain, 7-Zip, `msiextract` from msitools, and the Rust
`x86_64-pc-windows-gnu` target as well.

```sh
python3 tools/build_release_builder.py --platform windows \
  --output ./stunts-rom-builder.exe
```

#### Package both builders with GitHub Actions

The [Package ROM builders workflow](.github/workflows/build-builders.yml)
builds the Linux x86-64 AppImage and Windows x64 executable in separate jobs.

Open **Actions → Package ROM builders → Run workflow**. Each job produces
a downloadable executable and its SHA-256 checksum. The jobs use the
public checkout and pinned tool dependencies. Players supply their own original
Stunts files when using either executable to create a ROM.

## Source and licenses

Project-authored code uses the [BSD 3-Clause License](LICENSE). The repository
includes the port source, builder source, and asset deltas. The source build
fetches [restunts-bb11](https://github.com/CommonLoon102/restunts-bb11) and the
[earlier ReStunts reference](https://github.com/4d-stunts/restunts) at pinned
revisions. See [third-party.md](third-party.md) for source revisions and
third-party terms.

## AI notice

Eyup.
