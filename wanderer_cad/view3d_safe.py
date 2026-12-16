"""Wanderer CAD : rayons de la souris dans la vue 3D, sans erreur quand la vue est très dézoomée.

Les fonctions de bpy_extras.view3d_utils inversent la matrice de perspective en simple précision : vue en perspective
très éloignée (scène vide après un « tout cadrer », distance de vue d'un million d'unités...), la matrice n'est plus
inversible et Blender lève « Matrix.invert(ed): matrix does not have an inverse » à chaque mouvement de la souris.
Ici, on essaie la fonction de Blender, puis on refait le calcul en double précision."""

import numpy as np
from bpy_extras import view3d_utils as _vu
from mathutils import Vector
from mathutils.geometry import intersect_line_plane

location_3d_to_region_2d = _vu.location_3d_to_region_2d


def _persinv(rv3d):
    """Inverse de la matrice de perspective (fenêtre × vue) calculée en double précision."""
    P = np.array(rv3d.window_matrix, dtype=np.float64) @ np.array(rv3d.view_matrix, dtype=np.float64)
    return np.linalg.pinv(P) if abs(np.linalg.det(P)) < 1e-300 else np.linalg.inv(P)


def _ndc(region, coord):
    return (2.0 * coord[0] / region.width) - 1.0, (2.0 * coord[1] / region.height) - 1.0


def _view_inv(rv3d):
    return np.linalg.inv(np.array(rv3d.view_matrix, dtype=np.float64))


def _vector(region, rv3d, coord):
    vi = _view_inv(rv3d)
    if rv3d.is_perspective:
        pi = _persinv(rv3d)
        dx, dy = _ndc(region, coord)
        p = pi @ np.array((dx, dy, -0.5, 1.0))
        v = p[:3] / p[3] - vi[:3, 3]
    else:
        v = -vi[:3, 2]
    n = np.linalg.norm(v)
    return Vector((v / n) if n > 0 else (0.0, 0.0, -1.0))


def _origin(region, rv3d, coord):
    vi = _view_inv(rv3d)
    if rv3d.is_perspective:
        return Vector(vi[:3, 3])
    pi = _persinv(rv3d)
    dx, dy = _ndc(region, coord)
    o = pi[:3, 0] * dx + pi[:3, 1] * dy + pi[:3, 3]
    return Vector(o - vi[:3, 2] * 1.0e6)


def region_2d_to_vector_3d(region, rv3d, coord):
    try:
        return _vu.region_2d_to_vector_3d(region, rv3d, coord)
    except ValueError:
        return _vector(region, rv3d, coord)


def region_2d_to_origin_3d(region, rv3d, coord, *args, **kwargs):
    try:
        return _vu.region_2d_to_origin_3d(region, rv3d, coord, *args, **kwargs)
    except ValueError:
        return _origin(region, rv3d, coord)


def region_2d_to_location_3d(region, rv3d, coord, depth_location):
    try:
        return _vu.region_2d_to_location_3d(region, rv3d, coord, depth_location)
    except ValueError:
        v = _vector(region, rv3d, coord)
        o = _origin(region, rv3d, coord)
        nrm = Vector(_view_inv(rv3d)[:3, 2])
        hit = intersect_line_plane(o, o + v, Vector(depth_location), nrm)
        return hit if hit is not None else Vector(depth_location)


def _late_imports():
    pass
