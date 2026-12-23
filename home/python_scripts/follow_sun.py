# Dims lamps with the sun: 100 % by day, fading to each lamp's night level over
# roughly the last hour before sunset, and back up after sunrise.
#
# Home Assistant runs this as python_script.follow_sun, in a sandbox that allows
# no imports. The automations in ../home-assistant.nix start it with:
#   night_levels  percent after sunset, for each lamp
#   sun_before    the sun moved from this height: fade the lamps that are on
#   switched_on   this lamp was just turned on: set only this one
# With neither of the last two it sets every lamp that is on.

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


night_levels = data["night_levels"]
sun_before = data.get("sun_before")
switched_on = data.get("switched_on")
sun_now = hass.states.get("sun.sun").attributes["elevation"]

for lamp, night_level in night_levels.items():
    if switched_on and lamp != switched_on:
        continue
    state = hass.states.get(lamp)
    if state is None or state.state != "on":
        continue

    target = brightness_at(sun_now, night_level)
    if sun_before is not None:
        expected = brightness_at(sun_before, night_level)
        current = state.attributes.get("brightness") or 0
        changed_by_hand = abs(current - expected) > TOLERANCE
        if changed_by_hand or target == expected:
            continue

    seconds = 1 if sun_before is None else 5
    hass.services.call(
        "light",
        "turn_on",
        {"entity_id": lamp, "brightness": target, "transition": seconds},
    )
