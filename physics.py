# Pixels per metre — sets the visual scale of the whole game
PPM = 40   # player ~75 px ≈ 1.9 m, small tree ~82 px ≈ 2 m
# Target frame rate; every velocity and acceleration is expressed per-frame
FPS = 60

# Convert real gravitational acceleration (9.8 m/s²) into px/frame²
# This single value is shared by every physics calculation in the game
G_PX = 9.8 * PPM / (FPS * FPS)   # ≈ 0.109 px/frame²
