"""System timezone choices and synchronization status."""

import subprocess


SYNC_UNKNOWN = "Sync status unknown"
UTC_ZONES = ("UTC", "Etc/UTC")


def timedatectl(*args):
    result = subprocess.run(
        ["timedatectl", "--no-pager", "--no-ask-password", *args],
        capture_output=True, text=True, errors="replace", check=True, timeout=5,
    )
    return result.stdout.strip()


def zone_name(zone):
    if zone in UTC_ZONES:
        return "UTC"
    return zone.replace("/", " / ").replace("_", " ")


def parse_zones(output):
    """Group the unchanged timezone IDs by the first component, including nested names."""
    zones = {line.strip() for line in output.splitlines() if line.strip()}
    groups = {}
    for utc in UTC_ZONES:
        if utc in zones:
            groups["UTC"] = [utc]
            break
    for zone in sorted(zones.difference(UTC_ZONES), key=str.casefold):
        region, separator, _city = zone.partition("/")
        groups.setdefault(region if separator else "Other", []).append(zone)
    return groups


def _words(text):
    return text.casefold().replace("/", " ").replace("_", " ").replace("-", " ").split()


def search(groups, text):
    """Timezones whose name has a word starting with each typed word, as (caption, zone).

    "seo" finds Asia/Seoul, "new y" America/New_York, "argentina bue"
    America/Argentina/Buenos_Aires. Cities whose own name starts with the first word come first.
    """
    query = _words(text)
    if not query:
        return []
    found = []
    for zones in groups.values():
        for zone in zones:
            words = _words("UTC" if zone in UTC_ZONES else zone)
            if all(any(w.startswith(q) for w in words) for q in query):
                region, _, city = zone.rpartition("/")
                city_name = city.replace("_", " ")
                caption = city_name if not region else f"{city_name}  ·  {zone_name(region)}"
                first = 0 if city_name.casefold().startswith(query[0]) else 1
                found.append((first, city_name.casefold(), zone, caption))
    found.sort()
    return [(caption, zone) for _, _, zone, caption in found]


def list_zones():
    return parse_zones(timedatectl("list-timezones"))


def sync_status():
    try:
        value = timedatectl("show", "-p", "NTPSynchronized", "--value")
    except (OSError, subprocess.SubprocessError):
        return SYNC_UNKNOWN
    return {
        "yes": "Synchronised",
        "no": "Not synchronised yet",
    }.get(value, SYNC_UNKNOWN)


def set_zone(zone):
    timedatectl("--", "set-timezone", zone)
