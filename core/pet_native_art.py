"""Windows GDI+ PNG renderer; no pip, Pillow, CLR or network required."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
from functools import lru_cache

P = c.c_void_p
I = c.c_int
U = c.c_uint
F = c.c_float
gd = c.WinDLL('gdiplus')

class Startup(c.Structure):
    _fields_ = [('version', U), ('callback', P), ('thread', w.BOOL), ('codecs', w.BOOL)]

class Rect(c.Structure):
    _fields_ = [('x', I), ('y', I), ('width', I), ('height', I)]

class RectF(c.Structure):
    _fields_ = [('x', F), ('y', F), ('width', F), ('height', F)]

class BitmapData(c.Structure):
    _fields_ = [('width', U), ('height', U), ('stride', I), ('format', I), ('scan', P), ('reserved', c.c_size_t)]

def api(name, args):
    fn = getattr(gd, name)
    fn.argtypes = args
    fn.restype = I
    return fn

def ok(status):
    if status:
        raise RuntimeError('GDI+ rendering failed: ' + str(status))

start = api('GdiplusStartup', [c.POINTER(c.c_size_t), c.POINTER(Startup), P])
load = api('GdipLoadImageFromFile', [w.LPCWSTR, c.POINTER(P)])
dispose = api('GdipDisposeImage', [P])
create = api('GdipCreateBitmapFromScan0', [I,I,I,I,P,c.POINTER(P)])
graphics = api('GdipGetImageGraphicsContext', [P,c.POINTER(P)])
delete_graphics = api('GdipDeleteGraphics', [P])
clear = api('GdipGraphicsClear', [P,U])
width_of = api('GdipGetImageWidth', [P,c.POINTER(U)])
height_of = api('GdipGetImageHeight', [P,c.POINTER(U)])
draw = api('GdipDrawImageRectI', [P,P,I,I,I,I])
draw_region = api('GdipDrawImageRectRectI', [P,P,I,I,I,I,I,I,I,I,I,P,P,P])
interpolation = api('GdipSetInterpolationMode', [P,I])
lock = api('GdipBitmapLockBits', [P,c.POINTER(Rect),U,I,c.POINTER(BitmapData)])
unlock = api('GdipBitmapUnlockBits', [P,c.POINTER(BitmapData)])
brush = api('GdipCreateSolidFill', [U,c.POINTER(P)])
delete_brush = api('GdipDeleteBrush', [P])
fill = api('GdipFillRectangle', [P,P,F,F,F,F])
# GDI+ 默认不做抗锯齿（SmoothingMode=None），圆角矩形填出来是一格一格的台阶；
# 默认文字渲染是 ClearType，在透明底上会留下红蓝色边。两个都得显式打开。
smoothing = api('GdipSetSmoothingMode', [P,I])
pixel_mode = api('GdipSetPixelOffsetMode', [P,I])
text_hint = api('GdipSetTextRenderingHint', [P,I])
# 圆角矩形：气泡不能是直角方块。GDI+ 没有 FillRoundRect，只能自己拼路径：
# 四个角各画一段 90° 弧，段间用直线连起来，最后 FillPath。
create_path = api('GdipCreatePath', [I,c.POINTER(P)])
delete_path = api('GdipDeletePath', [P])
path_arc = api('GdipAddPathArc', [P,F,F,F,F,F,F])
path_line = api('GdipAddPathLine', [P,F,F,F,F])
close_path = api('GdipClosePathFigure', [P])
fill_path = api('GdipFillPath', [P,P,P])
family = api('GdipCreateFontFamilyFromName', [w.LPCWSTR,P,c.POINTER(P)])
font = api('GdipCreateFont', [P,F,I,I,c.POINTER(P)])
delete_font = api('GdipDeleteFont', [P])
delete_family = api('GdipDeleteFontFamily', [P])
text = api('GdipDrawString', [P,w.LPCWSTR,I,P,c.POINTER(RectF),P,P])
# 量一段文字要占多大，气泡宽度按内容收窄而不是永远撑满窗口。
measure = api('GdipMeasureString', [P,w.LPCWSTR,I,P,c.POINTER(RectF),P,c.POINTER(RectF),c.POINTER(I),c.POINTER(I)])
token = c.c_size_t()
ok(start(c.byref(token), c.byref(Startup(1,None,False,False)),None))

# GdipCreatePath 的填充模式：0 = Alternate。气泡是单个凸形，够用。
FILL_MODE_ALTERNATE = 0


def round_rect(g, br, x, y, w, h, radius):
    """用 GDI+ 路径画圆角矩形（气泡用）。

    GDI+ 只有 FillRectangle，没有 FillRoundRect。标准做法是拼一个路径：
    从左上角右侧起，四段 90° 弧 + 四条直边，最后闭合填充。
    弧的角度参数是「起始角 + 扫过角」，单位是度，顺时针从 x 轴正向开始。
    """
    r = min(float(radius), w / 2.0, h / 2.0)
    if r <= 0:
        return fill(g, br, x, y, w, h)
    x = float(x); y = float(y); w = float(w); h = float(h)
    d = r * 2.0
    path = P()
    ok(create_path(FILL_MODE_ALTERNATE, c.byref(path)))
    try:
        # 上边 → 右上角弧
        ok(path_line(path, x + r, y, x + w - r, y))
        ok(path_arc(path, x + w - d, y, d, d, 270.0, 90.0))
        # 右边 → 右下角弧
        ok(path_line(path, x + w, y + r, x + w, y + h - r))
        ok(path_arc(path, x + w - d, y + h - d, d, d, 0.0, 90.0))
        # 下边 → 左下角弧
        ok(path_line(path, x + w - r, y + h, x + r, y + h))
        ok(path_arc(path, x, y + h - d, d, d, 90.0, 90.0))
        # 左边 → 左上角弧
        ok(path_line(path, x, y + h - r, x, y + r))
        ok(path_arc(path, x, y, d, d, 180.0, 90.0))
        ok(close_path(path))
        ok(fill_path(g, br, path))
    finally:
        delete_path(path)


@lru_cache(maxsize=12)
def render(path: Path, width=240, height=250, message='', happy=False, source_rect=None, display_width=168):
    """Return premultiplied BGRA for UpdateLayeredWindow."""
    bitmap, image, g = P(), P(), P()
    resources = []
    fmt = 0xE200B  # PixelFormat32bppPARGB
    try:
        ok(create(width,height,0,fmt,None,c.byref(bitmap)))
        ok(graphics(bitmap,c.byref(g)))
        ok(clear(g,0))
        ok(load(str(path),c.byref(image)))
        iw,ih=U(),U()
        ok(width_of(image,c.byref(iw)));ok(height_of(image,c.byref(ih)))
        source_w,source_h = source_rect[2:] if source_rect else (iw.value,ih.value)
        scale=min(display_width/source_w,170/source_h)
        sw,sh=max(1,round(source_w*scale)),max(1,round(source_h*scale))
        ok(interpolation(g,7))
        x,y=(width-sw)//2,height-sh-4-(4 if happy else 0)
        if source_rect:
            ok(draw_region(g,image,x,y,sw,sh,*source_rect,2,None,None,None))
        else:
            ok(draw(g,image,x,y,sw,sh))
        if message:
            bg,fg,fam,ft=P(),P(),P(),P()
            # 气泡底色必须不透明：以前用 0xF6FDFAF4（alpha=246），
            # 半透明叠在桌面壁纸上会透出背景，边缘看着就是一圈脏毛边。
            ok(brush(0xFFFDFAF4,c.byref(bg)));resources.append((delete_brush,bg))
            ok(brush(0xFF3A2C22,c.byref(fg)));resources.append((delete_brush,fg))
            ok(family('Microsoft YaHei',None,c.byref(fam)));resources.append((delete_family,fam))
            # 12px：桌宠窗口只有 240 宽，14px 时 15 字的话几乎都要折成两行，
            # 折出来的第二行常常只剩两三个字，看着很别扭。12px 下 37 条话语里
            # 有 35 条能单行显示。
            ok(font(fam,12,0,2,c.byref(ft)));resources.append((delete_font,ft))
            # 气泡按内容自适应：内边距左右 14、上下 11，行高 20。
            # 注意不要手动插 \n：GDI+ 会按 RectF 宽度自动折行，
            # 手插换行再配合收窄的宽度会二次折行，把后面的字挤没。
            text_in=message[:42]
            pad_x=14
            pad_y=11
            line_h=20
            max_rows=3                    # 超过三行就截断，别把猫整个盖住
            # 抗锯齿 + 半像素对齐：圆角才是平滑的，不然是台阶
            ok(smoothing(g,4))          # SmoothingModeAntiAlias
            ok(pixel_mode(g,4))         # PixelOffsetModeHalf
            ok(text_hint(g,4))          # TextRenderingHintAntiAlias，别用 ClearType
            # 第一步：先在不限宽的情况下量一次。
            # 如果一行放得下（多半如此，真实话语最多 15 字），就撑成单行；
            # 只有真的超宽才让它折行。以前直接按窗口上限折行，
            # 「有些日子就是这样，过得去就行。」这种 15 字会被硬折成两行。
            widest_single=0.0
            try:
                probe=RectF(0,0,2000,10*line_h)
                fitted=RectF(); chars=I(); rows=I()
                ok(measure(g,text_in,-1,ft,c.byref(probe),None,
                           c.byref(fitted),c.byref(chars),c.byref(rows)))
                widest_single=fitted.width
            except Exception:
                widest_single=0.0
            # 单行需要的总宽（文字 + 左右内边距）
            need_w=widest_single+pad_x*2+6
            # 窗口够放就单行；不够就退化到窗口上限，让 GDI+ 自己折行
            avail_w=min(width-16-pad_x*2, max(120.0, widest_single+2))
            longest=min(widest_single, avail_w)
            rows_used=1
            try:
                probe=RectF(0,0,avail_w,10*line_h)
                fitted=RectF(); chars=I(); rows=I()
                ok(measure(g,text_in,-1,ft,c.byref(probe),None,
                           c.byref(fitted),c.byref(chars),c.byref(rows)))
                longest=fitted.width
                rows_used=max(1,rows.value)
            except Exception:
                longest=avail_w           # 量不出来就用满宽，不影响显示
            if rows_used > max_rows:
                rows_used = max_rows
            # 气泡宽度：单行就按单行宽度给足，别把它挤得折行
            box_w=min(width-16, max(120.0, need_w if rows_used==1 else longest+pad_x*2+6))
            box_h=pad_y*2+rows_used*line_h
            box_x=(width-box_w)/2.0        # 居中
            round_rect(g,bg,box_x,4,box_w,box_h,12)
            # 第二步：用和测量时等价的宽度绘制，折行位置自然一致
            rect=RectF(box_x+pad_x,4+pad_y,box_w-pad_x*2,rows_used*line_h)
            # GdipDrawString 第 3 个参数是「字符数」，不是行数：
            # 以前传 len(lines)（行数），单行消息就只画出第一个字，长消息被截断。
            # -1 表示按 NUL 结尾读完整串。
            ok(text(g,text_in,-1,ft,c.byref(rect),None,fg))
        delete_graphics(g);g=P()
        rect=Rect(0,0,width,height);data=BitmapData()
        ok(lock(bitmap,c.byref(rect),1,fmt,c.byref(data)))
        try:
            return b''.join(c.string_at(data.scan+y*data.stride,width*4) for y in range(height))
        finally:
            unlock(bitmap,c.byref(data))
    finally:
        for fn,handle in reversed(resources):fn(handle)
        if g:delete_graphics(g)
        if image:dispose(image)
        if bitmap:dispose(bitmap)
