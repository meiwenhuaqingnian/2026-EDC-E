"""现场运行和算法参数的单一配置入口。"""

from pathlib import Path
from typing import Optional


EPS = 1e-9
A4_WIDTH_MM = 210.0
A4_HEIGHT_MM = 297.0

# 摄像头
CAMERA_INDEX = 2
CAMERA_WIDTH = 1920
CAMERA_HEIGHT = 1080
CAMERA_FPS = 30

CAMERA_BACKEND = "v4l2"
CAMERA_USE_MJPG = True
AUTO_RECTIFY_A4 = True
ALLOW_UNVALIDATED_CAMERA_RESULT = True
MASK_OVERLAY_COLOR_BGR = (255, 255, 0)
MASK_OVERLAY_ALPHA = 0.38
LIVE_MASK_WIDTH = 525
LIVE_MASK_UPDATE_INTERVAL = 2

# 图片识别入口
IMAGE_INPUT_PATH = Path("34.jpg")
IMAGE_AUTO_RECTIFY_A4 = True
SHOW_IMAGE_RESULT = True
# 图片调试时允许显示未通过质量门槛的候选拼接。
# 该选项不会影响摄像头入口；未通过的坐标不能用于机械执行。
ALLOW_UNVALIDATED_IMAGE_RESULT = True
IMAGE_OUTPUT_PATH = Path("output/image_result.png")
IMAGE_COMPARISON_OUTPUT_PATH = Path(
    "output/image_result_comparison.png"
)

IMAGE_PIECE_MASK_PATH = Path("output/image_piece_mask.png")
IMAGE_RECTIFIED_PATH = Path("output/image_a4_rectified.png")

# A4 检测
A4_CANNY_LOW = 25
A4_CANNY_HIGH = 110
A4_MIN_AREA_RATIO = 0.035
A4_MAX_AREA_RATIO = 0.96
A4_RATIO_MIN = 0.28
A4_RATIO_MAX = 1.35
A4_APPROX_EPSILONS = (0.015, 0.025, 0.035, 0.05)
A4_CLOSE_KERNEL = 9
A4_CLOSE_ITERATIONS = 2

# 输出
OUTPUT_PATH = Path("output/camera_result.png")
COMPARISON_OUTPUT_PATH = Path("output/camera_result_comparison.png")
RAW_CAPTURE_PATH = Path("output/camera_raw.png")
RECTIFIED_CAPTURE_PATH = Path("output/camera_a4_rectified.png")
CAMERA_OVERLAY_PATH = Path("output/camera_result_overlay.png")
PIECE_MASK_PATH = Path("output/camera_piece_mask.png")
DEBUG_DIRECTORY: Optional[Path] = None

# 碎片分割
DIVIDER_RATIO = 0.5
DIVIDER_CLEARANCE = 0.015
LOWER_MARGIN_MM = 8.0
SEGMENT_THRESHOLD = 15.0
MIN_AREA = 1500.0
MIN_PIECE_EDGE_MM = 20.0
MIN_EDGE_DETECTION_FACTOR = 1.00
MIN_EDGE_FALLBACK_FACTOR = 0.65

# 碎片识别（背景 Lab 色差、凸包直边拟合）
SELF_PIECE_MIN_AREA_CM2 = 4.8
SELF_PIECE_MAX_AREA_CM2 = 24.0
MIN_AREA_TOLERANCE_FACTOR = 0.75
MAX_AREA_TOLERANCE_FACTOR = 1.30
MIN_PIECE_SIDES = 3
MAX_PIECE_SIDES = 5
POLYGON_EPSILON_RATIO = 0.015
# 阴影或圆角附近的轻微轮廓抖动可能把一条真实直边拆成两段。只合并
# 接近 180° 的伪顶点；扑克牌正常圆角形成的短倒角会继续保留。
POLYGON_COLLINEAR_ANGLE_MIN_DEG = 168.0
# 原识别程序在 840 px 宽标定图上的短边过滤值。
MIN_PIECE_SHORT_SIDE_AT_840_PX = 24.0

# 带印刷图案的碎片不能只按亮度提取，否则红黑花色会把白色轮廓
# 切断。形状掩膜使用像素与A4边缘背景的 Lab 色差自适应分割。
SHAPE_BACKGROUND_BORDER_RATIO = 0.02
SHAPE_LAB_DISTANCE_MIN = 12.0
SHAPE_LAB_OTSU_SCALE = 0.85
SHAPE_OPEN_KERNEL = 3
SHAPE_CLOSE_KERNEL = 7
SHAPE_CLOSE_ITERATIONS = 2

# 每片内部相对纸张白色的 Lab 色差，用于独立提取红黑花色、字符和
# 牌面边框。该掩膜只参与纹理排序，不参与几何轮廓拟合。
INK_LAB_DISTANCE_MIN = 22.0
INK_MIN_COMPONENT_AREA = 5

# 拼接搜索
LENGTH_TOLERANCE = 0.15
MAX_PAIR_OVERLAP = 0.04
BEAM_WIDTH = 30
# 快速搜索未通过时扩大候选；多区间匹配和矩形早期约束已经能保留
# 大多数正确拓扑。若矩形质量或扑克牌对角角标检查失败，再扩大搜索；
# 角标方向已经参与中间状态剪枝，因此 150 可保留现场正确拼法。
FALLBACK_BEAM_WIDTH = 150

# 完整几何候选的花色连续性重排序。先按几何分数筛选少量候选，再
# 检查所有真实接缝两侧的红黑像素和内部图像边缘是否连续。
TEXTURE_RERANK_CANDIDATES = 30
TEXTURE_GEOMETRY_SCORE_MARGIN = 25.0
TEXTURE_CONTACT_BAND_PX = 7
# 接缝两侧各取一条纹理带。连续花色最内侧的两个像素之间可能相隔
# 约两倍带宽，因此匹配距离必须覆盖双侧，而不是只覆盖单侧 7 px。
TEXTURE_MATCH_DISTANCE_PX = 14.0
# 没有花色/线条证据的接缝是“未知”，不能获得比明确单侧花色更低的
# 代价。排序时用该保守代价和证据置信度融合；它不会改变纯白碎片之间
# 的几何相对次序。
TEXTURE_NO_EVIDENCE_SCORE = 100.0
TEXTURE_SCORE_WEIGHT = 0.35

# 扑克牌对称角标约束。数字/字母与其下方的小花色构成一个角标簇，
# 成品中两份相同角标必须位于矩形对角。完整花色掩膜中的相邻小组件
# 用于提取角标簇，无需 OCR，也不会把牌面中央的大花色当作数字。
CARD_INDEX_COMPONENT_MIN_MM = 2.0
CARD_INDEX_COMPONENT_MAX_MM = 13.0
CARD_INDEX_COMPONENT_MIN_AREA_MM2 = 2.0
CARD_INDEX_COMPONENT_MAX_AREA_MM2 = 45.0
CARD_INDEX_CLUSTER_MAX_MM = 18.0
# 实拍会把数字、字母和小花色拆成多个组件。枚举局部子簇可以避免
# 距离链把相邻的中央大花色错误并入角标。
CARD_INDEX_CLUSTER_MAX_COMPONENTS = 5
CARD_INDEX_SHAPE_MATCH_MAX = 0.55
CARD_INDEX_AREA_LOG_ERROR_MAX = 0.65
# 角标必须属于一个近似直角的牌角。扑克牌圆角经多边形拟合后可能
# 变成一条短倒角，因此同时允许“直角顶点”和“短倒角两侧长边”。
CARD_INDEX_CORNER_ANGLE_MIN_DEG = 65.0
CARD_INDEX_CORNER_ANGLE_MAX_DEG = 125.0
CARD_INDEX_CORNER_MAX_DISTANCE_MM = 28.0
CARD_INDEX_CORNER_BEVEL_MAX_MM = 8.0
CARD_INDEX_CORNER_BEVEL_MAX_RATIO = 0.35
CARD_INDEX_CORNER_ANGLE_DISTANCE_MM_PER_DEG = 0.35
# 两端角标候选都应靠近近似 90° 的真实牌角；抑制中央花色偶然形成
# 相似组件簇后被关联到 120° 切口顶点。
CARD_INDEX_CORNER_ANGLE_MATCH_WEIGHT = 0.01
CARD_INDEX_SCORE_WEIGHT = 1.2
CARD_INDEX_ORIENTATION_SEARCH_WEIGHT = 80.0
MAX_CARD_INDEX_SCORE = 25.0

# 输出质量门槛
MAX_RESULT_XOR_RATIO = 0.12
MAX_RESULT_AREA_ERROR_RATIO = 0.16
MAX_RESULT_DIMENSION_ERROR_MM = 4.0

# 在结果图中显示真实牌面，便于直接检查花色、字符是否跨接缝连续。
DRAW_ASSEMBLY_TEXTURES = True
