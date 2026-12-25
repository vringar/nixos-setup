"""home/python_scripts/follow_sun.py, run the way Home Assistant runs it: as a
bare script handed `hass` and `data`."""

from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = Path(__file__).parent.parent / "home/python_scripts/follow_sun.py"
LIVING, HALLWAY = "light.living_room_lamps", "light.hallway_lamps"
LIVING_SLIDER = "input_number.living_room_night_level"
HALLWAY_SLIDER = "input_number.hallway_night_level"
LAMPS = {LIVING: LIVING_SLIDER, HALLWAY: HALLWAY_SLIDER}


def run(sun, lamps, living_level=40, sliders=LAMPS, **data):
    """The brightness each lamp was set to. `lamps` maps a lamp to its
    brightness before (None: off)."""
    states = {
        "sun.sun": SimpleNamespace(state="", attributes={"elevation": sun}),
        LIVING_SLIDER: SimpleNamespace(state=f"{living_level}.0", attributes={}),
        HALLWAY_SLIDER: SimpleNamespace(state="60.0", attributes={}),
    }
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
    exec(code, {"hass": hass, "data": {"lamps": sliders, **data}})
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


def test_a_moved_slider_takes_only_its_own_lamp_along():
    lamps = {LIVING: 102, HALLWAY: 153}
    moved = {"slider_moved": LIVING_SLIDER, "slider_before": 40.0}
    assert run(-20, lamps, living_level=20, **moved) == {LIVING: 51}


def test_a_moved_slider_leaves_a_lamp_set_by_hand_alone():
    moved = {"slider_moved": LIVING_SLIDER, "slider_before": 40.0}
    assert run(-20, {LIVING: 200}, living_level=20, **moved) == {}


def test_a_moved_slider_changes_nothing_by_day():
    moved = {"slider_moved": LIVING_SLIDER, "slider_before": 40.0}
    assert run(30, {LIVING: 255}, living_level=20, **moved) == {}


# Two bulbs in one room.
INNER, OUTER = "light.inner_bulb", "light.outer_bulb"
ROOM = {INNER: LIVING_SLIDER, OUTER: LIVING_SLIDER}


def test_a_returning_bulb_is_set_and_its_neighbour_left_alone():
    lamps = {INNER: 102, OUTER: 255}
    assert run(-20, lamps, sliders=ROOM, switched_on=OUTER) == {OUTER: 102}


def test_a_bulb_set_by_hand_does_not_stop_its_neighbour_fading():
    lamps = {INNER: 80, OUTER: 255}
    assert run(2.6, lamps, sliders=ROOM, sun_before=7) == {OUTER: 178}


def test_a_slider_takes_all_its_bulbs_along():
    lamps = {INNER: 102, OUTER: 102}
    moved = {"slider_moved": LIVING_SLIDER, "slider_before": 40.0}
    assert run(-20, lamps, living_level=20, sliders=ROOM, **moved) == {
        INNER: 51,
        OUTER: 51,
    }
