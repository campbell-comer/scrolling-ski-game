"""
assets.py – visual assets for the ski game.

Sprites are loaded unrotated so game objects can tilt dynamically with terrain.
The background is a static composite of sky/moon/clouds/mountains/hills/trees
plus a snow base fill; the live snow surface polygon is drawn by game.py.

Returned keys from load_assets()
----------------------------------
background  : Surface (w x h)  – static scene without snow polygon
skier       : dict  state -> Surface (SRCALPHA, unrotated)
tree        : Surface (SRCALPHA, unrotated)
large_tree  : Surface (SRCALPHA, unrotated)
rock        : Surface (SRCALPHA, unrotated)
large_rock  : Surface (SRCALPHA, unrotated)
log         : Surface (SRCALPHA, unrotated)
ramp        : Surface (SRCALPHA, unrotated)
"""

import math
import os
import pygame

# Paths to the asset subdirectories
_ASSET_DIR     = os.path.join(os.path.dirname(__file__), "assets")
_BG_DIR        = os.path.join(_ASSET_DIR, "background")
_OBSTACLES_DIR = os.path.join(_ASSET_DIR, "obstacles")
_FEATURES_DIR  = os.path.join(_ASSET_DIR, "features")
_PLAYER_DIR    = os.path.join(_ASSET_DIR, "player")

# Colors used when compositing the background snow base fill
_SNOW_BRIGHT = (240, 248, 255)
_SNOW_SHADOW = (190, 215, 238)


# ── Public API ────────────────────────────────────────────────────────────────

def load_assets(w, h):
    """Load and scale all game assets. Call after pygame.init()."""
    # Reference y for anchoring background layers; matches the terrain start height
    snow_y_ref = int(h * 0.68)
    return {
        "background": _make_background(w, h, snow_y_ref),
        # Each skier sprite is a different pose — selection is driven by player state
        "skier": {
            "standing":       _load_scaled(_PLAYER_DIR, "skier_standing.png",       75),
            "light_crouch":   _load_scaled(_PLAYER_DIR, "skier_light_crouch.png",   68),
            "deep_crouch":    _load_scaled(_PLAYER_DIR, "skier_deep_crouch.png",    60),
            "landing_crouch": _load_scaled(_PLAYER_DIR, "skier_landing_crouch.png", 65),
            "midair_tuck":    _load_scaled(_PLAYER_DIR, "skier_midair_tuck.png",    65),
        },
        # Obstacle sprites — all loaded unrotated; rotation happens at runtime
        "tree":       _load_scaled(_OBSTACLES_DIR, "small_tree.png",   82),
        "large_tree": _load_scaled(_OBSTACLES_DIR, "large_tree.png",  112),
        "rock":       _load_scaled(_OBSTACLES_DIR, "small_rock.png",   52),
        "large_rock": _load_scaled(_OBSTACLES_DIR, "large_rock.png",   84),
        "log":        _load_scaled(_OBSTACLES_DIR, "log.png",          42),
        "ramp":        _load_scaled(_FEATURES_DIR, "jump_ramp.png",    60),
        # Chasm assets are scaled to a fixed width; height is adjusted at spawn time
        "chasm_small": _load_chasm(_FEATURES_DIR,  "chasm_small.png", 500),
        "chasm_large": _load_chasm(_FEATURES_DIR,  "chasm_large.png", 700),
    }


# ── Rotation cache (shared by obstacle.py and player.py) ─────────────────────

# Stores already-computed (trimmed_surf, foot_x, foot_y) tuples keyed by
# (surface id, rounded angle) so the same rotation is never computed twice
_ROT_CACHE: dict = {}


def rotated_sprite(base_surf, angle_deg):
    """Return (trimmed_surf, foot_x, foot_y).

    foot_x is the horizontal position of the bottom-centre of the original image
    within the rotated surface (used for terrain queries).
    foot_y is the ACTUAL trimmed height of the rotated surface — the lowest visible
    pixel row — so that placing the sprite at (x, ground_y - foot_y) puts its
    bottom edge exactly on the snow surface with no sinking.

    Usage:
        surf, fx, fy = rotated_sprite(base, angle)
        blit_pos = (screen_x, ground_y - fy)         # y anchored to ground
        foot_world_x = world_x + fx                  # terrain query point
    """
    # Round angle to nearest 0.5° to maximise cache reuse without visible stepping
    key = (id(base_surf), round(angle_deg * 2) / 2)
    if key not in _ROT_CACHE:
        a_rad   = math.radians(angle_deg)
        h0      = base_surf.get_height()
        # pygame.transform.rotate rotates counter-clockwise, so negate for CW tilt
        rot     = pygame.transform.rotate(base_surf, -round(angle_deg * 2) / 2)
        new_w   = rot.get_width()
        # Remove empty transparent rows at the bottom to get the true lowest pixel
        trimmed = trim_bottom(rot)
        # foot_x: horizontal projection of original bottom-centre into rotated frame
        # Formula derived from rotating the point (0, h0/2) relative to sprite centre
        foot_x  = new_w / 2 + h0 / 2 * math.sin(a_rad)
        # foot_y: actual bottom of visible content — prevents ski tips from sinking
        # below the snow surface regardless of rotation angle
        foot_y  = float(trimmed.get_height())
        _ROT_CACHE[key] = (trimmed, foot_x, foot_y)
    return _ROT_CACHE[key]


# ── Sprite helpers ────────────────────────────────────────────────────────────

def trim_bottom(surf):
    """Remove fully-transparent rows from the bottom of a surface."""
    w, h = surf.get_size()
    # Sample a sparse set of x columns for speed on wide sprites
    xs = range(0, w, max(1, w // 64))
    for y in range(h - 1, -1, -1):
        # Stop at the first row that has any non-transparent pixel
        if any(surf.get_at((x, y))[3] > 8 for x in xs):
            if y == h - 1:
                return surf   # nothing to trim
            # Crop and return a new surface that ends at this row
            out = pygame.Surface((w, y + 1), pygame.SRCALPHA)
            out.blit(surf, (0, 0))
            return out
    return surf


def _trim_vert(surf):
    """Remove fully-transparent rows from both the top and bottom of a surface."""
    w, h = surf.get_size()
    xs   = range(0, w, max(1, w // 64))
    # Find the first and last rows that contain opaque pixels
    top  = next((y for y in range(h)             if any(surf.get_at((x, y))[3] > 8 for x in xs)), None)
    bot  = next((y for y in range(h - 1, -1, -1) if any(surf.get_at((x, y))[3] > 8 for x in xs)), None)
    if top is None or bot is None or (top == 0 and bot == h - 1):
        return surf   # already tight or completely empty
    new_h = bot - top + 1
    out   = pygame.Surface((w, new_h), pygame.SRCALPHA)
    # Shift the content up to remove the transparent top padding
    out.blit(surf, (0, -top))
    return out


def _load_scaled(directory, filename, target_h):
    # Load the image, trim empty bottom rows, then scale to the target height
    raw            = pygame.image.load(os.path.join(directory, filename)).convert_alpha()
    raw            = trim_bottom(raw)
    orig_w, orig_h = raw.get_size()
    # Maintain aspect ratio when scaling
    target_w       = int(orig_w * target_h / orig_h)
    scaled         = pygame.transform.smoothscale(raw, (target_w, target_h))
    # Blit onto a new surface to guarantee the alpha channel is clean
    out            = pygame.Surface((target_w, target_h), pygame.SRCALPHA)
    out.blit(scaled, (0, 0))
    return out


def _load_chasm(directory, filename, target_w):
    """Load a chasm sprite, trim transparent padding, scale to target width.

    Height is kept proportional to the trimmed content. Chasm.__init__ rescales
    the height at runtime so the cliff walls fill from snow surface to screen bottom.
    """
    raw            = pygame.image.load(os.path.join(directory, filename)).convert_alpha()
    # Trim both top and bottom so the content region is exactly known
    raw            = _trim_vert(raw)
    orig_w, orig_h = raw.get_size()
    # Scale to the desired width while preserving aspect ratio
    target_h       = int(orig_h * target_w / orig_w)
    return pygame.transform.smoothscale(raw, (target_w, target_h))


# ── Background ────────────────────────────────────────────────────────────────

def _make_background(w, h, snow_y_ref):
    """Static background: sky layers + a solid snow base fill (no slope polygon)."""

    def load_bg(name):
        return pygame.image.load(os.path.join(_BG_DIR, name)).convert_alpha()

    surf = pygame.Surface((w, h))

    # Sky — stretched to fill the entire screen behind everything else
    sky = pygame.transform.smoothscale(load_bg("background_sky.png"), (w, h))
    surf.blit(sky, (0, 0))

    # Moon — fixed size in the upper-right corner
    moon   = _trim_vert(load_bg("moon.png"))
    moon_w = int(moon.get_width() * 52 / moon.get_height())
    moon   = pygame.transform.smoothscale(moon, (moon_w, 52))
    surf.blit(moon, (w - 95, 14))

    # Clouds — three instances placed at different positions and widths for variety
    cloud_raw = _trim_vert(load_bg("background_cloud.png"))
    for cx, cy, cw in [(55, 28, 148), (330, 10, 112), (552, 46, 128)]:
        ch = int(cw * cloud_raw.get_height() / cloud_raw.get_width())
        surf.blit(pygame.transform.smoothscale(cloud_raw, (cw, ch)), (cx, cy))

    # Snow base fill — vertical gradient from 55% down so no sky shows behind the terrain polygon
    fill_y = int(h * 0.55)
    for y in range(fill_y, h):
        t = (y - fill_y) / max(h - fill_y, 1)
        r = int(_SNOW_BRIGHT[0] + (_SNOW_SHADOW[0] - _SNOW_BRIGHT[0]) * t)
        g = int(_SNOW_BRIGHT[1] + (_SNOW_SHADOW[1] - _SNOW_BRIGHT[1]) * t)
        b = int(_SNOW_BRIGHT[2] + (_SNOW_SHADOW[2] - _SNOW_BRIGHT[2]) * t)
        pygame.draw.line(surf, (r, g, b), (0, y), (w, y))

    # Mountains — anchored just above the snow reference line
    mtn   = _trim_vert(load_bg("background_mountains.png"))
    mtn_h = int(w * mtn.get_height() / mtn.get_width())
    surf.blit(pygame.transform.smoothscale(mtn, (w, mtn_h)), (0, snow_y_ref - mtn_h + 8))

    # Snowy hills — layered in front of the mountains for depth
    hills   = _trim_vert(load_bg("background_snowy_hills.png"))
    hills_h = int(w * hills.get_height() / hills.get_width())
    surf.blit(pygame.transform.smoothscale(hills, (w, hills_h)), (0, snow_y_ref - hills_h + 18))

    # Background trees — closest layer to the player, drawn last
    trees   = _trim_vert(load_bg("background_trees.png"))
    trees_h = int(w * trees.get_height() / trees.get_width())
    surf.blit(pygame.transform.smoothscale(trees, (w, trees_h)), (0, snow_y_ref - trees_h + 25))

    return surf
