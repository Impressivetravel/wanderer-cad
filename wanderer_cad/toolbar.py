"""Wanderer CAD : Outils de la barre de gauche."""

import bpy

from .drawing import hover_draw_cursor
from .selection import circle_draw_cursor


class DESSIN_TT_deplacer(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "dessin.deplacer_tool"
    bl_label = "Move"
    bl_description = ("以捕捉的基点和目标点移动所选对象。Shift：正交，C：复制，输入距离后回车")
    bl_icon = "ops.transform.translate"
    bl_widget = None
    bl_keymap = (
        ("dessin.deplacer", {"type": 'LEFTMOUSE', "value": 'PRESS'}, None),
        # la commande démarre dès que la souris bouge : accrochage visible avant le premier clic
        ("dessin.deplacer", {"type": 'MOUSEMOVE', "value": 'ANY'}, None),
        ("dessin.tool_exit", {"type": 'ESC', "value": 'PRESS'}, None),   # Échap hors commande : quitte l'outil
    )
    draw_cursor = staticmethod(hover_draw_cursor)
    bl_cursor = 'NONE'

    def draw_settings(context, layout, tool):
        layout.label(text="Select the objects first  ·  Shift: orthogonal  ·  C: copy  ·  distance + Enter")


class DESSIN_TT_copier(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "dessin.copier_tool"
    bl_label = "Copy"
    bl_description = ("复制所选对象：基点后多个捕捉目标点。Shift：正交，输入距离后回车，回车/Esc：结束")
    bl_icon = "ops.transform.translate"
    bl_widget = None
    bl_keymap = (
        ("dessin.copier", {"type": 'LEFTMOUSE', "value": 'PRESS'}, None),
        ("dessin.copier", {"type": 'MOUSEMOVE', "value": 'ANY'}, None),
        ("dessin.tool_exit", {"type": 'ESC', "value": 'PRESS'}, None),   # Échap hors commande : quitte l'outil
    )
    draw_cursor = staticmethod(hover_draw_cursor)
    bl_cursor = 'NONE'

    def draw_settings(context, layout, tool):
        layout.label(text="Base point then as many destinations as you want  ·  Shift: orthogonal  ·  distance + Enter  ·  Esc: finish")


class DESSIN_TT_selection_boite(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "dessin.selection_boite_tool"
    bl_label = "Select"
    bl_description = ("点击或框选（左→右：完全在内，右→左：接触；Shift：添加，Ctrl/Cmd：移除；Ctrl/Cmd+Shift 点击：顶点、边或面，与 Rhino 一致）。拖动对象可在视图平面内自由移动；用 Gizmo 手柄精确移动")
    bl_icon = "ops.generic.select_box"
    bl_widget = None
    bl_keymap = (
        ("dessin.select_loop", {"type": 'LEFTMOUSE', "value": 'DOUBLE_CLICK', "any": True}, None),
        ("dessin.hatch_dblclick", {"type": 'LEFTMOUSE', "value": 'DOUBLE_CLICK'}, None),
        ("dessin.selection_boite", {"type": 'LEFTMOUSE', "value": 'PRESS', "any": True}, None),
        ("dessin.deselect", {"type": 'ESC', "value": 'PRESS'}, None),
        # Alt maintenu : la poignée du Gizmo sous la souris s'éclaire (Blender ne le fait plus avec Alt)
        ("dessin.gumball_alt_hover", {"type": 'MOUSEMOVE', "value": 'ANY', "alt": True}, None),
        ("dessin.gumball_alt_hover", {"type": 'LEFT_ALT', "value": 'ANY', "any": True}, None),
        ("dessin.gumball_alt_hover", {"type": 'RIGHT_ALT', "value": 'ANY', "any": True}, None),
    )

    def draw_settings(context, layout, tool):
        layout.label(text="Esc: deselect  ·  Double-click an edge: select the loop (Alt: ring; face mode: row of faces), a hatch or a block: edit it  ·  Drag an object: move  ·  drag empty space: box (left → right: inside, right → left: touched)  ·  Shift: add  ·  Ctrl/Cmd: remove  ·  Ctrl/Cmd+Shift: vertex / edge / face")


class DESSIN_TT_selection_lasso(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "dessin.selection_lasso_tool"
    bl_label = "Lasso Select"
    bl_description = ("手绘套索选择（类似 AutoCAD：向右拖开始=完全在内，向左=接触；Shift：添加，Ctrl/Cmd：移除）。点击对象以选择")
    bl_icon = "ops.generic.select_lasso"
    bl_widget = None
    bl_keymap = (
        ("dessin.select_loop", {"type": 'LEFTMOUSE', "value": 'DOUBLE_CLICK', "any": True}, None),
        ("dessin.hatch_dblclick", {"type": 'LEFTMOUSE', "value": 'DOUBLE_CLICK'}, None),
        ("dessin.selection_lasso", {"type": 'LEFTMOUSE', "value": 'PRESS', "any": True}, None),
        ("dessin.deselect", {"type": 'ESC', "value": 'PRESS'}, None),
    )

    def draw_settings(context, layout, tool):
        layout.label(text="Esc: deselect  ·  Drag a free loop: start to the right = fully inside, to the left = touched (dashed)  ·  Shift: add  ·  Ctrl/Cmd: remove")


class DESSIN_TT_selection_rect(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "dessin.selection_rect_tool"
    bl_label = "Select Box"
    bl_description = ("框选但不移动任何对象（左→右：完全在内，右→左：接触；Shift：添加，Ctrl/Cmd：移除）。点击对象以选择")
    bl_icon = "ops.generic.select_box"
    bl_widget = None
    bl_keymap = (
        ("dessin.select_loop", {"type": 'LEFTMOUSE', "value": 'DOUBLE_CLICK', "any": True}, None),
        ("dessin.hatch_dblclick", {"type": 'LEFTMOUSE', "value": 'DOUBLE_CLICK'}, None),
        ("dessin.selection_rect", {"type": 'LEFTMOUSE', "value": 'PRESS', "any": True}, None),
        ("dessin.deselect", {"type": 'ESC', "value": 'PRESS'}, None),
    )

    def draw_settings(context, layout, tool):
        layout.label(text="Esc: deselect  ·  Drag a box: left → right = fully inside, right → left = touched (dashed)  ·  Shift: add  ·  Ctrl/Cmd: remove")


class DESSIN_TT_selection_cercle(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "dessin.selection_cercle_tool"
    bl_label = "Select Circle"
    bl_description = ("用圆形笔刷选择：拖动时圆圈碰到的内容都会被选中（Shift：添加，Ctrl/Cmd：移除，拖动时滚轮：笔刷大小）")
    bl_icon = "ops.generic.select_circle"
    bl_widget = None
    bl_keymap = (
        ("dessin.selection_cercle", {"type": 'LEFTMOUSE', "value": 'PRESS', "any": True}, None),
        ("dessin.deselect", {"type": 'ESC', "value": 'PRESS'}, None),
    )
    draw_cursor = staticmethod(circle_draw_cursor)

    def draw_settings(context, layout, tool):
        layout.label(text="Esc: deselect  ·  Drag to paint the selection  ·  Wheel: brush size  ·  Shift: add  ·  Ctrl/Cmd: remove")


_SELECT_TOOL_IDS = (DESSIN_TT_selection_boite.bl_idname, DESSIN_TT_selection_lasso.bl_idname,
                    DESSIN_TT_selection_rect.bl_idname, DESSIN_TT_selection_cercle.bl_idname)


class DESSIN_TT_polyligne(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "dessin.polyligne_tool"
    bl_label = "Polyline"
    bl_description = ("逐点绘制多段线，带捕捉；点第一点闭合图形，回车结束，可输入长度")
    bl_icon = "ops.gpencil.draw"
    bl_widget = None
    bl_keymap = (
        ("dessin.polyligne", {"type": 'LEFTMOUSE', "value": 'PRESS'}, None),
        ("dessin.polyligne", {"type": 'MOUSEMOVE', "value": 'ANY'}, None),
        ("dessin.tool_exit", {"type": 'ESC', "value": 'PRESS'}, None),   # Échap hors commande : quitte l'outil
    )
    draw_cursor = staticmethod(hover_draw_cursor)
    bl_cursor = 'NONE'

    def draw_settings(context, layout, tool):
        layout.prop(context.scene.dessin, "sortie_formes", text="")
        layout.label(text="Click: successive points  ·  click the first point: close  ·  Enter: finish  ·  Backspace: undo last point  ·  Shift: orthogonal")


class DESSIN_TT_plan(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "dessin.plan_tool"
    bl_label = "Plane"
    bl_description = ("用鼠标从选定点开始绘制平面，带捕捉（C：从中心，输入宽 / Tab / 高后回车）")
    bl_icon = "ops.mesh.primitive_plane_add_gizmo"
    bl_widget = None
    bl_keymap = (
        ("dessin.plan", {"type": 'LEFTMOUSE', "value": 'PRESS'}, None),
        ("dessin.plan", {"type": 'MOUSEMOVE', "value": 'ANY'}, None),
        ("dessin.tool_exit", {"type": 'ESC', "value": 'PRESS'}, None),   # Échap hors commande : quitte l'outil
    )
    draw_cursor = staticmethod(hover_draw_cursor)
    bl_cursor = 'NONE'

    def draw_settings(context, layout, tool):
        layout.label(text="Click the first corner then the opposite corner  ·  C: from center  ·  width, Tab, height + Enter")


class DESSIN_TT_rotation(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "dessin.rotation_tool"
    bl_label = "Rotate"
    bl_description = ("旋转所选对象：中心、参考点、目标点或输入角度。R：参考（用两点指定参考角，再给新角度）。Shift：15° 步进，C：复制")
    bl_icon = "ops.transform.rotate"
    bl_widget = None
    bl_keymap = (
        ("dessin.rotation", {"type": 'LEFTMOUSE', "value": 'PRESS'}, None),
        # la commande démarre dès que la souris bouge : accrochage visible avant le premier clic
        ("dessin.rotation", {"type": 'MOUSEMOVE', "value": 'ANY'}, None),
        ("dessin.tool_exit", {"type": 'ESC', "value": 'PRESS'}, None),   # Échap hors commande : quitte l'outil
    )
    draw_cursor = staticmethod(hover_draw_cursor)
    bl_cursor = 'NONE'

    def draw_settings(context, layout, tool):
        layout.label(text="Select the objects first  ·  Shift: 15° steps  ·  C: copy  ·  angle + Enter")


class DESSIN_TT_echelle(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "dessin.echelle_tool"
    bl_label = "Scale"
    bl_description = ("缩放所选对象：基点、两个参考点或输入比例。R：参考（两点指定参考长度，再给新长度；再次 R：以第二基点自由参考），D：3D / 2D / 1D，C：复制")
    bl_icon = "ops.transform.resize"
    bl_widget = None
    bl_keymap = (
        ("dessin.echelle", {"type": 'LEFTMOUSE', "value": 'PRESS'}, None),
        # la commande démarre dès que la souris bouge : accrochage visible avant le premier clic
        ("dessin.echelle", {"type": 'MOUSEMOVE', "value": 'ANY'}, None),
        ("dessin.tool_exit", {"type": 'ESC', "value": 'PRESS'}, None),   # Échap hors commande : quitte l'outil
    )
    draw_cursor = staticmethod(hover_draw_cursor)
    bl_cursor = 'NONE'

    def draw_settings(context, layout, tool):
        layout.label(text="Select the objects first  ·  D: 3D / 2D / 1D  ·  C: copy  ·  factor + Enter")


DESSIN_TT_echelle_2d = None   # définis plus bas (après _draw_tool_cls)
DESSIN_TT_echelle_1d = None
DESSIN_TT_echelle_taille = None
SHAPE_OPS = {"dessin.xline", "dessin.rectangle", "dessin.cercle", "dessin.cercle_diametre", "dessin.ellipse_centre", "dessin.ellipse_diametre",
             "dessin.ellipse_foyers", "dessin.ellipse_coin", "dessin.arc_cse", "dessin.arc_3pts", "dessin.poly_center",
             "dessin.poly_circ", "dessin.poly_area", "dessin.poly_edge", "dessin.poly_star"}


def _draw_tool_cls(name, idname, op, label, desc, hint, hover=True):
    """Fabrique un outil de la barre pour une commande de dessin (armé au survol : accrochage visible)."""
    keymap = ((op, {"type": 'LEFTMOUSE', "value": 'PRESS'}, None),)
    if hover:
        keymap += ((op, {"type": 'MOUSEMOVE', "value": 'ANY'}, None),)
    # Échap hors commande en cours : quitte l'outil (une commande modale en cours gère Échap elle-même)
    keymap += (("dessin.tool_exit", {"type": 'ESC', "value": 'PRESS'}, None),)

    shaped = op in SHAPE_OPS

    def draw_settings(context, layout, tool):
        if shaped:
            layout.prop(context.scene.dessin, "sortie_formes", text="")
        layout.label(text=hint)

    attrs = {
        "bl_space_type": 'VIEW_3D', "bl_context_mode": 'OBJECT', "bl_idname": idname,
        "bl_label": label, "bl_description": desc, "bl_icon": "ops.generic.select_box",
        "bl_widget": None, "bl_keymap": keymap, "draw_settings": draw_settings, "dessin_hint": hint,
    }
    if hover:
        attrs["draw_cursor"] = staticmethod(hover_draw_cursor)
        attrs["bl_cursor"] = 'NONE'       # le curseur de l'OS est remplacé par le réticule dessiné
    return type(name, (bpy.types.WorkSpaceTool,), attrs)


DESSIN_TT_rectangle = _draw_tool_cls(
    "DESSIN_TT_rectangle", "dessin.rectangle_tool", "dessin.rectangle", "Rectangle",
    "用鼠标绘制矩形，带捕捉（C：从中心；可直接输入宽 / Tab / 高）",
    "先点第一个角，再点对角 · C：从中心 · 输入宽，Tab，高 + 回车")
DESSIN_TT_miroir = _draw_tool_cls(
    "DESSIN_TT_miroir", "dessin.mirror_tool", "dessin.mirror", "Mirror",
    "沿两点确定的平面镜像所选对象（Shift：正交；C：复制 / 替换）",
    "镜像线的两个点 · Shift：正交 · C：保留或替换原对象")
DESSIN_TT_array_rect = _draw_tool_cls(
    "DESSIN_TT_array_rect", "dessin.array_rect_tool", "dessin.array_rect", "Array: Rectangular",
    "矩形阵列：先点单元格基准角，再点对角（用 Tab 依次输入 X、Y、Z 数量和间距）",
    "单元格：两个角点 · 依次输入 X 数量、Tab、Y 数量、Tab、Z 数量、Tab、间距 · 回车")
DESSIN_TT_array_linear = _draw_tool_cls(
    "DESSIN_TT_array_linear", "dessin.array_linear_tool", "dessin.array_linear", "Array: Linear",
    "线性阵列：基点后第二点（D：间距或总长；输入数量 / Tab / 间距）",
    "基点、第二点 · D：间距 / 总长 · 输入数量，Tab，间距 + 回车")
DESSIN_TT_array_polar = _draw_tool_cls(
    "DESSIN_TT_array_polar", "dessin.array_polar_tool", "dessin.array_polar", "Array: Polar",
    "绕中心环形阵列：点中心，输入数量和角度（D：旋转项目；F：反向）",
    "中心 · 输入数量，Tab，角度 + 回车 · D：旋转项目 / 保持方向 · F：方向")
DESSIN_TT_array_rect._in_group = True
DESSIN_TT_array_polar._in_group = True
DESSIN_TT_cut = _draw_tool_cls(
    "DESSIN_TT_cut", "dessin.cut_tool", "dessin.cut", "Split",
    "用一条线确定的竖直平面把实体分成多个部分，并封口切面",
    "实体 · 分割平面所依据的线（两点，或点击已有线）")
DESSIN_TT_fillet = _draw_tool_cls(
    "DESSIN_TT_fillet", "dessin.fillet_edge_tool", "dessin.fillet_edge", "Fillet Edge",
    "对实体边做圆角：点边，回车，然后输入半径（↑/↓：段数）",
    "点击或框选（右：内部；左：接触；Ctrl/Cmd：移除）· 回车 · 输入半径，Tab，段数 · 回车确认")
DESSIN_TT_chamfer = _draw_tool_cls(
    "DESSIN_TT_chamfer", "dessin.chamfer_edge_tool", "dessin.chamfer_edge", "Chamfer Edge",
    "对实体边做倒角：点边或框选，回车，然后输入距离",
    "点击或框选（右：内部；左：接触；Ctrl/Cmd：移除）· 回车 · 输入距离 · 回车确认")
DESSIN_TT_chamfer._in_group = True
DESSIN_TT_offset = _draw_tool_cls(
    "DESSIN_TT_offset", "dessin.offset_edge_tool", "dessin.offset_edge", "Offset Edge",
    "边或曲线的平行偏移：点边（或曲线），回车，然后用鼠标选侧并输入距离",
    "点边 / 曲线或框选 · 回车 · 鼠标选侧 · 输入距离 · 点击 / 回车确认")
DESSIN_TT_offset._in_group = True
DESSIN_TT_bool_union = _draw_tool_cls(
    "DESSIN_TT_bool_union", "dessin.bool_union_tool", "dessin.bool_union", "Boolean Union",
    "将多个实体合并为一个：点对象，然后回车",
    "点要合并的对象 · 回车 · D：保留原对象")
DESSIN_TT_bool_difference = _draw_tool_cls(
    "DESSIN_TT_bool_difference", "dessin.bool_difference_tool", "dessin.bool_difference", "Boolean Difference",
    "从一个实体中减去另一个：先点被减对象 + 回车，再点要减去的对象 + 回车",
    "被减对象，回车 · 要减去的对象，回车 · D：保留原对象")
DESSIN_TT_bool_intersection = _draw_tool_cls(
    "DESSIN_TT_bool_intersection", "dessin.bool_intersection_tool", "dessin.bool_intersection", "Boolean Intersection",
    "只保留两组实体的公共体积：第一组 + 回车，再第二组 + 回车",
    "第一组，回车 · 第二组，回车 · D：保留原对象")
DESSIN_TT_bool_split = _draw_tool_cls(
    "DESSIN_TT_bool_split", "dessin.bool_split_tool", "dessin.bool_split", "Boolean Split",
    "用其他实体分割实体（内部与外部）：被分割对象 + 回车，再切割对象 + 回车",
    "被分割对象，回车 · 切割对象，回车")
DESSIN_TT_bool_difference._in_group = True
DESSIN_TT_bool_intersection._in_group = True
DESSIN_TT_bool_split._in_group = True
DESSIN_TT_poly_center = _draw_tool_cls(
    "DESSIN_TT_poly_center", "dessin.poly_center_tool", "dessin.poly_center", "Polygon: Center, Radius",
    "圆内接正多边形：先点中心再点顶点（↑/↓：边数，或输入半径）",
    "中心，再点顶点 · ↑/↓：边数 · 输入半径 + 回车")
DESSIN_TT_poly_circ = _draw_tool_cls(
    "DESSIN_TT_poly_circ", "dessin.poly_circ_tool", "dessin.poly_circ", "Polygon: Circumscribed",
    "圆外切正多边形：先点中心再点边中点（↑/↓：边数）",
    "中心，再点边中点 · ↑/↓：边数 · 输入半径 + 回车")
DESSIN_TT_poly_area = _draw_tool_cls(
    "DESSIN_TT_poly_area", "dessin.poly_area_tool", "dessin.poly_area", "Polygon: Area",
    "按面积绘制正多边形：中心后顶点，或直接输入面积（↑/↓：边数）",
    "中心，再点顶点 · ↑/↓：边数 · 输入面积 + 回车")
DESSIN_TT_poly_edge = _draw_tool_cls(
    "DESSIN_TT_poly_edge", "dessin.poly_edge_tool", "dessin.poly_edge", "Polygon: Edge",
    "由一条边绘制正多边形：两个点（F：另一侧；↑/↓：边数）",
    "边的起点和终点 · F：另一侧 · ↑/↓：边数 · 输入长度 + 回车")
DESSIN_TT_poly_star = _draw_tool_cls(
    "DESSIN_TT_poly_star", "dessin.poly_star_tool", "dessin.poly_star", "Polygon: Star",
    "星形：中心、外半径、内半径（↑/↓：角数）",
    "中心、外半径、内半径 · ↑/↓：角数 · 输入外径，Tab，内径")
for _t in (DESSIN_TT_poly_circ, DESSIN_TT_poly_area, DESSIN_TT_poly_edge, DESSIN_TT_poly_star):
    _t._in_group = True  # même menu déroulant (tête : Polygon: Center, Radius)
DESSIN_TT_cercle = _draw_tool_cls(
    "DESSIN_TT_cercle", "dessin.cercle_tool", "dessin.cercle", "Circle: Center, Radius",
    "用鼠标绘制圆，带捕捉（中心后半径，或输入半径）",
    "中心后半径 · 输入半径 + 回车")
DESSIN_TT_cercle_d = _draw_tool_cls(
    "DESSIN_TT_cercle_d", "dessin.cercle_diametre_tool", "dessin.cercle_diametre", "Circle: Diameter",
    "用鼠标绘制圆：直径两端，带捕捉",
    "直径两端 · 输入直径 + 回车")
DESSIN_TT_cercle_d._in_group = True  # même menu déroulant que le cercle (centre, rayon)
DESSIN_TT_ellipse_c = _draw_tool_cls(
    "DESSIN_TT_ellipse_c", "dessin.ellipse_centre_tool", "dessin.ellipse_centre", "Ellipse: From Center",
    "椭圆：中心、第一轴端点，再第二轴端点",
    "中心、第一轴端点、第二轴端点")
DESSIN_TT_ellipse_d = _draw_tool_cls(
    "DESSIN_TT_ellipse_d", "dessin.ellipse_diametre_tool", "dessin.ellipse_diametre", "Ellipse: Diameter",
    "椭圆：第一轴两端，再第二轴端点",
    "第一轴两端，再第二轴端点")
DESSIN_TT_ellipse_f = _draw_tool_cls(
    "DESSIN_TT_ellipse_f", "dessin.ellipse_foyers_tool", "dessin.ellipse_foyers", "Ellipse: From Foci",
    "椭圆：第一焦点、第二焦点，再椭圆上一点",
    "第一焦点、第二焦点、椭圆上一点")
DESSIN_TT_ellipse_k = _draw_tool_cls(
    "DESSIN_TT_ellipse_k", "dessin.ellipse_coin_tool", "dessin.ellipse_coin", "Ellipse: By Corners",
    "矩形内接椭圆：两个对角点（可输入宽 / Tab / 高）",
    "先点第一个角，再点对角 · 输入宽，Tab，高 + 回车")
for _t in (DESSIN_TT_ellipse_d, DESSIN_TT_ellipse_f, DESSIN_TT_ellipse_k):
    _t._in_group = True  # menu déroulant propre aux ellipses (tête : Ellipse depuis le centre)
DESSIN_TT_arc_cse = _draw_tool_cls(
    "DESSIN_TT_arc_cse", "dessin.arc_cse_tool", "dessin.arc_cse", "Arc: Center, Start, End",
    "绘制圆弧：中心、起点，再终点，带捕捉",
    "中心、起点，再终点")
DESSIN_TT_arc_3pts = _draw_tool_cls(
    "DESSIN_TT_arc_3pts", "dessin.arc_3pts_tool", "dessin.arc_3pts", "Arc: 3 Points",
    "通过三点绘制圆弧，带捕捉",
    "起点、中间点，再终点")
DESSIN_TT_arc_3pts._in_group = True  # même menu déroulant que l'arc (centre, début, fin)

DESSIN_TT_boite = _draw_tool_cls(
    "DESSIN_TT_boite", "dessin.boite_tool", "dessin.boite", "Box",
    "长方体：第一角、对角，再高度（C：从中心；可输入宽 / Tab / 深 / Tab / 高）",
    "第一角、对角、高度 · C：从中心 · 输入宽，Tab，深，Tab，高 + 回车")
DESSIN_TT_cylindre = _draw_tool_cls(
    "DESSIN_TT_cylindre", "dessin.cylindre_tool", "dessin.cylindre", "Cylinder",
    "圆柱：底面中心、半径，再高度",
    "中心、半径、高度 · 输入半径，Tab，高度 + 回车")
DESSIN_TT_cone = _draw_tool_cls(
    "DESSIN_TT_cone", "dessin.cone_tool", "dessin.cone", "Cone",
    "圆锥：底面中心、半径，再顶点高度",
    "中心、半径、高度 · 输入半径，Tab，高度 + 回车")
DESSIN_TT_cone_tronque = _draw_tool_cls(
    "DESSIN_TT_cone_tronque", "dessin.cone_tronque_tool", "dessin.cone_tronque", "Truncated Cone",
    "圆台：底面中心、半径、高度，再顶面半径",
    "中心、半径、高度、顶面半径 · 输入半径，Tab，高度，Tab，顶面半径")
DESSIN_TT_pyramide = _draw_tool_cls(
    "DESSIN_TT_pyramide", "dessin.pyramide_tool", "dessin.pyramide", "Pyramid",
    "棱锥：底面中心、半径、高度（↑/↓：边数）",
    "中心、半径、高度 · ↑/↓：边数")
DESSIN_TT_pyramide_tronquee = _draw_tool_cls(
    "DESSIN_TT_pyramide_tronquee", "dessin.pyramide_tronquee_tool", "dessin.pyramide_tronquee", "Truncated Pyramid",
    "棱台：底面中心、半径、高度，再顶面半径（↑/↓：边数）",
    "中心、半径、高度、顶面半径 · ↑/↓：边数")
DESSIN_TT_tube = _draw_tool_cls(
    "DESSIN_TT_tube", "dessin.tube_tool", "dessin.tube", "Tube",
    "圆管：中心、外半径、内半径，再高度",
    "中心、外半径、内半径、高度 · 输入外径，Tab，内径，Tab，高度")
DESSIN_TT_sphere = _draw_tool_cls(
    "DESSIN_TT_sphere", "dessin.sphere_tool", "dessin.sphere", "Sphere",
    "球体：中心后半径（或输入半径）",
    "中心后半径 · 输入半径 + 回车")
DESSIN_TT_ellipsoide = _draw_tool_cls(
    "DESSIN_TT_ellipsoide", "dessin.ellipsoide_tool", "dessin.ellipsoide", "Ellipsoid",
    "椭球：中心后三个轴的端点",
    "中心、轴 1、轴 2、轴 3（高度）· 输入 a，Tab，b，Tab，c")
DESSIN_TT_sphere_tronquee = _draw_tool_cls(
    "DESSIN_TT_sphere_tronquee", "dessin.sphere_tronquee_tool", "dessin.sphere_tronquee", "Truncated Sphere",
    "平面切割球体：中心、半径，再切割高度",
    "中心、半径、切割高度 · 输入半径，Tab，高度")
DESSIN_TT_tore = _draw_tool_cls(
    "DESSIN_TT_tore", "dessin.tore_tool", "dessin.tore", "Torus",
    "圆环：中心、主半径，再管半径",
    "中心、主半径、管半径 · 输入 R，Tab，r")
# deux menus déroulants : Box (faces planes : Box, Pyramid, Truncated Pyramid) et Cylinder (solides arrondis : Cylinder,
# Cone, Truncated Cone, Tube, Sphere, Ellipsoid, Truncated Sphere, Torus), côte à côte dans la barre
DESSIN_TT_cone._in_group = True
DESSIN_TT_cone_tronque._in_group = True
DESSIN_TT_pyramide._in_group = True
DESSIN_TT_pyramide_tronquee._in_group = True
DESSIN_TT_tube._in_group = True
DESSIN_TT_ellipsoide._in_group = True
DESSIN_TT_sphere._in_group = True          # Sphere et ses variantes : dans le menu déroulant de Cylinder
DESSIN_TT_sphere_tronquee._in_group = True
DESSIN_TT_tore._in_group = True

DESSIN_TT_cotation = _draw_tool_cls(
    "DESSIN_TT_cotation", "dessin.cotation_tool", "dessin.cotation", "Dimension",
    "测量与标注：两点，再定位标注线（D：对齐 / 水平 / 竖直）",
    "两点后定位标注线 · D：对齐 / 水平 / 竖直")


def _cotation_settings(context, layout, tool):
    st = context.scene.dessin
    layout.label(text="Two points, then the dimension line  ·  D: mode  ·  X/Y/Z: axis")
    layout.prop(st, "couleur", text="")
    layout.prop(st, "taille_texte")
    layout.prop(st, "decimales")


DESSIN_TT_cotation.draw_settings = _cotation_settings

DESSIN_TT_cotation_rayon = _draw_tool_cls(
    "DESSIN_TT_cotation_rayon", "dessin.cotation_rayon_tool", "dessin.cotation_rayon", "Radius / Diameter",
    "半径或直径标注：点圆、圆弧或圆角，再定位标注（D：半径 / 直径）",
    "点圆、圆弧或圆角，再定位标注 · D：半径 / 直径")
DESSIN_TT_cotation_rayon.draw_settings = _cotation_settings
DESSIN_TT_cotation_angle = _draw_tool_cls(
    "DESSIN_TT_cotation_angle", "dessin.cotation_angle_tool", "dessin.cotation_angle", "Angular Dimension",
    "角度标注：顶点、两边各一点，再定位圆弧（D：内角 / 反角）",
    "顶点、第一边一点、第二边一点，再定位圆弧 · D：内角 / 反角")
DESSIN_TT_cotation_angle.draw_settings = _cotation_settings
DESSIN_TT_annotation = _draw_tool_cls(
    "DESSIN_TT_annotation", "dessin.annotation_tool", "dessin.annotation", "Annotation (leader)",
    "带引线的文字注释：点要指向的点，点文字位置，输入文字，回车",
    "要指向的点，再点文字位置 · 输入文字 · 回车创建 · Esc 取消")
DESSIN_TT_annotation.draw_settings = _cotation_settings
def _subd_settings(context, layout, tool):
    layout.prop(context.scene.dessin, "subd_faces")
    layout.label(text=getattr(tool, "dessin_hint", "") if hasattr(tool, "dessin_hint") else "")


DESSIN_TT_subd_box = _draw_tool_cls(
    "DESSIN_TT_subd_box", "dessin.subd_box_tool", "dessin.subd_box", "SubD Box",
    "SubD 长方体（类似 SubDBox）：第一角、对角，再高度。在四边控制笼上生成光滑曲面，可在编辑模式修改",
    "第一角、对角、高度 · C：从中心 · SubD 面数：控制笼每边的面数")
DESSIN_TT_subd_sphere = _draw_tool_cls(
    "DESSIN_TT_subd_sphere", "dessin.subd_sphere_tool", "dessin.subd_sphere", "SubD Sphere",
    "SubD 球体（四边形球，类似 SubDSphere）：中心后半径",
    "中心后半径 · SubD 面数：控制笼密度")
DESSIN_TT_subd_cylinder = _draw_tool_cls(
    "DESSIN_TT_subd_cylinder", "dessin.subd_cylinder_tool", "dessin.subd_cylinder", "SubD Cylinder",
    "SubD 圆柱（类似 SubDCylinder）：中心、半径，再高度",
    "中心、半径、高度 · SubD 面数：控制笼密度")
DESSIN_TT_subd_cone = _draw_tool_cls(
    "DESSIN_TT_subd_cone", "dessin.subd_cone_tool", "dessin.subd_cone", "SubD Cone",
    "SubD 圆锥（类似 SubDCone）：中心、半径，再高度",
    "中心、半径、高度 · SubD 面数：控制笼密度")
DESSIN_TT_subd_torus = _draw_tool_cls(
    "DESSIN_TT_subd_torus", "dessin.subd_torus_tool", "dessin.subd_torus", "SubD Torus",
    "SubD 圆环（类似 SubDTorus）：中心、第一半径、第二半径",
    "中心、第一半径、第二半径 · SubD 面数：控制笼密度")
DESSIN_TT_subd_plane = _draw_tool_cls(
    "DESSIN_TT_subd_plane", "dessin.subd_plane_tool", "dessin.subd_plane", "SubD Plane",
    "SubD 平面（类似 SubDPlane）：第一角后对角（四边形网格，尖角）",
    "第一角、对角 · SubD 面数：网格密度")
for _t in (DESSIN_TT_subd_box, DESSIN_TT_subd_sphere, DESSIN_TT_subd_cylinder, DESSIN_TT_subd_cone, DESSIN_TT_subd_torus, DESSIN_TT_subd_plane):
    _t.draw_settings = _subd_settings
for _t in (DESSIN_TT_subd_sphere, DESSIN_TT_subd_cylinder, DESSIN_TT_subd_cone, DESSIN_TT_subd_torus, DESSIN_TT_subd_plane):
    _t._in_group = True          # un seul menu déroulant SubD (tête : SubD Box)
def _subd_cmd_tool(name, action, label, desc, hint, mode, kind, group=False, keymap=None):
    """Outil de la barre pour une commande SubD : on désigne (objets en mode Objet, sommets / arêtes / faces en Édition),
    puis Entrée / Espace / clic droit lance la commande."""
    cls = _draw_tool_cls(name, f"dessin.subdc_{action.lower()}_{'edit' if mode == 'EDIT_MESH' else 'obj'}_tool", "dessin.subd",
                         label, desc, hint, hover=False)
    run = [("dessin.subd", {"type": k, "value": 'PRESS'}, {"properties": [("action", action)]}) for k in ('RET', 'NUMPAD_ENTER', 'SPACE')]
    if keymap is None:
        if mode == 'EDIT_MESH':
            pick = [("dessin.select_loop", {"type": 'LEFTMOUSE', "value": 'DOUBLE_CLICK', "any": True}, None),
                    ("dessin.selection_boite", {"type": 'LEFTMOUSE', "value": 'PRESS', "any": True}, None)]
        else:
            pick = [("dessin.pick_object", {"type": 'LEFTMOUSE', "value": 'PRESS'}, None)]
        keymap = tuple(pick + run + [
            ("dessin.rclick_run", {"type": 'RIGHTMOUSE', "value": 'PRESS'}, {"properties": [("cmd", "subd"), ("action", action)]}),
            ("dessin.tool_exit", {"type": 'ESC', "value": 'PRESS'}, None)])
    cls.bl_keymap = keymap
    cls.bl_context_mode = mode
    cls.dessin_icon = kind
    cls._in_group = group
    return cls


_SUBD_SEL_HINT = "Select edges / faces / points (double-click: loop)  ·  Enter / Space / right click: "
DESSIN_TT_subdc_to_subd = _subd_cmd_tool(
    "DESSIN_TT_subdc_to_subd", 'TO_SUBD', "To SubD", "Turns the selected meshes into SubD, like ToSubD: click the objects (or select them first), then Enter",
    "Click the meshes (or select them first)  ·  Enter / Space: To SubD", 'OBJECT', "subdc_to_subd")
DESSIN_TT_subdc_to_mesh = _subd_cmd_tool(
    "DESSIN_TT_subdc_to_mesh", 'TO_MESH', "SubD to Mesh", "Applies the subdivision of the selected SubD (the smooth surface becomes the mesh): click the objects, then Enter",
    "Click the SubD objects  ·  Enter / Space: apply", 'OBJECT', "subdc_to_mesh", group=True)
DESSIN_TT_subdc_multipipe = _subd_cmd_tool(
    "DESSIN_TT_subdc_multipipe", 'MULTIPIPE', "MultiPipe", "SubD pipes along curves, joined at the nodes, like MultiPipe: click the curves, then Enter",
    "Click the curves  ·  Enter / Space: MultiPipe  ·  radius: SubD panel", 'OBJECT', "subdc_multipipe", group=True)
_SUBD_OBJ_EXTRA = []
_SUBD_EDIT_EXTRA = []
for _mode in ('OBJECT', 'EDIT_MESH'):
    _suf = "" if _mode == 'OBJECT' else "_edit"
    _hint = "Click the SubD objects" if _mode == 'OBJECT' else "Select the parts of the SubD"
    _t = [_subd_cmd_tool(f"DESSIN_TT_subdc_display{_suf}", 'DISPLAY', "Toggle SubD Display",
                         "Smooth / box (control cage) display of the SubD, like ToggleSubDDisplay: Enter to toggle",
                         _hint + "  ·  Enter / Space: smooth / box display", _mode, "subdc_display", group=(_mode == 'OBJECT'))]
    for _ax, _g in (("X", False), ("Y", True), ("Z", True)):
        _t.append(_subd_cmd_tool(f"DESSIN_TT_subdc_sym_{_ax.lower()}{_suf}", f'REFLECT_{_ax}', f"Symmetry {_ax}",
                                 f"Live symmetry across the {_ax} axis of the object (Mirror before the SubD), like Reflect: Enter to toggle",
                                 _hint + f"  ·  Enter / Space: symmetry {_ax} on / off", _mode, f"subdc_sym_{_ax.lower()}", group=_g))
    (_SUBD_OBJ_EXTRA if _mode == 'OBJECT' else _SUBD_EDIT_EXTRA).append(_t)
DESSIN_TT_subdc_insert_edge = _subd_cmd_tool(
    "DESSIN_TT_subdc_insert_edge", 'INSERT_EDGE', "Insert Edge", "Inserts an edge loop, like InsertEdge: hover an edge and click, move to slide it, click to confirm",
    "Hover an edge, click, slide, click  ·  Esc: leave", 'EDIT_MESH', "subdc_insert_edge",
    keymap=(("mesh.loopcut_slide", {"type": 'LEFTMOUSE', "value": 'PRESS'}, None),
            ("dessin.tool_exit", {"type": 'ESC', "value": 'PRESS'}, None)))
_SUBD_EDIT_LIST = [
    [_subd_cmd_tool("DESSIN_TT_subdc_crease", 'CREASE', "Crease", "Sharp crease on the selected edges, like Crease: select the edges, then Enter",
                    _SUBD_SEL_HINT + "crease", 'EDIT_MESH', "subdc_crease"),
     _subd_cmd_tool("DESSIN_TT_subdc_uncrease", 'UNCREASE', "Remove Crease", "Removes the crease from the selected edges, like RemoveCrease: select the edges, then Enter",
                    _SUBD_SEL_HINT + "remove the crease", 'EDIT_MESH', "subdc_uncrease", group=True)],
    [DESSIN_TT_subdc_insert_edge,
     _subd_cmd_tool("DESSIN_TT_subdc_slide", 'SLIDE', "Slide", "Slides the selected edges or points along the surface, like Slide: select, then Enter and move the mouse",
                    _SUBD_SEL_HINT + "slide", 'EDIT_MESH', "subdc_slide", group=True),
     _subd_cmd_tool("DESSIN_TT_subdc_bevel", 'BEVEL', "Bevel", "Bevels the selected edges, like Bevel: select the edges, then Enter and move the mouse",
                    _SUBD_SEL_HINT + "bevel", 'EDIT_MESH', "subdc_bevel", group=True),
     _subd_cmd_tool("DESSIN_TT_subdc_inset", 'INSET', "Inset", "Insets the selected faces (smaller face + ring of faces): select the faces, then Enter and move the mouse",
                    _SUBD_SEL_HINT + "inset", 'EDIT_MESH', "subdc_inset", group=True)],
    [_subd_cmd_tool("DESSIN_TT_subdc_bridge", 'BRIDGE', "Bridge", "Bridges two edge chains with faces, like Bridge: select both chains, then Enter",
                    _SUBD_SEL_HINT + "bridge", 'EDIT_MESH', "subdc_bridge"),
     _subd_cmd_tool("DESSIN_TT_subdc_fill", 'FILL', "Fill", "Fills the selected hole with quads, like Fill: select the border, then Enter",
                    _SUBD_SEL_HINT + "fill", 'EDIT_MESH', "subdc_fill", group=True),
     _subd_cmd_tool("DESSIN_TT_subdc_append", 'APPEND', "Append Face", "Creates a face from the selected points or edges, like Append: select, then Enter",
                    _SUBD_SEL_HINT + "create the face", 'EDIT_MESH', "subdc_append", group=True)],
    [_subd_cmd_tool("DESSIN_TT_subdc_merge_faces", 'MERGE_FACES', "Merge Faces", "Merges the selected faces into one, like MergeFaces: select the faces, then Enter",
                    _SUBD_SEL_HINT + "merge", 'EDIT_MESH', "subdc_merge_faces"),
     _subd_cmd_tool("DESSIN_TT_subdc_extract", 'EXTRACT', "Extract Faces", "Extracts the selected faces into a separate object, like ExtractSubObject: select the faces, then Enter",
                    _SUBD_SEL_HINT + "extract", 'EDIT_MESH', "subdc_extract", group=True),
     _subd_cmd_tool("DESSIN_TT_subdc_weld", 'WELD', "Weld", "Welds the points that are at the same place, like Weld: select, then Enter",
                    _SUBD_SEL_HINT + "weld", 'EDIT_MESH', "subdc_weld", group=True),
     _subd_cmd_tool("DESSIN_TT_subdc_stitch", 'STITCH', "Stitch", "Stitches the selected points / edges onto the last selected, like Stitch: select, then Enter",
                    _SUBD_SEL_HINT + "stitch", 'EDIT_MESH', "subdc_stitch", group=True)],
    [_subd_cmd_tool("DESSIN_TT_subdc_sel_loop", 'SEL_LOOP', "Select Loop", "Selects the loops of the selected edges, like SelLoop: select an edge, then Enter",
                    _SUBD_SEL_HINT + "select the loop", 'EDIT_MESH', "subdc_sel_loop"),
     _subd_cmd_tool("DESSIN_TT_subdc_sel_ring", 'SEL_RING', "Select Ring", "Selects the rings of the selected edges, like SelRing: select an edge, then Enter",
                    _SUBD_SEL_HINT + "select the ring", 'EDIT_MESH', "subdc_sel_ring", group=True)],
] + _SUBD_EDIT_EXTRA
_SUBD_OBJ_LIST = [[DESSIN_TT_subdc_to_subd, DESSIN_TT_subdc_to_mesh, DESSIN_TT_subdc_multipipe]] + _SUBD_OBJ_EXTRA


DESSIN_TT_text = _draw_tool_cls(
    "DESSIN_TT_text", "dessin.text_tool", "dessin.text", "Text",
    "单行文字（类似 TEXT）：插入点，输入文字，回车换行，空行回车结束",
    "插入点 · 输入文字 · 回车换行 · 空行回车结束")
DESSIN_TT_text.draw_settings = _cotation_settings
DESSIN_TT_dist = _draw_tool_cls(
    "DESSIN_TT_dist", "dessin.dist_tool", "dessin.dist", "Distance",
    "类似 DIST：测量两点间的距离、X / Y / Z 增量与角度，不创建对象",
    "第一点、第二点 · 结果显示在命令栏，距离复制到剪贴板")
DESSIN_TT_center_mark = _draw_tool_cls(
    "DESSIN_TT_center_mark", "dessin.center_mark_tool", "dessin.center_mark", "Center Mark",
    "类似 DimCenterMark：点圆、圆弧或椭圆添加中心标记（D：十字 / 中心线）",
    "点圆、圆弧或椭圆 · D：十字 / 中心线")
DESSIN_TT_center_mark.draw_settings = _cotation_settings
DESSIN_TT_cotation_chain = _draw_tool_cls(
    "DESSIN_TT_cotation_chain", "dessin.cotation_chain_tool", "dessin.cotation_chain", "Continue Dimension",
    "链式标注（类似 DimContinue / DimBaseline）：点一个线性标注，再点后续点（D：连续 / 基线）",
    "点线性标注，再点后续点 · D：连续 / 基线 · 回车结束")
DESSIN_TT_cotation_chain.draw_settings = _cotation_settings
DESSIN_TT_cotation_ordinate = _draw_tool_cls(
    "DESSIN_TT_cotation_ordinate", "dessin.cotation_ordinate_tool", "dessin.cotation_ordinate", "Ordinate Dimension",
    "类似 DimOrdinate：基准点，然后对每个特征点取点和引线终点（D：自动 / X / Y）",
    "基点，然后特征点和引线终点 · D：自动 / X / Y · 保持同一基点")
DESSIN_TT_cotation_ordinate.draw_settings = _cotation_settings
DESSIN_TT_cotation_arc = _draw_tool_cls(
    "DESSIN_TT_cotation_arc", "dessin.cotation_arc_tool", "dessin.cotation_arc", "Arc Length Dimension",
    "弧长标注：点圆弧，再定位标注弧",
    "点圆弧，再定位标注弧")
DESSIN_TT_cotation_arc.draw_settings = _cotation_settings
DESSIN_TT_cotation_edit = _draw_tool_cls(
    "DESSIN_TT_cotation_edit", "dessin.cotation_edit_tool", "dessin.cotation_edit", "Move Dimension Line",
    "移动已放置标注的尺寸线：点标注，再点新位置",
    "点标注，再点新位置")
DESSIN_TT_cotation_edit.draw_settings = _cotation_settings
for _t in (DESSIN_TT_cotation_chain, DESSIN_TT_cotation_ordinate, DESSIN_TT_cotation_arc):
    _t._in_group = True       # menu déroulant de Dimension

DESSIN_TT_id_point = _draw_tool_cls(
    "DESSIN_TT_id_point", "dessin.id_point_tool", "dessin.id_point", "ID Point",
    "类似 ID：点一个点读取其 X、Y、Z 坐标，不创建对象",
    "点一个点（支持捕捉）· 坐标显示在命令栏并复制到剪贴板")
DESSIN_TT_mesure_aire = _draw_tool_cls(
    "DESSIN_TT_mesure_aire", "dessin.mesure_aire_tool", "dessin.mesure_aire", "Area / Perimeter",
    "快速测量：点轮廓各角点（回车或点第一点闭合）。D：内部（在闭合区域内点击），然后选择。不创建对象",
    "点各角点，回车闭合 · D：内部（在闭合区域点击）、选择 · 结果复制到剪贴板")

DESSIN_TT_echelle_2d = _draw_tool_cls(
    "DESSIN_TT_echelle_2d", "dessin.echelle_2d_tool", "dessin.echelle_2d", "Scale 2D",
    "仅在构造平面内缩放所选对象（类似 Scale2D）：基点、两个参考点或输入比例",
    "先选对象 · 基点、参考点或输入比例 + 回车 · C：复制 · R：参考 / 自由参考")
DESSIN_TT_echelle_2d._in_group = True
DESSIN_TT_echelle_1d = _draw_tool_cls(
    "DESSIN_TT_echelle_1d", "dessin.echelle_1d_tool", "dessin.echelle_1d", "Scale 1D",
    "仅沿一个方向缩放所选对象，即基点到参考点方向（类似 Scale1D）",
    "先选对象 · 基点、参考点或输入比例 + 回车 · C：复制 · R：参考 / 自由参考")
DESSIN_TT_echelle_1d._in_group = True
DESSIN_TT_echelle_taille = _draw_tool_cls(
    "DESSIN_TT_echelle_taille", "dessin.echelle_taille_tool", "dessin.echelle_taille", "Scale to Size",
    "按精确总尺寸（包围盒）缩放：点击，然后输入最终 X、Y、Z 尺寸",
    "先选对象 · 在视口中点击 · 输入最终尺寸 · 保持比例：一个值驱动其他值",
    hover=False)
DESSIN_TT_echelle_taille._in_group = True
DESSIN_TT_curve_cp = _draw_tool_cls(
    "DESSIN_TT_curve_cp", "dessin.curve_cp_tool", "dessin.curve_cp", "Control Point Curve",
    "由控制点绘制曲线，带捕捉（D：阶数；点第一点闭合；回车结束）",
    "点控制点 · D：阶数 3 / 2 / 5 · 点第一点：闭合 · 回车：结束 · 退格：撤销上一点")


DESSIN_TT_curve_interp = _draw_tool_cls(
    "DESSIN_TT_curve_interp", "dessin.curve_interp_tool", "dessin.curve_interp", "Interpolate Curve",
    "经过每个点击点的光滑曲线，带捕捉",
    "点曲线必须经过的点 · 点第一点：闭合 · 回车：结束 · 退格：撤销上一点")
DESSIN_TT_sketch = _draw_tool_cls(
    "DESSIN_TT_sketch", "dessin.sketch_tool", "dessin.sketch", "Sketch",
    "手绘：按下、拖动、松开，笔画变成光滑曲线",
    "按住拖动：绘制 · 松开：结束笔画（拖回起点可闭合）· Esc：退出")
DESSIN_TT_srf_corners = _draw_tool_cls(
    "DESSIN_TT_srf_corners", "dessin.srf_corners_tool", "dessin.srf_corners", "Surface from Corner Points",
    "由 3 或 4 个角点生成曲面，带捕捉（第 4 次点击完成，第 3 点后回车为三角形）",
    "点 3 或 4 个角点 · 第 4 次点击：完成 · 第 3 点后回车：三角形 · 退格：撤销上一点")
DESSIN_TT_pen = _draw_tool_cls(
    "DESSIN_TT_pen", "dessin.pen_tool", "dessin.pen", "Pen",
    "带锚点和控制柄的贝塞尔曲线：点击=角点，点击拖动=光滑点（拖动时 Alt：断开控制柄）",
    "点击：角点 · 点击拖动：光滑点 · Alt：断开控制柄 · 点第一点：闭合 · 回车：结束 · 退格：撤销上一点")
DESSIN_TT_point = _draw_tool_cls(
    "DESSIN_TT_point", "dessin.point_tool", "dessin.point", "Point",
    "放置点（空物体），带捕捉",
    "点击放置点 · 回车 / Esc：结束")


DESSIN_TT_trim = _draw_tool_cls(
    "DESSIN_TT_trim", "dessin.trim_tool", "dessin.trim", "Trim",
    "修剪曲线、轮廓和曲面：所选对象为切割曲线（未选：全部），点要移除的部分，或拖出围栏线跨过多段（F：围栏，C：交叉框；曲面：轮廓沿视图投影）",
    "先选切割曲线（不选：全部）· 点要移除的部分，或拖围栏线（F）/ 交叉框（C）移除多段 · Esc / Enter / Space：退出",
    hover=False)
# Entrée / Espace (comme Rhino et AutoCAD) terminent Trim : l'outil repasse à Select. Sans Espace ici, Espace ouvrait la ligne
# de commande, qui relançait la dernière commande (Trim) : le clic suivant coupait encore.
DESSIN_TT_trim.bl_keymap += (("dessin.tool_exit", {"type": 'RET', "value": 'PRESS'}, None),
                             ("dessin.tool_exit", {"type": 'NUMPAD_ENTER', "value": 'PRESS'}, None),
                             ("dessin.tool_exit", {"type": 'SPACE', "value": 'PRESS'}, None),
                             ("dessin.trim_mode", {"type": 'F', "value": 'PRESS'}, {"properties": [("mode", 'FENCE')]}),
                             ("dessin.trim_mode", {"type": 'C', "value": 'PRESS'}, {"properties": [("mode", 'CROSSING')]}))


def _trim_tool_settings(context, layout, tool):
    layout.prop(context.scene.dessin, "trim_mode", expand=True)
    layout.label(text="F: fence line  ·  C: crossing box  ·  click a part to trim it")


DESSIN_TT_trim.draw_settings = _trim_tool_settings
PICK_RUN_TOOLS = set()        # outils « désigner puis Entrée » : ils rendent la main à Select une fois la commande lancée


def _pick_then_run_tool(name, idname, op, label, desc, hint):
    """Outil « on désigne les objets (clics), puis Entrée / Espace » : Join, Explode."""
    cls = _draw_tool_cls(name, idname, op, label, desc, hint, hover=False)
    cmd = {"properties": [("cmd", op.split(".", 1)[1])]}
    # Entrée / Espace / clic droit lancent la commande puis rendent la main à Select (issue #42) : l'outil ne reste pas armé,
    # sinon le clic droit suivant relançait la commande au lieu d'ouvrir le menu contextuel
    cls.bl_keymap = (("dessin.pick_object", {"type": 'LEFTMOUSE', "value": 'PRESS'}, None),
                     ("dessin.pick_run", {"type": 'RET', "value": 'PRESS'}, cmd),
                     ("dessin.pick_run", {"type": 'NUMPAD_ENTER', "value": 'PRESS'}, cmd),
                     ("dessin.pick_run", {"type": 'SPACE', "value": 'PRESS'}, cmd),
                     ("dessin.rclick_run", {"type": 'RIGHTMOUSE', "value": 'PRESS'}, cmd),
                     ("dessin.tool_exit", {"type": 'ESC', "value": 'PRESS'}, None))
    PICK_RUN_TOOLS.add(idname)
    return cls


DESSIN_TT_join = _pick_then_run_tool(
    "DESSIN_TT_join", "dessin.join_tool", "dessin.join", "Join",
    "将曲线首尾相接，或将曲面 / 轮廓合并为一个对象：点对象（或先选好），再按回车 / 空格",
    "将曲线首尾相接，或将曲面 / 轮廓合并为一个对象：点对象（或先选好），再按回车 / 空格")
DESSIN_TT_explode = _pick_then_run_tool(
    "DESSIN_TT_explode", "dessin.explode_tool", "dessin.explode", "Explode",
    "把多段线炸开为线段、曲线炸开为各段、网格炸开为面：点对象（或先选好），再按回车 / 空格",
    "点要炸开的对象（或先选好）· 回车 / 空格：炸开 · Esc：退出")
DESSIN_TT_align = _pick_then_run_tool(
    "DESSIN_TT_align", "dessin.align_tool", "dessin.align", "Align",
    "按包围盒对齐对象（左 / 中 / 右、前 / 后、底 / 顶）：点对象，然后回车",
    "点要对齐的对象 · 回车 / 空格：选项 · Esc：退出")
DESSIN_TT_make2d = _pick_then_run_tool(
    "DESSIN_TT_make2d", "dessin.make2d_tool", "dessin.make2d", "Make 2D",
    "从命名视图或按第三 / 第一角投影生成所选对象的 2D 图（可见线与隐藏线）：点对象，然后回车",
    "点要生成 2D 图的对象 · 回车 / 空格：选项 · Esc：退出")
DESSIN_TT_revolve = _draw_tool_cls(
    "DESSIN_TT_revolve", "dessin.revolve_tool", "dessin.revolve", "Revolve",
    "绕轴旋转曲线：选曲线，回车，指定轴的两点，再回车旋转 360° 或输入角度（C：封盖，D：删除输入）",
    "选曲线，回车 · 轴起点、轴终点 · 回车：360° 或输入角度 · C：封盖 · D：删除输入")
DESSIN_TT_subd_loft = _pick_then_run_tool(
    "DESSIN_TT_subd_loft", "dessin.subd_loft_tool", "dessin.subd_loft", "SubD Loft",
    "通过曲线的 SubD（类似 SubDLoft）：按顺序点曲线，然后回车（选项：闭合、经过曲线、点、封盖）",
    "按顺序点曲线 · 回车 / 空格：SubD 放样选项 · Esc：退出")
DESSIN_TT_subd_sweep1 = _pick_then_run_tool(
    "DESSIN_TT_subd_sweep1", "dessin.subd_sweep1_tool", "dessin.subd_sweep1", "SubD Sweep 1",
    "沿一条轨道扫掠的 SubD（类似 SubDSweep1）：先点轨道，再点截面，然后回车",
    "先点轨道，再点截面 · 回车 / 空格：选项 · Esc：退出")
DESSIN_TT_subd_sweep2 = _pick_then_run_tool(
    "DESSIN_TT_subd_sweep2", "dessin.subd_sweep2_tool", "dessin.subd_sweep2", "SubD Sweep 2",
    "沿两条轨道扫掠的 SubD（类似 SubDSweep2）：点两条轨道，再点截面，然后回车",
    "点两条轨道，再点截面 · 回车 / 空格：选项 · Esc：退出")
DESSIN_TT_subd_revolve = _draw_tool_cls(
    "DESSIN_TT_subd_revolve", "dessin.subd_revolve_tool", "dessin.subd_revolve", "SubD Revolve",
    "绕轴旋转的 SubD：选曲线，回车，指定轴的两点，再回车旋转 360° 或输入角度（C：封盖，D：删除输入）",
    "选曲线，回车 · 轴起点、轴终点 · 回车：360° 或输入角度 · C：封盖 · D：删除输入")
for _t, _k in ((DESSIN_TT_subd_loft, "subdc_loft"), (DESSIN_TT_subd_sweep1, "subdc_sweep1"), (DESSIN_TT_subd_sweep2, "subdc_sweep2"),
               (DESSIN_TT_subd_revolve, "subdc_revolve")):
    _t.dessin_icon = _k
    _t._in_group = _t is not DESSIN_TT_subd_loft
_SUBD_OBJ_LIST.insert(1, [DESSIN_TT_subd_loft, DESSIN_TT_subd_sweep1, DESSIN_TT_subd_sweep2, DESSIN_TT_subd_revolve])   # barre : SubD Box | To SubD, puis SubD Loft | Symmetry
DESSIN_TT_loft = _pick_then_run_tool(
    "DESSIN_TT_loft", "dessin.loft_tool", "dessin.loft", "Loft",
    "通过曲线生成曲面：按顺序点曲线，然后回车（选项：闭合、直纹 / 光滑、封盖）",
    "按顺序点曲线 · 回车 / 空格：放样选项 · Esc：退出")
DESSIN_TT_sweep1 = _pick_then_run_tool(
    "DESSIN_TT_sweep1", "dessin.sweep1_tool", "dessin.sweep1", "Sweep 1 Rail",
    "沿一条轨道扫掠截面：先点轨道，再点截面，然后回车",
    "先点轨道，再点截面 · 回车 / 空格：扫掠选项 · Esc：退出")
DESSIN_TT_extrude_path = _pick_then_run_tool(
    "DESSIN_TT_extrude_path", "dessin.extrude_path_tool", "dessin.extrude_path", "Extrude Along Curve",
    "沿路径曲线挤出轮廓并保持方向：先点路径，再点轮廓，然后回车",
    "先点路径，再点轮廓 · 回车 / 空格：选项 · Esc：退出")
DESSIN_TT_sweep2 = _pick_then_run_tool(
    "DESSIN_TT_sweep2", "dessin.sweep2_tool", "dessin.sweep2", "Sweep 2 Rails",
    "在两条轨道之间扫掠截面：先点两条轨道，再点截面，然后回车",
    "先点两条轨道，再点截面 · 回车 / 空格：扫掠选项 · Esc：退出")
def _hatch_settings(context, layout, tool):
    st = context.scene.dessin
    # hachures sélectionnées (celle qu'on vient de faire, ou une cliquée) : le motif choisi ici les change tout de suite
    try:
        from .hatch import is_hatch
        ob = context.active_object
        hs = [o for o in context.selected_objects if is_hatch(o)] if context.mode == 'OBJECT' else []
    except (AttributeError, ReferenceError):
        hs = []
    if hs:
        src = ob if ob in hs else hs[0]
        pg = src.dessin_hatch
        layout.label(text=f"Selected hatch{'es' if len(hs) > 1 else ''}:", icon='MOD_LATTICE')
        layout.template_icon_view(pg, "pattern", show_labels=True, scale=1.0, scale_popup=4.0)
        layout.prop(pg, "pattern", text="")
        layout.prop(pg, "scale")
        layout.prop(pg, "rotation")
        return
    layout.template_icon_view(st, "hatch_pattern", show_labels=True, scale=1.0, scale_popup=4.0)
    layout.prop(st, "hatch_pattern", text="")
    layout.prop(st, "hatch_scale")
    layout.prop(st, "hatch_rotation")
    layout.prop(st, "hatch_spacing")
    layout.prop(st, "hatch_boundary")


DESSIN_TT_hatch = _pick_then_run_tool(
    "DESSIN_TT_hatch", "dessin.hatch_tool", "dessin.hatch", "Hatch",
    "类似 Hatch：用图案填充闭合平面曲线（内部曲线成为孔）：点曲线，然后回车 / 空格",
    "点要填充的闭合曲线（或先选好）· 回车 / 空格：创建 · Esc：退出")
DESSIN_TT_hatch.draw_settings = _hatch_settings
DESSIN_TT_hatch_region = _draw_tool_cls(
    "DESSIN_TT_hatch_region", "dessin.hatch_region_tool", "dessin.hatch_region", "Hatch Region",
    "通过拾取点填充：在曲线围成的闭合区域内点击（内部曲线成为孔）",
    "在闭合区域内点击 · D：下一个图案 · Esc：退出")
DESSIN_TT_hatch_region.draw_settings = _hatch_settings
DESSIN_TT_hatch_region._in_group = True     # menu déroulant de Hatch
DESSIN_TT_boundary = _draw_tool_cls(
    "DESSIN_TT_boundary", "dessin.boundary_tool", "dessin.boundary", "Boundary",
    "类似 BOUNDARY：在曲线或相交线围成的区域内点击，创建围绕它的闭合多段线（以及内部岛屿）",
    "在闭合区域内点击 · D：含 / 不含岛屿 · Esc：退出")
DESSIN_TT_boundary.dessin_icon = "boundary"
DESSIN_TT_break = _draw_tool_cls(
    "DESSIN_TT_break", "dessin.break_crv_tool", "dessin.break_crv", "Break",
    "类似 BREAK：在第一个打断点点击曲线，再点第二点，两点之间的部分被移除。D：于点（把曲线一分为二但不留缺口）",
    "在第一个打断点点击曲线，再点第二点 · 回车：在第一个点打断 · D：于点 · Esc：退出")
DESSIN_TT_break.dessin_icon = "break"
DESSIN_TT_match_props = _draw_tool_cls(
    "DESSIN_TT_match_props", "dessin.match_props_tool", "dessin.match_props", "Match Properties",
    "类似 MATCHPROP：点源对象，再点要继承其图层、颜色、线型、打印线宽、材质等的对象",
    "点源对象，再点要修改的对象 · 回车 / Esc：完成", hover=False)
DESSIN_TT_match_props.dessin_icon = "match_props"


def _match_settings(context, layout, tool):
    from .drafting import draw_match_settings
    draw_match_settings(layout, context.scene.dessin)


DESSIN_TT_match_props.draw_settings = _match_settings

DESSIN_TT_network_srf = _pick_then_run_tool(
    "DESSIN_TT_network_srf", "dessin.network_srf_tool", "dessin.network_srf", "Network Surface",
    "类似 NetworkSrf：通过两个方向相交的曲线网络（至少 2+2）生成曲面：点曲线，然后回车 / 空格",
    "点两个方向的曲线（或先选好）· 回车 / 空格：创建 · Esc：退出")
DESSIN_TT_fillet_srf = _draw_tool_cls(
    "DESSIN_TT_fillet_srf", "dessin.fillet_srf_tool", "dessin.fillet_srf", "Fillet Surface",
    "类似 FilletSrf：在要保留的一侧点击两个相交曲面，它们会被修剪并以恒定半径圆角连接",
    "在要保留的一侧先点第一个曲面，再点第二个 · 第二次点击前输入半径")
DESSIN_TT_chamfer_srf = _draw_tool_cls(
    "DESSIN_TT_chamfer_srf", "dessin.chamfer_srf_tool", "dessin.chamfer_srf", "Chamfer Surface",
    "类似 ChamferSrf：在要保留的一侧点击两个相交曲面，它们会被修剪并以倒角连接",
    "在要保留的一侧先点第一个曲面，再点第二个 · 第二次点击前输入距离")
DESSIN_TT_chamfer_srf._in_group = True       # menu déroulant de Fillet Surface
DESSIN_TT_extend_srf = _draw_tool_cls(
    "DESSIN_TT_extend_srf", "dessin.extend_srf_tool", "dessin.extend_srf", "Extend Surface",
    "类似 ExtendSrf：点曲面的自由边，然后输入延伸长度",
    "点自由边，然后输入长度（鼠标或输入，回车）")
DESSIN_TT_split_iso = _draw_tool_cls(
    "DESSIN_TT_split_iso", "dessin.split_iso_tool", "dessin.split_iso", "Split at Isocurve",
    "沿光标下的等参线分割由四边面构成的曲面（D：另一方向）",
    "悬停曲面：等参线高亮 · D：另一方向 · 点击：分割")
DESSIN_TT_rebuild_crv = _pick_then_run_tool(
    "DESSIN_TT_rebuild_crv", "dessin.rebuild_crv_tool", "dessin.rebuild_crv", "Rebuild Curve",
    "类似 Rebuild：以指定点数和阶数把曲线重建为光滑 NURBS：点曲线，然后回车 / 空格",
    "点曲线（或先选好）· 回车 / 空格：选项 · Esc：退出")
DESSIN_TT_simplify_crv = _pick_then_run_tool(
    "DESSIN_TT_simplify_crv", "dessin.simplify_crv_tool", "dessin.simplify_crv", "Simplify Curve",
    "类似 SimplifyCrv：删除在容差内不影响形状的多余点：点曲线，然后回车 / 空格",
    "点曲线（或先选好）· 回车 / 空格：选项 · Esc：退出")
DESSIN_TT_change_degree = _pick_then_run_tool(
    "DESSIN_TT_change_degree", "dessin.change_degree_tool", "dessin.change_degree", "Change Degree",
    "类似 ChangeDegree：设置曲线阶数（1：多段线，2–5：光滑）：点曲线，然后回车 / 空格",
    "点曲线（或先选好）· 回车 / 空格：选项 · Esc：退出")
DESSIN_TT_insert_point = _draw_tool_cls(
    "DESSIN_TT_insert_point", "dessin.insert_point_tool", "dessin.insert_point", "Insert Control Point",
    "在曲线上点击以添加控制点（多段线和贝塞尔曲线保持形状）",
    "在曲线上要加点处点击")
DESSIN_TT_remove_point = _draw_tool_cls(
    "DESSIN_TT_remove_point", "dessin.remove_point_tool", "dessin.remove_point", "Remove Control Point",
    "在曲线控制点附近点击以删除该点",
    "点击控制点将其移除")
DESSIN_TT_match_crv = _draw_tool_cls(
    "DESSIN_TT_match_crv", "dessin.match_crv_tool", "dessin.match_crv", "Match Curve",
    "类似 MatchCrv：在要修改曲线的端点附近点击，再在要对齐曲线的端点附近点击（D：相切 / 位置）",
    "要修改曲线的端点，再点要对齐曲线的端点 · D：相切 / 位置")
DESSIN_TT_blend_crv = _draw_tool_cls(
    "DESSIN_TT_blend_crv", "dessin.blend_crv_tool", "dessin.blend_crv", "Blend Curve",
    "类似 BlendCrv：在一条曲线端点附近点击，再在另一条曲线端点附近点击，用光滑曲线连接",
    "第一条曲线的端点，再点第二条曲线的端点")
for _t in (DESSIN_TT_simplify_crv, DESSIN_TT_change_degree, DESSIN_TT_remove_point):
    _t._in_group = True       # Rebuild / Simplify / Change Degree, et Insert / Remove Point : menus déroulants
DESSIN_TT_block = _draw_tool_cls(
    "DESSIN_TT_block", "dessin.block_tool", "dessin.block", "Block",
    "类似 Block：选择对象后点基点；它们成为一个块，所有副本一起更新",
    "先选对象，再点基点")
DESSIN_TT_block_insert = _draw_tool_cls(
    "DESSIN_TT_block_insert", "dessin.block_insert_tool", "dessin.block_insert", "Insert Block",
    "类似 Insert：点所选块的插入点（D：下一个块）",
    "点插入点 · D：下一个块 · Esc：退出")
DESSIN_TT_block_insert._in_group = True       # menu déroulant de Block


def _block_settings(context, layout, tool):
    st = context.scene.dessin
    layout.prop(st, "block_insert", text="")
    layout.prop(st, "block_scale")
    layout.prop(st, "block_rotation")


DESSIN_TT_block_insert.draw_settings = _block_settings
DESSIN_TT_untrim = _draw_tool_cls(
    "DESSIN_TT_untrim", "dessin.untrim_tool", "dessin.untrim", "Untrim",
    "类似 Untrim：点被修剪曲面的边；孔洞消失，外边恢复修剪前的形状（D：所有边）",
    "点被修剪的边 · D：此边 / 所有边")
DESSIN_TT_untrim_holes = _draw_tool_cls(
    "DESSIN_TT_untrim_holes", "dessin.untrim_holes_tool", "dessin.untrim_holes", "Untrim Holes",
    "类似 UntrimHoles：点曲面上孔洞的边将其填充（D：该曲面的所有孔）",
    "点孔洞的边 · D：此孔 / 所有孔")
DESSIN_TT_untrim_holes._in_group = True       # menu déroulant de Untrim
DESSIN_TT_planar_srf = _pick_then_run_tool(
    "DESSIN_TT_planar_srf", "dessin.planar_srf_tool", "dessin.planar_srf", "Planar Surface",
    "由闭合平面曲线生成平面曲面（内部曲线成为孔）：点曲线，然后回车 / 空格",
    "点闭合平面曲线（或先选好）· 回车 / 空格：创建 · Esc：退出")
DESSIN_TT_edge_srf = _pick_then_run_tool(
    "DESSIN_TT_edge_srf", "dessin.edge_srf_tool", "dessin.edge_srf", "Edge Surface",
    "由 2、3 或 4 条边生成曲面，类似 Rhino 的 EdgeSrf：点曲线或曲面边；第 4 条边后自动生成，或在第 2、3 条后按回车 / 空格",
    "点 2、3 或 4 条曲线或曲面边 · 回车 / 空格：创建 · C：整条边界 · 退格：撤销 · Esc：退出")
DESSIN_TT_edge_srf.bl_keymap = (("dessin.edge_srf", {"type": 'LEFTMOUSE', "value": 'PRESS'}, None),
                                ("dessin.edge_srf", {"type": 'MOUSEMOVE', "value": 'ANY'}, None),
                                ("dessin.tool_exit", {"type": 'ESC', "value": 'PRESS'}, None))
DESSIN_TT_thicken = _pick_then_run_tool(
    "DESSIN_TT_thicken", "dessin.thicken_tool", "dessin.thicken", "Thicken",
    "为曲面增加厚度生成实体：点曲面，回车 / 空格，然后设置厚度和方向",
    "点要加厚的曲面（或先选好）· 回车 / 空格：选项 · Esc：退出")
DESSIN_TT_split_face = _pick_then_run_tool(
    "DESSIN_TT_split_face", "dessin.split_face_tool", "dessin.split_face", "Split Face",
    "按当前视图方向，沿曲面上绘制的曲线或多段线分割曲面：点曲面和曲线，然后回车 / 空格",
    "点曲面，再点其上的曲线（从面上方查看）· 回车 / 空格：分割 · Esc：退出")
DESSIN_TT_project_curve = _pick_then_run_tool(
    "DESSIN_TT_project_curve", "dessin.project_curve_tool", "dessin.project_curve", "Project Curve",
    "将曲线投影到曲面上：点击曲线，然后点击目标表面，最后按回车 / 空格",
    "点曲线，再点要投影到的曲面 · 回车 / 空格：投影 · Esc：退出")
DESSIN_TT_divide = _pick_then_run_tool(
    "DESSIN_TT_divide", "dessin.divide_tool", "dessin.divide", "Divide",
    "沿曲线或轮廓按固定间隔放置点：点曲线（或先选好），然后回车 / 空格",
    "点要等分的曲线（或先选好）· 回车 / 空格：实时预览，滚轮或输入段数 · Esc：退出")
DESSIN_TT_overkill = _pick_then_run_tool(
    "DESSIN_TT_overkill", "dessin.overkill_tool", "dessin.overkill", "Overkill",
    "清理曲线、轮廓和网格：合并重复点、删除重复边、共线点和相同对象：点对象，然后回车 / 空格",
    "点要清理的对象（或先选好）· 回车 / 空格：容差和选项 · Esc：退出")
DESSIN_TT_fillet_c = _pick_then_run_tool(
    "DESSIN_TT_fillet_c", "dessin.fillet_curve_tool", "dessin.fillet_curve", "Fillet Curve",
    "用圆弧给多段线倒圆角，或把两条线以圆角连接：点曲线（或先选好），然后回车 / 空格",
    "点多段线（或两条线）· 回车 / 空格：实时预览，滚轮或输入半径 · 回车 / 点击：确认 · Esc：退出")
DESSIN_TT_chamfer_c = _pick_then_run_tool(
    "DESSIN_TT_chamfer_c", "dessin.chamfer_curve_tool", "dessin.chamfer_curve", "Chamfer Curve",
    "按距离切掉多段线的角，或把两条线以倒角连接：点曲线（或先选好），然后回车 / 空格",
    "点多段线（或两条线）· 回车 / 空格：实时预览，滚轮或输入距离 · 回车 / 点击：确认 · Esc：退出")
DESSIN_TT_clip_plane = _draw_tool_cls(
    "DESSIN_TT_clip_plane", "dessin.clip_plane_tool", "dessin.clip_plane", "Clipping Plane",
    "绘制裁剪平面：视图会隐藏箭头一侧的内容（用 Gizmo 移动，在 Wanderer 面板中翻转 / 关闭）",
    "第一角后对角（在当前视图平面内）· 箭头指向被隐藏的一侧 · C：从中心")
DESSIN_TT_stretch = _draw_tool_cls(
    "DESSIN_TT_stretch", "dessin.stretch_tool", "dessin.stretch", "Stretch",
    "拉伸交叉窗口内的点：窗口两角、基点、目标点（Shift：正交，或输入距离）",
    "交叉窗口的两个角 · 基点、目标点 · Shift：正交 · 输入距离 + 回车")
DESSIN_TT_xline = _draw_tool_cls(
    "DESSIN_TT_xline", "dessin.xline_tool", "dessin.xline", "Construction Line",
    "超长构造线：经过的一点，再点第二点确定方向（Shift：正交，或输入角度）",
    "点，然后方向 · Shift：正交 · 输入角度（度）+ 回车")
DESSIN_TT_patch = _pick_then_run_tool(
    "DESSIN_TT_patch", "dessin.patch_tool", "dessin.patch", "Patch",
    "用光滑曲面填充闭合轮廓：点闭合曲线（或带孔的曲面），然后回车 / 空格",
    "点闭合曲线（或带孔的曲面）· 回车 / 空格：补面 · Esc：退出")
DESSIN_TT_cap = _pick_then_run_tool(
    "DESSIN_TT_cap", "dessin.cap_tool", "dessin.cap", "Cap",
    "封闭曲面的开口端使其成为实体：点对象（或先选好），回车 / 空格",
    "点要封盖的开放曲面（或先选好）· 回车 / 空格：封盖 · Esc：退出")
DESSIN_TT_blend_srf = _pick_then_run_tool(
    "DESSIN_TT_blend_srf", "dessin.blend_srf_tool", "dessin.blend_srf", "Blend Surface",
    "在两个曲面或曲线的相对边之间生成光滑曲面：点两个对象，然后回车 / 空格",
    "点两个曲面（或曲线）· 回车 / 空格：混接选项 · Esc：退出")
DESSIN_TT_blend_srf.bl_description = ("在两条开放边之间生成光滑曲面：点第一条边（边界的一侧；C：整条边界），回车，点第二条边，回车，然后在面板中调整连续性和张力")
DESSIN_TT_blend_srf.dessin_hint = "Click the first edge, Enter  ·  click the second edge, Enter  ·  C: whole border  ·  Esc: leave"
DESSIN_TT_blend_srf.bl_keymap = (("dessin.blend_srf", {"type": 'LEFTMOUSE', "value": 'PRESS'}, None),
                                 ("dessin.blend_srf", {"type": 'MOUSEMOVE', "value": 'ANY'}, None),
                                 ("dessin.tool_exit", {"type": 'ESC', "value": 'PRESS'}, None))
DESSIN_TT_match_srf = _pick_then_run_tool(
    "DESSIN_TT_match_srf", "dessin.match_srf_tool", "dessin.match_srf", "Match Surface",
    "将先点曲面的边移动到第二个曲面的相对边上：点要修改的曲面，再点目标，然后回车 / 空格",
    "点要修改的曲面，再点目标 · 回车 / 空格：匹配 · Esc：退出")
DESSIN_TT_rail_revolve = _pick_then_run_tool(
    "DESSIN_TT_rail_revolve", "dessin.rail_revolve_tool", "dessin.rail_revolve", "Rail Revolve",
    "绕轴旋转轮廓，由轨道曲线控制半径：点轮廓，再点轨道（然后轴直线），然后回车 / 空格",
    "点轮廓，再点轨道（可选：轴线）· 回车 / 空格：选项 · Esc：退出")
DESSIN_TT_shell = _pick_then_run_tool(
    "DESSIN_TT_shell", "dessin.shell_tool", "dessin.shell", "Shell",
    "挖空实体并保留壁厚：点实体，回车 / 空格，然后设置壁厚和要移除的面",
    "点要挖空的实体（或先选好）· 回车 / 空格：选项 · Esc：退出")
DESSIN_TT_light_point = _draw_tool_cls(
    "DESSIN_TT_light_point", "dessin.light_point_tool", "dessin.light_point", "Point Light",
    "放置点光源：点其位置，然后拖动设置半径（或输入半径）",
    "位置 · 拖动或输入半径，回车")
DESSIN_TT_light_spot = _draw_tool_cls(
    "DESSIN_TT_light_spot", "dessin.light_spot_tool", "dessin.light_spot", "Spot Light",
    "放置聚光灯：位置、目标点，然后目标处光锥半径",
    "位置 · 目标 · 光锥半径（拖动或输入），回车")
DESSIN_TT_light_spot._in_group = True
DESSIN_TT_light_sun = _draw_tool_cls(
    "DESSIN_TT_light_sun", "dessin.light_sun_tool", "dessin.light_sun", "Sun Light",
    "放置太阳光：位置，然后瞄准点",
    "位置 · 目标点（光照方向）")
DESSIN_TT_light_sun._in_group = True
DESSIN_TT_light_area = _draw_tool_cls(
    "DESSIN_TT_light_area", "dessin.light_area_tool", "dessin.light_area", "Area Light",
    "放置矩形区域光：两个角（C：从中心，F：翻转方向，可输入宽 / Tab / 高）",
    "两个角 · Shift：正方形 · C：从中心 · F：翻转方向 · 输入宽，Tab，高 + 回车")
DESSIN_TT_light_area._in_group = True
DESSIN_TT_camera = _draw_tool_cls(
    "DESSIN_TT_camera", "dessin.camera_tool", "dessin.camera_add", "Camera",
    "放置相机（50 mm，与 Blender 自带一致）：第一次点击定位，第二次点击按 90° 步进瞄准（Shift：自由瞄准）",
    "第一次点击：相机 · 第二次点击：方向（90° 步进）· Shift：自由瞄准")
DESSIN_TT_camera_target = _draw_tool_cls(
    "DESSIN_TT_camera_target", "dessin.camera_target_tool", "dessin.camera_target", "Camera with Target",
    "放置相机（50 mm）：第一次点击放置相机，第二次点击放置空物体（Track To），移动空物体可重新瞄准",
    "第一次点击：相机 · 第二次点击：目标空物体")
DESSIN_TT_camera_target._in_group = True
DESSIN_TT_offset_surface = _draw_tool_cls(
    "DESSIN_TT_offset_surface", "dessin.offset_surface_tool", "dessin.offset_surface", "Offset Surface",
    "沿法线偏移曲面或对象：选择（或点击）它，点箭头翻转方向，输入距离，回车 / 空格确认",
    "选择或点击曲面 · 箭头：点击翻转 · 输入距离 · S：实体 · X：删除输入 · 回车 / 空格：确认",
    hover=False)


def _offset_surface_settings(context, layout, tool):
    st = context.scene.dessin
    layout.prop(st, "offset_surf_dist")
    layout.prop(st, "offset_surf_solid")
    layout.prop(st, "offset_surf_both")
    layout.prop(st, "offset_surf_delete")
    layout.label(text="Arrow: click to flip  ·  Enter / Space: validate")


DESSIN_TT_offset_surface.draw_settings = _offset_surface_settings

DESSIN_TT_extrude = _draw_tool_cls(
    "DESSIN_TT_extrude", "dessin.extrude_tool", "dessin.extrude", "Extrude",
    "沿法线挤出所选面或边：点击，移动鼠标或输入距离，点击 / 回车 / 空格确认",
    "先选面 / 边 · 点击 · 鼠标或输入距离 · 点击 / 回车 / 空格：确认",
    hover=False)
DESSIN_TT_extrude.bl_context_mode = 'EDIT_MESH'
DESSIN_TT_extrude_crv = _draw_tool_cls(
    "DESSIN_TT_extrude_crv", "dessin.extrude_crv_tool", "dessin.extrude_crv", "Extrude Curve",
    "类似 ExtrudeCrv：把曲线、轮廓或平面曲面挤出为体积：选中后回车，点基点，然后设置高度（鼠标或输入，回车）",
    "先选曲线，回车 · 基点 · 高度 · C：实体 是 / 否 · D：删除输入 · B：两侧 · T：锥形（Tab：角度）· P：到点")
DESSIN_TT_extrude_srf = _draw_tool_cls(
    "DESSIN_TT_extrude_srf", "dessin.extrude_srf_tool", "dessin.extrude_srf", "Extrude Surface",
    "沿法线把曲面挤出为实体：选中后回车，点基点，然后设置高度（鼠标或输入，回车）",
    "先选曲面，回车 · 基点 · 高度（鼠标或输入）· C：实体 是 / 否 · D：删除输入")

# ---- commandes Rhino de la 2.96.124 : un bouton par commande ----
DESSIN_TT_pipe = _pick_then_run_tool(
    "DESSIN_TT_pipe", "dessin.pipe_tool", "dessin.pipe", "Pipe",
    "类似 Pipe：沿曲线生成圆管。点曲线（或先选好），然后回车：半径、边数、封盖",
    "点曲线 · 回车 / 空格：半径和选项 · Esc：退出")
DESSIN_TT_intersect = _pick_then_run_tool(
    "DESSIN_TT_intersect", "dessin.intersect_tool", "dessin.intersect", "Intersect",
    "类似 Intersect：在曲面 / 实体相交处生成曲线，在曲线交叉处生成点。点对象，然后回车",
    "点两个或更多对象 · 回车 / 空格：相交曲线 · Esc：退出")
DESSIN_TT_section = _draw_tool_cls(
    "DESSIN_TT_section", "dessin.section_tool", "dessin.section", "Section",
    "类似 Section：用两点确定的平面（垂直于构造平面）切割所选对象并生成剖切曲线",
    "先选对象 · 剖切线起点，再点终点 · Shift：正交")
DESSIN_TT_contour = _draw_tool_cls(
    "DESSIN_TT_contour", "dessin.contour_tool", "dessin.contour", "Contour",
    "类似 Contour：按间距穿过所选对象生成等距剖切曲线：基点、方向，然后设置间距（鼠标或输入）",
    "先选对象 · 基点 · 方向 · 间距（鼠标或输入，回车）")
DESSIN_TT_contour._in_group = True          # menu déroulant de Section
DESSIN_TT_extract_srf = _draw_tool_cls(
    "DESSIN_TT_extract_srf", "dessin.extract_srf_tool", "dessin.extract_srf", "Extract Surface",
    "类似 ExtractSrf：点实体的面将其分离为独立曲面（C：复制，实体保持完整）",
    "点击：开始 · 悬停面并点击提取 · C：复制 · 回车 / Esc：完成", hover=False)
DESSIN_TT_dup_border = _pick_then_run_tool(
    "DESSIN_TT_dup_border", "dessin.dup_border_tool", "dessin.dup_border", "Duplicate Border",
    "类似 DupBorder：在所选曲面的自由边上生成曲线。点曲面，然后回车",
    "点曲面 · 回车 / 空格：边界曲线 · Esc：退出")
DESSIN_TT_dup_edge = _draw_tool_cls(
    "DESSIN_TT_dup_edge", "dessin.dup_edge_tool", "dessin.dup_edge", "Duplicate Edge",
    "类似 DupEdge：点曲面或实体的边，将其复制为曲线",
    "点击：开始 · 悬停边并点击复制为曲线 · 回车 / Esc：完成", hover=False)
DESSIN_TT_dup_edge._in_group = True         # menu déroulant de Duplicate Border
DESSIN_TT_dup_face_border = _draw_tool_cls(
    "DESSIN_TT_dup_face_border", "dessin.dup_face_border_tool", "dessin.dup_face_border", "Duplicate Face Border",
    "类似 DupFaceBorder：点曲面或实体的面，把其边界复制为曲线（含孔洞）",
    "点击：开始 · 悬停面并点击复制其边界曲线 · 回车 / Esc：完成", hover=False)
DESSIN_TT_dup_face_border._in_group = True  # menu déroulant de Duplicate Border
DESSIN_TT_merge_faces = _pick_then_run_tool(
    "DESSIN_TT_merge_faces", "dessin.merge_faces_tool", "dessin.merge_faces", "Merge All Faces",
    "类似 MergeAllFaces：把所选对象的共面合并为单一面。点对象，然后回车",
    "点对象 · 回车 / 空格：合并共面 · Esc：退出")
DESSIN_TT_unroll = _pick_then_run_tool(
    "DESSIN_TT_unroll", "dessin.unroll_tool", "dessin.unroll", "Unroll Surface",
    "类似 UnrollSrf：把可展曲面（圆柱、圆锥、折板）展开到构造平面，长度真实。点曲面，然后回车",
    "点曲面 · 回车 / 空格：展开 · Esc：退出")
DESSIN_TT_smash = _pick_then_run_tool(
    "DESSIN_TT_smash", "dessin.smash_tool", "dessin.smash", "Smash",
    "类似 Smash：展开任意曲面，即使不可展（简单、长度近似）。点曲面，然后回车",
    "点曲面 · 回车 / 空格：平面展开图 · Esc：退出")
DESSIN_TT_squish = _pick_then_run_tool(
    "DESSIN_TT_squish", "dessin.squish_tool", "dessin.squish", "Squish",
    "类似 Squish：按材质方式展开曲面（布料、皮革、板材：弹簧，类似布料）。点曲面，然后回车",
    "点曲面 · 回车 / 空格：平面展开图，然后在窗口中选择材质 · Esc：退出")
DESSIN_TT_squishback = _pick_then_run_tool(
    "DESSIN_TT_squishback", "dessin.squishback_tool", "dessin.squishback", "SquishBack",
    "类似 SquishBack：把画在平面展开图（Smash、Squish）上的内容贴回 3D 曲面。点曲线或对象，然后回车",
    "点画在展开图上的曲线或对象 · 回车 / 空格：贴回曲面 · Esc：退出")
DESSIN_TT_flow_srf = _pick_then_run_tool(
    "DESSIN_TT_flow_srf", "dessin.flow_srf_tool", "dessin.flow_srf", "Flow Along Surface",
    "类似 FlowAlongSrf：把位于平面基准曲面上的对象包裹到曲面目标上。点对象和基准面，最后点目标，然后回车",
    "点对象和平面基准面，最后点目标曲面 · 回车 / 空格：包裹 · Esc：退出")
for _t in (DESSIN_TT_smash, DESSIN_TT_squish, DESSIN_TT_squishback, DESSIN_TT_flow_srf):
    _t._in_group = True             # menu déroulant d'Unroll Surface
DESSIN_TT_rebuild_srf = _pick_then_run_tool(
    "DESSIN_TT_rebuild_srf", "dessin.rebuild_srf_tool", "dessin.rebuild_srf", "Rebuild Surface",
    "类似 Rebuild：以指定的 U、V 点数重建四边网格曲面。点曲面，然后回车",
    "点曲面 · 回车 / 空格：U、V 点数 · Esc：退出")
DESSIN_TT_orient = _draw_tool_cls(
    "DESSIN_TT_orient", "dessin.orient_tool", "dessin.orient", "Orient",
    "类似 Orient（两点）：移动并旋转所选对象，使两个参考点落在两个目标点上（D：同时缩放；C：复制）",
    "选择对象 · 2 个参考点，再 2 个目标点 · D：按目标长度缩放 · C：复制")
DESSIN_TT_orient3pt = _draw_tool_cls(
    "DESSIN_TT_orient3pt", "dessin.orient3pt_tool", "dessin.orient3pt", "Orient 3 Points",
    "类似 Orient3Pt：把所选对象从一个平面移动旋转到另一个平面：三个参考点（原点、X 方向、平面侧），再三个目标点（D：同时缩放；C：复制）",
    "选择对象 · 3 个参考点，再 3 个目标点 · D：按目标长度缩放 · C：复制")
DESSIN_TT_orient._in_group = True     # menu déroulant d'Align
DESSIN_TT_orient3pt._in_group = True  # menu déroulant d'Align
# Walk : la marche de Blender elle-même (view3d.walk, comme Shift+`) ; vitesse, hauteur d'yeux, gravité, sensibilité
# de la souris se règlent dans Préférences > Navigation > Walk
DESSIN_TT_walk = _draw_tool_cls(
    "DESSIN_TT_walk", "dessin.walk_tool", "view3d.walk", "Walk",
    "Blender 的行走导航（Shift+`）：在视图中点击以在模型间行走。速度、视高、重力和鼠标灵敏度在偏好设置 > 导航 > 行走中设置",
    "在视图中点击开始行走 · W A S D：移动 · 鼠标：环顾 · Q / E：下 / 上 · Shift：加速 · Alt：减速 · 滚轮：速度 · Tab：重力 · 点击 / 回车：确认 · Esc / 右键：取消", hover=False)
DESSIN_TT_zoom_window = _draw_tool_cls(
    "DESSIN_TT_zoom_window", "dessin.zoom_window_tool", "dessin.zoom_window", "Zoom Window",
    "类似 Zoom Window：在要查看的区域拖出矩形，视图缩放至该区域。Ctrl+拖动：缩小。随后返回选择工具。命令行：zw",
    "拖动矩形：缩放至该区域 · Ctrl+拖动：缩小 · 随后返回选择工具", hover=False)
DESSIN_TT_zoom_selected = type("DESSIN_TT_zoom_selected", (bpy.types.WorkSpaceTool,), {
    "bl_space_type": 'VIEW_3D', "bl_context_mode": 'OBJECT', "bl_idname": "dessin.zoom_selected_tool",
    "bl_label": "Zoom Selected",
    "bl_description": "Like Zoom Selected: the view frames the selected objects at once, then back to Select. Command line: zs",
    "bl_icon": "ops.generic.select_box", "bl_widget": None, "bl_keymap": (), "dessin_icon": "zoom_selected",
    "dessin_hint": "Click: frame the selection"})
DESSIN_TT_zoom_extents = type("DESSIN_TT_zoom_extents", (bpy.types.WorkSpaceTool,), {
    "bl_space_type": 'VIEW_3D', "bl_context_mode": 'OBJECT', "bl_idname": "dessin.zoom_extents_tool",
    "bl_label": "Zoom Extents",
    "bl_description": "Like Zoom Extents: the view frames all the objects at once (on a layout: the whole sheet), then back to Select. Command line: z",
    "bl_icon": "ops.generic.select_box", "bl_widget": None, "bl_keymap": (), "dessin_icon": "zoom_extents",
    "dessin_hint": "Click: frame everything"})
DESSIN_TT_zoom_target = _draw_tool_cls(
    "DESSIN_TT_zoom_target", "dessin.zoom_target_tool", "dessin.zoom_target", "Zoom Target",
    "类似 Zoom Target：点击要查看的点，向外移动并点击确定区域大小，视图缩放至该区域。单击可将视图居中到该点。随后返回选择工具。命令行：zt",
    "点击目标点，向外移动，再点击 · 单击：视图居中 · Esc：取消", hover=False)
DESSIN_TT_zoom_selected._in_group = True      # menu déroulant de Zoom Window
DESSIN_TT_zoom_extents._in_group = True
for _t in (DESSIN_TT_zoom_window, DESSIN_TT_zoom_extents, DESSIN_TT_zoom_selected, DESSIN_TT_zoom_target):
    _t.dessin_cmd_hidden = True    # la ligne de commande a déjà zw / zs / zt (sans doublon dans les suggestions)
DESSIN_TT_zoom_target._in_group = True
DESSIN_TT_slice = _draw_tool_cls(
    "DESSIN_TT_slice", "dessin.slice_tool", "dessin.slice", "Slice",
    "类似 3ds Max 的 QuickSlice：用两点确定的平面切割网格。只添加切口边，对象保持整体。在编辑模式下仅切割所选面",
    "网格 · 切割平面所依据的线（两点，或点击已有线）· 编辑模式：仅所选面")
DESSIN_TT_extend_crv = _draw_tool_cls(
    "DESSIN_TT_extend_crv", "dessin.extend_crv_tool", "dessin.extend_crv", "Extend Curve",
    "类似 Extend：在曲线端点附近点击，然后指定新端点：点击、输入长度，或回车停在最近的曲线、边或曲面上。曲线保持形状",
    "在曲线端点附近点击 · 新端点：点击、输入长度，或回车延伸到最近的曲线或曲面 · Esc：完成")
DESSIN_TT_extend_crv.dessin_icon = "extend_crv"
for _t, _k in ((DESSIN_TT_pipe, "pipe"), (DESSIN_TT_intersect, "intersect"), (DESSIN_TT_section, "section"), (DESSIN_TT_contour, "contour"),
               (DESSIN_TT_extract_srf, "extract_srf"), (DESSIN_TT_dup_border, "dup_border"), (DESSIN_TT_dup_edge, "dup_edge"), (DESSIN_TT_dup_face_border, "dup_face_border"),
               (DESSIN_TT_merge_faces, "merge_faces"), (DESSIN_TT_unroll, "unroll"), (DESSIN_TT_rebuild_srf, "rebuild_srf"),
               (DESSIN_TT_smash, "smash"), (DESSIN_TT_squish, "squish"), (DESSIN_TT_squishback, "squishback"), (DESSIN_TT_flow_srf, "flow_srf"),
               (DESSIN_TT_orient, "orient"), (DESSIN_TT_orient3pt, "orient3pt"), (DESSIN_TT_slice, "slice"),
               (DESSIN_TT_walk, "walk"), (DESSIN_TT_zoom_window, "zoom_window"), (DESSIN_TT_zoom_target, "zoom_target")):
    _t.dessin_icon = _k
DESSIN_TT_toolbar_switch = type("DESSIN_TT_toolbar_switch", (bpy.types.WorkSpaceTool,), {
    "bl_space_type": 'VIEW_3D', "bl_context_mode": 'OBJECT', "bl_idname": "dessin.toolbar_switch",
    "bl_label": "Wanderer / Blender Tools",
    "bl_description": "Switches the toolbar between the Wanderer tools and Blender's own tools. Click again to come back",
    "bl_icon": "ops.generic.select_box", "bl_widget": None, "bl_keymap": (), "dessin_icon": "wanderer",
    "dessin_hint": "Click: Wanderer tools / Blender tools"})
# famille de la barre d'outils -> boutons ajoutés à la fin de cette famille
RHINO_TOOLS = {
    "curves": [DESSIN_TT_intersect, DESSIN_TT_section, DESSIN_TT_contour, DESSIN_TT_dup_border, DESSIN_TT_dup_face_border, DESSIN_TT_dup_edge],
    "transform": [DESSIN_TT_orient, DESSIN_TT_orient3pt],      # dans le menu déroulant d'Align
    "nav": [DESSIN_TT_toolbar_switch, DESSIN_TT_walk,
            [DESSIN_TT_zoom_window, DESSIN_TT_zoom_extents, DESSIN_TT_zoom_selected, DESSIN_TT_zoom_target]],   # W en tête, Select, Walk, menu des zooms
    "modify": [DESSIN_TT_extend_crv, DESSIN_TT_break, DESSIN_TT_match_props, DESSIN_TT_merge_faces, DESSIN_TT_slice],
    "srf_edit": [DESSIN_TT_extract_srf, DESSIN_TT_unroll, DESSIN_TT_smash, DESSIN_TT_squish, DESSIN_TT_squishback,
                 DESSIN_TT_flow_srf, DESSIN_TT_rebuild_srf],
    "solids": [DESSIN_TT_pipe],
    "annotation": [DESSIN_TT_boundary],
}

# ---- mise en page (2.96.125) : Layout = nouvelle feuille, Detail = vue du modèle à l'échelle sur la feuille ----
DESSIN_TT_layout = _draw_tool_cls(
    "DESSIN_TT_layout", "dessin.layout_tool", "dessin.layout_new", "Layout",
    "布局：带模型视口（按比例）、标题栏、尺寸和注释的图纸，并可导出矢量 PDF / SVG / DXF。在视图中点击选择纸张",
    "在视图中点击：名称、纸张大小、视口 · 布局是视图下方的标签页 · Esc：退出", hover=False)
DESSIN_TT_layout.dessin_cmd_hidden = True      # la ligne de commande a déjà la commande « Layout » (elle ouvre la boîte tout de suite)
DESSIN_TT_layout_detail = _draw_tool_cls(
    "DESSIN_TT_layout_detail", "dessin.layout_detail_tool", "dessin.layout_detail", "Viewport",
    "布局：在图纸上绘制模型视口（第一角，再对角）。其视图、比例和图层在布局面板中设置",
    "在布局上：视口的第一角后对角 · C：从中心 · 输入宽，Tab，高 + 回车")
DESSIN_TT_layout_detail._in_group = True        # menu déroulant de Layout
DESSIN_TT_detail_callout = _draw_tool_cls(
    "DESSIN_TT_detail_callout", "dessin.detail_callout_tool", "dessin.detail_callout", "Detail View",
    "布局：视口局部的放大视图，类似 AutoCAD 的 VIEWDETAIL：在要放大的区域拖出矩形，再点击详图视图的位置。原视口上会用字母标记该区域",
    "在布局上：在视口内拖出要放大的区域 · 然后点击详图视图的位置")
DESSIN_TT_detail_callout._in_group = True       # menu déroulant de Layout
DESSIN_TT_layout.dessin_icon = "layout"
DESSIN_TT_layout_detail.dessin_icon = "detail"
DESSIN_TT_detail_callout.dessin_icon = "callout"
LAYOUT_TOOLS = [DESSIN_TT_layout, DESSIN_TT_layout_detail, DESSIN_TT_detail_callout]     # à la fin de la famille Annotation de la barre

# ordre dans la barre d'outils (un séparateur avant chaque famille)
# Polyline, Control Point Curve, Interpolate Curve, Pen et Sketch : côte à côte dans la barre, sans menu déroulant
# Plane, Surface from Corner Points et Planar Surface : côte à côte dans la barre ; Edge Surface, Network Surface et Patch
# dans le menu déroulant de Planar Surface (surfaces faites à partir de courbes)
for _t in (DESSIN_TT_edge_srf, DESSIN_TT_network_srf, DESSIN_TT_patch,                             # tête : Planar Surface
           DESSIN_TT_extrude_srf, DESSIN_TT_extrude_path,                                          # tête : Extrude Curve
           DESSIN_TT_rail_revolve,                                                                 # tête : Revolve
           DESSIN_TT_sweep1, DESSIN_TT_sweep2):                                                    # tête : Loft
    _t._in_group = True   # menus déroulants des surfaces
TOOL_ORDER = (
    (DESSIN_TT_deplacer, "move", True),
    (DESSIN_TT_copier, "copy", False),
    (DESSIN_TT_rotation, "rotate", False),
    (DESSIN_TT_echelle, "scale", False),
    (DESSIN_TT_echelle_2d, "scale_2d", False),
    (DESSIN_TT_echelle_1d, "scale_1d", False),
    (DESSIN_TT_echelle_taille, "scale_size", False),
    (DESSIN_TT_miroir, "mirror", False),
    (DESSIN_TT_array_linear, "array_l", False),
    (DESSIN_TT_array_rect, "array_r", False),
    (DESSIN_TT_array_polar, "array_p", False),
    (DESSIN_TT_cut, "cut", False),
    (DESSIN_TT_bool_union, "bool_u", False),
    (DESSIN_TT_bool_difference, "bool_d", False),
    (DESSIN_TT_bool_intersection, "bool_i", False),
    (DESSIN_TT_bool_split, "bool_s", False),
    (DESSIN_TT_fillet, "fillet", False),
    (DESSIN_TT_chamfer, "chamfer", False),
    (DESSIN_TT_offset, "offset", False),
    (DESSIN_TT_polyligne, "polyline", False),
    (DESSIN_TT_curve_cp, "curve_cp", False),
    (DESSIN_TT_curve_interp, "curve_i", False),
    (DESSIN_TT_pen, "pen", False),
    (DESSIN_TT_sketch, "sketch", False),
    (DESSIN_TT_xline, "xline", False),
    (DESSIN_TT_point, "point", False),
    (DESSIN_TT_rectangle, "rect", False),
    (DESSIN_TT_cercle, "circle", False),
    (DESSIN_TT_cercle_d, "circle_d", False),
    (DESSIN_TT_ellipse_c, "ellipse_c", False),
    (DESSIN_TT_ellipse_d, "ellipse_d", False),
    (DESSIN_TT_ellipse_f, "ellipse_f", False),
    (DESSIN_TT_ellipse_k, "ellipse_k", False),
    (DESSIN_TT_poly_center, "poly_c", False),
    (DESSIN_TT_poly_circ, "poly_k", False),
    (DESSIN_TT_poly_area, "poly_a", False),
    (DESSIN_TT_poly_edge, "poly_e", False),
    (DESSIN_TT_poly_star, "poly_s", False),
    (DESSIN_TT_arc_cse, "arc", False),
    (DESSIN_TT_arc_3pts, "arc3", False),
    (DESSIN_TT_plan, "plane", False),
    (DESSIN_TT_srf_corners, "srf_pts", False),
    (DESSIN_TT_boite, "box", True),
    (DESSIN_TT_pyramide, "pyramid", False),
    (DESSIN_TT_pyramide_tronquee, "tpyramid", False),
    (DESSIN_TT_cylindre, "cylinder", False),
    (DESSIN_TT_cone, "cone", False),
    (DESSIN_TT_cone_tronque, "tcone", False),
    (DESSIN_TT_tube, "tube", False),
    (DESSIN_TT_sphere, "sphere", False),
    (DESSIN_TT_ellipsoide, "ellipsoid", False),
    (DESSIN_TT_sphere_tronquee, "tsphere", False),
    (DESSIN_TT_tore, "torus", False),
    (DESSIN_TT_subd_box, "subd_box", True),
    (DESSIN_TT_subd_sphere, "subd_sphere", False),
    (DESSIN_TT_subd_cylinder, "subd_cylinder", False),
    (DESSIN_TT_subd_cone, "subd_cone", False),
    (DESSIN_TT_subd_torus, "subd_torus", False),
    (DESSIN_TT_subd_plane, "subd_plane", False),
    (DESSIN_TT_cotation, "dim", True),
    (DESSIN_TT_cotation_rayon, "dim_r", False),
    (DESSIN_TT_cotation_angle, "dim_a", False),
    (DESSIN_TT_annotation, "note", False),
    (DESSIN_TT_text, "text", False),
    (DESSIN_TT_center_mark, "center_mark", False),
    (DESSIN_TT_cotation_chain, "dim_chain", False),
    (DESSIN_TT_cotation_ordinate, "dim_ord", False),
    (DESSIN_TT_cotation_arc, "dim_arc", False),
    (DESSIN_TT_cotation_edit, "dim_edit", False),
    (DESSIN_TT_mesure_aire, "area", False),
    (DESSIN_TT_dist, "dist", False),
    (DESSIN_TT_id_point, "id_point", False),
)
_EDIT_TOOLS = []


def _late_imports():
    pass
