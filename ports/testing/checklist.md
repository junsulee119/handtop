# Tester checklist

About 15 minutes on your handheld. Go in this order: later steps rely on earlier ones. Write down
what doesn't work, then send each problem with the Reporter (step 10) and the results with the
**Test report** form. New to testing? Start with [docs/testing.md](../../docs/testing.md).

Mark each step **works**, **doesn't work**, **not tested**, or "not on this model".

1. **First boot.** The Handtop boot screen shows, then the desktop with the taskbar at the bottom.
   Wi-Fi from `wifi.txt` connects (taskbar icon). The first boot takes longer than later ones.
2. **Screen.** The desktop fills the whole screen, the right way up, nothing cut off, text sharp.
   F + Vol+ / Vol− change the brightness.
3. **Buttons.** Press each button and check it does its job on the desktop: D-pad moves the
   pointer, A clicks, B right-clicks, X opens the keyboard, L1 is Escape, R1 Enter, R2 Backspace,
   Start switches to gamepad mode (hold Start to come back), Vol+ / Vol− change the volume,
   F + Vol the brightness, a tap of Power opens the power menu. Note any that do the wrong thing
   or nothing. (The drawing in Apps → Controls doesn't light up on a press: it lights the button
   under the pointer, for changing it. [Why](../../docs/questions.md).)
4. **Sticks** (if your model has them). In Controls → Advanced → Sticks, every direction moves,
   and the stick comes back to the centre without the pointer drifting. Stick clicks (L3 / R3), if the sticks click.
5. **Pointer and typing.** Move the pointer, click, scroll a long page. Open the on-screen keyboard
   (X), type in Apps → Text Editor, copy and paste a word.
6. **Wi-Fi and Bluetooth.** Open a web page in the Web Browser. Pair a Bluetooth controller,
   headphones or a mouse (taskbar → Bluetooth icon).
7. **Sound.** A sound from the speaker (Music or Videos), then headphones if you have them; the
   volume keys change it.
8. **Sleep.** Tap power → **Sleep**: the screen goes off; tap power again: it wakes. If your model has a
   lid, close and open it. Then let the screen time out on its own.
9. **Power.** The battery icon shows a sensible level and changes while charging. Turn Battery
   saver on and off (tap the battery). Restart, then shut down from the power menu.
10. **Something wrong?** Apps → **Reporter** → Report a problem. One report per problem; it adds
    your model and logs for you, and you see everything before it's sent.
11. **Extras, if you have time.**
    - HDMI (if your model has it): plug in a monitor, unplug it.
    - Videos on a fresh image. Play the H.264, HEVC and VP9 samples. Check for smooth motion
      and correct colours. Note the clip and codec if one fails. For a [VPU check](../../docs/video-decode.md),
      run `mpv ~/Videos/*` in Terminal and look for `Using hardware decoding (drm)` for each clip.
    - Music and Image Viewer. Play Mozart and open the photos in Pictures.
    - Gamepad mode. Open [Doom](../../docs/apps/doom.md) and choose Freedoom. Tap Start for
      gamepad mode, start a game, move and turn. Tap Start to open the menu and quit. Hold
      Start for a second to return to desktop mode. Launch the game again and open the menu with L1.
    - External Controller: try one mode (Bluetooth or USB) with a phone, PC or console.
    - Vibration: Controls → Pointer & more → move the vibration slider; it buzzes (if your model has a motor).
    - Apps → Update: says it's up to date.
12. **Test report.** Fill in the [Test report form](https://github.com/junsulee119/handtop/issues/new?template=test-report.yml)
    with the image file name and its SHA-256, your results, and links to the problems you reported.

Thank you! Every report moves your model a step closer to "supported" ([ports/README.md](../README.md)).
