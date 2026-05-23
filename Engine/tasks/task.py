import os
import mss
import io
import cv2
from PIL import Image
import asyncio
from google.genai import  types




async def share_screen(session):

    with mss.mss() as sct:
        # Select the monitor to capture (usually monitors[1] is the primary)
        monitor = sct.monitors[1]
        
        while True:
            # 1. Capture the screen
            sct_img = sct.grab(monitor)
            
            # 2. Convert to PIL Image for easy resizing/encoding
            # Note: sct_img is in BGRA format
            img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")
            
            # 3. Optimization: Resize to 768x768 (API sweet spot)
            img.thumbnail((768, 768))
            
            # 4. Encode to JPEG bytes
            buffer = io.BytesIO()
            img.save(buffer, format="JPEG", quality=80)
            frame_bytes = buffer.getvalue()
            
            # 5. Send to Gemini session
            await session.send_realtime_input(
                video=types.Blob(
                    data=frame_bytes,
                    mime_type="image/jpeg"
                )
            )
            
            # 6. Strict 1 FPS limit
            await asyncio.sleep(1.0)