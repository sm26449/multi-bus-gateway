# Rules: a working guide with recipes

A **rule** runs a device **command** when live values call for it. It
watches a signal, waits for it to settle, and asks the target for a value:
cap the inverters when the grid voltage climbs, restore them when it drops.
The reference (every field, the evaluation step by step) is
[MANUAL §14c](MANUAL.md#14c-rules--the-declarative-controller); this page is
the practical side: how to go about it, recipes to start from, and moving
rules between installations.

- [1. Before you write one](#1-before-you-write-one)
- [2. The safe way to bring a rule in](#2-the-safe-way-to-bring-a-rule-in)
- [3. Recipes](#3-recipes)
- [4. Export and import](#4-export-and-import)
- [5. When a rule does not do what you expect](#5-when-a-rule-does-not-do-what-you-expect)
- [6. Actions: one press](#6-actions-one-press)
- Sequences: [§3.10](#310-sequences-commands-in-order)

## 1. Before you write one

A rule needs three things to exist first:

1. **A target that can be told something.** The device's template offers
   a **command** (a power limit, a setpoint…) and the command is
   **enabled** on that device or group. See
   [MANUAL §14b](MANUAL.md#14b-commands--named-writes-from-the-template).
   The rule editor only lists targets that qualify.
2. **The values it watches**, read live by some device. Any device works,
   on any protocol: a meter, the inverter itself, or an MQTT device that
   brings in a value from another system.
3. **Writes allowed** (`security.allow_writes`) and a login or API key.
   You need them only to **arm**; shadow rules need neither.

**Signals are expressions** over live values, written `device.field`:

```
max(pv-u1.voltage_l1_n, pv-u1.voltage_l2_n, pv-u1.voltage_l3_n)
umg512.power_active_total < -3000 and bms.soc >= 98
```

Functions: `min`, `max`, `avg`, `abs`, `round`, `sqrt`, `pow`, `floor`,
`ceil`, `clamp(x, lo, hi)`, `first(a, b, …)` (the first that has a value),
`state_is(x, "State")` (1 when a field decoded to text says that state),
`fresh(x)`, `count_fresh(a, b, …)`, `age(x)`, `absent()`, `steps(x, below,
t1, v1, …)`, `ema(x, seconds)`, `hysteresis(x, low, high)`
([examples](templates-advanced.md#calculated-fields)), an installation's
totals by its id (`battery-bank.pack_average_soc`),
`sun_elevation("pv")`, `sun_azimuth("pv")`, `is_day(5, "pv")` and
`attr("umg512", "grid_connection", "max_export_kw")`
([attributes.md](attributes.md#using-them)),
with `+ - * /`, comparisons, `and` and `or`
(write a negation as the opposite comparison: `x <= 50`, not `not x > 50`).
Device ids with hyphens are fine. **Preview now** in the editor
evaluates it against this second's values.

`signal_unit` (steps and trim, optional, up to 40 characters) says what the
number means, for the card and the decisions: `W under the cap` turns
`656.9` into something an operator can read.

**Four kinds:**

| Kind | Use it for | Shape |
|---|---|---|
| **steps** | a value that should fall in bands as a signal rises (protection) | `signal`, `steps: [{at, value}]`, `release_below`, `normal` |
| **condition** | a yes/no situation with an action for each answer | `when`, `then`, `else`, optional `release` |
| **trim** | a value nudged up and down until a signal sits in a band (follow the solar surplus) | `signal`, `above`, `below`, `step`, `min`, `max`, optional `gain`, `start`, `off_value` |
| **schedule** | a value by the clock: days and times | `schedule: [{days, at, value}]`, optional `when` + `off_value` |

**Time and counters** in the same expressions:
- `hour()`, `minute()`, `weekday()` (1 = Monday … 7 = Sunday), `day()`,
  `month()`;
- `between("10:00", "16:00")`, true inside the window. A window that ends
  before it starts crosses midnight: `between("22:00", "06:00")`;
- a rule's counters, by its id: `run_today_h("pool")`, `run_total_h(…)`,
  `starts_today(…)`, `starts_last_h(…)`. A rule may read its own.

They use the installation's timezone (Settings → General → timezone,
`ui.timezone`). A rule whose expression reads only the clock and counters
is never stale: the clock has no age.

**Timers** (`timing:`), on any kind:

| Field | What it does |
|---|---|
| `for_s` | a change must be wanted this long, besides `debounce` samples: "over 55 °C **for 5 minutes**" |
| `off_for_s` | the same wait for a change to the off value, when it should differ: `for_s: 600, off_for_s: 0` starts after ten minutes and stops at once. Letting go (`else: null`, "no opinion") counts as off. Absent = `for_s`. `debounce` still counts, and `min_on_s` still holds |
| `min_on_s` | once started, the target runs at least this long |
| `min_off_s` | once stopped, it stays off at least this long |
| `max_on_s` | after this long on, it stops and rests `min_off_s`, whatever the signal says, also during a force and while the signal cannot be read. After a pause it is counted from the start the motor really had, whoever made it |
| `max_starts_per_h` | starts in any 60 minutes, at most |
| `keep_on_max_s` | how long `keep_on_while` (below) may hold a stop: 60 to 7200, 1200 when absent |

**Do not stop while…** (`keep_on_while`, optional, on any kind with an off
value). While the expression holds, a stop the rule decides waits: the one
its signal asks for and the one after `max_on_s`. A heat pump then finishes
its defrost instead of stopping with ice on the coil:

```yaml
keep_on_while: state_is(heat-pump.outdoor_operation, "De-ice")
timing: { min_on_s: 1200, max_on_s: 3600, min_off_s: 900, keep_on_max_s: 1200 }
```

- It never starts anything.
- It ends by itself: after `keep_on_max_s` the target stops whatever the
  expression says. A new run may be held again.
- It looks at what runs, whoever started it: also after a restart of the
  gateway, and for a run another rule began.
- An expression that stops holding for less than 30 s still counts, because
  two fields are not read in the same instant.
- A value that is missing, or older than `stale_after_s`, holds nothing.
- Not held: a stale signal that asks for the safe or a fixed value, a `fast`
  step, a forced value or a clamp, a disarmed or deleted rule, a command from outside.
- Each rule has its own. When two rules drive one target, give it to both.

"On" and "off" come from the value the command is asked for:
- off is the rule's `off_value`;
- else a condition's `else`;
- else a steps rule's `normal`.

The on/off timers need one of these. **The emergency path never waits for
a timer:** a stale signal asking for the safe values, a `fast` step, or a
rest goes out at once.

**A lost signal does not start a timed target at once.** On a rule
with on/off timers, a numeric `on_stale` that turns the target *on* is an
ordinary start: it waits for the minimum stop time, a rest and the starts per
hour. `max_on_s` holds while the signal is stale too. Saving such a rule says
so in a warning. A stale value that stops the target still goes out at once.

In `rules.yaml` written by hand, write `off_value`. YAML reads a bare
`off`, `on`, `yes` or `no` as true / false, so `off: 0` would silently
become a different key. A rule with such a key is refused with that reason.

**A schedule** is a list of entries:
- `days`: `Mon-Fri`, `Sat,Sun`, `1-5` (1 = Monday), a list `[6, 7]`, or
  `all`;
- `at`: `"HH:MM"`;
- `value` (or `params`);
- an optional `label`, which becomes the rule's state.

The entry in force is the **last one already reached**, looking back up to a
week. Monday 05:00 is still under Sunday's 23:00 entry. With `when`, the
schedule applies only while the expression holds; otherwise the rule asks
for `off_value`.

**Forcing (run for an hour, then back to automatic).**
- How: the card's **Force…**, `POST /api/rules/{id}/force {value, seconds}`,
  or MQTT `mbg/rules/<id>/set {"force": {"value": 30, "seconds": 3600}}`.
- For that long, the rule asks for the value **whatever its signal says**,
  then decides again on its own. `seconds: 0`, an empty answer or
  `{"force": null}` end it early.
- At most 24 h. It survives a restart and is audited.
- The operator's ceiling (clamp) still caps it, and the motor's timers
  (minimum stop, starts per hour) still hold a start. On a steps rule a
  ceiling whose time is up stays until the signal is under `release_below`,
  under a force too.
- A ceiling under the rule's `off_value` is refused, and so is one under what
  a rest after `max_on_s` asks for: it would keep the target on (3.120).
- **A force and a pause at once:** nothing is sent while the pause lasts. The page
  shows both, each with its own button to end it.
- **Somebody else changed it meanwhile:** the page ends only the force or the pause
  that it shows, and says what stands now. If the ceiling changed while the form was
  open, nothing is forced: the form shows the value that would go out, press again.
- On a rule in shadow, it only says what it would do.

The card's **Today** column shows the run time and the starts of the day
(local midnight). In shadow, it shows what the rule would have done. The
counters survive a restart.

**Hysteresis on a condition (`release`).** Without it, `else` follows the
moment `when` turns false: a thermostat at 25 °C would switch at 24.9 and
25.1 all day. With `release`, the rule stays on `then` once `when` held,
until `release` holds; in between it keeps what it has. Make the two
exclusive (`< 25` and `> 35`, never both true at once).

## 2. The safe way to bring a rule in

1. **Save it in shadow.** A rule is always created in shadow: it evaluates,
   decides and logs what it *would* do. It writes nothing.
2. **Watch it on a day that matters.** The rule's card shows:
   - its state in words, the signal and its age;
   - for each unit, *want → actual*;
   - **Decisions**, the log of every notable choice and why.

   Compare with what you expected, or with the system it replaces.
3. **Arm it.** The **Arm…** button names the target and asks you to confirm.
   It is audited. **To shadow** takes it back; leaving armed releases the
   target to its safe value (`on_disable`). Every unit whose device does
   not read back its safe value is sent it — also right after a restart of
   the gateway, and when the device's state is not known yet. A unit that
   another armed rule drives is left to that rule, and a unit that another
   system set during an override is left to it (and an alert says so). Those writes go out in the
   background, one device after another: the page says which units, and
   the Events page says when each one is done (on a slow device such as a
   Fronius Datamanager, about 5 s per unit). With writes off, the page says
   that nothing was sent back to safe.
4. While armed, the rule **owns** its target. Another system's command on it
   answers *owned by rule* unless that system asks for a pause. You can use
   **Pause…** on the card for the same purpose.

Two settings decide what happens when things go wrong:
- `on_stale`: the signal's inputs stopped updating. `hold` keeps the last
  decision; `safe` returns to the safe value; a number asks for that value
  ("fail closed"). While stale the rule still watches the read-back: a want
  the device stops holding (a restart, another writer) is sent again after
  `reassert_s`, on a fresh read-back only — a stale rule asks for no sweep.
- `signal_valid`: `{min, max, max_step}` makes an implausible reading (a
  0 V at night, a single +27 V glitch) leave the state unchanged instead of
  acting on it.

## 3. Recipes

The ids below (`pv-u1`, `umg512`, `battery-bank`, the `pv` installation and
its `inverters` group) are examples. Use your own, from the Devices page. So are the names after the dot: a template may call
the same thing otherwise, and the editor offers the ones your device has.

### 3.1 Over-voltage protection on one inverter (steps)

The grid voltage is high, so reduce feed-in in steps; release only once the
voltage is clearly back.

```yaml
- id: ov-inv1
  label: Over-voltage protection · inverter 1
  target: { device: pv-u1, command: power_limit }
  kind: steps
  signal: "max(pv-u1.voltage_l1_n, pv-u1.voltage_l2_n, pv-u1.voltage_l3_n)"
  signal_valid: { min: 100, max: 350, max_step: 10 }   # ignore night zeros and glitches
  steps:
    - { at: 250.0, value: 80, label: Warning }
    - { at: 251.0, value: 70, label: Moderate }
    - { at: 252.5, value: 60, label: Severe }
    - { at: 253.0, value: 50, label: Emergency, fast: true }   # no debounce
  release_below: 248.0          # back to normal only under 248 V
  normal: { value: 100 }
  params: { revert_s: 0 }
  timing: { every_s: 2, debounce: 3, min_interval_s: 30, reassert_s: 120 }
  stale_after_s: 60
  on_stale: hold
  on_disable: safe
```

Between `release_below` and the first step (248–250 V here) the rule keeps
the step it is in. **After a gateway restart** it does not know that step
yet: it reads what the inverter holds and resumes the step with that value
(80 % → Warning), until the voltage is under 248 V. With no read-back yet it
writes nothing until the voltage crosses a threshold. (Earlier versions
started from `normal` and lifted a curtailment that a restart caught in the
band.)

Three optional keys change how it behaves around a restart and an urgent
write. All are off unless written; the rule editor has them, with the two
step-down keys below, under **Advanced / tuning** (a steps rule only).

```yaml
  resume_on_boot: true            # after a restart, start from the step the inverter holds
  timing: { every_s: 2, debounce: 3, min_interval_s: 30, reassert_s: 120,
            boot_wait_s: 60,      # after a restart, wait up to 60 s for the read-back before "normal"
            urgent_retries: 3 }   # an Emergency write that did not get through: again after 5 s, up to 3 times
```

| Key | Range | What it does |
|---|---|---|
| `timing.boot_wait_s` | 0–600 s | After a gateway restart, a `normal` want waits for the inverter's read-back (and asks for it at once) instead of going out blind. If the inverter already holds it, nothing is written. A step or an urgent want never waits. In the dead band, the read-back is asked for at once. |
| `resume_on_boot` | true / false | After a restart, an inverter already at a step's value starts in that step; nothing is written. The voltage then moves it as it would any step. |
| `timing.urgent_retries` | 0–5 | An urgent want (an immediate step, a stale safe or fixed value) that could not be sent — still queued behind the inverter's last command, or failed — is sent again 5 s later instead of after `min_interval_s`. The same want only. |

The rule card lists the ones that are set. While it waits, the rule's
decision reads `after a restart: waiting up to 60 s for the read-back`.

Two more optional keys stop a voltage that hovers on a threshold from
flipping the rule between two steps (80 % ↔ 70 % every half minute). They
only slow a step **down**; a step up is never delayed, and with either key a
step up above the step last sent also skips `min_interval_s`.

```yaml
  step_down_margin: 0.5           # step down only 0.5 V under the step's threshold
  timing: { ..., step_down_hold_s: 90 }   # ... and only after 90 s with no sample at or over that line
```

| Key | Range | What it does |
|---|---|---|
| `step_down_margin` | 0 – (highest step − `release_below`) | A step down to a lower step needs the signal under the current step's `at` minus the margin; the rule goes to the highest step it still holds. Release under `release_below` and the band under the first step are unchanged. |
| `timing.step_down_hold_s` | 0–3600 s | A step down also waits until no sample has reached the current step's `at` minus the margin for this long. The debounce is counted as usual; the decision reads `step-down hold 42/90 s towards Warning`. |

**In the rule editor.** All five keys are under **Advanced / tuning** of a
steps rule (the section is open when any of them is set, and hidden for the
other kinds, which do not take them): *After a restart, wait for the
read-back up to (s)* = `timing.boot_wait_s`, *Send an urgent want again, at
most (times)* = `timing.urgent_retries`, *Step-down margin (signal units)* =
`step_down_margin` (the hint shows its bound, the highest step minus *Normal
again under*, as you edit the steps), *Step-down hold (s)* =
`timing.step_down_hold_s`, and the *resume the step the device holds* box =
`resume_on_boot`. An empty box leaves the key out of `rules.yaml` (the
default behaviour); a typed `0` is written as `0`. A save keeps the keys it
was not told to change exactly as stored, and an unchanged form sends
nothing. A value out of range is refused by the server and said under its
box. The rule card lists the keys that are set.

Copy it once per inverter (`ov-inv2`… with its own target and signal), or
point one rule at the whole group with
`target: { endpoint: pv, group: inverters, command: power_limit }` and a
signal from the site meter.

### 3.2 Over-frequency derating for a whole group (steps)

```yaml
- id: of-derate
  label: Over-frequency derating
  target: { endpoint: pv, group: inverters, command: power_limit }
  kind: steps
  signal: "umg512.frequency"
  signal_valid: { min: 45, max: 55, max_step: 1 }
  steps:
    - { at: 50.2, value: 90, label: High }
    - { at: 50.5, value: 60, label: Very high }
    - { at: 51.0, value: 30, label: Critical, fast: true }
  release_below: 50.1
  normal: { value: 100 }
  timing: { every_s: 1, debounce: 2, min_interval_s: 10 }
  stale_after_s: 20
  on_stale: 100                 # signal lost → full power (or `hold`)
```

### 3.3 Battery full and exporting hard: curtail (condition)

```yaml
- id: full-and-exporting
  label: Battery full and exporting — curtail PV
  target: { endpoint: pv, group: inverters, command: power_limit }
  kind: condition
  when: "bms.soc >= 98 and umg512.power_active_total < -5000"
  then: { params: { value: 60 } }
  else: { params: { value: 100 } }
  timing: { every_s: 5, debounce: 6, min_interval_s: 120 }   # 30 s of agreement, at most every 2 min
  stale_after_s: 120
  on_stale: hold
```

The meter's sign convention matters here. Check on the device page whether
export reads negative or positive before writing the comparison.

### 3.4 Grid gone: restore full power (condition, one outcome)

```yaml
- id: grid-lost-restore
  label: Grid lost — release every limit
  target: { endpoint: pv, group: inverters, command: power_limit }
  kind: condition
  when: "umg512.frequency < 45 or umg512.voltage_ln_avg < 100"
  then: { params: { value: 100, revert_s: 0 } }
  else: null                    # when false: do nothing
  timing: { every_s: 2, debounce: 2, min_interval_s: 60 }
  stale_after_s: 30
```

### 3.5 A heat pump buffer thermostat (condition with a release)

Turn the heat pump on when the water returning from the house is under
25 °C, and off only once it is over 35 °C. The `samsung_mim_b19n` template
ships this rule as a preset (the rule editor offers it under **From the
device template**).

```yaml
- id: hp-buffer
  label: Heat pump · on under 25 °C, off over 35 °C
  target: { device: samsung-dvm, command: power }
  kind: condition
  when: "samsung-dvm.iu0_water_in_temperature < 25"
  release: "samsung-dvm.iu0_water_in_temperature > 35"
  then: { params: { value: 1 } }
  else: { params: { value: 0 } }
  timing: { every_s: 10, debounce: 3, min_interval_s: 900 }   # at most one switch per 15 min
  stale_after_s: 120
  on_stale: hold
```

Two cautions for any compressor:
- **Short cycling wears it.** `min_interval_s` is the shortest time between
  two switches; 15 minutes is a sensible floor. The unit has its own
  restart delay, but that only protects the next few minutes.
- **The unit already regulates while it is on.** It holds its water set
  point with its own thermostat. A rule like this one decides *whether* it
  runs (a buffer, a schedule, away); it should not fight the unit's own
  control.

### 3.6 A drive that soaks up the solar surplus (trim)

A pump or a fan on a frequency drive should use the export and nothing
more. `steps` jumps between fixed speeds. `trim` keeps nudging:
- while the export is over a quarter of what the motor can draw, it raises the
  speed, by 2 Hz at most;
- while it is under a twentieth of it, it lowers the speed;
- in between, it holds;
- under 15 Hz it stops (`off_value: 0`), and it restarts at 15 Hz when the export
  climbs past a quarter again.

**The signal is in percents of the motor's rated power, not in watts.** Divide by
that power in hundreds of watts: 22 for a motor of 2.2 kW. Then nothing else in
the rule depends on its size.

```yaml
- id: vfd-surplus
  label: Drive follows the solar surplus
  target: { device: vfd1, command: run_at }   # Delta VFD-EL: 0 Hz = stop
  kind: trim
  signal: "-site-meter.power_active_total / 22"   # the export, in % of a 2.2 kW motor: write your own
  signal_unit: "% of the motor's power"
  above: 25                                   # raise while over this
  below: 5                                    # lower while under this; hold in between
  gain: 0.1                                   # Hz for each percent past the threshold …
  step: 2                                     # … and this many at most
  min: 15
  max: 50
  start: 15                                   # where it starts from off
  off_value: 0                                # asked for under min
  timing: { every_s: 5, debounce: 2, min_interval_s: 10, reassert_s: 0 }
  stale_after_s: 60
  on_stale: safe                              # meter gone → stop
  on_disable: safe
```

How it moves:
- **Debounce, by sample.** The signal must stay over (or under) the band for
  `debounce` distinct readings before each adjustment. A one-reading blip
  never moves it.
- **One adjustment at a time.** Each one is sent (or, in shadow, logged)
  and its `min_interval_s` waited out before the next. It never piles up
  several steps while the device is slow to answer.
- **Proportional (`gain`).** The change is gain × the distance past the
  threshold, at most `step`: small corrections near the band, full steps
  far from it. Without `gain`, every adjustment is a full `step`.
- **Why a gain, and percents.** A step that changes the power by more than the
  band is wide never comes to rest: it goes over, then under, for ever. Near
  full speed 2 Hz are about 12 % of a pump's power: 260 W of 2.2 kW, but
  900 W of 7.5 kW, and two or three steps are on their way when the meter and
  the drive answer late. This example said 500 W, 100 W and a fixed step until
  3.120.1, and it swung on a simulated 7.5 kW pump. As it stands now it comes
  to rest with answers up to half a minute late. A rule you made from the old
  one: change the signal, the two thresholds and the gain, in shadow first.
- **It starts from what the device holds.** A rule armed on a drive
  already at 30 Hz goes on from 30, not from `start`. After a stale spell
  with `on_stale: safe`, it starts again from the read-back. Arming after a
  time in shadow does the same. After a gateway restart it waits for the
  first read-back (under a minute on a Fronius) instead of starting from
  `min`; a command with no read-back at all starts from `start` or `min`.
- **In shadow, one step from the device.** Nothing a shadow trim decides
  reaches the device, so the signal never answers it. Each would-be step is
  worked out from what the device holds: the card shows *want* one step
  away from *actual*, and stays there while the signal stays outside the
  band. (Earlier versions kept stepping from their own last would-be value,
  down to `min`, and arming sent that.)
- **A group moves together.** On `endpoint` + `group`, the first unit
  decides and every other unit asks for the same value. Units written one
  after another on a slow bus would otherwise step at different moments
  and drift apart.
- **States:** `raising`, `lowering`, `holding`, `at max`, `at min`, `off`.
  An event is logged on a change of state, not on every nudge.
- **The operator's clamp** caps it like any rule, also the value it holds in
  the dead band: the next evaluation asks for the ceiling (3.120). When the
  ceiling ends, the trim rises again as the signal asks.

Pick the band wide enough for one step to fit inside it. A 2 Hz step on a
2.2 kW pump moves roughly a few hundred watts, so a 100–500 W band holds;
a 450–500 W band would hunt.

### 3.7 A pump on a schedule with a daily quota (condition, time, timers)

Run the pool pump at 30 Hz from 08:00 until it has run 6 hours, never at
night. Protect the motor with a minimum run and stop time and at most 4
starts an hour:

```yaml
- id: pool
  label: Pool pump · 6 h a day from 08:00
  target: { device: vfd1, command: run_at }      # Delta VFD-EL: 0 Hz = stop
  kind: condition
  when: 'between("08:00", "20:00") and run_today_h("pool") < 6'
  then: { params: { value: 30 } }
  else: { params: { value: 0 } }                 # also the off value of the timers
  timing: { every_s: 10, debounce: 1, min_interval_s: 0, reassert_s: 120,
            min_on_s: 900, min_off_s: 300, max_starts_per_h: 4 }
  on_stale: safe
```

It reads its own counter: at 14:00 the 6 hours are done and it stops. If the
day was interrupted, it goes on until 20:00 at the latest. Nothing in the
expression reads a device, so it is never stale.

Weekdays only: `weekday() <= 5 and …`. Write a window as the time it may
run in (`between("08:00", "20:00")`); a negation is written as the opposite
comparison, never with `not`.

### 3.8 The same pump on solar surplus, within a window (trim with time)

To follow the surplus only between 10:00 and 16:00, give the trim a signal
that falls under `below` outside the window. It then lowers the speed to
off by itself:

```yaml
- id: pool-solar
  label: Pool pump · solar surplus, 10:00-16:00
  target: { device: vfd1, command: run_at }
  kind: trim
  signal: '-site-meter.power_active_total / 22 if between("10:00", "16:00") else 0'   # % of a 2.2 kW motor (§3.6)
  above: 25
  below: 5
  gain: 0.1
  step: 2
  min: 15
  max: 50
  start: 20
  off_value: 0
  timing: { every_s: 10, debounce: 2, min_interval_s: 20, reassert_s: 0,
            min_on_s: 600, min_off_s: 300, max_starts_per_h: 4 }
  on_stale: safe
```

**On a schedule instead of a quota:**

```yaml
- id: pool-week
  label: Pool pump · by the week
  target: { device: vfd1, command: run_at }
  kind: schedule
  schedule:
    - { days: Mon-Fri, at: "06:00", value: 25 }
    - { days: Mon-Fri, at: "22:00", value: 0 }
    - { days: "Sat,Sun", at: "08:00", value: 20, label: weekend }
    - { days: "Sat,Sun", at: "23:00", value: 0 }
  when: 'boiler.water_temperature < 60'          # optional: only while this holds
  off_value: 0
  timing: { every_s: 10, debounce: 1, min_interval_s: 0, reassert_s: 120,
            min_on_s: 900, min_off_s: 300 }
  on_stale: safe
```

The HMI button "run for 1 h now" is a force on this rule:
`{"force": {"value": 30, "seconds": 3600}}` on `mbg/rules/pool-week/set`.

`pool`, `pool-solar` and `pool-week` can all be armed on `vfd1` once each
has its own layer: see §3.9.

### 3.9 Several rules on one target: layers

Several armed rules may drive one target. A **referee** decides which one
writes.

**Channels: what is arbitrated.** It is not the command name but what the
commands control together, their **channel**:
- commands that write a common register are one channel (the drive's
  `run`, `run_at` and `set_frequency`);
- a template may also name channels.

`GET /api/channels/<device>` lists them, with the rules on each (winner
first) and the motor's state.

**Layers.** Each rule speaks from a layer:

| Layer | Priority | For |
|---|---|---|
| `safety` | 90 | protection: over-voltage, over-temperature, quiet hours |
| `manual` | 70 | a force (a forced rule speaks at least as manual) |
| `schedule` | 50 | schedules and quotas (the default) |
| `optimize` | 30 | following the surplus, tariffs |

`priority: 0-100` sets a rule's own value.

**How the channel combines** comes from its template:
- `priority` (motors) — the highest layer **with an opinion** wins;
- `min` — the lowest value wins: the Fronius power limit, where OV 70 %,
  export 60 % and SCADA 80 % send 60 %;
- `max` — the highest value wins.

**No opinion.** A rule lets the lower ones act while it has nothing to say:
- `else: null` / `then: null` on a condition;
- `normal: null` on steps (a protection that steps in only above its first
  threshold);
- `value: null` on a schedule entry ("from 22:00, nothing").

A steps rule with `normal: {value: 100}` keeps an opinion in normal, as
before.

**The one that loses yields.** It decides and logs as usual, writes nothing,
and its card says *yields to …*. Its want stays pending: the moment it wins
again it is sent, without a new debounce.

**Safety above manual.**
- An outside command (API, MQTT, Home Assistant) on an armed channel still
  needs `override_s`. That pauses every rule of the channel **except** the
  safety ones.
- While a safety rule has an opinion, the command is refused:
  `safety rule '…' holds this channel now`.
- Over MQTT a safety rule can be capped or disabled, not paused or forced
  (3.120.1): the attempt is refused, with an alert. *Pause…* and *Force…* on
  the page still work, for who is signed in.
- A person on site uses the device's own keypad.

**The channel's own protection.** The template can say what the equipment
must be spared (the Delta drive: `min_off_s: 5`, `max_starts_per_h: 30`).
Every writer obeys it: rules, forces, outside commands. Only the emergency
path skips it (a stale safe, a `fast` step).

**Rules sharing a channel share their timers.** A rule's write also
meets the strictest on/off timers (`min_on_s`, `min_off_s`,
`max_starts_per_h`) of the armed rules on the same channel with the same or a
higher priority: a rule cannot stop within another rule's minimum run time
what that rule started, nor start inside its minimum stop time. A lower
rule's timers never hold a higher one (nor a force), and outside commands
keep the channel's own settings. `GET /api/channels/<device>` shows them as
`rule_timers`. This needs the command to say what "on" is (below); saving a
second timed rule on a channel that cannot tell gives a warning.

A command says what "on" means with `on: "${value} > 0"`. `run_at 0` stops
the motor; `set_frequency` neither starts nor stops it.

**Asked again at the bus (3.94).** A rule decides on the rules thread and
writes when its device's bus is free — on a Fronius Datamanager with four
units that can be seconds later. Just before the write, under the bus lock,
the gateway asks again on what the rule decided:

- **paused** — an outside writer (`override_s`) or an operator paused the
  rule meanwhile: nothing is written, **urgent wants included** (a `fast`
  step, a stale safe). Someone took the channel to set it; writing would
  overwrite their value within milliseconds. A protection that must never be
  paused belongs at layer `safety`, which nothing from outside pauses.
- **yielded** — another rule won the channel meanwhile (a force, a higher
  rule's new want, a lower value on a `min` channel). Not for urgent wants.
- **capped** — an operator set a ceiling (clamp) meanwhile and the value is
  over it (3.120): nothing is written, urgent wants included; the next
  evaluation asks for the ceiling. Asked once more after the command's own
  reads, right before its first frame.
- **superseded** — the rule asks for something else by now (3.120.1): that is
  what goes out, at the next evaluation.
- **expired** — the write is of a force whose time is up (3.120.1).
- **held** — something else wrote the channel since the rule decided (a
  refresh, a dead-man's revert, another rule's release) and its pace or
  timers hold it now. Not for urgent wants.

The write is then `cancelled` (not a failure): the decision log keeps the
`run`, its result reads `cancelled — held: …`, and the rule sends it again
when it may — as if that send never happened. A standby gateway at that
moment cancels it the same way (`standby`). Every write, whoever sends it,
stamps the channel before the bus is released, so two writers cannot both
pass the channel's pace.

**A correction waits for the channel too (3.95).** When the read-back drifts
from what the rule asked for `reassert_s`, the rule writes it again — and
since 3.95 that reassert meets the channel's pace like any other write: on a
GX setpoint kept in flash (`min_interval_s: 60`) a refresh or a dead-man's
revert is not followed two seconds later by the rule's correction; a drive a
revert stopped is not restarted inside `min_off_s` or past `max_starts_per_h`.
The decision log says `drift seen — <channel>: …`; the drift is kept, so the
correction goes out the first tick the channel opens. **Emergency wants never
wait** for the channel: a `fast` step, a stale safe or fixed value, a rest
after `max_on_s` (a forced want is not one). The rule's own `min_interval_s`
still applies to every correction. A safety-layer rule's routine correction
meets the pace too — the layer orders who writes, the pace protects the
equipment. At the bus, an urgent write that lost the channel to another rule
since it was decided is dropped (`yielded`) — an emergency must not overwrite
a stricter limit — but never held.

If someone else writes a channel faster than its pace, a rule's correction can
wait for ever: the rule's state says `drift_held_s`, the listing counts the
drifts held over 5 minutes (`drift_held_long`), and the status page names the
rule while it lasts.

A `steps` rule with a `fast` step **may not drive a channel with a pace**
(`min_interval_s`, `min_on_s`, `min_off_s`, `max_starts_per_h`): saving or
arming it is refused, and so is giving such a channel a pace while the rule
is armed (its emergency step would pass the pace while its other corrections
wait on it). A `rules.yaml` that already holds both is loaded as it is and
said in the log — a protection is never disarmed at boot.

This is always on: its kill switch `rules.recheck` was removed in 3.97 (see
[config-reference.md](config-reference.md#rules-and-commands--removed-in-397)).

Two armed rules with the **same priority** on a `priority` channel are
refused: they could only fight. Give one another layer.

```yaml
- id: pool-quiet                 # safety: never at night
  layer: safety
  target: { device: vfd1, command: run_at }
  kind: condition
  when: 'between("22:00", "07:00")'
  then: { params: { value: 0 } }
  else: null                     # no opinion in the day
  timing: { every_s: 10, debounce: 1, min_interval_s: 0, reassert_s: 120 }
- id: pool-quota                 # schedule: 6 h a day, 30 Hz
  layer: schedule
  target: { device: vfd1, command: run_at }
  kind: condition
  when: 'hour() >= 8 and run_today_h("pool-quota") + run_today_h("pool-solar") < 6'
  then: { params: { value: 30 } }
  else: null
  timing: { every_s: 10, debounce: 1, min_interval_s: 0, reassert_s: 120 }
```

Add `pool-solar` from §3.8 with `layer: optimize`. It drives the pump while
there is surplus and nothing above it has an opinion; the quota and the
quiet hours win over it. An HMI button forces `pool-quota` for an hour,
and the quiet rule still wins at night.

### 3.10 Sequences: commands in order

A **sequence** runs commands one after another, with waits and checks,
possibly across devices. When a step fails or someone cancels, it undoes
what it started, in the order you write. It lives on the Rules page under
the rules, in `config/sequences.yaml`.

```yaml
id: start-pool
label: Open the valve, then start the pump
params:
  speed: { min: 15, max: 50, default: 30, unit: Hz }
max_duration_s: 600                # the whole run, at most
steps:
  - command: { device: valve1, name: open }
  - wait_until: 'valve1.position >= 95'
    timeout_s: 30                  # not open after 30 s → abort
  - command: { device: vfd1, name: run_at, params: { value: '${speed}' } }
  - wait_s: 10
  - check: 'vfd1.output_current > 0.5'   # the motor draws: not dry, belt not broken
on_abort:                          # in this order, every step tried
  - command: { device: vfd1, name: run_at, params: { value: 0 } }
  - command: { device: valve1, name: close }
```

**The steps:**
- `command`: any enabled command of a device, with parameters that may be
  `${param}`;
- `wait_s`: a pause;
- `wait_until` + `timeout_s`: wait for an expression;
- `check`: test an expression now.

`wait_until` and `check` take `else: continue` instead of the default
abort. The run then goes on, and says what was not true.

**A command that was not confirmed** (*unverified*: written, and its read-back did not
answer) lets no other command run after it. The run goes on once a later `wait_until` or
`check` that reads the same device comes true, as in the example; else it aborts and undoes.
When it was the last command nothing waits for it: the run ends as done, with the warning.
Put a `wait_until` or a `check` after it where that is not enough.
Where you accept that risk, write `unverified: continue` on the step:
`- { command: { device: fan, name: start }, unverified: continue }`. A command that has no
read-back at all runs as before. In every one of these cases the run carries a warning on its card.

**How it runs:**
- **Each command meets every gate** of a command: writes allowed, bounds,
  the check after write, the audit, the channel's protection.
- **It writes from outside the rules.** It pauses the channel's lower rules
  for its run, and a **safety rule holding a device stops it** at that
  step, then undoes.
- **One run per sequence and one sequence per device at a time.** A second
  start is refused in words.
- **Cancel holds until the end,** also during the last command: the run is then
  *cancelled* and undoes. So does a run that is past `max_duration_s` when its last step returns.
- **States** in words: *running*, *undoing*, *done*, *aborted* (with the
  step and the reason), *cancelled*.
- **A dry run** goes through every command without writing (each one still
  reads what it checks first) and shows the plan.
- A gateway restart in the middle of a run ends it; the steps are in the
  audit log.

**Started from:**
- the card's **Run…** (it asks for the parameters);
- `POST /api/sequences/<id>/run {params, dry_run}`;
- MQTT `mbg/sequences/<id>/run {"params": {...}}` (or `{"cancel": true}`),
  with its state on `mbg/sequences/<id>/state`. This is what an HMI button
  sends.

Running and cancelling are an operator's actions; writing a sequence is
an admin's.

### 3.11 A value from another system

Anything another system publishes over MQTT becomes a signal: add it as an
**MQTT device**, then use it as `device.field`. Its freshness and health
come with it. An example is a setpoint from a home-automation system, read by
a device `ha` with a row `export_limit` on topic `home/limits/export`:

```yaml
  when: "umg512.power_active_total < -ha.export_limit"
```

### 3.12 An export cap on a group of inverters (trim)

The grid connection allows only so much export: the attribute *Largest export
allowed* of the meter there. The rule lowers the inverters' power limit while
the export is over it, and raises it back once there is room. It works in
percent of that limit, so the same numbers fit a small plant and a large one.

```yaml
- id: export-limit
  label: Export cap
  target: { endpoint: pv, group: inverters, command: power_limit }
  kind: trim
  # the room under the cap, in % of it; this meter reads export as negative (W):
  #   exporting 90 % of what is allowed →  10 (room)
  #   exporting 105 %                   →  −5 (over)
  # floor: whole percents, so it ends just under the cap and rests there
  signal: floor(100 + umg512.power_active_total / attr("umg512", "grid_connection", "max_export_kw") / 10)
  signal_unit: "% under the cap"
  below: 0          # over the cap: lower the limit
  above: 7          # this much room: raise it back
  step: 10          # % per adjustment, at most
  gain: 0.6         # for each % past the threshold: 5 % over → 3 % down
  min: 0
  max: 100
  params: { revert_s: 300 }   # the inverter's own timer: back to 100 % if the gateway stops
  timing: { every_s: 5, debounce: 2, min_interval_s: 15, reassert_s: 120 }
  stale_after_s: 30
  on_stale: hold
  on_disable: safe  # disarmed: back to 100 %
```

- **Inverters that can give more than three times the limit** need a smaller `gain`, 0.3: each percent they move is a larger part of what is allowed.
- **Check the sign first.** Read the meter while exporting: here the
  export is negative, so the room is `100 + power…`. A meter that counts
  export as positive needs `100 − power…`.
- **`revert_s` and `reassert_s` together.** The inverter drops the limit by
  itself `revert_s` after the last write; `reassert_s` writes it again
  before that. If the gateway stops, the inverters are back at 100 % within
  5 minutes. With `revert_s: 0` the limit stays until something writes
  100 %.
- **Mind the bus.** A Fronius Datamanager takes ~5 s per write and
  collapses above ~26 transactions a minute: four units every 15 s is
  about 16 writes a minute.
- **With the over-voltage rule on the same inverters,** the template's
  channel `power` combines by `min`: the lower limit is the one written.
- **Another controller on the same export** (a Victron ESS holding a grid
  setpoint, an EMS) must not chase the same meter. One that follows the
  inverters' production is fine; one that holds the grid power constant
  would make up for every cut from its battery.

Tested armed on a working plant with several inverters: the export stayed around the cap, with short passes above it while clouds
moved, and every command was answered. That run found the shadow-to-armed and group fixes above.

### 3.13 The grid operator's limit, by contacts

*For a limit on the export, set up the page **DRM** instead: §3.16. This one limits what the inverters produce.*

In many places the operator can lower a plant's output from outside: a ripple-control or radio receiver with four
contacts (100 %, 60 %, 30 %, 0 %), or relays driven by its own remote terminal. Bring the contacts in through any
module with inputs that this gateway reads (here `io`, a Waveshare relay module with 8 inputs).

```yaml
- id: operator-limit
  label: Grid operator's limit
  layer: safety
  target: { endpoint: pv, group: inverters, command: power_limit }
  kind: steps
  # how much has to go, in %. Two contacts at once: the stricter. None at all: -1, not known, ignored
  signal: >-
    max(100 * io.input_4, 70 * io.input_3, 40 * io.input_2)
    if io.input_1 + io.input_2 + io.input_3 + io.input_4 > 0 else -1
  signal_unit: '% to take off'
  signal_valid: { min: 0, max: 100 }
  steps:
    - { at: 40, value: 60, label: 60 % }
    - { at: 70, value: 30, label: 30 % }
    - { at: 100, value: 0, label: 0 %, fast: true }
  release_below: 20
  normal: { value: 100 }
  params: { revert_s: 0 }     # the limit stays when the gateway stops
  timing: { every_s: 2, debounce: 2, min_interval_s: 5, reassert_s: 120 }
  stale_after_s: 30
  on_stale: hold              # contacts not read: the last order stands
```

- **An input is 1 when it is closed** on this module. Look at the device's page while the contact is closed; if yours is 0 then, write `(1 - io.input_4)`.
- **The smaller limit wins.** The over-voltage rule (§3.1), an export limit (§3.12, §3.14) and this one can be armed on the
  same inverters when the command's channel combines by `min` (the Fronius template does): the lowest value is the one written.
- **`revert_s: 0` in every rule on these inverters.** The rule with the lowest value is written with all of *its* parameters. If that is the export cap
  with `revert_s: 300` and the gateway stops, the inverters go back to 100 % after five minutes, and the operator's order with them.
  The same holds for a limit given by hand: *Reverts after* 0.
- **0 % means 0 or 1 %:** an inverter that says 1 % is taken as obeying (the tolerance of its command). If your operator measures that, open its contactor as well.
- **A receiver without a 100 % contact** cannot tell "no limit" from a broken wire. Then the signal is only the
  `max(…)`, and a wire that breaks lifts the limit.
- **After a restart of the gateway with the contacts not readable,** the rule does not know the last order and asks for nothing. The inverters keep the limit they
  hold, unless another rule raises it. The alert that the module does not answer comes after about two minutes. Four open contacts raise none.
- **What was asked, and when,** is on the rule's page (*History*), in InfluxDB (`rule_event`) and in the audit. That is not the energy lost: at night a limit costs nothing.
- **This is not a certified plant controller.** What your plant must have depends on the national rules, the grid operator's own
  requirements and your connection contract, not only on its size. Ask the grid operator before you rely on this.

### 3.14 The grid operator's limit, in watts

A remote terminal, a trader or an energy manager says **how much may be fed in, in W**. Bring it in as an MQTT
device (§3.11); here `op.feed_in_limit`, sent every 30 s, also when it does not change. The export cap of §3.12 feels its way down, step by step; an order
has to be met at once, so this rule works the limit out: what is used on site + what may be fed in, as a share of what the inverters can give.

```yaml
- id: operator-feed-in
  label: Feed-in limit, the smaller of contract and order
  layer: safety
  target: { endpoint: pv, group: inverters, command: power_limit }
  kind: steps
  # used on site = what the inverters give + what the grid gives (this meter reads export as negative)
  # 150000: what the inverters can give together, W · 20000: while no order comes · attr(…): the contract, in kW
  signal: >-
    clamp(100 - 100 * (min(1000 * attr("umg512", "grid_connection", "max_export_kw"), op.feed_in_limit if fresh(op.feed_in_limit) else 20000)
    + pv.power_active_total + umg512.power_active_total) / 150000, 0, 100)
  signal_unit: '% to take off'
  steps:                      # down at once (fast), back up only after a quiet minute (step_down_hold_s)
    - { at: 0, value: 100 }
    - { at: 0.01, value: 90, fast: true }
    - { at: 10, value: 80, fast: true }
    - { at: 20, value: 70, fast: true }
    - { at: 30, value: 60, fast: true }
    - { at: 40, value: 50, fast: true }
    - { at: 50, value: 40, fast: true }
    - { at: 60, value: 30, fast: true }
    - { at: 70, value: 20, fast: true }
    - { at: 80, value: 10, fast: true }
    - { at: 90, value: 0, fast: true }
  release_below: -1           # never: the first step is 100 %
  normal: { value: 100 }
  params: { revert_s: 0 }
  timing: { every_s: 2, debounce: 1, min_interval_s: 10, reassert_s: 120, step_down_hold_s: 60 }
  stale_after_s: 75
  on_stale: 0                 # the meter or the inverters are not read: the only limit that keeps every order
```

- **Steps of 10 %** always end on the safe side of the order. Make them finer if the lost energy matters.
- **`pv.power_active_total`** has to be the inverters and nothing else: the total of an installation is that of its first group. When the meter is that first group, write the sum of the inverters.
- **The quiet minute** also hides that the meter and the inverters are not read in the same second: for a moment after each change the sum is wrong.
- **Two numbers are yours:** what the inverters can give together, and what holds while no order comes. The contract is the attribute *Largest export allowed* of the meter. Agree on the last one with who sends the orders.
- **The meter lost:** after `stale_after_s` the inverters go to 0 %. If the operator never orders less than 20 kW, 10 (%) is enough here: 20 of 150 kW, with nothing used on site.
  With `hold` the feed-in would rise when something on site is switched off.
- **How fast:** the meter's and the inverters' reading time, then the writing: about 5 s for each unit behind a Fronius Datamanager. Try it, and time it, before you promise a figure.
- **`fresh()`** takes an order for old after a minute, so it has to be sent more often than that.

### 3.15 Loads that give way, in order

The connection allows 10 kW. When more is drawn, loads go off one after the other, the least needed first, and come back when
there is room. One rule for each load. Here a boiler of 3 kW and a car charger of 7 kW, each behind a contactor that a relay switches on.

```yaml
- id: shed-1-boiler
  label: Gives way first · boiler
  target: { device: io, command: relay_1 }
  kind: condition
  when: "umg512.power_active_total < 6000"       # 10 kW less the 3 kW it draws, and some more
  release: "umg512.power_active_total > 9500"    # nearly too much: let it go
  then: { params: { value: 1 } }
  else: { params: { value: 0 } }
  timing: { every_s: 2, debounce: 2, min_interval_s: 0, reassert_s: 120, off_for_s: 5, for_s: 600, min_off_s: 300 }
  stale_after_s: 30
  on_stale: safe                                 # the meter is lost: off
- id: shed-2-charger
  label: Gives way second · car charger
  target: { device: io, command: relay_2 }
  kind: condition
  when: "umg512.power_active_total < 2000"       # 10 kW less the 7 kW it draws, and some more
  release: "umg512.power_active_total > 9500"
  then: { params: { value: 1 } }
  else: { params: { value: 0 } }
  timing: { every_s: 2, debounce: 2, min_interval_s: 0, reassert_s: 120, off_for_s: 20, for_s: 300, min_off_s: 300 }
  stale_after_s: 30
  on_stale: safe
```

- **Who goes first** is the shorter `off_for_s`; who comes back first, when there is room for both, the shorter `for_s`. If both come back together and it is too much, or a load that was on
  comes back after the meter was lost, the first goes off again within seconds. If the draw falls under 9.5 kW before the second one's 20 s are over, it stays on.
- **`when` leaves room for the load itself:** under *what is allowed − what this load draws*. Else it comes back, goes over, and goes off again, every few minutes.
- **What is not under a rule is not shed.** Two loads that draw 10 kW together do not help against an oven, a kettle and a heat pump.
- **The relay module lost:** nobody can switch anything off, and the relays stay as they are. The breaker is what protects the cable, always; this rule only
  keeps it from tripping. Leave the relays in *Normal* mode; in the others the module does not listen to commands.
- **On a generator** (the *Generator transfer* template, device `gen`): add `and state_is(gen.transfer_state, "on grid")` to `when`, and to `release`
  `or state_is(gen.transfer_state, "on grid", "test run", "off") == 0`. The loads are let go while the generator starts, if `off_for_s` is shorter
  than its start and warm-up, and come back only on the grid. The gateway, its network and the relay module have to stay alive meanwhile: on a UPS.

### 3.16 One order for the whole plant (DRM)

On the page **DRM** you say what each input of the grid operator's equipment means: *reduce the export by X %* or *export at most X %*, always of
the connection limit (the attribute *Largest export allowed* of the meter at the connection). The gateway makes one number of it, `drm.export_limit_w`:
the connection limit while nothing is asked, less while an order stands. Beside it stands `drm.room_pct`: the room left under that limit, in whole percents of the
connection limit, under 0 when the export is over it. So the export cap and the operator's order are **one rule**:

```yaml
- id: export-limit
  label: Export limit, with the grid operator's order
  layer: safety
  target: { endpoint: pv, group: inverters, command: power_limit }
  kind: trim
  # the room left under the limit, by the meter and the sign set in its attributes
  # whole percents, so it ends just under the limit and rests there
  signal: drm.room_pct
  signal_unit: "% of the connection limit"
  below: 0
  above: 7
  step: 10
  gain: 0.6
  min: 0
  max: 100
  params: { revert_s: 0 }       # the limit stays when the gateway stops
  safe_params: { value: 100, revert_s: 0 }
  timing: { every_s: 5, debounce: 2, min_interval_s: 15, reassert_s: 120 }
  stale_after_s: 30
  on_stale: hold                # the meter silent while nothing is asked; during an order drm.room_pct goes to -100
  on_disable: safe
```

- **The sign of the meter is not written in the rule.** `drm.room_pct` takes it from the meter's attributes (*What this meter's positive power means*), so a meter set the other way turns the rule with it.
  A rule made before 3.120.1 has the sign in its signal and still works; the page DRM warns when it no longer agrees with the meter. Put it in shadow, write `drm.room_pct`, watch it, arm it.
- **The meter goes silent.** *During an order,* after 30 s `drm.room_pct` is −100: the inverters go down step by step, to 0 % in about two and a half minutes, and an alarm says so.
  When a load on site is switched off, the export rises and nobody sees it, so zero is the only limit that is sure to keep any order. They come back by themselves once the meter is read.
  *Without an order* the limit they have stays (`on_stale: hold`) and the alarm comes after about two minutes: stopping the plant for each pause of a meter would cost more than it protects.
  Where the connection limit itself must hold without a meter, write `on_stale: 0`; the inverters then go to 0 % at each loss, and for a moment after each start of the gateway.
- **An input that was never read** may be asking for less, so the order is *not known*. Until it is read, `drm.room_pct` never rises above 0: the rule can lower the inverters and not raise them. For a rule of the older kind
  `drm.export_limit_w` then has a value only while the export is over it. Without any input set up, nothing of this applies.
- **Nothing in it depends on the size of the plant.** Change the connection limit in the meter's attributes and the rule follows.
- **Inverters that can give more than three times the limit** need a smaller `gain`, 0.3: each percent they move is a larger part of what is allowed.
- **How long it takes:** a step of 10 % about every 15 s, so about two minutes from full power down to a quarter on a simulated plant.
- **With or without a battery the rule is the same.** What a battery takes is not exported, so the meter shows room and the inverters come back up.
- **A battery of a plant that has one** needs a rule of its own, or its energy manager does it: while `drm.order_active == 1 or drm.stop == 1` it charges from the surplus and feeds
  nothing into the grid. When the order is **0 %** the inverters are not let up for the battery: there is no room under a limit of zero.
- **`min: 0`,** else an order under the minimum cannot be met.
- **What can be read:** `drm.room_pct`, `drm.export_w` (what goes into the grid now, positive for export), `drm.export_limit_w`, `drm.connection_limit_w`, `drm.order_pct`, `drm.order_active`, `drm.order_known` (0 while an input was never read), `drm.stop` and `drm.disconnect`. A stop is not an order in percent: `order_active` stays 0 with it.
- **The board is silent, or the gateway restarts:** the last order known stands, and after two minutes an alert says that the board is not read. A contact is taken for released only while its board answers.

**One input that stops everything.** An input can also mean *stop the plant* (`drm.stop`) or *leave the grid* (`drm.disconnect`, which stops it too). Both stay after the contact is
released, until a person ends them on the page. Two rules carry them out: the inverters first, then the contactor, which opens with little or no current.

```yaml
- id: plant-stop
  label: Stop the plant
  layer: safety
  target: { endpoint: pv, group: inverters, command: power_limit }
  kind: condition
  when: "drm.stop == 1"
  then: { params: { value: 0, revert_s: 0 } }
  else: null                    # after the stop the export limit brings them back up
  timing: { every_s: 2, debounce: 1, min_interval_s: 5, reassert_s: 60 }
  stale_after_s: 30
  on_stale: hold
  on_disable: hold              # disarming it does not start the plant
- id: leave-the-grid
  label: Leave the grid
  layer: safety
  target: { device: io, command: relay_1 }           # 1 opens the contactor
  kind: condition
  when: "drm.disconnect == 1"
  then: { params: { value: 1 } }
  else: null                    # it never closes the contactor: a person does
  timing: { every_s: 2, debounce: 1, min_interval_s: 5, reassert_s: 60, for_s: 30 }    # half a minute for the inverters to go down
  stale_after_s: 30
  on_stale: hold
  on_disable: hold
```

- **To end a stop, the contact must be seen released:** its board answers and says so. If the board is broken, take the input out on the page, then end the stop.
  A stop is also kept when the file that remembers it is damaged; if nothing of it can be read and a stop input is set up, the plant is held stopped until a person ends it.
- **This is an operating stop, not the emergency stop of a machine or of a building.** That one is a wired button that opens a contactor with no program between them. Let the
  same button do both: one contact block in the wire, one on the input, so the gateway knows and tells.
- **`plant-stop` needs `export-limit` armed beside it:** after the stop it lets go, and the inverters go back to the limit they had, which the export limit then corrects.
- **The contactor opens after half a minute even if the inverters did not obey,** because the order is to leave the grid. It must be rated to break the plant's full current.
- **Nothing closes the contactor by itself,** neither the end of the stop nor a restart. Make a quick action for it on the page *Actions*.
- **Wire the input closed in normal use** and set it *active when it reads 0*: a wire that breaks then stops the plant instead of hiding it.
- **After the contactor opens,** the inverters lose the grid and stop by themselves, unless something on the site makes one (an inverter with a battery in island mode).
  Where that is the case, decide on which side of it the contactor stands, with who designed the installation.
- **The contactor's own feedback** (an auxiliary contact on another input) is what says that it opened. Put an alarm on it.

## 4. Export and import

**Rules → Export** downloads every rule as one YAML file. The download
button on a rule's card exports just that one. The file holds definitions
only: no live state, no decision history.

**Rules → Import**: paste the file or open it, then press **Check**. Every
rule is tried against **this** installation, and nothing is written yet:

| Status | Meaning |
|---|---|
| **new** | will be created |
| **replaces the one here** | an existing rule with this id will be overwritten (only with *Replace* ticked) |
| **already here** | same id exists; tick *Replace* to overwrite |
| **cannot import** | with the reason: the target device or command does not exist here, an expression names an unknown device, a field is out of range… |

**Import** then creates the valid ones. Two rules that keep this safe:

- **Imported rules always arrive in shadow**, even if the file says
  `armed`. The check says so. Arming is an act on the installation that
  runs the rule, after watching it there.
- **An armed rule here is never replaced by an import.** Put it in shadow
  first.

Typical uses: try a rule on a test gateway, then import it on the real one;
keep your rules in version control; copy a protection to a second site,
changing the device ids in the file first.

API: `GET /api/rules/export[?ids=a,b]`,
`POST /api/rules/import {yaml, apply, replace}` ([API.md](API.md)).

### Editing one rule as YAML

The rule editor has two tabs, **Form** and **YAML (advanced)**. The YAML
tab shows the whole rule — every key it holds, the ones the form does not
show too (a `description`, a step's own note, `target.param`). Edit it and
press **Check**: it runs exactly the checks **Save** runs (nothing is
stored) and shows what the rule would want now. **Save** works the same
from both tabs, with the same confirmation for an armed rule.

- `mode` and `enabled` are not in the YAML: arm, disarm, enable or disable
  from the rule card. A pasted `mode:` that differs from the rule's is
  refused; one that matches is dropped.
- The id cannot change here; to copy a rule, add a new one.
- Times are read as written (`at: 22:00`), and words such as `on` stay
  words; anchors and aliases (`&`, `*`) are not accepted. The same applies
  to Import.
- Back to **Form** only when the form can show the rule whole; otherwise
  the editor stays on YAML and says which key the form would drop.

## 5. When a rule does not do what you expect

| On the card | Why | What to do |
|---|---|---|
| *cannot run* | the target or an input does not resolve (renamed device, command not enabled) | the tooltip names it; fix the device or the rule |
| state **stale** | an input is older than `stale_after_s` | check the device is reading; raise `stale_after_s` for slow sources |
| signal **ignored** | outside `signal_valid` or a jump bigger than `max_step` | expected for glitches; widen it if real values are rejected |
| wants a value, actual stays | in shadow (nothing is written), or the command is refused | arm it; see the command's last result on the device |
| *the command does not take …: nothing is sent* | a clamp or a trim stopped between two values of a command that takes only a list | choose a ceiling from the list, or steps that fall on its values |
| changes too often | debounce/min interval too short | raise `debounce` (samples) and `min_interval_s` |
| reacts too slowly | debounce × every_s too long | lower them, or mark the emergency step `fast: true` |
| result **sent**, then **queued** | the device has not answered the last command yet; the next one waits for it (in order, never piled up) | normal for a slow link; if it stays, the device or its bus is away — after 3 failures an alert says so |
| result **cancelled — paused / capped / yielded / held** | asked again at the bus, the write was no longer right: the rule was paused, a ceiling under it was set, another rule won the channel, or the channel was written meanwhile and holds (§3.9) | nothing to do: it is sent again when it may. Often: look for the other writer (an EMS with `override_s`, a refresh) |
| alert *the rules engine has not run* | the rules thread stopped (the watchdog checks every 10 s) | look at the log; restart the gateway |

Every decision is also an InfluxDB point (`rule_event`) and an MQTT state
(`mbg/rules/<id>/state`), so you can chart a rule next to the values it
watches.

## 6. Actions: one press

What the plant is told every day, such as charge now, no export or pump at 20 Hz, has
a button on the **Actions** page (`#/actions`), with its own name, icon and colour, by
group. There is no limit to how many. An administrator makes them there (**Add action**,
**Manage**); an operator presses them; a viewer sees their state. The API and the file
call them quick actions. On a phone, open the page and add it to the home screen.

**The dashboard** shows a button only when the action says **Show on the dashboard too**.
While an action is active, or its end is not confirmed, the dashboard has a line for it
with the time left and **Stop**, whatever that option says.

**One target.** A command of a device or of a group with fixed values, or a sequence.
A press goes the way of every command: writes allowed, bounds, the check after the
write, the audit, the channel's protection, the safety rules.

**A duration** is the command's own write lease, at most 24 hours. At its end, or when
you press **Stop**, the gateway writes the command's safe value. So it needs one: set it
from the device's ⋯ → **Commands & bindings…**, or in the installation's group.
Without a duration the value stays, or, when the command has a lease of its own, for that
lease; the tile counts that time.

- If the gateway stops or restarts, the safe value is written then: a quick action does
  not go on after a restart.
- An action of a group is active as soon as one device has its value, also while another one
  does not answer. **Stop** ends those that were written; the ones still waiting are not written.
- If the device does not answer at the end, or answers with another value, the tile stays
  active, says that the safe value is not confirmed, and the gateway tries until the
  device takes it.
- The safe value is written at the end even if another controller wrote directly to the
  device meanwhile: the gateway cannot see that. What was written through the gateway is
  seen, and ends the action instead.
- Restoring or importing a configuration ends an active action first.
- If the command loses its safe value later, the tile says so and cannot be pressed. One that is
  active then still ends with the safe value it started with.
- A device with a timer of its own (*Reverts after*, `revert_s` of an inverter's power
  limit) gets it from the duration, one minute later: a second net for a gateway that is
  down at the end. Past what the timer can count, the gateway alone ends it. Over the API,
  a `revert_s` shorter than the duration is refused.
- When two people press at once, one press is sent and the other is told so. An active
  tile has only **Stop**; over the API or MQTT a press on it starts its time again.

**What the tile says is what the gateway knows.** Active means that the lease this press
took is still there. When a rule or another program writes the same command, the tile
says that it ended early, for a group on which units. If somebody changes what the action
does while you read the question, your press is refused and nothing is sent.

**Rules on the same channel.** While a rule drives the channel a press is refused,
unless the action pauses the rules for its duration (*Pause the rules on the same
setting*). The pause lasts exactly as long as the action: a new press starts both again,
and Stop, another writer or a restart ends both. A pause that a person set stays. Safety rules are never paused.

**An outside controller** (an EMS, Node-RED) that writes the same setting can change it
back. The gateway cannot see that; the confirmation says so where it is likely.

**An on / off switch** (*Type* in the window) is one control that shows whether the device is on
and changes it. You choose what it writes to turn on, what it writes to turn off, and the
reading that tells which it is; by default, that is what the command itself checks after writing. The
window says what it makes of the reading now. The state is the device's, whoever changed
it. When it is not known (no recent reading, or a group with some on and some off), the tile offers
both **Turn on** and **Turn off**. A switch has no duration.

While an armed rule controls the setting, a press of a switch is refused too. With *Pause them after each press*
the rules on that setting wait for the time you give (1 minute to 24 hours), counted from the last press, also over a
restart. The tile says which rules wait and for how long, and **Resume the rules now** ends it. Then each rule asks
again for what it wants, under its own on/off times: it may change the device back. A press that was not
done pauses nothing, and a switch that is changed or deleted gives the rules back, as does an import or a restore. Safety rules are never paused.

**From another program, over MQTT.** Tick *Also over MQTT* and the action has topics of its own:

| Topic | |
|---|---|
| `mbg/actions/<id>/set` | write `ON` or `OFF` for a switch (`STOP`: the rules it paused decide again), `PRESS` or `STOP` for a button; or `{"do": "on", "id": "<8..64, one for each press>", "source": "ha"}` |
| `mbg/actions/<id>/state` | retained JSON: `state` (`ON`, `OFF`, null = not known), `status`, `available`, `reason`, `ends_at`, `last`; for a switch that paused rules also `rules_paused` and `rules_paused_until` |
| `mbg/actions/<id>/result` | how each request ended, a refusal included |

There is no toggle: a message delivered twice would undo itself. An `id` sent again is not
pressed again. The last message wins: an `OFF` that comes while `ON` is still being sent is sent after it, and
`STOP` does not wait. Two gateways on one broker need different names for their actions: both
obey the same topic. With Home Assistant discovery on, the action appears there by itself.
It needs *Writes over MQTT* (Settings → Security) and a broker with a user and a password. The
question before sending is not asked there, and every program that may write to that topic can
press it: limit that in the broker's access list.

Over HTTP: `POST /api/quick-actions/<id>/run {"press": "<unique>"}`, with `"do": "on"` or `"off"`
for a switch; see [API.md](API.md).
