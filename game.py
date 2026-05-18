import pygame
import math
import random
from assets import load_assets
from player import Player
from obstacle import Obstacle
from terrain import Terrain
from physics import G_PX, PPM, FPS
from chasm import (Chasm,
                   _SMALL_GAP_START, _SMALL_GAP_END,
                   _LARGE_GAP_START, _LARGE_GAP_END,
                   _SMALL_INNER_LEFT, _SMALL_INNER_RIGHT,
                   _LARGE_INNER_LEFT, _LARGE_INNER_RIGHT)

# Difficulty only controls terrain steepness (via Terrain) and obstacle frequency.
# Speed is entirely physics-driven — no artificial push at any difficulty.
_SETTINGS = {
    "easy":   {"spawn_interval": 180},  # long gaps between obstacles
    "medium": {"spawn_interval": 110},
    "hard":   {"spawn_interval": 100},  # obstacles appear frequently
}

# Slope physics — all constants derived from PPM/FPS so units stay consistent
_START_SPEED = 10.0 * PPM / FPS          # initial speed: 10 m/s ≈ 22 mph
_K_GRAVITY   = G_PX                      # along-slope component of gravity
_K_FRICTION  = 0.03 * G_PX              # μ = 0.03, ski on packed snow
_K_DRAG      = 0.00080                   # air drag; caps terminal speed at ~30 mph on 30°
_MIN_SPEED   = 4.0 * PPM / FPS          # speed floor so the player never stops completely
_MPH_SCALE   = FPS / PPM * 2.237        # convert px/frame → mph for the HUD display

# Obstacle cluster definitions — (list-of-types, (min_gap_px, max_gap_px), min_speed)
# Gaps are wide enough to land in; min_speed ensures a ramp+no-charge jump clears
# the full cluster span (ramp gives 40 frames air * min_speed horizontal travel).
_CLUSTER_DEFS = [
    (["tree",       "tree"],          (90, 140),  4.5),
    (["large_tree", "tree"],          (90, 140),  5.0),
    (["tree",       "tree", "tree"],  (95, 130),  9.5),   # needs ramp+speed to clear
    (["large_tree", "tree", "tree"],  (95, 130), 10.0),
    (["rock",       "rock"],          (75, 115),  4.0),
    (["large_rock", "rock"],          (75, 115),  4.5),
    (["rock",       "tree"],          (90, 135),  4.5),
    (["log",        "tree"],          (75, 115),  4.0),
    (["log",        "rock"],          (70, 105),  3.5),
]

# Distance ahead to place the ramp so the player peaks above the upcoming obstacle
_RAMP_LEAD_FACTOR = 24   # ramp_lead_px = current_speed * this factor

# Obstacle types that are tall enough to require a ramp warning ahead of them
_LARGE_OBS = {"large_tree", "large_rock"}

# Small gap (~107 px) needs a timed jump; large gap (~316 px) requires a ramp + charge.
_CHASM_LARGE_MIN_SPEED = 12.0 * PPM / FPS   # minimum speed for large chasms to appear
_CHASM_PROB            = 0.12               # 12% of spawn events produce a chasm

# UI colors
_SNOW_BRIGHT = (240, 248, 255)
_SNOW_EDGE   = (252, 220, 140)
_WHITE       = (255, 255, 255)
_RED         = (220,  40,  40)


class Game:
    def __init__(self, screen, width, height, difficulty):
        self.screen     = screen
        self.width      = width
        self.height     = height
        self.difficulty = difficulty

        cfg = _SETTINGS.get(difficulty, _SETTINGS["medium"])
        self.speed          = _START_SPEED
        self.spawn_interval = cfg["spawn_interval"]

        # Load all sprites and background layers
        self.assets  = load_assets(width, height)
        # Create the terrain generator with the chosen difficulty
        self.terrain = Terrain(width, height, difficulty)

        # Place the player 1/6 of the way across the screen
        self.player = Player(width // 6, self.assets["skier"], self.terrain)

        # Set camera_y so the first draw shows the player at 55% screen height.
        # player.world_y is already correct from Player.__init__; no re-snap needed.
        foot_wx = self.player.x + self.player._foot_x   # world_offset is 0 at init
        self.terrain.camera_y = self.terrain._y_at_wx_raw(foot_wx) - self.height * 0.55

        self.obstacles   = []
        self.chasms      = []
        # Negative start gives a 2-second grace window before any obstacle spawns
        self.spawn_timer = -(FPS * 2)
        self.score       = 0
        self.game_over   = False
        self.clock       = pygame.time.Clock()
        # Two fonts: normal for HUD, large for the game-over headline
        self.font        = pygame.font.SysFont(None, 36)
        self.big_font    = pygame.font.SysFont(None, 64)

        # Pre-bake the depth-shading overlay so it isn't rebuilt every frame
        self._snow_grad = self._build_snow_gradient()

    def _build_snow_gradient(self):
        # Pre-bake a depth-shading overlay blitted over the snow polygon each frame
        surf = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
        for y in range(self.height):
            t     = y / self.height
            # Quadratic alpha: nearly invisible near the top, ~80 opacity near the bottom
            alpha = int(80 * t * t)
            pygame.draw.line(surf, (10, 40, 90, alpha), (0, y), (self.width, y))
        return surf

    # ── main loop ─────────────────────────────────────────────────────────────

    def run(self):
        running = True
        while running:
            # Cap the loop at 60 fps
            self.clock.tick(60)
            running = self.handle_events()
            # Only advance game state when not in game-over screen
            if not self.game_over:
                self.update()
            self.draw()

    def handle_events(self):
        for event in pygame.event.get():
            # Close button or Alt+F4
            if event.type == pygame.QUIT:
                return False
            if event.type == pygame.KEYDOWN:
                # R restarts the game from scratch after a game over
                if self.game_over and event.key == pygame.K_r:
                    self.__init__(self.screen, self.width, self.height, self.difficulty)
        return True

    # ── update ────────────────────────────────────────────────────────────────

    def update(self):
        # Pure physics: gravity on slope drives speed, friction and drag resist it
        angle_rad      = math.radians(self.terrain.angle_at_sx(self.player.x))
        gravity_accel  = _K_GRAVITY  * math.sin(angle_rad)   # steeper = faster
        friction_decel = _K_FRICTION * math.cos(angle_rad)   # less friction on steep slopes
        drag_decel     = _K_DRAG     * self.speed * self.speed  # grows with speed squared
        self.speed = max(_MIN_SPEED,
                         self.speed + gravity_accel - friction_decel - drag_decel)
        # Score is just the number of frames survived
        self.score += 1

        # Advance terrain first so player and obstacles query the updated surface
        self.terrain.update(self.speed)

        # Tell the player whether its foot is over an open void this frame
        foot_sx = self.player.x + self.player._foot_x
        self.player._void_fall = any(c.player_over(foot_sx) for c in self.chasms)

        # Pre-physics chasm wall check: if an airborne player's foot has already
        # crossed below the cliff surface, kill them NOW before physics snaps them
        # back up to flat_y (which would make player_in_wall return False post-snap).
        if not self.player.on_ground:
            foot_sy_pre = self.player.y + self.player._foot_y
            for chasm in self.chasms:
                if chasm.player_in_wall(foot_sx, foot_sy_pre):
                    self.game_over = True
                    return

        # Process jump input then run the physics step
        keys = pygame.key.get_pressed()
        self.player.handle_input(keys)
        self.player.update()

        # Camera — terrain_target is always pure world-space (no camera dependency),
        # so there is no feedback loop regardless of which branch runs.
        foot_wx        = self.terrain.world_offset + self.player.x + self.player._foot_x
        # Where the camera needs to be so the player sits at 55% screen height
        terrain_target = self.terrain._y_at_wx_raw(foot_wx) - self.height * 0.55

        if self.player.on_ground:
            if self.player._land_timer > 0:
                # First 8 frames after landing: fast lerp absorbs any accumulated
                # airborne drift without a jarring one-frame snap.
                self.terrain.camera_y += (terrain_target - self.terrain.camera_y) * 0.5
            else:
                # Fully settled on the ground — hard-lock so the ground never drifts.
                self.terrain.camera_y = terrain_target
        else:
            # Slow drift (3 % per frame) toward terrain_target while airborne.
            # terrain_target advances ~tan(angle)*speed px/frame with world scrolling;
            # at 3 % the camera nearly catches up over a full jump (~85 frames on steep
            # terrain), so the landing lerp only needs to cover a small residual gap.
            self.terrain.camera_y += (terrain_target - self.terrain.camera_y) * 0.03

        # If player would leave the top of the screen, scroll just enough to keep them
        # at a 10 px margin — camera still stays near ground level, player stays visible.
        if self.player.y < 10:
            self.terrain.camera_y += self.player.y - 10

        # Game over once the player falls below the bottom of the screen
        if self.player.y > self.height:
            self.game_over = True
            return

        # Move obstacles forward, then remove any that have scrolled off the left edge
        self.spawn_obstacles()
        for obs in self.obstacles:
            obs.update(self.speed)
        self.obstacles = [o for o in self.obstacles if not o.is_off_screen()]
        self.chasms    = [c for c in self.chasms    if not c.is_off_screen()]

        self.check_collisions()

    # ── draw ──────────────────────────────────────────────────────────────────

    def draw(self):
        # Draw back-to-front: background, snow, chasms, obstacles, player, HUD
        self.screen.blit(self.assets["background"], (0, 0))
        self._draw_snow()
        for chasm in self.chasms:
            chasm.draw(self.screen)
        for obs in self.obstacles:
            obs.draw(self.screen)
        self.player.draw(self.screen)
        self._draw_charge_bar()

        # HUD: score (top-left) and current speed (below score)
        mph = int(self.speed * _MPH_SCALE)
        self.screen.blit(self.font.render(f"Score: {self.score}", True, _WHITE), (10, 10))
        self.screen.blit(self.font.render(f"Speed: {mph} mph",    True, _WHITE), (10, 44))

        if self.game_over:
            self._draw_game_over()

        # Flip the display buffer to show the completed frame
        pygame.display.flip()

    def _draw_charge_bar(self):
        # Only show the bar when the player is actively charging on the ground
        if not self.player._charging or not self.player.on_ground:
            return
        frac = self.player.charge_frac
        # Bar dimensions and position — centred above the player sprite
        bw   = 50
        bh   = 7
        bx   = int(self.player.x) + self.player.surf.get_width() // 2 - bw // 2
        by   = int(self.player.y) - 14

        # Dark background track
        pygame.draw.rect(self.screen, (35, 35, 55), (bx, by, bw, bh), border_radius=3)

        # Fill color interpolates cyan → yellow → orange-red as charge increases
        fill_w = max(3, int(bw * frac))
        if frac < 0.5:
            # First half: cyan to yellow
            t = frac * 2
            r, g, b = int(t * 220), int(180 + t * 40), int(240 - t * 120)
        else:
            # Second half: yellow to orange-red
            t = (frac - 0.5) * 2
            r, g, b = 255, int(220 - t * 180), int(120 - t * 120)
        pygame.draw.rect(self.screen, (r, g, b), (bx, by, fill_w, bh), border_radius=3)

        # Thin border so the bar reads clearly against the white snow
        pygame.draw.rect(self.screen, (210, 220, 240), (bx, by, bw, bh), 1, border_radius=3)

    def _draw_snow(self):
        # Sample terrain surface at every 3 px to build the snow polygon
        pts  = [(int(x), int(y)) for x, y in self.terrain.surface_pts(step=3)]
        # Close the polygon with the two bottom screen corners
        poly = pts + [(self.width, self.height), (0, self.height)]

        # Solid snow fill polygon
        pygame.draw.polygon(self.screen, _SNOW_BRIGHT, poly)

        # Pre-baked depth-shading overlay (darker at bottom = depth illusion)
        self.screen.blit(self._snow_grad, (0, 0))

        # Edge highlight drawn in segments, skipping chasm openings so the line
        # never appears across the void
        for seg in self._snow_surface_segments(pts):
            if len(seg) >= 2:
                pygame.draw.aalines(self.screen, _SNOW_EDGE,   False, seg)
                pygame.draw.aalines(self.screen, _SNOW_BRIGHT, False, seg)

    def _snow_surface_segments(self, pts):
        """Split surface points into sub-lists that skip over chasm asset extents."""
        # No chasms — return the full point list as a single segment
        if not self.chasms:
            return [pts]
        # Get the x ranges each chasm asset covers so we can skip them
        exclusions = [c.snow_exclusion() for c in self.chasms]
        segs, cur = [], []
        for x, y in pts:
            if any(x0 < x < x1 for x0, x1 in exclusions):
                # This point is over a chasm — end the current segment
                if cur:
                    segs.append(cur)
                    cur = []
            else:
                cur.append((x, y))
        if cur:
            segs.append(cur)
        return segs

    # ── spawning ──────────────────────────────────────────────────────────────

    def _add_obstacle(self, spawn_wx, obs_type):
        """Construct and register a single Obstacle at the given world x."""
        self.obstacles.append(
            Obstacle(spawn_wx, self.terrain, self.assets[obs_type], obs_type)
        )

    def _pick_spawn_interval(self):
        base = _SETTINGS[self.difficulty]["spawn_interval"]
        if random.random() < 0.30:
            # 30% chance of an open clearing — gives the player real breathing room
            return random.randint(base * 4, base * 8)
        # Normal: randomise 70–200% of the base interval so density feels organic
        return max(60, random.randint(int(base * 0.7), int(base * 2.0)))

    def spawn_obstacles(self):
        # Count up each frame; only spawn when the interval expires
        self.spawn_timer += 1
        if self.spawn_timer < self.spawn_interval:
            return
        self.spawn_timer = 0
        # Pick the next interval immediately so it takes effect on the next spawn
        self.spawn_interval = self._pick_spawn_interval()

        # Lookahead scales with current speed so the player always has ~70 frames
        # of reaction time regardless of how fast they're going.
        lookahead = int(self.width + self.speed * 22) + random.randint(20, 80)
        spawn_wx  = self.terrain.world_offset + lookahead
        # How far before the obstacle to place the ramp
        ramp_lead = int(self.speed * _RAMP_LEAD_FACTOR)

        if random.random() < _CHASM_PROB:
            self._spawn_chasm(spawn_wx, ramp_lead)
            # Long clear stretch after a chasm — player needs time to recover
            self.spawn_interval = _SETTINGS[self.difficulty]["spawn_interval"] * 5
            return

        # Only consider clusters whose min_speed the player already meets
        valid_clusters = [c for c in _CLUSTER_DEFS if self.speed >= c[2]]
        if valid_clusters and random.random() < 0.18:
            # 18% chance of a cluster when the player is fast enough
            self._spawn_cluster(spawn_wx, ramp_lead, random.choice(valid_clusters))
            # Force a gap after every cluster so the player can land and breathe
            base = _SETTINGS[self.difficulty]["spawn_interval"]
            self.spawn_interval = max(self.spawn_interval, base * 3)
        else:
            self._spawn_single(spawn_wx, ramp_lead)

    def _spawn_cluster(self, spawn_wx, ramp_lead, cluster_def):
        """Place a ramp followed by a group of obstacles with speed-scaled gaps."""
        types, (gap_lo, gap_hi), _ = cluster_def
        # Widen gaps at high speed so they remain passable — doubles at ~20 px/frame
        gap_scale = max(1.0, min(2.2, self.speed / 9.0))
        # Ramp comes first so the player is in the air when they hit the obstacles
        self._add_obstacle(spawn_wx - ramp_lead, "ramp")
        wx = spawn_wx
        for obs_type in types:
            self._add_obstacle(wx, obs_type)
            # Randomise the gap between obstacles then apply the speed scaling
            wx += int(random.randint(gap_lo, gap_hi) * gap_scale)

    def _spawn_single(self, spawn_wx, ramp_lead):
        """Place one random obstacle, prepending a ramp for large obstacle types."""
        obs_type = random.choice(["tree", "large_tree", "rock", "large_rock", "log"])
        if obs_type in _LARGE_OBS:
            # Large obstacles need a ramp so the player can jump over them
            self._add_obstacle(spawn_wx - ramp_lead, "ramp")
        self._add_obstacle(spawn_wx, obs_type)

    def _spawn_chasm(self, spawn_wx, ramp_lead):
        """Spawn a small (tap-jumpable) or large (ramp-required) chasm."""
        # Large chasms only appear once the player is fast enough to clear them
        large = self.speed >= _CHASM_LARGE_MIN_SPEED and random.random() < 0.5
        if large:
            surf             = self.assets["chasm_large"]
            gap_start_frac   = _LARGE_GAP_START
            gap_end_frac     = _LARGE_GAP_END
            inner_left_frac  = _LARGE_INNER_LEFT
            inner_right_frac = _LARGE_INNER_RIGHT
        else:
            surf             = self.assets["chasm_small"]
            gap_start_frac   = _SMALL_GAP_START
            gap_end_frac     = _SMALL_GAP_END
            inner_left_frac  = _SMALL_INNER_LEFT
            inner_right_frac = _SMALL_INNER_RIGHT

        # Flatten the terrain under the full asset width so the snow surface is level
        gap_left_px = int(surf.get_width() * gap_start_frac)
        flat_start  = spawn_wx - gap_left_px
        flat_end    = flat_start + surf.get_width()
        self.terrain.reserve_flat(flat_start, flat_end)

        if large:
            # Large chasms need a ramp — a tap-jump alone won't clear the gap
            self._add_obstacle(spawn_wx - ramp_lead, "ramp")

        self.chasms.append(Chasm(
            spawn_wx, self.terrain, self.height, surf,
            gap_start_frac, gap_end_frac,
            inner_left_frac, inner_right_frac,
        ))

    # ── collision ─────────────────────────────────────────────────────────────

    def check_collisions(self):
        player_rect = self.player.get_rect()
        foot_sx     = self.player.x + self.player._foot_x

        for obs in self.obstacles:
            # Broad-phase: skip obstacles whose bounding boxes don't overlap
            if not player_rect.colliderect(obs.get_rect()):
                continue
            if obs.type == "ramp":
                if self.player.on_ground:
                    # Touching a ramp while on the ground triggers the launch animation
                    self.player.launch_from_ramp()
                elif (not self.player._ramp_ride and not self.player._ramp_airborne
                      and self.player.vy < 0):
                    # Player released a charge-jump the same frame they hit the ramp.
                    # Cancel the self-jump and hand control to the ramp, preserving charge.
                    self.player.vy        = 0.0
                    self.player.on_ground = True
                    self.player.launch_from_ramp()
            else:
                # Any non-ramp obstacle collision ends the run
                self.game_over = True
                return

        # Chasm: open void is handled by _void_fall in update(); cliff walls are lethal
        # on contact so the player can't phase through and get snapped back to flat_y.
        foot_sy = self.player.y + self.player._foot_y
        for chasm in self.chasms:
            if chasm.player_in_wall(foot_sx, foot_sy):
                self.game_over = True
                return

    # ── game-over overlay ─────────────────────────────────────────────────────

    def _draw_game_over(self):
        # Semi-transparent black overlay dims the game behind the text
        overlay = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 120))
        self.screen.blit(overlay, (0, 0))

        # Draw three lines of text centred on the screen
        cx, cy = self.width // 2, self.height // 2
        for surf, y_off in (
            (self.big_font.render("GAME OVER",               True, _RED),   -50),
            (self.font.render(f"Final Score: {self.score}",  True, _WHITE),  10),
            (self.font.render("Press R to restart",           True, _WHITE),  50),
        ):
            self.screen.blit(surf, surf.get_rect(center=(cx, cy + y_off)))
