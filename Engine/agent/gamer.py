import os
import dotenv
from google.genai import  types
from google import genai
from  dotenv import load_dotenv
import asyncio
import sys
import pygame
from Game.Game_Setup import Game
from tools.tools import (
    register_game,                          # Wires the Game instance into tool functions
    tools,                                  # The function_declarations dict for Gemini
    receive_response_from_ai,              # Listens for Gemini tool calls
)
from tasks.task import share_screen  # Streams Pygame window → Gemini at 1 FPS



load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    raise RuntimeError("missing GEMINI_API_KEY in environment variable")




SYSTEM_PROMPT = """
You are an AI agent playing a Ball Catcher game. Your goal is to score as many
points as possible by catching falling balls with a basket.

GAME RULES:
- A single ball drops from a random X position at the top of the screen.
- You control a basket that slides left and right along the bottom of the screen.
- Catch the ball → +1 point. Miss the ball → -1 point and lose a life.
- You have 5 lives. When lives reach 0, the game ends.
- After each catch, the ball speeds up slightly — act faster over time.

YOUR TOOLS:
1. move_basket(action)  — move the basket. Call this every second to track the ball.
   - MOVE_LEFT  : ball is to the LEFT of the basket
   - MOVE_RIGHT : ball is to the RIGHT of the basket
   - STAY       : ball is directly above the basket
2. get_score()          — check current score, lives, and whether game is over.
3. capture_screen()     — get a still frame if you need to inspect positions closely.

YOUR STRATEGY:
- You can see the game screen continuously. Use what you see to track the ball.
- The basket moves a fixed number of pixels per call. If the ball is far away,
  call move_basket multiple times in quick succession to close the gap.
- Prioritise catching over perfect positioning — an imperfect catch is better
  than a miss.
- Call get_score() periodically to check if the game is over. Stop playing
  when game_over is true.
- Do not narrate or explain your moves. Just call tools and act.
"""


CLIENT_ID = "ball-catcher-agent-01"


# ─────────────────────────────────────────────
#  GAME LOOP  — keeps Pygame alive
# ─────────────────────────────────────────────

async def game_loop(game: Game):
    """
    Run the Pygame game loop asynchronously at 60 FPS.

    Why async instead of the synchronous game.run()?
    game.run() blocks forever in a while loop — it would prevent
    share_screen() and receive_response_from_ai() from ever running.
    By breaking the loop into discrete async steps and yielding with
    asyncio.sleep(0), we let the event loop interleave all three tasks
    on the same thread without any of them starving the others.

    Why asyncio.sleep(0) instead of clock.tick(FPS)?
    clock.tick(FPS) is a blocking sleep — it holds the thread for the
    full frame duration. asyncio.sleep(0) yields control back to the
    event loop immediately after each frame, letting share_screen() and
    receive_response_from_ai() make progress between frames.
    The clock still paces the loop at 60 FPS via its internal tick.

    Why check game.running here (not inside Game)?
    game_loop owns the lifecycle — when the user closes the Pygame
    window, game.running becomes False and this coroutine exits cleanly,
    which triggers shutdown of the whole agent via the CancelledError
    propagation in run_agent().
    """
    while game.running:
        # Step 1 — process window close / keyboard events
        game._handle_events()

        # Step 2 — poll held keys for continuous basket movement
        # (Phase 1 keyboard control — still active for manual testing.
        #  The AI agent's move_basket() calls happen in parallel via
        #  receive_response_from_ai(), so both can drive the basket.)
        game._handle_keyboard()

        # Step 3 — advance physics and check catch/miss
        game._update()

        # Step 4 — render the current frame
        game._draw()

        # Step 5 — cap at FPS and yield to the event loop
        game.clock.tick(game.FPS if hasattr(game, "FPS") else 60)
        await asyncio.sleep(0)   # ← yield: lets other coroutines run

    # game.running went False — signal the rest of the agent to shut down
    print("🎮 Game window closed — shutting down agent.")




client = genai.Client(api_key=api_key)

# defines the gemini model we are using
#MODEL = "gemini-2.5-flash-native-audio-preview-12-2025"
#MODEL = "gemini-2.5-flash-preview-native-audio-dialog"

MODEL = "gemini-3.1-flash-live-preview"


config = types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        output_audio_transcription=types.AudioTranscriptionConfig(),
        tools=[tools],
        system_instruction=types.Content(
            parts=[types.Part(text=SYSTEM_PROMPT)],
            role="user"
        )
    )


async def run_agent():
    print("🎮 Starting Ball Catcher game...")
    game = Game()

    # Wire the Game instance into tools.py so capture_screen,
    # move_basket, and get_score can all call game methods directly.
    register_game(game)
    print("✅ Game registered with tools.")


    print("🔗 Connecting to Gemini Live session...")

    async with client.aio.live.connect(model=MODEL, config=config) as session:
        print("✅ Gemini Live session open. Starting agent tasks...\n")

        # Send an initial prompt to kick off Gemini's reasoning loop.
        # Without this, Gemini waits for input before doing anything.
        # We tell it the game has started and it should begin playing.
        await session.send_client_content(
            turns=types.Content(
                parts=[types.Part(text="The game has started. Begin playing now. Move the basket to catch the falling ball.")],
                role="user"
            )
        )

        try:
            # Run all three tasks concurrently on the same event loop.
            #
            # game_loop      — Pygame renders at 60 FPS, handles events
            # share_screen   — sends a JPEG frame to Gemini every second
            # receive_...    — listens for tool_call events from Gemini
            #                  and dispatches them via tools_handler
            #
            # asyncio.gather() runs them all and returns when the first
            # one raises an exception or exits (e.g. game window closed).
            await asyncio.gather(
                game_loop(game),
                share_screen(session),
                receive_response_from_ai(session, CLIENT_ID),
            )

        except asyncio.CancelledError:
            # Normal shutdown path — one task ended, gather cancelled the rest
            print("🛑 Agent tasks cancelled — shutting down cleanly.")

        except Exception as e:
            # Unexpected error — log it before cleanup
            print(f"❌ Agent error: {e}")
            raise

        finally:
            # Always clean up Pygame, regardless of how we got here.
            # pygame.quit() releases the display and audio subsystems.
            print("🧹 Cleaning up Pygame...")
            pygame.quit()
            print("👋 Agent shut down.")


# ─────────────────────────────────────────────
#  ENTRY POINT
# ─────────────────────────────────────────────

if __name__ == "__main__":
    """
    Start the agent with: python agent.py

    Why asyncio.run()?
    asyncio.run() creates a fresh event loop, runs the coroutine until
    it completes, then closes the loop and cleans up. It's the correct
    top-level entry point for an async program in Python 3.7+.

    Why not loop.run_until_complete()?
    asyncio.run() handles loop creation, exception propagation, and
    cleanup in one call. run_until_complete() requires manual loop
    management and is more error-prone.

    KeyboardInterrupt (Ctrl+C) is caught separately to give a clean
    shutdown message instead of a raw traceback.
    """
    try:
        asyncio.run(run_agent())
    except KeyboardInterrupt:
        print("\n⌨️  Interrupted by user (Ctrl+C). Goodbye!")
        sys.exit(0)