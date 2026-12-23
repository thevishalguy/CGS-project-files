# Python Asphalt — 2.5D Arcade Racing Prototype

A lightweight, single-file arcade racing game inspired by *Asphalt 6: Adrenaline*, built entirely with **Python** and **Pygame**. It uses a classic pseudo-3D scanline projection engine and procedurally generated supercar graphics—no external image or audio assets required.

## Features

- **Straight, Dynamic N-Lane Track:** Choose 2 to 8 racers on the setup screen; the road automatically resizes so every car gets its own dedicated lane.
- **Hard Lane Boundaries:** Cars are strictly clamped inside the outermost asphalt lanes so they never slide off into the grass.
- **~60-Second Laps:** Each lap spans 3,600 road segments (`720,000` world units), paced for roughly 59 seconds at base top speed with rolling hills, nitro canisters, boost pads, jump ramps, and obstacles distributed throughout.
- **Five Red Light Race Start:** An F1-style overhead starting gantry illuminates 5 red LEDs sequentially before switching to **LIGHTS OUT! GO!**.
- **Arcade Driving, Drift & Nitro/Adrenaline:**
  - Hold **Drift** while steering to slide, charge the 3-segment Nitro bar, and kick up tire sparks.
  - Activate **Nitro** for a speed boost (`1.32x`) and takedown ability on contact.
  - Fire **Adrenaline Mode** at 100% Nitro for `1.50x` max speed, dynamic FOV zoom, speed lines, obstacle smashing, and automatic rival takedowns.
- **Configurable AI Aggressiveness (`LOW`, `MEDIUM`, `HIGH`):** Controls rival pace, rubber-banding, nitro usage, bump penalty, and lane-crowding behavior.
- **Live Leaderboard, Interval Gaps & Race Progress:**
  - Left-side leaderboard shows live rank, car color swatch, name, **estimated time interval (`+X.Xs`) to the car immediately ahead** (`LEAD` for 1st), and points.
  - Top HUD includes position, lap counter, lap timer, takedown count, **race completion percentage (`XX.X%`)**, and a slim progress bar.
- **Detailed Procedural Supercar Graphics:** High-resolution (`220×140`) rear-3/4 supercar sprites with layered shadows, shaded fenders, slick tires, carbon-fiber GT wings, rear diffusers, twin exhaust tips, tinted glass canopies, and glowing LED taillight bars.
- **30-Second Podium Celebration:** Finishing the race launches a stadium-lit 3-step podium featuring the top 3 finishers, sweeping spotlights, falling confetti, and firework bursts (skippable with `Enter` or `Space`).

## Installation

### 1. Install Python (3.8 or newer)

Check if Python is already installed:

```bash
python --version
# or on macOS / Linux:
python3 --version
```

If it is not installed (or older than 3.8):
- **Windows:** Download Python from [python.org/downloads](https://www.google.com/search?q=https%3A%2F%2Fwww.python.org%2Fdownloads%2F). Check **"Add Python to PATH"** during installation.
- **macOS:** Download from [python.org/downloads](https://www.google.com/search?q=https%3A%2F%2Fwww.python.org%2Fdownloads%2F) or run `brew install python`.
- **Linux (Ubuntu / Debian):**
  ```bash
  sudo apt update && sudo apt install -y python3 python3-pip python3-venv
  ```

### 2. Set Up the Project Folder

Place `asphalt_mini.py` in a dedicated folder and open a terminal inside it:

```bash
mkdir python-asphalt
cd python-asphalt
# (Save asphalt_mini.py inside this folder)
```

### 3. Create and Activate a Virtual Environment (Recommended)

- **Windows (PowerShell / CMD):**
  ```bash
  python -m venv venv
  venv\Scripts\activate
  ```
- **macOS / Linux:**
  ```bash
  python3 -m venv venv
  source venv/bin/activate
  ```

### 4. Upgrade `pip` and Install `pygame`

```bash
python -m pip install --upgrade pip
pip install pygame
```

> **Linux note:** If `pip install pygame` attempts to build from source or fails on missing SDL libraries, install the system packages first:
> ```bash
> sudo apt install -y libsdl2-dev libsdl2-image-dev libsdl2-mixer-dev libsdl2-ttf-dev
> pip install pygame
> ```

### 5. Verify the Installation

```bash
python -c "import pygame; print(pygame.__version__)"
```

You should see a version number printed (e.g., `2.6.1`). All other imports belong to the Python standard library and require no installation.

### 6. Run the Game

```bash
python asphalt_mini.py
```

*(On macOS/Linux without an active virtual environment, use `python3 asphalt_mini.py`.)*

### Troubleshooting

- **`'python' is not recognized` (Windows):** Re-run the Python installer and enable **"Add Python to PATH"**, or try `py asphalt_mini.py`.
- **`No module named 'pygame'`:** Make sure your virtual environment is activated and `pip` belongs to the same Python interpreter (`python -m pip install pygame`).
- **Missing system font:** The game requests `consolas`, and Pygame automatically falls back to the default monospace font if `consolas` is unavailable.

## Requirements & Modules Used

- **Python 3.8+**
- **Third-Party Library:**
  - `pygame` — Window creation, event/keyboard input, fixed-timestep clock, 2D polygon/primitive rendering, alpha surfaces, sprite scaling/rotation, and font rendering.
- **Python Standard Library Modules (built into Python):**
  - `dataclasses` (`dataclass`, `field`) — Lightweight data containers for `TrackProp` and `Segment`.
  - `enum` (`Enum`, `auto`) — Type-safe state machines (`BoostState` and `GameState`).
  - `math` — Trigonometry for horizon hills, spotlight sweeps, speed lines, firework bursts, and countdown rounding.
  - `random` — Deterministic procedural track prop placement (`random.Random(42)`), confetti, fireworks, drift sparks, and screen shake.
  - `sys` — Clean application exit (`sys.exit()`).
  - `typing` (`List`, `Tuple`) — Type hints for segment lists, lane geometry, and racer collections.

## Project & Code Structure

```text
python-asphalt/
├── asphalt_mini.py   # Complete single-file game (physics, track, AI, renderer, HUD)
└── README.md         # Documentation
```

Inside `asphalt_mini.py`, the code is organized into seven logical sections:

1. **Configuration Constants**
   - Display/camera settings (`WIDTH`, `HEIGHT`, `FPS`, `DRAW_DISTANCE`, `CAMERA_HEIGHT`, `CAMERA_DEPTH`).
   - Track/lap tuning (`LANE_WORLD_WIDTH`, `SEGMENT_LENGTH`, `TARGET_LAP_SEGMENTS`, `PODIUM_DURATION`).
   - `AGGRO_PROFILES` (`LOW`, `MEDIUM`, `HIGH`), `RIVAL_ROSTER`, and color palette constants.
2. **Helper Functions**
   - `clamp()`, `tint()`, `format_time()`, `draw_poly()`, and `project_point()` (3D-to-2D perspective projection).
3. **Track & Props**
   - `TrackProp` — Collectibles (`nitro_small`, `nitro_large`), `boost_pad`, `ramp`, and `obstacle`.
   - `Segment` — Single road slice storing elevation, alternating color flag, finish marker, and attached props.
   - `Track` — Builds the straight dynamic N-lane circuit (`~60s` lap), computes lane centers/dividers and road bounds, and resets pickups each lap.
4. **Car, Drift, Nitro/Adrenaline & Scoring**
   - `BoostState` — `NONE`, `NITRO`, `ADRENALINE`.
   - `Car` — Arcade acceleration/braking, drift slip angle & nitro charging, jump gravity, hard lane-edge clamping, prop collision handling, lap tracking, and score updates.
5. **AI & Takedown Logic**
   - `compute_ai_controls()` — Lane following, obstacle avoidance, rubber-banding, nitro usage, and aggressiveness-driven crowding.
   - `resolve_car_collisions()` — Road-space bounding-box overlap checks, bump separation, and Nitro/Adrenaline takedowns.
6. **Procedural Graphics & Podium Particles**
   - `build_car_sprite()` — Generates the shaded `220×140` rear-3/4 supercar surface procedurally.
   - `draw_prop_sprite()` — Scales and draws pickups, boost pads, ramps, and obstacles on track segments.
   - `ConfettiParticle` & `FireworkSpark` — Particle systems for the 30-second podium celebration.
7. **Game State Machine, Renderer & HUD (`GameManager`)**
   - `GameState` — Drives the flow: `MENU` → `COUNTDOWN` → `RACING` → `PODIUM` → `RESULTS`.
   - `render_world()` — Front-to-back road projection with horizon clipping, followed by back-to-front painter's-algorithm rendering of props and cars.
   - `render_start_gantry()` — Overhead 5-red-light F1 starting gantry.
   - `render_leaderboard()` — Left-side live standings with interval time gaps and scores.
   - `render_hud()` — Top race stats, race completion percentage bar, speedometer, and 3-segment Nitro/Adrenaline bar.
   - `render_podium()`, `render_menu()`, `render_results()`, and main `run()` loop.

## Controls

### Setup Menu (`MENU`)
| Key | Action |
| :--- | :--- |
| `↑` / `↓` (or `W` / `S`) | Select option (`Cars`, `Laps`, `AI Aggressiveness`) |
| `←` / `→` (or `A` / `D`) | Adjust value |
| `Enter` | Start race (triggers 5-red-light countdown) |
| `Esc` | Quit |

### In-Race (`RACING`)
| Key | Action |
| :--- | :--- |
| `W` / `↑` | Accelerate |
| `S` / `↓` | Brake |
| `A` / `D` or `←` / `→` | Steer (clamped inside outermost lanes) |
| `Shift` / `Space` | Drift (hold while turning to slide & charge Nitro) |
| `E` / `N` / `Z` | Activate Nitro (or Adrenaline Mode when bar is 100% full) |
| `Esc` | Quit |

### Podium & Results
| Key | Action |
| :--- | :--- |
| `Enter` / `Space` | Skip remaining 30s podium celebration |
| `R` | Return to Race Setup Menu (from Results screen) |
| `Esc` | Quit |

## Scoring System

| Event | Points |
| :--- | :--- |
| Leading / Podium pace (`1st` / `2nd` / `3rd`) | `+10` / `+6` / `+3` pts/sec |
| Drifting | `+18` pts/sec (scaled by speed) |
| Small Nitro pickup | `+50` pts |
| Jump Ramp / Airtime | `+100` pts |
| Large Nitro pickup | `+120` pts |
| Lap completed | `+150` pts |
| Obstacle smash (Adrenaline Mode) | `+200` pts |
| Rival Takedown (Nitro / Adrenaline) | `+250` pts |
| Activating Adrenaline Mode | `+300` pts |

## Customization Tips

You can tweak gameplay feel directly via the constants at the top of `asphalt_mini.py`:
- **Lap length:** Adjust `TARGET_LAP_SEGMENTS` (default `3600` for ~59s per lap at base speed).
- **Lane width:** Adjust `LANE_WORLD_WIDTH` (default `550` units per lane).
- **Podium duration:** Adjust `PODIUM_DURATION` (default `30.0` seconds).
- **AI difficulty:** Edit `AGGRO_PROFILES` (`speed_mult`, `rubber_band_cap`, `boost_threshold`, `chase_player`, `bump_penalty`).
- **Base car speed:** Change `base_max_speed` in `Car.__init__()` (default `12200.0`).
