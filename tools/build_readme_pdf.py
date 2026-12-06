"""把 README.md 排版成一份适合打印 / 传阅的 Word 文档。

用法（需要 python-docx，非运行时依赖）：
    python tools/build_readme_pdf.py
产物：docs/大肥猫-使用说明.docx
之后再用 LibreOffice Kit 转成 docs/大肥猫-使用说明.pdf。
"""
from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT
README = APP / "README.md"
OUT = APP / "docs" / "大肥猫-使用说明.docx"

FONT = "Microsoft YaHei"
MONO = "Consolas"

INK = RGBColor(0x1F, 0x2A, 0x3A)
SUB = RGBColor(0x5A, 0x68, 0x80)
MUTED = RGBColor(0x8B, 0x98, 0xAC)
ACCENT = RGBColor(0x2F, 0x57, 0xB8)
ACCENT_SOFT = "E9F0FE"
RULE = "DCE6FA"
BORDER = "DDE4EE"

IMAGE_WIDTHS = {
    "compact.png": 9.2,
    "overview.png": 16.0,
    "farm.png": 15.6,
    "notes.png": 15.6,
    "todos.png": 15.6,
    "settings.png": 15.6,
    "shop.png": 13.2,
    "pet.png": 5.6,
    "pet_menu.png": 6.6,
}

CAPTIONS = {
    "compact.png": "小标签模式：只占屏幕一角，倒计时一直在最前面",
    "overview.png": "完整面板：倒计时、待办、农场和团子",
    "farm.png": "农场：播种、浇水、收获，作物按真实时间生长",
    "notes.png": "便笺：左边列表，右边纸张，自动保存",
    "todos.png": "待办：优先级、截止日、勾选完成",
    "settings.png": "设置：作息、提醒、界面、桌宠和数据",
    "shop.png": "小卖部：种子和零食都在面板里，不会弹到窗口后面",
    "pet.png": "桌宠团子：透明背景，会呼吸、眨眼、被摸",
    "pet_menu.png": "右键菜单：名字、等级、心情、喂食一步到位",
}


# --------------------------------------------------------------------- 基础
def set_font(run, name=FONT, size=None, bold=None, color=None):
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(attr), name)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color is not None:
        run.font.color.rgb = color


def shade(paragraph, fill):
    ppr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    ppr.append(shd)


def shade_cell(cell, fill):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tcpr.append(shd)


def paragraph_border(paragraph, color=RULE, size=8, space=6):
    ppr = paragraph._p.get_or_add_pPr()
    pbdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), str(size))
    bottom.set(qn("w:space"), str(space))
    bottom.set(qn("w:color"), color)
    pbdr.append(bottom)
    ppr.append(pbdr)


def cell_margins(table, top=60, bottom=60, left=100, right=100):
    tblpr = table._tbl.tblPr
    mar = OxmlElement("w:tblCellMar")
    for tag, value in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        node = OxmlElement(f"w:{tag}")
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")
        mar.append(node)
    tblpr.append(mar)


def table_borders(table, color=BORDER):
    tblpr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        node = OxmlElement(f"w:{edge}")
        node.set(qn("w:val"), "single")
        node.set(qn("w:sz"), "4")
        node.set(qn("w:space"), "0")
        node.set(qn("w:color"), color)
        borders.append(node)
    tblpr.append(borders)


def fixed_layout(table):
    tblpr = table._tbl.tblPr
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tblpr.append(layout)


def no_split(row):
    trpr = row._tr.get_or_add_trPr()
    node = OxmlElement("w:cantSplit")
    trpr.append(node)


def repeat_header(table):
    if not table.rows:
        return
    trpr = table.rows[0]._tr.get_or_add_trPr()
    node = OxmlElement("w:tblHeader")
    trpr.append(node)


def keep_table_together(table):
    rows = table.rows
    for row in rows[:-1]:
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.keep_with_next = True


def add_field(paragraph, code):
    run = paragraph.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {code} "
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = "1"
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_sep)
    run._r.append(text)
    run._r.append(fld_end)
    set_font(run, size=8, color=MUTED)
    return run


def add_page_number_footer(section):
    footer = section.footer
    paragraph = footer.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    ppr = paragraph._p.get_or_add_pPr()
    tabs = OxmlElement("w:tabs")
    tab = OxmlElement("w:tab")
    tab.set(qn("w:val"), "right")
    tab.set(qn("w:pos"), "9380")
    tabs.append(tab)
    ppr.append(tabs)

    run = paragraph.add_run("大肥猫 v2.0.0 · 使用说明")
    set_font(run, size=8, color=MUTED)

    paragraph.add_run("\t")
    run = paragraph.add_run("第 ")
    set_font(run, size=8, color=MUTED)
    add_field(paragraph, "PAGE")
    run = paragraph.add_run(" 页 / 共 ")
    set_font(run, size=8, color=MUTED)
    add_field(paragraph, "NUMPAGES")
    run = paragraph.add_run(" 页")
    set_font(run, size=8, color=MUTED)


def setup_styles(doc):
    normal = doc.styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = INK
    rpr = normal.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(attr), FONT)
    normal.paragraph_format.line_spacing = 1.38
    normal.paragraph_format.space_after = Pt(4)
    normal.paragraph_format.space_before = Pt(0)

    h1 = doc.styles["Heading 1"]
    h1.font.name = FONT
    h1.font.size = Pt(18)
    h1.font.bold = True
    h1.font.color.rgb = ACCENT
    h1.paragraph_format.space_before = Pt(16)
    h1.paragraph_format.space_after = Pt(6)
    h1.paragraph_format.keep_with_next = True

    h2 = doc.styles["Heading 2"]
    h2.font.name = FONT
    h2.font.size = Pt(12.5)
    h2.font.bold = True
    h2.font.color.rgb = INK
    h2.paragraph_format.space_before = Pt(12)
    h2.paragraph_format.space_after = Pt(4)
    h2.paragraph_format.keep_with_next = True


# --------------------------------------------------------------------- 行内排版
INLINE = re.compile(r"(\*\*.+?\*\*|`[^`]+`|\*[^*\n]+\*|\[[^\]]+\]\([^)]+\))")


def add_inline(paragraph, text, size=10.5, color=INK, bold=False):
    text = text.strip()
    for token in INLINE.split(text):
        if not token:
            continue
        if token.startswith("**") and token.endswith("**") and len(token) > 4:
            add_inline(paragraph, token[2:-2], size=size, color=color, bold=True)
        elif token.startswith("`") and token.endswith("`") and len(token) >= 2:
            run = paragraph.add_run(token[1:-1])
            set_font(run, name=MONO, size=size - 1, bold=bold,
                     color=RGBColor(0x8A, 0x4B, 0x2D))
        elif token.startswith("*") and token.endswith("*") and len(token) > 2:
            run = paragraph.add_run(token[1:-1])
            set_font(run, size=size, bold=bold, color=color)
            run.italic = True
        elif token.startswith("[") and "](" in token:
            label = token[1:token.index("](")]
            add_inline(paragraph, label, size=size, color=color, bold=bold)
        else:
            run = paragraph.add_run(token)
            set_font(run, size=size, bold=bold, color=color)


# --------------------------------------------------------------------- 块级元素
def add_heading(doc, text, level):
    paragraph = doc.add_paragraph(style=f"Heading {level}")
    if level == 1:
        run = paragraph.add_run(text)
        set_font(run, size=18, bold=True, color=ACCENT)
        paragraph_border(paragraph)
    else:
        run = paragraph.add_run(text)
        set_font(run, size=12.5, bold=True, color=INK)
    return paragraph


def add_paragraph(doc, text):
    paragraph = doc.add_paragraph()
    add_inline(paragraph, text)
    return paragraph


def add_bullet(doc, text, ordered=None):
    paragraph = doc.add_paragraph()
    fmt = paragraph.paragraph_format
    fmt.left_indent = Cm(0.75)
    fmt.first_line_indent = Cm(-0.45)
    fmt.space_after = Pt(3)
    mark = f"{ordered}. " if ordered else "· "
    run = paragraph.add_run(mark)
    set_font(run, size=10.5, bold=bool(ordered), color=ACCENT if ordered else SUB)
    add_inline(paragraph, text)
    return paragraph


def add_quote(doc, text):
    paragraph = doc.add_paragraph()
    fmt = paragraph.paragraph_format
    fmt.left_indent = Cm(0.5)
    fmt.space_before = Pt(2)
    fmt.space_after = Pt(6)
    ppr = paragraph._p.get_or_add_pPr()
    pbdr = OxmlElement("w:pBdr")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), "12")
    left.set(qn("w:space"), "8")
    left.set(qn("w:color"), "C7D8FA")
    pbdr.append(left)
    ppr.append(pbdr)
    add_inline(paragraph, text, size=9.5, color=SUB)


def add_code(doc, lines):
    paragraph = doc.add_paragraph()
    fmt = paragraph.paragraph_format
    fmt.left_indent = Cm(0.4)
    fmt.space_before = Pt(4)
    fmt.space_after = Pt(8)
    fmt.line_spacing = 1.15
    shade(paragraph, "F5F7FB")
    for index, line in enumerate(lines):
        run = paragraph.add_run(line)
        set_font(run, name=MONO, size=9, color=RGBColor(0x3B, 0x45, 0x5A))
        if index != len(lines) - 1:
            run.add_break()


def add_image(doc, path, alt, width_cm):
    previous = doc.paragraphs[-1] if doc.paragraphs else None
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_before = Pt(4)
    paragraph.paragraph_format.space_after = Pt(2)
    paragraph.paragraph_format.keep_with_next = True
    run = paragraph.add_run()
    run.add_picture(str(path), width=Cm(width_cm))
    if previous is not None:
        previous.paragraph_format.keep_with_next = True

    caption = doc.add_paragraph()
    caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption.paragraph_format.space_after = Pt(10)
    text = CAPTIONS.get(Path(path).name, alt)
    run = caption.add_run(text)
    set_font(run, size=8.5, color=MUTED)


def build_table(doc, rows, md_dir):
    if not rows:
        return
    header, body = rows[0], rows[1:]
    has_image = any("![" in cell for row in rows for cell in row)

    if has_image:
        body_rows = [row for row in rows if any("![" in cell for cell in row)]
        columns = max(len(row) for row in body_rows) if body_rows else 1
        table = doc.add_table(rows=0, cols=columns)
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        fixed_layout(table)
        cell_margins(table, top=0, bottom=0, left=60, right=60)
        for row in body_rows:
            cells = table.add_row().cells
            for index, text in enumerate(row):
                if index >= columns:
                    break
                cell = cells[index]
                cell.width = Cm(7.9)
                paragraph = cell.paragraphs[0]
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                paragraph.paragraph_format.space_after = Pt(0)
                match = re.search(r"!\[([^\]]*)\]\(([^)]+)\)", text)
                if match:
                    image_path = md_dir / match.group(2)
                    if image_path.exists():
                        run = paragraph.add_run()
                        run.add_picture(str(image_path), width=Cm(7.4))
                    caption_text = CAPTIONS.get(image_path.name, match.group(1))
                    sub = cell.add_paragraph()
                    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    sub.paragraph_format.space_after = Pt(2)
                    run = sub.add_run(caption_text)
                    set_font(run, size=8, color=MUTED)
                else:
                    add_inline(paragraph, text, size=9)
        for row in table.rows:
            no_split(row)
        return

    columns = max(len(row) for row in rows)
    table = doc.add_table(rows=0, cols=columns)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    fixed_layout(table)
    table_borders(table)
    cell_margins(table)
    widths = None
    if columns == 5:
        widths = [Cm(4.2), Cm(3.0), Cm(3.4), Cm(3.0), Cm(2.8)]
    elif columns == 2:
        widths = [Cm(6.2), Cm(10.2)]

    for row_index, row in enumerate(rows):
        cells = table.add_row().cells
        for index, text in enumerate(row):
            if index >= columns:
                break
            cell = cells[index]
            if widths:
                cell.width = widths[index]
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.space_after = Pt(0)
            paragraph.paragraph_format.line_spacing = 1.15
            if row_index == 0:
                shade_cell(cell, ACCENT_SOFT)
                add_inline(paragraph, text, size=9, color=ACCENT, bold=True)
            else:
                add_inline(paragraph, text, size=9)
        no_split(table.rows[-1])

    repeat_header(table)
    keep_table_together(table)


# --------------------------------------------------------------------- 主流程
def build():
    doc = Document()
    setup_styles(doc)
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.1)
    section.bottom_margin = Cm(2.0)
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(2.2)
    section.different_first_page_header_footer = True

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = header.add_run("大肥猫 · 使用说明")
    set_font(run, size=8, color=MUTED)
    add_page_number_footer(section)

    props = doc.core_properties
    props.title = "大肥猫 · 使用说明"
    props.subject = "下班倒计时、便笺、待办、农场与桌宠"
    props.author = "大肥猫"
    props.language = "zh-CN"

    # 封面
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_before = Pt(70)
    title = doc.add_paragraph()
    title.paragraph_format.space_after = Pt(2)
    run = title.add_run("大肥猫")
    set_font(run, size=44, bold=True, color=ACCENT)

    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(10)
    run = subtitle.add_run("上班时间，也要有自己的小世界")
    set_font(run, size=15, color=SUB)

    meta = doc.add_paragraph()
    run = meta.add_run("v2.0.0 · 使用说明 · 2026 年 12 月")
    set_font(run, size=9.5, color=MUTED)

    cover_image = APP / "docs" / "screenshots" / "compact.png"
    if cover_image.exists():
        paragraph = doc.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
        paragraph.paragraph_format.space_before = Pt(22)
        run = paragraph.add_run()
        run.add_picture(str(cover_image), width=Cm(10.4))

    intro = doc.add_paragraph()
    intro.paragraph_format.space_before = Pt(26)
    run = intro.add_run("一个安安静静陪你上班的小工具：下班倒计时、便笺、待办、农场、鱼塘和桌宠。"
                        "不联网、不上传，数据只留在本机。")
    set_font(run, size=11, color=SUB)

    hint = doc.add_paragraph()
    run = hint.add_run("完整解压后双击「打开大肥猫.bat」即可。")
    set_font(run, size=10, color=MUTED)

    doc.add_page_break()

    # 正文
    lines = README.read_text(encoding="utf-8").splitlines()
    index = 0
    body_started = False
    while index < len(lines):
        line = lines[index].rstrip()
        stripped = line.strip()

        if not stripped:
            index += 1
            continue
        if not body_started:
            if stripped.startswith("## "):
                body_started = True
            else:
                index += 1
                continue
        if stripped == "---":
            index += 1
            continue
        if stripped.startswith("# "):
            index += 1
            continue
        if stripped.startswith("### "):
            add_heading(doc, stripped[4:].strip(), 2)
            index += 1
            continue
        if stripped.startswith("## "):
            add_heading(doc, stripped[3:].strip(), 1)
            index += 1
            continue
        if stripped.startswith("```"):
            block = []
            index += 1
            while index < len(lines) and not lines[index].strip().startswith("```"):
                block.append(lines[index])
                index += 1
            index += 1
            add_code(doc, block)
            continue
        if stripped.startswith("|"):
            block = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                block.append(lines[index].strip())
                index += 1
            rows = []
            for raw in block:
                cells = [cell.strip() for cell in raw.strip("|").split("|")]
                if all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
                    continue
                rows.append(cells)
            build_table(doc, rows, APP)
            spacer = doc.add_paragraph()
            spacer.paragraph_format.space_after = Pt(2)
            continue
        if stripped.startswith("!["):
            match = re.match(r"!\[([^\]]*)\]\(([^)]+)\)", stripped)
            if match:
                image_path = APP / match.group(2)
                if image_path.exists():
                    add_image(doc, image_path, match.group(1),
                              IMAGE_WIDTHS.get(image_path.name, 15.0))
            index += 1
            continue
        if stripped.startswith("> "):
            add_quote(doc, stripped[2:].strip())
            index += 1
            continue
        if re.match(r"^[-*] ", stripped):
            add_bullet(doc, stripped[2:].strip())
            index += 1
            continue
        match = re.match(r"^(\d+)\.\s+(.*)$", stripped)
        if match:
            add_bullet(doc, match.group(2).strip(), ordered=int(match.group(1)))
            index += 1
            continue

        # 普通段落：合并连续的非空、非特殊行
        buffer = [stripped]
        index += 1
        while index < len(lines):
            nxt = lines[index].strip()
            if (not nxt or nxt.startswith(("#", "|", "```", ">", "![", "---"))
                    or re.match(r"^[-*] ", nxt) or re.match(r"^\d+\.\s", nxt)):
                break
            buffer.append(nxt)
            index += 1
        add_paragraph(doc, " ".join(buffer))

    doc.save(OUT)
    print(f"saved {OUT}")


if __name__ == "__main__":
    build()
