import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".deps"))
from PIL import Image, ImageDraw, ImageFont
im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
d = ImageDraw.Draw(im)
d.rounded_rectangle((5, 5, 251, 251), radius=56, fill="#173f37")
d.rounded_rectangle((25, 25, 231, 231), radius=40, outline="#cdb175", width=3)
font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 146)
d.text((128, 122), "昱", font=font, anchor="mm", fill="#e6cf9f")
im.save(ROOT / "app.ico", sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
