#!/bin/bash
# Run all rootfs build steps in order.
set -euo pipefail
cd "$(dirname "$0")"
bash ./00-host-deps.sh
bash ./01-fetch-rocknix.sh
bash ./02-extract-rocknix.sh
bash ./03-debootstrap.sh
bash ./04-install-packages.sh
bash ./04b-nwg-drawer.sh
bash ./04c-v4l2-ffmpeg.sh
bash ./04e-va-api.sh
bash ./05-configure-base.sh
bash ./06-hardware.sh
bash ./06b-cedrus.sh
bash ./06c-ffs-xinput.sh
bash ./06d-joypad.sh
bash ./06e-uhid.sh
bash ./07-desktop.sh
bash ./07b-osd.sh
bash ./07c-bootsplash.sh
bash ./07d-theme.sh
bash ./07e-media.sh
bash ./07f-update-app.sh
bash ./07g-profiles.sh
bash ./07h-reporter.sh
bash ./07i-datetime.sh
bash ./07j-doom.sh
bash ./08-input.sh
bash ./09-services.sh
bash ./09b-packages.sh
