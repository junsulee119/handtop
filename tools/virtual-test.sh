#!/bin/bash
# Headless app screenshots from the built rootfs. The focused headless tests share the setup below.
set -euo pipefail

select_test_model() {
  TEST_MODEL="$1"
  TEST_PROFILES="$TOP/ports/profiles"
  [[ "$TEST_MODEL" =~ ^[a-z0-9]+(-[a-z0-9]+)*$ ]] || die "invalid model ID '$TEST_MODEL'"
  local model_info
  model_info=$(PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$TOP/src/profile" \
    python3 - "$TEST_MODEL" "$TEST_PROFILES" "$RAM_TYPE" <<'PY'
import os
import sys

from handtop_profile import load

model, root, ram = sys.argv[1:]
profile = load(model, root)
if profile is None:
    if model != "rg35xx-h":
        sys.exit(f"no usable checkout profile for {model}")
    print(640, 480, ram)
    sys.exit(0)

rams = profile.get("ram")
if ram not in rams:
    ram = rams[0]
try:
    from handtop_profile.display import internal_size
except ImportError:
    # The schema-1 loader already supplies the same native size before the helper lands.
    print("handtop_profile.display unavailable; using the checkout profile for the test size",
          file=sys.stderr)
    width, height = profile.get("display.width"), profile.get("display.height")
else:
    # Give the helper an identity without writing a model file into the checkout for --list.
    with open(os.memfd_create("handtop-test-model"), "w") as identity:
        identity.write(f"model={model}\nram={ram}\n")
        identity.flush()
        os.environ["HANDTOP_MODEL_FILE"] = f"/proc/self/fd/{identity.fileno()}"
        os.environ["HANDTOP_PROFILE_ROOT"] = root
        width, height = internal_size(outputs=[])
print(width, height, ram)
PY
  )
  read -r TEST_WIDTH TEST_HEIGHT TEST_RAM <<< "$model_info"
}

focused_test_model() {
  case "$#:${1:-}" in
    0:) select_test_model rg35xx-h ;;
    2:--model) select_test_model "$2" ;;
    *) echo "Usage: $(basename "$0") [--model ID]" >&2; exit 2 ;;
  esac
}

prepare_headless() {
  [ "$EUID" -eq 0 ] || die "headless screenshots need root to mount the test chroot"
  assert_rootfs
  # virtual-test.sh runs one model per process and may run several at once (--model all); the
  # focused tests share their screenshot folder and keep the exclusive lock.
  if [ "${HEADLESS_SHARED:-0}" = 1 ]; then lock_work_shared; else lock_work; fi
  umask 022
  assert_no_mounts "$ROOTFS"
  HEADLESS_SCRATCH=$(mktemp -d "$WORK/headless.XXXXXX")
  trap 'safe_rm -r "$HEADLESS_SCRATCH"' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  mkdir -m 1777 "$HEADLESS_SCRATCH/tmp"
  HEADLESS_STAGE="$HEADLESS_SCRATCH/tmp/handtop-test"
  mkdir -p "$HEADLESS_SCRATCH/jail" "$HEADLESS_STAGE/labwc"
  cp -r "$TEST_PROFILES" "$HEADLESS_STAGE/profiles"
  printf 'model=%s\nram=%s\n' "$TEST_MODEL" "$TEST_RAM" > "$HEADLESS_STAGE/model"
  install -m644 "$ROOTFS/etc/xdg/labwc/rc.xml" "$HEADLESS_STAGE/labwc/"
  if [ -f "$ROOTFS/etc/xdg/labwc/themerc-override" ]; then
    install -m644 "$ROOTFS/etc/xdg/labwc/themerc-override" "$HEADLESS_STAGE/labwc/"
  fi
  # Keep Handtop's placement rules and theme, with none of the device session's helpers.
  : > "$HEADLESS_STAGE/labwc/autostart"
  : > "$HEADLESS_STAGE/labwc/shutdown"
  cat > "$HEADLESS_STAGE/start.sh" <<'START'
set -euo pipefail
if [ -n "$HANDTOP_TEST_THEME" ]; then
  if ! timeout -k 5 120 rg35xxh-theme "$HANDTOP_TEST_THEME" > "$HANDTOP_TEST_OUT/theme-apply.log" 2>&1; then
    cat "$HANDTOP_TEST_OUT/theme-apply.log" >&2
    exit 1
  fi
  actual=$(timeout -k 5 15 rg35xxh-theme --get)
  if [ "$actual" != "$HANDTOP_TEST_THEME" ]; then
    echo "Theme $HANDTOP_TEST_THEME resolved to $actual" >&2
    exit 1
  fi
  # Like the device session, use the rendered cursor before labwc starts.
  theme_env="$HOME/.local/state/rg35xxh/theme/theme.env"
  cursor_theme=$(sed -n "s/^CURSOR_THEME='\([A-Za-z0-9 ._+-]*\)'\$/\1/p" "$theme_env")
  cursor_size=$(sed -n "s/^CURSOR_SIZE='\([0-9]*\)'\$/\1/p" "$theme_env")
  export XCURSOR_THEME="${cursor_theme:-Handtop}" XCURSOR_SIZE="${cursor_size:-24}"
  export XCURSOR_PATH="$HOME/.local/share/icons:$HOME/.icons:/usr/share/icons:/usr/share/pixmaps"
  timeout -k 5 120 rg35xxh-theme --ensure >> "$HANDTOP_TEST_OUT/theme-apply.log" 2>&1
fi
exec labwc -C /tmp/handtop-test/labwc -S 'bash /tmp/handtop-test/session.sh'
START
  cat > "$HEADLESS_STAGE/session.sh" <<'SESSION'
set -euo pipefail
timeout -k 5 20 wlr-randr --output "$HANDTOP_INTERNAL_OUTPUT" --custom-mode "$HANDTOP_TEST_MODE" --scale 1
exec /tmp/handtop-test/run
SESSION
}

run_headless() {
  local id="$1" theme="$2" limit="$3" log="$4"
  HEADLESS_OUT="$HEADLESS_STAGE/$id/out"
  mkdir -p "$HEADLESS_OUT" "$HEADLESS_STAGE/$id/home" || return
  # The input devices and host buses are absent here. A private PID namespace also keeps the
  # theme renderer and menu toggles from finding processes in a different session.
  timeout --kill-after=10 "$limit" unshare --mount --propagation private --pid --fork --kill-child --net \
    bash -euo pipefail -s -- "$ROOTFS" "$HEADLESS_SCRATCH" "$USER_NAME" "$id" "$theme" \
    "${TEST_WIDTH}x${TEST_HEIGHT}" > "$log" 2>&1 <<'NAMESPACE'
rootfs=$1 scratch=$2 user=$3 id=$4 theme=$5 mode=$6
jail="$scratch/jail"
for dir in dev proc run tmp; do
  if [ ! -d "$rootfs/$dir" ] || [ -L "$rootfs/$dir" ]; then
    echo "Invalid mount point in the build rootfs: $dir" >&2
    exit 1
  fi
done
mount --bind "$rootfs" "$jail"
mount -o remount,bind,ro,nosuid,nodev "$jail"
mount -t proc -o nosuid,nodev,noexec proc "$jail/proc"
mount -t tmpfs -o mode=755,nosuid,nodev tmpfs "$jail/run"
# Thunar reports space on the backing filesystem. Keep a real volume and folder grid
# in the full Virtual session without exposing host storage figures.
if [ "$id" != focused ]; then
  files="$jail/run/Files"
  mkdir "$files"
  mount -t tmpfs -o size=16m,mode=755,nodev,nosuid,noexec tmpfs "$files"
  mkdir "$files"/{Books,Documents,Downloads,Games,Music,Pictures,Projects,Recordings,Videos}
  ln -s Documents "$files/Notes"
  mount -o remount,ro,nodev,nosuid,noexec "$files"
fi
mount -t tmpfs -o mode=755,nosuid,noexec tmpfs "$jail/dev"
mount --bind "$scratch/tmp" "$jail/tmp"
mknod -m 666 "$jail/dev/null" c 1 3
mknod -m 666 "$jail/dev/zero" c 1 5
mknod -m 666 "$jail/dev/random" c 1 8
mknod -m 666 "$jail/dev/urandom" c 1 9
mkdir -m 1777 "$jail/dev/shm"
mkdir "$jail/dev/pts"
mount -t devpts -o newinstance,ptmxmode=0666,mode=0620 devpts "$jail/dev/pts"
ln -s pts/ptmx "$jail/dev/ptmx"
ln -s /proc/self/fd "$jail/dev/fd"
if [ -f "$jail/etc/machine-id" ] && [ ! -s "$jail/etc/machine-id" ]; then
  chroot "$jail" dbus-uuidgen > "$scratch/machine-id"
  mount --bind "$scratch/machine-id" "$jail/etc/machine-id"
fi
uid=$(chroot "$jail" id -u "$user")
gid=$(chroot "$jail" id -g "$user")
runtime=/run/handtop-test
testdir=/tmp/handtop-test
mkdir -m 700 "$jail$runtime"
chmod 700 "$jail$testdir/$id/home"
chown "$uid:$gid" "$jail$runtime" "$jail$testdir/$id/"{home,out}
exec chroot --userspec="$uid:$gid" --groups="$gid" "$jail" \
  env -i PATH=/usr/local/bin:/usr/bin:/bin HOME="$testdir/$id/home" USER="$user" \
  LANG=C.UTF-8 XDG_RUNTIME_DIR="$runtime" XDG_CURRENT_DESKTOP=labwc:wlroots \
  WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_HEADLESS_OUTPUTS=1 WLR_LIBINPUT_NO_DEVICES=1 \
  GDK_BACKEND=wayland GSK_RENDERER=cairo PYTHONFAULTHANDLER=1 \
  HANDTOP_INTERNAL_OUTPUT=HEADLESS-1 HANDTOP_MODEL_FILE="$testdir/model" \
  HANDTOP_PROFILE_ROOT="$testdir/profiles" HANDTOP_TEST_MODE="$mode" \
  HANDTOP_TEST_OUT="$testdir/$id/out" HANDTOP_TEST_THEME="$theme" \
  dbus-run-session -- bash "$testdir/start.sh"
NAMESPACE
}

virtual_test_runner() {
  cat <<'PY'
#!/usr/bin/python3
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import time


VIEWS = {
    # The wallpaper helper forwards the Wayland trace through sys.stderr.buffer.
    "desktop": (("swaybg", "env", "PYTHONUNBUFFERED=1", "rg35xxh-themed", "swaybg"),
                ("waybar", "rg35xxh-themed", "waybar")),
    # Christmas Eve evening with the sleigh on its way (src/seasonal, pretended date)
    "seasonal": (("seasonal", "env", "HANDTOP_SEASONAL_NOW=2026-12-24 21:00", "HANDTOP_SEASONAL_SLEIGH=1",
                  "handtop-seasonal"),),
    "drawer": (("drawer", "rg35xxh-drawer"),),
    "power-menu": (("power-menu", "rg35xxh-power-menu"),),
    "osk": (("osk", sys.executable, __file__, "--osk"),),
    "controls": (("controls", "rg35xxh-controls"),),
    "display": (("display", "rg35xxh-display", "pick"),),
    "external-controller": (("external-controller", "rg35xxh-external-controller"),),
    "controller-status": (("controller-status", "rg35xxh-controller-screen", "--demo"),),
    "theme": (("theme", "rg35xxh-theme"),),
    "update": (("update", "env", "HANDTOP_UPDATE_FAKE=uptodate", "rg35xxh-update"),),
    "videos": (("videos", "rg35xxh-videos"),),
    "music": (("music", "rg35xxh-music"),),
    "files": (("files", "thunar", "/run/Files"),),
    "reporter": (("reporter", "handtop-report"),),
    "doom": (("doom", "handtop-doom", "--preview", "installed"),),
    "doom-missing": (("doom-missing", "handtop-doom", "--preview", "missing"),),
    # Open the fixed-time home preview last. Check the other two windows too.
    "datetime": (("datetime-cities", "handtop-datetime", "--preview", "cities"),
                 ("datetime-regions", "handtop-datetime", "--preview", "regions"),
                 ("datetime", "handtop-datetime", "--preview", "home")),
}
MESSAGE = re.compile(r"-> ((\w+)[@#]\d+)\.(\w+)\((.*)\)$")
TRACE = re.compile(r"^\[\s*\d+\.\d+\]")


def show_keyboard():
    sys.path.insert(0, "/usr/local/lib/rg35xxh-inputd")
    from gi.repository import GLib
    from rg35xxh_inputd.config import load_layers
    from rg35xxh_inputd.osk import OnScreenKeyboard

    keyboard = OnScreenKeyboard(lambda mods, key: None, load_layers().bindings)
    keyboard.toggle()
    GLib.MainLoop().run()


def window_sizes(log):
    """Read committed window sizes from the app's Wayland trace at output scale 1."""
    xdg, xdg_geometry, roles, buffers, attached, mapped = {}, {}, {}, {}, {}, {}
    viewports, destinations, scales = {}, {}, {}
    pending = set()
    for line in log.splitlines():
        match = MESSAGE.search(line)
        if not match:
            continue
        obj, interface, request, params = match.groups()
        args = params.split(", ")
        if interface == "xdg_wm_base" and request == "get_xdg_surface":
            surface = args[0].split()[-1]
            xdg[surface] = args[1]
            xdg_geometry.pop(surface, None)
        elif interface == "xdg_surface" and request == "get_toplevel":
            roles[xdg[obj]] = obj
        elif interface == "xdg_surface" and request == "ack_configure":
            # labwc can maximize a mapped window before its next frame is ready.
            # The old dimensions may stay unchanged for seconds under emulation.
            if obj in xdg and xdg[obj] in mapped:
                pending.add(xdg[obj])
        elif interface == "xdg_surface" and request == "set_window_geometry":
            xdg_geometry[obj] = tuple(map(int, args[2:4]))
        elif interface == "zwlr_layer_shell_v1" and request == "get_layer_surface":
            roles[args[1]] = args[0].split()[-1]
        elif interface == "wl_shm_pool" and request == "create_buffer":
            buffers[args[0].split()[-1]] = tuple(map(int, args[2:4]))
        elif interface == "wp_viewporter" and request == "get_viewport":
            viewports[args[0].split()[-1]] = args[1]
        elif interface == "wp_viewport" and request == "set_destination":
            destinations[viewports[obj]] = tuple(map(int, args))
        elif interface == "wl_surface":
            if request == "attach":
                attached[obj] = args[0], buffers.get(args[0])
            elif request == "set_buffer_scale":
                scales[obj] = int(args[0])
            elif request == "destroy":
                pending.discard(obj)
                for table in (roles, attached, mapped, destinations, scales):
                    table.pop(obj, None)
            elif request == "commit" and obj in roles and obj in attached:
                pending.discard(obj)
                buffer_id, size = attached[obj]
                if not buffer_id.startswith(("wl_buffer@", "wl_buffer#")):
                    mapped.pop(obj, None)
                    continue
                geometry = xdg_geometry.get(roles[obj])
                destination = destinations.get(obj)
                if geometry is not None:
                    mapped[obj] = geometry
                elif destination and min(destination) > 0:
                    mapped[obj] = destination
                elif size:
                    mapped[obj] = tuple(dim // scales.get(obj, 1) for dim in size)
    return () if pending else tuple(sorted(mapped.values()))


def running(apps):
    for component, process, _ in apps:
        status = process.poll()
        if status is not None:
            raise RuntimeError(f"{component} exited before capture completed (status {status})")


# Under emulation Controls needs about 70 s to show its first window (ten pages built at start).
WAIT_SECONDS = {"controls": 240}


def wait_for_windows(apps):
    deadline = time.monotonic() + max(WAIT_SECONDS.get(name, 60) for name, _, _ in apps)
    previous, ready_since = [], time.monotonic()
    while time.monotonic() < deadline:
        running(apps)
        now = time.monotonic()
        sizes = [window_sizes(log.read_text(errors="replace")) for _, _, log in apps]
        if sizes != previous:
            previous, ready_since = sizes, now
        if all(sizes) and now - ready_since >= 1:
            return sizes
        time.sleep(0.25)
    missing = ", ".join(app[0] for app, sizes in zip(apps, previous) if not sizes)
    raise RuntimeError(f"no measurable window in time: {missing}" if missing
                       else "window sizes did not settle in time")


def stop(apps):
    for _, process, _ in apps:
        if process.poll() is not None:
            continue
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)


def seasonal_motion(apps, output, width, height):
    """Require a fresh seasonal buffer commit and visible motion away from the panel."""
    def sample():
        running(apps)
        data = subprocess.run(["grim", "-o", output, "-t", "ppm", "-"], check=True,
                              stdout=subprocess.PIPE, timeout=15).stdout
        running(apps)
        header = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", data)
        if (not header or tuple(map(int, header.groups())) != (width, height)
                or len(data) - header.end() != width * height * 3):
            raise RuntimeError("invalid seasonal motion sample")
        start = header.end()
        return data[start + (height // 4) * width * 3:start + (height * 3 // 4) * width * 3]

    first = sample()
    deadline = time.monotonic() + 5
    with apps[0][2].open("rb") as trace:
        trace.seek(0, os.SEEK_END)
        attached = set()
        while time.monotonic() < deadline:
            running(apps)
            time.sleep(0.25)
            for line in trace.read().decode(errors="replace").splitlines():
                message = MESSAGE.search(line)
                if not message or message[2] != "wl_surface":
                    continue
                surface, _, request, args = message.groups()
                if request == "attach" and args.startswith(("wl_buffer@", "wl_buffer#")):
                    attached.add(surface)
                elif request == "commit" and surface in attached:
                    if sample() != first:
                        return
                    attached.clear()
                    break
    raise RuntimeError("seasonal animation did not move")


def configure_session():
    # Only the disposable Virtual home uses a fixed clock label and static GTK frames.
    config = Path.home() / ".config"
    bar = config / "waybar"
    bar.mkdir(parents=True, exist_ok=True)
    (bar / "config.jsonc").write_text(
        '{"include":"/etc/xdg/waybar/config.jsonc","clock":{"format":"12:34"}}\n')
    import configparser
    ini = config / "gtk-3.0/settings.ini"
    settings = configparser.ConfigParser(interpolation=None)
    settings.optionxform = str
    settings.read(ini)
    if not settings.has_section("Settings"):
        ini.parent.mkdir(parents=True, exist_ok=True)
        settings.add_section("Settings")
    settings["Settings"]["gtk-enable-animations"] = "false"
    settings["Settings"]["gtk-cursor-blink"] = "false"
    with ini.open("w") as stream:
        settings.write(stream, space_around_delimiters=False)


def run():
    out = Path(os.environ["HANDTOP_TEST_OUT"])
    output = os.environ["HANDTOP_INTERNAL_OUTPUT"]
    mode = os.environ["HANDTOP_TEST_MODE"]
    width, height = map(int, mode.split("x"))
    env = dict(os.environ, WAYLAND_DEBUG="client")
    configure_session()
    desktop = []
    failed = False
    with (out / "report.txt").open("w", buffering=1) as report:
        try:
            for name, commands in VIEWS.items():
                apps = desktop if name == "desktop" else []
                try:
                    # Restore the mode if the previous view changed the output.
                    subprocess.run(["wlr-randr", "--output", output, "--on",
                                    "--custom-mode", mode, "--scale", "1"], check=True, timeout=15)
                    for component, *argv in commands:
                        if name == "datetime" and apps:
                            # Keep preview stacking independent of how fast each process starts.
                            wait_for_windows(apps)
                        log = out / f"{component}.log"
                        with log.open("w") as stream:
                            try:
                                process = subprocess.Popen(argv, env=env, stdout=stream,
                                                           stderr=subprocess.STDOUT)
                            except OSError as error:
                                print(error, file=stream)
                                raise
                        apps.append((component, process, log))
                    sizes = wait_for_windows(apps)
                    if name == "seasonal":
                        seasonal_motion(apps, output, width, height)
                    tmp = out / f"{name}.part"
                    subprocess.run(["grim", "-o", output, str(tmp)], check=True, timeout=15)
                    running(apps)
                    with tmp.open("rb") as png:
                        header = png.read(24)
                    if header[:8] != b"\x89PNG\r\n\x1a\n" or len(header) != 24:
                        raise RuntimeError("grim did not produce a PNG")
                    if struct.unpack(">II", header[16:24]) != (width, height):
                        raise RuntimeError(f"screenshot dimensions do not match {width}x{height}")
                    tmp.replace(out / f"{name}.png")
                    print(f"Screenshot {name}.png", file=report)
                    for (component, _, _), windows in zip(apps, sizes):
                        for w, h in sorted(set(windows)):
                            if w > width or h > height:
                                print(f"Oversized {component}: {w}x{h} on {width}x{height}", file=report)
                                failed = True
                except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                    failed = True
                    print(f"Failed {name}: {error}", file=report)
                    for component, *_ in commands:
                        log = out / f"{component}.log"
                        if log.is_file():
                            details = [line for line in log.read_text(errors="replace").splitlines()
                                       if line.strip() and not TRACE.match(line)]
                            print(f"  {log.name}", file=report)
                            for line in details[-4:]:
                                print(f"    {line}", file=report)
                finally:
                    if name != "desktop":
                        stop(apps)
        finally:
            stop(desktop)
    (out / "result").write_text("failed\n" if failed else "passed\n")


if sys.argv[1:] == ["--list"]:
    print(" ".join(VIEWS))
elif sys.argv[1:] == ["--osk"]:
    show_keyboard()
else:
    run()
PY
}

virtual_test_main() {
  source "$(dirname "$(realpath "$0")")/../build/config.sh"
  local model="" theme="" all=0 list=0 view plan name dest rc failed=0
  local -a themes=() available=() views=()
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --model) [ "$#" -ge 2 ] && [ -z "$model" ] || die "expected one --model ID"; model=$2; shift ;;
      --theme) [ "$#" -ge 2 ] && [ -z "$theme" ] && [ "$all" -eq 0 ] \
                 || die "use either --theme ID or --all-themes"; theme=$2; shift ;;
      --all-themes) [ -z "$theme" ] || die "use either --theme ID or --all-themes"; all=1 ;;
      --list) list=1 ;;
      -h|--help)
        echo "Usage: $0 --model ID|all [--theme ID | --all-themes] [--list]"
        echo "  --model all   every model of the platform at the same time, one log each in work/screens/"
        return ;;
      *) die "unknown option '$1' (see --help)" ;;
    esac
    shift
  done
  [ -n "$model" ] || die "--model ID is required (see --help)"
  if [ "$model" = all ]; then
    virtual_test_all "$theme" "$all" "$list"
    return
  fi
  select_test_model "$model"
  for view in "$TOP"/src/theme/themes/*/theme.json; do
    [ -f "$view" ] && available+=("$(basename "$(dirname "$view")")")
  done
  if [ "$all" -eq 1 ]; then
    themes=("${available[@]}")
  else
    for name in "${available[@]}"; do
      [ "$name" != "${theme:-handtop-dark}" ] || themes+=("$name")
    done
  fi
  [ "${#themes[@]}" -gt 0 ] || die "no built-in theme matches '${theme:-handtop-dark}'"
  plan=$(virtual_test_runner | python3 - --list)
  read -r -a views <<< "$plan"
  printf '%s %sx%s on HEADLESS-1\n' "$TEST_MODEL" "$TEST_WIDTH" "$TEST_HEIGHT"
  if [ "$list" -eq 1 ]; then
    for name in "${themes[@]}"; do
      printf '%s\n' "${views[@]/#/$WORK/screens/$TEST_MODEL/$name/}" | sed 's/$/.png/'
    done
    return
  fi

  # The finished rootfs is only read (mounted read-only per session), so models can run in parallel;
  # one run per model at a time, since each one replaces its model's screenshots.
  local model_fd
  mkdir -p "$WORK/screens"
  exec {model_fd}>"$WORK/screens/.$TEST_MODEL.lock"
  flock -n "$model_fd" || die "a virtual test of $TEST_MODEL is already running"
  HEADLESS_SHARED=1 prepare_headless
  virtual_test_runner > "$HEADLESS_STAGE/run"
  chmod 755 "$HEADLESS_STAGE/run"
  for name in "${themes[@]}"; do
    dest="$WORK/screens/$TEST_MODEL/$name"
    mkdir -p "$dest"
    for view in "${views[@]}" swaybg waybar; do
      safe_rm "$dest/$view.png" "$dest/$view.log"
    done
    safe_rm "$dest/report.txt" "$dest/labwc.log" "$dest/theme-apply.log"
    printf 'Capturing %s/%s\n' "$TEST_MODEL" "$name"
    rc=0
    run_headless "$name" "$name" 1600 "$dest/labwc.log" || rc=$?
    for view in "$HEADLESS_OUT/"*.png "$HEADLESS_OUT/"*.log; do
      if [ -f "$view" ] && [ ! -L "$view" ]; then
        install -m644 "$view" "$dest/"
      fi
    done
    if [ -f "$HEADLESS_OUT/report.txt" ] && [ ! -L "$HEADLESS_OUT/report.txt" ]; then
      install -m644 "$HEADLESS_OUT/report.txt" "$dest/"
    fi
    if [ "$rc" -ne 0 ] || [ ! -f "$HEADLESS_OUT/result" ]; then
      failed=1
      printf 'Session did not finish (status %s). See labwc.log and theme-apply.log.\n' "$rc" \
        >> "$dest/report.txt"
    elif [ "$(< "$HEADLESS_OUT/result")" != passed ]; then
      failed=1
    fi
  done

  printf '\nVirtual test summary\n'
  for name in "${themes[@]}"; do
    dest="$WORK/screens/$TEST_MODEL/$name"
    printf '\n%s\n' "$dest"
    cat "$dest/report.txt"
  done
  return "$failed"
}

# --model all: every model of the platform at once, each in its own process (and its own labwc
# session, scratch folder and screenshot folder), with its output in work/screens/<model>.log.
virtual_test_all() {
  local theme="$1" all="$2" list="$3" i rc failed=0
  local -a models=() pids=() options=()
  [ "$list" -eq 0 ] || die "--list needs one model: --model ID"
  [ -z "$theme" ] || options+=(--theme "$theme")
  [ "$all" -eq 0 ] || options+=(--all-themes)
  read -r -a models <<< "$("$TOP/overlay/usr/local/bin/handtop-profile" --root "$TOP/ports/profiles" \
    models --platform "$PLATFORM" | tr '\n' ' ')"
  [ "${#models[@]}" -gt 0 ] || die "no model profiles for $PLATFORM"
  mkdir -p "$WORK/screens"
  for i in "${!models[@]}"; do
    printf 'Started %s: %s\n' "${models[$i]}" "$WORK/screens/${models[$i]}.log"
    bash "$(realpath "$0")" --model "${models[$i]}" "${options[@]}" > "$WORK/screens/${models[$i]}.log" 2>&1 &
    pids+=("$!")
  done
  for i in "${!models[@]}"; do
    rc=0
    wait "${pids[$i]}" || rc=$?
    if [ "$rc" -eq 0 ]; then
      printf '%s: passed\n' "${models[$i]}"
    else
      printf '%s: FAILED (exit %s; see %s)\n' "${models[$i]}" "$rc" "$WORK/screens/${models[$i]}.log"
      failed=1
    fi
  done
  return "$failed"
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  virtual_test_main "$@"
fi
