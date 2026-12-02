#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "engine/scene.h"
#ifdef GEOMETRY_QUEUE_TRACE
void geometry_queue_trace(u16 order, u16 tag) {
    fprintf(stderr, "primitive %u\n",
            (order & 0xfe00) | (tag == QUEUE_TAG_UNGROUPED ? (order & 511) : (tag & 255)));
}
#endif
#ifdef REFERENCE_SIMULATION
#include "simulation/simulation.h"
#define ASSET
#include "track.h"
static SimulationPose reference_pose;
void simulation_pose(SimulationPose *pose) {
    *pose = reference_pose;
}
static u16 read16(const unsigned char *p) {
    return p[0] | ((u16)p[1] << 8);
}
static s32 read32(const unsigned char *p) {
    return (s32)((u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24));
}
static int load_pose(const char *states, const char *initial, unsigned tick) {
    unsigned char state[1120];
    FILE *file = fopen(tick ? states : initial, "rb");
    if (!file)
        return 1;
    if (tick && fseek(file, 2 + (long)(tick - 1) * 1120, SEEK_SET)) {
        fclose(file);
        return 1;
    }
    if (fread(state, 1, sizeof(state), file) != sizeof(state)) {
        fclose(file);
        return 1;
    }
    fclose(file);
    const unsigned char *car = state + 338;
    reference_pose.x = read32(car) >> 6;
    reference_pose.y = read32(car + 4) >> 6;
    reference_pose.z = read32(car + 8) >> 6;
    reference_pose.yaw = read16(car + 24);
    reference_pose.pitch = read16(car + 26);
    reference_pose.roll = read16(car + 28);
    reference_pose.speed = read16(car + 44);
    reference_pose.gear = car[190];
    reference_pose.crash = car[201];
    reference_pose.fraction_x = read32(car) & 63;
    reference_pose.fraction_z = read32(car + 8) & 63;
    reference_pose.surface = car[194] != 4 || car[195] != 4 || car[196] != 4 || car[197] != 4;
    reference_pose.wheels.steering = read16(car + 32);
    for (unsigned i = 0; i < 4; i++)
        reference_pose.wheels.suspension[i] = read16(car + 84 + i * 2);
    for (unsigned i = 0; i < 4; i++) {
        reference_pose.wheel_coords[i * 3] = track_wheel_coords[i].x;
        reference_pose.wheel_coords[i * 3 + 1] = track_wheel_coords[i].y;
        reference_pose.wheel_coords[i * 3 + 2] = track_wheel_coords[i].z;
    }
    return 0;
}
#endif

static unsigned char pixels[VIEW_H][VIEW_W];
static FILE *jobs;
static u16 commands[32768];
static unsigned command_words;
static unsigned errors;
static void word(unsigned dest, unsigned value) {
    unsigned y = (dest / 1024) * 16 + (dest % 32) / 2, x = ((dest % 1024) / 32) * 2 + (dest & 1);
    if (y >= VIEW_H || x >= 64) {
        errors++;
        return;
    }
    for (unsigned n = 0; n < 4; n++) {
        unsigned c = (value >> (12 - n * 4)) & 15;
        if (c)
            pixels[y][x * 4 + n] = c;
    }
}
static void paint(int y, int x, u16 packed, unsigned checker) {
    if (checker && (y & 1))
        packed = (packed >> 4) | (packed << 12);
    unsigned color = (packed >> (12 - 4 * (x & 3))) & 15;
    if (color)
        pixels[y][x] = color;
}
static void draw(const u16 *w, u16 count, void *ctx) {
    unsigned i;
    (void)ctx;
    (void)count;
    if (!w[0]) {
        unsigned address = w[1];
        for (i = 0; i < w[2]; i++) {
            word(address, i == 0 ? w[3] : i + 1 == w[2] ? w[5] : w[4]);
            address += (address & 1) ? 31 : 1;
        }
    } else if (w[0] == 1) {
        s32 left = (s32)(((u32)w[4] << 16) | w[5]), dl = (s32)(((u32)w[6] << 16) | w[7]);
        s32 right = (s32)(((u32)w[8] << 16) | w[9]), dr = (s32)(((u32)w[10] << 16) | w[11]);
        for (i = 0; i < w[2]; i++) {
            unsigned y = w[1] + i;
            int x0 = left >> 16, x1 = right >> 16;
            if (y >= VIEW_H || x0 < 0 || x0 > VIEW_W || x1 < 0 || x1 > VIEW_W) {
                errors++;
                return;
            }
            for (int x = x0; x < x1; x++)
                paint(y, x, w[3], 0);
            left += dl;
            right += dr;
        }
    } else if (w[0] == 6) {
        Point controls[4], vertices[48];
        for (unsigned j = 0; j < 4; j++)
            controls[j] = (Point){w[4 + j * 2], w[5 + j * 2]};
        geometry_wheel_vertices(controls, vertices);
        int dx = controls[3].x - controls[0].x, dy = controls[3].y - controls[0].y;
        while (abs(dx) > 16 || abs(dy) > 16) {
            dx >>= 1;
            dy >>= 1;
        }
        unsigned hi = 0, lo = 0;
        int high = 0, low = 0;
        for (unsigned j = 0; j < 8; j++) {
            int score =
                dx * (vertices[j * 2].y - controls[0].y) - dy * (vertices[j * 2].x - controls[0].x);
            if (score > high) {
                high = score;
                hi = j * 2;
            }
            if (score < low) {
                low = score;
                lo = j * 2;
            }
        }
        for (unsigned layer = 0; layer < 4; layer++) {
            u16 command[19] = {4, layer == 1 ? 4 : 8, w[layer < 2 ? 1 : layer == 2 ? 2 : 3]};
            unsigned bridge[4] = {hi, lo, lo + 32, hi + 32};
            for (unsigned j = 0; j < command[1]; j++) {
                unsigned index = layer == 1 ? bridge[j]
                                            : j * 2 + (layer == 0   ? 32
                                                       : layer == 3 ? 16
                                                                    : 0);
                command[3 + j * 2] = vertices[index].x;
                command[4 + j * 2] = vertices[index].y;
            }
            draw(command, 3 + command[1] * 2, NULL);
        }
    } else if ((w[0] == 3 || w[0] == 5)) {
        int x = w[2], y = w[3], ex = w[4], ey = w[5], dx = abs(ex - x), dy = abs(ey - y),
            sx = x < ex ? 1 : -1, sy = y < ey ? 1 : -1, err = dx - dy;
        for (;;) {
            if (x >= 0 && x < 256 && y >= 0 && y < 160)
                paint(y, x, w[1], w[0] == 5);
            if (x == ex && y == ey)
                break;
            int e = err * 2;
            if (e > -dy) {
                err -= dy;
                x += sx;
            }
            if (e < dx) {
                err += dx;
                y += sy;
            }
        }
    } else {
        int ymin = 160, ymax = 0;
        unsigned n = w[1];
        for (i = 0; i < n; i++) {
            int y = w[4 + i * 2];
            if (y < ymin)
                ymin = y;
            if (y > ymax)
                ymax = y;
        }
        for (int y = ymin; y < ymax; y++) {
            s32 lo = 0x7fffffff, hi = (-0x7fffffff - 1);
            for (i = 0; i < n; i++) {
                unsigned j = i + 1 == n ? 0 : i + 1;
                int ax = w[3 + i * 2], ay = w[4 + i * 2], bx = w[3 + j * 2], by = w[4 + j * 2];
                if (ay == by)
                    continue;
                if (ay > by) {
                    int t = ax;
                    ax = bx;
                    bx = t;
                    t = ay;
                    ay = by;
                    by = t;
                }
                if (y < ay || y >= by)
                    continue;
                s32 numerator = (bx - ax) * 65536, step = numerator / (by - ay);
                if (numerator < 0 && numerator % (by - ay))
                    step--;
                numerator = (bx - ax) * 32768;
                s32 half = numerator / (by - ay);
                if (numerator < 0 && numerator % (by - ay))
                    half--;
                s32 x = ax * 65536 + half + step * (y - ay) + 32767;
                if (x < lo)
                    lo = x;
                if (x > hi)
                    hi = x;
            }
            for (int x = lo >> 16; x < hi >> 16; x++) {
                if (y < 0 || y >= 160 || x < 0 || x >= 256)
                    errors++;
                else
                    paint(y, x, w[2], w[0] == 4);
            }
        }
    }
}
static void sink(const u16 *w, u16 count, void *ctx) {
    (void)ctx;
    if (command_words + count > 32768) {
        errors++;
        return;
    }
    memcpy(commands + command_words, w, count * 2);
    command_words += count;
    if (jobs)
        for (unsigned i = 0; i < count; i++) {
            fputc(w[i] >> 8, jobs);
            fputc(w[i] & 255, jobs);
        }
}

int main(int argc, char **argv) {
    RenderStats stats;
    unsigned frame = argc > 5 && !strcmp(argv[5], "--tick")
                         ? atoi(argv[1])
                         : scene_frame(argc > 1 ? atoi(argv[1]) : 0),
             detail = argc > 2 ? atoi(argv[2]) : 0;
#ifdef REFERENCE_SIMULATION
    if (argc < 8 || load_pose(argv[6], argv[7], frame))
        return 2;
#endif
    jobs = argc > 4 ? fopen(argv[4], "wb") : NULL;
    scene_render(frame, detail, sink, NULL, &stats);
    if (jobs)
        fclose(jobs);
    for (unsigned y = 0; y < VIEW_H; y++)
        for (unsigned x = 0; x < VIEW_W; x++)
            pixels[y][x] = background_color(stats.background, x, y);
    for (unsigned cursor = 0; cursor < command_words;) {
        unsigned kind = commands[cursor], n = (kind == 2 || kind == 4)
                                                  ? 3 + 2 * commands[cursor + 1]
                                              : (kind == 1 || kind == 6) ? 12
                                                                         : 6;
        draw(commands + cursor, n, NULL);
        cursor += n;
    }
    FILE *f = fopen(argc > 3 ? argv[3] : "build/scene/reference.ppm", "wb");
    fprintf(f, "P6\n256 160\n255\n");
    for (unsigned y = 0; y < VIEW_H; y++)
        for (unsigned x = 0; x < VIEW_W; x++) {
            u16 c = scene_color(pixels[y][x]);
            fputc((c & 14) * 255 / 14, f);
            fputc(((c >> 4) & 14) * 255 / 14, f);
            fputc(((c >> 8) & 14) * 255 / 14, f);
        }
    fclose(f);
    printf("{\"horizon\":%u,\"frame\":%u,\"detail\":%u,\"input_faces\":%u,\"polygons\":%u,"
           "\"backfaces\":%u,\"rejected\":%u,\"commands\":%u,\"spans\":%u,\"point_pixels\":%u,"
           "\"overflow\":%u,\"address_errors\":%u",
           stats.horizon, frame, detail, stats.input_faces, stats.polygons, stats.backfaces,
           stats.rejected, stats.commands, stats.spans, stats.point_pixels, stats.overflow, errors);
    printf(",\"background_scroll\":[");
    for (unsigned i = 0; i < BACKGROUND_LINES; i++)
        printf("%s%u", i ? "," : "", stats.background->scroll[i]);
    printf("],\"background_detailed\":%u,\"background_mode\":%u,\"background_phase\":%u,\"background_origin\":%u,\"background_vertical\":[",
           stats.background->detailed, stats.background->mode, stats.background->phase, stats.background->origin);
    for (unsigned i = 0; i < 16; i++)
        printf("%s%u", i ? "," : "",
               stats.background->detailed ? stats.background->vertical[i] : 0);
    printf("]}\n");
    return stats.overflow || errors;
}
