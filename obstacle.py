import pygame
from assets import rotated_sprite


class Obstacle:
    def __init__(self, world_x, terrain, base_surf, obs_type):
        self.terrain   = terrain
        self.type      = obs_type       # string key e.g. "tree", "ramp", "large_rock"
        self.base_surf = base_surf      # unrotated source sprite
        self.world_x   = float(world_x) # fixed world position; screen_x derived each frame
        self._foot_x   = 0.0            # horizontal offset from sprite left edge to foot
        self._foot_y   = 0.0            # vertical offset from sprite top to foot (= sprite height)
        # Compute initial screen position and rotated sprite
        self._update_pose()

    def _update_pose(self):
        # Rotate sprite to match the terrain angle at this world position
        angle              = self.terrain.angle_at_wx(self.world_x)
        surf, foot_x, foot_y = rotated_sprite(self.base_surf, angle)
        self.surf          = surf
        self.width         = surf.get_width()
        self._foot_x       = foot_x
        self._foot_y       = foot_y

        # Query terrain at the foot's actual world-x, not the bounding-box left edge.
        # On steep slopes the difference is 20+ px, causing visible float if ignored.
        foot_world_x  = self.world_x + foot_x
        ground_y      = self.terrain.y_at_wx(foot_world_x)  # returns screen-space y

        # Convert world position to screen position using the scrolling offset
        self.screen_x = self.world_x - self.terrain.world_offset
        # Place the sprite so the foot sits exactly on the snow surface
        self.screen_y = ground_y - foot_y

    def update(self, speed):
        # Recompute pose each frame so the sprite stays aligned with the terrain slope
        self._update_pose()

    def draw(self, screen):
        screen.blit(self.surf, (int(self.screen_x), int(self.screen_y)))

    def is_off_screen(self):
        # True once the obstacle has scrolled completely past the left edge
        return self.screen_x + self.width < 0

    def get_rect(self):
        # Use the unrotated base width (no rotation padding) centered on the foot.
        # Shrink width by 1/3 each side and skip the top 38% of height so the player
        # can skim over foliage tips without clipping.
        base_w   = self.base_surf.get_width()
        shrink   = max(8, base_w // 3)
        hb_w     = max(4, base_w - 2 * shrink)
        # Skip the upper portion of the sprite so only the solid trunk/body is lethal
        top_skip = int(self._foot_y * 0.38)
        hb_h     = max(1, int(self._foot_y) - top_skip - 4)
        # Centre the hitbox horizontally on the foot point
        cx       = int(self.screen_x + self._foot_x)
        return pygame.Rect(cx - hb_w // 2, int(self.screen_y) + top_skip, hb_w, hb_h)
