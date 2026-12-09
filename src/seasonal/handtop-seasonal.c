/*
 * handtop-seasonal: Handtop's Christmas easter egg (docs/apps/seasonal.md).
 *
 * From Dec 20 to Dec 27 (local time) snow falls over the wallpaper and piles up on the taskbar's
 * top edge: a little more each day until Christmas, thicker on Christmas Eve evening, melting
 * away on Dec 26 and 27. Every 20-40 minutes a small sleigh crosses the top of the screen. On the
 * first log-in on Dec 25 a single "Merry Christmas from Handtop" notice appears (once a year).
 * A theme whose theme.json lists "snow" in "effects" shows the snow, pile and sleigh at any time.
 *
 * Off switch: ~/.config/rg35xxh/seasonal containing "off" (Theme app -> Seasonal effects) turns
 * the date easter egg off; a theme's own effect stays (the user chose that theme).
 *
 * One layer surface on the "bottom" layer: above the wallpaper, below every window, sized to the
 * area the taskbar leaves free, so its bottom edge is the taskbar's top edge. It takes no input.
 * Costs: out of season there is no surface and the program wakes once a second to look at the
 * clock and its switches. In season it draws ~10 frames a second, only the small areas that
 * changed. It pauses (the pile stays, nothing moves) while a window is maximized or full screen,
 * while the screen is off and while Battery saver is on.
 *
 * Screens: the surface goes on the output the compositor picks. When the screens change (the
 * Display app, docking, the keyboard panel), the surface is made again for the new layout: the
 * compositor neither moves nor closes a layer surface whose output was switched off, so the old
 * one stayed at its old size, showing through on the monitor (found 2026-12-09). Two signs of a
 * change: a wl_output global coming or going, and a new screen-layout file from rg35xxh-display
 * ($XDG_RUNTIME_DIR/rg35xxh-pointer-layout, rewritten after every layout change).
 *
 * Plain Wayland client (wl_shm, wlr-layer-shell, wlr-foreign-toplevel-management), libc only.
 * Build: src/seasonal/Makefile (the image build uses build/07b-osd.sh).
 * Testing: HANDTOP_SEASONAL_NOW="YYYY-MM-DD HH:MM" pretends the clock started there;
 * HANDTOP_SEASONAL_SLEIGH=N sends the first sleigh after N seconds.
 *   handtop-seasonal --dump out.ppm WIDTH HEIGHT SECONDS   draws SECONDS of animation without a
 *   display and writes the last frame over a grey background (src/seasonal/tests).
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <poll.h>
#include <spawn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/timerfd.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include <wayland-client.h>

#include "wlr-layer-shell-unstable-v1-client-protocol.h"
#include "wlr-foreign-toplevel-management-unstable-v1-client-protocol.h"

extern char **environ;

/* ---- look ------------------------------------------------------------------------------ */
#define FRAME_MS 100
#define MAX_FLAKES 80
#define MAX_RECTS (MAX_FLAKES + 4)
#define PILE_MAX 12               /* px at scale 1: the pile's top on Christmas Day */
#define SNOW 0xF0F4FAu            /* RGB of the pile and the flakes */
#define SNOW_TOP 0xFFFFFFu
#define SNOW_SHADE 0xC8D2E0u      /* the pile's lowest row, so it reads on a light taskbar too */
#define SLEIGH_INK 0x1B1E27u       /* light themes: a dark silhouette with a faint light rim */
#define SLEIGH_RIM 0xFFFFFFu
#define SLEIGH_MOON 0xC8D4E6u      /* dark themes (THEME_BASE='dark'): moonlit, with a faint dark rim */
#define SLEIGH_MOON_RIM 0x000000u
#define NOSE 0xE0352Bu            /* also Santa's hat */
#define POMPOM 0xFFFFFFu

/* Santa's sleigh and two reindeer as a silhouette, 42 x 10, flying to the right. 'x' ink, 'r' the
 * lead reindeer's nose, 'h' Santa's red hat with its white pompom 'w'. Drawn at the screen's scale: dark on light themes, moonlit on dark ones. */
static const char *SLEIGH[] = {
    "   wh                                x x  ",
    "    hhh                               xx  ",
    "    xxxx                x x          xxxr ",
    " x  xxxxx                xx    x    xxx   ",
    "xxx xxxxx               xxxxxxxxxxxxxxx   ",
    "xxxxxxxxxxxxx xxxxxxxxxxxx      xxxxxxx   ",
    " xxxxxxxxxxxx     xxxxxxxx      x x  x x  ",
    "  xxxxxxxxxx       xxxxxxx     x    x   x ",
    "  x       x  x     x x  x x               ",
    "xxxxxxxxxxxxxx    x    x   x              ",
};
#define SLEIGH_W 42
#define SLEIGH_H 10
#define SLEIGH_SECONDS 7.0

/* ---- state ----------------------------------------------------------------------------- */
struct rect { int x, y, w, h; };
struct buffer {
    struct wl_buffer *wl;
    uint32_t *px;
    int busy;
    struct rect drawn[MAX_RECTS];   /* what this buffer holds besides the pile */
    int ndrawn;
    unsigned pile_gen;              /* the pile it holds (0: none yet) */
};
struct flake { float x, y, vy, phase; int size; };

static struct wl_display *display;
static struct wl_compositor *compositor;
static struct wl_shm *shm;
static struct zwlr_layer_shell_v1 *layer_shell;
static struct zwlr_foreign_toplevel_manager_v1 *toplevels;
static struct wl_surface *surface;
static struct zwlr_layer_surface_v1 *layer_surface;
static int configured, width, height, scale = 1;
static struct buffer buffers[2];
static void *pool_data;
static size_t pool_size;

static struct flake flakes[MAX_FLAKES];
static int nflakes, want_flakes;
static int pile[4096];             /* pile height per column, px */
static unsigned pile_gen = 1;
static int pile_target;            /* px at scale 1 */
static struct rect last_rects[MAX_RECTS];   /* the frame on screen now */
static int nlast;
static double anim_t;              /* seconds of animation */
static double sleigh_at = -1, sleigh_t = -1;
static int covered;                /* windows maximized or full screen */
static int animating;              /* the frame timer runs */
static int dumping;                /* --dump: no display, no notice */
static char path_theme[512], path_switch[512], path_greeted[512], path_screen_off[512], path_saver[512];
static char path_layout[512];
#define MAX_OUTPUTS 16
static uint32_t outputs[MAX_OUTPUTS];  /* registry names of the wl_output globals */
static int layout_changed;             /* the screens changed: make the surface again */

/* ---- time ------------------------------------------------------------------------------ */
static time_t fake_start, real_start;

static time_t now_local(void)
{
    time_t t = time(NULL);
    return fake_start ? fake_start + (t - real_start) : t;
}

static double mono(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec / 1e9;
}

/* ---- what to show ---------------------------------------------------------------------- */
struct season { int on, date_mode, flakes, pile, sleigh, greet_year; };

static int file_says(const char *path, const char *word)
{
    char buf[32] = "";
    FILE *f = fopen(path, "r");
    if (!f)
        return 0;
    if (!fgets(buf, sizeof buf, f))
        buf[0] = 0;
    fclose(f);
    buf[strcspn(buf, " \t\r\n")] = 0;
    return !strcmp(buf, word);
}

static int dark_theme = 1;         /* THEME_BASE of the current theme (Handtop dark until read) */

/* Read the current theme's rendered theme.env: returns 1 when its EFFECTS='… snow …' asks for
 * snow, and notes whether it is a dark theme (the sleigh's colours). */
static int theme_snow(void)
{
    FILE *f = fopen(path_theme, "r");
    dark_theme = 1;
    if (!f)
        return 0;
    char line[256];
    int yes = 0;
    while (fgets(line, sizeof line, f))
        if (!strncmp(line, "THEME_BASE='", 12))
            dark_theme = strncmp(line + 12, "light'", 6) != 0;
        else if (!strncmp(line, "EFFECTS='", 9)) {
            char *v = line + 9, *end = strchr(v, '\'');
            if (end)
                *end = 0;
            for (char *w = strtok(v, " "); w; w = strtok(NULL, " "))
                if (!strcmp(w, "snow"))
                    yes = 1;
        }
    fclose(f);
    return yes;
}

static struct season season_now(void)
{
    struct season s = {0};
    time_t t = now_local();
    struct tm tm;
    localtime_r(&t, &tm);
    double p = (tm.tm_mday - 20) + (tm.tm_hour + tm.tm_min / 60.0) / 24.0;  /* days since Dec 20 */
    int in_dates = tm.tm_mon == 11 && tm.tm_mday >= 20 && tm.tm_mday <= 27;
    int theme_wants = theme_snow();                 /* also reads whether the theme is dark */
    if (in_dates && !file_says(path_switch, "off")) {
        s.on = s.date_mode = s.sleigh = 1;
        if (p < 6) {                                /* Dec 20-25: building up */
            s.flakes = 20 + (int)(36 * (p > 5 ? 5 : p) / 5);
            s.pile = (int)lround(1.5 + (PILE_MAX - 1.5) * p / 6);
            int eve = (tm.tm_mday == 24 && tm.tm_hour >= 18) || tm.tm_mday == 25;
            if (eve)
                s.flakes = s.flakes * 7 / 5;
            if (tm.tm_mday == 25)
                s.greet_year = tm.tm_year + 1900;
        } else if (p < 7) {                         /* Dec 26: the last flakes, melting */
            s.flakes = 8;
            s.pile = (int)lround(PILE_MAX - (PILE_MAX - 5) * (p - 6));
        } else {                                    /* Dec 27: melting away */
            s.flakes = 0;
            s.sleigh = 0;
            s.pile = (int)lround(5 * (8 - p));
        }
        if (s.pile < 0)
            s.pile = 0;
    } else if (theme_wants) {                       /* the theme's own snow, any day */
        s.on = s.sleigh = 1;
        s.flakes = 30;
        s.pile = 8;
    }
    if (s.flakes > MAX_FLAKES)
        s.flakes = MAX_FLAKES;
    return s;
}

static int paused(void)
{
    return covered || access(path_screen_off, F_OK) == 0 || file_says(path_saver, "on");
}

/* ---- the greeting ---------------------------------------------------------------------- */
static void greet(int year)
{
    char buf[16];
    FILE *f = fopen(path_greeted, "r");
    if (f) {
        int done = fgets(buf, sizeof buf, f) && atoi(buf) == year;
        fclose(f);
        if (done)
            return;
    }
    f = fopen(path_greeted, "w");
    if (!f)
        return;                                    /* can't remember it: better none than daily */
    fprintf(f, "%d\n", year);
    fclose(f);
    char *argv[] = {"notify-send", "-t", "10000", "-i", "starred", "Merry Christmas from Handtop", NULL};
    pid_t pid;
    if (posix_spawnp(&pid, "notify-send", NULL, NULL, argv, environ) == 0)
        waitpid(pid, NULL, WNOHANG);
}

/* ---- drawing --------------------------------------------------------------------------- */
static uint32_t argb(uint32_t rgb, int a)            /* premultiplied */
{
    uint32_t r = (rgb >> 16 & 0xff) * a / 255, g = (rgb >> 8 & 0xff) * a / 255, b = (rgb & 0xff) * a / 255;
    return (uint32_t)a << 24 | r << 16 | g << 8 | b;
}

static unsigned rnd_state = 12345;
static unsigned rnd(void) { rnd_state = rnd_state * 1103515245u + 12345u; return rnd_state >> 8; }
static float frand(float a, float b) { return a + (b - a) * (rnd() % 10000) / 10000.0f; }

static void clip_rect(struct rect *r)
{
    if (r->x < 0) { r->w += r->x; r->x = 0; }
    if (r->y < 0) { r->h += r->y; r->y = 0; }
    if (r->x + r->w > width) r->w = width - r->x;
    if (r->y + r->h > height) r->h = height - r->y;
    if (r->w < 0) r->w = 0;
    if (r->h < 0) r->h = 0;
}

static void put(uint32_t *px, int x, int y, uint32_t c)
{
    if (x >= 0 && x < width && y >= 0 && y < height)
        px[y * width + x] = c;
}

/* The pile: one height per column from two slow waves, seeded by the year so it keeps its
 * shape all season. Returns 1 when any column changed. */
static int make_pile(int target)
{
    time_t t = now_local();
    struct tm tm;
    localtime_r(&t, &tm);
    float a = (tm.tm_year % 7) * 0.9f, b = (tm.tm_year % 5) * 1.3f;
    int changed = 0;
    for (int x = 0; x < width && x < 4096; x++) {
        float f = 0.68f + 0.20f * sinf(x / (23.0f * scale) + a) + 0.12f * sinf(x / (7.3f * scale) + b);
        int h = (int)lroundf(target * scale * f);
        if (target > 0 && h < 1)
            h = 1;
        if (h != pile[x])
            pile[x] = h, changed = 1;
    }
    return changed;
}

static int pile_top(void)
{
    int m = 0;
    for (int x = 0; x < width && x < 4096; x++)
        if (pile[x] > m)
            m = pile[x];
    return m;
}

static void draw_pile_cols(uint32_t *px, int x0, int x1, int y0, int y1)
{
    for (int x = x0; x < x1; x++) {
        int h = x < 4096 ? pile[x] : 0;
        for (int y = y0; y < y1; y++) {
            int from_bottom = height - 1 - y;
            uint32_t c = 0;
            if (from_bottom < h)
                c = from_bottom == h - 1 ? argb(SNOW_TOP, 255) : from_bottom == 0 ? argb(SNOW_SHADE, 255)
                                                                 : argb(SNOW, 250);
            px[y * width + x] = c;
        }
    }
}

static void clear_rect(uint32_t *px, struct rect r)
{
    clip_rect(&r);
    int pile_from = height - pile_top();
    for (int y = r.y; y < r.y + r.h; y++)
        for (int x = r.x; x < r.x + r.w; x++)
            px[y * width + x] = 0;
    if (r.y + r.h > pile_from && r.w > 0)         /* a flake touched the pile's rows: redraw them */
        draw_pile_cols(px, r.x, r.x + r.w, r.y > pile_from ? r.y : pile_from, r.y + r.h);
}

static void spawn_flake(struct flake *f, int anywhere)
{
    f->size = rnd() % 5 < 2 ? 1 : 2;           /* mostly 2 px, some 1 px further away */
    f->x = frand(0, width);
    f->y = anywhere ? frand(-10, height * 0.9f) : frand(-24, -2);
    f->vy = frand(1.4f, 3.2f) * scale * (f->size == 2 ? 1.2f : 1);   /* px per frame: 14-38 px/s */
    f->phase = frand(0, 6.28f);
}

static struct rect flake_rect(const struct flake *f)
{
    int s = f->size * scale;
    int x = (int)lroundf(f->x + 2.5f * scale * sinf(f->phase + (float)anim_t * 0.9f));
    return (struct rect){ x, (int)lroundf(f->y), s, s };
}

static void draw_rect(uint32_t *px, struct rect r, uint32_t c)
{
    for (int y = r.y; y < r.y + r.h; y++)
        for (int x = r.x; x < r.x + r.w; x++)
            put(px, x, y, c);
}

static struct rect sleigh_rect(void)
{
    double k = sleigh_t / SLEIGH_SECONDS;
    int w = SLEIGH_W * scale, h = SLEIGH_H * scale;
    int x = (int)lround(-w - 2 * scale + (width + w + 4 * scale) * k);
    int y = (int)lround(height * (0.13 - 0.05 * k) + 2.0 * scale * sin(sleigh_t * 2.2));
    return (struct rect){ x - scale, y - scale, w + 2 * scale, h + 2 * scale };   /* with the rim */
}

static int sleigh_ink(int cx, int cy)
{
    return cx >= 0 && cy >= 0 && cx < SLEIGH_W && cy < SLEIGH_H && SLEIGH[cy][cx] != ' ' && SLEIGH[cy][cx];
}

static void draw_sleigh(uint32_t *px, struct rect r)
{
    int ox = r.x + scale, oy = r.y + scale;
    for (int cy = -1; cy <= SLEIGH_H; cy++)
        for (int cx = -1; cx <= SLEIGH_W; cx++) {
            uint32_t c = 0;
            if (sleigh_ink(cx, cy))
                c = strchr("rh", SLEIGH[cy][cx]) ? argb(NOSE, 255) : SLEIGH[cy][cx] == 'w' ? argb(POMPOM, 255)
                  : dark_theme ? argb(SLEIGH_MOON, 235) : argb(SLEIGH_INK, 225);
            else if (sleigh_ink(cx - 1, cy) || sleigh_ink(cx + 1, cy) || sleigh_ink(cx, cy - 1) || sleigh_ink(cx, cy + 1))
                c = dark_theme ? argb(SLEIGH_MOON_RIM, 90) : argb(SLEIGH_RIM, 70);
            if (c)
                draw_rect(px, (struct rect){ ox + cx * scale, oy + cy * scale, scale, scale }, c);
        }
}

/* Render the current frame into px, which holds what was drawn into it earlier (b). Returns the
 * rects drawn now in out[]. */
static int render(struct buffer *b, struct rect *out, int *pile_redrawn)
{
    uint32_t *px = b->px;
    *pile_redrawn = 0;
    if (b->pile_gen != pile_gen) {                  /* whole buffer: a new pile or a new buffer */
        memset(px, 0, (size_t)width * height * 4);
        draw_pile_cols(px, 0, width, 0, height);
        b->pile_gen = pile_gen;
        b->ndrawn = 0;
        *pile_redrawn = 1;
    }
    for (int i = 0; i < b->ndrawn; i++)
        clear_rect(px, b->drawn[i]);
    int n = 0;
    if (!paused())
        for (int i = 0; i < nflakes; i++) {
            struct rect r = flake_rect(&flakes[i]);
            int a = flakes[i].size == 2 ? 235 : 190;
            draw_rect(px, r, argb(SNOW, a));
            clip_rect(&r);
            out[n++] = r;
        }
    if (sleigh_t >= 0 && !paused()) {
        struct rect r = sleigh_rect();
        draw_sleigh(px, r);
        clip_rect(&r);
        out[n++] = r;
    }
    memcpy(b->drawn, out, n * sizeof *out);
    b->ndrawn = n;
    return n;
}

/* Move everything one frame on. */
static void step(double dt)
{
    anim_t += dt;
    for (int i = 0; i < nflakes; i++) {
        struct flake *f = &flakes[i];
        f->y += f->vy * (float)(dt / (FRAME_MS / 1000.0));
        int x = (int)f->x;
        int ground = height - (x >= 0 && x < width && x < 4096 ? pile[x] : 0);
        if (f->y + f->size * scale >= ground || f->y > height) {
            if (i >= want_flakes) {                 /* fewer wanted now: this one stops here */
                flakes[i] = flakes[--nflakes];
                i--;
                continue;
            }
            spawn_flake(f, 0);
        }
    }
    int first = nflakes == 0;                       /* starting: spread them over the screen */
    while (nflakes < want_flakes)
        spawn_flake(&flakes[nflakes++], first);
    if (sleigh_t >= 0) {
        sleigh_t += dt;
        if (sleigh_t > SLEIGH_SECONDS) {
            sleigh_t = -1;
            sleigh_at = anim_t + frand(20 * 60, 40 * 60);   /* the next one: 20-40 min of snow later */
        }
    } else if (sleigh_at >= 0 && anim_t >= sleigh_at) {
        sleigh_t = 0;
    }
}

/* ---- buffers --------------------------------------------------------------------------- */
static void buffer_release(void *data, struct wl_buffer *b) { ((struct buffer *)data)->busy = 0; }
static const struct wl_buffer_listener buffer_listener = { buffer_release };

static void free_buffers(void)
{
    for (int i = 0; i < 2; i++) {
        if (buffers[i].wl)
            wl_buffer_destroy(buffers[i].wl);
        buffers[i] = (struct buffer){0};
    }
    if (pool_data)
        munmap(pool_data, pool_size);
    pool_data = NULL;
}

static int make_buffers(void)
{
    free_buffers();
    int stride = width * 4;
    size_t size = (size_t)stride * height;
    int fd = memfd_create("handtop-seasonal", MFD_CLOEXEC);
    if (fd < 0 || ftruncate(fd, 2 * size) < 0)
        return -1;
    pool_data = mmap(NULL, 2 * size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (pool_data == MAP_FAILED) {
        pool_data = NULL;
        close(fd);
        return -1;
    }
    pool_size = 2 * size;
    struct wl_shm_pool *pool = wl_shm_create_pool(shm, fd, 2 * size);
    for (int i = 0; i < 2; i++) {
        buffers[i].wl = wl_shm_pool_create_buffer(pool, i * size, width, height, stride, WL_SHM_FORMAT_ARGB8888);
        buffers[i].px = (uint32_t *)pool_data + (size_t)i * width * height;
        wl_buffer_add_listener(buffers[i].wl, &buffer_listener, &buffers[i]);
    }
    wl_shm_pool_destroy(pool);
    close(fd);
    return 0;
}

static void frame(void)
{
    if (!configured)
        return;
    struct buffer *b = !buffers[0].busy ? &buffers[0] : !buffers[1].busy ? &buffers[1] : NULL;
    if (!b)
        return;                                    /* the compositor holds both: skip this frame */
    struct rect now[MAX_RECTS];
    int pile_redrawn, n = render(b, now, &pile_redrawn);
    wl_surface_attach(surface, b->wl, 0, 0);
    if (pile_redrawn) {
        wl_surface_damage_buffer(surface, 0, 0, width, height);
    } else {
        for (int i = 0; i < nlast; i++)            /* what the screen shows now, and the new frame */
            if (last_rects[i].w && last_rects[i].h)
                wl_surface_damage_buffer(surface, last_rects[i].x, last_rects[i].y, last_rects[i].w, last_rects[i].h);
        for (int i = 0; i < n; i++)
            if (now[i].w && now[i].h)
                wl_surface_damage_buffer(surface, now[i].x, now[i].y, now[i].w, now[i].h);
    }
    wl_surface_commit(surface);
    b->busy = 1;
    memcpy(last_rects, now, n * sizeof *now);
    nlast = n;
}

/* ---- the layer surface ----------------------------------------------------------------- */
static void hide(void)
{
    if (layer_surface)
        zwlr_layer_surface_v1_destroy(layer_surface);
    if (surface)
        wl_surface_destroy(surface);
    layer_surface = NULL;
    surface = NULL;
    configured = 0;
    nlast = 0;
    free_buffers();
}

static void ls_configure(void *data, struct zwlr_layer_surface_v1 *ls, uint32_t serial, uint32_t w, uint32_t h)
{
    zwlr_layer_surface_v1_ack_configure(ls, serial);
    if (!w || !h)
        return;
    if ((int)w != width || (int)h != height || !pool_data) {
        width = w > 4096 ? 4096 : w, height = h;
        int m = width < height ? width : height;
        scale = m >= 960 ? m / 480 : 1;
        if (make_buffers() < 0) {
            perror("handtop-seasonal: buffers");
            exit(1);
        }
        make_pile(pile_target);
        pile_gen++;
        for (int i = 0; i < nflakes; i++)
            spawn_flake(&flakes[i], 1);
    }
    configured = 1;
    frame();
}

static void ls_closed(void *data, struct zwlr_layer_surface_v1 *ls) { hide(); }
static const struct zwlr_layer_surface_v1_listener ls_listener = { ls_configure, ls_closed };

static void show(void)
{
    if (surface)
        return;
    surface = wl_compositor_create_surface(compositor);
    struct wl_region *none = wl_compositor_create_region(compositor);     /* input passes through */
    wl_surface_set_input_region(surface, none);
    wl_region_destroy(none);
    layer_surface = zwlr_layer_shell_v1_get_layer_surface(layer_shell, surface, NULL,
                        ZWLR_LAYER_SHELL_V1_LAYER_BOTTOM, "handtop-seasonal");
    zwlr_layer_surface_v1_set_size(layer_surface, 0, 0);
    zwlr_layer_surface_v1_set_anchor(layer_surface, ZWLR_LAYER_SURFACE_V1_ANCHOR_TOP |
        ZWLR_LAYER_SURFACE_V1_ANCHOR_BOTTOM | ZWLR_LAYER_SURFACE_V1_ANCHOR_LEFT | ZWLR_LAYER_SURFACE_V1_ANCHOR_RIGHT);
    zwlr_layer_surface_v1_set_exclusive_zone(layer_surface, 0);    /* keep clear of the taskbar */
    zwlr_layer_surface_v1_set_keyboard_interactivity(layer_surface, 0);
    zwlr_layer_surface_v1_add_listener(layer_surface, &ls_listener, NULL);
    wl_surface_commit(surface);
}

/* ---- windows: is one maximized or full screen? ----------------------------------------- */
#define MAX_TOPLEVELS 64
static struct { struct zwlr_foreign_toplevel_handle_v1 *h; int big, pending; } tops[MAX_TOPLEVELS];

static void recount(void)
{
    int c = 0;
    for (int i = 0; i < MAX_TOPLEVELS; i++)
        if (tops[i].h && tops[i].big)
            c = 1;
    covered = c;
}

static int top_index(struct zwlr_foreign_toplevel_handle_v1 *h)
{
    for (int i = 0; i < MAX_TOPLEVELS; i++)
        if (tops[i].h == h)
            return i;
    return -1;
}

static void t_title(void *d, struct zwlr_foreign_toplevel_handle_v1 *h, const char *s) {}
static void t_app_id(void *d, struct zwlr_foreign_toplevel_handle_v1 *h, const char *s) {}
static void t_enter(void *d, struct zwlr_foreign_toplevel_handle_v1 *h, struct wl_output *o) {}
static void t_leave(void *d, struct zwlr_foreign_toplevel_handle_v1 *h, struct wl_output *o) {}
static void t_parent(void *d, struct zwlr_foreign_toplevel_handle_v1 *h, struct zwlr_foreign_toplevel_handle_v1 *p) {}

static void t_state(void *d, struct zwlr_foreign_toplevel_handle_v1 *h, struct wl_array *state)
{
    int i = top_index(h);
    if (i < 0)
        return;
    int big = 0, minimized = 0;
    uint32_t *s;
    wl_array_for_each(s, state) {
        if (*s == ZWLR_FOREIGN_TOPLEVEL_HANDLE_V1_STATE_MAXIMIZED || *s == ZWLR_FOREIGN_TOPLEVEL_HANDLE_V1_STATE_FULLSCREEN)
            big = 1;
        if (*s == ZWLR_FOREIGN_TOPLEVEL_HANDLE_V1_STATE_MINIMIZED)
            minimized = 1;
    }
    tops[i].pending = big && !minimized;
}

static void t_done(void *d, struct zwlr_foreign_toplevel_handle_v1 *h)
{
    int i = top_index(h);
    if (i >= 0)
        tops[i].big = tops[i].pending;
    recount();
}

static void t_closed(void *d, struct zwlr_foreign_toplevel_handle_v1 *h)
{
    int i = top_index(h);
    if (i >= 0)
        tops[i].h = NULL, tops[i].big = 0;
    zwlr_foreign_toplevel_handle_v1_destroy(h);
    recount();
}

static const struct zwlr_foreign_toplevel_handle_v1_listener top_listener = {
    t_title, t_app_id, t_enter, t_leave, t_state, t_done, t_closed, t_parent,
};

static void m_toplevel(void *d, struct zwlr_foreign_toplevel_manager_v1 *m, struct zwlr_foreign_toplevel_handle_v1 *h)
{
    for (int i = 0; i < MAX_TOPLEVELS; i++)
        if (!tops[i].h) {
            tops[i].h = h, tops[i].big = tops[i].pending = 0;
            zwlr_foreign_toplevel_handle_v1_add_listener(h, &top_listener, NULL);
            return;
        }
    zwlr_foreign_toplevel_handle_v1_destroy(h);     /* more windows than we track: ignore it */
}

static void m_finished(void *d, struct zwlr_foreign_toplevel_manager_v1 *m) { toplevels = NULL; }
static const struct zwlr_foreign_toplevel_manager_v1_listener manager_listener = { m_toplevel, m_finished };

/* ---- globals --------------------------------------------------------------------------- */
static void reg_global(void *data, struct wl_registry *r, uint32_t name, const char *iface, uint32_t ver)
{
    if (!strcmp(iface, wl_output_interface.name)) {
        for (int i = 0; i < MAX_OUTPUTS; i++)
            if (!outputs[i]) {
                outputs[i] = name;
                break;
            }
        layout_changed = 1;
    } else if (!strcmp(iface, wl_compositor_interface.name))
        compositor = wl_registry_bind(r, name, &wl_compositor_interface, 4);
    else if (!strcmp(iface, wl_shm_interface.name))
        shm = wl_registry_bind(r, name, &wl_shm_interface, 1);
    else if (!strcmp(iface, zwlr_layer_shell_v1_interface.name))
        layer_shell = wl_registry_bind(r, name, &zwlr_layer_shell_v1_interface, 1);
    else if (!strcmp(iface, zwlr_foreign_toplevel_manager_v1_interface.name)) {
        toplevels = wl_registry_bind(r, name, &zwlr_foreign_toplevel_manager_v1_interface, ver < 3 ? ver : 3);
        zwlr_foreign_toplevel_manager_v1_add_listener(toplevels, &manager_listener, NULL);
    }
}
static void reg_remove(void *data, struct wl_registry *r, uint32_t name)
{
    for (int i = 0; i < MAX_OUTPUTS; i++)
        if (outputs[i] == name) {
            outputs[i] = 0;
            layout_changed = 1;
        }
}

/* The layout file rg35xxh-display writes after every layout change: a new one means new screens. */
static int layout_file_changed(void)
{
    static struct stat last;
    static int known;
    struct stat st;
    if (stat(path_layout, &st) != 0)
        memset(&st, 0, sizeof st);
    int changed = known && (st.st_ino != last.st_ino || st.st_mtim.tv_sec != last.st_mtim.tv_sec ||
                            st.st_mtim.tv_nsec != last.st_mtim.tv_nsec || st.st_size != last.st_size);
    last = st;
    known = 1;
    return changed;
}
static const struct wl_registry_listener reg_listener = { reg_global, reg_remove };

/* ---- main ------------------------------------------------------------------------------ */
static void paths_init(void)
{
    const char *home = getenv("HOME"), *state = getenv("XDG_STATE_HOME"), *config = getenv("XDG_CONFIG_HOME");
    const char *run = getenv("XDG_RUNTIME_DIR");
    char st[400], cf[400];
    snprintf(st, sizeof st, "%s", state && *state ? state : "");
    if (!*st)
        snprintf(st, sizeof st, "%s/.local/state", home ? home : "");
    snprintf(cf, sizeof cf, "%s", config && *config ? config : "");
    if (!*cf)
        snprintf(cf, sizeof cf, "%s/.config", home ? home : "");
    snprintf(path_theme, sizeof path_theme, "%s/rg35xxh/theme/theme.env", st);
    snprintf(path_greeted, sizeof path_greeted, "%s/rg35xxh/seasonal-greeted", st);
    snprintf(path_switch, sizeof path_switch, "%s/rg35xxh/seasonal", cf);
    snprintf(path_saver, sizeof path_saver, "%s/rg35xxh/battery-saver", cf);
    snprintf(path_screen_off, sizeof path_screen_off, "%s/rg35xxh-screen-off", run ? run : "/tmp");
    snprintf(path_layout, sizeof path_layout, "%s/rg35xxh-pointer-layout", run ? run : "/tmp");
}

static void clock_init(void)
{
    real_start = time(NULL);
    rnd_state = (unsigned)real_start ^ (unsigned)getpid();
    const char *fake = getenv("HANDTOP_SEASONAL_NOW");
    struct tm tm = {0};
    if (fake && sscanf(fake, "%d-%d-%d %d:%d", &tm.tm_year, &tm.tm_mon, &tm.tm_mday, &tm.tm_hour, &tm.tm_min) == 5) {
        tm.tm_year -= 1900, tm.tm_mon -= 1, tm.tm_isdst = -1;
        fake_start = mktime(&tm);
    }
    const char *sl = getenv("HANDTOP_SEASONAL_SLEIGH");
    sleigh_at = sl ? atof(sl) : frand(10 * 60, 25 * 60);       /* the first one after start */
}

/* Look at the clock and the switches; start, change or stop the show. Returns the season. */
static struct season update(void)
{
    struct season s = season_now();
    want_flakes = s.flakes;
    if (s.pile != pile_target) {
        pile_target = s.pile;
        if (width && make_pile(pile_target))
            pile_gen++;
    }
    if (!s.sleigh)
        sleigh_t = -1;
    if (s.greet_year && !dumping)
        greet(s.greet_year);
    return s;
}

static int dump(int argc, char **argv)
{
    if (argc < 6)
        return 2;
    dumping = 1;
    width = atoi(argv[3]), height = atoi(argv[4]);
    double seconds = atof(argv[5]);
    if (width <= 0 || height <= 0 || width > 4096 || height > 4096)
        return 2;
    int m = width < height ? width : height;
    scale = m >= 960 ? m / 480 : 1;
    struct season s = update();
    if (!s.on) {
        fprintf(stderr, "handtop-seasonal: nothing to show at that time\n");
        return 1;
    }
    make_pile(pile_target);
    static struct buffer b;
    b.px = calloc((size_t)width * height, 4);
    while (nflakes < want_flakes)
        spawn_flake(&flakes[nflakes++], 1);
    struct rect out[MAX_RECTS];
    int redrawn;
    for (double t = 0; t < seconds; t += FRAME_MS / 1000.0) {
        step(FRAME_MS / 1000.0);
        render(&b, out, &redrawn);
    }
    FILE *f = fopen(argv[2], "wb");
    if (!f)
        return 1;
    fprintf(f, "P6\n%d %d\n255\n", width, height);
    for (int i = 0; i < width * height; i++) {           /* over a grey wallpaper */
        uint32_t p = b.px[i], a = p >> 24;
        unsigned char rgb[3];
        for (int c = 0; c < 3; c++) {
            uint32_t v = p >> (16 - 8 * c) & 0xff;
            rgb[c] = (unsigned char)(v + 0x50 * (255 - a) / 255);
        }
        fwrite(rgb, 1, 3, f);
    }
    fclose(f);
    return 0;
}

int main(int argc, char **argv)
{
    paths_init();
    clock_init();
    if (argc > 1 && !strcmp(argv[1], "--dump"))
        return dump(argc, argv);

    display = wl_display_connect(NULL);
    if (!display) {
        fprintf(stderr, "handtop-seasonal: no Wayland display\n");
        return 1;
    }
    struct wl_registry *reg = wl_display_get_registry(display);
    wl_registry_add_listener(reg, &reg_listener, NULL);
    wl_display_roundtrip(display);
    if (!compositor || !shm || !layer_shell) {
        fprintf(stderr, "handtop-seasonal: compositor lacks wl_shm or wlr-layer-shell\n");
        return 1;
    }
    if (!toplevels)
        fprintf(stderr, "handtop-seasonal: no wlr-foreign-toplevel-management: won't pause for maximized windows\n");
    layout_changed = 0;                            /* the outputs at start are not a change */
    layout_file_changed();

    int tick = timerfd_create(CLOCK_MONOTONIC, TFD_CLOEXEC | TFD_NONBLOCK);     /* the clock, 1 s */
    int anim = timerfd_create(CLOCK_MONOTONIC, TFD_CLOEXEC | TFD_NONBLOCK);     /* frames */
    struct itimerspec second = { {1, 0}, {0, 1} };
    timerfd_settime(tick, 0, &second, NULL);
    struct pollfd pfd[3] = {
        { wl_display_get_fd(display), POLLIN, 0 }, { tick, POLLIN, 0 }, { anim, POLLIN, 0 },
    };
    double last = mono();
    int was_paused = -1;

    for (;;) {
        while (wl_display_prepare_read(display) != 0)
            wl_display_dispatch_pending(display);
        wl_display_flush(display);
        if (poll(pfd, 3, -1) < 0) {
            wl_display_cancel_read(display);
            if (errno == EINTR)
                continue;
            return 1;
        }
        if (pfd[0].revents & POLLIN) {
            if (wl_display_read_events(display) < 0)
                return 1;
        } else {
            wl_display_cancel_read(display);
        }
        if (pfd[0].revents & (POLLERR | POLLHUP))
            return 1;
        wl_display_dispatch_pending(display);

        uint64_t n;
        if (pfd[1].revents & POLLIN && read(tick, &n, sizeof n) == sizeof n) {
            if (layout_file_changed() || layout_changed) {
                layout_changed = 0;
                if (surface)
                    hide();                        /* shown again below, on the new layout */
            }
            struct season s = update();
            if (!s.on) {
                if (surface)
                    hide();
                nflakes = 0;
            } else {
                show();
                if (configured && pile_gen != buffers[0].pile_gen && !animating)
                    frame();                       /* the pile grew while paused */
            }
            int p = paused();
            int run = s.on && !p && (want_flakes > 0 || nflakes > 0 || sleigh_t >= 0 || s.sleigh);
            if (run != animating) {
                struct itimerspec t = { {0, FRAME_MS * 1000000L}, {0, run ? FRAME_MS * 1000000L : 0} };
                if (!run)
                    t.it_interval.tv_nsec = 0;
                timerfd_settime(anim, 0, &t, NULL);
                animating = run;
                last = mono();
            }
            if (s.on && p != was_paused && configured)
                frame();                           /* pausing: the flakes go, the pile stays */
            was_paused = p;
        }
        if (pfd[2].revents & POLLIN && read(anim, &n, sizeof n) == sizeof n && configured) {
            double t = mono(), dt = t - last;
            last = t;
            if (dt > 0.5)
                dt = FRAME_MS / 1000.0;            /* after a stall (sleep): no big jump */
            step(dt);
            frame();
        }
    }
}
