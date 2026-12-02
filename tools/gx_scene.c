/* Observation-only frontend, linked against the unmodified GX core objects.
 * GX retains its upstream noncommercial terms (third_party/genesis-plus-gx/LICENSE.txt).
 */
#include "shared.h"
#include "libretro.h"
#include <stdbool.h>
#include <stdint.h>

static const char *region, *output;
static unsigned frame, presented, observed_marker, background_updating, preparing_scroll_table,
    scroll_configured;
static unsigned mode_armed, mode_h40_entries, mode_h32_writes, mode_line_checks, mode_first_lines;
static unsigned foreground_updating, preparing_foreground_bank;
static uint16 visible_names[640];
static uint8 artwork_snapshot[65536];
static unsigned staging_artwork_bank, artwork_patch_pending;
static void mode_failure(const char *reason) {
    printf("{\"video_mode_guard_error\":\"%s\"}\n", reason);
    exit(3);
}
void __real_render_line(int line);
void __wrap_render_line(int line) {
    if (mode_armed && line >= 0 && line < 224) {
        if (artwork_patch_pending)
            mode_failure("Artwork map patch reached active display before frame commit");
        if (foreground_updating && (reg[13] & 1) == preparing_foreground_bank)
            mode_failure("Visible foreground names changed during preparation");
        if (background_updating && (reg[13] & 63) * 1024 == preparing_scroll_table)
            mode_failure("Visible scroll table changed during preparation");
        if (reg[12] & 0x81)
            mode_failure("H32 was not restored before active scanline rendering");
        mode_line_checks++;
        if (!line)
            mode_first_lines++;
    }
    __real_render_line(line);
}
static void (*original_write)(unsigned, unsigned);
static unsigned meta(unsigned i) {
    return *(uint16 *)(work_ram + ((observed_marker >= 13 && observed_marker <= 19) || observed_marker == 51 || observed_marker == 52 || (observed_marker >= 70 && observed_marker <= 73) ? 0x50 : 0x10) +
                       i * 2);
}
static unsigned dram(unsigned address) {
    return *(uint16 *)(svp->dram + address);
}
static unsigned foreground_address(unsigned base, unsigned tile, unsigned offset) {
    unsigned row = (tile / 64) * 2 + (tile & 1), col = (tile % 64) / 2;
    unsigned entry = 0xc000 + (row + 4) * 128 + (base ? 64 : 0) + col * 2;
    unsigned attr = *(uint16 *)(vram + entry);
    if (attr & 0xf800)
        mode_failure("Unexpected foreground tile attributes");
    unsigned address = (attr & 2047) * 32 + offset;
    if (address < base || address >= base + 20480)
        mode_failure("Foreground name escapes its owned pixel bank");
    return address;
}
static unsigned dram_foreground(unsigned base, unsigned offset) {
    unsigned address = base + offset;
    if (READ_WORD(cart.rom, 0x1e4a) && dram(0x1f244) == 1) {
        unsigned i = offset / 32;
        unsigned entry = (base ? 0xaa00 : 0xa000) + ((i / 64) * 128 + (i & 1) * 64 + ((i % 64) / 2) + (base ? 32 : 0)) * 2;
        unsigned tile = dram(entry) - base / 32;
        if (tile >= 640) mode_failure("Packed DRAM name outside dictionary");
        address = base + tile * 32 + offset % 32;
    }
    return dram(address);
}
static void observe_write(unsigned address, unsigned data) {
    if ((address & 0xfffffc) == 0xc00004 && (data & 0xdf00) == 0x8d00) {
        unsigned line =
            (v_counter + (m68k.cycles - mcycles_vdp) / MCYCLES_PER_LINE) % lines_per_frame;
        if (scroll_configured && (!(status & 8) || line < 224 || line >= lines_per_frame - 1 ||
                                  (reg[12] & 0x81) || background_updating))
            mode_failure("Scroll-table flip outside H32 VBlank or during preparation");
        scroll_configured = 1;
    }
    if ((address & 0xfffffc) == 0xc00004 && (data & 0xdf00) == 0x8c00) {
        unsigned line =
            (v_counter + (m68k.cycles - mcycles_vdp) / MCYCLES_PER_LINE) % lines_per_frame;
        mode_armed = 1;
        if (data & 0x81) {
            if (!(status & 8) || line < 224 || line >= lines_per_frame - 1)
                mode_failure("blocked H40 write outside physical VBlank");
            mode_h40_entries++;
        } else {
            mode_armed = 1;
            mode_h32_writes++;
        }
        printf("{\"video_mode\":%u,\"physical_line\":%u}\n", data & 255, line);
    }
    if (address == 0xc00004 && (data & 0xff00) == 0x9c00) {
        unsigned marker = data & 255;
        observed_marker = marker;
        if (marker == 70 || marker == 72) {
            if (!(status & 8) || !(reg[12] & 0x81))
                mode_failure("Artwork transfer outside guarded H40 VBlank");
            staging_artwork_bank = meta(10) >> 8;
            if (staging_artwork_bank > 1 || (meta(10) & 255) > 6)
                mode_failure("Invalid artwork bank or phase");
            for (unsigned address = 0xac00; address < 0xc000; address += 2) {
                unsigned tile = *(uint16 *)(vram + address) & 2047;
                int owner = ((tile >= 0x791 && tile < 0x7e0) || (tile >= 0x670 && tile < 0x698)) ? 0
                          : ((tile >= 0x698 && tile < 0x700) || (tile >= 0x500 && tile < 0x50f)) ? 1 : -1;
                if (marker == 70 && owner >= 0 && (unsigned)owner == staging_artwork_bank)
                    mode_failure("Artwork transfer targets the displayed pattern bank");
            }
            memcpy(artwork_snapshot, vram, 65536);
            if (marker == 72) artwork_patch_pending = 1;
        }
        if (marker == 71 || marker == 73) {
            for (unsigned i = 0; i < 65536; i++) {
                unsigned allowed = marker == 73 ? (i >= 0xaf80 && i < 0xb680)
                    : staging_artwork_bank ? ((i >= 0xd300 && i < 0xe000) || (i >= 0xa000 && i < 0xa1e0))
                                           : ((i >= 0xf220 && i < 0xfc00) || (i >= 0xce00 && i < 0xd300));
                if (!allowed && artwork_snapshot[i] != vram[i])
                    mode_failure("Artwork staging changed memory outside its owned bank");
            }
        }
        if (marker == 17) artwork_patch_pending = 0;
        if (marker == 48 || marker == 49 || marker == 51 || marker == 52) {
            if (marker == 48 || marker == 51) {
                preparing_foreground_bank = meta(2) != 0;
                foreground_updating = 1;
                if ((reg[13] & 1) == preparing_foreground_bank || (marker == 48 && (reg[12] & 0x81)))
                    mode_failure("Foreground preparation targets visible bank or H40 mode");
            }
            unsigned index = 0, visible = (reg[13] & 1) ? 64 : 0;
            for (unsigned row = 4; row < 24; row++)
                for (unsigned col = 0; col < 32; col++) {
                    unsigned value = *(uint16 *)(vram + 0xc000 + row * 128 + visible + col * 2);
                    if (marker == 48 || marker == 51) visible_names[index++] = value;
                    else if (visible_names[index++] != value)
                        mode_failure("Foreground preparation modified visible names");
                }
            if (marker == 49 || marker == 52) foreground_updating = 0;
        }
        if (marker == 41 || marker == 42) {
            if (marker == 41)
                preparing_scroll_table = meta(2) ? 0xe400 : 0xe000;
            if ((reg[13] & 63) * 1024 == preparing_scroll_table || (reg[12] & 0x81))
                mode_failure("Background preparation targets visible table or H40 mode");
            background_updating = marker == 41;
        }
        if (marker == 43 || marker == 44)
            printf("{\"batch_marker\":%u,\"sequence\":%u,\"frame\":%u,\"meshes\":%u,\"first\":%u,"
                   "\"clock\":%.3f}\n",
                   marker, meta(3), meta(0), meta(10), meta(11),
                   frame * (double)lines_per_frame * 3420 + m68k.cycles);
        if (marker == 17) {
            if ((reg[4] & 7) != 5 || reg[16] != 0x11 ||
                ((reg[11] & 7) != 3 && (reg[11] & 7) != 7) || config.enhanced_vscroll)
                mode_failure("Background VDP configuration differs");
            char path[1024];
            snprintf(path, sizeof(path), "%s/%02u-%02u-background.bin", output, meta(1), meta(0));
            FILE *background = fopen(path, "wb");
            if (!background)
                abort();
            for (unsigned i = 0; i < 40; i++) {
                unsigned word = *(uint16 *)(vsram + i * 2);
                fputc(word >> 8, background);
                fputc(word & 255, background);
            }
            unsigned scroll_base = (reg[13] & 63) * 1024;
            for (unsigned i = 0; i < 1024; i += 2) {
                unsigned word = *(uint16 *)(vram + scroll_base + i);
                fputc(word >> 8, background);
                fputc(word & 255, background);
            }
            fputc(0, background);
            fputc(reg[11], background);
            fclose(background);
            {
                snprintf(path, sizeof(path), "%s/%02u-%02u-background-vram.bin", output, meta(1), meta(0));
                background = fopen(path, "wb");
                if (!background)
                    abort();
                for (unsigned i = 0; i < 65536; i += 2) {
                    unsigned word = *(uint16 *)(vram + i);
                    fputc(word >> 8, background);
                    fputc(word & 255, background);
                }
                fclose(background);
                if (!presented) {
                    snprintf(path, sizeof(path), "%s/background-vram.bin", output);
                    background = fopen(path, "wb");
                    for (unsigned i = 0; i < 65536; i += 2) {
                        unsigned word = *(uint16 *)(vram + i);
                        fputc(word >> 8, background);
                        fputc(word & 255, background);
                    }
                    fclose(background);
                }
            }
        }
        if (marker == 255) {
            printf("{\"svp_timeout_pc\":%u,\"stack\":%u,\"ram1\":[", svp->ssp1601.gr[SSP_PC].byte.h,
                   svp->ssp1601.gr[SSP_STACK].byte.h);
            for (unsigned i = 0; i < 256; i++)
                printf("%s%u", i ? "," : "", svp->ssp1601.mem.bank.RAM1[i]);
            printf("],\"gr\":[");
            for (unsigned i = 0; i < 16; i++)
                printf("%s%u", i ? "," : "", svp->ssp1601.gr[i].v);
            printf("],\"ptr\":[");
            for (unsigned i = 0; i < 8; i++)
                printf("%s%u", i ? "," : "", svp->ssp1601.ptr.r[i]);
            printf("]}\n");
        }
        if (marker == 11 || marker == 12 || marker == 16) {
            char path[1024];
            snprintf(path, sizeof(path), "%s/%02u-%02u-%s.bin", output, meta(1), meta(0),
                     marker == 11   ? "jobs"
                     : marker == 12 ? "dram"
                                    : "vram");
            FILE *f = fopen(path, "wb");
            if (!f)
                abort();
            unsigned words = 10240;
            if (marker == 11) {
                words = 6;
                for (unsigned k = 0; k < meta(13); k++) {
                    unsigned kind = dram(0x12000 + words * 2);
                    words += (kind == 2 || kind == 4)   ? 3 + dram(0x12000 + words * 2 + 2) * 2
                             : (kind == 1 || kind == 6) ? 12
                                                        : 6;
                }
            }
            for (unsigned i = 0; i < words; i++) {
                unsigned w = marker == 11   ? dram(0x12000 + i * 2)
                             : marker == 12 ? dram_foreground(meta(2), i * 2)
                                            : *(uint16 *)(vram + foreground_address(meta(2), i / 16, (i % 16) * 2));
                fputc(w >> 8, f);
                fputc(w & 255, f);
            }
            fclose(f);
            if ((marker == 12 || marker == 16) && READ_WORD(cart.rom, 0x1e4a) && dram(0x1f244) == 1) {
                unsigned bytes = marker == 12 ? dram(0x1f242) * 32 : meta(10) + meta(11);
                if (!bytes || bytes > 20480 || (bytes & 31)) mode_failure("Invalid dictionary size");
                for (unsigned kind = 0; kind < 2; kind++) {
                    snprintf(path, sizeof(path), "%s/%02u-%02u-%s-%s.bin", output, meta(1), meta(0),
                             marker == 12 ? "dram" : "vram", kind ? "names" : "packed");
                    FILE *raw = fopen(path, "wb"); if (!raw) abort();
                    for (unsigned i = 0; i < (kind ? 1280 : bytes); i += 2) {
                        unsigned word;
                        if (marker == 12) {
                            unsigned tile = i / 2;
                            unsigned entry = (meta(2) ? 0xaa00 : 0xa000) + ((tile / 64) * 128 + (tile & 1) * 64 + ((tile % 64) / 2) + (meta(2) ? 32 : 0)) * 2;
                            word = dram(kind ? entry : meta(2) + i);
                            if (kind) word -= meta(2) / 32;
                        }
                        else if (!kind) word = *(uint16 *)(vram + meta(2) + i);
                        else {
                            unsigned tile = i / 2, row = (tile / 64) * 2 + (tile & 1), col = (tile % 64) / 2;
                            word = *(uint16 *)(vram + 0xc000 + (row + 4) * 128 + (meta(2) ? 64 : 0) + col * 2);
                        }
                        fputc(word >> 8, raw); fputc(word & 255, raw);
                    }
                    fclose(raw);
                }
            }
            if (marker == 11) {
                snprintf(path, sizeof(path), "%s/%02u-%02u-wheel-source.bin", output, meta(1),
                         meta(0));
                FILE *source = fopen(path, "wb");
                if (!source)
                    abort();
                for (unsigned i = 0; i < 640; i++) {
                    unsigned word = dram(0x1bb00 + i * 2);
                    fputc(word >> 8, source);
                    fputc(word & 255, source);
                }
                fclose(source);
            }
        }
        if (marker == 17)
            presented++;
        printf("{\"marker\":%u,\"clock\":%.3f,\"frame\":%u,\"detail\":%u,\"base\":%u,\"sequence\":%"
               "u,\"input_faces\":%u,\"polygons\":%u,\"commands\":%u,\"spans\":%u,\"overflow\":%u,"
               "\"point_pixels\":%u,\"offset\":%u,\"length\":%u,\"reply\":%u,\"dma_words\":null,"
               "\"active_words\":null,\"wheel_cache_hits\":%u,\"wheel_cache_misses\":%u}\n",
               marker, frame * (double)lines_per_frame * 3420 + m68k.cycles, meta(0), meta(1),
               meta(2), meta(3), meta(4), meta(5), meta(13), meta(6), meta(7),
               (meta(8) << 16) | meta(9), meta(10), meta(11), meta(12), dram(0x1ba00),
               dram(0x1ba02));
    }
    original_write(address, data);
}

static bool environment(unsigned command, void *data) {
    switch (command) {
    case RETRO_ENVIRONMENT_GET_SYSTEM_DIRECTORY:
    case RETRO_ENVIRONMENT_GET_SAVE_DIRECTORY:
    case RETRO_ENVIRONMENT_GET_CORE_ASSETS_DIRECTORY:
        *(const char **)data = "build/benchmark";
        return true;
    case RETRO_ENVIRONMENT_GET_VARIABLE: {
        struct retro_variable *var = data;
        if (!strcmp(var->key, "genesis_plus_gx_region_detect")) {
            var->value = region;
            return true;
        }
        var->value = NULL;
        return false;
    }
    case RETRO_ENVIRONMENT_GET_VARIABLE_UPDATE:
        *(bool *)data = false;
        return true;
    case RETRO_ENVIRONMENT_GET_CAN_DUPE:
        *(bool *)data = true;
        return true;
    case RETRO_ENVIRONMENT_SET_PIXEL_FORMAT:
        return true;
    default:
        return false;
    }
}
static void video(const void *data, unsigned width, unsigned height, size_t pitch) {
    (void)data;
    (void)width;
    (void)height;
    (void)pitch;
}
static void audio(int16_t left, int16_t right) {
    (void)left;
    (void)right;
}
static size_t batch(const int16_t *data, size_t frames) {
    (void)data;
    return frames;
}
static void poll(void) {}
static int16_t input_state(unsigned port, unsigned device, unsigned index, unsigned id) {
    (void)port;
    (void)device;
    (void)index;
    (void)id;
    return 0;
}

int main(int argc, char **argv) {
    FILE *file;
    void *data;
    size_t size;
    unsigned result;
    struct retro_game_info game;
    if (argc != 4)
        return 2;
    output = argv[3];
    region = !strcmp(argv[2], "pal") ? "pal" : "ntsc-u";
    file = fopen(argv[1], "rb");
    if (!file)
        return 2;
    fseek(file, 0, SEEK_END);
    size = ftell(file);
    fseek(file, 0, SEEK_SET);
    data = malloc(size);
    if (!data || fread(data, 1, size, file) != size)
        return 2;
    fclose(file);
    retro_set_environment(environment);
    retro_set_video_refresh(video);
    retro_set_audio_sample(audio);
    retro_set_audio_sample_batch(batch);
    retro_set_input_poll(poll);
    retro_set_input_state(input_state);
    retro_init();
    game = (struct retro_game_info){argv[1], data, size, NULL};
    if (!retro_load_game(&game))
        return 2;
    original_write = m68k.memory_map[0xc0].write16;
    m68k.memory_map[0xc0].write16 = observe_write;
    for (frame = 0; frame < 6000; frame++) {
        retro_run();
        result = *(uint16 *)work_ram;
        if (result == 0x5356 || result == 0x4641)
            break;
    }
    result = *(uint16 *)work_ram;
    printf("{\"summary\":true,\"passed\":%s,\"presented\":%u,\"refreshes\":%u,\"pipeline_"
           "refreshes\":%u,\"logical_ticks\":%u,\"h40_entries\":%u,\"h32_writes\":%u,\"active_h32_"
           "checks\":%u,\"first_line_h32_checks\":%u}\n",
           result == 0x5356 && presented == 24 ? "true" : "false", presented, frame,
           (*(uint16 *)(work_ram + 4) << 16) | *(uint16 *)(work_ram + 6),
           (*(uint16 *)(work_ram + 8) << 16) | *(uint16 *)(work_ram + 10), mode_h40_entries,
           mode_h32_writes, mode_line_checks, mode_first_lines);
    retro_unload_game();
    retro_deinit();
    free(data);
    return result == 0x5356 && presented == 24 ? 0 : 1;
}
