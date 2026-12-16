"""Wanderer CAD : Ligne de commande, barre d'état, modes."""

import blf as _blf
import bpy
import gpu
import math
import re
import time
from gpu_extras.batch import batch_for_shader


class _CrispBlf:
    """Texte net comme celui de Blender : Blender dessine ses textes à une taille entière et sur des pixels entiers.
    Une taille fractionnaire (11 x 0,9 = 9,9) perd le hinting de la police et une position fractionnaire étale chaque
    trait horizontal sur deux lignes de pixels : le texte des barres paraissait flou à côté de l'interface."""

    def __getattr__(self, name):
        return getattr(_blf, name)

    @staticmethod
    def position(fontid, x, y, z=0.0):
        _blf.position(fontid, round(x), round(y), z)

    @staticmethod
    def size(fontid, size, *args):
        _blf.size(fontid, max(1, round(size)), *args)


blf = _CrispBlf()

from .core import tag_view
from .core import (
    FR_ACTION_ALIASES, FR_ALIASES, GRID_SNAP_PRESETS, ONESHOT_KEYS, TAU, _redraw_all_areas, grid_snap_shown, grid_snap_store,
    lang, mouse_over_statusbar, oneshot_clear, oneshot_hold, oneshot_hold_set, oneshot_keys, oneshot_reset, oneshot_shown, shift_held, shift_held_set,
    idle_tool, oneshot_toggle, osnap_shown, pref, redraw_bars, toolbar_blender, tr_label, tr_text, unit_info,
)
from .drawing import bars_frame, find_window_region, get_shader
from .base import DessinBase
from .selection import DESSIN_OT_esc_select
from .objects import _act_invoke
from .gumball import DESSIN_MT_gumball
from .gumball_handles import OSNAP_BAR
from .toolbar import DESSIN_TT_selection_boite, PICK_RUN_TOOLS, _SELECT_TOOL_IDS
from .navigation import BASE_VIEWS, DESSIN_OT_mouse_track, MOUSE_KEYMAPS, _update_view_keymap
from .languages import LANG_ALIASES, LANG_LABELS
from .core import call_dessin_op, language_caches_clear, pref_applied_language
from .views import CMD_ALIASES, CMD_KEY_ITEMS, DESSIN_MT_named_views, _CMD, current_view_name, tab_names, view_label
from .layout import bar_tabs, is_layout, layout_zoom_page, tab_click
from .quadview import (
    _QUAD, _win_region, quad_area_at, quad_bars, quad_click, quad_seams, quad_column_watch, quad_focus, quad_focus_set, quad_grid_of,
    quad_extra_kind, quad_guard_soon, quad_is_column, quad_peers, quad_title,
)
from .cplane import (
    _act_cplane_mode, _act_cplane_named, _act_cplane_redo, _act_cplane_undo, _act_op, _act_origin, _act_region,
    _act_select_linked, _act_select_similar, _act_select_similar_menu, _act_shading, _act_toggle, cmd_clean_label,
    cmd_log, cmd_notice_clear, cmd_notice_style, cmd_notice_text, cmd_tool_class, cmd_tool_classes, cp_apply_named, cp_current_rv3d,
)


class DESSIN_MT_auto_cplane(bpy.types.Menu):
    bl_idname = "DESSIN_MT_auto_cplane"
    bl_label = "Auto CPlane"

    def draw(self, context):
        lay = self.layout
        st = context.scene.dessin
        lay.prop(st, "auto_cplane", text="Auto CPlane")
        lay.prop(st, "auto_cplane_hover", text="Face under the cursor (draw on objects)")
        lay.prop(st, "auto_cplane_sticky", text="Sticky (keep the plane of the last planar selection)")
        lay.separator()
        lay.operator(DESSIN_OT_cplane_named.bl_idname, text="World Top (back to the ground plane)").name = 'Top'
        lay.operator(DESSIN_OT_cplane_named.bl_idname, text="Previous plane", icon='LOOP_BACK').name = 'UNDO'


class DESSIN_OT_cplane_named(bpy.types.Operator):
    bl_idname = "dessin.cplane_named"
    bl_label = "CPlane"
    bl_options = {'REGISTER'}

    name: bpy.props.StringProperty(default='Top')

    @classmethod
    def poll(cls, context):
        return cp_current_rv3d(context) is not None

    def execute(self, context):
        if self.name == 'UNDO':
            cmd_log(_act_cplane_undo(context))
        else:
            cmd_log(cp_apply_named(context, self.name))
        for win in context.window_manager.windows:
            for a in win.screen.areas:
                if a.type == 'VIEW_3D':
                    a.tag_redraw()
        return {'FINISHED'}


def _act_layer_pick(mode):
    def run(context):
        bpy.ops.dessin.layer_pick_cmd('INVOKE_DEFAULT', mode=mode)
        return ""
    return run


def _act_dyn(context):
    from .dyn_input import dyn_toggle
    return dyn_toggle(context)


def _act_auto_cplane(context):
    st = context.scene.dessin
    st.auto_cplane = not st.auto_cplane
    return "Auto CPlane " + ("on" if st.auto_cplane else "off")


# Blender a un opérateur par mode pour une même commande (Separate, Delete, Select All, Hide...) : mesh.* en Édition de
# maillage, curve.* en Édition de courbe... La ligne de commande prend celui du mode courant.
MODE_OPS = {'OBJECT': "object", 'EDIT_MESH': "mesh", 'EDIT_CURVE': "curve", 'EDIT_SURFACE': "curve", 'EDIT_CURVES': "curves",
            'EDIT_LATTICE': "lattice", 'EDIT_METABALL': "mball", 'EDIT_ARMATURE': "armature", 'POSE': "pose"}
_MODE_MODS = set(MODE_OPS.values())


def mode_native(context, mod, op):
    """Module de l'opérateur `op` à utiliser dans le mode courant : `mod` s'il convient, sinon son équivalent du mode
    (mesh.separate en Édition de courbe -> curve.separate, object.delete -> curve.delete...)."""
    tgt = MODE_OPS.get(getattr(context, "mode", ""))
    if not tgt or tgt == mod or mod not in _MODE_MODS:
        return mod
    # l'équivalent du mode passe d'abord : certains polls acceptent un autre mode (mesh.separate en Édition de courbe)
    # puis l'opérateur échoue
    grp = getattr(bpy.ops, tgt, None)
    try:
        if grp is not None and op in dir(grp) and getattr(grp, op).poll():
            return tgt
    except (AttributeError, RuntimeError, TypeError):
        pass
    return mod


def _act_delete(context):
    if is_layout(context.scene):
        bpy.ops.dessin.layout_erase()        # mise en page : un détail part avec ses traits et ses cotes, en un seul pas
    elif context.mode != 'OBJECT' and mode_native(context, "object", "delete") != "object":
        # Édition : le menu Delete de Blender pour ce mode (Vertices / Segments pour une courbe, Vertices / Edges / Faces...)
        getattr(bpy.ops, mode_native(context, "object", "delete")).delete('INVOKE_DEFAULT')
    else:
        bpy.ops.object.delete()
    return ""


def _act_select_all(action):
    def run(context):
        mod = mode_native(context, "object", "select_all")
        getattr(bpy.ops, mod).select_all(action=action)
        return ""
    return run


def _act_op_invoke_zoom_target(context):
    bpy.ops.dessin.zoom_target('INVOKE_DEFAULT')
    return ""


def _act_zoom_window(context):
    bpy.ops.dessin.zoom_window('INVOKE_DEFAULT', wait=True)       # ligne de commande : deux clics pour le rectangle
    return ""


def _act_zoom_extents(context):
    if not layout_zoom_page(context):
        bpy.ops.view3d.view_all()
    return ""


CMD_ACTIONS = (
    ("Auto CPlane", "acp autocplane", "", "Turn Auto CPlane on / off: the construction plane follows the planar object or face you select", _act_auto_cplane),
    ("PushPull", "pp pushpull", "", "Pull or push a face of a solid or a surface along its normal: click the face, then move the mouse or type a distance", _act_invoke("dessin.pushpull")),
    ("CPlane", "cpl cplane", "", "Set the construction plane: click a face to draw on it (3: three points, V: vertical, W: world, U: undo)", _act_cplane_mode('OBJECT')),
    ("CPlane 3 Points", "cpl3 cplane3 cplane3pt", "", "Construction plane from three points: origin, X axis, Y side", _act_cplane_mode('3PT')),
    ("CPlane Vertical", "cplv cplanevertical", "", "Vertical construction plane through two points, perpendicular to the current plane", _act_cplane_mode('VERT')),
    ("CPlane View", "cplview cplaneview", "", "Construction plane parallel to the view", _act_cplane_named('View')),
    ("CPlane Top", "cpltop cplaneworld cplworld", "", "Back to the world Top construction plane", _act_cplane_named('Top')),
    ("CPlane Front", "cplfront", "", "World Front construction plane", _act_cplane_named('Front')),
    ("CPlane Right", "cplright", "", "World Right construction plane", _act_cplane_named('Right')),
    ("CPlane Back", "cplback", "", "World Back construction plane", _act_cplane_named('Back')),
    ("CPlane Left", "cplleft", "", "World Left construction plane", _act_cplane_named('Left')),
    ("CPlane Bottom", "cplbottom", "", "World Bottom construction plane", _act_cplane_named('Bottom')),
    ("CPlane Elevation", "cple cplelev cplaneelevation", "", "Move the construction plane along its normal by a distance", _act_invoke("dessin.cplane_elevation")),
    ("CPlane Undo", "cplundo cplaneundo", "", "Previous construction plane", _act_cplane_undo),
    ("CPlane Redo", "cplredo cplaneredo", "", "Next construction plane", _act_cplane_redo),
    ("Undo", "undo", "ed.undo", "Undo the last action", _act_op("ed.undo")),
    ("Redo", "redo", "ed.redo", "Redo the last undone action", _act_op("ed.redo")),
    ("Delete", "e del delete erase", "", "Delete the selected objects (in Edit Mode: the selected points, edges or faces)", _act_delete),
    ("Alias Editor", "aliasedit alias aliases", "", "Create your own command aliases, like AliasEdit in AutoCAD and the aliases of Rhino", _act_invoke("dessin.alias_edit")),
    ("Import AutoCAD Aliases", "importpgp pgpimport pgp", "", "Add the aliases of an AutoCAD alias file (acad.pgp) to yours, for the commands Wanderer has", _act_invoke("dessin.alias_import_pgp")),
    ("Select All", "sa all selectall", "", "Select every object (in Edit Mode: every point)", _act_select_all('SELECT')),
    ("Select None", "sn none deselect selnone", "", "Deselect everything", _act_select_all('DESELECT')),
    ("Invert Selection", "si invert selinvert", "", "Invert the selection", _act_select_all('INVERT')),
    ("Hide", "hi hide hideobjects", "", "Hide the selected objects (Show shows them back)", _act_op("dessin.hide")),
    ("Isolate", "isolate iso isolateobjects", "", "Hide everything except the selected objects (Unisolate shows them back)", _act_op("dessin.isolate")),
    ("Unisolate", "unisolate uniso unisolateobjects", "", "Undo the last Isolate or Isolate Layer (objects hidden with Hide stay hidden)", _act_op("dessin.unisolate")),
    ("Isolate Layer", "layiso layerisolate isolatelayer", "", "Hide every layer except the layers of the selected objects (Unisolate brings them back)", _act_op("dessin.layer_iso")),
    ("Unisolate Layer", "layuniso layerunisolate", "", "Show the layers again as they were before Isolate Layer", _act_op("dessin.layer_uniso")),
    ("Freeze Layer", "layfrz layerfreeze freezelayer", "", "Freeze the layers of the selected objects (screen icon of the layer list)", _act_op("dessin.layer_freeze")),
    ("Thaw All Layers", "laythw thawall thaw", "", "Thaw every frozen layer", _act_op("dessin.layer_thaw_all")),
    ("Layer Off", "layoff layeroff", "", "Turn off the layer of the object you click (or of the selected objects)", _act_layer_pick('OFF')),
    ("All Layers On", "layon layeron alllayerson", "", "Turn every layer back on", _act_op("dessin.layer_all_on")),
    ("Layer Lock", "laylck layerlock locklayer", "", "Lock the layer of the object you click: its objects stay visible but cannot be selected", _act_layer_pick('LOCK')),
    ("Layer Unlock", "layulk layerunlock unlocklayer", "", "Unlock the layer of the object you click", _act_layer_pick('UNLOCK')),
    ("Make Object's Layer Current", "laymcur", "", "The layer of the object you click becomes the current layer", _act_layer_pick('MCUR')),
    ("Change to Current Layer", "laycur", "", "Put the objects you click (or the selected objects) on the current layer", _act_layer_pick('CUR')),
    ("Layer Match", "laymch layermatch", "", "Put the selected objects on the layer of the object you click next", _act_layer_pick('MCH')),
    ("Copy to Layer", "copytolayer copylayer", "", "Copy the selected objects onto another layer", _act_invoke("dessin.copy_to_layer")),
    ("Merge Layers", "laymrg laymerge layermerge mergelayers", "", "Move everything on the layers of the selected objects onto one layer and delete the emptied layers", _act_invoke("dessin.layer_merge")),
    ("Delete Layer and Objects", "laydel layerdelete", "", "Delete a layer with all its objects", _act_invoke("dessin.layer_delete_objects")),
    ("New Layer", "laynew newlayer layernew", "", "Create a layer and make it current", _act_invoke("dessin.layer_new_cmd")),
    ("Show", "show showall unhide", "", "Show every hidden object (hidden with Hide or by Isolate)", _act_op("dessin.show")),
    ("Lock", "lock freeze", "", "Lock the selected objects: visible and snappable, but no longer selectable (Freeze in 3ds Max)", _act_op("dessin.lock")),
    ("Unlock All", "unlock unlockall unfreeze unfreezeall", "", "Unlock every locked object (Unfreeze All in 3ds Max)", _act_op("dessin.unlock_all")),
    ("Unlock Selected", "unlockselected", "", "Click the locked objects to unlock, then Enter", _act_invoke("dessin.unlock_selected")),
    ("Zoom Extents", "z ze zoom extents zoomall", "", "Frame all the objects (on a layout: the whole sheet)", _act_zoom_extents),
    ("Zoom Window", "zw zoomwindow zoom window", "", "Click two corners of a rectangle: the view zooms on it", _act_zoom_window),
    ("Zoom Target", "zt zoomtarget zoom target", "", "Click the target point, then the size of the area to see", _act_op_invoke_zoom_target),
    ("Zoom Selected", "zs zoomselected", "", "Frame the selected objects", _act_op("view3d.view_selected")),
    ("Perspective / Ortho", "ortho persp projection", "", "Toggle perspective / orthographic projection", _act_op("view3d.view_persportho")),
    ("Wireframe", "wire wireframe", "", "Wireframe shading", _act_shading('WIREFRAME')),
    ("Shaded", "shaded solid", "", "Solid shading", _act_shading('SOLID')),
    ("Rendered", "rendered render", "", "Rendered shading", _act_shading('RENDERED')),
    ("X-Ray", "xray", "", "Toggle X-Ray", _act_toggle(("shading", "show_xray"))),
    ("Grid", "grid", "", "Show / hide the grid", _act_toggle(("overlay", "show_floor"))),
    ("Cursor to Origin", "origin cursorhome", "", "Move the 3D cursor to the world origin", _act_origin),
    ("Save", "save", "", "Save the file", _act_op("wm.save_mainfile")),
    ("Select Similar", "ss selsimilar similar", "", "Select similar objects / faces: choose the criterion (material, type, collection...)", _act_select_similar_menu),
    ("Select Similar Material", "ssm selmat samemat", "", "Select the objects (or faces) that share the material of the selection", _act_select_similar("MATERIAL")),
    ("Select Similar Type", "sst", "", "Select the objects of the same type", _act_select_similar("TYPE")),
    ("Select Similar Collection", "ssc", "", "Select the objects of the same collection", _act_select_similar("COLLECTION")),
    ("Select Similar Hierarchy", "ssh", "", "Select the children of the selected objects", _act_select_similar("HIERARCHY")),
    ("Select Similar Area", "ssa", "", "Select the faces of similar area (Edit Mode)", _act_select_similar("AREA")),
    ("Select Similar Normal", "ssn", "", "Select the faces with a similar normal (Edit Mode)", _act_select_similar("NORMAL")),
    ("Select Similar Sides", "sss", "", "Select the faces with the same number of sides (Edit Mode)", _act_select_similar("SIDES")),
    ("Select Linked", "sl selectlinked", "", "Select the geometry / objects linked to the selection", _act_select_linked),
    ("Sidebar", "n sidebar", "", "Show / hide the sidebar (N panel)", _act_region("show_region_ui")),
    ("Toolbar", "t toolbar", "", "Show / hide the toolbar", _act_region("show_region_toolbar")),
    ("Overlays", "ov overlays", "", "Show / hide the overlays", _act_toggle(("overlay", "show_overlays"))),
    ("Gizmos", "gz gizmos", "", "Show / hide the gizmos", _act_region("show_gizmo")),
    ("Statistics", "stat stats statistics", "", "Show / hide the scene statistics", _act_toggle(("overlay", "show_stats"))),
    ("Dynamic Input", "dynmode dyn dynamicinput", "", "Dynamic Input on / off: coordinates, distance and angle typed next to the cursor, as in AutoCAD", _act_dyn),
    ("Maximize Area", "max maximize", "", "Maximize / restore the area", _act_op("screen.screen_full_area")),
    ("Local View", "lv localview isolateview", "", "Local view of the selection", _act_op("view3d.localview")),
    ("Camera View", "vc cameraview", "", "View through the active camera", _act_op("view3d.view_camera")),
    ("Cursor to Selected", "c2s cursortoselected", "", "Move the 3D cursor to the selection", _act_op("view3d.snap_cursor_to_selected")),
    ("Show / Hide Cutters", "cutters showcutters hidecutters togglecutters", "", "Show / hide the objects that cut the editable booleans (History)", _act_op("dessin.cutters", action='TOGGLE')),
    ("Select Cutters", "selcutters selectcutters", "", "Select the cutters of the selected objects", _act_op("dessin.cutters", action='SELECT')),
    ("Show Edges", "showedges nakededges naked edges", "", "Highlight the naked edges (open borders) of the selection, like ShowEdges; again to hide", _act_op("dessin.show_edges")),
    ("To SubD", "tosubd subd", "", "Turn the selected meshes into SubD (their faces become the control cage)", _act_op("dessin.subd", action='TO_SUBD')),
    ("SubD to Mesh", "subdtomesh applysubd", "", "Apply the subdivision: the smooth surface becomes the mesh", _act_op("dessin.subd", action='TO_MESH')),
    ("Toggle SubD Display", "togglesubddisplay subddisplay", "", "Smooth / box display of the selected SubD", _act_op("dessin.subd", action='DISPLAY')),
    ("Crease", "crease", "", "Sharp crease on the selected edges (Edit Mode)", _act_op("dessin.subd", action='CREASE')),
    ("Remove Crease", "removecrease uncrease", "", "Remove the crease from the selected edges (Edit Mode)", _act_op("dessin.subd", action='UNCREASE')),
    ("Insert Edge", "insertedge", "", "Insert an edge loop (Edit Mode)", _act_op("dessin.subd", action='INSERT_EDGE')),
    ("Slide", "slide", "", "Slide edges or points along the surface (Edit Mode)", _act_op("dessin.subd", action='SLIDE')),
    ("Inset", "inset insetfaces", "", "Inset the selected faces (Edit Mode)", _act_op("dessin.subd", action='INSET')),
    ("Bridge", "bridge", "", "Bridge two edge chains (Edit Mode)", _act_op("dessin.subd", action='BRIDGE')),
    ("Fill", "fill fillhole", "", "Fill the selected hole with quads (Edit Mode)", _act_op("dessin.subd", action='FILL')),
    ("Append Face", "append appendface", "", "Face from the selected points / edges (Edit Mode)", _act_op("dessin.subd", action='APPEND')),
    ("Merge Faces", "mergefaces mergeallfaces", "", "Merge the selected faces (Edit Mode)", _act_op("dessin.subd", action='MERGE_FACES')),
    ("Weld", "weld", "", "Weld coincident points (Edit Mode)", _act_op("dessin.subd", action='WELD')),
    ("Stitch", "stitch", "", "Stitch the selected points / edges on the last one (Edit Mode)", _act_op("dessin.subd", action='STITCH')),
    ("Extract Faces", "extractsubobject extractfaces extract", "", "Extract the selected faces to a new object (Edit Mode)", _act_op("dessin.subd", action='EXTRACT')),
    ("Select Loop", "selloop loop", "", "Select the edge loop (Edit Mode)", _act_op("dessin.subd", action='SEL_LOOP')),
    ("Select Ring", "selring ring", "", "Select the edge ring (Edit Mode)", _act_op("dessin.subd", action='SEL_RING')),
    ("Symmetry X", "reflect symmetry symx", "", "Live symmetry across X (Mirror before the SubD)", _act_op("dessin.subd", action='REFLECT_X')),
    ("Symmetry Y", "symy", "", "Live symmetry across Y", _act_op("dessin.subd", action='REFLECT_Y')),
    ("Symmetry Z", "symz", "", "Live symmetry across Z", _act_op("dessin.subd", action='REFLECT_Z')),
    ("MultiPipe", "multipipe mp", "", "SubD pipes along the selected curves, joined at the nodes", _act_op("dessin.subd", action='MULTIPIPE')),
    ("Group", "g group", "", "Group the selected objects", _act_op("dessin.group")),
    ("Ungroup", "ug ungroup", "", "Ungroup the selected group", _act_op("dessin.ungroup")),
    ("Edit Group", "editgroup groupedit", "", "Open the selected group in this view (the rest is hidden here)", _act_op("dessin.group_edit")),
    ("Close Group", "closegroup groupclose", "", "Close the group open in this view", _act_op("dessin.group_close")),
    ("Block Edit", "blockedit bedit be refedit", "", "Edit the selected block in place (every copy follows); Close Block Edit to finish", _act_op("dessin.block_edit")),
    ("Close Block Edit", "blockeditclose bclose bsave refclose", "", "Finish Block Edit and save the changes into the block", _act_op("dessin.block_edit_close")),
    ("Explode Block", "explodeblock xb", "", "Turn the selected block copies back into ordinary objects", _act_op("dessin.block_explode")),
    ("Hatch Base Point", "hatchbase", "", "Select hatches, then click the point their pattern starts from", _act_invoke("dessin.hatch_base")),
    ("Explode Hatch", "explodehatch", "", "Turn the selected hatches into curves (a solid hatch becomes a planar surface)", _act_op("dessin.hatch_explode")),
    ("Hatch Boundary", "hatchboundary", "", "Create curves on the boundary and the holes of the selected hatches", _act_op("dessin.hatch_boundary")),
    ("Edit Hatch", "hatchedit edithatch he", "", "Change the pattern, scale and rotation of the selected hatches (same as a double-click on a hatch)", _act_invoke("dessin.hatch_edit")),
    ("Import Hatch Patterns", "importpat hatchimport patimport", "", "Add the hatch patterns of a .pat file (AutoCAD, Rhino, Revit) to the list of patterns", _act_invoke("dessin.hatch_import")),
    ("Match Hatch", "matchhatch", "", "Give the selected hatches the pattern, scale and rotation of the active one (clicked last)", _act_op("dessin.hatch_match")),
    ("4 Views", "4views fourviews quadview 4view", "", "Split the 3D view into four views like Rhino (Top, Perspective, Front, Right), each with its own display; again: back to one view", _act_op("dessin.quad_view")),
    ("Maximize View", "maximizeview maxview singleview", "", "4 views: keep only the view under the mouse (same as a double-click on its title)", _act_op("dessin.quad_view", mode='SINGLE', here=True)),
    ("Layout", "layout lo newlayout", "", "New layout: a paper sheet (A4 to A0...) with viewports of the model at scale, a title block and PDF / SVG / DXF export", _act_invoke("dessin.layout_new")),
    ("Model", "model tilemode modeltab", "", "Leave the layout and go back to the model (the Model tab of AutoCAD)", _act_op("dessin.layout_close")),
    ("Next Layout", "nextlayout", "", "Open the next layout (paper space)", _act_op("dessin.layout_next")),
    ("Paper Space", "pspace ps", "", "Layout: back to the sheet (from the model: opens the layout). Inside a viewport, double-click outside it, Enter or Esc do the same", _act_op("dessin.viewport_paper")),
    ("Update Viewports", "updateviewports updatedetails regen regenall", "", "Layout: redraw the viewports from the model", _act_op("dessin.detail_update", all=True)),
    ("Viewport Scale", "viewportscale vpscale zoomxp detailscale", "", "Layout: type the scale of the selected viewports (1:20, 2:1, or 25 for 1:25)", _act_invoke("dessin.detail_scale")),
    ("Fit Viewport", "viewportfit fitviewport detailfit fitdetail", "", "Layout: frame the whole model in the selected viewports at the largest standard scale that fits", _act_op("dessin.detail_fit")),
    ("Pan Viewport", "mspace ms viewportpan panviewport detailpan pandetail dpan", "", "Layout: work inside a viewport like model space in AutoCAD (same as a double-click inside it): drag to pan the model, wheel to change the scale", _act_invoke("dessin.detail_pan")),
    ("Page Setup", "pagesetup", "", "Layout: paper size, orientation, margin and title block of the current layout", _act_invoke("dessin.layout_page_setup")),
    ("Edit Title Block", "titleblock edittitle tblock", "", "Layout: edit the title block on the sheet like a table: drag its edge and its lines, C adds a column, R a row (same as a double-click on it)", _act_invoke("dessin.title_edit")),
    ("Convert to Free Drawing", "explodetitle freetitle", "", "Layout: turn the title block into ordinary lines, texts and logo on the layer 'Title block', to redraw it freely as in AutoCAD", _act_op("dessin.title_explode")),
    ("Export PDF", "exportpdf pdf print plot", "", "Layout: vector PDF at the exact paper size, one page per layout (print at 100 % for a drawing at scale)", _act_invoke("dessin.layout_export_pdf")),
    ("Export SVG", "exportsvg svg", "", "Layout: vector SVG in millimeters (Illustrator, Inkscape...)", _act_invoke("dessin.layout_export_svg")),
    ("Export DXF", "exportdxf dxfout", "", "Layout: DXF in paper millimeters for AutoCAD, Rhino, CADCraft...", _act_invoke("dessin.layout_export_dxf")),
    ("Export Model (DXF)", "exportmodel exportcad saveasdxf wblock", "", "Exports the model as a DXF drawing: curves, arcs and circles, 3D faces of the solids, text, layers and colors", _act_invoke("dessin.export_cad")),
    ("Import DXF", "importdxf importcad dxfin", "", "Imports a DXF drawing with its layers, colors, blocks and text", _act_invoke("dessin.import_cad")),
)


_NATIVE = {"list": None}
CMD_NATIVE_SKIP = {"wm.quit_blender", "wm.read_factory_settings", "wm.read_homefile", "wm.link", "wm.append"}
CMD_NATIVE_MODULES = ("object", "mesh", "view3d", "curve", "wm", "transform", "scene", "material", "armature", "anim",
                      "constraint", "lattice", "surface", "mball", "render", "pose", "geometry", "curves")
CMD_MODIFIER_ALIASES = {"SUBSURF": "subd subsurf", "MIRROR": "mir", "ARRAY": "arr", "BOOLEAN": "bool", "SOLIDIFY": "thick shell",
                        "BEVEL": "bev", "DECIMATE": "decim", "WELD": "weld", "SIMPLE_DEFORM": "bend twist", "NODES": "geonodes gn"}
CMD_MODES = (("Edit Mode", "edit", 'EDIT'), ("Object Mode", "object obj", 'OBJECT'), ("Sculpt Mode", "sculpt", 'SCULPT'),
             ("Pose Mode", "pose", 'POSE'), ("Weight Paint Mode", "weight", 'WEIGHT_PAINT'),
             ("Vertex Paint Mode", "vpaint", 'VERTEX_PAINT'), ("Texture Paint Mode", "tpaint", 'TEXTURE_PAINT'))
CMD_ADD = (("Grid", "mesh", "primitive_grid_add"), ("Monkey", "mesh", "primitive_monkey_add"),
           ("Bezier Curve", "curve", "primitive_bezier_curve_add"), ("Bezier Circle", "curve", "primitive_bezier_circle_add"),
           ("NURBS Path", "curve", "primitive_nurbs_path_add"), ("Text", "object", "text_add"), ("Empty", "object", "empty_add"),
           ("Armature", "object", "armature_add"))
# Les primitives de Blender (Cube, Plane, Circle, UV / Ico Sphere, Cylinder, Cone, Torus) sont exclues de la ligne de commande :
# elles se confondaient avec les outils Box, Plane, Circle, Sphere, Cylinder, Cone et Torus de Wanderer.
CMD_NATIVE_HIDE = {"mesh." + n for n in ("primitive_cube_add", "primitive_plane_add", "primitive_circle_add", "primitive_uv_sphere_add",
                                         "primitive_ico_sphere_add", "primitive_cylinder_add", "primitive_cone_add", "primitive_torus_add")} | {"curves.add_circle"}
CMD_OBJECT_OPS = (("Apply Transforms", "object", "transform_apply", {}, "apply freezetransforms"), ("Origin to Geometry", "object", "origin_set", {"type": 'ORIGIN_GEOMETRY'}, "o2g"),
                  ("Origin to 3D Cursor", "object", "origin_set", {"type": 'ORIGIN_CURSOR'}, "o2c"),
                  ("Shade Smooth", "object", "shade_smooth", {}, "sm smooth"), ("Shade Flat", "object", "shade_flat", {}, "sf flat"),
                  ("Convert to Mesh", "object", "convert", {"target": 'MESH'}, "tomesh"), ("Convert to Curve", "object", "convert", {"target": 'CURVE'}, "tocurve"),
                  ("Set Parent", "object", "parent_set", {}, "pa parent"), ("Clear Parent", "object", "parent_clear", {}, "up unparent"),
                  ("Duplicate Linked", "object", "duplicate_move_linked", {}, "dupl"), ("Merge by Distance", "mesh", "remove_doubles", {}, "mg weld merge"),
                  ("Recalculate Normals", "mesh", "normals_make_consistent", {}, "nrm normals"), ("Subdivide", "mesh", "subdivide", {}, "sub subdiv"),
                  ("Loop Cut", "mesh", "loopcut_slide", {}, "lc loopcut"), ("Inset Faces", "mesh", "inset", {}, "inset"),
                  ("Bevel Edges", "mesh", "bevel", {}, "bev bevel"),
                  ("Unwrap", "uv", "unwrap", {}, "uw unwrap"), ("Smart UV Project", "uv", "smart_project", {}, "suv smartuv"),
                  ("Pack Islands", "uv", "pack_islands", {}, "pk pack"), ("Mark Seam", "uv", "mark_seam", {"clear": False}, "seam markseam"),
                  ("Clear Seam", "uv", "mark_seam", {"clear": True}, "cls clearseam"))


def cmd_native_build():
    """Commandes natives de Blender : modificateurs, contraintes, ajout d'objets, modes, puis tous les opérateurs utiles."""
    if _NATIVE["list"] is not None:
        return _NATIVE["list"]
    out, used = [], set()

    def add(key, label, names, desc, mod, op, kw=None, invoke=False, alias="", gen=False):
        if any(o["label"] == label for o in out):
            return
        out.append({"key": key, "label": label, "names": [label] + names, "kind": "native", "ref": (mod, op, kw or {}, invoke),
                    "desc": desc, "alias": alias, "gen": gen})
        used.add((mod, op))

    def enum_items(mod, op, prop):
        try:
            return [(i.identifier, i.name) for i in getattr(getattr(bpy.ops, mod), op).get_rna_type().properties[prop].enum_items if i.identifier]
        except (AttributeError, KeyError, RuntimeError, TypeError):
            return []
    for ident, name in enum_items("object", "modifier_add", "type"):
        add("mod:" + ident, f"{name} (Modifier)", [name, "mod " + name] + CMD_MODIFIER_ALIASES.get(ident, "").split(),
            "Add a " + name + " modifier to the active object", "object", "modifier_add", {"type": ident}, alias="modifier")
    for ident, name in enum_items("object", "constraint_add", "type"):
        add("con:" + ident, f"{name} (Constraint)", [name], "Add a " + name + " constraint", "object", "constraint_add", {"type": ident}, alias="constraint")
    for name, mod, op in CMD_ADD:
        add("add:" + op, "Add " + name, [name, "new " + name], "Add a " + name + " at the 3D cursor", mod, op, invoke=True, alias="add")
    for label, al, mode in CMD_MODES:
        add("mode:" + mode, label, al.split(), "Switch to " + label, "object", "mode_set", {"mode": mode}, alias="mode")
    for label, mod, op, kw, al in CMD_OBJECT_OPS:
        add(f"op:{mod}.{op}:{label}", label, al.split(), label, mod, op, kw, invoke=not kw, alias=f"{mod}.{op}")
    seen_lab = {e["label"].lower() for e in out}
    for mod in CMD_NATIVE_MODULES:
        try:
            grp = getattr(bpy.ops, mod)
            names = dir(grp)
        except (AttributeError, RuntimeError):
            continue
        for op in names:
            if op.startswith("_") or (mod, op) in used or f"{mod}.{op}" in CMD_NATIVE_SKIP or f"{mod}.{op}" in CMD_NATIVE_HIDE or "gizmo" in op:
                continue
            try:
                rna = getattr(grp, op).get_rna_type()
            except (AttributeError, KeyError, RuntimeError):
                continue
            nm = rna.name
            if not nm or nm == op or nm.lower() in seen_lab:
                continue
            seen_lab.add(nm.lower())
            add(f"gen:{mod}.{op}", nm, [f"{mod}.{op}", f"{mod} {op}"], rna.description or nm, mod, op, invoke=True, alias=f"{mod}.{op}", gen=True)
    _NATIVE["list"] = out
    return out


CMD_VIEW_ALIASES = {"Top": "tp", "Front": "fr", "Right": "rt", "Left": "lf", "Back": "bk", "Bottom": "bt", "Perspective": "pe"}


ALIAS_STATE = {"test": None}      # (tests) alias imposés : [(alias, commande)], à la place de ceux des préférences


def user_aliases():
    """Alias de l'utilisateur, comme AliasEdit d'AutoCAD et les alias de Rhino : [(alias, commande)]."""
    if ALIAS_STATE["test"] is not None:
        return [(a, c) for a, c in ALIAS_STATE["test"] if a.strip() and c.strip()]
    try:
        prefs = bpy.context.preferences.addons[__package__].preferences
        return [(a.alias, a.command) for a in prefs.aliases if a.alias.strip() and a.command.strip()]
    except (KeyError, AttributeError, ReferenceError, TypeError):
        return []


def alias_target(entries, command):
    """La commande que désigne le texte `command` (son nom, ou l'un de ses alias) : son rang dans entries, ou None.
    À nom égal, un outil de Wanderer passe avant une commande native de Blender."""
    q = cmd_norm(command)
    qc = q.replace(" ", "")
    if not qc:
        return None
    best = None
    for i, e in enumerate(entries):
        for j, nm in enumerate(e["names"]):
            if cmd_norm(nm).replace(" ", "") == qc:
                rank = (2 if e.get("gen") else (1 if e["kind"] == "native" else 0), j, i)
                if best is None or rank < best[0]:
                    best = (rank, i)
                break
    return best[1] if best else None


def cmd_entries(context=None):
    """[{key, label, names, desc, kind, ref}] : outils de la barre, commandes générales, vues et commandes natives de Blender."""
    out = []
    classes_ = cmd_tool_classes()
    counts = {}
    for c in classes_:
        counts[cmd_clean_label(c.bl_label)] = counts.get(cmd_clean_label(c.bl_label), 0) + 1
    act_names = {lab for lab, _al, _x, _d, _fn in CMD_ACTIONS}
    code = lang()
    loc = LANG_ALIASES.get(code) if code in LANG_LABELS else None       # alias propres à la langue (hors anglais / français)
    taken = {a for al_ in loc.values() for a in al_.split()} if loc else set()
    for c in classes_:
        label = cmd_clean_label(c.bl_label)
        if getattr(c, "dessin_cmd_hidden", False):
            continue     # bouton de la barre dont la commande du même nom fait mieux (Layout : ouvre la boîte tout de suite)
        if c.bl_idname.startswith("dessin.subdc_") and cmd_clean_label(c.__dict__.get("dessin_en_label", c.bl_label)) in act_names:
            continue     # outil SubD de la barre qui double une commande : la commande (même nom) suffit dans la ligne de commande
        if counts[label] > 1:
            label = c.bl_label.split(" →")[0].strip()
        short = c.bl_idname.split(".", 1)[1]
        names = [label] + CMD_ALIASES.get(short, "").split()
        if lang() == 'FR':
            names = [label] + FR_ALIASES.get(short, "").split()      # alias AutoCAD français (les alias anglais ne servent qu'en anglais)
            en_label = cmd_clean_label(c.__dict__.get("dessin_en_label", ""))
            if en_label and en_label != label:
                names.append(en_label)
        elif loc is not None:
            # alias de la langue d'abord (ceux d'AutoCAD et de Rhino dans cette langue), puis le nom anglais et les alias
            # anglais qui ne sont pas déjà pris par un alias de la langue
            en_label = cmd_clean_label(c.__dict__.get("dessin_en_label", "")) or label
            names = ([label] + loc.get(en_label, "").split() + ([en_label] if en_label != label else [])
                     + [a for a in CMD_ALIASES.get(short, "").split() if a not in taken])
        out.append({"key": "tool:" + c.bl_idname, "label": label, "names": names, "kind": "tool", "ref": c.bl_idname,
                    "desc": getattr(c, "dessin_hint", "") or c.bl_description})
    fr = lang() == 'FR'
    for label, al, _x, desc, fn in CMD_ACTIONS:
        shown = tr_label(label)
        names = [shown] + al.split()
        if fr:
            names = [shown, label] + FR_ACTION_ALIASES.get(label, "").split()
        elif loc is not None:
            names = ([shown] + loc.get(label, "").split() + ([label] if label != shown else [])
                     + [a for a in al.split() if a not in taken])
        out.append({"key": "act:" + label, "label": shown, "names": names, "kind": "act", "ref": fn, "desc": desc})
    for name, _t in BASE_VIEWS:
        vnames = [name + " view", name.lower()] + CMD_VIEW_ALIASES.get(name, "").split()
        vlabel = name + " View"
        if fr:
            vlabel = "Vue " + tr_label(name).lower()
            vnames += [vlabel, tr_label(name).lower()]
        elif loc is not None and tr_label(name) != name:
            vlabel = tr_label(name)
            vnames += [vlabel, vlabel.lower()]
        out.append({"key": "view:" + name, "label": vlabel, "names": vnames, "kind": "view",
                    "ref": name, "desc": "Restore the " + name + " view"})
    taken = {e["label"].lower() for e in out}
    # commande de Blender dont le nom se confond avec un outil de Wanderer (« Push/Pull » et « PushPull ») : on la garde,
    # mais marquée, pour qu'on ne la prenne pas pour l'outil
    ours = set()
    for e in out:
        for nm in e["names"]:
            k = cmd_compact(nm)
            if len(k) >= 3:
                ours.add(k)
    for e in cmd_native_build():
        if e.get("gen") and e["label"].lower() in taken:
            continue
        if cmd_compact(e["label"]) in ours:
            e = dict(e, label=e["label"] + NATIVE_TAG)
        out.append(e)
    # alias de l'utilisateur : chacun s'ajoute à la commande qu'il désigne (copie de l'entrée : celles de Blender sont partagées)
    for alias, command in user_aliases():
        i = alias_target(out, command)
        if i is not None:
            e = out[i]
            mine = list(e.get("user", ())) + [alias.strip()]
            out[i] = dict(e, user=mine, alias=" ".join(mine))
    return out


NATIVE_TAG = " (Blender native)"


def cmd_compact(s):
    """Nom sans casse, accents, espaces ni ponctuation : « Push/Pull » et « PushPull » donnent la même clé."""
    return cmd_norm(s).replace(" ", "")


_NORM_CACHE = {}


def cmd_norm(s):
    v = _NORM_CACHE.get(s)
    if v is None:
        import re
        import unicodedata
        flat = "".join(ch for ch in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(ch))
        v = _NORM_CACHE[s] = re.sub(r"[\W_]+", " ", flat).strip()       # lettres et chiffres de toutes les écritures
    return v


def cmd_score(q, name):
    n = cmd_norm(name)
    if not n:
        return None
    if n == q:
        return 0.0
    if n.startswith(q):
        return 1.0 + len(n) * 0.001
    if any(w.startswith(q) for w in n.split()):
        return 2.0 + len(n) * 0.001
    if q in n:
        return 3.0 + len(n) * 0.001
    it = iter(n.replace(" ", ""))
    if all(ch in it for ch in q.replace(" ", "")):
        return 4.0 + len(n) * 0.001
    return None


_SUGG_MEMO = {}


def cmd_native_ok(e):
    """Le poll de l'opérateur natif est-il satisfait dans le contexte actuel ?"""
    mod, op = e["ref"][0], e["ref"][1]
    try:
        mod = mode_native(bpy.context, mod, op)
        return bool(getattr(getattr(bpy.ops, mod), op).poll())
    except (AttributeError, RuntimeError, TypeError):
        return False


CMD_PAPER_FIRST = {"Pan Viewport", "Paper Space"}      # commandes d'une mise en page qui partagent un alias avec une commande du modèle


def _fit_text(text, maxw, W):
    """Le texte raccourci avec … pour tenir dans maxw (W : largeur d'un texte)."""
    if W(text) <= maxw:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if W(text[:mid].rstrip() + "…") <= maxw:
            lo = mid
        else:
            hi = mid - 1
    return (text[:lo].rstrip() + "…") if lo > 0 else ""


def cmd_suggest(text, limit=8):
    """Commandes correspondant au texte saisi, les meilleures d'abord (exact, début, mot, contient, lettres dans l'ordre).
    Les opérateurs natifs génériques passent après les outils et n'apparaissent qu'à partir de 2 lettres."""
    q = cmd_norm(text)
    if not q:
        return []
    try:
        paper = bool(is_layout(bpy.context.scene))
    except (AttributeError, RuntimeError):
        paper = False
    memo = _SUGG_MEMO.get((q, limit, paper))
    if memo is not None:
        return memo
    found = []
    for i, e in enumerate(cmd_entries()):
        if e.get("gen") and len(q) < 2:
            continue
        best = None
        for j, nm in enumerate(e["names"]):
            sc_ = cmd_score(q, nm)
            if sc_ is not None:
                sc_ += 0.0005 * j
                best = sc_ if best is None else min(best, sc_)
        for nm in e.get("user", ()):                # alias de l'utilisateur : tapé en entier, il passe avant tout le reste
            sc_ = cmd_score(q, nm)
            if sc_ is not None:
                sc_ = -1.0 if sc_ == 0.0 else sc_ - 0.0004
                best = sc_ if best is None else min(best, sc_)
        if best is not None:
            if e["label"] in CMD_PAPER_FIRST:          # même alias que dans AutoCAD : la commande des fenêtres passe devant
                best += -0.02 if paper else 0.02       # sur une mise en page, derrière dans le modèle (ms : Match Surface)
            found.append((best + (1.5 if e.get("gen") else (0.01 if e["kind"] == "native" else 0.0)), i, e))     # à égalité, l'outil passe avant la commande native de Blender
    found.sort(key=lambda t: (t[0], t[1]))
    out = []
    for _s, _i, e in found[:limit * 6]:
        if e["kind"] == "native" and not cmd_native_ok(e):
            continue
        out.append(e)
        if len(out) >= limit:
            break
    _SUGG_MEMO[(q, limit, paper)] = out
    return out


def cmd_by_key(key):
    for e in cmd_entries():
        if e["key"] == key:
            return e
    return None


# Commandes « on désigne les objets, puis Entrée » : si la sélection est déjà faite, on les lance tout de suite (comme Rhino)
RUN_ON_SELECTION = {"dessin.join_tool": "join", "dessin.explode_tool": "explode", "dessin.make2d_tool": "make2d",
                    "dessin.planar_srf_tool": "planar_srf", "dessin.hatch_tool": "hatch", "dessin.network_srf_tool": "network_srf", "dessin.rebuild_crv_tool": "rebuild_crv", "dessin.simplify_crv_tool": "simplify_crv", "dessin.change_degree_tool": "change_degree", "dessin.edge_srf_tool": "edge_srf", "dessin.thicken_tool": "thicken",
                    "dessin.patch_tool": "patch", "dessin.cap_tool": "cap", "dessin.shell_tool": "shell",
                    "dessin.divide_tool": "divide", "dessin.overkill_tool": "overkill",
                    "dessin.fillet_curve_tool": "fillet_curve", "dessin.chamfer_curve_tool": "chamfer_curve",
                    "dessin.pipe_tool": "pipe", "dessin.intersect_tool": "intersect", "dessin.dup_border_tool": "dup_border",
                    "dessin.merge_faces_tool": "merge_faces", "dessin.unroll_tool": "unroll", "dessin.rebuild_srf_tool": "rebuild_srf",
                    "dessin.smash_tool": "smash", "dessin.squish_tool": "squish", "dessin.squishback_tool": "squishback",
                    "dessin.flow_srf_tool": "flow_srf"}

# Commandes « on survole, on clique » dont l'outil de la barre attend un premier clic pour démarrer : tapées dans la ligne de
# commande, elles démarrent tout de suite (rien à désigner avant), comme avant la 2.97.1
RUN_NOW = {"dessin.extract_srf_tool": "extract_srf", "dessin.dup_edge_tool": "dup_edge", "dessin.dup_face_border_tool": "dup_face_border"}


def tool_run_mode(context, tool_id):
    """Ce que fait la ligne de commande une fois l'outil armé : 'now' (la commande démarre tout de suite), 'selection'
    (elle est lancée sur la sélection déjà faite) ou 'arm' (l'outil attend qu'on désigne les objets)."""
    if tool_id in RUN_NOW:
        return 'now'
    if tool_id == "dessin.dup_border_tool" and context.mode == 'EDIT_MESH':
        return 'now'          # DupBorder sur la face choisie en Édition (Ctrl+Maj+clic) : tout de suite, sans armer l'outil
    if (tool_id in RUN_ON_SELECTION and context.mode == 'OBJECT'
            and any(o.type in {'MESH', 'CURVE'} for o in context.selected_objects)):
        return 'selection'
    return 'arm'


def arm_tool(name):
    """Arme un outil de la barre (les tests le remplacent : pas de fenêtre en mode sans écran)."""
    bpy.ops.wm.tool_set_by_id(name=name)


def run_soon(fn, delay=0.1):
    try:
        bpy.app.timers.register(fn, first_interval=delay)
    except (RuntimeError, ValueError):
        pass


def op_invoke(name):
    """Lance dessin.<name> dans la vue courante (comme un clic sur son bouton)."""
    call_dessin_op(name)


def op_invoke_in(window, area, region, name):
    """Lance dessin.<name> dans une vue 3D donnée (depuis un minuteur, il n'y a pas de contexte de vue)."""
    with bpy.context.temp_override(window=window, area=area, region=region):
        call_dessin_op(name)


def run_on_selection(context, tool_id):
    name = RUN_ON_SELECTION.get(tool_id)
    area = context.area
    if name is None or area is None or area.type != 'VIEW_3D' or tool_run_mode(context, tool_id) != 'selection':
        return
    window = context.window
    region = next((r for r in area.regions if r.type == 'WINDOW'), None)
    if window is None or region is None:
        return

    def _go():
        try:
            if tool_id in PICK_RUN_TOOLS:          # lancée sur la sélection : l'outil ne reste pas armé (issue #42)
                with bpy.context.temp_override(window=window, area=area, region=region):
                    idle_tool()
            op_invoke_in(window, area, region, name)
        except (RuntimeError, TypeError, AttributeError, ReferenceError):
            pass
        return None
    run_soon(_go)


def cmd_run(context, entry):
    """Exécute une commande ; retourne un message d'erreur ou ''."""
    cmd_notice_clear()
    try:
        if entry["kind"] == "tool":
            ref = entry["ref"]
            if ref in ("dessin.extrude_tool", "dessin.extrude_crv_tool"):      # Extrude : l'outil du mode courant
                ref = "dessin.extrude_tool" if context.mode == 'EDIT_MESH' else "dessin.extrude_crv_tool"
            if tool_run_mode(context, ref) == 'now':
                # la commande démarre seule, sans armer son outil : armé, il prendrait le clic qui vient de choisir la
                # suggestion pour une désignation dans la vue
                op_invoke(RUN_NOW.get(ref) or RUN_ON_SELECTION[ref])
            else:
                arm_tool(ref)
                run_on_selection(context, ref)
        elif entry["kind"] == "view":
            bpy.ops.dessin.view_restore(name=entry["ref"])
        elif entry["kind"] == "native":
            mod, op, kw, invoke = entry["ref"]
            mod = mode_native(context, mod, op)          # Separate, Hide... : l'opérateur du mode courant
            fn = getattr(getattr(bpy.ops, mod), op)
            if invoke:
                fn('INVOKE_DEFAULT', **kw)
            else:
                fn(**kw)
        else:
            msg = entry["ref"](context)
            if msg:
                cmd_log(msg)
    except (RuntimeError, TypeError, AttributeError, ReferenceError) as err:
        return f"{entry['label']}: not available here ({str(err).strip().splitlines()[-1] if str(err).strip() else 'error'})"
    cmd_log(entry["label"])
    _CMD["last"] = entry["key"]
    hist = _CMD["hist"]
    if entry["label"] in hist:
        hist.remove(entry["label"])
    hist.append(entry["label"])
    del hist[:-30]
    return ""


def cmd_input_key(st, etype, uni="", ctrl=False):
    """Fait évoluer l'état de saisie st selon une touche. Retourne 'run', 'close', 'redraw' ou None (touche ignorée)."""
    text = st["text"]
    if etype == 'ESC':
        return 'close'
    if etype in {'RET', 'NUMPAD_ENTER'}:
        return 'run'
    if etype == 'BACK_SPACE':
        st["text"] = "" if ctrl else text[:-1]
        st["sel"], st["hist"] = 0, -1
        return 'redraw'
    if etype in {'UP_ARROW', 'DOWN_ARROW'}:
        step = -1 if etype == 'UP_ARROW' else 1
        sugg = cmd_suggest(text) if text and st["hist"] < 0 else []
        if sugg:
            st["sel"] = (st["sel"] + step) % len(sugg)
        else:
            hist = _CMD["hist"]
            if hist:
                st["hist"] = (len(hist) if st["hist"] < 0 else st["hist"]) + step
                st["hist"] = max(0, min(len(hist) - 1, st["hist"]))
                st["text"] = hist[st["hist"]]
                st["sel"] = 0
        return 'redraw'
    if etype == 'TAB':
        sugg = cmd_suggest(text)
        if sugg:
            if st.get("tab") is None:
                st["tab"] = text
                st["sel"] = 0
            else:
                st["sel"] = (st["sel"] + 1) % len(cmd_suggest(st["tab"]))
            sugg = cmd_suggest(st["tab"])
            st["text"] = sugg[st["sel"]]["label"]
        return 'redraw'
    if uni == " ":
        return 'run'            # Espace valide comme Entrée (ligne vide : répète la dernière commande)
    if uni and uni.isprintable() and not ctrl:
        st["text"] = text + uni
        st["sel"], st["hist"], st["tab"] = 0, -1, None
        return 'redraw'
    return None


def cmd_close():
    st = _CMD["input"]
    _CMD["input"] = None
    return st


def view_is_2d(area):
    """Vue orthogonale (Top, Front, Right... ou perspective coupée) : une vue « 2D » comme dans AutoCAD."""
    try:
        rv3d = area.spaces.active.region_3d
        return rv3d is not None and not rv3d.is_perspective
    except (AttributeError, ReferenceError):
        return False


def blender_tools_view(area, context=None):
    """Cette vue 3D est-elle passée aux outils de Blender (le W de la barre d'outils) ? Elle redevient alors un Blender
    classique : ni barres du bas, ni Quick Type, et Espace garde son rôle de Blender."""
    try:
        screen = getattr(context or bpy.context, "screen", None)
        return area is not None and area.type == 'VIEW_3D' and toolbar_blender(area, screen)
    except (AttributeError, ReferenceError):
        return False


def quick_type_on(area):
    """Quick Type actif dans cette vue : réglé à on, ou « seulement dans les vues 2D » et la vue est orthogonale.
    Jamais dans une vue passée aux outils de Blender."""
    if blender_tools_view(area):
        return False
    if pref("cmd_type"):
        return True
    return bool(pref("cmd_type_ortho")) and area is not None and view_is_2d(area)


class DESSIN_OT_command_line(bpy.types.Operator):
    bl_idname = "dessin.command_line"
    bl_label = "Command Line"
    bl_description = ("Type the name of a command (rectangle, move, trim, zoom...) then Enter. Tab completes, Up / Down browse the history; "
                      "Space (or Enter) on an empty line repeats the last command")
    bl_options = {'INTERNAL'}

    char: bpy.props.StringProperty(default="", options={'SKIP_SAVE', 'HIDDEN'})   # première lettre tapée (saisie directe)
    no_repeat: bpy.props.BoolProperty(default=False, options={'SKIP_SAVE', 'HIDDEN'})   # ouvrir la ligne, jamais répéter

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D'

    def invoke(self, context, event):
        if self.char and not quick_type_on(context.area):
            return {'CANCELLED', 'PASS_THROUGH'}  # vue en perspective : la lettre garde son raccourci Blender
        if blender_tools_view(context.area, context):
            return {'CANCELLED', 'PASS_THROUGH'}  # vue aux outils de Blender : Espace (ou Entrée) garde son rôle de Blender
        if (not self.char and not self.no_repeat and event is not None and event.type == pref("cmd_key")
                and quick_type_on(context.area) and _CMD["last"]):
            # Quick Type allumé dans cette vue (#29) : les lettres lancent déjà les commandes, donc Espace (ou Entrée)
            # répète directement la dernière commande, comme dans AutoCAD, sans ouvrir d'abord une ligne vide.
            # Vaut aussi quand Quick Type s'allume tout seul dans les vues 2D.
            if event.is_repeat:
                return {'CANCELLED'}
            cmd_native_build()
            entry = cmd_by_key(_CMD["last"])
            if entry is not None:
                quad_focus_set(context.area)
                err = cmd_run(context, entry)
                if err:
                    cmd_log(err)
                    self.report({'WARNING'}, err)
                return {'FINISHED'}
        self.ptr = context.area.as_pointer()
        quad_focus_set(context.area)               # 4 vues : la vue où l'on tape une commande devient la vue active
        _SUGG_MEMO.clear()
        cmd_native_build()
        _CMD["input"] = {"area": self.ptr, "text": self.char, "sel": 0, "hist": -1, "tab": None}
        context.window_manager.modal_handler_add(self)
        context.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def finish(self, context, result):
        cmd_close()
        try:
            context.area.tag_redraw()
        except (AttributeError, ReferenceError):
            pass
        return result

    def modal(self, context, event):
        st = _CMD["input"]
        if st is None or st["area"] != self.ptr:
            return {'CANCELLED'}
        if context.area is None or context.area.as_pointer() != self.ptr:
            return {'PASS_THROUGH'}
        et = event.type
        if et == 'MOUSEMOVE':
            reg = find_window_region(context.area, event.mouse_x, event.mouse_y)
            if reg is not None:
                _CMD["mouse"][self.ptr] = (event.mouse_x - reg.x, event.mouse_y - reg.y)
                _CMD.setdefault("mouse_org", {})[self.ptr] = (reg.x, reg.y)
                _CMD.setdefault("mouse_t", {})[self.ptr] = time.monotonic()
                tag_view(context.area)
            return {'PASS_THROUGH'}
        if et == 'LEFTMOUSE' and event.value == 'PRESS':
            hit = cmd_hit(context.area, event.mouse_x, event.mouse_y)
            if hit is not None and hit[0] in {'sugg', 'run'}:
                sug = cmd_suggest(st["tab"] if st.get("tab") is not None else st["text"]) if hit[0] == 'sugg' else []
                return self.execute_input(context, st, picked=sug[hit[1]] if hit[1] is not None and hit[1] < len(sug) else None)
            return self.finish(context, {'CANCELLED', 'PASS_THROUGH'})      # un clic ailleurs ferme la saisie
        if event.value != 'PRESS' or et in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE', 'TIMER'} or et.endswith('MOUSE'):
            return {'PASS_THROUGH'}
        if (event.ctrl or event.oskey) and et == 'V':
            st["text"] += context.window_manager.clipboard.splitlines()[0] if context.window_manager.clipboard else ""
            context.area.tag_redraw()
            return {'RUNNING_MODAL'}
        if event.alt or ((event.ctrl or event.oskey) and et != 'BACK_SPACE'):
            return {'PASS_THROUGH'}
        if et in {'RET', 'NUMPAD_ENTER', 'SPACE'} and event.is_repeat:
            return {'RUNNING_MODAL'}               # touche maintenue : pas de lancement involontaire
        res = cmd_input_key(st, et, event.unicode, event.ctrl or event.oskey)
        if res is None:
            return {'PASS_THROUGH'}
        if res == 'close':
            return self.finish(context, {'CANCELLED'})
        if res == 'run':
            return self.execute_input(context, st)
        context.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def execute_input(self, context, st, picked=None):
        """Lance la commande saisie (ou la suggestion cliquée) ; ligne vide : répète la dernière."""
        text = st["text"].strip()
        if picked is not None:
            entry = picked
        elif text:
            sugg = cmd_suggest(text)
            use_sel = 0 if st.get("tab") is not None else st["sel"]    # après Tab, le texte est déjà le nom complet
            entry = sugg[min(use_sel, len(sugg) - 1)] if sugg else None
        else:
            entry = cmd_by_key(_CMD["last"]) if _CMD["last"] else None
        self.finish(context, None)
        if entry is None:
            msg = f'Unknown command "{text}"' if text else "No command to repeat yet"
            cmd_log(msg)
            self.report({'WARNING'}, msg)
            return {'CANCELLED'}
        err = cmd_run(context, entry)
        if err:
            cmd_log(err)
            self.report({'WARNING'}, err)
        return {'FINISHED'}

    def cancel(self, context):
        cmd_close()


def _bars_pixel():
    """Écran Retina / HiDPI : 2 pixels par point. Les barres doublent comme toute l'interface de Blender ; seul
    l'agrandissement choisi dans les préférences (Resolution Scale) est atténué. Avant, le Retina était compté deux fois
    (ui_scale et dpi l'incluent déjà tous les deux) puis atténué : sur Mac les barres étaient ~20 % trop grandes par
    rapport au texte de Blender, et la ligne de commande passait sous les onglets de vue."""
    try:
        return max(1.0, bpy.context.preferences.system.pixel_size or 1.0)
    except (AttributeError, ReferenceError):
        return 1.0


def _cmd_font(size):
    try:
        blf.size(0, size)
    except TypeError:
        blf.size(0, size, 72)


def _cmd_quad(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y0), (x1, y1), (x0, y1)]


def cmd_fit_lines(parts, maxw, max_lines=3):
    """Répartit des fragments [(texte, couleur)] sur plusieurs lignes d'au plus maxw pixels (tronque avec …)."""
    lines, cur, w = [], [], 0.0
    sep = "   ·   "
    sw = blf.dimensions(0, sep)[0]
    for text, col in parts:
        tw = blf.dimensions(0, text)[0]
        if tw > maxw:
            while text and blf.dimensions(0, text + "…")[0] > maxw:
                text = text[:-1]
            text, tw = text + "…", blf.dimensions(0, text + "…")[0]
        if cur and w + sw + tw > maxw:
            lines.append(cur)
            cur, w = [], 0.0
        if cur:
            cur.append((sep, 2))
            w += sw
        cur.append((text, col))
        w += tw
    if cur:
        lines.append(cur)
    return lines[:max_lines]


CMD_TEXT_LINES = 4          # lignes de texte au plus dans la ligne de commande (au-delà : « … »)
_WRAP_MEMO = {}


def cmd_wrap_row(items, inner, gap, key=None, max_lines=CMD_TEXT_LINES):
    """Répartit les éléments de texte [(texte, couleur, gras)] de la ligne de commande sur des lignes d'au plus `inner`
    pixels, au lieu de les couper : un élément qui ne tient pas sur ce qu'il reste de la ligne passe entier à la
    suivante ; plus long qu'une ligne, il se poursuit sur les suivantes, coupé entre deux mots. Rien n'est tronqué tant
    qu'il reste des lignes (au-delà de max_lines : « … »). Retourne [[(texte, couleur, gras, largeur)]].
    key : ce dont dépendent les largeurs (taille du texte), pour ne pas tout remesurer à chaque dessin."""
    memo_key = (tuple(items), round(inner, 1), round(gap, 2), key, max_lines) if key is not None else None
    if memo_key is not None and memo_key in _WRAP_MEMO:
        return _WRAP_MEMO[memo_key]

    def width(t, bold):
        _cmd_bold(bold)
        w = blf.dimensions(0, t)[0]
        _cmd_bold(False)
        return w

    def cut(t, bold, w):
        while t and width(t + "…", bold) > w:
            t = t[:-1]
        return t + "…"

    lines, cur, used = [], [], 0.0

    def close():
        nonlocal cur, used
        lines.append(cur)
        cur, used = [], 0.0

    for text, col, bold in items:
        rest = text.strip()
        while rest:
            room = inner - used - (gap if cur else 0.0)
            w = width(rest, bold)
            if w <= room:
                cur.append((rest, col, bold, w))
                used += (gap if len(cur) > 1 else 0.0) + w
                break
            if cur and (w <= inner or room < 0.4 * inner):
                close()                         # il tient entier sur une ligne à lui (on ne le coupe pas), ou il ne reste
                continue                        # qu'un bout de ligne : il commence à la suivante
            words = rest.split(" ")
            n = 0
            while n < len(words) and width(" ".join(words[:n + 1]), bold) <= room:
                n += 1
            if n == 0:
                if cur:
                    close()                     # même son premier mot ne tient plus ici : ligne suivante
                    continue
                piece, n = cut(words[0], bold, inner), 1        # un mot plus large que la barre entière
            else:
                piece = " ".join(words[:n]).rstrip(" ·")       # (pas de séparateur « · » laissé en fin de ligne)
            cur.append((piece, col, bold, width(piece, bold)))
            rest = " ".join(words[n:]).lstrip(" ·")
            if rest:
                close()
            else:
                used += (gap if len(cur) > 1 else 0.0) + cur[-1][3]
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:                   # trop de lignes : la dernière gardée finit par « … »
        lines = lines[:max_lines]
        last = lines[-1]
        t, col, bold, _w = last[-1]
        before = sum(i[3] for i in last[:-1]) + gap * (len(last) - 1)
        t = cut(t, bold, max(inner - before, 0.0))
        last[-1] = (t, col, bold, width(t, bold))
    lines = lines or [[]]
    if memo_key is not None:
        if len(_WRAP_MEMO) > 300:
            _WRAP_MEMO.clear()
        _WRAP_MEMO[memo_key] = lines
    return lines


CMD_CHIP_KEYS = {"Esc": ('ESC', ""), "Enter": ('RET', ""), "Enter/Space": ('RET', ""), "Tab": ('TAB', ""), "Space": ('SPACE', " "), "Backspace": ('BACK_SPACE', "")}


class CmdKeyEvent:
    """Touche simulée (clic sur une puce de la barre) : reprend la position de la souris de l'événement réel."""

    def __init__(self, real, etype, uni=""):
        self._real = real
        self.type, self.value, self.unicode = etype, 'PRESS', uni
        self.shift = self.ctrl = self.alt = self.oskey = False
        self.is_repeat = False

    def __getattr__(self, name):
        return getattr(self._real, name)


def cmd_chip_key(key):
    """Touche (type, caractère) qu'une puce de la barre représente, ou None (X/Y/Z, Shift... : non cliquable)."""
    if key in CMD_CHIP_KEYS:
        return CMD_CHIP_KEYS[key]
    if len(key) == 1 and key.isalpha() and key.isupper():
        return key, key.lower()
    return None


def cmd_hit(area, mx_abs, my_abs):
    """Élément cliquable de la barre sous la souris : (kind, valeur) ou None."""
    try:
        region = find_window_region(area, mx_abs, my_abs)
        if region is None:                     # 4 vues : la souris est peut-être dans une autre des quatre
            area = quad_area_at(area, mx_abs, my_abs)
            region = find_window_region(area, mx_abs, my_abs) if area is not None else None
        if region is None:
            return None
        ptr = area.as_pointer()
        x, y = mx_abs - region.x, my_abs - region.y
        for x0, y0, x1, y1, kind, val in _QUAD["hit"].get(ptr, ()):         # titre de la vue (4 vues) : dans sa région
            if x0 <= x <= x1 and y0 <= y <= y1:
                return kind, val
        q = quad_bars(area)
        if q is not None:                      # 4 vues : les barres de la vue active, posées sur l'ensemble des quatre
            ptr, fr = q[0].as_pointer(), q[1]
        else:
            fr = bars_frame(area, region)      # (4 vues de Blender, Toggle Quad View : l'ensemble de ses quatre régions)
        x, y = mx_abs - fr[0], my_abs - fr[1]
        for x0, y0, x1, y1, kind, val in tuple(_CMD["hit"].get(ptr, ())) + tuple(_VBAR["hit"].get(ptr, ())):
            if x0 <= x <= x1 and y0 <= y <= y1:
                return kind, val
    except (AttributeError, ReferenceError, RuntimeError):
        pass
    return None


def new_view_dialog_later(context):
    """« + » : ouvre le menu des vues un instant après le clic, quand le bouton de la souris est déjà relâché
    (sinon le relâchement valide ou ferme aussitôt le menu : il fallait maintenir le clic)."""
    win, area = context.window, context.area
    region = next((r for r in area.regions if r.type == 'WINDOW'), None) if area is not None else None

    def run():
        try:
            with bpy.context.temp_override(window=win, area=area, region=region):
                bpy.ops.wm.call_menu(name=DESSIN_MT_named_views.bl_idname)
        except (RuntimeError, ReferenceError, TypeError):
            pass
        return None
    bpy.app.timers.register(run, first_interval=0.25)


def bars_in_owner(context, owner, fn):
    """Fait fn(contexte) dans la vue `owner`, comme si la souris y était."""
    with context.temp_override(area=owner, region=_win_region(owner)):
        return fn(bpy.context)


def bars_owner_do(context, fn):
    """Fait fn(contexte) dans la vue que les barres montrent. Avec les 4 vues affichées, c'est la vue active : un clic
    sur un onglet change sa vue à elle, pas celle de la vue du bas où la barre est dessinée."""
    q = quad_bars(context.area)
    if q is not None and q[0].as_pointer() != context.area.as_pointer():
        try:
            return bars_in_owner(context, q[0], fn)
        except (TypeError, RuntimeError, AttributeError, ReferenceError):
            pass
    return fn(context)


def bar_view_click(context, name):
    """Clic sur un onglet de vue."""
    bars_owner_do(context, lambda c: bpy.ops.dessin.view_restore('INVOKE_DEFAULT', name=name))


def _cmd_click_do(context, kind, val):
    if kind == 'open':
        bpy.ops.dessin.command_line('INVOKE_DEFAULT')
    elif kind == 'key' and val == "Esc":
        bpy.ops.dessin.tool_exit()
    elif kind == 'key' and val in ("F", "C") and DessinBase.active_tool_id(context) == "dessin.trim_tool":
        bpy.ops.dessin.trim_mode(mode='FENCE' if val == "F" else 'CROSSING')
    elif tab_click(context, kind, val):
        pass                               # onglet d'une mise en page, ou retour au modèle depuis une mise en page
    elif kind == 'view':
        bpy.ops.dessin.view_restore('INVOKE_DEFAULT', name=val)
    elif kind == 'viewmenu':
        new_view_dialog_later(context)
    elif kind == 'osnap':
        vbar_toggle(context, val)
    elif kind == 'mode':
        mode_click(context, val)


def cmd_click_idle(context, event):
    """Clic sur une puce alors qu'aucune commande n'est en cours (outil armé ou Select) : True si le clic est consommé."""
    hit = cmd_hit(context.area, event.mouse_x, event.mouse_y)
    if hit is None:
        quad_focus_set(context.area)               # 4 vues : la vue où l'on clique devient la vue active
        return False
    kind, val = hit
    try:
        if not quad_click(context, kind):          # (bouton des 4 vues, titre d'une vue : menu d'affichage, double-clic)
            bars_owner_do(context, lambda c: _cmd_click_do(c, kind, val))
    except RuntimeError:
        pass
    return True


def _cmd_theme():
    """Couleurs du thème Blender de l'utilisateur (fond d'en-tête, texte, sélection de menu)."""
    try:
        th = bpy.context.preferences.themes[0]
        ui = th.user_interface
        bg = tuple(th.view_3d.space.header)
        fg = tuple(ui.wcol_menu_item.text)
        sel = tuple(ui.wcol_menu_item.inner_sel)
        sel_t = tuple(ui.wcol_menu_item.text_sel)
        acc = tuple(ui.wcol_menu_item.inner_sel)
    except (AttributeError, IndexError, TypeError):
        bg, fg, sel, sel_t, acc = (0.15, 0.15, 0.15, 1.0), (0.9, 0.9, 0.9, 1.0), (0.28, 0.45, 0.7, 1.0), (1, 1, 1, 1), (0.42, 0.65, 1.0, 1.0)
    try:                     # champ de saisie : celui des champs de texte du thème (clair dans un thème clair)
        ui = bpy.context.preferences.themes[0].user_interface
        field, field_t = tuple(ui.wcol_text.inner_sel), tuple(ui.wcol_text.text_sel)
    except (AttributeError, IndexError, TypeError):
        field, field_t = (0.07, 0.07, 0.08, 1.0), (0.9, 0.9, 0.9, 1.0)

    def mix(a, b, k):
        return (a[0] * k + b[0] * (1 - k), a[1] * k + b[1] * (1 - k), a[2] * k + b[2] * (1 - k))
    accent = tuple(min(1.0, c * 0.55 + 0.45) for c in acc[:3])
    return {"bg": (*bg[:3], 0.93), "fg": (*fg[:3], 1.0), "dim": (*mix(fg, bg, 0.86), 1.0), "faint": (*mix(fg, bg, 0.38), 1.0),
            "sel": (*sel[:3], 1.0), "sel_t": (*sel_t[:3], 1.0), "acc": (*accent, 1.0),
            "chip": (*mix(fg, bg, 0.14), 1.0), "line": (*mix(fg, bg, 0.22), 1.0),
            "warn": (*mix((1.0, 0.62, 0.22), fg, 0.8), 1.0),
            "field": (*field[:3], 1.0), "field_t": (*field_t[:3], 1.0)}


def _blend_on():
    """Rétablit le mélange alpha avant un tracé. Blender le coupe après CHAQUE texte (blf.draw) : sans cela, tout ce qui
    est dessiné après un texte (la pastille des modes après les onglets, une info-bulle, la ligne de commande après la
    liste de suggestions) est écrit sans mélange, avec son opacité de 0,93 telle quelle, et paraît plus transparent que
    les pastilles dessinées avant tout texte. Les traits lissés des icônes en ont besoin aussi."""
    gpu.state.blend_set('ALPHA')


def _cmd_bold(on):
    """Active / désactive le gras du texte (police variable de Blender 4+)."""
    try:
        (blf.enable if on else blf.disable)(0, blf.BOLD)
    except (AttributeError, TypeError, RuntimeError):
        pass


# ---- Bulle de saisie d'une valeur (Gizmo : clic sur une poignée, puis on tape le nombre), dans le style des barres ----
_VBUBBLE = {"handle": None, "area": None, "data": None, "t0": 0.0, "areaobj": None}
VBUBBLE_SCALE = 0.85     # taille de la bulle par rapport aux barres du bas
VBUBBLE_POP = 0.14       # durée de la petite animation d'apparition (s), comme la bulle de Rhino


def value_bubble_show(area, anchor, parts, text):
    """Affiche (ou met à jour) la bulle près du point `anchor` (pixels de la région) : `parts` = [(texte, couleur ou None,
    gras)] pour la question (« Distance to move in » + « Y » en couleur), `text` = ce qui est tapé."""
    if _VBUBBLE["data"] is None:          # elle apparaît : petite animation (elle grandit depuis la poignée)
        _VBUBBLE["t0"] = time.monotonic()
        _VBUBBLE["areaobj"] = area.as_pointer() if area is not None else None      # (pointeur : zone peut-être fermée ensuite)
        try:
            bpy.app.timers.register(_vbubble_tick, first_interval=0.016)
        except (ValueError, RuntimeError):
            pass
    _VBUBBLE["data"] = (tuple(anchor), list(parts), text)
    if _VBUBBLE["handle"] is None:
        _VBUBBLE["handle"] = bpy.types.SpaceView3D.draw_handler_add(value_bubble_draw, (), 'WINDOW', 'POST_PIXEL')
    _VBUBBLE["area"] = area.as_pointer() if area is not None else None
    if area is not None:
        area.tag_redraw()


def _vbubble_tick():
    """Redessine la vue pendant l'animation d'apparition, puis s'arrête."""
    ptr = _VBUBBLE.get("areaobj")
    try:
        a = next((a for w in bpy.context.window_manager.windows for a in w.screen.areas if a.as_pointer() == ptr), None)
        if a is None:
            return None
        a.tag_redraw()
    except (ReferenceError, AttributeError, RuntimeError):
        return None
    if _VBUBBLE["data"] is None or time.monotonic() - _VBUBBLE["t0"] > VBUBBLE_POP + 0.05:
        return None
    return 0.016


def vbubble_pop(now=None):
    """Avancement de l'animation d'apparition : 0 au début, 1 à la fin (courbe qui ralentit à l'arrivée)."""
    t = ((time.monotonic() if now is None else now) - _VBUBBLE["t0"]) / VBUBBLE_POP
    t = min(max(t, 0.0), 1.0)
    return 1.0 - (1.0 - t) ** 3


def value_bubble_hide(area=None):
    if _VBUBBLE["handle"] is not None:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(_VBUBBLE["handle"], 'WINDOW')
        except (ValueError, RuntimeError):
            pass
    _VBUBBLE.update(handle=None, area=None, data=None, areaobj=None)
    if area is not None:
        try:
            area.tag_redraw()
        except ReferenceError:
            pass


def value_bubble_draw():
    context = bpy.context
    d = _VBUBBLE["data"]
    if d is None or context.area is None or context.area.as_pointer() != _VBUBBLE["area"]:
        return
    region = context.region
    (ax, ay), parts, text = d
    try:
        sysp = context.preferences.system
        base = max(1.0, (sysp.ui_scale or 1.0) / max(1.0, sysp.pixel_size or 1.0))
    except (AttributeError, ReferenceError):
        base = 1.0
    sc = _bars_pixel() * (1.0 + (base - 1.0) * 0.5) * CMD_SIZE_BASE * (pref("cmd_size") or 100) / 100.0
    k = vbubble_pop()
    sc *= VBUBBLE_SCALE * (0.7 + 0.3 * k)      # apparition : la bulle grandit simplement depuis la poignée (sans fondu)
    th = _cmd_theme()
    size = 12 * sc
    W = lambda t: blf.dimensions(0, t)[0]
    padx, pady, gap = 13 * sc, 11 * sc, 8 * sc
    field_h = size * 2.0
    _cmd_font(size)
    widths = []
    for t, _c, bold in parts:
        _cmd_bold(bold)
        widths.append(W(t))
    _cmd_bold(False)
    title_w = sum(widths)
    _cmd_font(size * 1.1)
    text_w = W(text or "0")
    w = max(title_w, text_w + 40 * sc, 150 * sc) + 2 * padx
    h = pady + size + gap + field_h + pady
    tail = 9 * sc
    right = ax + tail + 6 * sc + w <= region.width - 8 * sc       # à droite de la poignée, sinon à gauche
    x0 = ax + tail + 4 * sc if right else ax - tail - 4 * sc - w
    y0 = min(max(ay - h / 2.0, 8 * sc), region.height - h - 8 * sc)
    x1, y1 = x0 + w, y0 + h
    ty = min(max(ay, y0 + 14 * sc), y1 - 14 * sc)               # pointe vers la poignée
    shader = get_shader('2D')

    def fill(col, tris):
        _blend_on()
        shader.bind()
        shader.uniform_float("color", col)
        batch_for_shader(shader, 'TRIS', {"pos": tris}).draw(shader)
        _aa_edge(col, tris)          # bords lissés, comme les widgets de Blender

    rad = 11 * sc
    bx = x0 if right else x1
    tip = (bx - tail, ty) if right else (bx + tail, ty)
    fill(th["line"], _cmd_rrect(x0 - 1, y0 - 1, x1 + 1, y1 + 1, rad + 1))
    fill(th["line"], [(bx, ty - tail - 1), (bx, ty + tail + 1), (tip[0] - (1 if right else -1), ty)])
    fill(th["bg"], _cmd_rrect(x0, y0, x1, y1, rad))
    fill(th["bg"], [(bx + (1 if right else -1), ty - tail), (bx + (1 if right else -1), ty + tail), tip])
    # question, centrée ; l'axe dans sa couleur
    _cmd_font(size)
    x = x0 + (w - title_w) / 2.0
    yt = y1 - pady - size * 0.85
    for (t, col, bold), tw in zip(parts, widths):
        _cmd_bold(bold)
        blf.color(0, *(col if col is not None else th["fg"]))
        blf.position(0, x, yt, 0)
        blf.draw(0, t)
        x += tw
    _cmd_bold(False)
    # champ : couleurs d'un champ de texte en cours de saisie du thème, contour de la couleur de sélection, valeur tapée
    # et curseur
    fx0, fy0, fx1, fy1 = x0 + padx, y0 + pady, x1 - padx, y0 + pady + field_h
    fill(th["sel"], _cmd_rrect(fx0 - 1, fy0 - 1, fx1 + 1, fy1 + 1, 8 * sc + 1))
    fill(th["field"], _cmd_rrect(fx0, fy0, fx1, fy1, 8 * sc))
    _cmd_font(size * 1.1)
    blf.color(0, *th["field_t"])
    tx = fx0 + 9 * sc
    tyy = fy0 + (field_h - size * 1.1) / 2.0 + size * 0.15
    blf.position(0, tx, tyy, 0)
    blf.draw(0, text)
    cx = tx + (W(text) if text else 0.0) + 2 * sc
    fill(th["field_t"], _cmd_quad(cx, fy0 + field_h * 0.22, cx + max(1.0, 1.2 * sc), fy1 - field_h * 0.22))


class _RRect(list):
    """Triangles d'un rectangle arrondi, avec son contour (ring) pour en lisser le bord."""
    ring = ()


def _aa_edge(col, tris):
    """Lisse le bord d'une forme pleine : un trait lissé d'un pixel suit son contour. Sans cela, les triangles sont
    dessinés sans anticrénelage et les arrondis des barres paraissent crénelés à côté des widgets de Blender."""
    ring = getattr(tris, "ring", None)
    if not ring or len(ring) < 3:
        return
    try:
        sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
        sh.bind()
        sh.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
        sh.uniform_float("lineWidth", 1.0)
        sh.uniform_float("color", col)
        pts = [(x, y, 0.0) for x, y in ring] + [(ring[0][0], ring[0][1], 0.0)]
        batch_for_shader(sh, 'LINE_STRIP', {"pos": pts}).draw(sh)
    except Exception:           # nuanceur absent : le bord reste net mais crénelé, comme avant
        pass


def _cmd_rrect(x0, y0, x1, y1, r, n=7):
    """Triangles d'un rectangle aux coins arrondis (éventail autour du centre)."""
    r = max(0.0, min(r, (x1 - x0) / 2.0, (y1 - y0) / 2.0))
    n = max(n, int(r * 0.9))                     # assez de segments pour un arrondi régulier (grands rayons, Retina)
    ring = []
    for cx, cy, a0 in ((x1 - r, y1 - r, 0.0), (x0 + r, y1 - r, 90.0), (x0 + r, y0 + r, 180.0), (x1 - r, y0 + r, 270.0)):
        for k in range(n + 1):
            a = math.radians(a0 + 90.0 * k / n)
            ring.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    c = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
    out = _RRect()
    for k in range(len(ring)):
        out += [c, ring[k], ring[(k + 1) % len(ring)]]
    out.ring = ring
    return out


CMD_FRAG = None


def cmd_parse_prompt(txt):
    """Invite d'un outil -> (titre, phrase principale, détails, puces [(touche, libellé)], extras [(texte, fort)])."""
    import re
    global CMD_FRAG
    if CMD_FRAG is None:
        key = r"(?:Esc|Enter|Tab|Space|Backspace|[A-Z])"
        # une touche ou plusieurs (« Enter/Space », « Enter / Esc ») avant les deux-points
        CMD_FRAG = re.compile(r"(?:(?<=\s)|^)(" + key + r"(?:\s?/\s?" + key + r")*):\s*([^,;·()\[\]]+?)(?=,\s|\s{2,}|\s·|$)")
    segs = [t.strip() for t in re.split(r"\s{2,}\|\s{2,}", txt) if t.strip()]      # séparateur « | » (2 ou 3 espaces)
    if not segs:
        return "", "", [], [], []
    title, _sep, rest = segs[0].partition(" : ")
    if not _sep:
        title, rest = "", segs[0]
    chips, details = [], []

    def take(m):
        inner = m.group(1).strip()
        if len(inner) > 24:
            details.append(re.sub(r"\s*\|\s*", "  ·  ", inner))      # long : détail sous forme de texte discret
        else:
            chips.append(inner)
        return " "

    def take2(m):
        chips.append(m.group(1) + ": " + m.group(2).strip())
        return " "
    rest = re.sub(r"\[([^\]]*)\]", take, rest)
    rest = re.sub(r"\(([^)]*)\)", take, rest)
    rest = CMD_FRAG.sub(take2, rest)
    rest = re.sub(r"\s+", " ", rest).strip(" ·,")
    rest = re.sub(r"\s+([,;])", r"\1", rest)          # (une parenthèse retirée laisse « edges , then » : « edges, then »)
    extras = []
    for sgm in segs[1:]:
        m = re.match(r"S: snap (\w+)(?: \[(.*)\])?", sgm)
        if m:
            chips.append("S: snap " + m.group(1) + (" · " + m.group(2) if m.group(2) else ""))
            continue
        if sgm.startswith("[") and sgm.endswith("]"):
            chips.append(sgm[1:-1])
            continue
        left = CMD_FRAG.sub(take2, sgm)
        left = re.sub(r"\s+", " ", left).strip(" ·,")
        if left:
            extras.append((left, left.startswith("typed:") or left[:1].isdigit()))
    for k, c in enumerate(chips):
        if c.startswith("Esc: cancel") and not any(x.startswith("Enter") for x in chips):
            pass
    out = []
    for c in chips:
        k, _s, lab = c.partition(": ")
        out.append((k, lab) if _s else ("", c))
    return title, rest, details, out, extras


def dodge_seams(row, xs, seams, lo, hi, m):
    """4 vues : décale les pastilles d'une ligne pour qu'aucune ne soit coupée par la séparation entre les deux vues du
    bas. row : [(clé, largeur)] ; xs : leur bord gauche ; seams : [(x0, x1)] des séparations ; lo / hi : limites de la
    place libre ; m : marge de chaque côté de la séparation. La ligne se coupe en deux entre deux pastilles (le moins
    de déplacement possible), ou glisse d'un seul bloc d'un côté ; si rien ne tient, elle reste telle quelle."""
    xs = list(xs)
    for s0, s1 in seams:
        a, b = s0 - m, s1 + m
        if not any(x < b and x + w > a for x, (_k, w) in zip(xs, row)):
            continue
        n = len(row)
        best = None
        for i in range(n + 1):                         # i pastilles à gauche de la séparation, les autres à droite
            sl = (a - (xs[i - 1] + row[i - 1][1])) if i > 0 else None
            sr = (b - xs[i]) if i < n else None
            if sl is None:
                sl = sr
            if sr is None:
                sr = sl
            new = [x + (sl if j < i else sr) for j, x in enumerate(xs)]
            if new[0] < lo - 0.5 or new[-1] + row[-1][1] > hi + 0.5:
                continue
            cost = max(abs(sl), abs(sr))
            if best is None or cost < best[0]:
                best = (cost, new)
        if best is not None:
            xs = best[1]
    return xs


def bar_layout(ptr, region_w, left, right, sc, vw, cw, mw, hc, mh=0.0, seams=()):
    """Position des trois pastilles du bas (onglets de vue, ligne de commande, boutons de mode).
    Une seule ligne si tout tient entre la barre d'outils et la barre latérale ; sinon la ligne de commande passe
    au-dessus, seule, et les onglets + modes restent côte à côte en bas (leur forme réduite, choisie par bars_compact,
    le garantit ; ils ne s'empilent plus que dans une vue trop étroite pour quoi que ce soit).
    Retourne {"views": (x, y), "cmd": (x, y), "modes": (x, y)} (bas-gauche de chaque pastille)."""
    G = 18 * sc
    hp = 11 * sc * 1.6 + 11 * sc                       # hauteur d'une pastille d'onglets / de modes
    heights = {"views": hp, "modes": mh or hp, "cmd": hc}
    avail = region_w - left - right - 24 * sc
    parts = [(k, w) for k, w in (("views", vw), ("cmd", cw), ("modes", mw)) if w > 0]
    out = {}
    total = sum(w for _k, w in parts) + G * max(0, len(parts) - 1)
    lo, hi, mg = left + 12 * sc, region_w - right - 12 * sc, 6 * sc

    def place(row, x):
        xs = []
        for _k, w in row:
            xs.append(x)
            x += w + G
        return dodge_seams(row, xs, seams, lo, hi, mg) if seams else xs
    if not (_GROUP["cmd_row"].get(ptr) and cw > 0) and total <= avail:
        x = group_center(region_w, left, right, total, sc) - total / 2.0
        for (k, w), x in zip(parts, place(parts, x)):
            out[k] = (x, 16 * sc + (0.0 if k == "cmd" else max(0.0, (hc - hp) / 2.0)))
        return out
    rows = []
    low = [(k, w) for k, w in parts if k != "cmd"]
    if len(low) == 2 and low[0][1] + G + low[1][1] > avail:
        rows = [[low[1]], [low[0]]]                   # très étroit : modes en bas, onglets au-dessus
    elif low:
        rows = [low]
    if cw > 0:
        rows.append([("cmd", cw)])
    y = 16 * sc
    for row in rows:
        total = sum(w for _k, w in row) + G * (len(row) - 1)
        x = group_center(region_w, left, right, total, sc) - total / 2.0
        rowh = max(heights[k] for k, _w in row)
        for (k, w), x in zip(row, place(row, x)):
            out[k] = (x, y + (rowh - heights[k]) / 2.0)     # (vues à côté de deux rangées d'icônes : centrées en hauteur)
        y += rowh + 8 * sc
    return out


def cmd_fixed_width(avail, share, own_row, vw, mw, sc, typing=False):
    """Largeur de la ligne de commande dans une vue réduite. avail : place libre entre les panneaux ; share : ce qu'il reste à côté des onglets
    et des modes ; own_row : elle est seule sur sa ligne, au-dessus ; vw, mw : largeurs des onglets et de la barre de
    modes (0 si absents) ; typing : on est en train de taper une commande (il faut alors la place d'écrire)."""
    G = 18 * sc
    if own_row:
        if vw and mw:
            below = vw + G + mw if vw + G + mw <= avail else max(vw, mw)      # même règle que bar_layout
        else:
            below = vw or mw
        w = min(below, avail) if below else min(avail, 760 * sc)
        w = max(w, min(120 * sc, avail))
    else:
        w = max(160.0, min(share, mw or 760 * sc))
    if typing:
        w = max(w, min(avail, 300 * sc))
    return w


def group_center(width, left, right, groupw, sc):
    """Centre horizontal du groupe (onglets + commande + modes) : au milieu de la place laissée libre entre la barre
    d'outils et la barre latérale, donc avec la même marge des deux côtés, et jamais sous l'un des panneaux."""
    c = (left + (width - right)) / 2.0           # centre de la zone visible, panneaux déduits
    lo = left + 12 * sc + groupw / 2.0
    hi = width - right - 12 * sc - groupw / 2.0
    if lo > hi:
        return c
    return min(max(c, lo), hi)


def bars_hidden(context, ptr, busy, views=False, area=None):
    """Barres du bas masquées avec le bouton de l'en-tête de la vue 3D (à côté de Selectability & Visibility). La barre de
    commande revient le temps de taper ou de suivre une commande ; les onglets de vue restent masqués. Une barre masquée
    n'est plus cliquable."""
    try:
        shown = context.scene.dessin.show_bars
    except AttributeError:
        shown = True
    if shown and area is not None and blender_tools_view(area, context):
        shown = False        # vue passée aux outils de Blender (le W) : Blender classique, sans les barres de Wanderer
    if shown or (busy and not views):
        return False
    (_VBAR if views else _CMD)["hit"].pop(ptr, None)
    return True


class BarsFrame:
    """Cadre des barres quand il n'est pas une région : l'ensemble des 4 vues. clear : aucun panneau ne recouvre le bas
    du cadre (4 vues séparées : la barre d'outils n'est que dans la vue du haut) ; ptrs : les vues qui se le partagent."""
    __slots__ = ("x", "y", "width", "height", "clear", "ptrs", "seams")

    def __init__(self, x, y, width, height, clear=False, ptrs=(), seams=()):
        self.x, self.y, self.width, self.height, self.clear, self.ptrs = x, y, width, height, clear, ptrs
        self.seams = seams           # 4 vues : séparations entre les vues du bas, (x0, x1) dans le cadre


class BarsContext:
    """Contexte du dessin des barres quand elles montrent une autre vue que celle qui se dessine (4 vues : la vue active)."""

    def __init__(self, context, area):
        self._c = context
        self.area = area
        self.space_data = area.spaces.active
        self.region = _win_region(area)
        self.region_data = getattr(self.space_data, "region_3d", None)

    def __getattr__(self, name):
        return getattr(self._c, name)


def bars_signature(owner, frame):
    """Ce que montrent les barres : quand il change, les autres vues qui se partagent le cadre sont redessinées."""
    ptr = owner.as_pointer()
    st = _CMD["input"]
    typed = (st.get("text"), st.get("sel"), st.get("tab")) if st is not None and st.get("area") == ptr else None
    pos = bar_mouse(ptr, frame)
    return (ptr, tuple(_CMD["hit"].get(ptr, ())), tuple(_VBAR["hit"].get(ptr, ())), _CMD["prompt"].get(bars_cmd_ptr(ptr)), typed,
            None if pos is None else (round(pos[0]), round(pos[1])), len(_CMD["log"]))


def bars_cmd_ptr(ptr):
    """Vue dont la ligne de commande montre l'invite : celle-ci. Avec les 4 vues, quand elle n'a rien en cours : celle
    des quatre où une commande est en cours (une commande de dessin suit la souris d'une vue à l'autre)."""
    if _CMD["op"].get(ptr) is not None or _CMD["prompt"].get(ptr):
        return ptr
    peers = quad_peers(ptr)
    if len(peers) > 1:
        for p in peers:
            if _CMD["op"].get(p) is not None:
                return p
        for p in peers:
            if _CMD["prompt"].get(p):
                return p
    return ptr


def bars_sync(area, owner, frame):
    """4 vues : la vue qui vient de dessiner les barres fait redessiner celles qui montrent encore l'ancien état (au plus
    dix fois par seconde chacune : jamais de boucle de dessin)."""
    try:
        sig = bars_signature(owner, frame)
        drawn, last = _QUAD["drawn"], _QUAD["sync"]
        me = area.as_pointer()
        drawn[me] = sig
        now = time.monotonic()
        for a in owner.id_data.areas:
            p = a.as_pointer()
            if p != me and p in frame.ptrs and drawn.get(p) != sig and now - last.get(p, 0.0) > 0.1:
                last[p] = now
                a.tag_redraw()
    except (AttributeError, ReferenceError, RuntimeError, TypeError):
        pass


_WIRE = {}       # pointeur de la vue -> (était en perspective, ombrage d'avant le passage en 2D)


def ortho_wire_apply(area, is_2d):
    """Préférence « Wireframe in 2D views » : vue orthogonale -> Wireframe ; retour en perspective -> ombrage d'avant."""
    ptr = area.as_pointer()
    sh = area.spaces.active.shading
    rec = _WIRE.get(ptr)
    if rec is None:
        _WIRE[ptr] = (not is_2d, None)
        return False
    was_persp, before = rec
    if is_2d and was_persp:
        _WIRE[ptr] = (False, sh.type)
        if sh.type != 'WIREFRAME':
            sh.type = 'WIREFRAME'
            return True
    elif not is_2d and not was_persp:
        _WIRE[ptr] = (True, None)
        if before and before != 'WIREFRAME' and sh.type == 'WIREFRAME':
            sh.type = before
            return True
    return False


def ortho_wire_watch(area):
    """Appelé au dessin de chaque vue : le changement d'ombrage est fait juste après (pas pendant le dessin)."""
    if not pref("ortho_wire"):
        _WIRE.clear()
        return
    try:
        is_2d = view_is_2d(area)
        rec = _WIRE.get(area.as_pointer())
    except (AttributeError, ReferenceError):
        return
    if rec is not None and rec[0] == (not is_2d):
        return                                  # rien n'a changé
    win = bpy.context.window
    scr = bpy.context.screen
    ptr = area.as_pointer()

    def later():
        try:
            for a in scr.areas:
                if a.as_pointer() == ptr and a.type == 'VIEW_3D':
                    if ortho_wire_apply(a, view_is_2d(a)):
                        a.tag_redraw()
        except (AttributeError, ReferenceError, RuntimeError):
            pass
        return None
    if rec is None:
        later()                                 # première fois : on note seulement l'état (rien n'est changé)
    else:
        bpy.app.timers.register(later, first_interval=0.0)


def bars_draw(draw):
    """Dessine une barre du bas dans son cadre. Une vue 3D ordinaire : sa région. Les 4 vues (séparées, ou le Toggle Quad
    View de Blender) : l'ensemble des quatre — chaque vue dessine alors la même barre, décalée, et n'en montre que sa
    part : on voit une seule barre, centrée sous les quatre vues, au lieu d'une barre par vue."""
    context = bpy.context
    area, region = context.area, context.region
    if area is None or region is None:
        return
    quad_guard_soon(context.screen, context.window)    # (4 vues fusionnées ou recoupées à la main : elles sont refaites)
    ortho_wire_watch(area)
    q = quad_bars(area)
    kind = quad_extra_kind(area) if q is None else None
    if kind is not None:                        # colonne de la barre d'outils, bande de l'en-tête, colonne N : aucune barre
        if kind == 'COLUMN':
            quad_column_watch(area, context.window)  # (la barre d'outils a changé de largeur : la colonne la suit)
        return
    if q is not None:                           # 4 vues séparées : les barres de la vue active
        owner, fr, ptrs = q
        frame = BarsFrame(*fr, clear=True, ptrs=ptrs, seams=quad_seams(area, fr))
        with gpu.matrix.push_pop():
            gpu.matrix.translate((float(fr[0] - region.x), float(fr[1] - region.y)))
            draw(BarsContext(context, owner), owner, frame)
        bars_sync(area, owner, frame)
        return
    fr = bars_frame(area, region)
    if fr is None or (fr[0] == region.x and fr[1] == region.y and fr[2] == region.width and fr[3] == region.height):
        draw(context, area, region)
        return
    with gpu.matrix.push_pop():                 # Toggle Quad View de Blender : ses quatre régions
        gpu.matrix.translate((float(fr[0] - region.x), float(fr[1] - region.y)))
        draw(context, area, BarsFrame(*fr))


def bar_mouse_ptr(ptr, frame):
    """Vue dont la position de souris sert au survol des barres : celle-ci, ou parmi les 4 vues la dernière survolée."""
    ptrs = getattr(frame, "ptrs", None) or (ptr,)
    times = _CMD.get("mouse_t", {})
    best = None
    for p in ptrs:
        if p in _CMD["mouse"] and (best is None or times.get(p, 0.0) > times.get(best, 0.0)):
            best = p
    return best


def bar_mouse(ptr, frame):
    """Position de la souris dans le cadre des barres (elle est notée dans la région qu'elle survole), ou None."""
    p = bar_mouse_ptr(ptr, frame)
    if p is None:
        return None
    pos = _CMD["mouse"][p]
    org = _CMD.get("mouse_org", {}).get(p)
    if org is None:
        return pos
    return (pos[0] + org[0] - frame.x, pos[1] + org[1] - frame.y)


def cmd_bar_cb():
    bars_draw(cmd_bar_draw)


def cmd_bar_draw(context, area, region):
    """region : le cadre des barres (la région de dessin, ou l'ensemble des 4 vues de Blender)."""
    if not pref("cmd_line"):
        return
    ptr = area.as_pointer()
    cptr = bars_cmd_ptr(ptr)                   # (4 vues : la vue où la commande est en cours, si ce n'est pas la vue active)
    st = _CMD["input"] if (_CMD["input"] is not None and _CMD["input"]["area"] == ptr) else None
    prompt = _CMD["prompt"].get(cptr)
    tid = DessinBase.active_tool_id(context)
    if (not prompt and st is None and tid and tid.startswith("dessin.") and _CMD["op"].get(cptr) is None
            and tid not in _SELECT_TOOL_IDS):
        prompt = _CMD.get("tool_prompt", {}).get(tid)      # outil sélectionné mais pas encore « armé » par la souris
    if tid and tid.startswith("dessin.") and tid not in _SELECT_TOOL_IDS:
        _CMD["last"] = "tool:" + tid
    if bars_hidden(context, ptr, st is not None or _CMD["op"].get(cptr) is not None, area=area):
        return
    try:
        sysp0 = context.preferences.system
        base = max(1.0, (sysp0.ui_scale or 1.0) / max(1.0, sysp0.pixel_size or 1.0))   # agrandissement choisi dans les préférences (hors Retina)
    except (AttributeError, ReferenceError):
        base = 1.0
    sc = _bars_pixel() * (1.0 + (base - 1.0) * 0.5) * CMD_SIZE_BASE * (pref("cmd_size") or 100) / 100.0
    size = 11 * sc
    _cmd_font(size)
    lh = size * 1.6
    space = area.spaces.active
    sysp = context.preferences.system
    left, right = 0.0, 0.0
    if getattr(sysp, "use_region_overlap", False) and not getattr(region, "clear", False):
        for r in area.regions:
            if r.type == 'TOOLS' and getattr(space, "show_region_toolbar", True):
                left += r.width
            # la barre latérale (N) n'est pas déduite : les barres gardent leur place et leur taille, le panneau passe
            # par-dessus (N pour le refermer)
    cx = region.width / 2.0                                   # centre du viewport (toute la largeur, panneaux compris)
    vw0 = _GROUP["views"].get(ptr, 0.0)
    mw0 = modes_total_w(context, ptr, sc)
    # le groupe (onglets de vue + barre de commande + boutons de mode) est centré : il doit tenir entre les panneaux.
    # Vue trop étroite : la ligne de commande passe sur sa propre ligne, au-dessus des onglets et des modes (rien ne se chevauche)
    avail = region.width - left - right - 24 * sc          # place libre entre la barre d'outils et la barre latérale
    share = avail - ((vw0 + 18 * sc) if vw0 else 0.0) - mw0
    # vue réduite (icônes + initiales) : la ligne de commande est toujours en haut, seule sur sa ligne, même si elle
    # tiendrait entre les deux petites barres
    own_row = share < 360 * sc or bool(_GROUP["compact"].get(ptr))
    if _GROUP["cmd_row"].get(ptr) != own_row:
        _GROUP["cmd_row"][ptr] = own_row
        area.tag_redraw()
    # Vue large : la ligne de commande garde sa largeur d'origine, celle de son texte (jusqu'à 760 px).
    # Vue réduite (modes en icônes, vues en initiales) : largeur FIXE, pour des proportions nettes. Elle ne dépend plus du
    # texte (il se raccourcit, les puces passent à la ligne) et vaut exactement celle de l'ensemble des barres du dessous
    # (onglets + modes s'ils partagent une ligne, sinon la plus large des deux) : elle ne les dépasse jamais.
    fixed_w = bool(_GROUP["compact"].get(ptr))
    if fixed_w:
        maxw = cmd_fixed_width(avail, share, own_row, vw0, modes_layout(context, ptr, sc)[2] if mw0 else 0.0, sc, st is not None)
    else:
        maxw = max(160.0, min(avail if own_row else share, 760 * sc))
    th = _cmd_theme()
    padx = 14 * sc
    gap = 8 * sc
    chip_pad = 6 * sc
    pv = 5.5 * sc                                             # marge verticale (style « dock »)
    rad, irad = 11 * sc, 8 * sc                              # rayons : conteneur / éléments
    ch = lh - 2 * sc                                          # hauteur d'une puce
    W = lambda t: blf.dimensions(0, t)[0]

    sw_w, sw_h = 24 * sc, 14 * sc                            # interrupteur Quick Type

    def chip_w(k, lab):
        return chip_pad * 2 + W(k) + (W(" ") + W(lab) if lab else 0)

    def item_w(c):
        return (W(c[1]) + 7 * sc + sw_w + chip_pad) if c[0] == "q" else chip_w(c[1], c[2])

    def shrink(t, w):
        if W(t) <= w:
            return t
        while t and W(t + "…") > w:
            t = t[:-1]
        return t + "…"

    # contenu : lignes de pilule (liste d'éléments ("t", texte, couleur) ou ("c", touche, libellé))
    hits = []
    mouse = bar_mouse(ptr, region)
    lines, sugg_rows = [], []
    if st is not None:
        text = st["text"]
        lab = "Command"
        row = [("t", lab, "dim"), ("t", text + "▏", "fg")]
        last = cmd_by_key(_CMD["last"]) if _CMD["last"] else None
        tail = [("c", "Enter", "repeat " + last["label"], 'run')] if (not text and last is not None) else [("c", "Enter", "", 'run')]
        lines.append((row, tail))
        sugg = cmd_suggest(text)
        if st.get("tab") is not None:
            sugg = cmd_suggest(st["tab"])
        for i, e in enumerate(sugg):
            sugg_rows.append((i == st["sel"], e["label"], e.get("alias") or (e["names"][1] if len(e["names"]) > 1 else "")))
    elif prompt:
        title, body, details, chips, extras = cmd_parse_prompt(prompt)
        row = []
        if title:
            row.append(("t", title, "acc", True))            # nom de la commande : couleur d'accent, gras
        if body:
            row.append(("t", body, "acc", True))             # phrase principale : même couleur, gras
        for d_ in details:
            row.append(("t", d_, "dim"))                     # détails : discrets
        for t, strong in extras:
            row.append(("t", t, "fg" if strong else "faint"))
        lines.append((row, [("c", k, lab, 'key' if cmd_chip_key(k) else None) for k, lab in chips]))
    elif tid and tid.startswith("dessin.") and tid != DESSIN_TT_selection_boite.bl_idname:
        cls = cmd_tool_class(tid)
        name = cmd_clean_label(cls.bl_label) if cls is not None else tid
        hint = (getattr(cls, "dessin_hint", "") or (cls.bl_description if cls is not None else ""))
        note = cmd_notice_text() if cmd_notice_style() == 'warn' else None     # (pas le résultat d'une mesure précédente)
        chips_t = [("c", "Esc", "leave", 'key')]
        if tid == "dessin.trim_tool":
            try:
                fence = bpy.context.scene.dessin.trim_mode == 'FENCE'
            except (AttributeError, ReferenceError):
                fence = True
            hint = ("Drag a fence line across the parts to remove, or click one part" if fence else
                    "Drag a crossing box over the parts to remove, or click one part") + "  ·  cutting curves: select them first (none: all)"
            chips_t = [("c", "F", ("● " if fence else "") + "Fence", 'key'), ("c", "C", ("" if fence else "● ") + "Crossing", 'key')] + chips_t
        if note:
            en = cmd_clean_label(cls.__dict__.get("dessin_en_label", cls.bl_label)) if cls is not None else name
            body = note[len(en) + 1:].strip() if note.startswith(en + ":") else note      # le nom est déjà écrit devant
            lines.append(([("t", name, "acc", True), ("t", body, "warn", True)], chips_t))     # la commande vient de dire pourquoi elle n'a rien fait
        else:
            lines.append(([("t", name, "acc", True), ("t", hint, "dim")], chips_t))
    elif cmd_notice_text():
        lines.append(([("t", "›", "dim"), ("t", cmd_notice_text(), cmd_notice_style(), True)], []))
    else:
        last = cmd_by_key(_CMD["last"]) if _CMD["last"] else None
        key = pref("cmd_key")
        kname = {k: n for k, n, _d in CMD_KEY_ITEMS}.get(key, "")
        qt_on = mode_state(context, "cmd_type")
        if qt_on:                  # Quick Type : l'invite dit ce qu'une lettre va faire (beaucoup ne le voyaient pas)
            row = [("t", "›", "acc"), ("t", "Type any letter to start a command", "fg")]
        else:
            # la touche qui ouvre la ligne de commande est écrite dans l'invite (Espace ou Entrée, selon le réglage)
            row = [("t", "›", "dim"), ("t", ("Type a command by pressing " + kname) if (key != 'NONE' and kname) else "Type a command", "faint")]
            if last is not None and key != 'NONE':
                row.append(("t", ("repeat " + last["label"]) if lang() in ('EN', 'FR') else tr_label("repeat") + " " + tr_label(last["label"]), "faint"))
        idle_chips = []            # (plus de puce « Space » : la touche est dans l'invite)
        idle_chips.append(("q", tr_label("Quick Type"), "", 'mode'))      # interrupteur Quick Type, au bout du champ
        lines.append((row, idle_chips))

    # mise en page : une ligne ; un texte trop long passe à la ligne au lieu d'être coupé (invite de Fillet Edge...) ; les
    # puces passent sous le texte si elles ne tiennent pas à sa suite
    row, chips = lines[0]
    if lang() == 'FR':
        chips = [(c[0], c[1], tr_text(c[2]), c[3]) for c in chips]
    inner = maxw - 2 * padx
    if st is not None:                # saisie d'une commande : une seule ligne, le texte tapé se raccourcit
        row_items = []
        used = 0.0
        for item in row:
            a, b = tr_text(item[1]), item[2]
            bold = len(item) > 3 and item[3]
            _cmd_bold(bold)
            t = shrink(a, max(40 * sc, inner - used - (gap if used else 0)))
            row_items.append((t, b, bold))
            used += (gap if used else 0) + W(t)
            _cmd_bold(False)
        text_lines = [row_items]
    else:
        wrapped = cmd_wrap_row([(tr_text(item[1]), item[2], bool(len(item) > 3 and item[3])) for item in row if item[1]],
                               inner, gap, key=round(size, 2))
        text_lines = [[(t, b, bold) for t, b, bold, _w in ln] for ln in wrapped]
        used = max((sum(i[3] for i in ln) + gap * (len(ln) - 1) for ln in wrapped if ln), default=0.0)
    chips_w = sum(item_w(c) + gap for c in chips)
    two_rows = len(text_lines) > 1 or used + (gap + chips_w if chips else 0) > inner
    if st is not None:
        used = max(used, 300 * sc)
    chip_rows = []
    if two_rows and chips:            # les puces passent sous le texte ; si elles ne tiennent pas, elles continuent sur d'autres lignes
        chip_rows, curw = [[]], 0.0
        for c in chips:
            cw_ = item_w(c)
            if chip_rows[-1] and curw + gap + cw_ > inner:
                chip_rows.append([])
                curw = 0.0
            curw += cw_ + (gap if chip_rows[-1] else 0.0)
            chip_rows[-1].append(c)
    nrows = len(text_lines) + len(chip_rows)
    if fixed_w:
        width = maxw                # vue réduite : largeur fixe (voir cmd_fixed_width), le contenu s'y adapte
    else:
        rows_w = max((sum(item_w(c) for c in r_) + gap * (len(r_) - 1) for r_ in chip_rows), default=0.0)
        width = min(maxw, max(used + (0 if two_rows else (gap + chips_w if chips else 0)), rows_w if two_rows else 0) + 2 * padx)
    h = nrows * lh + 2 * pv + (nrows - 1) * 4 * sc
    if _GROUP["cmd"].get(ptr) != width or _GROUP["cmd_h"].get(ptr) != h:
        area.tag_redraw()          # les onglets / boutons de mode se calent sur ces valeurs : on se redessine une fois, sans attendre la souris
    _GROUP["cmd"][ptr] = width
    _GROUP["cmd_h"][ptr] = h
    vw = _GROUP["views"].get(ptr, 0.0)
    mw_raw = modes_layout(context, ptr, sc)[2] if mw0 else 0.0
    x0, y0 = bar_layout(ptr, region.width, left, right, sc, vw, width, mw_raw, h,
                        modes_height(sc, _GROUP["compact"].get(ptr) or 0), getattr(region, "seams", ()))["cmd"]
    shader = get_shader('2D')
    gpu.state.blend_set('ALPHA')

    def fill(col, tris):
        _blend_on()                    # (un texte dessiné juste avant a coupé le mélange alpha)
        shader.bind()
        shader.uniform_float("color", col)
        batch_for_shader(shader, 'TRIS', {"pos": tris}).draw(shader)
        _aa_edge(col, tris)          # bords lissés, comme les widgets de Blender

    def put(x, y, text, col):
        blf.color(0, *col)
        blf.position(0, x, y, 0)
        blf.draw(0, text)

    # liste de suggestions (au-dessus de la pilule, arrondie) : elle s'élargit jusqu'au nom le plus long (au plus deux fois
    # la largeur du champ, sans sortir de la vue) ; au-delà, l'alias puis le nom sont raccourcis (…)
    if sugg_rows:
        gap = 14 * sc
        need = max(W(lab) + (gap + W(alias) if alias else 0) for _s, lab, alias in sugg_rows) + 2 * padx
        room = region.width - left - right - 16 * sc
        lw = max(width, min(need, 2.0 * width, room))
        lx0 = max(left + 8 * sc, min(x0, region.width - right - 8 * sc - lw))
        sh = len(sugg_rows) * lh + 8 * sc
        sy0 = y0 + h + 6 * sc
        fill(th["line"], _cmd_rrect(lx0 - 1, sy0 - 1, lx0 + lw + 1, sy0 + sh + 1, rad + 1))
        fill(th["bg"], _cmd_rrect(lx0, sy0, lx0 + lw, sy0 + sh, rad))
        yy = sy0 + sh - 4 * sc - lh
        for si, (sel, lab, alias) in enumerate(sugg_rows):
            hits.append((lx0 + 5 * sc, yy, lx0 + lw - 5 * sc, yy + lh, 'sugg', si))
            if mouse is not None and hits[-1][0] <= mouse[0] <= hits[-1][2] and hits[-1][1] <= mouse[1] <= hits[-1][3]:
                sel = True
            if sel:
                fill(th["sel"], _cmd_rrect(lx0 + 5 * sc, yy, lx0 + lw - 5 * sc, yy + lh, irad))
            col_t = th["sel_t"] if sel else th["dim"]
            ty = yy + (lh - size) / 2.0 + size * 0.12
            avail = lw - 2 * padx
            if alias and W(lab) + gap + W(alias) > avail:
                alias = _fit_text(alias, max(avail * 0.35, avail - gap - W(lab)), W)
            if W(lab) + (gap + W(alias) if alias else 0) > avail:
                lab = _fit_text(lab, avail - (gap + W(alias) if alias else 0), W)
            put(lx0 + padx, ty, lab, col_t)
            if alias:
                put(lx0 + lw - padx - W(alias), ty, alias, th["sel_t"] if sel else th["faint"])
            yy -= lh
    # pilule (contour d'accent quand Quick Type attend une lettre)
    qt_lit = st is None and any(c[0] == "q" for c in chips) and mode_state(context, "cmd_type")
    fill(th["sel"] if qt_lit else th["line"], _cmd_rrect(x0 - 1, y0 - 1, x0 + width + 1, y0 + h + 1, rad + 1))
    fill(th["bg"], _cmd_rrect(x0, y0, x0 + width, y0 + h, rad))
    ty = y0 + h - pv - lh + (lh - size) / 2.0 + size * 0.12
    x = x0 + padx
    for l_i, line_items in enumerate(text_lines):
        x = x0 + padx
        for t, colname, bold in line_items:
            _cmd_bold(bold)
            put(x, ty - l_i * (lh + 4 * sc), t, th[colname])
            x += W(t) + gap
            _cmd_bold(False)

    qt_tip = [None]                   # zone de l'interrupteur Quick Type survolé (info-bulle)

    def draw_chips(chip_list, x, cy):
        for _k, k, lab, act in chip_list:
            if _k == "q":                 # « Quick Type » + interrupteur
                w = item_w((_k, k, lab, act))
                on = mode_state(context, "cmd_type")
                rect = (x, cy + 1 * sc, x + w, cy + 1 * sc + ch)
                hits.append((*rect, 'mode', "cmd_type"))
                over = mouse is not None and rect[0] <= mouse[0] <= rect[2] and rect[1] <= mouse[1] <= rect[3]
                if over:
                    qt_tip[0] = rect
                cty = cy + (lh - size) / 2.0 + size * 0.12
                put(x, cty, k, th["acc"] if on else (th["fg"] if over else th["dim"]))
                sx = x + W(k) + 7 * sc
                sy = cy + 1 * sc + (ch - sw_h) / 2.0
                fill(th["sel"] if on else th["line"], _cmd_rrect(sx, sy, sx + sw_w, sy + sw_h, sw_h / 2.0))
                kr = sw_h / 2.0 - 2 * sc
                kx = sx + sw_w - sw_h / 2.0 if on else sx + sw_h / 2.0
                fill(th["sel_t"] if on else (th["fg"] if over else th["dim"]),
                     _cmd_rrect(kx - kr, sy + sw_h / 2.0 - kr, kx + kr, sy + sw_h / 2.0 + kr, kr))
                x += w + gap
                continue
            w = chip_w(k, lab)
            rect = (x, cy + 1 * sc, x + w, cy + 1 * sc + ch)
            over = False
            if act:
                hits.append((*rect, act, k))
                over = mouse is not None and rect[0] <= mouse[0] <= rect[2] and rect[1] <= mouse[1] <= rect[3]
            fill(th["line"], _cmd_rrect(rect[0], rect[1], rect[2], rect[3], 6 * sc))
            fill(th["sel"] if over else th["chip"], _cmd_rrect(rect[0] + 1, rect[1] + 1, rect[2] - 1, rect[3] - 1, 6 * sc))
            cty = cy + (lh - size) / 2.0 + size * 0.12
            put(x + chip_pad, cty, k, th["sel_t"] if over else th["fg"])
            if lab:
                put(x + chip_pad + W(k) + W(" "), cty, lab, th["sel_t"] if over else th["dim"])
            x += w + gap

    if chip_rows:
        for r_i, row_chips in enumerate(chip_rows):
            draw_chips(row_chips, x0 + padx, y0 + h - pv - lh - (len(text_lines) + r_i) * (lh + 4 * sc))
    elif chips:
        total = sum(item_w(c) for c in chips) + gap * (len(chips) - 1)
        draw_chips(chips, x0 + width - padx - total if st is not None else x, y0 + h - pv - lh)
    if st is None and any(c[0] == "q" for c in chips):
        hits.append((x0, y0, x0 + width, y0 + h, 'open', ""))
    if qt_tip[0] is not None and _mode_tip_fresh(bar_mouse_ptr(ptr, region) or ptr):
        draw_quick_type_tip(qt_tip[0], y0 + h + 8 * sc, region.width, left, right, sc, size, lh, th, fill, put, W)      # un clic ailleurs dans le champ l'ouvre (après l'interrupteur)
    _CMD["hit"][ptr] = hits
    gpu.state.blend_set('NONE')


def quick_type_tip_lines():
    """Info-bulle de l'interrupteur Quick Type : à quoi il sert, et les raccourcis qui vont avec."""
    key = pref("cmd_key")
    kname = {k: n for k, n, _d in CMD_KEY_ITEMS}.get(key, "")
    open_ = (kname + " opens the command line.") if key != 'NONE' else "Click the command line to open it."
    return [("Quick Type", True),
            ("Typing a letter in the viewport starts a command with that letter (Enter or Space to run it).", False),
            ("On: letters run commands. Shift + letter still runs Blender's own shortcut.", False),
            ("Off: letters keep Blender's shortcuts. " + open_, False),
            ("Shift + Q: Quick Type on / off.", False)]


def draw_quick_type_tip(rect, ybot, region_w, left, right, sc, size, lh, th, fill, put, W):
    lines = [(tr_text(t), b) for t, b in quick_type_tip_lines()]
    tw = 0.0
    for t, b in lines:
        _cmd_bold(b)
        tw = max(tw, W(t))
        _cmd_bold(False)
    tw += 20 * sc
    th_ = len(lines) * lh + 8 * sc
    tx0 = max(min(rect[2] - tw, region_w - right - tw - 8 * sc), left + 8 * sc)
    fill(th["line"], _cmd_rrect(tx0 - 1, ybot - 1, tx0 + tw + 1, ybot + th_ + 1, 9 * sc))
    fill(th["bg"], _cmd_rrect(tx0, ybot, tx0 + tw, ybot + th_, 8 * sc))
    yy = ybot + th_ - 4 * sc - lh
    for t, b in lines:
        _cmd_bold(b)
        put(tx0 + 10 * sc, yy + (lh - size) / 2.0 + size * 0.12, t, th["fg"] if b else th["dim"])
        _cmd_bold(False)
        yy -= lh


CMD_SIZE_BASE = 0.9      # taille des barres au réglage 100 % (l'ancien 90 %, jugé plus juste à l'écran)
_VBAR = {"hit": {}, "handle": None}
_GROUP = {"cmd": {}, "views": {}, "cmd_h": {}, "cmd_row": {}, "compact": {}}


def vbar_toggle_state(context, key):
    try:
        return bool(getattr(context.scene.dessin, key))
    except (AttributeError, ReferenceError):
        return False


def vbar_toggle(context, key):
    """Bascule une option OSnap (clé = nom de la propriété de scene.dessin)."""
    st = context.scene.dessin
    setattr(st, key, not getattr(st, key))
    for win in context.window_manager.windows:
        for a in win.screen.areas:
            if a.type == 'VIEW_3D':
                a.tag_redraw()


def call_menu_later(context, name):
    """Ouvre un menu un instant après le clic (le bouton de la souris est alors relâché)."""
    win, area = context.window, context.area
    region = next((r for r in area.regions if r.type == 'WINDOW'), None) if area is not None else None

    def run():
        try:
            with bpy.context.temp_override(window=win, area=area, region=region):
                bpy.ops.wm.call_menu(name=name)
        except (RuntimeError, ReferenceError, TypeError):
            pass
        return None
    bpy.app.timers.register(run, first_interval=0.2)


# Quick Type en premier : au plus près de la ligne de commande, qu'il ouvre
MODE_BUTTONS = (("cmd_type", "Quick Type", "Quick Type on / off (Shift+Q): typing a letter starts the command line (letters then lose Blender's own shortcuts; Space still opens it)"),
                ("grid_snap", "Grid Snap", "Grid Snap (F9): the cursor snaps to the grid of the construction plane (arrow: snap spacing)"),
                ("ortho", "Ortho", "Ortho (F8): the cursor stays horizontal or vertical"),
                ("polar", "Polar", "Polar tracking (F10): the cursor snaps to angle steps (arrow: choose the step)"),
                ("osnap_enable", "OSnap", "Object snaps on / off (F3): End, Mid, Cen... (arrow: choose the snaps; Shift + click on one: one shot)"),
                ("smart_tracks", "SmartTrack", "Smart tracks on / off: alignment guides from points you hover"),
                ("gumball", "Gizmo", "Gizmo on / off: move / rotate / scale handles on the selection (arrow: Gizmo menu, orientation Global / Local / View, Snappy Dragging = object snaps while dragging, Dynamic Input)"),
                ("auto_cplane", "Auto CPlane", "Auto CPlane on / off: the construction plane follows the planar object or face you select (arrow: Sticky option, back to the ground plane)"),)
MODE_ARROWS = {"grid_snap": "gridsnapmenu", "polar": "polarmenu", "osnap_enable": "osnapmenu", "gumball": "gumballmenu",
               "auto_cplane": "autocplanemenu"}
OSNAP_LABELS = dict(OSNAP_BAR)


def grid_step_text(context):
    """Pas de Grid Snap écrit dans l'unité affichée de la scène : « 5 mm »."""
    try:
        v = grid_snap_shown(context.scene)
        label = unit_info(context.scene)[1]
    except (AttributeError, ReferenceError, TypeError, ValueError):
        return ""
    from .units_text import num_text
    return num_text(v, 6) + (f" {label}" if label else "")


def mode_label(context, key, label):
    """Libellé d'un bouton de mode ; OSnap annonce les accrochages ponctuels armés (« OSnap: Mid », « OSnap: End+Mid »)."""
    if key == "osnap_enable":
        labs = [OSNAP_LABELS.get(k, k) for k in oneshot_keys()]
        if labs:
            return tr_label("OSnap") + ": " + ("+".join(labs) if len(labs) <= 3 else "+".join(labs[:3]) + "…")
    return label


def mode_arrow_tip(context, key):
    """Info-bulle de la flèche d'un bouton de mode (clé du bouton)."""
    try:
        if key == "polar":
            st = context.scene.dessin
            return ("Polar step: " + {i.identifier: i.name for i in st.bl_rna.properties["polar_angle"].enum_items}
                    .get(st.polar_angle, "") + " (click to change)")
        if key == "grid_snap":
            return "Snap spacing: " + grid_step_text(context) + " (click to change)"
    except (AttributeError, ReferenceError, KeyError):
        pass
    return {"osnap_enable": "Object snaps: choose which ones are on  ·  Shift + click: one shot, only the snaps clicked this way act for the next point",
            "gumball": "Gizmo menu: relocate, reset, orientation (Global, Local, Normal, View...), Snappy Dragging (object snaps while dragging) or Smooth Dragging, Dynamic Input, settings",
            "auto_cplane": "Auto CPlane menu: Sticky option, back to the ground plane"}.get(key, "")


def point_requested(context):
    """Une commande attend un point : commande en cours dans une vue, ou outil de dessin armé (pas Select / Move)."""
    if any(op is not None for op in _CMD["op"].values()):
        return True
    tid = DessinBase.active_tool_id(context)
    return bool(tid and tid.startswith("dessin.") and tid not in _SELECT_TOOL_IDS)


def oneshot_validate(context):
    """Un accrochage ponctuel ne survit pas à sa commande : plus rien n'attend de point, il s'éteint (Maj tenu aussi)."""
    if oneshot_shown() and not point_requested(context):
        oneshot_reset()


def osnap_hold_event(context, event):
    """Maj tenu au-dessus des cases OSnap (la barre d'état) pendant qu'une commande demande un point : elles paraissent
    toutes décochées, pour cliquer celles que l'on veut (accrochage ponctuel) ; Maj relâché, ou la souris sortie de la
    barre, sans avoir rien cliqué : elles reviennent. Appelé pour chaque évènement vu par la commande en cours, et par le
    raccourci Maj de la fenêtre quand aucune commande ne tourne. True si l'affichage a changé."""
    if event.type in {'LEFT_SHIFT', 'RIGHT_SHIFT'} and event.value in {'PRESS', 'RELEASE'}:
        shift = event.value == 'PRESS'
    else:
        shift = bool(event.shift)
    shift_held_set(shift)           # la puce Quick Type s'éteint tant que Maj est tenu (Maj + lettre : Blender)
    if not shift:
        return oneshot_hold_set(False) if oneshot_hold() else False
    return oneshot_hold_set(mouse_over_statusbar(context, event) and point_requested(context))


class DESSIN_OT_osnap_hold(bpy.types.Operator):
    """Maj enfoncé ou relâché, la souris sur la barre d'état : les cases OSnap se décochent le temps de choisir un
    accrochage ponctuel (voir osnap_hold_event). L'évènement continue sa route."""
    bl_description = "Shift held with the mouse over the status bar: the OSnap boxes are unchecked while you choose one"
    bl_idname = "dessin.osnap_hold"
    bl_label = "Object Snaps: hold Shift"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        changed = False
        try:
            changed = osnap_hold_event(context, event)
        except (AttributeError, RuntimeError, ReferenceError, TypeError):
            pass
        # rien à faire (le cas de presque tous les appuis sur Maj) : l'évènement passe comme si ce raccourci n'existait pas
        return {'FINISHED', 'PASS_THROUGH'} if changed else {'PASS_THROUGH'}


_OSNAP_HOLD_KEYMAPS = []


def register_osnap_hold_keys():
    wm = bpy.context.window_manager
    kc = wm.keyconfigs.addon if wm is not None else None
    if kc is None:
        return
    km = kc.keymaps.new(name="Window", space_type='EMPTY')      # la barre d'état n'appartient à aucun éditeur
    for key in ('LEFT_SHIFT', 'RIGHT_SHIFT'):
        for value in ('PRESS', 'RELEASE'):
            kmi = km.keymap_items.new(DESSIN_OT_osnap_hold.bl_idname, key, value, any=True)
            _OSNAP_HOLD_KEYMAPS.append((km, kmi, km.name, kmi.idname))


def unregister_osnap_hold_keys():
    from .keymap_safe import remove_keymap_items
    remove_keymap_items(_OSNAP_HOLD_KEYMAPS)


class DESSIN_OT_osnap_set(bpy.types.Operator):
    """Case d'un accrochage objet (barre d'état, menu OSnap) : un clic la coche ou la décoche ; Maj + clic pendant qu'une
    commande demande un point = accrochage ponctuel, comme dans Rhino (seules les cases cliquées ainsi agissent, pour ce
    point seulement)."""
    bl_description = "Object snap box (status bar, OSnap menu): click to check or uncheck it; Shift + click keeps only this one"
    bl_idname = "dessin.osnap_set"
    bl_label = "Object Snap"
    bl_options = {'UNDO', 'INTERNAL'}      # une case cochée ou décochée reste un pas d'annulation, comme la case d'origine

    key: bpy.props.StringProperty()

    @classmethod
    def description(cls, context, properties):
        from .tips import tip
        key = properties.key
        if key == "all":
            return tip("Turn every object snap on")
        if key == "none":
            return tip("Turn every object snap off (the check boxes; F3 / Disable switches them off without changing the boxes)")
        try:
            d = context.scene.dessin.bl_rna.properties["osnap_" + key].description
        except (AttributeError, KeyError, ReferenceError):
            d = ""
        if key in ONESHOT_KEYS:
            d += ".  " + tip("While a command asks for a point: hold Shift over the boxes (they all clear), then click the snaps "
                             "you want: one shot, only they act for that point")
        return d

    def invoke(self, context, event):
        return self.apply(context, bool(event.shift), event)

    def execute(self, context):
        return self.apply(context, False)

    def apply(self, context, shift, event=None):
        try:
            st = context.scene.dessin
        except (AttributeError, ReferenceError):
            return {'CANCELLED'}
        key = self.key
        if key in ("all", "none"):
            oneshot_reset()
            for k in ONESHOT_KEYS:
                setattr(st, "osnap_" + k, key == "all")
        elif shift and key in ONESHOT_KEYS:
            if not point_requested(context):
                self.report({'INFO'}, tr_text("One-shot snap: start a command first, it applies to the next point picked"))
                return {'CANCELLED'}
            keys = oneshot_toggle(key)          # Maj + clic : cette case rejoint (ou quitte) les accrochages ponctuels
            if event is not None and mouse_over_statusbar(context, event):
                oneshot_hold_set(True)          # Maj est tenu au-dessus des cases : les autres restent décochées à l'écran
            if keys:
                names = " + ".join(OSNAP_LABELS.get(k, k) for k in keys)
                self.report({'INFO'}, tr_text(f"One-shot snap: {names} only, for the next point"))
            redraw_bars()
            return {'CANCELLED'}                # aucun réglage de la scène n'a changé : pas de pas d'annulation
        elif key in ONESHOT_KEYS and oneshot_shown():
            # les cases montraient l'accrochage ponctuel, pas les réglages : un clic simple y renonce, sans rien cocher ni
            # décocher (on ne bascule pas une case dont on ne voyait pas l'état)
            oneshot_reset()
            redraw_bars()
            return {'CANCELLED'}
        elif key and hasattr(st, "osnap_" + key):
            setattr(st, "osnap_" + key, not getattr(st, "osnap_" + key))
        else:
            return {'CANCELLED'}
        redraw_bars()
        return {'FINISHED'}


class DESSIN_MT_osnap(bpy.types.Menu):
    bl_idname = "DESSIN_MT_osnap"
    bl_label = "Object Snaps"

    def draw(self, context):
        lay = self.layout
        lay.operator_context = 'INVOKE_DEFAULT'      # invoke : l'opérateur lit la touche Maj (accrochage ponctuel)
        st = context.scene.dessin
        for key, label in OSNAP_BAR:
            if key == "project":
                lay.separator()
            op = lay.operator(DESSIN_OT_osnap_set.bl_idname, text=label,
                              icon='CHECKBOX_HLT' if osnap_shown(st, key) else 'CHECKBOX_DEHLT')
            op.key = key
        op = lay.operator(DESSIN_OT_osnap_set.bl_idname, text=tr_text("Disable (F3)"),
                          icon='CHECKBOX_HLT' if st.osnap_disable else 'CHECKBOX_DEHLT')
        op.key = "disable"
        lay.separator()
        lay.operator(DESSIN_OT_osnap_set.bl_idname, text=tr_text("All On")).key = "all"
        lay.operator(DESSIN_OT_osnap_set.bl_idname, text=tr_text("All Off")).key = "none"
        lay.separator()
        lay.label(text=tr_text("Shift + click: one shot (next point only)"))


class DESSIN_OT_grid_snap_set(bpy.types.Operator):
    """Turns Grid Snap on or off"""
    bl_idname = "dessin.grid_snap_set"
    bl_label = "Grid Snap"
    bl_options = {'INTERNAL'}

    on: bpy.props.BoolProperty(default=True)

    def execute(self, context):
        context.scene.dessin.grid_snap = self.on
        _redraw_all_areas()
        return {'FINISHED'}


class DESSIN_OT_grid_snap_step(bpy.types.Operator):
    """Sets the spacing of the Grid Snap points, in the unit of the scene"""
    bl_idname = "dessin.grid_snap_step"
    bl_label = "Snap Spacing"
    bl_options = {'INTERNAL'}

    value: bpy.props.FloatProperty(name="Snap Spacing", default=1.0, min=1e-6, precision=4,
                                   description="Spacing of the Grid Snap points, in the unit of the scene")
    ask: bpy.props.BoolProperty(default=False, options={'SKIP_SAVE'})

    def invoke(self, context, event):
        if self.ask:
            self.value = grid_snap_shown(context.scene)
            return context.window_manager.invoke_props_dialog(self, width=260)
        return self.execute(context)

    def draw(self, context):
        label = unit_info(context.scene)[1]
        self.layout.prop(self, "value", text=tr_text("Spacing") + (f" ({label})" if label else ""))

    def execute(self, context):
        if self.value <= 0.0:
            return {'CANCELLED'}
        grid_snap_store(context.scene, self.value)      # valeur lue dans l'unité affichée ; le réglage est en mètres
        _redraw_all_areas()
        return {'FINISHED'}


class DESSIN_MT_grid_snap(bpy.types.Menu):
    bl_idname = "DESSIN_MT_grid_snap"
    bl_label = "Grid Snap"

    def draw(self, context):
        lay = self.layout
        lay.operator_context = 'INVOKE_DEFAULT'
        st = context.scene.dessin
        op = lay.operator(DESSIN_OT_grid_snap_set.bl_idname, text=tr_text("Grid Snap On (F9)"), icon='RADIOBUT_ON' if st.grid_snap else 'RADIOBUT_OFF')
        op.on = True
        op = lay.operator(DESSIN_OT_grid_snap_set.bl_idname, text=tr_text("Grid Snap Off"), icon='RADIOBUT_OFF' if st.grid_snap else 'RADIOBUT_ON')
        op.on = False
        lay.separator()
        lay.label(text=tr_text("Snap spacing"))
        label = unit_info(context.scene)[1]
        cur = grid_snap_shown(context.scene)
        preset = False
        for v in GRID_SNAP_PRESETS:
            same = abs(v - cur) <= 1e-6 * max(1.0, abs(v))      # (le réglage est en simple précision : 0,1 y vaut 0,100000001)
            preset = preset or same
            op = lay.operator(DESSIN_OT_grid_snap_step.bl_idname, text=f"{v:g}" + (f" {label}" if label else ""),
                              icon='RADIOBUT_ON' if same else 'RADIOBUT_OFF')
            op.value = v
        lay.separator()
        op = lay.operator(DESSIN_OT_grid_snap_step.bl_idname, text=tr_text("Custom...") + ("" if preset else f" ({grid_step_text(context)})"),
                          icon='RADIOBUT_OFF' if preset else 'RADIOBUT_ON')
        op.ask = True


def mode_state(context, key):
    try:
        if key == "osnap_enable":
            return bool(oneshot_keys()) or not context.scene.dessin.osnap_disable
        if key == "smart_tracks":
            return bool(pref("smart_tracks"))
        if key == "cmd_type":
            # allumé aussi en vue 2D avec « Quick Type in 2D views » ; éteint tant que Maj est tenu (Maj + lettre : Blender)
            return quick_type_on(context.area) and not shift_held()
        return bool(getattr(context.scene.dessin, key))
    except (AttributeError, ReferenceError):
        return False


def mode_click(context, key):
    """Clic sur un bouton de mode de la barre (Ortho, Polar, accrochage, repérage)."""
    if key == 'polarmenu':
        call_menu_later(context, DESSIN_MT_polar_angle.bl_idname)
        return
    if key == 'osnapmenu':
        call_menu_later(context, DESSIN_MT_osnap.bl_idname)
        return
    if key == 'gridsnapmenu':
        call_menu_later(context, DESSIN_MT_grid_snap.bl_idname)
        return
    if key == 'gumballmenu':
        call_menu_later(context, DESSIN_MT_gumball.bl_idname)
        return
    if key == 'autocplanemenu':
        call_menu_later(context, DESSIN_MT_auto_cplane.bl_idname)
        return
    if key == "osnap_enable":
        if not oneshot_clear():                 # accrochage ponctuel armé : le clic y renonce, sans toucher au réglage
            vbar_toggle(context, "osnap_disable")
    elif key == "smart_tracks":
        try:
            context.preferences.addons[__package__].preferences.smart_tracks = not pref("smart_tracks")
        except (KeyError, AttributeError, ReferenceError):
            pass
    elif key == "cmd_type":       # même réglage que « Quick Type » des préférences (son update recrée les raccourcis)
        try:
            prefs = context.preferences.addons[__package__].preferences
            if not pref("cmd_type") and quick_type_on(getattr(context, "area", None)):
                prefs.cmd_type_ortho = False    # allumé par « Quick Type in 2D views » : le bouton l'éteint vraiment
            else:
                prefs.cmd_type = not pref("cmd_type")
        except (KeyError, AttributeError, ReferenceError):
            pass
    else:
        vbar_toggle(context, key)
    for win in context.window_manager.windows:
        for a in win.screen.areas:
            if a.type == 'VIEW_3D':
                a.tag_redraw()


class DESSIN_MT_polar_angle(bpy.types.Menu):
    bl_idname = "DESSIN_MT_polar_angle"
    bl_label = "Polar increment"

    def draw(self, context):
        st = context.scene.dessin
        for item in st.bl_rna.properties["polar_angle"].enum_items:
            self.layout.prop_enum(st, "polar_angle", item.identifier)


_TIP = {"timer": False}


TIP_DELAY = 0.9      # s : la souris doit rester immobile sur le bouton avant que l'info-bulle apparaisse
TIP_HIDE = 9.0       # s : l'info-bulle disparaît d'elle-même (la souris a pu quitter la vue sans que l'on s'en aperçoive)


def _mode_tip_fresh(ptr):
    """Info-bulle comme dans Blender : elle apparaît quand la souris reste quelques instants sur le bouton, disparaît dès qu'elle bouge."""
    age = time.monotonic() - _CMD.get("mouse_t", {}).get(ptr, 0.0)
    if age > TIP_HIDE:
        return False
    wait = (TIP_DELAY - age) if age < TIP_DELAY else (TIP_HIDE - age)
    due = time.monotonic() + wait
    pending = _TIP.get("due")
    if pending is None or pending > due + 0.02 or pending < time.monotonic():
        _TIP["due"] = due

        def later():
            if _TIP.get("due") is not None and _TIP["due"] <= time.monotonic() + 0.1:
                _TIP["due"] = None
            try:
                for win in bpy.context.window_manager.windows:
                    for a in win.screen.areas:
                        if a.type == 'VIEW_3D':
                            a.tag_redraw()
            except (AttributeError, RuntimeError):
                pass
            return None
        bpy.app.timers.register(later, first_interval=max(0.05, wait + 0.05))
    return age >= TIP_DELAY


MODE_ICON_W = 26.0          # largeur d'un bouton de mode réduit à son icône (vue étroite), à l'échelle 1
MODE_ICON_ARROW = 14.0      # largeur de sa flèche


def modes_icons(compact):
    """Les boutons de mode sont dessinés en icônes : vue réduite (compact >= 1), ou préférence « Mode bar: icons only »
    (icônes à toutes les largeurs ; les vues, elles, ne passent en initiales que si la place manque)."""
    return bool(compact) or bool(pref("mode_icons"))


def modes_rows(items, compact):
    """Rangées de boutons de la pastille des modes : une seule, ou deux quand les icônes ne tiennent plus sur une ligne à
    côté des vues (compact >= 2)."""
    if compact >= 2 and len(items) > 2:
        half = (len(items) + 1) // 2
        return [items[:half], items[half:]]
    return [items]


def modes_height(sc, compact):
    """Hauteur de la pastille des modes (deux rangées d'icônes en vue très étroite)."""
    h = 11 * sc * 1.6 + 11 * sc
    return 2 * h - 4 * sc if compact >= 2 else h


def modes_layout(context, ptr, sc, compact=None, fixed=False):
    """Largeurs des boutons de mode : ([(clé, libellé, largeur)], largeur d'une flèche, largeur totale du cadre).
    compact : 0 = libellés (icônes si la préférence « icons only » est cochée), 1 = icônes (vue réduite), 2 et 3 = icônes
    sur deux rangées (vue très étroite) ; None = l'état courant de la vue. fixed : libellés d'origine (sans « OSnap: Mid »),
    pour décider si la barre tient."""
    _cmd_font(11 * sc)
    if compact is None:
        compact = int(_GROUP["compact"].get(ptr) or 0)
    compact = int(compact)
    icons = modes_icons(compact)
    pad, gap = 9 * sc, 4 * sc
    arrow = (MODE_ICON_ARROW if icons else 24.0) * sc
    items = []
    for k, lab, _t in MODE_BUTTONS:
        if k != "cmd_type":         # Quick Type : interrupteur au bout de la ligne de commande
            lab = tr_label(lab)             # nom du bouton dans la langue du module (Grid Snap -> Magnétisme grille...)
            if not fixed:
                lab = mode_label(context, k, lab)
            w = MODE_ICON_W * sc if icons else blf.dimensions(0, lab)[0] + 2 * pad
            items.append((k, lab, w + (arrow if k in MODE_ARROWS else 0.0)))
    total = max(sum(w for _k, _l, w in row) + gap * (len(row) + 1) for row in modes_rows(items, compact)) if items else 0.0
    return items, arrow, total


def tab_short_labels(labels):
    """Onglets compacts (vue étroite) : l'initiale de chaque vue (Top Front Perspective Right -> T F P R), suivie du numéro
    final s'il y en a un (« Layout 2 » -> L2). Une initiale déjà prise : deux lettres (« Plan » après Perspective -> Pl),
    puis un rang. « + » reste « + »."""
    out, used = [], set()
    for lab in labels:
        t = (lab or "").strip()
        if t == "+" or not t:
            out.append(lab)
            continue
        m_ = re.search(r"(\d+)\s*$", t)
        num = m_.group(1) if m_ else ""
        word = t[:m_.start()].strip() if m_ else t
        base = word[:1].upper()                  # (vide si le nom n'est qu'un numéro : « 3 » reste « 3 »)
        cand = base + num
        if cand in used and len(word) > 1 and word[1].isalpha():
            cand = base + word[1].lower() + num
        k = 2
        while cand in used:
            cand = f"{base}{num or ''}.{k}"
            k += 1
        used.add(cand)
        out.append(cand)
    return out


def tabs_widths(labels, sc):
    """Largeur de chaque onglet et de leur pastille, pour ces libellés (police de la barre déjà réglée)."""
    padx, gap = 12 * sc, 2 * sc
    h = 11 * sc * 1.6 + 11 * sc
    widths = [blf.dimensions(0, t)[0] + 2 * padx for t in labels]
    if widths:
        widths[-1] = max(widths[-1], h)
    return widths, sum(widths) + gap * (len(labels) - 1) + 8 * sc


def tabs_for_level(tabs, level):
    """Onglets affichés selon le niveau de réduction : [(type, valeur, texte, actif, nom complet)].
    0 : noms complets ; 1 et 2 : initiales (T F P R +) ; 3 : seulement la vue active et « + » (son menu liste toutes les vues)."""
    full = [t[2] for t in tabs]
    texts = tab_short_labels(full) if level >= 1 else full
    out = [(k, v, txt, on, name) for (k, v, _t, on), txt, name in zip(tabs, texts, full)]
    if level >= 3 and len(out) > 2:
        views = [t for t in out[:-1] if t[0] != 'quad']                      # (le bouton des 4 vues n'a plus sa place)
        out = ([t for t in views if t[3]][:1] or views[:1]) + out[-1:]       # (aucune vue active : la première)
    return out


def bars_compact(context, ptr, avail, sc, tabs):
    """Niveau de réduction des barres du bas, selon la place libre entre la barre d'outils et la barre latérale. Les
    onglets de vue et la barre de modes restent toujours côte à côte, en bas ; les vues ne montent jamais au milieu.
      0 : onglets et modes tiennent côte à côte en toutes lettres (modes en icônes si la préférence « Mode bar: icons
          only » est cochée : les noms des vues restent alors entiers tant qu'ils tiennent à côté des icônes) ;
      1 : sinon, tout de suite en compact : vues en initiales (T F P R +), modes en icônes ;
      2 : vue très étroite : les icônes prennent deux rangées, à côté des vues ;
      3 : plus étroite encore : il ne reste que la vue active et « + » à côté des icônes.
    Ne dépend que de la largeur de la vue : ni de l'outil en cours, ni de l'état des boutons.
    tabs : les onglets, [(type, valeur, texte, actif)]."""
    G = 18 * sc

    def fits(level):
        shown = tabs_for_level(tabs, level)
        tw = tabs_widths([t[2] for t in shown], sc)[1] if len(shown) > 1 else 0.0
        mw = modes_layout(context, ptr, sc, compact=level, fixed=True)[2]
        return (tw + G + mw if tw else mw) <= avail

    for level in (0, 1, 2):
        if fits(level):
            return level
    return 3


def modes_total_w(context, ptr, sc):
    """Largeur réservée (boutons de mode + écart) dans le groupe centré, 0 si les boutons sont masqués."""
    if not modes_visible(context, ptr):
        return 0.0
    return modes_layout(context, ptr, sc)[2] + 18 * sc


def modes_visible(context, ptr):
    """La pastille des modes est toujours là : tous les boutons avec un outil de dessin, seulement Gizmo sinon."""
    return True


def drawing_active(context, ptr):
    """Un outil de dessin ou une commande est actif (Ortho, Polar, OSnap, SmartTrack ont alors un sens)."""
    if _CMD["op"].get(bars_cmd_ptr(ptr)) is not None:
        return True
    tid = DessinBase.active_tool_id(context)
    return bool(tid and tid.startswith("dessin.") and tid not in _SELECT_TOOL_IDS)


def draw_chevron(cx, cy, s, col):
    """Chevron « menu déroulant » dessiné (deux traits), plus lisible qu'un caractère."""
    shader = get_shader('2D')
    _blend_on()
    shader.bind()
    shader.uniform_float("color", (col[0], col[1], col[2], 1.0))
    gpu.state.line_width_set(2.0)
    batch_for_shader(shader, 'LINE_STRIP', {"pos": [(cx - s, cy + s * 0.45), (cx, cy - s * 0.55), (cx + s, cy + s * 0.45)]}).draw(shader)
    gpu.state.line_width_set(1.0)


def _circle(cx, cy, r, n=20):
    return [(cx + r * math.cos(TAU * k / n), cy + r * math.sin(TAU * k / n)) for k in range(n + 1)]


# Icônes des modes (vue étroite) : polylignes dans une case de 14 x 14, y vers le bas (comme un dessin SVG)
MODE_ICONS = {
    "grid_snap": [[(1, 4.5), (13, 4.5)], [(1, 9.5), (13, 9.5)], [(4.5, 1), (4.5, 13)], [(9.5, 1), (9.5, 13)]],
    "ortho": [[(2, 1), (2, 12), (13, 12)], [(2, 8), (6, 8), (6, 12)]],
    "polar": [_circle(7, 7, 5.5), [(7, 7), (12.2, 4)]],
    "osnap_enable": [[(1.5, 1.5), (12.5, 1.5), (12.5, 12.5), (1.5, 12.5), (1.5, 1.5)], [(4.5, 4.5), (9.5, 9.5)], [(9.5, 4.5), (4.5, 9.5)]],
    "smart_tracks": [[(1, 7), (4.5, 7)], [(9.5, 7), (13, 7)], [(7, 1), (7, 4.5)], [(7, 9.5), (7, 13)],
                     [(5.3, 5.3), (8.7, 8.7)], [(8.7, 5.3), (5.3, 8.7)]],
    "gumball": [[(2, 12), (2, 2)], [(2, 12), (12, 12)], [(0.6, 4.2), (2, 2), (3.4, 4.2)], [(9.8, 10.6), (12, 12), (9.8, 13.4)],
                _circle(2, 12, 1.3, 10)],
    "auto_cplane": [[(1, 11), (4, 5), (13, 5), (10, 11), (1, 11)], [(7, 8), (7, 1.5)], [(5.6, 3.4), (7, 1.5), (8.4, 3.4)]],
    "cmd_type": [[(1, 3), (13, 3), (13, 11), (1, 11), (1, 3)], [(3.1, 5.8), (3.9, 5.8)], [(5.6, 5.8), (6.4, 5.8)],
                 [(8.1, 5.8), (8.9, 5.8)], [(10.6, 5.8), (11.4, 5.8)], [(4, 8.6), (10, 8.6)]],
    # bouton des vues, à gauche des onglets : quatre cases (passer aux 4 vues), un seul rectangle (revenir à une vue)
    "quad4": [[(0.5, 2), (13.5, 2), (13.5, 12), (0.5, 12), (0.5, 2)], [(7, 2), (7, 12)], [(0.5, 7), (13.5, 7)]],
    "quad1": [[(0.5, 2), (13.5, 2), (13.5, 12), (0.5, 12), (0.5, 2)]],
}
QUAD_TIPS = {'4': "4 views: Top, Perspective, Front, Right (each with its own display)",
             '1': "Back to a single view: the active one (or double-click the title of the view to keep)"}


def mode_icon_segments(key, cx, cy, s):
    """Segments (couples de points écran) de l'icône d'un mode, centrée en (cx, cy), de demi-taille s."""
    k = s / 7.0
    segs = []
    for line in MODE_ICONS.get(key, ()):
        pts = [(cx + (x - 7.0) * k, cy - (y - 7.0) * k) for x, y in line]
        for a, b in zip(pts, pts[1:]):
            segs += [a, b]
    return segs


def draw_lines(segs, col, width):
    """Traits lissés d'épaisseur donnée (icônes) ; segs : points écran pris deux par deux."""
    if not segs:
        return
    pts = [(x, y, 0.0) for x, y in segs]
    col = (col[0], col[1], col[2], col[3] if len(col) > 3 else 1.0)
    _blend_on()                        # (traits lissés : leurs bords se fondent dans le fond)
    try:
        sh = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')       # trait épais et lissé sur toutes les cartes (Metal, Vulkan)
        sh.bind()
        sh.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
        sh.uniform_float("lineWidth", width)
        sh.uniform_float("color", col)
        batch_for_shader(sh, 'LINES', {"pos": pts}).draw(sh)
        return
    except Exception:           # nuanceur absent ou refusé par la carte : traits simples, comme les chevrons
        pass
    try:
        sh = get_shader('2D')
        sh.bind()
        sh.uniform_float("color", col)
        gpu.state.line_width_set(width)
        batch_for_shader(sh, 'LINES', {"pos": pts}).draw(sh)
        gpu.state.line_width_set(1.0)
    except Exception:           # une icône qui ne se dessine pas ne doit jamais emporter toute la barre
        pass


def draw_mode_icon(key, cx, cy, s, col, width=1.4):
    """Icône d'un bouton de mode (vue étroite : les libellés laissent la place aux icônes)."""
    draw_lines(mode_icon_segments(key, cx, cy, s), col, width)


def quad_chip_draw(context, area, region):
    """4 vues : le titre de la vue, en haut à gauche, comme dans Rhino. Son nom (double-clic : cette vue seule) et une
    flèche qui ouvre le menu de son affichage (filaire, ombré, textures, rendu). Rien hors des 4 vues."""
    ptr = area.as_pointer()
    try:
        grid = quad_grid_of(area)
        if grid is None or is_layout(context.scene):
            _QUAD["hit"].pop(ptr, None)
            return
        name = quad_title(context)
        active = quad_focus(area.id_data, grid) == ptr       # la vue active (celle que montrent les barres) : titre allumé
        try:
            sysp = context.preferences.system
            base = max(1.0, (sysp.ui_scale or 1.0) / max(1.0, sysp.pixel_size or 1.0))
        except (AttributeError, ReferenceError):
            base = 1.0
        sc = _bars_pixel() * (1.0 + (base - 1.0) * 0.5) * CMD_SIZE_BASE * (pref("cmd_size") or 100) / 100.0
        size = 11 * sc
        _cmd_font(size)
        # place prise sur la vue par la barre d'outils (à gauche) et par la barre de réglages de l'outil (en haut)
        left = top = 0.0
        for r in area.regions:
            if r.type == 'WINDOW' or r.width <= 1 or r.height <= 1:
                continue
            inside_x = r.x < region.x + region.width and r.x + r.width > region.x
            inside_y = r.y < region.y + region.height and r.y + r.height > region.y
            if r.type == 'TOOLS' and inside_x and inside_y:
                left = max(left, r.x + r.width - region.x)
            elif r.type in {'TOOL_HEADER', 'HEADER'} and inside_x and inside_y and r.y > region.y + region.height / 2.0:
                top = max(top, region.y + region.height - r.y)
        th = _cmd_theme()
        padx, aw = 10 * sc, 20 * sc
        h = size * 1.6 + 5 * sc
        tw = blf.dimensions(0, name)[0]
        x0 = left + 10 * sc
        y1 = region.height - top - 8 * sc
        y0 = y1 - h
        xn = x0 + padx + tw + padx * 0.4            # fin du nom, début de la flèche
        x1 = xn + aw
        rad = 8 * sc
        mouse = _CMD["mouse"].get(ptr)
        over_n = mouse is not None and x0 <= mouse[0] <= xn and y0 <= mouse[1] <= y1
        over_a = mouse is not None and xn < mouse[0] <= x1 and y0 <= mouse[1] <= y1
        shader = get_shader('2D')
        gpu.state.blend_set('ALPHA')

        def fill(col, tris):
            _blend_on()
            shader.bind()
            shader.uniform_float("color", col)
            batch_for_shader(shader, 'TRIS', {"pos": tris}).draw(shader)
            _aa_edge(col, tris)          # bords lissés, comme les widgets de Blender

        fill(th["line"], _cmd_rrect(x0 - 1, y0 - 1, x1 + 1, y1 + 1, rad + 1))
        fill(th["bg"], _cmd_rrect(x0, y0, x1, y1, rad))
        if active:                                  # la vue active : son nom sur la couleur de sélection, comme l'onglet allumé
            fill(th["sel"], _cmd_rrect(x0 + 2 * sc, y0 + 2 * sc, xn - 1 * sc, y1 - 2 * sc, rad - 2 * sc))
        if over_a or (over_n and not active):
            a0, a1 = (x0, xn) if over_n else (xn, x1)
            fill(th["chip"], _cmd_rrect(a0 + 2 * sc, y0 + 2 * sc, a1 - 2 * sc, y1 - 2 * sc, rad - 2 * sc))
        blf.color(0, *(th["sel_t"] if active else (th["fg"] if (over_n or over_a) else th["dim"])))
        blf.position(0, x0 + padx, y0 + (h - size) / 2.0 + size * 0.12, 0)
        blf.draw(0, name)
        draw_chevron((xn + x1) / 2.0 - 1 * sc, (y0 + y1) / 2.0, 3.2 * sc, th["fg"] if over_a else th["dim"])
        if over_n or over_a:
            tip = tr_text("Double-click: this view alone" if over_n else "Display of this view: wireframe, shaded, textures, rendered")
            lh = size * 1.6
            tw2 = blf.dimensions(0, tip)[0] + 18 * sc
            ty1 = y0 - 6 * sc
            fill(th["line"], _cmd_rrect(x0 - 1, ty1 - lh - 1, x0 + tw2 + 1, ty1 + 1, rad + 1))
            fill(th["bg"], _cmd_rrect(x0, ty1 - lh, x0 + tw2, ty1, rad))
            blf.color(0, *th["fg"])
            blf.position(0, x0 + 9 * sc, ty1 - lh + (lh - size) / 2.0 + size * 0.12, 0)
            blf.draw(0, tip)
        _QUAD["hit"][ptr] = [(x0, y0, xn, y1, 'quadname', None), (xn, y0, x1, y1, 'quadmenu', None)]
        gpu.state.blend_set('NONE')
    except (AttributeError, ReferenceError, RuntimeError, TypeError, ValueError):
        _QUAD["hit"].pop(ptr, None)


def views_bar_cb():
    """Onglets de vues (Top / Front / Perspective / Right...) en bas à gauche de la vue 3D, dessinés comme la barre de commande."""
    try:
        context = bpy.context
        if context.area is not None and context.region is not None:
            quad_chip_draw(context, context.area, context.region)     # 4 vues : le titre de chacune, dans sa propre vue
    except (AttributeError, ReferenceError):
        pass
    bars_draw(views_bar_draw)


def views_bar_draw(context, area, region):
    """region : le cadre des barres (la région de dessin, ou l'ensemble des 4 vues de Blender)."""
    ptr = area.as_pointer()
    if bars_hidden(context, ptr, False, views=True, area=area):
        return
    try:
        tabs = bar_tabs(context)               # vues du modèle, mises en page, puis « + »
        if not is_layout(context.scene):       # bouton des 4 vues, à gauche des onglets (comme dans Rhino)
            tabs = [('quad', '1' if quad_grid_of(area) is not None else '4', "", False)] + tabs
    except (AttributeError, ReferenceError):
        return
    try:
        sysp = context.preferences.system
        base = max(1.0, (sysp.ui_scale or 1.0) / max(1.0, sysp.pixel_size or 1.0))
    except (AttributeError, ReferenceError):
        base = 1.0
    sc = _bars_pixel() * (1.0 + (base - 1.0) * 0.5) * CMD_SIZE_BASE * (pref("cmd_size") or 100) / 100.0
    size = 11 * sc
    _cmd_font(size)
    lh = size * 1.6
    left, right = 0.0, 0.0
    space = area.spaces.active
    if getattr(context.preferences.system, "use_region_overlap", False) and not getattr(region, "clear", False):
        for r in area.regions:
            if r.type == 'TOOLS' and getattr(space, "show_region_toolbar", True):
                left += r.width
            # la barre latérale (N) n'est pas déduite : les barres gardent leur place et leur taille, le panneau passe
            # par-dessus (N pour le refermer)
    th = _cmd_theme()
    W = lambda t: blf.dimensions(0, t)[0]
    padx = 12 * sc
    gap = 2 * sc
    h = lh + 11 * sc
    rad, irad = 11 * sc, 8 * sc
    # vue réduite : les vues passent en initiales (T F P R +) et les modes en icônes, côte à côte en bas, pour que rien ne
    # glisse sous les panneaux et que les vues ne montent jamais au milieu
    compact = bars_compact(context, ptr, region.width - left - right - 24 * sc, sc, tabs)
    if _GROUP["compact"].get(ptr) != compact:
        _GROUP["compact"][ptr] = compact
        area.tag_redraw()              # la ligne de commande se cale sur la largeur des modes : un second dessin la remet en place
    shown = tabs_for_level(tabs, compact)
    full_labels = [t[4] for t in shown]
    tabs = [t[:4] for t in shown]
    names = [t[1] for t in tabs]
    widths, total = tabs_widths([t[2] for t in tabs], sc)
    x0 = left + 12 * sc
    hc = _GROUP["cmd_h"].get(ptr, 0.0) if pref("cmd_line") else 0.0
    cw_ = _GROUP["cmd"].get(ptr, 0.0) if pref("cmd_line") else 0.0
    mw_ = modes_layout(context, ptr, sc)[2] if modes_visible(context, ptr) else 0.0
    lay = bar_layout(ptr, region.width, left, right, sc, total if len(names) > 1 else 0.0, cw_, mw_, hc, modes_height(sc, compact),
                     getattr(region, "seams", ()))
    y0 = 16 * sc
    shader = get_shader('2D')
    gpu.state.blend_set('ALPHA')

    def fill(col, tris):
        _blend_on()                    # (un texte dessiné juste avant a coupé le mélange alpha)
        shader.bind()
        shader.uniform_float("color", col)
        batch_for_shader(shader, 'TRIS', {"pos": tris}).draw(shader)
        _aa_edge(col, tris)          # bords lissés, comme les widgets de Blender

    mouse = bar_mouse(ptr, region)
    hits = []
    tip = None                  # info-bulle : (texte, zone survolée, bas de sa pastille)

    def pill(px0, items, widths_, total_):
        nonlocal tip
        fill(th["line"], _cmd_rrect(px0 - 1, y0 - 1, px0 + total_ + 1, y0 + h + 1, rad + 1))
        fill(th["bg"], _cmd_rrect(px0, y0, px0 + total_, y0 + h, rad))
        x = px0 + 4 * sc
        for (kind, val, text, on), w in zip(items, widths_):
            rect = (x, y0 + 4 * sc, x + w, y0 + h - 4 * sc)
            hits.append((*rect, kind, val))
            over = mouse is not None and rect[0] <= mouse[0] <= rect[2] and rect[1] <= mouse[1] <= rect[3]
            if on:
                fill(th["sel"], _cmd_rrect(rect[0], rect[1], rect[2], rect[3], irad))
            elif over:        # survol d'un bouton non actif : surbrillance discrète, différente de l'état actif (comme Rhino)
                fill(th["chip"], _cmd_rrect(rect[0], rect[1], rect[2], rect[3], irad))
            if kind == 'quad':          # bouton des vues : quatre cases, ou un seul rectangle quand les 4 vues sont affichées
                draw_mode_icon("quad1" if val == '1' else "quad4", (rect[0] + rect[2]) / 2.0, (rect[1] + rect[3]) / 2.0,
                               6.5 * sc, th["fg"] if over else th["dim"], 1.4 * sc)
                if over:
                    tip = (tr_text(QUAD_TIPS[val]), rect, y0)
                x += w + gap
                continue
            blf.color(0, *(th["sel_t"] if on else (th["fg"] if over else th["dim"])))
            blf.position(0, x + (w - W(text)) / 2.0, y0 + (h - size) / 2.0 + size * 0.12, 0)
            blf.draw(0, text)
            if compact and over and kind != 'viewmenu':
                tip = (full_labels[len(hits) - 1], rect, y0)       # onglet abrégé : son nom complet en info-bulle
            x += w + gap

    # onglets de vue centrés, sous la ligne de commande
    if len(names) > 1:
        if _GROUP["views"].get(ptr) != total:
            area.tag_redraw()
        _GROUP["views"][ptr] = total
        vx0, y0 = lay["views"]
        pill(vx0, tabs, widths, total)
    # boutons de mode (Ortho, Polar, accrochage, repérage) à droite de la ligne de commande, seulement quand on dessine
    oneshot_validate(context)
    if modes_visible(context, ptr):
        items, arrow_w, mw = modes_layout(context, ptr, sc)
        mx0, my0 = lay["modes"]
        mh = modes_height(sc, compact)
        icons = modes_icons(compact)        # vue réduite, ou préférence « Mode bar: icons only »
        fill(th["line"], _cmd_rrect(mx0 - 1, my0 - 1, mx0 + mw + 1, my0 + mh + 1, rad + 1))
        fill(th["bg"], _cmd_rrect(mx0, my0, mx0 + mw, my0 + mh, rad))
        tips = {k: tr_text(t) for k, _l, t in MODE_BUTTONS}
        names_ = {k: tr_label(l) for k, l, _t in MODE_BUTTONS}
        rows_ = modes_rows(items, compact)
        placed = []                     # (clé, libellé, largeur, x, bas de la rangée) : première rangée en haut
        for r_, row_ in enumerate(rows_):
            row_w = sum(w for _k, _l, w in row_) + 4 * sc * (len(row_) + 1)
            x = mx0 + (mw - row_w) / 2.0 + 4 * sc           # (deux rangées : chacune centrée dans la pastille)
            for key, lab, w in row_:
                placed.append((key, lab, w, x, my0 + (len(rows_) - 1 - r_) * (h - 4 * sc)))
                x += w + 4 * sc
        for key, lab, w, x, y0 in placed:
            rect = (x, y0 + 4 * sc, x + w, y0 + h - 4 * sc)
            has_arrow = key in MODE_ARROWS
            trect = (rect[0], rect[1], rect[2] - (arrow_w if has_arrow else 0.0), rect[3])       # partie texte
            arect = (trect[2], rect[1], rect[2], rect[3]) if has_arrow else None                   # partie flèche (dans la même bulle)
            hits.append((*trect, 'mode', key))
            on = mode_state(context, key)
            tover = mouse is not None and trect[0] <= mouse[0] <= trect[2] and trect[1] <= mouse[1] <= trect[3]
            aover = bool(has_arrow) and mouse is not None and arect[0] <= mouse[0] <= arect[2] and arect[1] <= mouse[1] <= arect[3]
            if tover:
                # bouton réduit à son icône : l'info-bulle commence par son nom
                tip = ((tips[key] if not icons or tips[key].startswith(names_[key]) else names_[key] + ": " + tips[key]), trect, my0 + mh - h)
            if on:
                fill(th["sel"], _cmd_rrect(rect[0], rect[1], rect[2], rect[3], irad))
            elif tover or aover:
                fill(th["chip"], _cmd_rrect(rect[0], rect[1], rect[2], rect[3], irad))
            fg_ = th["sel_t"] if on else (th["fg"] if (tover or aover) else th["dim"])
            if icons:
                draw_mode_icon(key, (trect[0] + trect[2]) / 2.0, (trect[1] + trect[3]) / 2.0, 6.5 * sc, fg_, 1.4 * sc)
            else:
                blf.color(0, *fg_)
                blf.position(0, rect[0] + 9 * sc, y0 + (h - size) / 2.0 + size * 0.12, 0)
                blf.draw(0, lab)
            if has_arrow:
                hits.append((*arect, 'mode', MODE_ARROWS[key]))
                if aover:
                    fill(th["line"] if on else th["sel"], _cmd_rrect(arect[0], arect[1], arect[2], arect[3], irad))
                    tip = (mode_arrow_tip(context, key), arect, my0 + mh - h)
                # séparateur fin entre le texte et la flèche : montre que la flèche est un bouton à part
                fill((*th["sel_t"][:3], 0.35) if on else (*th["dim"][:3], 0.35),
                     [(arect[0] - 0.5, arect[1] + 6 * sc), (arect[0] + 0.5, arect[1] + 6 * sc), (arect[0] + 0.5, arect[3] - 6 * sc),
                      (arect[0] - 0.5, arect[1] + 6 * sc), (arect[0] + 0.5, arect[3] - 6 * sc), (arect[0] - 0.5, arect[3] - 6 * sc)])
                draw_chevron((arect[0] + arect[2]) / 2.0, (arect[1] + arect[3]) / 2.0, (3.0 if icons else 3.6) * sc, fg_)
    if tip is not None and _mode_tip_fresh(bar_mouse_ptr(ptr, region) or ptr):
        ttxt, rect, ybase = tip
        tw = blf.dimensions(0, ttxt)[0] + 18 * sc
        tx0 = max(min(max(rect[0] - 4 * sc, left + 8 * sc), region.width - right - tw - 8 * sc), 4 * sc)
        ty0 = ybase + h + 8 * sc
        fill(th["line"], _cmd_rrect(tx0 - 1, ty0 - 1, tx0 + tw + 1, ty0 + lh + 1, irad + 1))
        fill(th["bg"], _cmd_rrect(tx0, ty0, tx0 + tw, ty0 + lh, irad))
        blf.color(0, *th["fg"])
        blf.position(0, tx0 + 9 * sc, ty0 + (lh - size) / 2.0 + size * 0.12, 0)
        blf.draw(0, ttxt)
    _VBAR["hit"][ptr] = hits
    gpu.state.blend_set('NONE')


_CMD_KEYMAPS = []


def register_cmd_keymap():
    wm = bpy.context.window_manager
    kc = wm.keyconfigs.addon if wm is not None else None
    if kc is None or not pref("cmd_line"):
        return
    key = pref("cmd_key")
    km = kc.keymaps.new(name="3D View", space_type='VIEW_3D')
    if key != 'NONE':
        kmi = km.keymap_items.new(DESSIN_OT_command_line.bl_idname, key, 'PRESS')
        _CMD_KEYMAPS.append((km, kmi, km.name, kmi.idname))
        # « Spacebar action : Play » : Blender lie Espace à la lecture dans le keymap « Frames », qui passe avant « 3D View ».
        # On ajoute la touche dans « Frames » (les entrées d'un add-on y priment sur les défauts) ; hors vue 3D le poll échoue
        # et Espace continue de lancer la lecture (timeline, etc.).
        try:
            kmf = kc.keymaps.new(name="Frames", space_type='EMPTY')
            kmi_f = kmf.keymap_items.new(DESSIN_OT_command_line.bl_idname, key, 'PRESS')
            _CMD_KEYMAPS.append((kmf, kmi_f, kmf.name, kmi_f.idname))
        except (TypeError, ValueError, RuntimeError):
            pass
    if pref("cmd_type") or pref("cmd_type_ortho"):
        # saisie directe (avec « vues 2D seulement », la lettre est rendue à Blender en perspective) : une lettre ouvre la ligne de commande avec cette lettre (comme dans Rhino / AutoCAD)
        for name, space_type in MOUSE_KEYMAPS:
            km = kc.keymaps.new(name=name, space_type=space_type)
            for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
                kmi = km.keymap_items.new(DESSIN_OT_command_line.bl_idname, ch, 'PRESS')
                kmi.properties.char = ch.lower()
                _CMD_KEYMAPS.append((km, kmi, km.name, kmi.idname))
                if ch == QUICK_TYPE_KEY:
                    continue        # Maj + Q reste la bascule de Quick Type (pas le Q de Blender, Quick Favorites)
                kmi = km.keymap_items.new(DESSIN_OT_blender_key.bl_idname, ch, 'PRESS', shift=True)   # Maj : Blender
                kmi.properties.char = ch.lower()
                _CMD_KEYMAPS.append((km, kmi, km.name, kmi.idname))
    try:
        wm.keyconfigs.update()
    except (AttributeError, RuntimeError):
        pass


QUICK_TYPE_KEY = 'Q'      # Maj + Q : allume / éteint Quick Type ; seule lettre que Maj ne donne pas à Blender


# Maj + lettre avec Quick Type allumé (#18) : la lettre seule ouvre la ligne de commande de Wanderer, mais on veut parfois le
# raccourci de Blender (V : type de poignée sur une courbe...). Si Blender a un raccourci Maj + lettre à cet endroit
# (Maj + A, Maj + D...), c'est lui qui part ; sinon Maj + lettre lance le raccourci de la lettre seule de Blender.
MODE_KEYMAPS = {
    'OBJECT': ("Object Mode", "Object Non-modal"), 'EDIT_MESH': ("Mesh",), 'EDIT_CURVE': ("Curve",),
    'EDIT_CURVES': ("Curves",), 'EDIT_SURFACE': ("Curve",), 'EDIT_TEXT': ("Font",), 'EDIT_ARMATURE': ("Armature",),
    'EDIT_METABALL': ("Metaball",), 'EDIT_LATTICE': ("Lattice",), 'POSE': ("Pose",), 'SCULPT': ("Sculpt",),
    'PAINT_VERTEX': ("Vertex Paint",), 'PAINT_WEIGHT': ("Weight Paint",), 'PAINT_TEXTURE': ("Image Paint",),
    'PARTICLE': ("Particle",), 'EDIT_GREASE_PENCIL': ("Grease Pencil Edit Mode",),
}
GENERIC_KEYMAPS = ("3D View", "3D View Generic", "Frames", "Screen", "Window")


def blender_key_item(kc, mode, letter, shift):
    """Raccourci de Blender (hors Wanderer) pour la touche `letter` (Maj ou non) dans ce mode, ou None."""
    names = MODE_KEYMAPS.get(mode, ()) + GENERIC_KEYMAPS
    for name in names:
        km = kc.keymaps.get(name) if kc is not None else None
        if km is None:
            continue
        for it in km.keymap_items:
            try:
                if (not it.active or it.type != letter or it.value not in {'PRESS', 'CLICK'} or it.idname.startswith("dessin.")
                        or bool(it.shift) != shift or it.ctrl or it.alt or it.oskey or it.any or it.key_modifier != 'NONE'):
                    continue
            except AttributeError:
                continue
            return it
    return None


def run_keymap_item(it):
    """Lance l'opérateur d'un raccourci de Blender avec ses réglages. True s'il a pu être lancé."""
    try:
        mod, fn = it.idname.split(".", 1)
        op = getattr(getattr(bpy.ops, mod), fn)
    except (ValueError, AttributeError):
        return False
    props = {}
    p = it.properties
    if p is not None:
        for rp in p.bl_rna.properties:
            k = rp.identifier
            if k == "rna_type" or rp.is_readonly:
                continue
            try:
                if p.is_property_set(k):
                    v = getattr(p, k)
                    props[k] = v[:] if hasattr(v, "__len__") and not isinstance(v, str) else v
            except (AttributeError, TypeError):
                continue
    try:
        if not op.poll():
            return False
        op('INVOKE_DEFAULT', **props)
        return True
    except (RuntimeError, TypeError):
        return False


class DESSIN_OT_blender_key(bpy.types.Operator):
    """Quick Type allumé : Maj + lettre donne la main aux raccourcis de Blender."""
    bl_idname = "dessin.blender_key"
    bl_label = "Blender shortcut (Shift + letter with Quick Type)"
    bl_description = ("With Quick Type on, Shift + a letter runs Blender's shortcut: Blender's own Shift + letter if it "
                      "has one here (Shift + A, Shift + D...), otherwise the letter's shortcut (V: handle type on a curve...)")
    bl_options = {'INTERNAL'}

    char: bpy.props.StringProperty(default="", options={'SKIP_SAVE', 'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D'

    def invoke(self, context, event):
        letter = (self.char or "").upper()
        if not letter or not quick_type_on(context.area):
            return {'CANCELLED', 'PASS_THROUGH'}
        kc = context.window_manager.keyconfigs.user
        if blender_key_item(kc, context.mode, letter, True) is not None:
            return {'CANCELLED', 'PASS_THROUGH'}       # Blender a son Maj + lettre ici : il le garde
        it = blender_key_item(kc, context.mode, letter, False)
        if it is not None and run_keymap_item(it):
            return {'FINISHED'}
        return {'CANCELLED', 'PASS_THROUGH'}


class DESSIN_OT_quick_type_toggle(bpy.types.Operator):
    """Maj+Q : active ou désactive Quick Type (même réglage que la puce « Quick Type » de la barre du bas)."""
    bl_idname = "dessin.quick_type_toggle"
    bl_label = "Toggle Quick Type"
    bl_description = "Quick Type on / off (Shift+Q): typing a letter in the 3D viewport starts the command line with that letter"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D'

    def execute(self, context):
        mode_click(context, "cmd_type")
        on = quick_type_on(context.area)
        msg = "Quick Type " + ("on" if on else "off")
        self.report({'INFO'}, msg)
        return {'FINISHED'}


_TRACK_KEYMAPS = []


def register_mouse_track():
    wm = bpy.context.window_manager
    kc = wm.keyconfigs.addon if wm is not None else None
    if kc is None:
        return
    km = kc.keymaps.new(name="3D View", space_type='VIEW_3D')
    kmi = km.keymap_items.new(DESSIN_OT_quick_type_toggle.bl_idname, QUICK_TYPE_KEY, 'PRESS', shift=True)
    _TRACK_KEYMAPS.append((km, kmi, km.name, kmi.idname))
    kmi = km.keymap_items.new(DESSIN_OT_mouse_track.bl_idname, 'MOUSEMOVE', 'ANY', any=True)
    _TRACK_KEYMAPS.append((km, kmi, km.name, kmi.idname))
    kmi = km.keymap_items.new(DESSIN_OT_esc_select.bl_idname, 'ESC', 'PRESS')
    _TRACK_KEYMAPS.append((km, kmi, km.name, kmi.idname))
    register_bar_click()


# Outils natifs de Blender (en mode Édition surtout : Knife, Loop Cut, Extrude, Select Box...) : leur clic gauche passait
# avant la barre du bas, dont les boutons (Ortho, Grid Snap, OSnap, Gizmo...) ne répondaient plus. Le clic sur la barre
# est posé dans le keymap de chaque outil (les entrées d'un add-on passent avant celles de Blender), et dans les keymaps
# des modes ; partout ailleurs que sur la barre, le clic continue vers l'outil.
BAR_CLICK_MODE_KEYMAPS = ("Object Mode", "Mesh", "Curve", "Curves", "Armature", "Lattice", "Metaball", "Font", "Pose",
                          "Grease Pencil", "Point Cloud")


def bar_click_keymap_names(default_kc=None):
    """Keymaps (nom, espace, région) où poser le clic sur la barre : ceux des outils de la vue 3D et ceux des modes."""
    out = []
    try:
        for km in (default_kc or bpy.context.window_manager.keyconfigs.default).keymaps:
            if km.name.startswith("3D View Tool:") or km.name in BAR_CLICK_MODE_KEYMAPS:
                out.append((km.name, km.space_type, km.region_type, km.name.startswith("3D View Tool:")))
    except (AttributeError, ReferenceError):
        pass
    have = {n for n, *_r in out}
    for n in BAR_CLICK_MODE_KEYMAPS:         # (configuration vide, en arrière-plan : au moins les modes)
        if n not in have:
            out.append((n, 'EMPTY', 'WINDOW', False))
    return out


def register_bar_click(default_kc=None):
    wm = bpy.context.window_manager
    kc = wm.keyconfigs.addon if wm is not None else None
    if kc is None:
        return
    from .join_explode import DESSIN_OT_bar_click
    for name, space, region, tool in bar_click_keymap_names(default_kc):
        try:
            km = kc.keymaps.new(name=name, space_type=space, region_type=region, tool=tool)
            kmi = km.keymap_items.new(DESSIN_OT_bar_click.bl_idname, 'LEFTMOUSE', 'PRESS', any=True)
            _TRACK_KEYMAPS.append((km, kmi, km.name, kmi.idname))
        except (TypeError, ValueError, RuntimeError):
            continue


def unregister_mouse_track():
    from .keymap_safe import remove_keymap_items
    remove_keymap_items(_TRACK_KEYMAPS)


def unregister_cmd_keymap():
    from .keymap_safe import remove_keymap_items
    remove_keymap_items(_CMD_KEYMAPS)


def alias_changed(self=None, context=None):
    """Un alias a été ajouté, modifié ou retiré : les suggestions gardées en mémoire ne valent plus."""
    _SUGG_MEMO.clear()


def language_changed(self=None, context=None):
    """La langue vient d'être changée dans les préférences. Tout ce qui était gardé en mémoire dans l'ancienne langue est
    oublié tout de suite (suggestions de la ligne de commande, phrases traduites), puis l'add-on est réenregistré un
    instant plus tard : noms des outils, des menus et de la barre passent ensemble à la nouvelle langue, sans attendre
    un redémarrage de Blender."""
    _SUGG_MEMO.clear()
    language_caches_clear()
    _reload_addon_later()


_LANG_WATCH = {"asked": None}


def ui_language_watch():
    """« Follow Blender's language » : si la langue de l'interface de Blender change, le module la suit (une seule fois
    par changement, le temps que l'add-on se recharge)."""
    try:
        if pref("language") == 'AUTO':
            code = lang()
            if code != pref_applied_language() and _LANG_WATCH["asked"] != code:
                _LANG_WATCH["asked"] = code
                language_changed()
    except (AttributeError, RuntimeError, ReferenceError, KeyError):
        pass
    return 1.0


def _update_cmd_line(self=None, context=None):
    unregister_cmd_keymap()
    register_cmd_keymap()
    try:
        for win in bpy.context.window_manager.windows:
            for a in win.screen.areas:
                a.tag_redraw()
    except (AttributeError, RuntimeError):
        pass


MENU_BUTTON_ITEMS = (
    ('DEFAULT', "Keep current keymap", "Do not change how the context menu is opened"),
    ('RIGHT', "Right mouse button", "Open the context menu with the right mouse button"),
    ('MIDDLE', "Middle mouse button", "Open the context menu with the middle mouse button"),
    ('ALT_RIGHT', "Alt + Right mouse button", "Open the context menu with Alt + right mouse button"),
    ('RIGHT_CLICK', "Right mouse button, on click (orbit stays on drag)",
     "The right button orbits when you drag; a click released without moving opens the context menu. Needs Orbit button = Right mouse button"))


class DESSIN_MT_mouse_menu(bpy.types.Menu):
    bl_idname = "DESSIN_MT_mouse_menu"
    bl_label = "Context menu button"

    def draw(self, context):
        prefs = context.preferences.addons[__package__].preferences
        layout = self.layout
        for ident, name, _desc in MENU_BUTTON_ITEMS:
            row = layout.row()
            row.enabled = not (ident == 'RIGHT_CLICK' and prefs.mouse_orbit != 'RIGHT')   # grisé tant que l'orbite n'est pas sur le clic droit
            row.prop_enum(prefs, "mouse_menu", ident)


def _update_mouse_orbit(self, context):
    if self.nav_style not in ('CUSTOM', 'RHINO') and self.mouse_orbit != 'DEFAULT':
        self.nav_style = 'CUSTOM'
        return
    if self.mouse_orbit != 'RIGHT' and self.mouse_menu == 'RIGHT_CLICK':
        self.mouse_menu = 'DEFAULT'
        return
    _update_view_keymap()


def _reload_addon_later():
    """Réactive l'add-on un instant plus tard (les icônes de la barre d'outils ne se rechargent qu'à l'enregistrement)."""
    def _go():
        try:
            import addon_utils
            addon_utils.disable(__package__, default_set=False)
            addon_utils.enable(__package__, default_set=True)
        except Exception:
            pass
        return None
    bpy.app.timers.register(_go, first_interval=0.2)


def _update_icon_palette(self, context):
    _reload_addon_later()


def _late_imports():
    pass


# ---- Project : n'a de sens qu'en vue orthogonale (on projette sur le plan de construction vu de face). En passant une vue
# en perspective, Project se désactive tout seul ; il ne se réactive pas en revenant en ortho.
_PROJ_PERSP = {"views": {}}


ORTHO_CLIP_MARGIN = 0.45       # en ortho, Blender ne montre que ce qui est à moins de Clip End / 2 de l'œil
ORTHO_CLIP_FACTOR = 4.0
ORTHO_CLIP_MAX = 1.0e8


def ortho_clip_fit(sp, rv):
    """Vue orthographique : Blender cache tout ce qui est plus loin que Clip End / 2. Dans une scène en millimètres,
    un dézoom suffit à dépasser 500 unités et la vue se vide (objets et aperçus). On relève Clip End juste ce qu'il
    faut, sans jamais le baisser. Retourne True si relevé."""
    try:
        if rv.view_perspective != 'ORTHO':
            return False
        dist = float(rv.view_distance)
        end = float(sp.clip_end)
        if dist <= end * ORTHO_CLIP_MARGIN or end >= ORTHO_CLIP_MAX:
            return False
        sp.clip_end = min(ORTHO_CLIP_MAX, max(end, dist * ORTHO_CLIP_FACTOR))
        return True
    except (AttributeError, ReferenceError, RuntimeError, TypeError, ValueError):
        return False


def project_persp_check():
    """Relevé des vues 3D : une vue qui passe d'ortho à perspective désactive Project. Retourne True si désactivé."""
    off = False
    seen = {}
    try:
        for win in bpy.context.window_manager.windows:
            st = win.scene.dessin
            for area in win.screen.areas:
                if area.type != 'VIEW_3D':
                    continue
                sp = area.spaces.active
                rvs = list(getattr(sp, "region_quadviews", None) or []) + [sp.region_3d]
                for rv in rvs:
                    if rv is None:
                        continue
                    k = rv.as_pointer()
                    ortho_clip_fit(sp, rv)
                    persp = rv.view_perspective != 'ORTHO'          # (is_perspective ne change qu'au dessin suivant)
                    seen[k] = persp
                    if persp and _PROJ_PERSP["views"].get(k) is False and st.osnap_project:
                        st.osnap_project = False
                        off = True
    except (AttributeError, ReferenceError, RuntimeError):
        pass
    _PROJ_PERSP["views"] = seen
    if off:
        cmd_log("Project off: the view is in perspective")
        try:
            redraw_bars()
        except (AttributeError, RuntimeError, TypeError):
            pass
    return off


def project_persp_timer():
    project_persp_check()
    return 0.25

