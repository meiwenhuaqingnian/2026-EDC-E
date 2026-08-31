"""实时摄像头应用与交互按键。"""

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np

from .config import (
    A4_HEIGHT_MM,
    A4_WIDTH_MM,
    AUTO_RECTIFY_A4,
    CAMERA_INDEX,
    DIVIDER_CLEARANCE,
    DIVIDER_RATIO,
    LIVE_MASK_UPDATE_INTERVAL,
    LIVE_MASK_WIDTH,
)
from .engine import (
    clear_runtime_a4_fixed_quad,
    detect_a4_quad,
    draw_camera_preview,
    fit_for_display,
    open_configured_camera,
    order_quad,
    process_camera_frame,
    set_runtime_a4_fixed_quad,
)
from .piece_detection import detect_piece_candidates


MASK_WINDOW_NAME = "Piece Mask"
# 模式三单独保存，避免重新标定扑克牌模式时改动第一、二问的四角。
CALIBRATION_FILE = (
    Path(__file__).resolve().parents[1] / "poker_a4_corners.json"
)


@dataclass
class AutoRunController:
    """控制首次延时、失败重试以及成功后停止自动识别。"""

    started_at: float
    initial_delay_seconds: float = 5.0
    retry_interval_seconds: float = 1.0
    completed: bool = False

    def __post_init__(self) -> None:
        self.next_attempt_at = (
            self.started_at + self.initial_delay_seconds
        )

    def is_due(self, now: float) -> bool:
        return not self.completed and now >= self.next_attempt_at

    def record_attempt(self, *, now: float, succeeded: bool) -> None:
        self.completed = succeeded
        if not succeeded:
            self.next_attempt_at = now + self.retry_interval_seconds


def create_live_mask_view(
    frame: np.ndarray,
    a4_quad: np.ndarray,
) -> np.ndarray:
    """复用已有 A4 四角，生成低开销的实时 A4 二值掩码。"""
    output_width = LIVE_MASK_WIDTH
    output_height = int(
        round(output_width * A4_HEIGHT_MM / A4_WIDTH_MM)
    )
    target = np.array(
        [
            [0, 0],
            [output_width - 1, 0],
            [output_width - 1, output_height - 1],
            [0, output_height - 1],
        ],
        dtype=np.float32,
    )
    matrix = cv2.getPerspectiveTransform(
        a4_quad.astype(np.float32),
        target,
    )
    rectified = cv2.warpPerspective(
        frame,
        matrix,
        (output_width, output_height),
        flags=cv2.INTER_LINEAR,
    )
    upper_end = max(
        1,
        int(
            round(
                output_height
                * (DIVIDER_RATIO - DIVIDER_CLEARANCE)
            )
        ),
    )
    full_mask = np.zeros(
        (output_height, output_width),
        dtype=np.uint8,
    )
    _, geometry_mask = detect_piece_candidates(
        rectified[:upper_end],
    )
    full_mask[:upper_end] = geometry_mask
    return full_mask


def empty_live_mask_view(message: str) -> np.ndarray:
    """A4 尚未识别时显示黑色掩码窗口及状态文字。"""
    output_height = int(
        round(LIVE_MASK_WIDTH * A4_HEIGHT_MM / A4_WIDTH_MM)
    )
    image = np.zeros(
        (output_height, LIVE_MASK_WIDTH, 3),
        dtype=np.uint8,
    )
    cv2.putText(
        image,
        message,
        (18, 42),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.72,
        (0, 0, 255),
        2,
        cv2.LINE_AA,
    )
    return image


def save_calibration(path: Path, corners: np.ndarray) -> None:
    """把有序四角保存到模式三共用的标定配置文件。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = order_quad(np.asarray(corners, dtype=np.float32))
    temporary_path = path.with_name(f".{path.name}.tmp")
    temporary_path.write_text(
        json.dumps({"corners": ordered.tolist()}, indent=2),
        encoding="utf-8",
    )
    temporary_path.replace(path)


def load_calibration(path: Path) -> Optional[np.ndarray]:
    """读取已保存四角；文件缺失或内容无效时返回 None。"""
    path = Path(path)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        corners = np.asarray(data["corners"], dtype=np.float32)
        if corners.shape != (4, 2) or not np.all(np.isfinite(corners)):
            return None
        return order_quad(corners)
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return None


def select_calibration_corners(
    frame: np.ndarray,
    window_name: str = "Live Camera",
) -> Optional[np.ndarray]:
    """在实时窗口冻结原始帧，点击四个 A4 角点。"""
    display_base = fit_for_display(frame)
    display_height, display_width = display_base.shape[:2]
    frame_height, frame_width = frame.shape[:2]
    selected: list[tuple[float, float]] = []

    def mouse_callback(event, x, y, _flags, _parameter) -> None:
        if event == cv2.EVENT_LBUTTONDOWN and len(selected) < 4:
            selected.append(
                (
                    float(x) * frame_width / max(display_width, 1),
                    float(y) * frame_height / max(display_height, 1),
                )
            )
        elif event == cv2.EVENT_RBUTTONDOWN and selected:
            selected.pop()

    cv2.resizeWindow(window_name, display_width, display_height)
    cv2.setMouseCallback(window_name, mouse_callback)
    try:
        while True:
            display = display_base.copy()
            display_points = []
            for index, point in enumerate(selected):
                display_point = (
                    int(round(point[0] * display_width / frame_width)),
                    int(round(point[1] * display_height / frame_height)),
                )
                display_points.append(display_point)
                cv2.circle(
                    display,
                    display_point,
                    8,
                    (0, 0, 255),
                    -1,
                    cv2.LINE_AA,
                )
                cv2.putText(
                    display,
                    str(index + 1),
                    (display_point[0] + 10, display_point[1] - 10),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.75,
                    (0, 255, 255),
                    2,
                    cv2.LINE_AA,
                )

            if len(display_points) == 4:
                ordered_preview = order_quad(
                    np.asarray(display_points, dtype=np.float32)
                )
                cv2.polylines(
                    display,
                    [np.round(ordered_preview).astype(np.int32)],
                    True,
                    (0, 255, 255),
                    3,
                    cv2.LINE_AA,
                )

            instructions = (
                "LEFT CLICK: 4 A4 CORNERS   RIGHT CLICK: UNDO",
                (
                    "ENTER/S: SAVE   R: REDO   ESC/Q: CANCEL"
                    if len(selected) == 4
                    else f"SELECTED {len(selected)}/4"
                ),
            )
            for index, text in enumerate(instructions):
                position = (18, 36 + index * 36)
                cv2.putText(
                    display,
                    text,
                    position,
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.68,
                    (0, 0, 0),
                    4,
                    cv2.LINE_AA,
                )
                cv2.putText(
                    display,
                    text,
                    position,
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.68,
                    (0, 255, 255),
                    2,
                    cv2.LINE_AA,
                )

            cv2.imshow(window_name, display)
            key = cv2.waitKey(20) & 0xFF
            if key in (27, ord("q"), ord("Q")):
                return None
            if key in (ord("r"), ord("R")):
                selected.clear()
                continue
            if key in (10, 13, ord("s"), ord("S")) and len(selected) == 4:
                corners = order_quad(
                    np.asarray(selected, dtype=np.float32)
                )
                if abs(float(cv2.contourArea(corners))) < (
                    frame_height * frame_width * 0.01
                ):
                    print("手动标定无效：四点范围过小或接近共线，请重选")
                    selected.clear()
                    continue
                return corners
    finally:
        cv2.setMouseCallback(
            window_name,
            lambda *_arguments: None,
        )


def run_live_camera(
    *,
    camera_index: int = CAMERA_INDEX,
    solution_callback: Optional[Callable[[dict], bool | None]] = None,
    calibration_path: Path = CALIBRATION_FILE,
    auto_solve_delay_seconds: float | None = None,
    auto_solve_retry_seconds: float = 1.0,
    monotonic_fn: Callable[[], float] = time.monotonic,
) -> int:
    """打开摄像头并持续显示；C 手动标定，空格/R 拼接。"""
    capture = open_configured_camera(camera_index)
    print(f"已打开摄像头 {camera_index}")
    print(
        "C：手动标定 A4；空格/R：识别并拼接；"
        "L：返回实时画面；Q/Esc：退出"
    )
    cv2.namedWindow("Live Camera", cv2.WINDOW_NORMAL)

    clear_runtime_a4_fixed_quad()
    last_quad = load_calibration(calibration_path)
    if last_quad is not None:
        last_quad = set_runtime_a4_fixed_quad(last_quad)
        print(
            f"已加载 A4 标定：{calibration_path} -> "
            f"{np.round(last_quad).astype(int).tolist()}"
        )
    message = "READY - C: CALIBRATE   SPACE/R: ASSEMBLE"
    frame_number = 0
    last_camera_overlay: Optional[np.ndarray] = None
    live_mask_view = empty_live_mask_view("A4 NOT DETECTED")
    auto_run = (
        AutoRunController(
            started_at=monotonic_fn(),
            initial_delay_seconds=auto_solve_delay_seconds,
            retry_interval_seconds=auto_solve_retry_seconds,
        )
        if auto_solve_delay_seconds is not None
        else None
    )
    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                message = "CAMERA READ FAILED"
                if cv2.waitKey(1) & 0xFF in (
                    27,
                    ord("q"),
                    ord("Q"),
                ):
                    break
                continue

            frame_number += 1
            if AUTO_RECTIFY_A4 and frame_number % 3 == 1:
                try:
                    last_quad = detect_a4_quad(frame)
                except RuntimeError:
                    last_quad = None
            elif not AUTO_RECTIFY_A4:
                last_quad = np.array(
                    [
                        [0, 0],
                        [frame.shape[1] - 1, 0],
                        [frame.shape[1] - 1, frame.shape[0] - 1],
                        [0, frame.shape[0] - 1],
                    ],
                    dtype=np.float32,
                )

            if (
                frame_number % max(1, LIVE_MASK_UPDATE_INTERVAL) == 1
                or LIVE_MASK_UPDATE_INTERVAL == 1
            ):
                if last_quad is None:
                    live_mask_view = empty_live_mask_view(
                        "A4 NOT DETECTED"
                    )
                else:
                    try:
                        live_mask_view = create_live_mask_view(
                            frame,
                            last_quad,
                        )
                    except (cv2.error, ValueError):
                        live_mask_view = empty_live_mask_view(
                            "MASK FAILED"
                        )
            display_frame = (
                last_camera_overlay
                if last_camera_overlay is not None
                else frame
            )
            preview = draw_camera_preview(
                display_frame,
                last_quad,
                message,
            )
            cv2.imshow("Live Camera", fit_for_display(preview))
            key = cv2.waitKey(1) & 0xFF
            now = monotonic_fn()
            auto_triggered = (
                auto_run is not None and auto_run.is_due(now)
            )
            if key in (27, ord("q"), ord("Q")):
                break
            if key in (ord("c"), ord("C")):
                manual_quad = select_calibration_corners(frame.copy())
                if manual_quad is None:
                    message = "CALIBRATION CANCELLED"
                    continue
                try:
                    save_calibration(calibration_path, manual_quad)
                    last_quad = set_runtime_a4_fixed_quad(manual_quad)
                    last_camera_overlay = None
                    message = "A4 CALIBRATION SAVED"
                    print(
                        f"A4 手动标定已保存：{calibration_path} -> "
                        f"{np.round(last_quad).astype(int).tolist()}"
                    )
                except (OSError, TypeError, ValueError) as error:
                    message = "CALIBRATION SAVE FAILED"
                    print(f"A4 手动标定保存失败：{error}")
                continue
            if key in (ord("l"), ord("L")):
                last_camera_overlay = None
                message = "LIVE - SPACE/R TO ASSEMBLE"
                continue
            if not auto_triggered and key not in (
                32,
                ord("r"),
                ord("R"),
            ):
                continue

            if auto_triggered:
                print("自动触发模式三识别。")
            message = "PROCESSING..."
            cv2.imshow(
                "Live Camera",
                fit_for_display(
                    draw_camera_preview(frame, last_quad, message)
                ),
            )
            cv2.waitKey(1)
            try:
                comparison, camera_overlay, plan = process_camera_frame(
                    frame.copy()
                )
                delivery_succeeded = True
                if solution_callback is not None:
                    delivery_succeeded = (
                        solution_callback(plan) is not False
                    )
                if auto_run is not None:
                    auto_run.record_attempt(
                        now=now,
                        succeeded=delivery_succeeded,
                    )
                    if delivery_succeeded:
                        print("识别和交付成功，自动重试已停止。")
                    else:
                        print("交付未成功，稍后自动重试。")
                last_camera_overlay = camera_overlay
                cv2.namedWindow("Puzzle Result", cv2.WINDOW_NORMAL)
                cv2.imshow(
                    "Puzzle Result",
                    fit_for_display(comparison),
                )
                message = "DONE - L: LIVE   SPACE/R: RUN AGAIN"
                cv2.imshow(
                    "Live Camera",
                    fit_for_display(
                        draw_camera_preview(
                            last_camera_overlay,
                            last_quad,
                            message,
                        )
                    ),
                )
                cv2.waitKey(1)
            except Exception as error:
                if auto_run is not None:
                    auto_run.record_attempt(
                        now=now,
                        succeeded=False,
                    )
                if last_camera_overlay is None:
                    message = "NO CANDIDATE - SEE TERMINAL"
                else:
                    message = "FAILED - SHOWING LAST RESULT"
                print(f"处理失败：{error}")
    finally:
        clear_runtime_a4_fixed_quad()
        capture.release()
        cv2.destroyAllWindows()
    return 0


def main(
    *,
    camera_index: int = CAMERA_INDEX,
    solution_callback: Optional[Callable[[dict], bool | None]] = None,
    calibration_path: Path = CALIBRATION_FILE,
    auto_solve_delay_seconds: float | None = None,
    auto_solve_retry_seconds: float = 1.0,
    monotonic_fn: Callable[[], float] = time.monotonic,
) -> int:
    return run_live_camera(
        camera_index=camera_index,
        solution_callback=solution_callback,
        calibration_path=calibration_path,
        auto_solve_delay_seconds=auto_solve_delay_seconds,
        auto_solve_retry_seconds=auto_solve_retry_seconds,
        monotonic_fn=monotonic_fn,
    )
