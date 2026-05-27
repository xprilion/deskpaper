"""
desk-paper renderer

Renders a 400x300 1-bit image using Pillow, then sends it
to the ESP32-S3 e-paper display server via HTTP POST.

Usage:
    uv run python src/render.py [ESP32_IP]

If no IP is given, defaults to the value in EPAPER_HOST below.
"""

import sys
from datetime import datetime

import requests
from PIL import Image, ImageDraw, ImageFont

# -- Configuration --
EPAPER_HOST = "192.168.0.67"  # ESP32-S3 on local WiFi
EPAPER_PORT = 80
WIDTH = 400
HEIGHT = 300


def get_font(size):
    """Try to load a nice system font, fall back to default."""
    font_paths = [
        # macOS
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/SFNSMono.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/Supplemental/Courier New.ttf",
        # Linux
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for path in font_paths:
        try:
            return ImageFont.truetype(path, size)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


def render_demo():
    """Render a demo dashboard image."""
    img = Image.new("1", (WIDTH, HEIGHT), 1)  # 1-bit, white background
    draw = ImageDraw.Draw(img)

    font_big = get_font(36)
    font_med = get_font(20)
    font_small = get_font(14)

    # Title bar
    draw.rectangle([0, 0, WIDTH, 50], fill=0)  # black bar
    draw.text((10, 8), "desk-paper", font=font_big, fill=1)  # white text

    # Current time
    now = datetime.now()
    time_str = now.strftime("%H:%M")
    date_str = now.strftime("%A, %B %d, %Y")
    draw.text((WIDTH - 100, 12), time_str, font=font_med, fill=1)

    # Date
    draw.text((10, 60), date_str, font=font_med, fill=0)

    # Separator line
    draw.line([(10, 88), (WIDTH - 10, 88)], fill=0, width=2)

    # Info section
    y = 100
    draw.text((10, y), "Display: 4.2\" e-Paper V2 (400x300)", font=font_small, fill=0)
    y += 22
    draw.text((10, y), "Board:   ESP32-S3-WROOM-N16R8", font=font_small, fill=0)
    y += 22
    draw.text((10, y), "Server:  MicroPython WiFi display server", font=font_small, fill=0)
    y += 22
    draw.text((10, y), "Client:  Python + Pillow rendering", font=font_small, fill=0)

    # Shapes demo section
    y += 40
    draw.text((10, y), "Shapes:", font=font_med, fill=0)

    # Rectangle
    draw.rectangle([10, y + 30, 70, y + 80], outline=0, width=2)
    draw.text((20, y + 85), "rect", font=font_small, fill=0)

    # Filled rectangle
    draw.rectangle([90, y + 30, 150, y + 80], fill=0)
    draw.text((95, y + 85), "filled", font=font_small, fill=0)

    # Circle
    draw.ellipse([170, y + 30, 230, y + 80], outline=0, width=2)
    draw.text((178, y + 85), "circle", font=font_small, fill=0)

    # Filled circle
    draw.ellipse([250, y + 30, 310, y + 80], fill=0)
    draw.text((255, y + 85), "filled", font=font_small, fill=0)

    # Lines
    draw.line([(330, y + 30), (390, y + 80)], fill=0, width=2)
    draw.line([(390, y + 30), (330, y + 80)], fill=0, width=2)
    draw.text((340, y + 85), "lines", font=font_small, fill=0)

    # Footer
    draw.line([(10, HEIGHT - 25), (WIDTH - 10, HEIGHT - 25)], fill=0, width=1)
    draw.text(
        (10, HEIGHT - 20),
        "Rendered: " + now.strftime("%Y-%m-%d %H:%M:%S"),
        font=font_small,
        fill=0,
    )

    return img


def send_to_display(img, host, port=80):
    """Convert a 1-bit Pillow image to raw bytes and POST to the display server."""
    if img.mode != "1":
        img = img.convert("1")

    raw = img.tobytes()
    expected = WIDTH * HEIGHT // 8
    assert len(raw) == expected, f"Image size mismatch: {len(raw)} != {expected}"

    url = f"http://{host}:{port}/display"
    print(f"Sending {len(raw)} bytes to {url} ...")
    resp = requests.post(url, data=raw, headers={"Content-Type": "application/octet-stream"})
    print(f"Response: {resp.status_code} {resp.text}")
    return resp


def main():
    host = sys.argv[1] if len(sys.argv) > 1 else EPAPER_HOST

    print(f"Rendering demo image ({WIDTH}x{HEIGHT}) ...")
    img = render_demo()

    # Save a local preview
    preview_path = "preview.png"
    img.save(preview_path)
    print(f"Preview saved to {preview_path}")

    print(f"Sending to e-paper at {host} ...")
    send_to_display(img, host)
    print("Done!")


if __name__ == "__main__":
    main()
