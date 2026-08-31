"""
texture.py — 程序合成扑克牌图案 (无需真实扑克牌, 无版权问题)

设计目标
--------
为仿真生成"白底扑克牌牌面"风格的纹理图像，模拟题目第 2-b 项
"白底扑克牌牌面" 碎片。后续会被切割成多边形碎片。

牌面元素 (类似真实扑克牌)
--------------------------
- 纯白背景 (题目要求: 碎片上的纸片为白底)
- 左上/右下角: 数字/字母 + 花色 (索引角标)
- 中央: 大花色块或人脸风格图案
- 四周留白边框

参数化
-------
seed   : 随机种子 (可复现)
rank   : 'A','2'..'10','J','Q','K'
suit   : 'spade','heart','diamond','club' (黑红方梅)
"""
from __future__ import annotations

import math
from typing import Literal

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import constants as C

Suit = Literal['spade', 'heart', 'diamond', 'club']
Rank = Literal['A', '2', '3', '4', '5', '6', '7', '8', '9', '10', 'J', 'Q', 'K']

# 黑/红 配色 (RGB)
SUIT_COLOR = {
    'spade':   (15, 15, 15),
    'heart':   (190, 25, 35),
    'diamond': (190, 25, 35),
    'club':    (15, 15, 15),
}


# ---------------------------------------------------------------------------
# 花色图形 (在 PIL ImageDraw 上绘制, 中心 (cx,cy), 大小 size_px)
# ---------------------------------------------------------------------------
def _draw_spade(draw: ImageDraw.ImageDraw, cx: float, cy: float, s: float,
                color: tuple[int, int, int]) -> None:
    """黑桃: 倒心 + 茎。"""
    # 倒置心形 (用两个圆 + 三角形近似)
    r = s * 0.32
    draw.ellipse([cx - r, cy - r * 1.2, cx + r, cy + r * 0.2], fill=color)        # 左下圆
    draw.ellipse([cx - r * 0.05, cy - r * 1.2, cx + r * 1.95, cy + r * 0.2], fill=color)  # 右下圆
    # 上方三角 (尖端朝上)
    draw.polygon([(cx - r * 1.4, cy + r * 0.1),
                  (cx + r * 2.4, cy + r * 0.1),
                  (cx + r * 0.5, cy - r * 2.2)], fill=color)
    # 茎
    draw.polygon([(cx + r * 0.5 - s * 0.06, cy + r * 0.1),
                  (cx + r * 0.5 + s * 0.06, cy + r * 0.1),
                  (cx + r * 0.5 + s * 0.18, cy + r * 1.0),
                  (cx + r * 0.5 - s * 0.18, cy + r * 1.0)], fill=color)


def _draw_heart(draw: ImageDraw.ImageDraw, cx: float, cy: float, s: float,
                color: tuple[int, int, int]) -> None:
    """红心。"""
    r = s * 0.32
    draw.ellipse([cx - r * 1.8, cy - r * 1.2, cx, cy + r * 0.4], fill=color)        # 左圆
    draw.ellipse([cx, cy - r * 1.2, cx + r * 1.8, cy + r * 0.4], fill=color)        # 右圆
    draw.polygon([(cx - r * 1.6, cy - r * 0.1),
                  (cx + r * 1.6, cy - r * 0.1),
                  (cx, cy + r * 2.0)], fill=color)


def _draw_diamond(draw: ImageDraw.ImageDraw, cx: float, cy: float, s: float,
                  color: tuple[int, int, int]) -> None:
    """方块: 菱形。"""
    h = s * 0.6
    draw.polygon([(cx, cy - h), (cx + h * 0.7, cy),
                  (cx, cy + h), (cx - h * 0.7, cy)], fill=color)


def _draw_club(draw: ImageDraw.ImageDraw, cx: float, cy: float, s: float,
               color: tuple[int, int, int]) -> None:
    """梅花: 三圆 + 茎。"""
    r = s * 0.28
    draw.ellipse([cx - r, cy - r * 1.6, cx + r, cy - r * 0.2], fill=color)            # 上圆
    draw.ellipse([cx - r * 1.8, cy - r * 0.4, cx - r * 0.2, cy + r * 1.0], fill=color)  # 左圆
    draw.ellipse([cx + r * 0.2, cy - r * 0.4, cx + r * 1.8, cy + r * 1.0], fill=color)  # 右圆
    draw.polygon([(cx - s * 0.08, cy + r * 0.6),
                  (cx + s * 0.08, cy + r * 0.6),
                  (cx + s * 0.20, cy + r * 1.6),
                  (cx - s * 0.20, cy + r * 1.6)], fill=color)


_SUIT_DRAWERS = {
    'spade': _draw_spade, 'heart': _draw_heart,
    'diamond': _draw_diamond, 'club': _draw_club,
}


def draw_suit(draw: ImageDraw.ImageDraw, cx: float, cy: float, size_px: float,
              suit: Suit, color: tuple[int, int, int] | None = None) -> None:
    """统一入口: 在 draw 上绘制一个花色。"""
    col = color if color is not None else SUIT_COLOR[suit]
    _SUIT_DRAWERS[suit](draw, cx, cy, size_px, col)


# ---------------------------------------------------------------------------
# 字体加载 (尽量找系统字体, 失败则用默认)
# ---------------------------------------------------------------------------
def _load_font(size_px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "arialbd.ttf", "arial.ttf",                    # Windows
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",  # Linux (MaixCam)
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for fp in candidates:
        try:
            return ImageFont.truetype(fp, size_px)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


# ---------------------------------------------------------------------------
# 主入口: 合成一张扑克牌牌面
# ---------------------------------------------------------------------------
def make_card_face(width_cm: float, height_cm: float,
                   rank: Rank = 'A', suit: Suit = 'spade',
                   dpi: int = C.PX_PER_CM,
                   border_cm: float = 0.3) -> Image.Image:
    """
    生成一张扑克牌牌面 PIL 图像。

    Parameters
    ----------
    width_cm, height_cm : 牌面物理尺寸 (cm)
    rank, suit          : 牌面点数与花色
    dpi                 : 像素/厘米
    border_cm           : 牌面留白边框宽度

    Returns
    -------
    PIL.Image  (RGB), 尺寸 = (width_cm*dpi, height_cm*dpi)
    """
    W = int(round(width_cm * dpi))
    H = int(round(height_cm * dpi))
    img = Image.new('RGB', (W, H), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)

    bx = border_cm * dpi
    color = SUIT_COLOR[suit]

    # 外框 (细黑线, 模拟牌边)
    draw.rectangle([bx * 0.5, bx * 0.5, W - bx * 0.5, H - bx * 0.5],
                   outline=(30, 30, 30), width=max(1, int(dpi * 0.05)))

    # ---- 角标 (左上 + 右下旋转 180°) ----
    rank_font = _load_font(int(dpi * 0.9))
    suit_small = dpi * 0.7
    # 左上
    draw.text((bx, bx * 0.4), rank, font=rank_font, fill=color)
    draw_suit(draw, bx + dpi * 0.35, bx + dpi * 1.4, suit_small, suit)
    # 右下 (旋转 180°: 把内容画在临时图层再贴回去)
    corner = Image.new('RGBA', (int(dpi * 1.2), int(dpi * 1.8)), (0, 0, 0, 0))
    cdraw = ImageDraw.Draw(corner)
    cdraw.text((0, 0), rank, font=rank_font, fill=color + (255,))
    draw_suit(cdraw, dpi * 0.35, dpi * 1.0, suit_small, suit)
    corner = corner.rotate(180, expand=True)
    img.paste(corner, (int(W - bx - corner.width),
                       int(H - bx - corner.height)), corner)

    # ---- 中央大花色 / 人脸风格 ----
    cx, cy = W / 2, H / 2
    if rank in ('J', 'Q', 'K'):
        # 人头牌: 中央画一个"皇冠/装饰"代替真实人脸 (避免版权)
        _draw_court(draw, cx, cy, dpi * 3.5, suit, rank, color)
    elif rank == 'A':
        # A: 单个大花色居中
        draw_suit(draw, cx, cy, dpi * 3.2, suit)
    else:
        # 数字牌: 按 rank 数量摆放花色
        _draw_pips(draw, cx, cy, W, H, bx, int(rank) if rank != '10' else 10,
                   dpi, suit)

    return img


# ---------------------------------------------------------------------------
# 数字牌花色排布 (经典扑克牌布局)
# ---------------------------------------------------------------------------
def _draw_pips(draw, cx, cy, W, H, bx, n: int, dpi, suit) -> None:
    """
    根据 n 在牌面上按经典扑克位置摆放 n 个花色。
    """
    pip_size = dpi * 1.0
    # 列 (横向) 中心 x, 上下两个区域
    col_x = [cx]
    if n in (2, 3):
        ys = [H * 0.30, H * 0.70] if n == 2 else [H * 0.30, H * 0.50, H * 0.70]
        for y in ys:
            draw_suit(draw, cx, y, pip_size, suit)
        return
    if n == 4:
        for x in (W * 0.32, W * 0.68):
            for y in (H * 0.30, H * 0.70):
                draw_suit(draw, x, y, pip_size, suit)
        return
    if n == 5:
        for x in (W * 0.32, W * 0.68):
            for y in (H * 0.30, H * 0.70):
                draw_suit(draw, x, y, pip_size, suit)
        draw_suit(draw, cx, cy, pip_size, suit)
        return
    # 6/7/8/9/10: 两列 + 中线
    if n >= 6:
        for x in (W * 0.32, W * 0.68):
            for y in (H * 0.25, H * 0.50, H * 0.75):
                draw_suit(draw, x, y, pip_size, suit)
        if n >= 7:
            draw_suit(draw, cx, H * 0.30, pip_size, suit)   # 不严谨, 仅作图案示意
        if n >= 8:
            draw_suit(draw, cx, H * 0.70, pip_size, suit)
        if n >= 9:
            draw_suit(draw, cx, H * 0.50, pip_size, suit)
        if n == 10:
            draw_suit(draw, cx, H * 0.40, pip_size, suit)


def _draw_court(draw, cx, cy, s, suit, rank, color) -> None:
    """人头牌 (J/Q/K) 的简化装饰图案。"""
    # 装饰边框
    draw.rectangle([cx - s * 0.5, cy - s * 0.7, cx + s * 0.5, cy + s * 0.7],
                   outline=color, width=max(2, int(s * 0.04)))
    # 中央花色 (大)
    draw_suit(draw, cx, cy, s * 0.9, suit)
    # 字母
    f = _load_font(int(s * 0.5))
    draw.text((cx - s * 0.45, cy - s * 0.65), rank, font=f, fill=color)
