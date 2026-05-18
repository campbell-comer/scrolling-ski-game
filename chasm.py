import pygame

# Gap boundaries as fractions of the original (unscaled) PNG width.
# These mark where the open void starts and ends inside each chasm sprite.
_SMALL_GAP_START = 343 / 866    # ~0.396 — left edge of the open void
_SMALL_GAP_END   = 529 / 866    # ~0.611 — right edge of the open void
_LARGE_GAP_START = 634 / 2172   # ~0.292
_LARGE_GAP_END   = 1615 / 2172  # ~0.743

# First/last column of opaque cliff-wall content (wider than the open gap).
# Used to determine how much of the background the asset covers.
_SMALL_INNER_LEFT  = 190 / 866   # ~0.219
_SMALL_INNER_RIGHT = 676 / 866   # ~0.781
_LARGE_INNER_LEFT  =  23 / 2172  # ~0.011
_LARGE_INNER_RIGHT = 2151 / 2172 # ~0.990

# Cliff tops protrude this many px above the flat snow surface so they look embedded
_PROTRUDE = 10

# Dark fill colors used to paint the void behind the cliff sprite
_VOID_DARK  = (8,  12, 38)   # near-black base layer
_VOID_MID   = (13, 20, 55)   # slightly lighter band at mid-depth
_VOID_DEEP  = (18, 28, 68)   # lightest band at the deepest point


class Chasm:
    """A gap in the terrain rendered with a sprite asset."""

    def __init__(self, world_x, terrain, screen_h, surf,
                 gap_start_frac, gap_end_frac,
                 inner_left_frac, inner_right_frac):
        self.terrain  = terrain
        self.screen_h = screen_h

        # Convert the fractional measurements to pixel offsets once at spawn time
        base_w = surf.get_width()
        self._gap_left_px    = int(base_w * gap_start_frac)    # open void left edge
        self._gap_right_px   = int(base_w * gap_end_frac)      # open void right edge
        self._inner_left_px  = int(base_w * inner_left_frac)   # cliff body left edge
        self._inner_right_px = int(base_w * inner_right_frac)  # cliff body right edge
        self.asset_w = base_w

        self.world_x    = float(world_x)
        # flat_y stored in WORLD space so it stays correct as camera_y changes
        self.flat_y     = terrain._y_at_wx_raw(world_x)
        # Keep the unscaled source so height can be recalculated cheaply
        self._base_surf = surf

        # Initial height scaled to fill from the snow surface to the screen bottom
        self.asset_h = 0
        self.surf    = surf
        self._rescale()

    # ── geometry / rescaling ──────────────────────────────────────────────────

    def _rescale(self):
        """Rescale the cliff surface so it fills from the current screen fy to the
        screen bottom.  Called once at spawn and lazily when camera_y drifts >10 px."""
        # Convert the flat zone world y to the current screen y
        screen_fy    = int(self.flat_y - self.terrain.camera_y)
        # Height needed to reach from the snow surface all the way to the screen bottom
        needed_h     = max(1, self.screen_h - screen_fy + _PROTRUDE)
        self.surf    = pygame.transform.smoothscale(self._base_surf, (self.asset_w, needed_h))
        self.asset_h = needed_h
        # Remember what camera_y this scale was built for
        self._last_camera_y = self.terrain.camera_y

    @property
    def screen_x(self):
        """Screen x of the open gap's left edge (scrolls with the world offset)."""
        return self.world_x - self.terrain.world_offset

    @property
    def width(self):
        """Pixel width of the open gap — used for kill-zone and snow exclusion."""
        return self._gap_right_px - self._gap_left_px

    @property
    def _asset_screen_x(self):
        # The full asset starts further left than the gap edge, so offset by the margin
        return self.screen_x - self._gap_left_px

    def is_off_screen(self):
        # True once the entire asset has scrolled off the left edge
        return self._asset_screen_x + self.asset_w < 0

    def player_over(self, foot_sx):
        """True when the player's foot is above the open void."""
        sx = self.screen_x
        return sx < foot_sx < sx + self.width

    def player_in_wall(self, foot_sx, foot_sy):
        """True when the foot is inside a solid cliff-wall column (not the open gap)
        AND below the snow surface — only the subterranean rock body is lethal."""
        ax      = self._asset_screen_x
        # Fatal only when inside the cliff body, not over the open gap, and below the surface
        return (
            ax + self._inner_left_px  < foot_sx < ax + self._inner_right_px and
            not (self.screen_x < foot_sx < self.screen_x + self.width) and
            foot_sy > self.flat_y - self.terrain.camera_y
        )

    def snow_exclusion(self):
        """Screen x range to skip when drawing the snow surface lines above this chasm."""
        ax = self._asset_screen_x
        return ax + self._inner_left_px, ax + self._inner_right_px

    # ── drawing ───────────────────────────────────────────────────────────────

    def draw(self, screen):
        # Lazy rescale: if camera_y has shifted >10 px since last scale, redo it
        if abs(self.terrain.camera_y - self._last_camera_y) > 10:
            self._rescale()

        ax  = int(self._asset_screen_x)
        fy  = int(self.flat_y - self.terrain.camera_y)  # world y → screen y
        by  = fy - _PROTRUDE     # top of the cliff sprite (slightly above the snow)
        gx  = int(self.screen_x) # left edge of the open gap
        gw  = int(self.width)    # pixel width of the open gap
        gh  = self.screen_h - fy # pixel height from snow surface to screen bottom

        # 1. Dark fill behind the full inner area (cliff walls + gap) from the snow
        #    surface to the screen bottom — prevents snow polygon bleeding through
        #    semi-transparent cliff pixels.
        inner_x = ax + self._inner_left_px
        inner_w = self._inner_right_px - self._inner_left_px
        pygame.draw.rect(screen, _VOID_DARK, (inner_x, fy, inner_w, gh))

        # 2. Depth gradient layered on top of the dark base, covering only the open gap
        if gh > 0:
            mid_y  = fy + int(gh * 0.38)   # transition at ~38% depth
            deep_y = fy + int(gh * 0.72)   # darkest band starts at ~72% depth
            pygame.draw.rect(screen, _VOID_MID,  (gx, mid_y,  gw, self.screen_h - mid_y))
            pygame.draw.rect(screen, _VOID_DEEP, (gx, deep_y, gw, self.screen_h - deep_y))

        # 3. Blit the cliff asset last so it renders on top of the void fill
        screen.blit(self.surf, (ax, by))
