"""Parked (P) and reverse (R) car pictures for the Grandeur IG hybrid.

Used only when the car fingerprint is HYUNDAI_AZERA_HEV_6TH_GEN. Every other car keeps the existing screens.
"""
from pathlib import Path

import pyray as rl

GRANDEUR_FINGERPRINTS = ("HYUNDAI_AZERA_HEV_6TH_GEN",)
IMAGE_DIR = Path(__file__).resolve().parent / "assets" / "images"

# Grandeur IG: 4.93 x 1.87 m. Wheelbase and steer ratio are the opendbc values for this fingerprint.
LENGTH_M = 4.93
WHEELBASE_M = 2.885
STEER_RATIO = 14.5
REAR_BUMPER_Y_M = -LENGTH_M / 2
REAR_AXLE_Y_M = REAR_BUMPER_Y_M + 1.12
HALF_WIDTH_M = 0.93
PARK_MAX_WIDTH = 760.0
_BODY_HEIGHT_M = 0.6  # height at which the top view picture is placed in the 3D scene


def is_grandeur(state) -> bool:
    return getattr(state, "car_fingerprint", "") in GRANDEUR_FINGERPRINTS


def texture(cache: dict, name: str):
    """Load a bundled picture once. A failure is remembered so the screen falls back without retrying each frame."""
    if name not in cache:
        cache[name] = None
        path = IMAGE_DIR / name
        if path.is_file():
            loaded = rl.load_texture(str(path))
            if loaded.width > 0:
                rl.gen_texture_mipmaps(loaded)
                rl.set_texture_filter(loaded, rl.TextureFilter.TEXTURE_FILTER_TRILINEAR)
                cache[name] = loaded
        if cache[name] is None:
            print(f"Grandeur picture unavailable: {path}", flush=True)
    return cache[name]


def unload(cache: dict) -> None:
    for loaded in cache.values():
        if loaded is not None:
            rl.unload_texture(loaded)
    cache.clear()


def backlight(cx: float, cy: float, rx: float, ry: float) -> None:
    """Soft light behind the black paint so the car stands out on the dark theme."""
    for i in range(14):
        k = 1.0 - i * 0.06
        rl.draw_ellipse(int(cx), int(cy), int(rx * k), int(ry * k), rl.Color(150, 175, 215, 7))


def reverse_sprite(cache: dict, camera, width: int, height: int):
    """(texture, screen rectangle) of the top view, front to the left, matching the reverse camera."""
    picture = texture(cache, "grandeur_top.png")
    if picture is None:
        return None
    front, rear = (rl.get_world_to_screen_ex(rl.Vector3(0.0, y, _BODY_HEIGHT_M), camera, width, height)
                   for y in (LENGTH_M / 2, REAR_BUMPER_Y_M))
    w = rear.x - front.x
    h = w * picture.height / picture.width
    return picture, (front.x, (front.y + rear.y - h) / 2, w, h)
