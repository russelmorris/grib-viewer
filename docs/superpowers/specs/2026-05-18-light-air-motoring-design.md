# Light-air motoring in the polar simulation

**Date:** 2026-05-18
**Status:** Approved — proceeding to implementation

## Problem

The polar speed model (`simulate_with_polar`) forward-times a plain GPX route
purely from the boat's polar. In light air the polar returns very low boat
speeds, so the simulated ETA assumes the boat ghosts along at 1–2 kt for hours.
Real passages motor through those patches. The user wants the simulation to
switch to a motoring speed whenever the polar-predicted boat speed drops below a
threshold, and switch back to sailing when it recovers.

## Solution overview

Add an optional motoring model to polar-mode simulation. Per leg, look up the
polar boat speed (BSP) for the leg's wind. If BSP is too low, the boat motors at
a fixed speed instead. A hysteresis band prevents jittery sail/motor alternation
on legs hovering at the threshold. Motoring legs are flagged so the wind chart
draws their SOG line dotted.

This affects **only** polar mode. Fixed-speed mode and PredictWind routes are
unchanged.

## Behaviour decisions (from brainstorming)

- **Trigger:** the polar-predicted boat speed (BSP) for the leg — not wind speed.
- **Motoring speed:** a fixed kt value the user types.
- **Hysteresis:** a band. Start motoring when BSP < `min_sail_kt`; resume sailing
  only once BSP recovers to `>= min_sail_kt + recovery_margin_kt`.
- **Recovery margin:** fixed internal constant of `1.0 kt`. Not a UI input —
  keeps the speed-model row to two spinboxes. It is a `MotorConfig` parameter so
  tests can vary it.
- **Defaults:** "Motor below" `4.0 kt`, "Motor at" `7.5 kt`.
- **Flagging:** the wind chart's SOG line is drawn **dotted** on motoring
  segments and solid on sailing segments. No hover-strip marker.
- **Persistence:** motor settings are not saved to passages/config — this
  matches current behaviour, where the speed mode and fixed-speed value are
  session-only instance state.

## Components

### 1. `MotorConfig` dataclass (`viewer/polar_sim.py`)

```python
@dataclass(frozen=True)
class MotorConfig:
    """Light-air motoring model for polar simulation."""
    min_sail_kt: float                  # polar BSP below this -> start motoring
    motor_kt: float                     # fixed motoring speed
    recovery_margin_kt: float = 1.0     # resume sailing once BSP >= min_sail_kt + this
```

### 2. `Waypoint.motoring` field (`viewer/types.py`)

Add `motoring: bool = False` after `synthetic`. The default value keeps every
existing constructor, `dataclasses.replace()` call, and JSON deserialisation
valid. The flag on waypoint *i* describes the leg *i-1 -> i* that arrives at it
(the first waypoint is always `motoring=False`).

### 3. `InterpolatedWaypoint.motoring` field (`viewer/types.py`)

Add `motoring: bool = False`. `interpolate_route` (and `_from_waypoint_with_bsp`)
copy it from the leg's **destination** waypoint — the same waypoint whose leg
timing produced `bsp_kt`. Clamped endpoints use the adjacent leg's waypoint.

### 4. `simulate_with_polar` motoring state machine (`viewer/polar_sim.py`)

New keyword-only parameter: `motor: MotorConfig | None = None`.

- `motor is None` -> behaviour identical to today. Existing tests and callsites
  are unaffected.
- `motor` set -> carry a `motoring: bool` across legs, starting `False`. For
  each leg:
  1. `polar_bsp = polar.bsp(abs(twa_signed), tws)`.
  2. If `motoring` and `polar_bsp >= motor.min_sail_kt + motor.recovery_margin_kt`
     -> `motoring = False`.
  3. Elif `not motoring` and `polar_bsp < motor.min_sail_kt`
     -> `motoring = True`.
  4. `leg_speed = motor.motor_kt if motoring else max(polar_bsp, 0.5)`.
  5. `leg_h = leg_nm / leg_speed`; set `motoring=motoring` on the destination
     waypoint.

The first waypoint keeps `motoring=False`.

### 5. UI — two spinboxes (`ui/viewer/viewer_tab.py`)

In the Boat-speed row, after `_speed_mode_combo`, add two `QDoubleSpinBox`es:

- **"Motor below"** — default `4.0`, range `0.0–20.0`, step `0.5`, suffix `" kt"`.
- **"Motor at"** — default `7.5`, range `0.1–30.0`, step `0.5`, suffix `" kt"`.

Both are enabled only when speed mode is `polar` (mirrors how `_fixed_speed_spin`
is enabled only in `fixed` mode — `_on_speed_mode_change` toggles them). Their
`editingFinished` signal calls `_reapply_speed_model()`.

`_reapply_speed_model()`, in the polar branch, builds
`MotorConfig(min_sail_kt=<motor below>, motor_kt=<motor at>)` and passes it to
`simulate_with_polar(..., motor=cfg)`.

Escape hatch: setting "Motor below" to `0` means `polar_bsp < 0` is never true,
so the boat never motors — polar mode then behaves exactly as before.

### 6. Chart payload (`ui/viewer/viewer_tab.py`)

`_build_chart_payload` and `_build_windy_chart_payload` add `"motoring"` to each
point dict, read from the interpolated waypoint's `motoring` flag. Outside the
passage window (no `sog`) the value is `False`.

### 7. Dotted SOG line (`ui/viewer/wind_chart.html`)

The SOG line is currently one `<path>` (lines ~535–543). Replace it with a
`<g>` group containing one `<path>` per run of consecutive same-state segments:

- A segment connecting point `i-1 -> i` is **dotted** when `DATA[i].motoring` is
  true, **solid** otherwise.
- Group consecutive same-state segments into a single path so the line stays
  visually continuous. Dotted paths get `stroke-dasharray` (e.g. `"3 3"`); solid
  paths get none. All paths keep the existing SOG colour (`#ffd166`),
  stroke-width `1.8`, opacity `0.88`.
- `sogEl` becomes the `<g>` group. `seriesNodes()` already toggles
  `node.style.display`, which works on a `<g>` — the SOG legend button keeps
  working unchanged.
- The hover dot `cDotSog` is unaffected.

## Testing

`tests/viewer/test_polar_sim.py`:

- **Light wind motors:** a route in wind too light to make `min_sail_kt` —
  every in-passage leg has `motoring=True` and leg timing uses `motor_kt`.
- **Strong wind sails:** a route in good breeze — every leg `motoring=False`,
  timing from the polar.
- **Hysteresis:** a leg whose BSP lands between `min_sail_kt` and
  `min_sail_kt + recovery_margin_kt` while already motoring stays motoring; it
  resumes sailing only once BSP clears the recovery threshold.
- **`motor=None` unchanged:** identical output (timestamps + waypoints) to a run
  without the parameter — proves backward compatibility.

`tests/viewer/test_polar_sim.py` or interpolation tests: `interpolate_route`
propagates `motoring` from the destination waypoint of the bracketing leg.

## Non-goals

- `simulate_with_fixed_speed` is unchanged.
- Motor settings are not persisted to passages or config.
- No motor-sailing (greater-of-the-two) — motoring is a flat fixed speed.
- The recovery margin is not user-tunable in the UI.
