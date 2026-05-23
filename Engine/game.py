
#───────────────────────────────────────────
#  ENTRY POINT
# ─────────────────────────────────────────────
from Game.Game_Setup import Game

def main():
    game = Game()

    return game


if __name__ == "__main__":
    """
    Run the game directly with: python game.py

    Why guard with __name__ == "__main__"?
    When agent.py imports this file (from game import Game), we don't
    want the game to start automatically — only when the file is run
    directly. This guard prevents that.
    """
    main().run()