"""Create all five stock backdrops and a small readable native tile font."""

from pathlib import Path
import json
import prepare_background

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "generated/menu/catalog"
FONT = {
    "A": [14, 17, 17, 31, 17, 17, 17],
    "B": [30, 17, 17, 30, 17, 17, 30],
    "C": [14, 17, 16, 16, 16, 17, 14],
    "D": [30, 17, 17, 17, 17, 17, 30],
    "E": [31, 16, 16, 30, 16, 16, 31],
    "F": [31, 16, 16, 30, 16, 16, 16],
    "G": [14, 17, 16, 23, 17, 17, 15],
    "H": [17, 17, 17, 31, 17, 17, 17],
    "I": [14, 4, 4, 4, 4, 4, 14],
    "J": [7, 2, 2, 2, 18, 18, 12],
    "K": [17, 18, 20, 24, 20, 18, 17],
    "L": [16, 16, 16, 16, 16, 16, 31],
    "M": [17, 27, 21, 21, 17, 17, 17],
    "N": [17, 25, 21, 19, 17, 17, 17],
    "O": [14, 17, 17, 17, 17, 17, 14],
    "P": [30, 17, 17, 30, 16, 16, 16],
    "Q": [14, 17, 17, 17, 21, 18, 13],
    "R": [30, 17, 17, 30, 20, 18, 17],
    "S": [15, 16, 16, 14, 1, 1, 30],
    "T": [31, 4, 4, 4, 4, 4, 4],
    "U": [17, 17, 17, 17, 17, 17, 14],
    "V": [17, 17, 17, 17, 17, 10, 4],
    "W": [17, 17, 17, 21, 21, 21, 10],
    "X": [17, 17, 10, 4, 10, 17, 17],
    "Y": [17, 17, 10, 4, 4, 4, 4],
    "Z": [31, 1, 2, 4, 8, 16, 31],
    "0": [14, 17, 19, 21, 25, 17, 14],
    "1": [4, 12, 4, 4, 4, 4, 14],
    "2": [14, 17, 1, 2, 4, 8, 31],
    "3": [30, 1, 1, 14, 1, 1, 30],
    "4": [2, 6, 10, 18, 31, 2, 2],
    "5": [31, 16, 16, 30, 1, 1, 30],
    "6": [14, 16, 16, 30, 17, 17, 14],
    "7": [31, 1, 2, 4, 8, 8, 8],
    "8": [14, 17, 17, 14, 17, 17, 14],
    "9": [14, 17, 17, 15, 1, 1, 14],
    "-": [0, 0, 0, 31, 0, 0, 0],
    "/": [1, 2, 2, 4, 8, 8, 16],
    ":": [0, 4, 4, 0, 4, 4, 0],
    ">": [16, 8, 4, 2, 4, 8, 16],
    ".": [0, 0, 0, 0, 0, 12, 12],
    " ": [0] * 7,
}


def main():
    inventory = json.loads((OUT / "inventory.json").read_text())
    lines = ['#include "menu.h"']
    themes = ["DESERT", "TROPICAL", "ALPINE", "CITY", "COUNTRY"]
    for theme in themes:
        prepare_background.OUT = OUT / ("background-" + theme)
        prepare_background.main(theme)
        text = (prepare_background.OUT / "assets.h").read_text()
        text = "\n".join(l for l in text.splitlines()
                         if l not in ("#ifndef STUNTS_BG_ASSETS_H", "#define STUNTS_BG_ASSETS_H", "#endif"))
        # The interactive link has room in its main ROM region; the diagnostic
        # instead keeps these tables outside its small 2000..FFFF code window.
        text = text.replace(' __attribute__((section(".assets")))', "")
        for name in ["patterns", "names", "common", "banks", "maps", "patches", "counts_data"]:
            text = text.replace("background_" + name, "menu_" + name + "_" + theme)
        # The compact circular-window patches use 33KB/theme. Use the low-ROM
        # asset region for one table, keeping code/data inside the live linker
        # region without increasing the 2MB cartridge or the CPU's RAM budget.
        if theme == "DESERT":
            text = text.replace("menu_patches_DESERT[] =", 'menu_patches_DESERT[] __attribute__((section(".assets"))) =')
        lines.append(text)
    lines.append(
        "static const u16 *const patterns[]={"
        + ",".join("menu_patterns_" + t for t in themes)
        + "};"
    )
    lines.append(
        "static const u16 *const names[]={"
        + ",".join("menu_names_" + t for t in themes)
        + "};"
    )
    lines.append(
        "static const u16 theme[]={"
        + ",".join(str(t["data"][900]) for t in inventory["tracks"])
        + "};"
    )
    lines.append(
        "const u16 *menu_background_patterns(void) {return patterns[theme[menu_track_index]];}"
    )
    lines.append(
        "const u16 *menu_background_names(void) {return names[theme[menu_track_index]];}"
    )
    for name in ["common", "banks", "maps", "patches", "counts_data"]:
        lines.append("static const u16 *const " + name + "[]={" +
                     ",".join("menu_" + name + "_" + t for t in themes) + "};")
        lines.append("const u16 *menu_background_" + name + "(void) {return " + name + "[theme[menu_track_index]];}")
    labels = [
        "ACURA NSX",
        "AUDI QUATTRO",
        "COUNTACH",
        "FERRARI GTO",
        "JAGUAR XJR9",
        "LANCIA DELTA",
        "LM-002",
        "PORSCHE 962",
        "CARRERA 4",
        "MARCH INDY",
        "CORVETTE ZR1",
    ]
    for label, values in [
        ("track", [t["name"] for t in inventory["tracks"]]),
        ("car", [c["name"].upper() for c in inventory["cars"]]),
        ("label", labels),
    ]:
        lines.append(
            f"static const char *const {label}_names[]={{"
            + ",".join(json.dumps(v) for v in values)
            + "};"
        )
        function = "menu_car_label" if label == "label" else "menu_" + label + "_name"
        lines.append(f"const char *{function}(u16 i) {{return {label}_names[i];}}")
    lines.insert(1, '#ifdef PLAY_EDITOR\n#include "editor_track.h"\n#endif')
    lines=[line.replace('theme[menu_track_index]','(editor_custom_active?editor_custom_horizon:theme[menu_track_index])')
           if line.startswith('const u16 *menu_background_') else line for line in lines]
    # Native stock-scene references have no editor runtime linked.
    lines.insert(2,'#ifndef PLAY_EDITOR\n#define editor_custom_active 0\n#define editor_custom_horizon 0\n#endif')
    (OUT / "menu_background.c").write_text("\n".join(lines) + "\n")
    words = []
    for code in range(32, 96):
        for row in FONT.get(chr(code), [0] * 7) + [0]:
            value = sum(((row >> (4 - i)) & 1) << (24 - 4 * i) for i in range(5))
            words.extend([value >> 16, value & 65535])
    (OUT / "menu_font.h").write_text(
        "static const u16 menu_font[]={" + ",".join(map(str, words)) + "};\n"
    )


if __name__ == "__main__":
    main()
