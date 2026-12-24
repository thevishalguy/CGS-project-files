"""Look of the game: lit surface shader, procedural textures and the mesh builder.

Everything is generated at startup, so there are no asset files to ship.
"""
import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter
from ursina import Entity, Mesh, Shader, Texture, color
from ursina.shaders.unlit_shader import unlit_shader

PAPER, INK, RUST, TEAL = '#ead9b8', '#221d29', '#b8482a', '#2c7a78'
GOLD, PLUM, SAND, MINT = '#e8b04a', '#4c3f58', '#b98a68', '#8ff0c4'
STEEL, WOOD, SKIN, HAZE = '#8d9096', '#8a6242', '#8a5a44', '#dfb596'
GLOW = 1.0            # pass as `gloss` for surfaces that emit light


def col(hex_value, shade=1.0, alpha=1.0):
    c = color.hex(hex_value)
    return color.rgba(c[0] * shade, c[1] * shade, c[2] * shade, alpha)


# Per-pixel light: warm low sun + cool sky + bounce from the sand, a highlight, haze.
# Vertex alpha carries gloss (0..0.9); alpha 1 marks lamps, which ignore lighting.
surface_shader = Shader(name='surface', language=Shader.GLSL, vertex='''#version 130
uniform mat4 p3d_ModelViewProjectionMatrix, p3d_ModelMatrix;
in vec4 p3d_Vertex, p3d_Color; in vec3 p3d_Normal; in vec2 p3d_MultiTexCoord0;
out vec4 tint; out vec3 normal, world; out vec2 uv;
void main() {
    gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex;
    world = (p3d_ModelMatrix * p3d_Vertex).xyz;
    normal = mat3(p3d_ModelMatrix) * p3d_Normal;
    tint = p3d_Color; uv = p3d_MultiTexCoord0;
}''', fragment='''#version 130
uniform sampler2D p3d_Texture0; uniform vec4 p3d_ColorScale; uniform vec3 camera_world_position;
uniform vec2 tunnel;                // near and far z of the tunnel; near > far means none
in vec4 tint; in vec3 normal, world; in vec2 uv; out vec4 result;
void main() {
    vec3 n = normalize(normal), sun = normalize(vec3(-.62, .66, -.42));
    vec3 to_eye = camera_world_position - world; float dist = length(to_eye);
    vec3 view = to_eye / dist;
    vec3 base = texture(p3d_Texture0, uv).rgb * tint.rgb * p3d_ColorScale.rgb;
    vec3 ambient = mix(vec3(.36, .27, .23), vec3(.46, .53, .68), n.y * .5 + .5);
    vec3 lit = base * (ambient + vec3(1.18, .93, .66) * max(dot(n, sun), 0.));
    float shine = pow(max(dot(n, normalize(sun + view)), 0.), 38.);
    float rim = pow(1. - max(dot(n, view), 0.), 4.);
    lit += tint.a * (vec3(1., .88, .68) * shine * 1.1 + vec3(.55, .62, .72) * rim * .35);
    vec3 air = vec3(.875, .71, .588);
    if (world.z > tunnel.x && world.z < tunnel.y && abs(world.x) < 6.2 && world.y < 11.) {
        // Daylight fades with distance from the mouths; wall lamps every 10 units take over.
        float inside = 1. - exp(-min(world.z - tunnel.x, tunnel.y - world.z) / 7.);
        float along = mod(world.z - tunnel.x, 10.) - 5.;
        vec3 lamps = vec3(.17, .15, .17);
        for (int s = -1; s <= 1; s += 2) {
            vec3 to_lamp = vec3(float(s) * 4.9, 4.6, 0.) - vec3(world.x, world.y, along);
            float d2 = dot(to_lamp, to_lamp);
            lamps += vec3(1.5, .98, .52) * (.3 + .7 * max(dot(n, to_lamp / sqrt(d2)), 0.)) / (1. + d2 * .1);
        }
        lit = mix(lit, base * lamps + tint.a * vec3(1., .75, .45) * rim * .3, inside);
        air = mix(air, vec3(.20, .15, .14), inside);
    }
    if (tint.a > .95) lit = base * 1.35;
    float haze = 1. - exp(-pow(dist / 105., 1.7));
    result = vec4(mix(lit, air, haze), 1.);
}''')
# `camera_world_position` is set once per frame on the scene root (see main.py) and inherited;
# Ursina's own per-entity version costs about 200 calls a frame.

# --- textures ---------------------------------------------------------------
TILE, GRID = 256, 4
TILES = ('plain', 'planks', 'corrugated', 'panel', 'rock', 'fabric', 'window', 'cardboard',
         'crate', 'hazard', 'duck', 'doors', 'grit', 'grille', 'brick')


def noise(size, cell, contrast=40, stretch=(1, 1)):
    """Smooth grey noise around 128; `cell` is the blob size in pixels."""
    w, h = (max(2, int(s / (cell * k))) for s, k in zip(size, stretch))
    return Image.effect_noise((w, h), contrast).resize(size, Image.BICUBIC)


def _mix(*layers):
    """Average noise layers, keeping their contrast around mid-grey."""
    out = layers[0]
    for layer in layers[1:]:
        out = ImageChops.add(out, layer, 1, -128)
    return out


def _tile(name):
    size = (TILE, TILE)
    grain = _mix(noise(size, 1, 14), noise(size, 24, 22), noise(size, 64, 22))
    if name in ('planks', 'crate'):
        grain = _mix(noise(size, 2, 46, (22, 1)), noise(size, 1, 12), noise(size, 50, 24))
    elif name == 'rock':
        grain = _mix(noise(size, 5, 44, (14, 1)), noise(size, 3, 26), noise(size, 40, 30))
    elif name == 'grit':
        grain = _mix(noise(size, 2, 46), noise(size, 30, 30))
    elif name in ('corrugated', 'panel', 'doors'):          # rust streaks run downward
        grain = _mix(noise(size, 4, 24, (1, 16)), noise(size, 1, 10), noise(size, 60, 26))
    img = Image.merge('RGB', [grain.point(lambda v: min(255, int(v * .62 + 135)))] * 3)
    d = ImageDraw.Draw(img, 'RGBA')
    dark, light = (15, 10, 12, 150), (255, 255, 255, 70)
    if name == 'planks':
        for y in range(0, TILE, 51):
            d.line((0, y, TILE, y), fill=(15, 8, 5, 210), width=4)
            d.line((0, y + 4, TILE, y + 4), fill=light, width=1)
            for x in (14, 242):
                d.ellipse((x - 3, y + 22, x + 3, y + 28), fill=dark)
    elif name == 'crate':
        for x in range(0, TILE, 43):
            d.line((x, 0, x, TILE), fill=dark, width=4)
        d.line((0, TILE, TILE, 0), fill=(95, 70, 50, 235), width=34)
        d.rectangle((0, 0, 255, 255), outline=(105, 78, 56, 245), width=30)
        d.rectangle((30, 30, 225, 225), outline=dark, width=3)
    elif name in ('corrugated', 'doors'):
        for x in range(TILE):
            wave = math.sin(x / TILE * math.tau * 9)
            d.line((x, 0, x, TILE), fill=(255, 255, 255, int(46 * wave)) if wave > 0
                   else (10, 8, 12, int(-125 * wave)))
        if name == 'doors':
            d.line((128, 0, 128, TILE), fill=(10, 8, 10, 230), width=6)
            for x in (70, 100, 156, 186):
                d.line((x, 6, x, 250), fill=(205, 205, 205, 255), width=6)
                d.line((x + 4, 6, x + 4, 250), fill=dark, width=3)
            for x in (70, 156):
                d.rectangle((x - 4, 140, x + 34, 150), fill=(190, 190, 190, 255))
        for y0 in (0, 240):
            d.rectangle((0, y0, 256, y0 + 16), fill=(70, 66, 70, 130))
    elif name in ('panel', 'grille'):
        d.rectangle((3, 3, 252, 252), outline=dark, width=4)
        d.rectangle((8, 8, 247, 247), outline=light, width=2)
        for i in range(18, 250, 24):
            for x, y in ((i, 16), (i, 240), (16, i), (240, i)):
                d.ellipse((x - 3, y - 3, x + 3, y + 3), fill=dark)
                d.ellipse((x - 3, y - 4, x + 1, y), fill=light)
        if name == 'grille':
            for y in range(48, 214, 15):
                d.rectangle((40, y, 216, y + 8), fill=(12, 10, 14, 235))
    elif name == 'brick':
        for row in range(8):
            y = row * 32
            d.line((0, y, TILE, y), fill=(20, 14, 14, 190), width=4)
            for x in range(-32 if row % 2 else 0, TILE, 64):
                d.line((x, y, x, y + 32), fill=(20, 14, 14, 190), width=4)
                d.rectangle((x + 3, y + 3, x + 61, y + 29), fill=(0, 0, 0, random.randrange(0, 70)))
    elif name == 'fabric':
        for i in range(0, TILE, 4):
            d.line((i, 0, i, TILE), fill=(0, 0, 0, 30))
            d.line((0, i, TILE, i), fill=(255, 255, 255, 26))
        for x in (50, 130, 205):                             # folds
            for k in range(14):
                d.line((x + k, 0, x + k - 12, TILE), fill=(0, 0, 0, 62 - 4 * k))
    elif name == 'window':
        for y in range(TILE):
            t = y / TILE
            d.line((0, y, TILE, y), fill=(int(150 - 95 * t), int(178 - 100 * t), int(196 - 95 * t), 255))
        d.polygon(((40, 256), (150, 0), (205, 0), (95, 256)), fill=(255, 255, 255, 60))
        d.rectangle((0, 0, 255, 255), outline=(42, 38, 44, 255), width=18)
        d.line((128, 0, 128, 256), fill=(42, 38, 44, 255), width=10)
    elif name == 'cardboard':
        d.rectangle((108, 0, 148, 256), fill=(150, 205, 200, 200))
        d.rectangle((0, 108, 256, 148), fill=(150, 205, 200, 200))
        d.rectangle((26, 30, 92, 84), fill=(250, 250, 245, 255))
        for y in (42, 52, 62, 72):
            d.line((34, y, 82 - y % 20, y), fill=(50, 50, 60, 255), width=3)
    elif name in ('hazard', 'duck'):
        fill = (232, 176, 60, 255) if name == 'hazard' else (150, 245, 205, 255)
        d.rectangle((0, 0, 256, 256), fill=(38, 34, 42, 255))
        if name == 'hazard':
            for x in range(-256, 256, 86):
                d.polygon(((x, 256), (x + 43, 256), (x + 299, 0), (x + 256, 0)), fill=fill)
        else:                                                 # "go under" arrows
            for y in (50, 125):
                d.polygon(((58, y), (128, y + 52), (198, y), (198, y + 32), (128, y + 84), (58, y + 32)), fill=fill)
        img = ImageChops.multiply(img, Image.merge('RGB', [grain.point(lambda v: min(255, v + 110))] * 3))
    return img


def make_atlas():
    atlas = Image.new('RGBA', (TILE * GRID, TILE * GRID), 'white')
    for i, name in enumerate(TILES):
        atlas.paste(_tile(name), (i % GRID * TILE, i // GRID * TILE))
    return Texture(atlas, filtering='mipmap')


def ground_texture():
    size = (512, 512)
    stones = _mix(noise(size, 5, 34), noise(size, 2, 60))
    stones = stones.filter(ImageFilter.EMBOSS).point(lambda v: max(0, min(255, int((v - 128) * .55 + 178))))
    return Texture(Image.merge('RGB', [_mix(stones, noise(size, 60, 7))] * 3).convert('RGBA'), filtering='mipmap')


def sky_texture():
    """Late-afternoon gradient with thin wind-drawn cloud."""
    w, h = 1024, 512
    top, low = (34, 92, 158), (223, 181, 150)
    sky = Image.new('RGB', (1, h))
    for y in range(h):
        t = min(1, y / (h * .8)) ** 2.6
        sky.putpixel((0, y), tuple(int(a + (b - a) * t) for a, b in zip(top, low)))
    sky = sky.resize((w, h))
    cloud = _mix(noise((w, h), 70, 60, (3, .7)), noise((w, h), 24, 34, (3, .7)), noise((w, h), 8, 16, (3, .7)))
    cloud = cloud.point(lambda v: max(0, min(210, int((v - 150) * 5)))).filter(ImageFilter.GaussianBlur(3))
    fade = Image.new('L', (1, h))
    for y in range(h):
        fade.putpixel((0, y), int(255 * max(0, min(1, (h * .8 - y) / (h * .35)))))
    cloud = ImageChops.multiply(cloud, fade.resize((w, h)))
    sky.paste(Image.new('RGB', (w, h), (255, 232, 208)), (0, 0), cloud)
    return Texture(sky.convert('RGBA'), filtering='bilinear')


def soft_texture(rgb, box=False):
    """Blurred blob (or box) in the alpha channel: contact shadows and lamp glow."""
    mask = Image.new('L', (128, 128))
    d = ImageDraw.Draw(mask)
    if box:
        d.rectangle((22, 10, 106, 118), fill=255)
        mask = mask.filter(ImageFilter.GaussianBlur(9))
    else:
        for r in range(63, 0, -1):
            d.ellipse((64 - r, 64 - r, 64 + r, 64 + r), fill=int(255 * (1 - r / 63) ** 1.6))
    img = Image.new('RGBA', (128, 128), rgb)
    img.putalpha(mask)
    return Texture(img, filtering='bilinear')


_cache = {}


def shared(name, make, *args):
    """Textures need a running app, so build each on first use and keep it."""
    if name not in _cache:
        _cache[name] = make(*args)
    return _cache[name]


def visual(**kwargs):
    """An entity Ursina draws but leaves out of its per-frame Python update loop."""
    return Entity(add_to_scene_entities=False, **kwargs)


def prop(model, **kwargs):
    """A lit entity using the shared atlas."""
    return visual(model=model, texture=shared('atlas', make_atlas), shader=surface_shader, **kwargs)


def shadow(parent, size, pos=(0, .16, 0), box=True, strength=.6):
    return visual(parent=parent, model='quad', texture=shared(f'shadow{box}', soft_texture, (24, 14, 26, 0), box),
                  color=color.rgba(1, 1, 1, strength), rotation_x=90, scale=size, position=pos, shader=unlit_shader)


def glow(parent, tint, size, pos, flat=False):
    return visual(parent=parent, model='quad', texture=shared('glow', soft_texture, (255, 255, 255, 0)),
                  color=col(tint, alpha=.85), scale=size, position=pos, rotation_x=90 if flat else 0,
                  shader=unlit_shader)


# --- meshes -----------------------------------------------------------------
def _sub(a, b):
    return a[0] - b[0], a[1] - b[1], a[2] - b[2]


def _cross(a, b):
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _unit(a):
    size = math.sqrt(_dot(a, a)) or 1
    return a[0] / size, a[1] / size, a[2] / size


class Builder:
    """Collects primitives into ONE mesh, so a detailed train is one draw call."""

    def __init__(self):
        self.verts, self.normals, self.uvs, self.colors, self.tris = [], [], [], [], []

    def face(self, points, normals, tint, mat='plain', gloss=.1, uvs=None):
        """A flat triangle or quad. `normals` is one outward normal, or one per point."""
        if len(normals) != len(points) or isinstance(normals[0], (int, float)):
            normals = [normals] * len(points)
        uvs = uvs or ((0, 0), (1, 0), (1, 1), (0, 1))[:len(points)]
        tile = TILES.index(mat)
        c, i = col(tint), len(self.verts)
        for (u, v) in uvs:                                   # inset avoids atlas bleeding
            self.uvs.append(((tile % GRID + .03 + u * .94) / GRID, 1 - (tile // GRID + .97 - v * .94) / GRID))
        self.verts += points
        self.normals += normals
        self.colors += [(c[0], c[1], c[2], gloss)] * len(points)
        # Ursina draws the side whose winding opposes the cross product.
        flip = _dot(_cross(_sub(points[1], points[0]), _sub(points[2], points[0])), normals[0]) > 0
        for a, b in ((1, 2), (2, 3))[:len(points) - 2]:
            self.tris += (i, i + b, i + a) if flip else (i, i + a, i + b)
        return self

    def box(self, center, size, tint, mat='plain', gloss=.1, ramp=False, ends=None):
        (cx, cy, cz), (x, y, z) = center, (s / 2 for s in size)
        near = -y if ramp else y                             # a ramp drops its near top edge
        p = [(cx + a, cy + b, cz + c) for a, b, c in (
            (-x, -y, -z), (x, -y, -z), (x, -y, z), (-x, -y, z),
            (-x, near, -z), (x, near, -z), (x, y, z), (-x, y, z))]
        up = _unit((0, 2 * z, -2 * y)) if ramp else (0, 1, 0)
        for ids, n in (((0, 1, 5, 4), (0, 0, -1)), ((2, 3, 7, 6), (0, 0, 1)), ((4, 5, 6, 7), up),
                       ((3, 0, 4, 7), (-1, 0, 0)), ((1, 2, 6, 5), (1, 0, 0))):
            if ramp and n == (0, 0, -1):
                continue
            self.face([p[i] for i in ids], n, tint, ends if ends and n[2] and not n[1] else mat, gloss)
        return self

    def tube(self, a, b, r0, r1, tint, mat='plain', gloss=.15, sides=10, squash=1.0):
        """Cylinder or cone from a to b, with rounded shading and flat caps."""
        axis = _unit(_sub(b, a))
        side = _unit(_cross(axis, (0, 0, 1) if abs(axis[2]) < .9 else (1, 0, 0)))
        other = _cross(axis, side)
        ring = []
        for i in range(sides + 1):
            c, s = math.cos(math.tau * i / sides), math.sin(math.tau * i / sides) * squash
            ring.append(tuple(side[k] * c + other[k] * s for k in range(3)))
        at = lambda p, r, d: tuple(p[k] + d[k] * r for k in range(3))
        for i in range(sides):
            d0, d1 = ring[i], ring[i + 1]
            u0, u1 = i / sides, (i + 1) / sides
            self.face([at(a, r0, d0), at(a, r0, d1), at(b, r1, d1), at(b, r1, d0)],
                      [_unit(d0), _unit(d1), _unit(d1), _unit(d0)], tint, mat, gloss,
                      ((u0, 0), (u1, 0), (u1, 1), (u0, 1)))
            for p, r, n in ((a, r0, tuple(-k for k in axis)), (b, r1, axis)):
                if r > .001:
                    self.face([p, at(p, r, d0), at(p, r, d1)], n, tint, 'plain', gloss)
        return self

    def ball(self, center, radii, tint, mat='plain', gloss=.1, seg=10, rings=6):
        def point(i, j):
            a, b = math.tau * i / seg, math.pi * j / rings - math.pi / 2
            n = (math.cos(a) * math.cos(b), math.sin(b), math.sin(a) * math.cos(b))
            return tuple(center[k] + n[k] * radii[k] for k in range(3)), _unit(tuple(n[k] / radii[k] for k in range(3)))
        for i in range(seg):
            for j in range(rings):
                corners = [point(i, j), point(i + 1, j), point(i + 1, j + 1), point(i, j + 1)]
                if j == 0:
                    corners.pop(1)
                elif j == rings - 1:
                    corners.pop(2)
                self.face([c[0] for c in corners], [c[1] for c in corners], tint, mat, gloss,
                          [((i + q) / seg, (j + r) / rings) for q, r in ((0, 0), (1, 0), (1, 1), (0, 1))][:len(corners)])
        return self

    def arch(self, half, y0, y1, z0, z1, tint, mat='panel', gloss=.35, steps=8):
        """A shallow curved roof running along z."""
        pts = [(-half * math.cos(math.pi * i / steps), y0 + (y1 - y0) * math.sin(math.pi * i / steps) ** .6)
               for i in range(steps + 1)]
        def normal(i):
            (ax, ay), (bx, by) = pts[max(0, i - 1)], pts[min(steps, i + 1)]
            return _unit((ay - by, bx - ax, 0))
        for i in range(steps):
            (ax, ay), (bx, by) = pts[i], pts[i + 1]
            self.face([(ax, ay, z0), (bx, by, z0), (bx, by, z1), (ax, ay, z1)],
                      [normal(i), normal(i + 1), normal(i + 1), normal(i)], tint, mat, gloss,
                      ((i / steps, 0), ((i + 1) / steps, 0), ((i + 1) / steps, 1), (i / steps, 1)))
            for z, n in ((z0, (0, 0, -1)), (z1, (0, 0, 1))):
                self.face([(0, y0, z), (ax, ay, z), (bx, by, z)], n, tint, 'plain', gloss)
        return self

    def mesa(self, x, z, radius, height, tint, rng):
        """Weathered butte: jagged rings joined by flat-shaded rock faces."""
        n, rings = 9, []
        turn = rng.random()
        rough = [rng.uniform(.78, 1.15) for _ in range(n)]
        for t, r in ((0, 1.25), (.22, 1.0), (.6, .9), (.68, .74), (.95, .68), (1, .55)):
            rings.append([(x + math.cos(math.tau * (i / n + turn)) * radius * r * rough[i] * rng.uniform(.95, 1.05),
                           height * t, z + math.sin(math.tau * (i / n + turn)) * radius * r * rough[i]) for i in range(n)])
        for low, high in zip(rings, rings[1:]):
            for i in range(n):
                k = (i + 1) % n
                quad = [low[i], low[k], high[k], high[i]]
                normal = _unit(_cross(_sub(quad[1], quad[0]), _sub(quad[3], quad[0])))
                if _dot(normal, _sub(quad[0], (x, quad[0][1] - .01, z))) < 0:
                    normal = tuple(-c for c in normal)
                self.face(quad, normal, tint, 'rock', 0)
        top = rings[-1]
        for i in range(n):
            self.face([(x, height, z), top[i], top[(i + 1) % n]], (0, 1, 0), tint, 'rock', 0)
        return self

    def mesh(self, ground_shade=False):
        """`ground_shade` darkens vertices near y = 0, a cheap ambient occlusion."""
        if ground_shade:
            self.colors = [c if c[3] == GLOW else (*(k * (.5 + .5 * min(1, max(0, v[1]) / 1.1)) for k in c[:3]), c[3])
                           for c, v in zip(self.colors, self.verts)]
        return Mesh(vertices=self.verts, triangles=self.tris, normals=self.normals, uvs=self.uvs, colors=self.colors)


def ground_mesh(x0, x1, length, tint, y=0.0, scale=5.0):
    c = col(tint)
    return Mesh(vertices=[(x0, y, 0), (x1, y, 0), (x1, y, length), (x0, y, length)], triangles=[0, 1, 2, 0, 2, 3],
                normals=[(0, 1, 0)] * 4, colors=[(c[0], c[1], c[2], 0)] * 4,
                uvs=[(x0 / scale, 0), (x1 / scale, 0), (x1 / scale, length / scale), (x0 / scale, length / scale)])


def glow_mesh(points, size):
    """Many camera-facing glow quads in one draw call."""
    verts, uvs, tris, h = [], [], [], size / 2
    for x, y, z in points:
        i = len(verts)
        verts += [(x - h, y - h, z), (x + h, y - h, z), (x + h, y + h, z), (x - h, y + h, z)]
        uvs += [(0, 0), (1, 0), (1, 1), (0, 1)]
        tris += [i, i + 1, i + 2, i, i + 2, i + 3]
    return Mesh(vertices=verts, triangles=tris, uvs=uvs)


# --- interface art ----------------------------------------------------------
def _rounded(size, radius):
    mask = Image.new('L', (size[0] * 2, size[1] * 2))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0] * 2 - 1, size[1] * 2 - 1), radius * 2, fill=255)
    return mask.resize(size, Image.LANCZOS)


def _brass(size):
    """Brushed brass: a vertical sheen plus horizontal scratches."""
    w, h = size
    sheen = Image.new('L', (1, h))
    for y in range(h):
        sheen.putpixel((0, y), int(150 + 80 * math.cos(y / h * math.tau * 1.1)))
    grey = _mix(sheen.resize(size), noise(size, 1, 30, (40, 1)))
    return Image.merge('RGB', [grey.point(lambda v, k=k: min(255, int(v * k))) for k in (1.02, .78, .42)])


def plate_texture(size, windows=()):
    """Locomotive instrument plate: brass rim, dark enamel, recessed readouts."""
    img = _brass(size).convert('RGBA')
    img.putalpha(_rounded(size, 26))
    w, h = size
    enamel = Image.merge('RGB', [noise(size, 2, 8).point(lambda v, k=k: int(v * k)) for k in (.27, .25, .32)])
    inner = (w - 20, h - 20)
    img.paste(enamel.resize(inner), (10, 10), _rounded(inner, 18))
    d = ImageDraw.Draw(img)
    for x0, x1 in windows:
        d.rounded_rectangle((x0 - 4, 44, x1 + 4, h - 22), 12, fill=(166, 124, 62, 255))
        for i in range(h - 74):                              # recessed: dark at the top
            v = int(14 + 20 * i / (h - 74))
            d.line((x0 + 4, 48 + i, x1 - 4, 48 + i), fill=(v, v, v + 6, 255))
    for x in (24, w - 24):
        for y in (24, h - 24):
            d.ellipse((x - 7, y - 7, x + 7, y + 7), fill=(214, 168, 92, 255), outline=(70, 48, 24, 255))
            d.line((x - 4, y - 3, x + 4, y + 3), fill=(70, 48, 24, 255), width=2)
    return Texture(img, filtering='bilinear')


def paper_texture(size, header):
    """Kraft-paper waybill with worn edges and an inked header band."""
    w, h = size
    fibre = _mix(noise(size, 2, 18), noise(size, 90, 22), noise(size, 3, 14, (8, 1)))
    img = Image.merge('RGB', [fibre.point(lambda v, k=k: max(0, min(255, int(k + (v - 128) * .5)))) for k in (228, 207, 170)])
    ink = Image.merge('RGB', [fibre.point(lambda v, k=k: max(0, min(255, int(k + (v - 128) * .7)))) for k in (150, 56, 34)])
    img.paste(ink.crop((0, 0, w, header)), (0, 0))
    edge = Image.new('L', size, 255)
    ImageDraw.Draw(edge).rectangle((14, 14, w - 15, h - 15), fill=0)
    img = Image.composite(Image.new('RGB', size, (92, 62, 38)), img, edge.filter(ImageFilter.GaussianBlur(12)).point(lambda v: v // 2))
    img = img.convert('RGBA')
    img.putalpha(_rounded(size, 14))
    return Texture(img, filtering='bilinear')


def coin_icon():
    img = Image.new('RGBA', (128, 128))
    d = ImageDraw.Draw(img)
    d.ellipse((4, 4, 124, 124), fill=(120, 74, 24, 255))
    d.ellipse((8, 6, 120, 118), fill=(232, 176, 74, 255))
    d.ellipse((22, 20, 106, 104), fill=(178, 120, 42, 255))
    d.ellipse((25, 24, 106, 105), fill=(214, 156, 60, 255))
    d.polygon(((64, 34), (90, 63), (64, 92), (38, 63)), fill=(255, 222, 140, 255), outline=(140, 90, 30, 255))
    return Texture(img, filtering='bilinear')
