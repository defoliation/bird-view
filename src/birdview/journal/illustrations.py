"""Render a local vector field mark for an arriving bird without a painted plate."""

from colorsys import hls_to_rgb, rgb_to_hls
from random import Random


def tint(rgb, shift=0):
    h, l, s = rgb_to_hls(*(v / 255 for v in rgb))
    l = max(0.09, min(0.90, 0.09 + 0.84 * l + shift))
    s = min(0.72, max(0.08, s * 1.45))
    if max(rgb) - min(rgb) < 6:
        h = 0.59
    return "#" + "".join(f"{round(k * 255):02x}" for k in hls_to_rgb(h, l, s))


def emblem(profile):
    """Different poses, gradients and feather bands from the observed features."""
    rng = Random(profile["anchor"])
    head, wing, belly = profile.get("palette") or [[87, 89, 95], [106, 99, 88], [164, 158, 144]]
    w, h = profile.get("shape", [150, 100])
    spots = profile.get("spots", 0)
    pose = max(-23, min(17, round(19 * (w / h - 1.6))))
    tail = int(max(122, min(240, w / h * 95)))
    cap = sum(head) < sum(belly) - 65
    color = rng.choice(["#83a69d", "#daaf70", "#92abbd", "#cf8d70", "#bea4c6"])
    defs = ""
    for name, rgb in [("face", head), ("wing", wing), ("belly", belly)]:
        defs += f'<linearGradient id="{name}" x2="0.25" y2="1"><stop stop-color="{tint(rgb, 0.17)}"/><stop offset="1" stop-color="{tint(rgb, -0.04)}"/></linearGradient>'
    layers = []
    for j in range(4):
        for k in range(5 - j):
            x = 304 + j * 22 + k * 18
            y = 170 + j * 13 - k * 2
            layers.append(
                f'<path d="M{x} {y} q32 -14 56 16 q-8 18 -26 11 q-16 -6 -30 -27" fill="{tint(wing, rng.uniform(-0.1, 0.1))}" stroke="{tint(wing, 0.2)}" stroke-width="1.5"/>'
            )
    dots = ""
    if spots >= 3.5:
        for j in range(2 if spots < 6 else 4):
            for k in range(4):
                dots += f'<circle cx="{244 + 8 * k + 3 * j}" cy="{136 + j * 7 - k * 2}" r="2.5" fill="{tint(head, 0.44)}"/>'
    cheek = (
        f'<path d="M167 117 Q207 118 258 103 Q246 145 223 154 Q186 155 167 117" fill="{tint(belly, 0.14)}"/>'
        if cap
        else ""
    )
    sprig = "".join(
        f'<ellipse cx="{98 + 13 * k}" cy="{299 - 17 * k}" rx="8" ry="18" fill="{color}" transform="rotate({-42 if k % 2 else 48} {98 + 13 * k} {299 - 17 * k})"/>'
        for k in range(4)
    )
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 400">
<defs>{defs}</defs>
<rect width="600" height="400" fill="#faf5ea"/>
<circle fill="{color}" opacity=".34" cx="205" cy="157" r="129"/>
<path d="M-10 363 Q284 302 618 315" stroke="#917358" stroke-width="10" fill="none"/>
<path d="M65 351 L144 245" stroke="#917358" stroke-width="3"/>{sprig}
<g stroke="#865a42" stroke-width="5" fill="none" stroke-linecap="round">
<path d="M249 266 l21 54 -25 7 M292 264 l21 52 -25 5"/></g>
<g transform="rotate({pose} 289 207)">
<path d="M319 190 l{tail} 77 -8 23 -{tail} -49" fill="{tint(wing, -0.09)}"/>
<path d="M310 202 l{tail} 79 -8 17 -{tail} -57" fill="{tint(wing, -0.02)}"/>
<path d="M183 108 C180 154 151 195 187 246 Q235 324 405 223 Q344 149 257 121Z" fill="url(#belly)"/>
<path d="M168 111 C165 53 240 39 260 93 Q268 122 313 147 Q212 197 178 146 Z" fill="url(#face)"/>
<path d="M175 100 l-45 16 46 1" fill="#313331"/>{cheek}
<circle cx="194" cy="95" r="10.7" fill="#ae8863"/><circle cx="194" cy="95" r="8" fill="#221e19"/>
<circle cx="191" cy="92" r="2.6" fill="#fff"/>{dots}
<path d="M247 163 Q290 112 455 238 Q347 258 281 225 Q237 201 247 163Z" fill="url(#wing)"/>
{"".join(layers)}
<path d="M260 165 Q305 141 354 157" stroke="{tint(wing, 0.2)}" stroke-width="3" fill="none"/>
</g></svg>'''
