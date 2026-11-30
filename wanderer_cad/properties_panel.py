"""Wanderer CAD : onglet Properties (propriétés de la sélection, comme la palette Propriétés d'AutoCAD) et ligne
d'infos sous les statistiques de la vue 3D (calque et matériau de la sélection)."""

import math
import time

import blf
import bpy
import numpy as np
from mathutils import Vector

from .core import unit_info


# --------------------------------------------------------------------------
# Sélection et description des objets
# --------------------------------------------------------------------------

def sel_objects(context):
    """Objets concernés : la sélection (mode Objet) ou les objets en cours d'édition."""
    try:
        if context.mode == 'OBJECT':
            objs = list(context.selected_objects)
        else:
            objs = list(getattr(context, "objects_in_mode", None) or [])
        act = context.active_object
        if act is not None and act in objs:          # l'objet actif d'abord
            objs.remove(act)
            objs.insert(0, act)
        return objs
    except (AttributeError, ReferenceError):
        return []


def object_kind(o):
    """Nom du type d'objet, tel qu'un utilisateur de CAO l'attend."""
    try:
        keys = o.keys()
        from .settings import dim_owner
        if dim_owner(o) is not None:
            return "Dimension", 'DRIVER_DISTANCE'
        if o.type == 'EMPTY' and o.get("cad_group"):
            return "Group", 'GROUP'
        if o.get("cad_clip"):
            return "Clipping Plane", 'MOD_BOOLEAN'
        if "dessin_hatch" in keys:
            return "Hatch", 'TEXTURE'
        if "dessin_note" in keys:
            return "Annotation", 'OUTLINER_OB_FONT'
        t = o.type
        if t == 'EMPTY' and o.instance_type == 'COLLECTION' and o.instance_collection is not None:
            return "Block", 'OUTLINER_OB_GROUP_INSTANCE'
        if t == 'CURVE':
            sp = o.data.splines
            if len(sp) == 1 and sp[0].type == 'POLY':
                return ("Closed Polyline" if sp[0].use_cyclic_u else "Polyline"), 'OUTLINER_OB_CURVE'
            if len(sp) == 1 and sp[0].type == 'NURBS':
                return "Curve (control points)", 'OUTLINER_OB_CURVE'
            return "Curve", 'OUTLINER_OB_CURVE'
        return {
            'MESH': ("Mesh", 'OUTLINER_OB_MESH'), 'SURFACE': ("Surface", 'OUTLINER_OB_SURFACE'),
            'FONT': ("Text", 'OUTLINER_OB_FONT'), 'LIGHT': ("Light", 'OUTLINER_OB_LIGHT'),
            'CAMERA': ("Camera", 'OUTLINER_OB_CAMERA'), 'EMPTY': ("Empty", 'OUTLINER_OB_EMPTY'),
            'GPENCIL': ("Grease Pencil", 'OUTLINER_OB_GREASEPENCIL'), 'GREASEPENCIL': ("Grease Pencil", 'OUTLINER_OB_GREASEPENCIL'),
            'ARMATURE': ("Armature", 'OUTLINER_OB_ARMATURE'), 'POINTCLOUD': ("Point Cloud", 'OUTLINER_OB_POINTCLOUD'),
            'VOLUME': ("Volume", 'OUTLINER_OB_VOLUME'), 'LATTICE': ("Lattice", 'OUTLINER_OB_LATTICE'),
        }.get(t, (t.title(), 'OBJECT_DATA'))
    except (AttributeError, ReferenceError):
        return "Object", 'OBJECT_DATA'


def object_layer(o, scene):
    """Calque (collection) de l'objet : la première collection qui le contient ; la scène sinon."""
    try:
        cols = list(o.users_collection)
    except (AttributeError, ReferenceError):
        return None
    for c in cols:
        if c != scene.collection:
            return c
    return cols[0] if cols else None


def layer_name(c, scene):
    if c is None:
        return "—"
    return "Scene" if c == scene.collection else c.name


def has_materials(o):
    try:
        return o.data is not None and hasattr(o.data, "materials")
    except (AttributeError, ReferenceError):
        return False


def material_label(o):
    """« Brick », « Brick (+2) » pour plusieurs emplacements, « None »."""
    try:
        mats = [s.material for s in o.material_slots if s.material is not None]
    except (AttributeError, ReferenceError):
        return "None"
    if not mats:
        return "None"
    act = o.active_material if o.active_material is not None else mats[0]
    extra = len({m.name for m in mats}) - 1
    return act.name + (f" (+{extra})" if extra > 0 else "")


def summarize(values, mixed="*Varies*"):
    vals = list(dict.fromkeys(values))
    if not vals:
        return "—"
    return vals[0] if len(vals) == 1 else mixed


# --------------------------------------------------------------------------
# Unités
# --------------------------------------------------------------------------

def fmt_num(v, dec=3):
    s = f"{v:.{dec}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def fmt_len(scene, v, power=1):
    us = scene.unit_settings
    if power > 1 and us.system == 'METRIC':
        m = v * (us.scale_length or 1.0) ** power          # aires et volumes en m² / m³ : lisibles quelle que soit l'unité
        return f"{fmt_num(m, 3 if power == 2 else 4)} m{'²' if power == 2 else '³'}"
    k, lab = unit_info(scene)
    k = k or 1.0
    val = v / (k ** power)
    sup = {1: "", 2: "²", 3: "³"}[power]
    return f"{fmt_num(val)} {lab}{sup}".strip() if lab else fmt_num(val) + ("" if power == 1 else f" u{sup}")


# --------------------------------------------------------------------------
# Mesures (longueur, aire, volume), gardées un instant en cache : la barre latérale se redessine souvent
# --------------------------------------------------------------------------

_MEASURE = {"key": None, "t": 0.0, "val": None}
MEASURE_TTL = 0.5
MESH_MAX_TRIS = 400000          # au-delà, pas d'aire ni de volume (trop long à chaque dessin)
VOLUME_MAX_FACES = 150000


def _mean_scale(o):
    s = o.matrix_world.to_scale()
    return (abs(s.x) + abs(s.y) + abs(s.z)) / 3.0, (max(abs(s.x), abs(s.y), abs(s.z)) - min(abs(s.x), abs(s.y), abs(s.z))) < 1e-6


def _bezier_points(sp, res):
    from mathutils.geometry import interpolate_bezier
    pts = sp.bezier_points
    n = len(pts)
    out = []
    segs = n if sp.use_cyclic_u else n - 1
    for i in range(segs):
        a, b = pts[i], pts[(i + 1) % n]
        seg = interpolate_bezier(a.co, a.handle_right, b.handle_left, b.co, max(2, res + 1))
        out.extend(seg[:-1])
    if not sp.use_cyclic_u and n:
        out.append(pts[-1].co.copy())
    return out


def _spline_points(sp):
    """Points du tracé d'une spline, dans l'espace de l'objet (NURBS : None)."""
    if sp.type == 'POLY':
        return [Vector(p.co[:3]) for p in sp.points]
    if sp.type == 'BEZIER':
        return _bezier_points(sp, sp.resolution_u)
    return None


def _newell_area(P):
    n = Vector((0.0, 0.0, 0.0))
    m = len(P)
    for i in range(m):
        a, b = P[i], P[(i + 1) % m]
        n.x += (a.y - b.y) * (a.z + b.z)
        n.y += (a.z - b.z) * (a.x + b.x)
        n.z += (a.x - b.x) * (a.y + b.y)
    return n.length / 2.0


def measure_curve(o):
    d = o.data
    length = 0.0
    area = 0.0
    closed_all = True
    for sp in d.splines:
        try:
            length += sp.calc_length()
        except (AttributeError, RuntimeError):
            pass
        if sp.use_cyclic_u:
            P = _spline_points(sp)
            if P and len(P) >= 3:
                W = [o.matrix_world @ p for p in P]
                area += _newell_area(W)
        else:
            closed_all = False
    s, uniform = _mean_scale(o)
    res = {"Length": ("len", length * s)}
    if closed_all and area > 0.0:
        res["Area"] = ("area", area)
    return res


def measure_mesh(o, depsgraph):
    ev = o.evaluated_get(depsgraph)
    me = ev.to_mesh()
    try:
        res = {}
        nv, ne, nf = len(me.vertices), len(me.edges), len(me.polygons)
        res["Vertices"] = ("int", nv)
        res["Faces"] = ("int", nf)
        me.calc_loop_triangles()
        nt = len(me.loop_triangles)
        if nf == 0:
            if ne:
                co = np.empty(nv * 3); me.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
                M = np.array(o.matrix_world)
                co = co @ M[:3, :3].T + M[:3, 3]
                ed = np.empty(ne * 2, dtype=np.int64); me.edges.foreach_get("vertices", ed); ed = ed.reshape(-1, 2)
                res["Length"] = ("len", float(np.linalg.norm(co[ed[:, 1]] - co[ed[:, 0]], axis=1).sum()))
            return res
        if nt <= MESH_MAX_TRIS:
            co = np.empty(nv * 3); me.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
            M = np.array(o.matrix_world)
            co = co @ M[:3, :3].T + M[:3, 3]
            tri = np.empty(nt * 3, dtype=np.int64); me.loop_triangles.foreach_get("vertices", tri); tri = tri.reshape(-1, 3)
            a, b, c = co[tri[:, 0]], co[tri[:, 1]], co[tri[:, 2]]
            cr = np.cross(b - a, c - a)
            res["Area"] = ("area", float(np.linalg.norm(cr, axis=1).sum() / 2.0))
            if nf <= VOLUME_MAX_FACES and _closed(me):
                vol = float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)
                res["Volume"] = ("vol", abs(vol))
        return res
    finally:
        ev.to_mesh_clear()


def _closed(me):
    """Maillage fermé : chaque arête appartient à exactement deux faces."""
    ne = len(me.edges)
    if ne == 0:
        return False
    keys = np.empty(len(me.loops), dtype=np.int64)
    me.loops.foreach_get("edge_index", keys)
    cnt = np.bincount(keys, minlength=ne)
    return bool((cnt == 2).all())


def measurements(context, o):
    try:
        mw = tuple(round(v, 6) for row in o.matrix_world for v in row)
        key = (o.as_pointer(), getattr(o.data, "as_pointer", lambda: 0)(), mw, context.mode)
    except (AttributeError, ReferenceError):
        return {}
    now = time.monotonic()
    if _MEASURE["key"] == key and now - _MEASURE["t"] < MEASURE_TTL:
        return _MEASURE["val"]
    try:
        if o.type == 'CURVE' and not ("dessin_hatch" in o.keys()):
            val = measure_curve(o)
        elif o.type == 'MESH':
            val = measure_mesh(o, context.evaluated_depsgraph_get())
        else:
            val = {}
    except (AttributeError, ReferenceError, RuntimeError, ValueError, TypeError):
        val = {}
    _MEASURE.update(key=key, t=now, val=val)
    return val


# --------------------------------------------------------------------------
# Opérateurs : appliquer une propriété à toute la sélection
# --------------------------------------------------------------------------

class DESSIN_OT_props_layer(bpy.types.Operator):
    bl_idname = "dessin.props_layer"
    bl_label = "Layer of the Selection"
    bl_description = "Moves the selected objects into this layer"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    layer: bpy.props.StringProperty(options={'SKIP_SAVE', 'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and bool(context.selected_objects)

    def execute(self, context):
        return bpy.ops.dessin.layer_move_selection(layer=self.layer)


class DESSIN_MT_props_layer(bpy.types.Menu):
    bl_idname = "DESSIN_MT_props_layer"
    bl_label = "Layer"

    def draw(self, context):
        lay = self.layout
        scene = context.scene
        cur = {layer_name(object_layer(o, scene), scene) for o in sel_objects(context)}

        def walk(col, depth):
            from .layers import collection_color_icon
            for ch in col.children:
                icon = 'LAYER_ACTIVE' if cur == {ch.name} else collection_color_icon(ch)
                lay.operator(DESSIN_OT_props_layer.bl_idname, text="    " * depth + ch.name, icon=icon).layer = ch.name
                walk(ch, depth + 1)
        walk(scene.collection, 0)
        if not scene.collection.children:
            lay.label(text="No layer yet")


class DESSIN_OT_props_color(bpy.types.Operator):
    bl_idname = "dessin.props_color"
    bl_label = "Color of the Selection"
    bl_description = "Object color of the selected objects (shown with the Object color of the viewport shading)"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    color: bpy.props.FloatVectorProperty(name="Color", subtype='COLOR', size=4, min=0.0, max=1.0, default=(1.0, 1.0, 1.0, 1.0))
    by_layer: bpy.props.BoolProperty(name="By Layer", default=False, options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return bool(sel_objects(context))

    def invoke(self, context, event):
        if self.by_layer:
            return self.execute(context)
        objs = sel_objects(context)
        if objs:
            self.color = objs[0].color
        return context.window_manager.invoke_props_dialog(self, width=260)

    def draw(self, context):
        self.layout.prop(self, "color", text="")

    def execute(self, context):
        scene = context.scene
        n = 0
        for o in sel_objects(context):
            try:
                if self.by_layer:
                    c = object_layer(o, scene)
                    pg = getattr(c, "dessin_layer", None)
                    if pg is not None and pg.use_color:
                        o.color = (pg.color[0], pg.color[1], pg.color[2], 1.0)
                        o["wd_lc"] = 1
                    else:
                        o.color = (1.0, 1.0, 1.0, 1.0)
                        if "wd_lc" in o.keys():
                            del o["wd_lc"]
                else:
                    o.color = self.color
                    if "wd_lc" in o.keys():
                        del o["wd_lc"]
                n += 1
            except (AttributeError, ReferenceError, RuntimeError):
                pass
        self.report({'INFO'}, f"Color of {n} object(s): {'By Layer' if self.by_layer else 'own color'}")
        return {'FINISHED'}


class DESSIN_OT_props_material(bpy.types.Operator):
    bl_idname = "dessin.props_material"
    bl_label = "Material of the Selection"
    bl_description = "Gives this material to the selected objects (their active material slot)"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    material: bpy.props.StringProperty(options={'SKIP_SAVE', 'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and any(has_materials(o) for o in sel_objects(context))

    def execute(self, context):
        mat = bpy.data.materials.get(self.material) if self.material else None
        n = 0
        for o in sel_objects(context):
            if not has_materials(o):
                continue
            try:
                if len(o.material_slots) == 0:
                    if mat is not None:
                        o.data.materials.append(mat)
                else:
                    o.material_slots[o.active_material_index].material = mat
                n += 1
            except (AttributeError, ReferenceError, RuntimeError, IndexError):
                pass
        self.report({'INFO'}, f"Material of {n} object(s): {mat.name if mat else 'None'}")
        return {'FINISHED'}


class DESSIN_MT_props_material(bpy.types.Menu):
    bl_idname = "DESSIN_MT_props_material"
    bl_label = "Material"

    def draw(self, context):
        lay = self.layout
        cur = {material_label(o) for o in sel_objects(context) if has_materials(o)}
        lay.operator(DESSIN_OT_props_material.bl_idname, text="None", icon='X').material = ""
        mats = sorted((m for m in bpy.data.materials if not m.is_grease_pencil), key=lambda m: m.name.lower())
        if mats:
            lay.separator()
        for m in mats:
            icon = 'LAYER_ACTIVE' if cur == {m.name} else 'MATERIAL'
            lay.operator(DESSIN_OT_props_material.bl_idname, text=m.name, icon=icon).material = m.name


DISPLAY_ITEMS = (('BOUNDS', "Bounds", ""), ('WIRE', "Wire", ""), ('SOLID', "Solid", ""), ('TEXTURED', "Textured", ""))


class DESSIN_OT_props_display(bpy.types.Operator):
    bl_idname = "dessin.props_display"
    bl_label = "Display As"
    bl_description = "How the selected objects are displayed in the viewport"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    display: bpy.props.EnumProperty(name="Display As", items=DISPLAY_ITEMS, default='TEXTURED')

    @classmethod
    def poll(cls, context):
        return bool(sel_objects(context))

    def execute(self, context):
        for o in sel_objects(context):
            try:
                o.display_type = self.display
            except (AttributeError, ReferenceError, TypeError):
                pass
        return {'FINISHED'}


def _toggle_info_update(self, context):
    _redraw_views()


# --------------------------------------------------------------------------
# Panneaux
# --------------------------------------------------------------------------

def _row(lay, label, factor=0.38):
    sp = lay.split(factor=factor, align=True)
    sp.alignment = 'LEFT'
    sp.label(text=label)
    return sp


def _value(lay, label, text):
    _row(lay, label).label(text=text)


class DESSIN_PT_props(bpy.types.Panel):
    bl_label = "Properties for Wanderer"
    bl_idname = "DESSIN_PT_props"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Properties"

    def draw_header_preset(self, context):
        self.layout.prop(context.scene, "wd_sel_info", text="", icon='INFO', emboss=False)

    def draw(self, context):
        lay = self.layout
        scene = context.scene
        objs = sel_objects(context)
        if not objs:
            col = lay.column(align=True)
            col.label(text="No selection", icon='RESTRICT_SELECT_ON')
            al = context.view_layer.active_layer_collection
            _value(col, "Current layer", layer_name(al.collection if al else None, scene))
            lay.label(text="Select objects to see and change their properties", icon='INFO')
            return
        kinds = [object_kind(o) for o in objs]
        box = lay.box()
        if len(objs) == 1:
            o = objs[0]
            r = box.row(align=True)
            r.label(text=kinds[0][0], icon=kinds[0][1])
            box.prop(o, "name", text="")
        else:
            names = summarize([k[0] for k in kinds], mixed="")
            r = box.row()
            r.label(text=f"{len(objs)} objects" + (f" · {names}" if names else ""), icon='OBJECT_DATA')
            if not names:
                counts = {}
                for k in kinds:
                    counts[k[0]] = counts.get(k[0], 0) + 1
                txt = ", ".join(f"{v} {k}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1])[:4])
                box.label(text=txt)
        if context.mode != 'OBJECT':
            lay.label(text="Edit Mode: shown for the object being edited", icon='EDITMODE_HLT')


def draw_material_slots(col, context, o):
    """Matériaux d'un objet comme dans l'onglet Material de Blender : liste des emplacements, + / -, menu (copier,
    coller, copier vers la sélection, retirer les emplacements inutiles / tous), monter / descendre, puis le matériau
    de l'emplacement actif. En Edit Mode : Assign / Select / Deselect."""
    lay = col.column()
    lay.context_pointer_set("object", o)          # les opérateurs de Blender agissent sur cet objet, même s'il n'est pas actif
    lay.label(text="Material")
    row = lay.row()
    sortable = len(o.material_slots) > 1
    row.template_list("MATERIAL_UL_matslots", "wd_props", o, "material_slots", o, "active_material_index",
                      rows=5 if sortable else 3)
    c = row.column(align=True)
    c.operator("object.material_slot_add", icon='ADD', text="")
    c.operator("object.material_slot_remove", icon='REMOVE', text="")
    c.separator()
    c.menu("MATERIAL_MT_context_menu", icon='DOWNARROW_HLT', text="")
    if sortable:
        c.separator()
        c.operator("object.material_slot_move", icon='TRIA_UP', text="").direction = 'UP'
        c.operator("object.material_slot_move", icon='TRIA_DOWN', text="").direction = 'DOWN'
    if o.mode == 'EDIT':
        r = lay.row(align=True)
        r.operator("object.material_slot_assign", text="Assign")
        r.operator("object.material_slot_select", text="Select")
        r.operator("object.material_slot_deselect", text="Deselect")
    lay.template_ID(o, "active_material", new="material.new")


class DESSIN_PT_props_general(bpy.types.Panel):
    bl_label = "General"
    bl_idname = "DESSIN_PT_props_general"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Properties"
    bl_parent_id = "DESSIN_PT_props"

    @classmethod
    def poll(cls, context):
        return bool(sel_objects(context))

    def draw(self, context):
        lay = self.layout
        scene = context.scene
        objs = sel_objects(context)
        single = len(objs) == 1
        o = objs[0]
        obj_mode = context.mode == 'OBJECT'
        col = lay.column(align=False)

        # Calque
        r = _row(col, "Layer")
        r.enabled = obj_mode
        rr = r.row(align=True)
        lays_ = list(dict.fromkeys(object_layer(x, scene) for x in objs))
        icon_ = 'OUTLINER_COLLECTION'
        if len(lays_) == 1 and lays_[0] is not None:
            from .layers import collection_color_icon
            icon_ = collection_color_icon(lays_[0])
        rr.menu(DESSIN_MT_props_layer.bl_idname, text=summarize([layer_name(object_layer(x, scene), scene) for x in objs]),
                icon=icon_)
        rr.operator("dessin.layer_iso", text="", icon='RENDERLAYERS')
        rr.operator("dessin.layer_freeze", text="", icon='RESTRICT_VIEW_ON')
        if context.scene.get("wd_layiso"):
            rr.operator("dessin.unisolate", text="", icon='HIDE_ON')

        # Couleur
        r = _row(col, "Color")
        rr = r.row(align=True)
        if single:
            rr.prop(o, "color", text="")
        else:
            same = len({tuple(round(c, 3) for c in x.color) for x in objs}) == 1
            if same:
                rr.prop(o, "color", text="")
                rr.operator(DESSIN_OT_props_color.bl_idname, text="", icon='COPYDOWN')
            else:
                rr.operator(DESSIN_OT_props_color.bl_idname, text="*Varies*")
        by = all(x.get("wd_lc") for x in objs)
        rr.operator(DESSIN_OT_props_color.bl_idname, text="By Layer", depress=by).by_layer = True

        # Type de ligne et épaisseur d'impression (opérateurs des calques)
        try:
            from .linetypes import selection_linetype, lt_eligible
            from .layers import selection_print_width
            if any(lt_eligible(x) for x in objs):
                r = _row(col, "Linetype")
                r.enabled = obj_mode
                r.operator_menu_enum("dessin.object_linetype", "linetype", text=selection_linetype(context))
            r = _row(col, "Print width")
            r.enabled = obj_mode
            r.operator_menu_enum("dessin.object_print_width", "width", text=selection_print_width(context))
        except (ImportError, AttributeError):
            pass

        # Matériau
        mobjs = [x for x in objs if has_materials(x)]
        if mobjs:
            act = context.active_object
            if single:
                draw_material_slots(col, context, o)
            elif act is not None and has_materials(act):
                # plusieurs objets : comme l'onglet Material de Blender, on voit les matériaux de l'objet actif (le dernier
                # cliqué) ; Copy Material to Selected du menu ⌄ les donne aux autres
                draw_material_slots(col, context, act)
            else:
                r = _row(col, "Material")
                r.enabled = obj_mode
                rr = r.row(align=True)
                rr.menu(DESSIN_MT_props_material.bl_idname, text=summarize([material_label(x) for x in mobjs]), icon='MATERIAL')
                act = context.active_object
                if act is not None and has_materials(act):
                    rr.context_pointer_set("object", act)
                    rr.menu("MATERIAL_MT_context_menu", text="", icon='DOWNARROW_HLT')   # Copy Material to Selected...

        # Affichage
        r = _row(col, "Display As")
        if single:
            r.prop(o, "display_type", text="")
        else:
            names = dict((k, n) for k, n, _d in DISPLAY_ITEMS)
            r.operator_menu_enum(DESSIN_OT_props_display.bl_idname, "display",
                                 text=summarize([names.get(x.display_type, x.display_type) for x in objs]))


class DESSIN_PT_props_geometry(bpy.types.Panel):
    bl_label = "Geometry"
    bl_idname = "DESSIN_PT_props_geometry"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Properties"
    bl_parent_id = "DESSIN_PT_props"

    @classmethod
    def poll(cls, context):
        return bool(sel_objects(context))

    def draw(self, context):
        lay = self.layout
        scene = context.scene
        objs = sel_objects(context)
        if len(objs) == 1:
            o = objs[0]
            col = lay.column(align=True)
            col.prop(o, "location", text="Position")
            col = lay.column(align=True)
            col.prop(o, "rotation_euler", text="Rotation")
            if o.type not in {'EMPTY', 'LIGHT', 'CAMERA'}:
                col = lay.column(align=True)
                col.prop(o, "dimensions", text="Size")
            return
        # Plusieurs objets : la boîte englobante de l'ensemble
        lo = Vector((math.inf,) * 3); hi = Vector((-math.inf,) * 3)
        for o in objs:
            try:
                for c in o.bound_box:
                    p = o.matrix_world @ Vector(c)
                    lo = Vector(map(min, lo, p)); hi = Vector(map(max, hi, p))
            except (AttributeError, ReferenceError):
                pass
        if lo.x == math.inf:
            return
        size, ctr = hi - lo, (hi + lo) / 2.0
        col = lay.column(align=True)
        col.label(text="Selection bounding box")
        for i, ax in enumerate("XYZ"):
            _value(col, f"Size {ax}", fmt_len(scene, size[i]))
        col = lay.column(align=True)
        for i, ax in enumerate("XYZ"):
            _value(col, f"Center {ax}", fmt_len(scene, ctr[i]))


class DESSIN_PT_props_measure(bpy.types.Panel):
    bl_label = "Measurements"
    bl_idname = "DESSIN_PT_props_measure"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Properties"
    bl_parent_id = "DESSIN_PT_props"

    @classmethod
    def poll(cls, context):
        objs = sel_objects(context)
        return len(objs) >= 1 and any(o.type in {'CURVE', 'MESH', 'FONT'} for o in objs)

    def draw(self, context):
        lay = self.layout
        scene = context.scene
        objs = [o for o in sel_objects(context) if o.type in {'CURVE', 'MESH', 'FONT'}]
        col = lay.column(align=True)
        if len(objs) == 1:
            o = objs[0]
            if o.type == 'FONT':
                lay.prop(o.data, "body", text="Text")
                lay.prop(o.data, "size", text="Height")
                return
            if o.type == 'CURVE' and "dessin_hatch" not in o.keys():
                sp = o.data.splines
                if len(sp) == 1:
                    s = sp[0]
                    pts = len(s.bezier_points) if s.type == 'BEZIER' else len(s.points)
                    _value(col, "Closed", "Yes" if s.use_cyclic_u else "No")
                    _value(col, "Points", str(pts))
                    if s.type == 'NURBS':
                        _value(col, "Degree", str(s.order_u - 1))
                else:
                    _value(col, "Segments", str(len(sp)))
            vals = measurements(context, o)
        else:
            tot = {}
            for o in objs:
                if o.type == 'FONT':
                    continue
                for k, (kind, v) in measurements_uncached(context, o).items():
                    if kind in ("len", "area", "vol"):
                        tot.setdefault(k, [kind, 0.0])[1] += v
            vals = {k: (kd, v) for k, (kd, v) in tot.items()}
            if vals:
                col.label(text=f"Total of {len(objs)} objects")
        if not vals:
            if len(objs) == 1:
                col.label(text="Too heavy to measure here" if objs[0].type == 'MESH' else "")
            return
        for k, (kind, v) in vals.items():
            if kind == "int":
                _value(col, k, f"{v:,}".replace(",", " "))
            elif kind == "len":
                _value(col, k, fmt_len(scene, v))
            elif kind == "area":
                _value(col, k, fmt_len(scene, v, 2))
            elif kind == "vol":
                _value(col, k, fmt_len(scene, v, 3))
        if len(objs) == 1 and objs[0].type == 'MESH' and "Area" in vals and "Volume" not in vals:
            col.label(text="Open mesh: no volume", icon='INFO')


# --------------------------------------------------------------------------
# Sections selon le type de la sélection (hachure, cote, bloc, groupe, plan de coupe)
# --------------------------------------------------------------------------

class _PropsSection:
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Properties"
    bl_parent_id = "DESSIN_PT_props"


def _active_or_first(context, test):
    objs = sel_objects(context)
    act = context.active_object
    if act is not None and act in objs and test(act):
        return act
    return next((o for o in objs if test(o)), None)


def _is_hatch(o):
    try:
        return o is not None and o.type == 'MESH' and "dessin_hatch" in o.keys()
    except ReferenceError:
        return False


class DESSIN_PT_props_hatch(_PropsSection, bpy.types.Panel):
    bl_label = "Hatch"
    bl_idname = "DESSIN_PT_props_hatch"

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and _active_or_first(context, _is_hatch) is not None

    def draw(self, context):
        from .hatch import draw_hatch_editor
        draw_hatch_editor(self.layout, context, _active_or_first(context, _is_hatch))


class DESSIN_PT_props_dimension(_PropsSection, bpy.types.Panel):
    bl_label = "Dimension"
    bl_idname = "DESSIN_PT_props_dimension"

    @classmethod
    def poll(cls, context):
        from .settings import dim_owner
        return dim_owner(context.active_object) is not None

    def draw(self, context):
        from .settings import dim_owner
        dob = dim_owner(context.active_object)
        lay = self.layout
        lay.prop(dob.dessin_dim, "text")
        lay.label(text="<> = measured value, e.g. 4x <>  or  <> TYP")


def _is_block(o):
    try:
        return o is not None and o.type == 'EMPTY' and o.instance_type == 'COLLECTION' and o.instance_collection is not None
    except ReferenceError:
        return False


class DESSIN_PT_props_block(_PropsSection, bpy.types.Panel):
    bl_label = "Block"
    bl_idname = "DESSIN_PT_props_block"

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and _active_or_first(context, _is_block) is not None

    def draw(self, context):
        from .curve_tools import block_instances
        o = _active_or_first(context, _is_block)
        d = o.instance_collection
        lay = self.layout
        col = lay.column(align=True)
        _value(col, "Definition", d.name)
        _value(col, "Copies", f"{len(block_instances(d))} in the scene")
        row = lay.row(align=True)
        row.operator("dessin.block_edit", text="Edit")
        row.operator("dessin.block_explode", text="Explode")
        row.operator("dessin.block_select", text="Select Copies").name = d.name


def _group_of(context):
    from .objects import group_root
    for o in sel_objects(context):
        r = group_root(o)
        if r is not None:
            return r
    return None


class DESSIN_PT_props_group(_PropsSection, bpy.types.Panel):
    bl_label = "Group"
    bl_idname = "DESSIN_PT_props_group"

    @classmethod
    def poll(cls, context):
        try:
            return context.mode == 'OBJECT' and _group_of(context) is not None
        except (ImportError, AttributeError, ReferenceError):
            return False

    def draw(self, context):
        from .objects import group_members
        r = _group_of(context)
        lay = self.layout
        col = lay.column(align=True)
        _value(col, "Group", r.name)
        _value(col, "Objects", str(len(group_members(r)) - 1))
        row = lay.row(align=True)
        row.operator("dessin.group_edit", text="Edit Group", icon='EDITMODE_HLT')
        row.operator("dessin.ungroup", text="Ungroup", icon='UGLYPACKAGE')


def _is_clip(o):
    try:
        return o is not None and o.type == 'MESH' and bool(o.get("cad_clip"))
    except ReferenceError:
        return False


class DESSIN_PT_props_clip(_PropsSection, bpy.types.Panel):
    bl_label = "Clipping Plane"
    bl_idname = "DESSIN_PT_props_clip"

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and _active_or_first(context, _is_clip) is not None

    def draw(self, context):
        o = _active_or_first(context, _is_clip)
        on = bool(o.get("cad_clip_on", 1))
        row = self.layout.row(align=True)
        op = row.operator("dessin.clip_edit", text="Active" if on else "Off", icon='HIDE_OFF' if on else 'HIDE_ON', depress=on)
        op.name, op.action = o.name, 'TOGGLE'
        op = row.operator("dessin.clip_edit", text="Flip", icon='ARROW_LEFTRIGHT')
        op.name, op.action = o.name, 'FLIP'


_MEASURE_MULTI = {"key": None, "t": 0.0, "val": {}}


def measurements_uncached(context, o):
    """Mesures d'un objet d'une sélection multiple (sans écraser le cache de l'objet seul)."""
    try:
        if o.type == 'CURVE' and "dessin_hatch" not in o.keys():
            return measure_curve(o)
        if o.type == 'MESH':
            return measure_mesh(o, context.evaluated_depsgraph_get())
    except (AttributeError, ReferenceError, RuntimeError, ValueError, TypeError):
        pass
    return {}


# --------------------------------------------------------------------------
# Ligne d'infos sous les statistiques (en haut à gauche de la vue 3D)
# --------------------------------------------------------------------------

_INFO = {"handle": None}


def collection_path(c, scene):
    """« Building › Ground floor › Walls » : le chemin de la collection depuis la scène."""
    parts = [c.name]
    try:
        from .layers import collection_parent
        up = collection_parent(scene.collection, c)
        while up is not None and up != scene.collection and len(parts) < 8:
            parts.insert(0, up.name)
            up = collection_parent(scene.collection, up)
    except (ImportError, AttributeError, ReferenceError):
        pass
    return " › ".join(parts)


def info_text(context):
    objs = sel_objects(context)
    if not objs:
        return ""
    scene = context.scene
    cols = []
    for o in objs:
        try:
            for c in o.users_collection:
                if c not in cols:
                    cols.append(c)
        except ReferenceError:
            pass
    if len(cols) == 1:
        c = cols[0]
        parts = ["Collection: " + ("Scene Collection" if c == scene.collection else collection_path(c, scene))]
    elif cols:
        names = ["Scene Collection" if c == scene.collection else c.name for c in cols]
        parts = [f"Collections: {', '.join(names[:2])}" + (f" (+{len(names) - 2})" if len(names) > 2 else "")]
    else:
        parts = []
    mobjs = [o for o in objs if has_materials(o)]
    if mobjs:
        mats = list(dict.fromkeys(material_label(o) for o in mobjs))
        if len(mats) == 1:
            parts.append(f"Material: {mats[0]}")
        else:
            parts.append(f"Materials: {len(mats)}")
    return "   ·   ".join(parts)


def _widget_unit(prefs):
    sysp = prefs.system
    ui = float(getattr(sysp, "ui_scale", 1.0) or 1.0)
    px = float(getattr(sysp, "pixel_size", 1.0) or 1.0)
    return round(18.0 * ui) + 2.0 * px, ui


def _info_lines_above(context, space, rv):
    """Nombre de lignes que Blender écrit déjà en haut à gauche (nom de la vue, objet, unité de grille, statistiques)."""
    ov = space.overlay
    if not ov.show_text:
        return 0
    n = 0
    try:
        if space.shading.type == 'RENDERED':
            n += 1                         # « Rendering Done » / « Sample 12/64 » : la ligne du rendu dans la vue
    except AttributeError:
        pass
    vp = context.preferences.view
    if getattr(vp, "show_view_name", True):
        n += 1
    if getattr(vp, "show_object_info", True):
        n += 1
    try:
        if rv.view_perspective == 'ORTHO' and rv.is_orthographic_side_view and (ov.show_floor or ov.show_ortho_grid):
            n += 1
    except AttributeError:
        pass
    if ov.show_stats:
        mode = context.mode
        n += {'EDIT_MESH': 5, 'OBJECT': 5, 'EDIT_CURVE': 3, 'EDIT_SURFACE': 3, 'EDIT_ARMATURE': 3,
              'POSE': 2, 'SCULPT': 3, 'PAINT_WEIGHT': 5, 'PAINT_VERTEX': 5, 'PAINT_TEXTURE': 5}.get(mode, 5)
    return n


def _visible_left_top(context, area, region, sp):
    x0, y1 = 0.0, float(region.height)
    try:
        if context.preferences.system.use_region_overlap:
            for r in area.regions:
                if r.width <= 1 or r.height <= 1:
                    continue
                if r.type == 'TOOLS' and getattr(sp, "show_region_toolbar", True) and r.x <= region.x + 2:
                    x0 = max(x0, float(r.width))
                elif r.type in {'HEADER', 'TOOL_HEADER'} and (r.y - region.y) > region.height / 2.0:
                    y1 -= r.height
    except (AttributeError, ReferenceError):
        pass
    return x0, y1


def info_draw_cb():
    try:
        context = bpy.context
        scene = context.scene
        if not getattr(scene, "wd_sel_info", True):
            return
        sp = context.space_data
        if sp is None or not sp.overlay.show_overlays or not sp.overlay.show_text:
            return
        area, region, rv = context.area, context.region, context.region_data
        if rv is None:
            return
        if getattr(sp, "region_quadviews", None) and len(sp.region_quadviews) and rv != sp.region_3d:
            return                                  # vues quadruples : seulement la grande vue
        txt = info_text(context)
        if not txt:
            return
        wu, ui = _widget_unit(context.preferences)
        line_h = 0.9 * wu
        x0, y1 = _visible_left_top(context, area, region, sp)
        n = _info_lines_above(context, sp, rv)
        x = x0 + 0.5 * wu
        y = y1 - 0.1 * wu - line_h * (n + 1) - (0.6 * wu if n else 0.0)
        if y < 20:
            return
        fid = 0
        blf.size(fid, 11.0 * ui)
        # même style que les textes de Blender au-dessus : couleur « Text Highlight » du thème de la vue 3D, contour noir
        try:
            tc = tuple(context.preferences.themes[0].view_3d.space.text_hi)[:3]
        except (AttributeError, IndexError):
            tc = (1.0, 1.0, 1.0)
        try:
            blf.enable(fid, blf.SHADOW)
            try:
                blf.shadow(fid, 6, 0.0, 0.0, 0.0, 1.0)          # 6 : contour (comme Blender)
            except (ValueError, TypeError):
                blf.shadow(fid, 5, 0.0, 0.0, 0.0, 1.0)
            blf.shadow_offset(fid, 0, 0)
        except (AttributeError, TypeError):
            pass
        blf.color(fid, tc[0], tc[1], tc[2], 1.0)
        blf.position(fid, x, y, 0)
        blf.draw(fid, txt)
        try:
            blf.disable(fid, blf.SHADOW)
        except AttributeError:
            pass
    except (AttributeError, ReferenceError, RuntimeError, TypeError, ValueError):
        pass


def _redraw_views():
    try:
        for win in bpy.context.window_manager.windows:
            for a in win.screen.areas:
                if a.type == 'VIEW_3D':
                    a.tag_redraw()
    except (AttributeError, ReferenceError):
        pass


# --------------------------------------------------------------------------
# Deux onglets dans la barre N, chacun avec ses propres onglets en haut (comme dans Rhino) :
#   « Properties » : Properties | Layers        « Wanderer » : Tools | Selection Filters | Layout
# --------------------------------------------------------------------------

SIDE_TABS = (
    # (onglet de la barre N, propriété du WindowManager, sections : (clé, nom, description, icône))
    ("Properties", "wd_side_props", (
        ('PROPS', "Properties", "Properties of the selection", 'PROPERTIES'),
        ('LAYERS', "Layers", "Layers", 'RENDERLAYERS'),
        ('COLL', "Outliner", "Collections and their objects, like the Outliner", 'OUTLINER'),
    )),
    ("Wanderer", "wd_side_tools", (
        ('TOOLS', "Tools", "Tools and their settings: drawing, Gizmo, dimensions, hatches, blocks...", 'TOOL_SETTINGS'),
        ('FILTERS', "Filters", "Selection filters: what a click can pick", 'FILTER'),
        ('LAYOUT', "Layout", "Paper layouts, viewports and printing", 'FILE'),
    )),
)
SECTION_OF_CATEGORY = {"Properties": 'PROPS', "Layers": 'LAYERS', "Collection": 'COLL', "Wanderer": 'TOOLS',
                       "Selection Filters": 'FILTERS', "Layout": 'LAYOUT'}
TAB_OF_SECTION = {k: (tab, prop) for tab, prop, secs in SIDE_TABS for k, _n, _d, _i in secs}
_SIDE = {"panels": {}}            # section -> panneaux de premier niveau (avec leur poll d'origine)


def side_section(context, prop):
    try:
        return getattr(context.window_manager, prop)
    except AttributeError:
        return None


def _section_shown(context, sec):
    for cls in _SIDE["panels"].get(sec, ()):
        orig = getattr(cls, "_wd_orig_poll", None)
        try:
            if orig is None or orig(context):
                return True
        except Exception:
            return True
    return False


def _host_tabs(self, context):
    """Les onglets internes, en haut du panneau : une ligne de boutons à hauteur normale, sur toute la largeur."""
    row = self.layout.row(align=True)
    wm = context.window_manager
    for key, name, _desc, icon in self.SECTIONS:
        row.prop_enum(wm, self.PROP, key, text=name, icon=icon)


INLINE_PANELS = {"DESSIN_PT_toolbox"}     # dessinés dans le corps du panneau hôte : toujours dépliés, sans clic en plus


def _host_draw(self, context):
    _host_tabs(self, context)
    inline = _SIDE.get("inline", {}).get(self.SECTION)
    if inline is not None:
        inline.draw(self, context)
        return
    if not _section_shown(context, self.SECTION):
        self.layout.label(text="Nothing to show here for now", icon='INFO')


def _make_host(tab, prop, secs, sec):
    """Un panneau par section, titré « Wanderer » : ses onglets internes en haut, les panneaux de la section dedans.
    (Pas de HIDE_HEADER : Blender range les panneaux sans en-tête avant tous les autres, l'onglet remonterait.)"""
    ident = f"DESSIN_PT_side_{sec.lower()}"

    def poll(cls, context):
        return side_section(context, prop) == sec
    return type(ident, (bpy.types.Panel,), {
        "bl_label": "Wanderer", "bl_idname": ident, "bl_space_type": 'VIEW_3D', "bl_region_type": 'UI',
        "bl_category": tab, "PROP": prop, "SECTIONS": secs, "SECTION": sec,
        "poll": classmethod(poll), "draw": _host_draw,
    })


HOST_PANELS = {k: _make_host(tab, prop, secs, k) for tab, prop, secs in SIDE_TABS for k, _n, _d, _i in secs}


def merge_sidebar(seq, is_side, root_cat):
    """Les panneaux des onglets Wanderer passent dans deux onglets de la barre N. Chaque section a un panneau hôte dont
    l'en-tête porte les onglets internes ; les panneaux de la section deviennent ses sous-panneaux."""
    out, hosts_done = [], set()
    roots = {c: root_cat(c) for c in seq if is_side(c)}      # (avant de changer les catégories et les parents)
    for c in seq:
        if not is_side(c):
            out.append(c)
            continue
        sec = SECTION_OF_CATEGORY.get(roots[c])
        if sec is None:
            out.append(c)
            continue
        tab, _prop = TAB_OF_SECTION[sec]
        host = HOST_PANELS[sec]
        if sec not in hosts_done:
            out.append(host)
            hosts_done.add(sec)
        c.bl_category = tab
        if getattr(c, "bl_idname", "") in INLINE_PANELS and not getattr(c, "bl_parent_id", ""):
            _SIDE.setdefault("inline", {})[sec] = c        # pas enregistré : son contenu va dans le panneau hôte
            continue
        if not getattr(c, "bl_parent_id", ""):
            c._wd_orig_poll = getattr(c, "poll", None)
            c._wd_section = sec
            _SIDE["panels"].setdefault(sec, []).append(c)
            c.bl_parent_id = host.bl_idname
        out.append(c)
    return tuple(out)


CLASSES = (
    DESSIN_OT_props_layer, DESSIN_MT_props_layer, DESSIN_OT_props_color, DESSIN_OT_props_material,
    DESSIN_MT_props_material, DESSIN_OT_props_display,
    DESSIN_PT_props, DESSIN_PT_props_general, DESSIN_PT_props_geometry, DESSIN_PT_props_measure,
    DESSIN_PT_props_hatch, DESSIN_PT_props_dimension, DESSIN_PT_props_block, DESSIN_PT_props_group, DESSIN_PT_props_clip,
)


def register():
    from . import collection_tree
    collection_tree.register()
    for _tab, prop, secs in SIDE_TABS:
        setattr(bpy.types.WindowManager, prop, bpy.props.EnumProperty(
            name="Section", items=[(k, n, d, i, x) for x, (k, n, d, i) in enumerate(secs)], default=secs[0][0],
            description="Section shown in this tab of the sidebar"))
    bpy.types.Scene.wd_sel_info = bpy.props.BoolProperty(
        name="Selection info", default=True, update=_toggle_info_update,
        description="Shows the layer and material of the selection under the statistics, at the top left of the viewport")
    if _INFO["handle"] is None:
        _INFO["handle"] = bpy.types.SpaceView3D.draw_handler_add(info_draw_cb, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    from . import collection_tree
    collection_tree.unregister()
    if _INFO["handle"] is not None:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(_INFO["handle"], 'WINDOW')
        except (ValueError, RuntimeError):
            pass
        _INFO["handle"] = None
    for _tab, prop, _secs in SIDE_TABS:
        try:
            delattr(bpy.types.WindowManager, prop)
        except AttributeError:
            pass
    try:
        del bpy.types.Scene.wd_sel_info
    except AttributeError:
        pass
