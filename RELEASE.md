# Stunts SVP for Mega Drive and Genesis
## Version 1.1-1

Stunts SVP is an attempt to bring Stunts and it's cars, tracks, opponents and track editor from the DOS version of Stunts to the Mega Drive and Genesis, using the Sega Virtua Processor to accelerate 3D rendering. Hits a mostly steady 20fps!

## Build and play

You'll need your own copy of **Stunts 1.1 for DOS**. The download is a standalone builder that creates the ROM on your computer.

1. On **Windows 10 or 11 (x64)**, double-click `stunts-rom-builder.exe`. On **Linux (x86-64)**, make `stunts-rom-builder-x86_64.AppImage` executable with `chmod +x stunts-rom-builder-x86_64.AppImage`, then open it.
2. Select a supported Stunts installation folder, ZIP archive or set of original 360 KB floppy images. For floppies, put the complete set in one folder and select any one image. The builder checks the folder for the others and identifies game files by their contents.
3. **PAL**, **NTSC-U** or **NTSC-J** only change what the intial splash screen displays. Choose where to save `stunts-svp.bin` and select **Build ROM**.
4. Open the ROM in **ares** or the **Genesis Plus GX** RetroArch core. Use the D-pad to steer, **A** to accelerate, **B** to brake and **C** to change camera. **Start** pauses the game. You can use a mouse in menus, connect it to Port 2.

Menus should be fairly easy to navigate with a controller or mouse. Choose **Track → New/Edit Tracks** to create a track. **C** moves focus between the map, piece picker and buttons. Select the Track Editor button at the top to show extra details.

A to accelerate, B to brake, C to switch camera, Up/Down for manual transmission. Start brings up an in-game pause menu, where replays are accessible any time.

## Compatibility

The port has been tested in ares and Genesis Plus GX in both PAL and NTSC. Physical SVP cartridges and FPGA implementations are unverified. The replay player supports one saved replay of up to ten minutes, with bookmarks for seeking.

For everything else, see the [project README](https://github.com/scheeseman486/stunts-svp#readme).

## Download checksums

| Download | SHA-256 |
| --- | --- |
| `stunts-rom-builder.exe` | `f68d5f0a1855a81e66ff7e7ab426f7aae26b922c1c6cc22e16a2488b15693894` |
| `stunts-rom-builder-x86_64.AppImage` | `7a14215afdc3b9995fa4ac39820e0c8a448a1b67d19e2f344573f6e276acc729` |
