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
for model in rg35xx-h rg40xx-v rgcubexx rg35xx-sp; do
    sudo tools/virtual-test.sh --model "$model" --all-themes
done
~~~

The default is Handtop dark. Use the theme IDs in `src/theme/themes/` with
`--theme`. Each theme gets a fresh labwc session on `HEADLESS-1` at the model's
native size. The test supplies the checkout profiles and a temporary model ID,
then applies the theme with `rg35xxh-theme` before labwc starts. The session
uses a read-only build root, temporary home and runtime directories, its own
D-Bus session and a private `/dev` with only basic devices and pseudo-terminals.
It opens the keyboard through its GTK window, shows the controller status
screen in demo mode and gives Update canned worker responses.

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
