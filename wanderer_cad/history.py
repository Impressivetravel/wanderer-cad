"""Wanderer CAD : History : résultats gardés modifiables par un modificateur de Blender (option History = Yes).

Comme Record History de Rhino, mais avec les outils de Blender : au lieu d'un maillage figé, la commande crée le profil
et pose un modificateur (Screw, Solidify, Boolean) ou règle l'épaisseur de la courbe. La valeur (hauteur, angle,
épaisseur, rayon) se change ensuite dans l'onglet Modifiers. Seules ces commandes le proposent : Revolve, Extrude Curve,
Extrude Surface, Thicken, Pipe et les booléens Union / Difference / Intersection."""

import bmesh
import bpy
import math
from mathutils import Matrix, Vector

from .core import _link_object

HISTORY_KEY = "wanderer_history"       # propriété posée sur l'objet : nom de la commande qui l'a créé
CUTTER_KEY = "wanderer_cutter"         # objet gardé comme opérande d'un booléen modifiable
_HISTORY_MEM = {}                      # History = Yes / No, mémorisé par commande d'une utilisation à l'autre


def history_on(key):
    return bool(_HISTORY_MEM.get(key, False))


def history_set(key, value):
    _HISTORY_MEM[key] = bool(value)


def history_label(on):
    return f"H: History = {'Yes' if on else 'No'}"


def frame_matrix(origin, z):
    """Repère (matrice monde) d'origine `origin` dont l'axe Z local suit `z`. Axe X local au plus près de l'axe X du monde
    (objet aligné sur le monde, comme ses dimensions dans le panneau et le Gizmo s'y attendent) ; si `z` est presque
    l'axe X (profil presque dans le plan YZ), l'axe Y du monde sert de référence. Calcul en double précision : un axe de
    référence presque parallèle à `z` donnait un repère faussé en simple précision (extrusion ouverte)."""
    import numpy as np
    zz = np.array(tuple(z), dtype=np.float64)
    zz /= np.linalg.norm(zz)
    ref = np.array((1.0, 0.0, 0.0)) if abs(zz[0]) < 0.9 else np.array((0.0, 1.0, 0.0))
    x = ref - zz * ref.dot(zz)
    x /= np.linalg.norm(x)
    y = np.cross(zz, x)
    M = Matrix((tuple(x), tuple(y), tuple(zz))).transposed().to_4x4()
    M.translation = Vector(origin)
    return M


def _local_paths(paths, M):
    inv = M.inverted()
    return [([inv @ Vector(tuple(p)) for p in P], bool(closed)) for P, closed in paths]


def _wire_bmesh(local):
    bm = bmesh.new()
    for P, closed in local:
        vs = [bm.verts.new(p) for p in P]
        for a, b in zip(vs, vs[1:]):
            bm.edges.new((a, b))
        if closed and len(vs) > 2:
            bm.edges.new((vs[-1], vs[0]))
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-7)
    return bm


def _object_from_bmesh(context, name, bm, M, tag):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.update()
    obj = _link_object(context, name, me)
    obj.matrix_world = M
    obj[HISTORY_KEY] = tag
    return obj


def history_revolve(context, paths, origin, axis, angle_deg):
    """Profil (arêtes) + modificateur Screw autour de l'axe (origin, axis). L'angle et le nombre de pas restent modifiables."""
    if not paths or Vector(axis).length < 1e-12:
        return None
    ang = math.radians(max(-360.0, min(360.0, angle_deg)))
    if abs(ang) < 1e-9:
        return None
    M = frame_matrix(origin, axis)
    obj = _object_from_bmesh(context, "Revolve", _wire_bmesh(_local_paths(paths, M)), M, "Revolve")
    md = obj.modifiers.new("Revolve", 'SCREW')
    md.axis = 'Z'
    md.angle = ang
    md.screw_offset = 0.0
    md.steps = md.render_steps = max(6, int(math.ceil(abs(ang) / (2 * math.pi) * 64)))
    md.use_merge_vertices = True
    md.merge_threshold = 1e-6
    md.use_normal_calculate = True
    md.use_smooth_shade = False
    return obj


def history_extrude(context, paths, vec, solid):
    """Extrusion droite modifiable. Profils fermés et plans, perpendiculaires à l'extrusion, avec Solid = Yes :
    face + Solidify (solide fermé, l'épaisseur est la hauteur). Sinon : arêtes + Screw sans rotation (la surface seule,
    la hauteur est « Screw »). Retourne l'objet, ou None si rien n'a pu être construit."""
    vec = Vector(vec)
    h = vec.length
    if not paths or h < 1e-9:
        return None
    # origine au centre du profil (dans son plan), comme les formes dessinées
    allp = [Vector(tuple(p)) for P, _c in paths for p in P]
    lo = Vector((min(p.x for p in allp), min(p.y for p in allp), min(p.z for p in allp)))
    hi = Vector((max(p.x for p in allp), max(p.y for p in allp), max(p.z for p in allp)))
    p0 = Vector(tuple(paths[0][0][0]))
    vz = vec.normalized()
    c = (lo + hi) * 0.5
    c = c - vz * (c - p0).dot(vz)          # (dans le plan du profil)
    M = frame_matrix(c, vec)
    local = _local_paths(paths, M)
    size = max((p - q).length for P, _c in local for p in P for q in (P[0],)) or 1.0
    # tolérance : la taille du profil, mais aussi l'imprécision des coordonnées loin de l'origine (simple précision)
    far = max(abs(x) for p in allp for x in p)
    tol = 1e-5 * max(size, 1.0) + 2e-7 * far
    flat = all(c and len(P) >= 3 and abs(p.z) <= tol for P, c in local for p in P)
    bm = _wire_bmesh(local)
    if solid and flat:
        try:
            bmesh.ops.triangle_fill(bm, use_beauty=True, use_dissolve=True, edges=bm.edges[:], normal=(0.0, 0.0, 1.0))
        except (ValueError, RuntimeError):
            pass
        if bm.faces:
            bm.normal_update()
            for f in bm.faces:
                if f.normal.z < 0.0:
                    f.normal_flip()
            obj = _object_from_bmesh(context, "Extrusion", bm, M, "Extrude")
            md = obj.modifiers.new("Extrude", 'SOLIDIFY')
            md.thickness = h
            md.offset = 1.0
            md.use_even_offset = False
            md.use_rim = True
            return obj
    obj = _object_from_bmesh(context, "Extrusion", bm, M, "Extrude")
    md = obj.modifiers.new("Extrude", 'SCREW')
    md.axis = 'Z'
    md.angle = 0.0
    md.screw_offset = h
    md.steps = md.render_steps = 1
    md.use_merge_vertices = False
    md.use_normal_calculate = True
    md.use_smooth_shade = False
    return obj


def history_thicken(context, obj, thickness, direction, keep_input):
    """Solidify sur la surface (ou sur sa copie si l'on garde l'originale). direction : 'NORMAL', 'OPPOSITE' ou 'BOTH'."""
    target = obj
    if keep_input:
        target = obj.copy()
        target.data = obj.data.copy()
        target.name = "Thick " + obj.name
        for c in (obj.users_collection or [context.scene.collection]):
            c.objects.link(target)
    md = target.modifiers.new("Thicken", 'SOLIDIFY')
    md.thickness = thickness
    md.offset = {'NORMAL': 1.0, 'OPPOSITE': -1.0}.get(direction, 0.0)
    md.use_even_offset = True
    md.use_quality_normals = True
    md.use_rim = True
    target[HISTORY_KEY] = "Thicken"
    return target


def history_pipe(context, obj, paths, radius, cap, sides):
    """Tube modifiable : une courbe dont l'épaisseur (Data > Geometry > Bevel > Depth) est le rayon.
    Une courbe est copiée telle quelle ; des arêtes de maillage deviennent une polyligne."""
    if obj is not None and obj.type == 'CURVE':
        new = obj.copy()
        new.data = obj.data.copy()
        new.name = "Pipe"
        for c in (obj.users_collection or [context.scene.collection]):
            c.objects.link(new)
        scale = sum(abs(s) for s in obj.matrix_world.to_scale()) / 3.0 or 1.0
    else:
        if not paths:
            return None
        cu = bpy.data.curves.new("Pipe", 'CURVE')
        for P, closed in paths:
            if len(P) < 2:
                continue
            sp = cu.splines.new('POLY')
            sp.points.add(len(P) - 1)
            for pt, p in zip(sp.points, P):
                pt.co = (float(p[0]), float(p[1]), float(p[2]), 1.0)
            sp.use_cyclic_u = bool(closed)
        if not len(cu.splines):
            bpy.data.curves.remove(cu)
            return None
        new = _link_object(context, "Pipe", cu)
        scale = 1.0
    cu = new.data
    cu.dimensions = '3D'
    cu.fill_mode = 'FULL'
    cu.extrude = 0.0
    cu.bevel_mode = 'ROUND'
    cu.bevel_depth = radius / scale
    cu.bevel_resolution = max(0, min(32, int(round(sides / 4.0)) - 1))
    cu.use_fill_caps = bool(cap)
    new[HISTORY_KEY] = "Pipe"
    return new


BOOL_OPS = {'UNION': 'UNION', 'DIFFERENCE': 'DIFFERENCE', 'INTERSECT': 'INTERSECT'}


def _world(o):
    M = o.matrix_basis.copy()
    if o.parent is not None:
        M = _world(o.parent) @ o.matrix_parent_inverse @ M
    return M


def _attach(child, parent):
    """child devient enfant de parent sans bouger (seulement s'il n'a pas déjà de parent)."""
    if child.parent is not None or child is parent:
        return
    p = parent
    while p is not None:                 # (pas de boucle de parenté)
        if p is child:
            return
        p = p.parent
    mw = _world(child)
    child.parent = parent
    try:
        child.matrix_parent_inverse = _world(parent).inverted()
    except ValueError:
        return
    child.matrix_basis = mw


def _bool_mod(obj, other, op):
    md = obj.modifiers.new("Boolean " + op.capitalize(), 'BOOLEAN')
    md.operation = op
    md.object = other
    try:
        md.solver = 'EXACT'
    except (TypeError, AttributeError):
        pass
    obj[HISTORY_KEY] = "Boolean"
    return md


CUTTERS_LAYER = "Cutters"


def cutters_collection(scene=None):
    """Calque « Cutters » de la scène (créé au besoin) : les opérandes des booléens modifiables y sont rangés."""
    scene = scene or bpy.context.scene
    for c in scene.collection.children:
        if c.get("wd_cutters") or c.name == CUTTERS_LAYER:
            c["wd_cutters"] = 1
            return c
    c = bpy.data.collections.new(CUTTERS_LAYER)
    c["wd_cutters"] = 1
    scene.collection.children.link(c)
    return c


def _as_cutter(obj):
    """L'opérande reste dans la scène, en fil de fer et hors rendu, rangé dans le calque Cutters : le déplacer met le
    résultat à jour."""
    obj.display_type = 'WIRE'
    obj.hide_render = True
    obj[CUTTER_KEY] = 1
    try:
        dst = cutters_collection()
        if obj.name not in dst.objects:
            dst.objects.link(obj)
        for c in list(obj.users_collection):
            if c != dst:
                c.objects.unlink(obj)
    except (RuntimeError, AttributeError, ReferenceError):
        pass


def cutters_of(objs):
    """Opérandes des modificateurs Boolean de ces objets."""
    out = []
    for o in objs:
        for md in getattr(o, "modifiers", ()):
            if md.type != 'BOOLEAN':
                continue
            if md.operand_type == 'OBJECT' and md.object is not None:
                out.append(md.object)
            elif md.collection is not None:
                out += list(md.collection.all_objects)
    seen, res = set(), []
    for o in out:
        if o.name not in seen:
            seen.add(o.name)
            res.append(o)
    return res


def all_cutters(scene=None):
    scene = scene or bpy.context.scene
    return [o for o in scene.objects if o.get(CUTTER_KEY)]


def history_boolean(kind, A, B):
    """Booléen modifiable : modificateurs Boolean sur les objets de base, les autres deviennent des opérandes en fil de fer.
    Retourne (objets résultat, message d'erreur)."""
    op = BOOL_OPS.get(kind)
    if op is None:
        return [], "History is not available for this command"
    if kind == 'UNION':
        if len(A) < 2:
            return [], "Select at least two objects to join"
        for o in A[1:]:
            _bool_mod(A[0], o, 'UNION')
            _as_cutter(o)
        return [A[0]], ""
    if not A or not B:
        return [], "Select the objects on both steps"
    if kind == 'DIFFERENCE':
        for a in A:
            for b in B:
                _bool_mod(a, b, 'DIFFERENCE')
        for b in B:
            _as_cutter(b)
            if len(A) == 1:
                _attach(b, A[0])        # la découpe suit l'objet qu'elle perce (on déplace le tiroir : sa prise suit)
        return list(A), ""
    for o in A[1:]:                      # intersection : (union du premier jeu) inter (union du second jeu)
        _bool_mod(A[0], o, 'UNION')
        _as_cutter(o)
    for o in B[1:]:
        _bool_mod(B[0], o, 'UNION')
        _as_cutter(o)
    _bool_mod(A[0], B[0], 'INTERSECT')
    _as_cutter(B[0])
    return [A[0]], ""


# --------------------------------------------------------------------------
# Geometry Nodes : résultats qui suivent leurs courbes (Sweep 1 Rail, Extrude Along Curve...)
# --------------------------------------------------------------------------

GN_VERSION = 1                          # change quand un groupe de nœuds change : les anciens sont refaits


def gn_input_get(md, name):
    """Valeur d'une entrée (par son nom dans l'interface) d'un modificateur Geometry Nodes (Blender 4.2 à 5.x)."""
    ng = md.node_group
    if ng is None:
        return None
    for it in ng.interface.items_tree:
        if getattr(it, "in_out", "") == 'INPUT' and it.name == name:
            ins = getattr(getattr(md, "properties", None), "inputs", None)
            if ins is not None and hasattr(ins, it.identifier):
                return getattr(ins, it.identifier).value
            try:
                return md[it.identifier]
            except (KeyError, TypeError):
                return None
    return None


def gn_input_set(md, name, value):
    ng = md.node_group
    if ng is None:
        return False
    for it in ng.interface.items_tree:
        if getattr(it, "in_out", "") == 'INPUT' and it.name == name:
            ins = getattr(getattr(md, "properties", None), "inputs", None)
            if ins is not None and hasattr(ins, it.identifier):
                getattr(ins, it.identifier).value = value
            else:
                md[it.identifier] = value
            try:
                md.id_data.update_tag()
            except (AttributeError, ReferenceError):
                pass
            return True
    return False


def gn_inputs(md):
    """[(nom, type de prise)] des entrées réglables d'un modificateur Geometry Nodes (sans la géométrie)."""
    ng = md.node_group
    if ng is None:
        return []
    return [(it.name, it.socket_type) for it in ng.interface.items_tree
            if getattr(it, "in_out", "") == 'INPUT' and it.socket_type != 'NodeSocketGeometry']


GN_LABELS = {"Cap Ends": "Caps", "Keep Z Up": "Keep Z up", "Miter Corners": "Miter corners"}


def gn_draw_inputs(col, md):
    """Réglages d'un modificateur Geometry Nodes de Wanderer, avec leurs noms. False : groupe inconnu."""
    ng = md.node_group
    if ng is None or "wd_gn_version" not in ng.keys():
        return False
    ins = getattr(getattr(md, "properties", None), "inputs", None)
    for it in ng.interface.items_tree:
        if getattr(it, "in_out", "") != 'INPUT' or it.socket_type == 'NodeSocketGeometry':
            continue
        label = GN_LABELS.get(it.name, it.name)
        if ins is not None and hasattr(ins, it.identifier):
            col.prop(getattr(ins, it.identifier), "value", text=label)
        else:
            col.prop(md, f'["{it.identifier}"]', text=label)
    return True


def gn_main_value(md):
    """Valeur principale d'un modificateur Geometry Nodes de Wanderer (titre de la liste des modificateurs)."""
    for nm in ("Distance", "Spacing", "Count", "Curve", "Profile"):
        v = gn_input_get(md, nm)
        if v is None:
            continue
        if hasattr(v, "name"):
            return v.name
        if isinstance(v, int) and not isinstance(v, bool):
            return f"× {v}"
        try:
            v = float(v)
        except (TypeError, ValueError):
            return ""
        try:                                    # (Distance, Spacing : longueurs, dans les unités de la scène)
            us = bpy.context.scene.unit_settings
            return bpy.utils.units.to_string(us.system, 'LENGTH', v * us.scale_length, precision=3)
        except (AttributeError, ValueError, TypeError):
            return f"{v:.3f}"
    return ""


class _GN:
    """Petite aide pour écrire un groupe de nœuds."""

    def __init__(self, ng):
        self.ng, self.N, self.L = ng, ng.nodes, ng.links

    def node(self, t, **kw):
        n = self.N.new(t)
        for k, v in kw.items():
            setattr(n, k, v)
        return n

    def link(self, a, b):
        self.L.new(a, b)

    def _in(self, sock, x):
        if isinstance(x, bool) or isinstance(x, (int, float)):
            sock.default_value = x
        elif x is not None:
            self.L.new(x, sock)

    def math(self, op, a, b=None):
        m = self.node("ShaderNodeMath", operation=op)
        self._in(m.inputs[0], a)
        if b is not None:
            self._in(m.inputs[1], b)
        return m.outputs[0]

    def vec(self, op, a, b=None, scale=None):
        m = self.node("ShaderNodeVectorMath", operation=op)
        self._in(m.inputs[0], a)
        if b is not None:
            self._in(m.inputs[1], b)
        if scale is not None:
            self._in(m.inputs[3], scale)
        return m.outputs[1] if op in ('DOT_PRODUCT', 'LENGTH', 'DISTANCE') else m.outputs[0]

    def sample(self, geo, field, index, dtype='FLOAT_VECTOR'):
        s = self.node("GeometryNodeSampleIndex", data_type=dtype, domain='POINT', clamp=True)
        self.L.new(geo, s.inputs["Geometry"])
        self.L.new(field, s.inputs["Value"])
        self._in(s.inputs["Index"], index)
        return s.outputs[0]

    def curve_of(self, obj_socket):
        """Courbe d'un objet (dans le repère de l'objet modifié), réalisée et rééchantillonnée à ses points évalués."""
        oi = self.node("GeometryNodeObjectInfo", transform_space='RELATIVE')
        self.L.new(obj_socket, oi.inputs["Object"])
        rz = self.node("GeometryNodeRealizeInstances")
        self.L.new(oi.outputs["Geometry"], rz.inputs[0])
        rs = self.node("GeometryNodeResampleCurve")
        self.L.new(rz.outputs[0], rs.inputs["Curve"])
        try:
            rs.inputs["Mode"].default_value = "Evaluated"
        except (KeyError, TypeError):
            rs.mode = 'EVALUATED'               # (Blender 4.2 : réglage du nœud)
        return rs.outputs[0]


def _gn_group(name, build):
    """Groupe de nœuds de Wanderer (créé une fois par fichier, refait si sa version change)."""
    ng = bpy.data.node_groups.get(name)
    if ng is not None and ng.get("wd_gn_version") == GN_VERSION:
        return ng
    if ng is not None:
        ng.name = name + " (old)"
    ng = bpy.data.node_groups.new(name, 'GeometryNodeTree')
    try:
        build(ng)
    except Exception:
        bpy.data.node_groups.remove(ng)        # (groupe à moitié fait : jamais réutilisé)
        raise
    ng["wd_gn_version"] = GN_VERSION           # posé seulement une fois le groupe complet
    return ng


def _sock(ng, name, kind, default=None, in_out='INPUT', desc=""):
    s = ng.interface.new_socket(name, in_out=in_out, socket_type=kind)
    if default is not None:
        s.default_value = default
    if desc:
        s.description = desc
    return s


def _build_sweep(ng, translate):
    """Curve to Mesh donne la topologie (anneaux du profil le long du rail, extrémités fermées) ; les positions sont
    refaites comme Wanderer les calcule : le profil, tel qu'il est posé par rapport au début du rail, suit le rail
    (repère tangent, à torsion minimale ou Z vers le haut, coins en onglet) ou garde son orientation (translate)."""
    _sock(ng, "Geometry", 'NodeSocketGeometry')
    _sock(ng, "Rail", 'NodeSocketObject', desc="Curve followed by the profile")
    _sock(ng, "Profile", 'NodeSocketObject', desc="Cross-section curve")
    _sock(ng, "Cap Ends", 'NodeSocketBool', True, desc="Closes the ends when the profile is closed")
    if not translate:
        _sock(ng, "Keep Z Up", 'NodeSocketBool', False, desc="The sections stay upright along the rail (roadlike)")
        _sock(ng, "Miter Corners", 'NodeSocketBool', True,
              desc="Keeps the thickness constant at the corners of a polyline rail")
    _sock(ng, "Geometry", 'NodeSocketGeometry', in_out='OUTPUT')
    g = _GN(ng)
    gi = g.node("NodeGroupInput")
    go = g.node("NodeGroupOutput")
    rail = g.curve_of(gi.outputs["Rail"])
    prof = g.curve_of(gi.outputs["Profile"])
    if not translate:
        mt = g.node("GeometryNodeSetCurveNormal")
        g.link(rail, mt.inputs["Curve"])
        mz = g.node("GeometryNodeSetCurveNormal")
        g.link(rail, mz.inputs["Curve"])
        try:
            mt.inputs["Mode"].default_value = "Minimum Twist"
            mz.inputs["Mode"].default_value = "Z Up"
        except (KeyError, TypeError):
            mt.mode, mz.mode = 'MINIMUM_TWIST', 'Z_UP'
        sw = g.node("GeometryNodeSwitch", input_type='GEOMETRY')
        g.link(gi.outputs["Keep Z Up"], sw.inputs[0])
        g.link(mt.outputs[0], sw.inputs[1])
        g.link(mz.outputs[0], sw.inputs[2])
        rail = sw.outputs[0]
    c2m = g.node("GeometryNodeCurveToMesh")
    g.link(rail, c2m.inputs["Curve"])
    g.link(prof, c2m.inputs["Profile Curve"])
    g.link(gi.outputs["Cap Ends"], c2m.inputs["Fill Caps"])
    idx = g.node("GeometryNodeInputIndex").outputs[0]
    ds = g.node("GeometryNodeAttributeDomainSize", component='CURVE')
    g.link(prof, ds.inputs[0])
    n = ds.outputs["Point Count"]
    i = g.math('FLOOR', g.math('DIVIDE', idx, n))
    j = g.math('SUBTRACT', idx, g.math('MULTIPLY', i, n))
    P = g.node("GeometryNodeInputPosition").outputs[0]
    Ri = g.sample(rail, P, i)
    R0 = g.sample(rail, P, 0)
    Sj = g.sample(prof, P, j)
    v = g.vec('SUBTRACT', Sj, R0)
    if translate:
        pos = g.vec('ADD', Ri, v)
    else:
        T = g.node("GeometryNodeInputTangent").outputs[0]
        Nn = g.node("GeometryNodeInputNormal").outputs[0]
        Ti, Ni = g.sample(rail, T, i), g.sample(rail, Nn, i)
        T0, N0 = g.sample(rail, T, 0), g.sample(rail, Nn, 0)
        Bi, B0 = g.vec('CROSS_PRODUCT', Ti, Ni), g.vec('CROSS_PRODUCT', T0, N0)
        lx, ly, lz = g.vec('DOT_PRODUCT', v, N0), g.vec('DOT_PRODUCT', v, B0), g.vec('DOT_PRODUCT', v, T0)
        w = g.vec('ADD', g.vec('SCALE', Ni, scale=lx), g.vec('ADD', g.vec('SCALE', Bi, scale=ly), g.vec('SCALE', Ti, scale=lz)))
        # coin en onglet : la section s'élargit de 1 / cos(demi-angle) dans la direction du coin
        Rp = g.sample(rail, P, g.math('SUBTRACT', i, 1))
        Rn = g.sample(rail, P, g.math('ADD', i, 1))
        din, dout = g.vec('SUBTRACT', Ri, Rp), g.vec('SUBTRACT', Rn, Ri)
        tin, tout = g.vec('NORMALIZE', din), g.vec('NORMALIZE', dout)
        ok = g.math('MULTIPLY', g.math('GREATER_THAN', g.vec('LENGTH', din), 1e-9),
                    g.math('GREATER_THAN', g.vec('LENGTH', dout), 1e-9))
        ok = g.math('MULTIPLY', ok, gi.outputs["Miter Corners"])
        k = g.math('MAXIMUM', g.vec('DOT_PRODUCT', Ti, tin), 0.2)
        s1 = g.math('MULTIPLY', g.math('SUBTRACT', g.math('DIVIDE', 1.0, k), 1.0), ok)       # (1/cos - 1), 0 sinon
        d = g.vec('NORMALIZE', g.vec('SUBTRACT', tout, tin))
        w = g.vec('ADD', w, g.vec('SCALE', d, scale=g.math('MULTIPLY', g.vec('DOT_PRODUCT', w, d), s1)))
        pos = g.vec('ADD', Ri, w)
    sp = g.node("GeometryNodeSetPosition")
    g.link(c2m.outputs[0], sp.inputs["Geometry"])
    g.link(pos, sp.inputs["Position"])
    g.link(sp.outputs[0], go.inputs[0])


def sweep_group(translate=False):
    name = "Wanderer Extrude Along Curve" if translate else "Wanderer Sweep 1 Rail"
    return _gn_group(name, lambda ng: _build_sweep(ng, translate))


def history_sweep(context, rail, profile, translate, cap=True, upright=False, miter=True, name=None):
    """Sweep 1 Rail / Extrude Along Curve modifiable : un objet dont un modificateur Geometry Nodes construit la surface
    à partir du rail et du profil (gardés) ; le modifier suit leurs changements, ses réglages sont dans Modifiers."""
    title = "Extrude Along Curve" if translate else "Sweep 1 Rail"
    me = bpy.data.meshes.new(name or title)
    obj = _link_object(context, name or title, me)
    obj.location = profile.matrix_world.translation.copy()      # (la forme est calculée dans son repère : peu importe)
    md = obj.modifiers.new("Extrude Along" if translate else "Sweep", 'NODES')
    md.node_group = sweep_group(translate)
    gn_input_set(md, "Rail", rail)
    gn_input_set(md, "Profile", profile)
    gn_input_set(md, "Cap Ends", bool(cap))
    if not translate:
        gn_input_set(md, "Keep Z Up", bool(upright))
        gn_input_set(md, "Miter Corners", bool(miter))
    obj[HISTORY_KEY] = title
    for o in (rail, profile):
        o["wd_history_ref"] = 1
    obj.update_tag()
    return obj


def _late_imports():
    pass
