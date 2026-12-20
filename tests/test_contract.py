"""The interface contract, as a test. Owned by the coordinator; tasks never edit it.

Checks that every public function in docs/INTERFACES.md exists with exactly the agreed argument
names, in order: uavrt_sim's own (the tag scenario format, tag_signal), and the parts of rf_prop
that uavrt_sim relies on, so a new rf_prop version that changes them fails here first. If a task
believes a signature is wrong, it says so in its report (docs/reports/) instead of changing it.
"""

import inspect

import pytest

from rf_prop import antenna, blend, geometry, link, rng, terrain, terrain_model, tworay
from uavrt_sim.models import scenario, tag_signal

CONTRACT = {
    geometry: {
        "geodetic_to_enu": ["lat_deg", "lon_deg", "amsl_m", "origin"],
        "enu_to_geodetic": ["east_m", "north_m", "up_m", "origin"],
        "ground_distance_m": ["lat1_deg", "lon1_deg", "lat2_deg", "lon2_deg"],
        "azimuth_deg": ["lat1_deg", "lon1_deg", "lat2_deg", "lon2_deg"],
        "look_angles": ["observer", "target"],
        "body_to_enu": ["attitude"],
    },
    terrain: {
        "ensure_dem": ["site", "source_names"],
        "terrain_profile": ["dem", "tag_lat_deg", "tag_lon_deg", "drone_lat_deg", "drone_lon_deg", "clutter", "spacing_m"],
    },
    tworay: {
        "ground_constants": ["ground_type", "frequency_hz"],
        "reflection_coefficient": ["grazing_angle_deg", "frequency_hz", "ground", "polarization"],
        "two_ray": [
            "tx_height_agl_m", "rx_height_agl_m", "ground_distance_m", "frequency_hz",
            "ground", "polarization", "tx_amplitude_gain", "rx_amplitude_gain",
        ],
    },
    terrain_model: {
        "terrain_loss": [
            "profile", "frequency_hz", "tx_height_agl_m", "rx_height_agl_m", "polarization",
            "location_pct", "time_pct", "model", "refractivity_lapse_n_units_per_km",
            "sea_level_refractivity_n_units",
        ],
    },
    antenna: {
        "isotropic": [],
        "half_wave_dipole": [],
        "short_dipole": [],
        "load_pattern_csv": ["path"],
        "antenna_axes_enu": ["mount", "attitude", "swing_tilt_deg", "swing_azimuth_deg"],
        "gain_toward": ["pattern", "axes_enu", "direction_east", "direction_north", "direction_up"],
    },
    blend: {
        "blend_weight": ["ground_distance_m", "start_m", "end_m"],
        "blend_loss_db": ["near_loss_db", "far_loss_db", "ground_distance_m", "start_m", "end_m"],
    },
    rng: {"stream": ["seed", "name"]},
    scenario: {
        "load_site": ["path"],
        "load_scenario": ["path"],
        "elevation_order": ["scenario"],
        "with_elevation": ["scenario", "names"],
        "data_dir": [],
    },
    link: {"received_power": ["scenario", "transmitter", "platform", "attitude"]},
    tag_signal: {
        "true_interval_s": ["timing"],
        "tag_phases_s": ["tags", "rng"],
        "pulse_envelope": ["t_s", "width_s", "rise_s"],
        "pulse_iq": ["t_s", "pulse", "stream_offset_hz", "power_iq2", "carrier_phase_rad"],
        "noise_iq": ["n_samples", "noise_iq2_per_hz", "sample_rate_hz", "rng"],
        "dbm_to_iq2": ["power_dbm", "scale_db"],
    },
}

CASES = [(mod, name, params) for mod, funcs in CONTRACT.items() for name, params in funcs.items()]


@pytest.mark.parametrize("mod,name,params", CASES, ids=[f"{m.__name__.split('.')[-1]}.{n}" for m, n, _ in CASES])
def test_signature(mod, name, params):
    fn = getattr(mod, name, None)
    assert fn is not None, f"{mod.__name__}.{name} is missing"
    assert list(inspect.signature(fn).parameters) == params


def test_dem_methods():
    assert list(inspect.signature(terrain.Dem.from_site).parameters) == ["site", "source_names"]
    assert list(inspect.signature(terrain.Dem.elevation_amsl_m).parameters) == ["self", "lat_deg", "lon_deg"]
    assert list(inspect.signature(terrain.Dem.source_name).parameters) == ["self", "lat_deg", "lon_deg"]
    assert isinstance(inspect.getattr_static(terrain.Dem, "resolution_m"), property)


def test_link_class():
    assert list(inspect.signature(link.Link).parameters) == ["scenario", "dem"]
    assert list(inspect.signature(link.Link.received_power).parameters) == ["self", "transmitter", "platform", "attitude"]


def test_tag_layer_on_rf_prop():
    from rf_prop import scenario as core

    assert issubclass(scenario.TagSpec, core.TransmitterSpec)
    assert issubclass(scenario.ReceiverSpec, core.ReceiverSpec)
    assert issubclass(scenario.ScenarioSpec, core.ScenarioSpec)
    assert list(scenario.TagSpec.__dataclass_fields__)[-4:] == ["pulse", "timing", "detector_setting", "direction"]
    assert list(scenario.DirectionSpec.__dataclass_fields__) == ["peak_to_peak_db", "above_elevation_deg"]
    assert list(scenario.ReceiverSpec.__dataclass_fields__)[-3:] == ["tuned_frequency_hz", "detector", "report_loss_fraction"]
    assert list(scenario.PulseSpec.__dataclass_fields__) == ["width_s", "rise_s", "frequency_offset_hz", "level_jitter_db"]
    assert list(scenario.DetectorSpec.__dataclass_fields__) == ["model", "setting"]
    assert list(scenario.ScenarioSpec.__dataclass_fields__)[-1] == "takeoff"
    assert list(scenario.TakeoffSpec.__dataclass_fields__) == ["lat_deg", "lon_deg"]
    from uavrt_sim.models import link_fields

    fields = set(link.LinkResult.__dataclass_fields__)
    assert set(link_fields.COLUMN_TO_FIELD.values()) <= fields


def test_pulse_train_class():
    assert list(inspect.signature(tag_signal.PulseTrain).parameters) == ["timing", "phase_s", "timing_rng", "phase_rng"]
    for name in ("peek", "next"):
        assert list(inspect.signature(getattr(tag_signal.PulseTrain, name)).parameters) == ["self"]
    assert list(inspect.signature(tag_signal.PulseTrain.until).parameters) == ["self", "end_s"]
    assert [f for f in tag_signal.Pulse.__dataclass_fields__] == ["index", "start_s", "carrier_phase_rad"]


def test_cli_dispatches_known_commands():
    from uavrt_sim import cli

    assert set(cli.COMMANDS) == {"prefetch", "volume", "section", "export", "view", "figures", "fast"}
    assert cli.main([]) == 0


def test_signal_file_layout_names():
    from rf_prop.io import signal_files as sf

    assert sf.VOLUME_SCHEMA == "signal_volume/1" and sf.SECTION_SCHEMA == "signal_section/1"


def test_ground_types_unchanged():
    assert tworay.GROUND_TYPES == ("sea_water", "fresh_water", "wet_ground", "medium_dry_ground", "very_dry_ground")
