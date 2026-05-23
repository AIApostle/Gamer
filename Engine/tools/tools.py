"""
tools.py — Ball Catcher Game Tools for Gemini Live
====================================================
This file contains four things:

    1. TOOL DESCRIPTIONS  — what Gemini reads to understand each tool
    2. TOOL FUNCTIONS     — the Python logic that runs when Gemini calls a tool
    3. TOOLS DECLARATION  — the function_declarations dict passed to Gemini Live
    4. TOOL HANDLER       — receives Gemini's tool_call, dispatches, and responds
    5. RESPONSE RECEIVER  — listens to Gemini's session for tool calls only
                            (no audio/voice — this is a visual agent only)

Architecture note:
------------------
Gemini Live sees the game screen via share_screen() (in agent.py).
When it decides to act, it sends a tool_call with a function name and
args. receive_response_from_ai() picks that up and passes it to
tools_handler(), which dispatches to the right function and sends
all results back in one batched send_tool_response() call.

This matches your whiteboard pattern exactly — only the tool names,
descriptions, and game logic are different.
"""

import asyncio      # Async runtime — all tools and handler are async
import io           # In-memory buffer for image encoding (used in capture_screen)
import base64       # Encodes image bytes → base64 string for tool response
import pygame       # Direct access to Pygame display surface
from PIL import Image  # Pillow — converts Pygame surface to JPEG bytes


# ─────────────────────────────────────────────
#  GLOBAL GAME REFERENCE
# ─────────────────────────────────────────────
# Set once by calling register_game(game) in agent.py before the
# session starts. All tool functions read from this reference.
# Why global? tools_handler receives no game-aware context — this is
# the cleanest way to share the instance without circular imports.

_GAME = None


def register_game(game_instance):
    """
    Register the Game instance so all tool functions can access it.
    Call this once in agent.py before starting the Gemini session:

        from tools import register_game
        game = Game()
        register_game(game)
    """
    global _GAME
    _GAME = game_instance


def _require_game():
    """Return _GAME or raise a clear error if register_game() was skipped."""
    if _GAME is None:
        raise RuntimeError(
            "Game not registered. Call tools.register_game(game) before starting."
        )
    return _GAME


# ─────────────────────────────────────────────
#  TOOL DESCRIPTIONS
# ─────────────────────────────────────────────
# Gemini reads these descriptions to decide WHEN to call each tool
# and what arguments to pass. Write them from Gemini's perspective —
# what does Gemini need to know to use this tool correctly?
# Keep them specific: vague descriptions lead to wrong tool calls.

move_basket_desc = """
Move the basket left or right to catch the falling ball.
Call this tool every time you decide which direction the basket should move.
- Use MOVE_LEFT  when the ball is to the LEFT  of the basket center.
- Use MOVE_RIGHT when the ball is to the RIGHT of the basket center.
- Use STAY when the ball is already directly above the basket.
The basket moves a fixed number of pixels per call, so call it repeatedly
to close a large gap between the basket and the ball's X position.
"""

get_score_desc = """
Get the current game score, number of lives remaining, and whether the game is over.
Call this tool to check if lives have run out (game_over = true) so you can stop playing.
Also useful to track performance — if score is dropping, adjust your strategy.
"""

capture_screen_desc = """
Capture a still frame of the game screen and return it as a base64 JPEG image.
Use this tool when you need to closely inspect the current positions of the ball
and basket before deciding your next move. The image shows the full game window
including the score, lives, ball, and basket.
"""


# ─────────────────────────────────────────────
#  TOOL FUNCTIONS
# ─────────────────────────────────────────────

async def move_basket(action: str) -> dict:
    """
    Move the basket left, right, or keep it in place.

    Why normalise action before validating?
    Gemini can occasionally return slightly malformed strings — extra
    whitespace, lowercase letters. Normalising first means "move_left"
    and " MOVE_LEFT " both work correctly without a validation failure.

    Args:
        action: "MOVE_LEFT" | "MOVE_RIGHT" | "STAY"

    Returns a result dict that tools_handler wraps in function_responses.
    """
    action = action.strip().upper()

    VALID = {"MOVE_LEFT", "MOVE_RIGHT", "STAY"}

    if action not in VALID:
        # Structured error — Gemini reads this and self-corrects
        return {
            "success": False,
            "message": f"Invalid action '{action}'. Must be one of: {', '.join(sorted(VALID))}"
        }

    game = _require_game()
    game.apply_move(action)   # Delegates to Game → Basket (game.py)

    return {
        "success":  True,
        "action":   action,
        "basket_x": game.basket.x,
        "message":  f"Basket moved {action}. Current X position: {game.basket.x}px"
    }


async def get_score() -> dict:
    """
    Return current score, lives, game-over flag, and full game state.

    Why include full_state?
    Makes debugging easy — you can log exactly what the game looked like
    when Gemini made a decision. Also lets the agent reason about ball
    speed (difficulty) if needed.
    """
    game = _require_game()
    state = game.get_state()   # Full JSON snapshot from game.py

    return {
        "score":      state["score"],
        "lives":      state["lives"],
        "game_over":  state["game_over"],
        "ball_speed": state["ball_speed"],
        "frame":      state["frame"],
        "full_state": state
    }


async def capture_screen() -> dict:
    """
    Grab the current game frame and return it as a base64 JPEG string.

    Why JPEG here (not PNG)?
    Tool responses are sent back as JSON. JPEG at quality=80 is ~5–10x
    smaller than PNG — much better for a payload that Gemini just needs
    to inspect visually, not pixel-perfectly.

    Why run encoding on a thread?
    Image encoding is CPU-bound. asyncio.to_thread() moves it off the
    event loop so the game render loop isn't stalled during encoding.
    """
    game = _require_game()
    surface = game.get_screen_image()   # pygame.Surface copy (game.py)

    def _encode(surf):
        """Encode surface to JPEG bytes then base64 string."""
        raw = pygame.image.tostring(surf, "RGB")
        w, h = surf.get_size()
        img = Image.frombytes("RGB", (w, h), raw)
        img.thumbnail((768, 768))        # Resize to Gemini's sweet spot
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=80)
        return base64.b64encode(buf.getvalue()).decode("utf-8")

    image_b64 = await asyncio.to_thread(_encode, surface)
    w, h = surface.get_size()

    return {
        "status":       "ok",
        "image_base64": image_b64,
        "mime_type":    "image/jpeg",
        "width":        w,
        "height":       h,
        "frame":        game.frame_count
    }


# ─────────────────────────────────────────────
#  TOOL MAP  — name string → function
# ─────────────────────────────────────────────
# tools_handler uses this for O(1) dispatch — no if/elif chains.
# Adding a new tool = one new entry here + one new declaration below.
# The handler itself never needs to change.

GAME_TOOL_MAP = {
    "move_basket":    move_basket,
    "get_score":      get_score,
    "capture_screen": capture_screen,
}


# ─────────────────────────────────────────────
#  TOOLS DECLARATION  — passed to Gemini Live
# ─────────────────────────────────────────────
# This is the dict you pass into the Gemini Live session config so
# Gemini knows which tools exist and what arguments they accept.
# Structure matches your whiteboard pattern exactly.
#
# Why "NON_BLOCKING" behavior?
# Tells Gemini it doesn't need to wait for the tool result before
# continuing to stream — important for a real-time game agent where
# we want decisions to flow quickly without stalling the session.

tools = {
    "function_declarations": [

        # ── Tool 1: Move the basket ──────────────────────────────
        {
            "name": "move_basket",
            "description": move_basket_desc,
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "action": {
                        "type": "STRING",
                        # Enum hint — Gemini strongly prefers valid values
                        # but we still validate in the function as a safety net
                        "description": "Direction to move. One of: MOVE_LEFT, MOVE_RIGHT, STAY"
                    }
                },
                "required": ["action"]
            },
            "behavior": "NON_BLOCKING"
        },

        # ── Tool 2: Get the score ────────────────────────────────
        {
            "name": "get_score",
            "description": get_score_desc,
            "parameters": {
                "type": "OBJECT",
                "properties": {}   # No arguments needed
            },
            "behavior": "NON_BLOCKING"
        },

        # ── Tool 3: Capture the screen ───────────────────────────
        {
            "name": "capture_screen",
            "description": capture_screen_desc,
            "parameters": {
                "type": "OBJECT",
                "properties": {}   # No arguments needed
            },
            "behavior": "NON_BLOCKING"
        },

    ]
}


# ─────────────────────────────────────────────
#  TOOL HANDLER  — dispatches Gemini tool calls
# ─────────────────────────────────────────────

async def tools_handler(client_id, session, tool_call):
    """
    Receive Gemini's tool_call, run each requested tool, and send
    all results back in one batched send_tool_response() call.

    Why batch all responses before sending?
    Gemini Live expects all results for a turn to arrive together.
    Sending them one-by-one causes multiple round-trips and confuses
    the session state. One batched call is what Gemini prefers.

    Why match fc.id in the response?
    Gemini assigns a unique id to each function_call. It uses that id
    to match your result back to the correct call — critical when
    multiple tools fire in the same turn.

    Why per-tool try/except?
    If one tool crashes, the others should still send their results.
    A per-tool catch means partial failures don't kill the whole session.
    Gemini gets an error result for the failed tool and can recover.

    Args:
        client_id:  session identifier for logging
        session:    active Gemini Live session object
        tool_call:  tool_call object from Gemini's response
    """
    all_responses = []   # Accumulate all results before sending

    for fc in tool_call.function_calls:
        print(f"🎮 Tool called: [{fc.name}] | args: {fc.args} | client: {client_id}")

        func = GAME_TOOL_MAP.get(fc.name)

        if func is None:
            # Unknown tool name — send a clear error back to Gemini
            result = {
                "success": False,
                "message": f"Unknown tool '{fc.name}'. Available: {list(GAME_TOOL_MAP.keys())}"
            }
        else:
            try:
                # Unpack Gemini's args dict as keyword arguments.
                # e.g. fc.args = {"action": "MOVE_LEFT"}
                # becomes: move_basket(action="MOVE_LEFT")
                result = await func(**fc.args)

            except Exception as e:
                print(f"❌ Tool '{fc.name}' error: {e}")
                result = {
                    "success": False,
                    "message": f"Tool '{fc.name}' failed: {str(e)}"
                }

        # Append this tool's receipt — id must match fc.id exactly
        all_responses.append({
            "name":     fc.name,
            "id":       fc.id,
            "response": {"result": result}
        })

    # Send everything back at once — batched, as Gemini prefers
    await session.send_tool_response(function_responses=all_responses)
    print(f"✅ {len(all_responses)} tool response(s) sent | client: {client_id}")


# ─────────────────────────────────────────────
#  RESPONSE RECEIVER  — listens for tool calls
# ─────────────────────────────────────────────

async def receive_response_from_ai(session, client_id):
    """
    Listen to Gemini Live session responses and handle tool calls.

    Why no audio handling here?
    This is a visual game agent — there's no voice input or audio
    output in this use case. The receiver only needs to watch for
    tool_call events and dispatch them. If you add voice narration
    later, add the audio queue handling back from your original pattern.

    Why loop with session.receive()?
    Gemini Live is a streaming session. session.receive() returns an
    async iterable of turns. Each turn is itself async-iterable of
    response chunks. The outer while True keeps the listener alive
    for the full duration of the game session.

    Why check response.tool_call inside the inner loop?
    Gemini can emit text, audio, and tool_call events in the same turn.
    Checking each response chunk ensures we catch tool calls even if
    they arrive mid-turn alongside other content.

    Args:
        session:    active Gemini Live session object
        client_id:  session identifier string for logging
    """
    while True:
        # session.receive() yields one turn at a time
        turn = session.receive()

        async for response in turn:

            # ── Handle tool calls ────────────────────────────────
            # This is the only thing we care about in the game agent.
            # Gemini sees the screen via share_screen() and responds
            # by calling move_basket, get_score, or capture_screen.
           # if response.tool_call.function_calls:
            if response.tool_call:
                await tools_handler(client_id, session, response.tool_call)
                print(f"🎮 Tool call handled for client: {client_id}")

            # ── Optional: log any text Gemini sends ─────────────
            # Gemini might emit reasoning text alongside tool calls.
            # We don't act on it but logging helps with debugging.
            #if response.server_content and response.server_content.model_turn:
            if response.server_content and response.server_content.output_transcription:
                #for part in response.server_content.model_turn.parts:
                   # if hasattr(part, "text") and part.text:
                text = response.server_content.output_transcription.text
                if text:
                        print(f"💬 Gemini says: {text}")
