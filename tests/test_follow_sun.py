"""home/python_scripts/follow_sun.py, run the way Home Assistant runs it: as a
bare script handed `hass` and `data`."""

from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = Path(__file__).parent.parent / "home/python_scripts/follow_sun.py"
LIVING, HALLWAY = "light.living_room_lamps", "light.hallway_lamps"
NIGHT_LEVELS = {LIVING: 40, HALLWAY: 60}


def run(sun, lamps, **data):
    """The brightness each lamp was set to. `lamps` maps a lamp to its
    brightness before (None: off)."""
    states = {"sun.sun": SimpleNamespace(state="", attributes={"elevation": sun})}
    for lamp, brightness in lamps.items():
        states[lamp] = SimpleNamespace(
            state="off" if brightness is None else "on",
            attributes={"brightness": brightness},
        )
    calls = {}

    def call(domain, service, fields):
        assert (domain, service) == ("light", "turn_on")
        calls[fields["entity_id"]] = fields["brightness"]

    hass = SimpleNamespace(
        states=SimpleNamespace(get=states.get), services=SimpleNamespace(call=call)
    )
    code = compile(SCRIPT.read_text(), str(SCRIPT), "exec")
    exec(code, {"hass": hass, "data": {"night_levels": NIGHT_LEVELS, **data}})
    return calls


@pytest.mark.parametrize(
    "sun, living, hallway",
    [(40, 255, 255), (6, 255, 255), (2.6, 178, 204), (-0.8, 102, 153), (-50, 102, 153)],
)
def test_level_for_the_height_of_the_sun(sun, living, hallway):
    assert run(sun, {LIVING: 1, HALLWAY: 1}) == {LIVING: living, HALLWAY: hallway}


def test_fades_as_the_sun_sets():
    assert run(2.6, {LIVING: 255, HALLWAY: 255}, sun_before=7) == {
        LIVING: 178,
        HALLWAY: 204,
    }


def test_never_turns_a_lamp_on():
    assert run(2.6, {LIVING: None, HALLWAY: 255}, sun_before=7) == {HALLWAY: 204}


def test_leaves_a_lamp_set_by_hand_alone():
    assert run(2.6, {LIVING: 80, HALLWAY: 255}, sun_before=7) == {HALLWAY: 204}


def test_tolerates_rounding_by_the_bulb():
    assert run(2.6, {LIVING: 248}, sun_before=7) == {LIVING: 178}


def test_sends_nothing_while_the_level_stays_the_same():
    assert run(-20, {LIVING: 102, HALLWAY: 153}, sun_before=-19) == {}


def test_switching_a_lamp_on_sets_only_that_lamp():
    assert run(-20, {LIVING: 80, HALLWAY: 255}, switched_on=HALLWAY) == {HALLWAY: 153}


def test_skips_a_lamp_home_assistant_does_not_know():
    assert run(-20, {HALLWAY: 255}) == {HALLWAY: 153}
