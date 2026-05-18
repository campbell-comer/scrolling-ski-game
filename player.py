import math
import pygame
from assets import rotated_sprite
from physics import G_PX, PPM, FPS

# Downward acceleration added to vy every frame while airborne
_GRAVITY           = G_PX                   # 9.8 m/s²  →  ≈ 0.109 px/frame²
# Upward velocity applied on a quick tap of the jump key
_MIN_JUMP_VEL      = -(2.5 * PPM / FPS)     # 2.5 m/s tap  (~13 px / 0.32 m peak)
# Upward velocity applied after holding the jump key for the full charge window
_MAX_JUMP_VEL      = -(5.5 * PPM / FPS)     # 5.5 m/s full charge  (~62 px / 1.54 m peak)
# How many frames the player must hold the key to reach maximum charge
_MAX_CHARGE_FRAMES = 40                      # ~0.67 s to reach 100%
# Upward velocity applied when the ramp launches the player into the air
_RAMP_BOOST        = -(7.0 * PPM / FPS)     # 7 m/s kicker launch  (~100 px / 2.5 m peak)
# Extra upward velocity added on top of RAMP_BOOST when the player charged on the ramp
_RAMP_CHARGE_BONUS = -(2.0 * PPM / FPS)     # +2 m/s at full ramp charge  (~148 px total)
# How many frames the player "rides" the ramp animation before going airborne
_RAMP_RIDE_FRAMES  = 12
# How many pixels the sprite rises above the ground during the ramp ride animation
_RAMP_HEIGHT       = round(1.2 * PPM)       # 1.2 m ramp lip elevation
# Degrees the sprite tilts back on the ramp relative to the terrain angle
_RAMP_TILT         = 25.0
# Extra forward lean applied to the sprite while airborne after a ramp launch
_RAMP_AIR_LEAN     = 15.0


class Player:
    def __init__(self, x, surfs, terrain):
        # Store references so the player can query terrain each frame
        self.surfs          = surfs
        self.terrain        = terrain
        # Fixed horizontal screen position (player never moves left/right)
        self.x              = float(x)
        # Vertical velocity in world space; negative = moving up
        self.vy             = 0.0
        self.on_ground      = True
        # Counts down for 8 frames after landing to smooth the camera snap
        self._land_timer    = 0
        # Horizontal and vertical offset from sprite top-left to the foot point
        self._foot_x        = 0.0
        self._foot_y        = 0.0

        # Jump-charge state
        self._charging       = False   # True while the jump key is being held down
        self._charge_frames  = 0       # How many frames the key has been held
        self._jump_was_held  = False   # Tracks edge detection so charge starts on press

        # Ramp state
        self._ramp_ride        = False   # True during the short ramp-ride animation
        self._ramp_frames_left = 0       # Remaining frames of the ramp ride
        self._ramp_angle       = 0.0    # Frozen terrain angle used during the ride
        self._ramp_airborne    = False   # True from ramp launch until next landing

        # Set to True by game.py when the foot is over an open chasm void
        self._void_fall        = False

        # Place the player on the terrain at startup.
        # world_y is the canonical vertical position — never camera-relative.
        angle        = terrain.angle_at_sx(x)
        surf, fx, fy = rotated_sprite(surfs["standing"], angle)
        self.surf    = surf
        self._foot_x = fx
        self._foot_y = fy
        # foot_wx = world x of the foot; subtract fy so the foot sits exactly on the ground
        foot_wx      = terrain.world_offset + x + fx
        self.world_y = terrain._y_at_wx_raw(foot_wx) - fy

    # ── screen-space y (read-only) ────────────────────────────────────────────

    @property
    def y(self):
        """Screen-space top-left y derived from world_y each frame.
        Camera changes never affect physics because physics never reads this."""
        # Subtract camera_y to convert world position to what's visible on screen
        return self.world_y - self.terrain.camera_y

    # ── charge fraction (0.0 – 1.0) exposed for the HUD bar ─────────────────

    @property
    def charge_frac(self):
        # Returns 0 when not charging; otherwise how full the charge bar is
        if not self._charging:
            return 0.0
        return min(1.0, self._charge_frames / _MAX_CHARGE_FRAMES)

    # ── sprite selection ──────────────────────────────────────────────────────

    def _pick_base(self, angle_deg):
        # Airborne always uses the compact tuck sprite
        if not self.on_ground:
            return self.surfs["midair_tuck"]
        # Just landed — show the impact crouch for a few frames
        if self._land_timer > 0:
            return self.surfs["landing_crouch"]

        # While charging a jump, deepen the crouch as the charge builds
        if self._charging:
            frac = self.charge_frac
            if frac < 0.20:
                return self.surfs["standing"]
            elif frac < 0.55:
                return self.surfs["light_crouch"]
            else:
                return self.surfs["deep_crouch"]

        # On the ground — pick pose based on how steep the slope is
        if angle_deg > 30:
            return self.surfs["deep_crouch"]
        if angle_deg > 18:
            return self.surfs["light_crouch"]
        return self.surfs["standing"]

    # ── helpers for state transitions ─────────────────────────────────────────

    def _land(self, world_ground_y):
        """Snap to ground in world space and reset all airborne state."""
        # Place the foot exactly on the ground surface
        self.world_y         = world_ground_y - self._foot_y
        self.vy              = 0.0
        self.on_ground       = True
        # Short timer so the camera lerp and landing sprite play out smoothly
        self._land_timer     = 8
        self._jump_was_held  = False
        self._ramp_airborne  = False

    def _finish_ramp_ride(self):
        # Ramp animation complete — launch the player upward
        self._ramp_ride        = False
        self._ramp_airborne    = True
        # Blend base ramp speed with any charge the player built on the ramp
        self.vy                = _RAMP_BOOST + _RAMP_CHARGE_BONUS * self.charge_frac
        self.on_ground         = False
        self._charging         = False
        self._charge_frames    = 0

    # ── input handling ────────────────────────────────────────────────────────

    def handle_input(self, keys):
        # True if any of the three jump bindings is currently held
        jump_held = bool(keys[pygame.K_SPACE] or keys[pygame.K_UP] or keys[pygame.K_w])

        # While riding the ramp, the key only builds charge — it doesn't jump freely
        if self._ramp_ride:
            if jump_held:
                # Start charging on the first press
                if not self._jump_was_held and not self._charging:
                    self._charging      = True
                    self._charge_frames = 0
                # Keep accumulating charge while held
                elif self._charging:
                    self._charge_frames = min(self._charge_frames + 1, _MAX_CHARGE_FRAMES)
            self._jump_was_held = jump_held
            return

        if self.on_ground:
            if jump_held:
                # Fresh press — start the charge window
                if not self._jump_was_held:
                    self._charging      = True
                    self._charge_frames = 0
                # Key still held from last frame — continue charging
                elif self._charging:
                    self._charge_frames = min(self._charge_frames + 1, _MAX_CHARGE_FRAMES)
            elif self._charging:
                # Key was just released — fire the jump with the accumulated charge
                frac           = self.charge_frac
                # Interpolate launch speed between tap minimum and full-charge maximum
                self.vy        = _MIN_JUMP_VEL + (_MAX_JUMP_VEL - _MIN_JUMP_VEL) * frac
                self.on_ground = False
                self._charging      = False
                self._charge_frames = 0
        else:
            # Can't charge while already airborne — cancel any partial charge
            self._charging      = False
            self._charge_frames = 0

        # Remember this frame's key state for edge detection next frame
        self._jump_was_held = jump_held

    # ── per-frame update ──────────────────────────────────────────────────────

    def update(self):
        if self._ramp_ride:
            # Count down the ramp animation; fire launch when it expires
            self._ramp_frames_left -= 1
            if self._ramp_frames_left <= 0:
                self._finish_ramp_ride()
            # Use the frozen ramp angle so the sprite doesn't wobble during the ride
            angle = self._ramp_angle
        else:
            # Normal case — read the live terrain slope under the player
            angle = self.terrain.angle_at_sx(self.x)

        # Tilt the sprite extra forward after a ramp launch for visual flair
        sprite_angle = angle + _RAMP_AIR_LEAN if self._ramp_airborne else angle

        # Get the correctly rotated sprite and where the foot lands within it
        surf, foot_x, foot_y = rotated_sprite(self._pick_base(angle), sprite_angle)
        self.surf    = surf
        self._foot_x = foot_x
        self._foot_y = foot_y

        # All ground queries use world-space y so that camera movement never
        # shifts the perceived ground height and causes sinking/oscillation.
        # foot_sx = screen x of the foot; foot_wx = world x of the foot
        foot_sx      = self.x + foot_x
        foot_wx      = self.terrain.world_offset + foot_sx
        # World-space y of the snow surface directly below the foot
        world_ground = self.terrain._y_at_wx_raw(foot_wx)

        # Count down the post-landing grace timer each frame
        if self._land_timer > 0:
            self._land_timer -= 1

        if not self.on_ground:
            # Predict where the player will be after applying gravity this frame
            new_vy = self.vy + _GRAVITY
            new_wy = self.world_y + new_vy
            # Check landing BEFORE updating so the player never overshoots into the ground
            if new_wy + foot_y >= world_ground and not self._void_fall:
                self._land(world_ground)
            else:
                # Still airborne — apply the predicted step
                self.vy      = new_vy
                self.world_y = new_wy
        elif self._ramp_ride:
            # Interpolate the sprite upward along the ramp lip during the ride animation
            t            = 1.0 - self._ramp_frames_left / _RAMP_RIDE_FRAMES
            self.world_y = (world_ground - foot_y) - _RAMP_HEIGHT * t
        elif self._void_fall:
            # Foot is over an open chasm — leave the ground and fall into the void
            self.on_ground = False
            self.vy = max(self.vy, 2.0)
        else:
            # Normal ground — snap the foot to the terrain surface every frame
            self.world_y = world_ground - foot_y

    def launch_from_ramp(self):
        # Ignore if already riding a ramp
        if self._ramp_ride:
            return
        # Tilt the sprite back from the current slope to match the ramp's visual angle
        angle                  = self.terrain.angle_at_sx(self.x)
        self._ramp_angle       = angle - _RAMP_TILT
        self._ramp_ride        = True
        self._ramp_frames_left = _RAMP_RIDE_FRAMES

    # ── rendering / collision ─────────────────────────────────────────────────

    def draw(self, screen):
        # Blit the current rotated sprite at the player's screen position
        screen.blit(self.surf, (int(self.x), int(self.y)))

    def get_rect(self):
        # Inset the hitbox so near-misses feel fair and don't catch on sprite edges
        margin = 10
        # Height stops at the foot level so the player can jump over obstacle tops
        h_vis  = max(1, int(self._foot_y) - margin)
        return pygame.Rect(
            int(self.x) + margin,
            int(self.y) + margin,
            self.surf.get_width() - 2 * margin,
            h_vis,
        )
