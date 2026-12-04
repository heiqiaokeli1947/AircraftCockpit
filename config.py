"""Cockpit PFD 全局配置：引脚、配色、常量、数据源选择。

硬件已按方案 v1.1 实测引脚表连接（ESP32-S3 N16R8 + ST7796 + FT6336U）。
BNO085 暂未连接，默认 SOURCE = "SIM" 使用软件模拟飞行数据。
注：本固件无 os.getenv，数据源切换直接改本行或在 SYS 页操作。
"""

# ---------- 数据源：SIM / BNO ----------
SOURCE = "BNO"            # SIM=模拟, BNO=BNO085（I2C + SoftI2C）
BNO_IFACE = "I2C"         # I2C=GY-BNO08x(0x4B, GPIO13/14)；RVC=UART 备用
SIMULATE_BNO = True       # BNO 硬件未连接时回退模拟

# ---------- 显示 ----------
DISP_W = 480
DISP_H = 320
SPI_HOST = 2
SPI_BAUD = 60_000_000   # 目标 60MHz；花屏/偏色时回落 40MHz
LCD_INVERT = True       # 3.5" 面板需开反相(0x21)；换回 4" 面板时改 False

# LCD（SPI2）
PIN_LCD_SCK = 18
PIN_LCD_MOSI = 9
PIN_LCD_MISO = 16
PIN_LCD_CS = 15
PIN_LCD_DC = 10
PIN_LCD_RST = 11
PIN_LCD_BL = 17

# 触摸 FT6336U（I2C1）
PIN_TP_SDA = 8
PIN_TP_SCL = 3
TP_ADDR = 0x38
I2C_FREQ = 400_000

# 姿态与环境共用 I2C（独立于触摸）：BNO085 0x4B / HDC1080 0x40 / DS3231 0x68
# 选脚依据：13/14 未被 LCD(9~18)、触摸(3/8)、按键(6/7/12)、USB(19/20)、
# UART0(43/44)、Flash/PSRAM(26~37) 占用，也不是 strapping 脚。
PIN_BNO_SDA = 13
PIN_BNO_SCL = 14
BNO_I2C_ADDR = 0x4B     # 本模块实测为 0x4B（SA0 高）；SA0 接地则为 0x4A
BNO_I2C_FREQ = 800_000   # 实测：SoftI2C 为 Python 忙等，实际速率由循环开销封顶（≤400k）
BNO_SOFT_I2C = True      # 必须软件 I2C：BNO085 时钟拉伸，硬件 I2C0 判 NACK    # False=硬件 I2C0（S3 任意引脚，支持时钟拉伸，不占 CPU）

# RVC(UART) 备用：本模块未引出 TX，仅在更换模块时使用
PIN_BNO_RX = 5   # BNO TX -> MCU RX
PIN_BNO_TX = 4   # MCU TX -> BNO RX
BNO_BAUD = 115200

# GPS 3.3 V TTL NMEA 0183。只接收，GPIO2 可悬空。
GPS_UART = 2
GPS_BAUD = 9600
PIN_GPS_RX = 1
PIN_GPS_TX = 2

# 按键（触摸冗余）
PIN_BTN_PREV = 6
PIN_BTN_NEXT = 7
PIN_BTN_OK = 12
BTN_DEBOUNCE_MS = 20
BTN_LONG_PRESS_MS = 2000  # OK 长按 = 姿态零位校准

# ---------- 主循环时序 ----------
UI_HZ = 20          # 姿态/数值刷新 20Hz
UI_PERIOD_MS = 1000 // UI_HZ
SLOW_HZ = 5         # 状态栏等低频刷新
TAPE_PERIOD_MS = 400  # 刻度带和数字 2.5Hz，给姿态画布留出渲染预算
STATUS_PERIOD_MS = 500  # 状态栏 2Hz
CLOCK_UTC_OFFSET_S = 8 * 3600  # RTC 保持 UTC，PFD 显示北京时间

# ---------- 调试开关（性能排查用，稳定后可关）----------
DEBUG_STATS = True   # 每 2s 串口打印 #STAT：循环率/flush 次数与耗时/字节/最大值
USE_EVENT_LOOP = False  # 关闭：event_loop 自带 tick+handler，与手动 task_handler 并存=双重渲染
MANUAL_TASK = True      # 主循环内手动 lv.task_handler()，作为唯一渲染入口
START_PAGE = 0          # 启动页：0=PFD 1=ND 2=SYS（性能对比用）

# ---------- 配色（深色 PFD 主题）----------
C_BG = 0x080F1B
C_INK = 0xFFFFFF
C_DIM = 0xA8A8A8
C_MUTE = 0x505050
C_PANEL = 0x0A0A0A
C_BORDER = 0x303030

C_SKY = 0x2B4863          # 姿态球天空（平色航空蓝；渐变在软件渲染下逐像素插值极贵，弃用）
C_GROUND = 0x69432F       # 姿态球地面（平色棕）
C_HORIZON = 0xFFFFFF     # 地平线
C_AIRCRAFT = 0xFFB640    # 固定飞机符号（黄）
C_PITCH_TICK = 0xFFFFFF

C_TAPE_BG = C_BG
C_TAPE_TICK = 0xA5B9CC
C_ACCENT = 0x95E5F5
C_TAB_BG = 0x101C2B
C_TAB_BORDER = 0x425773
C_TAB_ACTIVE = 0x27243D
C_TAB_HIGHLIGHT = 0xC09CEA    # 速度/高度读数框

C_OK = 0x00E000
C_WARN = 0xFFB000
C_DANGER = 0xFF3030
C_INFO = 0x40A0FF

# ---------- ADI（姿态球）参数 ----------
# 架构（实测）：transform_rotation ≈ 80ms/帧必须禁用；canvas + viper 整幅重绘
# 7ms + 单次 94KB flush ≈ 20ms，20Hz 可行。窗口尺寸直接决定每帧刷新像素量。
ADI_W = 236               # 窗口宽
ADI_H = 200               # 窗口高
ADI_X = (DISP_W - 236) // 2
ADI_Y = 34
ADI_PX_PER_DEG = 4.0      # 俯仰 1° = 4px
ADI_ROT_SCALE = 10        # LVGL transform_rotation 单位 = 0.1°（ND 页罗盘用）
ADI_ROT_SIGN = -1         # ND 罗盘旋转方向（上板后视现象调）
ADI_PTR_SIGN = 1          # 滚转指针：右滚(+roll) 时指针顺时针（上板后视现象调）
ADI_PITCH_SIGN = -1       # -1：本模块抬头时 pitch 为负，取反后地平线下移（画面天空增多）
ADI_ROLL_SIGN = 1         # +1：右滚时地平线右端抬升、地面在右侧抬起

# ---------- 带（tape）参数 ----------
PFD_SPEED_MAX_KMH = 240
PFD_SPEED_PX_PER_KMH = 1.6
PFD_ALT_MIN_M = -500
PFD_ALT_MAX_M = 6500
PFD_ALT_PX_PER_M = 0.14
HDG_PX_PER_DEG = 2.4      # 航向带：1° = 2.4px

# ---------- BNO085 RVC 标度（见设计 5.3）----------
RVC_Q_SCALE = 0.0001      # RVC 输出为 Q-point 缩放，实际按帧解析
