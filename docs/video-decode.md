# Hardware Video Decoding

## Status

**Working.** The Cedrus VPU decodes H.264, HEVC (8- and 10-bit), MPEG-2, VP8
and VP9 (8- and 10-bit) in the system FFmpeg and mpv, zero-copy by default, and
in Chromium and VLC through VA-API. Moonlight already did (it links its own
patched FFmpeg) for the codecs it ships hwaccels for.

Debian trixie's FFmpeg 7.1 ships only the mainline `drm` hwaccel, which does
not work against Cedrus here, so `build/ffmpeg/build.sh` cross-builds
**the FFmpeg release Debian ships (`FFMPEG_VERSION` in `build/config.sh`, 7.1.6 as of v0.6.2) with Kwiboo's V4L2 Request API
patchset** (the same code Moonlight embeds) and installs it as Debian-named packages in place of Debian's (see [Packages](#packages)). It
registers the `v4l2request` hwdevice with the
`h264/hevc/av1/vp8/vp9/mpeg2video_v4l2request` hwaccels and, with
`build/patches/ffmpeg-v4l2request-drm.patch`, the same decoders again under the
`drm` hwdevice — which is what makes zero-copy work with a stock mpv (see
*Zero-copy*).

mpv only tries hardware for the codecs on its whitelist, which by default
leaves MPEG-2, VP8 and VP9 on the CPU, so `/etc/mpv/mpv.conf` sets
`hwdec-codecs=h264,hevc,mpeg2video,vp8,vp9` (the option replaces the default
list). All the formats this kernel's Cedrus decodes reach the VPU: MPEG-2 1080i
drops from 88.8 % to 45.6 % CPU and VP8 720p from 92.1 % to 48.1 %, at the same
fps; VP9 is in the section below. AV1 is deliberately absent: this kernel's
Cedrus has no decoder for it and mpv's attempt fails per frame, so it decodes in
software right away (dav1d, which this build enables).

On the device (kernel 7.2.0, `tools/check-video-decode.sh`):

```
$ ffmpeg -hwaccel v4l2request -i <540p HEVC episode, 23:55> -f null -
[AVHWFramesContext] Using V4L2 media driver cedrus (7.2.0) for S265
frame=34405 fps=108 ... speed=4.5x          # whole episode, 0 decode errors, exit 0
```

### VP9 (8- and 10-bit)

The H616/H700 video engine also has a VP9 decoder, in the same slot as H.265
(the SoC has no separate VP9 block). Mainline cedrus has no backend for it, so
the image carries Jernej Skrabec's out-of-tree series from LibreELEC's
Allwinner patch set, a snapshot of their master at `f59641e` (2026-11-01)
taken 2026-11-02 (`0438` added 2026-11-05), plus the `v4l2-vp9` helper module it needs, which ROCKNIX
does not ship (files, provenance and what is deliberately left out:
`build/kernel/libreelec/README.md`). `build/06b-cedrus.sh` applies the series
with `--fuzz=0`, builds `sunxi-cedrus.ko` and `v4l2-vp9.ko`, checks both sets
of symbol versions against ROCKNIX's modules and installs them.

Verified on the device, 10 frames per clip against a software decode in the
matching format: VP9 profile 0 (8-bit) is **bit-identical** at 416x234, 720p,
854x480, 1282x720, 1366x768, 1080p and 4K, and profile 2 (10-bit) at every
width tested since `0438` (2026-11-05): 352x234, 384x216, 416x234, 416x240,
480x234, 544x234, 720p, 1282x720, 1410x792 and 1080p (HEVC Main10 at
854x480, 720p and 1282x720 too). `tools/check-video-decode.sh`
compares 10 VPU frames against software in NV12 or P010 and fails below 35 dB;
it generates a 416-wide clip when there is none, because that width is the
regression case for the stride fix below.

Paced 1080p24 playback, 30 s per run, whole-mpv CPU as a share of one core:

| path | CPU |
|---|---|
| shipped config (`vo=dmabuf-wayland`, zero-copy) | 11 % |
| zero-copy (`--hwdec=drm`), `vo=gpu --profile=fast` | 21 % |
| copy (`--hwdec=v4l2request-copy`), `vo=gpu` | 106 % |
| software, `vo=gpu` | 107 % |

720p is 9 % (8- and 10-bit), 4K (3840x2160, also bit-exact) 13 %, all
zero-copy. A 5-minute soak of paced 1080p24 showed 12 % average CPU, 60/60
samples alive, flat `CmaFree` and RSS, and no decoder errors. Zero-copy is what
makes VP9 cheap; the copy path downloads every frame and costs what software
does. `--hwdec=v4l2request` is a copy spelling that falls back to software for
VP9; `--hwdec=drm` is the zero-copy name, and `vp9` is in `hwdec-codecs` so mpv
tries it at all.

Two layout fixes matter here:

- **Reference stride and 10-bit layout** (`0438`, Jernej's, rebased). The
  backend first kept the vendor's `SCALE1_STRIDE_ALIGN(1)`, the value for the
  16-byte stride cedrus used before `0002-cedrus-64-byte-stride.patch` made the
  capture stride 64-byte aligned, so the engine read reference pictures back
  with a 16-byte aligned stride: key frames decoded and every inter frame was
  garbage at 416/854/1366 (our `0900` fixed that from v0.3.7's PR on). The
  hidden 8-bit reconstruction surface behind 10-bit (P010) output still had a
  16-byte stride, which left 10-bit at some widths close but not exact, HEVC
  Main10 at 1282 wide at 18 dB, and the 2-bit plane under-allocated at widths
  128k+1 to 128k+3 (found by stockmind, issue #8; our `0902` in v0.3.7).
  `build/kernel/libreelec/0438-media-cedrus-10-bit-and-vp9-recon-layout.patch`
  programs the reference stride alignment as 64 bytes, gives the hidden surface
  a 64-byte stride and a 1 KiB-aligned start, and uses one 2-bit plane stride
  for allocation and hardware; it replaces `0900` and `0902`.
- **Capture padding.** The driver rounds the capture height up to 16 lines
  (1088 for 1080), because the engine writes the reconstruct surface in 16-line
  blocks and chroma has to sit where the hardware puts it. mpv and ffmpeg crop
  to the coded size; Chromium's VA-API path sizes its surfaces from the format,
  so up to 15 padding rows can be shown, and stale chroma showed as a thin
  green/magenta line.
  `build/kernel/libreelec/0901-cedrus-clear-padding-all-codecs.patch` clears
  those rows with neutral chroma for the supported linear 4:2:0 layouts (about
  23 KB per frame), for every codec. Reporting the coded height instead is not
  an option: chroma would land at `bpl*coded_h` while the engine writes it at
  `bpl*ALIGN(coded_h,16)`, and heights that are not a multiple of 16 hang the
  engine (the decode never completes and the process cannot be killed).

Known limits:

- VP9 10-bit 4K does not start ("Cannot allocate memory"): with P010 output each
  capture buffer holds the visible P010 picture, the hidden 8-bit
  reconstruction and the 2-bit plane (about 40 MB at 4K), and the decoder's
  buffer set does not fit in `cma=256M`. 10-bit 1080p and 8-bit 4K work.
- Chromium can show the padding rows described above until the compositor
  crops them; mpv and ffmpeg do not.

YouTube in Chromium goes through the enhanced-h264ify policy described in the
VA-API section above, which caps it at H.264 (1080p) on the VPU. This backend is
not wired into that path: one policy for the browser is easier to keep working
than a second extension arguing with it, and 1080p is well past what a 640x480
panel shows. VP9 here serves local files, other sites, and clients that take the
codec as it comes (mpv, ffmpeg, VLC).

### Throughput

Zero-copy (`--hwdec=drm`) hands the decoder's dmabufs straight to the VO's DRM
PRIME interop; the copy variants download every frame to system memory for the
VO to upload again, which halves decode throughput at 1080p. The *renderer* is
the other half of the problem: with the default (high-quality) scaler the
`gpu` VO manages 23 fps at 1080p HEVC — a bilinear scaler (`--profile=fast`)
removes that limit.

120 frames, `vo=gpu --profile=fast`, on the device (mpv 0.40; the software
column is `--hwdec=no` on the patched build, whose software path is the same
decoders Debian ships):

| 120 frames, `vo=gpu --profile=fast` | software | `hwdec=drm` (zero-copy) |
|---|---|---|
| 540p HEVC | 35.9 fps, 120 % CPU | 36.7 fps, 69 % CPU |
| 1080p HEVC | 30.3 fps, 266 % CPU | 36.1 fps, 75 % CPU |
| 1080p H.264 | 29.0 fps, 271 % CPU | 35.5 fps, 76 % CPU |

CPU is `(user+sys)/wall` for the whole process; the saving is the point —
roughly 3.5 CPUs at 1080p, whichever codec. The fps column saturates near
36 fps because the `vo=gpu`/panfrost path, not the decoder, is the limit, so
the gain is headroom (audio, subtitles, the desktop, thermals), not raw decode
rate. Ten-second playback runs of 540p/1080p HEVC and 1080p H.264 with
`vo=gpu --profile=fast` drop 0 frames; the copy path at 1080p drops 149.

`overlay/etc/mpv/mpv.conf` ships `hwdec=auto-safe` (zero-copy first, the copy
variants behind it, software last), `profile=fast` and `vo=dmabuf-wayland,gpu`.
dmabuf-wayland hands the decoder's dmabufs to the compositor; `gpu` goes through
libplacebo and costs about twice the CPU (paced 1080p24 VP9: 11 % of one core
against 21 %, software 107 %). Subtitles and OSD render on dmabuf-wayland
(verified with screenshots), so the cheaper VO comes first and `gpu` is the
fallback.

dmabuf-wayland only accepts dmabuf frames, and mpv moves to the next VO only
when one fails to initialise, not when it rejects frames later: a
software-decoded file (AV1) would play audio with no picture.
`overlay/etc/mpv/scripts/vo-by-codec.lua` sets `vo=gpu` for anything outside
`hwdec-codecs`, from an `on_preloaded` hook so the choice happens before the
decoder opens (switching later reopens it mid-stream and breaks software
codecs). It only does that when the configured VO is the shipped
`dmabuf-wayland,gpu`; an explicit `--vo=` is left alone. The trade-off is one
extra script and a codec-keyed choice; a whitelisted codec that the VPU rejects
at runtime still falls back to software and lands on dmabuf-wayland, which is
the case to fix if one shows up.

### The blue video: the driver's stride

Zero-copy rendered a **flat blue rectangle** for every stream whose width is
not a multiple of 64 pixels. The decoder produced correct frames, but panfrost
refused the dmabuf import (`rejecting image due to unsupported offset or
stride alignment`) and the VO kept its clear colour: Mali (this SoC has a
Mali-G31) only imports linear surfaces whose stride *and* plane offsets are
64-byte aligned, and the Cedrus driver aligned the decoded picture to **16**
bytes — a multiple of 64 only when the width is.

The VPU's framebuffer line stride is programmable (`VE_PRIMARY_FB_LINE_STRIDE`),
so `build/kernel/0002-cedrus-64-byte-stride.patch` aligns the capture stride
to 64 bytes and programs the register from the negotiated `bytesperline`. With
it, 416, 544, 720, 854 and 1366 wide import without a single Mesa rejection,
and the picture matches the software-decoded frame (88 dB PSNR, the difference
being the OSD clock).

### Caveat: the software path is unstable

`--hwdec=no` with a GPU VO segfaults intermittently — 3 of 5 runs of a 12 s
playback — and it is not caused by the patched FFmpeg: the same loop crashes
1/5 with Debian's stock libavcodec, and `gdb` puts the fault in Mesa's
panfrost driver. That is why `hwdec=auto-safe` puts zero-copy first.

## Zero-copy

The decoder was never the problem: FFmpeg's V4L2 request-API code already
produces `AV_PIX_FMT_DRM_PRIME` dmabufs, exactly what a VO's DRM PRIME interop
consumes. The problem was the *device type the decoders were registered under* —
only `AV_HWDEVICE_TYPE_V4L2REQUEST`, while this device's only interop
(`drmprime`, reachable from `vo=gpu` through EGL and from `vo=dmabuf-wayland`)
declares `AV_HWDEVICE_TYPE_DRM`, and mpv hands out interop function tables for
cuda/d3d11/dxva2/vaapi/vdpau/drmprime only. So `--hwdec=v4l2request` never
received frames it could render and fell back to software.

The interop is indifferent to where the dmabuf came from: `hwdec_drmprime.c`
only duplicates the frame's object fds and imports them with
`EGL_EXT_image_dma_buf_import` / `GL_EXT_EGL_image_storage`, so the device mpv
created for the interop does not have to be the same type as the decoder's.

### The patch: `build/patches/ffmpeg-v4l2request-drm.patch`

Applied by `build/ffmpeg/build.sh` right after Kwiboo's patchset.
Three parts:

1. `libavcodec/hwconfig.h` gains `HWACCEL_DRM_V4L2REQUEST(codec)`: the same
   `ff_<codec>_v4l2request_hwaccel`, registered a second time with
   `AV_PIX_FMT_DRM_PRIME` but under `AV_HWDEVICE_TYPE_DRM`.
2. `libavcodec/v4l2_request.c` (`ff_v4l2_request_init()`) swaps in a real
   `AV_HWDEVICE_TYPE_V4L2REQUEST` device when the caller supplied a `drm` one:
   the decoder needs a device of its own type, and the device's hw_type is what
   decides what `av_hwframe_ctx_alloc()` produces.
3. `libavcodec/decode.c` (`ff_get_format()`) picks the hw config whose **device
   type matches the supplied device context** instead of the first config with
   a matching pixel format. Without this the first `DRM_PRIME` match — the
   `v4l2request`-typed entry — is chosen, `hwaccel_init()` rejects the DRM
   device (`does not match the type of the provided device context`) and mpv
   falls back.

Consequence: **stock Debian mpv** — no mpv rebuild anywhere in the image build —
offers `drm` and `drm-copy` in addition to `v4l2request`/`v4l2request-copy`, and
zero-copy renders:

```
$ mpv --hwdec=drm --vo=gpu -v <540p HEVC>
[vo/gpu/drmprime] Using EGL dmabuf interop via GL_EXT_EGL_image_storage
[vd] Using hardware decoding (drm).
```

The system FFmpeg CLI reaches the same decoder through the same device type.
The node has to be given explicitly — the default `drm` device selection does
not work on this SoC (`Device creation failed: -14`):

```
$ ffmpeg -hwaccel drm -hwaccel_device /dev/dri/renderD128 -i in.mp4 -f null -
```

`--hwdec=drm` also works under `--vo=dmabuf-wayland`, the fastest combination
measured (62 fps at 1080p HEVC, 50 fps at 1080p H.264, 0 dropped frames over
10 s in both; that VO used to be video only, but subtitles and OSD were verified
on it and it is now first in the list).

### Why the FFmpeg side

- One FFmpeg patch, so *every* consumer of `AV_PIX_FMT_DRM_PRIME` gains it:
  stock mpv, the `ffmpeg` CLI, anything else a user installs. Patching mpv
  instead would fix mpv only, and would need a distribution package rebuild.
- All four spellings keep working — `v4l2request`, `v4l2request-copy`, `drm`,
  `drm-copy` — so existing configurations are not invalidated and the copy path
  remains available as a fallback.

Nothing here needs a newer FFmpeg or a newer mpv, and Moonlight is unaffected:
it embeds its own FFmpeg and never goes through mpv. The `ff_get_format` change
also looks like an upstream FFmpeg fix; it is kept as a local patch until that
is settled upstream.

## VA-API: Chromium and VLC on the VPU

FFmpeg's `v4l2request` hwaccels serve mpv, ffplay and the `ffmpeg` CLI. Browsers
and VLC do not use FFmpeg's decoding API at all: they speak **VA-API**. Nothing
in Debian's VA-API stack reaches the stateless V4L2 request API, so those two
decode on the CPU until something bridges them.

`libva-v4l2_request` is that bridge — a VA-API *driver* that talks to the
kernel's V4L2 request API directly (so it is independent of the FFmpeg build
above; one can be updated without the other).

What ships:

- `build/04e-va-api.sh` → `tools/build-va-v4l2request.sh --ship` builds
  `sofus13/libva-v4l2_request`, pinned to `f54d8d2` (master, "one CAPTURE buffer
  per surface, queued with `V4L2_MEMORY_DMABUF`"), and installs
  `v4l2_request_drv_video.so` into `/usr/lib/aarch64-linux-gnu/dri/`.
  Upstream after the pin (reviewed 2026-11-02, up to `0e54d31`, "Bump version
  to 2.0"): six commits, none touching decoding. The project is renamed
  `asahi-va-driver` (Apple Silicon focus), the module to `asahi_drv_video.so`
  and the vendor string follows; the build type moves to `release`. Not taken:
  it gains nothing here and the rename would break
  `LIBVA_DRIVER_NAME=v4l2_request`. Waived in `build/upstreams.conf`, so the
  drift check reports the next upstream commit again. If a later update is
  taken: install the module under the old name (or change the session's
  `LIBVA_DRIVER_NAME`), re-check the fixes patch, re-test Chromium and VLC.
  Reviewed again 2026-11-18, up to `60e1558`: decoding changed once, in
  `60e1558` ("surface: give each surface a mutex": a second
  `v4l2r_surface_prepare` on the same surface could `mmap` a dmabuf fd that
  wasn't set yet). That fix is backported as
  `build/patches/libva-v4l2-request-surface-mutex.patch`; the vpp rework
  (Apple's scaler) and the dropped HEVC checks (a downstream Rockchip control)
  are not taken.
- `build/patches/libva-v4l2-request-fixes.patch`, three fixes:
  1. **single-planar support** — master dropped it in `4cb4bde` because its
     author's SoCs are multiplanar; cedrus exposes `V4L2_CAP_VIDEO_M2M` only, so
     master answers `no V4L2 Request API decoder found`. (The alternative,
     converting cedrus to multiplanar, is a ~300–400 line change to a shared
     kernel interface and would have to be re-validated for every consumer.)
  2. **`vaAcquireBufferHandle()`** was a stub; VLC 3 probes its dmabuf path with
     it before accepting the GL converter and otherwise falls back to software
     without an error.
  3. **NV12/P010 exported as one plane per layer** even when the client passes
     `flags = 0`: VLC 3 rejects a composite layer, which shows as a flat green
     window.
- `LIBVA_DRIVER_NAME=v4l2_request` in `/etc/profile.d/zz-rg35xxh-session.sh`.
  libva has no usable default driver on arm64, so a client only finds this one
  when asked by name; exporting it at session start means every app launched
  from the desktop inherits it. This does change a default: Chromium's VA-API
  decoder now finds a driver, so it decodes on the VPU with no flags. mpv is
  affected too: with this driver present `hwdec=auto-safe` lands on `vaapi`
  rather than `drm` for H.264 and HEVC (same zero-copy dmabuf path, no
  dropped frames measured). `--hwdec=drm` still works, and a client that wants
  a different VA driver can override the variable for itself.

Enabling it in an app:

- **Chromium** needs nothing beyond the session variable.
- **YouTube in Chromium**: YouTube sends VP9 or AV1 to any browser that says it
  can play them. AV1 has no decoder on this SoC at all, and VP9 is only decodable
  through the out-of-tree backend this image carries; Chromium is kept on H.264
  on purpose (see *VP9*), so the browser does not depend on either. The image force-installs
  [enhanced-h264ify](https://github.com/alextrv/enhanced-h264ify)
  (`omkfmpieigblcllmkgbflkikinpkodlk`, in
  `/etc/chromium/policies/managed/extensions.json`). On YouTube pages it makes
  `MediaSource.isTypeSupported()` / `canPlayType()` answer "no" for VP8, VP9
  and AV1, so YouTube falls back to H.264 (avc1, up to 1080p) and Chromium
  decodes it on the VPU. Its defaults are what we want (VP8/VP9/AV1 blocked,
  H.264 and 60 fps allowed), so no settings are shipped; users can change them
  from the extension's toolbar button. Downloaded from the Chrome Web Store on
  first launch, like uBlock Origin Lite.
  - **Recommended quality: 480p.** The screen is 640×480, so higher shows
    nothing more, and the cost grows with resolution even though the VPU does
    all the decoding (Chromium scales and copies the bigger frames). Measured
    on the device (DDR4, 2026-11-02; YouTube, H.264 via VaapiVideoDecoder; VPU
    about 30 frames/s in all three, from the video engine's interrupt count):

    | YouTube quality | Chromium CPU (all processes, % of one core) | CPU idle | Dropped frames |
    |---|---|---|---|
    | 480p | ~140–210 % (the high end while the page loads) | 35 % | none seen |
    | 720p | ~140 % | 57 % | none seen |
    | 1080p | ~200–240 % | 24–34 % | a few, slowly adding up |

    At 1080p the video engine's memory (CMA, 256 MB) is down to about 30 MB
    free, so two 1080p streams, or 1080p next to Moonlight, may not fit.
  - Why not AV1 or VP9 on the GPU or CPU: the Mali-G31 has no video decoder and
    AV1 does not split well over shader cores; dav1d on the four A53s manages
    480p at best, with most of the CPU.
  - Rejected for now: our own ~10-line extension (no third-party code, works
    offline, but we would have to follow YouTube's changes ourselves), and
    mpv + yt-dlp (lightest on the CPU, but no YouTube page, and yt-dlp needs
    frequent updates). enhanced-h264ify's last release is 2.2.1 (May 2024); if
    YouTube breaks it, the own-extension route is the fallback.
- **VLC** is not installed by the image; `apt install vlc` and run it. It needs
  XWayland (`DISPLAY=:0`) because VLC 3's Wayland window modules predate stable
  xdg-shell, which labwc does not offer.

Verifying (device):

- `DEVICE=user@host tools/test-va-v4l2request.sh install|info` pushes a freshly
  built driver and checks the profiles (or run `vainfo` by hand with
  `LIBVA_DRIVER_NAME=v4l2_request` and look for the H264/HEVC VLD profiles).
- VLC logs `Using v4l2-request for hardware decoding` and
  `libva-v4l2request: decoding h264 via /dev/video0 [cedrus]`.

### Performance: hardware vs software, VLC vs mpv

The same 1080p24 H.264 file, 12 s sampled after the first 7 s, on the panel
(640×480), so only the decode and its upload differ. CPU is the process tree
over that window, one core = 100 %; the VPU is a separate block and does not
appear in it.

| player | decode | display | CPU (one core) | RAM |
|---|---|---|---|---|
| VLC `--avcodec-hw=vaapi` | **VPU (VA-API)** | dmabuf → EGL, zero-copy | **11 %** | 142 MB |
| mpv `--hwdec=drm` (shipped default) | **VPU (FFmpeg)** | dmabuf → GL, zero-copy | **18 %** | 129 MB |
| Chromium + this driver | **VPU (VA-API)** | dmabuf → GL | 154–174 % | ~1.0 GB |
| VLC `--vout=xcb_x11` | VPU, copied to RAM | VAOP → I420 | 93 % | 85 MB |
| mpv `--hwdec=v4l2request-copy` | VPU, copied to RAM | CPU download | 114 % | 144 MB |
| Chromium, no driver | CPU | — | 251–260 % | 0.9–1.1 GB |
| mpv `--hwdec=no` | CPU | — | 152 % | 186 MB |
| VLC `--avcodec-hw=none` | CPU | — | 227 % | 241 MB |

HEVC, same file size: VLC zero-copy 22 % against 207 % software; mpv zero-copy
about 75 % at 36 fps against ~266 % software.

What the label says:

- **Hardware is 8–20× cheaper in CPU, not faster.** Decode-only `ffmpeg` is
  slower on the VPU than on the CPU (27 vs 57 fps); the win is the CPU time,
  which buys real-time playback with subtitles and thermal headroom.
- **VLC is the lightest of the three** (11 %), because its GL surface does
  less than mpv's `vo=gpu`; mpv is still the better player (subtitle handling,
  OSD, no XWayland).
- **Copy paths sit in between**: 93–114 %, i.e. still half of software, and
  they need no dmabuf interop — useful to tell "the driver is fine, the import
  is not" apart from "the decode is not happening".
- **Chromium is the odd one out**: its own layout/compositing dominates, so
  the VPU removes the decode but the browser stays heavy.
- A flat green or blue picture is not a decode failure: see "The blue video"
  above — the decoder is engaged while it happens, which is why "hwdec is on"
  is not a test.

Limits: Cedrus has no AV1, so AV1 itself stays software. YouTube in Chromium
plays H.264 on the VPU through enhanced-h264ify (see *VA-API*), not VP9: that
path does not depend on the out-of-tree backend. Firefox does not engage its
VA-API decoder on this device.

## How it works

| Piece | What | Where |
|---|---|---|
| Decoder hardware | Allwinner Cedar video engine (same as H6): MPEG-2, H.264, H.265 8/10-bit, VP8, and VP9 8/10-bit in the H.265 slot through an out-of-tree series. No AV1 (not in hardware). | `video-codec@1c0e000` |
| Kernel driver | Cedrus, V4L2 **stateless** (request API) → `/dev/video0`, `/dev/media0` | `sunxi-cedrus.ko` in `/usr/lib/modules/7.2.0/extra/`, loaded automatically from the DT node; our patch gives the decoded picture a 64-byte aligned stride, which is what the GPU needs to import it (see "The blue video"). VP9 also needs `v4l2-vp9.ko` (probability adaptation), installed under `kernel/drivers/media/v4l2-core/` and pulled in by `depmod` |
| Device tree | ROCKNIX DTB + overlay adding the video-engine node, for both screen panels | `/boot/firmware/dtb-regular.img` / `dtb-rev6.img`, the matching one copied to `dtb.img` at boot ([services/panel.md](services/panel.md)); original kept as `dtb-rocknix.img` |
| Memory | Decoder buffers come from CMA: `cma=256M` on the kernel command line (ROCKNIX default is 32 MB). Unused CMA stays available to normal programs. 1080p streaming uses ~140 MB. | `extlinux/extlinux.conf` |
| Heap access | dma-buf heaps are `root:root 0600` in the kernel; the overlay's `72-rg35xxh-dma-heap.rules` gives group `video` access, otherwise ffmpeg logs `Unable to open any dma_heap device` and no dmabuf path can allocate. | `overlay/etc/udev/rules.d/` |
| Userspace | `build/04c-v4l2-ffmpeg.sh` installs Kwiboo's FFmpeg (`v4l2request` hwdevice + per-codec hwaccels) over the Debian libs, with the same external libraries the distro build has (gnutls for https, x264/lame/opus/vorbis/vpx encoders, libass for subtitles, dav1d for AV1); it also enables the VA-API hwaccels, because VLC decodes through those and not through `v4l2request`. The replaced `libav*` packages are held with `apt-mark` so an upgrade cannot overwrite them. `/etc/mpv/mpv.conf` sets `hwdec=auto-safe`, which lands on zero-copy `vaapi`, and `hwdec-codecs=h264,hevc,mpeg2video,vp8`. Moonlight uses its own bundled FFmpeg. | `build/`, `overlay/etc/mpv/` |

Players:

- **Moonlight** — zero-copy, 1080p60 HEVC works today; nothing to install.
- **mpv / ffmpeg (system)** — hardware decode works, zero-copy by default
  (`hwdec=auto-safe` → `vaapi` in `/etc/mpv/mpv.conf`), copy paths as fallback
  (`v4l2request-copy`, `drm-copy`), and `ffmpeg -hwaccel v4l2request` on the CLI.
  Throughput caveats above. AV1 is software (dav1d) on purpose: no Cedrus AV1.
- **Chromium and VLC** — through VA-API, not FFmpeg (see *VA-API* above).
  Chromium needs no flags (YouTube through enhanced-h264ify, see above); VLC is
  not installed by the image and needs XWayland.
- Not covered: ffplay decodes in software only, and Firefox does not engage its
  VA-API decoder on this device.

## Source

Upstream series "[PATCH v3 0/7] arm64: allwinner: h616: Support Video Engine" (Chen-Yu Tsai, 2026-07-12; reviewed by Jernej Škrabec, DT acked by Rob Herring; DT patches applied to `sunxi/dt-for-7.4` on 2026-10-05). We use:

- **Patch 4/7** (driver, 4 lines): H616 compatible → existing H6 variant. `build/kernel/0001-cedrus-add-h616-variant.patch`.
- **Patch 7/7** (DT node): as an overlay, `build/dts/rg35xxh-video-engine.dtso`, **without the `iommus` property** (see below).

On top of those, one patch of our own on the driver:
`build/kernel/0002-cedrus-64-byte-stride.patch` — the capture stride is
aligned to 64 bytes instead of 16, and the VPU's framebuffer line stride
register is programmed from the negotiated `bytesperline`. Without it the
GPU cannot import the decoded picture (see "The blue video").

Review notes: all phandles/IDs the node uses exist in 7.2 (`ve_sram`, `sram_c`, `iommu`, `CLK_BUS_VE`/`CLK_VE`/`CLK_MBUS_VE`, `RST_BUS_VE`); `sunxi_sram` already supports `sun50i-h616-ve-sram`; the request API is always built in 7.2.

The VP9 backend is not from that series. It is Jernej Skrabec's out-of-tree set
from LibreELEC.tv (`projects/Allwinner/patches/linux/`, snapshot of their
master at `f59641e`, 2026-11-01), rebased on 7.2 like the ROCKNIX kernel here;
the files, their per-patch purpose, what was deliberately left out and the two
fixes below are listed in `build/kernel/libreelec/README.md`. `0411` is the
backend itself, `0412`/`0413` add P010 capture and VP9 10-bit output, `0414`
adds H.265 P010 output (without it HEVC Main10 decodes to garbage), `0441`
frees the MV-col buffers of a session that is closed without STREAMOFF, and
`0415`/`0417`/`0418`/`0421` name the H616 mode bits and make the
format/depth selection and the `V4L2_VP9` dependency explicit, and `0438`
(rebased) fixes the 10-bit and VP9 reconstruction layout. Ours on top:
`0901-cedrus-clear-padding-all-codecs.patch`, described under *VP9* with
`0438`.

For the userspace side, the source is the FFmpeg release Debian ships (`FFMPEG_VERSION`, **7.1.6** as of v0.6.2) with the patchset from [Kwiboo/FFmpeg](https://github.com/Kwiboo/FFmpeg) branch `v4l2-request-n7.1.3` applied on top. That branch is 14 commits on n7.1.3; `build/ffmpeg/build.sh` applies exactly those 14 (the diff from n7.1.3 to the pinned head, all pins in `build/config.sh`) onto the base. It is the only tree that has `libavutil/hwcontext_v4l2request.c`. Same release as Debian means the same `libavutil 59.39.100` / `libavcodec 61.19.101` soname ABI that mpv, Chromium and VLC were built against, so no other package is rebuilt.

`ffmpeg -version` shows `<FFMPEG_VERSION>-handtop-v4l2request-<patchset commit>` (v0.6.2: `7.1.6-handtop-v4l2request-fad85d9`). dpkg lists the `libav*` packages under Debian's names at Handtop's version (`+handtop<rev>`, see [Packages](#packages)); `/usr/share/doc/handtop-ffmpeg/BUILDINFO` records the real source (base commit, patchset range, local patch checksum).

### Why the release Debian ships, not Kwiboo's branch as is

Up to v0.3.5 the image built Kwiboo's branch unchanged, which is FFmpeg n7.1.3. Debian had moved on to 7.1.5, about 388 upstream commits later, including the fixes for CVE-2026-8461 (MagicYUV) and CVE-2026-38347 (swscale), and the apt hold kept those from ever arriving, while dpkg still reported Debian's version (codebase audit of 2026-10-30, finding H01). Kwiboo has no branch on 7.1.5, but his 14 commits apply onto it with no conflicts and give the identical diff; six of the files they touch also changed between 7.1.3 and 7.1.5 (`configure`, `libavcodec/Makefile`, and the decoders `av1dec.c`, `h264_slice.c`, `vp8.c`, `vp9.c`, which got bounds and consistency fixes), and those changes are now in. Rejected: cherry-picking only the two CVE fixes onto n7.1.3 (leaves the other ~386 commits out); committing the patchset (~5,200 lines) into this repo (bigger repo and a copy of upstream code to keep in sync; the build fetches it from Kwiboo's repo by commit instead, like before).

The build stops if the base is not the pinned release, if the patchset is not exactly `KWIBOO_COMMITS` commits on its base, if it does not apply, or if a line of either CVE fix is missing (`SECURITY_FIXES` in `build/ffmpeg/build.sh`, a guard against going back to an older base by mistake).

### Updating FFmpeg

When Debian's `ffmpeg` moves to a new release (`apt-cache policy ffmpeg` in the chroot, or the Debian tracker), move ours to the same one:

1. In `build/config.sh` set `FFMPEG_VERSION` (the upstream release) and `FFMPEG_DEBIAN_VERSION` (Debian's full version, with its epoch: `7:7.1.6-0+deb13u1`). `build/ffmpeg/build.sh` fetches that source package and Debian's binary packages of the same version through apt in the rootfs (checked against trixie-security's signed indexes) and applies the patches in Debian's `debian/patches/series`, if any. A version Debian has superseded is gone from trixie-security, and the build stops saying so. Set `FFMPEG_HANDTOP_REV` back to 1 and record the new version with `tools/ffmpeg-inputs.sh --update`.
2. Rebuild (a version that isn't in Handtop's archive yet is built): the build stops with "does not apply" if the patchset no longer fits; then check Kwiboo's repo for a newer branch (set `KWIBOO_BASE`, `KWIBOO_PIN`, `KWIBOO_COMMITS`) or port the conflict.
3. Keep the soname ABI: `libavcodec/version_major.h` and `libavutil/version.h` must still give the major versions Debian's packages have (61 / 59 on trixie); otherwise mpv and the rest would need rebuilding.
4. Test on the device as in *Status*: mpv H.264, HEVC, MPEG-2 and VP8 (`vaapi` and `drm`), Chromium on YouTube, `tools/check-video-decode.sh`.

Debian security updates inside the same release (`7.1.6-0+deb13u2` and so on) come in through `FFMPEG_DEBIAN_VERSION` the same way: the build starts from Debian's source package and applies Debian's own patches, then Kwiboo's patchset and ours. 7.1.5-0+deb13u1 carried no Debian patches (its source was upstream `n7.1.5` byte for byte, checked 2026-11-18); neither does 7.1.6-0+deb13u1 (Debian moved to it on 2026-12-04 and dropped 7.1.5 from trixie-security; Kwiboo's patchset, our patch and both CVE guards apply onto it unchanged, and the soname majors stay 61 / 59, checked 2026-12-08).

### Packages

`build/04c-v4l2-ffmpeg.sh` gets FFmpeg's packages one of two ways, then installs them:

| Script | Job |
|---|---|
| `build/ffmpeg/build.sh` | Debian's source package, Kwiboo's patchset, our patch, configure, compile, packaging (`build/pkg/build-ffmpeg-debs.py`), the check for build paths → `work/pkg-ffmpeg/` |
| `build/ffmpeg/fetch.sh` | downloads this version's packages from Handtop's archive with apt, checked against the archive's signed index (the key the image ships, `overlay/usr/share/keyrings/handtop-archive.asc`) → `work/pkg-ffmpeg/` |
| `build/ffmpeg/install.sh` | the runtime libraries, `dpkg -i` over Debian's packages, version and feature checks, the hold |

The package names are in `build/ffmpeg/packages.txt`. A version is built once: when Handtop's archive has `FFMPEG_HANDTOP_VERSION`, the build downloads it, so the image carries the same bytes cards get from the archive. A second build of the same version is not the same bytes (build ID, compiler note), and the archive refuses different bytes under a published version. Only a version that isn't published yet is built. When the archive can't be read (no network, an expired index), the build stops. `HANDTOP_FFMPEG_FROM=source` builds anyway (offline, or to try a change before raising the revision): never publish those packages under a published version. `HANDTOP_FFMPEG_FROM=archive` only downloads.

**Build inputs.** Raise `FFMPEG_HANDTOP_REV` in `build/config.sh` whenever the packages would change without a new Debian version (back to 1 with a new Debian version). `tools/ffmpeg-inputs.sh`, run by CI, hashes what makes them: the pins in `config.sh`, our patch, `build/ffmpeg/build.sh` and `packages.txt`, `build-ffmpeg-debs.py` and `ffmpeg-paths.py`. `build/pkg/ffmpeg-inputs.txt` keeps the hash of each version; CI refuses changed inputs under a recorded version, and `tools/ffmpeg-inputs.sh --update` records a new one. Installing and downloading are outside the hash: a change to `install.sh`, `fetch.sh` or `04c` needs no new version. Each record names its scheme, the set of files hashed. Scheme 1 hashed the single `04c` script that used to build and install; scheme 2 hashes only the build. `7:7.1.6-0+deb13u1+handtop1` is recorded under both, because the split build makes the same packages as the single script did: every file of every package compared, both built in the same environment.

`build/pkg/build-ffmpeg-debs.py` packages the build under Debian's own names: the eight libraries (`libavcodec61` … `libswscale8`), `ffmpeg` (`ffmpeg`, `ffprobe`, presets) and the eight `-dev` packages, version `FFMPEG_HANDTOP_VERSION` (Debian's + `+handtop<rev>`). Debian's `.debs` of the same version are the reference for which file goes where and for the control fields, `shlibs` / `symbols`, triggers, copyright and changelogs; dependencies on outside libraries are computed from what our build links. Not built: `ffplay`, `qt-faststart`, the static libraries and the examples. The build is configured with `--enable-vdpau` so that `libavcodec` exports the same functions as Debian's (deliberately): without it six `av_vdpau_*` functions were missing, so a program using them would not start. Headers are in `/usr/include/aarch64-linux-gnu/` as in Debian. `install.sh` holds them only while the image is built; `09b` releases the holds, and on the card `handtop-keyring`'s pin (`/etc/apt/preferences.d/handtop.pref`: Handtop's origin at 995, Debian's FFmpeg at −1) keeps a Debian version from replacing them. Updates bring new builds through Apps → Update.

## Why no IOMMU

With `iommus = <&iommu 3>, <&iommu 2>` (as upstream) the decoder probed, but enabling the IOMMU made the **display engine** (IOMMU master 0, not described as an IOMMU client in the ROCKNIX DT) page-fault at 60 Hz and the screen stayed black. Without `iommus` the decoder uses physically contiguous CMA memory instead; no faults, display normal.

## Building the module (`build/06b-cedrus.sh`)

The ROCKNIX kernel has everything Cedrus needs built in; only the driver is off. Instead of replacing the kernel, the module is built for it:

1. linux 7.2 (sha256 pinned) + ROCKNIX patches from the tag in `ROCKNIX_VERSION` (now `20261001`) (`packages/linux/patches/7.2`, `mainline`, `devices/H700/patches/linux`, same order as ROCKNIX's `package.mk`) + our Cedrus patches + the LibreELEC VP9 series from `build/kernel/libreelec/`.
2. ROCKNIX's own `.config`, extracted from `KERNEL` (`extract-ikconfig`), with `VIDEO_SUNXI_CEDRUS=m`.
3. **GCC 15** (Arm GNU Toolchain 15.2.Rel1, sha256 pinned): ROCKNIX uses GCC 15; with GCC 13 compiler-feature options (`CC_HAS_COUNTED_BY`, …) changed type definitions and 8–50 symbol versions differed. Arm publishes the same release for x86_64 and arm64 hosts; the step takes the one for the build host (`KTOOLCHAIN_SHA256_X86_64` / `_AARCH64` in `config.sh`). Before, it always took the x86_64 one, which cannot run on an arm64 host (codebase audit 2026-10-30, M13).
4. Check: every symbol version both modules import must equal the one ROCKNIX's own modules import, and vermagic must match — otherwise the build stops. (Verified: all 1696 symbols imported by ROCKNIX modules match this build.)
5. Install `sunxi-cedrus.ko` under `extra/` and `v4l2-vp9.ko` under `kernel/drivers/media/v4l2-core/`, then `depmod` so the helper loads as a dependency.

Takes ~6 min on a 28-core x86_64 build host. **The kernel tree is rebuilt from scratch whenever anything that went into it changes**: `work/kernel/…/.rg35xxh-patched` holds a hash of the Linux tarball, the ROCKNIX tag, every patch file (ROCKNIX's, `build/kernel/` and the LibreELEC series in `build/kernel/libreelec/`, names and contents), the compiler release and the host architecture. A re-run with nothing changed reuses the tree. (Before 2026-11 the marker was an empty file, so an edited patch in `build/kernel/` was silently left out until `work/kernel` was deleted by hand: codebase audit 2026-10-30, L02. A tree with the old empty marker is rebuilt once.) The checks catch mismatches.

## Undo / fallback

On the boot partition (from Windows): rename `dtb.img` → `dtb-ve.img` (keep it: renaming it back undoes this), then put ROCKNIX's original device tree **for your unit's panel** in its place as `dtb.img`. Without the node the module never loads. The panel check leaves a `dtb.img` it doesn't recognise alone, so this sticks.

- `dtb-rocknix.img` is the original tree of your model's **default** panel variant. Use it only if `logs\panel.txt` says the unit uses that variant.
- On a unit with the other panel (RG35XX H `rev6`, RG35XX SP or RG40XX V `v2`), copy that variant's tree from `device_trees\` instead; [services/panel.md](services/panel.md) names the variants per model. The wrong tree can leave the screen black: undo by renaming `dtb-ve.img` back to `dtb.img` from a PC.

Optionally remove ` cma=256M` from `extlinux/extlinux.conf`.

Without the VPU, `hwdec=auto-safe` falls back to software automatically
(`--hwdec-software-fallback` defaults to yes) — but note the pre-existing Mesa
crash on that path above; `vo=gpu-next` is worse, not better.

## Display caveat

The decoder claims SRAM C, which the 7.2 source says is toggled together with the display engine's region. No display problems were seen while streaming 1080p, but watch for glitches.
