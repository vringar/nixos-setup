# Dims bulbs with the sun: 100 % by day, fading to each one's night level over
# roughly the last hour before sunset, and back up after sunrise. It never turns
# a bulb on. A "lamp" below is one light entity, here a single bulb.
#
# Home Assistant runs this as python_script.follow_sun, in a sandbox that allows
# no imports. The automations in ../home-assistant.nix start it with:
#   lamps          the night level slider of each lamp
#   switched_on    this lamp was just turned on: set only this one
#   sun_before     the sun moved from this height
#   slider_moved   this slider moved ...
#   slider_before  ... from this level
# After the sun or a slider moved, a lamp set by hand is left alone. With only
# `lamps`, every lamp that is on is set.

DAY_LEVEL = 100
# Height of the sun in degrees. It counts as set at -0.8, not 0, because the air
# bends its light.
FADE_START = 6
SUNSET = -0.8
# Bulbs round their brightness, so this close (of 255) still counts as ours.
TOLERANCE = 8


def brightness_at(sun, night_level):
    daylight = (sun - SUNSET) / (FADE_START - SUNSET)
    daylight = min(max(daylight, 0), 1)
    level = night_level + (DAY_LEVEL - night_level) * daylight
    return round(level * 255 / 100)


switched_on = data.get("switched_on")
slider_moved = data.get("slider_moved")
sun_now = hass.states.get("sun.sun").attributes["elevation"]
sun_before = data.get("sun_before", sun_now)
following = "sun_before" in data or "slider_moved" in data

for lamp, slider in data["lamps"].items():
    if switched_on and lamp != switched_on:
        continue
    state = hass.states.get(lamp)
    if state is None or state.state != "on":
        continue

    night_level = float(hass.states.get(slider).state)
    target = brightness_at(sun_now, night_level)
    if following:
        night_before = data["slider_before"] if slider == slider_moved else night_level
        expected = brightness_at(sun_before, night_before)
        current = state.attributes.get("brightness") or 0
        changed_by_hand = abs(current - expected) > TOLERANCE
        if changed_by_hand or target == expected:
            continue

    seconds = 5 if "sun_before" in data else 1
    hass.services.call(
        "light",
        "turn_on",
        {"entity_id": lamp, "brightness": target, "transition": seconds},
    )
