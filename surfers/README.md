# Dusk Freight

An original three-lane endless runner in Python + Ursina. Pip the courier has one
parcel to deliver; the Lantern Warden and his clockwork hound disagree.


# Requirements and to Run
    pip install ursina==8.3.0 pillow
    python main.py          (or: py main.py)

| File | Role |
|---|---|
| `main.py` | Game manager: loop, scoring, stumbles, camera |
| `player.py` | Lane lerp, jump physics, roll, state machine |
| `chaser.py` | Warden and hound: proximity recovery, capture |
| `spawner.py` | Object pools, level rows, AABB collision, pickups |
| `feedback.py` | Skill popups, combo multiplier |
| `ui.py` | Waybill HUD, start and game-over screens |
| `shapes.py` | Lighting shader, procedural textures, mesh builder |
| `sounds.py` | Synthesised effects, written to `sounds/` on first run |
| `test_game.py` | Headless self-check: `python test_game.py [test_name ...]` |

Controls: `A`/`D` or arrows change lane, `W`/`Up`/`Space` jump, `S`/`Down` roll or slam,
`Space` twice quickly calls the hoverboard, `R` restarts after a capture, `M` mutes.
The hoverboard lasts 30 s, absorbs one crash, then takes 12 s to recharge.
Pickups: Coin Magnet, Spring Boots, Steam Pack (jetpack, flies high and level) and Parcel
Kite (glider, sinks slowly; jump to flap back up). The magnet and boots last 20 s. Flights last 16 s, move 1.6x faster than running and follow a coin trail;
roll to bail out early. Brick tunnels cut through the mesas: flights and high jumps stay low inside.

The multiplier rises to 2x after 3 tricks and 3x after 8; any stumble resets it.
