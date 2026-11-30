"""Wanderer CAD : Make2D."""

import bmesh
import bpy
import math
import numpy as np

from .trim import wire_paths
from .surfaces import ordered_selection


# --------------------------------------------------------------------------
# Make2D : dessin 2D (lignes visibles / cachées) des objets sélectionnés, selon une vue du plugin
# --------------------------------------------------------------------------

MAKE2D_LIMIT = 60000          # arêtes candidates maximum (au-delà : on prévient)


def named_view_rotation(scene, name):
    """Rotation (quaternion) d'une vue nommée du plugin : vue enregistrée, sinon vue de base."""
    entry = find_view(scene, name)
    if entry is not None:
        return Quaternion_(entry.rot)
    axis = dict(BASE_VIEWS).get(name)
    return _axis_quat(axis)


def make2d_view_items(self, context):
    scene = context.scene
    items = [(n, view_label(scene, n), "") for n, _a in BASE_VIEWS]
    items += [(v.name, v.name, "") for v in scene.dessin_views if not v.base]
    make2d_view_items.cache = items
    return items


make2d_view_items.cache = []


def mesh_world_data(obj, depsgraph):
    """(sommets monde [Vector], triangles, bmesh monde) d'un objet, d'après sa forme évaluée (modificateurs compris)."""
    ev = obj.evaluated_get(depsgraph)
    me = ev.to_mesh()
    bm = bmesh.new()
    bm.from_mesh(me)
    ev.to_mesh_clear()
    bm.transform(obj.matrix_world)
    bm.normal_update()
    return bm


def make2d_collect(objs, depsgraph):
    """Rassemble les maillages des objets : bmesh monde par objet + arbre BVH global (occultation)."""
    from mathutils.bvhtree import BVHTree
    bms, verts, tris = [], [], []
    for o in objs:
        try:
            bm = mesh_world_data(o, depsgraph)
        except (RuntimeError, AttributeError, TypeError):
            continue
        bms.append((o, bm))
        base = len(verts)
        verts.extend(v.co.copy() for v in bm.verts)
        for lt in bm.calc_loop_triangles():
            tris.append(tuple(base + l.vert.index for l in lt))
    bvh = BVHTree.FromPolygons(verts, tris, epsilon=0.0) if tris else None
    return bms, bvh, verts


def make2d_project(bms, bvh, quat, diag, tangent=False, hidden=False, sharp_deg=25.0, eye=None, focal=1.0):
    """Projette les arêtes caractéristiques selon la rotation `quat` (l'observateur regarde vers -Z de la vue).
    eye = None : projection parallèle. eye = point : perspective depuis ce point (comme la vue 3D), `focal` donne
    l'échelle du dessin (la distance de l'œil à la cible : ce qui est à cette distance garde sa taille).
    Retourne {objet: ([visibles], [cachés], [silhouettes visibles])}, segments ((u, v), (u, v))."""
    from mathutils import Vector
    right = quat @ Vector((1.0, 0.0, 0.0))
    up = quat @ Vector((0.0, 1.0, 0.0))
    look = quat @ Vector((0.0, 0.0, -1.0))
    toward = -look                          # vers l'observateur (projection parallèle)
    eps = max(diag * 1e-5, 1e-9)
    far = diag * 4.0 + 1.0
    sharp = math.radians(sharp_deg)
    tan_min = math.radians(1.0)
    persp = eye is not None
    near = max(diag * 1e-4, 1e-6)

    def visible(p):
        if bvh is None:
            return True
        if persp:
            d = eye - p
            L = d.length
            if L <= eps * 2:
                return True
            d /= L
            return bvh.ray_cast(p + d * eps, d, L - eps * 2)[0] is None
        return bvh.ray_cast(p + toward * eps, toward, far)[0] is None

    def depth(p):
        return (p - eye).dot(look)

    def uv(p):
        if persp:
            q = p - eye
            z = max(q.dot(look), near)
            return (q.dot(right) * focal / z, q.dot(up) * focal / z)
        return (p.dot(right), p.dot(up))

    def front(f):
        if persp:
            return f.normal.dot(f.calc_center_median() - eye) < 0.0
        return f.normal.dot(look) < 0.0

    out = {}
    for obj, bm in bms:
        vis_segs, hid_segs, sil_segs = [], [], []
        fr = {f.index: front(f) for f in bm.faces}
        for e in bm.edges:
            faces = e.link_faces
            nf = len(faces)
            keep = sil = False
            if nf != 2:
                keep = True                                  # bord, arête libre ou non-variété
                sil = nf == 1                                # contour d'une surface ouverte
            else:
                f0, f1 = faces
                if fr[f0.index] != fr[f1.index]:
                    keep = sil = True                        # silhouette
                else:
                    ang = e.calc_face_angle(0.0)
                    if ang >= sharp or not e.smooth:
                        keep = True                          # arête vive
                    elif tangent and ang >= tan_min:
                        keep = True                          # arête tangente (surfaces lisses)
            if not keep:
                continue
            a, b = e.verts[0].co.copy(), e.verts[1].co.copy()
            if persp:                                        # ce qui est derrière l'œil n'est pas dessiné
                da, db = depth(a), depth(b)
                if da < near and db < near:
                    continue
                if da < near:
                    a = a.lerp(b, (near - da) / (db - da))
                elif db < near:
                    b = b.lerp(a, (near - db) / (da - db))
            ua, ub = uv(a), uv(b)
            l2d = math.hypot(ub[0] - ua[0], ub[1] - ua[1])
            if l2d < diag * 1e-7:
                continue                                     # arête dans l'axe de la vue
            n = max(2, min(40, int(l2d / (diag * 0.02)) + 2))
            ts = [i / (n - 1) for i in range(n)]
            vs = [visible(a.lerp(b, t)) for t in ts]
            # frontières de visibilité par dichotomie
            cuts = [0.0]
            states = [vs[0]]
            for i in range(n - 1):
                if vs[i] != vs[i + 1]:
                    lo, hi = ts[i], ts[i + 1]
                    s_lo = vs[i]
                    for _k in range(14):
                        mid = (lo + hi) * 0.5
                        if visible(a.lerp(b, mid)) == s_lo:
                            lo = mid
                        else:
                            hi = mid
                    cuts.append((lo + hi) * 0.5)
                    states.append(vs[i + 1])
            cuts.append(1.0)
            for k, state in enumerate(states):
                t0, t1 = cuts[k], cuts[k + 1]
                if t1 - t0 <= 1e-9:
                    continue
                seg = (uv(a.lerp(b, t0)), uv(a.lerp(b, t1)))
                if state:
                    (sil_segs if sil else vis_segs).append(seg)
                elif hidden:
                    hid_segs.append(seg)
        out[obj] = (vis_segs, hid_segs, sil_segs)
    return out


def merge_segments(segs, tol):
    """Chaîne les segments 2D en polylignes : [(points [(u, v)], fermé)]."""
    index, pts, edges, seen = {}, [], [], set()
    for a, b in segs:
        ids = []
        for p in (a, b):
            key = (round(p[0] / tol), round(p[1] / tol))
            if key not in index:
                index[key] = len(pts)
                pts.append(p)
            ids.append(index[key])
        if ids[0] == ids[1]:
            continue
        k = (min(ids), max(ids))
        if k in seen:
            continue
        seen.add(k)
        edges.append((ids[0], ids[1]))
    paths = []
    for path, closed in wire_paths(len(pts), edges):
        P = [pts[i] for i in path]
        if closed and len(P) > 1 and abs(P[0][0] - P[-1][0]) + abs(P[0][1] - P[-1][1]) <= tol * 2:
            P = P[:-1]
        if len(P) >= 2:
            paths.append((P, bool(closed) and len(P) >= 3))
    return paths


def bbox_2d(segs):
    xs = [p[0] for s in segs for p in s]
    ys = [p[1] for s in segs for p in s]
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def new_poly_curve(name, paths, place):
    """Courbe à plusieurs splines POLY. place(u, v) -> (x, y, z) monde."""
    cu = bpy.data.curves.new(name, 'CURVE')
    cu.dimensions = '3D'
    for P, closed in paths:
        sp = cu.splines.new('POLY')
        sp.points.add(len(P) - 1)
        for pt, (u, v) in zip(sp.points, P):
            x, y, z = place(u, v)
            pt.co = (x, y, z, 1.0)
        sp.use_cyclic_u = closed
    return cu


def output_collection(context, name):
    name = name.strip() or "Make2D"
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        context.scene.collection.children.link(col)
    elif col.name not in context.scene.collection.children_recursive and col not in context.scene.collection.children_recursive:
        try:
            context.scene.collection.children.link(col)
        except RuntimeError:
            pass
    return col


# Sous-calques du résultat, comme le Make2D de Rhino : (suffixe, épaisseur d'impression, type de ligne, couleur ou None)
MAKE2D_LAYERS = (
    ('VISIBLE', "Visible", 'W025', 'CONTINUOUS', None),
    ('SILHOUETTE', "Silhouette", 'W050', 'CONTINUOUS', None),
    ('HIDDEN', "Hidden", 'W018', 'HIDDEN', (0.55, 0.55, 0.58)),
)


def make2d_sublayer(parent, kind):
    """Sous-calque « <parent> Visible / Silhouette / Hidden » ; réglé à sa création seulement (vos changements restent)."""
    _k, suffix, width, lt, color = next(x for x in MAKE2D_LAYERS if x[0] == kind)
    name = f"{parent.name} {suffix}"
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        pg = getattr(col, "dessin_layer", None)
        if pg is not None:
            try:
                pg.print_width = width
                pg.linetype = lt
                if color is not None:
                    pg.color = color
                    pg.use_color = True
            except (TypeError, AttributeError):
                pass
    if col.name not in parent.children:
        try:
            parent.children.link(col)
        except RuntimeError:
            pass
    return col


class DESSIN_OT_make2d(bpy.types.Operator):
    bl_idname = "dessin.make2d"
    bl_label = "Make 2D"
    bl_description = ("Creates a 2D drawing (visible and hidden lines) of the selected objects as seen from one of the named views, "
                      "or as a third / first angle projection")
    bl_options = {'REGISTER', 'UNDO'}

    view: bpy.props.EnumProperty(name="View", items=make2d_view_items)
    projection: bpy.props.EnumProperty(
        name="Projection", default='VIEW',
        items=(('VIEW', "View", "Parallel projection seen from the chosen view"),
               ('PERSP', "Perspective (current view)", "The current view as you see it, with its perspective"),
               ('THIRD', "Third angle projection", "Front, with Top above and Right on the right"),
               ('FIRST', "First angle projection", "Front, with Top below and Right on the left")))
    eye: bpy.props.FloatVectorProperty(size=3, options={'HIDDEN', 'SKIP_SAVE'})
    eye_rot: bpy.props.FloatVectorProperty(size=4, default=(1.0, 0.0, 0.0, 0.0), options={'HIDDEN', 'SKIP_SAVE'})
    has_eye: bpy.props.BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})
    sublayers: bpy.props.BoolProperty(
        name="Sublayers", default=True,
        description="Puts the result on sublayers Visible, Silhouette (thicker) and Hidden (dashed), with their own "
                    "print widths, like Make2D in Rhino")
    tangent_edges: bpy.props.BoolProperty(
        name="Tangent edges", default=False,
        description="Also draws the edges between smooth surfaces (can add many lines on finely tessellated meshes)")
    hidden_lines: bpy.props.BoolProperty(name="Hidden lines", default=False,
                                         description="Also creates the hidden lines (sublayer Hidden, dashed)")
    viewport_rect: bpy.props.BoolProperty(name="Viewport rectangle", default=False,
                                          description="Adds a rectangle around each drawing")
    group_output: bpy.props.BoolProperty(name="Group output", default=False,
                                         description="Parents the results of each view to an Empty so they move together")
    place_beside: bpy.props.BoolProperty(name="Place beside the objects", default=True,
                                         description="Puts the drawing flat on the ground (XY), to the right of the objects. Off: at the world origin")
    sharp_angle: bpy.props.FloatProperty(name="Sharp edge angle", default=math.radians(25.0), min=0.0, max=math.pi,
                                         subtype='ANGLE', description="Edges between faces that make a larger angle are drawn")
    collection_name: bpy.props.StringProperty(name="Collection name", default="Make2D")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and context.area is not None and context.area.type == 'VIEW_3D'

    def invoke(self, context, event):
        objs = ordered_selection(context)
        if not objs:
            self.report({'INFO'}, "Click the objects, then Enter")
            return {'CANCELLED'}
        names = [i[0] for i in make2d_view_items(self, context)]
        cur = current_view_name(context)
        self.view = cur if cur in names else "Top"
        self.capture_eye(context)
        rv = context.region_data
        if rv is not None and rv.is_perspective and self.projection == 'VIEW':
            self.projection = 'PERSP'             # vue en perspective : on la garde telle qu'on la voit
        return context.window_manager.invoke_props_dialog(self, width=340)

    def capture_eye(self, context):
        """Œil et orientation de la vue 3D courante (pour la perspective)."""
        rv = context.region_data
        if rv is None:
            return
        try:
            m = rv.view_matrix.inverted()
            self.eye = m.translation
            self.eye_rot = m.to_quaternion()
            self.has_eye = True
        except (AttributeError, ValueError):
            pass

    def draw(self, context):
        layout = self.layout
        layout.label(text="View")
        r = layout.row()
        r.enabled = self.projection == 'VIEW'
        r.prop(self, "view", text="")
        layout.label(text="Projection")
        col = layout.column(align=True)
        col.prop(self, "projection", expand=True)
        layout.label(text="Options")
        col = layout.column(align=True)
        col.prop(self, "tangent_edges")
        col.prop(self, "hidden_lines")
        col.prop(self, "viewport_rect")
        col.prop(self, "sublayers")
        col.prop(self, "group_output")
        col.prop(self, "place_beside")
        col.prop(self, "sharp_angle")
        layout.label(text="Collection name")
        layout.prop(self, "collection_name", text="")
        if self.projection in {'THIRD', 'FIRST'}:
            layout.label(text="Top / Front / Right are used (the view above is ignored)", icon='INFO')
        elif self.projection == 'PERSP':
            layout.label(text="The current view, with its perspective", icon='INFO')

    def execute(self, context):
        scene = context.scene
        objs = ordered_selection(context)
        if not objs:
            self.report({'INFO'}, "Select objects first")
            return {'CANCELLED'}
        depsgraph = context.evaluated_depsgraph_get() if hasattr(context, "evaluated_depsgraph_get") else bpy.context.evaluated_depsgraph_get()
        bms, bvh, verts = make2d_collect(objs, depsgraph)
        try:
            if not bms or not verts:
                self.report({'WARNING'}, "No geometry to project")
                return {'CANCELLED'}
            P = np.array([tuple(v) for v in verts])
            lo, hi = P.min(axis=0), P.max(axis=0)
            diag = float(np.linalg.norm(hi - lo)) or 1.0
            if sum(len(bm.edges) for _o, bm in bms) > MAKE2D_LIMIT:
                self.report({'WARNING'}, "Very heavy model: Make 2D may take a while")
            eye, focal = None, 1.0
            if self.projection == 'PERSP':
                from mathutils import Quaternion, Vector
                if not self.has_eye:
                    self.capture_eye(context)
                if not self.has_eye:
                    self.report({'WARNING'}, "Perspective: run Make 2D from a 3D view")
                    return {'CANCELLED'}
                eye = Vector(self.eye)
                quat = Quaternion(self.eye_rot)
                ctr = Vector(((lo + hi) / 2.0).tolist())
                focal = max((ctr - eye).dot(quat @ Vector((0.0, 0.0, -1.0))), diag * 0.05)
                views = [("Perspective", quat)]
            elif self.projection == 'VIEW':
                views = [(self.view, named_view_rotation(scene, self.view))]
            else:
                views = [(n, _axis_quat(a)) for n, a in (("Front", 'FRONT'), ("Top", 'TOP'), ("Right", 'RIGHT'))]
            results = {}
            for vname, quat in views:
                res = make2d_project(bms, bvh, quat, diag, self.tangent_edges, self.hidden_lines, self.sharp_angle,
                                     eye=eye, focal=focal)
                allsegs = [s for vis, hid, sil in res.values() for s in vis + hid + sil]
                results[vname] = (res, bbox_2d(allsegs))
        finally:
            for _o, bm in bms:
                bm.free()
        if all(b is None for _r, b in results.values()):
            self.report({'WARNING'}, "Nothing to draw in this view")
            return {'CANCELLED'}
        gap = diag * 0.1
        offsets = self.layout_offsets(results, lo, hi, gap)
        col = output_collection(context, self.collection_name)
        made = []
        for vname, (res, bb) in results.items():
            if bb is None:
                continue
            ox, oy = offsets[vname]
            place = (lambda ox, oy: (lambda u, v: (u + ox, v + oy, 0.0)))(ox, oy)
            tol = max(diag * 1e-6, 1e-9)
            label = view_label(scene, vname) if vname in dict(BASE_VIEWS) or find_view(scene, vname) else vname
            parent = None
            if self.group_output:
                parent = bpy.data.objects.new(f"Make2D {label}", None)
                parent.empty_display_type = 'PLAIN_AXES'
                parent.empty_display_size = diag * 0.02
                col.objects.link(parent)
                made.append(parent)
            for obj, (vis, hid, sil) in res.items():
                if self.sublayers:
                    parts = (('VISIBLE', label, vis), ('SILHOUETTE', f"{label} silhouette", sil),
                             ('HIDDEN', f"{label} hidden", hid))
                else:
                    parts = (('VISIBLE', label, vis + sil), ('HIDDEN', f"{label} hidden", hid))
                for kind, suffix, segs in parts:
                    paths = merge_segments(segs, tol)
                    if not paths:
                        continue
                    cu = new_poly_curve(f"{obj.name} {suffix}", paths, place)
                    o = bpy.data.objects.new(cu.name, cu)
                    dest = make2d_sublayer(col, kind) if self.sublayers else col
                    if not self.sublayers and kind == 'HIDDEN':
                        o.color = (0.5, 0.5, 0.5, 1.0)
                    dest.objects.link(o)
                    if parent is not None:
                        o.parent = parent
                    made.append(o)
            if self.sublayers:
                try:
                    from .layers import layer_apply_color
                    from .linetypes import lt_apply
                    for k in ('VISIBLE', 'SILHOUETTE', 'HIDDEN'):
                        sub = bpy.data.collections.get(f"{col.name} {next(x[1] for x in MAKE2D_LAYERS if x[0] == k)}")
                        if sub is not None:
                            layer_apply_color(sub)
                    for o in made:
                        lt_apply(o)                # pointillés du calque Hidden dans les vues
                except (ImportError, AttributeError, RuntimeError):
                    pass
            if self.viewport_rect:
                pad = diag * 0.02
                x0, y0, x1, y1 = bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad
                cu = new_poly_curve(f"Make2D {label} frame", [([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], True)], place)
                o = bpy.data.objects.new(cu.name, cu)
                col.objects.link(o)
                if parent is not None:
                    o.parent = parent
                made.append(o)
        for o in context.selected_objects:
            o.select_set(False)
        for o in made:
            o.select_set(True)
        if made:
            context.view_layer.objects.active = made[0]
        self.report({'INFO'}, f"Make 2D: {len(made)} object(s) in '{col.name}'")
        return {'FINISHED'}

    def layout_offsets(self, results, lo, hi, gap):
        """Décalage (x, y) de chaque dessin : à droite des objets, vues en croix pour les projections à 3 vues."""
        if not self.place_beside:
            return {n: (0.0, 0.0) for n in results}
        def bb(n):
            return results[n][1]
        if self.projection in {'VIEW', 'PERSP'}:
            n = next(iter(results))
            b = bb(n)
            if b is None:
                return {n: (0.0, 0.0)}
            return {n: (hi[0] + gap - b[0], lo[1] - b[1])}
        fb = bb("Front") or (0.0, 0.0, 0.0, 0.0)
        x0 = hi[0] + gap - fb[0]
        y0 = lo[1] - fb[1]
        offs = {"Front": (x0, y0)}
        tb, rb = bb("Top"), bb("Right")
        if tb is not None:
            if self.projection == 'THIRD':
                offs["Top"] = (x0, y0 + fb[3] + gap - tb[1])
            else:
                offs["Top"] = (x0, y0 + fb[1] - gap - tb[3])
        if rb is not None:
            if self.projection == 'THIRD':
                offs["Right"] = (x0 + fb[2] + gap - rb[0], y0)
            else:
                offs["Right"] = (x0 + fb[0] - gap - rb[2], y0)
        return offs


def _late_imports():
    """Noms définis dans des modules chargés après celui-ci : ils ne servent qu'à l'exécution des outils."""
    global BASE_VIEWS, Quaternion_, _axis_quat, current_view_name, find_view, view_label
    from .navigation import BASE_VIEWS, _axis_quat
    from .views import Quaternion_, current_view_name, find_view, view_label
