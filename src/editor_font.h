#ifndef STUNTS_EDITOR_FONT_H
#define STUNTS_EDITOR_FONT_H
#include "engine/types.h"

extern const u8 editor_advances[2][256];
extern const u8 editor_glyph_index[2][256];
extern const u8 editor_glyph_rows[][8];

static inline const u8 *editor_glyph(u16 font, u8 code) {
    return editor_glyph_rows[editor_glyph_index[font][code]];
}
#endif
