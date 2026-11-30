"""Poser la matrice monde d'un objet sans perdre ses échelles négatives.

Une affectation de obj.matrix_world décompose la matrice : quand son déterminant est négatif (une symétrie),
Blender donne une échelle (-1, -1, -1) et une rotation de 180°, au lieu de retourner un seul axe. Ici on choisit
les signes d'échelle qui gardent la rotation la plus proche de la rotation actuelle de l'objet."""

from itertools import product

from mathutils import Matrix, Vector


def _rotation_matrix(obj):
    mode = obj.rotation_mode
    if mode == 'QUATERNION':
        return obj.rotation_quaternion.normalized().to_matrix()
    if mode == 'AXIS_ANGLE':
        a = obj.rotation_axis_angle
        axis = Vector((a[1], a[2], a[3]))
        if axis.length < 1e-12:
            return Matrix.Identity(3)
        return Matrix.Rotation(a[0], 3, axis.normalized())
    return obj.rotation_euler.to_matrix()


def set_world_matrix(obj, M):
    """obj.matrix_world = M, en gardant la rotation de l'objet et en retournant seulement les échelles nécessaires."""
    try:
        plain = (obj.delta_location.length < 1e-12 and obj.delta_scale[:] == (1.0, 1.0, 1.0)
                 and obj.delta_rotation_euler[:] == (0.0, 0.0, 0.0)
                 and obj.delta_rotation_quaternion[:] == (1.0, 0.0, 0.0, 0.0))
        if not plain:
            obj.matrix_world = M
            return
        if obj.parent is not None:
            L = (obj.parent.matrix_world @ obj.matrix_parent_inverse).inverted_safe() @ M
        else:
            L = M.copy()
        L3 = L.to_3x3()
        cols = [Vector(L3.col[k]) for k in range(3)]
        lens = [c.length for c in cols]
        if min(lens) < 1e-12:
            obj.matrix_world = M
            return
        N = Matrix.Identity(3)
        for k in range(3):
            N.col[k] = cols[k] / lens[k]
        neg = N.determinant() < 0.0
        Rc = _rotation_matrix(obj)
        best = None
        for S in product((1.0, -1.0), repeat=3):
            if (S[0] * S[1] * S[2] < 0.0) != neg:
                continue
            R = N.copy()
            for k in range(3):
                R.col[k] = R.col[k] * S[k]
            score = sum(Rc.col[k].dot(R.col[k]) for k in range(3))
            if best is None or score > best[0] + 1e-9:
                best = (score, S, R)
        _s, S, R = best
        obj.location = L.translation
        obj.scale = Vector((lens[0] * S[0], lens[1] * S[1], lens[2] * S[2]))
        mode = obj.rotation_mode
        if mode == 'QUATERNION':
            obj.rotation_quaternion = R.to_quaternion()
        elif mode == 'AXIS_ANGLE':
            axis, ang = R.to_quaternion().to_axis_angle()
            obj.rotation_axis_angle = (ang, axis[0], axis[1], axis[2])
        else:
            obj.rotation_euler = R.to_euler(mode, obj.rotation_euler)
    except (AttributeError, ValueError):
        obj.matrix_world = M
