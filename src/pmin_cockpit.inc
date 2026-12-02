/* The two 640-pattern world banks have identical tails. The sprite blocks
   and invariant plane patterns precede one contiguous literal pose. */
typedef struct {
    const u16 *packed, *cram, *dot, *knob, *dash_sat;
    const u16 *const *poses, *const *names;
    u16 packed_words, static_count, dynamic_count, world_limit, cram_words;
    u16 dash_sprites, first_row, logical_row, pose_row, pose_rows, shared_count, rpm_tile, knob_tile, knob_words;
    u8 timer_x, timer_y;
} DashboardArt;

#define DASHBOARD_ART(car, prefix, dot_tile, first, logical) { \
    prefix##_packed, prefix##_cram, dot_tile, prefix##_knob, prefix##_dash_sat, prefix##_pose, prefix##_names, \
    car##_PACK_WORDS, car##_STATIC, car##_DYNAMIC, car##_WORLD_LIMIT, sizeof(prefix##_cram)/2, \
    car##_DASH_SPRITES, first, logical, car##_FIRST_ROW, car##_ROWS, car##_SHARED, car##_RPM_TILE, \
    car##_KNOB_TILE & 2047, sizeof(prefix##_knob)/2, car##_TIMER_X, car##_TIMER_Y }
static const DashboardArt dashboards[] = {
    [DASH_PC04-DASH_PMIN] = DASHBOARD_ART(PC04, pc04, pc04_dot, 3, 1),
    [DASH_P962-DASH_PMIN] = DASHBOARD_ART(P962, p962, p962_dot, 3, 1),
    [DASH_LM02-DASH_PMIN] = DASHBOARD_ART(LM02, lm02, lm02_dot, 3, 1),
    [DASH_LANC-DASH_PMIN] = DASHBOARD_ART(LANC, lanc, lanc_dot, 3, 1),
    [DASH_JAGU-DASH_PMIN] = DASHBOARD_ART(JAGU, jagu, jagu_dot, 3, 1),
    [DASH_PMIN-DASH_PMIN] = DASHBOARD_ART(PMIN, pmin, cockpit_dot, 1, 0),
    [DASH_VETT-DASH_PMIN] = DASHBOARD_ART(VETT, vett, vett_dot, 3, 1),
    [DASH_FGTO-DASH_PMIN] = DASHBOARD_ART(FGTO, fgto, fgto_dot, 3, 1),
    [DASH_AUDI-DASH_PMIN] = DASHBOARD_ART(AUDI, audi, audi_dot, 3, 1),
    [DASH_ANSX-DASH_PMIN] = DASHBOARD_ART(ANSX, ansx, ansx_dot, 3, 1),
};
#undef DASHBOARD_ART

/* ANSX shares the plate with AUDI, but cannot keep all its tiles resident
   with the gearbox hidden. Its gearbox-on block has a permanent literal
   prefix decoded at entry. Assemble its wheel tail before publishing the
   queue, so the standard pose still takes one pattern DMA and one map DMA. */
_Static_assert(AUDI_SHARED_TAIL==0, "AUDI pose blocks are directly readable from ROM");
/* Only the active dashboard occupies this staging area. */
static u16 dashboard_visible_pose[(ANSX_DYNAMIC>PMIN_DYNAMIC?ANSX_DYNAMIC:PMIN_DYNAMIC)*16];
static u16 dashboard_prepared_pose;
static u16 dashboard_shared_tail(void) {
    return cockpit_active==DASH_ANSX ? ANSX_SHARED_TAIL : cockpit_active==DASH_PMIN ? PMIN_SHARED_TAIL : 0;
}
static void dashboard_prepare_pose(void) {
    u16 pose=cockpit_queued_pose, tail=dashboard_shared_tail();
    if(!tail || pose<3 || pose==dashboard_prepared_pose)return;
    const DashboardArt *art=&dashboards[cockpit_active-DASH_PMIN];
    const u16 *source=art->poses[pose];
    for(u16 i=tail*16;i<art->dynamic_count*16;i++)dashboard_visible_pose[i]=*source++;
    dashboard_prepared_pose=pose;
}

/* Work RAM DMA has no SVP cartridge read delay or destination guard. */
static void dashboard_dma_wram(u32 source, u16 destination, u16 length) {
    source >>= 1;
    CTRL = 0x9300 | (length & 255);
    CTRL = 0x9400 | (length >> 8);
    CTRL = 0x9500 | (source & 255);
    CTRL = 0x9600 | ((source >> 8) & 255);
    CTRL = 0x9700 | ((source >> 16) & 127);
    L(0xc00004) = 0x40000080 | ((u32)(destination & 0x3fff) << 16) | (destination >> 14);
    while (CTRL & 2) {
    }
    fifo();
}

static void dashboard_load(const DashboardArt *art) {
    race_timer_x=art->timer_x;
    race_timer_y=art->timer_y;
    u16 tail = 640 - art->world_limit, shared=art->shared_count;
    if(shared){
        u16 plate=cockpit_active==DASH_PMIN || h40_masked_raised_dashboard(cockpit_active);
        u32 config=transition_art_begin(plate ? shared_gearbox_packed : shared_dashboard_packed,
                                        (plate ? SHARED_GEARBOX_TILES : SHARED_DASHBOARD_TILES)*16);
        transition_art_finish(config);
        const volatile u16 *data=ART_DECODE_DRAM;
        vram(art->world_limit*32);
        for(u16 i=0;i<shared*16;i++)DATA=*data++;
        if(dashboard_shared_tail()){
            for(u16 i=0;i<dashboard_shared_tail()*16;i++)dashboard_visible_pose[i]=*data++;
            dashboard_prepared_pose=0xffff;
        }
    }
    u32 config = transition_art_begin(art->packed, art->packed_words);
    vram((2 * art->world_limit + art->static_count) * 32);
    for (u16 i = 0; i < art->dynamic_count * 16; i++)
        DATA = art->poses[0][i];
    transition_art_finish(config);
    CTRL = 0x8114;
    dma_artwork((u32)ART_DECODE_DRAM, (art->world_limit+shared) * 32, (tail-shared) * 32);
    if (art->static_count > tail)
        dma_artwork((u32)(ART_DECODE_DRAM + (tail-shared) * 16), (640 + art->world_limit) * 32,
                    (art->static_count - tail) * 32);
    CTRL = 0x8104;
    const volatile u16 *names = ART_DECODE_DRAM + (art->static_count-shared) * 16;
    for (u16 y = 0; y < 28; y++)
        for (u16 half = 0; half < 2; half++) {
            for (u16 x = 0; x < 32; x++) {
                u16 name = names[y * 32 + x];
                if (!name)
                    continue;
                vram(0xc000 + y * 128 + half * 64 + x * 2);
                DATA = name;
                if (y >= art->first_row && y < art->first_row + (cockpit_active==DASH_PMIN ? 17 : h40_dashboard_120px(cockpit_active) ? 15 : 16)) {
                    u16 offset = (y - art->first_row + art->logical_row) * 128 + half * 64 + x * 2;
                    W(0x30a000UL + offset) = name;
                    W(0x30aa00UL + offset) = name;
                }
            }
        }
    while ((W(0xc00008) >> 8) != 176) {
    }
    while ((W(0xc00008) >> 8) != 224) {
    }
    for (u16 i = 0; i < art->cram_words;) {
        u16 address = art->cram[i++] * 2, count = art->cram[i++];
        L(0xc00004) = 0xc0000000UL | ((u32)address << 16);
        while (count--)
            DATA = art->cram[i++];
    }
    vram(0xff20);
    for (u16 i = 0; i < 16; i++)
        DATA = art->dot[i];
    vram(art->knob_tile*32u);
    for (u16 i = 0; i < art->knob_words; i++)
        DATA = art->knob[i];
    if (art->dash_sprites) {
        vram(0xfc10);
        for (u16 i = 0; i < art->dash_sprites*4; i += 4) {
            DATA = art->dash_sat[i];
            DATA = art->dash_sat[i + 1] | (3 + i / 4);
            DATA = art->dash_sat[i + 2];
            DATA = art->dash_sat[i + 3];
        }
    }
    vram(0xfc00 + RACE_HUD_FIRST * 8);
    for (u16 i = 0; i < 4; i++)
        DATA = 0;
    cockpit_steer(0);
    CockpitInstruments initial = {0};
    cockpit_instruments(&initial);
    cockpit_capture();
    cockpit_queue();
    cockpit_last_dot = 0xffff;
    /* The cold load uses PIO while display and VDP DMA are disabled. */
    const CockpitNeedle *rpm = cockpit_queued_hud.rpm;
    if (cockpit_active>=DASH_ANSX && analog_dashboard()->speed) {
        const CockpitNeedle *speed = cockpit_queued_hud.speed;
        vram(analog_dashboard()->speed_tile * 32u);
        for (u16 i = 0; i < speed->bytes / 2; ++i)
            DATA = speed->image[i];
        cockpit_loaded_hud.speed = speed;
    }
    vram(art->rpm_tile * 32u);
    for (u16 i = 0; i < rpm->bytes / 2; ++i)
        DATA = rpm->image[i];
    cockpit_loaded_hud.rpm = rpm;
    cockpit_hud_publish();
    fifo();
}
