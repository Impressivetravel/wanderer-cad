"""Wanderer CAD : Préférences de l'add-on."""

import bpy
import os

from .core import GB_SNAP_FROM_ITEMS, PREF_DEFAULTS, lang, pref_applied_language
from .snapping import _perf_caches_clear
from .drawing import _HOVER
from .icons import ICON_PALETTES
from .navigation import (
    DESSIN_OT_shortcuts_clear, NAV_STYLES, SHORTCUT_MODES, _update_cursor, _update_grs_keymap, _update_hide_native,
    _update_auto_depth, _update_invert_zoom, _update_nav_inputs, _update_nav_style, _update_zoom_cursor, _update_view_keymap, mouse_conflict, shortcut_tools, user_shortcut,
)
from .views import CMD_KEY_ITEMS
from .command_line import (
    DESSIN_MT_mouse_menu, MENU_BUTTON_ITEMS, _reload_addon_later, _update_cmd_line, _update_icon_palette,
    _update_mouse_orbit, alias_changed, alias_target, cmd_entries, language_changed,
)
from .languages import LANGUAGE_ITEMS


def _toolbar_redraw():
    try:
        _update_toolbar_filter()
    except NameError:
        pass


def _csv(text):
    return [t for t in (text or "").split(",") if t]


class DESSIN_OT_toolbar_show(bpy.types.Operator):
    """Shows or hides Wanderer tools in the toolbar (they stay in the command line and the Wanderer tab)"""
    bl_idname = "dessin.toolbar_show"
    bl_label = "Show in the toolbar"
    bl_options = {'INTERNAL'}
    ids: bpy.props.StringProperty()
    show: bpy.props.BoolProperty()

    def execute(self, context):
        prefs = context.preferences.addons[__package__].preferences
        hidden = set(_csv(prefs.toolbar_hidden))
        ids = set(_csv(self.ids))
        hidden = hidden - ids if self.show else hidden | ids
        prefs.toolbar_hidden = ",".join(sorted(hidden))
        _toolbar_redraw()
        return {'FINISHED'}


class DESSIN_OT_toolbar_fold(bpy.types.Operator):
    """Shows or hides the list of tools of this family"""
    bl_idname = "dessin.toolbar_fold"
    bl_label = "Tools of this family"
    bl_options = {'INTERNAL'}
    family: bpy.props.StringProperty()

    def execute(self, context):
        prefs = context.preferences.addons[__package__].preferences
        opened = set(_csv(prefs.toolbar_open))
        opened ^= {self.family}
        prefs.toolbar_open = ",".join(sorted(opened))
        return {'FINISHED'}


class DESSIN_OT_prefs_reset(bpy.types.Operator):
    bl_idname = "dessin.prefs_reset"
    bl_label = "Reset to defaults"
    bl_description = "将所有 Wanderer 设置恢复为默认值（键盘快捷键不变）"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event, message="Reset all Wanderer settings to their defaults?")

    def execute(self, context):
        try:
            prefs = context.preferences.addons[__package__].preferences
        except KeyError:
            return {'CANCELLED'}
        palette_before = prefs.icon_palette
        for name in list(PREF_DEFAULTS):
            try:
                prefs.property_unset(name)
            except (AttributeError, RuntimeError, TypeError):
                pass
        for fn in (_update_hide_native, _update_cmd_line, _update_view_keymap, _update_grs_keymap):
            try:
                fn(prefs, context) if fn is _update_hide_native else fn()
            except Exception:
                pass
        if prefs.icon_palette != palette_before:
            _reload_addon_later()
        self.report({'INFO'}, "Wanderer settings reset")
        return {'FINISHED'}


def _update_perf(self=None, context=None):
    """Budget d'accrochage ou qualité des courbes modifiés : les données gardées en mémoire sont recalculées."""
    _perf_caches_clear()
    _HOVER["version"] += 1
    _HOVER["data"] = None


# ---- alias de l'utilisateur (AliasEdit d'AutoCAD, alias de Rhino) ----

_ALIAS_IO = {"busy": False}


def _alias_file():
    """Copie des alias dans le dossier de configuration de Blender : elle survit à la désinstallation de l'add-on, dont les
    préférences sont effacées (mise à jour par « retirer puis installer »)."""
    return os.path.join(bpy.utils.user_resource('CONFIG', path="wanderer_cad", create=True), "aliases.json")


def aliases_save(prefs):
    if _ALIAS_IO["busy"] or prefs is None:
        return
    try:
        import json
        data = [{"alias": a.alias, "command": a.command} for a in prefs.aliases]
        with open(_alias_file(), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def aliases_restore(prefs):
    """Add-on réinstallé (préférences vides) : reprend les alias gardés dans le dossier de configuration. Retourne leur nombre."""
    if prefs is None:
        return 0
    try:
        if len(prefs.aliases):
            return 0
        import json
        with open(_alias_file(), "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return 0
    n = 0
    _ALIAS_IO["busy"] = True
    try:
        for d in data if isinstance(data, list) else ():
            if isinstance(d, dict) and str(d.get("alias", "")).strip():
                it = prefs.aliases.add()
                it.alias, it.command = str(d["alias"]), str(d.get("command", ""))
                n += 1
    except Exception:
        pass
    finally:
        _ALIAS_IO["busy"] = False
    if n:
        alias_changed()
    return n


def aliases_restore_soon():
    """À l'activation de l'add-on : tout de suite si les préférences sont prêtes, sinon un instant plus tard."""
    def go():
        try:
            aliases_restore(_wanderer_prefs(bpy.context))
        except Exception:
            pass
        return None
    if _wanderer_prefs(bpy.context) is not None:
        go()
    else:
        try:
            bpy.app.timers.register(go, first_interval=0.5)
        except Exception:
            pass


def _alias_update(self, context):
    alias_changed()
    aliases_save(_wanderer_prefs(context))


class DESSIN_PG_alias(bpy.types.PropertyGroup):
    alias: bpy.props.StringProperty(
        name="别名", default="", update=_alias_update,
        description="在命令行中输入的内容（例如 ee）")
    command: bpy.props.StringProperty(
        name="命令", default="", update=_alias_update,
        description="它执行的命令：命令名或任意别名（例如 Extend Curve、extend、Move、m）")


def _wanderer_prefs(context):
    try:
        return context.preferences.addons[__package__].preferences
    except (KeyError, AttributeError, TypeError):
        return None


def _prefs_dirty(context):
    try:
        context.preferences.is_dirty = True        # enregistré avec les préférences de Blender
    except (AttributeError, TypeError):
        pass


class DESSIN_OT_alias_add(bpy.types.Operator):
    bl_idname = "dessin.alias_add"
    bl_label = "Add alias"
    bl_description = "添加命令别名：输入别名，然后输入它执行的命令（名称或某个别名）"
    bl_options = {'INTERNAL'}

    alias: bpy.props.StringProperty(default="", options={'SKIP_SAVE'})
    command: bpy.props.StringProperty(default="", options={'SKIP_SAVE'})

    def execute(self, context):
        prefs = _wanderer_prefs(context)
        if prefs is None:
            return {'CANCELLED'}
        it = prefs.aliases.add()
        it.alias, it.command = self.alias, self.command
        alias_changed()
        aliases_save(prefs)
        _prefs_dirty(context)
        return {'FINISHED'}


class DESSIN_OT_alias_remove(bpy.types.Operator):
    bl_idname = "dessin.alias_remove"
    bl_label = "Remove alias"
    bl_description = "移除此别名"
    bl_options = {'INTERNAL'}

    index: bpy.props.IntProperty(default=-1, options={'SKIP_SAVE'})

    def execute(self, context):
        prefs = _wanderer_prefs(context)
        if prefs is None or not (0 <= self.index < len(prefs.aliases)):
            return {'CANCELLED'}
        prefs.aliases.remove(self.index)
        alias_changed()
        aliases_save(prefs)
        _prefs_dirty(context)
        return {'FINISHED'}


# ---- import d'un fichier .pgp d'AutoCAD (#16) : ses alias deviennent des alias de Wanderer ----
# Commandes d'AutoCAD dont le nom ne suffit pas à trouver l'équivalent (None : pas d'équivalent dans Wanderer)
ACAD_COMMANDS = {
    "LINE": "Polyline", "PLINE": "Polyline", "RECTANG": "Rectangle", "RECTANGLE": "Rectangle",
    "SPLINE": "Interpolate Curve", "RAY": "Construction Line", "XLINE": "Construction Line",
    "CIRCLE": "Circle: Center, Radius", "ARC": "Arc: 3 Points", "ELLIPSE": "Ellipse: From Center",
    "POLYGON": "Polygon: Center, Radius", "FILLET": "Fillet Curve", "CHAMFER": "Chamfer Curve",
    "ARRAY": "Array: Rectangular", "ARRAYRECT": "Array: Rectangular", "ARRAYPOLAR": "Array: Polar",
    "DIMLINEAR": "Dimension", "DIMALIGNED": "Dimension", "DIMRADIUS": "Radius / Diameter",
    "DIMDIAMETER": "Radius / Diameter", "DIMANGULAR": "Angular Dimension", "DIMCONTINUE": "Continue Dimension",
    "DIMBASELINE": "Continue Dimension", "DIMORDINATE": "Ordinate Dimension", "DIMARC": "Arc Length Dimension",
    "TEXT": "Text", "MTEXT": "Text", "DTEXT": "Text", "LEADER": "Annotation", "QLEADER": "Annotation",
    "MLEADER": "Annotation", "MEASURE": "Divide", "PRESSPULL": "PushPull", "SWEEP": "Sweep 1 Rail",
    "ISOLATEOBJECTS": "Isolate", "UNISOLATEOBJECTS": "Unisolate", "HIDEOBJECTS": "Hide", "QSAVE": "Save",
    "3DMOVE": "移动", "3DROTATE": "旋转", "3DSCALE": "缩放", "3DMIRROR": "Mirror", "BREAK": "Split",
    "ERASE": "Delete", "ZOOM": "Zoom Extents", "PLOT": "Export PDF", "WBLOCK": "Export Model (DXF)",
    "SOLID": None, "ORTHO": None, "HIDE": None, "SHADEMODE": None, "VSCURRENT": None,
}


def parse_pgp(text):
    """Alias d'un fichier .pgp d'AutoCAD : [(alias, commande)] (lignes « L, *LINE » ; les commandes externes et les
    commentaires sont ignorés)."""
    out = []
    for raw in (text or "").splitlines():
        line = raw.split(";", 1)[0].strip()
        if not line or "," not in line:
            continue
        alias, _sep, rest = line.partition(",")
        alias, rest = alias.strip(), rest.strip()
        if not rest.startswith("*") or not alias or " " in alias:
            continue
        cmd = rest[1:].strip().split(",", 1)[0].strip().lstrip("-_.'")
        if cmd:
            out.append((alias, cmd))
    return out


def pgp_resolve(cmd, entries):
    """Commande de Wanderer (son nom) qui remplace la commande d'AutoCAD `cmd`, ou None."""
    up = cmd.upper()
    if up in ACAD_COMMANDS:
        name = ACAD_COMMANDS[up]
        if name is None:
            return None
        k = alias_target(entries, name)
        return entries[k]["label"] if k is not None else None
    k = alias_target(entries, cmd)
    if k is None or entries[k].get("kind") == "native":
        return None            # (les commandes natives de Blender au nom voisin ne sont pas des équivalents sûrs)
    return entries[k]["label"]


def import_pgp_aliases(prefs, text, entries=None):
    """Ajoute aux alias de Wanderer ceux d'un .pgp. Renvoie (ajoutés, déjà présents, sans équivalent [commandes])."""
    if entries is None:
        entries = cmd_entries()
    mine = {a.alias.strip().lower() for a in prefs.aliases}
    added, already, missing = 0, 0, []
    for alias, cmd in parse_pgp(text):
        target = pgp_resolve(cmd, entries)
        if target is None:
            if cmd.upper() not in missing:
                missing.append(cmd.upper())
            continue
        al = alias.lower()
        if al in mine:
            already += 1                # un alias à vous : il est gardé
            continue
        k = alias_target(entries, al)
        if k is not None and entries[k]["label"] == target:
            already += 1                # Wanderer le connaît déjà pour cette commande
            continue
        it = prefs.aliases.add()
        it.alias, it.command = al, target
        mine.add(al)
        added += 1
    return added, already, missing


def read_text_file(path):
    with open(path, "rb") as fh:
        raw = fh.read()
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return ""


class DESSIN_OT_alias_import_pgp(bpy.types.Operator):
    bl_idname = "dessin.alias_import_pgp"
    bl_label = "Import AutoCAD Aliases (.pgp)"
    bl_description = ("读取 AutoCAD 别名文件（acad.pgp），把其中的别名加入你的别名（针对 Wanderer 已有的命令）。你自己的别名会保留")
    bl_options = {'INTERNAL'}

    filepath: bpy.props.StringProperty(subtype='FILE_PATH', options={'SKIP_SAVE'})
    filter_glob: bpy.props.StringProperty(default="*.pgp", options={'HIDDEN'})

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        prefs = _wanderer_prefs(context)
        if prefs is None:
            self.report({'WARNING'}, "Wanderer preferences are not available")
            return {'CANCELLED'}
        try:
            text = read_text_file(self.filepath)
        except OSError as e:
            self.report({'WARNING'}, f"Cannot read the file: {e}")
            return {'CANCELLED'}
        if not parse_pgp(text):
            self.report({'WARNING'}, "No alias found in this file (lines like  L, *LINE)")
            return {'CANCELLED'}
        added, already, missing = import_pgp_aliases(prefs, text)
        alias_changed()
        aliases_save(prefs)
        _prefs_dirty(context)
        msg = f"{added} alias(es) added, {already} already there"
        if missing:
            msg += f", {len(missing)} command(s) without an equivalent in Wanderer ({', '.join(missing[:6])}" + \
                   ("..." if len(missing) > 6 else "") + ")"
        self.report({'INFO'}, msg)
        return {'FINISHED'}


def _prop_hint(layout, data, name, hint):
    """Champ texte avec un texte d'aide gris tant qu'il est vide (Blender 4.1 et plus)."""
    try:
        layout.prop(data, name, text="", placeholder=hint)
    except TypeError:
        layout.prop(data, name, text="")


def draw_aliases(layout, prefs):
    """Liste des alias : alias, commande, ce qu'il lance (ou « unknown command »), bouton pour le retirer."""
    try:
        entries = cmd_entries()
    except Exception:
        entries = []
    col = layout.column(align=True)
    if not len(prefs.aliases):
        col.label(text="还没有别名。示例：命令 Extend Curve 的别名 ee。", icon='INFO')
    for i, it in enumerate(prefs.aliases):
        row = col.row(align=True)
        _prop_hint(row, it, "alias", "Alias you type (e.g. ee)")
        row.label(text="", icon='FORWARD')
        _prop_hint(row, it, "command", "Command it runs (e.g. Extend Curve)")
        k = alias_target(entries, it.command) if it.command.strip() else None
        sub = row.row(align=True)
        sub.ui_units_x = 9
        if k is not None:
            sub.label(text=entries[k]["label"], icon='CHECKMARK')
        elif it.command.strip():
            sub.label(text="未知命令", icon='ERROR')
        else:
            sub.label(text="")
        row.operator(DESSIN_OT_alias_remove.bl_idname, text="", icon='X').index = i
    row = layout.row(align=True)
    row.operator(DESSIN_OT_alias_add.bl_idname, icon='ADD')
    row.operator(DESSIN_OT_alias_import_pgp.bl_idname, text="导入 AutoCAD .pgp", icon='IMPORT')


class DESSIN_OT_alias_edit(bpy.types.Operator):
    bl_idname = "dessin.alias_edit"
    bl_label = "Command aliases"
    bl_description = ("类似 AutoCAD 的 AliasEdit 和 Rhino 的别名：为命令行创建自定义别名。也可在偏好设置 > 插件 > Wanderer CAD 中设置")
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        if _wanderer_prefs(context) is None:
            self.report({'WARNING'}, "Wanderer preferences are not available")
            return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(self, width=560)

    def draw(self, context):
        lay = self.layout
        lay.label(text="别名，以及它执行的命令（名称或某个别名）。你的别名优先。")
        draw_aliases(lay, _wanderer_prefs(context))

    def execute(self, context):
        alias_changed()
        aliases_save(_wanderer_prefs(context))
        _prefs_dirty(context)
        return {'FINISHED'}


# ---- préréglages : retrouver d'un clic ses habitudes de Rhino, d'AutoCAD, de 3ds Max ou de Blender ----
# Deux blocs indépendants : la façon de travailler (navigation, souris, curseur, saisie des commandes) et l'apparence
# (thème). On peut garder la façon de travailler de Blender avec l'apparence de Rhino, par exemple.

PRESET_STYLES = (('RHINO', "Rhino"), ('AUTOCAD', "AutoCAD"), ('MAX', "3ds Max"), ('BLENDER', "Blender"))
_WORKFLOW_KEYS = ("nav_style", "cursor_style", "nav_zoom_cursor", "cmd_line", "cmd_type", "rclick_enter", "enter_last",
                  "auto_idle", "esc_deselect", "copy_key", "view_persp_mods", "gumball_mirror")
WORKFLOW_PRESETS = {
    # Rhino : le bouton droit tourne la vue, clic droit = Entrée. Quick Type (taper une lettre lance la ligne de commande)
    # reste éteint par défaut : les lettres gardent les raccourcis de Blender, Espace ouvre la ligne de commande ; on
    # l'allume depuis la barre du bas (ou Maj + Q) quand on le veut
    'RHINO': {"nav_style": 'RHINO', "cursor_style": 'RHINO', "nav_zoom_cursor": True, "cmd_line": True, "cmd_type": False,
              "rclick_enter": True, "enter_last": True, "auto_idle": True, "esc_deselect": True, "copy_key": 'ALT',
              "view_persp_mods": 'CTRL_SHIFT', "gumball_mirror": False},     # sortir d'une vue de côté en orbitant : Ctrl + Maj + clic droit (Rhino)
    # AutoCAD : le bouton du milieu déplace la vue, réticule ; Quick Type éteint par défaut, comme pour Rhino
    'AUTOCAD': {"nav_style": 'AUTOCAD', "cursor_style": 'AUTOCAD', "nav_zoom_cursor": True, "cmd_line": True, "cmd_type": False,
                "rclick_enter": True, "enter_last": True, "auto_idle": True, "esc_deselect": True, "copy_key": 'ALT',
                "view_persp_mods": 'SHIFT', "gumball_mirror": False},        # Maj + molette : l'orbite d'AutoCAD, aussi pour quitter la vue 2D
    # 3ds Max : le bouton du milieu déplace la vue (Alt + milieu tourne), zoom vers la souris, Maj + glisser copie ;
    # un clic droit termine la commande, mais Entrée ne relance pas la précédente (ce n'est pas une habitude de 3ds Max)
    'MAX': {"nav_style": 'MAX', "cursor_style": 'RHINO', "nav_zoom_cursor": True, "cmd_line": True, "cmd_type": False,
            "rclick_enter": True, "enter_last": False, "auto_idle": True, "esc_deselect": True, "copy_key": 'SHIFT',
            "view_persp_mods": 'ALT', "gumball_mirror": True},
    # Blender : navigation et raccourcis de Blender (les lettres gardent leur rôle ; Espace ouvre la ligne de commande)
    'BLENDER': {k: PREF_DEFAULTS[k] for k in _WORKFLOW_KEYS},
}
PRESET_TIPS = {
    'RHINO': "Work as in Rhino: the right button orbits (a quick right click is Enter; Ctrl + Shift + right button orbits out of a side view), Rhino cursor, zoom towards the cursor. Space opens the command line; Quick Type stays off (the switch at the end of the command line, or Shift+Q, to start a command by typing a letter)",
    'AUTOCAD': "Work as in AutoCAD: the middle button pans (Shift + middle orbits, also out of a side view), crosshair cursor, zoom towards the cursor. Space opens the command line; Quick Type stays off (the switch at the end of the command line, or Shift+Q, to start a command by typing a letter)",
    'MAX': "Work as in 3ds Max: the middle button pans (Alt + middle orbits), zoom towards the cursor, Shift + drag copies an object (Clone Options: copy or instance, number, name) and extrudes edges or faces, double-clicking a Gizmo arrow mirrors the selection. Space opens the command line; Quick Type stays off (the switch at the end of the command line, or Shift+Q, to start a command by typing a letter)",
    'BLENDER': "Work as in Blender: Blender's navigation, the letters keep Blender's shortcuts (Space opens the command line). The Wanderer tools stay",
}


def _alt_emulates_mouse():
    """Blender émule-t-il le bouton du milieu avec Alt ? Alt + glisser fait alors tourner la vue au lieu de copier."""
    try:
        inp = bpy.context.preferences.inputs
        return bool(inp.use_mouse_emulate_3_button and inp.mouse_emulate_3_button_modifier == 'ALT')
    except AttributeError:
        return False


def workflow_preset_of(prefs):
    """Le préréglage que suivent les réglages actuels ('RHINO', 'AUTOCAD', 'BLENDER'), ou None s'ils sont personnalisés."""
    for style, values in WORKFLOW_PRESETS.items():
        try:
            if all(getattr(prefs, k) == v for k, v in values.items()):
                return style
        except AttributeError:
            return None
    return None


def apply_workflow_preset(prefs, style):
    """Applique la façon de travailler `style`. Retourne les noms des réglages qui ont changé."""
    changed = []
    for name, value in WORKFLOW_PRESETS[style].items():       # (le style de navigation d'abord : il règle la souris)
        try:
            if getattr(prefs, name) != value:
                setattr(prefs, name, value)
                changed.append(name)
        except (AttributeError, TypeError):
            pass
    return changed


class DESSIN_OT_apply_preset(bpy.types.Operator):
    bl_idname = "dessin.apply_preset"
    bl_label = "Apply preset"
    bl_description = "一次设置多个 Wanderer 选项，以 Rhino、AutoCAD、3ds Max 或 Blender 的方式工作"
    bl_options = {'INTERNAL'}

    style: bpy.props.EnumProperty(items=[(k, n, "") for k, n in PRESET_STYLES], default='RHINO', options={'SKIP_SAVE'})

    @classmethod
    def description(cls, context, properties):
        return PRESET_TIPS[properties.style]

    def execute(self, context):
        prefs = _wanderer_prefs(context)
        if prefs is None:
            return {'CANCELLED'}
        name = dict(PRESET_STYLES)[self.style]
        n = len(apply_workflow_preset(prefs, self.style))
        _prefs_dirty(context)
        self.report({'INFO'}, f"{name} preset  ·  " + (f"{n} option(s) changed" if n else "already set"))
        return {'FINISHED'}


class DESSIN_AP_prefs(bpy.types.AddonPreferences):
    bl_idname = __package__

    aliases: bpy.props.CollectionProperty(type=DESSIN_PG_alias)

    snap_budget: bpy.props.FloatProperty(
        name="捕捉预算（百万点）", default=2.0, min=0.0, max=50.0, step=50, precision=1, update=_update_perf,
        description="超大场景：为整个场景预先保留的捕捉点数量。超过后，最重的对象只在光标经过时读取，因此工具启动更快、占用内存更少。曲线和轮廓永不简化。0：不限制")
    curve_quality: bpy.props.EnumProperty(
        name="曲线质量", default='NORMAL', update=_update_perf,
        items=(('DRAFT', "草稿（48 边）", "最轻的网格。圆为 48 边（与真圆的半径误差 0.21%）"),
               ('NORMAL', "标准（96 边）", "圆为 96 边（半径误差 0.054%）"),
               ('FINE', "精细（192 边）", "圆为 192 边（半径误差 0.013%）"),
               ('VERY_FINE', "极精细（384 边）", "最重的网格。圆为 384 边（半径误差 0.003%）")),
        description="工具在构建网格或切割时为圆、圆弧和曲线使用的边数（挤出、平面曲面、旋转、修剪……）。曲线本身仍保持精确")
    far_warning: bpy.props.BoolProperty(
        name="远离原点绘图时警告", default=True,
        description="Blender 以约 7 位有效数字存储坐标。离原点越远，最小步长越大（1 km 处约 0.1 mm）：每个文件会提示一次")

    search: bpy.props.StringProperty(name="搜索", default="", options={'TEXTEDIT_UPDATE'})
    esc_deselect: bpy.props.BoolProperty(
        name="退出工具时取消选择", default=True,
        description="Esc（以及变换命令结束时）也会取消选择对象 / 元素")
    enter_last: bpy.props.BoolProperty(
        name="回车重复上次输入的值", default=True,
        description="当工具等待输入数值（半径、尺寸、距离、高度、角度）时，不输入任何内容直接回车会沿用该工具上次输入的值，类似 Rhino 和 AutoCAD 的 <默认值>。点击仍会取鼠标下的值")
    light_preview: bpy.props.BoolProperty(
        name="大型选择使用轻量预览", default=True,
        description="对大量选择或非常复杂的场景执行移动、旋转、缩放……时：包围框跟随鼠标，实际对象在点击时才移动，因此视口保持流畅")
    auto_idle: bpy.props.BoolProperty(
        name="返回选择", default=True,
        description="命令结束后，选择工具会重新激活。关闭：工具保持激活（Esc 始终会退出工具）")
    smart_tracks: bpy.props.BoolProperty(
        name="智能轨迹", default=True,
        description="从捕捉点生成追踪线（轴对齐、交点、两个追踪点的中点）")
    show_tool_select: bpy.props.BoolProperty(
        name="选择（框选/圆选/套索）", default=False, update=_update_hide_native,
        description="在工具栏中显示 Blender 自带的选择工具（选择工具会替换它们）")
    show_toolbar_tools: bpy.props.BoolProperty(
        name="在工具栏中显示 Wanderer 工具", default=True, update=lambda self, context: _update_toolbar_filter(),
        description="在左侧工具栏中显示 Wanderer 工具。关闭：工具栏只保留选择 / 套索和 Blender 工具；这些工具仍可在侧栏的 Wanderer 标签、快捷键和命令行中使用")
    toolbar_blender: bpy.props.BoolProperty(
        name="工具栏显示 Blender 工具", default=False, update=lambda self, context: _toolbar_redraw(),
        description="由工具栏的 W 按钮设置：开启时，工具栏显示 Blender 自带工具而不是 Wanderer 工具")
    toolbar_hidden: bpy.props.StringProperty(default="", options={'HIDDEN'})     # outils Wanderer décochés (Toolbar)
    toolbar_open: bpy.props.StringProperty(default="", options={'HIDDEN'})       # familles dépliées dans les préférences
    show_tool_annotate: bpy.props.BoolProperty(name="标注", default=False, update=_update_hide_native,
                                               description="在工具栏中显示 Blender 自带的标注工具")
    show_tool_measure: bpy.props.BoolProperty(name="测量", default=False, update=_update_hide_native,
                                              description="在工具栏中显示 Blender 自带的测量工具")
    show_tool_cube: bpy.props.BoolProperty(name="添加立方体", default=False, update=_update_hide_native,
                                           description="在工具栏中显示 Blender 自带的添加基本体工具（添加立方体……）")
    show_tool_cursor: bpy.props.BoolProperty(name="光标", default=False, update=_update_hide_native,
                                             description="在工具栏中显示 Blender 的 3D 光标工具")
    show_tool_move: bpy.props.BoolProperty(name="移动", default=False, update=_update_hide_native,
                                           description="在工具栏中显示 Blender 自带的移动工具")
    show_tool_rotate: bpy.props.BoolProperty(name="旋转", default=False, update=_update_hide_native,
                                             description="在工具栏中显示 Blender 自带的旋转工具")
    show_tool_scale: bpy.props.BoolProperty(name="缩放", default=False, update=_update_hide_native,
                                            description="在工具栏中显示 Blender 自带的比例缩放工具")
    show_tool_transform: bpy.props.BoolProperty(name="变换", default=False, update=_update_hide_native,
                                                description="在工具栏中显示 Blender 自带的变换（一体化 Gizmo）工具")
    gumball_rot90: bpy.props.BoolProperty(
        name="Gizmo 分步旋转", default=True,
        description="开启：Gizmo 按步进旋转，Shift 切换为自由旋转。关闭：自由旋转，Shift 切换为步进")
    gumball_mirror: bpy.props.BoolProperty(
        name="双击箭头：镜像", default=False,
        description="双击 Gizmo 的移动或缩放箭头，可沿该轴以对象原点为基准镜像所选内容（配合复制键：镜像副本）")
    copy_key: bpy.props.EnumProperty(
        name="拖动时复制",
        items=(('ALT', "Alt + 拖动（Rhino）", "拖动对象或 Gizmo 手柄时按住 Alt 即移动副本，与 Rhino 相同。Shift 锁定主轴。"),
               ('SHIFT', "Shift + 拖动（3ds Max）", "与 3ds Max 相同：Shift + 拖动对象或 Gizmo 手柄会打开克隆选项（复制或实例、数量、名称）；在边或面上则执行挤出，Ctrl + Shift + 拖动复制它们。即使松开 Shift，副本仍会保留。之后按 Alt 可锁定主轴；Shift + 点击仍会加入选择。")),
        default='ALT',
        description="把拖动（对象或 Gizmo 手柄）变为复制的按键")
    gumball_step: bpy.props.EnumProperty(
        name="旋转步长", default='90',
        items=(('5', "5°", ""), ('10', "10°", ""), ('15', "15°", ""), ('30', "30°", ""), ('45', "45°", ""), ('90', "90°", "")),
        description="启用步进时 Gizmo 每次旋转的角度")
    gumball_reach: bpy.props.BoolProperty(
        name="缩放手柄到达对象边缘", default=True,
        description="与 Rhino 相同：每个缩放手柄都是一条从 Gizmo 延伸到选择边界的虚线，末端带小方块，可直观显示对象的宽度和高度。关闭：使用固定长度的短手柄")
    gumball_snap_from: bpy.props.EnumProperty(
        name="拖拽捕捉来源", items=GB_SNAP_FROM_ITEMS, default='CLOSEST',
        description="Gizmo 的捕捉拖动：让所选对象上落在捕捉点的那个点生效；适用于尚未选择该点的文件（每个文件保留其 Gizmo 菜单中的选择）")
    gumball_line: bpy.props.FloatProperty(
        name="圆弧厚度", default=3.0, min=1.0, max=8.0, precision=1,
        description="Gizmo 旋转弧线的线宽（像素）")
    rich_tooltips: bpy.props.BoolProperty(
        name="详细工具提示", default=True, update=_update_icon_palette,
        description="悬停工具时会显示分步用法、命令行别名和常用按键。更改后插件会重新加载")
    language: bpy.props.EnumProperty(
        name="语言", default='EN', items=LANGUAGE_ITEMS, update=language_changed,
        description="工具名称和命令行的语言，以及该语言下 AutoCAD 和 Rhino 使用的命令别名。立即生效（插件会重新加载）")
    icon_palette: bpy.props.EnumProperty(
        name="工具栏图标颜色", default='EARTH', update=_update_icon_palette,
        items=[(c, n, d) for c, n, d, _k in ICON_PALETTES],
        description="工具栏图标的配色方案。更改后插件会重新加载")
    remap_grs: bpy.props.BoolProperty(
        name="G / R / S 使用工具箱工具（推荐）", default=False, update=_update_grs_keymap,
        description="G、R、S 激活 Toolkit 的移动、旋转和缩放工具（物体模式和编辑模式），而不是 Blender 自带工具。默认关闭：你仍可在下方为任意工具指定快捷键")
    quad_shared_bars: bpy.props.BoolProperty(
        name="四视图：所有视图上方共用一条标题栏", default=True,
        description="与 Rhino 相同：在四视图中，Blender 的标题栏（模式、菜单、捕捉）和工具设置合并为所有视图上方的一条；N 为四个视图显示一个侧栏，覆盖在它们右边缘。关闭：标题栏留在左上视图，N 按每个视图分别作用")
    view_persp: bpy.props.BoolProperty(
        name="环绕退出视图的按键", default=True, update=_update_view_keymap,
        description="在正交侧视图中，按住这些键并配合环绕键即可环绕。仅当 偏好设置 > 导航 中开启自动透视时，"
                    "视图才会切换到透视；否则保持正交（用户正交）")
    view_persp_mods: bpy.props.EnumProperty(
        name="按键", default='SHIFT', update=_update_view_keymap,
        items=(('ALT', "Alt + 环绕键", "Alt + 中键（Rhino 风格下为 Alt + 右键）：相当于离开 2D 视图"),
               ('SHIFT', "Shift + 环绕键", "Shift + 中键：快速回到透视（侧视图中中键已用于平移）"),
               ('CTRL_SHIFT', "Ctrl + Shift + 环绕键", "与 Rhino 相同"),
               ('CTRL_ALT', "Ctrl + Alt + 环绕键", "")),
        description="在正交侧视图中，与环绕键一起按住以环绕退出视图的按键"
                    "（环绕键为 Alt + 左键时，使用 Ctrl + Shift）")
    cursor_style: bpy.props.EnumProperty(
        name="十字光标样式", default='AUTOCAD', update=_update_cursor,
        items=(('RHINO', "Rhino", "带四条分离边框的选择框"),
               ('AUTOCAD', "AutoCAD", "两条交叉线贯穿视图，中心带选择框")),
        description="绘图工具显示的光标")
    cursor_size: bpy.props.IntProperty(
        name="十字光标大小", default=8, min=1, max=100, subtype='PERCENTAGE', update=_update_cursor,
        description="十字光标线的长度，占视图的百分比（100：全屏，与 AutoCAD 相同）")
    cursor_pick: bpy.props.FloatProperty(
        name="拾取框大小", default=2.0, min=1.0, max=20.0, precision=1, subtype='PIXEL', update=_update_cursor,
        description="十字光标中心方框的半边长（像素）")
    cursor_color: bpy.props.FloatVectorProperty(
        name="十字光标颜色", default=(1.0, 1.0, 1.0), min=0.0, max=1.0, subtype='COLOR', size=3, update=_update_cursor,
        description="十字光标的颜色")
    nav_style: bpy.props.EnumProperty(
        name="导航方式", default='BLENDER', update=_update_nav_style,
        items=NAV_STYLES, description="3D 视口的鼠标导航方式，类似其他 CAD / 3D 程序")
    nav_zoom_cursor: bpy.props.BoolProperty(
        name="缩放至光标", default=False, update=_update_zoom_cursor,
        description="滚轮朝鼠标指针方向缩放，而不是朝视图中心缩放")
    nav_invert_zoom: bpy.props.BoolProperty(
        name="反转缩放方向", default=False, update=_update_invert_zoom,
        description="反转滚轮和拖动缩放的方向")
    nav_auto_depth: bpy.props.BoolProperty(
        name="绕光标下的点环绕", default=False, update=_update_auto_depth,
        description="环绕和缩放以鼠标指针下的表面为轴心（自动深度）")
    nav_dblclick_all: bpy.props.BoolProperty(
        name="双击中键：缩放至范围", default=False, update=_update_nav_inputs,
        description="双击中键可框选所有对象")

    mouse_orbit: bpy.props.EnumProperty(
        name="环绕按键", default='DEFAULT', update=_update_mouse_orbit,
        items=(('DEFAULT', "保持当前键位映射", "不改变视图的环绕方式"),
               ('MIDDLE', "鼠标中键", "用鼠标中键环绕"),
               ('RIGHT', "鼠标右键", "用鼠标右键环绕（Shift + 右键：平移，Ctrl + 右键：缩放）")),
        description="环绕视图的鼠标按键（在其他编辑器中则执行平移）")
    mouse_menu: bpy.props.EnumProperty(
        name="上下文菜单按键", default='DEFAULT', update=_update_view_keymap, items=MENU_BUTTON_ITEMS,
        description="打开上下文菜单的鼠标按键")
    mouse_middle: bpy.props.EnumProperty(
        name="中键操作", default='DEFAULT', update=_update_view_keymap,
        items=(('DEFAULT', "保持当前键位映射", "不改变鼠标中键（它遵循上方两项设置）"),
               ('NONE', "无操作", "中键点击不执行任何操作（不再环绕）"),
               ('PAN', "平移", "平移视图"),
               ('ZOOM', "缩放", "缩放视图"),
               ('VIEW_ALL', "全部适配", "显示所有对象"),
               ('VIEW_SELECTED', "适配所选", "将所选对象置于视图中央"),
               ('PERSP', "透视 / 正交", "在透视与正交之间切换"),
               ('CONTEXT_MENU', "上下文菜单", "打开上下文菜单"),
               ('CUSTOM', "自定义命令 / 宏", "运行下方输入的命令")),
        description="鼠标中键的功能。当上方环绕 / 上下文菜单设置占用中键时，它们优先")
    mouse_middle_op: bpy.props.StringProperty(
        name="命令", default="", update=_update_view_keymap,
        description="一条或多条 Blender 命令，用 ';' 分隔，例如 view3d.view_selected ; wm.call_menu(name='VIEW3D_MT_add')。提示：在 Blender 中右键点击按钮 > 复制 Python 命令")
    cmd_line: bpy.props.BoolProperty(
        name="命令行", default=True, update=_update_cmd_line,
        description="在 3D 视口底部显示命令栏：当前工具的提示和选项，以及用于输入命令名的输入框")
    cmd_type: bpy.props.BoolProperty(
        name="快速输入：输入字母即可启动命令", default=False, update=_update_cmd_line,
        description="快速输入：在 3D 视口中输入字母即以该字母启动命令行（回车或空格执行），类似 Rhino / AutoCAD。"
                    "开启期间，字母不再触发 Blender 自带的快捷键；关闭即可恢复（空格仍会打开命令行）")
    cmd_type_ortho: bpy.props.BoolProperty(
        name="2D 视图中的快速输入", default=False, update=_update_cmd_line,
        description="快速输入在正交视图（顶、前、右……）中自动开启，类似 AutoCAD；回到透视视图时自动关闭，"
                    "此时字母保留 Blender 快捷键。快速输入按钮始终是所有视图的手动开关")
    ortho_wire: bpy.props.BoolProperty(
        name="2D 视图默认线框", default=True,
        description="切换到正交视图（顶、前、右……）时，视口会切换为线框，像 2D 图纸一样。这只是初始着色："
                    "你仍可在 2D 视图中更改。回到透视视图时会恢复原来的着色")
    cmd_size: bpy.props.IntProperty(
        name="命令栏大小", default=100, min=40, max=250, subtype='PERCENTAGE', update=_update_cmd_line,
        description="命令栏文字和胶囊背景的大小（如果在屏幕上显得太大，可调低）")
    mode_icons: bpy.props.BoolProperty(
        name="模式栏：仅显示图标", default=False, update=_update_cmd_line,
        description="始终以图标显示 3D 视口右下角的模式按钮（网格捕捉、正交、极轴、对象捕捉、智能追踪、Gizmo、自动构造平面、快速输入），即使视口很宽。关闭：显示名称，仅在视口变窄时变为图标")
    cmd_key: bpy.props.EnumProperty(
        name="打开按键", items=CMD_KEY_ITEMS, default='SPACE', update=_update_cmd_line,
        description="在 3D 视口中打开命令行的按键")
    curve_points: bpy.props.BoolProperty(
        name="显示所选曲线的控制点", default=True,
        description="在 3D 视口中显示所选曲线的锚点 / 控制点，类似 Rhino 的「显示点」（Tab：编辑）")
    rclick_enter: bpy.props.BoolProperty(
        name="启用快速次要键点击作为回车键", default=True,
        description="默认情况下，次要键点击（右键）显示上下文菜单。"
                    "启用：命令运行期间快速右键相当于回车键；拖动仍会环绕")
    mouse_menu_tol: bpy.props.IntProperty(
        name="移动容差", default=6, min=1, max=50, subtype='PIXEL', update=_update_nav_inputs,
        description="右键期间鼠标可移动的像素数，超过后才视为拖动（环绕）")

    # ---- Préférences : une section par sujet, dans l'ordre où l'on s'en sert ----
    # Chaque section est un panneau repliable : ouvertes, celles que l'on règle en arrivant (préréglages, apparence,
    # navigation, ligne de commande) ; fermées, celles que l'on ne touche qu'une fois (outils, performances, DXF, raccourcis).

    def _panel(self, layout, key, title, closed=False):
        header, body = layout.panel("dessin_prefs_" + key, default_closed=closed)
        header.label(text=title)
        return body

    def _split(self, layout):
        """Colonne à libellés alignés (comme le reste des préférences de Blender)."""
        col = layout.column()
        col.use_property_split = True
        col.use_property_decorate = False
        return col

    def _draw_presets(self, layout):
        now = workflow_preset_of(self)
        layout.label(text="一键匹配你的使用习惯。预设只设置下方仍可编辑的选项。当前工作流：" + (dict(PRESET_STYLES)[now] if now else "自定义"), icon='INFO')
        row = layout.row(align=True)
        row.label(text="工作流")
        for style, name in PRESET_STYLES:
            op = row.operator(DESSIN_OT_apply_preset.bl_idname, text=name, depress=(now == style))
            op.style = style
        if now != 'BLENDER':
            self._draw_quick_type_hint(layout)

    def _draw_quick_type_hint(self, layout):
        """Rappel de l'état de Quick Type sous les préréglages : beaucoup ne voient pas pourquoi les lettres ne
        lancent plus les raccourcis de Blender (ou l'inverse). Deux lignes : un libellé ne passe pas à la ligne."""
        col = layout.column(align=True)
        if self.cmd_type:
            col.label(text="快速输入已开启：在视口中输入字母会启动命令，因此字母不再触发 Blender 快捷键。", icon='EVENT_Q')
            col.label(text="要恢复 Blender 快捷键，请关闭命令行末尾的快速输入开关，或按 Shift + Q。", icon='BLANK1')
        elif self.cmd_type_ortho:
            col.label(text="2D 视图中的快速输入已开启：输入字母会启动命令，而不是 Blender 快捷键。", icon='EVENT_Q')
            col.label(text="要更改它，请使用命令行末尾的快速输入开关，或按 Shift + Q。",
                      icon='BLANK1')
        else:
            kname = {k: n for k, n, _d in CMD_KEY_ITEMS}.get(self.cmd_key, "")
            col.label(text="快速输入已关闭：字母保留 Blender 快捷键" +
                           ("，" + kname + " 打开命令行。" if self.cmd_key != 'NONE' else "。"),
                      icon='EVENT_Q')
            col.label(text="要输入首字母启动命令，请打开命令行末尾的快速输入开关，或按 Shift + Q。", icon='BLANK1')

    def _draw_appearance(self, layout):
        col = layout.column(align=True)        # (deux lignes : un libellé de Blender ne passe pas à la ligne)
        col.label(text="Wanderer 主题已不再包含在插件中。", icon='INFO')
        col.label(text="可从 Blender 扩展网站（extensions.blender.org）或插件旁的 GitHub 发布页获取，", icon='BLANK1')
        col.label(text="然后在偏好设置 > 主题中选择一个。", icon='BLANK1')
        col = self._split(layout)
        col.prop(self, "icon_palette")
        col.prop(self, "language")
        if lang() != pref_applied_language():
            layout.label(text="正在应用语言…如果名称未改变，请重启 Blender。", icon='INFO')
        else:
            layout.label(text="语言会立即应用。如果名称仍是旧语言，请重启 Blender。")
        layout.prop(self, "rich_tooltips")

    def _draw_navigation(self, layout):
        col = self._split(layout)
        col.prop(self, "nav_style")
        col.prop(self, "nav_zoom_cursor")
        col.prop(self, "nav_invert_zoom")
        col.prop(self, "nav_auto_depth")
        col.prop(self, "nav_dblclick_all")
        layout.separator()
        layout.label(text="鼠标按键")
        col = self._split(layout)                 # même colonne de libellés pour les trois réglages
        col.prop(self, "mouse_orbit")
        row = col.row(heading="上下文菜单按键")
        row.menu(DESSIN_MT_mouse_menu.bl_idname, text=next(n for i, n, _d in MENU_BUTTON_ITEMS if i == self.mouse_menu))
        if self.mouse_menu == 'RIGHT_CLICK':
            col.prop(self, "mouse_menu_tol", text="移动容差（像素）")
        col.prop(self, "mouse_middle")
        if self.mouse_middle == 'DEFAULT' and self.nav_style == 'RHINO' and self.mouse_orbit == 'RIGHT':
            col.label(text="Rhino 风格：中键无操作（环绕和平移使用右键）", icon='INFO')
        if self.mouse_middle == 'CUSTOM':
            col.prop(self, "mouse_middle_op")
        layout.label(text="默认情况下，次要键点击（右键）显示上下文菜单。")
        layout.prop(self, "rclick_enter")         # hors de la colonne « property split » : case alignée à gauche
        if mouse_conflict():
            layout.label(text="环绕和上下文菜单使用同一按键：上下文菜单优先。", icon='ERROR')
        if self.mouse_middle != 'DEFAULT' and 'MIDDLE' in (self.mouse_orbit, self.mouse_menu):
            layout.label(text="中键已被上方的环绕/上下文菜单设置占用。", icon='ERROR')
        layout.separator()
        layout.prop(self, "quad_shared_bars")
        layout.label(text="正交侧视图（前、顶、右……）中，环绕键用于平移，与 Rhino 和 AutoCAD 相同")
        row = layout.row()
        row.prop(self, "view_persp")
        sub = row.row()
        sub.enabled = self.view_persp
        sub.prop(self, "view_persp_mods", text="")
        layout.label(text="侧视图中，按住上方选定的按键加环绕键即可环绕（未修改时即中键）。透视视图仍照常环绕。")

    def _draw_command_line(self, layout):
        layout.label(text="输入命令名或别名，然后回车或空格，与 AutoCAD 和 Rhino 类似。", icon='INFO')
        layout.prop(self, "cmd_line")
        col = layout.column(align=True)
        col.enabled = self.cmd_line
        col.prop(self, "cmd_type")
        col.prop(self, "cmd_type_ortho")
        layout.prop(self, "ortho_wire")
        col.prop(self, "cmd_key")
        col.prop(self, "cmd_size")
        layout.prop(self, "mode_icons")           # (la barre de modes reste affichée sans la ligne de commande)
        layout.label(text="示例：rec、c、pl、m、trim、zoom · Tab 补全 · 空行上按回车/空格"
                          "重复上一条命令。")
        layout.separator()
        layout.label(text="自定义别名，类似 AutoCAD 和 Rhino 的 AliasEdit（命令行：aliasedit）。它们优先于内置别名。", icon='INFO')
        draw_aliases(layout, self)

    def _draw_drawing(self, layout):
        col = self._split(layout)
        col.prop(self, "cursor_style")
        row = col.row()
        row.enabled = self.cursor_style == 'AUTOCAD'
        row.prop(self, "cursor_size")
        col.prop(self, "cursor_pick")
        col.prop(self, "cursor_color")
        layout.separator()
        col = layout.column(align=True)
        col.prop(self, "curve_points")
        col.prop(self, "light_preview")
        col.prop(self, "enter_last")
        col.prop(self, "esc_deselect")
        col.prop(self, "auto_idle")

    def _draw_gumball(self, layout):
        col = layout.column(align=True)
        col.prop(self, "copy_key")
        if self.copy_key == 'ALT' and _alt_emulates_mouse():
            col.label(text="Alt 也模拟中键（Blender：输入 > 模拟三键鼠标）：请使用 Shift，或更改该设置", icon='ERROR')
        col.prop(self, "gumball_rot90")
        col.prop(self, "gumball_mirror")
        col.prop(self, "gumball_step")
        col.prop(self, "gumball_line")
        col.prop(self, "gumball_reach")
        col.prop(self, "gumball_snap_from")
        col.label(text="大小：侧栏 Wanderer 标签的 Gizmo 面板。")

    def _draw_toolbar(self, layout):
        layout.prop(self, "show_toolbar_tools")
        layout.prop(self, "remap_grs")
        layout.label(text="选择按钮旁的 W 按钮可在 Wanderer 工具与 Blender 工具之间切换工具栏。", icon='INFO')
        layout.separator()
        layout.label(text="工具栏中的 Wanderer 工具（勾选 = 显示；隐藏的工具仍保留在命令行和 Wanderer 标签中）")
        self._draw_toolbar_families(layout)
        layout.separator()
        layout.label(text="Blender 主工具栏工具（勾选 = 显示）")
        col = layout.column(align=True)
        for key in list(HIDE_NATIVE_PREFIXES) + list(HIDE_TOOL_GROUPS):
            col.prop(self, key)

    def _draw_toolbar_families(self, layout):
        from .layers import tool_families, tool_short_labels
        fams = [(t, [c for c in cl if c.bl_idname != "dessin.toolbar_switch"]) for t, cl in tool_families()]
        labels = tool_short_labels(fams)
        hidden = set(_csv(self.toolbar_hidden))
        opened = set(_csv(self.toolbar_open))
        col = layout.column(align=True)
        col.active = self.show_toolbar_tools
        for title, classes in fams:
            ids, seen = [], set()
            for c in classes:
                if c.bl_idname not in seen:
                    seen.add(c.bl_idname)
                    ids.append((c.bl_idname, labels.get(c.bl_idname, c.bl_label)))
            shown = [i for i, _l in ids if i not in hidden]
            box = col.box()
            row = box.row(align=True)
            is_open = title in opened
            row.operator(DESSIN_OT_toolbar_fold.bl_idname, text="", emboss=False,
                         icon='DISCLOSURE_TRI_DOWN' if is_open else 'DISCLOSURE_TRI_RIGHT').family = title
            all_on = len(shown) == len(ids)
            op = row.operator(DESSIN_OT_toolbar_show.bl_idname, text="", emboss=False,
                              icon='CHECKBOX_HLT' if shown else 'CHECKBOX_DEHLT')
            op.ids = ",".join(i for i, _l in ids)
            op.show = not all_on
            row.label(text=f"{title}  ({len(shown)}/{len(ids)})")
            if not is_open:
                continue
            grid = box.grid_flow(row_major=True, columns=3, even_columns=True, align=True)
            for tid, lab in ids:
                on = tid not in hidden
                op = grid.operator(DESSIN_OT_toolbar_show.bl_idname, text=lab, emboss=False,
                                   icon='CHECKBOX_HLT' if on else 'CHECKBOX_DEHLT')
                op.ids = tid
                op.show = not on

    def _draw_performance(self, layout):
        col = layout.column(align=True)
        col.prop(self, "snap_budget")
        col.label(text="超大场景：光标经过重型对象时才读取。0 = 不限制。")
        col = layout.column(align=True)
        col.prop(self, "curve_quality")
        col.label(text="挤出、平面曲面、旋转、修剪等生成的圆、圆弧和曲线的边数…")
        layout.prop(self, "far_warning")

    def _draw_shortcuts(self, layout):
        top = layout.row(align=True)
        top.prop(self, "search", icon='VIEWZOOM', text="")
        top.operator(DESSIN_OT_shortcuts_clear.bl_idname, icon='X', text="全部清除")
        layout.label(text="快捷键：点击字段后按键（在字段上按退格清除）。它们会从 3D 视口切换到对应工具。")
        flt = self.search.strip().lower()
        for section, tools in shortcut_tools():
            rows = [(lab, tid) for lab, tid in tools if flt in lab.lower() or flt in section.lower()]
            if not rows:
                continue
            box = layout.box()
            head = box.split(factor=0.4)
            head.label(text=section)
            sub = head.row()
            for _km, title in SHORTCUT_MODES:
                sub.label(text=title)
            for lab, tid in rows:
                line = box.split(factor=0.4)
                line.label(text=lab)
                keys = line.row(align=True)
                for km_name, _title in SHORTCUT_MODES:
                    kmi = user_shortcut(km_name, tid)
                    if kmi is None:
                        keys.label(text="—")
                    else:
                        cell = keys.row(align=True)
                        cell.active = kmi.active
                        cell.prop(kmi, "type", text="", full_event=True)

    PANELS = (("presets", "预设", False, "_draw_presets"),
              ("appearance", "外观：图标与语言", False, "_draw_appearance"),
              ("navigation", "导航与鼠标", False, "_draw_navigation"),
              ("command", "命令行与别名", False, "_draw_command_line"),
              ("drawing", "绘图：十字光标与行为", True, "_draw_drawing"),
              ("gumball", "Gizmo", True, "_draw_gumball"),
              ("toolbar", "工具栏", True, "_draw_toolbar"),
              ("perf", "性能与精度", True, "_draw_performance"),
              ("shortcuts", "快捷键", True, "_draw_shortcuts"))

    def draw(self, context):
        layout = self.layout
        top = layout.row()
        top.alignment = 'RIGHT'
        top.operator(DESSIN_OT_prefs_reset.bl_idname, icon='LOOP_BACK')
        for key, title, closed, fn in self.PANELS:
            body = self._panel(layout, key, title, closed)
            if body is not None:
                getattr(self, fn)(body)


def _late_imports():
    """Noms définis dans des modules chargés après celui-ci : ils ne servent qu'à l'exécution des outils."""
    global HIDE_NATIVE_PREFIXES, HIDE_TOOL_GROUPS, _update_toolbar_filter
    from .registration import HIDE_NATIVE_PREFIXES, HIDE_TOOL_GROUPS, _update_toolbar_filter
