"""Wanderer CAD : formes paramétriques. Un rectangle, un cercle, un arc, un polygone régulier ou une ellipse dessinés avec
Wanderer gardent leurs dimensions (largeur, hauteur, rayon, côtés...) : on les change dans Properties > Shape et la forme
se redessine. Comme l'historique de Rhino, la forme redevient une courbe ordinaire dès qu'on la modifie autrement
(Trim, Join, points déplacés) : Wanderer le voit et cesse de la piloter.

Ce qui en dépend suit aussi :
- une extrusion faite avec History garde la forme de son profil (largeur, hauteur...) en plus de sa hauteur ;
- un Offset fait avec History reste à la même distance quand la forme change ;
- une cote posée sur ses points se met à jour, et peut piloter la forme (Properties > Dimension > Value)."""

import json
import math
import uuid

import bmesh
import bpy
import numpy as np
from mathutils import Quaternion, Vector

SHAPE_KINDS = {'rect', 'circle', 'arc', 'polygon', 'ellipse'}
KIND_LABELS = {'rect': "Rectangle", 'circle': "Circle", 'arc': "Arc", 'polygon': "Polygon", 'ellipse': "Ellipse"}
_BUSY = {"on": False}


# --------------------------------------------------------------------------
# Propriétés
# --------------------------------------------------------------------------

def _upd(self, context):
    if _BUSY["on"]:
        return
    obj = self.id_data
    try:
        rebuild_shape(obj)
    except (RuntimeError, ReferenceError, AttributeError, ValueError) as err:
        print("Wanderer shape:", err)


class DESSIN_PG_shape(bpy.types.PropertyGroup):
    kind: bpy.props.StringProperty(default="")
    width: bpy.props.FloatProperty(name="Width", default=1.0, min=1e-6, subtype='DISTANCE', unit='LENGTH', update=_upd,
                                   description="Width of the rectangle")
    height: bpy.props.FloatProperty(name="Height", default=1.0, min=1e-6, subtype='DISTANCE', unit='LENGTH', update=_upd,
                                    description="Height of the rectangle")
    corner: bpy.props.FloatProperty(name="Corner radius", default=0.0, min=0.0, subtype='DISTANCE', unit='LENGTH', update=_upd,
                                    description="Rounded corners (0: sharp corners)")
    radius: bpy.props.FloatProperty(name="Radius", default=1.0, min=1e-6, subtype='DISTANCE', unit='LENGTH', update=_upd,
                                    description="Radius (polygon: to its corners)")
    radius2: bpy.props.FloatProperty(name="Radius 2", default=1.0, min=1e-6, subtype='DISTANCE', unit='LENGTH', update=_upd,
                                     description="Second radius of the ellipse")
    sides: bpy.props.IntProperty(name="Sides", default=6, min=3, max=256, update=_upd, description="Number of sides")
    start: bpy.props.FloatProperty(name="Start", default=0.0, subtype='ANGLE', update=_upd, description="Start angle of the arc")
    sweep: bpy.props.FloatProperty(name="Angle", default=math.pi / 2, subtype='ANGLE', min=-2 * math.pi, max=2 * math.pi,
                                   update=_upd, description="Angle of the arc")
    center: bpy.props.FloatVectorProperty(size=3, default=(0.0, 0.0, 0.0))
    u: bpy.props.FloatVectorProperty(size=3, default=(1.0, 0.0, 0.0))
    v: bpy.props.FloatVectorProperty(size=3, default=(0.0, 1.0, 0.0))
    sig: bpy.props.StringProperty(default="")
    offset_of: bpy.props.StringProperty(default="", description="Shape this one is an offset of (History)")
    offset_uid: bpy.props.StringProperty(default="", options={'HIDDEN'})     # identifiant de la source (survit au renommage)
    offset: bpy.props.FloatProperty(name="Offset", default=0.0, subtype='DISTANCE', unit='LENGTH', update=_upd,
                                    description="Distance to the source shape (negative: inside)")


def shape_of(obj):
    try:
        sh = obj.wd_shape
    except (AttributeError, ReferenceError):
        return None
    return sh if sh.kind in SHAPE_KINDS else None


UID_KEY = "wd_uid"


def obj_uid(obj):
    """Identifiant stable d'un objet visé par un lien (décalage, cote, repère, étiquette) : le lien survit au renommage
    de l'objet, et un autre objet qui prend plus tard le nom d'un objet supprimé n'est pas pris pour lui."""
    u = obj.get(UID_KEY)
    if not u:
        u = uuid.uuid4().hex[:16]
        try:
            obj[UID_KEY] = u
        except (AttributeError, TypeError, RuntimeError, ReferenceError):
            return ""                    # (objet lié d'une autre bibliothèque : non modifiable, lien par le nom seul)
    return u


def ref_object(name, uid=""):
    """Objet visé par un lien (nom + identifiant) : par son nom s'il n'a pas changé, sinon par son identifiant (renommé).
    Sans identifiant (liens posés par une version plus ancienne) : par le nom seul, comme avant."""
    o = bpy.data.objects.get(name) if name else None
    if not uid:
        return o
    if o is not None and o.get(UID_KEY) == uid:
        return o
    found = None
    for x in bpy.data.objects:
        if x.get(UID_KEY) == uid:
            if found is not None:
                return None             # (copies qui portent le même identifiant : on ne devine pas)
            found = x
    return found


def offset_source(obj):
    """Forme dont obj est le décalage (History), ou None ; le nom mémorisé suit un renommage de la source."""
    sh = shape_of(obj)
    if sh is None or not sh.offset_of:
        return None
    src = ref_object(sh.offset_of, sh.offset_uid)
    if src is not None and src.name != sh.offset_of:
        _BUSY["on"] = True
        try:
            sh.offset_of = src.name
        finally:
            _BUSY["on"] = False
    return src


def is_parametric(obj):
    """Forme paramétrique encore intacte (pas modifiée par un autre outil)."""
    sh = shape_of(obj)
    return sh is not None and (not sh.sig or sh.sig == geom_sig(obj))


# --------------------------------------------------------------------------
# Géométrie
# --------------------------------------------------------------------------

def geom_sig(obj):
    """Empreinte de la géométrie : elle change si un autre outil touche la forme."""
    try:
        if obj.type == 'CURVE':
            n, acc = 0, 0.0
            for sp in obj.data.splines:
                pts = sp.bezier_points if sp.type == 'BEZIER' else sp.points
                k = len(pts)
                if not k:
                    continue
                co = np.empty(k * (3 if sp.type == 'BEZIER' else 4), dtype=np.float64)
                pts.foreach_get("co", co)
                n += k
                acc += float(np.abs(co).sum()) + float(co.sum()) * 0.5
            return f"c{n}:{acc:.6g}"
        if obj.type == 'MESH':
            me = obj.data
            k = len(me.vertices)
            co = np.empty(k * 3, dtype=np.float64)
            me.vertices.foreach_get("co", co)
            return f"m{k}:{len(me.edges)}:{float(np.abs(co).sum()) + float(co.sum()) * 0.5:.6g}"
    except (AttributeError, ReferenceError, RuntimeError):
        pass
    return ""


def _frame(sh):
    c, u, v = Vector(sh.center), Vector(sh.u).normalized(), Vector(sh.v).normalized()
    return c, u, v


def effective(sh):
    """Valeurs de la forme, décalage (History) compris."""
    d = sh.offset if sh.offset_of else 0.0
    w, h, cr, r, r2 = sh.width, sh.height, sh.corner, sh.radius, sh.radius2
    if d:
        if sh.kind == 'rect':
            w, h = max(1e-6, w + 2 * d), max(1e-6, h + 2 * d)
            cr = max(0.0, cr + d) if cr > 0 else 0.0
        elif sh.kind == 'polygon':
            r = max(1e-6, r + d / math.cos(math.pi / max(3, sh.sides)))
        else:
            r, r2 = max(1e-6, r + d), max(1e-6, r2 + d)
    return w, h, cr, r, r2


def _arc_bezier(c, u, v, a, b, t0, sweep):
    """Points de Bézier (co, poignée gauche, poignée droite) d'un arc d'ellipse c + a cos t u + b sin t v."""
    # un segment par 45° au plus, comme les outils de dessin (core.arc_bezier_data) : un cercle a 8 points de contrôle
    # et s'écarte du cercle vrai de 0,0004 % du rayon (0,027 % avec des segments de 90°)
    n = max(1, int(math.ceil(abs(sweep) / (math.pi / 4) - 1e-9)))
    dt = sweep / n
    k = 4.0 / 3.0 * math.tan(dt / 4.0)
    out = []
    for i in range(n + 1):
        t = t0 + dt * i
        p = c + u * (a * math.cos(t)) + v * (b * math.sin(t))
        d = u * (-a * math.sin(t)) + v * (b * math.cos(t))
        out.append([p, p - d * k, p + d * k])
    return out


# --------------------------------------------------------------------------
# Décalage d'une ellipse : la vraie courbe parallèle (et non l'ellipse a + d, b + d, fausse entre les axes)
# --------------------------------------------------------------------------

def _ell_pieces(a, b, d):
    """Intervalles de paramètre gardés de la courbe parallèle P(t) + d N(t) (N normale extérieure).
    Vers l'intérieur au-delà du rayon de courbure minimal (min² / max), la courbe parallèle fait des boucles (queues
    d'aronde) aux bouts du grand axe : on garde les deux arcs, qui se coupent sur le grand axe et s'y rejoignent en coin
    (décalage découpé). Retourne (intervalles, coupée), ou (None, True) si la forme disparaît (|d| >= petit rayon)."""
    lo, hi = min(a, b), max(a, b)
    dl = -d
    if d >= 0 or dl * hi <= lo * lo * (1 + 1e-12):
        return [(k * math.pi / 2, (k + 1) * math.pi / 2) for k in range(4)], False
    if dl >= lo * (1 - 1e-9):
        return None, True
    # w(t) = |P'(t)| : les deux arcs se coupent sur le grand axe là où w = dl * max / min
    w2 = (dl * hi / lo) ** 2
    if a >= b:
        s = math.asin(math.sqrt(min(1.0, max(0.0, (w2 - b * b) / (a * a - b * b)))))
        return [(s, math.pi - s), (math.pi + s, 2 * math.pi - s)], True
    s = math.acos(math.sqrt(min(1.0, max(0.0, (w2 - a * a) / (b * b - a * a)))))
    return [(-s, s), (math.pi - s, math.pi + s)], True


def _ell_off_pt(a, b, d, t):
    """Points (x, y) et dérivées de la courbe parallèle, dans le repère de l'ellipse (t : tableau numpy)."""
    ct, st = np.cos(t), np.sin(t)
    w = np.sqrt((b * ct) ** 2 + (a * st) ** 2)
    k = 1.0 + d * a * b / w ** 3                 # Q' = P' (1 + d κ), κ = a b / w³
    return ct * (a + d * b / w), st * (b + d * a / w), -a * st * k, b * ct * k


def ellipse_offset_bezier(c, u, v, a, b, d, tol=None):
    """Points de Bézier [co, hl, hr] (fermée) de la courbe à distance d (négatif : dedans) de l'ellipse
    c + a cos t u + b sin t v, à moins de tol de la vraie courbe (par défaut 1e-5 de la taille). None si elle disparaît."""
    pieces, _cut = _ell_pieces(a, b, d)
    if pieces is None:
        return None
    size = max(a, b) + abs(d)
    tol = tol or 1e-5 * size
    S = np.linspace(0.0, 1.0, 9)[1:-1][None, :]
    m = 1.0 - S
    out = []
    for t0, t1 in pieces:
        # coupé aux quadrants (points remarquables), puis en n morceaux égaux (Hermite, dérivées exactes) jusqu'à tol
        cuts = [t0] + [k * math.pi / 2 for k in range(-4, 9) if t0 + 1e-9 < k * math.pi / 2 < t1 - 1e-9] + [t1]
        piece = []
        for q0, q1 in zip(cuts, cuts[1:]):
            n = 1
            while True:
                T = np.linspace(q0, q1, n + 1)
                x, y, dx, dy = _ell_off_pt(a, b, d, T)
                h = (q1 - q0) / n / 3.0
                xs, ys, _dx, _dy = _ell_off_pt(a, b, d, T[:-1, None] + S * (3 * h))
                X0, X1, Y0, Y1 = x[:-1, None], x[1:, None], y[:-1, None], y[1:, None]
                bx = X0 * m ** 3 + (X0 + dx[:-1, None] * h) * 3 * m * m * S + (X1 - dx[1:, None] * h) * 3 * m * S * S + X1 * S ** 3
                by = Y0 * m ** 3 + (Y0 + dy[:-1, None] * h) * 3 * m * m * S + (Y1 - dy[1:, None] * h) * 3 * m * S * S + Y1 * S ** 3
                if float(np.hypot(bx - xs, by - ys).max()) <= tol or n >= 128:
                    break
                n *= 2
            for i in range(n + 1):
                p = c + u * float(x[i]) + v * float(y[i])
                tg = u * float(dx[i] * h) + v * float(dy[i] * h)
                if piece and i == 0:
                    piece[-1][2] = p + tg              # (jonction de deux quadrants : le même point)
                    continue
                piece.append([p, p - tg, p + tg])
        if out and (out[-1][0] - piece[0][0]).length < 1e-9 * size:
            out[-1][2] = piece[0][2]                   # jonction (coin d'un décalage découpé : poignées libres)
            piece = piece[1:]
        out.extend(piece)
    if len(out) > 1 and (out[-1][0] - out[0][0]).length < 1e-9 * size:
        out[0][1] = out[-1][1]
        out.pop()
    return out


_GT = np.array((0.04691007703066800, 0.23076534494715845, 0.5, 0.76923465505284155, 0.95308992296933200))
_GW = np.array((0.11846344252809454, 0.23931433524968324, 0.28444444444444444, 0.23931433524968324, 0.11846344252809454))


def ellipse_offset_measure(a, b, d):
    """(longueur, aire) de la courbe décalée d'une ellipse, découpée ou non (Gauss, ~1e-12) ; None si elle disparaît."""
    pieces, _cut = _ell_pieces(a, b, d)
    if pieces is None:
        return None
    L = A = 0.0
    for t0, t1 in pieces:
        n = 256
        e = np.linspace(t0, t1, n + 1)
        T = (e[:-1, None] + _GT[None, :] * (e[1:] - e[:-1])[:, None]).ravel()
        W = np.tile(_GW, n) * (t1 - t0) / n
        x, y, dx, dy = _ell_off_pt(a, b, d, T)
        L += float((np.hypot(dx, dy) * W).sum())
        A += float(((x * dy - y * dx) * W).sum()) * 0.5
    return L, abs(A)


def _ell_offset_of(sh):
    """(a, b, d) d'une ellipse décalée (History) dont la courbe est la vraie parallèle, sinon None."""
    if sh.kind == 'ellipse' and sh.offset_of and sh.offset:
        return sh.radius, sh.radius2, sh.offset
    return None


def outline(sh):
    """('poly', points, fermée) ou ('bezier', [(co, hl, hr)], fermée), en coordonnées locales de l'objet."""
    c, u, v = _frame(sh)
    w, h, cr, r, r2 = effective(sh)
    if sh.kind == 'rect':
        hw, hh = w / 2.0, h / 2.0
        cr = min(cr, hw, hh)
        if cr <= 1e-9:
            return ('poly', [c - u * hw - v * hh, c + u * hw - v * hh, c + u * hw + v * hh, c - u * hw + v * hh], True)
        arcs = []
        corners = ((hw - cr, -hh + cr, -math.pi / 2), (hw - cr, hh - cr, 0.0),
                   (-hw + cr, hh - cr, math.pi / 2), (-hw + cr, -hh + cr, math.pi))
        for x, y, t0 in corners:
            arcs.append(_arc_bezier(c + u * x + v * y, u, v, cr, cr, t0, math.pi / 2))
        # côtés droits : poignées dans l'alignement du côté (fin d'un arc -> début du suivant)
        for j in range(4):
            a, b = arcs[j][-1], arcs[(j + 1) % 4][0]
            seg = b[0] - a[0]
            a[2] = a[0] + seg / 3.0
            b[1] = b[0] - seg / 3.0
        return ('bezier', [p for arc in arcs for p in arc], True)
    if sh.kind == 'polygon':
        n = max(3, sh.sides)
        return ('poly', [c + u * (r * math.cos(sh.start + 2 * math.pi * k / n)) + v * (r * math.sin(sh.start + 2 * math.pi * k / n))
                         for k in range(n)], True)
    if sh.kind == 'circle':
        return ('bezier', _arc_bezier(c, u, v, r, r, 0.0, 2 * math.pi)[:-1], True)
    if sh.kind == 'ellipse':
        eo = _ell_offset_of(sh)
        if eo is not None:
            B = ellipse_offset_bezier(c, u, v, *eo)
            if B is None:              # (décalage plus grand que le petit rayon : il ne reste qu'un point au centre)
                B = _arc_bezier(c, u, v, 1e-6, 1e-6, 0.0, 2 * math.pi)[:-1]
            return ('bezier', B, True)
        return ('bezier', _arc_bezier(c, u, v, r, r2, 0.0, 2 * math.pi)[:-1], True)
    if sh.kind == 'arc':
        return ('bezier', _arc_bezier(c, u, v, r, r, sh.start, sh.sweep), False)
    return None


def outline_points(sh, per_seg=12):
    """Contour échantillonné (pour un maillage)."""
    o = outline(sh)
    if o is None:
        return [], False
    if o[0] == 'poly':
        return o[1], o[2]
    B, closed = o[1], o[2]
    pts = []
    pairs = list(zip(B, B[1:])) + ([(B[-1], B[0])] if closed else [])
    for a, b in pairs:
        p0, p1, p2, p3 = a[0], a[2], b[1], b[0]
        straight = ((p1 - p0).cross(p3 - p0).length < 1e-12 and (p2 - p0).cross(p3 - p0).length < 1e-12)
        steps = 1 if straight else per_seg
        for i in range(steps):
            t = i / steps
            mt = 1 - t
            pts.append(p0 * mt ** 3 + p1 * 3 * mt * mt * t + p2 * 3 * mt * t * t + p3 * t ** 3)
    if not closed:
        pts.append(B[-1][0])
    return pts, closed


def features(sh):
    """Points remarquables (locaux) sur lesquels une cote peut s'accrocher : coins, quadrants, bouts, centre."""
    c, u, v = _frame(sh)
    w, h, _cr, r, r2 = effective(sh)
    if sh.kind == 'rect':
        hw, hh = w / 2.0, h / 2.0
        return [c - u * hw - v * hh, c + u * hw - v * hh, c + u * hw + v * hh, c - u * hw + v * hh,
                c - v * hh, c + u * hw, c + v * hh, c - u * hw, c]
    if sh.kind == 'polygon':
        return outline(sh)[1] + [c]
    if sh.kind in {'circle', 'ellipse'}:
        b = r if sh.kind == 'circle' else r2
        eo = _ell_offset_of(sh)
        if eo is not None:
            pieces, cut = _ell_pieces(*eo)
            if pieces is None:
                return [c, c, c, c, c]
            if cut:                   # décalage découpé : les bouts du grand axe sont les coins
                x, y, _dx, _dy = _ell_off_pt(eo[0], eo[1], eo[2], np.array([pieces[0][0]]))
                if eo[0] >= eo[1]:
                    r = float(x[0])
                else:
                    b = float(y[0])
        return [c + u * r, c + v * b, c - u * r, c - v * b, c]
    if sh.kind == 'arc':
        return [c + u * (r * math.cos(sh.start)) + v * (r * math.sin(sh.start)),
                c + u * (r * math.cos(sh.start + sh.sweep)) + v * (r * math.sin(sh.start + sh.sweep)), c,
                c + u * (r * math.cos(sh.start + sh.sweep / 2)) + v * (r * math.sin(sh.start + sh.sweep / 2))]
    return []


# --------------------------------------------------------------------------
# Écriture dans l'objet
# --------------------------------------------------------------------------

def _write_curve(obj, sh):
    cu = obj.data
    o = outline(sh)
    if o is None:
        return
    cu.splines.clear()
    if o[0] == 'poly':
        P, closed = o[1], o[2]
        sp = cu.splines.new('POLY')
        sp.points.add(len(P) - 1)
        for pt, p in zip(sp.points, P):
            pt.co = (p.x, p.y, p.z, 1.0)
        sp.use_cyclic_u = closed
    else:
        B, closed = o[1], o[2]
        sp = cu.splines.new('BEZIER')
        sp.bezier_points.add(len(B) - 1)
        for bp, (p, hl, hr) in zip(sp.bezier_points, B):
            bp.handle_left_type = bp.handle_right_type = 'FREE'
            bp.co, bp.handle_left, bp.handle_right = p, hl, hr
        sp.use_cyclic_u = closed
    if sh.kind in {'circle', 'arc', 'ellipse'}:
        obj["dessin_centre"] = tuple(Vector(sh.center))
    cu.update_tag()


def _write_mesh(obj, sh):
    me = obj.data
    had_face = len(me.polygons) > 0
    nrm = None
    if had_face:
        acc = Vector()
        for poly in me.polygons:
            acc += Vector(poly.normal) * poly.area
        nrm = acc.normalized() if acc.length > 1e-12 else None
    P, closed = outline_points(sh)
    if len(P) < 2:
        return
    bm = bmesh.new()
    vs = [bm.verts.new(p) for p in P]
    pairs = list(zip(vs, vs[1:])) + ([(vs[-1], vs[0])] if closed and len(vs) > 2 else [])
    for a, b in pairs:
        bm.edges.new((a, b))
    if had_face and closed and len(vs) > 2:
        f = bm.faces.new(vs)
        f.normal_update()
        if nrm is not None and f.normal.dot(nrm) < 0:
            f.normal_flip()
    bm.to_mesh(me)
    bm.free()
    me.update()


def rebuild_shape(obj, follow=True):
    """Redessine la forme d'après ses valeurs ; met à jour ce qui en dépend (offsets, cotes)."""
    sh = shape_of(obj)
    if sh is None:
        return False
    if sh.sig and sh.sig != geom_sig(obj):
        return False             # modifiée par un autre outil : elle n'est plus pilotée
    if follow:
        _link_dims_at(obj)          # cotes posées sur ses points avant ce changement : elles le suivront
        for o in list(bpy.data.objects):          # (et celles posées sur ses copies décalées, qui vont bouger aussi)
            s2 = shape_of(o)
            if s2 is not None and o is not obj and s2.offset_of and offset_source(o) == obj:
                _link_dims_at(o)
    if obj.type == 'CURVE':
        _write_curve(obj, sh)
    elif obj.type == 'MESH':
        _write_mesh(obj, sh)
    else:
        return False
    sh.sig = geom_sig(obj)
    _store_feats(obj)
    obj.update_tag()
    _sync_instances(obj, sh)
    if follow:
        for o in list(bpy.data.objects):
            s2 = shape_of(o)
            if s2 is not None and o is not obj and s2.offset_of and offset_source(o) == obj:
                copy_values(sh, s2, obj, o)
                rebuild_shape(o, follow=False)
                update_dimensions_of(o)
        update_dimensions_of(obj)
    return True


def _sync_instances(obj, sh):
    """Instances (objets qui partagent la géométrie, copie liée) : elles prennent les mêmes valeurs et restent pilotées
    (sinon leur forme, changée par la source, ne correspond plus à leurs valeurs et elles cessent d'être paramétriques)."""
    try:
        if obj.data is None or obj.data.users < 2:
            return
        others = [o for o in bpy.data.objects if o is not obj and o.data is obj.data]
    except (AttributeError, ReferenceError):
        return
    _BUSY["on"] = True
    try:
        for o in others:
            d = o.wd_shape
            d.kind = sh.kind
            for k in ("width", "height", "corner", "radius", "radius2", "sides", "start", "sweep", "offset",
                      "offset_of", "center", "u", "v", "sig"):
                setattr(d, k, getattr(sh, k))
    except (AttributeError, ReferenceError, TypeError):
        pass
    finally:
        _BUSY["on"] = False


def copy_values(src, dst, src_obj=None, dst_obj=None):
    """Valeurs de la forme source vers sa copie décalée ; avec les objets, aussi son centre et ses axes (une cote pilotante
    déplace le centre de la source : la copie doit rester concentrique)."""
    _BUSY["on"] = True
    try:
        for k in ("width", "height", "corner", "radius", "radius2", "sides", "start", "sweep"):
            setattr(dst, k, getattr(src, k))
        if src_obj is not None and dst_obj is not None:
            Mx = world_matrix(dst_obj).inverted() @ world_matrix(src_obj)
            R = Mx.to_3x3()
            dst.center = tuple(Mx @ Vector(src.center))
            dst.u = tuple((R @ Vector(src.u)).normalized())
            dst.v = tuple((R @ Vector(src.v)).normalized())
    finally:
        _BUSY["on"] = False


def set_values(obj, **kw):
    """Change plusieurs valeurs puis redessine une seule fois."""
    sh = shape_of(obj)
    if sh is None:
        return False
    _BUSY["on"] = True
    try:
        for k, val in kw.items():
            if k in {"center", "u", "v"}:
                setattr(sh, k, tuple(val))
            else:
                setattr(sh, k, val)
    finally:
        _BUSY["on"] = False
    return rebuild_shape(obj)


# --------------------------------------------------------------------------
# Création : les formes dessinées deviennent paramétriques
# --------------------------------------------------------------------------

def _set(obj, kind, center_w, u_w, v_w, **vals):
    inv = obj.matrix_basis.inverted()
    inv3 = obj.matrix_basis.to_3x3().inverted()
    sh = obj.wd_shape
    _BUSY["on"] = True
    try:
        sh.kind = kind
        sh.center = tuple(inv @ Vector(center_w))
        sh.u = tuple((inv3 @ Vector(u_w)).normalized())
        sh.v = tuple((inv3 @ Vector(v_w)).normalized())
        for k, val in vals.items():
            setattr(sh, k, val)
        sh.offset_of = ""
        sh.offset_uid = ""
        sh.offset = 0.0
    finally:
        _BUSY["on"] = False
    if obj.type == 'CURVE' and kind in {'rect', 'polygon'}:
        sh.sig = geom_sig(obj)       # (le contour dessiné est déjà le bon)
        _store_feats(obj)
    else:
        sh.sig = ""
        rebuild_shape(obj, follow=False)
    return True


def tag_shape(obj, kind, spec):
    """Rend paramétrique une forme que l'outil vient de dessiner (spec : celle de l'outil, en coordonnées monde)."""
    if obj is None or obj.type not in {'CURVE', 'MESH'}:
        return False
    try:
        if kind == 'rect':
            P = [Vector(p) for p in spec[1]][:4]
            if len(P) < 4:
                return False
            e1, e2 = P[1] - P[0], P[3] - P[0]
            w, h = e1.length, e2.length
            if w < 1e-9 or h < 1e-9 or abs(e1.dot(e2)) > 1e-5 * w * h or (P[2] - (P[1] + e2)).length > 1e-6 * (w + h):
                return False
            return _set(obj, 'rect', (P[0] + P[2]) / 2.0, e1 / w, e2 / h, width=w, height=h, corner=0.0)
        if kind == 'poly':
            P = [Vector(p) for p in spec[1]]
            n = len(P)
            if n < 3:
                return False
            c = sum(P, Vector()) / n
            R = [(p - c).length for p in P]
            S = [(P[(i + 1) % n] - P[i]).length for i in range(n)]
            r = sum(R) / n
            if r < 1e-9 or max(R) - min(R) > 1e-5 * r or max(S) - min(S) > 1e-5 * r:
                return False      # (polygone étoilé ou quelconque : il reste une polyligne)
            u = (P[0] - c) / R[0]
            w = P[1] - c
            v = w - u * w.dot(u)
            if v.length < 1e-12:
                return False
            return _set(obj, 'polygon', c, u, v.normalized(), radius=r, sides=n, start=0.0)
        if kind == 'circle':
            _, c, u, v, r = spec
            return _set(obj, 'circle', Vector(c), Vector(u), Vector(v), radius=float(r))
        if kind == 'arc':
            _, c, u, v, r, t0, sweep = spec
            return _set(obj, 'arc', Vector(c), Vector(u), Vector(v), radius=float(r), start=float(t0), sweep=float(sweep))
        if kind == 'ellipse':
            _, c, A, W = spec
            A, W = Vector(A), Vector(W)
            a, b = A.length, W.length
            if a < 1e-9 or b < 1e-9 or abs(A.dot(W)) > 1e-5 * a * b:
                return False
            return _set(obj, 'ellipse', Vector(c), A / a, W / b, radius=a, radius2=b)
    except (AttributeError, TypeError, ValueError, IndexError, ZeroDivisionError):
        return False
    return False


def transfer_shape(src, dst):
    """La forme paramétrique de src passe à dst (profil d'une extrusion faite avec History, copie décalée...)."""
    s = shape_of(src)
    if s is None or dst is None:
        return False
    M = world_matrix(dst).inverted() @ world_matrix(src)
    M3 = M.to_3x3()
    d = dst.wd_shape
    _BUSY["on"] = True
    try:
        d.kind = s.kind
        for k in ("width", "height", "corner", "radius", "radius2", "sides", "start", "sweep", "offset"):
            setattr(d, k, getattr(s, k))
        d.offset_of = s.offset_of
        d.offset_uid = s.offset_uid
        d.center = tuple(M @ Vector(s.center))
        d.u = tuple((M3 @ Vector(s.u)).normalized())
        d.v = tuple((M3 @ Vector(s.v)).normalized())
    finally:
        _BUSY["on"] = False
    d.sig = ""
    rebuild_shape(dst, follow=False)
    return True


def bake_offset(obj):
    """La forme n'est plus un décalage qui suit sa source (copie d'un décalage) : ses valeurs deviennent les siennes."""
    sh = shape_of(obj)
    if sh is None or not sh.offset_of:
        return
    if sh.kind == 'ellipse' and sh.offset:
        sh.kind = ""              # (le décalage d'une ellipse n'est pas une ellipse : il devient une courbe libre)
        return
    w, h, cr, r, r2 = effective(sh)
    _BUSY["on"] = True
    try:
        sh.width, sh.height, sh.corner, sh.radius, sh.radius2 = w, h, cr, r, r2
        sh.offset_of = ""
        sh.offset_uid = ""
        sh.offset = 0.0
    finally:
        _BUSY["on"] = False


def make_offset(context, src, dist):
    """Offset avec History : une copie de la forme, à `dist` (négatif : vers l'intérieur), qui suit la forme source."""
    s = shape_of(src)
    if s is None or not is_parametric(src):
        return None
    root, base = src, 0.0
    src0 = offset_source(src)
    if src0 is not None:
        root, base = src0, s.offset     # décalage d'un décalage : depuis la forme d'origine
    if s.kind == 'ellipse' and _ell_pieces(s.radius, s.radius2, base + float(dist))[0] is None:
        return None               # (plus grand que le petit rayon : rien à dessiner)
    new = src.copy()
    new.data = src.data.copy()
    new.name = "Offset"
    if UID_KEY in new.keys():
        del new[UID_KEY]                 # (la copie n'est pas la source : son identifiant lui est propre)
    for c in (src.users_collection or [context.scene.collection]):
        c.objects.link(new)
    for md in list(new.modifiers):
        new.modifiers.remove(md)
    d = new.wd_shape
    _BUSY["on"] = True
    try:
        d.offset_of = root.name
        d.offset_uid = obj_uid(root)
        d.offset = base + float(dist)
    finally:
        _BUSY["on"] = False
    d.sig = ""
    rebuild_shape(new, follow=False)
    try:
        from .linetypes import lt_apply
        lt_apply(new)
    except (ImportError, RuntimeError, AttributeError):
        pass
    return new


# --------------------------------------------------------------------------
# Cotes : associées aux points de la forme, et pilotantes
# --------------------------------------------------------------------------

def _dim_data(o):
    try:
        return json.loads(o["dessin_dim"])
    except (KeyError, ValueError, TypeError):
        return None


def match_features(obj, pts_world, tol=None):
    """Indices des points remarquables de la forme qui coïncident avec ces points (monde), ou None."""
    sh = shape_of(obj)
    if sh is None:
        return None
    F = [world_matrix(obj) @ f for f in features(sh)]
    if not F:
        return None
    size = max((a - b).length for a in F for b in F[:1]) or 1.0
    tol = tol or 1e-5 * max(size, 1.0)
    out = []
    for p in pts_world:
        p = Vector(p)
        best = min(range(len(F)), key=lambda i: (F[i] - p).length)
        if (F[best] - p).length > tol:
            return None
        out.append(best)
    return out


_LINK_CACHE = {"key": None, "got": None}


def link_dimension(dim, write=True):
    """Cherche la forme dont la cote mesure deux points remarquables ; mémorise le lien dans la cote."""
    if not write:
        # panneau Properties (à chaque dessin) : la recherche passe sur toutes les formes du fichier ; le résultat ne
        # change pas tant que la scène n'a pas été mise à jour
        try:
            from .drawing import _HOVER
            key = (dim.as_pointer(), dim.get("dessin_dim"), _HOVER["version"], len(bpy.data.objects))
        except (ImportError, AttributeError, ReferenceError, KeyError):
            key = None
        if key is not None and _LINK_CACHE["key"] == key:
            got = _LINK_CACHE["got"]
            try:
                if got is None or got[0].name:
                    return got
            except ReferenceError:
                pass
        got = _link_dimension(dim, False)
        _LINK_CACHE["key"], _LINK_CACHE["got"] = key, got
        return got
    return _link_dimension(dim, write)


def _link_dimension(dim, write):
    data = _dim_data(dim)
    if not data or _norm(data.get("cls")) != "dessin.cotation" or len(data.get("points", [])) < 2:
        return None
    link = data.get("shape")
    if link:
        o = ref_object(link[0], data.get("shape_uid", ""))
        if o is not None and is_parametric(o):
            n = len(features(shape_of(o)))
            if max(link[1], link[2]) < n:       # (polygone qui a perdu des côtés : le lien ne vaut plus)
                return o, link[1], link[2]
        if write:
            data.pop("shape", None)
            dim["dessin_dim"] = json.dumps(data)
    for o in bpy.data.objects:
        if shape_of(o) is None or not is_parametric(o):
            continue
        idx = match_features(o, data["points"][:2])
        if idx is not None and idx[0] != idx[1]:
            if write:
                data["shape"] = [o.name, idx[0], idx[1]]
                data["shape_uid"] = obj_uid(o)
                data["shape_q"] = list(world_matrix(o).to_quaternion())
                dim["dessin_dim"] = json.dumps(data)
                _FOLLOW["ver"] += 1
            return o, idx[0], idx[1]
    return None


def world_matrix(obj):
    """Matrice monde à jour, même juste après un changement de position pas encore évalué (origine recentrée)."""
    M = obj.matrix_basis.copy()
    p = obj.parent
    if p is not None:
        M = world_matrix(p) @ obj.matrix_parent_inverse @ M
    return M


def _store_feats(obj):
    """Points remarquables (monde) au moment où la forme est dessinée : une cote posée dessus est reconnue ensuite."""
    sh = shape_of(obj)
    if sh is None:
        return
    try:
        # en coordonnées de l'objet (et non du monde) : déplacée après coup, la forme reconnaît encore ses cotes ; une copie
        # ailleurs ne prend pas celles de l'original
        obj["wd_shape_featL"] = json.dumps([list(f) for f in features(sh)])
    except (TypeError, ValueError, AttributeError):
        pass


def _link_dims_at(obj):
    try:
        mw = world_matrix(obj)
        F = [mw @ Vector(p) for p in json.loads(obj.get("wd_shape_featL", "[]"))]
    except (ValueError, TypeError):
        return
    if not F:
        return
    size = max((a - F[0]).length for a in F) or 1.0
    tol = 1e-5 * max(size, 1.0)
    sh = shape_of(obj)
    F_now = [world_matrix(obj) @ f for f in features(sh)] if sh is not None else []
    for o in bpy.data.objects:
        if "dessin_dim" not in o.keys():
            continue
        data = _dim_data(o)
        if not data or _norm(data.get("cls")) != "dessin.cotation" or data.get("shape") or len(data.get("points", [])) < 2:
            continue
        idx = None
        for FF in (F, F_now):           # points mémorisés au tracé, sinon points actuels de la forme
            if len(FF) != len(F):
                continue
            idx = []
            for p in data["points"][:2]:
                p = Vector(p)
                b = min(range(len(FF)), key=lambda i: (FF[i] - p).length)
                if (FF[b] - p).length > tol:
                    break
                idx.append(b)
            if len(idx) == 2 and idx[0] != idx[1]:
                break
        if idx and len(idx) == 2 and idx[0] != idx[1]:
            data["shape"] = [obj.name, idx[0], idx[1]]
            data["shape_uid"] = obj_uid(obj)
            data["shape_q"] = list(world_matrix(obj).to_quaternion())
            o["dessin_dim"] = json.dumps(data)


def _norm(name):
    from .settings import norm_cls
    return norm_cls(name)


def update_dimensions_of(obj):
    """Les cotes accrochées à la forme suivent ses points."""
    try:
        from .settings import rebuild_dimension
    except ImportError:
        return
    sh = shape_of(obj)
    if sh is None:
        return
    F = [world_matrix(obj) @ f for f in features(sh)]
    # d'abord les cotes liées à cette forme (lecture seule) ; seules celles-là sont ensuite retrouvées par leur nom
    # (bpy.data.objects.get coûte ~0,1 ms sur un gros fichier : 300 cotes = 25 ms à chaque changement de valeur)
    names = []
    my_uid = obj.get(UID_KEY)
    for o in bpy.data.objects:
        if "dessin_dim" not in o.keys():
            continue
        data = _dim_data(o)
        link = data.get("shape") if data else None
        if link and (link[0] == obj.name or (my_uid and data.get("shape_uid") == my_uid)):
            names.append(o.name)             # (par son nom, ou par son identifiant si la forme a été renommée)
    for name in names:
        o = bpy.data.objects.get(name)       # (reconstruire une cote remplace son objet)
        if o is None or "dessin_dim" not in o.keys():
            continue
        data = _dim_data(o)
        link = data.get("shape") if data else None
        if not link:
            continue
        uid = data.get("shape_uid", "")
        if link[0] != obj.name or (uid and obj.get(UID_KEY) != uid):
            # renommée depuis : le lien la retrouve par son identifiant (un autre objet du même nom n'est pas elle)
            if not uid or obj.get(UID_KEY) != uid or ref_object(link[0], uid) != obj:
                continue
            link[0] = obj.name
        i, j = link[1], link[2]
        if max(i, j) >= len(F):
            data.pop("shape", None)              # (points disparus : la cote n'est plus liée, on ne la laisse pas fausse)
            o["dessin_dim"] = json.dumps(data)
            continue
        old = [Vector(p) for p in data["points"][:2]]
        new = [F[i], F[j]]
        q_now = world_matrix(obj).to_quaternion()
        q_then = Quaternion(data["shape_q"]) if data.get("shape_q") else q_now
        dq = q_now @ q_then.inverted()
        turned = dq.angle > 1e-7
        if all((a - b).length < 1e-9 for a, b in zip(old, new)) and not turned:
            continue
        mid0, mid1 = (old[0] + old[1]) / 2.0, (new[0] + new[1]) / 2.0
        if turned:
            # la forme a tourné (façade tournée autour de Z) : le plan de la cote et sa ligne tournent avec elle, sinon la
            # mesure se fait dans l'ancien plan (« 0.00 »)
            for key in ("right", "towards"):
                if data.get(key):
                    data[key] = list(dq @ Vector(data[key]))
            if data.get("uvn"):
                data["uvn"] = [list(dq @ Vector(a)) for a in data["uvn"]]
            data["cur"] = list(mid1 + dq @ (Vector(data["cur"]) - mid0))
        else:
            data["cur"] = list(Vector(data["cur"]) + (mid1 - mid0))
        data["points"][0], data["points"][1] = list(new[0]), list(new[1])
        data["shape_q"] = list(q_now)
        o["dessin_dim"] = json.dumps(data)
        try:
            rebuild_dimension(bpy.context, o)
        except (RuntimeError, ReferenceError, KeyError, ValueError):
            pass


def dim_measure(data):
    """Valeur mesurée par une cote linéaire (Aligned / Horizontal / Vertical), dans les unités de Blender."""
    from .core import plane_axes
    a, b = Vector(data["points"][0]), Vector(data["points"][1])
    d = b - a
    mode = int(data.get("mode", 0))
    if mode in (1, 2):
        uvn = data.get("uvn")
        if uvn:
            u, v = Vector(uvn[0]), Vector(uvn[1])
        else:
            u, v, _n = plane_axes(data.get("axis", 'TOP'))
        return abs(d.dot(u if mode == 1 else v))
    return d.length


def drive_dimension(dim, value):
    """Cote pilotante : la forme liée change pour que la cote vaille `value`. Le premier point mesuré reste en place.
    Sur un décalage (History), c'est la forme d'origine qui change, du même écart : le décalage suit à sa distance.
    Retourne un message d'erreur ('' si c'est fait)."""
    got = link_dimension(dim)
    if got is None:
        return "this dimension is not on the points of a parametric shape"
    obj, i, j = got
    data = _dim_data(dim)
    cur = dim_measure(data)
    if cur < 1e-12 or value <= 0:
        return "invalid value"
    sh = shape_of(obj)
    F = features(sh)
    if max(i, j) >= len(F):
        return "the dimension is no longer on the points of the shape"
    pi, pj = F[i], F[j]
    d_loc = pj - pi
    c, u, v = _frame(sh)
    k = value / cur
    target, tsh = obj, sh
    src0 = offset_source(obj)
    if src0 is not None and shape_of(src0):
        target = src0
        tsh = shape_of(target)
    M_t = world_matrix(target).inverted() @ world_matrix(obj)          # repère du décalage -> repère de la source

    def apply(**kw):
        if target is not obj and "center" in kw:
            kw["center"] = tuple(Vector(tsh.center) + M_t.to_3x3() @ (Vector(kw["center"]) - c))
        return "" if set_values(target, **kw) else "the shape could not be changed"
    if sh.kind == 'rect':
        w_eff, h_eff = effective(sh)[:2]
        L = d_loc.length or 1.0
        for axis, size, key in ((u, w_eff, "width"), (v, h_eff, "height")):
            if abs(d_loc.dot(axis)) / L > 0.999:
                new_eff = size * k
                fi = (pi - c).dot(axis) / size          # place du point fixe dans la largeur (-0,5 / 0 / 0,5)
                c2 = c + axis * (fi * (size - new_eff))
                base = getattr(tsh, key) + (new_eff - size)
                if base <= 1e-6:
                    return "invalid value"
                return apply(**{key: base, "center": c2})
        return "a diagonal dimension cannot drive a rectangle"
    _w, _h, _cr, r_eff, r2_eff = effective(sh)
    if sh.kind == 'ellipse':
        du = abs(d_loc.normalized().dot(u)) if d_loc.length else 0
        if du > 0.999:
            nr = tsh.radius + r_eff * (k - 1.0)
            return apply(radius=nr) if nr > 1e-6 else "invalid value"
        if abs(d_loc.normalized().dot(v)) > 0.999:
            nr = tsh.radius2 + r2_eff * (k - 1.0)
            return apply(radius2=nr) if nr > 1e-6 else "invalid value"
        return "this dimension cannot drive the ellipse"
    nr = tsh.radius + r_eff * (k - 1.0)          # (sur la forme elle-même : radius * k ; sur un décalage, le même écart)
    return apply(radius=nr) if nr > 1e-6 else "invalid value"



# --------------------------------------------------------------------------
# Cotes associatives : une cote posée sur les points d'une forme la suit quand on la déplace, la tourne ou la redimensionne
# --------------------------------------------------------------------------

_FOLLOW = {"ver": 0, "key": None, "names": set(), "uids": set(), "pending": set(), "timer": False}


def associate_dimension(dim):
    """Cote linéaire neuve : si ses deux points sont des points remarquables d'une forme, elle lui est liée (elle suivra
    ses valeurs et ses déplacements)."""
    try:
        return link_dimension(dim, write=True)
    except (ReferenceError, AttributeError, KeyError, TypeError, ValueError):
        return None


def _linked_shapes():
    """(noms, identifiants) des formes qui ont des cotes liées ; recalculé seulement quand les liens ou les objets changent."""
    key = (_FOLLOW["ver"], len(bpy.data.objects))
    if _FOLLOW["key"] != key:
        names, uids = set(), set()
        for o in bpy.data.objects:
            if "dessin_dim" not in o.keys():
                continue
            data = _dim_data(o)
            link = data.get("shape") if data else None
            if link:
                names.add(link[0])
                if data.get("shape_uid"):
                    uids.add(data["shape_uid"])
        _FOLLOW["key"], _FOLLOW["names"], _FOLLOW["uids"] = key, names, uids
    return _FOLLOW["names"], _FOLLOW["uids"]


def _follow_flush():
    try:
        from .annotations import _transform_running
        if _transform_running():
            return 0.2                    # (pendant le glisser : on reconstruit une seule fois, au lâcher)
    except ImportError:
        pass
    names, _FOLLOW["pending"] = _FOLLOW["pending"], set()
    _FOLLOW["timer"] = False
    for name in names:
        o = bpy.data.objects.get(name)
        if o is not None and is_parametric(o):
            try:
                update_dimensions_of(o)
            except (ReferenceError, RuntimeError, KeyError, ValueError):
                pass
    return None


@bpy.app.handlers.persistent
def dims_follow_depsgraph(scene, depsgraph):
    """Une forme cotée bouge (déplacement, rotation, échelle, son parent qui bouge) : ses cotes suivent, juste après."""
    try:
        names, uids = None, None
        for u in depsgraph.updates:
            if not u.is_updated_transform:
                continue
            idb = u.id
            if not isinstance(idb, bpy.types.Object) or idb.type not in {'CURVE', 'MESH'}:
                continue
            if names is None:
                names, uids = _linked_shapes()
                if not names:
                    return
            ob = bpy.data.objects.get(idb.name)
            if ob is None or (ob.name not in names and ob.get(UID_KEY) not in uids):
                continue
            _FOLLOW["pending"].add(ob.name)
        if _FOLLOW["pending"] and not _FOLLOW["timer"]:
            _FOLLOW["timer"] = True
            bpy.app.timers.register(_follow_flush, first_interval=0.05)
    except (ReferenceError, AttributeError, RuntimeError):
        pass

CLASSES = (DESSIN_PG_shape,)
