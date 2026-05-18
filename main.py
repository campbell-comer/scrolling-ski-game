"""
main.py – entry point for the skiing game.

Usage
-----
    python main.py [difficulty]

difficulty : easy | medium | hard  (default: medium)
"""

import sys
import pygame
from game import Game

# Screen dimensions in pixels
SCREEN_W, SCREEN_H = 800, 500


def main():
    # Read difficulty from the command line, fall back to hard if none given
    difficulty = sys.argv[1].lower() if len(sys.argv) > 1 else "hard"

    # Validate the difficulty argument — quit with a clear message if it's invalid
    valid = {"easy", "medium", "hard"}
    if difficulty not in valid:
        print(f"Error: unknown difficulty '{difficulty}'.")
        print("Usage: python main.py [easy|medium|hard]")
        sys.exit(1)

    # Initialise pygame's subsystems (display, font, event queue, etc.)
    pygame.init()
    # Create the window at the fixed resolution
    screen = pygame.display.set_mode((SCREEN_W, SCREEN_H))
    pygame.display.set_caption("Ski Game")

    # Build the game object and hand it the screen; run() blocks until the window closes
    game = Game(screen, SCREEN_W, SCREEN_H, difficulty)
    game.run()

    # Clean up pygame resources before exiting
    pygame.quit()


if __name__ == "__main__":
    main()
