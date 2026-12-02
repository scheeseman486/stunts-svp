/* Full gameplay observer using the real GX controller and 68000 exception core. */
#define main scene_observer_main
#define observe_write scene_observe_write
#define input_state scene_input_state
#include "gx_scene.c"
#undef main
#undef observe_write
#undef input_state
#include "geometry_freeze_observer.h"

static unsigned state_address, simulation_tick, limit, polled, rom_writes, prepared_observed;
static unsigned char *replay, *layout;
static size_t layout_size;
static FILE *states;
static double simulation_begin;
static unsigned preparing_jobs[0x3000], preparing_job_words;
static void (*rom_write16[32])(unsigned, unsigned);
static void (*rom_write8[32])(unsigned, unsigned);
static unsigned byte(unsigned address) {
    return READ_BYTE(work_ram, address & 65535);
}
static unsigned audio_metric(const char *name,unsigned bytes) {
    unsigned a=strtoul(getenv(name),NULL,16),value=0;
    while(bytes--)value=(value<<8)|byte(a++);
    return value;
}
static unsigned frozen_svp_word(unsigned address) { return dram(address-0x300000); }
static unsigned current_tick(void) {
    return byte(state_address + 320) * 256 + byte(state_address + 321);
}
static double clock_now(void) {
    return frame * (double)lines_per_frame * 3420 + m68k.cycles;
}
static void watch16(unsigned address, unsigned data) {
    unsigned block = (address >> 16) & 31;
    rom_writes++;
    if (rom_write16[block])
        rom_write16[block](address, data);
    else
        *(uint16 *)(m68k.memory_map[block].base + (address & 65535)) = data;
}
static void watch8(unsigned address, unsigned data) {
    unsigned block = (address >> 16) & 31;
    rom_writes++;
    if (rom_write8[block])
        rom_write8[block](address, data);
    else
        WRITE_BYTE(m68k.memory_map[block].base, address & 65535, data);
}
static int16_t input_state(unsigned port, unsigned device, unsigned index, unsigned id) {
    (void)device;
    (void)index;
    if (port)
        return 0;
    unsigned tick = current_tick(), control = tick < limit ? replay[1828 + tick] : 0;
    polled++;
    switch (id) {
    case RETRO_DEVICE_ID_JOYPAD_Y:
        return !!(control & 1); /* Genesis A */
    case RETRO_DEVICE_ID_JOYPAD_B:
        return !!(control & 2); /* Genesis B */
    case RETRO_DEVICE_ID_JOYPAD_LEFT:
        return !!(control & 8);
    case RETRO_DEVICE_ID_JOYPAD_RIGHT:
        return !!(control & 4);
    case RETRO_DEVICE_ID_JOYPAD_UP:
        return !!(control & 16);
    case RETRO_DEVICE_ID_JOYPAD_DOWN:
        return !!(control & 32);
    default:
        return 0;
    }
}
static void observe_write(unsigned address, unsigned data) {
    if (address == 0xc00004 && (data & 0xff00) == 0x9c00)
        geometry_frozen_marker(data & 255, byte, frozen_svp_word);
    if (address == 0xc00004 && (data == 0x9c37 || data == 0x9c38)) {
        prepared_observed = 1;
        if (data == 0x9c37) {
            preparing_job_words = 6;
            unsigned commands = *(uint16 *)(work_ram + 0x10 + 13 * 2);
            for (unsigned k = 0; k < commands; k++) {
                unsigned kind = dram(0x12000 + preparing_job_words * 2);
                preparing_job_words += (kind == 2 || kind == 4)
                    ? 3 + 2 * dram(0x12000 + preparing_job_words * 2 + 2)
                    : (kind == 1 || kind == 6) ? 12 : 6;
                if (preparing_job_words > 0x3000) mode_failure("Invalid frozen raster stream size");
            }
            for (unsigned i = 0; i < preparing_job_words; i++)
                preparing_jobs[i] = dram(0x12000 + i * 2);
        } else {
            if (!preparing_job_words) mode_failure("Scene preparation completion without start");
            for (unsigned i = 0; i < preparing_job_words; i++)
                if (preparing_jobs[i] != dram(0x12000 + i * 2))
                    mode_failure("Scene preparation modified the raster command stream");
            preparing_job_words = 0;
        }
        unsigned busy = dram(0x1f220);
        printf("{\"prepare_marker\":%u,\"clock\":%.3f,\"tick\":%u,\"busy\":%u}\n",
               data & 255, clock_now(), current_tick(), busy);
    }
    if (address == 0xc00004 && data == 0x9c0a && prepared_observed) {
        unsigned snapshot = byte(0xff0010) * 256 + byte(0xff0011);
        printf("{\"render_snapshot\":true,\"clock\":%.3f,\"tick\":%u,\"simulation_tick_now\":%u}\n",
               clock_now(), snapshot, current_tick());
    }
    if (address == 0xc00004 && data == 0x9c1e) {
        simulation_begin = clock_now();
        original_write(address, data);
        return;
    }
    if (address == 0xc00004 && data == 0x9c1f) {
        unsigned offset = 0;
        simulation_tick = current_tick();
        for (size_t field = 0; field < layout_size; field++) {
            unsigned width = layout[field];
            for (unsigned i = 0; i < width; i++)
                fputc(byte(state_address + offset + width - 1 - i), states);
            offset += width;
        }
        if (offset != 1120)
            abort();
        printf("{\"simulation_tick\":%u,\"clock\":%.3f,\"compute_clocks\":%.3f}\n", simulation_tick,
               clock_now(), clock_now() - simulation_begin);
        /* A controller can change between refreshes. Use GX's host-input API
           after each completed tick so catch-up steps see the next controls. */
        osd_input_update();
        original_write(address, data);
        return;
    }
    scene_observe_write(address, data);
}
static void *read_file(const char *path, size_t *size) {
    FILE *file = fopen(path, "rb");
    if (!file)
        return NULL;
    fseek(file, 0, SEEK_END);
    *size = ftell(file);
    fseek(file, 0, SEEK_SET);
    void *data = malloc(*size);
    if (!data || fread(data, 1, *size, file) != *size)
        abort();
    fclose(file);
    return data;
}
int main(int argc, char **argv) {
    if (argc != 7)
        return 2;
    output = argv[3];
    region = !strcmp(argv[2], "pal") ? "pal" : "ntsc-u";
    state_address = strtoul(argv[4], NULL, 16);
    size_t replay_size, rom_size;
    replay = read_file(argv[5], &replay_size);
    layout = read_file(argv[6], &layout_size);
    void *data = read_file(argv[1], &rom_size);
    if (!data || !replay || !layout || replay_size < 1828)
        return 2;
    limit = replay[24] | replay[25] << 8;
    if (replay_size != 1828 + limit)
        return 2;
    char path[1024];
    snprintf(path, sizeof(path), "%s/states.bin", output);
    states = fopen(path, "wb");
    if (!states)
        return 2;
    retro_set_environment(environment);
    retro_set_video_refresh(video);
    retro_set_audio_sample(audio);
    retro_set_audio_sample_batch(batch);
    retro_set_input_poll(poll);
    retro_set_input_state(input_state);
    retro_init();
    struct retro_game_info game = {argv[1], data, rom_size, NULL};
    if (!retro_load_game(&game))
        return 2;
    original_write = m68k.memory_map[0xc0].write16;
    m68k.memory_map[0xc0].write16 = observe_write;
    for (unsigned i = 0; i < 32; i++) {
        rom_write16[i] = m68k.memory_map[i].write16;
        rom_write8[i] = m68k.memory_map[i].write8;
        m68k.memory_map[i].write16 = watch16;
        m68k.memory_map[i].write8 = watch8;
    }
    unsigned drain = 0;
    for (frame = 0; frame < 12000; frame++) {
        retro_run();
        if (*(uint16 *)work_ram == 0x4641)
            break;
        if (simulation_tick >= limit && ++drain >= 10)
            break;
    }
    bool passed = simulation_tick >= limit && *(uint16 *)work_ram != 0x4641 && !rom_writes;
    if(getenv("SFX_FAULT_ADDRESS")) {
        unsigned fault=audio_metric("SFX_FAULT_ADDRESS",2),ticks=audio_metric("SFX_TICKS_ADDRESS",4),writes=audio_metric("SFX_WRITES_ADDRESS",4);
        if(getenv("SFX_Z80")) {
            unsigned base=0x1e00,p=base+(zram[base+6]?0xb0:0xa0);
            ticks=zram[p]|zram[p+1]<<8|zram[p+2]<<16|zram[p+3]<<24;
            p+=4;writes=zram[p]|zram[p+1]<<8|zram[p+2]<<16|zram[p+3]<<24;fault|=zram[base+4];
            char path[1024];snprintf(path,sizeof(path),"%s/sound-ram.bin",output);
            FILE *f=fopen(path,"wb");fwrite(zram,1,8192,f);fclose(f);
        }
        printf("{\"audio_metrics\":true,\"clock\":%.3f,\"fault\":%u,\"ticks\":%u,\"writes\":%u,\"refreshes\":%u,\"reset_refresh\":%u}\n",clock_now(),fault,ticks,writes,audio_metric("SFX_REFRESH_ADDRESS",4),audio_metric("SFX_RESET_ADDRESS",4));
    }
    unsigned stack_low = 0xffff00;
    for (unsigned address = 0xffe000; address < 0xffff00; address += 2)
        if (byte(address) != 0xa5 || byte(address + 1) != 0x5a) {
            stack_low = address;
            break;
        }
    printf("{\"summary\":true,\"passed\":%s,\"simulation_ticks\":%u,\"presented\":%u,"
           "\"refreshes\":%u,\"controller_polls\":%u,\"rom_writes\":%u,\"pc\":%u,\"stack_high_"
           "water_bytes\":%u,\"h40_entries\":%u,\"h32_writes\":%u,\"active_h32_checks\":%u,\"first_"
           "line_h32_checks\":%u}\n",
           passed ? "true" : "false", simulation_tick, presented, frame, polled, rom_writes,
           m68k_get_reg(M68K_REG_PC), 0x1000000 - stack_low, mode_h40_entries, mode_h32_writes,
           mode_line_checks, mode_first_lines);
    fclose(states);
    retro_unload_game();
    retro_deinit();
    free(data);
    free(replay);
    free(layout);
    return passed ? 0 : 1;
}
