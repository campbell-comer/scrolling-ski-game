import math
import random

# Each entry describes one category of terrain slope.
# (name, min_angle_deg, max_angle_deg, min_len_px, max_len_px, base_weight)
# All angles are positive — the mountain only descends, never goes uphill.
_SEGS = [
    ("roll",      2,   9,  100,  260, 2),  # natural terrain rolls — brief breathers
    ("gentle",    9,  18,  220,  560, 3),
    ("moderate", 18,  30,  280,  720, 5),  # backbone of most runs
    ("steep",    30,  44,  220,  520, 4),
    ("cliff",    44,  58,   80,  200, 1),
]

# Additive adjustments to the base weights for each difficulty level.
# Positive = more likely, negative = less likely. Order mirrors _SEGS.
_DIFFICULTY_BIAS = {
    "easy":   ( 3,  3,  1, -1, -2),   # favour gentle rolls, suppress cliffs
    "medium": ( 1,  1,  3,  2, -1),   # balanced with more moderate/steep
    "hard":   (-1, -2,  2,  5,  4),   # heavy bias toward steep and cliff sections
}

# After a chasm flat zone, blend back to natural terrain over this many world-px.
_FLAT_TRANSITION_PX = 200


class _Segment:
    # Horizontal spacing between entries in the precomputed height lookup table
    _STEP = 6  # px between precomputed dy-table entries

    def __init__(self, start_wx, start_y, start_angle, end_angle, length):
        # World x where this segment begins and ends
        self.start_wx    = float(start_wx)
        self.start_y     = float(start_y)       # world y at the left edge
        self.start_angle = float(start_angle)   # slope angle at the left edge (degrees)
        self.end_angle   = float(end_angle)      # slope angle at the right edge
        self.length      = float(max(length, 1))
        self.end_wx      = self.start_wx + self.length
        # Precompute a cumulative-drop table so y_at() is fast (no re-integration)
        self._dy_table, self._grid_end = self._build()
        # World y at the right edge — used to chain segments together seamlessly
        self.end_y = self.start_y + self._dy_table[-1]

    def _build(self):
        # Walk along the segment in _STEP-px increments, accumulating vertical drop
        n_inner  = int(self.length / self._STEP)
        grid_end = n_inner * self._STEP       # how far the regular grid reaches
        dy_table = [0.0] * (n_inner + 2)     # index 0 = 0 drop at segment start

        for i in range(1, n_inner + 1):
            # Sample the angle at the midpoint of this step for accuracy
            t_mid    = ((i - 0.5) * self._STEP) / self.length
            t2       = (1 - math.cos(t_mid * math.pi)) / 2
            angle    = self.start_angle + (self.end_angle - self.start_angle) * t2
            dy_table[i] = dy_table[i - 1] + math.tan(math.radians(angle)) * self._STEP

        # Handle the leftover strip after the last full grid step
        remaining = self.length - grid_end
        if remaining > 1e-6:
            t_mid    = (grid_end + remaining * 0.5) / self.length
            t2       = (1 - math.cos(t_mid * math.pi)) / 2
            angle    = self.start_angle + (self.end_angle - self.start_angle) * t2
            dy_table[n_inner + 1] = dy_table[n_inner] + math.tan(math.radians(angle)) * remaining
        else:
            dy_table[n_inner + 1] = dy_table[n_inner]

        return dy_table, grid_end

    def y_at(self, wx):
        # Clamp wx to the segment's range so lookups near boundaries are safe
        rel = max(0.0, min(wx - self.start_wx, self.length))
        n   = len(self._dy_table) - 2

        # At or past the right edge — return the precomputed end value
        if rel >= self.length:
            return self.start_y + self._dy_table[-1]

        # Inside the partial strip past the last full grid step
        remaining = self.length - self._grid_end
        if rel > self._grid_end and remaining > 1e-6:
            fraction = (rel - self._grid_end) / remaining
            return self.start_y + self._dy_table[n] + fraction * (self._dy_table[n + 1] - self._dy_table[n])

        # Normal case — linear interpolation between two adjacent table entries
        idx      = rel / self._STEP
        i0       = int(idx)
        fraction = idx - i0
        i0       = max(0, min(i0, n - 1))
        return self.start_y + self._dy_table[i0] + fraction * (self._dy_table[i0 + 1] - self._dy_table[i0])

    def angle_at(self, wx):
        # Re-evaluate the cosine blend at the given position to get the slope angle
        t  = max(0.0, min(1.0, (wx - self.start_wx) / self.length))
        t2 = (1 - math.cos(t * math.pi)) / 2
        return self.start_angle + (self.end_angle - self.start_angle) * t2


class Terrain:
    def __init__(self, w, h, difficulty="medium"):
        # Screen dimensions — used to set initial generation height and camera target
        self.w            = w
        self.h            = h
        # How far the terrain has scrolled to the left in world space
        self.world_offset = 0.0
        # Camera vertical offset — subtract from world_y to get screen_y
        self.camera_y     = 0.0
        self._segs        = []          # list of active _Segment objects
        self._flat_zones  = []          # list of (start_wx, end_wx, y) for chasms
        # Where the generator will place the next segment
        self._gen_wx      = 0.0
        self._gen_y       = h * 0.40    # start 40% down the screen
        self._gen_angle   = 5.0         # start with a very gentle slope
        self._steep_run   = 0           # consecutive steep/cliff segments — used to inject rolls

        # Apply difficulty bias on top of the base segment weights
        bias = _DIFFICULTY_BIAS.get(difficulty, _DIFFICULTY_BIAS["medium"])
        self._base_weights = [max(0, _SEGS[i][5] + bias[i]) for i in range(len(_SEGS))]

        # Fixed safe start: gentle slope so the player always has ~2 s of predictable
        # terrain before any steep sections can occur.
        _safe = _Segment(0.0, self._gen_y, 5.0, 10.0, 1000)
        self._segs.append(_safe)
        self._gen_wx    = _safe.end_wx
        self._gen_y     = _safe.end_y
        self._gen_angle = _safe.end_angle

        # Pre-generate enough terrain to fill 4 screen-widths ahead
        while self._gen_wx < w * 4:
            self._gen()

    # ── generation ────────────────────────────────────────────────────────────

    def _gen(self):
        # Adjust weights: after many steep segments, nudge toward easier terrain
        weights = list(self._base_weights)
        if self._steep_run >= 2:
            weights[0] += 3                       # more rolls
            weights[1] += 2                       # more gentle
            weights[3]  = max(0, weights[3] - 2)  # fewer steep
            weights[4]  = max(0, weights[4] - 2)  # fewer cliffs

        # Pick a segment type at random, proportional to the current weights
        seg_def   = random.choices(_SEGS, weights=weights, k=1)[0]
        end_angle = random.uniform(seg_def[1], seg_def[2])
        length    = random.randint(seg_def[3], seg_def[4])
        # Create the segment, starting exactly where the previous one ended
        seg       = _Segment(self._gen_wx, self._gen_y, self._gen_angle, end_angle, length)
        self._segs.append(seg)
        # Advance the generator cursor to the end of the new segment
        self._gen_wx    = seg.end_wx
        self._gen_y     = seg.end_y
        self._gen_angle = seg.end_angle

        # Track consecutive steep/cliff segments so rolls can be injected later
        if seg_def[0] in ("steep", "cliff"):
            self._steep_run += 1
        else:
            self._steep_run = 0

    # ── update ────────────────────────────────────────────────────────────────

    def update(self, speed):
        # Scroll the world: advance the offset so terrain moves left at the player's speed
        self.world_offset += speed
        # Generate new segments if the lookahead buffer is running low
        while self._gen_wx < self.world_offset + self.w * 3:
            self._gen()
        # Prune segments that have scrolled completely off the left edge of the screen
        cut = self.world_offset - self.w
        self._segs       = [s         for s         in self._segs       if s.end_wx > cut]
        self._flat_zones = [(s, e, y) for s, e, y   in self._flat_zones if e        > cut]

    def reserve_flat(self, wx_start, wx_end):
        # Lock the terrain to a flat horizontal surface for a chasm asset
        y = self._raw_y_at(wx_start)
        self._flat_zones.append((float(wx_start), float(wx_end), float(y)))
        # Discard any generated segments that would overlap the flat zone
        self._segs      = [s for s in self._segs if s.end_wx <= float(wx_end)]
        # Reset the generator so new segments continue from the end of the flat zone
        self._gen_wx    = float(wx_end)
        self._gen_y     = float(y)
        self._gen_angle = 0.0

    # ── queries ───────────────────────────────────────────────────────────────

    def _seg(self, wx):
        # Find which segment contains the given world x position
        for s in self._segs:
            if s.start_wx <= wx < s.end_wx:
                return s
        # Fall back to the last segment if wx is past the end of all segments
        return self._segs[-1] if self._segs else None

    def _raw_y_at(self, wx):
        # World-space y from the segment geometry alone (no flat-zone overrides)
        s = self._seg(wx)
        return s.y_at(wx) if s else self.h * 0.60

    def _raw_angle_at(self, wx):
        # Slope angle from the segment geometry alone (no flat-zone overrides)
        s = self._seg(wx)
        return s.angle_at(wx) if s else 10.0

    def _y_at_wx_raw(self, wx):
        """World-space y with flat-zone overrides, no camera offset."""
        # Inside a flat zone — return the locked horizontal y
        for fz_start, fz_end, fz_y in self._flat_zones:
            if fz_start <= wx <= fz_end:
                return fz_y
            # Just past the flat zone — smoothly blend back to natural terrain
            if fz_end < wx < fz_end + _FLAT_TRANSITION_PX:
                t        = (wx - fz_end) / _FLAT_TRANSITION_PX
                # Smooth-step easing so the join doesn't look like a sharp kink
                t_smooth = t * t * (3 - 2 * t)
                return fz_y + (self._raw_y_at(wx) - fz_y) * t_smooth
        return self._raw_y_at(wx)

    def y_at_wx(self, wx):
        # Convert world-space y to screen-space y by subtracting the camera offset
        return self._y_at_wx_raw(wx) - self.camera_y

    def angle_at_wx(self, wx):
        # Return slope angle, forcing 0 inside flat zones and blending at their edges
        for fz_start, fz_end, _ in self._flat_zones:
            if fz_start <= wx <= fz_end:
                return 0.0
            if fz_end < wx < fz_end + _FLAT_TRANSITION_PX:
                t        = (wx - fz_end) / _FLAT_TRANSITION_PX
                t_smooth = t * t * (3 - 2 * t)
                return self._raw_angle_at(wx) * t_smooth
        return self._raw_angle_at(wx)

    def y_at_sx(self, sx):
        # Convenience wrapper: convert a screen x to a world x, then return screen y
        return self.y_at_wx(self.world_offset + sx)

    def angle_at_sx(self, sx):
        # Convenience wrapper: slope angle at a screen x position
        return self.angle_at_wx(self.world_offset + sx)

    def surface_pts(self, step=3):
        # Return a list of (screen_x, screen_y) points along the snow surface
        # Used by the renderer to draw the snow polygon each frame
        return [(sx, self.y_at_sx(sx)) for sx in range(0, self.w + step, step)]
