import unittest
from unittest.mock import patch

from handtop_report import redact


class RedactionTests(unittest.TestCase):
    def setUp(self):
        redact._local_names.cache_clear()
        self.addCleanup(redact._local_names.cache_clear)
        host = patch.object(redact.socket, "gethostname", return_value="pocket-test.home")
        user = patch.object(redact.getpass, "getuser", return_value="river")
        host.start()
        user.start()
        self.addCleanup(host.stop)
        self.addCleanup(user.stop)

    def test_diagnostic_forms(self):
        cases = (
            ("wlan0:connected:Cafe\\: guest", "wlan0:connected:<network>"),
            ("eth0:disconnected:--", "eth0:disconnected:--"),
            ("wlx001122334455:connected:Library", "wlx<mac>:connected:<network>"),
            ("<warn>  [1765012000.23] device (wlan0): state change: activated -> failed "
             "(reason 'supplicant-disconnect', sys-iface-state: 'managed')",
             "device (wlan0): state change: activated -> failed "
             "(reason 'supplicant-disconnect', sys-iface-state: 'managed')"),
            ("device (wlan0): Activation: starting connection 'Lee\\'s Café' "
             "(12345678-1234-4abc-9234-123456789abc)",
             "device (wlan0): Activation: starting connection <network> (<serial>)"),
            ("NetworkManager[305]: device (wlan0): state change: config -> ip-config",
             "device (wlan0): state change: config -> ip-config"),
            ("device (wlan0): Activation: failed for connection 'Office Wi-Fi'",
             "device (wlan0): Activation: failed for connection <network>"),
            ("wlan0: Trying to associate with SSID 'Home Network'",
             "wlan0: Trying to associate with SSID <network>"),
            ('wlan0: CTRL-EVENT-SSID-TEMP-DISABLED id=0 ssid="Guest \\"Kids\\"" '
             'auth_failures=2 duration=10 reason=WRONG_KEY',
             "wlan0: CTRL-EVENT-SSID-TEMP-DISABLED id=0 ssid=<network> "
             "auth_failures=2 duration=10 reason=WRONG_KEY"),
            ("wlan0: CTRL-EVENT-CONNECTED - Connection to 24:6F:28:AA:BB:CC completed [id=1 id_str=]",
             "wlan0: CTRL-EVENT-CONNECTED - Connection to <mac> completed [id=1 id_str=]"),
            ("wlan0: CTRL-EVENT-DISCONNECTED bssid=24-6f-28-aa-bb-cc reason=3 locally_generated=1",
             "wlan0: CTRL-EVENT-DISCONNECTED bssid=<mac> reason=3 locally_generated=1"),
            ("wlan0: Associated with 246f.28aa.bbcc", "wlan0: Associated with <mac>"),
            ("wlan0: CTRL-EVENT-SCAN-FAILED ret=-22", "wlan0: CTRL-EVENT-SCAN-FAILED ret=-22"),
            ("event: connect-info, ssid: Cafe, back room, bss: 24:6f:28:aa:bb:cc",
             "event: connect-info, ssid: <network>, bss: <mac>"),
            ("event: state, old: disconnected, new: autoconnect_quick",
             "event: state, old: disconnected, new: autoconnect_quick"),
            ("wlan0: IPv4 address 192.0.2.32/24 expired", "wlan0: IPv4 address <ip> expired"),
            ("wlan0: IPv6 address fe80::1ff:fe23:4567:890a%wlan0/64 added", "wlan0: IPv6 address <ip> added"),
            ("wlan0: address ::ffff:192.0.2.41 removed", "wlan0: address <ip> removed"),
            ("eth0: address 2001:db8:1234:5678:1:2:3:4", "eth0: address <ip>"),
            ("eth0: link is down", "eth0: link is down"),
            ("Bluetooth: hci0: command 0x0c03 tx timeout", "Bluetooth: hci0: command 0x0c03 tx timeout"),
            ("Device AA:00:B1:62:FE:21 disconnected", "Device <mac> disconnected"),
            ("rg35xxh-switchbt: pairing accepted: /org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF",
             "rg35xxh-switchbt: pairing accepted: <mac>"),
            ("rg35xxh-btpad: input daemon connected (BT Controller mode)",
             "rg35xxh-btpad: input daemon connected (BT Controller mode)"),
            ("rg35xxh-usbpad: connected to a Switch or PC", "rg35xxh-usbpad: connected to a Switch or PC"),
            ("Temporary failure in name resolution for Pocket-Test.home",
             "Temporary failure in name resolution for <host>"),
            ("host pocket-test.local unreachable", "host <host> unreachable"),
            ("New session 3 of user river.", "New session 3 of user <user>."),
            ("delivery failed to river.smith+dev@example.org", "delivery failed to <email>"),
            ("failed to open '/home/river/My Photos/school.png': Permission denied",
             "failed to open <path>: Permission denied"),
            ("failed to read /home/someone/other.txt", "failed to read <path>"),
            ("could not write /home/river/.local/state/session/waybar.log: No space left on device",
             "could not write waybar.log: No space left on device"),
            ("cannot read /var/lib/rg35xxh/panel-switched: No such file or directory",
             "cannot read panel-switched: No such file or directory"),
            ("could not open /dev/disk/by-uuid/F3F8-AA9B: No such device",
             "could not open <serial>: No such device"),
            ("usb 1-1.2: SerialNumber: Z9 BC/0011", "usb 1-1.2: SerialNumber: <serial>"),
            ("mmcblk0p2: PARTUUID=5d0a867e-02", "mmcblk0p2: PARTUUID= <serial>"),
            ("EXT4-fs (mmcblk0p2): mounted filesystem 12345678-1234-4abc-9234-123456789abc "
             "r/w with ordered data mode. Quota mode: none.",
             "EXT4-fs (mmcblk0p2): mounted filesystem <serial> r/w with ordered data mode. Quota mode: none."),
            ("I/O error, dev mmcblk0p2, sector 37799 op 0x0(READ) flags 0x80700 phys_seg 1 prio class 2",
             "I/O error, dev mmcblk0p2, sector 37799 op 0x0(READ) flags 0x80700 phys_seg 1 prio class 2"),
            ("handtop-update: failed to fetch https://pocket-test.home/private.img?token=one#part: HTTP 404",
             "handtop-update: failed to fetch https://<host>/<path>: HTTP 404"),
            ("attempt 1 of 2", "attempt 1 of 2"),
            ("download failed for http://[2001:db8::1]:9090/images/x?ticket=two",
             "download failed for http://<ip>/<path>"),
            ("rg35xxh-panel: dtb.img matches the screen panel (rev6; board pin PE6 = 0 (rev6 panel))",
             "rg35xxh-panel: dtb.img matches the screen panel (rev6; board pin PE6 = 0 (rev6 panel))"),
            ("2026-12-03 11:03:45,800 WARNING cannot grab gamepad (/dev/input/event2), try 1/3: "
             "[Errno 16] Device or resource busy",
             "cannot grab gamepad (<path>), try 1/3: [Errno 16] Device or resource busy"),
            ("2026-12-03 11:04:45,100 INFO on-screen keyboard shown", "on-screen keyboard shown"),
            ("rg35xxh-display: wlr-randr --output HDMI-A-1 --off: Invalid argument",
             "rg35xxh-display: wlr-randr --output HDMI-A-1 --off: Invalid argument"),
            ("00:00:03.104 [../src/output.c:274] HDMI-A-1 failed to commit", "HDMI-A-1 failed to commit"),
            ("[2026-12-03 12:57:31.791] [info] Bar configured (width: 640, height: 24) for output: DSI-1",
             "Bar configured (width: 640, height: 24) for output: DSI-1"),
            ("rg35xxh-waybar: 2026-12-03 12:59:31 waybar exited (status 1 after 8 s), restarting in 2 s",
             "rg35xxh-waybar: waybar exited (status 1 after 8 s), restarting in 2 s"),
            ("PM: suspend entry (s2idle)", "PM: suspend entry (s2idle)"),
            ("System returned from sleep operation 'suspend'.", "System returned from sleep operation 'suspend'."),
            ("rg35xxh-panel.service: Failed with result 'timeout'.",
             "rg35xxh-panel.service: Failed with result 'timeout'."),
        )
        for before, after in cases:
            with self.subTest(line=before):
                self.assertEqual(redact.redact_line(before), after)

    def test_diagnostic_mode_keeps_redacted_lines(self):
        # Real kernel, service and sound lines from an RG35XX H, plus lines that carry chosen names.
        cases = (
            ("KASLR disabled due to lack of seed", "KASLR disabled due to lack of seed"),
            ("panel-mipi spi0.0: supply io not found, using dummy regulator",
             "panel-mipi spi0.0: supply io not found, using dummy regulator"),
            ("sunxi-mmc 4021000.mmc: card claims to support voltages below defined range",
             "sunxi-mmc 4021000.mmc: card claims to support voltages below defined range"),
            ("WARNING: drivers/gpu/drm/drm_mode_object.c:46 at drm_mode_object_add+0x84/0x8c, "
             "CPU#0: kworker/u16:2/47",
             "WARNING: drivers/gpu/drm/drm_mode_object.c:46 at drm_mode_object_add+0x84/0x8c, "
             "CPU#0: kworker/u16:2/47"),
            ("x29: ffff8000822c3510 x28: 0000000000000033 x27: ffff00000497b080", None),
            (" drm_mode_object_add+0x84/0x8c (P)", None),
            ("Call trace:", None),
            ("pstate: 60000005 (nZCv daif -PAN -UAO -TCO -DIT -SSBS BTYPE=--)", None),
            ("wp-node: failed to create node from factory 'spa-node-factory'",
             "wp-node: failed to create node from factory 'spa-node-factory'"),
            ("/usr/lib/udev/rules.d/90-alsa-restore.rules:18 GOTO=\"alsa_restore_std\" has no matching label, ignoring.",
             "<path>:18 GOTO=\"alsa_restore_std\" has no matching label, ignoring."),
            ("usb 1-1: Product: River's Phone", "usb 1-1: Product: <name>"),
            ("usb 1-1.2: Manufacturer: Acme", "usb 1-1.2: Manufacturer: <name>"),
            ("usb 1-1: SerialNumber: 0123456789", "usb 1-1: SerialNumber: <serial>"),
            ("input: River's Keyboard as /devices/platform/soc/usb1/1-1/input/input9",
             "input: <name> as <path>"),
            ("hid-generic 0005:045E:02E0.0001: input,hidraw0: BLUETOOTH HID v0.01 Gamepad "
             "[Sam's Controller] on 24:6f:28:aa:bb:cc",
             "hid-generic 0005:045E:02E0.0001: input,hidraw0: BLUETOOTH HID v0.01 Gamepad [<name>] on <mac>"),
            ("rfcomm: device name=Living room speaker", "rfcomm: device name=<name>"),
            ("bt: connected, name: Kitchen speaker; rssi -40", "bt: connected, name: <name>; rssi -40"),
            ("Failed to mount 'Holiday photos 2026'", "Failed to mount '<text>'"),
            ("pocket-test: river logged in", "<host>: <user> logged in"),
        )
        for before, after in cases:
            with self.subTest(line=before):
                self.assertEqual(redact.redact_line(before, strict=False), after)
        # Strict mode (network daemons, session logs) is unchanged.
        self.assertIsNone(redact.redact_line("KASLR disabled due to lack of seed"))

    def test_ambiguous_lines_are_dropped(self):
        lines = (
            "wlan0: Associated with The Cafe Guest Network",
            "wlan0: Trying to associate with SSID Library private network",
            "device (garage-camera): state change: config -> activated",
            "wlan0: IPv4 address 192.0.2.32 obtained from Office Gateway",
            "wlan0: IPv6 address fe80::this-isnt-an-address added",
            "bluetoothd: Registered endpoint for Peter's speaker",
            "rg35xxh-switchbt: disconnected: Mall Gamepad",
            "Failed to start session for user another-person",
            "Failed to start Backup for Sam's documents",
            "chromium[1780]: last page was https://example.org/health?q=appointment",
            "waybar: failed to read Photos from this weekend.webp",
            "could not open /home/river/My Photos/school.png",
            "Traceback (most recent call last):",
            "2026-12-03 11:04:45,100 DEBUG key 0x2d gamepad -> down",
            "clipboard owner changed: some text",
            "macro 'private-name': 4 steps",
            "[2026-12-03 11:04:45.100] [error] window title: private document",
            'rg35xxh-panel: panel.txt: unknown value "my name", using auto',
            "PM: suspend exit\nuser typed a password",
            "PM: suspend exit\x1b[31m",
            "PM: suspend exit\u202e",
            "PM: suspend exit \ufffd",
            "PM: suspend exit " + "x" * 4096,
            "",
            None,
        )
        for line in lines:
            with self.subTest(line=repr(line)[:100]):
                self.assertIsNone(redact.redact_line(line))
