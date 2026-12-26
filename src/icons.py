"""Iconos de los controles, dibujados en grande para que salgan suaves."""
import colorsys
import math

from PIL import Image, ImageDraw, ImageTk

CLEAR = (0, 0, 0, 0)


def shape(kind, color, big):
    """Imagen RGBA cuadrada de lado `big` con el dibujo en `color`."""
    image = Image.new("RGBA", (big, big), CLEAR)
    draw = ImageDraw.Draw(image)

    def scaled(*values):
        return [v * big for v in values]

    def box(*corners):
        draw.rectangle(scaled(*corners), fill=color)

    def poly(*points):
        draw.polygon([(x * big, y * big) for x, y in points], fill=color)

    def star(cx, cy, outer, inner, points=5):
        turn = math.pi / points
        poly(*((cx + math.sin(i * turn) * (inner if i % 2 else outer),
                cy - math.cos(i * turn) * (inner if i % 2 else outer))
               for i in range(points * 2)))

    if kind == "circle":
        draw.ellipse((0, 0, big - 1, big - 1), fill=color)
    elif kind == "pause":
        box(0.33, 0.29, 0.44, 0.71)
        box(0.56, 0.29, 0.67, 0.71)
    elif kind == "play":
        poly((0.37, 0.28), (0.37, 0.72), (0.73, 0.5))
    elif kind == "prev":
        box(0.08, 0.14, 0.23, 0.86)
        poly((0.94, 0.14), (0.94, 0.86), (0.23, 0.5))
    elif kind == "next":
        box(0.77, 0.14, 0.92, 0.86)
        poly((0.06, 0.14), (0.06, 0.86), (0.77, 0.5))
    elif kind == "star":
        star(0.5, 0.53, 0.50, 0.22)
    elif kind == "effect":          # destellos
        star(0.40, 0.58, 0.40, 0.11, 4)
        star(0.77, 0.24, 0.23, 0.06, 4)
    elif kind == "colors":          # paleta de pintor
        draw.ellipse(scaled(0.02, 0.06, 0.98, 0.94), fill=color)
        for x, y, r in ((0.30, 0.33, 0.09), (0.56, 0.25, 0.09),
                        (0.77, 0.44, 0.09), (0.30, 0.63, 0.09),
                        (0.69, 0.78, 0.15)):
            draw.ellipse(scaled(x - r, y - r, x + r, y + r), fill=CLEAR)
    elif kind == "volume":
        poly((0.04, 0.34), (0.22, 0.34), (0.48, 0.10), (0.48, 0.90),
             (0.22, 0.66), (0.04, 0.66))
        for radius in (0.20, 0.38):
            draw.arc(scaled(0.50 - radius, 0.50 - radius,
                            0.50 + radius, 0.50 + radius),
                     -48, 48, fill=color, width=max(1, int(0.09 * big)))
    return image


def photo(image, size):
    return ImageTk.PhotoImage(image.resize((size, size), Image.LANCZOS))


def icon(kind, color, size):
    return photo(shape(kind, color, size * 4), size)


def sink(color, size):
    """El icono se hunde y vuelve."""
    base = shape("effect", color, size * 4)
    frames = []
    for scale in (0.82, 0.62, 0.55, 0.70, 0.92, 1.08):
        side = int(size * 4 * scale)
        small = base.resize((side, side), Image.LANCZOS)
        out = Image.new("RGBA", (size * 6, size * 6), CLEAR)
        # al hundirse también baja un poco
        drop = int(size * 4 * max(0.0, 1 - scale) * 0.3)
        out.paste(small, ((size * 6 - side) // 2,
                          (size * 6 - side) // 2 + drop))
        frames.append(photo(out, size * 3 // 2))
    return frames


def wobble(color, size):
    """La estrella se inclina hacia un lado y otro."""
    base = shape("star", color, size * 4)
    out = []
    for angle in (22, 26, 8, -18, -22, -6, 14, 8, -8, -3):
        canvas = Image.new("RGBA", (size * 6, size * 6), CLEAR)
        canvas.paste(base, (size, size))
        out.append(photo(canvas.rotate(angle, resample=Image.BICUBIC),
                         size * 3 // 2))
    return out


def rainbow(color, size, steps=12):
    """Un arcoíris barre la paleta de izquierda a derecha."""
    big = size * 4
    plain = shape("colors", color, big)
    gradient = Image.new("RGBA", (big, big))
    draw = ImageDraw.Draw(gradient)
    for x in range(big):
        r, g, b = colorsys.hsv_to_rgb(0.85 * x / big, 0.85, 1.0)
        draw.line((x, 0, x, big), fill=(int(r * 255), int(g * 255),
                                        int(b * 255), 255))
    frames = []
    for i in range(1, steps + 1):
        # entra por la izquierda y sale por la derecha
        edge = int(big * 2 * i / steps)
        window = Image.new("L", (big, big), 0)
        ImageDraw.Draw(window).rectangle((edge - big, 0, edge, big), fill=255)
        mixed = Image.composite(gradient, plain, window)
        mixed.putalpha(plain.getchannel("A"))
        frames.append(photo(mixed, size))
    return frames
