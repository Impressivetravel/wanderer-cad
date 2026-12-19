"""Wanderer CAD : Gizmo : poignées d'extrusion et de coupe, affichage."""

import bmesh
import bpy
import gpu
import math
import numpy as np
import time
from gpu_extras.batch import batch_for_shader
from mathutils import Matrix, Vector

from .core import tag_view
from .core import AXES3, TAU, oneshot_shown, osnap_shown, pref, tr_text
from .drawing import get_shader, project_px, px_scale
from .subd import expand_groups
from .gumball import (
    _ALT_HOVER,
    DESSIN_OT_gumball, GUMBALL_AXES, GUMBALL_COLORS, GUMBALL_PX, GumballBase, extrude_direction, extrude_info,
    gumball_axes, gumball_frozen, gumball_k, gumball_selection, gumball_selection_cached, gumball_typing,
)
from .surfaces import (
    chain_open_paths, deselect_all_objects, extrude_general, extrude_surface, mesh_object_from_arrays, nest_groups, smooth_and_clean,
    outline_paths,
)
from .lights import _GUMBALL_TOOLS, GUMBALL_TRANSFORM_TOOLS, _axis_matrix, _gz_set, gumball_flat_axes, gumball_reach


# ---------------- Gizmo : poignées Extrude (sphère) et Cut (petit trait), comme le Gizmo de Rhino 8 ----------------
GB_DOT_POS = 0.50      # position de la sphère d'extrusion le long de la flèche (fraction de sa longueur)
GB_BAR_POS = 0.34      # position du trait de coupe
GB_DOT_R = 5.5         # rayon de la sphère (pixels d'interface) : assez grosse pour être attrapée, sans masquer la flèche
GB_BAR_L = 7.5         # demi-longueur du trait (pixels d'interface)
GB_PULL_NONE = {"ext": frozenset(), "cut": frozenset()}
_GB_PULL = {"t": 0.0, "sig": None, "res": GB_PULL_NONE}


def _gb_sphere_tris(n=10):
    P = lambda a, b: (math.sin(a) * math.cos(b), math.sin(a) * math.sin(b), math.cos(a))
    out = []
    for i in range(n):
        a0, a1 = math.pi * i / n, math.pi * (i + 1) / n
        for j in range(2 * n):
            b0, b1 = math.pi * j / n, math.pi * (j + 1) / n
            out += [P(a0, b0), P(a1, b0), P(a1, b1), P(a0, b0), P(a1, b1), P(a0, b1)]
    return out


def _gb_box_tris(x, y, z):
    c = [(sx * x, sy * y, sz * z) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
    quads = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
    out = []
    for q in quads:
        out += [c[q[0]], c[q[1]], c[q[2]], c[q[0]], c[q[2]], c[q[3]]]
    return out


GB_DOT_TRIS = _gb_sphere_tris()
GB_BAR_TRIS = _gb_box_tris(1.0, 0.2, 0.2)

# ---------------- Gizmo : arcs de rotation (quarts de cercle) et carrés de déplacement dans un plan, comme Rhino ----------------
# Les rotations étaient trois cercles entiers autour du centre : ils recouvraient la sphère d'extrusion et le trait de coupe
# posés sur les flèches. Comme dans Rhino, ce sont maintenant des quarts de cercle, du côté opposé aux flèches (entre les deux
# poignées d'échelle), et un petit carré dans l'angle de deux flèches déplace la sélection dans leur plan.
GB_ARC_R = 0.62            # rayon des arcs (fraction de la longueur d'une flèche)
GB_ARC_START = math.pi     # l'arc va de -X à -Y dans le repère de sa poignée (X, Y : les deux axes de son plan)
GB_ARC_SWEEP = math.pi / 2.0
GB_ARC_PICK_PX = 5.0       # demi-épaisseur de la zone cliquable, en pixels
GB_PLANE_LO = 0.20         # carré de déplacement plan : de 20 % à 34 % de la longueur des flèches, dans leur angle
GB_PLANE_HI = 0.34


def gb_arc_points(n=24):
    """Points de l'arc (rayon 1) dans le repère de sa poignée."""
    return [(math.cos(GB_ARC_START + GB_ARC_SWEEP * i / n), math.sin(GB_ARC_START + GB_ARC_SWEEP * i / n), 0.0) for i in range(n + 1)]


def gb_arc_tris(r, n=24, sides=6):
    """Triangles d'un tube de rayon r le long de l'arc (visible quel que soit l'angle de vue, contrairement à un ruban plat)."""
    rings = []
    for cx, cy, _z in gb_arc_points(n):
        rings.append([(cx * (1.0 + r * math.cos(TAU * j / sides)), cy * (1.0 + r * math.cos(TAU * j / sides)), r * math.sin(TAU * j / sides))
                      for j in range(sides)])
    out = []
    for i in range(n):
        A, B = rings[i], rings[i + 1]
        for j in range(sides):
            k = (j + 1) % sides
            out += [A[j], B[j], B[k], A[j], B[k], A[k]]
    return out


def gb_plane_quad():
    lo, hi = GB_PLANE_LO, GB_PLANE_HI
    return [(lo, lo, 0.0), (hi, lo, 0.0), (hi, hi, 0.0), (lo, hi, 0.0)]


def gb_plane_tris():
    q = gb_plane_quad()
    return [q[0], q[1], q[2], q[0], q[2], q[3]]


def gb_frame_matrix(origin, x, y, z, scale):
    """Repère d'une poignée plane : ses axes X et Y sont deux axes du Gizmo, Z leur normale."""
    R = Matrix((x, y, z)).transposed().to_4x4()
    return Matrix.Translation(origin) @ R @ Matrix.Scale(scale, 4)


def gb_plane_axes(axes, a):
    """Les deux axes du plan perpendiculaire à l'axe a, dans l'ordre direct (X : Y, Z ; Y : Z, X ; Z : X, Y)."""
    return axes[(a + 1) % 3], axes[(a + 2) % 3]


class DESSIN_GT_gb_dot(bpy.types.Gizmo):
    """Sphère d'extrusion du Gizmo (une vraie poignée : Blender la surligne et la détecte lui-même)."""
    bl_idname = "DESSIN_GT_gb_dot"
    __slots__ = ("shape",)

    def setup(self):
        if not hasattr(self, "shape"):
            self.shape = self.new_custom_shape('TRIS', GB_DOT_TRIS)

    def draw(self, context):
        self.draw_custom_shape(self.shape)

    def draw_select(self, context, select_id):
        self.draw_custom_shape(self.shape, select_id=select_id)


class DESSIN_GT_gb_bar(bpy.types.Gizmo):
    """Trait de coupe du Gizmo (tirer / pousser de la matière)."""
    bl_idname = "DESSIN_GT_gb_bar"
    __slots__ = ("shape",)

    def setup(self):
        if not hasattr(self, "shape"):
            self.shape = self.new_custom_shape('TRIS', GB_BAR_TRIS)

    def draw(self, context):
        self.draw_custom_shape(self.shape)

    def draw_select(self, context, select_id):
        self.draw_custom_shape(self.shape, select_id=select_id)


class DESSIN_GT_gb_arc(bpy.types.Gizmo):
    """Arc de rotation du Gizmo : un quart de cercle, avec une zone cliquable un peu plus épaisse que le trait."""
    bl_idname = "DESSIN_GT_gb_arc"
    __slots__ = ("shape", "pick", "lw")

    def shapes(self):
        lw = round(float(pref("gumball_line")), 1)
        if getattr(self, "lw", None) != lw:
            px = GB_ARC_R * GUMBALL_PX                      # rayon de l'arc en pixels
            self.shape = self.new_custom_shape('TRIS', gb_arc_tris(max(lw, 1.0) * 0.5 / px))
            self.pick = self.new_custom_shape('TRIS', gb_arc_tris(max(GB_ARC_PICK_PX, lw * 0.5 + 2.0) / px))
            self.lw = lw

    def setup(self):
        self.shapes()

    def draw(self, context):
        self.shapes()
        self.draw_custom_shape(self.shape)

    def draw_select(self, context, select_id):
        self.shapes()
        self.draw_custom_shape(self.pick, select_id=select_id)


# proportions des flèches de Blender (GIZMO_GT_arrow_3d) qu'utilisait le Gizmo : tige jusqu'à 1, pointe au-delà
GB_ARROW_L = 1.25          # bout de la pointe (la tige va jusqu'à 1, la pointe la prolonge, comme chez Blender)
GB_CONE_H = 0.25           # pointe : hauteur et rayon (mêmes unités)
GB_CONE_R = 0.06
GB_BOX_L = 0.95            # poignée d'échelle : centre du cube
GB_BOX_R = 0.05            # demi-côté du cube
GB_SHAFT = 1.0             # épaisseur de la tige (pixels d'interface) : un trait fin, plus fin que les arcs


def _gb_tube(z0, z1, r, sides=8):
    ring = [(r * math.cos(TAU * j / sides), r * math.sin(TAU * j / sides)) for j in range(sides)]
    out = []
    for j in range(sides):
        (x0, y0), (x1, y1) = ring[j], ring[(j + 1) % sides]
        out += [(x0, y0, z0), (x1, y1, z0), (x1, y1, z1), (x0, y0, z0), (x1, y1, z1), (x0, y0, z1)]
    return out


def _gb_cone(z0, z1, r, sides=12):
    ring = [(r * math.cos(TAU * j / sides), r * math.sin(TAU * j / sides)) for j in range(sides)]
    out = []
    for j in range(sides):
        (x0, y0), (x1, y1) = ring[j], ring[(j + 1) % sides]
        out += [(x0, y0, z0), (x1, y1, z0), (0.0, 0.0, z1), (x0, y0, z0), (0.0, 0.0, z0), (x1, y1, z0)]
    return out


def gb_arrow_tris(style, r, grow=1.0):
    """Flèche du Gizmo le long de +Z (longueur 1) : tige de rayon r, puis une pointe (déplacement) ou un cube (échelle)."""
    if style == 'BOX':
        b = GB_BOX_R * grow
        return _gb_tube(0.0, GB_BOX_L - b, r) + [(x, y, z + GB_BOX_L) for x, y, z in _gb_box_tris(b, b, b)]
    return _gb_tube(0.0, GB_ARROW_L - GB_CONE_H, r) + _gb_cone(GB_ARROW_L - GB_CONE_H, GB_ARROW_L, GB_CONE_R * grow)


GB_REACH_MIN = 30.0        # poignée d'échelle « jusqu'au bord » : longueur minimale à l'écran (pixels d'interface)
GB_REACH_MAX = 4000.0      # au-delà, le pointillé n'est plus dessiné (le bout est hors de l'écran)
GB_REACH_SQ = 4.5          # carré du bout : demi-côté (pixels d'interface)
GB_REACH_PICK = 8.0        # zone cliquable autour du carré (demi-côté, pixels d'interface)
GB_DASH = (3.0, 3.0)       # pointillé : trait, vide (pixels d'interface)


def gb_reach_tris(reach, right, up, side, lw=1.0):
    """Poignée d'échelle de Rhino, le long de +Z, en unités « longueur de flèche » : un pointillé du centre jusqu'au
    bord de l'objet (reach) puis un petit carré vide, tourné vers la vue. right / up : axes de l'écran dans le repère de
    la poignée ; side : direction de l'épaisseur du trait (perpendiculaire à l'axe, dans le plan de l'écran)."""
    u = 1.0 / GUMBALL_PX
    h = GB_REACH_SQ * u
    t = max(lw, 1.0) * 0.5 * u
    tris = []

    def quad(a, b, c, d):
        tris.extend((tuple(a), tuple(b), tuple(c), tuple(a), tuple(c), tuple(d)))
    z = Vector((0.0, 0.0, 1.0))
    s = side * t
    on, off = GB_DASH[0] * u, GB_DASH[1] * u
    pos = 7.0 * u
    end = min(reach - h, GB_REACH_MAX * u)
    while pos < end:
        e = min(pos + on, end)
        quad(z * pos - s, z * pos + s, z * e + s, z * e - s)
        pos = e + off
    c = z * reach
    for a, b in ((right, up), (up, right)):          # deux barres le long de a, de part et d'autre, puis les deux autres
        for sgn in (-1.0, 1.0):
            o = c + b * (sgn * h)
            quad(o - a * (h + t) - b * t, o + a * (h + t) - b * t, o + a * (h + t) + b * t, o - a * (h + t) + b * t)
    return tris


def gb_reach_pick_tris(reach):
    """Zone cliquable de cette poignée : un cube autour du carré du bout (le pointillé, lui, ne se saisit pas : il
    traverse l'objet et gênerait la sélection)."""
    b = GB_REACH_PICK / GUMBALL_PX
    return [(x, y, zz + reach) for x, y, zz in _gb_box_tris(b, b, b)]


def gb_pixel_size():
    try:
        return max(1.0, float(bpy.context.preferences.system.pixel_size or 1.0))
    except (AttributeError, ReferenceError):
        return 1.0


class DESSIN_GT_gb_arrow(bpy.types.Gizmo):
    """Flèche (déplacement) ou poignée à cube (échelle) du Gizmo. Dessinée par Wanderer : pendant le glisser elle
    s'éclaire simplement, sans la copie grise animée que les flèches de Blender laissent à leur place de départ."""
    bl_idname = "DESSIN_GT_gb_arrow"
    __slots__ = ("shape", "pick", "lw", "style", "reach")

    def shapes(self):
        lw = round(float(pref("gumball_line")), 1)
        style = getattr(self, "style", 'NORMAL')
        ps = gb_pixel_size()
        reach = getattr(self, "reach", None)
        if style == 'BOX' and reach is not None:
            # poignée d'échelle jusqu'au bord de l'objet : refaite quand sa longueur ou l'angle de vue change
            key = (lw, style, ps, reach[0]) + reach[1]
            if getattr(self, "lw", None) != key:
                r, right, up, side = reach[0], Vector(reach[1][0:3]), Vector(reach[1][3:6]), Vector(reach[1][6:9])
                self.shape = self.new_custom_shape('TRIS', gb_reach_tris(r, right, up, side, 1.5))
                self.pick = self.new_custom_shape('TRIS', gb_reach_pick_tris(r))
                self.lw = key
            return
        if getattr(self, "lw", None) != (lw, style, ps):
            # tige fine, indépendante de l'épaisseur des arcs (comme les flèches d'origine)
            self.shape = self.new_custom_shape('TRIS', gb_arrow_tris(style, GB_SHAFT * 0.5 / GUMBALL_PX))
            self.pick = self.new_custom_shape('TRIS', gb_arrow_tris(style, max(GB_ARC_PICK_PX, lw * 0.5 + 2.0) / GUMBALL_PX, 1.4))
            self.lw = (lw, style, ps)

    def setup(self):
        self.shapes()

    def draw(self, context):
        self.shapes()
        self.draw_custom_shape(self.shape)

    def draw_select(self, context, select_id):
        self.shapes()
        self.draw_custom_shape(self.pick, select_id=select_id)


class DESSIN_GT_gb_plane(bpy.types.Gizmo):
    """Carré de déplacement dans un plan, dans l'angle de deux flèches du Gizmo."""
    bl_idname = "DESSIN_GT_gb_plane"
    __slots__ = ("shape",)

    def setup(self):
        if not hasattr(self, "shape"):
            self.shape = self.new_custom_shape('TRIS', gb_plane_tris())

    def draw(self, context):
        self.draw_custom_shape(self.shape)

    def draw_select(self, context, select_id):
        self.draw_custom_shape(self.shape, select_id=select_id)


def path_shape(P):
    """('line', direction) | ('planar', normale) | ('free', None) pour un contour (points monde)."""
    Q = np.array([tuple(p) for p in P], dtype=np.float64)
    if len(Q) < 2:
        return 'free', None
    c = Q.mean(axis=0)
    tol = 1e-6 * max(1.0, float(np.ptp(Q, axis=0).max())) + 2e-7 * float(np.abs(Q).max())
    if len(Q) == 2:
        d = Vector(tuple(Q[1] - Q[0]))
        return ('line', d.normalized()) if d.length > tol else ('free', None)
    _u, _s, vh = np.linalg.svd(Q - c, full_matrices=False)
    if np.abs((Q - c) @ vh[1]).max() <= tol:
        return 'line', Vector(tuple(vh[0])).normalized()
    if len(vh) >= 3 and np.abs((Q - c) @ vh[2]).max() <= tol:
        return 'planar', Vector(tuple(vh[2])).normalized()
    return 'free', None


def mesh_is_closed(me):
    """Vrai si chaque arête du maillage porte exactement deux faces (solide fermé)."""
    ne, nl = len(me.edges), len(me.loops)
    if not ne or not nl:
        return False
    ei = np.empty(nl, dtype=np.int32)
    me.loops.foreach_get("edge_index", ei)
    return bool((np.bincount(ei, minlength=ne) == 2).all())


def edit_planar_face(context):
    """(objet, indice de face, normale monde) si les faces sélectionnées en mode Édition forment une face plane entière
    d'un seul objet (ce que PushPull appelle une région) ; sinon None."""
    objs = [o for o in context.objects_in_mode_unique_data if o.type == 'MESH' and o.data.total_face_sel > 0]
    if len(objs) != 1 or objs[0].modifiers:
        return None
    o = objs[0]
    bm = bmesh.from_edit_mesh(o.data)
    bm.faces.index_update()
    bm.faces.ensure_lookup_table()
    sel = [f for f in bm.faces if f.select]
    if not sel:
        return None
    region = pp_region(bm, sel[0])
    if len(region) != len(sel) or any(not f.select for f in region):
        return None
    nw = (o.matrix_world.to_3x3().inverted_safe().transposed() @ sel[0].normal).normalized()
    return o, sel[0].index, nw


def _history_extrusion(objs, direction):
    """Un seul objet extrudé avec History (Solidify « Extrude ») et une sphère dans l'axe de son extrusion : la tâche
    qui change sa hauteur (par le haut, ou par le bas en le déplaçant), sinon None."""
    if len(objs) != 1:
        return None
    o = objs[0]
    md = next((m for m in o.modifiers if m.type == 'SOLIDIFY' and m.name.startswith("Extrude")), None)
    if md is None:
        return None
    z = (o.matrix_world.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
    c = direction.normalized().dot(z)
    if abs(c) < 0.99:
        return None
    sz = (o.matrix_world.to_3x3() @ Vector((0.0, 0.0, 1.0))).length or 1.0     # échelle de l'objet le long de Z
    return ('hist', o.name, md.name, md.thickness, o.matrix_world.copy(), z, 'top' if c > 0 else 'bottom', sz)


def _hist_set(job, d):
    """Hauteur d'une extrusion History tirée de d (distance monde) : épaisseur locale = d / échelle ; par le bas, l'objet
    descend d'autant (dans le repère de son parent), le dessus reste en place."""
    _k, name, mdname, t0, mw0, z, side, sz = job
    o = bpy.data.objects.get(name)
    md = o.modifiers.get(mdname) if o is not None else None
    if md is None:
        return
    t = max(1e-6, t0 + d / sz)
    md.thickness = t
    dw = (t - t0) * sz                          # (épaisseur bornée : le déplacement suit la valeur réellement posée)
    M = mw0.copy()
    if side == 'bottom':
        M.translation = mw0.translation - z * dw
    o.matrix_world = M


def gumball_pull_info(context, axes, fresh=False):
    """Axes du Gizmo (indices) où la sphère d'extrusion (« ext ») et le trait de coupe (« cut ») s'affichent.
    - courbe plane : pas de sphère dans les directions de son plan (l'extrusion y serait plate) ; droite : pas le long d'elle
    - surface plane : comme une courbe plane ; solide entier : aucune poignée (on sélectionne une de ses faces)
    - trait de coupe : sur l'axe perpendiculaire à des courbes planes fermées, ou à la face plane sélectionnée."""
    sig = None
    try:
        now = time.monotonic()
        names = tuple(o.name for o in context.selected_objects) if context.mode == 'OBJECT' else \
            tuple((o.name, o.data.total_face_sel, o.data.total_edge_sel, o.data.total_vert_sel) for o in context.objects_in_mode_unique_data)
        sig = (context.mode, names, tuple(round(c, 4) for a in axes for c in a))
        # refait au plus toutes les 0,3 s, et bien moins souvent si le calcul est long (gros maillage) : l'affichage du
        # Gizmo ne doit jamais ralentir la navigation
        if not fresh and sig == _GB_PULL["sig"] and now - _GB_PULL["t"] < max(0.3, 25.0 * _GB_PULL.get("cost", 0.0)):
            return _GB_PULL["res"]
        res = _gumball_pull_compute(context, axes)
    except (AttributeError, RuntimeError, ReferenceError, TypeError, ValueError, np.linalg.LinAlgError):
        res = GB_PULL_NONE
    t1 = time.monotonic()
    _GB_PULL.update(t=t1, sig=sig, res=res, cost=(t1 - now) if sig is not None else 0.0)
    return res


def _gumball_pull_compute(context, axes):
    if context.mode == 'EDIT_MESH':
        nf, ne = extrude_info(context)
        n = extrude_direction(context) if (nf or ne) else None
        if n is None:
            return GB_PULL_NONE
        a = max(range(3), key=lambda k: abs(axes[k].dot(n)))
        if abs(axes[a].dot(n)) < 0.5:
            return GB_PULL_NONE
        hit = edit_planar_face(context) if nf else None
        cut = frozenset({a}) if hit is not None and abs(axes[a].dot(hit[2])) > 0.966 else frozenset()
        return {"ext": frozenset({a}), "cut": cut}
    if context.mode != 'OBJECT':
        return GB_PULL_NONE
    sel = expand_groups(context, context.selected_objects)
    if not sel or len(sel) > 40:
        return GB_PULL_NONE
    dg = context.evaluated_depsgraph_get()
    shapes, curves_only, closed_all = [], True, True
    for o in sel:
        if o.type == 'MESH' and len(o.data.polygons):
            curves_only = False
            if len(o.data.polygons) > 50000 or mesh_is_closed(o.data):
                return GB_PULL_NONE                     # solide entier
            nor = np.empty(len(o.data.polygons) * 3, dtype=np.float32)
            o.data.polygons.foreach_get("normal", nor)
            nor = nor.reshape(-1, 3)
            if float((nor @ nor[0]).min()) < 1.0 - 1e-5:
                return GB_PULL_NONE                     # surface courbe : Extrude Surface
        elif o.type not in {'CURVE', 'MESH'}:
            return GB_PULL_NONE
        paths = outline_paths(o, dg)
        if not paths:
            return GB_PULL_NONE
        for P, c in paths:
            if len(P) > 4000:
                P = P[::len(P) // 4000 + 1]
            shapes.append(path_shape(P))
            closed_all = closed_all and bool(c)
    ext = set()
    for a in range(3):
        d = axes[a]
        if all(not ((k == 'planar' and abs(d.dot(v)) < 0.05) or (k == 'line' and abs(d.dot(v)) > 0.999)) for k, v in shapes):
            ext.add(a)
    cut = set()
    planar = [v for k, v in shapes if k == 'planar']
    if curves_only and closed_all and planar and len(planar) == len(shapes) and all(abs(planar[0].dot(v)) > 1.0 - 1e-6 for v in planar):
        a = max(range(3), key=lambda k: abs(axes[k].dot(planar[0])))
        if abs(axes[a].dot(planar[0])) > 0.966:
            cut.add(a)
    return {"ext": frozenset(ext), "cut": frozenset(cut)}


def split_closed_shells(me):
    """Sépare un maillage en (coques fermées, reste) : deux nouveaux maillages (mêmes matériaux), ou (None, None) s'il
    n'a aucune coque fermée. Une coque = des faces reliées par leurs arêtes ; fermée = chaque arête porte 2 faces."""
    bm = bmesh.new()
    try:
        bm.from_mesh(me)
        seen, closed, opened = set(), [], []
        for f0 in bm.faces:
            if f0 in seen:
                continue
            seen.add(f0)
            stack, shell, ok = [f0], [], True
            while stack:
                f = stack.pop()
                shell.append(f)
                for e in f.edges:
                    if len(e.link_faces) != 2:
                        ok = False
                    for g in e.link_faces:
                        if g not in seen:
                            seen.add(g)
                            stack.append(g)
            (closed if ok and len(shell) >= 4 else opened).append(shell)
        if not closed:
            return None, None
        out = []
        for drop in (opened, closed):
            b2 = bm.copy()
            try:
                b2.faces.ensure_lookup_table()
                kill = [b2.faces[f.index] for sh in drop for f in sh]
                if kill:
                    bmesh.ops.delete(b2, geom=kill, context='FACES')
                loose = [v for v in b2.verts if not v.link_faces]
                if loose:
                    bmesh.ops.delete(b2, geom=loose, context='VERTS')
                m2 = me.copy()
                b2.to_mesh(m2)
                m2.update()
                out.append(m2)
            finally:
                b2.free()
        return out[0], out[1]
    finally:
        bm.free()


def gumball_cut(context, selected, paths, vec, boss):
    """Trait de coupe du Gizmo sur des courbes planes fermées : le prisme balayé par les courbes le long de vec est
    retiré des solides qu'il traverse (comme BooleanDifference) ; avec Ctrl (boss), ou quand les courbes sont posées sur
    une face et qu'on tire vers l'extérieur, il leur est ajouté (BooleanUnion). (message d'erreur ou '', nb coupés, nb ajoutés)"""
    from mathutils.bvhtree import BVHTree
    L = vec.length
    u = vec / L
    A = np.array([tuple(p) for P, _c in paths for p in P], dtype=np.float64)
    size = max(float(np.ptp(A, axis=0).max()), L, 1e-6)
    eps = max(1e-6, 1e-4 * size)
    pts = [np.asarray(P, dtype=np.float64) for P, _c in paths]
    flags = [c for _P, c in paths]

    def prism(shifted):
        """Prisme fermé balayé par les courbes. shifted : il part eps en arrière (courbe posée sur une face : jamais de
        face de l'outil dans le plan de cette face) ; sinon il part exactement du plan de la courbe (cotes exactes)."""
        sh = np.array(tuple(-u * eps), dtype=np.float64) if shifted else np.zeros(3)
        Vs, Fs = [], []
        for g in nest_groups([[(P + sh, c) for P, c in zip(pts, flags)]]):
            V, F = extrude_surface(g, u * (L + (eps if shifted else 0.0)), True)
            base = len(Vs)
            Vs += [tuple(p) for p in V]
            Fs += [tuple(i + base for i in f) for f in F]
        if not Fs:
            return None, 0.0
        me = bpy.data.meshes.new("gb_cutter")
        me.from_pydata(Vs, [], Fs)
        me.update()
        bmc = bmesh.new()
        try:
            bmc.from_mesh(me)
            bmesh.ops.remove_doubles(bmc, verts=list(bmc.verts), dist=eps * 1e-3)     # bouchons et parois soudés : un prisme fermé
            bmesh.ops.recalc_face_normals(bmc, faces=bmc.faces)
            vol = abs(bmc.calc_volume())
            bmc.to_mesh(me)
        finally:
            bmc.free()
        ob = bpy.data.objects.new("gb_cutter", me)
        context.scene.collection.objects.link(ob)
        return ob, vol

    exact, pvol = prism(False)
    if exact is None:
        return "the curves do not make a closed outline", 0, 0
    over, _v = prism(True)
    area = pvol / L
    lo, hi = np.minimum(A.min(axis=0), (A + np.array(tuple(vec))).min(axis=0)) - 10 * eps, \
        np.maximum(A.max(axis=0), (A + np.array(tuple(vec))).max(axis=0)) + 10 * eps
    sel = set(selected)
    ncut = nadd = nfail = nopen = 0
    open_name = ""
    parts = []
    try:
        for t in list(context.visible_objects):
            if t in sel or t is exact or t is over or t.type != 'MESH' or t.modifiers or not len(t.data.polygons):
                continue
            bb = np.array([tuple(t.matrix_world @ Vector(c)) for c in t.bound_box])
            if np.any(bb.max(axis=0) < lo) or np.any(bb.min(axis=0) > hi):
                continue
            target, rest = t, None
            if not mesh_is_closed(t.data):
                # une surface libre (face dupliquée, plan...) est rangée dans le même objet que le solide : on coupe
                # les parties fermées et on laisse le reste tel quel
                solid, rest = split_closed_shells(t.data)
                if solid is None:
                    nopen += 1
                    open_name = open_name or t.name
                    continue
                t = bpy.data.objects.new("gb_part", solid)
                t.matrix_world = target.matrix_world.copy()
                context.scene.collection.objects.link(t)
                parts.append((t, target, rest))
            inter = solid_boolean(t, exact, 'INTERSECT')
            real = False                                # le prisme entre-t-il vraiment dans la matière ?
            if inter is not None:
                bi = bmesh.new()
                try:
                    bi.from_mesh(inter)
                    bi.transform(t.matrix_world)
                    real = len(bi.faces) > 0 and abs(bi.calc_volume()) > 3.0 * area * eps
                finally:
                    bi.free()
                bpy.data.meshes.remove(inter)
            bt = bmesh.new()                            # les courbes sont-elles posées sur une face du solide ?
            try:
                bt.from_mesh(t.data)
                bt.transform(t.matrix_world)
                tree = BVHTree.FromBMesh(bt)
                step = max(1, len(A) // 64)
                on_face = all((tree.find_nearest(Vector(tuple(q)))[3] or 0.0) <= 10 * eps for q in A[::step])
            finally:
                bt.free()
            if boss:
                op, tool = ('UNION', exact) if real else (('UNION', over) if on_face else (None, None))
            elif real:
                op, tool = 'DIFFERENCE', (over if on_face else exact)
            else:
                op, tool = ('UNION', over) if on_face else (None, None)
            if op is None:
                continue
            res = solid_boolean(t, tool, op)
            if res is None:
                nfail += 1
                continue
            if len(res.polygons) == 0:
                bpy.data.meshes.remove(res)
                nfail += 1
                continue
            bv = bmesh.new()
            try:
                bv.from_mesh(t.data)
                v0 = abs(bv.calc_volume())
                bv.clear()
                bv.from_mesh(res)
                v1 = abs(bv.calc_volume())
            finally:
                bv.free()
            if abs(v1 - v0) <= 1e-7 * max(v0, 1e-12):       # rien n'a changé (prisme déjà dans la matière...) : on ne touche pas
                bpy.data.meshes.remove(res)
                continue
            write_solid(t, res, eps)
            bpy.data.meshes.remove(res)
            if rest is not None:                        # solide coupé + surfaces libres d'origine, dans l'objet d'origine
                bj = bmesh.new()
                try:
                    bj.from_mesh(t.data)
                    bj.from_mesh(rest)
                    bj.to_mesh(target.data)
                    target.data.update()
                finally:
                    bj.free()
            if op == 'UNION':
                nadd += 1
            else:
                ncut += 1
    finally:
        for ob in [exact, over] + [p[0] for p in parts]:
            if ob is not None:
                me = ob.data
                bpy.data.objects.remove(ob)
                if me.users == 0:
                    bpy.data.meshes.remove(me)
        for _p, _t, rest in parts:
            if rest is not None and rest.users == 0:
                bpy.data.meshes.remove(rest)
    if not (ncut or nadd):
        if nfail:
            return "the cut could not be computed on this solid (unchanged)", 0, 0
        if nopen:
            return f"'{open_name}' is an open surface, not a closed solid: nothing to cut (close it first, e.g. with Cap)", 0, 0
        return "nothing to cut: no solid on the path of the curve", 0, 0
    return "", ncut, nadd


class DESSIN_OT_gumball_pull(GumballBase):
    bl_idname = "dessin.gumball_pull"
    bl_label = "Gizmo Extrude / Cut"
    bl_description = ("Gizmo handles like Rhino. Sphere: extrudes the curve, the flat surface or the selected faces along "
                      "the arrow (Shift: both sides; Ctrl/Cmd: open, without caps). Selected faces: new side faces "
                      "(Shift: the neighbouring faces are stretched instead; tap Alt: a separate object). Short line: pushes or pulls material, a closed flat curve cuts the "
                      "solids on its way (Ctrl/Cmd: adds instead), a selected flat face is pushed or pulled like PushPull. "
                      "Drag, or click then type the distance and press Enter")

    pull: bpy.props.EnumProperty(items=(('EXTRUDE', "Extrude", ""), ('CUT', "Cut", "")), default='EXTRUDE', options={'SKIP_SAVE'})
    axis: bpy.props.IntProperty(default=0, min=0, max=2, options={'SKIP_SAVE'})

    NO_COPY = True
    kind = 'MOVE'

    @classmethod
    def poll(cls, context):
        return context.mode in {'OBJECT', 'EDIT_MESH'} and context.area is not None and context.area.type == 'VIEW_3D'

    def setup_selection(self, context):
        pivot, top = gumball_selection(context)
        if not top:
            return False
        axes = gumball_axes(context)
        info = gumball_pull_info(context, axes, fresh=True)
        if self.axis not in info["ext" if self.pull == 'EXTRUDE' else "cut"]:
            return False
        self.pivot = pivot
        self.edit = False
        self.items = []
        self.dir = axes[self.axis].copy()
        self.lines = []
        self.stage = 'DIST'
        self.area, self.region = context.area, context.region
        self.ctrl = self.both = False
        if context.mode == 'EDIT_MESH':
            hit = edit_planar_face(context)
            if hit is None:
                return False
            obj, fidx, nw = hit
            bm = bmesh.from_edit_mesh(obj.data)
            bm.faces.ensure_lookup_table()
            rings = _boundary_rings(pp_boundary(pp_region(bm, bm.faces[fidx])))
            self.paths = [([obj.matrix_world @ v.co for v in r], True) for r in rings]
            self.job = ('face', obj.name, fidx, 1.0 if nw.dot(self.dir) >= 0 else -1.0, nw.copy())
        else:
            objs = expand_groups(context, context.selected_objects)
            dg = context.evaluated_depsgraph_get()
            self.paths = [(np.asarray(P, dtype=np.float64), bool(c)) for o in objs for P, c in outline_paths(o, dg)]
            self.job = ('obj', [o.name for o in objs])
            hist = _history_extrusion(objs, self.dir) if self.pull == 'EXTRUDE' else None
            if hist is not None:                        # extrusion faite avec History : la sphère change sa hauteur
                self.job = hist
                return True
        return bool(self.paths)

    def invoke(self, context, event):
        if context.mode == 'EDIT_MESH' and self.pull == 'EXTRUDE':
            try:                                        # faces / arêtes sélectionnées : l'extrusion du mode Édition
                # sphère d'extrusion du Gizmo, comme Rhino 8 (vérifié) : nouvelles faces de côté ; Maj : les faces voisines
                # sont prolongées (Extrude Manifold)
                bpy.ops.dessin.gumball_extrude('INVOKE_DEFAULT', use_manifold=event.shift, rhino_keys=True)
            except RuntimeError:
                pass
            return {'CANCELLED'}
        res = super().invoke(context, event)
        if 'RUNNING_MODAL' in res:
            self._h = bpy.types.SpaceView3D.draw_handler_add(pp_draw_cb, (self,), 'WINDOW', 'POST_VIEW')
        return res

    def modal(self, context, event):
        if event.type in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE', 'LEFTMOUSE', 'LEFT_CTRL', 'RIGHT_CTRL', 'LEFT_SHIFT', 'RIGHT_SHIFT', 'OSKEY'}:
            self.ctrl = bool(event.ctrl or event.oskey)
            self.both = bool(event.shift)
        return super().modal(context, event)

    def _label(self):
        ax = GUMBALL_AXES[self.axis]
        v = self.value / self.unit_f
        if self.job[0] == 'face':
            return f"PushPull {ax}: {v:.3f} {self.unit_label}".strip()
        if self.job[0] == 'hist':
            return f"Height {ax}: {v:+.3f} {self.unit_label}".strip()
        if self.pull == 'EXTRUDE':
            return (f"Extrude {ax}: {v:.3f} {self.unit_label}".strip() + ("  (both sides)" if self.both else "  [Shift: both sides]")
                    + ("  (open)" if self.ctrl else "  [Ctrl/Cmd: open]"))
        return f"Cut {ax}: {v:.3f} {self.unit_label}".strip() + ("  (add)" if self.ctrl else "  [Ctrl/Cmd: add]")

    def apply(self, value):
        self.value = value
        if self.job[0] == 'hist':
            _hist_set(self.job, value)
            self.lines = []
            try:
                tag_view(self.area)
            except (AttributeError, ReferenceError):
                pass
            return
        vec = self.dir * value
        lines = []
        for P, closed in self.paths[:40]:
            n = len(P)
            top = [Vector(p) + vec for p in P]
            for i in range(n if closed else n - 1):
                lines += [top[i], top[(i + 1) % n]]
            for i in range(0, n, max(1, n // 24)):
                lines += [Vector(P[i]), top[i]]
        self.lines = lines
        try:
            tag_view(self.area)
        except (AttributeError, ReferenceError):
            pass

    def restore(self):
        self.lines = []
        if getattr(self, "job", None) and self.job[0] == 'hist':
            _hist_set(self.job, 0.0)

    def _end(self, context):
        if getattr(self, "_h", None) is not None:
            bpy.types.SpaceView3D.draw_handler_remove(self._h, 'WINDOW')
            self._h = None
        self.lines = []
        self.finish_ui(context)

    def cancel_all(self, context):
        self._end(context)
        return {'CANCELLED'}

    def commit(self, context):
        self._end(context)
        if abs(self.value) < 1e-9:
            return {'CANCELLED'}
        try:
            msg = self.build(context, self.value)
        except (RuntimeError, ValueError, ReferenceError, IndexError, np.linalg.LinAlgError) as ex:
            msg = str(ex) or "failed"
        if msg:
            self.report({'WARNING'}, "Gizmo: " + msg)
            return {'CANCELLED'}
        return {'FINISHED'}

    def build(self, context, d):
        vec = self.dir * d
        if self.job[0] == 'hist':
            _hist_set(self.job, d)                     # (déjà appliqué pendant le glissé : la valeur finale)
            return ""
        if self.job[0] == 'face':
            _k, name, fidx, sgn, nw = self.job
            obj = bpy.data.objects.get(name)
            if obj is None:
                return "the object is gone"
            target = sum((Vector(p) for P, _c in self.paths for p in P), Vector()) / max(1, sum(len(P) for P, _c in self.paths)) + vec
            bpy.ops.object.mode_set(mode='OBJECT')
            try:
                msg = push_pull_mesh(obj, fidx, d * sgn)
            finally:
                bpy.ops.object.mode_set(mode='EDIT')
            if not msg:                                 # la face déplacée reste sélectionnée : on peut continuer à la tirer
                try:
                    bm = bmesh.from_edit_mesh(obj.data)
                    nm = obj.matrix_world.to_3x3().inverted_safe().transposed()
                    tol = 1e-4 * max(1.0, max(obj.dimensions))
                    R = np.array([tuple(Vector(p) + vec) for P, _c in self.paths for p in P])
                    lo, hi = R.min(axis=0) - tol, R.max(axis=0) + tol
                    keep = []
                    for f in bm.faces:
                        c = obj.matrix_world @ f.calc_center_median()
                        if ((nm @ f.normal).normalized().dot(nw) > 0.999 and abs((c - target).dot(nw)) <= tol
                                and all(lo[i] <= c[i] <= hi[i] for i in range(3))):
                            keep.append(f)
                        f.select_set(False)
                    for f in keep:                      # après avoir tout désélectionné : sinon une face voisine la retire
                        f.select_set(True)
                    bm.select_flush_mode()
                    bmesh.update_edit_mesh(obj.data)
                except (ValueError, ReferenceError, RuntimeError):
                    pass
            return msg
        objs = [bpy.data.objects[n] for n in self.job[1] if n in bpy.data.objects]
        if self.pull == 'CUT':
            closed = [(P, c) for P, c in self.paths if c]
            msg, ncut, nadd = gumball_cut(context, objs, closed, vec, self.ctrl)
            if not msg:
                self.report({'INFO'}, f"Gizmo: {ncut} solid(s) cut, {nadd} extended")
            return msg
        groups = [[(P, c) for P, c in self.paths]]
        if any(not c for _P, c in self.paths):
            chained, left = chain_open_paths(self.paths)
            if left == 0:
                groups = [[pc] for pc in chained]
        made = 0
        for paths in nest_groups(groups):
            if not paths:
                continue
            cap = not self.ctrl                         # Ctrl / Cmd : résultat ouvert, sans bouchons (comme Rhino)
            if self.both:
                V, F = extrude_general(paths, vec, cap, True, 0.0, None)
            else:
                V, F = extrude_surface(paths, vec, cap)
            if len(F):
                smooth_and_clean(mesh_object_from_arrays(context, "Extrusion", V, F, Vector(paths[0][0][0]), True))
                made += 1
        if made:                                        # comme Rhino : la courbe reste sélectionnée, on peut continuer
            deselect_all_objects(context)
            for o in objs:
                o.select_set(True)
            context.view_layer.objects.active = objs[0]
        return "" if made else "nothing to extrude"


class DESSIN_GGT_gumball(bpy.types.GizmoGroup):
    bl_idname = "DESSIN_GGT_gumball"
    bl_label = "Gizmo"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'WINDOW'
    bl_options = {'3D', 'PERSISTENT'}

    @classmethod
    def poll(cls, context):
        try:
            if not context.scene.dessin.gumball or foreign_modal(context):
                return False
            from .core import toolbar_blender
            if toolbar_blender(context.area, context.screen):
                return False        # (vue passée aux outils de Blender par le W : ses propres gizmos, pas celui de Wanderer)
            if context.mode == 'OBJECT':
                if not context.selected_objects:
                    return False
            elif context.mode == 'EDIT_MESH':
                if not any(o.data.total_vert_sel > 0 for o in context.objects_in_mode_unique_data if o.type == 'MESH'):
                    return False
            elif context.mode == 'EDIT_CURVE':
                if not any(o.type == 'CURVE' for o in context.objects_in_mode_unique_data):
                    return False
            else:
                return False
            tool = context.workspace.tools.from_space_view3d_mode(context.mode, create=False)
        except (AttributeError, RuntimeError, TypeError):
            return False
        return tool is None or tool.idname in _GUMBALL_TOOLS or tool.idname in GUMBALL_TRANSFORM_TOOLS

    def setup(self, context):
        self.gz_move, self.gz_scale, self.gz_rot = [], [], []
        self.gz_ext = None
        for a in range(3):
            col = GUMBALL_COLORS[a]
            for store, kind, gtype, style in ((self.gz_move, 'MOVE', DESSIN_GT_gb_arrow.bl_idname, 'NORMAL'),
                                              (self.gz_scale, 'SCALE', DESSIN_GT_gb_arrow.bl_idname, 'BOX'),
                                              (self.gz_rot, 'ROTATE', DESSIN_GT_gb_arc.bl_idname, None)):
                gz = self.gizmos.new(gtype)
                props = gz.target_set_operator(DESSIN_OT_gumball.bl_idname)
                props.kind = kind
                props.axis = a
                _gz_set(gz, color=col, alpha=0.9, color_highlight=(1.0, 0.85, 0.2), alpha_highlight=1.0,
                        use_draw_modal=True, use_draw_scale=False, scale_basis=1.0)
                if style is not None:
                    gz.style = style
                    gz.shapes()
                _gz_set(gz, select_bias=1.0)
                store.append(gz)
        # carrés de déplacement dans un plan (comme Rhino) : créés à part, pour qu'une erreur ici ne retire jamais les flèches
        self.gz_plane = []
        try:
            for a in range(3):
                gz = self.gizmos.new(DESSIN_GT_gb_plane.bl_idname)
                props = gz.target_set_operator(DESSIN_OT_gumball.bl_idname)
                props.kind = 'PLANE'
                props.axis = a
                _gz_set(gz, color=GUMBALL_COLORS[a], alpha=0.55, color_highlight=(1.0, 0.85, 0.2), alpha_highlight=0.9,
                        use_draw_modal=True, use_draw_scale=False, scale_basis=1.0, select_bias=1.0)
                gz.hide = True
                self.gz_plane.append(gz)
        except Exception:
            self.gz_plane = []
        # sphère d'extrusion et trait de coupe (comme le Gizmo de Rhino) : créés à part, pour qu'une erreur ici ne retire
        # jamais les flèches
        self.gz_ext, self.gz_cut = [], []
        try:
            for a in range(3):
                for store, gtype, pull in ((self.gz_ext, DESSIN_GT_gb_dot.bl_idname, 'EXTRUDE'),
                                           (self.gz_cut, DESSIN_GT_gb_bar.bl_idname, 'CUT')):
                    gz = self.gizmos.new(gtype)
                    props = gz.target_set_operator(DESSIN_OT_gumball_pull.bl_idname)
                    props.pull = pull
                    props.axis = a
                    _gz_set(gz, color=GUMBALL_COLORS[a], alpha=1.0, color_highlight=(1.0, 0.85, 0.2), alpha_highlight=1.0,
                            use_draw_modal=False, use_draw_scale=False, scale_basis=1.0, select_bias=2.0)
                    gz.hide = True
                    store.append(gz)
        except Exception:
            self.gz_ext, self.gz_cut = [], []

    def place(self, context):
        frozen = gumball_frozen(context)            # transformation en cours : le Gizmo suit la sélection (Rhino)
        pivot, top = (frozen[0], [True]) if frozen is not None else gumball_selection_cached(context)
        rv3d, region = context.region_data, context.region
        planes = getattr(self, "gz_plane", [])
        every = self.gz_move + self.gz_scale + self.gz_rot + planes
        pulls = getattr(self, "gz_ext", []) + getattr(self, "gz_cut", [])
        if pivot is None or not top or rv3d is None or region is None:
            for gz in every + pulls:
                gz.hide = True
            return
        v = rv3d.perspective_matrix @ Vector((pivot.x, pivot.y, pivot.z, 1.0))
        proj = rv3d.window_matrix[0][0] or 1.0
        px = max(abs(v.w), 1e-6) / (0.5 * region.width * proj)      # unités monde par pixel au centre
        px *= gumball_k(context)
        axes = frozen[1] if frozen is not None else gumball_axes(context)
        reach = gumball_reach(context, pivot, axes, live=frozen is not None) if pref("gumball_reach") else None
        for a in range(3):
            d = axes[a]
            self.gz_move[a].matrix_basis = _axis_matrix(pivot, d, GUMBALL_PX * px)
            gb_place_scale(self.gz_scale[a], pivot, d, px, reach[a] if reach is not None else None, rv3d)
            bx, by = gb_plane_axes(axes, a)
            # arc de rotation : quart de cercle entre les deux poignées d'échelle (côté opposé aux flèches)
            self.gz_rot[a].matrix_basis = gb_frame_matrix(pivot, bx, by, d, GUMBALL_PX * GB_ARC_R * px)
            if planes:                          # carré de déplacement plan : dans l'angle des deux flèches
                planes[a].matrix_basis = gb_frame_matrix(pivot, bx, by, d, GUMBALL_PX * px)
        for gz in every:
            gz.hide = False
        gumball_yield_native(self, context, every, pulls)
        flat = gumball_flat_axes(context, axes)
        for a in flat:
            self.gz_scale[a].hide = True
        if gumball_no_scale(context):   # Sun seul : l'échelle ne lui fait rien, et sa poignée couvrait le point de direction
            for gz in self.gz_scale:
                gz.hide = True
        if gumball_typing():            # valeur tapée dans la bulle : seules les flèches de déplacement restent (Rhino)
            for gz in self.gz_scale + self.gz_rot + planes + pulls:
                gz.hide = True
            return
        if pulls:
            self.place_pulls(context, pivot, axes, px, rv3d)

    def place_pulls(self, context, pivot, axes, px, rv3d):
        """Sphère d'extrusion et trait de coupe : seulement sur les flèches où l'opération est possible."""
        try:
            info = gumball_pull_info(context, axes)
            eye = rv3d.view_rotation @ Vector((0.0, 0.0, 1.0))
            for a in range(3):
                d = axes[a]
                gz = self.gz_ext[a]
                gz.hide = a not in info["ext"]
                if not gz.hide:
                    gz.matrix_basis = Matrix.Translation(pivot + d * (GB_DOT_POS * GUMBALL_PX * px)) @ Matrix.Scale(GB_DOT_R * px, 4)
                gz = self.gz_cut[a]
                b = d.cross(eye)
                gz.hide = a not in info["cut"] or b.length < 1e-3       # flèche vue de bout : pas de trait
                if not gz.hide:
                    b.normalize()
                    R = Matrix((b, d, b.cross(d))).transposed().to_4x4()      # trait en travers de la flèche, face à la vue
                    gz.matrix_basis = Matrix.Translation(pivot + d * (GB_BAR_POS * GUMBALL_PX * px)) @ R @ Matrix.Scale(GB_BAR_L * px, 4)
        except Exception:
            for gz in self.gz_ext + self.gz_cut:
                gz.hide = True

    def refresh(self, context):
        self.place(context)

    def draw_prepare(self, context):
        self.place(context)
        alt_hover_light(self, context)
        try:
            sp = context.space_data
            if (native_gizmos_hidden() and not _NATIVE_GIZMOS["pending"]
                    and (sp.show_gizmo_object_translate or sp.show_gizmo_object_rotate or sp.show_gizmo_object_scale)):
                _NATIVE_GIZMOS["pending"] = True
                bpy.app.timers.register(_native_gizmos_off, first_interval=0.0)
        except (AttributeError, ReferenceError, RuntimeError):
            pass


def gb_reach_len(reach_world, px):
    """Longueur à l'écran (unités « longueur de flèche ») d'une poignée d'échelle qui va jusqu'au bord de l'objet."""
    return max(reach_world / (GUMBALL_PX * px), GB_REACH_MIN / GUMBALL_PX)


def gb_place_scale(gz, pivot, d, px, reach_world, rv3d):
    """Pose une poignée d'échelle à l'opposé de la flèche d. reach_world : distance jusqu'au bord de la sélection
    (poignée de Rhino : pointillé jusqu'au bord + carré) ; None : poignée courte de longueur fixe."""
    if reach_world is None:
        gz.matrix_basis = _axis_matrix(pivot, -d, GUMBALL_PX * 0.98 * px)
        _gz_set(gz, reach=None)
        return
    gz.matrix_basis = _axis_matrix(pivot, -d, GUMBALL_PX * px)
    inv = Vector((0.0, 0.0, 1.0)).rotation_difference(-d).inverted()
    q = rv3d.view_rotation
    right, up, fwd = inv @ (q @ Vector((1.0, 0.0, 0.0))), inv @ (q @ Vector((0.0, 1.0, 0.0))), inv @ (q @ Vector((0.0, 0.0, 1.0)))
    side = Vector((0.0, 0.0, 1.0)).cross(fwd)
    side = side.normalized() if side.length > 1e-4 else right.copy()       # poignée vue de bout : n'importe quel côté
    vecs = tuple(round(c, 2) for v in (right, up, side) for c in v)
    _gz_set(gz, reach=(round(gb_reach_len(reach_world, px) * GUMBALL_PX * 2.0) / (2.0 * GUMBALL_PX), vecs))


GB_NATIVE_TYPES = frozenset({'LIGHT', 'CAMERA', 'EMPTY'})   # objets qui ont leurs propres poignées dans Blender
GB_YIELD = 1.0e5        # recul du Gizmo pour le clic (unités de profondeur) : plus grand que la profondeur d'une scène


def gumball_yields(context):
    """L'objet actif (sélectionné) a ses propres poignées Blender : elles passent avant celles du Gizmo."""
    try:
        if context.mode != 'OBJECT':
            return False
        ob = context.view_layer.objects.active
        return ob is not None and ob.type in GB_NATIVE_TYPES and ob.select_get()
    except (AttributeError, ReferenceError, RuntimeError):
        return False


def gumball_yield_native(group, context, every, pulls):
    """Lampe, caméra, empty : Blender y pose ses propres poignées (direction du Sun, cône du Spot, taille de l'Area,
    focale...). Là où elles se superposent au Gizmo, c'est la poignée de Blender qui est saisie : le Gizmo passe
    derrière pour le clic (select_bias négatif) ; il reste devant pour tous les autres objets."""
    try:
        on = gumball_yields(context)
        if getattr(group, "_yield", None) == on:
            return
        group._yield = on
        off = -GB_YIELD if on else 0.0
        for gz in every:
            _gz_set(gz, select_bias=1.0 + off)
        for gz in pulls:
            _gz_set(gz, select_bias=2.0 + off)
    except (AttributeError, ReferenceError, RuntimeError, TypeError):
        pass


def gumball_no_scale(context):
    """La sélection n'est faite que de lampes Sun : leur échelle ne change rien (ni l'éclairage ni le dessin)."""
    try:
        if context.mode != 'OBJECT':
            return False
        sel = context.selected_objects
        return bool(sel) and all(o.type == 'LIGHT' and o.data.type == 'SUN' for o in sel)
    except (AttributeError, ReferenceError, RuntimeError):
        return False


_NATIVE_GIZMOS = {"pending": False}
_GZ_BASE = {}       # couleur d'origine des poignées éclairées par Wanderer (Alt maintenu)


def alt_hover_light(group, context):
    """Éclaire la poignée sous la souris quand Alt est maintenu (Blender ne le fait pas lui-même avec Alt)."""
    want = None
    h = _ALT_HOVER["handle"]
    try:
        if h is not None and context.area is not None and context.area.as_pointer() == _ALT_HOVER["area"]:
            lst = {'MOVE': group.gz_move, 'SCALE': group.gz_scale, 'ROTATE': group.gz_rot,
                   'PLANE': getattr(group, "gz_plane", [])}.get(h[0]) or []
            if h[1] < len(lst):
                want = lst[h[1]].as_pointer()
        for gz in group.gz_move + group.gz_scale + group.gz_rot + list(getattr(group, "gz_plane", [])):
            k = gz.as_pointer()
            if k == want:
                if k not in _GZ_BASE:
                    _GZ_BASE[k] = (tuple(gz.color), gz.alpha)
                    gz.color, gz.alpha = tuple(gz.color_highlight), gz.alpha_highlight
            elif k in _GZ_BASE:
                gz.color, gz.alpha = _GZ_BASE.pop(k)
    except (AttributeError, ReferenceError, TypeError, IndexError):
        pass


class DESSIN_OT_gumball_alt_hover(bpy.types.Operator):
    """Suit la souris tant qu'Alt est maintenu, pour éclairer la poignée du Gizmo qu'Alt + glisser va copier.
    Laisse toujours passer l'évènement (navigation, autres raccourcis)."""
    bl_description = "Follows the mouse while Alt is held, to highlight the Gizmo handle that Alt + drag will copy"
    bl_idname = "dessin.gumball_alt_hover"
    bl_label = "Gizmo handle under the mouse (Alt)"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        handle = None
        try:
            held = (event.value == 'PRESS') if event.type in {'LEFT_ALT', 'RIGHT_ALT'} else bool(event.alt)
            region = context.region
            if (held and pref("copy_key") == 'ALT' and not (event.shift or event.ctrl or event.oskey)
                    and region is not None and region.type == 'WINDOW'):
                handle = gumball_handle_at(context, event.mouse_region_x, event.mouse_region_y, region,
                                           context.region_data)
            area = context.area.as_pointer() if context.area is not None else 0
        except (AttributeError, ReferenceError, RuntimeError, TypeError):
            handle, area = None, 0
        if handle != _ALT_HOVER["handle"] or (handle is not None and area != _ALT_HOVER["area"]):
            _ALT_HOVER["handle"], _ALT_HOVER["area"] = handle, area
            try:
                tag_view(context.area)
            except (AttributeError, ReferenceError):
                pass
        return {'PASS_THROUGH'}


_TOOL_GIZMO = {"hidden": set()}       # vues 3D dont Wanderer a masqué le gizmo de l'outil actif (pour le rendre ensuite)


_EDIT_MODES = {'MESH': 'EDIT_MESH', 'CURVE': 'EDIT_CURVE', 'SURFACE': 'EDIT_SURFACE', 'ARMATURE': 'EDIT_ARMATURE'}


def tool_gizmo_sync(windows):
    """Masque le gizmo des outils Move / Rotate / Scale / Transform de Blender quand le Gizmo les remplace, et le rend dès
    qu'on change d'outil ou qu'on éteint le Gizmo. Ne touche qu'aux vues qu'il a lui-même modifiées."""
    for win in windows:
        try:
            act = win.view_layer.objects.active
            mode = act.mode if act is not None else 'OBJECT'
            if mode == 'EDIT':
                mode = _EDIT_MODES.get(act.type, 'EDIT_MESH')
            tool = win.workspace.tools.from_space_view3d_mode(mode, create=False)
            want_hide = (tool is not None and tool.idname in GUMBALL_TRANSFORM_TOOLS
                         and bool(getattr(win.scene.dessin, "gumball", False)))
            areas = win.screen.areas
        except (AttributeError, RuntimeError, ReferenceError, TypeError):
            continue
        for area in areas:
            try:
                if area.type != 'VIEW_3D':
                    continue
                sp = area.spaces.active
                key = sp.as_pointer()
                hide = want_hide
                if hide:
                    from .core import toolbar_blender
                    if toolbar_blender(area, win.screen):
                        hide = False     # vue passée aux outils de Blender (W) : le Gizmo n'y est pas, Blender garde le sien
                if (_NATIVE_GIZMOS.get("off") and key in _NATIVE_GIZMOS["off"]) or _screen_has_gz(win.screen):
                    from .core import toolbar_blender, _normal_area
                    if toolbar_blender(area, win.screen):
                        scr, k = _normal_area(area, win.screen)
                        if key in _NATIVE_GIZMOS.get("off", {}) or k in (scr.get(_GZ_KEY, {}) or {}):
                            native_gizmos_back(area, screen=win.screen)
                if hide and sp.show_gizmo_tool:
                    sp.show_gizmo_tool = False
                    _TOOL_GIZMO["hidden"].add(key)
                    area.tag_redraw()
                elif not hide and key in _TOOL_GIZMO["hidden"]:
                    sp.show_gizmo_tool = True
                    _TOOL_GIZMO["hidden"].discard(key)
                    area.tag_redraw()
            except (AttributeError, RuntimeError, ReferenceError):
                pass


def tool_gizmo_timer():
    try:
        tool_gizmo_sync(bpy.context.window_manager.windows)
    except (AttributeError, RuntimeError, ReferenceError):
        pass
    return 0.2


def tool_gizmo_restore():
    """À la désactivation de Wanderer : les gizmos d'outil masqués réapparaissent."""
    try:
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                if area.type == 'VIEW_3D' and area.spaces.active.as_pointer() in _TOOL_GIZMO["hidden"]:
                    area.spaces.active.show_gizmo_tool = True
    except (AttributeError, RuntimeError, ReferenceError):
        pass
    _TOOL_GIZMO["hidden"].clear()
    native_gizmos_back(all_views=True)




def _native_gizmos_off():
    """Coupe les gizmos Déplacer / Pivoter / Échelle de Blender (le Gizmo les remplace) dans toutes les vues 3D."""
    _NATIVE_GIZMOS["pending"] = False
    if not native_gizmos_hidden():
        return None
    try:
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                if area.type != 'VIEW_3D':
                    continue
                from .core import toolbar_blender
                if toolbar_blender(area, win.screen):
                    continue            # (vue aux outils de Blender : ses gizmos restent ceux que l'on y a choisis)
                for sp in area.spaces:
                    if sp.type == 'VIEW_3D':
                        for attr in ("show_gizmo_object_translate", "show_gizmo_object_rotate", "show_gizmo_object_scale"):
                            if getattr(sp, attr, False):
                                setattr(sp, attr, False)
                                _NATIVE_GIZMOS.setdefault("off", {}).setdefault(sp.as_pointer(), set()).add(attr)
                                _gz_off_store(win.screen, area, attr)
    except (AttributeError, RuntimeError, ReferenceError):
        pass
    return None


_GZ_KEY = "wd_gizmos_off"      # sur l'écran : gizmos d'objet coupés par Wanderer, par vue (gardé dans le fichier)


def _screen_has_gz(screen):
    try:
        return _GZ_KEY in screen
    except (TypeError, AttributeError, ReferenceError):
        return False


def _gz_off_store(screen, area, attr):
    try:
        from .core import _normal_area
        scr, k = _normal_area(area, screen)
        if k is None:
            return
        d = dict(scr.get(_GZ_KEY, {}) or {})
        cur = set(str(d.get(k, "")).split(",")) - {""}
        cur.add(attr)
        d[k] = ",".join(sorted(cur))
        scr[_GZ_KEY] = d
    except (AttributeError, ReferenceError, RuntimeError, TypeError):
        pass


def _gz_off_take(screen, area):
    """Gizmos coupés gardés sur l'écran pour cette vue (et effacés) : utile après réouverture du fichier."""
    try:
        from .core import _normal_area
        scr, k = _normal_area(area, screen)
        d = dict(scr.get(_GZ_KEY, {}) or {})
        raw = d.pop(k, "") if k is not None else ""
        scr[_GZ_KEY] = d
        return set(str(raw).split(",")) - {""}
    except (AttributeError, ReferenceError, RuntimeError, TypeError):
        return set()


def native_gizmos_back(area=None, all_views=False, screen=None):
    """Rend aux vues les gizmos Déplacer / Pivoter / Échelle de Blender que Wanderer y avait coupés : à la vue passée aux
    outils de Blender par le W (ou à toutes, à la désactivation de l'add-on), comme si l'add-on n'était pas là."""
    off = _NATIVE_GIZMOS.setdefault("off", {})
    try:
        if area is not None:
            pairs = [(area, screen)]
        else:
            pairs = [(a, w.screen) for w in bpy.context.window_manager.windows for a in w.screen.areas]
        for a, scr in pairs:
            if a is None or a.type != 'VIEW_3D':
                continue
            saved = _gz_off_take(scr, a) if scr is not None else set()
            for sp in a.spaces:
                if sp.type != 'VIEW_3D':
                    continue
                attrs = set(off.pop(sp.as_pointer(), None) or ()) | (saved if sp == a.spaces.active else set())
                for attr in attrs:
                    if hasattr(sp, attr):
                        setattr(sp, attr, True)
            a.tag_redraw()
    except (AttributeError, RuntimeError, ReferenceError):
        pass
    if all_views:
        off.clear()


def native_gizmos_hidden():
    """Les gizmos natifs sont masqués (le Gizmo les remplace) tant qu'aucun outil Move / Rotate / Scale / Transform de Blender n'est affiché."""
    return not any(pref(k) for k in ("show_tool_move", "show_tool_rotate", "show_tool_scale", "show_tool_transform"))


def _update_native_gizmos():
    """Réglage « Hide Blender's gizmos » : coché = on les coupe tout de suite ; décoché = on les réaffiche dans toutes les vues 3D."""
    on = native_gizmos_hidden()
    try:
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                if area.type != 'VIEW_3D':
                    continue
                for sp in area.spaces:
                    if sp.type == 'VIEW_3D':
                        for attr in ("show_gizmo_object_translate", "show_gizmo_object_rotate", "show_gizmo_object_scale"):
                            if hasattr(sp, attr):
                                setattr(sp, attr, not on)
                area.tag_redraw()
    except (AttributeError, RuntimeError, ReferenceError):
        pass


EXT_BALL_ENABLED = False   # poignée d'extrusion orange du Gizmo : retirée pour l'instant (clic non fiable)
EXT_BALL_R = 5.0      # rayon de la boule d'extrusion (pixels, avant échelle de l'interface)


def ext_ball_px():
    return EXT_BALL_R * px_scale(0.3)      # échelle atténuée : sur écran Retina la boule restait énorme
_EXT_BALL = {"handle": None, "hover": False}


# Commandes modales de Blender qui travaillent sur la géométrie (Move, Rotate, Loop Cut, Knife, Bevel...) : pendant qu'elles
# tournent, le Gizmo s'efface. Les autres opérateurs modaux ne comptent pas : certains add-ons en laissent un tourner en
# permanence (la barre d'assets de BlenderKit, par exemple), et le Gizmo ne s'affichait alors plus jamais.
_EDIT_MODAL_PREFIXES = ("TRANSFORM_OT", "MESH_OT", "CURVE_OT", "OBJECT_OT", "ARMATURE_OT", "SCULPT_OT", "UV_OT",
                        "GPENCIL_OT", "GREASE_PENCIL_OT", "VIEW3D_OT_ruler", "VIEW3D_OT_edit_mesh_extrude", "VIEW3D_OT_select_box")


def foreign_modal(context):
    """True si une commande modale de Blender qui modifie la géométrie (Loop Cut, Knife, Bevel, Move...) est en cours : le
    Gizmo s'efface alors et ne touche pas au maillage en édition pendant qu'elle travaille."""
    try:
        for op in context.window.modal_operators:
            idn = op.bl_idname
            if idn.startswith("DESSIN_OT") or "blenderkit" in idn.lower():
                continue
            if idn.startswith(_EDIT_MODAL_PREFIXES):
                return True
    except (AttributeError, RuntimeError, ReferenceError):
        pass
    return False


def extrude_ball_pos(context, region=None, rv3d=None):
    """Position écran (région, pixels) de la boule d'extrusion, ou None quand elle n'est pas affichée.
    Elle est sur la flèche du Gizmo la plus proche de la normale des faces / arêtes sélectionnées."""
    if not EXT_BALL_ENABLED:
        return None
    try:
        if context.mode != 'EDIT_MESH' or not context.scene.dessin.gumball or foreign_modal(context):
            return None
        tool = context.workspace.tools.from_space_view3d_mode(context.mode, create=False)
        if tool is not None and tool.idname not in _GUMBALL_TOOLS and tool.idname not in GUMBALL_TRANSFORM_TOOLS:
            return None
        rv3d = rv3d or context.region_data
        region = region or context.region
        if rv3d is None or region is None or region.type != 'WINDOW':
            return None
        nf, ne = extrude_info(context)
        if not (nf or ne):
            return None
        pivot, top = gumball_selection_cached(context)
        if pivot is None or not top:
            return None
        nd = extrude_direction(context) or Vector((0.0, 0.0, 1.0))
    except (AttributeError, RuntimeError, ReferenceError, TypeError):
        return None
    v = rv3d.perspective_matrix @ Vector((pivot.x, pivot.y, pivot.z, 1.0))
    proj = rv3d.window_matrix[0][0] or 1.0
    px = max(abs(v.w), 1e-6) / (0.5 * region.width * proj) * gumball_k(context)
    axis = max(range(3), key=lambda k: abs(AXES3[k].dot(nd)))
    a_dir = AXES3[axis] * (1.0 if AXES3[axis].dot(nd) >= 0 else -1.0)
    line = a_dir if a_dir.dot(nd) > 0.966 else nd       # normale oblique : sur la normale elle-même
    return project_px(rv3d, region, pivot + line * (0.45 * GUMBALL_PX * px))


def draw_extrude_ball():
    context = bpy.context
    pos = extrude_ball_pos(context)
    if pos is None:
        return
    r = ext_ball_px()
    shader = get_shader('2D')
    gpu.state.blend_set('ALPHA')
    shader.bind()
    n = 28
    ring = [(pos.x + r * math.cos(TAU * i / n), pos.y + r * math.sin(TAU * i / n)) for i in range(n)]
    fan = []
    for i in range(n):
        fan += [(pos.x, pos.y), ring[i], ring[(i + 1) % n]]
    col = (1.0, 0.85, 0.3, 1.0) if _EXT_BALL["hover"] else (1.0, 0.65, 0.12, 1.0)
    shader.uniform_float("color", col)
    batch_for_shader(shader, 'TRIS', {"pos": fan}).draw(shader)
    shader.uniform_float("color", (1.0, 1.0, 1.0, 0.9))
    gpu.state.line_width_set(1.5)
    batch_for_shader(shader, 'LINE_LOOP', {"pos": ring}).draw(shader)
    gpu.state.line_width_set(1.0)
    gpu.state.blend_set('NONE')


def extrude_ball_hit(context, mx, my, region=None, rv3d=None):
    """True si le point (région) tombe sur la boule d'extrusion."""
    pos = extrude_ball_pos(context, region, rv3d)
    return pos is not None and (pos - Vector((mx, my))).length <= ext_ball_px() + 4.0 * px_scale(0.5)


def gumball_handle_at(context, mx, my, region, rv3d):
    """(type, axe) de la poignée du Gizmo sous le point (région, pixels), ou None.
    Sert quand Alt est maintenu : Blender n'active alors pas toujours les poignées lui-même."""
    try:
        if not context.scene.dessin.gumball or foreign_modal(context):
            return None
        pivot, top = gumball_selection_cached(context)
    except (AttributeError, RuntimeError, ReferenceError, TypeError):
        return None
    if pivot is None or not top or rv3d is None or region is None:
        return None
    v = rv3d.perspective_matrix @ Vector((pivot.x, pivot.y, pivot.z, 1.0))
    proj = rv3d.window_matrix[0][0] or 1.0
    px = max(abs(v.w), 1e-6) / (0.5 * region.width * proj) * gumball_k(context)
    m = Vector((mx, my))
    sp = project_px(rv3d, region, pivot)
    if sp is None:
        return None
    sc = px_scale()
    best, best_d = None, 1e9

    def seg_dist(a, b):
        ab = b - a
        l2 = ab.length_squared
        t = 0.0 if l2 < 1e-9 else max(0.0, min(1.0, (m - a).dot(ab) / l2))
        return (a + ab * t - m).length

    axes = gumball_axes(context)
    flat = gumball_flat_axes(context, axes)
    if gumball_no_scale(context):
        flat = frozenset(range(3))
    reach = gumball_reach(context, pivot, axes) if pref("gumball_reach") else None
    for a in range(3):
        d = axes[a]
        tip = project_px(rv3d, region, pivot + d * (GUMBALL_PX * px))
        if tip is not None:
            dist = seg_dist(sp, tip)
            if dist <= 9.0 * sc and dist < best_d:
                best, best_d = ('MOVE', a), dist
        if reach is not None:               # poignée jusqu'au bord de l'objet : seul le carré du bout se saisit
            tip2 = project_px(rv3d, region, pivot - d * (gb_reach_len(reach[a], px) * GUMBALL_PX * px))
            dist = (tip2 - m).length if tip2 is not None else 1e9
        else:
            tip2 = project_px(rv3d, region, pivot - d * (GUMBALL_PX * 0.98 * px))
            dist = seg_dist(sp, tip2) if tip2 is not None else 1e9
        if tip2 is not None and a not in flat:
            if dist <= 9.0 * sc and dist < best_d:
                best, best_d = ('SCALE', a), dist
        bu, bv = gb_plane_axes(axes, a)
        R = GUMBALL_PX * GB_ARC_R * px
        ring = [project_px(rv3d, region, pivot + (bu * x + bv * y) * R) for x, y, _z in gb_arc_points()]
        quad = [project_px(rv3d, region, pivot + (bu * x + bv * y) * (GUMBALL_PX * px)) for x, y, _z in gb_plane_quad()]
        if all(q is not None for q in quad):
            # carré de déplacement plan : la souris est dedans (même côté de ses quatre bords)
            sgn = [(quad[(i + 1) % 4] - quad[i]).cross(m - quad[i]) for i in range(4)]
            if (all(s_ >= 0 for s_ in sgn) or all(s_ <= 0 for s_ in sgn)) and best_d > 4.0 * sc:
                best, best_d = ('PLANE', a), 4.0 * sc
        for q0, q1 in zip(ring, ring[1:]):
            if q0 is None or q1 is None:
                continue
            dist = seg_dist(q0, q1)
            if dist <= 6.0 * sc and dist < best_d - 3.0 * sc:     # une flèche garde la priorité près du centre
                best, best_d = ('ROTATE', a), dist
    return best


class DESSIN_PT_gumball(bpy.types.Panel):
    bl_label = "Gizmo"
    bl_idname = "DESSIN_PT_gumball"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Wanderer"

    def draw(self, context):
        col = self.layout.column()
        col.prop(context.scene.dessin, "gumball")
        col.prop(context.scene.dessin, "gumball_size", slider=True)
        try:
            sysp = context.preferences.system
            col.label(text=f"Screen scale detected: x{px_scale():.2f}  (dpi {sysp.dpi}, pixel size {sysp.pixel_size:g})")
        except (AttributeError, ReferenceError):
            pass
        stp = pref("gumball_step")
        if pref("gumball_rot90"):
            col.label(text=f"Arrows: move  ·  arcs: rotate ({stp}° steps, Shift: free)  ·  boxes: scale")
        else:
            col.label(text=f"Arrows: move  ·  arcs: rotate (free, Shift: {stp}° steps)  ·  boxes: scale")
        col.label(text="Edit mode, face / edge selected: orange ball = extrude")
        col.label(text="Drag, or click then type the value")


OSNAP_BAR = (("end", "End"), ("near", "Near"), ("point", "Point"), ("mid", "Mid"), ("cen", "Cen"), ("int", "Int"),
             ("perp", "Perp"), ("tan", "Tan"), ("quad", "Quad"), ("knot", "Knot"), ("vertex", "Vertex"), ("project", "Project"))


def main_view3d(context):
    """(fenêtre, zone, région WINDOW) du plus grand viewport 3D de la fenêtre (la barre d'état n'en est pas un)."""
    try:
        win = context.window
        best = None
        for a in win.screen.areas:
            if a.type == 'VIEW_3D':
                if best is None or a.width * a.height > best.width * best.height:
                    best = a
        if best is None:
            return None, None, None
        return win, best, next((r for r in best.regions if r.type == 'WINDOW'), None)
    except (AttributeError, ReferenceError):
        return None, None, None


def statusbar_osnap(self, context):
    """Barre OSnap à gauche de la barre d'état de Blender (cases à cocher, comme dans Rhino)."""
    try:
        st = context.scene.dessin
    except (AttributeError, ReferenceError):
        return
    one = oneshot_shown()
    row = self.layout.row(align=True)
    row.label(text="OSnap")
    sub = row.row(align=True)
    sub.active = one or not st.osnap_disable        # F3 : cases grisées (elles restent cliquables)
    for key, label in OSNAP_BAR:
        # cases en boutons : l'opérateur voit la touche Maj (Maj + clic = accrochage ponctuel, comme Rhino). Maj tenu
        # au-dessus de la barre : toutes paraissent décochées ; seuls les accrochages ponctuels cliqués sont cochés
        on = osnap_shown(st, key)
        try:
            sub.operator("dessin.osnap_set", text=label, icon='CHECKBOX_HLT' if on else 'CHECKBOX_DEHLT', emboss=False).key = key
        except (AttributeError, TypeError, RuntimeError):
            sub.prop(st, "osnap_" + key, text=label)        # opérateur absent (module en cours d'arrêt) : la case d'origine
    if one:
        # l'indication vient APRÈS les cases : elles ne bougent pas sous la souris quand Maj les décoche
        row.label(text=tr_text("one shot"))
    self.layout.separator(factor=2.0)


def _late_imports():
    """Noms définis dans des modules chargés après celui-ci : ils ne servent qu'à l'exécution des outils."""
    global _boundary_rings, pp_boundary, pp_draw_cb, pp_region, push_pull_mesh, solid_boolean, write_solid
    from .pushpull import (
        _boundary_rings, pp_boundary, pp_draw_cb, pp_region, push_pull_mesh, solid_boolean, write_solid,
    )
