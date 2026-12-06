"""Minimal pygame project used by the seed script and smoke tests."""
from __future__ import annotations

import pygame


def main() -> None:
    pygame.init()
    screen = pygame.display.set_mode((320, 180))
    clock = pygame.time.Clock()
    for index in range(3):
        screen.fill((18, 26, 46))
        pygame.draw.circle(screen, (90, 180, 255), (80 + index * 70, 90), 28)
        pygame.display.flip()
        clock.tick(10)
    print("PYGAME_DEMO_OK")
    pygame.quit()


if __name__ == "__main__":
    main()
