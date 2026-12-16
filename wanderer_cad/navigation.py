"""Wanderer CAD : Raccourcis, navigation à la souris et au pavé tactile."""

import bpy
import math
import time
from mathutils import Quaternion

from .core import tag_view
from .core import LAST_VIEW3D, pref, shift_held_set
from .drawing import find_window_region
from .selection import _SUBOBJ
from .layers import tool_families
from .gumball_handles import _update_native_gizmos


# ---- raccourcis clavier réglables (Préférences > Add-ons > Wanderer) ----
SHORTCUT_MODES = (("Object Mode", "Object"), ("Mesh", "Edit"))   # (keymap Blender, titre de la colonne)
_KEYMAPS = []   # (keymap, item) enregistrés dans la configuration « addon »


def shortcut_tools():
    """[(section, [(libellé, idname_outil)])] : les mêmes familles que l'onglet Tools et la barre d'outils."""
    return [(title, [(c.bl_label, c.bl_idname) for c in classes]) for title, classes in tool_families()]


def register_shortcuts():
    wm = bpy.context.window_manager
    kc = wm.keyconfigs.addon if wm is not None else None
    if kc is None:
        return
    for km_name, _title in SHORTCUT_MODES:
        km = kc.keymaps.new(name=km_name, space_type='EMPTY')
        for _sec, tools in shortcut_tools():
            for _label, idname in tools:
                kmi = km.keymap_items.new("wm.tool_set_by_id", 'NONE', 'PRESS')   # aucune touche par défaut
                kmi.properties.name = idname
                _KEYMAPS.append((km, kmi, km.name, kmi.idname))
    try:
        wm.keyconfigs.update()   # synchronise tout de suite la configuration utilisateur
    except (AttributeError, RuntimeError):
        pass


def unregister_shortcuts():
    from .keymap_safe import remove_keymap_items
    remove_keymap_items(_KEYMAPS)


def user_shortcut(km_name, tool_id):
    """L'entrée de la configuration utilisateur (celle que l'on modifie ; Blender la mémorise)."""
    try:
        kc = bpy.context.window_manager.keyconfigs.user
        km = kc.keymaps.get(km_name) if kc is not None else None
        if km is None:
            return None
        for kmi in km.keymap_items:
            if kmi.idname == "wm.tool_set_by_id" and kmi.properties is not None:
                if getattr(kmi.properties, "name", None) == tool_id:
                    return kmi
    except (AttributeError, RuntimeError, ReferenceError):
        pass
    return None


class DESSIN_OT_shortcuts_clear(bpy.types.Operator):
    bl_idname = "dessin.shortcuts_clear"
    bl_label = "Clear all shortcuts"
    bl_description = "Removes every shortcut assigned to the Wanderer tools"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        n = 0
        for km_name, _t in SHORTCUT_MODES:
            for _sec, tools in shortcut_tools():
                for _label, idname in tools:
                    kmi = user_shortcut(km_name, idname)
                    if kmi is not None and kmi.type != 'NONE':
                        kmi.type = 'NONE'
                        n += 1
        self.report({'INFO'}, f"{n} shortcut(s) cleared")
        return {'FINISHED'}


# ---- vues orthogonales : le bouton d'orbite fait le pan (Face, Dessus, Droite...) ----
# touches tenues avec le bouton d'orbite pour sortir d'une vue de côté en orbitant (préférence « view_persp_mods »)
PERSP_MODS = {'ALT': dict(alt=True), 'SHIFT': dict(shift=True), 'CTRL_SHIFT': dict(ctrl=True, shift=True),
              'CTRL_ALT': dict(ctrl=True, alt=True)}


def persp_mods(orbit_alt=False, mtype=None):
    """Touches de l'orbite hors d'une vue de côté. Si Alt est déjà pris pour ce bouton (orbite à Alt + clic gauche, ou
    style de navigation Maya / 3ds Max qui met Alt + molette sur le pan / l'orbite), Ctrl + Maj est utilisé à la place."""
    key = pref("view_persp_mods")
    want = PERSP_MODS.get(key, PERSP_MODS['ALT'])
    taken = (orbit_alt and want.get("alt")) or any(
        t == mtype and all(bool(mods.get(k)) == bool(want.get(k)) for k in ("alt", "ctrl", "shift"))
        for _op, t, mods in NAV_KEYS.get(pref("nav_style"), ()))
    if taken:
        key = 'CTRL_SHIFT'
    return dict(PERSP_MODS.get(key, PERSP_MODS['ALT']))


VIEW_BUTTONS = {'MIDDLE': ('MIDDLEMOUSE', False), 'RIGHT': ('RIGHTMOUSE', False), 'ALT_LEFT': ('LEFTMOUSE', True)}
_VIEW_KEYMAPS = []   # (keymap, item) enregistrés dans la configuration « addon »


def auto_perspective(context):
    """Réglage de Blender Preferences > Navigation > Auto Perspective : en sortant d'une vue de face / dessus, passer en
    perspective. Éteint, l'orbite garde l'orthographique (vue « User Orthographic »), comme dans Blender."""
    try:
        return bool(context.preferences.inputs.use_auto_perspective)
    except AttributeError:
        return True


def in_side_view(context):
    """True dans une vue orthogonale alignée sur un axe (Face, Dessus, Droite, Arrière, Dessous, Gauche)."""
    rv3d = getattr(context, "region_data", None)
    if rv3d is None:
        return False
    try:
        return bool(rv3d.is_orthographic_side_view) and rv3d.view_perspective == 'ORTHO'
    except (AttributeError, ReferenceError):
        return False


STENCIL_MODES = frozenset({'SCULPT', 'PAINT_VERTEX', 'PAINT_WEIGHT', 'PAINT_TEXTURE'})


class DESSIN_OT_orbit_pan(bpy.types.Operator):
    bl_idname = "dessin.orbit_pan"
    bl_label = "Orbit / Pan (pan in orthographic side views)"
    bl_description = "In Front / Top / Right... orthographic views the orbit button pans the view; otherwise it orbits as usual"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D' and context.region_data is not None

    def invoke(self, context, event):
        btn = event.type
        if btn == 'RIGHTMOUSE' and context.mode in STENCIL_MODES:
            # pinceau à texture « Stencil » : le clic droit de Blender déplace le pochoir, on le lui laisse
            try:
                if bpy.ops.brush.stencil_control.poll():
                    return {'PASS_THROUGH'}
            except (AttributeError, RuntimeError):
                pass
        if navigate_or_menu(context, event, lambda c: start_navigation(c, btn)):
            return {'FINISHED'}
        return {'PASS_THROUGH'}      # perspective / vue libre : l'orbite de Blender (ou de votre keymap) s'applique

    def execute(self, context):
        return {'CANCELLED'}


PAN2D_EDITORS = {'IMAGE_EDITOR': ("image", "view_pan"), 'CLIP_EDITOR': ("clip", "view_pan")}   # les autres : view2d.pan
EDITOR_MENUS = {   # menu contextuel de chaque éditeur
    'NODE_EDITOR': "NODE_MT_context_menu", 'DOPESHEET_EDITOR': "DOPESHEET_MT_context_menu", 'GRAPH_EDITOR': "GRAPH_MT_context_menu",
    'NLA_EDITOR': "NLA_MT_context_menu", 'SEQUENCE_EDITOR': "SEQUENCER_MT_context_menu", 'OUTLINER': "OUTLINER_MT_context_menu",
    'TEXT_EDITOR': "TEXT_MT_context_menu", 'CONSOLE': "CONSOLE_MT_context_menu", 'INFO': "INFO_MT_context_menu",
    'FILE_BROWSER': "FILEBROWSER_MT_context_menu"}


def is_pan_area(area):
    return area is not None and area.type != 'VIEW_3D' and area.type not in {'TOPBAR', 'STATUSBAR'}


class DESSIN_OT_pan2d(bpy.types.Operator):
    bl_idname = "dessin.pan2d"
    bl_label = "Pan (Shader / UV editors)"
    bl_description = "The orbit button pans in the Shader and UV editors"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return is_pan_area(context.area)

    def invoke(self, context, event):
        return {'FINISHED'} if navigate_or_menu(context, event, start_navigation) else {'PASS_THROUGH'}

    def execute(self, context):
        return {'CANCELLED'}


def view_snapshot(context):
    """Etat de la vue (pour savoir si un clic droit a vraiment déplacé la vue)."""
    rv3d = context.region_data if context.area is not None and context.area.type == 'VIEW_3D' else None
    if rv3d is not None:
        return ("3d", rv3d.view_rotation.copy(), rv3d.view_location.copy(), float(rv3d.view_distance))
    try:
        v2 = context.region.view2d
        return ("2d", tuple(v2.region_to_view(0, 0)), tuple(v2.region_to_view(100, 100)))
    except (AttributeError, RuntimeError, ReferenceError):
        return None


def view_moved(a, b):
    if a is None or b is None or a[0] != b[0]:
        return True
    if a[0] == "3d":
        return (abs(a[1].dot(b[1])) < 0.99999 or (a[2] - b[2]).length > 1e-4 * max(a[3], 1e-6) or abs(a[3] - b[3]) > 1e-4 * max(a[3], 1e-6))
    return any(abs(x - y) > 1e-6 for p, q in zip(a[1:], b[1:]) for x, y in zip(p, q))


def navigate_or_menu(context, event, start):
    """Clic droit style Rhino : glisser = orbite / pan, simple clic (relâché sans que la vue ait bougé) = menu contextuel.
    Blender n'envoie pas d'évènement CLICK quand le PRESS est déjà traité : on surveille donc la fin du mouvement de vue nous-mêmes."""
    win, area = context.window, context.area
    region = context.region
    watch = pref("mouse_menu") == 'RIGHT_CLICK' and event.type == 'RIGHTMOUSE'
    if not watch:
        return start(context)
    snap0 = view_snapshot(context)
    n0 = len(win.modal_operators)
    if not start(context):
        return False
    n1 = len(win.modal_operators)
    if n1 <= n0 or snap0 is None:
        return True

    def poll():
        try:
            if len(win.modal_operators) >= n1:
                return 0.03                      # bouton encore enfoncé
            with bpy.context.temp_override(window=win, area=area, region=region):
                moved = view_moved(snap0, view_snapshot(bpy.context))
                if not moved:
                    bpy.ops.dessin.context_menu('INVOKE_DEFAULT')
        except (RuntimeError, ReferenceError, AttributeError, TypeError):
            pass
        return None
    bpy.app.timers.register(poll, first_interval=0.05)
    return True


def nav_in_hovered(context, event, fn):
    """Appelle fn(contexte) avec, pour région, la vue 3D sous la souris. Avec 4 vues à l'écran (celles de Wanderer ou le
    Toggle Quad View de Blender), une commande en cours garde pour contexte la vue où elle a démarré : sans cela,
    glisser dans une autre des quatre vues déplacerait la vue de départ."""
    area = getattr(context, "area", None)
    region = None
    try:
        if area is not None and event is not None:
            x, y = event.mouse_x, event.mouse_y
            region = find_window_region(area, x, y)
            if region is None:          # 4 vues séparées : la commande a suivi la souris dans une autre vue 3D
                for a in context.screen.areas:
                    if a.type == 'VIEW_3D':
                        region = find_window_region(a, x, y)
                        if region is not None:
                            area = a
                            break
        cur = context.region
        same = region is None or cur is None or region.as_pointer() == cur.as_pointer()
    except (AttributeError, ReferenceError):
        same = True
    if same:
        return fn(context)
    try:
        ov = context.temp_override(area=area, region=region)
        ov.__enter__()
    except (TypeError, RuntimeError, AttributeError):
        return fn(context)
    try:
        return fn(bpy.context)
    finally:
        ov.__exit__(None, None, None)


def start_navigation(context, button=None):
    """Lance le pan (vues orthogonales alignées) ou l'orbite choisis. False : laisser Blender / votre keymap faire l'orbite."""
    area_type = context.area.type if context.area is not None else ''
    if area_type and area_type != 'VIEW_3D':        # tous les autres éditeurs : le bouton d'orbite fait le pan
        cat, name = PAN2D_EDITORS.get(area_type, ("view2d", "pan"))
        try:
            getattr(getattr(bpy.ops, cat), name)('INVOKE_DEFAULT')
            return True
        except RuntimeError:
            return False
    if side_pan_on(context) and in_side_view(context):
        try:
            bpy.ops.view3d.move('INVOKE_DEFAULT')
            return True
        except RuntimeError:
            pass
    if pref("mouse_orbit") != 'DEFAULT' or pref("mouse_menu") == 'RIGHT_CLICK':
        try:
            bpy.ops.view3d.rotate('INVOKE_DEFAULT')
            return True
        except RuntimeError:
            pass
    return False


class DESSIN_OT_orbit_hold(bpy.types.Operator):
    bl_idname = "dessin.orbit_hold"
    bl_label = "Orbit / Pan, hold for Context Menu"
    bl_description = "Drag with the orbit button to orbit (pan in side views, Shader and UV editors). Click and release without moving to open the context menu"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        if context.area is None:
            return False
        return is_pan_area(context.area) or (context.area.type == 'VIEW_3D' and context.region_data is not None)

    def invoke(self, context, event):
        self._btn = event.type
        self._x, self._y = event.mouse_x, event.mouse_y
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _menu(self, context):
        try:
            bpy.ops.dessin.context_menu('INVOKE_DEFAULT')
        except RuntimeError:
            pass
        return {'FINISHED'}

    def modal(self, context, event):
        if event.type == 'MOUSEMOVE':
            tol = max(1, pref("mouse_menu_tol"))
            if abs(event.mouse_x - self._x) > tol or abs(event.mouse_y - self._y) > tol:
                if not start_navigation(context, self._btn):
                    try:
                        bpy.ops.view3d.rotate('INVOKE_DEFAULT')
                    except RuntimeError:
                        pass
                return {'FINISHED'}
            return {'RUNNING_MODAL'}
        if event.type == self._btn and event.value == 'RELEASE':
            return self._menu(context)          # clic relâché sans avoir bougé : menu contextuel
        if event.type == 'ESC':
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}

    def execute(self, context):
        return {'CANCELLED'}


class DESSIN_OT_trackpad_pan(bpy.types.Operator):
    bl_idname = "dessin.trackpad_pan"
    bl_label = "Trackpad orbit -> pan (orthographic side views)"
    bl_description = "Two-finger trackpad gesture pans in Front / Top / Right... orthographic views instead of orbiting"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D' and context.region_data is not None

    def invoke(self, context, event):
        if not (side_pan_on(context) and in_side_view(context)):
            return {'PASS_THROUGH'}
        region, rv3d = context.region, context.region_data
        dx = event.mouse_x - event.mouse_prev_x           # défilement du trackpad : delta = position - position précédente
        dy = event.mouse_y - event.mouse_prev_y
        if dx or dy:
            try:
                from .view3d_safe import region_2d_to_location_3d
                c = (region.width / 2.0, region.height / 2.0)
                p0 = region_2d_to_location_3d(region, rv3d, c, rv3d.view_location)
                p1 = region_2d_to_location_3d(region, rv3d, (c[0] + dx, c[1] + dy), rv3d.view_location)
                rv3d.view_location = rv3d.view_location - (p1 - p0)    # le contenu suit les doigts
            except (RuntimeError, ReferenceError, AttributeError):
                return {'PASS_THROUGH'}
        return {'FINISHED'}                                # un seul geste, rien de modal : plus de pan qui reste collé

    def execute(self, context):
        return {'CANCELLED'}


class DESSIN_OT_trackpad_persp(bpy.types.Operator):
    bl_idname = "dessin.trackpad_persp"
    bl_label = "Trackpad orbit out of a side view (Alt or Ctrl + Shift + two fingers, see Preferences)"
    bl_description = ("In Front / Top / Right... orthographic views, the keys chosen in Preferences (Alt by default) + two-finger gesture orbits. The view switches to "
                      "perspective only if Auto Perspective is on in Preferences > Navigation")
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D' and context.region_data is not None

    def invoke(self, context, event):
        rv3d = context.region_data
        if rv3d.view_perspective == 'CAMERA':
            return {'PASS_THROUGH'}
        if in_side_view(context) and auto_perspective(context):
            rv3d.view_perspective = 'PERSP'
        dx = event.mouse_x - event.mouse_prev_x
        dy = event.mouse_y - event.mouse_prev_y
        k = 0.005
        q = Quaternion((0.0, 0.0, 1.0), -dx * k) @ rv3d.view_rotation @ Quaternion((1.0, 0.0, 0.0), dy * k)
        rv3d.view_rotation = q.normalized()
        return {'FINISHED'}

    def execute(self, context):
        return {'CANCELLED'}


class DESSIN_OT_orbit_persp(bpy.types.Operator):
    bl_idname = "dessin.orbit_persp"
    bl_label = "Orbit out of a side view (from orthographic side views)"
    bl_description = ("In Front / Top / Right... orthographic views, the keys chosen in Preferences (Alt by default) + the orbit button orbits. The view switches to "
                      "perspective only if Auto Perspective is on in Preferences > Navigation")
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D' and context.region_data is not None

    def invoke(self, context, event):
        if not in_side_view(context):
            return {'PASS_THROUGH'}
        try:
            if auto_perspective(context):
                context.region_data.view_perspective = 'PERSP'
            bpy.ops.view3d.rotate('INVOKE_DEFAULT')       # sinon Blender garde l'orthographique : vue « User Orthographic »
        except (RuntimeError, AttributeError):
            return {'PASS_THROUGH'}
        return {'FINISHED'}

    def execute(self, context):
        return {'CANCELLED'}


CONTEXT_MENUS = {
    'OBJECT': "VIEW3D_MT_object_context_menu", 'EDIT_MESH': "VIEW3D_MT_edit_mesh_context_menu",
    'EDIT_CURVE': "VIEW3D_MT_edit_curve_context_menu", 'EDIT_SURFACE': "VIEW3D_MT_edit_curve_context_menu",
    'EDIT_ARMATURE': "VIEW3D_MT_armature_context_menu", 'POSE': "VIEW3D_MT_pose_context_menu",
    'EDIT_TEXT': "VIEW3D_MT_edit_font_context_menu", 'EDIT_METABALL': "VIEW3D_MT_edit_metaball_context_menu",
    'EDIT_LATTICE': "VIEW3D_MT_edit_lattice_context_menu",
    'PARTICLE': "VIEW3D_MT_particle_context_menu", 'EDIT_CURVES': "VIEW3D_MT_edit_curves_context_menu",
    'EDIT_GREASE_PENCIL': "VIEW3D_MT_greasepencil_edit_context_menu",
}
# modes où le clic droit de Blender ouvre un panneau (réglages du pinceau) et non un menu
CONTEXT_PANELS = {
    'SCULPT': "VIEW3D_PT_sculpt_context_menu", 'PAINT_VERTEX': "VIEW3D_PT_paint_vertex_context_menu",
    'PAINT_WEIGHT': "VIEW3D_PT_paint_weight_context_menu", 'PAINT_TEXTURE': "VIEW3D_PT_paint_texture_context_menu",
    'PAINT_GREASE_PENCIL': "VIEW3D_PT_greasepencil_draw_context_menu",
    'SCULPT_GREASE_PENCIL': "VIEW3D_PT_greasepencil_sculpt_context_menu",
    'WEIGHT_GREASE_PENCIL': "VIEW3D_PT_greasepencil_weight_context_menu",
    'VERTEX_GREASE_PENCIL': "VIEW3D_PT_greasepencil_vertex_paint_context_menu",
}


class DESSIN_OT_context_menu(bpy.types.Operator):
    bl_idname = "dessin.context_menu"
    bl_label = "Context Menu (mouse button chosen in the preferences)"
    bl_description = "Opens the context menu of the current mode"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type not in {'TOPBAR', 'STATUSBAR'}

    def invoke(self, context, event):
        if context.area.type == 'IMAGE_EDITOR':
            name = "IMAGE_MT_uvs_context_menu" if getattr(context.space_data, "mode", '') == 'UV' else None
        elif context.area.type == 'VIEW_3D':
            panel = CONTEXT_PANELS.get(context.mode)
            if panel is not None:               # Sculpt, peinture : le panneau du pinceau, comme le clic droit de Blender
                if not hasattr(bpy.types, panel):
                    return {'PASS_THROUGH'}
                try:
                    bpy.ops.wm.call_panel(name=panel)
                except RuntimeError:
                    return {'PASS_THROUGH'}
                return {'FINISHED'}
            name = CONTEXT_MENUS.get(context.mode)
        else:
            name = EDITOR_MENUS.get(context.area.type)
        if name is None or not hasattr(bpy.types, name):
            return {'PASS_THROUGH'}
        try:
            bpy.ops.wm.call_menu(name=name)
        except RuntimeError:
            return {'PASS_THROUGH'}
        return {'FINISHED'}

    def execute(self, context):
        return {'CANCELLED'}


_CUR = {"key": None}


def tool_cursor_of(context, mode):
    """Curseur de l'outil actif de la vue 3D dans ce mode ('DEFAULT', 'NONE' pour les outils de tracé, 'CROSSHAIR'...)."""
    try:
        from bl_ui.space_toolsystem_common import ToolSelectPanelHelper
        cls = ToolSelectPanelHelper._tool_class_from_space_type('VIEW_3D')
        item = cls._tool_get_active(context, 'VIEW_3D', mode)[0]
    except (AttributeError, ImportError, RuntimeError, TypeError, KeyError):
        return None
    if item is None:
        return None
    return getattr(item, "cursor", None) or 'DEFAULT'


def tool_cursor_watch(context):
    """Le mode ou l'outil actif vient de changer (Échap, un menu qui passe en mode Édition comme « Add Curve as Bevel »,
    Tab...) : la forme du curseur suit tout de suite l'outil. Blender ne la recalcule qu'en changeant de région : sans
    cela, le curseur d'un outil de tracé (masqué, remplacé par le réticule) restait sur l'outil Select, donc invisible.
    Retourne le curseur posé, ou None."""
    try:
        win, mode = context.window, context.mode
        tool = context.workspace.tools.from_space_view3d_mode(mode, create=False)
        key = (win.as_pointer(), mode, getattr(tool, "idname", None))
    except (AttributeError, ReferenceError, RuntimeError, TypeError):
        return None
    if key == _CUR["key"]:
        return None
    first = _CUR["key"] is None
    _CUR["key"] = key
    if first:
        return None                        # (premier passage : rien n'a changé, Blender a posé le bon curseur)
    cur = tool_cursor_of(context, mode)
    if cur is None:
        return None
    try:
        win.cursor_set(cur)
    except (AttributeError, ReferenceError, RuntimeError, TypeError, ValueError):
        return None
    return cur


class DESSIN_OT_mouse_track(bpy.types.Operator):
    """Suit la souris au-dessus des boutons de la barre du bas / de la ligne de commande (survol, info-bulles) quand aucun outil n'est armé."""
    bl_description = "Follows the mouse over the bottom bar and the command line (hover, tooltips)"
    bl_idname = "dessin.mouse_track"
    bl_label = "Track the mouse over the bar"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D'

    def invoke(self, context, event):
        area = context.area
        ptr = area.as_pointer()
        if _SUBOBJ["objs"] and context.mode not in {'EDIT_MESH', 'EDIT_CURVE'}:
            _SUBOBJ["objs"] = set()        # sorti de l'Édition autrement (Tab) : Échap redevient normal
        tool_cursor_watch(context)
        shift_held_set(event.shift)       # Maj relâché sans que la touche soit vue (autre fenêtre, champ texte) : rattrapé
        try:
            LAST_VIEW3D[0] = context.area.as_pointer()      # Edit Group : vue où l'on travaille
        except (AttributeError, ReferenceError):
            pass
        hot = _CMD.setdefault("hot", {})
        try:
            hit = cmd_hit(area, event.mouse_x, event.mouse_y)
            if hit is not None:
                region = find_window_region(area, event.mouse_x, event.mouse_y)
                _CMD["mouse"][ptr] = (event.mouse_x - region.x, event.mouse_y - region.y)
                _CMD.setdefault("mouse_org", {})[ptr] = (region.x, region.y)
                _CMD.setdefault("mouse_t", {})[ptr] = time.monotonic()
                hot[ptr] = True
                tag_view(area)
            elif hot.pop(ptr, False):        # la souris vient de quitter la barre : on efface le survol
                _CMD["mouse"].pop(ptr, None)
                tag_view(area)
        except (AttributeError, ReferenceError, RuntimeError):
            pass
        return {'CANCELLED', 'PASS_THROUGH'}

    def execute(self, context):
        return {'CANCELLED'}


class DESSIN_OT_mouse_block(bpy.types.Operator):
    bl_idname = "dessin.mouse_block"
    bl_label = "Unused mouse button"
    bl_description = "Swallows the click of a mouse button whose action was moved elsewhere in the preferences"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D'

    def invoke(self, context, event):
        return {'FINISHED'}

    def execute(self, context):
        return {'CANCELLED'}


MIDDLE_OPS = {'PAN': "view3d.move", 'ZOOM': "view3d.zoom", 'VIEW_ALL': "view3d.view_all",
              'VIEW_SELECTED': "view3d.view_selected", 'PERSP': "view3d.view_persportho"}


def run_macro(text, report=None):
    """Exécute une ou plusieurs commandes Blender séparées par « ; », par ex.
    view3d.view_selected ; wm.call_menu(name='VIEW3D_MT_add'). Retourne le nombre de commandes lancées."""
    import ast
    done = 0
    for part in [t.strip() for t in text.split(";") if t.strip()]:
        try:
            node = ast.parse(part if "(" in part else part + "()", mode="eval").body
            if not isinstance(node, ast.Call):
                raise ValueError
            path, f = [], node.func
            while isinstance(f, ast.Attribute):
                path.append(f.attr)
                f = f.value
            if isinstance(f, ast.Name):
                path.append(f.id)
            path = path[::-1]
            if path[:2] == ['bpy', 'ops']:
                path = path[2:]
            if len(path) != 2:
                raise ValueError
            kwargs = {k.arg: ast.literal_eval(k.value) for k in node.keywords if k.arg}
            fn = getattr(getattr(bpy.ops, path[0]), path[1])
            fn('INVOKE_DEFAULT', **kwargs)
            done += 1
        except (SyntaxError, ValueError, TypeError, AttributeError, RuntimeError):
            if report:
                report({'WARNING'}, f"Cannot run: {part}")
    return done


def effective_middle():
    """Action du bouton du milieu : celle des préférences ; avec le style Rhino (orbite au clic droit) et « Keep current keymap »,
    le bouton du milieu ne fait plus rien (ni orbite ni pan : tout passe par le clic droit)."""
    mode = pref("mouse_middle")
    if mode == 'DEFAULT' and pref("nav_style") == 'RHINO' and pref("mouse_orbit") == 'RIGHT':
        return 'NONE'
    return mode


class DESSIN_OT_middle_action(bpy.types.Operator):
    bl_idname = "dessin.middle_action"
    bl_label = "Middle Mouse Button Action"
    bl_description = "Runs the action chosen for the middle mouse button in the add-on preferences"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D'

    def invoke(self, context, event):
        mode = effective_middle()
        if mode in MIDDLE_OPS:
            run_macro(MIDDLE_OPS[mode])
        elif mode == 'CONTEXT_MENU':
            bpy.ops.dessin.context_menu('INVOKE_DEFAULT')
        elif mode == 'CUSTOM':
            run_macro(pref("mouse_middle_op"), self.report)
        return {'FINISHED'}     # NONE (et toute action) : le clic molette n'orbite plus

    def execute(self, context):
        return {'CANCELLED'}


MOUSE_BUTTONS = {'MIDDLE': ('MIDDLEMOUSE', False), 'RIGHT': ('RIGHTMOUSE', False), 'ALT_RIGHT': ('RIGHTMOUSE', True)}
# keymaps où Blender place le clic droit / la molette : le même réglage doit y être posé pour passer en premier
MOUSE_KEYMAPS = (("3D View", 'VIEW_3D'), ("Object Mode", 'EMPTY'), ("Mesh", 'EMPTY'), ("Curve", 'EMPTY'),
                 ("Armature", 'EMPTY'), ("Pose", 'EMPTY'))


# Autres modes de la vue 3D où Blender pose aussi un clic droit (panneau du pinceau, menu du mode) avant le keymap
# « 3D View » : Sculpt, peinture, Grease Pencil... Seuls les réglages du bouton droit y sont posés (orbite, pan, zoom, menu) :
# les raccourcis de ces modes (pinceaux, molette, lettres) ne sont pas touchés.
MOUSE_KEYMAPS_RIGHT = (("Sculpt", 'EMPTY'), ("Vertex Paint", 'EMPTY'), ("Weight Paint", 'EMPTY'), ("Image Paint", 'EMPTY'),
                       ("Particle", 'EMPTY'), ("Metaball", 'EMPTY'), ("Lattice", 'EMPTY'), ("Font", 'EMPTY'), ("Curves", 'EMPTY'),
                       ("Sculpt Curves", 'EMPTY'), ("Point Cloud", 'EMPTY'),
                       ("Grease Pencil Draw Mode", 'EMPTY'), ("Grease Pencil Edit Mode", 'EMPTY'),
                       ("Grease Pencil Sculpt Mode", 'EMPTY'), ("Grease Pencil Weight Paint", 'EMPTY'),
                       ("Grease Pencil Vertex Paint", 'EMPTY'))


MOUSE_KEYMAPS_2D = (("View2D", 'EMPTY'), ("View2D Buttons List", 'EMPTY'), ("Node Editor", 'NODE_EDITOR'), ("Image", 'IMAGE_EDITOR'),
                    ("UV Editor", 'EMPTY'), ("Clip", 'CLIP_EDITOR'), ("Clip Editor", 'CLIP_EDITOR'), ("Graph Editor", 'GRAPH_EDITOR'),
                    ("Dopesheet", 'DOPESHEET_EDITOR'), ("NLA Editor", 'NLA_EDITOR'), ("Sequencer", 'SEQUENCE_EDITOR'),
                    ("SequencerPreview", 'SEQUENCE_EDITOR'), ("Outliner", 'OUTLINER'), ("Property Editor", 'PROPERTIES'),
                    ("Text", 'TEXT_EDITOR'), ("Console", 'CONSOLE'), ("Info", 'INFO'), ("File Browser", 'FILE_BROWSER'))


def mouse_conflict():
    """True si le menu contextuel et l'orbite sont réglés sur le même bouton."""
    orbit, menu = pref("mouse_orbit"), pref("mouse_menu")
    return orbit != 'DEFAULT' and orbit == menu


# ---- Styles de navigation : (opérateur, bouton, alt, maj, ctrl) ajoutés devant le keymap de Blender ----
NAV_STYLES = (
    ('BLENDER', "Blender", "Middle button orbits, Shift + middle pans, Ctrl + middle zooms"),
    ('RHINO', "Rhino", "Right button orbits (pans in side views), Shift + right pans, Ctrl + right zooms"),
    ('SOLIDWORKS', "SolidWorks", "Middle button rotates, Ctrl + middle pans, Shift + middle zooms"),
    ('AUTOCAD', "AutoCAD / Revit / Inventor / Fusion", "Middle button pans, Shift + middle orbits, wheel zooms"),
    ('MAYA', "Maya / Cinema 4D / Houdini", "Alt + left orbits, Alt + middle pans, Alt + right zooms"),
    ('MAX', "3DS Max", "Middle button pans, Alt + middle orbits, wheel zooms"),
    ('CUSTOM', "Custom", "Use the mouse buttons chosen below"),
)
NAV_KEYS = {
    'SOLIDWORKS': (("view3d.move", 'MIDDLEMOUSE', dict(ctrl=True)), ("view3d.zoom", 'MIDDLEMOUSE', dict(shift=True))),
    'AUTOCAD': (("view3d.rotate", 'MIDDLEMOUSE', dict(shift=True)), ("view3d.move", 'MIDDLEMOUSE', {})),
    'MAYA': (("view3d.rotate", 'LEFTMOUSE', dict(alt=True)), ("view3d.move", 'MIDDLEMOUSE', dict(alt=True)),
             ("view3d.zoom", 'RIGHTMOUSE', dict(alt=True))),
    'MAX': (("view3d.rotate", 'MIDDLEMOUSE', dict(alt=True)), ("view3d.move", 'MIDDLEMOUSE', {})),
}


def apply_nav_inputs():
    """Réglage natif lié au clic droit bref. Les réglages de navigation de Blender (Auto Depth, zoom vers la souris,
    sens du zoom, orbite autour de la sélection) ne sont plus écrasés à l'ouverture : seules les cases de Wanderer
    les changent, une par une, quand vous les cochez."""
    try:
        if pref("mouse_menu") == 'RIGHT_CLICK':
            bpy.context.preferences.inputs.drag_threshold_mouse = pref("mouse_menu_tol")     # seuil clic / glissement
    except (AttributeError, RuntimeError):
        pass


NAV_INPUTS = {"nav_zoom_cursor": ("use_zoom_to_mouse",), "nav_auto_depth": ("use_mouse_depth_navigate",),
              "nav_invert_zoom": ("invert_zoom_wheel", "invert_mouse_zoom")}
_NAV_SYNC = {"on": False}


def nav_input_set(name, value):
    """Écrit dans Blender le réglage natif qui correspond à la case `name` de Wanderer."""
    if _NAV_SYNC["on"]:
        return
    try:
        inp = bpy.context.preferences.inputs
        for attr in NAV_INPUTS[name]:
            setattr(inp, attr, bool(value))
    except (AttributeError, RuntimeError, KeyError):
        pass


def nav_inputs_sync(prefs):
    """À l'ouverture : les cases de Wanderer reprennent les réglages de Blender (rien n'est écrit dans Blender)."""
    if prefs is None:
        return
    _NAV_SYNC["on"] = True
    try:
        inp = bpy.context.preferences.inputs
        for name, attrs in NAV_INPUTS.items():
            v = bool(getattr(inp, attrs[0]))
            if getattr(prefs, name) != v:
                setattr(prefs, name, v)
    except (AttributeError, RuntimeError):
        pass
    finally:
        _NAV_SYNC["on"] = False


def nav_inputs_sync_soon():
    def go():
        try:
            nav_inputs_sync(bpy.context.preferences.addons[__package__].preferences)
        except (KeyError, AttributeError, ReferenceError):
            pass
        return None
    try:
        bpy.app.timers.register(go, first_interval=0.3)
    except (AttributeError, ValueError):
        pass


def register_view_keymap():
    wm = bpy.context.window_manager
    kc = wm.keyconfigs.addon if wm is not None else None
    if kc is None:
        return
    enabled, persp = True, pref("view_persp")      # vues 2D : le bouton d'orbite déplace toujours la vue (#9)
    orbit_sel, menu_sel = pref("mouse_orbit"), pref("mouse_menu")
    # les vues de côté suivent le bouton d'orbite choisi plus haut (« Orbit button ») ; sans choix, le bouton du milieu
    # (Blender convertit lui-même Alt + clic gauche en bouton du milieu quand il émule une souris à 3 boutons)
    orbit_btn = 'MIDDLE' if orbit_sel == 'DEFAULT' else orbit_sel
    menu_btn = menu_sel if menu_sel not in ('DEFAULT', 'RIGHT_CLICK') else None
    middle_on = effective_middle() != 'DEFAULT' and menu_btn != 'MIDDLE' and orbit_sel != 'MIDDLE'
    hold_on = menu_sel == 'RIGHT_CLICK' and orbit_btn == 'RIGHT'     # menu au relâchement du clic droit (sans glisser)
    nav_items = NAV_KEYS.get(pref("nav_style"), ())
    dbl = pref("nav_dblclick_all")
    remap = orbit_sel != 'DEFAULT' or menu_btn is not None or middle_on or hold_on or bool(nav_items) or dbl
    if not enabled and not remap:
        return

    right_only = {n for n, _t in MOUSE_KEYMAPS_RIGHT}

    def add(km, idname, mtype, *args, **kw):
        if km.name in right_only and mtype != 'RIGHTMOUSE':
            return None                 # modes Sculpt / peinture... : seul le bouton droit y est réglé
        kmi = km.keymap_items.new(idname, mtype, *args, **kw)
        _VIEW_KEYMAPS.append((km, kmi, km.name, kmi.idname))
        return kmi

    keymaps = [kc.keymaps.new(name=n, space_type=t) for n, t in (MOUSE_KEYMAPS + MOUSE_KEYMAPS_RIGHT if remap else MOUSE_KEYMAPS[:1])]
    if enabled:
        add(keymaps[0], DESSIN_OT_trackpad_pan.bl_idname, 'TRACKPADPAN', 'ANY')
        if persp:
            add(keymaps[0], DESSIN_OT_trackpad_persp.bl_idname, 'TRACKPADPAN', 'ANY', **persp_mods())
    for km in keymaps:
        for op, mtype, mods in nav_items:
            add(km, op, mtype, 'PRESS', **mods)
        if dbl:
            add(km, "view3d.view_all", 'MIDDLEMOUSE', 'DOUBLE_CLICK')
        if middle_on:
            add(km, DESSIN_OT_middle_action.bl_idname, 'MIDDLEMOUSE', 'PRESS')
            if effective_middle() == 'NONE':      # Maj / Ctrl + molette (pan, zoom natifs de Blender) ne font rien non plus
                for mods in (dict(shift=True), dict(ctrl=True), dict(shift=True, ctrl=True)):
                    add(km, DESSIN_OT_mouse_block.bl_idname, 'MIDDLEMOUSE', 'PRESS', **mods)
        if menu_btn is not None:
            mtype, alt = MOUSE_BUTTONS[menu_btn]
            add(km, DESSIN_OT_context_menu.bl_idname, mtype, 'PRESS', alt=alt)
            if menu_btn != 'RIGHT' and orbit_btn != 'RIGHT':
                add(km, DESSIN_OT_mouse_block.bl_idname, 'RIGHTMOUSE', 'PRESS')   # le clic droit simple ne fait plus rien
        if (menu_btn is not None and menu_btn == orbit_btn) or (middle_on and orbit_btn == 'MIDDLE'):
            continue                                   # le menu / l'action de la molette a priorité sur ce bouton
        if enabled or orbit_sel != 'DEFAULT' or hold_on:
            mtype, alt = VIEW_BUTTONS[orbit_btn]
            add(km, DESSIN_OT_orbit_pan.bl_idname, mtype, 'PRESS', alt=alt)
            if hold_on:         # clic sans glisser : Blender envoie un évènement CLICK au relâchement -> menu contextuel
                add(km, DESSIN_OT_context_menu.bl_idname, mtype, 'CLICK', alt=alt)
            if (enabled or hold_on) and persp:
                pm = persp_mods(alt, mtype)
                with_alt = pm.get("alt", False) and not alt
                pm["alt"] = alt or pm.get("alt", False)
                # avec Alt : seulement en glissant, pour que Alt + clic (centrer la vue sur la souris) reste à Blender ;
                # et pas dans les modes Sculpt / peinture, où Alt + clic droit règle le pochoir du pinceau
                if not (with_alt and km.name in right_only):
                    add(km, DESSIN_OT_orbit_persp.bl_idname, mtype, 'CLICK_DRAG' if with_alt else 'PRESS', **pm)
        if orbit_sel == 'RIGHT':                       # Shift / Ctrl + clic droit : pan / zoom, comme avec la molette
            add(km, "view3d.move", 'RIGHTMOUSE', 'PRESS', shift=True)
            add(km, "view3d.zoom", 'RIGHTMOUSE', 'PRESS', ctrl=True)
    if orbit_sel == 'RIGHT':
        # tous les autres éditeurs (nodes, UV, timeline, outliner...) : le clic droit fait le pan, comme la molette par défaut
        for n, t in MOUSE_KEYMAPS_2D:
            km = kc.keymaps.new(name=n, space_type=t)
            if menu_btn is not None:
                mtype, alt = MOUSE_BUTTONS[menu_btn]
                add(km, DESSIN_OT_context_menu.bl_idname, mtype, 'PRESS', alt=alt)
            if menu_btn != 'RIGHT':
                add(km, DESSIN_OT_pan2d.bl_idname, 'RIGHTMOUSE', 'PRESS')
                if hold_on:
                    add(km, DESSIN_OT_context_menu.bl_idname, 'RIGHTMOUSE', 'CLICK')
    try:
        wm.keyconfigs.update()
    except (AttributeError, RuntimeError):
        pass


def unregister_view_keymap():
    from .keymap_safe import remove_keymap_items
    remove_keymap_items(_VIEW_KEYMAPS)
    try:
        bpy.context.window_manager.keyconfigs.update()   # retire aussi l'entrée de la configuration utilisateur
    except (AttributeError, RuntimeError):
        pass


# ---- G / R / S : Move / Rotate / Scale du Toolkit à la place de ceux de Blender (désactivé par défaut) ----
GRS_SHORTCUTS = (("G", "dessin.deplacer_tool"), ("R", "dessin.rotation_tool"), ("S", "dessin.echelle_tool"))
_GRS_KEYMAPS = []   # (keymap, item) enregistrés dans la configuration « addon »


class DESSIN_OT_grs_key(bpy.types.Operator):
    """G / R / S depuis le keymap des outils du Toolkit : prioritaire sur les raccourcis de Blender (mode Objet compris)."""
    bl_description = "G / R / S from the toolkit tools: Move, Rotate or Scale"
    bl_idname = "dessin.grs_key"
    bl_label = "Switch to Move / Rotate / Scale tool"
    bl_options = {'INTERNAL'}

    tool: bpy.props.StringProperty(options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D'

    def invoke(self, context, event):
        if not pref("remap_grs") or context.mode not in {'OBJECT', 'EDIT_MESH'} or event.ctrl or event.alt or event.shift or event.oskey:
            return {'PASS_THROUGH'}
        from .core import toolbar_blender
        if toolbar_blender(context.area, context.screen):
            return {'PASS_THROUGH'}          # (vue aux outils de Blender : G / R / S de Blender)
        try:
            bpy.ops.wm.tool_set_by_id(name=self.tool)
        except RuntimeError:
            return {'PASS_THROUGH'}
        return {'FINISHED'}

    def execute(self, context):
        return {'CANCELLED'}


def add_grs_to_tool_keymaps(tools):
    """Ajoute G / R / S au keymap de chaque outil du Toolkit (une seule fois par classe)."""
    items = tuple(("dessin.grs_key", {"type": key, "value": 'PRESS'}, {"properties": [("tool", tool)]})
                  for key, tool in GRS_SHORTCUTS)
    for cls in tools:
        if getattr(cls, "_grs_added", False):
            continue
        cls.bl_keymap = tuple(cls.bl_keymap) + items
        cls._grs_added = True


def register_grs_keymap():
    if not pref("remap_grs"):
        return
    wm = bpy.context.window_manager
    kc = wm.keyconfigs.addon if wm is not None else None
    if kc is None:
        return
    for km_name, _title in SHORTCUT_MODES:
        km = kc.keymaps.new(name=km_name, space_type='EMPTY')
        for key, tool in GRS_SHORTCUTS:
            kmi = km.keymap_items.new("wm.tool_set_by_id", key, 'PRESS')
            kmi.properties.name = tool
            _GRS_KEYMAPS.append((km, kmi, km.name, kmi.idname))
    try:
        wm.keyconfigs.update()
    except (AttributeError, RuntimeError):
        pass


def unregister_grs_keymap():
    from .keymap_safe import remove_keymap_items
    remove_keymap_items(_GRS_KEYMAPS)
    try:
        bpy.context.window_manager.keyconfigs.update()   # retire aussi l'entrée de la configuration utilisateur
    except (AttributeError, RuntimeError):
        pass


def _update_grs_keymap(self=None, context=None):
    unregister_grs_keymap()
    register_grs_keymap()


def _update_hide_native(self, context):
    _hide_native_tools()
    _update_native_gizmos()


def _update_view_keymap(self=None, context=None):
    unregister_view_keymap()
    register_view_keymap()


def _update_nav_style(self, context):
    """Un style règle le bouton d'orbite (Rhino) ou ajoute ses propres raccourcis ; « Custom » ne touche à rien."""
    style = self.nav_style
    if style == 'RHINO':
        self.mouse_orbit = 'RIGHT'
        self.mouse_menu = 'RIGHT_CLICK'
        return
    if style != 'CUSTOM' and (self.mouse_orbit != 'DEFAULT' or self.mouse_menu == 'RIGHT_CLICK'):
        self.mouse_menu = 'DEFAULT' if self.mouse_menu == 'RIGHT_CLICK' else self.mouse_menu
        self.mouse_orbit = 'DEFAULT'
        return
    _update_view_keymap()


def _update_cursor(self, context):
    try:
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                area.tag_redraw()
    except (AttributeError, RuntimeError):
        pass


def _update_nav_inputs(self, context):
    apply_nav_inputs()
    _update_view_keymap()


def _update_zoom_cursor(self, context):
    nav_input_set("nav_zoom_cursor", self.nav_zoom_cursor)


def _update_auto_depth(self, context):
    nav_input_set("nav_auto_depth", self.nav_auto_depth)


def _update_invert_zoom(self, context):
    nav_input_set("nav_invert_zoom", self.nav_invert_zoom)


# ---- Named Views (vues nommées, comme dans Rhino) : menu « Named Views » de l'en-tête du viewport 3D ----
BASE_VIEWS = (("Top", 'TOP'), ("Front", 'FRONT'), ("Perspective", None), ("Right", 'RIGHT'),
              ("Bottom", 'BOTTOM'), ("Back", 'BACK'), ("Left", 'LEFT'))
DEFAULT_TABS = "Top,Front,Perspective,Right"       # vues de base affichées en onglets (comme Rhino)
_AXIS_EULER = {'TOP': (0.0, 0.0, 0.0), 'BOTTOM': (math.pi, 0.0, 0.0), 'FRONT': (math.pi / 2, 0.0, 0.0),
               'BACK': (math.pi / 2, 0.0, math.pi), 'LEFT': (math.pi / 2, 0.0, -math.pi / 2),
               'RIGHT': (math.pi / 2, 0.0, math.pi / 2)}
_PERSP_EULER = (math.radians(63.559), 0.0, math.radians(46.692))   # vue par défaut de Blender


def _axis_quat(axis):
    from mathutils import Euler
    return Euler(_AXIS_EULER[axis] if axis else _PERSP_EULER, 'XYZ').to_quaternion()


def detect_axis(quat, tol=1e-3):
    """'TOP', 'FRONT'... si la rotation est exactement une vue alignée sur un axe, sinon None."""
    for axis in _AXIS_EULER:
        q = _axis_quat(axis)
        if abs(abs(q.dot(quat)) - 1.0) < tol:
            return axis
    return None


class DESSIN_OT_zoom_window(bpy.types.Operator):
    """Zoom Window, comme dans Rhino et AutoCAD : un rectangle, et la vue zoome dessus (Ctrl : dézoom). C'est le zoom
    par cadre de Blender (Shift+B), lancé depuis l'outil ; ensuite, retour à l'outil de sélection."""
    bl_idname = "dessin.zoom_window"
    bl_label = "Zoom Window"
    bl_description = "Drag a rectangle: the view zooms on it. Ctrl: zoom out. Then back to Select"
    bl_options = {'INTERNAL'}

    wait: bpy.props.BoolProperty(default=False, options={'SKIP_SAVE', 'HIDDEN'})   # ligne de commande : deux clics

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D'

    def invoke(self, context, event):
        try:
            bpy.ops.view3d.zoom_border('INVOKE_DEFAULT', wait_for_input=self.wait, zoom_out=bool(event.ctrl))
        except RuntimeError:
            return {'CANCELLED'}
        win = context.window
        t0 = time.monotonic()

        def back_to_select():
            # le cadre de Blender est en cours tant que son opérateur modal tourne ; ensuite : outil de sélection
            try:
                busy = any(op.bl_idname in ("VIEW3D_OT_zoom_border", "view3d.zoom_border") for op in win.modal_operators)
            except (AttributeError, ReferenceError):
                busy = False
            if busy and time.monotonic() - t0 < 120.0:
                return 0.1
            try:
                with bpy.context.temp_override(window=win):
                    tool = win.workspace.tools.from_space_view3d_mode(bpy.context.mode, create=False)
                    if tool is not None and tool.idname == "dessin.zoom_window_tool":
                        from .core import idle_tool
                        idle_tool()
            except (RuntimeError, AttributeError, ReferenceError, TypeError):
                pass
            return None
        bpy.app.timers.register(back_to_select, first_interval=0.1)
        return {'FINISHED'}


class DESSIN_OT_zoom_target(bpy.types.Operator):
    """Zoom Target, comme dans Rhino : on clique le point à viser, puis on écarte la souris pour la taille de la zone ;
    la vue zoome sur cette zone centrée sur le point. Un simple clic centre la vue sur le point sans changer le zoom."""
    bl_idname = "dessin.zoom_target"
    bl_label = "Zoom Target"
    bl_description = "Click the target point, then move out and click for the size of the area to see. A single click centers the view on the point"
    bl_options = {'INTERNAL'}

    def cancel(self, context):
        """Blender arrête la commande lui-même (fichier chargé, fenêtre fermée) : on retire ce qu'elle dessine."""
        try:
            self._end(context)
        except (ReferenceError, AttributeError, RuntimeError, ValueError, TypeError):
            pass

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D'

    def _local(self, event):
        return (event.mouse_x - self.region.x, event.mouse_y - self.region.y)

    def invoke(self, context, event):
        from .drawing import find_window_region
        self.region = find_window_region(context.area, event.mouse_x, event.mouse_y) or context.region
        if self.region is None or self.region.type != 'WINDOW':
            return {'CANCELLED', 'PASS_THROUGH'}
        self.area = context.area
        self.center = self._local(event)
        self.cur = self.center
        self.moved = False
        self._handle = bpy.types.SpaceView3D.draw_handler_add(self._draw, (), 'WINDOW', 'POST_PIXEL')
        context.window_manager.modal_handler_add(self)
        context.workspace.status_text_set("Zoom Target: move out for the size of the area, then click  ·  click without moving: center the view  ·  Esc: cancel")
        return {'RUNNING_MODAL'}

    def _draw(self):
        if bpy.context.region != self.region or not self.moved:
            return
        import gpu
        from gpu_extras.batch import batch_for_shader
        cx, cy = self.center
        hx, hy = self._half()
        pts = [(cx - hx, cy - hy), (cx + hx, cy - hy), (cx + hx, cy + hy), (cx - hx, cy + hy), (cx - hx, cy - hy)]
        sh = gpu.shader.from_builtin('UNIFORM_COLOR')
        gpu.state.blend_set('ALPHA')
        sh.bind()
        sh.uniform_float("color", (1.0, 1.0, 1.0, 0.9))
        batch_for_shader(sh, 'LINE_STRIP', {"pos": pts}).draw(sh)
        cross = [(cx - 6, cy), (cx + 6, cy), (cx, cy - 6), (cx, cy + 6)]
        batch_for_shader(sh, 'LINES', {"pos": cross}).draw(sh)
        gpu.state.blend_set('NONE')

    def _half(self):
        """Demi-taille de la zone : la distance à la souris, aux proportions de la vue."""
        dx, dy = abs(self.cur[0] - self.center[0]), abs(self.cur[1] - self.center[1])
        w, h = max(1, self.region.width), max(1, self.region.height)
        k = max(dx / w, dy / h)
        return k * w, k * h

    def _end(self, context):
        try:
            bpy.types.SpaceView3D.draw_handler_remove(self._handle, 'WINDOW')
        except (ValueError, AttributeError):
            pass
        try:
            context.workspace.status_text_set(None)
        except AttributeError:
            pass
        self.area.tag_redraw()

    def _back_to_select(self, context):
        try:
            tool = context.workspace.tools.from_space_view3d_mode(context.mode, create=False)
            if tool is not None and tool.idname == "dessin.zoom_target_tool":
                from .core import idle_tool
                idle_tool()
        except (RuntimeError, AttributeError, TypeError):
            pass

    def modal(self, context, event):
        et = event.type
        if et in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE'}:
            self.cur = self._local(event)
            if abs(self.cur[0] - self.center[0]) + abs(self.cur[1] - self.center[1]) > 6.0 * px_scale_nav():
                self.moved = True
            self.area.tag_redraw()
            return {'RUNNING_MODAL'}
        if et in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            self._end(context)
            return {'CANCELLED'}
        if et == 'LEFTMOUSE' and event.value == 'RELEASE' and not self.moved:
            return {'RUNNING_MODAL'}        # (relâchement du clic sur le point visé)
        if et in {'LEFTMOUSE', 'RET', 'NUMPAD_ENTER', 'SPACE'} and event.value in {'PRESS', 'RELEASE'}:
            if et == 'LEFTMOUSE' and event.value == 'RELEASE' and self.moved is False:
                return {'RUNNING_MODAL'}
            if event.value == 'RELEASE' and et != 'LEFTMOUSE':
                return {'RUNNING_MODAL'}
            self._end(context)
            cx, cy = self.center
            region = self.region
            try:
                with context.temp_override(area=self.area, region=region):
                    if self.moved:
                        hx, hy = self._half()
                        bpy.ops.view3d.zoom_border(xmin=int(cx - hx), xmax=int(cx + hx), ymin=int(cy - hy), ymax=int(cy + hy),
                                                   wait_for_input=False)
                    else:
                        _center_view_on(region, cx, cy)
            except (RuntimeError, TypeError):
                pass
            self._back_to_select(context)
            return {'FINISHED'}
        return {'RUNNING_MODAL'}


def px_scale_nav():
    try:
        return bpy.context.preferences.system.ui_scale or 1.0
    except AttributeError:
        return 1.0


def _center_view_on(region, x, y):
    """Centre la vue sur le point de l'écran (x, y), sans changer le zoom : sur la surface visée s'il y en a une,
    sinon à la profondeur du centre de la vue."""
    from .view3d_safe import region_2d_to_location_3d, region_2d_to_vector_3d, region_2d_to_origin_3d
    rv3d = region.data
    ctx = bpy.context
    org = region_2d_to_origin_3d(region, rv3d, (x, y))
    vec = region_2d_to_vector_3d(region, rv3d, (x, y))
    try:
        hit, loc, *_r = ctx.scene.ray_cast(ctx.evaluated_depsgraph_get(), org, vec)
    except (RuntimeError, TypeError):
        hit, loc = False, None
    if not hit:
        loc = region_2d_to_location_3d(region, rv3d, (x, y), rv3d.view_location)
    rv3d.view_location = loc


def side_pan_on(context):
    """Vue 2D (Top, Front, Right...) : le bouton d'orbite déplace la vue, comme dans Rhino et AutoCAD (#9 : ce n'est plus une
    option). Sauf dans une vue passée aux outils de Blender (le W) : elle redevient un Blender classique, où il tourne."""
    from .core import toolbar_blender
    try:
        area = context.area
        return not (area is not None and area.type == 'VIEW_3D' and toolbar_blender(area, context.screen))
    except (AttributeError, ReferenceError):
        return True


def _late_imports():
    """Noms définis dans des modules chargés après celui-ci : ils ne servent qu'à l'exécution des outils."""
    global _CMD, _hide_native_tools, cmd_hit
    from .views import _CMD
    from .command_line import cmd_hit
    from .registration import _hide_native_tools
