from PIL import Image, ImageDraw
from config import SPRITES_DIR

SPRITES = {
    "neutral": ((120, 150, 230, 235), "._."),
    "happy":   ((120, 210, 150, 235), "^_^"),
    "shy":     ((245, 160, 195, 235), ">///<"),
    "angry":   ((230, 100, 100, 235), ">_<"),
    "love":    ((255, 110, 170, 235), "<3"),
}

SPRITES_DIR.mkdir(parents=True, exist_ok=True)

for name, (color, face) in SPRITES.items():
    img = Image.new("RGBA", (300, 360), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # Силуэт-заглушка
    draw.ellipse((75, 40, 225, 190), fill=color, outline=(255, 255, 255, 220), width=4)
    draw.rounded_rectangle((65, 195, 235, 350), radius=40, fill=color, outline=(255, 255, 255, 220), width=4)
    draw.text((130, 105), face, fill=(255, 255, 255, 255))
    draw.text((115, 260), name.upper(), fill=(255, 255, 255, 255))
    img.save(SPRITES_DIR / f"{name}.png")

# Сердечко для анимации
heart = Image.new("RGBA", (96, 96), (0, 0, 0, 0))
hdraw = ImageDraw.Draw(heart)
hdraw.ellipse((12, 16, 52, 56), fill=(255, 50, 100, 255))
hdraw.ellipse((44, 16, 84, 56), fill=(255, 50, 100, 255))
hdraw.polygon([(14, 42), (82, 42), (48, 86)], fill=(255, 50, 100, 255))
heart.save(SPRITES_DIR / "heart.png")

print(f"Заглушки созданы в {SPRITES_DIR}")