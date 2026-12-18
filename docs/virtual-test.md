# Virtual desktop tests

List the screenshot plan on a Linux host with Python 3.11 or newer.

~~~sh
tools/virtual-test.sh --model rgcubexx --all-themes --list
~~~

For screenshots, use a finished [root filesystem build](building.md) from the checkout
in `work/rootfs`, with arm64 user-mode emulation enabled on x86-64. Run on the build
host with root privileges for the Linux mount and process namespaces.

~~~sh
sudo tools/virtual-test.sh --model rgcubexx --theme handtop-high-contrast
sudo tools/virtual-test.sh --model all --all-themes
~~~

`--model all` runs every model of the platform at the same time, each in its own
process with its output in `work/screens/<model>.log`, and lists which passed at the
end. Most of a run is spent waiting for windows under emulation, so all models take
about as long as one. The runs only read the build root, so they share the lock on
`work/`: a build or another test that changes `work/` refuses to start while they run,
and they refuse to start during one. Two runs of the same model can't overlap.

The default is Handtop dark. Use the theme IDs in `src/theme/themes/` with
`--theme`. Each theme gets a fresh labwc session on `HEADLESS-1` at the model's
native size. The test supplies the checkout profiles and a temporary model ID,
then applies the theme with `rg35xxh-theme` before labwc starts. The session
uses a read-only build root, temporary home and runtime directories, its own
D-Bus session and a private `/dev` with only basic devices and pseudo-terminals.
It opens the keyboard through its GTK window, shows the controller status
screen in demo mode and gives Update canned worker responses.

The seasonal view checks the running client on Christmas Eve. After its window
settles, the test waits for a new buffer commit and visible motion in the
middle half of the display, away from the panel. It then saves a full PNG.
Snow and sleigh positions can differ between runs.

Look in `work/screens/<model>/<theme>/` for the PNGs, app logs, compositor log
and report. A run exits with an error if a session or capture fails, or a
settled window exceeds the output size. The check uses committed Wayland
toplevel geometry and layer-shell surface sizes. Inspect the captures for
content clipped inside a window and High contrast layout. Use the device
regression checklist for physical input, displays, radios and power states.

`tools/headless-test.sh`, `tools/waybar-test.sh`, `tools/osk-test.sh` and
`tools/qemu-test.sh` accept `--model ID` and default to `rg35xx-h` (640×480).
The focused tests keep their numbered screenshots in `work/screens/`. The
QEMU boot test sets the GPU resolution and records the selected identity in
its copied root filesystem.

## Files view

The Files view opens a read-only 16 MiB temporary volume in the private mount
namespace. Its folders and symbolic link exercise Thunar's listing and link
icons. The status bar shows the volume's available space on both test hosts.
The volume disappears with the session.
