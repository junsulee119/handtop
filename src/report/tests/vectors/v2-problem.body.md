Speaker silent after sleep.

| Field | Value |
| --- | --- |
| Model | rg35xx-h |
| RAM | ddr4 |
| Panel | regular |
| Platform | h700 |
| Handtop | 0.6.0 |
| Image | 20261204 |
| Category | Sound |

### Failed services

- `alsa-restore.service`

<details><summary>Recent events (6 lines, times in UTC)</summary>

```text
--- previous boot ---
23:58:01 E kernel: mmc0: error -110 whilst initialising SD card
23:58:01 W         mmc0: card claims to support voltages below defined range
--- this boot ---
05:00:12 W wireplumber: wp-node: failed to create node from factory 'spa-node-factory' (repeated 2 times)
05:00:12 W              pw.resource: can't create node: No such file or directory
05:00:13   rg35xxh-panel: rg35xxh-panel: dtb.img matches the screen panel (regular; board pin PE6 = 1 (regular panel))
--:--:--   waybar: DSI-1 was removed
```

</details>

<sub>Sent from the Handtop reporter · report 6f1c2b3a-4d5e-4f60-8a7b-9c0d1e2f3a4b</sub>
