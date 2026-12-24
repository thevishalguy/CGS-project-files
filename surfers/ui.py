"""HUD and screens: a locomotive instrument plate and a kraft-paper waybill."""
from pathlib import Path

from ursina import Entity, Text, application, camera, color
from ursina.shaders.unlit_shader import unlit_shader

from player import BOARD_RECHARGE, BOARD_TIME, FLIGHT_TIME
from shapes import GOLD, INK, MINT, PAPER, PLUM, RUST, STEEL, TEAL, coin_icon, col, paper_texture, plate_texture

POWER_TIME = 20.0          # Coin Magnet and Spring Boots, in seconds


def use_bold_font():
    """Prefer the bold Windows UI face; Ursina's bundled font is the fallback."""
    fonts = Path('C:/Windows/Fonts')
    if (fonts / 'segoeuib.ttf').exists():
        application.fonts_folder = fonts
        Text.default_font = 'segoeuib.ttf'


def _box(parent, tint, pos, size, z=0.0, origin=(0, 0), alpha=1.0):
    return Entity(parent=parent, model='quad', color=col(tint, alpha=alpha), position=(*pos, z),
                  scale=size, origin=origin, shader=unlit_shader)


def _image(parent, texture, pos, size, z=0.0):
    return Entity(parent=parent, model='quad', texture=texture, color=color.white, position=(*pos, z),
                  scale=size, shader=unlit_shader)


def _label(parent, text, pos, scale=1.0, tint=INK, origin=(0, 0)):
    return Text(parent=parent, text=text, position=(*pos, -.1), scale=scale, color=col(tint), origin=origin)


class GameUI:
    def __init__(self):
        self.hud = Entity(parent=camera.ui)
        # Plate is 1000 x 160 px at 0.001 units per px; windows are pixel x-ranges.
        strip = Entity(parent=self.hud, y=-.435, scale=.8)
        _image(strip, plate_texture((1000, 160), ((60, 300), (340, 700), (740, 940))), (0, 0), (1.0, .16), .01)
        _image(strip, coin_icon(), (-.395, -.011), (.056, .056))
        self.coins = _label(strip, '0', (-.29, -.011), 1.9, '#ffe2a6')
        self.score = _label(strip, '000000', (.02, -.011), 2.4, PAPER)
        self.rate = _label(strip, '1x', (.34, -.011), 2.2, MINT)
        for x, caption in ((-.32, 'COINS'), (.02, 'SCORE'), (.34, 'RATE')):
            _label(strip, caption, (x, .053), .65, PAPER)

        self.powers = {}
        rows = (('magnet', 'COIN MAGNET', RUST), ('boots', 'SPRING BOOTS', TEAL), ('board', 'HOVERBOARD', '#3f9a78'),
                ('jetpack', 'STEAM PACK', '#b07a2a'), ('glider', 'PARCEL KITE', '#8c5a78'))
        for kind, name, tint in rows:
            row = Entity(parent=self.hud, x=-.65, enabled=False)
            _box(row, GOLD, (0, 0), (.372, .046), .03)
            _box(row, INK, (0, 0), (.364, .038), .02)
            bar = _box(row, tint, (-.178, 0), (.356, .03), .01, origin=(-.5, 0))
            self.powers[kind] = (row, bar, _label(row, name, (0, 0), .7, PAPER), name, tint)

        paper = paper_texture((1000, 660), 180)
        self.start = self._card(paper, 'DUSK FREIGHT', 'One parcel. One rail yard. One very cross Warden.', (
            'A / D  or  LEFT / RIGHT      change lane', 'W / UP / SPACE      jump, or flap the kite',
            'S / DOWN      roll, slam, or end a flight', 'SPACE  SPACE      hoverboard, survives one crash',
            'M      sound on / off'), 'PRESS  SPACE  TO  RUN')
        self.over = self._card(paper, 'RETURNED TO SENDER', 'The Warden has your parcel.', ('', '', ''),
                               'PRESS  R  TO  RUN  AGAIN')
        self.show('start')

    def _card(self, paper, title, subtitle, lines, prompt):
        card = Entity(parent=camera.ui, z=-2)
        _box(card, INK, (0, 0), (3, 1.2), .05, alpha=.5)
        _box(card, '#000000', (.012, -.012), (1.0, .66), .03, alpha=.35)
        _image(card, paper, (0, 0), (1.0, .66), .02)
        _label(card, title, (0, .24), 2.7, PAPER)
        _label(card, subtitle, (0, .115), 1, PLUM)
        card.lines = [_label(card, line, (0, .06 - i * .044), .95) for i, line in enumerate(lines)]
        for i in range(32):
            _box(card, INK, (-.465 + i * .03, -.18), (.014, .004))
        _label(card, prompt, (0, -.245), 1.5, TEAL)
        return card

    def show(self, screen):
        self.start.enabled = screen == 'start'
        self.over.enabled = screen == 'over'
        self.hud.enabled = screen == 'play'

    def show_game_over(self, score, coins, best):
        for label, text in zip(self.over.lines, (f'SCORE      {score:,}', f'COINS      {coins}',
                                                  f'BEST THIS SESSION      {best:,}')):
            label.text = text
        self.show('over')

    @staticmethod
    def _set(label, value):
        if label.text != value:           # rebuilding text geometry is not free
            label.text = value

    def refresh(self, score, coins, multiplier, player):
        self._set(self.score, f'{score // 10 * 10:06d}')
        self._set(self.coins, str(coins))
        self._set(self.rate, f'{multiplier}x')
        shown = 0
        for kind, share, charging in (
                ('magnet', player.magnet_time / POWER_TIME, False), ('boots', player.boots_time / POWER_TIME, False),
                *((k, player.flight_time / FLIGHT_TIME if player.flight == k else 0, False) for k in ('jetpack', 'glider')),
                ('board', player.board_time / BOARD_TIME if player.board_time > 0
                 else 1 - player.board_wait / BOARD_RECHARGE, player.board_time <= 0)):
            row, bar, label, name, tint = self.powers[kind]
            row.enabled = 0 < share < 1 or (share == 1 and not charging)
            if row.enabled:
                row.y = .45 - shown * .056        # stack without gaps
                shown += 1
                bar.scale_x = max(.001, .356 * share)
                bar.color = col(STEEL, .6) if charging else col(tint)
                self._set(label, 'BOARD RECHARGING' if charging else name)
