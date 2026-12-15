"""uavrt-sim runs rf_prop's commands with UAV-RT's scenario loader."""

from pathlib import Path

import pytest

from rf_prop.maps import prefetch
from uavrt_sim import cli
from uavrt_sim.models import scenario as scn

ROOT = Path(__file__).resolve().parents[1]


def test_help_names_uavrt_sim(capsys):
    assert cli.main([]) == 0
    assert "usage: uavrt-sim <command>" in capsys.readouterr().out
    with pytest.raises(SystemExit) as e:
        cli.main(["section", "--help"])
    assert e.value.code == 0
    assert "usage: uavrt-sim section" in capsys.readouterr().out


def test_scenario_files_are_read_with_the_tag_loader():
    site, names, sc = prefetch.load_target(ROOT / "scenarios" / "example-ponui.yaml", scn.load_scenario)
    assert isinstance(sc, scn.ScenarioSpec) and sc.tags[0].pulse is not None
    assert names == ("glo30",)
