// tuxcross-overlay FRAME [OUTPUT]
// Shows one static image centred on a monitor, above fullscreen windows and
// transparent to input. It commits a frame once, then sleeps in poll().
// SIGHUP reloads FRAME. FRAME is: u32 width, u32 height, premultiplied ARGB32.
#define _GNU_SOURCE
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/signalfd.h>
#include <unistd.h>
#include <wayland-client.h>
#include "layer-shell.h"

static struct wl_compositor *compositor;
static struct wl_shm *shm;
static struct zwlr_layer_shell_v1 *shell;
static struct wl_output *output;
static struct wl_surface *surface;
static struct zwlr_layer_surface_v1 *layer;
static struct wl_buffer *pending;
static uint32_t width, height;
static const char *frame_path, *output_name;

static void die(const char *msg) {
    fprintf(stderr, "%s\n", msg);
    exit(1);
}

static void buffer_release(void *data, struct wl_buffer *buffer) {
    wl_buffer_destroy(buffer);
}
static const struct wl_buffer_listener buffer_listener = {buffer_release};

// Returns NULL if the frame is missing or malformed.
static struct wl_buffer *load_frame(uint32_t *w, uint32_t *h) {
    struct wl_buffer *buffer = NULL;
    uint32_t size[2];
    int fd = -1;
    FILE *f = fopen(frame_path, "rb");
    if (!f) return NULL;
    if (fread(size, sizeof size, 1, f) != 1) goto out;
    if (!size[0] || !size[1] || size[0] > 4096 || size[1] > 4096) goto out;

    size_t len = (size_t)size[0] * size[1] * 4;
    fd = memfd_create("tuxcross", MFD_CLOEXEC);
    if (fd < 0 || ftruncate(fd, len) < 0) goto out;
    void *px = mmap(NULL, len, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (px == MAP_FAILED) goto out;
    size_t got = fread(px, 1, len, f);
    munmap(px, len);
    if (got != len) goto out;

    struct wl_shm_pool *pool = wl_shm_create_pool(shm, fd, len);
    buffer = wl_shm_pool_create_buffer(pool, 0, size[0], size[1], size[0] * 4,
                                       WL_SHM_FORMAT_ARGB8888);
    wl_shm_pool_destroy(pool);
    wl_buffer_add_listener(buffer, &buffer_listener, NULL);
    *w = size[0];
    *h = size[1];
out:
    if (fd >= 0) close(fd);
    fclose(f);
    return buffer;
}

static void present(void) {
    if (!pending) return;
    wl_surface_attach(surface, pending, 0, 0);
    wl_surface_damage_buffer(surface, 0, 0, width, height);
    wl_surface_commit(surface);
    pending = NULL;
}

static void reload(void) {
    uint32_t w, h;
    struct wl_buffer *next = load_frame(&w, &h);
    if (!next) return;
    if (pending) wl_buffer_destroy(pending);
    pending = next;
    if (w == width && h == height) {
        present();
        return;
    }
    width = w;
    height = h;
    zwlr_layer_surface_v1_set_size(layer, w, h);
    wl_surface_commit(surface); // configure event presents the new buffer
}

static void layer_configure(void *data, struct zwlr_layer_surface_v1 *l,
                            uint32_t serial, uint32_t w, uint32_t h) {
    zwlr_layer_surface_v1_ack_configure(l, serial);
    present();
}
// shortcut: exits when its monitor is unplugged, re-create it if that gets annoying
static void layer_closed(void *data, struct zwlr_layer_surface_v1 *l) { exit(0); }
static const struct zwlr_layer_surface_v1_listener layer_listener = {
    layer_configure, layer_closed};

static void out_geometry(void *d, struct wl_output *o, int32_t x, int32_t y, int32_t pw,
                         int32_t ph, int32_t sub, const char *make, const char *model,
                         int32_t transform) {}
static void out_mode(void *d, struct wl_output *o, uint32_t flags, int32_t w, int32_t h,
                     int32_t refresh) {}
static void out_done(void *d, struct wl_output *o) {}
static void out_scale(void *d, struct wl_output *o, int32_t scale) {}
static void out_name(void *d, struct wl_output *o, const char *name) {
    if (output_name && !strcmp(name, output_name)) output = o;
}
static void out_description(void *d, struct wl_output *o, const char *text) {}
static const struct wl_output_listener output_listener = {
    out_geometry, out_mode, out_done, out_scale, out_name, out_description};

static void global_add(void *data, struct wl_registry *reg, uint32_t id,
                       const char *iface, uint32_t version) {
    if (!strcmp(iface, wl_compositor_interface.name) && version >= 4)
        compositor = wl_registry_bind(reg, id, &wl_compositor_interface, 4);
    else if (!strcmp(iface, wl_shm_interface.name))
        shm = wl_registry_bind(reg, id, &wl_shm_interface, 1);
    else if (!strcmp(iface, zwlr_layer_shell_v1_interface.name))
        shell = wl_registry_bind(reg, id, &zwlr_layer_shell_v1_interface, 1);
    else if (!strcmp(iface, wl_output_interface.name) && version >= 4)
        wl_output_add_listener(wl_registry_bind(reg, id, &wl_output_interface, 4),
                               &output_listener, NULL);
}
static void global_remove(void *data, struct wl_registry *reg, uint32_t id) {}
static const struct wl_registry_listener registry_listener = {global_add, global_remove};

int main(int argc, char **argv) {
    sigset_t hup;
    sigemptyset(&hup);
    sigaddset(&hup, SIGHUP);
    sigprocmask(SIG_BLOCK, &hup, NULL);
    int sigfd = signalfd(-1, &hup, SFD_CLOEXEC);

    if (argc < 2) die("usage: tuxcross-overlay FRAME [OUTPUT]");
    frame_path = argv[1];
    output_name = argc > 2 ? argv[2] : NULL;

    struct wl_display *display = wl_display_connect(NULL);
    if (!display) die("Tuxcross needs a Wayland session.");
    wl_registry_add_listener(wl_display_get_registry(display), &registry_listener, NULL);
    wl_display_roundtrip(display); // globals
    wl_display_roundtrip(display); // output names
    if (!shell) die("This desktop has no layer-shell support (GNOME does not).");
    if (!compositor || !shm) die("Wayland compositor is too old.");

    pending = load_frame(&width, &height);
    if (!pending) die("Cannot read the crosshair image.");

    surface = wl_compositor_create_surface(compositor);
    struct wl_region *empty = wl_compositor_create_region(compositor);
    wl_surface_set_input_region(surface, empty);
    wl_region_destroy(empty);

    // No anchors centres the surface; zone -1 ignores panels when centring.
    layer = zwlr_layer_shell_v1_get_layer_surface(
        shell, surface, output, ZWLR_LAYER_SHELL_V1_LAYER_OVERLAY, "tuxcross");
    zwlr_layer_surface_v1_add_listener(layer, &layer_listener, NULL);
    zwlr_layer_surface_v1_set_size(layer, width, height);
    zwlr_layer_surface_v1_set_exclusive_zone(layer, -1);
    wl_surface_commit(surface);

    struct pollfd fds[2] = {{wl_display_get_fd(display), POLLIN, 0}, {sigfd, POLLIN, 0}};
    for (;;) {
        if (wl_display_dispatch_pending(display) < 0) return 1;
        wl_display_flush(display);
        if (poll(fds, 2, -1) < 0) continue;
        if (fds[0].revents && wl_display_dispatch(display) < 0) return 1;
        if (fds[1].revents) {
            struct signalfd_siginfo info;
            if (read(sigfd, &info, sizeof info) == sizeof info) reload();
        }
    }
}
