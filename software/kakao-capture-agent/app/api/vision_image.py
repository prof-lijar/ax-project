"""Prepare full screenshots for vision without changing stored capture evidence."""

import base64
import struct

from app.models import AgentError

MAX_IMAGE_BYTES = 20 * 1024**2
MAX_SOURCE_PIXELS = 16_000_000


def enhance_text(frame):
    """Gently enhance luminance edges without thresholding or deleting thin strokes."""
    import cv2
    import numpy as np

    # Apply the same brightness adjustment to each color channel. Flat bubble
    # backgrounds stay unchanged and direction/color cues remain available.
    luminance = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32)
    local = cv2.GaussianBlur(luminance, (0, 0), sigmaX=3.0)
    soft = cv2.GaussianBlur(luminance, (0, 0), sigmaX=0.8)
    adjustment = np.clip(
        0.15 * (luminance - local) + 0.4 * (luminance - soft), -12, 12
    )
    # A small cap limits halos and amplification of compression noise. Do not
    # denoise, erode, binarize or synthesize text: punctuation is evidence too.
    return np.clip(np.rint(frame.astype(np.float32) + adjustment[:, :, None]), 0, 255).astype(
        np.uint8
    )


def vision_image_url(png, *, lower_detail=False):
    """Enlarge and enhance a full screenshot; keep the source PNG untouched."""
    if len(png) > MAX_IMAGE_BYTES:
        raise AgentError("Workflow image exceeds 20 MiB; make the chat window smaller")
    if len(png) < 24 or png[:8] != b"\x89PNG\r\n\x1a\n" or png[12:16] != b"IHDR":
        raise AgentError("Cannot decode workflow screenshot as PNG")
    width, height = struct.unpack(">II", png[16:24])
    if not width or not height or width * height > MAX_SOURCE_PIXELS:
        raise AgentError(
            "Workflow screenshot exceeds the supported dimensions; make the chat window smaller"
        )
    # Response parsing also imports this module; only OCR needs native image libraries.
    import cv2
    import numpy as np

    from app.capture.screen_capture import encode_png

    try:
        frame = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_COLOR)
        if frame is None or frame.shape[:2] != (height, width):
            raise AgentError("Cannot decode workflow screenshot as PNG")
        if lower_detail:
            # Keep both bubble columns and the composer for orientation. The
            # accompanying full frame still supplies history and sender context.
            frame = frame[height // 2:]
        enlarged = cv2.resize(
            frame, (width * 2, frame.shape[0] * 2), interpolation=cv2.INTER_CUBIC
        )
        prepared = encode_png(enhance_text(enlarged))
    except cv2.error as error:
        raise AgentError("Cannot prepare workflow screenshot for vision") from error
    if len(prepared) > MAX_IMAGE_BYTES:
        raise AgentError("Enlarged workflow image exceeds 20 MiB; make the chat window smaller")
    return "data:image/png;base64," + base64.b64encode(prepared).decode("ascii")



def chat_image_parts(png, label):
    parts = [
        {"type": "text", "text": label},
        {"type": "image_url", "image_url": {"url": vision_image_url(png)}},
    ]
    _, height = struct.unpack(">II", png[16:24])
    if height >= 640:
        try:
            detail = vision_image_url(png, lower_detail=True)
        except AgentError:
            return parts
        parts.extend([
            {"type": "text", "text": (
                "Detail view of the lower half of the immediately preceding screenshot. "
                "Use it to read small characters. It shows the same messages, not new ones. "
                "Use the full view for bubble boundaries, sender and direction."
            )},
            {"type": "image_url", "image_url": {"url": detail}},
        ])
    return parts


def latest_bubble_views(png):
    """Return a marked context frame and a separate crop of one whole light bubble."""
    import cv2
    import numpy as np
    from app.capture.screen_capture import encode_png

    if len(png) < 24 or len(png) > MAX_IMAGE_BYTES or png[:8] != b"\x89PNG\r\n\x1a\n":
        raise AgentError("Invalid chat screenshot")
    width, height = struct.unpack(">II", png[16:24])
    if not 0 < width * height <= MAX_SOURCE_PIXELS:
        raise AgentError("Invalid chat screenshot dimensions")
    frame = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    if frame is None or frame.shape[:2] != (height, width):
        raise AgentError("Cannot decode chat screenshot")
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    _, _, stats, _ = cv2.connectedComponentsWithStats((gray > 240).astype(np.uint8))
    boxes = [(x, y, w, h) for x, y, w, h, area in stats[1:].tolist()
             if 0 <= x < width // 2
             and 24 <= w < width * .94 and h >= 16 and area >= w*h*.45]
    if not boxes:
        return png, None
    x, y, w, h = max(boxes, key=lambda b: b[1]+b[3])
    if x == 0 or y == 0 or x + w >= width or y + h >= height:
        return png, None
    crop = frame[max(0, y-5):y+h+5, max(0, x-5):x+w+5]
    scale = min(3, (MAX_SOURCE_PIXELS / (crop.shape[0]*crop.shape[1]))**.5)
    enlarged = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_LANCZOS4)
    detail = encode_png(enlarged)
    if len(detail) > MAX_IMAGE_BYTES:
        return png, None
    cv2.rectangle(frame, (max(0,x-3),max(0,y-3)), (x+w+2,y+h+2), (255,0,255), 2)
    return encode_png(frame), detail
