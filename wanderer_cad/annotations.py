"""Wanderer CAD : étiquettes de matériaux et repères de niveau (plans d'exécution, issue #50).

Material Tag (mtag) : une ligne de repère dont le texte est lu dans le matériau de la face pointée (sa fiche Spec / Code,
ou son nom). Comme un MLEADER d'AutoCAD avec un champ : la fiche ou le matériau changent, l'étiquette suit.

Level Marker (level) : le symbole de niveau des façades et des coupes, avec un libellé libre (« Top of parapet ») et la
hauteur lue dans le modèle par rapport au niveau 0 du fichier. Comme les étiquettes d'élévation d'AutoCAD Architecture
ou les Spot Elevations de Revit. En plan (D), le symbole de niveau de sol.

Les deux sont des cotes de Wanderer : styles de cote, mises en page, PDF, DXF et Properties > Dimension."""

import json
import math

import bpy
from mathutils import Matrix, Vector
from . import view3d_safe as view3d_utils
from .core import plane_axes, scene_scale
from .drawing import find_window_region
from .base import DessinBase
from .settings import _op_plane, arrow_extra, build_cotation, dim_store_def, norm_cls, rebuild_dimension

TAG_FORMATS = ("Spec", "Code", "Material", "Code + Spec")
TAG_STATE = {"mode": 0}
LEVEL_STATE = {"mode": 0}


# --------------------------------------------------------------------------
# Fiches de matériaux
# --------------------------------------------------------------------------

def _spec_update(self, context):
    schedule_refresh("mtag")


_PAT_ITEMS = []


def pattern_items_none(self=None, context=None):
    """Motifs de hachure, précédés de « None » (liste gardée en mémoire : Blender exige des chaînes vivantes)."""
    from .hatch_patterns import pattern_items
    items = [("NONE", "None", "No pattern", 0, 0)]
    for it in pattern_items():
        k, n, d = it[0], it[1], it[2]
        icon = it[3] if len(it) > 3 else 0
        num = (it[4] if len(it) > 4 else len(items)) + 1
        items.append((k, n, d, icon, num))
    _PAT_ITEMS[:] = items
    return _PAT_ITEMS


class DESSIN_PG_matspec(bpy.types.PropertyGroup):
    code: bpy.props.StringProperty(name="Code", default="", update=_spec_update,
                                   description="Short key of the material on the drawings (M1, ST-01...), used by Material Tag")
    spec: bpy.props.StringProperty(name="Spec", default="", update=_spec_update,
                                   description="Specification written by Material Tag (e.g. Stone veneer, split face limestone)")
    # aspect en 2D (comme les motifs de surface et de coupe des matériaux de Revit)
    cut_pattern: bpy.props.EnumProperty(name="Cut pattern", items=pattern_items_none, default=0,
                                        description="Hatch drawn where this material is cut (Section)")
    cut_spacing: bpy.props.FloatProperty(name="Spacing", default=0.0, min=0.0, subtype='DISTANCE', unit='LENGTH',
                                         description="Size of one repeat of the pattern in the model: line spacing, brick course, aggregate tile "
                                                     "(0: automatic)")
    cut_angle: bpy.props.FloatProperty(name="Angle", default=0.0, subtype='ANGLE', description="Rotation of the cut pattern")
    surf_pattern: bpy.props.EnumProperty(name="Surface pattern", items=pattern_items_none, default=0,
                                         description="Pattern drawn on the faces of this material in elevations (Make 2D, sheets)")
    surf_spacing: bpy.props.FloatProperty(name="Spacing", default=0.0, min=0.0, subtype='DISTANCE', unit='LENGTH',
                                          description="Size of one repeat of the pattern in the model: line spacing, brick course, stone course "
                                                      "(0: automatic)")
    surf_angle: bpy.props.FloatProperty(name="Angle", default=0.0, subtype='ANGLE', description="Rotation of the surface pattern")
    use_fill: bpy.props.BoolProperty(name="Fill", default=False, description="Fill color under the pattern")
    fill_color: bpy.props.FloatVectorProperty(name="Fill color", subtype='COLOR', size=3, min=0.0, max=1.0,
                                              default=(0.85, 0.85, 0.85))


# préréglages : (motif de coupe, pas en m, angle en degrés, motif de surface, pas en m, angle, couleur ou None)
MAT2D_PRESETS = {
    'CONCRETE': ("Concrete", 'CONCRETE', 0.15, 0.0, 'NONE', 0.0, 0.0, (0.82, 0.82, 0.80)),
    'MASONRY': ("Masonry (brick)", 'HATCH1', 0.06, 0.0, 'BRICK', 0.075, 0.0, (0.80, 0.55, 0.45)),
    'STONE': ("Stone", 'HATCH2', 0.08, 0.0, 'ASHLAR', 0.30, 0.0, (0.84, 0.78, 0.62)),
    'WOOD': ("Wood", 'HATCH3', 0.04, 45.0, 'NONE', 0.0, 0.0, (0.80, 0.66, 0.46)),
    'INSULATION': ("Insulation", 'INSULATION', 0.10, 0.0, 'NONE', 0.0, 0.0, None),
    'GLASS': ("Glass", 'HATCH1', 0.02, 45.0, 'HATCH1', 0.25, 60.0, (0.72, 0.84, 0.90)),
    'METAL': ("Metal (steel)", 'HATCH3', 0.02, 0.0, 'NONE', 0.0, 0.0, (0.70, 0.72, 0.75)),
    'EARTH': ("Earth", 'EARTH', 0.15, 0.0, 'NONE', 0.0, 0.0, None),
    'GRAVEL': ("Gravel", 'GRAVEL', 0.10, 0.0, 'GRAVEL', 0.10, 0.0, None),
    'PLASTER': ("Plaster", 'SAND', 0.03, 0.0, 'NONE', 0.0, 0.0, None),
}


class DESSIN_OT_mat2d_preset(bpy.types.Operator):
    bl_idname = "dessin.mat2d_preset"
    bl_label = "2D Look Preset"
    bl_description = "Gives this material a ready-made look on the drawings: cut pattern, surface pattern and fill color"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    kind: bpy.props.EnumProperty(items=[(k, v[0], "") for k, v in MAT2D_PRESETS.items()])
    material: bpy.props.StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        mat = bpy.data.materials.get(self.material) if self.material else getattr(context, "material", None)
        if mat is None:
            return {'CANCELLED'}
        _n, cp, cs, ca, sp, ss, sa, col = MAT2D_PRESETS[self.kind]
        scale = context.scene.unit_settings.scale_length or 1.0
        w = mat.wd_spec
        valid = {it[0] for it in pattern_items_none()}
        w.cut_pattern = cp if cp in valid else 'NONE'
        w.cut_spacing = cs / scale
        w.cut_angle = math.radians(ca)
        w.surf_pattern = sp if sp in valid else 'NONE'
        w.surf_spacing = ss / scale
        w.surf_angle = math.radians(sa)
        w.use_fill = col is not None
        if col is not None:
            w.fill_color = col
        self.report({'INFO'}, f"{mat.name}: {MAT2D_PRESETS[self.kind][0]}")
        return {'FINISHED'}


class DESSIN_MT_mat2d_preset(bpy.types.Menu):
    bl_idname = "DESSIN_MT_mat2d_preset"
    bl_label = "2D Look"

    def draw(self, context):
        mat = getattr(context, "material", None)
        for k, v in MAT2D_PRESETS.items():
            op = self.layout.operator(DESSIN_OT_mat2d_preset.bl_idname, text=v[0])
            op.kind = k
            if mat is not None:
                op.material = mat.name


def draw_mat2d(layout, mat):
    """Fiche du matériau : texte des étiquettes et aspect sur les plans."""
    w = mat.wd_spec
    col = layout.column(align=True)
    col.prop(w, "code", text="Code")
    col.prop(w, "spec", text="Spec")
    box = layout.box()
    row = box.row(align=True)
    row.label(text="On drawings", icon='MOD_LINEART')
    row.context_pointer_set("material", mat)
    row.menu(DESSIN_MT_mat2d_preset.bl_idname, text="Preset", icon='PRESET')
    c = box.column(align=True)
    c.prop(w, "cut_pattern", text="Cut")
    if w.cut_pattern != 'NONE':
        r = c.row(align=True)
        r.prop(w, "cut_spacing")
        r.prop(w, "cut_angle")
    c.separator()
    c.prop(w, "surf_pattern", text="Surface")
    if w.surf_pattern != 'NONE':
        r = c.row(align=True)
        r.prop(w, "surf_spacing")
        r.prop(w, "surf_angle")
    c.separator()
    r = c.row(align=True)
    r.prop(w, "use_fill")
    sub = r.row(align=True)
    sub.enabled = w.use_fill
    sub.prop(w, "fill_color", text="")


# --------------------------------------------------------------------------
# Motifs de coupe (Section)
# --------------------------------------------------------------------------

def material_tris(obj, dg):
    """Triangles monde du maillage évalué, par matériau : {nom du matériau: (m,3,3)}."""
    import numpy as np
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    try:
        me.calc_loop_triangles()
        nv, nt = len(me.vertices), len(me.loop_triangles)
        if not nt:
            return {}
        V = np.empty(nv * 3, dtype=np.float64)
        me.vertices.foreach_get("co", V)
        T = np.empty(nt * 3, dtype=np.int32)
        me.loop_triangles.foreach_get("vertices", T)
        MI = np.empty(nt, dtype=np.int32)
        me.loop_triangles.foreach_get("material_index", MI)
    finally:
        ev.to_mesh_clear()
    V = V.reshape(-1, 3)
    M = np.array(obj.matrix_world, dtype=np.float64)
    V = V @ M[:3, :3].T + M[:3, 3]
    tris = V[T.reshape(-1, 3)]
    out = {}
    for mi in np.unique(MI):
        mat = None
        if 0 <= mi < len(obj.material_slots):
            mat = obj.material_slots[mi].material
        if mat is None or mat.wd_spec.cut_pattern == 'NONE':
            continue
        out.setdefault(mat.name, []).append(tris[MI == mi])
    return {k: np.concatenate(v) for k, v in out.items()}


# taille d'une répétition de chaque motif, en unités du motif (Spacing = cette taille dans le modèle)
PATTERN_REPEAT = {'CONCRETE': 10.0, 'EARTH': 5.2, 'GRAVEL': 10.0, 'SAND': 6.0, 'GRASS': 5.0, 'INSULATION': 3.0,
                  'ASHLAR': 6.0, 'HERRINGBONE': 2.83, 'HONEYCOMB': 3.0, 'DOTS': 1.41, 'CROSS': 3.0, 'WATER': 1.5}


def fill_material(col):
    """Matériau d'aplat d'une couleur (partagé entre les aplats de même couleur)."""
    r, g, b = (round(float(x), 3) for x in col)
    name = f"Fill {int(r * 255):02X}{int(g * 255):02X}{int(b * 255):02X}"
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
        mat.diffuse_color = (r, g, b, 1.0)
    return mat


def pattern_unit(key, spacing):
    """Unité du motif pour qu'une répétition mesure `spacing` dans le modèle (None : automatique)."""
    if not spacing or spacing <= 0.0:
        return None
    return spacing / PATTERN_REPEAT.get(key, 1.0)


SECTION_SKIPPED = []


def section_cut_hatches(context, objs, no, c_plane):
    """Hachures des matériaux coupés par le plan (point . no = c_plane) : une par matériau et par région fermée."""
    import numpy as np
    from .rhino_commands import _Slicer, _scene_extent
    from .hatch import HatchTooDense, create_hatch, hatch_loop_groups, hatch_regions
    dg = context.evaluated_depsgraph_get()
    made = []
    SECTION_SKIPPED.clear()
    for o in objs:
        if o.type != 'MESH':
            continue
        try:
            groups_by_mat = material_tris(o, dg)
        except (RuntimeError, AttributeError):
            continue
        for mname, T in groups_by_mat.items():
            mat = bpy.data.materials.get(mname)
            sl = _Slicer(context, [])
            sl.tris = [T]
            sl.size = _scene_extent([T])
            sl.set_normal(no)
            chains, _pts = sl.cut(c_plane)
            paths = [(np.asarray(C), closed) for C, closed in chains if closed]
            if not paths:
                continue
            groups, _sk = hatch_loop_groups(paths)
            w = mat.wd_spec
            unit = pattern_unit(w.cut_pattern, w.cut_spacing)
            for region in hatch_regions(groups):
                if w.use_fill:              # aplat de couleur sous le motif (poché)
                    try:
                        f = create_hatch(context, region, pattern='SOLID', scale=1.0, rot=0.0, unit=unit,
                                         name="Cut fill " + mname)
                        f.data.materials.append(fill_material(w.fill_color))
                        f.color = (*w.fill_color, 1.0)
                        f["wd_cut_of"] = o.name
                        f["wd_material"] = mname
                        made.append(f)
                    except (HatchTooDense, RuntimeError, ValueError):
                        pass
                h = None
                u_try = unit
                for _k in range(5):
                    try:
                        h = create_hatch(context, region, pattern=w.cut_pattern, scale=1.0, rot=w.cut_angle, unit=u_try,
                                         name="Cut " + mname)
                        break
                    except HatchTooDense:
                        # trop serré pour cette grande zone : motif 2 fois plus espacé (signalé par Section)
                        if u_try is None:
                            break
                        u_try *= 2.0
                if h is None:
                    SECTION_SKIPPED.append(mname)
                    continue
                if u_try != unit:
                    SECTION_SKIPPED.append(mname + " (spacing enlarged)")
                h["wd_cut_of"] = o.name
                h["wd_material"] = mname
                made.append(h)
    return made


def material_text(mat_name, fmt):
    """Texte d'une étiquette : fiche du matériau selon le format (sans fiche : le nom du matériau)."""
    mat = bpy.data.materials.get(mat_name) if mat_name else None
    if mat is None:
        return "?" if not mat_name else mat_name
    try:
        code, spec = mat.wd_spec.code.strip(), mat.wd_spec.spec.strip()
    except AttributeError:
        code, spec = "", ""
    name = mat.name
    if fmt == 1:
        return code or name
    if fmt == 2:
        return name
    if fmt == 3:
        body = spec or name
        return f"{code}  {body}" if code else body
    return spec or name


# --------------------------------------------------------------------------
# Ce qui est sous la souris : objet, matériau de la face, point
# --------------------------------------------------------------------------

def _face_material(obj, dg, index):
    try:
        if obj.type == 'MESH':
            me = obj.evaluated_get(dg).data
            if 0 <= index < len(me.polygons):
                mi = me.polygons[index].material_index
                if mi < len(obj.material_slots) and obj.material_slots[mi].material is not None:
                    return obj.material_slots[mi].material.name
        if obj.active_material is not None:
            return obj.active_material.name
        for s in obj.material_slots:
            if s.material is not None:
                return s.material.name
    except (AttributeError, ReferenceError, RuntimeError, IndexError):
        pass
    return ""


def hit_model(context, region, rv3d, mx, my):
    """(objet, matériau, point monde) sous la souris dans une vue du modèle, ou None."""
    from .selection import ray_cast_opaque
    try:
        ro = view3d_utils.region_2d_to_origin_3d(region, rv3d, (mx, my))
        rv = view3d_utils.region_2d_to_vector_3d(region, rv3d, (mx, my))
        ok, loc, _n, idx, obj, _m = ray_cast_opaque(context, ro, rv, True)
    except (RuntimeError, TypeError, ValueError, AttributeError):
        return None
    if not ok or obj is None:
        return None
    if "dessin_dim" in obj.keys() or obj.get("dessin_cotation_texte"):
        return None
    return obj, _face_material(obj, context.evaluated_depsgraph_get(), idx), Vector(loc)


def hit_layout(scene, paper_pt):
    """Mise en page : (objet du modèle, matériau, point du modèle) vu à travers le détail sous ce point du papier."""
    from .layout import detail_at, detail_map, detail_model, detail_quat, _map_uv
    det = detail_at(scene, paper_pt.x, paper_pt.y)
    if det is None:
        return None
    mp = detail_map(det)
    model = detail_model(det)
    if mp is None or model is None:
        return None
    u, v = _map_uv(mp, (paper_pt.x, paper_pt.y))
    q = detail_quat(det.dessin_detail)
    right, up, look = q @ Vector((1, 0, 0)), q @ Vector((0, 1, 0)), q @ Vector((0, 0, -1))
    try:
        dg = model.view_layers[0].depsgraph
        far = 1.0e5
        origin = right * u + up * v - look * far
        ok, loc, _n, idx, obj, _m = model.ray_cast(dg, origin, look)
    except (RuntimeError, AttributeError, IndexError, TypeError):
        return None
    if not ok or obj is None:
        return None
    return obj, _face_material(obj, dg, idx), Vector(loc), det.name


def model_scene(scene):
    try:
        from .layout import is_layout, model_of
        if is_layout(scene):
            return model_of(scene) or scene
    except ImportError:
        pass
    return scene


def level_datum(scene):
    try:
        return float(model_scene(scene).wd_level_datum)
    except (AttributeError, ReferenceError):
        return 0.0


# --------------------------------------------------------------------------
# Outils
# --------------------------------------------------------------------------

class _AnnotBase(DessinBase):
    PLANAR = False
    LOCK_OK = False
    NEEDED = 2

    from .dimensions import DESSIN_OT_cotation as _C
    unit_for_text = _C.unit_for_text
    text_for = _C.text_for
    text_height = _C.text_height
    screen_right = _C.screen_right
    del _C

    def lock_allowed(self):
        return False

    def invoke(self, context, event):
        self._mouse = None
        self._region = None
        self.wd = None
        self.dim_label = None
        return super().invoke(context, event)

    def update_cursor(self, context, event):
        region = find_window_region(self.area, event.mouse_x, event.mouse_y)
        if region is not None:
            self._mouse = (event.mouse_x - region.x, event.mouse_y - region.y)
            self._region = region
        return super().update_cursor(context, event)

    def pick(self, context):
        """Ce qui est sous la souris au premier clic : (objet, matériau, point, détail ou None)."""
        sc = context.scene
        try:
            from .layout import is_layout
            in_layout = is_layout(sc)
        except ImportError:
            in_layout = False
        if in_layout:
            got = hit_layout(sc, self.cur)
            return got
        if self._region is None or self._mouse is None:
            return None
        got = hit_model(context, self._region, self._region.data, *self._mouse)
        return None if got is None else (*got, None)

    def frame(self, at):
        nrm = _op_plane(self)[2]
        right, towards = self.screen_right()
        te = right - nrm * right.dot(nrm)
        if te.length < 1e-6:
            te = plane_axes(self.axis)[0].copy()
        te = te.normalized()
        sign = 1.0 if nrm.dot(towards) >= 0 else -1.0
        Z = nrm * sign
        Y = Z.cross(te)
        return te, Y, Z, nrm

    def build(self, context, spec):
        if spec[0] == 'dim':
            return build_cotation(context, spec[1])
        return super().build(context, spec)

    def finish_shape(self, context):
        _, _, _, spec = self.compute()
        if spec is None:
            return
        obj = build_cotation(context, spec[1])
        if obj is not None:
            dim_store_def(obj, self, spec)
            obj["wd_annot"] = self.KIND
            watch_reset()                    # le nouvel objet visé est suivi tout de suite
        self.after_create(context)

    def after_create(self, context):
        self.dim_label = None
        self.reset_state()
        self.wd = None
        self.refresh(context)

    def cleanup(self, context):
        self.dim_label = None
        super().cleanup(context)


class DESSIN_OT_mtag(_AnnotBase):
    bl_idname = "dessin.mtag"
    bl_label = "Material Tag"
    bl_description = ("Like MLEADER with a field: click a face, then where the text goes. The text is read from the material "
                      "of that face (its Spec / Code in Properties, or its name) and follows it. D: Spec / Code / Material / Code + Spec")

    TITLE = "Material Tag"
    KIND = "mtag"
    HAS_MODE = True
    MODES = TAG_FORMATS

    @property
    def mode(self):
        return TAG_STATE["mode"]

    @mode.setter
    def mode(self, val):
        TAG_STATE["mode"] = int(val) % len(TAG_FORMATS)

    def prompt(self):
        if not self.points:
            return f"click the face to tag   [D: {TAG_FORMATS[self.mode]}]"
        return f"where the text goes   [D: {TAG_FORMATS[self.mode]}]   (click: create, stays active)"

    def click(self, context):
        if self.cur is None:
            return
        if not self.points:
            got = self.pick(context)
            if got is None:
                self.report({'INFO'}, "Material Tag: click on an object")
                return
            obj, mat, loc, det = got
            self.wd = {"obj": obj.name, "uid": _uid(obj), "mat": mat, "local": list(obj.matrix_world.inverted() @ loc)}
            if det:
                self.ldet = det
            self.points.append(self.cur.copy())
            self.refresh(context)
            return
        if (self.cur - self.points[0]).length < 1e-9:
            return
        self.finish_shape(context)

    def compute(self):
        self.dim_label = None
        if not self.points or self.cur is None:
            return [], [], "", None
        st = bpy.context.scene.dessin
        tip, anchor = self.points[0], self.cur
        d = anchor - tip
        if d.length < 1e-9:
            return [], [], "", None
        te, Y, Z, nrm = self.frame(anchor)
        h = self.text_height(anchor, te)
        wd = self.wd or {}
        text = material_text(wd.get("mat", ""), int(wd.get("fmt", self.mode)))
        if self.wd is not None:
            self.wd["fmt"] = int(wd.get("fmt", self.mode))
        arrow = st.fleche_taille * h
        inward = d.normalized()
        side = nrm.cross(inward)
        right_side = d.dot(te) >= 0
        sgn = 1.0 if right_side else -1.0
        landing = anchor + te * (sgn * 1.2 * h)            # palier horizontal sous le texte, comme un MLEADER
        segs = [(tip, anchor), (anchor, landing)]
        extra = arrow_extra(st.fleche_style, tip, inward, side, arrow)
        if extra is not None:
            segs.extend(extra)
        elif st.fleche_style == 'TRAIT':
            dd = (inward + side).normalized() * (arrow * 0.5)
            segs.append((tip - dd, tip + dd))
        else:
            back = tip + inward * arrow
            segs.append((tip, back + side * (arrow * 0.3)))
            segs.append((tip, back - side * (arrow * 0.3)))
        loc = landing + te * (sgn * 0.4 * h)
        halign = 'LEFT' if right_side else 'RIGHT'
        self.dim_label = (loc, text)
        spec = ("dim", {"segments": segs, "text": text, "length": 0.0, "height": h, "halign": halign, "valign": 'CENTER',
                        "frame": (te, Y, Z, loc), "thickness": 0.05 * h * st.epaisseur_trait, "name": "Material Tag " + text[:24]})
        return [], [list(x) for x in segs], text, spec


class DESSIN_OT_level(_AnnotBase):
    bl_idname = "dessin.level"
    bl_label = "Level Marker"
    bl_description = ("Level marker for elevations and sections: click a point, then the side and length of the line. Shows a "
                      "label (Properties > Dimension) and the height above level 0 of the file, which follows the model. "
                      "D: elevation / plan symbol")

    TITLE = "Level Marker"
    KIND = "level"
    HAS_MODE = True
    MODES = ("Elevation", "Plan")

    @property
    def mode(self):
        return LEVEL_STATE["mode"]

    @mode.setter
    def mode(self, val):
        LEVEL_STATE["mode"] = int(val) % 2

    def prompt(self):
        if not self.points:
            return f"point whose level to show   [D: {self.MODES[self.mode]}]"
        return f"side and length of the marker   [D: {self.MODES[self.mode]}]   (click: create, stays active)"

    def click(self, context):
        if self.cur is None:
            return
        if not self.points:
            got = self.pick(context)
            z_model = None
            wd = {"label": "", "obj": "", "local": None}
            if got is not None:
                obj, _mat, loc, det = got
                wd["obj"], wd["local"], wd["uid"] = obj.name, list(obj.matrix_world.inverted() @ loc), _uid(obj)
                z_model = loc.z
                if det:
                    self.ldet = det
            try:
                from .layout import is_layout
                in_layout = is_layout(context.scene)
            except ImportError:
                in_layout = False
            if not in_layout:
                z_model = self.cur.z                     # le point accroché fait foi (l'objet sert au lien)
                if wd["obj"]:
                    o = bpy.data.objects.get(wd["obj"])
                    wd["local"] = list(o.matrix_world.inverted() @ self.cur)
            elif z_model is None:
                z_model = self.layout_z(context)
                if z_model is None:
                    self.report({'INFO'}, "Level Marker: click inside a viewport of the sheet")
                    return
            wd["z"] = float(z_model)
            if wd["obj"]:
                # sur le dessus (ou le dessous) de l'objet tel qu'il est calculé : le repère suit ce dessus, même quand
                # une hauteur réglée par un modificateur (History) change
                o = bpy.data.objects.get(wd["obj"])
                zr = eval_z_range(o)
                if zr is not None:
                    tol = max(1e-4, 1e-6 * (zr[1] - zr[0]))
                    if abs(z_model - zr[1]) <= tol:
                        wd["anchor"] = "top"
                    elif abs(z_model - zr[0]) <= tol:
                        wd["anchor"] = "bottom"
            self.wd = wd
            self.points.append(self.cur.copy())
            self.refresh(context)
            return
        if (self.cur - self.points[0]).length < 1e-9:
            return
        self.finish_shape(context)

    def layout_z(self, context):
        """Mise en page, sans objet sous le point : hauteur lue dans une façade (l'axe vertical de la vue est Z)."""
        from .layout import detail_at, detail_map, detail_quat, _map_uv
        det = detail_at(context.scene, self.cur.x, self.cur.y)
        if det is None:
            return None
        mp = detail_map(det)
        if mp is None:
            return None
        q = detail_quat(det.dessin_detail)
        up = q @ Vector((0, 1, 0))
        if abs(up.z) < 0.999:
            return None
        self.ldet = det.name
        return _map_uv(mp, (self.cur.x, self.cur.y))[1] * (1.0 if up.z > 0 else -1.0)

    def value_text(self, z):
        # z est une hauteur du modèle (même posé sur une mise en page : lue à travers le détail), en unités du modèle :
        # pas de facteur d'échelle du détail ici (diviser par 1:50 donnait +0.08 pour +4.00)
        val = z - level_datum(bpy.context.scene)
        sc = model_scene(bpy.context.scene)
        try:
            from .core import scene_imperial
            imperial = scene_imperial(sc)
        except ImportError:
            imperial = False
        if imperial:
            # pieds et pouces dans une scène impériale, quelle que soit l'unité choisie pour les cotes
            from .units_text import denom_for_precision, format_imperial
            scale = scene_scale(sc)
            cu = getattr(bpy.context.scene.dessin, "unite_cote", "SCENE")
            if cu in ('INCHES', 'FEET'):
                unit = cu                                    # l'unité choisie pour les cotes (pieds ou pouces)
            else:
                unit = 'INCHES' if getattr(sc.unit_settings, "length_unit", "") == 'INCHES' else 'FEET'
            txt = format_imperial(abs(val) * scale, unit, denom_for_precision(bpy.context.scene.dessin.decimales))
        else:
            # niveaux toujours en mètres, deux décimales (+2.50, comme les cotes NGF), quelle que soit l'unité des cotes
            scale = scene_scale(sc)
            from .units_text import fixed
            # au mm près (3 décimales) dans une scène en millimètres (mobilier), au cm près sinon (+2.50)
            nd = 3 if getattr(sc.unit_settings, "length_unit", "") == 'MILLIMETERS' else 2
            txt = fixed(abs(val) * scale, nd)
        if abs(val) < 1e-9 or not any(c in "123456789" for c in txt):
            return "±" + txt                    # (arrondi à zéro : ±0.00, ±0' - 0", pas +0' - 0")
        return ("+" if val > 0 else "-") + txt

    def compute(self):
        self.dim_label = None
        if not self.points or self.cur is None:
            return [], [], "", None
        st = bpy.context.scene.dessin
        P, E = self.points[0], self.cur
        te, Y, Z, nrm = self.frame(P)
        h = self.text_height(P, te)
        wd = self.wd or {}
        value = self.value_text(float(wd.get("z", P.z)))
        label = (wd.get("label") or "").strip()
        body = f"{label}\n{value}" if label else value
        s = 1.1 * h
        thickness = 0.05 * h * st.epaisseur_trait
        if self.mode == 1 or int(wd.get("plan", 0)):
            # en plan : cercle à croix sur le point, texte à côté
            r = s * 0.5
            up = Y
            pts = [P + (te * math.cos(t) + up * math.sin(t)) * r for t in [math.tau * i / 24 for i in range(25)]]
            segs = list(zip(pts[:-1], pts[1:])) + [(P - te * r, P + te * r), (P - up * r, P + up * r)]
            d = E - P
            right_side = d.dot(te) >= 0
            sgn = 1.0 if right_side else -1.0
            if d.length > 2 * r:
                segs.append((P + d.normalized() * r, E))
            loc = E + te * (sgn * 0.4 * h)
            if self.wd is not None:
                self.wd["plan"] = 1
            spec = ("dim", {"segments": segs, "text": body, "length": 0.0, "height": h,
                            "halign": 'LEFT' if right_side else 'RIGHT', "valign": 'CENTER',
                            "frame": (te, Y, Z, loc), "thickness": thickness, "name": f"Level ({value})"})
            self.dim_label = (loc, body)
            return [], [list(x) for x in segs], value, spec
        # façade / coupe : trait horizontal, triangle pointe en bas sur le trait, libellé et valeur au-dessus
        L = (E - P).dot(te)
        sgn = 1.0 if L >= 0 else -1.0
        L = max(abs(L), 3.0 * s)
        end = P + te * (sgn * L)
        gap = min(st.decalage * h, L * 0.2)
        tip = end
        A = tip + Y * (s * 0.9) - te * (s * 0.5)
        B = tip + Y * (s * 0.9) + te * (s * 0.5)
        segs = [(P + te * (sgn * gap), end + te * (sgn * s * 0.6)), (tip, A), (A, B), (B, tip)]
        loc = end + te * (sgn * s * 0.8) + Y * (0.2 * h)
        if self.wd is not None:
            self.wd["plan"] = 0
        spec = ("dim", {"segments": segs, "text": body, "length": 0.0, "height": h,
                        "halign": 'LEFT' if sgn > 0 else 'RIGHT', "valign": 'BOTTOM',
                        "frame": (te, Y, Z, loc), "thickness": thickness, "name": f"Level ({value})"})
        self.dim_label = (loc, body)
        return [], [list(x) for x in segs], value, spec


# --------------------------------------------------------------------------
# Mise à jour : la fiche, le matériau, la hauteur ou l'objet changent
# --------------------------------------------------------------------------

def _annot_data(o):
    try:
        data = json.loads(o["dessin_dim"])
    except (KeyError, ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    data["cls"] = norm_cls(data.get("cls"))          # (repères posés par la .131 : « DESSIN_OT_level »)
    return data if data["cls"] in ("dessin.mtag", "dessin.level") else None


def _uid(obj):
    from .param_shapes import obj_uid
    return obj_uid(obj)


def _target(wd):
    """Objet visé par une étiquette ou un repère (retrouvé par son identifiant s'il a été renommé), ou None."""
    if not wd.get("obj"):
        return None
    from .param_shapes import ref_object
    o = ref_object(wd["obj"], wd.get("uid", ""))
    if o is not None:
        wd["obj"] = o.name
    return o


def annotation_objects(kind=None):
    out = []
    for o in bpy.data.objects:
        if "dessin_dim" not in o.keys():
            continue
        data = _annot_data(o)
        if data is None or (kind and data["cls"] != "dessin." + kind):
            continue
        out.append(o)
    return out


def _scene_of(o):
    for sc in bpy.data.scenes:
        if o.name in sc.objects:
            return sc
    return None


def _current_text(o):
    for c in o.children:
        if c.type == 'FONT':
            return c.data.body
    return None


def refresh_annotations(kind=None, only_objects=None, materials=False):
    """Recalcule les étiquettes et les repères : texte (fiche, matériau de la face), hauteur, position de la pointe.
    En deux temps : toutes les lectures d'abord, sur un seul état évalué de la scène, puis les reconstructions (chaque
    reconstruction fait recalculer les relations de la scène par Blender : alterner les deux coûtait ~80 ms par
    étiquette, 8,8 s pour 100). Seules les annotations dont le texte change sont reconstruites ; celles dont l'objet visé a
    seulement bougé sont déplacées. materials : un matériau a changé (renommé…) : les étiquettes le relisent."""
    objs = annotation_objects(kind)
    if not objs:
        return 0
    win = bpy.context.window
    try:
        dg = bpy.context.evaluated_depsgraph_get()
    except (RuntimeError, AttributeError):
        dg = None
    scene_of = {}
    for sc in bpy.data.scenes:
        for ob in sc.objects:
            scene_of.setdefault(ob.name, sc)
    plan = []                                  # (nom, data, action, delta, scène)
    for o in objs:
        data = _annot_data(o)
        wd = data.get("wd") or {}
        src = _target(wd)
        is_tag = data["cls"] == "dessin.mtag"
        if only_objects is not None:
            mine = src is not None and src.name in only_objects
            if not mine and not (is_tag and materials and (wd.get("mat") not in bpy.data.materials)):
                continue
        changed = text_changed = False
        delta = None
        sc = scene_of.get(o.name)
        in_model = sc is not None and model_scene(sc) is sc
        if src is not None and wd.get("local") is not None:
            p = src.matrix_world @ Vector(wd["local"])
            if is_tag:
                # la face pointée a peut-être changé de matériau : on le relit au point mémorisé
                mat = _material_at(src, p, dg)
                if mat and mat != wd.get("mat"):
                    wd["mat"] = mat
                    changed = text_changed = True
            if data["cls"] == "dessin.level" and wd.get("anchor") in ("top", "bottom"):
                zr = eval_z_range(src, dg)
                if zr is not None:
                    p = Vector((p.x, p.y, zr[1] if wd["anchor"] == "top" else zr[0]))
            if data["cls"] == "dessin.level" and abs(p.z - float(wd.get("z", p.z))) > 1e-9:
                wd["z"] = float(p.z)
                changed = text_changed = True
            if in_model:
                old = Vector(data["points"][0])
                if (p - old).length > 1e-9:
                    delta = p - old
                    data["points"][0] = list(p)
                    data["cur"] = list(Vector(data["cur"]) + delta)
                    changed = True
            elif sc is not None and data.get("ldet"):
                # mise en page : la pointe suit le point du modèle tel que son détail le montre (un repère de niveau
                # restait à l'ancienne hauteur sur le papier, avec la nouvelle valeur)
                pp = _paper_point(sc, data, p)
                if pp is not None:
                    old = Vector(data["points"][0])
                    dlt = Vector((pp.x - old.x, pp.y - old.y, 0.0))
                    if dlt.length > 1e-4:
                        delta = dlt
                        data["points"][0] = list(old + dlt)
                        data["cur"] = list(Vector(data["cur"]) + dlt)
                        changed = True
        if kind is not None and not changed and is_tag and not data.get("txt"):
            # fiche d'un matériau modifiée : seules les étiquettes dont le texte change sont reconstruites
            fmt = int(wd.get("fmt", 0))
            if _current_text(o) == material_text(wd.get("mat", ""), fmt):
                continue
            text_changed = True
        if not changed and kind is None and only_objects is not None:
            continue
        data["wd"] = wd
        action = 'MOVE' if (kind is None and not text_changed and delta is not None and o.parent is None) else 'REBUILD'
        plan.append((o.name, data, action, delta, sc))
    n = 0
    for name, data, action, delta, sc in plan:
        o = bpy.data.objects.get(name)
        if o is None:
            continue
        o["dessin_dim"] = json.dumps(data)
        if action == 'MOVE':
            # l'objet visé a seulement bougé : l'annotation se déplace avec lui, sans être reconstruite (rapide)
            try:
                o.matrix_world = Matrix.Translation(delta) @ o.matrix_world
                n += 1
                continue
            except (RuntimeError, ReferenceError, AttributeError):
                pass
        try:
            if sc is not None and win is not None and win.scene is not sc:
                with bpy.context.temp_override(scene=sc):
                    rebuild_dimension(bpy.context, o)
            else:
                rebuild_dimension(bpy.context, o)
            n += 1
        except (RuntimeError, ReferenceError, KeyError, ValueError, TypeError):
            pass
    return n


def _paper_point(sc, data, p):
    """Mise en page : point du papier où le détail de l'annotation montre le point p du modèle (None : pas de détail,
    ou une perspective)."""
    try:
        import numpy as np
        from .layout import _dim_detail, _map_paper, detail_map, detail_projector
        det = _dim_detail(sc, data)
        mp = detail_map(det) if det is not None else None
        if mp is None:
            return None
        uv = detail_projector(det.dessin_detail).uv(np.array([tuple(p)], dtype=float))[0]
        return Vector(_map_paper(mp, (float(uv[0]), float(uv[1]))))
    except (ImportError, AttributeError, ReferenceError, TypeError, ValueError, IndexError):
        return None


def eval_z_range(obj, dg=None):
    """Hauteurs mini et maxi (monde) de l'objet tel qu'il est calculé (modificateurs compris), ou None."""
    if obj is None:
        return None
    try:
        dg = dg or bpy.context.evaluated_depsgraph_get()
        ev = obj.evaluated_get(dg)
        mw = obj.matrix_world
        zs = [(mw @ Vector(c)).z for c in ev.bound_box]
        return (min(zs), max(zs))
    except (AttributeError, ReferenceError, RuntimeError, TypeError):
        return None


def _material_at(obj, p_world, dg=None):
    """Matériau de la face la plus proche de ce point de l'objet."""
    try:
        dg = dg or bpy.context.evaluated_depsgraph_get()
        ev = obj.evaluated_get(dg)
        local = obj.matrix_world.inverted() @ p_world
        ok, _loc, _n, idx = ev.closest_point_on_mesh(local)
        if ok:
            return _face_material(obj, dg, idx)
    except (RuntimeError, AttributeError, TypeError):
        pass
    return ""


_WATCH = {"names": None, "pending": set(), "timer": False, "mats": False}


def _watched():
    names = _WATCH["names"]
    if names is not None:
        objs = bpy.data.objects
        if any(n not in objs for n in names):
            _WATCH["names"] = None       # un objet suivi a été renommé (ou supprimé) : la liste est refaite
    if _WATCH["names"] is None:
        s = set()
        has_tag = False
        for o in annotation_objects():
            data = _annot_data(o)
            has_tag = has_tag or data["cls"] == "dessin.mtag"
            wd = data.get("wd") or {}
            src = wd.get("obj")
            if src:
                o = _target(wd)          # (objet renommé : suivi sous son nouveau nom ; supprimé : plus suivi)
                if o is not None:
                    s.add(o.name)
        _WATCH["names"] = s
        _WATCH["mtag"] = has_tag
    return _WATCH["names"]


_BUSY_MODALS = {"DESSIN_OT_gumball", "DESSIN_OT_deplacer", "DESSIN_OT_rotation", "DESSIN_OT_rotation_tool",
                "DESSIN_OT_echelle", "DESSIN_OT_mirror", "DESSIN_OT_pushpull", "DESSIN_OT_copy_repeat"}


def _transform_running():
    """Un déplacement, une rotation… est en cours : on ne remplace pas d'objets sous ses pieds (plantage de Blender)."""
    try:
        for win in bpy.context.window_manager.windows:
            for op in win.modal_operators:
                idn = op.bl_idname
                if idn.startswith("TRANSFORM_OT") or idn in _BUSY_MODALS:
                    return True
    except (AttributeError, ReferenceError, RuntimeError):
        return False
    return False


def _has_mtags():
    _watched()
    return _WATCH.get("mtag", False)


def _flush():
    if _transform_running():
        return 0.3                         # on réessaie quand le geste est fini
    _WATCH["timer"] = False
    names = set(_WATCH["pending"])
    _WATCH["pending"].clear()
    mats, _WATCH["mats"] = _WATCH["mats"], False
    if names or mats:          # (un matériau renommé : les étiquettes relisent le matériau de leur face)
        try:
            refresh_annotations(only_objects=names, materials=mats)
        except (RuntimeError, ReferenceError):
            pass
    return None


@bpy.app.handlers.persistent
def annotations_depsgraph(scene, depsgraph):
    """Un objet visé par une étiquette ou un repère bouge ou change : ils suivent (un peu après, en une fois)."""
    try:
        watched = _watched()
        if not watched:
            return
        for u in depsgraph.updates:
            idb = u.id
            if isinstance(idb, bpy.types.Object) and idb.name in watched and (u.is_updated_transform or u.is_updated_geometry):
                _WATCH["pending"].add(idb.name)
            elif isinstance(idb, bpy.types.Material) and _has_mtags():
                _WATCH["mats"] = True
        if (_WATCH["pending"] or _WATCH["mats"]) and not _WATCH["timer"]:
            _WATCH["timer"] = True
            bpy.app.timers.register(_flush, first_interval=0.3)
    except (ReferenceError, AttributeError, RuntimeError):
        pass


@bpy.app.handlers.persistent
def annotations_load(_dummy=None):
    _WATCH["names"] = None


def watch_reset():
    _WATCH["names"] = None


def _datum_update(self, context):
    schedule_refresh("level")


_KINDS = {"pending": set()}


def _kinds_flush():
    if _transform_running():
        return 0.3
    kinds, _KINDS["pending"] = _KINDS["pending"], set()
    for k in kinds:
        try:
            refresh_annotations(kind=k)
        except (RuntimeError, ReferenceError):
            pass
    return None


def schedule_refresh(kind):
    """Depuis un champ de réglage : on reconstruit juste après (pas pendant que Blender met à jour ce champ)."""
    if not _KINDS["pending"]:
        bpy.app.timers.register(_kinds_flush, first_interval=0.05)
    _KINDS["pending"].add(kind)


CLASSES = (DESSIN_PG_matspec,)
OPS = (DESSIN_OT_mtag, DESSIN_OT_level, DESSIN_OT_mat2d_preset, DESSIN_MT_mat2d_preset)


def register_props():
    bpy.types.Material.wd_spec = bpy.props.PointerProperty(type=DESSIN_PG_matspec)
    bpy.types.Scene.wd_level_datum = bpy.props.FloatProperty(
        name="Level 0", default=0.0, subtype='DISTANCE', unit='LENGTH', update=_datum_update,
        description="Height of level 0 for the Level Markers (finished ground floor, for example)")
    if annotations_depsgraph not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(annotations_depsgraph)
    if annotations_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(annotations_load)
    from .param_shapes import dims_follow_depsgraph
    if dims_follow_depsgraph not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(dims_follow_depsgraph)


def unregister_props():
    from .param_shapes import dims_follow_depsgraph
    for h, lst in ((annotations_depsgraph, bpy.app.handlers.depsgraph_update_post), (annotations_load, bpy.app.handlers.load_post),
                   (dims_follow_depsgraph, bpy.app.handlers.depsgraph_update_post)):
        if h in lst:
            lst.remove(h)
    for owner, name in ((bpy.types.Material, "wd_spec"), (bpy.types.Scene, "wd_level_datum")):
        try:
            delattr(owner, name)
        except AttributeError:
            pass
