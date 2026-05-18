# Scrolling Ski Game

A side-scrolling skiing game built with Python and Pygame. Race downhill, dodge obstacles, leap over chasms, and hit jump ramps — all driven by realistic physics.

## Features

- Physics-based speed (gravity, friction, air drag) — no artificial speed boosts
- Procedurally generated terrain with variable slope angles
- Obstacles: rocks, trees, and logs to dodge
- Chasms to jump across
- Jump ramps for airtime
- Parallax scrolling background with sky, mountains, hills, and trees
- Three difficulty levels controlling obstacle frequency

## Requirements

- Python 3.8+
- Pygame 2.x

Install dependencies:

```bash
pip install pygame
```

## Running the Game

```bash
python main.py [difficulty]
```

`difficulty` is optional and can be `easy`, `medium`, or `hard` (default: `hard`).

Examples:

```bash
python main.py
python main.py easy
python main.py medium
python main.py hard
```

## Controls

| Key | Action |
|-----|--------|
| Left Arrow | Lean left / slow down |
| Right Arrow | Lean right / speed up |
| Space | Jump |

## Project Structure

```
scrolling-ski-game/
├── main.py        # Entry point — parses args, creates window, starts game loop
├── game.py        # Core game loop, HUD, collision detection, difficulty settings
├── player.py      # Player state machine, animation, jump/landing logic
├── terrain.py     # Procedural terrain generation and scrolling
├── obstacle.py    # Obstacle spawning and rendering
├── chasm.py       # Chasm (gap) generation and collision
├── physics.py     # Shared physics constants (gravity, PPM, FPS)
├── assets.py      # Asset loader — loads and scales all sprites
└── assets/        # Sprites (PNG)
    ├── background/
    ├── features/
    ├── obstacles/
    └── player/
```
