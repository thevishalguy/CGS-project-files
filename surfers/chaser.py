"""The Lantern Warden and his clockwork hound."""
import math
import random

from ursina import Entity

from player import make_limb
from shapes import GLOW, GOLD, INK, MINT, PAPER, SKIN, STEEL, Builder, glow, prop, shadow

NEAR_Z, FAR_Z, VISIBLE_Z = -2.2, -12.0, -6.0
RECOVERY_SPEED = 1.0      # units the guard loses per second of clean running
CAPTURE_TIME = 1.3


class ChaserController(Entity):
    def __init__(self, sounds):
        super().__init__()
        self.sounds = sounds
        self.mood = random.Random()     # own stream, so barking never alters level seeds
        coat = '#34506a'
        man = Builder()
        man.tube((0, .5, 0), (0, 1.15, 0), .44, .27, coat, 'fabric', .08, 14, .8)       # long coat
        man.tube((0, 1.15, 0), (0, 1.72, 0), .27, .31, coat, 'fabric', .08, 14, .75)
        man.ball((0, 1.7, 0), (.34, .13, .24), coat, 'fabric')
        man.tube((0, 1.1, 0), (0, 1.18, 0), .295, .295, '#4a2f20', 'plain', .4, 14, .8)
        man.ball((0, 1.98, 0), (.17, .21, .18), SKIN)
        man.ball((0, 1.9, .13), (.13, .06, .07), PAPER)                                 # moustache
        man.tube((0, 2.09, 0), (0, 2.12, 0), .47, .44, INK, 'fabric', .1, 18)           # flat-brim hat
        man.tube((0, 2.12, 0), (0, 2.34, 0), .22, .2, INK, 'fabric', .1, 14)
        man.tube((0, 2.12, 0), (0, 2.17, 0), .228, .226, GOLD, 'plain', .6, 14)
        self.guard = prop(man.mesh(), parent=self, x=-.75)
        self.legs = [make_limb(self.guard, (x, .72, 0), .32, .3, .12, INK, INK, True) for x in (-.15, .15)]
        self.off_arm = make_limb(self.guard, (-.36, 1.66, 0), .33, .3, .1, coat, SKIN, False)[0]
        self.arm, hand = make_limb(self.guard, (.36, 1.66, 0), .33, .3, .1, coat, SKIN, False)
        lamp = Builder().tube((0, -.72, 0), (0, -.36, 0), .02, .02, STEEL, 'plain', .7, 6)
        lamp.tube((0, -.78, 0), (0, -.72, 0), .13, .08, GOLD, 'plain', .8)
        lamp.tube((0, -.98, 0), (0, -.78, 0), .09, .09, '#ffd98a', 'plain', GLOW)
        lamp.tube((0, -1.03, 0), (0, -.98, 0), .13, .13, GOLD, 'plain', .8)
        self.lamp = prop(lamp.mesh(), parent=hand)
        glow(self.lamp, '#ffc870', (1.5, 1.5), (0, -.88, -.12))
        dog = Builder()
        dog.ball((0, .56, .24), (.2, .23, .3), '#6b5a4c', 'panel', .55).ball((0, .56, -.22), (.17, .19, .3), '#6b5a4c', 'panel', .55)
        dog.tube((0, .62, .38), (0, .82, .6), .11, .1, INK, 'plain', .4)
        dog.ball((0, .86, .64), (.14, .14, .18), '#6b5a4c', 'panel', .55)
        dog.tube((0, .82, .74), (0, .79, .98), .085, .055, GOLD, 'plain', .8)
        for x in (-.09, .09):
            dog.tube((x, .95, .56), (x * 1.9, .9, .46), .06, .035, INK, 'plain', .3, 6)
            dog.ball((x * .8, .9, .79), (.025,) * 3, MINT, 'plain', GLOW, 6, 4)
        dog.tube((0, .64, -.46), (0, .86, -.72), .035, .015, GOLD, 'plain', .8, 6)
        dog.tube((-.24, .6, 0), (-.18, .6, 0), .1, .1, GOLD, 'plain', .8, 8)             # winding key
        self.dog = prop(dog.mesh(), parent=self, x=.8, z=.35)
        self.dog_legs = [prop(Builder().tube((0, 0, 0), (0, -.22, -.04), .06, .04, '#6b5a4c', 'plain', .5, 7)
                              .tube((0, -.22, -.04), (0, -.44, .02), .035, .03, INK, 'plain', .5, 7)
                              .ball((0, -.45, .05), (.05, .035, .08), INK).mesh(), parent=self.dog, x=x, y=.48, z=z)
                         for x, z in ((-.13, .32), (.13, -.32), (.13, .32), (-.13, -.32))]
        shadow(self, (1.3, 1.3), (-.75, .16, 0), box=False, strength=.8)
        shadow(self, (.9, 1.6), (.8, .16, .35), box=False, strength=.7)
        self.reset()

    def reset(self):
        self.position = (0, 0, NEAR_Z)
        self.stumbled = False       # already stumbled during this chase?
        self.capture_time = None
        self.stride = 0.0
        self.arm.rotation_x = 0
        self.dog.y = 0
        self.voice_wait = .5        # seconds until the hound's next sound
        self.close = True           # was it in earshot last frame?

    def on_stumble(self):
        """Snap close. Returns True when this stumble means capture."""
        caught = self.stumbled and self.z > VISIBLE_Z
        self.stumbled = True
        self.z = NEAR_Z
        self.voice_wait = .15       # it barks the moment it catches up
        return caught

    def start_capture(self):
        self.capture_time = 0.0
        self.z = max(self.z, NEAR_Z)
        self.sounds.play('growl', 1.1)
        self.voice_wait = .3

    def on_player_flight(self):
        """The quarry has left the ground: a baffled whine."""
        if self.z > VISIBLE_Z:
            self.sounds.play('whine')
            self.voice_wait = 1.4

    def _speak(self, dt):
        """Bark, growl or pant while near, louder the closer it is; howl when it loses the trail."""
        near = self.z > VISIBLE_Z
        if self.close and not near and self.capture_time is None:
            self.sounds.play('howl', self.mood.uniform(.94, 1.06))
        self.close = near
        self.voice_wait -= dt
        if not near or self.voice_wait > 0:
            return
        volume = 1 - .6 * (NEAR_Z - min(self.z, NEAR_Z)) / (NEAR_Z - VISIBLE_Z)
        if self.capture_time is not None:
            name, wait = self.mood.choice(('woof', 'yap')), (.2, .32)
        else:
            name = self.mood.choice(('woof', 'woof', 'yap', 'yap', 'growl', 'pant'))
            wait = {'growl': (1.2, 1.7), 'pant': (.7, 1.0)}.get(name, (.26, .9))    # barks come in bursts
        self.sounds.play(name, self.mood.uniform(.92, 1.1), volume)
        self.voice_wait = self.mood.uniform(*wait)

    def tick(self, dt, player):
        """Follow the player. Returns True once a capture animation has finished."""
        self.stride += dt * 15
        self.x += (player.x - self.x) * (1 - math.exp(-7 * dt))
        self.y += (player.ground - self.y) * (1 - math.exp(-9 * dt))     # stays on the ground when Pip flies
        self._speak(dt)
        swing = math.sin(self.stride) * 40
        for i, (hip, knee) in enumerate(self.legs):
            sign = 1 if i else -1
            hip.rotation_x = -swing * sign
            knee.rotation_x = 20 + 50 * max(0, math.cos(self.stride) * sign)
        for i, leg in enumerate(self.dog_legs):
            leg.rotation_x = swing if i % 2 else -swing
        self.off_arm.rotation_x = swing

        if self.capture_time is not None:
            self.capture_time += dt
            self.z += (-.7 - self.z) * (1 - math.exp(-6 * dt))
            self.arm.rotation_x = -110 * min(1, self.capture_time * 3)
            self.dog.y = abs(math.sin(self.capture_time * 9)) * .6
            return self.capture_time >= CAPTURE_TIME

        # Proximity recovery: a constant drift back, clamped out of sight.
        # -2.2 -> -6.0 takes 3.8 s; after that a new stumble is a "first" one again.
        self.z = max(FAR_Z, self.z - RECOVERY_SPEED * dt)
        if self.z <= VISIBLE_Z:
            self.stumbled = False
        self.arm.rotation_x = -swing * .7
        return False
