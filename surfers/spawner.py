"""Pooled track, trains, barriers, coins and power-ups, plus collision tests."""
import math
import random

from ursina import Entity

from player import (AIR_TIME, FLIGHT_BOOST, FLIGHT_TIME, GRAVITY, HALF_DEPTH, HALF_WIDTH, JET_HEIGHT, JUMP_SPEED, KITE_LOW, KITE_TOP,
                    LANES, LOW_FLIGHT, STEP_UP, parcel_kite, steam_pack)
from shapes import (GLOW, GOLD, INK, MINT, PAPER, PLUM, RUST, SAND, STEEL, TEAL, WOOD, Builder, col, glow,
                    glow_mesh, ground_mesh, ground_texture, prop, shadow, shared, soft_texture, surface_shader, visual)
from ursina.shaders.unlit_shader import unlit_shader

SPAWN_Z, DESPAWN_Z = 120.0, -16.0
CHUNK_LEN, CHUNKS = 40, 5
TRAIN_LEN, TRAIN_W, TRAIN_H = 20.0, 2.1, 3.0
RAMP_LEN = 7.0
ONCOMING = 1.6            # oncoming trains close at world_speed * 1.6
COIN_RADIUS = .75
ARCH_HALF, ARCH_WALL, ARCH_TOP = 5.4, 5.0, 10.4      # tunnel profile: straight walls, curved crown
TUNNEL_CEILING = 7.2      # highest the player's feet may go inside
TUNNEL_CHUNKS = (2, 3)    # tunnel length in track chunks
TUNNEL_GAP = (5, 9)       # open chunks between tunnels; at least CHUNKS keeps it to one at a time
POOL_SIZES = {'train': 10, 'moving': 4, 'ramp': 6, 'low': 9, 'high': 9, 'coin': 120,
              'magnet': 2, 'boots': 2, 'jetpack': 1, 'glider': 1}
FLIGHTS = ('jetpack', 'glider')
PICKUPS = ('magnet', 'boots') + FLIGHTS
LENGTHS = {'train': TRAIN_LEN, 'moving': TRAIN_LEN, 'ramp': RAMP_LEN, 'low': .4, 'high': .4}
Y_RANGE = {'train': (0, TRAIN_H), 'moving': (0, TRAIN_H), 'ramp': (0, TRAIN_H),
           'low': (0, .95), 'high': (1.05, 3.4)}


def check_aabb(a, b):
    """Boxes are (min_x, max_x, min_y, max_y, min_z, max_z).

    Two boxes overlap only if their intervals overlap on ALL three axes, so one
    separated axis is enough to reject the pair.
    """
    return (a[0] < b[1] and a[1] > b[0] and
            a[2] < b[3] and a[3] > b[2] and
            a[4] < b[5] and a[5] > b[4])


def duck_margin(speed, pace):
    """How far before a tunnel mouth to start coming down: .7 s running, .35 s at full flight."""
    return speed * max(.7, pace * .35)


def _wheels(b, z0, z1):
    b.box((0, .62, (z0 + z1) / 2), (1.9, .22, z1 - z0), INK, 'panel', .3)
    for z in (z0 + .9, z0 + 2.1, z1 - 2.1, z1 - .9):
        b.tube((-.9, .4, z), (.9, .4, z), .07, .07, STEEL, 'plain', .5, 6)
        for x in (-.82, .82):
            b.tube((x - .07, .4, z), (x + .07, .4, z), .36, .36, '#5a5358', 'plain', .6, 14)
    for z in (z0 + 1.5, z1 - 1.5):
        b.box((0, .42, z), (1.86, .16, 2.0), INK, 'panel', .3)


def _container_train(tint):
    """Two flat wagons with weathered corrugated containers."""
    b, half = Builder(), TRAIN_LEN / 2
    for z0 in (0, half + .1):
        z1 = z0 + half - .1
        _wheels(b, z0, z1)
        for i in range(3):
            length = (z1 - z0) / 3
            b.box((0, 1.83, z0 + length * (i + .5)), (TRAIN_W - .06, 2.2, length), tint, 'corrugated', .3, ends='doors')
        b.box((0, 2.95, (z0 + z1) / 2), (TRAIN_W - .02, .1, z1 - z0), tint, 'corrugated', .35)
        for x in (-1, 1):                                        # corner posts and roof rails
            for z in (z0 + .06, z1 - .06):
                b.box((x, 1.83, z), (.12, 2.3, .12), INK, 'panel', .4)
            b.box((x, 2.94, (z0 + z1) / 2), (.1, .13, z1 - z0), INK, 'panel', .4)
            b.box((x, .76, (z0 + z1) / 2), (.1, .12, z1 - z0), INK, 'panel', .4)
    b.box((0, .6, half), (.3, .2, .5), STEEL)
    return b.mesh(ground_shade=True)


def _railcar():
    """Oncoming diesel railcar: hazard nose, lit windows, blazing lamps."""
    b, half = Builder(), TRAIN_LEN / 2
    for z0 in (.3, half + .1):
        z1 = z0 + half - (.4 if z0 < 1 else .1)
        _wheels(b, z0, z1)
        b.box((0, 1.2, (z0 + z1) / 2), (TRAIN_W, 1.0, z1 - z0), RUST, 'panel', .55)
        b.box((0, 1.75, (z0 + z1) / 2), (TRAIN_W + .03, .1, z1 - z0), GOLD, 'plain', .7)
        n = 6
        for i in range(n):
            size = (z1 - z0) / n
            z = z0 + size * (i + .5)
            b.box((0, 2.18, z), (TRAIN_W - .02, .78, size), '#e8c89a' if i % 3 else PAPER, 'window', .8)
        b.arch(TRAIN_W / 2 + .03, 2.55, 3.0, z0, z1, '#6d6a72', 'panel', .55)
        for z in (z0 + 2.4, z1 - 2.4):
            b.box((0, 2.97, z), (.8, .1, 1.2), STEEL, 'grille', .4)
    b.box((0, 1.25, .2), (TRAIN_W - .1, 1.1, .4), RUST, 'panel', .55, ends='hazard')
    b.box((0, 2.2, .24), (TRAIN_W - .16, .74, .3), PAPER, 'window', .85)
    b.tube((-1.0, .72, .1), (1.0, .72, .1), .13, .13, STEEL, 'plain', .7)
    for x in (-.7, .7):
        b.tube((x, 1.32, -.1), (x, 1.32, .06), .25, .27, GOLD, 'plain', .8, 16)
        b.tube((x, 1.32, -.13), (x, 1.32, -.1), .2, .2, '#fff2c4', 'plain', GLOW, 16)
    b.tube((0, 2.72, -.06), (0, 2.72, .2), .16, .16, '#fff2c4', 'plain', GLOW, 12)
    return b.mesh(ground_shade=True)


def _ramp():
    b = Builder().box((0, TRAIN_H / 2, RAMP_LEN / 2), (TRAIN_W - .2, TRAIN_H, RAMP_LEN), WOOD, 'planks', .1, ramp=True)
    for x in (-.98, .98):
        b.box((x, TRAIN_H / 2 + .05, RAMP_LEN / 2), (.14, TRAIN_H, RAMP_LEN), GOLD, 'plain', .5, ramp=True)
    for i in range(1, 9):                                        # grip battens
        z = RAMP_LEN * i / 9
        b.box((0, TRAIN_H * i / 9 + .02, z), (1.6, .06, .12), INK)
    return b.mesh(ground_shade=True)


def _low_barrier():
    b = Builder().box((0, .74, .2), (2.1, .3, .14), GOLD, 'hazard', .3)
    b.box((0, .36, .2), (2.0, .16, .1), WOOD, 'planks')
    for x in (-.8, .8):                                          # sawhorse legs
        for z in (-.05, .45):
            b.tube((x, .84, .2), (x, 0, z), .06, .06, WOOD, 'planks', .1, 6)
        b.tube((x, .88, .2), (x, 1.04, .2), .09, .07, '#ffb347', 'plain', GLOW, 10)
    return b.mesh(ground_shade=True)


def _high_barrier():
    """Loading gantry with a low board: go under it."""
    b = Builder().box((0, 1.75, .2), (1.9, 1.3, .12), PAPER, 'duck', .4)
    b.box((0, 1.12, .2), (2.04, .16, .2), GOLD, 'hazard', .4)
    b.box((0, 3.1, .2), (2.3, .3, .3), STEEL, 'panel', .5)
    for x in (-1.08, 1.08):
        b.box((x, 1.65, .2), (.16, 3.3, .2), STEEL, 'panel', .5)
        b.box((x, .1, .2), (.34, .2, .5), INK, 'grit')
    for x in (-.6, .6):
        b.tube((x, 2.4, .2), (x, 3.0, .2), .03, .03, INK, 'plain', .5, 6)
        b.tube((x, 2.86, .04), (x, 2.86, .14), .1, .1, MINT, 'plain', GLOW, 10)
    return b.mesh(ground_shade=True)


def _coin():
    b = Builder().tube((0, 0, -.05), (0, 0, .05), .36, .36, GOLD, 'plain', .85, 20)
    for z, s in ((-.05, -1), (.05, 1)):                          # raised rim and diamond boss
        for i in range(20):
            a0, a1 = math.tau * i / 20, math.tau * (i + 1) / 20
            pts = [(math.cos(a) * r, math.sin(a) * r, z + s * d)
                   for a, r, d in ((a0, .36, .03), (a1, .36, .03), (a1, .28, 0), (a0, .28, 0))]
            b.face(pts, (0, 0, s), '#ffd27a', 'plain', .85)
        for i in range(4):
            a0, a1 = math.tau * i / 4, math.tau * (i + 1) / 4
            p0, p1 = (math.cos(a0) * .18, math.sin(a0) * .2, z), (math.cos(a1) * .18, math.sin(a1) * .2, z)
            mid = (a0 + a1) / 2
            b.face([(0, 0, z + s * .07), p0, p1], (math.cos(mid) * .45, math.sin(mid) * .45, s * .8), '#ffe0a0', 'plain', .85)
    return b.mesh()


def _magnet():
    b, pts = Builder(), [(math.cos(a) * .3, -.05 + math.sin(a) * .3, 0) for a in (math.pi + math.pi * i / 8 for i in range(9))]
    for p, q in zip(pts, pts[1:]):
        b.tube(p, q, .11, .11, RUST, 'plain', .7)
    for x in (-.3, .3):
        b.tube((x, -.05, 0), (x, .25, 0), .11, .11, RUST, 'plain', .7).tube((x, .25, 0), (x, .42, 0), .115, .115, STEEL, 'plain', .85)
    return b.mesh()


def _boots():
    b = Builder()
    for x in (-.2, .2):
        b.tube((x, -.1, .08), (x, .3, .08), .13, .14, MINT, 'fabric', .4).ball((x, -.14, -.04), (.13, .1, .25), MINT, 'plain', .5)
        for y in (-.27, -.33, -.39):                             # coil springs
            b.tube((x, y, -.02), (x, y + .03, -.02), .12, .12, GOLD, 'plain', .85)
    return b.mesh()


LIVERIES = (TEAL, '#a8763a', '#5b6f8c', '#8c4a3c', '#6b7d56')


def _model(kind, index):
    if kind == 'train':
        return _container_train(LIVERIES[index % len(LIVERIES)])
    return {'moving': _railcar, 'ramp': _ramp, 'low': _low_barrier, 'high': _high_barrier, 'coin': _coin,
            'magnet': _magnet, 'boots': _boots, 'jetpack': steam_pack, 'glider': parcel_kite}[kind]()


class PooledItem(Entity):
    """`z` is always the NEAR edge, so the item spans z .. z + length."""

    def __init__(self, kind, index):
        super().__init__(enabled=False, add_to_scene_entities=False)
        self.visual = prop(_model(kind, index), parent=self)
        if kind in ('train', 'moving'):                          # sun is behind-left: shade falls right
            shadow(self, (4.4, TRAIN_LEN + 1.6), (.75, .16, TRAIN_LEN / 2 + .3), strength=.75)
        if kind == 'moving':
            for x in (-.7, .7):
                glow(self, '#ffe3a0', (2.2, 2.2), (x, 1.32, -.3))
            glow(self, '#ffe3a0', (3.4, 12), (0, .18, -5), flat=True)
        elif kind in FLIGHTS:
            self.visual.scale = 1.25 if kind == 'jetpack' else .6
            glow(self, MINT, (2.6, 2.6), (0, 0, .3))
        elif kind in ('low', 'high'):
            shadow(self, (2.9, 1.2), (.3, .16, .4), strength=.6)
        self.kind = kind
        self.length = LENGTHS.get(kind, 0)
        self.speed = ONCOMING if kind == 'moving' else 1.0
        self.lane, self.used, self.has_ramp, self.group = 0, False, False, None
        self.warned = False           # has this railcar sounded its horn?

    def aabb(self):
        low, high = Y_RANGE[self.kind]
        return (self.x - TRAIN_W / 2, self.x + TRAIN_W / 2, low, high, self.z, self.z + self.length)

    def surface(self, player_z=0.0):
        """Walkable height at the player's position on this train or ramp."""
        if self.kind == 'ramp':
            return TRAIN_H * max(0, min(1, (player_z - self.z) / RAMP_LEN))
        return TRAIN_H


def _warehouse(b, x, z, rng):
    """Corrugated goods shed with a pitched roof and lit windows facing the track."""
    face, w, h, deep = (1 if x < 0 else -1), rng.uniform(5, 7), rng.uniform(4, 6), rng.uniform(9, 13)
    tint = rng.choice(('#8f7f72', '#7d5a48', '#66757a', '#9a8a62'))
    for i in range(3):
        b.box((x, h / 2, z + deep * (i - 1) / 3), (w, h, deep / 3), tint, 'corrugated', .15)
        wall = x + face * (w / 2 + .03)
        b.box((wall, h * .62, z + deep * (i - 1) / 3), (.08, 1.2, 1.7), '#ffdca0', 'window', .7)
    b.box((x + face * (w / 2 + .05), 1.3, z + deep / 3), (.1, 2.6, 2.4), WOOD, 'crate')
    for s in (-1, 1):
        edge, ridge = (x + s * (w / 2 + .4), h - .1), (x, h + 1.7)
        length = math.hypot(ridge[0] - edge[0], ridge[1] - edge[1])
        n = (s * (ridge[1] - edge[1]) / length, abs(ridge[0] - edge[0]) / length, 0)
        z0, z1 = z - deep / 2 - .3, z + deep / 2 + .3
        b.face([(*edge, z0), (*edge, z1), (*ridge, z1), (*ridge, z0)], n, '#7a4a3a', 'corrugated', .2)
    b.face([(x - w / 2, h, z - deep / 2), (x + w / 2, h, z - deep / 2), (x, h + 1.7, z - deep / 2)], (0, 0, -1), tint, 'planks')


def _water_tower(b, x, z):
    for dx in (-1, 1):
        for dz in (-1, 1):
            b.tube((x + dx * 1.3, 0, z + dz * 1.3), (x + dx, 4.4, z + dz), .13, .11, WOOD, 'planks', .1, 6)
    b.box((x, 4.4, z), (3, .16, 3), WOOD, 'planks')
    b.tube((x, 4.5, z), (x, 7.3, z), 1.5, 1.4, '#8d6a4c', 'planks', .1, 16)
    for y in (4.9, 5.8, 6.8):
        b.tube((x, y, z), (x, y + .09, z), 1.53, 1.52, INK, 'plain', .5, 16)
    b.tube((x, 7.3, z), (x, 8.4, z), 1.65, .02, '#7a4a3a', 'corrugated', .2, 16)


def _track_mesh(rng):
    half, b = CHUNK_LEN / 2, Builder()
    for lane in LANES:
        for s in (-.75, .75):                                    # rail foot and polished head
            b.box((lane + s, .1, half), (.16, .06, CHUNK_LEN), '#5a4a44', 'plain', .2)
            b.box((lane + s, .17, half), (.075, .1, CHUNK_LEN), '#a9a9ae', 'plain', .85)
        for i in range(CHUNK_LEN):
            b.box((lane + rng.uniform(-.04, .04), .045, i + .5), (2.05, .1, .34), rng.choice(('#6d5038', '#5e4533', '#775a42')), 'planks')
    return b.mesh(ground_shade=True)


def _arch(grow=0.0, steps=12):
    """Tunnel outline from left foot to right foot, optionally enlarged."""
    half, top = ARCH_HALF + grow, ARCH_TOP + grow
    curve = [(-half * math.cos(math.pi * i / steps), ARCH_WALL + (top - ARCH_WALL) * math.sin(math.pi * i / steps))
             for i in range(steps + 1)]
    return [(-half, 0), (-half, ARCH_WALL / 2)] + curve + [(half, ARCH_WALL / 2), (half, 0)]


def _lining_mesh():
    """Brick bore with iron ribs, wall lamps and a cable run."""
    b, line, rib = Builder(), _arch(), _arch(-.28)
    for (ax, ay), (bx, by) in zip(line, line[1:]):
        size = math.hypot(bx - ax, by - ay)
        n = ((by - ay) / size, -(bx - ax) / size, 0)             # points into the bore
        for k in range(10):
            z = k * CHUNK_LEN / 10
            b.face([(ax, ay, z), (bx, by, z), (bx, by, z + 4), (ax, ay, z + 4)], n, '#a8705a', 'brick', .12,
                   ((0, 0), (0, 1), (1, 1), (1, 0)))
    for z in range(0, CHUNK_LEN, 10):
        for i in range(len(line) - 1):
            (ax, ay), (bx, by), (cx, cy), (dx, dy) = line[i], line[i + 1], rib[i + 1], rib[i]
            b.face([(ax, ay, z), (bx, by, z), (cx, cy, z), (dx, dy, z)], (0, 0, -1), INK, 'panel', .5)
            size = math.hypot(cx - dx, cy - dy)
            b.face([(dx, dy, z), (cx, cy, z), (cx, cy, z + .5), (dx, dy, z + .5)],
                   ((cy - dy) / size, -(cx - dx) / size, 0), '#4a4348', 'panel', .6)
    for s in (-1, 1):
        b.tube((s * 5.3, 5.0, 0), (s * 5.3, 5.0, CHUNK_LEN), .05, .05, INK, 'plain', .3, 6)
        for z in range(5, CHUNK_LEN, 10):
            b.tube((s * 5.3, 5.0, z), (s * 5.0, 4.9, z), .04, .04, STEEL, 'plain', .6, 6)
            b.tube((s * 5.0, 4.85, z), (s * 5.0, 5.0, z), .26, .06, INK, 'plain', .5, 10)
            b.tube((s * 5.0, 4.5, z), (s * 5.0, 4.85, z), .1, .14, '#ffd58a', 'plain', GLOW, 10)
    return b.mesh()


def _portal_mesh(rng):
    """Mountain face with a stone-dressed mouth."""
    b, mouth = Builder(), _arch(steps=12)
    n, shares = len(mouth), (0, .035, .09, .17, .28, .42, .6, .8, 1)
    rings = []
    for k, share in enumerate(shares):
        ring = []
        for i, (x, y) in enumerate(mouth):
            a = math.pi * i / (n - 1)
            ox, oy = -95 * math.cos(a), 27 * math.sin(a) ** .55 - 1
            rough = rng.uniform(-1, 1) * min(1, k / 2)
            ring.append((x + (ox - x) * share + rough * 1.2, y + (oy - y) * share ** .62 + rough * (1.3 if 0 < i < n - 1 else 0),
                         -.6 + 16 * share + rough * 1.6))
        rings.append(ring)
    for low, high in zip(rings, rings[1:]):
        for i in range(n - 1):
            quad = [low[i], low[i + 1], high[i + 1], high[i]]
            u, v = [q - p for p, q in zip(quad[0], quad[2])], [q - p for p, q in zip(quad[1], quad[3])]
            normal = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            size = math.sqrt(sum(c * c for c in normal)) or 1
            normal = tuple(c / size * (-1 if normal[2] > 0 else 1) for c in normal)
            b.face(quad, normal, rng.choice(('#b07a5c', '#a8755a', '#ba8563')), 'rock', 0)
    outer = _arch(1.1)
    for i in range(n - 1):                                       # dressed stone surround
        (ax, ay), (bx, by), (cx, cy), (dx, dy) = mouth[i], mouth[i + 1], outer[i + 1], outer[i]
        tint = '#c9ad8c' if i % 2 else '#b89a7a'
        b.face([(ax, ay, -1.3), (bx, by, -1.3), (cx, cy, -1.3), (dx, dy, -1.3)], (0, 0, -1), tint, 'grit', .1)
        size = math.hypot(cx - dx, cy - dy)
        for (px, py), (qx, qy), sign in ((mouth[i], mouth[i + 1], 1), (outer[i], outer[i + 1], -1)):
            b.face([(px, py, -1.3), (qx, qy, -1.3), (qx, qy, .3), (px, py, .3)],
                   (sign * (cy - dy) / size, -sign * (cx - dx) / size, 0), tint, 'grit', .1)
    b.box((0, ARCH_TOP + .55, -1.5), (1.3, 1.6, .5), '#d8bf9c', 'grit')
    b.tube((0, ARCH_TOP + .6, -1.95), (0, ARCH_TOP + .6, -1.75), .34, .38, GOLD, 'plain', .8, 16)
    b.tube((0, ARCH_TOP + .6, -2.0), (0, ARCH_TOP + .6, -1.95), .27, .27, '#ffd58a', 'plain', GLOW, 16)
    return b.mesh(ground_shade=True)


def _scenery_mesh(rng):
    b = Builder()
    for side in (-1, 1):
        for z in (5, 25):                                        # telegraph poles with sagging wires
            x = side * 5.6
            b.tube((x, 0, z), (x, 6.4, z), .13, .09, '#5e4533', 'planks', .1, 8)
            for y, w in ((5.4, 1.1), (6.0, 1.5)):
                b.box((x, y, z), (w, .1, .1), '#5e4533', 'planks')
                for dx in (-w / 2 + .1, w / 2 - .1):
                    b.tube((x + dx, y + .05, z), (x + dx, y + .22, z), .05, .035, TEAL, 'plain', .8, 6)
                    pts = [(x + dx, y + .2 - .5 * (1 - (2 * k / 5 - 1) ** 2), z + 4 * k) for k in range(6)]
                    for p, q in zip(pts, pts[1:]):
                        b.tube(p, q, .014, .014, INK, 'plain', .1, 3)
        z = rng.uniform(12, 18)                                  # yard lamp
        b.tube((side * 4.6, 0, z), (side * 4.6, 3.3, z), .07, .05, INK, 'plain', .5, 8)
        b.tube((side * 4.6, 3.6, z), (side * 4.6, 3.85, z), .28, .04, INK, 'plain', .5, 10)
        b.tube((side * 4.6, 3.3, z), (side * 4.6, 3.6, z), .13, .17, '#ffd58a', 'plain', GLOW, 10)
        kind = rng.choice(('shed', 'shed', 'tower', 'crates'))
        x, z = side * rng.uniform(11.5, 13), rng.uniform(14, 28)
        if kind == 'shed':
            _warehouse(b, x, z, rng)
        elif kind == 'tower':
            _water_tower(b, side * 9.5, z)
        else:
            for i in range(5):
                size = rng.uniform(1.1, 1.8)
                b.box((side * rng.uniform(7.5, 10), size / 2, z + i * 1.7 - 4), (size,) * 3, WOOD, 'crate')
        for i in range(4):
            r = rng.uniform(4, 10)
            b.mesa(side * rng.uniform(26, 58), 5 + i * 10 + rng.uniform(-3, 3), r, r * rng.uniform(.8, 2.0),
                   rng.choice((SAND, '#a8755a', '#c2966e')), rng)
        for _ in range(7):                                       # loose rocks and dry scrub
            x, z, r = side * rng.uniform(5.2, 20), rng.uniform(1, 39), rng.uniform(.15, .5)
            if rng.random() < .5:
                b.ball((x, r * .3, z), (r, r * .7, r * .9), '#a08066', 'rock', 0, 7, 4)
            else:
                for _ in range(9):
                    a, lean = rng.uniform(0, math.tau), rng.uniform(.2, .6)
                    b.tube((x, 0, z), (x + math.cos(a) * lean, r + .35, z + math.sin(a) * lean), .05, .004,
                           rng.choice(('#7c7a48', '#8f8450', '#66703f')), 'plain', 0, 4)
    return b.mesh(ground_shade=True)


class WorldPooler:
    def __init__(self):
        rng, ground = random.Random(7), ground_texture()
        self.chunks = []
        for _ in range(CHUNKS):
            chunk = prop(_track_mesh(rng))
            chunk.scenery = prop(_scenery_mesh(rng), parent=chunk)
            chunk.lining = prop(_lining_mesh(), parent=chunk)
            visual(parent=chunk.lining, model=glow_mesh([(s * 5.0, 4.68, z) for z in range(35, 0, -10) for s in (-1, 1)], 1.9),
                   texture=shared('glow', soft_texture, (255, 255, 255, 0)), color=col('#ffc870', alpha=.7), shader=unlit_shader)
            for x0, x1, tint, y, scale in ((-90, 90, '#d0a27c', -.02, 5), (-4.3, 4.3, '#9c8f8a', 0, 2.5)):
                visual(parent=chunk, model=ground_mesh(x0, x1, CHUNK_LEN, tint, y, scale), texture=ground, shader=surface_shader)
            self.chunks.append(chunk)
        self.portal = prop(_portal_mesh(rng))
        # Everything is allocated here; gameplay only toggles and moves these.
        self.pool = {kind: [PooledItem(kind, i) for i in range(n)] for kind, n in POOL_SIZES.items()}
        self.items = [item for items in self.pool.values() for item in items]
        self.reset()

    def reset(self):
        for item in self.items:
            item.enabled = False
        for i, chunk in enumerate(self.chunks):
            chunk.z = (i - 1) * CHUNK_LEN
            self._dress(chunk, False)
        self.open_left, self.tunnel_left = 2, 0
        self._find_tunnel()
        self.sky_next = self.sky_end = 0.0      # `travelled` range still to fill with sky coins
        self.travelled = 0.0
        self.next_row = 0.0
        self.safe_lane = 1
        self.rows = 0
        self.reserved = [0.0] * 3        # lane stays empty until `travelled` passes this
        self.roof_lane = None            # lane whose last train can be reached by ramp
        for z in (45, 80):               # so the opening seconds are not empty
            self._row(z, 14)
        self.next_row = 31.0 - (SPAWN_Z - 80)

    # --- tunnels ----------------------------------------------------------
    @staticmethod
    def _dress(chunk, tunnel):
        chunk.is_tunnel = chunk.lining.enabled = tunnel
        chunk.scenery.enabled = not tunnel

    def _next_chunk(self, chunk):
        """Decide what a recycled chunk becomes: more tunnel, open yard, or a new tunnel."""
        if self.tunnel_left == 0 and self.open_left == 0:
            if self.travelled < self.sky_end:       # a tunnel here could cut through the coin trail
                return self._dress(chunk, False)
            self.tunnel_left, self.open_left = random.randint(*TUNNEL_CHUNKS), random.randint(*TUNNEL_GAP)
        tunnel = self.tunnel_left > 0
        if tunnel:
            self.tunnel_left -= 1
        else:
            self.open_left -= 1
        self._dress(chunk, tunnel)

    def _find_tunnel(self):
        """Near and far z of the bore; (1, 0) when there is none. Also moves the portal."""
        spans = [c.z for c in self.chunks if c.is_tunnel]
        self.tunnel = (min(spans), max(spans) + CHUNK_LEN) if spans else (1.0, 0.0)
        # Once the mouth has been recycled the "near" end is only a chunk seam behind us.
        self.portal.enabled = bool(spans) and self.tunnel[0] > -CHUNK_LEN
        self.portal.z = self.tunnel[0]

    def in_tunnel(self, z=0.0, margin=0.0):
        """Is `z` inside the bore, or within `margin` units before its mouth?"""
        near, far = self.tunnel
        return near < far and near - margin < z < far

    # --- flight -----------------------------------------------------------
    def start_flight(self, kind, speed):
        self.sky_duck = duck_margin(speed, FLIGHT_BOOST)
        speed *= FLIGHT_BOOST
        self.sky_gap = max(1.9, speed * .05)            # coins spread out, so they still arrive one by one
        self.sky_kind, self.sky_speed, self.sky_lane = kind, speed, 1
        self.sky_from = self.travelled
        self.sky_next = self.travelled + speed * .9
        self.sky_end = self.travelled + speed * (FLIGHT_TIME - 2)     # leaves room for speeding up and slowing down

    def _fill_sky(self):
        """Lay the coin trail just inside the spawn distance, swapping lane each group."""
        while self.sky_next < self.sky_end and self.sky_next - self.travelled < SPAWN_Z:
            z = self.sky_next - self.travelled
            share = (self.sky_next - self.sky_from) / (self.sky_speed * FLIGHT_TIME)
            height = JET_HEIGHT if self.sky_kind == 'jetpack' else KITE_TOP + (KITE_LOW - KITE_TOP) * share
            if self.in_tunnel(z + 3 * self.sky_gap, margin=self.sky_duck):
                height = min(height, LOW_FLIGHT)
            self.sky_lane = random.choice([l for l in range(3) if abs(l - self.sky_lane) == 1])
            self._coins(self.sky_lane, z, 7, height + .85, gap=self.sky_gap)
            self.sky_next += 7 * self.sky_gap + self.sky_speed * .6

    def end_flight(self):
        """Stop laying the trail: the flight is over, perhaps early."""
        self.sky_end = 0.0

    def landing_clear(self, lane, speed):
        """No obstacle front will arrive in this lane while the player drops."""
        return not any(i.lane == lane and -HALF_DEPTH < i.z < speed * 1.3 * i.speed
                       for i in self.active('train', 'moving', 'low', 'high'))

    def active(self, *kinds):
        return (i for kind in kinds for i in self.pool[kind] if i.enabled)

    def _take(self, kind, lane, z, y=0.0):
        for item in self.pool[kind]:
            if not item.enabled:
                item.position = (LANES[lane], y, z)
                item.lane, item.used, item.has_ramp, item.group = lane, False, False, None
                item.warned = False
                item.enabled = True
                return item
        return None                      # pool empty: skip, never allocate mid-run

    # --- level generation -------------------------------------------------
    def _coins(self, lane, z, count, height, arc_speed=None, gap=1.9):
        """A line, or a parabola matching the player's own jump trajectory."""
        group = {'left': count, 'missed': False}
        half = AIR_TIME / 2 * (arc_speed or 0)
        for i in range(count):
            offset, y = i * gap, height
            if arc_speed:
                offset = half * .85 * (2 * i / (count - 1) - 1)
                # y(t) = v0^2/2g - g*t^2/2, with t = distance from apex / speed
                y += JUMP_SPEED ** 2 / (2 * GRAVITY) - .5 * GRAVITY * (offset / arc_speed) ** 2
            coin = self._take('coin', lane, z + offset, y)
            if coin:
                coin.group = group
            else:
                group['left'] -= 1

    def _row(self, z, speed):
        """One row across all lanes. `safe_lane` moves at most one lane per row and
        never holds a train, so there is always a way through."""
        rng = random
        chain = self.roof_lane if rng.random() < .6 else None
        self.roof_lane = None
        if chain is None:
            free = [l for l in range(3) if abs(l - self.safe_lane) <= 1]
            self.safe_lane = rng.choice(free)
        self.rows += 1

        kind = rng.choice(('none', 'low', 'high', 'low', 'high'))
        if self.travelled < self.reserved[self.safe_lane]:
            kind = 'reserved'
        elif self.rows % 11 == 6:
            self._take(rng.choice(FLIGHTS), self.safe_lane, z + 6, 1.2)
        elif self.rows % 7 == 0:
            self._take(rng.choice(('magnet', 'boots')), self.safe_lane, z + 6, 1.1)
        elif kind == 'low':
            self._take('low', self.safe_lane, z + 10)
            self._coins(self.safe_lane, z + 10, 7, .8, speed)
        elif kind == 'high':
            self._take('high', self.safe_lane, z + 14)
            self._coins(self.safe_lane, z, 6, .5)
        else:
            self._coins(self.safe_lane, z, 8, .6)

        moving_used = False
        for lane in range(3):
            if lane == self.safe_lane or self.travelled < self.reserved[lane]:
                continue
            roll = rng.random()
            if lane == chain or roll < .5:
                train = self._take('train', lane, z)
                if train and lane != chain and rng.random() < .55:
                    train.has_ramp = bool(self._take('ramp', lane, z - RAMP_LEN))
                if train and (train.has_ramp or lane == chain):
                    self.roof_lane = lane
                    self._coins(lane, z + 3, 7, TRAIN_H + .6)
            elif roll < .72 and not moving_used and self.rows > 3:
                # Relative speed: this train covers 1.6 units for each unit the world
                # scrolls, so it must start 1.6x further out to ARRIVE with its row.
                moving_used = bool(self._take('moving', lane, z * ONCOMING))
                # Until it has come inside the spawn line it would drive through newly
                # spawned things: 1.6*z + length - 1.6*d < z  =>  d > (0.6*z + length)/1.6
                self.reserved[lane] = self.travelled + ((ONCOMING - 1) * z + TRAIN_LEN) / ONCOMING
            elif roll < .88:
                self._take(rng.choice(('low', 'high')), lane, z + rng.uniform(2, 12))
        # Rows a roof-runner may chain are close enough to clear with one jump.
        self.next_row = self.travelled + TRAIN_LEN + speed * (.45 if self.roof_lane is not None else .85)

    # --- per-frame --------------------------------------------------------
    def tick(self, dt, speed, pace=1.0):
        """Scroll everything toward -Z. Returns how many coin groups were broken.

        `pace` speeds up the scrolling only: new rows are still spaced for `speed`,
        because the player will be running again by the time they arrive.
        """
        self.velocity = speed * pace
        step = self.step = self.velocity * dt
        self.travelled += step
        for chunk in self.chunks:
            chunk.z -= step
            if chunk.z < -CHUNK_LEN - 10:
                chunk.z += CHUNK_LEN * CHUNKS
                self._next_chunk(chunk)
        self._find_tunnel()
        broken = 0
        for item in self.items:
            if not item.enabled:
                continue
            item.z -= step * item.speed
            if item.kind == 'coin' or item.kind in PICKUPS:
                item.rotation_y += 180 * dt
            if item.group and item.z < -max(1.5, step * .6) and not item.group['missed']:
                item.group['missed'] = True
                broken += 1
            if item.z + item.length < DESPAWN_Z:
                item.enabled = False
        if self.travelled >= self.next_row:
            self._row(SPAWN_Z, speed)
        self._fill_sky()
        return broken

    def ground_at(self, player):
        """Highest surface the player's feet can rest on, and the train it belongs to."""
        best, owner = 0.0, None
        for item in self.active('train', 'moving', 'ramp'):
            if (abs(player.x - item.x) < TRAIN_W / 2 + HALF_WIDTH and
                    item.z < HALF_DEPTH and item.z + item.length > -HALF_DEPTH):
                top = item.surface()
                if top > best and player.y >= top - STEP_UP:
                    best, owner = top, item
        return best, owner

    def clear_ahead(self, reach):
        """Remove every obstacle up to `reach`: the hoverboard's parting gift."""
        for item in self.active('train', 'moving', 'ramp', 'low', 'high'):
            if item.z < reach:
                item.enabled = False
        self.roof_lane = None

    def lane_blocked(self, lane, ahead=5.0):
        return any(i.lane == lane and i.z < ahead and i.z + i.length > -HALF_DEPTH
                   for i in self.active('train', 'moving', 'ramp'))

    def obstacle_hit(self, player, step):
        """Returns (item, 'front' | 'side' | 'barrier') or (None, None)."""
        box = player.aabb()
        for item in self.active('train', 'moving', 'ramp', 'low', 'high'):
            if item.used or not check_aabb(box, item.aabb()):
                continue
            if item.kind in ('low', 'high'):
                return item, 'barrier'
            if player.y >= item.surface() - STEP_UP:
                continue                                    # standing on it
            # If the near face was still in front of the player last frame, the
            # contact came along Z (head-on); otherwise it came along X (side-swipe).
            head_on = item.kind != 'ramp' and item.z + step * item.speed >= HALF_DEPTH
            return item, 'front' if head_on else 'side'
        return None, None

    def collect(self, player, dt):
        """Magnet pull and pickups. Returns (coins, finished_groups, powerup_kinds)."""
        coins, finished, powers = 0, 0, []
        px, py = player.x, player.y + player.height / 2
        reach = max(COIN_RADIUS, self.step * .55)       # a fast flight must not skip over coins
        pull_from = max(12, self.velocity * .35)        # and the magnet needs time to work
        for coin in self.active('coin'):
            if player.magnet_time > 0 and coin.z < pull_from:
                pull = 1 - math.exp(-10 * dt)
                coin.x += (px - coin.x) * pull
                coin.y += (py - coin.y) * pull
                coin.z += (0 - coin.z) * pull
            if (abs(coin.z) < reach and abs(coin.x - px) < COIN_RADIUS + HALF_WIDTH and
                    abs(coin.y - py) < player.height / 2 + COIN_RADIUS):
                coin.enabled = False
                coins += 1
                coin.group['left'] -= 1
                if coin.group['left'] == 0 and not coin.group['missed']:
                    finished += 1
        for item in self.active(*PICKUPS):
            if abs(item.z) < 1 and abs(item.x - px) < 1.1 and abs(item.y - py) < 1.6:
                item.enabled = False
                powers.append(item.kind)
        return coins, finished, powers
