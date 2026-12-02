#!/usr/bin/env python3
"""Build the H32 stock-track/car menu cartridge; retain the legacy control ROMs."""
from pathlib import Path
import argparse
import json
import os
import subprocess
from check_build_layout import check as check_layout
from prepare_game_inputs import prepare as prepare_inputs

ROOT = Path(__file__).resolve().parents[1]


def main():
    check_layout()
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "build/menu/game")
    parser.add_argument("--no-catalog", action="store_true")
    parser.add_argument("--no-grid-cache", action="store_true")
    parser.add_argument("--no-geometry-overlap", action="store_true")
    parser.add_argument("--matrix-vector-reference", action="store_true")
    parser.add_argument("--collision-corner-reference", action="store_true")
    parser.add_argument("--opponent-full-rate-reference", action="store_true")
    parser.add_argument("--collision-search-reference", action="store_true")
    parser.add_argument("--scene-cpu-reference", action="store_true")
    parser.add_argument("--collision-recovery-reference", action="store_true")
    parser.add_argument("--background-row-reference", action="store_true",
                        help="Qualification control: retain the original fourteen-row background patches")
    parser.add_argument("--initial-pointer-reference", action="store_true",
                        help="Qualification control: original full initialization pointer matrix")
    parser.add_argument("--perimeter-fence-reference", action="store_true", help="Qualification control: preceding scene without perimeter fences")
    args = parser.parse_args()
    os.environ["PERIMETER_FENCE_REFERENCE"] = "1" if args.perimeter_fence_reference else "0"
    prepare_inputs()
    # build_live links onto this renderer ROM. Refresh its DSP overlays even
    # when all simulation/catalog prerequisites already exist; otherwise an
    # ASM or kernel-generator edit can silently leave the old code in play.
    subprocess.run(["python3", "tools/build_scene.py", "--scene", "track"], cwd=ROOT, check=True)
    if not args.no_catalog or not (ROOT / 'generated/menu/catalog/menu_initial.h').exists():
        subprocess.run(["python3", "tools/menu_catalog.py"], cwd=ROOT, check=True)
    else:
        # Reuse converted assets, but regenerate the source wrappers. They
        # embed game.c/genesis.c; stale copies silently skip CPU/upload edits.
        import menu_catalog
        menu_catalog.overlays()
        # Converted catalogs already contain their complete inventory and
        # typed snapshots. Refresh selectors without requiring an oracle drive.
        inventory = json.loads((ROOT / 'generated/menu/catalog/inventory.json').read_text())
        menu_catalog.initialization(inventory['tracks'], inventory['cars'])
    import menu_catalog
    inventory = json.loads((ROOT / "generated/menu/catalog/inventory.json").read_text())
    menu_catalog.scene(inventory["tracks"], inventory["cars"])
    subprocess.run(["python3", "tools/menu_background.py"], cwd=ROOT, check=True)
    subprocess.run(
        [
            "python3",
            "tools/build_live.py",
            "--play",
            "--rate",
            "20",
            "--road-detail",
            "near",
            "--road-stipple",
            *(["--matrix-vector-reference"] if args.matrix_vector_reference else []),
            *(["--collision-corner-reference"] if args.collision_corner_reference else []),
            *(["--opponent-full-rate-reference"] if args.opponent_full_rate_reference else []),
            *(["--collision-search-reference"] if args.collision_search_reference else []),
            *(["--scene-cpu-reference"] if args.scene_cpu_reference else []),
            *(["--collision-recovery-reference"] if args.collision_recovery_reference else []),
            *(["--background-row-reference"] if args.background_row_reference else []),
            *(["--perimeter-fence-reference"] if args.perimeter_fence_reference else []),
            *(["--initial-pointer-reference"] if args.initial_pointer_reference else []),
            "--menu-catalog",
            str(ROOT / "generated/menu/catalog"),
            "--output",
            str(args.output),
            *(["--no-grid-cache"] if args.no_grid_cache else []),
            *(["--no-geometry-overlap"] if args.no_geometry_overlap else []),
        ],
        cwd=ROOT,
        check=True,
    )
    print("Menu cartridge:", args.output / "stunts-svp-play.bin")
    check_layout()


if __name__ == "__main__":
    main()
