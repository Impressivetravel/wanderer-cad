"""Wanderer CAD : copies en série au Gizmo (issue #54). Juste après une copie (glisser une flèche ou un arc du Gizmo avec la
touche de copie), on tape :
    *5 puis Entrée : 5 copies au même écart (même distance ou même angle) ;
    /5 puis Entrée : l'écart entre l'original et la copie est partagé en 5, des copies s'ajoutent entre les deux.
Comme dans SketchUp. Le mode ne commence que par * ou / (une longueur, même en pieds et pouces, ne commence jamais par
l'un d'eux : 6 1/2" commence par un chiffre) et s'arrête au premier autre geste. Un seul Ctrl+Z annule la série."""

import math

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

REPEAT_MAX = 1000
_DIGIT_KEYS = {'ZERO': '0', 'ONE': '1', 'TWO': '2', 'THREE': '3', 'FOUR': '4', 'FIVE': '5', 'SIX': '6', 'SEVEN': '7',
               'EIGHT': '8', 'NINE': '9'}
_REPEAT = {"data": None}


# --------------------------------------------------------------------------
# Transformation d'une copie à l'autre
# --------------------------------------------------------------------------

def fit_rigid(A, B):
    """Transformation rigide (rotation + translation, monde) qui envoie les points A sur les points B, ou None."""
    A, B = np.asarray(A, dtype=np.float64), np.asarray(B, dtype=np.float64)
    if len(A) == 0 or A.shape != B.shape:
        return None
    ca, cb = A.mean(axis=0), B.mean(axis=0)
    if len(A) < 3:
        R = np.eye(3)
    else:
        H = (A - ca).T @ (B - cb)
        U, _S, Vt = np.linalg.svd(H)
        d = np.sign(np.linalg.det(Vt.T @ U.T)) or 1.0
        R = Vt.T @ np.diag([1.0, 1.0, d]) @ U.T
    err = np.abs((A - ca) @ R.T + cb - B).max()
    size = max(float(np.ptp(A, axis=0).max()), 1e-9)
    if err > 1e-4 * max(size, 1.0):
        return None                      # (copie déformée, à l'échelle par exemple : pas de série)
    M = Matrix.Identity(4)
    for i in range(3):
        for j in range(3):
            M[i][j] = R[i, j]
    t = cb - R @ ca
    M.translation = Vector(t)
    return M


def has_scale(X):
    s = X.to_scale()
    return max(abs(s.x - 1.0), abs(s.y - 1.0), abs(s.z - 1.0)) > 1e-6


def power(X, t):
    """X^t pour une transformation rigide (vissage : rotation autour d'un axe + glissement le long de cet axe)."""
    q = X.to_quaternion()
    T = X.translation.copy()
    ang = q.angle
    if ang < 1e-9:
        return Matrix.Translation(T * t)
    axis = q.axis.normalized()
    R3 = q.to_matrix()
    # point de l'axe : (I - R) p = composante de T perpendiculaire à l'axe
    t_par = axis * T.dot(axis)
    t_perp = T - t_par
    A = np.eye(3) - np.array(R3)
    p, *_ = np.linalg.lstsq(A, np.array(t_perp), rcond=None)
    p = Vector(p)
    Rt = Quaternion(axis, ang * t).to_matrix().to_4x4()
    return Matrix.Translation(t_par * t) @ Matrix.Translation(p) @ Rt @ Matrix.Translation(-p)


def steps_for(op_char, n, X):
    """Transformations (depuis l'original) des copies à ajouter, la copie déjà posée étant X."""
    if op_char == '*':
        return [power(X, k) if not has_scale(X) else _mat_pow(X, k) for k in range(2, n + 1)]
    return [power(X, k / n) for k in range(1, n)]


def _mat_pow(X, k):
    M = Matrix.Identity(4)
    for _ in range(k):
        M = X @ M
    return M


# --------------------------------------------------------------------------
# Mémoire de la dernière copie
# --------------------------------------------------------------------------

def remember_objects(context, items, dups):
    """Après une copie d'objets au Gizmo : items [(original, matrice monde d'origine)], dups les copies posées."""
    if not items or not dups or len(items) != len(dups):
        _REPEAT["data"] = None
        return
    try:
        obj0, mw0 = items[0]
        X = dups[0].matrix_world @ mw0.inverted()
        _REPEAT["data"] = {"edit": False, "X": X.copy(), "src": [(o.name, mw.copy()) for o, mw in items],
                           "dups": [d.name for d in dups]}
    except (ReferenceError, ValueError, AttributeError):
        _REPEAT["data"] = None


def remember_edit(items_after):
    """Mode Édition : [(objet, indices des sommets copiés, positions monde d'origine, positions monde posées)]."""
    if not items_after:
        _REPEAT["data"] = None
        return
    A = np.concatenate([np.asarray(w0) for _o, _i, w0, _w1 in items_after])
    B = np.concatenate([np.asarray(w1) for _o, _i, _w0, w1 in items_after])
    X = fit_rigid(A, B)
    if X is None:
        _REPEAT["data"] = None
        return
    _REPEAT["data"] = {"edit": True, "X": X, "objs": [(o.name, list(idx)) for o, idx, _w0, _w1 in items_after]}


def start(context):
    """Lance l'écoute de *N / /N (sans effet si rien n'est mémorisé)."""
    if _REPEAT["data"] is None:
        return
    try:
        bpy.ops.dessin.copy_repeat('INVOKE_DEFAULT')
    except RuntimeError:
        _REPEAT["data"] = None


# --------------------------------------------------------------------------
# Application
# --------------------------------------------------------------------------

def apply_objects(context, data, mats):
    from .subd import copy_batch, duplicate_hierarchy
    made = []
    srcs = [(bpy.data.objects.get(name), mw0) for name, mw0 in data["src"]]
    for M in mats:
        with copy_batch():                     # chaque copie de la sélection d'un seul tenant
            for src, mw0 in srcs:
                if src is None:
                    continue
                dup = duplicate_hierarchy(src)
                dup.matrix_world = M @ mw0
                made.append(dup)
    for o in made:
        try:
            o.select_set(True)
        except RuntimeError:
            pass
    return len(made)


def apply_edit(context, data, mats):
    n = 0
    for name, idx in data["objs"]:
        obj = bpy.data.objects.get(name)
        if obj is None or obj.type != 'MESH' or obj.mode != 'EDIT':
            continue
        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        mw = obj.matrix_world
        inv = mw.inverted()
        try:
            verts = [bm.verts[i] for i in idx]
        except IndexError:
            continue
        vset = set(verts)
        geom = list(verts) + [e for e in bm.edges if e.verts[0] in vset and e.verts[1] in vset] \
            + [f for f in bm.faces if all(v in vset for v in f.verts)]
        for M in mats:                      # chaque nouvelle copie part de l'original (revenu en place)
            ret = bmesh.ops.duplicate(bm, geom=geom)
            L = inv @ M @ mw
            for v in ret["geom"]:
                if isinstance(v, bmesh.types.BMVert):
                    v.co = L @ v.co
                    v.select_set(True)
            n += 1
        bm.select_flush_mode()
        bm.normal_update()
        bmesh.update_edit_mesh(obj.data, loop_triangles=True, destructive=True)
    return n


class DESSIN_OT_copy_repeat(bpy.types.Operator):
    bl_idname = "dessin.copy_repeat"
    bl_label = "Repeat Copy"
    bl_description = ("Right after a copy with the Gizmo: type *5 then Enter for 5 copies at the same spacing, "
                      "or /5 for copies at equal intervals between the original and the copy")
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    def invoke(self, context, event):
        if _REPEAT["data"] is None or context.area is None:
            return {'CANCELLED'}
        self.area = context.area
        self.buf = ""
        self.show(context)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def show(self, context, txt=None):
        from .cplane import set_prompt
        if txt is None:
            txt = ("Copy done   [*N: N copies at the same spacing  ·  /N: N equal intervals  ·  Enter: apply]"
                   + (f"   {self.buf}" if self.buf else ""))
        try:
            set_prompt(self.area, txt)
            from .core import tag_view
            tag_view(self.area)
        except (ReferenceError, AttributeError):
            pass

    def stop(self, context):
        _REPEAT["data"] = None
        try:
            from .cplane import set_prompt
            set_prompt(self.area, None)
            from .core import tag_view
            tag_view(self.area)
        except (ReferenceError, AttributeError):
            pass

    def modal(self, context, event):
        et = event.type
        if et in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE', 'TIMER', 'TIMER_REPORT', 'WINDOW_DEACTIVATE', 'NONE'} \
                or et.startswith('TRACKPAD') or et.startswith('NDOF') or event.value == 'RELEASE':
            return {'PASS_THROUGH'}
        if et in {'LEFT_SHIFT', 'RIGHT_SHIFT', 'LEFT_ALT', 'RIGHT_ALT', 'OSKEY', 'LEFT_CTRL', 'RIGHT_CTRL'}:
            return {'PASS_THROUGH'}
        ch = event.unicode or ""
        if et == 'NUMPAD_ASTERIX':
            ch = "*"
        elif et == 'NUMPAD_SLASH':
            ch = "/"
        elif et.startswith('NUMPAD_') and et[-1:].isdigit():
            ch = et[-1]
        elif et in _DIGIT_KEYS and self.buf:
            ch = _DIGIT_KEYS[et]          # clavier AZERTY : la rangée du haut sans Maj donne & é " ' ( … mais c'est un chiffre
        if not self.buf:
            if ch in ("*", "/") and event.value == 'PRESS':
                self.buf = ch
                self.show(context)
                return {'RUNNING_MODAL'}
            self.stop(context)              # un autre geste : la série ne s'applique pas, l'événement suit son cours
            return {'CANCELLED', 'PASS_THROUGH'}
        if event.value != 'PRESS':
            return {'RUNNING_MODAL'}
        if ch.isdigit() and len(self.buf) < 6:
            self.buf += ch
            self.show(context)
            return {'RUNNING_MODAL'}
        if et == 'BACK_SPACE':
            self.buf = self.buf[:-1]
            self.show(context)
            return {'RUNNING_MODAL'}
        if et == 'ESC':
            self.stop(context)
            return {'CANCELLED'}
        if et in {'RET', 'NUMPAD_ENTER', 'SPACE'}:
            return self.apply(context)
        self.stop(context)
        return {'CANCELLED', 'PASS_THROUGH'}

    def apply(self, context):
        data = _REPEAT["data"]
        op_char, digits = self.buf[:1], self.buf[1:]
        if data is None or not digits:
            self.stop(context)
            return {'CANCELLED'}
        n = int(digits)
        if n < 2:
            self.stop(context)
            return {'CANCELLED'}
        if op_char == '/' and has_scale(data["X"]):
            self.report({'WARNING'}, "Copy: /N works after a move or a rotation, not a scale")
            self.stop(context)
            return {'CANCELLED'}
        mats = steps_for(op_char, n, data["X"])
        count = len(mats) * (len(data["src"]) if not data["edit"] else len(data["objs"]))
        if count > REPEAT_MAX:
            self.report({'WARNING'}, f"Too many copies ({count}), limit {REPEAT_MAX}")
            self.stop(context)
            return {'CANCELLED'}
        made = apply_edit(context, data, mats) if data["edit"] else apply_objects(context, data, mats)
        self.stop(context)
        try:
            from .cplane import cmd_log
            cmd_log(f"Copy {op_char}{n}: {made} more cop{'y' if made == 1 else 'ies'}")
        except ImportError:
            pass
        return {'FINISHED'}


CLASSES = (DESSIN_OT_copy_repeat,)
