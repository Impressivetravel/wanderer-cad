# SPDX-License-Identifier: GPL-3.0-or-later
"""Smash, Squish, SquishBack et FlowAlongSrf (issue #52), comme dans Rhino.

Wanderer travaille en maillages : le patron suit les faces de la surface, sa précision dépend de leur densité.
- Smash : patron à plat par le dépliage UV de Blender (Angle Based), remis à l'échelle de l'aire réelle.
- Squish : même départ (Minimum Stretch quand Blender l'a), puis le patron se détend comme une matière, par des ressorts
  (le principe du tissu de Blender) : tension, compression et cisaillement comme réglages de matière.
- SquishBack : ce qui est dessiné sur un patron revient sur la forme 3D (chaque point retrouve son triangle).
- FlowAlongSrf : des objets posés sur une surface de base plane sont plaqués sur une surface d'arrivée.

Un patron garde, sommet par sommet, la position 3D et la normale de la surface d'origine (attributs wd_src et wd_src_n) :
SquishBack ne dépend donc plus de la surface d'origine, même si elle a bougé ou a été supprimée."""

import math

import bmesh
import bpy
import numpy as np
from mathutils import Vector, geometry
from mathutils.bvhtree import BVHTree

from .core import _link_object, drawing_axis, plane_axes, plane_origin
from .cplane import cmd_log, nothing_done
from .hatch import _select_only

PATTERN_KEY = "wd_flat"          # propriété des objets patrons
SRC_CO = "wd_src"                # attribut : position 3D (monde) du point d'origine
SRC_N = "wd_src_n"               # attribut : normale 3D (monde) au point d'origine

SQUISH_MATERIALS = (
    ('FABRIC', "Fabric", "Stretches and shears easily, resists compression a little (cloth, canvas)", 0),
    ('LEATHER', "Leather", "Stretches a little, hardly compresses (leather, vinyl, thick foam)", 1),
    ('STIFF', "Stiff sheet", "Barely stretches or compresses: sheet metal, paper, card (close to the true lengths)", 2),
    ('CUSTOM', "Custom", "Your own tension, compression and shear", 3),
)
# tension, compression, cisaillement : seuls les rapports comptent (aucune force extérieure, le patron cherche son équilibre)
_SQUISH_PRESETS = {'FABRIC': (15.0, 15.0, 3.0), 'LEATHER': (20.0, 60.0, 15.0), 'STIFF': (80.0, 80.0, 80.0)}


# --------------------------------------------------------------------------
# Lecture des surfaces
# --------------------------------------------------------------------------

def _surface_data(obj, depsgraph):
    """Maillage évalué de obj en coordonnées monde : (V (n,3), polygones [[i...]], normales des sommets (n,3)) ou None."""
    try:
        ev = obj.evaluated_get(depsgraph)
        me = ev.to_mesh()
    except (RuntimeError, AttributeError):
        return None
    try:
        if me is None or not me.polygons:
            return None
        mw = obj.matrix_world
        nm = mw.to_3x3().inverted_safe().transposed()
        V = np.array([tuple(mw @ v.co) for v in me.vertices], dtype=np.float64)
        N = np.array([tuple((nm @ v.normal).normalized()) for v in me.vertices], dtype=np.float64)
        polys = [list(p.vertices) for p in me.polygons]
        return V, polys, N
    finally:
        try:
            ev.to_mesh_clear()
        except (RuntimeError, AttributeError):
            pass


def _is_closed(V, polys):
    """Surface fermée (aucune arête libre) : le dépliage a besoin d'une couture."""
    count = {}
    for p in polys:
        for k in range(len(p)):
            e = (min(p[k], p[k - 1]), max(p[k], p[k - 1]))
            count[e] = count.get(e, 0) + 1
    return all(c >= 2 for c in count.values())


def _tri_area(A, B, C):
    return 0.5 * np.linalg.norm(np.cross(B - A, C - A), axis=-1)


def _triangulate(polys):
    tris, owner = [], []
    for fi, p in enumerate(polys):
        for k in range(1, len(p) - 1):
            tris.append((p[0], p[k], p[k + 1]))
            owner.append(fi)
    return np.array(tris, dtype=np.int64).reshape(-1, 3), owner


# --------------------------------------------------------------------------
# Dépliage UV (objet temporaire)
# --------------------------------------------------------------------------

def _temp_object(context, name, verts, polys):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(p) for p in verts], [], [tuple(f) for f in polys])
    me.update()
    ob = bpy.data.objects.new(name, me)
    context.scene.collection.objects.link(ob)
    return ob


def _remove_temp(ob):
    me = ob.data
    try:
        bpy.data.objects.remove(ob, do_unlink=True)
    except (ReferenceError, RuntimeError):
        pass
    try:
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)
    except (ReferenceError, RuntimeError):
        pass


def _uv_unwrap(context, V, polys, method):
    """Déplie (V, polys) avec l'opérateur UV de Blender. Retourne, par coin de face, les coordonnées UV : liste de listes
    (une par polygone) de Vector 2D, ou None."""
    ob = _temp_object(context, "wd_flatten_tmp", V, polys)
    vl = context.view_layer
    prev_active = vl.objects.active
    prev_sel = [o for o in context.selected_objects]
    try:
        for o in prev_sel:
            o.select_set(False)
        ob.select_set(True)
        vl.objects.active = ob
        ob.data.uv_layers.new(name="wd_flat")
        methods = {m.identifier for m in bpy.ops.uv.unwrap.get_rna_type().properties["method"].enum_items}
        if method not in methods:
            method = 'ANGLE_BASED'
        with context.temp_override(active_object=ob, object=ob, selected_objects=[ob], selected_editable_objects=[ob]):
            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.select_all(action='SELECT')
            bpy.ops.uv.unwrap(method=method, margin=0.0)
            bpy.ops.object.mode_set(mode='OBJECT')
        uv = ob.data.uv_layers.active.data
        out = []
        for p in ob.data.polygons:
            out.append([Vector(uv[li].uv) for li in p.loop_indices])
        return out
    except (RuntimeError, AttributeError, KeyError):
        return None
    finally:
        try:
            if ob.mode != 'OBJECT':
                with context.temp_override(active_object=ob, object=ob):
                    bpy.ops.object.mode_set(mode='OBJECT')
        except (RuntimeError, ReferenceError, AttributeError):
            pass
        _remove_temp(ob)
        for o in prev_sel:
            try:
                o.select_set(True)
            except ReferenceError:
                pass
        try:
            vl.objects.active = prev_active
        except ReferenceError:
            pass


def flat_pattern(context, V, polys, N, method):
    """Patron à plat de la surface : (P2 (k,2), faces [[k...]], S3 (k,3), SN (k,3)) où chaque point du patron garde son
    point 3D d'origine (les sommets sur une couture sont dédoublés), ou (None, message)."""
    if _is_closed(V, polys):
        return None, "closed surface: open it first (cut it, or mark a seam in Edit Mode)"
    uvs = _uv_unwrap(context, V, polys, method)
    if uvs is None:
        return None, "Blender could not unwrap this surface"
    key, P2, S3, SN, faces = {}, [], [], [], []
    for p, cuv in zip(polys, uvs):
        f = []
        for vi, uv in zip(p, cuv):
            k = (vi, round(uv.x, 7), round(uv.y, 7))
            if k not in key:
                key[k] = len(P2)
                P2.append((uv.x, uv.y))
                S3.append(V[vi])
                SN.append(N[vi])
            f.append(key[k])
        faces.append(f)
    P2 = np.array(P2, dtype=np.float64)
    S3 = np.array(S3, dtype=np.float64)
    tris, _o = _triangulate(faces)
    a3 = _tri_area(S3[tris[:, 0]], S3[tris[:, 1]], S3[tris[:, 2]]).sum()
    P3 = np.hstack((P2, np.zeros((len(P2), 1))))
    a2 = _tri_area(P3[tris[:, 0]], P3[tris[:, 1]], P3[tris[:, 2]]).sum()
    if a2 <= 1e-18 or a3 <= 1e-18:
        return None, "the surface has no area"
    P2 *= math.sqrt(a3 / a2)                   # même aire que la surface 3D
    return (P2, faces, S3, np.array(SN, dtype=np.float64)), ""


def grid_pattern(obj, depsgraph):
    """Patron « en grille » d'une surface faite de quadrilatères en lignes et colonnes (ruban, surface balayée, courbe
    extrudée) : la grille est redressée en rectangle, chaque case garde sa place. Les longueurs sont celles mesurées le
    long des lignes (moyenne) et des colonnes : une surface qui se courbe dans deux directions s'étire un peu, mais suit
    son ruban, comme le paramétrage U / V de Rhino. Retourne (P2, faces, S3, SN) ou (None, message)."""
    from .rhino_commands import mesh_grid
    try:
        ev = obj.evaluated_get(depsgraph)
        me = ev.to_mesh()
    except (RuntimeError, AttributeError):
        return None, "no mesh"
    bm = bmesh.new()
    try:
        bm.from_mesh(me)
        bm.verts.ensure_lookup_table()
        g = mesh_grid(bm)
        if g is None:
            return None, "the surface is not a grid of quads in rows and columns"
        rows, closed = g
        mw = obj.matrix_world
        nm = mw.to_3x3().inverted_safe().transposed()
        bm.normal_update()
        G = np.array([[tuple(mw @ v.co) for v in r] for r in rows], dtype=np.float64)          # (R, C, 3)
        GN = np.array([[tuple((nm @ v.normal).normalized()) for v in r] for r in rows], dtype=np.float64)
    finally:
        bm.free()
        try:
            ev.to_mesh_clear()
        except (RuntimeError, AttributeError):
            pass
    if closed:                                   # ligne fermée (cylindre ouvert) : la couture est dédoublée
        G = np.concatenate([G, G[:, :1]], axis=1)
        GN = np.concatenate([GN, GN[:, :1]], axis=1)
    R, Cn = G.shape[0], G.shape[1]
    du = np.linalg.norm(np.diff(G, axis=1), axis=2).mean(axis=0)          # longueur moyenne de chaque colonne de cases
    dv = np.linalg.norm(np.diff(G, axis=0), axis=2).mean(axis=1)
    su = np.concatenate([[0.0], np.cumsum(du)])
    sv = np.concatenate([[0.0], np.cumsum(dv)])
    P2 = np.array([(su[i], sv[j]) for j in range(R) for i in range(Cn)], dtype=np.float64)
    S3 = G.reshape(-1, 3)
    SN = GN.reshape(-1, 3)
    faces = [[j * Cn + i, j * Cn + i + 1, (j + 1) * Cn + i + 1, (j + 1) * Cn + i]
             for j in range(R - 1) for i in range(Cn - 1)]
    if su[-1] <= 1e-12 or sv[-1] <= 1e-12:
        return None, "the surface has no area"
    return (P2, faces, S3, SN), ""


def squish_relax(context, P2, faces, S3, tension, compression, shear, iterations=400):
    """Détend le patron comme une matière, par des ressorts (même principe que le tissu de Blender) : chaque arête veut
    retrouver sa longueur 3D, avec une raideur de tension quand elle est trop longue et de compression quand elle est trop
    courte ; les diagonales des quadrangles jouent le cisaillement. Calculé à plat, le patron ne peut pas gondoler hors du
    plan (la simulation de tissu de Blender, elle, faisait flamber le patron). Retourne P2 détendu, ou None."""
    S3 = np.asarray(S3, dtype=np.float64)
    pairs, kind = {}, {}
    for f in faces:
        n = len(f)
        for k in range(n):
            e = (min(f[k], f[k - 1]), max(f[k], f[k - 1]))
            pairs[e] = 0
        if n == 4:
            for e in ((f[0], f[2]), (f[1], f[3])):
                e = (min(e), max(e))
                pairs.setdefault(e, 1)
    if not pairs:
        return None
    E = np.array(list(pairs.keys()), dtype=np.int64)
    T = np.array(list(pairs.values()), dtype=np.int64)          # 0 : arête, 1 : diagonale (cisaillement)
    L = np.linalg.norm(S3[E[:, 1]] - S3[E[:, 0]], axis=1)
    kmax = max(tension, compression, shear, 1e-9)
    kt, kc, ks = tension / kmax, compression / kmax, shear / kmax
    P = np.array(P2, dtype=np.float64)
    n = len(P)
    deg = np.bincount(E.ravel(), minlength=n).astype(np.float64)
    deg[deg == 0] = 1.0
    for _it in range(iterations):
        d = P[E[:, 1]] - P[E[:, 0]]
        l = np.linalg.norm(d, axis=1)
        l[l < 1e-12] = 1e-12
        diff = l - L
        k = np.where(T == 1, ks, np.where(diff > 0, kt, kc))
        corr = (0.5 * k * diff / l)[:, None] * d
        acc = np.zeros_like(P)
        np.add.at(acc, E[:, 0], corr)
        np.add.at(acc, E[:, 1], -corr)
        P += 0.9 * acc / deg[:, None]
        if not np.isfinite(P).all():
            return None
    return P


# --------------------------------------------------------------------------
# Objet patron
# --------------------------------------------------------------------------

def _place_frame(context, obj_list_bounds):
    """Repère du plan de construction et point de départ à droite des objets."""
    try:
        axis = drawing_axis(context.region_data) if context.region_data is not None else 2
    except (AttributeError, ReferenceError, TypeError):
        axis = 2
    u, v, n = plane_axes(axis)
    o0 = plane_origin(axis)
    us = [(p - o0).dot(u) for p in obj_list_bounds]
    vs = [(p - o0).dot(v) for p in obj_list_bounds]
    gap = 0.1 * max(max(us) - min(us), max(vs) - min(vs), 1e-6)
    base = o0 + u * (max(us) + gap) + v * min(vs)
    return u, v, n, base


def build_pattern(context, name, P2, faces, S3, SN, u, v, n, base, src_name, kind, stretch=True):
    """Crée l'objet patron (sommets dans le plan u, v à partir de base) et y range les points d'origine."""
    x0, y0 = P2[:, 0].min(), P2[:, 1].min()
    W = [base + u * (p[0] - x0) + v * (p[1] - y0) for p in P2]
    org = W[0]
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(w - org) for w in W], [], [tuple(f) for f in faces])
    me.update()
    a = me.attributes.new(SRC_CO, 'FLOAT_VECTOR', 'POINT')
    a.data.foreach_set("vector", S3.astype(np.float32).ravel())
    b = me.attributes.new(SRC_N, 'FLOAT_VECTOR', 'POINT')
    b.data.foreach_set("vector", SN.astype(np.float32).ravel())
    if stretch:
        _stretch_colors(me, faces, P2, S3)
    obj = _link_object(context, name, me)
    obj.location = org
    obj[PATTERN_KEY] = kind
    obj["wd_flat_src"] = src_name
    obj["wd_flat_n"] = tuple(n)
    return obj


def _stretch_colors(me, faces, P2, S3):
    """Couleur selon l'étirement de chaque face (aire à plat / aire 3D) : bleu comprimé, blanc juste, rouge étiré
    (±20 % et plus : couleur pleine). Affichée avec l'ombrage Solid > Attribute."""
    P3 = np.hstack((P2, np.zeros((len(P2), 1))))
    col = me.color_attributes.new("Stretch", 'BYTE_COLOR', 'CORNER')
    vals = []
    for f in faces:
        a2 = a3 = 0.0
        for k in range(1, len(f) - 1):
            a2 += float(_tri_area(P3[f[0]], P3[f[k]], P3[f[k + 1]]))
            a3 += float(_tri_area(S3[f[0]], S3[f[k]], S3[f[k + 1]]))
        r = (a2 / a3 - 1.0) if a3 > 1e-18 else 0.0
        t = max(-1.0, min(1.0, r / 0.2))
        if t >= 0:
            c = (1.0, 1.0 - t, 1.0 - t, 1.0)
        else:
            c = (1.0 + t, 1.0 + t, 1.0, 1.0)
        vals.extend(c * len(f))
    col.data.foreach_set("color", vals)
    try:
        me.color_attributes.active_color = col
    except (AttributeError, TypeError):
        pass


def _pattern_arrays(obj):
    """(points du patron monde (k,3), triangles (t,3), S3 (k,3), SN (k,3), normale du plan) ou None."""
    me = obj.data
    if SRC_CO not in me.attributes or SRC_N not in me.attributes:
        return None
    k = len(me.vertices)
    S3 = np.empty(k * 3, dtype=np.float32)
    me.attributes[SRC_CO].data.foreach_get("vector", S3)
    SN = np.empty(k * 3, dtype=np.float32)
    me.attributes[SRC_N].data.foreach_get("vector", SN)
    mw = obj.matrix_world
    P = np.array([tuple(mw @ v.co) for v in me.vertices], dtype=np.float64)
    tris, _o = _triangulate([list(p.vertices) for p in me.polygons])
    n = Vector(obj.get("wd_flat_n", (0.0, 0.0, 1.0)))
    n = (mw.to_3x3() @ n).normalized() if n.length > 0 else Vector((0, 0, 1))
    return P, tris, S3.reshape(-1, 3).astype(np.float64), SN.reshape(-1, 3).astype(np.float64), n


class _Mapper:
    """Envoie un point posé sur (ou au-dessus d') un patron plan vers la surface 3D : triangle le plus proche, mêmes
    coordonnées barycentriques sur le triangle 3D, hauteur au-dessus du plan reportée le long de la normale."""

    def __init__(self, P, tris, S3, SN, n):
        self.P, self.tris, self.S3, self.SN, self.n = P, tris, S3, SN, n
        self.bvh = BVHTree.FromPolygons([tuple(p) for p in P], [tuple(t) for t in tris])

    def map(self, p):
        p = Vector(p)
        loc, _nrm, ti, _d = self.bvh.find_nearest(p)
        if loc is None or ti is None:
            return p
        a, b, c = self.tris[ti]
        A, B, C = (Vector(self.P[a]), Vector(self.P[b]), Vector(self.P[c]))
        h = (p - loc).dot(self.n)
        q = p - self.n * h                                    # point ramené dans le plan du patron
        w = geometry.barycentric_transform(q, A, B, C, Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1)))
        S = self.S3[[a, b, c]]
        Nn = self.SN[[a, b, c]]
        wv = np.array((w.x, w.y, w.z))
        pos = Vector(tuple(wv @ S))
        nn = Vector(tuple(wv @ Nn))
        if nn.length > 1e-12:
            nn.normalize()
        return pos + nn * h

    def edge_step(self):
        """Pas de redécoupage : la moitié du plus petit côté typique des triangles du patron."""
        e = self.P[self.tris[:, [1, 2, 0]]] - self.P[self.tris]
        L = np.linalg.norm(e, axis=-1).min(axis=1)
        return max(float(np.median(L)) * 0.5, 1e-6)


# --------------------------------------------------------------------------
# Report d'objets sur la surface (SquishBack, FlowAlongSrf)
# --------------------------------------------------------------------------

def _densify(P, closed, step):
    out = []
    n = len(P)
    m = n if closed else n - 1
    for i in range(m):
        a, b = P[i], P[(i + 1) % n]
        L = float(np.linalg.norm(b - a))
        k = max(1, int(math.ceil(L / step)))
        for j in range(k):
            out.append(a + (b - a) * (j / k))
    if not closed:
        out.append(P[-1])
    return out


def map_objects(context, objs, pre, mapper, suffix, step_scale=1.0):
    """Copies de objs, chaque point passé par pre (repère de départ) puis mapper.map. Courbes -> polylignes redécoupées,
    le reste -> maillage dont les arêtes longues sont redécoupées. Retourne la liste des objets créés."""
    from .surfaces import object_paths
    dg = context.evaluated_depsgraph_get()
    step = mapper.edge_step() * step_scale         # pas dans le repère de départ des objets
    made = []
    for o in objs:
        coll = o.users_collection[0] if o.users_collection else context.scene.collection
        if o.type == 'CURVE' and not getattr(o.data, "bevel_depth", 0.0) and not getattr(o.data, "extrude", 0.0):
            paths = object_paths(o, dg)
            if not paths:
                continue
            cu = bpy.data.curves.new(o.name + suffix, 'CURVE')
            cu.dimensions = '3D'
            for P, closed in paths:
                pts = [mapper.map(pre(Vector(p))) for p in _densify(np.asarray(P), closed, step)]
                if len(pts) < 2:
                    continue
                sp = cu.splines.new('POLY')
                sp.points.add(len(pts) - 1)
                for sp_pt, q in zip(sp.points, pts):
                    sp_pt.co = (q.x, q.y, q.z, 1.0)
                sp.use_cyclic_u = closed
            new = bpy.data.objects.new(o.name + suffix, cu)
        else:
            try:
                ev = o.evaluated_get(dg)
                tm = ev.to_mesh()
            except (RuntimeError, AttributeError):
                continue
            if tm is None or not tm.vertices:
                ev.to_mesh_clear()
                continue
            bm = bmesh.new()
            bm.from_mesh(tm)
            ev.to_mesh_clear()
            bm.transform(o.matrix_world)
            long_edges = [e for e in bm.edges if e.calc_length() > step * 1.5]
            if long_edges:
                cuts = max(1, min(64, int(max(e.calc_length() for e in long_edges) / step)))
                bmesh.ops.subdivide_edges(bm, edges=long_edges, cuts=cuts, use_grid_fill=True)
                bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
            for vt in bm.verts:
                vt.co = mapper.map(pre(vt.co.copy()))
            bm.normal_update()
            me = bpy.data.meshes.new(o.name + suffix)
            bm.to_mesh(me)
            bm.free()
            for m in o.data.materials if hasattr(o.data, "materials") else ():
                me.materials.append(m)
            new = bpy.data.objects.new(o.name + suffix, me)
        coll.objects.link(new)
        made.append(new)
    return made


# --------------------------------------------------------------------------
# Opérateurs
# --------------------------------------------------------------------------

def _mesh_surfaces(context, exclude_patterns=True):
    return [o for o in context.selected_objects if o.type == 'MESH' and o.data.polygons
            and not (exclude_patterns and o.get(PATTERN_KEY))]


def _bounds_world(objs):
    pts = []
    for o in objs:
        pts += [o.matrix_world @ Vector(c) for c in o.bound_box]
    return pts


class _FlattenBase:
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def flatten_all(self, context, method, relax=None):
        label = self.bl_label
        objs = _mesh_surfaces(context)
        if not objs:
            return nothing_done(self, f"{label}: click the surfaces first, then Enter")
        dg = context.evaluated_depsgraph_get()
        names = {o.name for o in objs}
        earlier = [o for o in context.scene.objects if o.get("wd_flat_src") in names]   # patrons déjà faits : on se met à côté
        u, v, n, base = _place_frame(context, _bounds_world(objs + earlier))
        made, errors = [], []
        for o in objs:
            data = _surface_data(o, dg)
            if data is None:
                errors.append(f"{o.name}: no faces")
                continue
            V, polys, N = data
            res, msg = flat_pattern(context, V, polys, N, method)
            if res is None:
                errors.append(f"{o.name}: {msg}")
                continue
            P2, faces, S3, SN = res
            if relax is not None:
                P2r = squish_relax(context, P2, faces, S3, *relax)
                if P2r is None:
                    errors.append(f"{o.name}: the relaxation failed, the unwrapped pattern is kept")
                else:
                    P2 = P2r
            pat = build_pattern(context, o.name + " " + label, P2, faces, S3, SN, u, v, n, base, o.name,
                                self.bl_label.lower(), getattr(self, "stretch", True))
            made.append(pat)
            span = float(np.ptp(P2[:, 0]))
            base = base + u * (span * 1.1 + 1e-6)          # patron suivant à droite du précédent
            cmd_log(f"{label}: {o.name} -> {pat.name}")
        for e in errors:
            cmd_log(f"{label}: " + e)
        if not made:
            return nothing_done(self, f"{label}: " + (errors[0] if errors else "nothing to flatten"))
        _select_only(context, made)
        self.report({'INFO'}, f"{label}: {len(made)} flat pattern(s)" + (f", {len(errors)} message(s) in the log" if errors else ""))
        return {'FINISHED'}


class DESSIN_OT_smash(_FlattenBase, bpy.types.Operator):
    bl_idname = "dessin.smash"
    bl_label = "Smash"
    bl_description = ("Like Smash: flattens the selected surfaces, even when they do not unroll without distortion. Simple "
                      "and quick: lengths and areas are only approximate on very curved surfaces. The pattern keeps the "
                      "link with the surface for SquishBack")
    stretch: bpy.props.BoolProperty(name="Stretch colors", default=True,
                                    description="Colors the pattern by stretch (blue: compressed, red: stretched). "
                                                "Seen with Viewport Shading, Solid, Color: Attribute")

    def execute(self, context):
        return self.flatten_all(context, 'ANGLE_BASED')


class DESSIN_OT_squish(_FlattenBase, bpy.types.Operator):
    bl_idname = "dessin.squish"
    bl_label = "Squish"
    bl_description = ("Like Squish: flattens the selected surfaces as a material would (springs, like a cloth): "
                      "choose how the material resists stretching, compression and shear. For cutting patterns of "
                      "fabric, leather or sheet. The pattern keeps the link with the surface for SquishBack")
    material: bpy.props.EnumProperty(name="Material", items=SQUISH_MATERIALS, default='FABRIC')
    tension: bpy.props.FloatProperty(name="Tension", default=15.0, min=0.1, max=1000.0,
                                     description="Resistance to stretching (Custom material)")
    compression: bpy.props.FloatProperty(name="Compression", default=15.0, min=0.1, max=1000.0,
                                         description="Resistance to compression (Custom material)")
    shear: bpy.props.FloatProperty(name="Shear", default=3.0, min=0.1, max=1000.0,
                                   description="Resistance to shear (Custom material)")
    stretch: bpy.props.BoolProperty(name="Stretch colors", default=True,
                                    description="Colors the pattern by stretch (blue: compressed, red: stretched). "
                                                "Seen with Viewport Shading, Solid, Color: Attribute")

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "material")
        sub = col.column(align=True)
        sub.enabled = self.material == 'CUSTOM'
        sub.prop(self, "tension")
        sub.prop(self, "compression")
        sub.prop(self, "shear")
        col.prop(self, "stretch")

    def invoke(self, context, event):
        # le panneau s'ouvre sous la souris et le patron se refait à chaque changement de matériau
        try:
            res = self.execute(context)           # le patron tout de suite (le panneau seul ne lance rien)
            if 'FINISHED' not in res:
                return res
            return context.window_manager.invoke_props_popup(self, event)
        except (RuntimeError, TypeError, AttributeError):
            return self.execute(context)

    def execute(self, context):
        t, c, s = _SQUISH_PRESETS.get(self.material, (self.tension, self.compression, self.shear))
        if self.material in _SQUISH_PRESETS:      # le panneau montre les valeurs du matériau (et Custom part de là)
            self.tension, self.compression, self.shear = t, c, s
        return self.flatten_all(context, 'MINIMUM_STRETCH', relax=(t, c, s))


class DESSIN_OT_squishback(bpy.types.Operator):
    bl_idname = "dessin.squishback"
    bl_label = "SquishBack"
    bl_description = ("Like SquishBack: brings curves, texts and objects drawn on a flat pattern (made by Smash or Squish) "
                      "back onto the 3D surface, at the same place. Select them, with the pattern or not, then Enter")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        sel = list(context.selected_objects)
        pats = [o for o in sel if o.type == 'MESH' and o.get(PATTERN_KEY)]
        objs = [o for o in sel if o not in pats and o.type in {'MESH', 'CURVE', 'FONT'}]
        if not objs:
            return nothing_done(self, "SquishBack: select the curves or objects drawn on the pattern, then Enter")
        if not pats:
            pats = [o for o in context.scene.objects if o.type == 'MESH' and o.get(PATTERN_KEY)]
        if not pats:
            return nothing_done(self, "SquishBack: no flat pattern found (make one with Smash or Squish)")
        made = []
        mappers = {}
        for o in objs:
            c = sum((o.matrix_world @ Vector(b) for b in o.bound_box), Vector()) / 8.0
            best, bd = None, None
            for p in pats:
                pts = [p.matrix_world @ Vector(b) for b in p.bound_box]
                lo = Vector((min(q.x for q in pts), min(q.y for q in pts), min(q.z for q in pts)))
                hi = Vector((max(q.x for q in pts), max(q.y for q in pts), max(q.z for q in pts)))
                d = (Vector((min(max(c.x, lo.x), hi.x), min(max(c.y, lo.y), hi.y), min(max(c.z, lo.z), hi.z))) - c).length
                if bd is None or d < bd:
                    best, bd = p, d
            if best.name not in mappers:
                arr = _pattern_arrays(best)
                if arr is None:
                    continue
                mappers[best.name] = _Mapper(*arr)
            made += map_objects(context, [o], lambda p: p, mappers[best.name], " SquishBack")
        if not made:
            return nothing_done(self, "SquishBack: nothing could be brought back")
        _select_only(context, made)
        cmd_log(f"SquishBack: {len(made)} object(s)")
        self.report({'INFO'}, f"SquishBack: {len(made)} object(s) on the surface")
        return {'FINISHED'}


def _planar_frame(o, dg):
    """Repère d'un objet plan (surface de base) : (origine, u, v, n, umin, umax, vmin, vmax) ou None."""
    data = _surface_data(o, dg)
    if data is None:
        return None
    V, polys, _N = data
    c = V.mean(axis=0)
    _u, s, vt = np.linalg.svd(V - c)
    if len(s) < 3 or s[0] < 1e-12 or s[2] > 1e-4 * s[0]:
        return None
    n = Vector(vt[2]).normalized()
    if n.dot(Vector((0, 0, 1))) < 0 and abs(n.z) > 1e-6:
        n = -n
    u = Vector(vt[0]).normalized()
    v = n.cross(u)
    us = (V - c) @ np.array(u)
    vs = (V - c) @ np.array(v)
    return Vector(c), u, v, n, us.min(), us.max(), vs.min(), vs.max()


def follow_surface(context, objs, target):
    """History : un modificateur Surface Deform lie chaque maillage à la surface cible dans son état actuel ; quand la
    cible change de forme (même nombre de sommets), les objets la suivent. Retourne le nombre d'objets liés."""
    n = 0
    for o in objs:
        if o.type != 'MESH' or o == target:
            continue
        md = o.modifiers.new("Follow Surface", 'SURFACE_DEFORM')
        md.target = target
        try:
            with context.temp_override(object=o, active_object=o):
                bpy.ops.object.surfacedeform_bind(modifier=md.name)
        except RuntimeError:
            pass
        if not md.is_bound:
            o.modifiers.remove(md)
            continue
        o["wanderer_history"] = "Flow Along Surface"
        target["wd_history_ref"] = 1
        n += 1
    return n


class DESSIN_OT_flow_srf(bpy.types.Operator):
    bl_idname = "dessin.flow_srf"
    bl_label = "Flow Along Surface"
    bl_description = ("Like FlowAlongSrf: wraps objects lying on a flat base surface onto a target surface, following its "
                      "curvature (height above the base becomes height along the target's normal). Select the objects "
                      "and the flat base surface, click the target surface last, then Enter")
    bl_options = {'REGISTER', 'UNDO'}

    mapping: bpy.props.EnumProperty(
        name="Follow", default='AUTO',
        items=(('AUTO', "Auto", "The grid of the target when it has one (a strip, a sweep), otherwise its flattened shape"),
               ('GRID', "Grid", "The rows and columns of the target, like the U / V directions of a NURBS surface: the base "
                                "goes from one end of a strip to the other"),
               ('SHAPE', "Shape", "The flattened shape of the target (any mesh)")))
    swap: bpy.props.BoolProperty(name="Swap directions", default=False, description="The base follows the target crosswise")
    flip_u: bpy.props.BoolProperty(name="Flip length", default=False, description="Start from the other end")
    flip_v: bpy.props.BoolProperty(name="Flip width", default=False, description="Flip from one edge to the other")
    history: bpy.props.BoolProperty(
        name="History", default=False,
        description="The wrapped objects stay linked to the target surface: when its shape changes, they follow it")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        target = context.view_layer.objects.active
        sel = [o for o in context.selected_objects if o != target]
        if target is None or target.type != 'MESH' or not target.data.polygons or not sel:
            return nothing_done(self, "Flow Along Surface: select the objects and the flat base, click the target surface last, then Enter")
        dg = context.evaluated_depsgraph_get()
        # surface de base : l'objet plan sélectionné qui contient le plus de centres des autres objets
        base, best, best_area = None, -1, -1.0
        for o in sel:
            if o.type != 'MESH' or not o.data.polygons:
                continue
            fr = _planar_frame(o, dg)
            if fr is None:
                continue
            c0, u, v, n, u0, u1, v0, v1 = fr
            inside = 0
            for p in sel:
                if p == o:
                    continue
                cc = sum((p.matrix_world @ Vector(b) for b in p.bound_box), Vector()) / 8.0
                du, dv = (cc - c0).dot(u), (cc - c0).dot(v)
                inside += (u0 - 1e-6 <= du <= u1 + 1e-6 and v0 - 1e-6 <= dv <= v1 + 1e-6)
            area = (u1 - u0) * (v1 - v0)
            if (inside, area) > (best, best_area):
                base, best, best_area, bframe = o, inside, area, fr
        objs = [o for o in sel if o != base and o.type in {'MESH', 'CURVE', 'FONT'}]
        if base is None or not objs:
            return nothing_done(self, "Flow Along Surface: a flat base surface under the objects is needed (a Plane, for example)")
        c0, u, v, n, u0, u1, v0, v1 = bframe
        data = _surface_data(target, dg)
        if data is None:
            return nothing_done(self, "Flow Along Surface: the target has no faces")
        V, polys, N = data
        res, used = None, 'SHAPE'
        if self.mapping in {'AUTO', 'GRID'}:
            res, msg = grid_pattern(target, dg)
            if res is not None:
                used = 'GRID'
            elif self.mapping == 'GRID':
                return nothing_done(self, "Flow Along Surface: target: " + msg + " (use Follow: Shape)")
        if res is None:
            res, msg = flat_pattern(context, V, polys, N, 'CONFORMAL')
        if res is None:
            return nothing_done(self, "Flow Along Surface: target: " + msg)
        P2, faces, S3, SN = res
        if used == 'GRID':
            # le long côté de la base suit le long côté de la grille (la longueur du ruban), sauf si l'on inverse
            long_base = (u1 - u0) >= (v1 - v0)
            long_grid = (P2[:, 0].max() - P2[:, 0].min()) >= (P2[:, 1].max() - P2[:, 1].min())
            if (long_base != long_grid) != self.swap:
                P2 = P2[:, ::-1].copy()
        else:
            P2 = _orient_flat(P2, faces, S3, u, v)
            if self.swap:
                P2 = P2[:, ::-1].copy()
        if self.flip_u:
            P2[:, 0] = -P2[:, 0]
        if self.flip_v:
            P2[:, 1] = -P2[:, 1]
        if self.flip_u != self.flip_v:
            faces = [f[::-1] for f in faces]       # (un seul axe retourné : les faces gardent leur sens)
        self._used = used
        x0, x1 = P2[:, 0].min(), P2[:, 0].max()
        y0, y1 = P2[:, 1].min(), P2[:, 1].max()
        P = np.hstack((P2, np.zeros((len(P2), 1))))
        tris, _o = _triangulate(faces)
        mapper = _Mapper(P, tris, S3, SN, Vector((0, 0, 1)))
        du, dv = max(u1 - u0, 1e-12), max(v1 - v0, 1e-12)

        def pre(p):
            d = p - c0
            s = (d.dot(u) - u0) / du
            t = (d.dot(v) - v0) / dv
            return Vector((x0 + s * (x1 - x0), y0 + t * (y1 - y0), d.dot(n)))

        made = map_objects(context, objs, pre, mapper, " Flow", step_scale=du / max(x1 - x0, 1e-12))
        if not made:
            return nothing_done(self, "Flow Along Surface: nothing could be wrapped")
        nb = follow_surface(context, made, target) if self.history else 0
        if self.history and nb < len([o for o in made if o.type == 'MESH']):
            cmd_log("Flow Along Surface: some objects could not be linked to the target (History)")
        _select_only(context, made)
        cmd_log(f"Flow Along Surface: {len(made)} object(s) on {target.name}"
                + ("   (following its grid)" if getattr(self, "_used", "") == 'GRID' else ""))
        self.report({'INFO'}, f"Flow Along Surface: {len(made)} object(s) on {target.name}")
        return {'FINISHED'}


def _orient_flat(P2, faces, S3, u, v):
    """Tourne (et retourne si besoin) le patron de la cible pour que ses axes x, y suivent au mieux u, v de la base :
    sans ça, le dépliage UV pose le patron dans un sens quelconque."""
    tris, _o = _triangulate(faces)
    if not len(tris):
        return P2
    A2 = P2[tris[:, 1]] - P2[tris[:, 0]]
    B2 = P2[tris[:, 2]] - P2[tris[:, 0]]
    A3 = S3[tris[:, 1]] - S3[tris[:, 0]]
    B3 = S3[tris[:, 2]] - S3[tris[:, 0]]
    X = np.vstack((A2, B2))                    # (2t, 2)
    Y = np.vstack((A3, B3))                    # (2t, 3)
    M, *_ = np.linalg.lstsq(X, Y, rcond=None)  # application linéaire moyenne : patron -> 3D (2, 3)
    ex = M @ np.array(u)                       # direction du patron qui va le plus vers u
    if np.linalg.norm(ex) < 1e-12:
        return P2
    ang = math.atan2(ex[1], ex[0])
    c, s = math.cos(-ang), math.sin(-ang)
    R = np.array(((c, -s), (s, c)))
    Q = P2 @ R.T
    M2 = np.linalg.lstsq(np.vstack((A2 @ R.T, B2 @ R.T)), Y, rcond=None)[0]
    if float(M2[1] @ np.array(v)) < 0:
        Q[:, 1] = -Q[:, 1]                     # l'axe y du patron part à l'opposé de v : on le retourne
    return Q
