from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from handtop_datetime import system


def test_keeps_nested_ids_and_groups_by_first_component():
    assert system.parse_zones(
        " America/New_York \r\nAsia/Seoul\nAmerica/Argentina/Buenos_Aires\n"
        "Etc/UTC\nUTC\nAmerica/New_York\n\nCET\nEtc/GMT+10\n"
    ) == {
        "UTC": ["UTC"],
        "America": ["America/Argentina/Buenos_Aires", "America/New_York"],
        "Asia": ["Asia/Seoul"],
        "Other": ["CET"],
        "Etc": ["Etc/GMT+10"],
    }


def test_display_labels_and_utc_alias():
    assert system.parse_zones("Etc/UTC\n") == {"UTC": ["Etc/UTC"]}
    assert system.zone_name("Etc/UTC") == "UTC"
    assert system.zone_name("America/Argentina/Buenos_Aires") == "America / Argentina / Buenos Aires"
    assert system.zone_name("America/New_York") == "America / New York"
    assert system.parse_zones("\n") == {}


@pytest.mark.parametrize(("response", "label"), [
    ("yes", "Synchronised"),
    ("no", "Not synchronised yet"),
    ("", "Sync status unknown"),
])
def test_sync_status(monkeypatch, response, label):
    def run(args, **kwargs):
        assert args == [
            "timedatectl", "--no-pager", "--no-ask-password",
            "show", "-p", "NTPSynchronized", "--value",
        ]
        assert kwargs["check"] and kwargs["timeout"] == 5
        return subprocess.CompletedProcess(args, 0, stdout=response + "\n")

    monkeypatch.setattr(subprocess, "run", run)
    assert system.sync_status() == label


@pytest.mark.parametrize("error", [
    FileNotFoundError("timedatectl"),
    subprocess.CalledProcessError(1, ["timedatectl"]),
    subprocess.TimeoutExpired(["timedatectl"], 5),
])
def test_sync_query_failure(monkeypatch, error):
    def timedatectl(*_args):
        raise error

    monkeypatch.setattr(system, "timedatectl", timedatectl)
    assert system.sync_status() == "Sync status unknown"


def test_set_zone_is_bounded_and_noninteractive(monkeypatch):
    def run(args, **kwargs):
        assert args == [
            "timedatectl", "--no-pager", "--no-ask-password", "--",
            "set-timezone", "America/Argentina/Buenos_Aires",
        ]
        assert kwargs["check"] and kwargs["timeout"] == 5
        return subprocess.CompletedProcess(args, 0, stdout="")

    monkeypatch.setattr(subprocess, "run", run)
    system.set_zone("America/Argentina/Buenos_Aires")


def test_search_matches_word_prefixes_across_nested_names():
    groups = system.parse_zones("\n".join([
        "Asia/Seoul", "Asia/Tokyo", "America/New_York", "America/North_Dakota/New_Salem",
        "America/Argentina/Buenos_Aires", "Europe/Berlin", "UTC"]))
    zones = lambda text: [zone for _, zone in system.search(groups, text)]
    assert zones("seo") == ["Asia/Seoul"]
    assert zones("SEOUL") == ["Asia/Seoul"]
    assert zones("new") == ["America/North_Dakota/New_Salem", "America/New_York"]   # by city name
    assert zones("new y") == ["America/New_York"]
    assert zones("buenos ai") == ["America/Argentina/Buenos_Aires"]
    assert zones("argentina") == ["America/Argentina/Buenos_Aires"]
    assert zones("utc") == ["UTC"]
    assert zones("") == [] and zones("   ") == []
    assert zones("xyz") == []


def test_search_lists_cities_starting_with_the_word_first_and_labels_the_region():
    groups = system.parse_zones("America/Santiago\nAsia/Seoul\nEurope/Berlin")
    results = system.search(groups, "s")
    assert [zone for _, zone in results] == ["America/Santiago", "Asia/Seoul"]
    assert results[1][0] == "Seoul  ·  Asia"
