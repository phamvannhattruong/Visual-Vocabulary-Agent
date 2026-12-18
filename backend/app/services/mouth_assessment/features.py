"""Pure geometry shared by annotation and practice."""
import math
from numbers import Real

MODEL_SHA256 = "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"
OUTER_LIPS = (61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146)
INNER_LIPS = (78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95)
BLENDSHAPES = ("jawOpen", "mouthClose", "mouthPucker", "mouthFunnel", "mouthStretchLeft", "mouthStretchRight")


def mouth_measurements(result, width: int, height: int) -> dict:
    """Return dataset-compatible measurements without loading MediaPipe."""
    if len(result.face_landmarks) != 1:
        status = "multiple_faces" if result.face_landmarks else "no_face"
        return {"status": status, "landmarks": None, "metrics": None}

    points = result.face_landmarks[0]

    invalid = {"status": "invalid_landmarks", "landmarks": None, "metrics": None}
    if not points or width <= 0 or height <= 0:
        return invalid
    for index in (33, 263) + OUTER_LIPS + INNER_LIPS:
        if index >= len(points) or points[index] is None:
            return invalid
        if not all(isinstance(v, Real) and math.isfinite(v)
                   for v in (getattr(points[index], 'x', None), getattr(points[index], 'y', None))):
            return invalid

    def distance(left: int, right: int) -> float:
        dx = (points[left].x - points[right].x) * width
        dy = (points[left].y - points[right].y) * height
        return math.hypot(dx, dy)

    eye_span = distance(33, 263)
    width_px = distance(61, 291)
    opening_px = distance(13, 14)
    if min(eye_span, width_px) <= 0 or not math.isfinite(eye_span + width_px + opening_px):
        return invalid
    categories = getattr(result, "face_blendshapes", None)
    blendshapes = categories[0] if categories else []
    return {
        "status": "tracked",
        "landmarks": {
            str(index): [round(points[index].x, 6), round(points[index].y, 6)]
            for index in OUTER_LIPS + INNER_LIPS
        },
        "metrics": {
            "eye_span_px": round(eye_span, 4),
            "mouth_width_ratio": round(width_px / eye_span, 6),
            "mouth_opening_ratio": round(opening_px / eye_span, 6),
            "mouth_aspect_ratio": round(opening_px / width_px, 6),
            "blendshapes": {
                item.category_name: round(item.score, 6)
                for item in blendshapes
                if item.category_name in BLENDSHAPES
                and isinstance(item.score, Real) and math.isfinite(item.score)
            },
        },
    }
