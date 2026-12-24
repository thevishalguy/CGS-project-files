"""Headless self-check:  python test_game.py [test_name ...]"""
import random
import sys

from ursina import Ursina

app = Ursina(window_type='offscreen', size=(1280, 720), development_mode=False, editor_ui_enabled=False)

from main import GameManager, MAX_SPEED, START_SPEED  # noqa: E402
from player import BOARD_TIME, FLIGHT_BOOST, FLIGHT_TIME, LANES, PlayerState  # noqa: E402
from spawner import ARCH_TOP, CHUNK_LEN, TRAIN_H, TUNNEL_CEILING, check_aabb  # noqa: E402
from ui import POWER_TIME  # noqa: E402

DT = 1 / 60
g = GameManager()


def fresh():
    """A run with an empty track, for placing obstacles by hand."""
    g.start_run()
    for item in g.world.items:
        item.enabled = False
    g.world.next_row = 1e9


def run(seconds):
    for _ in range(round(seconds / DT)):
        g.tick(DT)


def shown():
    return ' '.join(t.text for t in g.feedback.pool if t.enabled)


def test_aabb():
    a = (0, 1, 0, 1, 0, 1)
    assert check_aabb(a, (.5, 2, .5, 2, .5, 2))
    assert not check_aabb(a, (1, 2, 0, 1, 0, 1)) and not check_aabb(a, (0, 1, 0, 1, 3, 4))


def test_movement():
    fresh()
    g.input('d'); run(.5)
    assert abs(g.player.x - LANES[2]) < .01
    g.input('space'); run(.2)
    assert g.player.y > 1.5 and g.player.state is PlayerState.JUMPING
    g.input('s'); run(.15)
    assert g.player.y == 0 and g.player.state is PlayerState.ROLLING
    run(.7)
    assert g.player.state is PlayerState.RUNNING


def test_guard_and_stumbles():
    fresh(); run(1)
    assert -3.3 < g.chaser.z < -3.1
    g.world._take('low', 1, 3); run(.4)
    assert g.mode == 'play' and g.chaser.z > -2.7          # first stumble only warns
    run(1); g.world._take('low', g.player.lane, 3); run(.4)
    assert g.mode == 'caught'                              # second while visible
    run(1.5); assert g.mode == 'over'
    fresh(); run(12); assert g.chaser.z == -12
    for _ in range(2):                                     # recovery between stumbles forgives
        g.world._take('low', g.player.lane, 4); run(5)
    assert g.mode == 'play'


def test_trains():
    fresh(); g.world._take('train', 1, 4); run(.5)
    assert g.mode == 'caught'                              # head-on
    fresh(); g.world._take('train', 0, -3); g.input('a'); run(.6)
    assert g.mode == 'play' and g.player.lane == 1 and g.chaser.stumbled   # side-swipe
    fresh(); train = g.world._take('moving', 0, 60); run(1)
    assert abs((60 - train.z) - g.world.travelled * 1.6) < 1e-3


def test_ramp_and_rooftop():
    fresh()
    g.world._take('ramp', 1, 3); g.world._take('train', 1, 10).has_ramp = True
    g.world._take('train', 1, 36); run(1.1)
    assert abs(g.player.y - TRAIN_H) < 1e-6 and g.mode == 'play'
    while g.world.pool['train'][0].z + 20 > 1:
        g.tick(DT)
    g.input('w'); run(.85)
    assert g.mode == 'play' and 'ROOFTOP' in shown()


def test_tricks():
    fresh(); g.world._take('train', 1, 1.7); g.input('d'); run(.3)
    assert g.mode == 'play' and 'CLOSE CALL' in shown()
    fresh(); g.world._take('high', 1, 2); g.input('s'); run(.35)
    assert 'SMOOTH' in shown() and not g.chaser.stumbled
    fresh(); g.world._coins(1, 5, 6, .6); run(1.5)
    assert g.coins == 6 and 'FRESH' in shown()
    g.world._coins(1, 5, 6, .6); run(1.3)
    assert 'UNSTOPPABLE' in shown()
    fresh(); g.world._coins(1, 5 + 5, 7, .8, g.speed)      # arc follows a real jump
    while min(c.z for c in g.world.active('coin')) > .4:
        g.tick(DT)
    g.input('w'); run(1)
    assert g.coins == 7, g.coins


def test_powerups():
    fresh(); g.world._take('magnet', 1, 2, 1.1); g.world._take('boots', 1, 2, 1.1); run(.3)
    assert min(g.player.magnet_time, g.player.boots_time) > POWER_TIME - 1
    g.world._coins(2, 6, 5, .6); run(1)
    assert g.coins == 5
    g.input('w'); run(.45); assert g.player.y > TRAIN_H
    run(POWER_TIME - 3); assert g.player.boots[0].enabled
    run(3); assert g.player.boots_time == 0 and not g.player.boots[0].enabled


def test_hoverboard():
    fresh(); g.input('space'); run(.1); g.input('space')
    assert g.player.board_time > 0 and g.player.board.enabled
    run(1.2); g.world._take('train', 1, 4); run(.5)        # head-on, normally fatal
    assert g.mode == 'play' and g.player.board_time == 0 and not list(g.world.active('train'))
    g.input('space'); run(.1); g.input('space')
    assert g.player.board_time == 0                        # still recharging
    fresh(); g.input('space'); run(.8); g.input('space')
    assert g.player.board_time == 0                        # two slow taps are two jumps
    fresh(); g.player.ride_board(); run(BOARD_TIME - .5); assert g.player.board.enabled
    run(.6)
    assert not g.player.board.enabled and g.player.board_wait > 0


def test_popups_sit_at_top():
    fresh(); g._trick('SMOOTH!'); g._trick('FRESH!'); run(.4)
    assert all(t.y > .3 for t in g.feedback.pool if t.enabled)


def open_yard():
    """fresh(), with no tunnel for a long while."""
    fresh(); g.world.open_left = 999


def test_flight():
    for kind, low, high in (('jetpack', 7.8, 8.1), ('glider', 4.5, 6.6)):
        open_yard(); g.world._take(kind, 1, 2, 1.2); run(.3)
        assert g.player.flight == kind and g.player.state is PlayerState.FLYING
        g.world._take('train', 1, 40)                      # would be fatal on the ground
        run(4); assert low < g.player.y < high and g.mode == 'play', (kind, g.player.y)
        run(FLIGHT_TIME - 5); assert g.player.flight == kind      # still up near the end
        run(2); assert g.player.flight is None and g.player.y == 0 and g.player.grounded
    open_yard(); g.player.fly('glider'); run(FLIGHT_TIME / 2); before = g.player.y
    g.input('w'); run(.5); assert g.player.y > before + .7   # flap
    g.input('s'); run(.5); assert g.player.flight is None and g.player.y == 0


def test_flight_is_faster():
    for kind in ('jetpack', 'glider'):
        open_yard(); g.player.fly(kind); run(2); start = g.world.travelled; run(1)
        assert abs((g.world.travelled - start) / g.speed - FLIGHT_BOOST) < .1
        while g.player.flight:
            g.tick(DT)
        assert g.player.pace == 1                          # slowed down before the drop
    open_yard(); g.player.fly('jetpack'); run(2); g.input('s')
    while not g.player.grounded:
        g.tick(DT)
    assert g.player.pace == 1                              # and after bailing out
    open_yard(); g.world._take('jetpack', 1, 2, 1.2); run(3); g.input('s'); run(1)
    ahead = g.world.travelled + 120; run(3)                # no more coins are laid overhead
    assert not [c for c in g.world.active('coin') if g.world.travelled + c.z > ahead + 60]


def test_flight_through_tunnels():
    """Full-speed flights that begin at all distances from a tunnel: coins in reach, camera inside."""
    from ursina import camera
    for speed in (START_SPEED, MAX_SPEED):
        for margin in (10, 60, 110):
            fresh(); g.speed = speed
            while not g.world.in_tunnel(margin=margin):
                g.tick(DT)
            g.player.fly('jetpack'); g.world.start_flight('jetpack', speed); inside = 0
            while g.player.flight:
                ahead = [c for c in g.world.active('coin') if c.z > -.5]
                if ahead:
                    g.player.lane = min(ahead, key=lambda c: c.z).lane
                g.tick(DT)
                if g.world.in_tunnel(-9.6):
                    inside += 1; assert camera.y < ARCH_TOP - 1, (speed, margin, camera.y)
            assert inside and g.coins >= 60, (speed, margin, g.coins)


def test_sky_coins_are_reachable():
    for kind, speed, dt in (('jetpack', START_SPEED, DT), ('glider', START_SPEED, DT),
                            ('jetpack', MAX_SPEED, 1 / 30), ('glider', MAX_SPEED, 1 / 30)):
        open_yard(); g.speed = speed; g.player.fly(kind); g.world.start_flight(kind, g.speed)
        while g.player.flight:
            ahead = [c for c in g.world.active('coin') if c.z > -.5]
            if ahead:
                want = min(ahead, key=lambda c: c.z).lane
                if want != g.player.lane:
                    g.input('a' if want < g.player.lane else 'd')
            g.tick(dt)
        assert g.coins >= 90, (kind, speed, g.coins)


def test_flight_never_lands_into_a_train():
    open_yard(); g.player.fly('jetpack'); run(FLIGHT_TIME - .1)
    g.world._take('train', 1, 9); run(.3)
    assert g.player.flight                                 # holding height over the hazard
    run(3); assert not g.player.flight and g.mode == 'play'


def test_board_waits_out_a_flight():
    open_yard(); g.player.ride_board(); g.player.fly('jetpack'); run(FLIGHT_TIME - 3)
    assert g.player.board_time > BOARD_TIME - .1 and not g.player.board.enabled
    run(4); assert g.player.board.enabled


def test_tunnel():
    fresh(); w, seen, last = g.world, 0, False
    for _ in range(60 * 90):
        g.tick(DT)
        spans = sorted(c.z for c in w.chunks if c.is_tunnel)
        assert all(abs(b - a - CHUNK_LEN) < .1 for a, b in zip(spans, spans[1:]))   # one unbroken bore
        assert all(c.lining.enabled != c.scenery.enabled for c in w.chunks)
        inside = w.in_tunnel(); seen += inside and not last; last = inside
        if inside:
            if g.player.grounded:
                g.player.boots_time = 5; g.player.y = 3.0; g.player.state = PlayerState.RUNNING
                g.player.jump()                            # highest possible jump: off a roof, in boots
            assert g.player.y <= TUNNEL_CEILING + 1e-3
        if w.in_tunnel(-9.6):
            from ursina import camera
            assert camera.y < ARCH_TOP - 1, camera.y        # clear of the crown and its ribs
    assert seen >= 3, seen


def test_flight_ducks_into_tunnel():
    from ursina import camera
    for speed in (START_SPEED, MAX_SPEED):
        fresh(); g.speed = speed
        while not g.world.in_tunnel(margin=100):
            g.tick(DT)
        g.player.fly('jetpack'); g.player.pace = FLIGHT_BOOST
        while not g.world.in_tunnel():
            g.tick(DT)
        assert TRAIN_H < g.player.y < TUNNEL_CEILING
        while not g.world.in_tunnel(-9.6):
            g.tick(DT)
        assert g.player.flight and g.player.pace > 1
        while g.world.in_tunnel(-9.6):
            assert camera.y < ARCH_TOP - 1, camera.y
            g.tick(DT)


def test_hound_sounds():
    heard, play = [], g.sounds.play
    g.sounds.play = lambda name, *a: heard.append(name)
    try:
        open_yard(); run(3.6)
        assert len({'woof', 'yap', 'growl', 'pant'} & set(heard)) >= 2 and 'howl' not in heard, heard
        run(.6); assert 'howl' in heard                    # lost the trail
        heard.clear(); run(5); assert not {'woof', 'yap', 'growl', 'pant'} & set(heard)   # out of earshot
        g.world._take('low', g.player.lane, 3); run(1.5)
        assert {'woof', 'yap', 'growl', 'pant'} & set(heard)
        heard.clear(); g._capture(); run(1); assert 'growl' in heard and len(heard) >= 3
        open_yard(); heard.clear(); g.world._take('glider', 1, 2, 1.2); run(.3); assert 'whine' in heard
    finally:
        g.sounds.play = play


def bot():
    """Follow the lane with the most room, jumping and rolling as needed."""
    p, w = g.player, g.world
    reach = g.speed * .3
    room = []
    for lane in range(3):
        near = [i.z / i.speed for i in w.active('train', 'moving')
                if i.lane == lane and not (p.y > 2.4) and i.z + i.length > -1]
        room.append(min(near, default=200))
    inside = {i.lane for i in w.active('train', 'moving', 'ramp') if i.z < 1.5 and i.z + i.length > -1}
    if p.y < .1 and abs(p.x - LANES[p.lane]) < .2 and room[p.lane] < g.speed * 1.2:
        options = [l for l in (p.lane - 1, p.lane + 1) if 0 <= l < 3 and l not in inside]
        if options and max(room[l] for l in options) > room[p.lane]:
            g.input('a' if max(options, key=room.__getitem__) < p.lane else 'd')
    for bar in w.active('low', 'high'):
        if bar.lane == p.lane and 0 < bar.z < reach and p.grounded and not p.rolling:
            g.input('w' if bar.kind == 'low' else 's')


def soak(seeds):
    """Many bot runs: pool never grows, no overlapping trains, survivable, clean resets."""
    count, times = len(g.world.items), []
    for seed in seeds:
        random.seed(seed)
        g.start_run()
        assert g.speed == START_SPEED and g.score == 0 and abs(g.chaser.z + 2.2) < 1e-5
        t = 0
        while g.mode == 'play' and t < 120:
            bot(); g.tick(DT); t += DT
            if round(t / DT) % 20 == 0:
                solid = list(g.world.active('train', 'moving', 'low', 'high'))
                for i, a in enumerate(solid):
                    for b in solid[i + 1:]:
                        assert not check_aabb(a.aabb(), b.aabb()), (a.kind, a.z, b.kind, b.z)
        assert g.speed <= MAX_SPEED
        times.append(round(t))
    assert len(g.world.items) == count
    print('bot survival (s):', times)
    assert max(times) > 45


def test_soak_a():
    soak(range(0, 3))


def test_soak_b():
    soak(range(3, 6))


def test_soak_c():
    soak(range(6, 9))


def test_soak_d():
    soak(range(9, 12))


if __name__ == '__main__':
    for name, test in list(globals().items()):
        if name.startswith('test_') and (name in sys.argv[1:] or not sys.argv[1:]):
            test()
            print('ok', name)
