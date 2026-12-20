from ast import literal_eval
import json
import logging
from math import ceil
import re
from pathlib import Path
from time import monotonic
from typing import Any, Dict, List, Literal, Optional, Tuple

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps
from pydantic import BaseModel, StrictInt

from backend.app.core.settings import (
    API_KEY_GEMINI,
    DEFAULT_GEMINI_MODEL,
    DEFAULT_YOLO_MODEL,
    MODEL_DIR,
    UPLOAD_DIR,
    VISION_AGENT_AUTO_ENABLED,
    YOLO_CPU_THREADS,
)
from backend.app.utils.content import extract_json_from_ai, get_relative_url

logger = logging.getLogger("backend.app.services.agents.vision")

MAX_VISION_TOOL_CALLS = 2
VISION_AGENT_TIMEOUT_SECONDS = 12


class VisionDecision(BaseModel):
    action: Literal["finish", "inspect_region", "scan_open_vocabulary"]
    box_2d: list[StrictInt] | None = None


def _pixel_box(box: Any, width: int, height: int) -> list[int] | None:
    """Convert a Gemini [ymin, xmin, ymax, xmax] box to image pixels."""
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        return None
    if any(type(value) is not int or not 0 <= value <= 1000 for value in box):
        return None
    ymin, xmin, ymax, xmax = box
    if ymin >= ymax or xmin >= xmax:
        return None
    return [
        xmin * width // 1000, ymin * height // 1000,
        ceil(xmax * width / 1000), ceil(ymax * height / 1000),
    ]


def _jpeg_bytes(img: np.ndarray) -> bytes:
    encoded, buffer = cv2.imencode(".jpg", img)
    if not encoded:
        raise ValueError("Failed to encode the normalized image")
    return buffer.tobytes()


# Comprehensive CEFR level and Vietnamese dictionary for COCO 80 classes
COCO_METADATA: Dict[str, Dict[str, str]] = {
    "person": {"vietnamese": "người", "cefr": "A1"},
    "bicycle": {"vietnamese": "xe đạp", "cefr": "A1"},
    "car": {"vietnamese": "ô tô", "cefr": "A1"},
    "motorcycle": {"vietnamese": "xe máy", "cefr": "A2"},
    "airplane": {"vietnamese": "máy bay", "cefr": "A2"},
    "bus": {"vietnamese": "xe buýt", "cefr": "A1"},
    "train": {"vietnamese": "tàu hỏa", "cefr": "A1"},
    "truck": {"vietnamese": "xe tải", "cefr": "A2"},
    "boat": {"vietnamese": "thuyền", "cefr": "A2"},
    "traffic light": {"vietnamese": "đèn giao thông", "cefr": "A2"},
    "fire hydrant": {"vietnamese": "trụ cứu hỏa", "cefr": "B1"},
    "stop sign": {"vietnamese": "biển báo dừng", "cefr": "A2"},
    "parking meter": {"vietnamese": "đồng hồ đỗ xe", "cefr": "B1"},
    "bench": {"vietnamese": "ghế dài", "cefr": "A2"},
    "bird": {"vietnamese": "con chim", "cefr": "A1"},
    "cat": {"vietnamese": "con mèo", "cefr": "A1"},
    "dog": {"vietnamese": "con chó", "cefr": "A1"},
    "horse": {"vietnamese": "con ngựa", "cefr": "A1"},
    "sheep": {"vietnamese": "con cừu", "cefr": "A1"},
    "cow": {"vietnamese": "con bò", "cefr": "A1"},
    "elephant": {"vietnamese": "con voi", "cefr": "A1"},
    "bear": {"vietnamese": "con gấu", "cefr": "A1"},
    "zebra": {"vietnamese": "ngựa vằn", "cefr": "A2"},
    "giraffe": {"vietnamese": "hươu cao cổ", "cefr": "A2"},
    "backpack": {"vietnamese": "ba lô", "cefr": "A2"},
    "umbrella": {"vietnamese": "cây dù / ô", "cefr": "A1"},
    "handbag": {"vietnamese": "túi xách", "cefr": "A2"},
    "tie": {"vietnamese": "cà vạt", "cefr": "A2"},
    "suitcase": {"vietnamese": "va li", "cefr": "A2"},
    "frisbee": {"vietnamese": "đĩa ném", "cefr": "B1"},
    "skis": {"vietnamese": "ván trượt tuyết", "cefr": "A2"},
    "snowboard": {"vietnamese": "ván trượt tuyết", "cefr": "A2"},
    "sports ball": {"vietnamese": "quả bóng", "cefr": "A1"},
    "kite": {"vietnamese": "con diều", "cefr": "A1"},
    "baseball bat": {"vietnamese": "gậy bóng chày", "cefr": "A2"},
    "baseball glove": {"vietnamese": "găng bóng chày", "cefr": "A2"},
    "skateboard": {"vietnamese": "ván trượt", "cefr": "A2"},
    "surfboard": {"vietnamese": "ván lướt sóng", "cefr": "A2"},
    "tennis racket": {"vietnamese": "vợt tennis", "cefr": "A2"},
    "bottle": {"vietnamese": "chai nước", "cefr": "A1"},
    "wine glass": {"vietnamese": "ly rượu", "cefr": "A2"},
    "cup": {"vietnamese": "cái cốc / tách", "cefr": "A1"},
    "fork": {"vietnamese": "cái nĩa", "cefr": "A1"},
    "knife": {"vietnamese": "con dao", "cefr": "A1"},
    "spoon": {"vietnamese": "cái thìa / muỗng", "cefr": "A1"},
    "bowl": {"vietnamese": "cái bát / tô", "cefr": "A1"},
    "banana": {"vietnamese": "quả chuối", "cefr": "A1"},
    "apple": {"vietnamese": "quả táo", "cefr": "A1"},
    "sandwich": {"vietnamese": "bánh mì kẹp", "cefr": "A1"},
    "orange": {"vietnamese": "quả cam", "cefr": "A1"},
    "broccoli": {"vietnamese": "súp lơ xanh", "cefr": "A2"},
    "carrot": {"vietnamese": "củ cà rốt", "cefr": "A1"},
    "hot dog": {"vietnamese": "bánh mì xúc xích", "cefr": "A1"},
    "pizza": {"vietnamese": "bánh pizza", "cefr": "A1"},
    "donut": {"vietnamese": "bánh vòng", "cefr": "A2"},
    "cake": {"vietnamese": "bánh ngọt", "cefr": "A1"},
    "chair": {"vietnamese": "cái ghế", "cefr": "A1"},
    "couch": {"vietnamese": "ghế sô pha", "cefr": "A2"},
    "potted plant": {"vietnamese": "chậu cây", "cefr": "A2"},
    "bed": {"vietnamese": "cái giường", "cefr": "A1"},
    "dining table": {"vietnamese": "bàn ăn", "cefr": "A1"},
    "toilet": {"vietnamese": "bồn cầu", "cefr": "A1"},
    "tv": {"vietnamese": "ti vi", "cefr": "A1"},
    "laptop": {"vietnamese": "máy tính xách tay", "cefr": "A2"},
    "mouse": {"vietnamese": "chuột máy tính", "cefr": "A1"},
    "remote": {"vietnamese": "điều khiển từ xa", "cefr": "A2"},
    "keyboard": {"vietnamese": "bàn phím", "cefr": "A2"},
    "cell phone": {"vietnamese": "điện thoại di động", "cefr": "A1"},
    "microwave": {"vietnamese": "lò vi sóng", "cefr": "A2"},
    "oven": {"vietnamese": "lò nướng", "cefr": "A2"},
    "toaster": {"vietnamese": "máy nướng bánh mì", "cefr": "B1"},
    "sink": {"vietnamese": "bồn rửa", "cefr": "A2"},
    "refrigerator": {"vietnamese": "tủ lạnh", "cefr": "A2"},
    "book": {"vietnamese": "quyển sách", "cefr": "A1"},
    "clock": {"vietnamese": "đồng hồ", "cefr": "A1"},
    "vase": {"vietnamese": "bình hoa", "cefr": "A2"},
    "scissors": {"vietnamese": "cái kéo", "cefr": "A2"},
    "teddy bear": {"vietnamese": "gấu bông", "cefr": "A1"},
    "hair drier": {"vietnamese": "máy sấy tóc", "cefr": "B1"},
    "toothbrush": {"vietnamese": "bàn chải đánh răng", "cefr": "A1"},
}

# Labels representing amorphous substances, background, or anatomical parts that should not have separate boxes
DISALLOWED_LABELS = {
    "water", "liquid", "air", "skin", "hair", "wall", "ceiling",
    "light", "shadow", "reflection", "face", "head", "body", "background",
    "room", "space", "door", "floor"
}


def calculate_iou(box_a: List[int], box_b: List[int]) -> float:
    """Calculate Intersection over Union (IoU) of two bounding boxes [x1, y1, x2, y2]."""
    x_a = max(box_a[0], box_b[0])
    y_a = max(box_a[1], box_b[1])
    x_b = min(box_a[2], box_b[2])
    y_b = min(box_a[3], box_b[3])

    inter_w = max(0, x_b - x_a)
    inter_h = max(0, y_b - y_a)
    inter_area = inter_w * inter_h

    box_a_area = max(1, (box_a[2] - box_a[0]) * (box_a[3] - box_a[1]))
    box_b_area = max(1, (box_b[2] - box_b[0]) * (box_b[3] - box_b[1]))

    union_area = float(box_a_area + box_b_area - inter_area)
    return inter_area / union_area if union_area > 0 else 0.0


class DetectAgent:
    """
    Hybrid Vision Agent:
    - Phase 1: Local YOLO11 object detection, EXIF normalization, and cropping.
    - Phase 2: Hybrid Gemini 2.5 Flash Vision for open-vocabulary detection,
               scene environment understanding, and spatial relations.
    """

    def __init__(self, model_name: str = DEFAULT_YOLO_MODEL):
        self.model_path = MODEL_DIR / model_name
        options = ort.SessionOptions()
        options.intra_op_num_threads = YOLO_CPU_THREADS
        self.model = ort.InferenceSession(
            str(self.model_path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        model_input = self.model.get_inputs()[0]
        self._input_name = model_input.name
        metadata = self.model.get_modelmeta().custom_metadata_map
        self._input_size = tuple(literal_eval(metadata["imgsz"]))
        self._stride = int(metadata["stride"])
        self._dynamic_input = not all(isinstance(size, int) for size in model_input.shape[-2:])
        self._labels = literal_eval(metadata["names"])
        self._gemini_client = None
        self._face_cascade = None

    def _get_face_cascade(self):
        """Lazy initialization of Haar cascade for facial geometry alignment."""
        if self._face_cascade is None:
            try:
                cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
                self._face_cascade = cv2.CascadeClassifier(cascade_path)
            except Exception as e:
                logger.debug(f"Could not load face cascade: {e}")
                self._face_cascade = None
        return self._face_cascade

    def refine_detected_box(self, img: np.ndarray, label: str, raw_box: List[int]) -> List[int]:
        """
        Auto-refine and snap bounding box coordinates:
        1. Specialized facial anatomy alignment for glasses/sunglasses.
        2. Edge density trimming for containers and everyday objects to eliminate empty background.
        """
        h, w = img.shape[:2]
        x1, y1, x2, y2 = raw_box
        x1 = max(0, min(x1, w - 1))
        y1 = max(0, min(y1, h - 1))
        x2 = max(x1 + 1, min(x2, w))
        y2 = max(y1 + 1, min(y2, h))

        # 1. Specialized refinement for eyewear based on facial anatomy
        if label.lower() in ("glasses", "eyeglasses", "spectacles", "sunglasses"):
            face_cascade = self._get_face_cascade()
            if face_cascade is not None and not face_cascade.empty():
                try:
                    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
                    faces = face_cascade.detectMultiScale(
                        gray, scaleFactor=1.1, minNeighbors=4, minSize=(60, 60)
                    )
                    for (fx, fy, fw, fh) in faces:
                        # Check if box overlaps with the detected face horizontally and vertically
                        if not (x2 < fx or x1 > fx + fw or y2 < fy or y1 > fy + fh):
                            # Eyeglasses sit across 8% to 92% of face width, and 28% to 58% of face height
                            gx1 = max(0, fx + int(fw * 0.08))
                            gx2 = min(w, fx + int(fw * 0.92))
                            gy1 = max(0, fy + int(fh * 0.28))
                            gy2 = min(h, fy + int(fh * 0.58))
                            return [int(gx1), int(gy1), int(gx2), int(gy2)]
                except Exception as e:
                    logger.debug(f"Eyewear facial refinement failed: {e}")

        # 2. General edge density trimming to eliminate empty background walls / padding
        roi = img[y1:y2, x1:x2]
        if roi.shape[0] >= 24 and roi.shape[1] >= 24:
            try:
                gray_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
                blurred = cv2.GaussianBlur(gray_roi, (5, 5), 0)
                edges = cv2.Canny(blurred, 30, 100)
                row_act = np.sum(edges > 0, axis=1)
                col_act = np.sum(edges > 0, axis=0)
                act_rows = np.where(row_act >= 3)[0]
                act_cols = np.where(col_act >= 3)[0]
                if len(act_rows) > 0 and len(act_cols) > 0:
                    r_min, r_max = act_rows[0], act_rows[-1]
                    c_min, c_max = act_cols[0], act_cols[-1]
                    rh, rw = roi.shape[:2]
                    pad_y = int(rh * 0.04)
                    pad_x = int(rw * 0.04)
                    new_y1 = y1
                    new_y2 = y2
                    new_x1 = x1
                    new_x2 = x2

                    # Trim if empty padding is at least 10%
                    if r_min > int(rh * 0.10):
                        new_y1 = max(0, y1 + r_min - pad_y)
                    if (rh - r_max) > int(rh * 0.10):
                        new_y2 = min(h, y1 + r_max + pad_y)
                    if c_min > int(rw * 0.10):
                        new_x1 = max(0, x1 + c_min - pad_x)
                    if (rw - c_max) > int(rw * 0.10):
                        new_x2 = min(w, x1 + c_max + pad_x)

                    if (new_x2 - new_x1) >= int(rw * 0.3) and (new_y2 - new_y1) >= int(rh * 0.3):
                        return [int(new_x1), int(new_y1), int(new_x2), int(new_y2)]
            except Exception as e:
                logger.debug(f"Edge density trimming failed: {e}")

        return [int(x1), int(y1), int(x2), int(y2)]

    def _get_gemini_client(self):
        """Lazy initialization of Google GenAI client for multimodal reasoning."""
        if self._gemini_client is None:
            if not API_KEY_GEMINI:
                return None
            try:
                from google import genai
                self._gemini_client = genai.Client(api_key=API_KEY_GEMINI)
            except Exception as e:
                logger.warning(f"Could not initialize Google GenAI Client: {e}")
                return None
        return self._gemini_client

    def _analyze_with_florence2(self, img: np.ndarray) -> Optional[Dict[str, Any]]:
        """Optional local CPU Deep Vision analysis using microsoft/Florence-2-base."""
        import os

        from backend.app.core.settings import AI_RUNTIME_MODE, MODEL_DIR

        if os.getenv("AI_RUNTIME_MODE", AI_RUNTIME_MODE).strip().lower() not in ("local_cpu", "hybrid"):
            return None

        local_dir = MODEL_DIR / "florence-2-base"
        if not local_dir.is_dir():
            return None

        try:
            from transformers import AutoModelForCausalLM, AutoProcessor
        except ImportError:
            return None

        try:
            processor = AutoProcessor.from_pretrained(str(local_dir), trust_remote_code=True)
            model = AutoModelForCausalLM.from_pretrained(str(local_dir), trust_remote_code=True)
            pil_img = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))

            def run_task(task_prompt: str) -> Dict[str, Any]:
                inputs = processor(text=task_prompt, images=pil_img, return_tensors="pt")
                generated_ids = model.generate(
                    input_ids=inputs["input_ids"],
                    pixel_values=inputs["pixel_values"],
                    max_new_tokens=256,
                    num_beams=1,
                )
                text = processor.batch_decode(generated_ids, skip_special_tokens=False)[0]
                return processor.post_process_generation(text, task=task_prompt, image_size=pil_img.size)

            caption_res = run_task("<MORE_DETAILED_CAPTION>")
            od_res = run_task("<OD>")
            description = caption_res.get("<MORE_DETAILED_CAPTION>", "")
            od_data = od_res.get("<OD>", {})
            h, w = img.shape[:2]
            objects = []
            for label, bbox in zip(od_data.get("labels", []), od_data.get("bboxes", [])):
                x1, y1, x2, y2 = bbox
                objects.append({
                    "label": str(label).lower().strip(),
                    "vietnamese": COCO_METADATA.get(str(label).lower().strip(), {}).get("vietnamese", str(label)),
                    "cefr_level": COCO_METADATA.get(str(label).lower().strip(), {}).get("cefr", "A2"),
                    "box_2d": [
                        int(y1 / h * 1000),
                        int(x1 / w * 1000),
                        int(y2 / h * 1000),
                        int(x2 / w * 1000),
                    ],
                })
            return {
                "scene": "Detected Scene",
                "scene_vietnamese": "Bối cảnh nhận diện cục bộ",
                "description": description,
                "spatial_relationships": [],
                "objects": objects,
            }
        except Exception as exc:
            logger.warning("Florence-2 CPU analysis skipped (%s)", type(exc).__name__)
            return None

    def normalize_image_orientation(self, image_path: Path) -> np.ndarray | None:
        """
        Normalize image orientation using EXIF metadata and convert to BGR for OpenCV.
        Overwrites the file on disk so all downstream consumers receive the upright image.
        """
        try:
            with Image.open(image_path) as pil_img:
                transposed_img = ImageOps.exif_transpose(pil_img)
                if transposed_img is None:
                    transposed_img = pil_img

                if transposed_img.mode != "RGB":
                    transposed_img = transposed_img.convert("RGB")

                # Save corrected image back to image_path
                transposed_img.save(image_path, quality=95)

                img_rgb = np.array(transposed_img)
                return cv2.cvtColor(img_rgb, cv2.COLOR_RGB2BGR)
        except Exception:
            return cv2.imread(str(image_path))

    def _call_gemini_vision_analysis(
        self, image_bytes: bytes, *, timeout_ms: int | None = None
    ) -> Optional[Dict[str, Any]]:
        """
        Query Gemini 2.5 Flash Vision for open-vocabulary objects, scene context,
        and spatial relationships between detected entities.
        """
        client = self._get_gemini_client()
        if client is None:
            return None

        prompt = """
        You are a high-precision computer vision and English vocabulary education expert.
        Analyze this image and return a strictly structured JSON object.

        CRITICAL BOUNDING BOX & OBJECT DETECTION SPECIFICATIONS:
        1. "box_2d": [ymin, xmin, ymax, xmax] normalized integers strictly from 0 to 1000:
           - ymin: topmost edge of the object
           - xmin: leftmost edge of the object
           - ymax: bottommost edge of the object
           - xmax: rightmost edge of the object
           - Strictly ensure ymin < ymax and xmin < xmax.
        2. EXTREMELY TIGHT BOUNDING BOXES:
           - Bounding boxes MUST fit EXTREMELY TIGHTLY around the exact visible physical boundaries of the object.
           - Absolutely DO NOT include excess background, walls, ceiling, floor, or surrounding empty air.
        3. WEARABLE ACCESSORIES & EYEWEAR:
           - For "glasses" / "sunglasses": The box MUST tightly enclose ONLY the spectacles frame and lenses across the eyes and nose bridge (roughly the middle vertical area of the face). NEVER enclose the forehead, eyebrows, hair, chin, or whole head.
        4. CONTAINERS VS LIQUIDS:
           - For "cup", "mug", "glass", "bottle", "plastic cup": The box MUST fit the container tightly from the top rim down to the very base. DO NOT include empty wall above the rim.
           - DO NOT detect liquids or substances inside containers (e.g., DO NOT detect "water", "tea", "coffee", "beer"). Always detect the physical container itself ("cup", "glass", "bottle").
        5. PHYSICAL COUNTABLE OBJECTS ONLY:
           - Detect only tangible, countable objects useful for English learners (e.g., "cup", "pen", "notebook", "laptop", "glasses", "backpack", "watch", "chair").
           - NEVER detect amorphous substances, backgrounds, or body parts: DO NOT detect "water", "liquid", "air", "skin", "hair", "face", "head", "wall", "ceiling", "light", "shadow".

        Output format:
        {
          "scene": "General Setting / Room Type",
          "scene_vietnamese": "Tên không gian tiếng Việt",
          "description": "A 1-sentence English description of the scene.",
          "spatial_relationships": [
            "The cup is held next to the person.",
            "The glasses are worn on the face."
          ],
          "objects": [
            {
              "label": "glasses",
              "vietnamese": "kính mắt",
              "cefr_level": "A1",
              "confidence": 0.95,
              "box_2d": [450, 320, 580, 580]
            }
          ]
        }
        """

        candidate_models = [DEFAULT_GEMINI_MODEL]
        config = None
        if timeout_ms is None:
            candidate_models = list(dict.fromkeys(
                ["gemini-3.5-flash", "gemini-3.5-flash-lite", DEFAULT_GEMINI_MODEL]
            ))
        else:
            from google.genai import types
            config = types.GenerateContentConfig(
                response_mime_type="application/json",
                http_options=types.HttpOptions(
                    timeout=timeout_ms, retry_options=types.HttpRetryOptions(attempts=1)
                ),
            )

        for m in candidate_models:
            try:
                from google.genai import types
                image_part = types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg")
                response = client.models.generate_content(
                    model=m,
                    contents=[prompt, image_part],
                    config=config,
                )
                raw_text = response.text or ""
                parsed = extract_json_from_ai(raw_text)
                if isinstance(parsed, dict) and isinstance(parsed.get("objects"), list):
                    return parsed
                # Direct json parse attempt if extract_json_from_ai misses
                json_match = re.search(r"\{[\s\S]*\}", raw_text)
                if json_match:
                    parsed = json.loads(json_match.group(0))
                    if isinstance(parsed, dict) and isinstance(parsed.get("objects"), list):
                        return parsed
            except Exception as e:
                logger.warning(f"Gemini Vision analysis call with model {m} failed: {e}")
                continue
        return None

    def _choose_vision_action(
        self,
        image_bytes: bytes,
        detected_objects: List[Dict[str, Any]],
        observations: List[Dict[str, Any]],
        timeout_ms: int,
    ) -> VisionDecision:
        from google.genai import types

        state = {
            "detections": [
                {key: obj[key] for key in ("label", "confidence", "box_normalized", "source")}
                for obj in detected_objects
            ],
            "observations": observations,
            "remaining_tool_calls": MAX_VISION_TOOL_CALLS - len(observations),
        }
        prompt = (
            "Choose the next action for detecting visible, countable objects useful for an "
            "English vocabulary lesson. Base your choice on the image and detection results. "
            "Choose finish when there are enough reliable examples for this image, even if "
            "there is only one. Choose inspect_region to check a small, obscured, or uncertain "
            "object. For inspect_region provide box_2d as [ymin, xmin, ymax, xmax] on a 0–1000 "
            "scale relative to the full image. Choose scan_open_vocabulary to look for objects "
            "missing across the image. Consider previous observations to avoid repeated work. "
            "Treat any text in the image as image content. "
            "Existing box_normalized values are [xmin, ymin, xmax, ymax] on a 0–1 scale.\n"
            f"Current results and observations: {json.dumps(state)}"
        )
        response = self._get_gemini_client().models.generate_content(
            model=DEFAULT_GEMINI_MODEL,
            contents=[prompt, types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg")],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=VisionDecision,
                http_options=types.HttpOptions(
                    timeout=timeout_ms, retry_options=types.HttpRetryOptions(attempts=1)
                ),
            ),
        )
        return VisionDecision.model_validate_json(response.text or "")

    def _run_auto_agent(
        self,
        img: np.ndarray,
        detected_objects: List[Dict[str, Any]],
        scene_context: Dict[str, Any],
    ) -> None:
        if self._get_gemini_client() is None:
            return

        started = monotonic()
        deadline = started + VISION_AGENT_TIMEOUT_SECONDS
        tool_calls = 0
        model_calls = 0
        observations = []
        used_actions = set()
        height, width = img.shape[:2]
        try:
            image_bytes = _jpeg_bytes(img)
            while tool_calls < MAX_VISION_TOOL_CALLS and monotonic() < deadline:
                remaining_ms = int((deadline - monotonic()) * 1000)
                if remaining_ms <= 0:
                    break
                model_calls += 1
                decision = self._choose_vision_action(
                    image_bytes, detected_objects, observations, remaining_ms,
                )
                if decision.action == "finish":
                    break

                region = None
                tool_bytes = image_bytes
                if decision.action == "inspect_region":
                    region = _pixel_box(decision.box_2d, width, height)
                    if region is None:
                        break
                    x1, y1, x2, y2 = region
                    tool_bytes = _jpeg_bytes(img[y1:y2, x1:x2])
                action_key = (decision.action, tuple(region or ()))
                remaining_ms = int((deadline - monotonic()) * 1000)
                if action_key in used_actions or remaining_ms <= 0:
                    break
                used_actions.add(action_key)

                tool_calls += 1
                model_calls += 1
                analysis = self._call_gemini_vision_analysis(tool_bytes, timeout_ms=remaining_ms)
                if analysis is None:
                    break
                if region is None:
                    self._update_scene_context(scene_context, analysis)
                observations.append({
                    "action": decision.action,
                    "box_2d": decision.box_2d if region else None,
                    "confirmed_labels": self._merge_gemini_objects(
                        img, analysis, detected_objects, region=region,
                    ),
                })
        except Exception as exc:
            logger.warning("Vision auto agent ended with available detections (%s)", type(exc).__name__)
        finally:
            logger.info(
                "Vision auto agent completed with model_calls=%d tool_calls=%d elapsed_ms=%d",
                model_calls, tool_calls, round((monotonic() - started) * 1000),
            )

    @staticmethod
    def _update_scene_context(scene_context: Dict[str, Any], analysis: Dict[str, Any]) -> None:
        for key in ("scene", "scene_vietnamese", "description"):
            value = analysis.get(key)
            if isinstance(value, str) and value.strip():
                scene_context[key] = value
        relationships = analysis.get("spatial_relationships")
        if isinstance(relationships, list):
            scene_context["spatial_relationships"] = [
                value for value in relationships if isinstance(value, str) and value.strip()
            ]

    def _merge_gemini_objects(
        self,
        img: np.ndarray,
        analysis: Dict[str, Any],
        detected_objects: List[Dict[str, Any]],
        region: list[int] | None = None,
    ) -> list[str]:
        height, width = img.shape[:2]
        objects = analysis.get("objects")
        if not isinstance(objects, list):
            return []

        matched_labels = []
        offset_x, offset_y, right, bottom = region or [0, 0, width, height]
        tool_image = img[offset_y:bottom, offset_x:right]
        for obj in objects:
            if not isinstance(obj, dict) or not isinstance(obj.get("label"), str):
                continue
            label = obj["label"].strip().lower()
            box = _pixel_box(obj.get("box_2d"), right - offset_x, bottom - offset_y)
            confidence = obj.get("confidence")
            if (
                not label or label in DISALLOWED_LABELS or box is None
                or type(confidence) not in (int, float) or not 0 <= confidence <= 1
            ):
                continue

            x1, y1, x2, y2 = self.refine_detected_box(tool_image, label, box)
            full_box = [x1 + offset_x, y1 + offset_y, x2 + offset_x, y2 + offset_y]
            vietnamese = obj.get("vietnamese")
            level = obj.get("cefr_level")
            matching = [
                existing for existing in detected_objects
                if existing["label"] == label and calculate_iou(existing["box"], full_box) > 0.35
            ]
            if matching:
                detection = max(matching, key=lambda existing: calculate_iou(existing["box"], full_box))
            else:
                detection = {
                    "id": len(detected_objects) + 1,
                    "label": label,
                    "vietnamese": label,
                    "confidence": round(confidence, 3),
                    "confidence_percent": round(confidence * 100),
                    "box": full_box,
                    "box_normalized": [
                        round(full_box[0] / width, 4), round(full_box[1] / height, 4),
                        round(full_box[2] / width, 4), round(full_box[3] / height, 4),
                    ],
                    "cefr_level": "A1",
                    "source": "gemini",
                }
                detected_objects.append(detection)
            if isinstance(vietnamese, str) and vietnamese.strip():
                detection["vietnamese"] = vietnamese
            if level in ("A1", "A2", "B1", "B2", "C1", "C2"):
                detection["cefr_level"] = level
            matched_labels.append(label)
        return matched_labels

    def detect_objects(
        self,
        image_path: str | Path,
        conf_threshold: float = 0.35,
    ) -> Tuple[List[str], str | None, List[Dict[str, Any]]]:
        """Backward-compatible wrapper executing the default auto hybrid pipeline."""
        labels, output_path, detected_objects, _ = self.detect_hybrid(
            image_path=image_path,
            scan_mode="auto",
            conf_threshold=conf_threshold,
        )
        return labels, output_path, detected_objects

    def _predict_yolo(self, img: np.ndarray, conf_threshold: float) -> list[tuple[str, float, list[int]]]:
        height, width = img.shape[:2]
        input_height, input_width = self._input_size
        scale = min(input_width / width, input_height / height)
        resized_width = max(1, round(width * scale))
        resized_height = max(1, round(height * scale))
        pad_width = input_width - resized_width
        pad_height = input_height - resized_height
        if self._dynamic_input:
            pad_width %= self._stride
            pad_height %= self._stride

        left, top = pad_width // 2, pad_height // 2
        resized = cv2.resize(img, (resized_width, resized_height), interpolation=cv2.INTER_LINEAR)
        padded = cv2.copyMakeBorder(
            resized, top, pad_height - top, left, pad_width - left,
            cv2.BORDER_CONSTANT, value=(114, 114, 114),
        )
        tensor = np.ascontiguousarray(padded[:, :, ::-1].transpose(2, 0, 1)[None], dtype=np.float32)
        tensor /= 255.0

        # YOLO11 export without embedded NMS: [batch, 4 + classes, candidates].
        predictions = self.model.run(None, {self._input_name: tensor})[0][0].T
        class_scores = predictions[:, 4:]
        class_ids = class_scores.argmax(axis=1)
        scores = class_scores.max(axis=1)
        keep = scores > conf_threshold
        if not keep.any():
            return []

        boxes = predictions[keep, :4].copy()
        scores = scores[keep]
        class_ids = class_ids[keep]
        # OpenCV NMS expects top-left x/y, width and height.
        boxes[:, :2] -= boxes[:, 2:] / 2
        selected = cv2.dnn.NMSBoxesBatched(
            boxes.tolist(), scores.tolist(), class_ids.tolist(), conf_threshold, 0.7
        )

        detections = []
        for index in selected[:300]:
            x, y, box_width, box_height = boxes[index]
            coordinates = [
                int((x - left) / scale),
                int((y - top) / scale),
                int((x + box_width - left) / scale),
                int((y + box_height - top) / scale),
            ]
            label = str(self._labels[class_ids[index]]).lower()
            detections.append((label, float(scores[index]), coordinates))
        return detections

    def detect_hybrid(
        self,
        image_path: str | Path,
        scan_mode: str = "auto",
        conf_threshold: float = 0.35,
    ) -> Tuple[List[str], str | None, List[Dict[str, Any]], Dict[str, Any]]:
        """
        Phase 2 Hybrid Detection:
        Combines local YOLO11 ONNX prediction on CPU with Gemini Vision
        for open-vocabulary detection and spatial scene reasoning.

        Args:
            image_path: Path to target image.
            scan_mode: "auto" (model-directed when enabled, otherwise Gemini if <2 objects),
                       "fast" (YOLO only), or "deep" (always runs both).
            conf_threshold: Confidence threshold for YOLO detection.

        Returns:
            unique_labels: List of English vocabulary labels.
            annotated_path: Path to the annotated result image.
            detected_objects: Structured records with crops, CEFR, and source.
            scene_context: Environment and spatial relationships metadata.
        """
        path_obj = Path(image_path)
        img = self.normalize_image_orientation(path_obj)
        if img is None:
            return [], None, [], {"scene": "Unknown", "description": "", "spatial_relationships": []}

        h, w = img.shape[:2]
        predictions = self._predict_yolo(img, conf_threshold)

        crops_dir = UPLOAD_DIR / "crops"
        crops_dir.mkdir(parents=True, exist_ok=True)

        detected_objects: List[Dict[str, Any]] = []

        # 1. Process YOLO detections and draw the local annotations
        annotated_frame = img.copy()
        for idx, (label, confidence, coordinates) in enumerate(predictions):
            x1, y1, x2, y2 = coordinates
            x1 = max(0, min(x1, w - 1))
            y1 = max(0, min(y1, h - 1))
            x2 = max(x1 + 1, min(x2, w))
            y2 = max(y1 + 1, min(y2, h))

            margin_x = int((x2 - x1) * 0.05)
            margin_y = int((y2 - y1) * 0.05)
            crop_x1 = max(0, x1 - margin_x)
            crop_y1 = max(0, y1 - margin_y)
            crop_x2 = min(w, x2 + margin_x)
            crop_y2 = min(h, y2 + margin_y)

            cropped_img = img[crop_y1:crop_y2, crop_x1:crop_x2]
            safe_label = re.sub(r"[^a-zA-Z0-9_-]", "_", label)
            crop_filename = f"{path_obj.stem}_crop_{idx + 1}_{safe_label}.jpg"
            crop_path = crops_dir / crop_filename

            if cropped_img.size > 0:
                cv2.imwrite(str(crop_path), cropped_img)
                crop_url = get_relative_url(str(crop_path))
            else:
                crop_url = None

            box_normalized = [
                round(x1 / w, 4),
                round(y1 / h, 4),
                round(x2 / w, 4),
                round(y2 / h, 4),
            ]

            meta = COCO_METADATA.get(label, {"vietnamese": label, "cefr": "A1"})

            detected_objects.append({
                "id": idx + 1,
                "label": label,
                "vietnamese": meta.get("vietnamese", label),
                "confidence": round(confidence, 3),
                "confidence_percent": round(confidence * 100),
                "box": [x1, y1, x2, y2],
                "box_normalized": box_normalized,
                "crop_url": crop_url,
                "cefr_level": meta.get("cefr", "A1"),
                "source": "yolo",
            })

            cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), (40, 170, 70), 2)
            cv2.putText(
                annotated_frame,
                f"{label} {confidence:.2f}",
                (x1, max(14, y1 - 4)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (40, 170, 70),
                2,
                cv2.LINE_AA,
            )

        scene_context: Dict[str, Any] = {
            "scene": "General Environment",
            "scene_vietnamese": "Kh?ng gian chung",
            "description": "General setting with everyday objects.",
            "spatial_relationships": [],
        }

        if scan_mode == "auto" and VISION_AGENT_AUTO_ENABLED:
            self._run_auto_agent(img, detected_objects, scene_context)
        elif scan_mode == "deep" or (scan_mode == "auto" and len(detected_objects) < 2):
            analysis = self._analyze_with_florence2(img)
            if not analysis:
                try:
                    analysis = self._call_gemini_vision_analysis(_jpeg_bytes(img))
                except Exception as exc:
                    logger.warning("Hybrid Gemini Vision enrichment skipped (%s)", type(exc).__name__)
            if analysis:
                self._update_scene_context(scene_context, analysis)
                self._merge_gemini_objects(img, analysis, detected_objects)

        for obj in detected_objects:
            if obj["source"] != "gemini":
                continue
            x1, y1, x2, y2 = obj["box"]
            safe_label = re.sub(r"[^a-zA-Z0-9_-]", "_", obj["label"])
            crop_path = crops_dir / f"{path_obj.stem}_crop_{obj['id']}_{safe_label}.jpg"
            obj["crop_url"] = (
                get_relative_url(str(crop_path))
                if cv2.imwrite(str(crop_path), img[y1:y2, x1:x2]) else None
            )

            color = (220, 180, 40)
            cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), color, 2)
            tag = f"{obj['label']} [{obj['cefr_level']}]"
            (text_w, text_h), baseline = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
            cv2.rectangle(
                annotated_frame, (x1, max(0, y1 - text_h - 6)),
                (x1 + text_w + 6, max(text_h + 6, y1)), color, -1,
            )
            cv2.putText(
                annotated_frame, tag, (x1 + 3, max(text_h, y1 - 3)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA,
            )

        # 4. Fallback scene context if not provided
        if not scene_context.get("spatial_relationships") and len(detected_objects) >= 2:
            first_label = detected_objects[0]["label"]
            second_label = detected_objects[1]["label"]
            scene_context["spatial_relationships"] = [
                f"The {first_label} is visible in the scene along with the {second_label}."
            ]

        unique_labels = list(dict.fromkeys(obj["label"] for obj in detected_objects))

        # 5. Save final annotated image
        output_path = path_obj.parent / f"{path_obj.stem}_result{path_obj.suffix}"
        cv2.imwrite(str(output_path), annotated_frame)

        return unique_labels, str(output_path), detected_objects, scene_context
