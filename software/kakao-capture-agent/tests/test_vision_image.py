import base64
import struct

import cv2
import numpy as np
import pytest

from app.api import vision_image
from app.capture.screen_capture import encode_png
from app.models import AgentError


def test_enlargement_preserves_full_frame_and_source_bytes():
    frame = np.zeros((63, 37, 3), dtype=np.uint8)
    frame[:31, :18] = (255, 0, 0)
    frame[:31, 18:] = (0, 255, 0)
    frame[31:, :18] = (0, 0, 255)
    frame[31:, 18:] = (255, 255, 255)
    png = encode_png(frame)
    original = bytes(png)
    url = vision_image.vision_image_url(png)
    prefix, data = url.split(",")
    assert prefix == "data:image/png;base64"
    enlarged = cv2.imdecode(np.frombuffer(base64.b64decode(data), dtype=np.uint8), cv2.IMREAD_COLOR)
    assert enlarged.shape == (126, 74, 3)
    for y, x in ((8, 8), (8, 28), (50, 8), (50, 28)):
        np.testing.assert_array_equal(enlarged[y * 2, x * 2], frame[y, x])
    assert png == original


@pytest.mark.parametrize("background,ink", [(210, 170), (40, 80)])
def test_faint_digits_and_punctuation_gain_contrast_without_losing_components(background, ink):
    frame = np.full((60, 300, 3), background, dtype=np.uint8)
    cv2.putText(frame, "163-33 / 001_2180", (8, 38), cv2.FONT_HERSHEY_SIMPLEX,
                0.65, (ink, ink, ink), 1, cv2.LINE_AA)
    plain = cv2.resize(frame, (600, 120), interpolation=cv2.INTER_CUBIC)
    url = vision_image.vision_image_url(encode_png(frame))
    prepared = cv2.imdecode(np.frombuffer(base64.b64decode(url.split(",")[1]), np.uint8),
                            cv2.IMREAD_COLOR)
    before = cv2.cvtColor(plain, cv2.COLOR_BGR2GRAY).astype(float)
    after = cv2.cvtColor(prepared, cv2.COLOR_BGR2GRAY).astype(float)
    strokes = np.abs(before - background) > abs(ink - background) / 2
    assert np.mean(np.abs(after[strokes] - background)) > np.mean(
        np.abs(before[strokes] - background)
    )
    after_strokes = np.abs(after - background) > abs(ink - background) / 2
    before_count = cv2.connectedComponents(strokes.astype(np.uint8))[0]
    after_count = cv2.connectedComponents(after_strokes.astype(np.uint8))[0]
    assert after_count == before_count and before_count > 10
    np.testing.assert_array_equal(prepared[:10], plain[:10])


@pytest.mark.parametrize("color", [(255, 255, 255), (30, 30, 30), (90, 200, 240)])
def test_uniform_bubble_background_is_not_changed(color):
    frame = np.full((40, 80, 3), color, dtype=np.uint8)
    np.testing.assert_array_equal(vision_image.enhance_text(frame), frame)


def test_enhancement_is_bounded_and_does_not_mutate_input(frame):
    original = frame.copy()
    enhanced = vision_image.enhance_text(frame)
    assert np.max(np.abs(enhanced.astype(int) - original.astype(int))) <= 12
    np.testing.assert_array_equal(frame, original)


@pytest.mark.parametrize("png", [b"", b"not png", b"\x89PNG\r\n\x1a\n" + b"\0" * 24])
def test_invalid_image_is_rejected(png):
    with pytest.raises(AgentError, match="decode"):
        vision_image.vision_image_url(png)


def test_oversized_dimensions_rejected_before_decode(monkeypatch):
    png = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 100000, 100000)
    monkeypatch.setattr(cv2, "imdecode", lambda *args: pytest.fail("must reject before decoding"))
    with pytest.raises(AgentError, match="dimensions"):
        vision_image.vision_image_url(png)


def test_enlarged_payload_limit_is_checked(frame, monkeypatch):
    png = encode_png(frame)
    monkeypatch.setattr(vision_image, "MAX_IMAGE_BYTES", len(png) + 1)
    with pytest.raises(AgentError, match="Enlarged workflow image"):
        vision_image.vision_image_url(png)


def test_tall_chat_detail_keeps_both_bubble_columns():
    frame = np.zeros((641, 400, 3), dtype=np.uint8)
    frame[320:, :200] = (80, 120, 160)
    frame[320:, 200:] = (220, 180, 140)
    parts = vision_image.chat_image_parts(encode_png(frame), "AFTER")

    def decode(part):
        data = part["image_url"]["url"].split(",", 1)[1]
        return cv2.imdecode(np.frombuffer(base64.b64decode(data), np.uint8), cv2.IMREAD_COLOR)

    assert decode(parts[1]).shape == (1282, 800, 3)
    detail = decode(parts[3])
    assert detail.shape == (642, 800, 3)
    np.testing.assert_array_equal(detail[240, 50], frame[440, 25])
    np.testing.assert_array_equal(detail[240, 750], frame[440, 375])


def test_latest_clipped_bubble_does_not_fall_back_to_older_complete_one():
    frame = np.zeros((300, 400, 3), dtype=np.uint8)
    frame[25:75, 32:250] = 255
    frame[220:, 32:290] = 255
    png = encode_png(frame)
    assert vision_image.latest_bubble_views(png) == (png, None)
