"""Shows a picture on the SimpleCam camera.

    python send_picture.py                        color bars with a moving box (nothing to install)
    python send_picture.py photo.jpg              your own picture (needs: pip install pillow)
    python send_picture.py photo.jpg --rotate 90  turned clockwise
"""
import argparse
import sys
import time

from simplecam import SimpleCam

W, H = 1280, 720
# White, yellow, cyan, green, magenta, red, blue, black - as (B, G, R)
BARS = [(255, 255, 255), (0, 255, 255), (255, 255, 0), (0, 255, 0),
        (255, 0, 255), (0, 0, 255), (255, 0, 0), (0, 0, 0)]


def color_bars(step):
    """Colour bars with an orange box that moves, so you can see it is live."""
    row = b"".join(bytes(c) * (W // 8) for c in BARS)
    box, y = 120, H - 200
    x = (step * 12) % (W - box)
    boxed = row[:x * 3] + bytes((0, 140, 255)) * box + row[(x + box) * 3:]
    return row * y + boxed * box + row * (H - y - box)


def load_picture(path, rotate):
    try:
        from PIL import Image, ImageOps
    except ImportError:
        sys.exit("Showing your own picture needs Pillow. Run:  python -m pip install pillow")
    try:
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
    except OSError as e:
        sys.exit(f"Could not open the picture: {e}")
    if rotate:
        im = im.rotate(-rotate, expand=True)
    im.thumbnail((1920, 1080) if im.width >= im.height else (1080, 1920))
    return im.tobytes("raw", "BGR"), im.width, im.height


def main():
    ap = argparse.ArgumentParser(description="Show a picture on the SimpleCam camera")
    ap.add_argument("picture", nargs="?", help="image file (default: color bars)")
    ap.add_argument("--rotate", type=int, choices=(0, 90, 180, 270), default=0, help="degrees clockwise")
    args = ap.parse_args()

    picture = load_picture(args.picture, args.rotate) if args.picture else None
    cam = SimpleCam()
    print(f"Sending {args.picture or 'color bars'} to SimpleCam. Press Ctrl+C to stop.")
    step = 0
    try:
        while True:
            cam.send(*(picture or (color_bars(step), W, H)))
            step += 1
            time.sleep(1 / 30)
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main()
