"""Skill popups and the combo multiplier."""
import math

from ursina import Entity, Text, camera
from ursina.shaders.unlit_shader import unlit_shader

from shapes import GOLD, INK, MINT, PAPER, col

TRICKS = {'CLOSE CALL!': (50, '#ffab85'), 'ROOFTOP RUNNER!': (100, MINT), 'SMOOTH!': (30, PAPER),
          'FRESH!': (200, GOLD), 'UNSTOPPABLE!': (200, GOLD)}
LIFE = 1.1


class FeedbackSystem:
    def __init__(self):
        self.pool = [Text(parent=camera.ui, text=' ', origin=(0, 0), z=-1, enabled=False) for _ in range(4)]
        for text in self.pool:                 # dark plate keeps text readable on any scenery
            text.plate = Entity(parent=text, model='quad', color=col(INK), z=.1, shader=unlit_shader)
        self.reset()

    def reset(self):
        self.combo = self.coin_streak = self.next = 0
        for text in self.pool:
            text.enabled, text.age = False, LIFE

    @property
    def multiplier(self):
        return 1 + (self.combo >= 3) + (self.combo >= 8)

    def trick(self, name):
        """Show a popup and return its score bonus."""
        points, tint = TRICKS[name]
        self.combo += 1
        self.show(f'{name}  +{points}', tint)
        return points

    def coins_completed(self):
        self.coin_streak += 1
        return self.trick('FRESH!' if self.coin_streak == 1 else 'UNSTOPPABLE!')

    def show(self, message, tint=PAPER):
        text = self.pool[self.next]
        self.next = (self.next + 1) % len(self.pool)
        text.text, text.color = message, col(tint)
        text.scale = 1
        text.plate.scale = (text.width + .03, .042)
        text.age, text.enabled = 0.0, True
        # Stack popups that are alive at the same moment.
        text.base_y = .455 - .058 * sum(t.enabled and t is not text for t in self.pool)

    def tick(self, dt):
        for text in self.pool:
            if not text.enabled:
                continue
            text.age += dt
            t = text.age / LIFE
            # Damped cosine: 0 -> overshoots past 1 -> settles, which reads as a "punch".
            text.scale = 1.35 * (1 - math.exp(-9 * t) * math.cos(14 * t))
            text.y = text.base_y
            text.alpha = text.plate.alpha = min(1, (1 - t) * 4)
            text.enabled = t < 1
