"""
asphalt_mini.py — Straight N-lane 2.5D arcade racer with 5-light start,
~60s laps, race setup menu, switchable camera views, live left-side
leaderboard with interval gaps & scoring, race completion %, detailed
supercar sprites & 30s podium celebration.

Menu Controls:
  Up / Down    : Select option (Cars / Laps / Aggressiveness / Camera)
  Left / Right : Adjust value
  Enter        : Start Race (begins 5-red-light countdown)

In-Race Controls:
  W / Up              : Accelerate
  S / Down            : Brake
  A / D or Left/Right : Steer (hard-clamped inside outermost lanes)
  Shift / Space       : Drift (hold while turning to slide & charge Nitro)
  E / N / Z           : Nitro Boost (or Adrenaline Mode when bar is 100% full)
  C / V               : Cycle Camera View (Chase / High Chase / Bumper / Far Chase)

Podium / Results:
  Enter / Space       : Skip remaining podium celebration
  R                   : Return to Setup Menu (from Results)
  Esc                 : Quit
"""

from dataclasses import dataclass, field
from enum import Enum, auto
import math
import random
import sys
from typing import List, Tuple
import pygame

# ---------------------------------------------------------------------------
# Configuration Constants
# ---------------------------------------------------------------------------
WIDTH, HEIGHT = 960, 540
FPS = 60

LANE_WORLD_WIDTH = 550
SEGMENT_LENGTH = 200
DRAW_DISTANCE = 180
CAMERA_HEIGHT = 1000
CAMERA_DEPTH = 0.84
CAMERA_Z_OFFSET = 550

# Switchable Camera Presets
CAMERA_VIEWS = {
    "CHASE":      {"height": 1000, "z_offset": 550,  "depth": 0.84, "fov_mult": 1.00, "show_player": True},
    "HIGH CHASE": {"height": 1750, "z_offset": 900,  "depth": 0.80, "fov_mult": 0.96, "show_player": True},
    "BUMPER":     {"height": 460,  "z_offset": 80,   "depth": 1.05, "fov_mult": 1.10, "show_player": False},
    "FAR CHASE":  {"height": 1250, "z_offset": 1100, "depth": 0.72, "fov_mult": 0.92, "show_player": True},
}
CAMERA_ORDER = ("CHASE", "HIGH CHASE", "BUMPER", "FAR CHASE")

# 3,600 segments * 200 = 720,000 units -> ~59s per lap at base speed (12,200 u/s)
TARGET_LAP_SEGMENTS = 3600
PODIUM_DURATION = 30.0

AGGRO_PROFILES = {
    "LOW": {
        "speed_mult": 0.90,
        "rubber_band_up": 55.0,
        "rubber_band_cap": 0.94,
        "boost_threshold": 101.0,
        "chase_player": False,
        "bump_penalty": 0.96,
    },
    "MEDIUM": {
        "speed_mult": 0.98,
        "rubber_band_up": 95.0,
        "rubber_band_cap": 1.08,
        "boost_threshold": 90.0,
        "chase_player": False,
        "bump_penalty": 0.93,
    },
    "HIGH": {
        "speed_mult": 1.04,
        "rubber_band_up": 150.0,
        "rubber_band_cap": 1.18,
        "boost_threshold": 55.0,
        "chase_player": True,
        "bump_penalty": 0.86,
    },
}
AGGRO_LEVELS = ("LOW", "MEDIUM", "HIGH")

RIVAL_ROSTER = (
    ("VIPER", (35, 195, 100)),
    ("PHANTOM", (48, 118, 240)),
    ("COBALT", (240, 168, 28)),
    ("SPECTRE", (175, 65, 235)),
    ("ONYX", (38, 200, 205)),
    ("BLAZE", (245, 98, 38)),
    ("TITAN", (205, 210, 222)),
)

# Colors
SKY_TOP = (18, 48, 110)
SKY_BOTTOM = (70, 145, 220)
GRASS_LIGHT = (40, 130, 55)
GRASS_DARK = (30, 108, 44)
RUMBLE_LIGHT = (230, 55, 55)
RUMBLE_DARK = (240, 240, 240)
ROAD_LIGHT = (66, 68, 76)
ROAD_DARK = (54, 56, 64)
LANE_COLOR = (235, 235, 210)


# ---------------------------------------------------------------------------
# Helper Functions
# ---------------------------------------------------------------------------
def clamp(val: float, low: float, high: float) -> float:
    return max(low, min(high, val))


def tint(color, delta: int):
    return tuple(int(clamp(c + delta, 0, 255)) for c in color)


def format_time(seconds: float) -> str:
    mins = int(seconds // 60)
    secs = seconds % 60.0
    return f"{mins:02d}:{secs:04.1f}"


def draw_poly(surface, color, x1, y1, w1, x2, y2, w2):
    pygame.draw.polygon(
        surface,
        color,
        [(x1 - w1, y1), (x1 + w1, y1), (x2 + w2, y2), (x2 - w2, y2)],
    )


def project_point(rel_x, rel_y, rel_z, road_width, fov_scale=1.0, cam_depth=CAMERA_DEPTH):
    if rel_z <= 1.0:
        return None
    scale = (cam_depth * fov_scale) / rel_z
    sx = (WIDTH / 2) + (scale * rel_x * WIDTH / 2)
    sy = (HEIGHT / 2) - (scale * rel_y * HEIGHT / 2)
    sw = scale * road_width * WIDTH / 2
    return sx, sy, sw, scale


# ---------------------------------------------------------------------------
# Track & Props (Straight, Dynamic N-Lane, ~60s Lap)
# ---------------------------------------------------------------------------
@dataclass
class TrackProp:
    kind: str
    x: float
    value: float = 0.0
    collected: bool = False


@dataclass
class Segment:
    index: int
    y_start: float = 0.0
    y_end: float = 0.0
    curve: float = 0.0
    is_alt: bool = False
    is_finish: bool = False
    props: List[TrackProp] = field(default_factory=list)


class Track:
    def __init__(self, num_lanes: int = 4, total_laps: int = 3):
        self.num_lanes = max(2, num_lanes)
        self.total_laps = total_laps
        self.segments: List[Segment] = []
        self.lane_centers: Tuple[float, ...] = ()
        self.lane_dividers: Tuple[float, ...] = ()
        self.min_road_x = -0.75
        self.max_road_x = 0.75
        self.road_width = LANE_WORLD_WIDTH * self.num_lanes
        self.configure(num_lanes, total_laps)

    def configure(self, num_lanes: int, total_laps: int):
        self.num_lanes = max(2, num_lanes)
        self.total_laps = max(1, total_laps)
        self.road_width = LANE_WORLD_WIDTH * self.num_lanes
        self.lane_centers = tuple(-1.0 + (i + 0.5) * (2.0 / self.num_lanes) for i in range(self.num_lanes))
        self.lane_dividers = tuple(-1.0 + i * (2.0 / self.num_lanes) for i in range(1, self.num_lanes))
        self.min_road_x = self.lane_centers[0]
        self.max_road_x = self.lane_centers[-1]
        self.build_straight_circuit()

    @property
    def num_segments(self) -> int:
        return len(self.segments)

    @property
    def total_length(self) -> float:
        return self.num_segments * SEGMENT_LENGTH

    @property
    def total_race_distance(self) -> float:
        return self.total_length * self.total_laps

    def add_section(self, count: int, hill_delta: float = 0.0):
        start_y = self.segments[-1].y_end if self.segments else 0.0
        for i in range(count):
            idx = len(self.segments)
            y0 = start_y + (hill_delta * i / count)
            y1 = start_y + (hill_delta * (i + 1) / count)
            self.segments.append(
                Segment(index=idx, y_start=y0, y_end=y1, curve=0.0, is_alt=(idx // 3) % 2 == 0)
            )

    def spawn_prop(self, seg_index: int, kind: str, lane_index: int, value: float = 0.0):
        idx = seg_index % self.num_segments
        lane_x = self.lane_centers[lane_index % self.num_lanes]
        self.segments[idx].props.append(TrackProp(kind=kind, x=lane_x, value=value))

    def build_straight_circuit(self):
        self.segments.clear()
        hills = (
            0.0, 650.0, -650.0, 0.0, 500.0, -500.0,
            0.0, 750.0, -750.0, 0.0, 400.0, -400.0,
            0.0, 600.0, -600.0, 450.0, -450.0, 0.0,
        )
        per_section = TARGET_LAP_SEGMENTS // len(hills)
        for delta in hills:
            self.add_section(per_section, hill_delta=delta)

        for i in range(6):
            self.segments[i].is_finish = True

        rng = random.Random(42)
        for i in range(40, self.num_segments - 30, 38):
            lane = rng.randrange(self.num_lanes)
            self.spawn_prop(i, "nitro_small", lane, value=24.0)
            self.spawn_prop(i + 14, "boost_pad", (lane + 1) % self.num_lanes, value=1.0)
            if i % 152 == 40:
                self.spawn_prop(i + 22, "obstacle", (lane + 2) % self.num_lanes)
            if i % 380 == 40:
                self.spawn_prop(i + 28, "nitro_large", rng.randrange(self.num_lanes), value=55.0)
            if i % 570 == 40:
                self.spawn_prop(i + 30, "ramp", rng.randrange(self.num_lanes), value=1750.0)

    def get_segment(self, z: float) -> Segment:
        idx = int((z % self.total_length) // SEGMENT_LENGTH)
        return self.segments[idx]

    def reset_pickups(self):
        for seg in self.segments:
            for prop in seg.props:
                prop.collected = False


# ---------------------------------------------------------------------------
# Car, Drift, Nitro/Adrenaline & Scoring
# ---------------------------------------------------------------------------
class BoostState(Enum):
    NONE = auto()
    NITRO = auto()
    ADRENALINE = auto()


class Car:
    def __init__(
        self,
        name: str,
        color,
        lane_index: int,
        track: Track,
        is_player: bool = True,
        z: float = 0.0,
        base_max_speed: float = 12200.0,
    ):
        self.name = name
        self.color = color
        self.lane_index = lane_index
        self.base_lane = track.lane_centers[lane_index]
        self.is_player = is_player

        self.x = self.base_lane
        self.y = 0.0
        self.z = z
        self.vy = 0.0
        self.speed = 0.0

        self.base_max_speed = base_max_speed
        self.accel = 6800.0
        self.brake_decel = 10500.0
        self.coast_decel = 3000.0

        self.is_drifting = False
        self.drift_dir = 0
        self.slip_angle = 0.0

        self.nitro = 34.0 if is_player else 0.0
        self.max_nitro = 100.0
        self.boost_state = BoostState.NONE
        self.adrenaline_timer = 0.0
        self.fov_scale = 1.0

        self.radius = 0.68 / track.num_lanes
        self.length = 260.0
        self.wrecked_timer = 0.0
        self.lap = 1
        self.takedowns = 0
        self.score = 0.0
        self.finished = False

    @property
    def active_max_speed(self) -> float:
        if self.boost_state == BoostState.ADRENALINE:
            return self.base_max_speed * 1.50
        if self.boost_state == BoostState.NITRO:
            return self.base_max_speed * 1.32
        return self.base_max_speed

    def update(self, dt: float, controls: dict, track: Track):
        banner = None
        prev_z_mod = self.z % track.total_length
        segment = track.get_segment(self.z)

        if self.wrecked_timer > 0.0:
            self.wrecked_timer -= dt
            self.speed = max(0.0, self.speed - self.brake_decel * dt)
            self.z += self.speed * dt
            self.slip_angle += 720.0 * dt
            return banner

        throttle = controls["throttle"]
        brake = controls["brake"]
        steer = controls["steer"]
        drift_btn = controls["drift"]
        boost_btn = controls["boost"]
        speed_ratio = self.speed / max(1.0, self.base_max_speed)

        if self.boost_state == BoostState.ADRENALINE:
            self.adrenaline_timer -= dt
            self.nitro = max(0.0, (self.adrenaline_timer / 4.5) * self.max_nitro)
            if self.adrenaline_timer <= 0.0:
                self.boost_state = BoostState.NONE
        elif boost_btn and self.nitro >= 100.0:
            self.boost_state = BoostState.ADRENALINE
            self.adrenaline_timer = 4.5
            self.score += 300
            if self.is_player:
                banner = "ADRENALINE MODE!"
        elif boost_btn and self.nitro > 1.0:
            self.boost_state = BoostState.NITRO
            self.nitro = max(0.0, self.nitro - 27.0 * dt)
        else:
            self.boost_state = BoostState.NONE

        target_fov = 1.0
        if self.boost_state == BoostState.NITRO:
            target_fov = 1.12
        elif self.boost_state == BoostState.ADRENALINE:
            target_fov = 1.24
        self.fov_scale += (target_fov - self.fov_scale) * min(1.0, 6.0 * dt)

        if drift_btn and abs(steer) > 0.1 and self.speed > self.base_max_speed * 0.38 and self.y <= 1.0:
            if not self.is_drifting:
                self.is_drifting = True
                self.drift_dir = -1 if steer < 0 else 1
            if self.boost_state == BoostState.NONE:
                self.nitro = min(self.max_nitro, self.nitro + 25.0 * speed_ratio * dt)
            self.score += 18.0 * speed_ratio * dt
        else:
            self.is_drifting = False
            self.drift_dir = 0

        target_slip = (self.drift_dir * 20.0) if self.is_drifting else (steer * 7.0)
        self.slip_angle += (target_slip - self.slip_angle) * min(1.0, 9.0 * dt)

        accel_mult = 1.85 if self.boost_state != BoostState.NONE else 1.0
        if throttle or self.boost_state != BoostState.NONE:
            self.speed += self.accel * accel_mult * dt
        elif brake and not self.is_drifting:
            self.speed -= self.brake_decel * dt
        else:
            decel = self.coast_decel * (0.35 if self.is_drifting else 1.0)
            self.speed -= decel * dt

        self.speed = clamp(self.speed, 0.0, self.active_max_speed)

        # Hard-clamped inside outermost lanes (never enters grass)
        lane_scale = 4.0 / track.num_lanes
        steer_strength = (2.45 if self.is_drifting else 1.75) * lane_scale
        self.x += steer * steer_strength * min(1.2, max(0.25, speed_ratio)) * dt
        if self.x <= track.min_road_x:
            self.x = track.min_road_x
            if steer < 0:
                self.slip_angle *= 0.7
        elif self.x >= track.max_road_x:
            self.x = track.max_road_x
            if steer > 0:
                self.slip_angle *= 0.7

        if self.y > 0.0 or self.vy > 0.0:
            self.y += self.vy * dt
            self.vy -= 4200.0 * dt
            if self.y <= 0.0:
                self.y = 0.0
                self.vy = 0.0

        hit_dx = 0.92 / track.num_lanes
        for prop in segment.props:
            dx = abs(self.x - prop.x)
            if prop.kind in ("nitro_small", "nitro_large") and not prop.collected and dx < hit_dx and self.y < 140.0:
                prop.collected = True
                self.nitro = min(self.max_nitro, self.nitro + prop.value)
                self.score += 50 if prop.kind == "nitro_small" else 120
                if self.is_player:
                    banner = f"+{int(prop.value)} NITRO"
            elif prop.kind == "boost_pad" and dx < hit_dx and self.y <= 15.0:
                self.speed = min(self.base_max_speed * 1.45, self.speed + 5500.0 * dt)
                self.nitro = min(self.max_nitro, self.nitro + 16.0 * dt)
            elif prop.kind == "ramp" and dx < hit_dx and self.y <= 10.0 and self.vy <= 0.0:
                self.vy = prop.value
                self.nitro = min(self.max_nitro, self.nitro + 20.0)
                self.score += 100
                if self.is_player:
                    banner = "AIRTIME BOOST!"
            elif prop.kind == "obstacle" and not prop.collected and dx < hit_dx and self.y < 120.0:
                if self.boost_state == BoostState.ADRENALINE:
                    prop.collected = True
                    self.score += 200
                    if self.is_player:
                        banner = "SMASH!"
                else:
                    self.speed *= 0.45
                    step = 2.0 / track.num_lanes
                    push = step if self.x <= 0.0 else -step
                    self.x = clamp(self.x + push, track.min_road_x, track.max_road_x)
                    if self.is_player:
                        banner = "IMPACT!"

        self.z += self.speed * dt
        new_z_mod = self.z % track.total_length
        if self.z > SEGMENT_LENGTH * 20 and new_z_mod < prev_z_mod:
            self.lap += 1
            self.score += 150
            if self.is_player:
                track.reset_pickups()
                if self.lap <= track.total_laps:
                    banner = f"LAP {self.lap}/{track.total_laps}"
            if self.lap > track.total_laps:
                self.finished = True

        return banner


# ---------------------------------------------------------------------------
# AI & Takedown Logic
# ---------------------------------------------------------------------------
def compute_ai_controls(ai_car: Car, player_car: Car, track: Track, aggro_key: str) -> dict:
    profile = AGGRO_PROFILES[aggro_key]
    lookahead_seg = track.get_segment(ai_car.z + 900)
    target_x = ai_car.base_lane

    avoid_dx = 0.95 / track.num_lanes
    for prop in lookahead_seg.props:
        if prop.kind == "obstacle" and not prop.collected and abs(prop.x - target_x) < avoid_dx:
            if ai_car.lane_index == 0:
                target_x = track.lane_centers[1]
            elif ai_car.lane_index == track.num_lanes - 1:
                target_x = track.lane_centers[track.num_lanes - 2]
            else:
                target_x = track.lane_centers[ai_car.lane_index - 1]

    gap = player_car.z - ai_car.z
    if profile["chase_player"] and abs(gap) < 900:
        target_x = clamp(player_car.x, track.min_road_x, track.max_road_x)

    throttle = True
    if gap < -4500:
        throttle = ai_car.speed < ai_car.base_max_speed * profile["rubber_band_cap"]
    elif gap > 4000:
        ai_car.speed = min(ai_car.speed + profile["rubber_band_up"], ai_car.base_max_speed * profile["rubber_band_cap"])

    steer = clamp((target_x - ai_car.x) * 3.0, -1.0, 1.0)
    return {
        "throttle": throttle,
        "brake": False,
        "steer": steer,
        "drift": False,
        "boost": ai_car.nitro >= profile["boost_threshold"] and gap > 1800,
    }


def resolve_car_collisions(player: Car, rivals: List[Car], track: Track, aggro_key: str):
    profile = AGGRO_PROFILES[aggro_key]
    track_len = track.total_length
    for rival in rivals:
        if rival.wrecked_timer > 0.0 or abs(player.y - rival.y) > 160.0:
            continue
        dz = abs((player.z % track_len) - (rival.z % track_len))
        dz = min(dz, track_len - dz)
        dx = abs(player.x - rival.x)
        if dx < (player.radius + rival.radius) and dz < player.length:
            if player.boost_state in (BoostState.NITRO, BoostState.ADRENALINE):
                rival.wrecked_timer = 1.9
                rival.speed *= 0.25
                player.takedowns += 1
                player.score += 250
                player.nitro = min(player.max_nitro, player.nitro + 35.0)
                return f"TAKEDOWN: {rival.name}!"
            push = 0.28 / track.num_lanes
            if player.x < rival.x:
                player.x = clamp(player.x - push, track.min_road_x, track.max_road_x)
                rival.x = clamp(rival.x + push, track.min_road_x, track.max_road_x)
            else:
                player.x = clamp(player.x + push, track.min_road_x, track.max_road_x)
                rival.x = clamp(rival.x - push, track.min_road_x, track.max_road_x)
            player.speed *= profile["bump_penalty"]
    return None


# ---------------------------------------------------------------------------
# Realistic High-Resolution Procedural Supercar Sprite (220x140)
# ---------------------------------------------------------------------------
def build_car_sprite(color) -> pygame.Surface:
    w, h = 220, 140
    surf = pygame.Surface((w, h), pygame.SRCALPHA)

    dark = tint(color, -72)
    mid = color
    bright = tint(color, 55)
    spec = tint(color, 110)

    pygame.draw.ellipse(surf, (0, 0, 0, 75), (8, 98, 204, 34))
    pygame.draw.ellipse(surf, (0, 0, 0, 145), (20, 102, 180, 24))

    for tx in (20, 160):
        pygame.draw.rect(surf, (18, 19, 22), (tx, 72, 40, 46), border_radius=8)
        pygame.draw.rect(surf, (38, 40, 46), (tx + 5, 76, 30, 38), border_radius=6)
        pygame.draw.rect(surf, (12, 13, 16), (tx + 12, 82, 16, 26), border_radius=4)
        pygame.draw.line(surf, (68, 72, 82), (tx + 6, 78), (tx + 34, 78), 2)

    pygame.draw.polygon(surf, dark, [(26, 108), (194, 108), (198, 74), (186, 56), (34, 56), (22, 74)])
    pygame.draw.polygon(surf, mid, [(30, 96), (190, 96), (194, 72), (182, 54), (38, 54), (26, 72)])
    pygame.draw.polygon(surf, bright, [(38, 66), (182, 66), (174, 52), (46, 52)])
    pygame.draw.line(surf, spec, (48, 54), (172, 54), 3)

    pygame.draw.arc(surf, bright, (18, 56, 46, 42), 0.3, 2.5, 3)
    pygame.draw.arc(surf, bright, (156, 56, 46, 42), 0.6, 2.8, 3)

    pygame.draw.polygon(surf, (22, 30, 44), [(54, 54), (166, 54), (146, 20), (74, 20)])
    pygame.draw.polygon(surf, (95, 130, 175, 120), [(74, 24), (104, 24), (86, 50), (62, 50)])
    pygame.draw.line(surf, (175, 205, 240, 160), (76, 22), (144, 22), 2)
    pygame.draw.line(surf, mid, (54, 54), (74, 20), 6)
    pygame.draw.line(surf, mid, (166, 54), (146, 20), 6)

    for ly in (30, 38, 46):
        pygame.draw.line(surf, (12, 16, 24), (86, ly), (134, ly), 2)

    pygame.draw.polygon(surf, (18, 20, 26), [(44, 108), (176, 108), (168, 86), (52, 86)])
    for fx in (74, 96, 124, 146):
        pygame.draw.line(surf, (46, 50, 62), (fx, 88), (fx, 107), 3)

    for ex in (62, 158):
        pygame.draw.circle(surf, (130, 136, 148), (ex, 97), 9)
        pygame.draw.circle(surf, (14, 14, 18), (ex, 97), 6)
        pygame.draw.circle(surf, (220, 225, 235), (ex - 2, 95), 2)

    pygame.draw.rect(surf, (225, 230, 238), (94, 78, 32, 12), border_radius=2)
    pygame.draw.rect(surf, (30, 45, 95), (94, 78, 32, 4))

    glow_surf = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(glow_surf, (255, 30, 30, 95), (28, 63, 164, 16), border_radius=6)
    surf.blit(glow_surf, (0, 0))
    pygame.draw.rect(surf, (220, 20, 25), (34, 67, 152, 8), border_radius=4)
    pygame.draw.rect(surf, (255, 110, 90), (40, 69, 44, 4), border_radius=2)
    pygame.draw.rect(surf, (255, 110, 90), (136, 69, 44, 4), border_radius=2)
    pygame.draw.line(surf, (255, 195, 175), (86, 71), (134, 71), 2)

    pygame.draw.rect(surf, (26, 28, 34), (68, 42, 7, 16))
    pygame.draw.rect(surf, (26, 28, 34), (145, 42, 7, 16))
    pygame.draw.polygon(surf, (22, 24, 30), [(24, 40), (196, 40), (190, 31), (30, 31)])
    pygame.draw.line(surf, (105, 112, 128), (30, 32), (190, 32), 2)
    pygame.draw.rect(surf, mid, (20, 29, 7, 18), border_radius=2)
    pygame.draw.rect(surf, mid, (193, 29, 7, 18), border_radius=2)

    pygame.draw.ellipse(surf, mid, (42, 37, 14, 8))
    pygame.draw.ellipse(surf, mid, (164, 37, 14, 8))

    return surf


def draw_prop_sprite(screen, prop: TrackProp, sx: float, sy: float, scale: float):
    s = scale * 1350.0
    if s < 0.04:
        return
    if prop.kind == "nitro_small" and not prop.collected:
        w, h = int(38 * s), int(54 * s)
        rect = pygame.Rect(int(sx - w / 2), int(sy - h), w, h)
        pygame.draw.rect(screen, (35, 195, 255), rect, border_radius=max(2, int(6 * s)))
        pygame.draw.rect(screen, (220, 250, 255), rect, width=max(1, int(2 * s)), border_radius=max(2, int(6 * s)))
    elif prop.kind == "nitro_large" and not prop.collected:
        w, h = int(50 * s), int(70 * s)
        rect = pygame.Rect(int(sx - w / 2), int(sy - h), w, h)
        pygame.draw.rect(screen, (255, 200, 30), rect, border_radius=max(2, int(8 * s)))
        pygame.draw.rect(screen, (255, 250, 200), rect, width=max(1, int(3 * s)), border_radius=max(2, int(8 * s)))
    elif prop.kind == "boost_pad":
        w, h = int(105 * s), int(18 * s)
        pts = [(sx - w * 0.5, sy), (sx + w * 0.5, sy), (sx + w * 0.35, sy - h), (sx - w * 0.35, sy - h)]
        pygame.draw.polygon(screen, (0, 240, 255), pts)
    elif prop.kind == "ramp":
        w, h = int(125 * s), int(48 * s)
        pts = [(sx - w * 0.5, sy), (sx + w * 0.5, sy), (sx + w * 0.42, sy - h), (sx - w * 0.42, sy - h)]
        pygame.draw.polygon(screen, (255, 150, 25), pts)
        pygame.draw.polygon(screen, (255, 235, 120), pts, width=max(1, int(3 * s)))
    elif prop.kind == "obstacle" and not prop.collected:
        w, h = int(96 * s), int(64 * s)
        rect = pygame.Rect(int(sx - w / 2), int(sy - h), w, h)
        pygame.draw.rect(screen, (215, 50, 45), rect, border_radius=max(2, int(5 * s)))
        pygame.draw.rect(screen, (245, 245, 245), (rect.x, rect.y + int(h * 0.35), w, max(2, int(h * 0.25))))


# ---------------------------------------------------------------------------
# Podium Particle Effects (Confetti + Fireworks)
# ---------------------------------------------------------------------------
class ConfettiParticle:
    def __init__(self):
        self.reset(random_y=True)

    def reset(self, random_y=False):
        self.x = random.uniform(0, WIDTH)
        self.y = random.uniform(-HEIGHT * 0.3, HEIGHT) if random_y else random.uniform(-40, -10)
        self.vx = random.uniform(-35, 35)
        self.vy = random.uniform(70, 155)
        self.size = random.randint(4, 9)
        self.color = random.choice([
            (255, 215, 50), (255, 70, 80), (60, 215, 255),
            (110, 245, 120), (255, 140, 220), (255, 255, 255),
        ])

    def update(self, dt: float):
        self.x += (self.vx + math.sin(self.y * 0.04) * 28.0) * dt
        self.y += self.vy * dt
        if self.y > HEIGHT + 20:
            self.reset(random_y=False)


class FireworkSpark:
    def __init__(self, x, y, vx, vy, color, life):
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.color = color
        self.life = life
        self.max_life = life

    def update(self, dt: float):
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.vy += 120.0 * dt
        self.life -= dt


# ---------------------------------------------------------------------------
# Game State Machine, Setup Menu, 5-Light Start, Leaderboard, Podium & HUD
# ---------------------------------------------------------------------------
class GameState(Enum):
    MENU = auto()
    COUNTDOWN = auto()
    RACING = auto()
    PODIUM = auto()
    RESULTS = auto()


class GameManager:
    def __init__(self):
        pygame.init()
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        pygame.display.set_caption("Python Asphalt — Realistic Straight Racer")
        self.clock = pygame.time.Clock()
        self.font_xs = pygame.font.SysFont("consolas", 15, bold=True)
        self.font_sm = pygame.font.SysFont("consolas", 20, bold=True)
        self.font_md = pygame.font.SysFont("consolas", 28, bold=True)
        self.font_lg = pygame.font.SysFont("consolas", 48, bold=True)

        self.num_cars = 4
        self.num_laps = 3
        self.aggro_idx = 1  # MEDIUM
        self.cam_idx = 0    # CHASE
        self.menu_cursor = 0

        self.track = Track(num_lanes=self.num_cars, total_laps=self.num_laps)
        self.state = GameState.MENU
        self.sprites = {}
        self.banner_text = ""
        self.banner_timer = 0.0
        self.shake_timer = 0.0
        self.race_time = 0.0
        self.lap_start_time = 0.0
        self.last_lap_num = 1

        self.countdown_timer = 0.0
        self.lights_lit = 0
        self.lights_out_timer = 0.0

        self.podium_timer = 0.0
        self.podium_order: List[Car] = []
        self.confetti = [ConfettiParticle() for _ in range(110)]
        self.sparks: List[FireworkSpark] = []
        self.firework_cooldown = 0.0

        self.reset_race()

    @property
    def aggro_key(self) -> str:
        return AGGRO_LEVELS[self.aggro_idx]

    @property
    def cam_key(self) -> str:
        return CAMERA_ORDER[self.cam_idx]

    def cycle_camera(self):
        self.cam_idx = (self.cam_idx + 1) % len(CAMERA_ORDER)
        self.trigger_banner(f"CAM: {self.cam_key}", 1.1)

    def get_race_percent(self, car: Car) -> float:
        total_dist = max(1.0, self.track.total_race_distance)
        return clamp((car.z / total_dist) * 100.0, 0.0, 100.0)

    def reset_race(self):
        self.track.configure(num_lanes=self.num_cars, total_laps=self.num_laps)
        player_lane = self.num_cars // 2 - (1 if self.num_cars % 2 == 0 else 0)
        self.player = Car("PLAYER", (225, 38, 48), lane_index=player_lane, track=self.track, is_player=True, z=0.0)

        profile = AGGRO_PROFILES[self.aggro_key]
        self.rivals = []
        rival_lanes = [i for i in range(self.num_cars) if i != player_lane]
        for idx, lane_i in enumerate(rival_lanes):
            name, color = RIVAL_ROSTER[idx % len(RIVAL_ROSTER)]
            base_spd = 12200.0 * profile["speed_mult"] + random.uniform(-220.0, 220.0)
            self.rivals.append(
                Car(
                    name=name,
                    color=color,
                    lane_index=lane_i,
                    track=self.track,
                    is_player=False,
                    z=750.0 + idx * 650.0,
                    base_max_speed=base_spd,
                )
            )

        self.sprites = {c.name: build_car_sprite(c.color) for c in [self.player] + self.rivals}
        self.banner_text = ""
        self.banner_timer = 0.0
        self.shake_timer = 0.0
        self.race_time = 0.0
        self.lap_start_time = 0.0
        self.last_lap_num = 1
        self.countdown_timer = 0.0
        self.lights_lit = 0
        self.lights_out_timer = 0.0
        self.podium_timer = PODIUM_DURATION
        self.sparks.clear()

    def spawn_firework(self):
        fx = random.uniform(110, WIDTH - 110)
        fy = random.uniform(60, 210)
        color = random.choice([(255, 215, 70), (255, 75, 95), (75, 225, 255), (140, 255, 130)])
        for i in range(28):
            ang = (i / 28.0) * math.tau + random.uniform(-0.08, 0.08)
            spd = random.uniform(80, 210)
            self.sparks.append(FireworkSpark(fx, fy, math.cos(ang) * spd, math.sin(ang) * spd, color, random.uniform(0.9, 1.4)))

    def handle_menu_keydown(self, key):
        num_options = 4
        if key in (pygame.K_UP, pygame.K_w):
            self.menu_cursor = (self.menu_cursor - 1) % num_options
        elif key in (pygame.K_DOWN, pygame.K_s):
            self.menu_cursor = (self.menu_cursor + 1) % num_options
        elif key in (pygame.K_LEFT, pygame.K_a):
            if self.menu_cursor == 0:
                self.num_cars = max(2, self.num_cars - 1)
            elif self.menu_cursor == 1:
                self.num_laps = max(1, self.num_laps - 1)
            elif self.menu_cursor == 2:
                self.aggro_idx = (self.aggro_idx - 1) % len(AGGRO_LEVELS)
            elif self.menu_cursor == 3:
                self.cam_idx = (self.cam_idx - 1) % len(CAMERA_ORDER)
        elif key in (pygame.K_RIGHT, pygame.K_d):
            if self.menu_cursor == 0:
                self.num_cars = min(8, self.num_cars + 1)
            elif self.menu_cursor == 1:
                self.num_laps = min(10, self.num_laps + 1)
            elif self.menu_cursor == 2:
                self.aggro_idx = (self.aggro_idx + 1) % len(AGGRO_LEVELS)
            elif self.menu_cursor == 3:
                self.cam_idx = (self.cam_idx + 1) % len(CAMERA_ORDER)
        elif key == pygame.K_RETURN:
            self.reset_race()
            self.state = GameState.COUNTDOWN

    def trigger_banner(self, text: str, duration: float = 1.4):
        if text:
            self.banner_text = text
            self.banner_timer = duration
            if "IMPACT" in text or "TAKEDOWN" in text or "ADRENALINE" in text:
                self.shake_timer = 0.22

    def get_sorted_cars(self) -> List[Car]:
        return sorted([self.player] + self.rivals, key=lambda c: c.z, reverse=True)

    def get_player_position(self):
        ordered = self.get_sorted_cars()
        return ordered.index(self.player) + 1, len(ordered)

    def read_player_controls(self, keys) -> dict:
        steer = 0.0
        if keys[pygame.K_a] or keys[pygame.K_LEFT]:
            steer -= 1.0
        if keys[pygame.K_d] or keys[pygame.K_RIGHT]:
            steer += 1.0
        return {
            "throttle": keys[pygame.K_w] or keys[pygame.K_UP],
            "brake": keys[pygame.K_s] or keys[pygame.K_DOWN],
            "steer": steer,
            "drift": keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT] or keys[pygame.K_SPACE],
            "boost": keys[pygame.K_e] or keys[pygame.K_n] or keys[pygame.K_z],
        }

    def update(self, dt: float, keys):
        if self.state == GameState.MENU:
            return

        if self.state == GameState.COUNTDOWN:
            self.countdown_timer += dt
            self.lights_lit = min(5, int(self.countdown_timer // 0.8) + 1)
            if self.banner_timer > 0.0:
                self.banner_timer -= dt
            if self.countdown_timer >= 4.65:
                self.state = GameState.RACING
                self.lights_out_timer = 1.0
                self.trigger_banner("LIGHTS OUT! GO!", 1.2)
            return

        if self.state == GameState.PODIUM:
            self.podium_timer -= dt
            for c in self.confetti:
                c.update(dt)
            self.firework_cooldown -= dt
            if self.firework_cooldown <= 0.0:
                self.spawn_firework()
                self.firework_cooldown = random.uniform(0.55, 1.05)
            for s in self.sparks[:]:
                s.update(dt)
                if s.life <= 0.0:
                    self.sparks.remove(s)
            if self.podium_timer <= 0.0:
                self.state = GameState.RESULTS
            return

        if self.state == GameState.RESULTS:
            if keys[pygame.K_r]:
                self.state = GameState.MENU
            return

        if self.lights_out_timer > 0.0:
            self.lights_out_timer -= dt

        self.race_time += dt
        controls = self.read_player_controls(keys)
        p_banner = self.player.update(dt, controls, self.track)
        if p_banner:
            self.trigger_banner(p_banner)

        if self.player.lap != self.last_lap_num:
            self.last_lap_num = self.player.lap
            self.lap_start_time = self.race_time

        for rival in self.rivals:
            ai_ctrl = compute_ai_controls(rival, self.player, self.track, self.aggro_key)
            rival.update(dt, ai_ctrl, self.track)

        pace_points = (10.0, 6.0, 3.0)
        for rank, car in enumerate(self.get_sorted_cars()):
            if rank < len(pace_points) and car.speed > 500.0:
                car.score += pace_points[rank] * dt

        td_banner = resolve_car_collisions(self.player, self.rivals, self.track, self.aggro_key)
        if td_banner:
            self.trigger_banner(td_banner, 1.8)

        if self.banner_timer > 0.0:
            self.banner_timer -= dt
        if self.shake_timer > 0.0:
            self.shake_timer -= dt

        if self.player.finished:
            self.podium_order = self.get_sorted_cars()
            self.podium_timer = PODIUM_DURATION
            self.firework_cooldown = 0.2
            self.state = GameState.PODIUM

    def render_background(self):
        for y in range(0, HEIGHT // 2 + 40, 8):
            t = y / (HEIGHT // 2 + 40)
            r = int(SKY_TOP[0] + (SKY_BOTTOM[0] - SKY_TOP[0]) * t)
            g = int(SKY_TOP[1] + (SKY_BOTTOM[1] - SKY_TOP[1]) * t)
            b = int(SKY_TOP[2] + (SKY_BOTTOM[2] - SKY_TOP[2]) * t)
            pygame.draw.rect(self.screen, (r, g, b), (0, y, WIDTH, 8))

        horizon = HEIGHT // 2 + 12
        pts = [(0, horizon + 60)]
        for x in range(0, WIDTH + 40, 40):
            hill_h = 34 + 22 * math.sin(x * 0.012) + 12 * math.cos(x * 0.028)
            pts.append((x, horizon - hill_h))
        pts.append((WIDTH, horizon + 60))
        pygame.draw.polygon(self.screen, (36, 72, 118), pts)

    def render_world(self):
        self.render_background()

        cam = CAMERA_VIEWS[self.cam_key]
        cam_height = cam["height"]
        cam_z_offset = cam["z_offset"]
        cam_depth = cam["depth"]
        eff_fov = self.player.fov_scale * cam["fov_mult"]
        show_player = cam["show_player"]

        track_len = self.track.total_length
        road_w = self.track.road_width
        cam_z = (self.player.z - cam_z_offset) % track_len
        base_idx = int(cam_z // SEGMENT_LENGTH)
        seg_percent = (cam_z % SEGMENT_LENGTH) / SEGMENT_LENGTH
        base_seg = self.track.segments[base_idx]
        cam_y = cam_height + base_seg.y_start + (base_seg.y_end - base_seg.y_start) * seg_percent + self.player.y * 0.55

        shake_x = random.randint(-5, 5) if self.shake_timer > 0 else 0
        shake_y = random.randint(-3, 3) if self.shake_timer > 0 else 0

        car_buckets = {}
        for car in [self.player] + self.rivals:
            if car.is_player and not show_player:
                continue
            rel_z = (car.z - cam_z) % track_len
            if 10.0 < rel_z < DRAW_DISTANCE * SEGMENT_LENGTH:
                n = int((rel_z + seg_percent * SEGMENT_LENGTH) // SEGMENT_LENGTH)
                if 0 <= n < DRAW_DISTANCE:
                    car_buckets.setdefault(n, []).append((car, rel_z))

        max_y = HEIGHT
        draw_queue = []

        for n in range(DRAW_DISTANCE):
            seg = self.track.segments[(base_idx + n) % self.track.num_segments]
            dz1 = (n - seg_percent) * SEGMENT_LENGTH
            dz2 = dz1 + SEGMENT_LENGTH
            if dz2 <= 5.0:
                continue

            p1 = project_point(-self.player.x * road_w, seg.y_start - cam_y, max(5.0, dz1), road_w, eff_fov, cam_depth)
            p2 = project_point(-self.player.x * road_w, seg.y_end - cam_y, dz2, road_w, eff_fov, cam_depth)
            if not p1 or not p2:
                continue

            sx1, sy1, sw1, sc1 = p1
            sx2, sy2, sw2, sc2 = p2
            sx1 += shake_x
            sx2 += shake_x
            sy1 += shake_y
            sy2 += shake_y

            if sy2 >= max_y or sy2 >= sy1:
                continue

            clip_bottom = min(sy1, max_y)
            draw_queue.append((n, seg, (sx1, sy1, sw1, sc1)))

            grass_col = GRASS_LIGHT if seg.is_alt else GRASS_DARK
            pygame.draw.rect(self.screen, grass_col, (0, int(sy2), WIDTH, max(1, int(clip_bottom - sy2) + 1)))

            rumble_col = RUMBLE_LIGHT if seg.is_alt else RUMBLE_DARK
            draw_poly(self.screen, rumble_col, sx1, sy1, sw1 * 1.10, sx2, sy2, sw2 * 1.10)

            road_col = ROAD_LIGHT if seg.is_alt else ROAD_DARK
            if seg.is_finish:
                road_col = (240, 240, 240) if seg.index % 2 == 0 else (25, 25, 25)
            draw_poly(self.screen, road_col, sx1, sy1, sw1, sx2, sy2, sw2)

            if seg.is_alt and not seg.is_finish:
                div_w = 0.06 / self.track.num_lanes
                for lane_div in self.track.lane_dividers:
                    draw_poly(
                        self.screen,
                        LANE_COLOR,
                        sx1 + sw1 * lane_div,
                        sy1,
                        sw1 * div_w,
                        sx2 + sw2 * lane_div,
                        sy2,
                        sw2 * div_w,
                    )

            max_y = sy2

        for n, seg, p1 in reversed(draw_queue):
            sx1, sy1, sw1, sc1 = p1

            for prop in seg.props:
                px = sx1 + prop.x * sw1
                draw_prop_sprite(self.screen, prop, px, sy1, sc1)

            for car, rel_z in sorted(car_buckets.get(n, []), key=lambda item: item[1], reverse=True):
                cp = project_point((car.x - self.player.x) * road_w, (seg.y_start + car.y) - cam_y, rel_z, road_w, eff_fov, cam_depth)
                if not cp:
                    continue
                _, cy, _, cscale = cp
                cx = sx1 + car.x * sw1
                cy += shake_y

                sprite = self.sprites[car.name]
                spr_scale = clamp(cscale * 660.0, 0.04, 1.15)
                sw = max(4, int(sprite.get_width() * spr_scale))
                sh = max(4, int(sprite.get_height() * spr_scale))
                scaled = pygame.transform.smoothscale(sprite, (sw, sh))

                if abs(car.slip_angle) > 0.5:
                    scaled = pygame.transform.rotate(scaled, -car.slip_angle * 0.65)

                rect = scaled.get_rect(midbottom=(int(cx), int(cy)))
                self.screen.blit(scaled, rect)

                if car.is_drifting:
                    for _ in range(3):
                        sp_x = rect.centerx + random.randint(-sw // 3, sw // 3)
                        sp_y = rect.bottom - random.randint(2, 8)
                        pygame.draw.circle(self.screen, (255, 220, 90), (sp_x, sp_y), max(1, int(5 * spr_scale)))

                if car.boost_state != BoostState.NONE:
                    flame_col = (255, 80, 40) if car.boost_state == BoostState.ADRENALINE else (60, 220, 255)
                    fw = max(2, int(14 * spr_scale))
                    fh = max(4, int(random.randint(22, 42) * spr_scale))
                    pygame.draw.ellipse(self.screen, flame_col, (rect.centerx - int(sw * 0.24) - fw // 2, rect.bottom - fh // 2, fw, fh))
                    pygame.draw.ellipse(self.screen, flame_col, (rect.centerx + int(sw * 0.24) - fw // 2, rect.bottom - fh // 2, fw, fh))

        if self.player.boost_state == BoostState.ADRENALINE:
            for _ in range(18):
                ang = random.uniform(0, math.tau)
                r0 = random.randint(260, 340)
                r1 = r0 + random.randint(90, 170)
                cx, cy = WIDTH // 2, HEIGHT // 2
                pygame.draw.line(
                    self.screen,
                    (255, 230, 160),
                    (cx + math.cos(ang) * r0, cy + math.sin(ang) * r0),
                    (cx + math.cos(ang) * r1, cy + math.sin(ang) * r1),
                    2,
                )

    def render_leaderboard(self):
        ordered = self.get_sorted_cars()
        panel_x = 16
        panel_y = 70
        panel_w = 290
        row_h = 24
        header_h = 26
        panel_h = header_h + len(ordered) * row_h + 8

        panel = pygame.Surface((panel_w, panel_h), pygame.SRCALPHA)
        panel.fill((10, 14, 24, 180))
        pygame.draw.rect(panel, (90, 110, 145, 160), (0, 0, panel_w, panel_h), width=1, border_radius=6)

        hdr = self.font_xs.render("POS CAR       INT     PTS", True, (255, 215, 70))
        panel.blit(hdr, (10, 6))
        pygame.draw.line(panel, (90, 110, 145, 140), (8, header_h - 1), (panel_w - 8, header_h - 1), 1)

        rank_colors = {0: (255, 215, 55), 1: (205, 212, 224), 2: (215, 145, 82)}
        for idx, car in enumerate(ordered):
            ry = header_h + 4 + idx * row_h
            if car.is_player:
                pygame.draw.rect(panel, (255, 215, 70, 52), (4, ry - 2, panel_w - 8, row_h - 1), border_radius=4)

            rk_col = rank_colors.get(idx, (185, 195, 215))
            panel.blit(self.font_xs.render(f"{idx + 1}.", True, rk_col), (10, ry + 2))
            pygame.draw.circle(panel, car.color, (36, ry + 9), 5)

            name_col = (255, 245, 140) if car.is_player else (232, 238, 248)
            panel.blit(self.font_xs.render(car.name[:7], True, name_col), (48, ry + 2))

            if idx == 0:
                gap_str = "LEAD"
                gap_col = (120, 245, 145)
            else:
                ahead = ordered[idx - 1]
                dist_gap = max(0.0, ahead.z - car.z)
                ref_speed = max(car.speed, car.base_max_speed * 0.65, 6000.0)
                time_gap = dist_gap / ref_speed
                gap_str = f"+{time_gap:4.1f}s"
                gap_col = (255, 190, 120)
            gap_surf = self.font_xs.render(gap_str, True, gap_col)
            panel.blit(gap_surf, (148, ry + 2))

            pts_surf = self.font_xs.render(f"{int(car.score):5d}", True, (90, 225, 255) if car.is_player else (210, 220, 235))
            panel.blit(pts_surf, (panel_w - pts_surf.get_width() - 10, ry + 2))

        self.screen.blit(panel, (panel_x, panel_y))

    def render_start_gantry(self, lights_lit: int, lights_out: bool = False):
        panel_w, panel_h = 420, 108
        px = (WIDTH - panel_w) // 2
        py = 78

        pygame.draw.rect(self.screen, (34, 38, 46), (px - 22, 0, 14, py + 24))
        pygame.draw.rect(self.screen, (34, 38, 46), (px + panel_w + 8, 0, 14, py + 24))

        housing = pygame.Rect(px, py, panel_w, panel_h)
        pygame.draw.rect(self.screen, (20, 22, 28), housing, border_radius=12)
        pygame.draw.rect(self.screen, (95, 102, 118), housing, width=3, border_radius=12)

        for i in range(5):
            cx = px + 54 + i * 78
            cy = py + panel_h // 2
            pygame.draw.circle(self.screen, (10, 11, 14), (cx, cy), 30)
            is_on = (not lights_out) and (i < lights_lit)
            if is_on:
                glow = pygame.Surface((110, 110), pygame.SRCALPHA)
                pygame.draw.circle(glow, (255, 35, 35, 115), (55, 55), 50)
                self.screen.blit(glow, (cx - 55, cy - 55))
                pygame.draw.circle(self.screen, (255, 38, 38), (cx, cy), 24)
                pygame.draw.circle(self.screen, (255, 165, 150), (cx - 7, cy - 7), 8)
            elif lights_out:
                pygame.draw.circle(self.screen, (40, 235, 105), (cx, cy), 22)
                pygame.draw.circle(self.screen, (190, 255, 210), (cx - 6, cy - 6), 7)
            else:
                pygame.draw.circle(self.screen, (52, 20, 22), (cx, cy), 24)

    def render_hud(self):
        kmh = int(self.player.speed * 0.025)
        pos, total = self.get_player_position()
        lap_elapsed = self.race_time - self.lap_start_time
        pct = self.get_race_percent(self.player)

        info_w = 720
        info_bg = pygame.Surface((info_w, 40), pygame.SRCALPHA)
        info_bg.fill((10, 14, 24, 178))
        self.screen.blit(info_bg, (16, 12))
        info = self.font_sm.render(
            f"POS {pos}/{total}  LAP {min(self.player.lap, self.track.total_laps)}/{self.track.total_laps}  "
            f"TIME {format_time(lap_elapsed)}  TD {self.player.takedowns}  RACE {pct:5.1f}%",
            True,
            (245, 248, 255),
        )
        self.screen.blit(info, (28, 21))

        prog_rect = pygame.Rect(16, 54, info_w, 6)
        pygame.draw.rect(self.screen, (28, 34, 48), prog_rect, border_radius=3)
        fill_w = int(prog_rect.w * (pct / 100.0))
        if fill_w > 0:
            pygame.draw.rect(self.screen, (55, 215, 255), (prog_rect.x, prog_rect.y, fill_w, prog_rect.h), border_radius=3)

        self.render_leaderboard()

        agg_surf = self.font_sm.render(f"AI: {self.aggro_key}", True, (255, 195, 95))
        self.screen.blit(agg_surf, (WIDTH - agg_surf.get_width() - 24, 21))
        cam_surf = self.font_xs.render(f"CAM: {self.cam_key} [C]", True, (150, 225, 255))
        self.screen.blit(cam_surf, (WIDTH - cam_surf.get_width() - 24, 48))

        spd_col = (255, 90, 70) if self.player.boost_state == BoostState.ADRENALINE else (255, 225, 80)
        spd_surf = self.font_md.render(f"{kmh:3d} KM/H", True, spd_col)
        self.screen.blit(spd_surf, (WIDTH - 168, HEIGHT - 52))

        bar_x, bar_y, seg_w, seg_h, gap = 24, HEIGHT - 46, 72, 22, 6
        label = "ADRENALINE!" if self.player.boost_state == BoostState.ADRENALINE else (
            "READY [E]" if self.player.nitro >= 100.0 else "NITRO [E]"
        )
        self.screen.blit(self.font_sm.render(label, True, (235, 240, 250)), (bar_x, bar_y - 26))

        for i in range(3):
            rect = pygame.Rect(bar_x + i * (seg_w + gap), bar_y, seg_w, seg_h)
            pygame.draw.rect(self.screen, (32, 36, 46), rect, border_radius=4)
            fill = clamp((self.player.nitro - i * 33.333) / 33.333, 0.0, 1.0)
            if fill > 0.0:
                if self.player.boost_state == BoostState.ADRENALINE:
                    col = (255, 65, 65)
                elif self.player.nitro >= 100.0:
                    col = (255, 210, 40)
                else:
                    col = (40, 200, 255)
                pygame.draw.rect(self.screen, col, (rect.x, rect.y, int(rect.w * fill), rect.h), border_radius=4)
            pygame.draw.rect(self.screen, (180, 190, 210), rect, width=1, border_radius=4)

        if self.lights_out_timer > 0.0:
            self.render_start_gantry(5, lights_out=True)

        if self.banner_timer > 0.0:
            msg = self.font_md.render(self.banner_text, True, (255, 230, 80))
            self.screen.blit(msg, msg.get_rect(center=(WIDTH // 2, 212 if self.lights_out_timer > 0 else 102)))

    def render_podium(self):
        t = PODIUM_DURATION - self.podium_timer

        for y in range(0, HEIGHT, 8):
            frac = y / HEIGHT
            col = (int(12 + 22 * frac), int(16 + 24 * frac), int(38 + 40 * frac))
            pygame.draw.rect(self.screen, col, (0, y, WIDTH, 8))

        spot_surf = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        for idx, base_x in enumerate((140, WIDTH // 2, WIDTH - 140)):
            sway = math.sin(t * 1.4 + idx * 2.1) * 180
            pts = [(base_x - 24, HEIGHT), (base_x + 24, HEIGHT), (base_x + sway + 115, 0), (base_x + sway - 115, 0)]
            pygame.draw.polygon(spot_surf, (255, 240, 180, 26), pts)
        self.screen.blit(spot_surf, (0, 0))

        for s in self.sparks:
            alpha = int(255 * clamp(s.life / s.max_life, 0.0, 1.0))
            sp_surf = pygame.Surface((10, 10), pygame.SRCALPHA)
            pygame.draw.circle(sp_surf, (*s.color, alpha), (5, 5), 4)
            self.screen.blit(sp_surf, (int(s.x) - 5, int(s.y) - 5))

        pygame.draw.rect(self.screen, (28, 32, 42), (0, HEIGHT - 76, WIDTH, 76))
        pygame.draw.line(self.screen, (255, 215, 70), (0, HEIGHT - 76), (WIDTH, HEIGHT - 76), 3)

        slots = [
            (1, WIDTH // 2 - 235, 130, (192, 200, 214), "2ND"),
            (0, WIDTH // 2,       185, (245, 198, 45),  "1ST"),
            (2, WIDTH // 2 + 235, 100, (205, 132, 72),  "3RD"),
        ]
        for rank_idx, cx, step_h, medal_col, label in slots:
            if rank_idx >= len(self.podium_order):
                continue
            car = self.podium_order[rank_idx]
            step_w = 200
            sy = HEIGHT - 76 - step_h
            rect = pygame.Rect(cx - step_w // 2, sy, step_w, step_h)
            pygame.draw.rect(self.screen, medal_col, rect, border_radius=8)
            pygame.draw.rect(self.screen, tint(medal_col, -55), rect, width=4, border_radius=8)

            rank_txt = self.font_lg.render(label, True, (24, 24, 30))
            self.screen.blit(rank_txt, rank_txt.get_rect(center=(cx, sy + step_h // 2 - 14)))
            name_col = (255, 255, 255) if not car.is_player else (255, 245, 120)
            name_txt = self.font_sm.render(f"{car.name}", True, name_col)
            pts_txt = self.font_xs.render(f"{int(car.score)} PTS", True, (24, 24, 30))
            self.screen.blit(name_txt, name_txt.get_rect(center=(cx, sy + step_h - 32)))
            self.screen.blit(pts_txt, pts_txt.get_rect(center=(cx, sy + step_h - 14)))

            bounce = abs(math.sin(t * 4.5 + rank_idx)) * (8 if rank_idx == 0 else 4)
            sprite = self.sprites[car.name]
            scaled = pygame.transform.smoothscale(sprite, (196, 124))
            self.screen.blit(scaled, scaled.get_rect(midbottom=(cx, sy + 14 - int(bounce))))

        for c in self.confetti:
            pygame.draw.rect(self.screen, c.color, (int(c.x), int(c.y), c.size, max(3, c.size // 2)))

        header = self.font_lg.render("PODIUM CELEBRATION", True, (255, 220, 70))
        self.screen.blit(header, header.get_rect(center=(WIDTH // 2, 54)))
        sub = self.font_sm.render(
            f"RESULTS IN {max(0, math.ceil(self.podium_timer)):2d}s   |   ENTER / SPACE: SKIP",
            True,
            (225, 235, 250),
        )
        self.screen.blit(sub, sub.get_rect(center=(WIDTH // 2, 98)))

    def render_menu(self):
        self.render_world()
        overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        overlay.fill((10, 16, 30, 185))
        self.screen.blit(overlay, (0, 0))

        title = self.font_lg.render("PYTHON ASPHALT SETUP", True, (255, 215, 65))
        self.screen.blit(title, title.get_rect(center=(WIDTH // 2, 96)))

        options = [
            f"NUMBER OF CARS   :  <  {self.num_cars}  >",
            f"NUMBER OF LAPS   :  <  {self.num_laps}  >",
            f"AI AGGRESSIVENESS:  <  {self.aggro_key}  >",
            f"CAMERA VIEW      :  <  {self.cam_key}  >",
        ]
        for idx, text in enumerate(options):
            selected = idx == self.menu_cursor
            color = (60, 225, 255) if selected else (225, 232, 245)
            prefix = "▶ " if selected else "  "
            surf = self.font_md.render(prefix + text, True, color)
            self.screen.blit(surf, surf.get_rect(center=(WIDTH // 2, 195 + idx * 52)))

        go_surf = self.font_md.render("PRESS ENTER TO START RACE", True, (255, 215, 65))
        hint = self.font_sm.render("UP/DOWN: Select   LEFT/RIGHT: Change   C: Cycle Cam   ESC: Quit", True, (190, 215, 245))
        self.screen.blit(go_surf, go_surf.get_rect(center=(WIDTH // 2, 428)))
        self.screen.blit(hint, hint.get_rect(center=(WIDTH // 2, 472)))

    def render_results(self):
        self.render_world()
        overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        overlay.fill((10, 14, 24, 180))
        self.screen.blit(overlay, (0, 0))

        pos, total = self.get_player_position()
        title = self.font_lg.render(f"FINISH  #{pos} / {total}", True, (255, 215, 65))
        stats = self.font_md.render(
            f"SCORE: {int(self.player.score)}   |   TIME: {format_time(self.race_time)}   |   TD: {self.player.takedowns}",
            True,
            (245, 245, 255),
        )
        retry = self.font_sm.render("Press R for Race Setup Menu   |   ESC to Quit", True, (190, 215, 245))
        self.screen.blit(title, title.get_rect(center=(WIDTH // 2, HEIGHT // 2 - 54)))
        self.screen.blit(stats, stats.get_rect(center=(WIDTH // 2, HEIGHT // 2 + 10)))
        self.screen.blit(retry, retry.get_rect(center=(WIDTH // 2, HEIGHT // 2 + 62)))

    def run(self):
        running = True
        while running:
            dt = min(self.clock.tick(FPS) / 1000.0, 0.05)
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        running = False
                    elif self.state == GameState.MENU:
                        self.handle_menu_keydown(event.key)
                    elif self.state in (GameState.COUNTDOWN, GameState.RACING) and event.key in (pygame.K_c, pygame.K_v):
                        self.cycle_camera()
                    elif self.state == GameState.PODIUM and event.key in (pygame.K_RETURN, pygame.K_SPACE):
                        self.state = GameState.RESULTS

            keys = pygame.key.get_pressed()
            self.update(dt, keys)

            if self.state == GameState.MENU:
                self.render_menu()
            elif self.state == GameState.COUNTDOWN:
                self.render_world()
                self.render_leaderboard()
                self.render_start_gantry(self.lights_lit, lights_out=False)
                msg = self.font_md.render("GET READY...", True, (255, 230, 80))
                self.screen.blit(msg, msg.get_rect(center=(WIDTH // 2, 212)))
                if self.banner_timer > 0.0:
                    cm = self.font_sm.render(self.banner_text, True, (150, 225, 255))
                    self.screen.blit(cm, cm.get_rect(center=(WIDTH // 2, 248)))
            elif self.state == GameState.RACING:
                self.render_world()
                self.render_hud()
            elif self.state == GameState.PODIUM:
                self.render_podium()
            else:
                self.render_results()

            pygame.display.flip()

        pygame.quit()
        sys.exit()


if __name__ == "__main__":
    GameManager().run()