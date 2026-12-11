# 2026-12-09: USB host mode on the RG35XX SP

Source: a tester's RG35XX SP test report and follow-up, [#66](https://github.com/junsulee119/handtop/issues/66) ([first comment](https://github.com/junsulee119/handtop/issues/66#issuecomment-7546689302), [follow-up](https://github.com/junsulee119/handtop/issues/66#issuecomment-7553683672)). Unit: RG35XX SP, DDR4, Handtop v0.6.0 (`handtop-20261208-v0.6.0-rg35xx-sp.img.xz`). The tester's own use, not the step-by-step [../usb-otg-host.md](../usb-otg-host.md) test: no readings of the ID pin or the 5 V switch.

## What the tester saw

| Setup | Keyboard and mouse | Handheld charging |
|---|---|---|
| USB-C dongle with a keyboard and a mouse, charger on the dongle | work | no |
| The same, no charger on the dongle | work | – |
| Three different dongles | work with each | none charged it |

## Result

- **Host mode works on the SP's only USB-C port**, and **the port supplies 5 V to the connector**: the keyboard and mouse worked through the dongle with no charger plugged into it. This is the per-model check the [RG35XX H report](2026-11-18-usb-otg-host-rg35xx-h.md#result) left open for the one-port models.
- **No charging while hosting**, with any of the three dongles. Expected: the port supplies power while it is a host, and the H700 boards have no USB Power Delivery ([evidence/h700.md](../../evidence/h700.md#usb)).

## Not done

No readings (ID pin, `usb0-vbus`, `lsusb`), no hub with more devices, no External Controller USB mode afterwards. Ask an SP tester to run [../usb-otg-host.md](../usb-otg-host.md) if those are needed.
