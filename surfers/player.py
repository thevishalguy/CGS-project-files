"""Pip the courier: lane movement, jump physics, rolling and the state machine."""
import math
from enum import Enum

from ursina import Entity

from shapes import GLOW, GOLD, INK, MINT, PAPER, RUST, SKIN, STEEL, TEAL, WOOD, Builder, glow, prop, shadow

LANES = (-2.5, 0, 2.5)
LANE_LERP = 18.0      # higher = snappier lane change
GRAVITY = 42.0
JUMP_SPEED = 14.8     # apex = v^2 / 2g = 2.6 units: over barriers, below train roofs
BOOTS_SPEED = 20.5    # apex = 5.0 units: high enough to land on a roof from the ground
SLAM_SPEED = -30.0
ROLL_TIME = 0.6
STAND_HEIGHT, ROLL_HEIGHT = 1.7, 0.75
HALF_WIDTH, HALF_DEPTH = 0.3, 0.35
STEP_UP = 0.6         # feet this far below a surface still count as standing on it
BOARD_TIME, BOARD_RECHARGE = 30.0, 12.0
FLIGHT_TIME = 16.0
FLIGHT_BOOST = 5.0                        # top flying speed, as a multiple of the running speed
BOOST_IN, BOOST_OUT, BAIL_OUT = 1.5, .8, .12   # seconds to reach it, to slow for landing, to stop when bailing out
CLIMB = 8.0                               # higher = snappier takeoff
JET_HEIGHT = 8.0                          # Steam Pack: high and level
KITE_TOP, KITE_LOW, KITE_FLAP = 6.6, 4.0, 1.5   # Parcel Kite: sinks slowly, JUMP flaps it up
LOW_FLIGHT = 4.2                          # inside tunnels: just above the train roofs
AIR_TIME = 2 * JUMP_SPEED / GRAVITY


class PlayerState(Enum):
    RUNNING = 'Running'
    JUMPING = 'Jumping'
    ROLLING = 'Rolling'
    FALLING = 'Falling'
    FLYING = 'Flying'


def make_limb(parent, pos, upper, lower, radius, tint, end_tint, foot):
    """Two jointed segments. Returns (hip or shoulder, knee or elbow)."""
    top = prop(Builder().tube((0, 0, 0), (0, -upper, 0), radius, radius * .8, tint, 'fabric')
               .ball((0, 0, 0), (radius,) * 3, tint, 'fabric').mesh(), parent=parent, position=pos)
    part = (Builder().ball((0, 0, 0), (radius * .82,) * 3, tint, 'fabric')
            .tube((0, 0, 0), (0, -lower, 0), radius * .78, radius * .6, tint, 'fabric'))
    if foot:
        part.ball((0, -lower - .02, .06), (radius * .85, .075, .17), end_tint, 'plain', .3)
        part.box((0, -lower - .08, .06), (radius * 1.5, .035, .32), INK)
    else:
        part.ball((0, -lower - .04, 0), (radius * .75, .09, radius * .75), end_tint)
    return top, prop(part.mesh(), parent=top, y=-upper)


def steam_pack():
    """Twin brass boilers with a gauge and flared nozzles."""
    b = Builder()
    for x in (-.33, .33):
        b.tube((x, -.28, 0), (x, .24, 0), .13, .13, GOLD, 'panel', .8, 14).ball((x, .24, 0), (.13, .12, .13), GOLD, 'plain', .85)
        b.tube((x, -.46, 0), (x, -.28, 0), .15, .07, STEEL, 'plain', .7, 12)
        b.tube((x, -.48, 0), (x, -.46, 0), .12, .12, '#ffb35c', 'plain', GLOW, 12)
        for y in (-.16, .12):
            b.tube((x, y, 0), (x, y + .05, 0), .14, .14, RUST, 'plain', .5, 14)
    b.tube((-.33, .3, 0), (.33, .3, 0), .035, .035, STEEL, 'plain', .8, 8)
    b.tube((0, .3, -.06), (0, .3, .02), .09, .09, PAPER, 'plain', .4, 12)
    return b.mesh()


def parcel_kite():
    """Patchwork canvas wing on a bent-wood frame."""
    b, tip, nose = Builder(), 1.75, .75
    ribs = [(-tip, .12, -.55), (-.85, .3, -.5), (0, .36, -.62), (.85, .3, -.5), (tip, .12, -.55)]
    front = [(-tip, .12, -.45), (-.85, .34, .3), (0, .42, nose), (.85, .34, .3), (tip, .12, -.45)]
    for i in range(4):
        quad = [ribs[i], ribs[i + 1], front[i + 1], front[i]]
        for n in ((0, 1, -.1), (0, -1, -.1)):                  # canvas is seen from both sides
            b.face(quad, n, (RUST, PAPER)[i % 2], 'fabric', .15)
    for line in (ribs, front):
        for p, q in zip(line, line[1:]):
            b.tube(p, q, .03, .03, WOOD, 'plain', .3, 6)
    for x in (-.3, .3):
        b.tube((x, -.3, 0), (x * .6, .36, .1), .02, .02, INK, 'plain', .2, 5)
    b.tube((-.42, -.3, 0), (.42, -.3, 0), .035, .035, WOOD, 'plain', .4, 8)
    return b.mesh()


class PlayerController(Entity):
    def __init__(self):
        super().__init__()
        body = Builder()
        body.tube((0, .74, 0), (0, 1.3, 0), .37, .17, RUST, 'fabric', .05, 14, .78)      # poncho
        body.tube((0, .71, 0), (0, .78, 0), .385, .365, GOLD, 'fabric', .05, 14, .78)
        body.tube((0, .56, 0), (0, .8, 0), .2, .21, INK, 'fabric', .05, 10, .75)
        body.tube((0, 1.26, 0), (0, 1.36, 0), .19, .15, PAPER, 'fabric', .05, 12)        # scarf
        body.ball((0, 1.5, .01), (.165, .19, .18), SKIN)
        body.ball((-.165, 1.49, 0), (.03, .05, .04), SKIN).ball((.165, 1.49, 0), (.03, .05, .04), SKIN)
        body.ball((0, 1.59, -.01), (.19, .15, .2), TEAL, 'fabric')                       # knitted cap
        body.tube((0, 1.53, -.01), (0, 1.6, -.01), .195, .195, PAPER, 'fabric', .05, 12)
        body.ball((0, 1.76, -.01), (.055, .055, .055), GOLD, 'fabric')
        body.box((0, 1.05, -.36), (.48, .5, .26), '#c79a68', 'cardboard', .08)           # the parcel
        for x in (-.17, .17):
            body.box((x, 1.06, -.2), (.05, .52, .1), '#5b3a26')
        self.body = prop(body.mesh(), parent=self)
        self.legs = [make_limb(self.body, (x, .62, 0), .29, .25, .095, INK, WOOD, True) for x in (-.12, .12)]
        self.arms = [make_limb(self.body, (x, 1.2, 0), .25, .22, .075, RUST, SKIN, False) for x in (.29, -.29)]
        self.boots = [prop(Builder().tube((0, -.2, 0), (0, -.02, 0), .11, .12, MINT, 'fabric', .5)
                           .ball((0, -.25, .06), (.1, .08, .19), MINT, 'plain', .5)
                           .tube((0, -.34, .05), (0, -.29, .05), .08, .08, GOLD, 'plain', .8).mesh(), parent=knee)
                      for _, knee in self.legs]
        board = Builder().box((0, 0, 0), (.52, .07, 1.35), WOOD, 'planks', .35)
        for z in (-.7, .7):                                                                # upswept ends
            board.tube((-.26, .05, z), (.26, .05, z), .13, .13, WOOD, 'plain', .35, 12)
        for x in (-.27, .27):
            board.tube((x, 0, -.82), (x, 0, .82), .035, .035, GOLD, 'plain', .85)
        for z in (-.45, .45):
            board.tube((0, -.14, z), (0, -.02, z), .17, .13, STEEL, 'panel', .7, 12)
            board.tube((0, -.17, z), (0, -.14, z), .13, .13, MINT, 'plain', GLOW, 12)
        self.board = prop(board.mesh(), parent=self, y=.24)
        glow(self.board, MINT, (1.9, 2.8), (0, -.2, 0), flat=True)
        self.shadow = shadow(self, (1.1, 1.1), box=False, strength=.8)
        self.pack = prop(steam_pack(), parent=self.body, position=(0, 1.08, -.4))
        for x in (-.33, .33):
            glow(self.pack, '#ffb35c', (.6, .8), (x, -.62, 0))
        self.puffs = [glow(self, '#fff4e4', (1, 1), (0, 0, 0)) for _ in range(8)]
        self.kite = prop(parcel_kite(), parent=self, y=1.95)
        self.reset()

    def reset(self):
        self.lane = self.prev_lane = 1
        self.position = (0, 0, 0)
        self.vy = self.roll_timer = self.roll_age = self.stride = 0.0
        self.state = PlayerState.RUNNING
        self.boots_time = self.magnet_time = self.board_time = self.board_wait = 0.0
        self.ground = 0.0
        self.flight, self.flight_time, self.flight_height = None, 0.0, 0.0
        self.pace = 1.0                  # multiplies the run speed; above 1 only in flight
        self._show_flight()
        self.board.enabled = False
        for boot in self.boots:
            boot.enabled = False
        self.body.rotation = (0, 0, 0)
        self.body.scale_y, self.body.y = 1, 0

    @property
    def grounded(self):
        return self.state in (PlayerState.RUNNING, PlayerState.ROLLING)

    @property
    def rolling(self):
        return self.roll_timer > 0

    @property
    def height(self):
        return ROLL_HEIGHT if self.rolling else STAND_HEIGHT

    def aabb(self):
        """(min_x, max_x, min_y, max_y, min_z, max_z)"""
        return (self.x - HALF_WIDTH, self.x + HALF_WIDTH, self.y, self.y + self.height,
                -HALF_DEPTH, HALF_DEPTH)

    def change_lane(self, step):
        lane = max(0, min(2, self.lane + step))
        if lane == self.lane:
            return False
        self.prev_lane, self.lane = self.lane, lane
        return True

    def bounce_back(self):
        self.lane, self.prev_lane = self.prev_lane, self.lane

    def _show_flight(self):
        self.pack.enabled = self.flight == 'jetpack'
        self.kite.enabled = self.flight == 'glider'
        for puff in self.puffs:
            puff.enabled = self.pack.enabled

    def fly(self, kind):
        """Take off with the 'jetpack' or the 'glider'."""
        self.flight, self.flight_time = kind, FLIGHT_TIME
        self.flight_height = JET_HEIGHT if kind == 'jetpack' else KITE_TOP
        self.state, self.vy, self.roll_timer = PlayerState.FLYING, 0.0, 0.0
        self._show_flight()

    def end_flight(self):
        self.flight, self.flight_time, self.state = None, 0.0, PlayerState.FALLING
        self._show_flight()

    def jump(self):
        if self.flight == 'glider':
            self.flight_height = min(KITE_TOP, self.flight_height + KITE_FLAP)
            return True
        if not self.grounded:
            return False
        self.roll_timer = 0
        self.vy = BOOTS_SPEED if self.boots_time > 0 else JUMP_SPEED
        self.state = PlayerState.JUMPING
        return True

    def ride_board(self):
        """Pop the hoverboard out, unless it is in use or recharging."""
        if self.flight or self.board_time > 0 or self.board_wait > 0:
            return False
        self.board_time, self.board.enabled = BOARD_TIME, True
        return True

    def drop_board(self):
        self.board_time, self.board_wait, self.board.enabled = 0.0, BOARD_RECHARGE, False

    def roll(self):
        if self.flight:
            self.end_flight()             # bail out: the slam below starts the dive
        self.roll_timer, self.roll_age = ROLL_TIME, 0.0
        if self.grounded:
            self.state = PlayerState.ROLLING
        else:
            self.vy = SLAM_SPEED          # mid-air: fast-fall slam, roll on landing
            self.state = PlayerState.FALLING

    def tick(self, dt, ground, ceiling=None, can_land=True):
        """Advance physics. `ground` is the surface height below. True on landing.

        `ceiling` is the highest the feet may go (in tunnels). A finished flight holds
        its height until `can_land`, so nobody is dropped in front of a train.
        """
        # Lane interpolation: move a fraction of the remaining distance each frame.
        # 1 - e^(-k*dt) makes the curve identical at 30, 60 or 144 FPS.
        self.x += (LANES[self.lane] - self.x) * (1 - math.exp(-LANE_LERP * dt))

        self.boots_time = max(0, self.boots_time - dt)
        self.magnet_time = max(0, self.magnet_time - dt)
        for boot in self.boots:
            boot.enabled = self.boots_time > 0
        self.board_wait = max(0, self.board_wait - dt)
        self.board.enabled = self.board_time > 0 and not self.flight
        if self.board_time > 0 and not self.flight:       # the board waits out a flight
            self.board_time -= dt
            if self.board_time <= 0:
                self.drop_board()
        self.ground = ground
        self.roll_timer = max(0, self.roll_timer - dt)
        self.roll_age += dt

        # Back to running pace before touchdown, so landings are no harder than a jump.
        if self.flight and self.flight_time > BOOST_OUT + .2:
            self.pace = min(FLIGHT_BOOST, self.pace + (FLIGHT_BOOST - 1) / BOOST_IN * dt)
        else:
            slowing = BOOST_OUT if self.flight else BAIL_OUT
            self.pace = max(1.0, self.pace - (FLIGHT_BOOST - 1) / slowing * dt)

        landed = False
        if self.grounded and self.y > ground + STEP_UP:
            self.state, self.vy = PlayerState.FALLING, 0.0     # ran off a roof
        if self.flight:
            self.flight_time = max(0, self.flight_time - dt)
            if self.flight == 'glider':
                self.flight_height = max(KITE_LOW, self.flight_height - (KITE_TOP - KITE_LOW) / FLIGHT_TIME * dt)
            height = self.flight_height if ceiling is None else min(self.flight_height, LOW_FLIGHT)
            self.y += (height - self.y) * (1 - math.exp(-CLIMB * dt))
            if self.flight_time == 0 and can_land:
                self.end_flight()
        elif self.grounded:
            self.y = ground                                    # also follows ramps up
        else:
            self.y += self.vy * dt - .5 * GRAVITY * dt * dt    # exact for constant gravity
            self.vy -= GRAVITY * dt
            if ceiling is not None and self.y > ceiling:
                self.y, self.vy = ceiling, min(0, self.vy)
            if self.vy < 0:
                self.state = PlayerState.FALLING
                if self.y <= ground:
                    self.y, self.vy, landed = ground, 0.0, True
        if self.grounded or landed:
            self.state = PlayerState.ROLLING if self.rolling else PlayerState.RUNNING
        self._animate(dt)
        return landed

    def _animate(self, dt):
        self.stride += dt * 13
        lean = (LANES[self.lane] - self.x) * 9
        riding, squash = self.board.enabled, self.rolling
        for i, ((hip, knee), (shoulder, elbow)) in enumerate(zip(self.legs, self.arms)):
            sign = 1 if i else -1
            swing = math.sin(self.stride) * sign
            if riding:                       # planted sideways, arms out for balance
                pose = (sign * 24, 26, sign * 14, -18)
                shoulder.rotation_z = -sign * (58 + 8 * math.sin(self.stride * .4))
            elif self.flight == 'glider':    # hanging from the bar
                pose = (18 + swing * 6, 22, -176, -6)
                shoulder.rotation_z = 0
            elif self.flight:                # leaning into the thrust, legs trailing
                pose = (16 + swing * 5, 26, -30, -70)
                shoulder.rotation_z = -sign * 28
            elif not self.grounded:
                pose = (-58 if i else 24, 74, -120 if i else 40, -50)
                shoulder.rotation_z = -sign * 20
            else:                            # the knee folds only while the leg swings forward
                pose = (-swing * 50 - 8, 22 + 62 * max(0, math.cos(self.stride) * sign), swing * 46, -78)
                shoulder.rotation_z = -sign * 9
            hip.rotation_x, knee.rotation_x, shoulder.rotation_x, elbow.rotation_x = pose
        self.body.rotation_z = lean
        self.body.rotation_y = 62 if riding else 0
        self.body.scale_y = .5 if squash else 1
        bob = abs(math.sin(self.stride)) * .06 if self.grounded and not squash else 0
        if riding:
            hover = .24 + math.sin(self.stride * .35) * .04
            self.board.y, self.board.rotation_z = hover, lean * 1.6
            self.board.rotation_x = 0 if self.grounded else -14
            bob = hover + .06
        self.body.y = bob
        self.body.rotation_x = 24 if squash else 0 if riding else 30 if self.flight == 'jetpack' else 7
        self.kite.rotation = (-8 + math.sin(self.stride * .22) * 4, 0, lean * 1.8)
        if self.flight == 'jetpack':
            for i, puff in enumerate(self.puffs):               # steam trailing down and back
                age = (self.stride * .16 + i / len(self.puffs)) % 1
                puff.position = ((-.33 if i % 2 else .33) * (1 + age), .45 - age * 2.2, -.9 - age * 1.6)
                puff.scale = .35 + age * 1.3
                puff.alpha = .55 * (1 - age)
        self.shadow.y = self.ground - self.y + .16       # stays on the surface during a jump
