"""Dusk Freight - run with:  python main.py"""
import random

from ursina import Entity, Ursina, application, camera, scene, time, window
from ursina.shaders.unlit_shader import unlit_shader

from chaser import ChaserController
from feedback import FeedbackSystem
from player import HALF_DEPTH, PlayerController
from shapes import HAZE, MINT, col, sky_texture
from sounds import Sounds
from spawner import FLIGHTS, TRAIN_H, TUNNEL_CEILING, WorldPooler, duck_margin
from ui import POWER_TIME, GameUI, use_bold_font

START_SPEED, MAX_SPEED, ACCELERATION = 14.0, 32.0, 0.22
CLOSE_CALL = 1.5          # units between the player's front and the train
CLOSE_CALL_SETTLE = 0.18  # the dodge must survive this long to count
SMOOTH_WINDOW = 0.35      # roll started at most this long before the barrier
STUMBLE_GRACE = 0.6
DOUBLE_TAP = 0.35         # seconds between SPACE presses that call the hoverboard
BOARD_CLEAR = 45          # obstacles this near vanish when the board takes a hit
CAMERA = (0, 5.2, -9.6)
TUNNEL_CAMERA = 7.6       # keeps the camera under the tunnel crown


class GameManager(Entity):
    def __init__(self):
        super().__init__()
        window.color = col(HAZE)
        camera.position, camera.rotation_x, camera.fov = CAMERA, 15, 70
        camera.clip_plane_far = 320
        Entity(parent=camera, model='quad', texture=sky_texture(), z=300, y=128, scale=(1000, 400),
               shader=unlit_shader)
        self.sounds = Sounds()
        self.step_pitch = random.Random()       # own stream, so sound never alters level seeds
        self.world, self.player, self.chaser = WorldPooler(), PlayerController(), ChaserController(self.sounds)
        self.feedback, self.ui = FeedbackSystem(), GameUI()
        self.best = 0
        self.reset()
        # Send every pooled model to the GPU now, not on first sight in mid-run.
        scene.prepareScene(application.base.win.getGsg())
        self.mode = 'start'

    def reset(self):
        """Return every system to its opening state; nothing is destroyed or created."""
        for system in (self.world, self.player, self.chaser, self.feedback):
            system.reset()
        self.speed = START_SPEED
        self.score, self.coins = 0.0, 0
        self.grace = self.shake = 0.0
        self.close_call = None      # seconds left before a pending dodge pays out
        self.takeoff = None         # train the current jump started from
        self.surface = None         # train currently underfoot
        self.clock, self.last_space = 0.0, -1.0
        self.coin_pitch = 0.0       # climbs while coins keep coming
        self.chuff = 0.0            # seconds until the Steam Pack's next puff
        camera.position = CAMERA
        self._light_scene()

    def start_run(self):
        self.reset()
        self.mode = 'play'
        self.ui.show('play')

    # --- input ------------------------------------------------------------
    def input(self, key):
        if key == 'm':
            self.sounds.muted = not self.sounds.muted
        elif self.mode == 'start' and key in ('space', 'enter'):
            self.start_run()
        elif self.mode == 'over' and key == 'r':
            self.start_run()
        elif self.mode == 'play':
            if key in ('a', 'left arrow'):
                self.switch_lane(-1)
            elif key in ('d', 'right arrow'):
                self.switch_lane(1)
            elif key in ('w', 'up arrow', 'space'):
                # A quick second SPACE calls the board; the first one has already jumped.
                double = key == 'space' and self.clock - self.last_space <= DOUBLE_TAP
                if key == 'space':
                    self.last_space = -1.0 if double else self.clock
                if double and self.player.ride_board():
                    self.sounds.play('board')
                    self.feedback.show('HOVERBOARD!', MINT)
                elif self.player.jump():
                    self.takeoff = self.surface
                    self.sounds.play('flap' if self.player.flight else 'jump')
            elif key in ('s', 'down arrow'):
                self.player.roll()
                self.sounds.play('roll')

    def switch_lane(self, step):
        lane = self.player.lane
        if not self.player.change_lane(step):
            return
        self.sounds.play('lane')
        if self.player.y < TRAIN_H - .6 and any(
                t.lane == lane and not t.has_ramp and 0 < t.z - HALF_DEPTH <= CLOSE_CALL
                for t in self.world.active('train', 'moving')):
            self.close_call = CLOSE_CALL_SETTLE

    # --- frame ------------------------------------------------------------
    def update(self):
        # Clamp long frames so nothing can tunnel through a thin barrier.
        self.tick(min(time.dt, 1 / 30))

    def tick(self, dt):
        if self.mode == 'play':
            self._tick_run(dt)
        elif self.mode == 'caught':
            if self.chaser.tick(dt, self.player):
                self.mode = 'over'
                self.best = max(self.best, int(self.score))
                self.ui.show_game_over(int(self.score), self.coins, self.best)
        self.feedback.tick(dt)
        self._tick_camera(dt)

    def _tick_run(self, dt):
        player, world, feedback = self.player, self.world, self.feedback
        self.clock += dt
        self.speed = min(MAX_SPEED, self.speed + ACCELERATION * dt)
        self.grace = max(0, self.grace - dt)
        step = self.speed * player.pace * dt
        if world.tick(dt, self.speed, player.pace) and not player.flight:     # ground coins don't count from the air
            feedback.coin_streak = 0
        ground, self.surface = world.ground_at(player)
        stride = int(player.stride / 3.1416)
        # Duck early: the crown must be cleared before the tunnel mouth arrives.
        ceiling = TUNNEL_CEILING if world.in_tunnel(margin=duck_margin(self.speed, player.pace)) else None
        if player.tick(dt, ground, ceiling, world.landing_clear(player.lane, self.speed)):
            self._landed()
        if int(player.stride / 3.1416) != stride and player.grounded and not player.rolling and player.board_time <= 0:
            self.sounds.play('step', self.step_pitch.uniform(.85, 1.15))
        for train in world.active('moving'):
            if not train.warned and train.z < 60:
                train.warned = True
                if not player.flight:
                    self.sounds.play('horn')
        if player.flight == 'jetpack':
            self.chuff -= dt
            if self.chuff <= 0:
                self.chuff = .17
                self.sounds.play('chuff', self.step_pitch.uniform(.9, 1.1))
        if not player.flight:                   # airborne riders are clear of everything
            world.end_flight()
            self._check_obstacles(step)
        if self.mode != 'play':
            return
        self._check_tricks(dt)

        coins, finished, powers = world.collect(player, dt)
        self.coins += coins
        self.coin_pitch = min(1, self.coin_pitch + .06 * coins) if coins else max(0, self.coin_pitch - dt * .5)
        if coins:
            self.sounds.play('coin', 1 + self.coin_pitch * .5)
        self.score += (step + coins * 5) * feedback.multiplier
        for _ in range(finished):
            self.score += feedback.coins_completed()
            self.sounds.play('trick', 1.2)
        for kind in powers:
            if kind in FLIGHTS:
                player.fly(kind)
                world.start_flight(kind, self.speed)
                self.chaser.on_player_flight()
                self.takeoff = self.close_call = None
                self.sounds.play('takeoff')
                self.feedback.show('STEAM PACK!' if kind == 'jetpack' else 'PARCEL KITE!', MINT)
            else:
                setattr(player, f'{kind}_time', POWER_TIME)
                self.sounds.play('power')
        self.chaser.tick(dt, player)
        self.ui.refresh(int(self.score), self.coins, feedback.multiplier, player)

    def _trick(self, name):
        self.score += self.feedback.trick(name)
        self.sounds.play('trick')

    def _landed(self):
        self.sounds.play('land')
        roofs = ('train', 'moving')
        if (self.takeoff and self.surface and self.takeoff is not self.surface and
                self.takeoff.kind in roofs and self.surface.kind in roofs):
            self._trick('ROOFTOP RUNNER!')
        self.takeoff = None

    def _check_obstacles(self, step):
        item, how = self.world.obstacle_hit(self.player, step)
        if item is None or (how == 'side' and self.grace > 0):
            return
        if self.player.board_time > 0:          # the board takes any one hit for the player
            self.player.drop_board()
            self.world.clear_ahead(BOARD_CLEAR)
            self.close_call, self.shake = None, .35
            self.sounds.play('break')
            self.feedback.show('BOARD LOST!', MINT)
            return
        if how == 'front':
            self.sounds.play('crash')
            self._capture()
            return
        if how == 'barrier':
            item.used = True                    # one barrier can only trip once
            if self.grace > 0:
                return
        self._stumble(how)

    def _stumble(self, how):
        self.sounds.play('stumble')
        self.close_call = None
        self.feedback.combo = self.feedback.coin_streak = 0
        self.grace, self.shake = STUMBLE_GRACE, .45
        # Bounce to the previous lane, unless a barrier bounce would end inside a train.
        if how == 'side' or not self.world.lane_blocked(self.player.prev_lane):
            self.player.bounce_back()
        if self.chaser.on_stumble():
            self._capture()

    def _capture(self):
        self.mode, self.shake = 'caught', .7
        self.player.body.rotation_x = -20
        self.chaser.start_capture()

    def _check_tricks(self, dt):
        if self.close_call is not None:
            self.close_call -= dt
            if self.close_call <= 0:
                self.close_call = None
                self._trick('CLOSE CALL!')
        for bar in self.world.active('high'):
            if not bar.used and bar.z + bar.length < -HALF_DEPTH:
                bar.used = True                 # passed; judge it exactly once
                if (self.player.rolling and self.player.roll_age <= SMOOTH_WINDOW + .7 / self.speed
                        and abs(self.player.x - bar.x) < 1.2):
                    self._trick('SMOOTH!')

    def _tick_camera(self, dt):
        self.shake = max(0, self.shake - dt)
        jolt = self.shake * .5
        camera.x = self.player.x * .55 + random.uniform(-jolt, jolt)
        target = CAMERA[1] + self.player.y * .75
        if self.world.in_tunnel(-10, margin=duck_margin(self.speed, self.player.pace) + 10):     # the camera trails Pip by 9.6
            target = min(target, TUNNEL_CAMERA)
        camera.y += (target - camera.y) * min(1, 7 * dt) + random.uniform(-jolt, jolt) * .4
        self._light_scene()

    def _light_scene(self):
        """Per-frame inputs every lit model inherits from the scene root."""
        scene.setShaderInput('camera_world_position', camera.world_position)
        scene.setShaderInput('tunnel', *self.world.tunnel)


if __name__ == '__main__':
    use_bold_font()
    app = Ursina(title='Dusk Freight', borderless=False, size=(1280, 720), vsync=True,
                 development_mode=False, editor_ui_enabled=False)
    game = GameManager()
    app.run()
