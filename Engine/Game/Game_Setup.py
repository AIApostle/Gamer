"""
game.py — Ball Catcher Game
============================
A Pygame-based ball catcher game where a ball drops from the top
of the screen and a basket at the bottom must catch it.

Why Pygame?
-----------
Pygame is the most straightforward Python library for 2D games.
It gives us a render loop, drawing primitives, keyboard events,
and direct access to the screen surface — all of which we need
to later capture frames and feed them to Gemini as visual input.

How to run (keyboard mode):
    pip install pygame
    python game.py

Controls (Phase 1 — keyboard):
    LEFT  arrow → move basket left
    RIGHT arrow → move basket right
    R          → restart after game over
    Q / ESC    → quit
"""

import pygame   # Main game library — rendering, events, timing
import random   # Used to randomise the ball's starting X position
import sys      # Used to cleanly exit the program


# ─────────────────────────────────────────────
#  CONSTANTS  — tweak these to adjust gameplay
# ─────────────────────────────────────────────

# Window dimensions (pixels)
SCREEN_WIDTH  = 1000
SCREEN_HEIGHT = 600

# Frames per second — controls how fast the game loop runs.
# We keep this at 60 so the game feels smooth; the AI agent will
# only query Gemini every few frames, not every single one.
FPS = 60

# Ball properties
BALL_RADIUS       = 15          # Visual size of the ball
BALL_INITIAL_SPEED = 4          # Starting fall speed (pixels per frame)
BALL_SPEED_INCREMENT = 0.5      # How much faster the ball gets after each catch
BALL_MAX_SPEED    = 18          # Cap so the game doesn't become impossible

# Basket properties
BASKET_WIDTH  = 90              # How wide the basket is
BASKET_HEIGHT = 18              # How tall the basket rim is
BASKET_SPEED  = 7               # Pixels the basket moves per keypress / AI move
BASKET_Y      = SCREEN_HEIGHT - 50  # Fixed vertical position near the bottom

# Scoring
CATCH_POINTS =  1               # Points awarded for catching a ball
MISS_POINTS  = -1               # Points deducted for missing a ball
LIVES        =  5               # Player starts with this many lives (misses allowed)

# ─────────────────────────────────────────────
#  COLOUR PALETTE  (R, G, B)
# ─────────────────────────────────────────────
# Keeping colours as named constants makes it
# easy to restyle the game later.

BLACK      = (  0,   0,   0)
WHITE      = (255, 255, 255)
BG_COLOR   = ( 15,  15,  35)   # Dark navy — easy on the eyes, good contrast
BALL_COLOR = (255,  80,  80)   # Bright red ball — easy for Gemini to spot visually
BASKET_COLOR     = ( 80, 200, 120)  # Green basket
BASKET_RIM_COLOR = ( 50, 160,  90)  # Slightly darker green for the rim detail
SCORE_COLOR      = (255, 220,  50)  # Yellow score text
LIVES_COLOR      = (255, 120, 120)  # Reddish lives text
TEXT_COLOR       = WHITE


# ─────────────────────────────────────────────
#  BALL CLASS
# ─────────────────────────────────────────────

class Ball:
    """
    Represents the falling ball.

    Why a class?
    A class bundles the ball's state (position, speed) and behaviour
    (update, draw, reset) together. When we later add multiple balls
    or power-ups, we can just create more Ball instances.
    """

    def __init__(self):
        # Call reset() to set the initial position and speed.
        # Reusing reset() means we only define starting logic once.
        self.reset()

    def reset(self, speed=None):
        """
        Spawn the ball at a random X position at the top of the screen.

        Why random X?
        This is what makes the game challenging — the agent (or human)
        cannot predict where the ball will appear, forcing it to react
        to the visual input each time.

        speed: pass a float to preserve the current difficulty level
               when resetting after a catch/miss. If None, use the
               initial speed so the game starts fresh.
        """
        # Random X within the screen, with some padding so the ball
        # never spawns half off-screen.
        self.x = random.randint(BALL_RADIUS, SCREEN_WIDTH - BALL_RADIUS)

        # Start just above the visible screen so the ball smoothly
        # enters from the top rather than popping into view.
        self.y = -BALL_RADIUS

        # Preserve difficulty speed or start fresh
        self.speed = speed if speed is not None else float(BALL_INITIAL_SPEED)

    def update(self):
        """
        Move the ball downward by its current speed each frame.

        Why per-frame movement?
        Pygame's game loop runs at FPS frames per second. Moving the
        ball by `speed` pixels every frame gives smooth, predictable
        motion that is easy for the AI agent to reason about visually.
        """
        self.y += self.speed

    def draw(self, surface):
        """
        Render the ball as a filled circle with a subtle highlight.

        Why a highlight?
        It makes the ball look like a sphere and adds a visual cue
        that helps Gemini's vision model distinguish the ball from
        other elements on screen.
        """
        # Main ball circle
        pygame.draw.circle(surface, BALL_COLOR, (int(self.x), int(self.y)), BALL_RADIUS)

        # Small white highlight — top-left of the ball (offset by ~30%)
        highlight_x = int(self.x) - BALL_RADIUS // 3
        highlight_y = int(self.y) - BALL_RADIUS // 3
        pygame.draw.circle(surface, WHITE, (highlight_x, highlight_y), BALL_RADIUS // 5)

    def is_off_screen(self):
        """
        Returns True when the ball has fallen past the bottom of the screen.
        This is how we detect a miss.
        """
        return self.y - BALL_RADIUS > SCREEN_HEIGHT

    def get_rect(self):
        """
        Returns a pygame.Rect approximation of the ball.

        Why approximate with a Rect?
        Pygame's colliderect() method works on rectangles. A tight
        bounding box around the circle is good enough for catch detection
        and avoids the heavier math of circle-to-rect collision.
        """
        return pygame.Rect(
            self.x - BALL_RADIUS,
            self.y - BALL_RADIUS,
            BALL_RADIUS * 2,
            BALL_RADIUS * 2
        )


# ─────────────────────────────────────────────
#  BASKET CLASS
# ─────────────────────────────────────────────

class Basket:
    """
    Represents the player-controlled (or AI-controlled) basket.

    The basket only moves horizontally — left and right — along a
    fixed Y position near the bottom of the screen.
    """

    def __init__(self):
        # Start the basket horizontally centered
        self.x = SCREEN_WIDTH // 2 - BASKET_WIDTH // 2
        self.y = BASKET_Y

    async def move_left(self):
        """
        Shift the basket left by BASKET_SPEED pixels.
        Clamp to 0 so it never goes off the left edge.
        """
        self.x = max(0, self.x - BASKET_SPEED)

    async def move_right(self):
        """
        Shift the basket right by BASKET_SPEED pixels.
        Clamp to SCREEN_WIDTH so it never goes off the right edge.
        """
        self.x = min(SCREEN_WIDTH - BASKET_WIDTH, self.x + BASKET_SPEED)

    async def apply_move(self, action: str):
        """
        Public method that the AI agent (via tools.py) will call.

        Why this method?
        Separating the move interface from the keyboard handler means
        Phase 1 (keyboard) and Phase 4 (AI agent) can both drive the
        basket through the same code path — no duplication needed.

        action: one of "MOVE_LEFT", "MOVE_RIGHT", or "STAY"
        """
        if action == "MOVE_LEFT":
            self.move_left()
        elif action == "MOVE_RIGHT":
            self.move_right()
        # "STAY" or any unknown action → do nothing

    def draw(self, surface):
        """
        Draw the basket as a U-shape: two side walls and a bottom,
        open at the top to visually suggest it can catch things.

        Why a U-shape?
        It looks like an actual basket/catcher and makes it visually
        obvious to both the player and Gemini where the catch zone is.
        """
        # Left wall
        pygame.draw.rect(surface, BASKET_COLOR,
                         (self.x, self.y, BASKET_HEIGHT, BASKET_HEIGHT + 10))

        # Right wall
        pygame.draw.rect(surface, BASKET_COLOR,
                         (self.x + BASKET_WIDTH - BASKET_HEIGHT, self.y,
                          BASKET_HEIGHT, BASKET_HEIGHT + 10))

        # Bottom bar
        pygame.draw.rect(surface, BASKET_COLOR,
                         (self.x, self.y + BASKET_HEIGHT,
                          BASKET_WIDTH, BASKET_HEIGHT // 2))

        # Rim highlight on top edges — makes the basket easier to spot
        pygame.draw.rect(surface, BASKET_RIM_COLOR,
                         (self.x, self.y, BASKET_WIDTH, 4))

    def get_rect(self):
        """
        Returns the catchable area of the basket as a Rect.

        We use the inner gap (between the two walls) as the catch zone,
        which is fair — the ball must land inside the basket, not on the walls.
        """
        return pygame.Rect(
            self.x + BASKET_HEIGHT,           # inner left edge
            self.y,                            # top of basket
            BASKET_WIDTH - BASKET_HEIGHT * 2,  # inner width
            BASKET_HEIGHT + 10                 # basket depth
        )


# ─────────────────────────────────────────────
#  GAME CLASS  — orchestrates everything
# ─────────────────────────────────────────────

class Game:
    """
    Main game controller.

    Responsibilities:
    - Initialise Pygame and create the window
    - Own the Ball, Basket, score, and lives
    - Run the game loop (events → update → draw)
    - Expose get_screen_image() for the AI agent to call later

    Why a class for the game itself?
    When we add the ADK agent in Phase 3, agent.py will import this
    class and call get_screen_image() / apply_move() directly.
    A class makes that interface clean and explicit.
    """

    def __init__(self):
        # Initialise all Pygame modules (display, fonts, sound, etc.)
        pygame.init()

        # Create the main window surface
        # Why DOUBLEBUF? It enables double-buffering so frames are
        # fully drawn off-screen before being shown — prevents flickering.
        self.screen = pygame.display.set_mode(
            (SCREEN_WIDTH, SCREEN_HEIGHT),
            pygame.DOUBLEBUF
        )
        pygame.display.set_caption("🧺 Ball Catcher — AI Agent")

        # Clock manages the frame rate — we call clock.tick(FPS) each
        # frame to ensure we never exceed FPS frames per second.
        self.clock = pygame.time.Clock()

        # Load fonts
        # Why two sizes? The score/lives need to be readable at a glance
        # without taking up too much screen real estate.
        self.font_large = pygame.font.SysFont("monospace", 32, bold=True)
        self.font_small = pygame.font.SysFont("monospace", 20)
        self.font_title = pygame.font.SysFont("monospace", 48, bold=True)

        # Initialise game objects and state variables
        self._init_game()

    def _init_game(self):
        """
        (Re)initialise all game state.

        Separated from __init__ so we can call it on restart (key R)
        without recreating the Pygame window.
        """
        self.ball   = Ball()
        self.basket = Basket()

        self.score      = 0
        self.lives      = LIVES
        self.ball_speed = float(BALL_INITIAL_SPEED)  # Tracks current difficulty

        self.game_over  = False
        self.running    = True

        # Frame counter — used later so the AI only queries Gemini
        # every N frames rather than every single frame.
        self.frame_count = 0

    # ── Event handling ──────────────────────────────────────────────

    def _handle_events(self):
        """
        Process all events in Pygame's event queue.

        Why a separate method?
        Keeping event handling, update logic, and drawing in separate
        methods follows the classic game-loop pattern and makes each
        responsibility easy to find and modify.
        """
        for event in pygame.event.get():

            # Window close button
            if event.type == pygame.QUIT:
                self.running = False

            elif event.type == pygame.KEYDOWN:

                # Quit shortcuts
                if event.key in (pygame.K_q, pygame.K_ESCAPE):
                    self.running = False

                # Restart after game over
                if event.key == pygame.K_r and self.game_over:
                    self._init_game()

    def _handle_keyboard(self):
        """
        Poll the currently pressed keys for continuous basket movement.

        Why poll instead of events?
        Keyboard events fire once per key-press. For smooth basket
        movement we want the basket to keep moving while the key is
        held down — polling get_pressed() achieves that every frame.

        In Phase 4 this method will be bypassed by the AI agent's
        apply_move() calls, but it stays here for Phase 1 testing.
        """
        if self.game_over:
            return  # Don't move during game-over screen

        keys = pygame.key.get_pressed()

        if keys[pygame.K_LEFT]:
            self.basket.move_left()

        if keys[pygame.K_RIGHT]:
            self.basket.move_right()

    # ── Update logic ────────────────────────────────────────────────

    def _update(self):
        """
        Advance the game state by one frame.

        Order matters:
        1. Move the ball downward
        2. Check if the ball was caught
        3. Check if the ball was missed
        Checking catch before miss prevents a same-frame double-trigger
        when the ball is exactly at the basket level.
        """
        if self.game_over:
            return

        self.frame_count += 1

        # Move ball downward
        self.ball.update()

        # ── Catch detection ───────────────────────────────────────
        # colliderect() returns True if two Rects overlap.
        # We compare the ball's bounding box against the basket's
        # inner catch zone.
        if self.ball.get_rect().colliderect(self.basket.get_rect()):
            self.score += CATCH_POINTS

            # Increase speed — make the game progressively harder
            self.ball_speed = min(self.ball_speed + BALL_SPEED_INCREMENT,
                                  BALL_MAX_SPEED)

            # Respawn ball at the top with updated speed
            self.ball.reset(speed=self.ball_speed)

        # ── Miss detection ────────────────────────────────────────
        elif self.ball.is_off_screen():
            self.score += MISS_POINTS   # Deduct a point
            self.lives -= 1             # Lose a life

            if self.lives <= 0:
                self.game_over = True
            else:
                # Respawn — keep current speed so difficulty doesn't reset
                self.ball.reset(speed=self.ball_speed)

    # ── Drawing ─────────────────────────────────────────────────────

    def _draw(self):
        """
        Render one complete frame.

        Why clear the screen each frame?
        Pygame draws on a pixel buffer. If we don't clear it, the previous
        frame's pixels remain and objects leave "trails" as they move.
        """
        # Fill background
        self.screen.fill(BG_COLOR)

        if self.game_over:
            self._draw_game_over()
        else:
            self._draw_hud()
            self.ball.draw(self.screen)
            self.basket.draw(self.screen)

        # Flip the double buffer — shows the finished frame on screen
        pygame.display.flip()

    def _draw_hud(self):
        """
        Draw the Heads-Up Display: score, lives, and speed indicator.

        Why show speed?
        Useful during development to see how difficulty is scaling.
        The AI agent also benefits from visual feedback when we later
        analyse screenshots.
        """
        # Score — top left
        score_surf = self.font_large.render(f"Score: {self.score}", True, SCORE_COLOR)
        self.screen.blit(score_surf, (10, 10))

        # Lives — top right
        lives_surf = self.font_large.render(f"Lives: {self.lives}", True, LIVES_COLOR)
        self.screen.blit(lives_surf, (SCREEN_WIDTH - lives_surf.get_width() - 10, 10))

        # Speed indicator — bottom left (small)
        speed_surf = self.font_small.render(
            f"Speed: {self.ball_speed:.1f}", True, (150, 150, 200)
        )
        self.screen.blit(speed_surf, (10, SCREEN_HEIGHT - 30))

        # Thin separator line under HUD
        pygame.draw.line(self.screen, (50, 50, 80),
                         (0, 50), (SCREEN_WIDTH, 50), 1)

    def _draw_game_over(self):
        """
        Overlay the game-over screen with final score and restart hint.
        """
        # Semi-transparent dark overlay
        # Why a Surface with SRCALPHA? It lets us set an alpha (opacity)
        # value so the game board is dimly visible behind the text.
        overlay = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 180))   # Black at ~70% opacity
        self.screen.blit(overlay, (0, 0))

        # "GAME OVER" title
        title_surf = self.font_title.render("GAME OVER", True, (255, 80, 80))
        self.screen.blit(title_surf,
                         (SCREEN_WIDTH  // 2 - title_surf.get_width()  // 2,
                          SCREEN_HEIGHT // 2 - 80))

        # Final score
        score_surf = self.font_large.render(f"Final Score: {self.score}", True, SCORE_COLOR)
        self.screen.blit(score_surf,
                         (SCREEN_WIDTH  // 2 - score_surf.get_width()  // 2,
                          SCREEN_HEIGHT // 2))

        # Restart hint
        hint_surf = self.font_small.render("Press R to restart  |  Q to quit",
                                           True, TEXT_COLOR)
        self.screen.blit(hint_surf,
                         (SCREEN_WIDTH  // 2 - hint_surf.get_width()  // 2,
                          SCREEN_HEIGHT // 2 + 60))

    # ── Public API for the AI agent (used in Phase 3+) ─────────────

    def get_screen_image(self):
        """
        Capture the current frame as a raw pixel string.

        Why expose this?
        In Phase 3, tools.py will call this method to grab a screenshot,
        encode it as base64 PNG, and send it to Gemini Live as visual input.

        Returns:
            A pygame.Surface of the current screen — tools.py will convert
            it to base64 using pygame.image.tostring() + PIL or io.BytesIO.
        """
        # Return a copy so the agent can process it without racing the render loop
        return self.screen.copy()

    def apply_move(self, action: str):
        """
        Let the AI agent move the basket.

        Why expose this at the Game level (not just Basket)?
        The agent talks to the Game object as a single interface. The Game
        then delegates to Basket.apply_move(). This keeps tools.py clean —
        it only needs a reference to the Game instance, nothing else.

        action: "MOVE_LEFT" | "MOVE_RIGHT" | "STAY"
        """
        self.basket.apply_move(action)

    def get_state(self):
        """
        Return a lightweight JSON-serialisable snapshot of the game state.

        Why include this if we're using visual input?
        It's a useful debugging tool — we can log what the game state
        actually was when Gemini made a particular decision, which helps
        us evaluate whether the visual reasoning was correct.

        Also handy if we ever want to switch to coordinate-based input
        without rewriting the game.
        """
        return {
            "ball_x":       round(self.ball.x),
            "ball_y":       round(self.ball.y),
            "ball_speed":   round(self.ball_speed, 2),
            "basket_x":     self.basket.x,
            "basket_y":     self.basket.y,
            "basket_width": BASKET_WIDTH,
            "score":        self.score,
            "lives":        self.lives,
            "frame":        self.frame_count,
            "game_over":    self.game_over,
        }

    # ── Main game loop ───────────────────────────────────────────────

    def run(self):
        """
        The main game loop — runs until self.running is False.

        Classic loop structure:
            1. Handle events  (input)
            2. Update state   (logic)
            3. Draw frame     (output)
            4. Tick clock     (timing)

        This order ensures input is always processed before the game
        reacts to it, and the screen always shows the latest state.
        """
        while self.running:
            self._handle_events()   # Step 1: events (quit, keyboard)
            self._handle_keyboard() # Step 1b: continuous key polling
            self._update()          # Step 2: physics & game logic
            self._draw()            # Step 3: render everything
            self.clock.tick(FPS)    # Step 4: cap at FPS frames/sec

        # Clean Pygame shutdown
        pygame.quit()
        sys.exit()

