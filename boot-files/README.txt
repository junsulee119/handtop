Handtop (Debian desktop for Anbernic H700 handhelds) - boot partition
======================================================================

Files you may edit on this partition (from Windows):
  wifi.txt               Wi-Fi network. Imported at next boot, password is then removed from the file.
                         Set TIMEZONE=Asia/Seoul (for example) to choose a timezone at boot.
  rg35xxh-input.conf     Controls rescue: all commented out. A line you uncomment wins over
                         Apps > Controls. Controls broken? Uncomment use_app_settings = no.
  panel.txt              Screen panel (only on models with two panels): auto (default)
                         or one of the variants listed in the file.
  recovery.txt           After an update went wrong: go back to the previous controls driver
                         or Handtop release, without using the screen or buttons.
  logs\boot-NNNN.txt     Diagnostic logs of the last 5 boots (written by the device).

Screen garbled or black?  Some models come with one of two screens. The handheld picks
  the right one by itself and restarts once if it had to switch (logs\panel.txt).
  If the screen stays garbled and this card has panel.txt, write the variant for your
  model listed in panel.txt instead of auto (use "Safely remove" / Eject before taking
  the card out).

Login: user "rg", password "rg35xxh". SSH is off: turn it on with Apps > Enable SSH
(it asks you to choose your own password first).
Do not edit KERNEL, dtb*.img or extlinux\ unless you know what you are doing.

Disclaimer: Handtop is an unofficial hobby project, not affiliated with or endorsed by
Anbernic, ROCKNIX, Nintendo, Microsoft or anyone else named; product names are trademarks of
their owners. It comes "as is", without warranty: use it at your own risk (full text: README
on https://github.com/junsulee119/handtop).
