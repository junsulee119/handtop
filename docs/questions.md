# Questions and answers

What testers and users have run into, so the next person doesn't have to find out the hard way. Each answer credits the person who found it, with a link to their original post. Found something worth adding? Open an issue or send a report with the Reporter.

## Apps and the desktop

### The Controls app doesn't light up when I press a button
That's by design: the drawing is for picking what a button does, not for testing it. A button lights up when the pointer is over it and it can be changed; click it to change it. Your buttons work if they work on the desktop. A live button test, a clearer highlight and per-model drawings are planned ([apps/controls.md](apps/controls.md#planned)).

Credit: [StoneLeprecon](https://github.com/StoneLeprecon), [RG35XX SP test report (#66)](https://github.com/junsulee119/handtop/issues/66).

### "Reconfigure desktop" in the right-click menu does nothing
It reloads the desktop's (labwc's) settings files, which you normally never edit, so nothing visible happens. v0.6.2 removes it from the menu.

Credit: [StoneLeprecon](https://github.com/StoneLeprecon), [RG35XX SP test report (#66)](https://github.com/junsulee119/handtop/issues/66).

### A game doesn't react to the controller
Fixed in v0.6.1: the game controller is there from the start, so a game started in desktop mode sees it too. In the game's controller settings, pick **Microsoft X-Box 360 pad** (not "H700 Gamepad"), then press Start for gamepad mode.

Credit: [us3r-d0e5nt-3x1st](https://github.com/us3r-d0e5nt-3x1st), [the report (#11)](https://github.com/junsulee119/handtop/issues/11) and [finding the cause](https://github.com/junsulee119/handtop/issues/11#issuecomment-7052300520).

### Bluetooth headphones pair but don't connect ("no audio endpoints")
Handtop v0.6.1 and earlier lack PipeWire's Bluetooth audio plugin, so headphones and speakers pair but have nothing to connect to. v0.6.2 includes it. On an older card, install it in the Terminal with `sudo apt install libspa-0.2-bluetooth`, then restart the handheld.

Credit: a report sent with the Reporter ([#69](https://github.com/junsulee119/handtop/issues/69)).

## Updates

### The screen went black during "Restart and install"
The update installs while the handheld restarts, so this can take a while. Leave it on. If it is switched off anyway, the next start goes back and continues the install. On the RG35XX SP a tester saw only a black screen with a blinking cursor for several minutes; after a restart the update finished. It couldn't be reproduced; the possible causes and what to send if it happens to you are in [services/update.md](services/update.md#open-report-a-black-screen-with-a-cursor-for-minutes-66). A message as soon as the install starts, and progress while it runs, are planned.

Credit: [StoneLeprecon](https://github.com/StoneLeprecon), [RG35XX SP test report (#66)](https://github.com/junsulee119/handtop/issues/66).

### Update says "apt-get -s failed (100)" and "unmet dependencies"
A package installed by hand (for example a downloaded `.deb`) needs something that isn't installed, so apt refuses to plan anything until that's fixed. Seen with LocalSend, which needs `xdg-user-dirs`. In the Terminal, run `sudo apt --fix-broken install`, read what it will install or remove, and confirm; then open Update again.

Credit: [LukaTV939](https://github.com/LukaTV939), [the LocalSend find (#32)](https://github.com/junsulee119/handtop/issues/32#issuecomment-7551704454).

## Installing more software

### Is there an app store?
Not yet. Handtop is Debian, so `sudo apt install <package>` in the Terminal installs most of Debian's (arm64) software. A graphical store is an idea, not a plan yet.

Credit: [StoneLeprecon](https://github.com/StoneLeprecon), [RG35XX SP test report (#66)](https://github.com/junsulee119/handtop/issues/66) and [a Reddit comment](https://www.reddit.com/r/SBCGaming/comments/1yfrx3e/comment/19tuqok3uintv/) by Leprecon.

### Pi-Apps
It can be installed and works, but a tester had trouble with it and the default terminal (foot) before getting it to run.

Credit: Leprecon, [a comment on the v0.6.0 Reddit post](https://www.reddit.com/r/SBCGaming/comments/1yfrx3e/comment/19tuqok3uintv/).

### Steam (through Box64 / Box86)
Don't. A tester tried it through Pi-Apps: the installer ran for half an hour, swap on the microSD card grew past 2 GB, and the pointer lagged by seconds until they pulled the plug. These handhelds have 1 GB of RAM, and Steam runs here only under x86 emulation (Steam's own ARM build is experimental).

Credit: Leprecon, [a comment on the v0.6.0 Reddit post](https://www.reddit.com/r/SBCGaming/comments/1yfrx3e/comment/19tuqok3uintv/).

## Hardware

### Charging through a USB-C hub or dongle
On the RG35XX SP, a keyboard and mouse work through a USB-C dongle (even with no charger on it), but the handheld doesn't charge through it: tried with three dongles. The SP has one USB-C port, and while it runs a keyboard or mouse it supplies power instead of taking it; charging through a dongle would need USB Power Delivery, which this hardware doesn't have. Charge first, or charge between sessions.

Credit: [StoneLeprecon](https://github.com/StoneLeprecon), [the dongle find](https://github.com/junsulee119/handtop/issues/66#issuecomment-7546689302) and [the follow-up tests](https://github.com/junsulee119/handtop/issues/66#issuecomment-7553683672) (#66).
