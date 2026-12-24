"""Generate a multi-resolution application icon from the console's geometric bird mark."""

import sys
from pathlib import Path

from PIL import Image, ImageDraw

img = Image.new("RGBA", (512, 512))
d = ImageDraw.Draw(img)
d.rounded_rectangle((10, 10, 502, 502), radius=135, fill="#185a49")
d.ellipse((245, 104, 398, 257), fill="#fff7de")
d.polygon([(396, 164), (454, 193), (381, 211)], fill="#e9aa57")
d.ellipse((326, 143, 352, 169), fill="#153a30")
d.ellipse((116, 185, 380, 362), fill="#fff7de")
d.polygon([(72, 390), (129, 236), (258, 167), (308, 189), (233, 314)], fill="#fff7de")
d.ellipse((142, 204, 301, 296), fill="#9ebf8c")
d.polygon([(89, 331), (150, 233), (263, 266)], fill="#9ebf8c")
d.line([(140, 400), (392, 372)], fill="#d5ba83", width=15)
img.save(Path(sys.argv[1]), format="ICO", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
