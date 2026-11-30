"""PFD 深色主题：配色、字体与常用样式助手。

所有颜色走 lv.color_hex，字体默认用含中文的 song_*，纯数字处可用 montserrat_*。
注意（PIT-0037）：中文必须用 song 字体，否则渲染成方框。
"""
import lvgl as lv

import config as C


def HEX(v):
    return lv.color_hex(v)


# 字体常量（固件已冻结）
F_SONG_16 = lv.font_song_16
F_SONG_20 = lv.font_song_20
F_SONG_24 = lv.font_song_24
F_MONO_14 = lv.font_montserrat_14
F_MONO_16 = lv.font_montserrat_16
F_MONO_24 = lv.font_montserrat_24

OPA_TRANSP = lv.OPA.TRANSP
OPA_COVER = lv.OPA.COVER


def label(parent, text="", font=None, color=None, align=None):
    lab = lv.label(parent)
    lab.set_text(str(text))
    lab.set_style_text_font(font if font is not None else F_SONG_16, 0)
    lab.set_style_text_color(HEX(color if color is not None else C.C_INK), 0)
    if align is not None:
        lab.set_style_text_align(align, 0)
    return lab


def panel(parent, w, h, radius=8, bg=None, border=None):
    obj = lv.obj(parent)
    obj.set_size(w, h)
    obj.set_style_radius(radius, 0)
    obj.set_style_bg_color(HEX(bg if bg is not None else C.C_PANEL), 0)
    obj.set_style_bg_opa(OPA_COVER, 0)
    obj.set_style_border_width(1 if border is None else border, 0)
    obj.set_style_border_color(HEX(C.C_BORDER), 0)
    obj.set_style_pad_all(0, 0)
    obj.remove_flag(lv.obj.FLAG.SCROLLABLE)
    return obj


def plain(parent, w, h, bg=None, opa=OPA_COVER):
    """无边框无内边距的纯色块。"""
    obj = lv.obj(parent)
    obj.set_size(w, h)
    obj.set_style_radius(0, 0)
    obj.set_style_bg_color(HEX(bg if bg is not None else C.C_BG), 0)
    obj.set_style_bg_opa(opa, 0)
    obj.set_style_border_width(0, 0)
    obj.set_style_pad_all(0, 0)
    obj.remove_flag(lv.obj.FLAG.SCROLLABLE)
    return obj
