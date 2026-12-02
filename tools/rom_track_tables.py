"""Keep immutable recovered route and trigonometry tables in the H40 ROM."""

HEADLESS = "headless/headless_trackdata.c"
OPPONENT = "opponent/opponent.c"
TRACK_HEADER = "track/track_objects.h"
RACE_ROUTE = "race/race_route.c"
MATH = "math/math.c"
HEADLESS_DATA = "headless/headless_data.c"
FILES = (HEADLESS, OPPONENT, TRACK_HEADER, RACE_ROUTE, MATH, HEADLESS_DATA)


def overlay(path, text):
    def replace(old, new):
        nonlocal text
        assert text.count(old) == 1, (path, old)
        text = text.replace(old, new)

    if path == MATH:
        replace("legacy_s16 sintab[] = {", "const legacy_s16 sintab[] = {")
        replace("extern legacy_u8 atantable[];", "extern const legacy_u8 atantable[];")
    elif path == HEADLESS_DATA:
        replace("legacy_u8 atantable[257] = {", "const legacy_u8 atantable[257] = {")
    elif path == TRACK_HEADER:
        replace("extern struct TRACKOBJECT trkObjectList[215];", """#ifdef STUNTS_ROM_TRACK_TABLES
#define TRACK_TABLE_CONST const
#define TRACK_TABLE_ROM __attribute__((section(".rom_extra_high.track_tables")))
#else
#define TRACK_TABLE_CONST
#define TRACK_TABLE_ROM
#endif
extern TRACK_TABLE_CONST struct TRACKOBJECT trkObjectList[215];""")
    elif path == HEADLESS:
        for declaration, kind, name in (
            ("static ", "VECTOR", "legacy_track_vectors[574]"),
            ("static ", "TRKOBJINFO", "legacy_track_info[120]"),
            ("", "TRACKOBJECT", "trkObjectList[215]"),
        ):
            replace(f"{declaration}struct {kind} {name} = {{",
                    f"{declaration}TRACK_TABLE_CONST struct {kind} {name} TRACK_TABLE_ROM = {{")
        # These fields share public record types with the writable route compiler.
        text = text.replace("&legacy_track_vectors[", "(struct VECTOR *)&legacy_track_vectors[")
        text = text.replace("&legacy_track_info[", "(struct TRKOBJINFO *)&legacy_track_info[")
    elif path == OPPONENT:
        replace("static struct VECTOR legacy_null_track_vectors[LEGACY_NULL_TRACK_VECTOR_CAPACITY] = {",
                "static TRACK_TABLE_CONST struct VECTOR legacy_null_track_vectors[LEGACY_NULL_TRACK_VECTOR_CAPACITY] TRACK_TABLE_ROM = {")
        replace("static struct TRKOBJINFO legacy_null_track_info = {",
                "static TRACK_TABLE_CONST struct TRKOBJINFO legacy_null_track_info TRACK_TABLE_ROM = {")
        replace("legacy_null_track_vectors,", "(struct VECTOR *)legacy_null_track_vectors,")
    elif path == RACE_ROUTE:
        replace("#define PENALTY_ROUTE_DISTANCE_NONE 0", """#ifdef H40_OPTIONS
extern legacy_u16 menu_track_index, editor_custom_active;
#endif
#define PENALTY_ROUTE_DISTANCE_NONE 0""")
        replace("""		return extended_race_route_alternate(
			track_primary_route_links[PENALTY_ROUTE_START_TRACK_INDEX]);""", """#ifdef H40_OPTIONS
        /* The accepted H40 image read past the 450-word stock route here.
           Preserve its observed alternate values without depending on which
           unrelated ROM object the linker puts after the table. */
        return editor_custom_active ? PENALTY_ROUTE_SENTINEL : (menu_track_index == 0 ? 4112 : 0);
#else
        return extended_race_route_alternate(
            track_primary_route_links[PENALTY_ROUTE_START_TRACK_INDEX]);
#endif""")
        replace("		tile_element = (legacy_u8)replay_input_buffer[PENALTY_ROUTE_START_TILE_INDEX];", """#ifdef H40_OPTIONS
        /* H40 supplies inputs directly. Its null legacy replay pointer
           previously read cartridge byte 11999, which was zero. */
        tile_element = 0;
#else
        tile_element = (legacy_u8)replay_input_buffer[PENALTY_ROUTE_START_TILE_INDEX];
#endif""")
        replace("""		bounds->minimum_column =
			(legacy_u8)track_and_directory_backup[PENALTY_ROUTE_START_COLUMN_INDEX];""", """#ifdef H40_OPTIONS
        /* All stock fixtures carry a zero here, including the stock
           backing used by the custom-course initialization path. */
        bounds->minimum_column = 0;
#else
        bounds->minimum_column =
            (legacy_u8)track_and_directory_backup[PENALTY_ROUTE_START_COLUMN_INDEX];
#endif""")
    return text
