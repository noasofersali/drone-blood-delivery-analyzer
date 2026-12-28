# Drone Blood Delivery Analyzer

**Separating storage effects from transport effects on red blood cell hemolysis after drone airdrop**

Final project proposal for the *Python with AI* course (Weizmann Institute of Science).
Course repository: `<link to the course repo>`

---

## 1. Background

Drones can deliver blood units to places that ground transport cannot reach in time. In an airdrop,
the blood box is released from a hovering drone, falls, is slowed by a parachute and hits the ground.
The question is whether this mechanical stress damages red blood cells, which is measured as
**hemolysis** (the percentage of hemoglobin released from broken red cells).

Two things raise hemolysis in a blood unit:

1. **Storage age.** Hemolysis rises slowly during normal refrigerated storage, even when the unit is
   never moved ([storage lesion](https://en.wikipedia.org/wiki/Storage_lesion)). Regulators set an
   upper limit: **0.8 %** at the end of storage (Council of Europe) and **1 %** (US FDA).
2. **Transport.** Acceleration, vibration and impact can break red cells.

A measured hemolysis value mixes both. This app separates them. It answers four questions, one per
part of the app:

| Part | Question |
|---|---|
| **Plan** (weather & route) | Can we fly there on that day, and will the blood stay cold enough? |
| **Predict** (drop simulator) | What forces will the box feel for a given height, mass and parachute? |
| **Measure** (flight analysis) | What forces did the box actually feel during the parachute opening and the impact? |
| **Explain** (hemolysis + storage) | How much of the measured hemolysis is above what storage age alone predicts? |

The app is a Flask web application with one tab per part. It continues my earlier course assignments
(day03–day06), which analyzed hemolysis results by group and day.

### Terms used

- **Hemolysis %**: free hemoglobin as a percentage of total hemoglobin in the unit.
- **g**: acceleration in units of Earth's gravity (1 g = 9.80665 m/s²).
- **Δv (velocity change)**: the change in speed during a short event, found by integrating acceleration over time.
- **Terminal velocity**: the constant speed a falling object reaches when air drag equals its weight ([Wikipedia](https://en.wikipedia.org/wiki/Terminal_velocity)).
- **Barometric altitude**: height calculated from air pressure ([Barometric formula](https://en.wikipedia.org/wiki/Barometric_formula)).
- **Headwind / tailwind**: the part of the wind blowing against / with the drone's direction of travel.

---

## 2. What the app does: overview

```
           ┌──────────────────────────┐
  Tab 5    │ Weather & route (Plan)   │──► air density, wind → Tab 4
           └──────────────────────────┘
           ┌──────────────────────────┐
  Tab 4    │ Drop simulator (Predict) │◄── calibrated with measured values from Tab 3
           └──────────────────────────┘
           ┌──────────────────────────┐
  Tab 3    │ Flight analysis (Measure)│──► peak g, Δv, force per flight → Tab 2
           └──────────────────────────┘
           ┌──────────────────────────┐
  Tab 2    │ Storage & transport      │──► expected vs. observed hemolysis per unit
           │ effect (Explain)         │
           └──────────────────────────┘
           ┌──────────────────────────┐
  Tab 1    │ Hemolysis analysis       │    (existing app from day06)
           └──────────────────────────┘
```

Each tab works on its own with its own inputs. The tabs are also connected: results from one tab can
be passed to another (for example, the measured impact g of each flight is shown next to the excess
hemolysis of the units carried on that flight).

**Files are shared between tabs.** A file is uploaded once: the app remembers the last file of each
kind (hemolysis file, units table, flight logs) in the browser session, and every tab that needs it
uses it without a new upload. Each upload field shows the file in use and the tab it was chosen in;
choosing a new file replaces it everywhere. When you come back to a tab, its results are shown again.

**Results can be downloaded.** Each main table has a "Download CSV" button, with clear column names
and units, ready for Excel, Prism or R: Tab 2 (every measurement, mean excess per group and day,
per-flight means), Tab 3 (all analysed flights with their weather) and Tab 5 (the whole day hour by
hour at both points, with the GO / NO-GO result and failed rules of each hour).

---

## 3. Input files

All example files in this repository are **generated (made-up) data** with the same format as real
data. No real research data is included.

### 3.1 Hemolysis results (Tab 1, Tab 2)
Same format as day06. Columns are detected automatically, even if the names differ
(including Hebrew names).

| Column | Meaning | Example |
|---|---|---|
| ID | blood unit number | 501 |
| group | study group | `control`, `drone`, `drone + parachute` |
| time / day | day of measurement after the flight | 0, 1, 2 |
| hemolysis | hemolysis % | 0.21 |

### 3.2 Units table (Tab 2)
Links each blood unit to its storage age and the flight it was on.

| Column | Meaning | Example |
|---|---|---|
| ID | blood unit number (same as in 3.1) | 501 |
| storage_age_days | age of the unit (days since collection) on day 0 of the study | 12 |
| flight_id | the flight that carried the unit; empty for control units | `F06` |

### 3.3 Flight sensor logs (Tab 3)
Two CSV files per flight, exported from an enDAQ data logger. Both use the same clock (seconds).

**Acceleration file** (`<flight>a.csv`): sampled at about 1,000–10,000 Hz.

| Column | Unit | Notes |
|---|---|---|
| time | s | |
| x, y, z | g | three axes of the sensor |

The file may or may not have a header row (both versions exist). The app detects this.
The acceleration file is usually a cut-out window (from a few seconds to a few minutes) of the full
recording.

**Pressure file** (`<flight>p.csv`): sampled at about 10 Hz, covers the whole recording.

| Column | Unit |
|---|---|
| time | s |
| pressure | Pa (pressure inside the box) |

### 3.4 Literature storage curve (Tab 2)
`data/literature_storage_curve.csv`: hemolysis values from published studies of red cells stored in
SAGM solution. Users can add more sources to this file.

| Column | Meaning |
|---|---|
| source | short reference name |
| day | storage day |
| hemolysis_mean | mean hemolysis % |
| hemolysis_low, hemolysis_high | range (if reported) |

Starting values (to be checked against the original papers before submission):

| Day | 0 | 1 | 7 | 14 | 21 | 28 | 35 | 42 |
|---|---|---|---|---|---|---|---|---|
| Series A, mean % | 0.081 | 0.099 | 0.177 | 0.231 | 0.269 | 0.297 | 0.327 | 0.359 |
| Series B, mean % | 0.10 | | | | | | | 0.553 |

### 3.5 Weather (Tab 5)
Downloaded from the free [Open-Meteo](https://open-meteo.com/) service (no API key needed).
The tests use saved example responses, so they don't need internet.

**Weather log.** Every download is saved, so the conditions of each plan and each real flight are kept
and can be checked later:
- the raw response as JSON in `weather_log/raw/<date>_<time>_<point>.json`;
- one row per point and hour in `weather_log/weather_log.csv`:

| Column | Meaning | Example |
|---|---|---|
| fetched_at | when the data was downloaded | 2026-12-20 09:30 |
| source | `forecast` or `archive` | archive |
| flight_id | the flight it belongs to, or `plan` | F06 |
| point | `start` or `drop` | drop |
| lat, lon | position | 31.1890, 34.6420 |
| time | local hour the values are for | 2026-11-17 10:00 |
| temperature_c | air temperature at 2 m | 12.4 |
| wind_speed_ms, wind_dir_deg | wind at flight height (or 10 m, see 5.2) | 2.4, 285 |
| gust_ms | wind gusts | 4.1 |
| precip_mm | rain in that hour | 0 |
| pressure_pa | surface pressure | 99160 |

`weather_log/` is in `.gitignore` (it holds real plans); a generated example log is in `example_data/`.

### 3.6 Drone and payload settings (Tab 4, Tab 5)
Entered in a form (default values in brackets, all can be changed):
drone cruise airspeed [15 m/s], maximum wind [10 m/s], maximum gusts [12 m/s], operating
temperature range [−10 to 45 °C], maximum rain [0 mm/h], flight endurance [30 min],
payload mass [3 kg], box size [0.3 × 0.2 × 0.2 m], parachute diameter [1.2 m], drop height [200 m],
parachute opening delay [7 s], parachute fill time [0.1 s], stopping distance at impact [0.03 m].

---

## 4. Methods, part by part

All calculations use SI units internally (m, s, kg, Pa, m/s²). Values in g are converted with
`a [m/s²] = a [g] × 9.80665`.

### Tab 1: Hemolysis analysis (existing, from day06)

Kept as it is:
- automatic column detection (long and wide files, Hebrew names);
- one-way ANOVA per day, Levene's test, Tukey HSD when significant;
- interactive Plotly chart: click to exclude a measurement, with a note explaining why;
  statistics recalculate immediately;
- before/after comparison when exclusions change significance.

### Tab 2: Storage and transport effect

**Goal:** for each unit, compare the measured hemolysis with the value expected from storage age alone.

**2.1 Expected hemolysis curve.** From the literature table, build a curve H(d) of expected
hemolysis by storage day d. Two methods (the user picks one):

- **Interpolation:** straight lines between the literature points (`numpy.interp`).
- **Fitted curve:** fit a smooth saturating curve with `scipy.optimize.curve_fit`:

  H(d) = a + b · (1 − e^(−d / τ))

  where a is hemolysis on day 0, a + b the long-term level, and τ the time scale in days.
  Report the fitted parameters and R².

The curve is built from **one** literature series (by default the one with the most points; the user
can choose another), because series from different labs differ in level. The range between the lowest
and highest literature series is shown as a shaded band ("expected range").

**2.2 Expected value for each measurement.** A unit with storage age d₀ on study day 0, measured
on study day t, has storage age d₀ + t. Its expected hemolysis is:

  H_expected = H(d₀ + t)

**2.3 Excess hemolysis.**

  excess = H_observed − H_expected

Calculated for every measurement. Per group and day: mean excess ± SEM, and a one-sample t-test of
whether the mean excess differs from 0 (`scipy.stats.ttest_1samp`).

The **control group** (units not flown) is the best baseline, because it was measured in the same lab
with the same method. The app therefore also shows the difference from the control group, and a note
that literature values come from other labs.

**2.4 Regulatory limits.** Every plot shows horizontal lines at 0.8 % (EU) and 1 % (FDA). Units above
a limit are highlighted.

**2.5 Link to flight stress.** For flown units, the impact peak g and Δv of their flight (from Tab 3)
are added to the table. Units that flew together share one impact, so they are **not independent**:
testing every unit on its own would count one flight several times and make the p-value look stronger
than it is (pseudo-replication). So the excess of the units of each flight is **averaged first**
(mean ± SEM per flight, last study day), and the Spearman correlation (`scipy.stats.spearmanr`) uses one
point per flight, n = number of flights. With 8 flights or fewer the p-value is **exact**: every possible
pairing of the flights' impacts and means is tried (`scipy.stats.permutation_test`), because the usual
approximation is wrong for so few points. A warning is shown when there are fewer than 5 flights.
The scatter plot shows the flight means with SEM bars, and the single units faded behind them.

**Plots:**
- expected curve with literature points and range band; the user's units placed on it by age
  (observed values as points);
- excess hemolysis by group and day (box plot + points);
- excess hemolysis vs. impact peak g.

### Tab 3: Flight analysis

**Goal:** from the pressure and acceleration logs, find the flight phases and describe the parachute
opening and the impact: force, g and velocity change.

**3.1 Altitude from pressure.** Remove single-sample spikes (for example the pressure spike at impact)
with a rolling median (5 samples). Then calculate height above the landing point with the barometric
formula:

  h = 44330.8 · (1 − (P / P₀)^0.190263)   [m]

where P₀ is the ground pressure, taken as the median pressure in the last 10 s of the recording
(after landing). The user can change this window.

**3.2 Vertical speed from pressure.** Fit a straight line to h(t) in a sliding window
(default 1 s) and take its slope:

  v_vertical = −dh/dt   (positive = descending)

A sliding linear fit is used instead of differences between neighbouring points, because pressure
is noisy (± 5 Pa ≈ ± 0.4 m).

**3.3 Flight phase detection** (automatic, all thresholds editable):

| Phase | Rule |
|---|---|
| Before drop (hover) | v_vertical below 1 m/s, box above the ground |
| Free fall | v_vertical rises above 5 m/s |
| Parachute opening | first acceleration peak above 5 g after free fall starts, followed by a drop in v_vertical |
| Parachute descent | v_vertical steady (standard deviation below 1 m/s over 2 s) |
| Impact | largest acceleration peak after descent, at h ≈ 0 |
| On the ground | v_vertical ≈ 0 and h ≈ 0 |

The phases are shown as coloured bands on the plots. The user can move the phase boundaries by hand
if the automatic detection is wrong (and a note is saved, as in day06).

Summary values from pressure: drop height, mean free-fall speed, steady parachute descent speed,
total fall time.

**3.4 Acceleration events.** For the two events (parachute opening and impact):

1. **Event window:** the resultant acceleration

   |a| = √(a_x² + a_y² + a_z²)

   crosses a threshold (default 2 g). Crossings closer than 50 ms are merged into one event.
   The window starts 20 ms before the first crossing and ends 20 ms after the last.
2. **Primary pulse and rebounds (impact):** merging can pull a rebound (the box bouncing) into the impact
   window, and integrating over it would add the rebound to |Δv|. So the window is split into pulses:
   runs of |a| above the threshold, where a dip shorter than 5 ms does not split a run. The pulse with
   the highest peak is the **primary pulse**. The impact's Δv and impulse are integrated from the window
   start to the end of the primary pulse + 20 ms (at most halfway to the next pulse). Later pulses in the
   window, and separate events up to 0.5 s after the impact peak, are listed as **rebounds** (time after
   the peak, peak g) and flagged on the page; the Δv over the whole window is shown next to it.
3. **Offset removal:** subtract the mean of each axis in a quiet 0.5 s period before the event.
   (The sensor seems to read about 0 g at rest rather than 1 g, so the app does not assume gravity is
   included. Offset removal handles both cases.)
4. **Optional low-pass filter:** 4th-order Butterworth, zero-phase (`scipy.signal.butter` +
   `filtfilt`). Cut-off chosen by the user (default off).

**3.5 Values calculated for each event.**

| Value | Formula |
|---|---|
| Peak acceleration per axis and resultant | max of \|a_x\|, \|a_y\|, \|a_z\|, \|a\| (in g) and time of peak |
| Pulse duration | time with \|a\| above the threshold |
| Velocity change per axis | Δv_i = ∫ a_i dt over the window (trapezoid rule, `scipy.integrate.trapezoid`); for the impact, up to the end of the primary pulse |
| Velocity over time | v_i(t) = ∫ from window start to t of a_i dt (`scipy.integrate.cumulative_trapezoid`) |
| Total velocity change | \|Δv\| = √(Δv_x² + Δv_y² + Δv_z²) |
| Force per axis and total | F = m · a, with m = payload mass (N) |
| Peak force | m · \|a\|_max |
| Impulse | J = ∫ F dt = m · Δv (N·s) |

Integration is done **only inside the short event windows** (well under a second), because integrating
acceleration over a long time builds up drift.

**3.6 Cross-check between the two sensors.** The velocity change at impact, from acceleration, should
be close to the descent speed just before impact, from pressure (the box goes from falling to stopped).
The app shows both values and the difference in %, and flags a difference above 30 %.

**3.7 Whole-recording summary.** Number of shocks above 2, 5, 10 and 20 g; time spent above 2 g;
RMS acceleration per phase (vibration level).

**3.8 Weather at the time of the flight.** For each flight, the app downloads the Open-Meteo archive
values for the drop point and the drop hour (Tab 5 functions), saves them in the weather log, and
shows wind, gusts and air temperature in the all-flights table.

**Plots (Plotly, interactive, zoomable):**
- height and vertical speed vs. time, with phase bands (phase names above the plot area, not on the data);
- |a| vs. time for the whole window, with x, y, z available from the legend, and the two events
  marked with a point and a short label. The whole window is downsampled for display, but the samples
  around each event are kept at full rate, so the peaks are not lost;
- for each event: zoomed acceleration per axis, velocity per axis and |Δv| (from integration) with the
  descent speed from pressure as a reference line, and force; on the impact plots the primary pulse and
  any rebounds inside the window are shaded;
- a summary table of all flights side by side, including the weather at the drop time.

All numbers in the summary cards and tables come from the same arrays that are plotted.

### Tab 4: Drop simulator

**Goal:** predict the fall, the parachute opening and the impact for any height, mass and parachute,
and show how each one changes the forces.

**4.1 Equation of motion** (vertical, downward positive):

  m · dv/dt = m · g − ½ · ρ · C_d · A · v²

solved numerically with `scipy.integrate.solve_ivp`, from release (v = 0) until h = 0.

- ρ = air density = P / (R · T), with R = 287.05 J/(kg·K). Default 1.225 kg/m³, or calculated from
  the weather tab (pressure and temperature at the drop point and hour).
- Before the parachute opens: C_d · A of the box (default C_d = 1.05, A = box face area).
- **Parachute opening:** opens after a delay t_open after release (default 7 s), and its C_d · A grows
  linearly to its full value over a fill time t_fill (default 0.1 s). Parachute C_d default 1.5,
  A = π · D² / 4. A real parachute opens with a short sharp jolt; a fill time of 1 s gives an opening
  peak of only ~3.5 g, far below the ~14 g measured, so t_fill is set by calibration (4.4).

**4.2 Values from the simulation.**

| Value | Formula / method |
|---|---|
| Terminal velocity (box alone, under parachute) | v_t = √(2 · m · g / (ρ · C_d · A)) |
| Speed at parachute opening | v at t_open (from the simulation) |
| Opening deceleration | a = (½ · ρ · C_d · A(t) · v² − m · g) / m; peak value in g |
| Impact speed | v at h = 0 |
| Impact deceleration | with a stopping distance s (packaging and ground give, default 0.03 m): mean a = v² / (2 · s), pulse duration Δt = 2 · s / v; for a half-sine pulse, peak a = (π / 2) · mean a = π · v² / (4 · s) |
| Impact force | F = m · a |

**4.3 What-if graphs** (each as a line plot, one line per value of a second parameter):
- impact peak g vs. drop height, one line per mass;
- impact peak g vs. mass, one line per parachute diameter;
- parachute opening peak g vs. opening delay;
- speed and height vs. time for the chosen settings, with and without a parachute.

Expected findings the graphs should make visible:
- without a parachute, impact speed keeps rising with height (up to the box's terminal velocity);
- with a parachute, above a certain height the impact speed hardly changes, because the box reaches
  terminal velocity under the parachute;
- for the same impact speed, a heavier box feels the **same g** but a **larger force**; with a
  parachute a heavier box falls faster, so its impact g is also higher.

**4.4 Calibration from a measured flight.** The user can load the results of a flight from Tab 3.
The simulator then:
- sets parachute C_d · A so that the simulated terminal velocity matches the measured parachute
  descent speed (v_t formula solved for C_d · A);
- sets the stopping distance s so that the simulated impact peak g matches the measured one
  (s = π · v² / (4 · a_peak));
- sets the fill time t_fill so that the simulated opening peak matches the measured one
  (searched numerically, for example with `scipy.optimize.brentq`);
- shows simulated and measured speed curves on the same plot, and the measured values next to the
  simulated ones in the summary cards.

After calibration, the what-if graphs use the calibrated values.

**4.5 When the model should not be trusted.** Each result is checked and marked in the cards, the
hover text and the graphs:
- **Parachute not open in time:** the box lands before t_open + t_fill. Shown with a red badge; in the
  what-if graphs these points are drawn as a faded dotted line, joined to the solid line at the first
  height where the parachute opens in time.
- **Outside the calibrated range:** the impact speed is more than 2 × the measured descent speed. The
  stopping distance s was calibrated at low speed and is not valid for a hard landing (the packaging
  would bottom out), so g values there are an estimate only (orange badge).
- Because impact g grows with v², the what-if graphs of impact g use a **log y axis** with plain labels
  (1, 10, 100, 1,000).

**Model limits (shown in the app):** vertical motion only, no wind, no swinging under the parachute,
simple parachute opening, impact as one half-sine pulse.

### Tab 5: Weather and route

**Goal:** before a flight, check whether the weather allows flying, how long the flight takes and
whether the blood stays within its temperature range.

**5.1 Inputs:** start point and drop point, date, take-off hour, flight height, and drone settings
(section 3.6). Each point can be typed ("lat, lon") or **chosen by clicking on the map**: a switch
says whether the click sets the drop point (default) or the start. Choosing a new point, or changing
the date, downloads the weather again for that point, and everything on the tab is recalculated.
The map keeps the user's zoom when a point moves (the points are updated with `Plotly.restyle`, the
click position comes from the map's click event).

**5.2 Weather data** from Open-Meteo, for both points, one request per point for the chosen day:
- dates from about 60 days ago up to 16 days ahead: forecast service
  `https://api.open-meteo.com/v1/forecast`, wind at 120 m;
- older dates (for example the day of a real flight): archive service
  `https://archive-api.open-meteo.com/v1/archive`, wind at 100 m (the archive has no 120 m level);
- more than 16 days ahead: a clear message ("the forecast only goes 16 days ahead"), no request.

Request parameters:

```
latitude, longitude          the point (4 decimals)
hourly=temperature_2m,wind_speed_10m,wind_direction_10m,
       wind_speed_120m,wind_direction_120m,          (100m for the archive)
       wind_gusts_10m,precipitation,surface_pressure
wind_speed_unit=ms           wind in m/s
timezone=auto                hours in the local time of the point
start_date=end_date=<date>   one day, 24 hourly values
```

The response also gives the ground height of each point (`elevation`), shown next to the source.
Surface pressure comes in hPa and is converted to Pa. Gusts are only available at 10 m and are used
as they are (shown as "gusts at 10 m"). The tab always shows where the data came from: "live forecast",
"live archive", or, when Open-Meteo cannot be reached, "example data" with a warning (the tab keeps
working offline with the generated example weather).

The app shows the downloaded values in an hourly table (both points side by side, values above a
limit in red, the chosen hour highlighted) and saves them to the weather log (section 3.5).

If wind at flight height is not available, estimate it from the 10 m wind with the power law:

  v(h) = v₁₀ · (h / 10)^α,  α = 0.14

**5.3 Route geometry.**
- Distance ([haversine formula](https://en.wikipedia.org/wiki/Haversine_formula)):

  d = 2R · asin(√(sin²(Δφ/2) + cos φ₁ · cos φ₂ · sin²(Δλ/2))),  R = 6371 km

- Direction of travel (bearing):

  θ = atan2(sin Δλ · cos φ₂, cos φ₁ · sin φ₂ − sin φ₁ · cos φ₂ · cos Δλ)

**5.4 Wind effect.** Wind direction in weather data is the direction the wind comes **from** (β).
With wind speed W:

  headwind = W · cos(β − θ),  crosswind = W · sin(β − θ)

  ground speed ≈ airspeed − headwind,  flight time = d / ground speed

(Simplified: the drone is assumed to correct for crosswind without losing speed.)
For the flight time, the winds of the start and drop points are averaged **as vectors** (east and north
components), not by averaging the directions.

**5.5 Parachute drift.** Using the descent speed from Tab 4 (or Tab 3) and the wind at the **drop
point**:

  descent time = drop height / descent speed,  drift = W_drop · descent time

The box moves downwind, toward the direction β + 180°. The expected landing point is

  east = drift · sin(β + 180°),  north = drift · cos(β + 180°)   (metres from the drop point)

Shown in its own plot in metres (the drift is a few hundred metres, too small to see on the route map):
drop point, expected landing point, and a dashed circle of radius = drift, in case the wind turns.

**5.6 Go / no-go.** Each rule is checked and shown as ✓ or ✗ with the reason
(for example "gusts 14 m/s > limit 12 m/s"). For wind, gusts and rain the **stricter (higher) value of
the two points** is used:

| Rule | Check |
|---|---|
| wind | wind at flight height ≤ maximum wind |
| gusts | gusts ≤ maximum gusts |
| rain | precipitation ≤ maximum rain |
| temperature | air temperature within the drone's operating range |
| reach | ground speed > 0 and flight time ≤ 70 % of endurance (30 % battery reserve) |

Overall: GO only if all rules pass. On NO-GO, the app names the failed rules and the next hour of the
same day when all rules pass ("Next GO hour today: 13:00"), or says there is none.

**5.7 Blood temperature during transport.** Red cells must be transported at **1–10 °C**. The box is
modelled with [Newton's law of cooling](https://en.wikipedia.org/wiki/Newton%27s_law_of_cooling):

  T_box(t) = T_air + (T_start − T_air) · e^(−t / k)

t = minutes after take-off; T_start = temperature of the blood at take-off (default 4 °C);
T_air = mean of the air temperatures at the two points at the take-off hour; k = time constant of the
box in minutes (default 60 min, depends on insulation, can be set from a measured box). Time until the
blood leaves the allowed range:

  t_limit = −k · ln((T_limit − T_air) / (T_start − T_air))

with T_limit = 10 °C when the air is warmer than 10 °C, or 1 °C when the air is colder than 1 °C
(no limit when the air is between 1 and 10 °C). The app compares t_limit with the flight time and
shows the expected blood temperature at arrival.

**5.8 Weather log.** Every download (forecast for a plan, archive for a past flight) is written to
the weather log described in section 3.5, with the time it was downloaded. The log is shown as a table
at the bottom of the tab, and Tab 3 reads it for the weather at each flight.

**Plots and tables:** route map (Plotly map, start and drop point; the background tiles need internet,
the route still shows without them). Use the `carto-voyager` (or `carto-positron`) map style, not
`open-street-map`: OpenStreetMap's own tile servers block requests from pages that don't follow their
[tile usage policy](https://operations.osmfoundation.org/policies/tiles/) (for example a page opened
straight from disk), and they show an "Access blocked" image instead of the map; drift plot in metres; wind and gusts by hour with the limits and
the take-off hour as legend entries (no text on the plot); expected blood temperature vs. minutes
after take-off with the 1–10 °C band, arrival time and the time the limit is reached; the hourly
weather table; the go/no-go list; the weather log.

---

## 5. Example data generator

`make_example_data.py` creates all example files with **known true values**, so the results can be
checked:

- hemolysis and units tables: 3 groups × 8 units × 3 days, with storage ages of 5–35 days, values
  following the literature curve plus a known excess for the flown groups and random noise;
- flight logs for 3 flights: pressure at 10 Hz for the whole flight (hover, drop from a set height,
  free fall, parachute opening at a set time, steady descent, landing, ground), with ± 5 Pa noise and
  a spike at impact; acceleration at 1,000 Hz (keeps the files small) for a window around the drop, with sensor noise, a
  parachute opening jolt, an impact half-sine pulse with known peak and duration, and two smaller
  rebounds (90 and 200 ms later); F03 also has a third rebound only 35 ms after the impact, close enough
  to be merged into the impact window, to check that it is kept out of Δv;
- saved example weather responses (JSON) for two locations and one date, and an example weather log
  with archive rows for the three example flights.

The generator uses a fixed random seed, so the files are the same every time.

---

## 6. Tests

Tests follow the course rules: **known answers from fake data**, and expected values calculated with
a **different method** than the code (by hand or with a formula), never with the same function.

| Module | Test | Expected answer |
|---|---|---|
| storage | interpolation returns the literature values at the literature days | exact table values |
| storage | curve fit on data made from known a, b, τ | parameters recovered within 1 % |
| storage | excess = observed − expected for a hand-made unit | hand calculation |
| flight | P = P₀ gives h = 0 | 0 m |
| flight | pressure 1,000 Pa below P₀ (P₀ = 101,325 Pa) | h = 83.6 m (formula by hand) |
| flight | pressure falling at a constant rate | constant vertical speed, known value |
| flight | constant 2 g for 0.1 s on one axis | Δv = 1.961 m/s |
| flight | half-sine pulse, peak A, duration T | Δv = 2 · A · T / π |
| flight | generated flight file | phases found within 0.2 s of the true times |
| flight | file with and without a header row | same result |
| flight | generated impact | Δv from acceleration within 10 % of the descent speed from pressure |
| flight | half-sine impact + a rebound 30 ms later | Δv = 2 · A · T / π of the main pulse only; rebound listed |
| flight | F03 (rebound inside the window) | primary Δv within 10 % of the descent speed; whole-window Δv clearly larger |
| storage | 3 flights × 2 units, means rising with impact g | ρ = 1, exact p = 2/3! = 0.33 (not 0) |
| drop model | no drag (C_d = 0), 1 s after release | v = 9.807 m/s, fallen 4.903 m |
| drop model | long fall with drag | speed reaches v_t from the formula within 1 % |
| drop model | impact: v = 4 m/s, s = 0.05 m | mean a = 160 m/s² (16.3 g), Δt = 25 ms |
| drop model | calibration with a known descent speed | the returned C_d · A gives that speed back |
| route | 1° of latitude along a meridian | 111.19 km |
| route | wind from the north, flying north | headwind = W, crosswind = 0 |
| route | cooling: T_air = 30, T_start = 4, k = 60 | t_limit = 60 · ln(26/20) = 15.7 min |
| route | wind from 90° and from 270°, both 5 m/s (vector mean) | mean wind 0 m/s |
| route | drift: W = 6 m/s from the north, 200 m at 4 m/s | 50 s, landing 300 m south of the drop point |
| route | air density: P = 101,325 Pa, T = 15 °C | ρ = 1.225 kg/m³ |
| weather | saved weather JSON with gusts above the limit | NO-GO, reason "gusts" |
| weather | saved weather JSON with calm weather | GO |
| weather | route too long for the battery (calm air, 20 km at 15 m/s = 22.2 min > 21 min) | NO-GO, reason "reach" |
| weather | day with NO-GO at 10:00 and GO from 13:00 | next GO hour = 13 |
| weather | saving a downloaded response | one CSV row per point and hour with all columns, raw JSON file written |
| weather | date 100 days ago / tomorrow / 20 days ahead | archive request / forecast request / message, no request |
| weather | saved response where `wind_speed_120m` is empty | wind estimated from 10 m with the power law, marked as estimated |
| weather | no internet (request fails) | example data shown with a warning, no crash |
| drop model | parachute opens after 7 s, drop height 50 m | flagged "parachute not open in time" |
| drop model | impact speed 10 m/s with calibrated descent speed 3.8 m/s | flagged "outside calibrated range" |
| app | each tab opens; upload of a wrong file type | page loads; clear error message |
| app | weather tab when the internet is not available | clear message, no crash |

Run with:

```
pip install -r requirements.txt
python -m pytest -v
```

---

## 7. How to install and run

```
pip install -r requirements.txt
python make_example_data.py      # creates the example files (already included in the repo)
python app.py
```

Then open <http://127.0.0.1:5000>. On a Mac, port 5000 may be taken by AirPlay; then run
`python -m flask --app app run --port 5050` and open <http://127.0.0.1:5050>.
Each tab has a button to load the example files, so the app can be tried without real data.

> Plotly and the map tiles are loaded from the internet, and the weather tab needs internet to download
> weather data. Without internet it shows the example weather with a warning.

**What to expect with the example files:**
- Tab 1: no difference between groups on day 0, a significant difference on days 1 and 2.
- Tab 2: the fitted curve has a ≈ 0.09 %, b ≈ 0.32 %, τ ≈ 24 days (the values used to make the data);
  the control group has no excess, the flown groups have a clear excess that grows by day 2.
- Tab 3: three flights from 150, 200 and 250 m; phases within 0.2 s of the true times; the impact Δv
  from acceleration within 1 % of the descent speed from pressure. F03 shows a rebound warning: counting
  the rebounds would give about 5.7 m/s instead of 4.5 m/s.
- Tab 2 (link): one point per flight; with 3 flights ρ = 1 but p = 0.33, so no claim can be made yet.
- Tab 4: calibrating from F02 gives back its descent speed (5.2 m/s), impact (87 g) and opening peak.
- Tab 5: with the example weather, the gusts are above the limit in the late morning (NO-GO) and the
  next GO hour is shown.

Analysed flights are kept in `uploads/flights.json`, so Tab 2 and Tab 4 can use them.

---

## 8. Project structure

```
drone-blood-delivery-analyzer/
├── app.py                      # Flask routes only: reads forms/uploads, calls logic, renders templates
├── logic/
│   ├── __init__.py
│   ├── constants.py            # g, R, unit conversions, default settings, regulatory limits
│   ├── hemolysis.py            # Tab 1: existing day06 logic (column detection, ANOVA, exclusions)
│   ├── storage.py              # Tab 2: literature curve, expected and excess hemolysis
│   ├── flight.py               # Tab 3: reading sensor files, altitude, phases, events, integration
│   ├── drop_model.py           # Tab 4: equation of motion, impact model, sweeps, calibration
│   ├── route.py                # Tab 5: distance, bearing, wind components, drift, cooling
│   ├── weather.py              # Tab 5: Open-Meteo download, weather log, go/no-go rules
│   ├── export.py               # result tables for the "Download CSV" buttons
│   └── plots.py                # builds the Plotly figure data (JSON) for all tabs
├── templates/
│   ├── base.html               # page frame and tab navigation
│   ├── hemolysis.html  storage.html  flight.html  drop.html  weather.html
│   └── _*.html                 # reusable parts (tables, summary cards, notes)
├── static/
│   ├── css/style.css           # all styling, theme variables, dark mode, chart colours
│   └── js/                     # one file per tab for chart interaction
├── data/
│   └── literature_storage_curve.csv
├── example_data/               # generated example files (made-up data), incl. an example weather log
├── weather_log/                # saved weather downloads (in .gitignore)
│   ├── weather_log.csv
│   └── raw/
├── make_example_data.py
├── tests/
│   ├── test_storage.py  test_flight.py  test_drop_model.py
│   ├── test_route.py    test_weather.py  test_app.py
│   └── fixtures/               # saved weather JSON, small generated files
├── requirements.txt
└── README.md
```

---

## 9. Implementation rules (for building the code)

These are the rules from the earlier course assignments, plus a few learned from the mockup
(13, 14, 17). They apply to every part of the project.

### Structure
1. **Logic is separate from the interface.** All calculations live in `logic/`. The modules there do
   not import Flask, do not read forms and do not print or ask for input. Functions take arguments and
   return results (numbers, tables, dictionaries).
2. **`app.py` only connects things:** it receives uploads and form values, calls the logic functions,
   and passes the results to templates. No calculations in `app.py`.
3. **Design is separate from code.** All HTML is in `templates/`, all styling in one CSS file
   (`static/css/style.css`) with theme variables at the top and automatic dark mode. No inline styles
   in Python or HTML. Charts take their colours from the CSS.
4. **Browser interaction is in `static/js/`**, one file per tab, not inside the templates.
5. **One module per part** (storage, flight, drop model, route, weather), so each can be tested and
   changed on its own.
6. **Internet access only in `weather.py`.** Everything else works offline. (The map background is
   loaded by the browser and is the only other thing that needs internet.)

### Data
7. **Automatic, flexible column detection**, as in day06: different names, upper/lower case, Hebrew
   names, files with or without a header row.
8. **SI units inside the code.** Convert at input (g → m/s²) and at display only.
9. **Clear error messages** for a missing file, a wrong file type, missing columns, empty data or
   values out of range. Never crash with a Python error page.
10. **Flag data problems; don't hide them.** Suspicious values (for example the two sensors disagreeing
    by more than 30 %) are shown with a warning, and the user decides.
11. **Manual corrections are kept with a note**, as in day06: excluded measurements and moved phase
    boundaries both store the reason, and results show the value before and after.
12. **No real research data in the repository.** Only generated example files. Uploaded files go to
    `uploads/`, which is in `.gitignore`.

### Results and plots
13. **Interactive Plotly charts** with hover details, zoom and clear axis labels with units.
    **Readable charts:** no text on top of the data. Reference lines (limits, measured values, chosen
    hour) are legend entries, not text labels inside the plot. Axis titles are never cut off
    (`automargin`), a second y axis gets its own room, legends sit outside the plot area, and log
    axes show only 1, 10, 100, 1,000.
14. **One source for every number.** Values in summary cards, tables and notes are calculated by the
    same function that makes the chart, never typed or calculated twice.
15. **Every model shows its assumptions and limits** next to the result, and marks results that are
    outside its valid range.
16. **Every setting has a default value** and can be changed in the form.
17. **Downloaded data is saved** (weather log), so a result can always be traced to the data it used.

### Tests and documentation
18. **Tests for each layer:** calculations in `tests/test_<module>.py`, web routes in `tests/test_app.py`.
19. **Golden values from an independent method** (hand calculation or formula), not from the function
    being tested.
20. **Tests use generated data and saved weather responses**, so they always give the same result and
    don't need internet.
21. **`requirements.txt`** lists all packages, including pytest.
22. **README** explains how to install, run and test, describes the example files, and what the user
    should expect to see.
23. **Small, clear commits** to a separate repository named for the project, with an issue on the
    course repository linking to it.

### Suggested build order
1. `constants.py`, `make_example_data.py` (the example files are needed by everything else)
2. `flight.py` + tests, then Tab 3
3. `drop_model.py` + tests, then Tab 4 (with calibration from Tab 3)
4. `storage.py` + tests, then Tab 2; move the day06 code into `hemolysis.py` for Tab 1
5. `route.py`, `weather.py` + tests, then Tab 5
6. Links between tabs, final styling, full README

---

## 10. Packages

Flask, pandas, numpy, scipy, certifi, pytest. Plotly.js is loaded by the browser (no Python package);
the weather download uses Python's built-in `urllib`, with `certifi`'s certificate list for HTTPS.

---
