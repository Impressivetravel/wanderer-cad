"""Wanderer CAD : Arêtes de maillages : Fillet Edge, Chamfer Edge, Offset Edge."""

import bmesh
import bpy
import math
import numpy as np
from .view3d_safe import region_2d_to_origin_3d
from mathutils import Vector

from .core import tag_view
from .core import TAU, _link_object, build_bezier_arc, has_lt, idle_tool, plane_axes
from .linetypes import base_wire_world
from .drawing import find_window_region, px_scale, region_rv3d
from .base import DessinBase
from .history import HISTORY_KEY, history_label, history_on, history_set
from .cplane import cmd_notice


# --------------------------------------------------------------------------
# Fillet Edge (congé sur arêtes de maillages)
# --------------------------------------------------------------------------

FILLET_STATE = {"radius": 0.05, "radius_m": 0.05, "segments": 8}
CHAMFER_STATE = {"radius": 0.02, "radius_m": 0.02, "segments": 1}


def mesh_edge_geometry(obj):
    """(coordonnées monde des sommets, arêtes) d'un maillage, ou None."""
    me = obj.data
    nv, ne = len(me.vertices), len(me.edges)
    if nv == 0 or ne == 0 or ne > 400000:
        return None
    co = np.empty(nv * 3, dtype=np.float32)
    me.vertices.foreach_get('co', co)
    ed = np.empty(ne * 2, dtype=np.int32)
    me.edges.foreach_get('vertices', ed)
    mw = np.array(obj.matrix_world, dtype=np.float64)
    wco = co.reshape(-1, 3).astype(np.float64) @ mw[:3, :3].T + mw[:3, 3]
    return wco, ed.reshape(-1, 2)


GENERATIVE_MODS = {'SOLIDIFY', 'SCREW', 'ARRAY', 'MIRROR', 'SUBSURF', 'MULTIRES', 'SKIN', 'WIREFRAME', 'REMESH', 'NODES',
                   'BOOLEAN', 'DECIMATE', 'WELD', 'SIMPLE_DEFORM', 'LATTICE', 'SURFACE_DEFORM', 'CURVE', 'SHRINKWRAP'}


def built_by_modifiers(obj):
    """Les arêtes visibles de l'objet sont produites par ses modificateurs (pas celles de son maillage de base)."""
    try:
        return any(m.type in GENERATIVE_MODS and m.show_viewport and m.name != "Wanderer Linetype" for m in obj.modifiers)
    except (AttributeError, ReferenceError):
        return False


class DessinEdgeRound(DessinBase):
    """Base de Fillet Edge / Chamfer Edge (classe non enregistrée)."""
    DYN_NO_ARROW = True     # (flèches : rayon)

    STATE = FILLET_STATE
    CHAMFER = False
    WORD = "radius"

    TITLE = "Fillet Edge"
    NEEDED = 2
    NUMFIELDS = 2
    EDIT_OK = True
    HAS_CENTER = False
    PLANAR = False
    LOCK_OK = False
    PICK_PX = 12.0

    # ---- cycle de vie ----
    def invoke(self, context, event):
        self.reenter_edit = False
        pre = {}
        if context.mode == 'EDIT_MESH':
            try:
                for o in context.objects_in_mode_unique_data:
                    if o.type == 'MESH':
                        o.update_from_editmode()
                        pre[o.name] = {e.index for e in o.data.edges if e.select}
            except (AttributeError, RuntimeError):
                pre = {}
            try:
                bpy.ops.object.mode_set(mode='OBJECT')
                self.reenter_edit = True
            except RuntimeError:
                self.report({'WARNING'}, "Switch to Object mode")
                return {'CANCELLED'}
        self.sel = {}
        self.hilite = []
        self.box = None
        self._press = None
        self.phase = 'pick'
        self.orig = {}
        self.work = {}
        self.geo = {}
        self.committed = False
        self.anchor = None
        self.mouse_moved = False
        self.history = history_on(self.bl_idname)
        # rayon mémorisé en mètres (5 cm, 2 cm en chanfrein au premier usage) : il garde sa taille réelle d'un fichier en
        # mètres à un fichier en millimètres (0,05 unité y ferait 0,05 mm)
        scale = context.scene.unit_settings.scale_length or 1.0
        self.STATE["radius"] = self.STATE.get("radius_m", 0.05) / scale
        result = super().invoke(context, event)
        if 'RUNNING_MODAL' not in result:
            if self.reenter_edit:
                try:
                    bpy.ops.object.mode_set(mode='EDIT')
                except RuntimeError:
                    pass
            return result
        for name, idx in pre.items():
            if idx:
                self.sel[name] = set(idx)
        blocked = [o.name for o in context.selected_objects if o.type == 'MESH' and built_by_modifiers(o)]
        if blocked:
            # ses arêtes visibles sont calculées (Extrude History, Array, Mirror, SubD…) : un congé posé sur la forme de
            # base arrondirait autre chose que l'arête montrée (le haut ET le bas d'une extrusion, par exemple)
            cmd_notice(f"{self.TITLE}: “{blocked[0]}” is built by modifiers (Extrude History, Array, Mirror, SubD…): its "
                       "edges are computed. Freeze its modifiers first (Properties > Modifiers > Freeze)"
                       + (", or use creases for SubD" if any(m.type == 'SUBSURF' for m in bpy.data.objects[blocked[0]].modifiers) else ""))
        if self.total_selected():
            self.begin_radius(context)
        else:
            self.refresh(context)
        return result

    def reset_state(self):
        self.restore_all()
        self.phase = 'pick'
        self.anchor = None
        self.mouse_moved = False
        super().reset_state()

    def cleanup(self, context):
        if not self.committed:
            self.restore_all()
        self.free_groups()
        super().cleanup(context)
        if self.reenter_edit:
            try:
                bpy.ops.object.mode_set(mode='EDIT')
            except RuntimeError:
                pass

    def after_finish(self, context):
        if self.tool_id:
            try:
                idle_tool()
            except (RuntimeError, TypeError):
                pass

    # ---- sélection des arêtes ----
    def total_selected(self):
        return sum(len(v) for v in self.sel.values())

    def free_groups(self):
        for bm in (getattr(self, "_grp_bm", None) or {}).values():
            try:
                bm.free()
            except (ReferenceError, RuntimeError):
                pass
        self._grp_bm = {}
        self._grp = {}

    def edge_group(self, obj, i):
        """Arêtes prises par un clic sur l'arête i : toute l'arête au sens de Rhino (le cercle du haut d'un cylindre, le bord
        d'une surface courbe : des dizaines de petits segments de maillage), pas un seul segment à la fois."""
        if obj.type != 'MESH':
            return (i,)
        grp = getattr(self, "_grp", None)
        if grp is None:
            grp = self._grp = {}
            self._grp_bm = {}
        per = grp.setdefault(obj.name, {})
        g = per.get(i)
        if g is None:
            g = (i,)
            try:
                _late_imports()
                bm = self._grp_bm.get(obj.name)
                if bm is None:
                    bm = self._grp_bm[obj.name] = bmesh.new()
                    bm.from_mesh(obj.data)
                    bm.edges.ensure_lookup_table()
                    bm.normal_update()
                if i < len(bm.edges):
                    g = tuple(feature_chain_edges(bm, bm.edges[i]))
            except (RuntimeError, ReferenceError, ValueError, IndexError, TypeError):
                g = (i,)
            for k in g:
                per[k] = g
        return g

    def candidates(self, context):
        objs = [o for o in context.view_layer.objects if o.type == 'MESH' and o.visible_get() and not built_by_modifiers(o)]
        chosen = [o for o in objs if o.select_get()]
        return chosen or objs

    def geometry(self, obj):
        g = self.geo.get(obj.name)
        if g is None and obj.name not in self.geo:
            g = mesh_edge_geometry(obj)
            self.geo[obj.name] = g
        return g

    def pick_edge(self, context):
        """(objet, indice d'arête) sous la souris, ou None."""
        if getattr(self, "_mouse", None) is None or self.region is None:
            return None
        rv3d = region_rv3d(self.region, self.area)
        if rv3d is None:
            return None
        P = np.array(rv3d.perspective_matrix, dtype=np.float64)
        W, H = self.region.width, self.region.height
        mx, my = self._mouse
        limit = self.PICK_PX * px_scale()
        cands = self.candidates(context)
        vkey = (P.tobytes(), W, H, id(self.geo))
        pc = getattr(self, "_pick_cache", None)
        if pc is None or pc[0] != vkey:
            pc = self._pick_cache = (vkey, {})         # arêtes projetées par objet, tant que la vue ne bouge pas
        per_obj = pc[1]
        r_ = limit + 2.0
        names = tuple(o.name for o in cands)
        bounds = getattr(self, "_pick_bounds", None)
        if bounds is None or bounds[0] != (vkey, names):
            bounds = self._pick_bounds = ((vkey, names), objects_screen_bounds(cands, P, self.region))
        bo, xmn, xmx, ymn, ymx, _sure = bounds[1]
        hitb = (xmx >= mx - r_) & (xmn <= mx + r_) & (ymx >= my - r_) & (ymn <= my + r_)
        near_objs = [bo[i] for i in np.nonzero(hitb)[0]]
        objs, parts = [], []
        for obj in near_objs:
            d = per_obj.get(obj.name)
            if d is None:
                g = self.geometry(obj)
                if g is None or not len(g[1]):
                    per_obj[obj.name] = False
                    continue
                wco, ed = g
                clip = np.hstack((wco, np.ones((len(wco), 1)))) @ P.T
                w = clip[:, 3]
                ok = w > 1e-9
                ws = np.where(ok, w, 1.0)
                sx = (clip[:, 0] / ws * 0.5 + 0.5) * W
                sy = (clip[:, 1] / ws * 0.5 + 0.5) * H
                zn = np.clip(clip[:, 2] / ws, -1.0, 1.0)  # profondeur écran : départage aussi les arêtes superposées en vue orthogonale
                a, b = ed[:, 0], ed[:, 1]
                d = per_obj[obj.name] = (sx[a], sy[a], sx[b], sy[b], ok[a] & ok[b],
                                         0.01 * (ws[a] + ws[b]) * 0.5 + 0.25 * (zn[a] + zn[b]))
            if d is False:
                continue
            objs.append(obj)
            parts.append(d)
        if not objs:
            return None
        owner = np.concatenate([np.full(len(d[0]), i, dtype=np.int32) for i, d in enumerate(parts)])
        local = np.concatenate([np.arange(len(d[0]), dtype=np.int64) for d in parts])
        ax, ay, bx, by, valid, depth = (np.concatenate([d[k] for d in parts]) for k in range(6))
        self._pick_data = (objs, owner, local, ax, ay, bx, by, valid, depth)
        m_ = limit + 1.0       # on ne calcule la distance que pour les arêtes dont la boîte écran est proche du curseur
        near = valid & (np.minimum(ax, bx) <= mx + m_) & (np.maximum(ax, bx) >= mx - m_) \
            & (np.minimum(ay, by) <= my + m_) & (np.maximum(ay, by) >= my - m_)
        idx = np.nonzero(near)[0]
        if not len(idx):
            return None
        ax, ay, bx, by = ax[idx], ay[idx], bx[idx], by[idx]
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        t = np.where(L2 > 1e-12, ((mx - ax) * dx + (my - ay) * dy) / np.where(L2 > 1e-12, L2, 1.0), 0.0)
        t = np.clip(t, 0.0, 1.0)
        dist = np.hypot(ax + dx * t - mx, ay + dy * t - my)
        score = dist + depth[idx]
        order = [int(j) for j in np.argsort(score)[:12] if dist[int(j)] <= limit]
        if not order:
            return None
        # vue ombrée : une arête cachée derrière une surface (ex. la courbe d'origine sous un solide) ne se choisit pas,
        # même si elle est plus proche du curseur à l'écran
        for j in order:
            k = int(idx[j])
            obj, e = objs[int(owner[k])], int(local[k])
            if not self.edge_hidden(context, obj, e, float(t[j])):
                return obj, e
        k = int(idx[order[0]])
        return objs[int(owner[k])], int(local[k])

    def edge_hidden(self, context, obj, e, t):
        """Le point de l'arête sous le curseur est-il masqué par une surface (vue ombrée, sans transparence) ?"""
        try:
            space = self.area.spaces.active
            if space.shading.type == 'WIREFRAME' or space.shading.show_xray:
                return False
            g = self.geometry(obj)
            if g is None:
                return False
            wco, ed = g
            a_, b_ = ed[e]
            pt = Vector(wco[a_]) + (Vector(wco[b_]) - Vector(wco[a_])) * t
            rv3d = region_rv3d(self.region, self.area)
            from .view3d_safe import location_3d_to_region_2d
            sp = location_3d_to_region_2d(self.region, rv3d, pt)
            if sp is None:
                return False
            ro = region_2d_to_origin_3d(self.region, rv3d, sp)
            d = pt - ro
            L = d.length
            if L < 1e-9:
                return False
            ok, loc, _n, _i, hit_obj, _m = ray_cast_opaque(context, ro, d / L)
            return bool(ok) and (loc - ro).length < L - max(1e-4, 1e-3 * L)
        except (AttributeError, ReferenceError, TypeError, ValueError, RuntimeError, IndexError):
            return False

    def box_select(self, context, remove):
        """Zone vers la droite : arêtes entièrement dedans ; vers la gauche : arêtes touchées (comme la sélection Rhino)."""
        x0, y0, x1, y1 = self.box
        crossing = x1 < x0
        xmin, xmax, ymin, ymax = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
        rv3d = region_rv3d(self.region, self.area)
        if rv3d is None:
            return 0
        P = np.array(rv3d.perspective_matrix, dtype=np.float64)
        W, H = self.region.width, self.region.height
        n = 0
        for obj in self.candidates(context):
            g = self.geometry(obj)
            if g is None:
                continue
            wco, ed = g
            clip = np.hstack((wco, np.ones((len(wco), 1)))) @ P.T
            w = clip[:, 3]
            ok = w > 1e-9
            ws = np.where(ok, w, 1.0)
            sx = (clip[:, 0] / ws * 0.5 + 0.5) * W
            sy = (clip[:, 1] / ws * 0.5 + 0.5) * H
            a, b = ed[:, 0], ed[:, 1]
            valid = ok[a] & ok[b]
            if crossing:
                hit = _segments_hit_rect(sx[a], sy[a], sx[b], sy[b], xmin, ymin, xmax, ymax)
            else:
                ina = (sx[a] >= xmin) & (sx[a] <= xmax) & (sy[a] >= ymin) & (sy[a] <= ymax)
                inb = (sx[b] >= xmin) & (sx[b] <= xmax) & (sy[b] >= ymin) & (sy[b] <= ymax)
                hit = ina & inb
            idx = np.nonzero(hit & valid)[0]
            if not len(idx):
                continue
            s = self.sel.setdefault(obj.name, set())
            for i in idx.tolist():
                if remove:
                    s.discard(i)
                else:
                    s.add(i)
            n += len(idx)
        return n

    def box_select_from(self, context, box, remove):
        self.box = box
        try:
            return self.box_select(context, remove)
        finally:
            self.box = None

    def update_cursor(self, context, event):
        region = find_window_region(self.area, event.mouse_x, event.mouse_y) if self.area is not None else None
        if region is not None:
            self._mouse = (event.mouse_x - region.x, event.mouse_y - region.y)
        super().update_cursor(context, event)

    def edge_lines(self, items):
        out = []
        for name, idx in items:
            obj = bpy.data.objects.get(name)
            if obj is None:
                continue
            g = self.geometry(obj)
            if g is None:
                continue
            wco, ed = g
            for i in idx:
                if i < len(ed):
                    out.append([Vector(wco[ed[i][0]]), Vector(wco[ed[i][1]])])
        return out

    # ---- rayon ----
    def radius_now(self):
        t = self.typed_value(0)
        if t is not None:
            return abs(t)
        return self.STATE["radius"]

    def segments_now(self):
        if self.CHAMFER:
            return 1
        t = self.typed_raw(1)
        if t is not None:
            return int(max(1, min(64, round(t))))
        return self.STATE["segments"]

    def begin_radius(self, context):
        if not self.total_selected():
            return False
        self.phase = 'radius'
        self.anchor = self.cur.copy() if self.cur is not None else Vector()
        self.points = [self.anchor.copy()]
        self.mouse_moved = False
        self.typed = ['', '']
        self.apply_preview()
        self.refresh(context)
        return True

    def prompt(self):
        hist = f"   [{history_label(getattr(self, 'history', False))}]"
        if self.phase == 'pick':
            return (f"click or drag a box to select the edges ({self.total_selected()} selected), then Enter   "
                    "[click: the whole edge, Ctrl+click: one segment, click a selected edge: remove it  |  "
                    "box to the right: inside, to the left: touching, Ctrl/Cmd: deselect]" + hist)
        if self.CHAMFER:
            return f"type the distance <{self.fmt(self.STATE['radius'])}>, Enter to confirm" + hist
        return (f"type the radius <{self.fmt(self.STATE['radius'])}>, Tab, segments, Enter to confirm   "
                "[↑/↓: segments]" + hist)

    def compute(self):
        if self.phase == 'pick':
            sel = self.edge_lines((n, s) for n, s in self.sel.items())
            hit = None
            try:
                if self._press is None:
                    hit = self.pick_edge(bpy.context)
            except (ReferenceError, RuntimeError):
                pass
            prev = []
            self.preview_extra = []
            if hit is not None:
                grp = self.hover_group(hit[0], hit[1])
                lines = self.edge_lines([(hit[0].name, grp)])
                if len(grp) > 1:
                    self.preview_extra = lines[:3000]       # toute l'arête qui sera prise au clic
                else:
                    prev = lines[0] if lines else []
            self.hilite = sel[:3000]
            return prev, [], f"{self.total_selected()} edge(s) selected", None
        self.hilite = []
        self.preview_extra = []
        r, n = self.radius_now(), self.segments_now()
        guides = self.edge_lines((nm, s) for nm, s in self.sel.items())[:3000]
        if self.CHAMFER:
            return [], guides, f"distance {self.fmt(r)}", ("fillet", r, n)
        return [], guides, f"radius {self.fmt(r)}   {n} segments", ("fillet", r, n)

    def refresh(self, context):
        super().refresh(context)
        if self.phase == 'radius':
            self.apply_preview()

    # ---- application sur les maillages ----
    def apply_preview(self):
        r, n = self.radius_now(), self.segments_now()
        for name, idx in self.sel.items():
            obj = bpy.data.objects.get(name)
            if obj is None or not idx:
                continue
            if name not in self.orig:
                self.orig[name] = obj.data
                self.work[name] = obj.data.copy()
                obj.data = self.work[name]
            fillet_mesh(self.orig[name], self.work[name], idx, r, n, self.CHAMFER)

    def hover_group(self, obj, i):
        return self.edge_group(obj, i)

    def restore_all(self):
        self.free_groups()
        for name, orig in list(self.orig.items()):
            obj = bpy.data.objects.get(name)
            work = self.work.get(name)
            try:
                if obj is not None:
                    obj.data = orig
                if work is not None:
                    bpy.data.meshes.remove(work)
            except (ReferenceError, RuntimeError):
                pass
        self.orig = {}
        self.work = {}
        self.geo = {}

    def finish_shape(self, context):
        if self.phase != 'radius':
            return
        self.STATE["radius"] = self.radius_now()
        self.STATE["segments"] = self.segments_now()
        self.STATE["radius_m"] = self.STATE["radius"] * (context.scene.unit_settings.scale_length or 1.0)
        if getattr(self, "history", False):
            self.finish_history(context)
            return
        self.apply_preview()
        for name, orig in self.orig.items():
            work = self.work.get(name)
            obj = bpy.data.objects.get(name)
            if work is None or obj is None:
                continue
            base = orig.name
            if orig.users == 0:
                bpy.data.meshes.remove(orig)
                work.name = base
        self.committed = True
        self.finished = True

    def finish_history(self, context):
        """History = Yes : la forme garde ses arêtes vives ; un modificateur Bevel arrondit les arêtes choisies (marquées
        par un poids), son rayon reste modifiable dans Properties > Modifiers."""
        r, n = self.radius_now(), (1 if self.CHAMFER else self.segments_now())
        sel = {k: set(v) for k, v in self.sel.items()}
        self.restore_all()
        word = "Chamfer" if self.CHAMFER else "Fillet"
        for name, idx in sel.items():
            obj = bpy.data.objects.get(name)
            if obj is None or obj.type != 'MESH' or not idx:
                continue
            add_bevel_history(obj, idx, r, n, self.CHAMFER, word)
        self.committed = True
        self.finished = True

    # ---- événements ----
    def click(self, context):
        if self.phase == 'radius':
            return      # le rayon se tape au clavier (Entrée valide), un clic n'a pas d'effet
        hit = self.pick_edge(context)
        if hit is None:
            return
        obj, i = hit
        s = self.sel.setdefault(obj.name, set())
        # un clic prend toute l'arête (au sens de Rhino) ; Ctrl/Cmd+clic : un seul segment du maillage
        grp = (i,) if getattr(self, "_press_ctrl", False) else self.edge_group(obj, i)
        if i in s:
            s.difference_update(grp)
        else:
            s.update(grp)
        self.refresh(context)

    def modal(self, context, event):
        inside = (self.area is not None and context.area is not None
                  and find_window_region(self.area, event.mouse_x, event.mouse_y) is not None
                  and not self.mouse_over_ui(event))
        if self.phase == 'pick' and self.area is not None and context.area is not None:
            region = find_window_region(self.area, event.mouse_x, event.mouse_y)
            if (event.type == 'LEFTMOUSE' and event.value == 'PRESS' and inside
                    and not (event.alt or event.oskey)):
                self._press = (event.mouse_x - region.x, event.mouse_y - region.y)
                self._press_ctrl = event.ctrl
                self.box = None
                return {'RUNNING_MODAL'}
            if self._press is not None:
                if event.type == 'ESC' and event.value == 'PRESS':
                    self._press = None
                    self.box = None
                    self.refresh(context)
                    return {'RUNNING_MODAL'}
                if event.type in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE'} and region is not None:
                    mx, my = event.mouse_x - region.x, event.mouse_y - region.y
                    px0, py0 = self._press
                    if self.box is not None or math.hypot(mx - px0, my - py0) > 5.0 * px_scale():
                        self.box = (px0, py0, mx, my)
                        try:
                            tag_view(self.area)
                        except ReferenceError:
                            pass
                    return {'RUNNING_MODAL'}
                if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
                    box, ctrl = self.box, self._press_ctrl
                    self._press = None
                    self.box = None
                    if box is not None:
                        n = self.box_select_from(context, box, ctrl)
                    else:
                        self.update_cursor(context, event)
                        self.click(context)
                    self.refresh(context)
                    return {'RUNNING_MODAL'}
        if inside and event.value == 'PRESS' and event.type == 'H' and not (event.ctrl or event.alt or event.oskey or event.shift):
            self.history = not self.history
            history_set(self.bl_idname, self.history)
            self.refresh(context)
            return {'RUNNING_MODAL'}
        if inside and event.value == 'PRESS':
            if event.type in {'RET', 'NUMPAD_ENTER', 'SPACE'}:
                if self.phase == 'pick':
                    if not self.total_selected() or not self.begin_radius(context):
                        return self.exit(context)
                    return {'RUNNING_MODAL'}
                self.finish_shape(context)
                return self.exit(context)
            if event.type in {'UP_ARROW', 'DOWN_ARROW'} and self.phase == 'radius' and not self.CHAMFER:
                step = 1 if event.type == 'UP_ARROW' else -1
                self.typed[1] = ''
                self.STATE["segments"] = max(1, min(64, self.STATE["segments"] + step))
                self.refresh(context)
                return {'RUNNING_MODAL'}
            if event.type == 'ESC' and self.phase == 'radius':
                return self.exit(context)
        return super().modal(context, event)


def fillet_mesh(src, dst, edge_idx, radius, segments, chamfer=False):
    """dst = src dont les arêtes edge_idx sont arrondies (congé de rayon `radius`)."""
    bm = bmesh.new()
    bm.from_mesh(src)
    bm.edges.ensure_lookup_table()
    edges = [bm.edges[i] for i in edge_idx if i < len(bm.edges)]
    if edges:
        offs = []
        for e in edges:
            if len(e.link_faces) == 2:
                a = e.link_faces[0].normal.angle(e.link_faces[1].normal, 0.0)
                offs.append(radius if chamfer else (radius * math.tan(a / 2.0) if a > 1e-3 else 0.0))
            else:
                offs.append(radius)
        off = sum(offs) / len(offs)
        if off > 1e-9:
            try:
                ret = bmesh.ops.bevel(bm, geom=edges, offset=off, offset_type='OFFSET', segments=segments,
                                      profile=0.5, affect='EDGES', clamp_overlap=True, loop_slide=True)
                for f in ret.get("faces", []):
                    if f.is_valid:
                        f.smooth = not chamfer
            except (RuntimeError, ValueError, TypeError):
                pass
    bm.normal_update()
    bm.to_mesh(dst)
    bm.free()
    dst.update()


def fillet_offset(me, edge_idx, radius, chamfer=False):
    """Retrait moyen d'un congé de rayon `radius` sur ces arêtes (comme fillet_mesh)."""
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.edges.ensure_lookup_table()
    bm.normal_update()
    offs = []
    for i in edge_idx:
        if i >= len(bm.edges):
            continue
        e = bm.edges[i]
        if len(e.link_faces) == 2:
            a = e.link_faces[0].normal.angle(e.link_faces[1].normal, 0.0)
            offs.append(radius if chamfer else (radius * math.tan(a / 2.0) if a > 1e-3 else 0.0))
        else:
            offs.append(radius)
    bm.free()
    return sum(offs) / len(offs) if offs else radius


def add_bevel_history(obj, edge_idx, radius, segments, chamfer, word):
    """Marque les arêtes d'un poids propre à ce congé et pose un modificateur Bevel qui l'utilise. Chaque Fillet Edge
    garde son rayon : un nouveau congé crée son propre modificateur (« Fillet », « Fillet.001 »...)."""
    me = obj.data
    k = 1
    while me.attributes.get(f"wd_{word.lower()}_{k}") is not None:
        k += 1
    att_name = f"wd_{word.lower()}_{k}"
    w = np.zeros(len(me.edges), dtype=np.float32)
    idx = np.fromiter((i for i in edge_idx if i < len(me.edges)), dtype=np.int64)
    w[idx] = 1.0
    off = fillet_offset(me, edge_idx, radius, chamfer)
    md = obj.modifiers.new(word, 'BEVEL')
    md.offset_type = 'OFFSET'
    md.width = off
    md.segments = max(1, int(segments))
    md.profile = 0.5
    md.use_clamp_overlap = True
    md.limit_method = 'WEIGHT'
    try:
        att = me.attributes.new(att_name, 'FLOAT', 'EDGE')
        md.edge_weight = att_name
    except (AttributeError, TypeError, RuntimeError):
        att = me.attributes.get("bevel_weight_edge") or me.attributes.new("bevel_weight_edge", 'FLOAT', 'EDGE')
    att.data.foreach_set("value", np.maximum(w, _attr_values(att)) if att.name == "bevel_weight_edge" else w)
    _keep_lt_last(obj)
    obj[HISTORY_KEY] = obj.get(HISTORY_KEY) or word
    me.update()
    return md


def _attr_values(att):
    v = np.zeros(len(att.data), dtype=np.float32)
    att.data.foreach_get("value", v)
    return v


def _keep_lt_last(obj):
    """Le modificateur du type de ligne reste le dernier de la pile (il dessine le trait de la forme finale)."""
    from .core import is_lt_mod
    try:
        for i, m in enumerate(list(obj.modifiers)):
            if is_lt_mod(m) and i != len(obj.modifiers) - 1:
                obj.modifiers.move(i, len(obj.modifiers) - 1)
                break
    except (AttributeError, RuntimeError, ReferenceError):
        pass


class DESSIN_OT_fillet_edge(DessinEdgeRound):
    bl_idname = "dessin.fillet_edge"
    bl_label = "Fillet Edge"
    bl_description = ("Rounds the edges of solids: click the edges or drag a box (right: inside, left: touching, "
                      "Ctrl/Cmd: deselect), Enter, then type the radius (↑/↓: segments). "
                      "In Edit mode the selected edges are used")


class DESSIN_OT_chamfer_edge(DessinEdgeRound):
    bl_idname = "dessin.chamfer_edge"
    bl_label = "Chamfer Edge"
    bl_description = ("Bevels the edges of solids with a flat cut: click the edges or drag a box (right: inside, "
                      "left: touching, Ctrl/Cmd: deselect), Enter, then type the distance. "
                      "In Edit mode the selected edges are used")
    TITLE = "Chamfer Edge"
    NUMFIELDS = 1
    STATE = CHAMFER_STATE
    CHAMFER = True


# --------------------------------------------------------------------------
# Offset Edge (copie parallèle d'arêtes de maillage ou de courbes)
# --------------------------------------------------------------------------

OFFSET_STATE = {"dist": 0.05, "bezier": True}     # bezier : décalage d'une courbe lisse rendu en Bézier (B)


def curve_edge_geometry(obj):
    """(sommets monde, arêtes) de la courbe évaluée, ou None."""
    if has_lt(obj):
        bw = base_wire_world(obj)           # courbe à tirets : le trait entier
        if bw is not None:
            return bw
    try:
        dg = bpy.context.evaluated_depsgraph_get()
        ev = obj.evaluated_get(dg)
        me = ev.to_mesh()      # maillage temporaire (pas un bloc de données : rien à supprimer de bpy.data, qui ralentit avec la taille du fichier)
    except (RuntimeError, ReferenceError, TypeError):
        return None
    if me is None:
        return None
    try:
        nv, ne = len(me.vertices), len(me.edges)
        if nv == 0 or ne == 0 or ne > 400000:
            return None
        co = np.empty(nv * 3, dtype=np.float32)
        me.vertices.foreach_get('co', co)
        ed = np.empty(ne * 2, dtype=np.int32)
        me.edges.foreach_get('vertices', ed)
    finally:
        try:
            ev.to_mesh_clear()
        except (RuntimeError, ReferenceError):
            pass
    mw = np.array(obj.matrix_world, dtype=np.float64)
    wco = co.reshape(-1, 3).astype(np.float64) @ mw[:3, :3].T + mw[:3, 3]
    return wco, ed.reshape(-1, 2)


def edge_chains(wco, edges, picked):
    """Assemble les arêtes choisies en chaînes continues : [(points Vector, fermée)]."""
    key = {}
    pts = []
    vid = {}

    def vkey(i):
        k = tuple(np.round(wco[i], 6))
        if k not in key:
            key[k] = len(pts)
            pts.append(Vector(wco[i]))
        vid[i] = key[k]
        return key[k]
    segs = []
    for e in picked:
        a, b = vkey(int(edges[e][0])), vkey(int(edges[e][1]))
        if a != b:
            segs.append((a, b))
    adj = {}
    for si, (a, b) in enumerate(segs):
        adj.setdefault(a, []).append(si)
        adj.setdefault(b, []).append(si)
    used = [False] * len(segs)
    out = []

    def walk(start, first):
        path = [start]
        cur, si = start, first
        while si is not None and not used[si]:
            used[si] = True
            a, b = segs[si]
            nxt = b if a == cur else a
            path.append(nxt)
            cur = nxt
            more = [x for x in adj[cur] if not used[x]]
            si = more[0] if (len(adj[cur]) == 2 and more) else None
        return path
    for v, lst in adj.items():          # chaînes ouvertes : on part des extrémités
        if len(lst) != 2:
            for si in lst:
                if not used[si]:
                    out.append((walk(v, si), False))
    for si in range(len(segs)):         # le reste : boucles fermées
        if not used[si]:
            path = walk(segs[si][0], si)
            out.append((path, path[0] == path[-1]))
    res = []
    for path, closed in out:
        P = [pts[i] for i in path]
        if closed and len(P) > 1 and (P[0] - P[-1]).length < 1e-9:
            P = P[:-1]
        clean = [P[0]]
        for q in P[1:]:
            if (q - clean[-1]).length > 1e-9:
                clean.append(q)
        if closed and len(clean) > 2 and (clean[0] - clean[-1]).length < 1e-9:
            clean.pop()
        if len(clean) >= 2:
            res.append((clean, closed and len(clean) >= 3))
    return res


def chain_normal(P, closed, fallback):
    """Normale du plan d'une chaîne (méthode de Newell) ; `fallback` si elle est alignée."""
    n = Vector()
    m = len(P)
    for i in range(m):
        a, b = P[i], P[(i + 1) % m]
        n += a.cross(b)
    if n.length < 1e-9 * max(1.0, sum((q - P[0]).length for q in P)):
        return fallback.copy()
    n.normalize()
    if n.dot(fallback) < 0:
        n.negate()
    return n


# angles vifs, comme AutoCAD et Rhino (Sharp) : les côtés décalés se prolongent jusqu'à leur intersection, même pour un
# angle très aigu (longue pointe). Seul un demi-tour presque complet (pointe quasi infinie) est coupé.
MITER_MIN = 1e-4


def offset_polyline(P, closed, n, d):
    """Points confondus consécutifs (un point en double dans la polyligne) : le décalage est calculé sans eux, puis chaque
    point en double reprend le point décalé de son jumeau (même nombre de points qu'au départ, comme AutoCAD)."""
    pts = [Vector(p) for p in P]
    m = len(pts)
    if m >= 2:
        span = max((pts[i] - pts[0]).length for i in range(m)) or 1.0
        eps = 1e-9 * max(span, 1.0)
        keep = [0]
        for i in range(1, m):
            if (pts[i] - pts[keep[-1]]).length > eps:
                keep.append(i)
        wrap = None
        if closed and len(keep) > 1 and (pts[keep[-1]] - pts[keep[0]]).length <= eps:
            wrap = keep.pop()                 # derniers points = le premier (contour refermé à la main)
        if len(keep) < m and len(keep) >= 2:
            Q = _offset_polyline_core([pts[i] for i in keep], closed, n, d)
            if len(Q) == len(keep):
                out, k = [], 0
                for i in range(m):
                    while k + 1 < len(keep) and keep[k + 1] <= i:
                        k += 1
                    out.append(Q[0].copy() if wrap is not None and i >= wrap else Q[k].copy())
                return out
    return _offset_polyline_core(pts, closed, n, d)


def _offset_polyline_core(P, closed, n, d):
    """Décale la chaîne P (plan de normale n) de d vers la gauche du sens de parcours (angles en onglet).
    Les segments devenus trop courts pour la distance (un petit chanfrein, une facette d'arc plus petite que d) disparaissent,
    leurs voisins se rejoignent : le décalage ne se retourne pas sur lui-même."""
    pts = [Vector(p) for p in P]
    for _ in range(4 * len(pts) + 8):
        m = len(pts)
        cnt = m if closed else m - 1
        if m < 4 or cnt < 3:
            break
        T, ln = [], []
        for i in range(cnt):
            t = pts[(i + 1) % m] - pts[i]
            ln.append(t.length)
            if t.length < 1e-12:
                return _offset_raw(pts, closed, n, d)
            t.normalize()
            T.append(t)
        Lf = [n.cross(t) for t in T]
        M = {}
        for i in range(m):
            if not closed and (i == 0 or i == m - 1):
                continue
            l0, l1 = Lf[(i - 1) % cnt], Lf[i % cnt]
            den = 1.0 + l0.dot(l1)
            if den >= MITER_MIN:
                M[i] = (l0 + l1) * (d / den)
        bad = None
        for i in range(cnt):
            a_, b_ = i, (i + 1) % m
            if a_ in M and b_ in M and ln[i] + (M[b_] - M[a_]).dot(T[i]) < -1e-9:
                bad = i
                break
        if bad is None:
            break
        ia, ib = (bad - 1) % cnt, (bad + 1) % cnt
        hit = _line_meet(pts[ia], T[ia], pts[ib], T[ib])
        if hit is None:
            break
        a_, b_ = bad, (bad + 1) % m
        new = []
        for j, p in enumerate(pts):
            if j == a_:
                new.append(hit[0])
            elif j != b_:
                new.append(p)
        pts = new
    return _offset_raw(pts, closed, n, d)


def _offset_raw(P, closed, n, d):
    m = len(P)
    cnt = m if closed else m - 1
    L = []
    for i in range(cnt):
        t = P[(i + 1) % m] - P[i]
        t.normalize()
        L.append(n.cross(t))
    out = []
    for i in range(m):
        if not closed and i == 0:
            out.append(P[0] + L[0] * d)
        elif not closed and i == m - 1:
            out.append(P[i] + L[-1] * d)
        else:
            l0, l1 = L[(i - 1) % cnt], L[i % cnt]
            den = 1.0 + l0.dot(l1)
            if den < MITER_MIN:
                out.append(P[i] + l0 * d)
                out.append(P[i] + l1 * d)
            else:
                out.append(P[i] + (l0 + l1) * (d / den))
    return out


def offset_collapsed(P, closed, Q, d):
    """Le décalage Q (à la distance d) de la chaîne P s'est-il effondré ? Un décalage valide reste partout à au moins d de P ;
    s'il se rapproche (distance trop grande pour la forme), il se retourne sur lui-même. Contrôle sur les sommets et les milieux."""
    A = np.array([tuple(p) for p in P], dtype=np.float64)
    B = np.array([tuple(q) for q in Q], dtype=np.float64)
    if len(A) < 2 or len(B) < 2 or d < 1e-12 or len(A) * len(B) > 4e7:
        return False
    Bn = np.roll(B, -1, axis=0) if closed else B[1:]
    Bc = B if closed else B[:-1]
    S = np.vstack([B, (Bc + Bn) * 0.5, Bc * 0.75 + Bn * 0.25, Bc * 0.25 + Bn * 0.75])
    A1 = np.roll(A, -1, axis=0) if closed else A[1:]
    A0 = A if closed else A[:-1]
    ab = A1 - A0
    l2 = np.einsum('ij,ij->i', ab, ab)
    best = np.full(len(S), np.inf)
    for i in range(0, len(S), 512):
        chunk = S[i:i + 512]
        w = chunk[:, None, :] - A0[None, :, :]
        t = np.clip(np.einsum('kij,ij->ki', w, ab) / np.where(l2 > 1e-18, l2, 1.0), 0.0, 1.0)
        proj = A0[None, :, :] + t[:, :, None] * ab[None, :, :]
        best[i:i + 512] = np.linalg.norm(chunk[:, None, :] - proj, axis=2).min(axis=1)
    # marge : 0,2 % de la distance, mais au moins l'imprécision des coordonnées (simple précision : ~1e-7 de la taille de la
    # forme) ; sans elle, un décalage de 0,001 sur une pièce d'un mètre était jugé effondré
    span = float(np.ptp(A, axis=0).max()) if len(A) else 0.0
    if best.min() < d - max(d * 2e-3, 4e-7 * span) - 1e-12:
        return True
    # angles vifs prolongés en pointe (comme AutoCAD) : une pointe peut rester à bonne distance tout en traversant la forme
    # (croissant décalé vers l'intérieur) ; un décalage qui se recoupe est aussi à nettoyer
    if len(B) <= 6000:
        try:
            nrm = np.zeros(3)
            for i in range(len(A)):
                a, b = A[i], A[(i + 1) % len(A)]
                nrm += np.cross(a, b)
            if np.linalg.norm(nrm) < 1e-18:
                nrm = np.cross(A[1] - A[0], A[-1] - A[0])
            nrm = nrm / (np.linalg.norm(nrm) or 1.0)
            e1, e2 = _plane_basis(Vector(nrm))
            X = np.stack([B @ np.array(e1), B @ np.array(e2)], axis=1)
            verts, segs = _self_crossings(X, closed)
            if any(segs.values()):
                return True
        except (ValueError, TypeError, IndexError):
            pass
    return False


def _plane_basis(n):
    e1 = n.orthogonal().normalized()
    return e1, n.cross(e1).normalized()


def _signed_area2(X):
    x, y = X[:, 0], X[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))


def _self_crossings(X, closed):
    """Points où la chaîne X (2D) se touche elle-même : croisements francs, mais aussi sommets posés sur un autre segment
    et segments superposés (cas courant des plans à angles droits : un couloir dont les deux murs décalés se croisent
    exactement). Renvoie (ids des sommets touchés {indice: id}, {segment: [(t, id, point)]} à l'intérieur des segments) ;
    un même point porte un même id partout."""
    m = len(X)
    cnt = m if closed else m - 1
    vid, seg = {}, {}
    if cnt < 3:
        return vid, seg
    A = X[:cnt]
    B = X[(np.arange(cnt) + 1) % m]
    D = B - A
    span = float(np.ptp(X, axis=0).max()) if m else 1.0
    tol = 1e-7 * max(span, 1e-9)
    ids = {}

    def pid(pt):
        k = (int(round(pt[0] / tol)), int(round(pt[1] / tol)))
        for dx in (-1, 0, 1):               # voisins de la grille : un même point calculé deux fois
            for dy in (-1, 0, 1):
                hit = ids.get((k[0] + dx, k[1] + dy))
                if hit is not None:
                    return hit
        ids[k] = len(ids)
        return ids[k]

    def adjacent(i, j):
        return abs(i - j) <= 1 or (closed and abs(i - j) == cnt - 1)

    L2 = np.einsum('ij,ij->i', D, D)
    for i0 in range(0, cnt, 256):
        i1 = min(cnt, i0 + 256)
        Ai, Di = A[i0:i1, None, :], D[i0:i1, None, :]
        ii = np.arange(i0, i1)[:, None]
        jj = np.arange(cnt)[None, :]
        near = (np.abs(ii - jj) <= 1) | (closed & (np.abs(ii - jj) == cnt - 1))
        # croisements francs
        den = Di[..., 0] * D[None, :, 1] - Di[..., 1] * D[None, :, 0]
        W = A[None, :, :] - Ai
        with np.errstate(divide='ignore', invalid='ignore'):
            t = (W[..., 0] * D[None, :, 1] - W[..., 1] * D[None, :, 0]) / den
            u = (W[..., 0] * Di[..., 1] - W[..., 1] * Di[..., 0]) / den
        eps = 1e-9
        ok = (np.abs(den) > 1e-18) & (t > eps) & (t < 1 - eps) & (u > eps) & (u < 1 - eps) & ~near & (jj > ii)
        for a, b in zip(*np.nonzero(ok)):
            i, j = int(a) + i0, int(b)
            pt = A[i] + D[i] * t[a, b]
            k = pid(pt)
            seg.setdefault(i, []).append((float(t[a, b]), k, pt))
            seg.setdefault(j, []).append((float(u[a, b]), k, pt))
    # sommets posés sur un autre segment (ou sur un autre sommet) : contacts et superpositions
    for i in range(cnt):
        if L2[i] < 1e-24:
            continue
        w = X - A[i]
        tt = (w @ D[i]) / L2[i]
        cr = w[:, 0] * D[i, 1] - w[:, 1] * D[i, 0]
        dist = np.abs(cr) / math.sqrt(L2[i])
        on = (dist < tol * 10) & (tt > -1e-9) & (tt < 1 + 1e-9)
        for k in np.nonzero(on)[0]:
            k = int(k)
            if k in (i, (i + 1) % m):
                continue
            # le sommet k appartient aux segments k-1 et k : pas de contact avec un segment voisin
            if adjacent(i, k) or adjacent(i, (k - 1) % cnt if closed or k > 0 else i):
                continue
            pt = X[k]
            idk = pid(pt)
            vid[k] = idk
            tk = float(tt[k])
            if eps < tk < 1 - eps:
                seg.setdefault(i, []).append((tk, idk, pt.copy()))
            elif tk <= eps:
                vid[i] = idk
            else:
                vid[(i + 1) % m] = idk
    return vid, seg


def offset_trim(P, closed, n, Q, d):
    """Décalage qui se recoupe (distance trop grande pour une partie de la forme : pointe d'un croissant, passage étroit) :
    on coupe Q à ses croisements et on garde les boucles valables, comme un vrai décalage de contour : elles tournent dans
    le même sens que la forme et restent partout à d de P. Une forme peut ainsi rétrécir, perdre une pointe ou se
    séparer en plusieurs îlots au lieu d'être refusée. Renvoie [(points, fermée)] ([] : tout s'effondre)."""
    if len(Q) < 3 or len(Q) > 6000:         # (très longue chaîne : on garde le refus, plutôt que de figer la souris)
        return []
    o = Vector(P[0])
    e1, e2 = _plane_basis(n)
    X = np.array([((q - o).dot(e1), (q - o).dot(e2)) for q in Q], dtype=np.float64)
    vid, hits = _self_crossings(X, closed)
    m = len(X)
    cnt = m if closed else m - 1
    seq = []
    for i in range(m):
        seq.append((X[i], vid.get(i)))
        if i < cnt:
            for _t, xid, pt in sorted(hits.get(i, ()), key=lambda h: h[0]):
                if seq and seq[-1][1] == xid:
                    continue                    # même point deux fois de suite
                seq.append((pt, xid))
    path, pos, loops = [], {}, []
    for pt, xid in seq:
        if xid is not None and xid in pos:
            k = pos[xid]
            loops.append([q for q, _x in path[k:]])
            for _q, x2 in path[k + 1:]:
                if x2 is not None:
                    pos.pop(x2, None)
            path = path[:k + 1]
        else:
            if xid is not None:
                pos[xid] = len(path)
            path.append((pt, xid))
    main = [q for q, _x in path]

    def to3(pts):
        return [o + e1 * float(q[0]) + e2 * float(q[1]) for q in pts]

    out = []
    if closed:
        Pn = np.array([((Vector(p) - o).dot(e1), (Vector(p) - o).dot(e2)) for p in P], dtype=np.float64)
        sgn = 1.0 if _signed_area2(Pn) >= 0 else -1.0
        tiny = 1e-6 * max(1e-12, abs(_signed_area2(Pn)))
        for L in loops + [main]:
            if len(L) < 3:
                continue
            a = _signed_area2(np.array(L)) * sgn
            if a <= tiny:
                continue                # boucle retournée : la partie effondrée
            L3 = to3(L)
            if not offset_collapsed(P, True, L3, d):
                out.append((L3, True))
    else:
        L3 = to3(main)
        if len(L3) >= 2 and not offset_collapsed(P, False, L3, d):
            out.append((L3, False))
    return out


def nearest_on_chain(P, closed, q):
    """(indice du segment, point le plus proche) de q sur la chaîne."""
    m = len(P)
    cnt = m if closed else m - 1
    best = None
    for i in range(cnt):
        a, b = P[i], P[(i + 1) % m]
        ab = b - a
        t = max(0.0, min(1.0, (q - a).dot(ab) / ab.dot(ab))) if ab.length_squared > 1e-18 else 0.0
        c = a + ab * t
        d2 = (q - c).length_squared
        if best is None or d2 < best[0]:
            best = (d2, i, c)
    return best[1], best[2]


def offset_arc_object(context, src, P, Q, closed, d):
    """Si le contour P de `src` est un cercle ou un arc, crée son décalage Q comme vrai cercle / arc (rayon exact r ± d).
    Retourne False si P n'en est pas un : le décalage reste alors une polyligne."""
    try:
        Pn = np.array([tuple(q) for q in P], dtype=np.float64)
        Qn = np.array([tuple(q) for q in Q], dtype=np.float64)
        if len(Pn) < 6 or len(Qn) < 6:
            return False
        fp = fit_circle_points(Pn)
        fq = fit_circle_points(Qn)
        if fp is None or fq is None:
            return False
        c, r, n, e1, e2 = fp
        cq, rq = fq[0], fq[1]
        if np.linalg.norm(np.asarray(cq) - np.asarray(c)) > 1e-3 * max(r, 1e-9):
            return False
        cen = src.get("dessin_centre")
        if cen is not None and len(src.data.splines) == 1 and src.data.splines[0].type == 'BEZIER':
            # rayon exact : distance des points d'ancrage au centre enregistré (les échantillons, eux, sont à ±0,0004 %)
            mw = src.matrix_world
            cw = mw @ Vector(tuple(cen))
            r = float(np.mean([(mw @ bp.co - cw).length for bp in src.data.splines[0].bezier_points]))
            c = np.array(cw, dtype=np.float64)
        r_new = r + d if rq > r else r - d
        if r_new <= 1e-9:
            return False
        e1, e2 = np.asarray(e1, dtype=np.float64), np.asarray(e2, dtype=np.float64)
        dq = Pn - c          # angles lus sur l'arc d'origine : ses extrémités sont exactes (celles de la polyligne décalée
        ang = np.arctan2(dq @ e2, dq @ e1)     # sont tournées d'une demi-corde)
        if closed:
            t0, sweep = 0.0, TAU
        else:
            steps = np.diff(ang)
            steps = (steps + math.pi) % (2 * math.pi) - math.pi
            t0, sweep = float(ang[0]), float(steps.sum())
            if abs(sweep) < 1e-6:
                return False
        build_bezier_arc(context, "Offset", Vector(tuple(c)), Vector(tuple(e1)), Vector(tuple(e2)), r_new, t0, sweep, bool(closed))
        return True
    except (ValueError, TypeError, AttributeError, ReferenceError, np.linalg.LinAlgError):
        return False


class DESSIN_OT_offset_edge(DessinEdgeRound):
    bl_idname = "dessin.offset_edge"
    bl_label = "Offset Edge"
    bl_description = ("Parallel copy of edges or curves: click the edges (or a curve) or drag a box, Enter, then move the mouse "
                      "to choose the side and type the distance. In Edit mode the selected edges are used")

    TITLE = "Offset Edge"
    NUMFIELDS = 1
    STATE = OFFSET_STATE
    CHAMFER = True      # pas de segments / flèches ↑ ↓

    def invoke(self, context, event):
        # objets déjà sélectionnés avant la commande : ils sont pris d'office, comme dans Rhino (on ne les désigne pas
        # une seconde fois). Courbes et contours seulement : sur une surface ou un solide, il faut dire quelle arête.
        pre = []
        if context.mode == 'OBJECT':
            pre = [o for o in context.selected_objects if o.visible_get() and "dessin_cotation" not in o.keys()
                   and "dessin_cotation_texte" not in o.keys()
                   and (o.type == 'CURVE' or (o.type == 'MESH' and not len(o.data.polygons) and len(o.data.edges)))]
        result = super().invoke(context, event)
        if 'RUNNING_MODAL' in result and pre and not self.total_selected():
            for o in pre:
                idx = set(self.all_edges(o))
                if idx:
                    self.sel[o.name] = idx
            if self.total_selected():
                self.begin_radius(context)
        return result

    # ---- sélection : meshes et courbes (une courbe entière à la fois) ----
    def candidates(self, context):
        # tous les objets visibles (pas seulement ceux déjà sélectionnés) : on peut piocher plusieurs formes à la zone
        return [o for o in context.view_layer.objects if o.type in {'MESH', 'CURVE'} and o.visible_get()]

    def geometry(self, obj):
        if obj.name in self.geo:
            return self.geo[obj.name]
        g = curve_edge_geometry(obj) if obj.type == 'CURVE' else mesh_edge_geometry(obj)
        self.geo[obj.name] = g
        return g

    def all_edges(self, obj):
        g = self.geometry(obj)
        return range(len(g[1])) if g is not None else range(0)

    def hover_group(self, obj, i):
        if obj.type == 'CURVE':
            return tuple(self.all_edges(obj))       # une courbe se prend en entier
        return self.edge_group(obj, i)

    def click(self, context):
        if self.phase == 'radius':
            self.finish_shape(context)
            return
        hit = self.pick_edge(context)
        if hit is None:
            return
        obj, i = hit
        s = self.sel.setdefault(obj.name, set())
        if obj.type == 'CURVE':
            if s:
                s.clear()
            else:
                s.update(self.all_edges(obj))
        else:
            # un clic prend toute l'arête (au sens de Rhino) ; Ctrl/Cmd+clic : un seul segment du maillage
            grp = (i,) if getattr(self, "_press_ctrl", False) else self.edge_group(obj, i)
            if i in s:
                s.difference_update(grp)
            else:
                s.update(grp)
        self.refresh(context)

    def box_select(self, context, remove):
        before = {k: len(v) for k, v in self.sel.items()}
        n = super().box_select(context, remove)
        for name, s in self.sel.items():
            obj = bpy.data.objects.get(name)
            if obj is None or obj.type != 'CURVE':
                continue
            if remove and len(s) < before.get(name, 0):
                s.clear()
            elif not remove and len(s) > before.get(name, 0):
                s.update(self.all_edges(obj))
        return n

    # ---- phase « distance » ----
    def begin_radius(self, context):
        if not self.total_selected():
            return False
        self.phase = 'radius'
        self.anchor = self.cur.copy() if self.cur is not None else Vector()
        self.points = [self.anchor.copy()]
        self.typed = ['', '', '']
        self.refresh(context)
        return True

    def prompt(self):
        if self.phase == 'pick':
            return (f"click the edges / a curve or drag a box ({self.total_selected()} selected), then Enter   "
                    "[click: the whole edge, Ctrl+click: one segment  |  "
                    "box to the right: inside, to the left: touching, Ctrl/Cmd: deselect]")
        opt = ""
        if self.smooth_source():
            opt = f"   [B: Bezier = {'Yes' if self.STATE.get('bezier', True) else 'No (polyline)'}]"
        opt += f"   [{history_label(getattr(self, 'history', False))}: rectangles, circles, polygons...]"
        return "move the mouse to choose the side and the distance, or type the distance   (click / Enter: confirm)" + opt

    @staticmethod
    def is_smooth_curve(obj):
        """Courbe lisse (Bézier, ou NURBS de degré 2 et plus) : son décalage peut rester une courbe lisse (issue #43)."""
        return (obj is not None and obj.type == 'CURVE'
                and any(sp.type == 'BEZIER' or (sp.type == 'NURBS' and sp.order_u > 2) for sp in obj.data.splines))

    def smooth_source(self):
        return any(self.is_smooth_curve(bpy.data.objects.get(n)) for n, idx in self.sel.items() if idx)

    def modal(self, context, event):
        if (event.type == 'B' and event.value == 'PRESS' and self.phase == 'radius' and self.smooth_source()
                and not (event.ctrl or event.alt or event.oskey or event.shift)):
            self.STATE["bezier"] = not self.STATE.get("bezier", True)      # B : Bézier = Oui / Non (mémorisé)
            self.refresh(context)
            return {'RUNNING_MODAL'}
        return super().modal(context, event)

    def source_chains(self):
        """[(nom objet, points, fermée)] des arêtes choisies."""
        out = []
        for name, idx in self.sel.items():
            obj = bpy.data.objects.get(name)
            g = self.geometry(obj) if obj is not None else None
            if g is None or not idx:
                continue
            for P, closed in edge_chains(g[0], g[1], sorted(idx)):
                out.append((name, P, closed))
        return out

    def offset_chains(self):
        """[(nom objet, points décalés, fermée)] d'après la souris (côté) et la saisie (distance)."""
        fallback = plane_axes(self.axis)[2]
        t = self.typed_value(0)
        res = []
        self._collapsed = False
        for name, P, closed in self.source_chains():
            n = chain_normal(P, closed, fallback)
            seg, c = nearest_on_chain(P, closed, self.cur)
            m = len(P)
            tvec = P[(seg + 1) % m] - P[seg]
            if tvec.length < 1e-12:
                continue
            tvec.normalize()
            left = n.cross(tvec)
            v = self.cur - c
            v -= n * v.dot(n)
            side = 1.0 if v.dot(left) >= 0 else -1.0
            d = abs(t) if t is not None else v.length
            if d < 1e-9:
                continue
            Q = offset_polyline(P, closed, n, side * d)
            if offset_collapsed(P, closed, Q, d):
                # distance trop grande pour une partie de la forme : on coupe ce qui s'effondre et on garde le reste
                parts = offset_trim(P, closed, n, Q, d)
                if not parts:
                    self._collapsed = True      # tout s'effondre : pas de décalage
                for Qi, ci in parts:
                    res.append((name, Qi, ci, d, P))
                continue
            res.append((name, Q, closed, d, P))
        return res

    def compute(self):
        if self.phase == 'pick':
            self.preview_extra = []
            return super().compute()
        self.hilite = []
        self.preview_extra = []
        if self.cur is None:
            return [], [], "", None
        res = self.offset_chains()
        for _nm, Q, closed, _d, _P in res:
            self.preview_extra.append(Q + [Q[0]] if closed else Q)
        guides = self.edge_lines((nm, s) for nm, s in self.sel.items())[:3000]
        info = f"distance {self.fmt(res[0][3])}" if res else ("distance too large: the shape would collapse" if getattr(self, "_collapsed", False) else "distance 0")
        return [], guides, info, ("offset", res) if res else None

    def apply_preview(self):
        pass

    def restore_all(self):
        self.geo = {}

    def finish_shape(self, context):
        if self.phase != 'radius' or self.cur is None:
            return
        res = self.offset_chains()
        if not res:
            self.report({'WARNING'}, "Cannot offset: the distance is too large for this shape" if getattr(self, "_collapsed", False) else "Distance is zero")
            return
        self.STATE["dist"] = res[0][3]
        by_obj = {}
        src_of = {}
        for name, Q, closed, _d, P in res:
            by_obj.setdefault(name, []).append((Q, closed))
            src_of.setdefault(name, []).append((P, closed))
        if getattr(self, "history", False) and not self.reenter_edit:
            # forme paramétrique (rectangle, cercle...) : le décalage reste une forme qui suit la source (History)
            from .param_shapes import is_parametric, make_offset
            for name in list(by_obj):
                src = bpy.data.objects.get(name)
                if src is None or not is_parametric(src) or len(by_obj[name]) != 1:
                    continue
                (Q, _cq), (P, _cp) = by_obj[name][0], src_of[name][0]
                size = lambda pts: max((a - b).length for a in pts for b in pts[:: max(1, len(pts) // 16)])
                sign = 1.0 if size(Q) >= size(P) else -1.0
                if make_offset(context, src, sign * self.STATE["dist"]) is not None:
                    del by_obj[name]
        self.split_faces = 0
        split_curves = []
        for name in list(by_obj):
            src = bpy.data.objects.get(name)
            if src is None or src.type != 'MESH':
                continue
            # contour fermé d'une face, décalé vers l'intérieur : la face est découpée (anneau + face intérieure), comme SketchUp.
            # La courbe décalée est aussi créée, comme dans Rhino : la ligne reste visible et sélectionnable (sans elle, la
            # découpe se fond dans la face et ne réapparaît qu'avec PushPull)
            rest = []
            for (Q, closed), (P, _c) in zip(by_obj[name], src_of.get(name, [])):
                if closed and imprint_offset(src, P, Q):
                    self.split_faces += 1
                    split_curves.append((Q, closed))
                else:
                    rest.append((Q, closed))
            by_obj[name] = rest
        if split_curves and not self.reenter_edit:
            build_polylines(context, "Offset", split_curves)
        if self.split_faces:
            self.report({'INFO'}, f"{self.split_faces} face(s) split: PushPull the ring to raise a wall")
        for name, chains in by_obj.items():
            src = bpy.data.objects.get(name)
            if src is None or not chains:
                continue
            if src.type == 'CURVE':
                # cercle ou arc : le décalage est un vrai cercle / arc de rayon r ± d (comme Rhino), pas une polyligne
                rest = []
                for (Q, closed), (P, _c) in zip(chains, src_of.get(name, [])):
                    if not offset_arc_object(context, src, P, Q, closed, self.STATE["dist"]):
                        rest.append((Q, closed))
                if rest and self.STATE.get("bezier", True) and self.is_smooth_curve(src):
                    # courbe lisse : le décalage reste une Bézier, pas une polyligne dense ; recalé sur la vraie courbe, il
                    # est ajusté à 0,002 % de sa taille près (0,02 % sans recalage : la polyligne n'est pas plus précise)
                    srcP = {id(Q): P for (Q, _c), (P, _c2) in zip(chains, src_of.get(name, []))}
                    fine = [refine_offset_on_curve(src, Q, cq, self.STATE["dist"], srcP.get(id(Q))) for Q, cq in rest]
                    exact = all(F is not Q for F, (Q, _c) in zip(fine, rest))
                    rest = [(F, cq) for F, (_Q, cq) in zip(fine, rest)]
                    pts = np.array([tuple(q) for Q, _c in rest for q in Q], dtype=np.float64)
                    diag = float(np.linalg.norm(pts.max(axis=0) - pts.min(axis=0))) if len(pts) else 0.0
                    build_beziers(context, "Offset", rest, max(1e-6, diag * (2e-5 if exact else 2e-4)))
                elif rest:
                    build_polylines(context, "Offset", rest)
            elif self.reenter_edit:
                self.append_edges(src, chains)
            else:
                build_edge_object(context, "Offset", chains)
        self.committed = True
        self.finished = True

    @staticmethod
    def append_edges(obj, chains):
        """Ajoute les chaînes (coordonnées monde) au maillage de l'objet (en mode Objet : on retourne ensuite en Édition)."""
        inv = obj.matrix_world.inverted()
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        for Q, closed in chains:
            vs = [bm.verts.new(inv @ q) for q in Q]
            pairs = list(zip(vs, vs[1:])) + ([(vs[-1], vs[0])] if closed and len(vs) > 2 else [])
            for a, b in pairs:
                try:
                    bm.edges.new((a, b))
                except ValueError:
                    pass
        bm.to_mesh(obj.data)
        bm.free()
        obj.data.update()


def build_polylines(context, name, chains):
    cu = bpy.data.curves.new(name, 'CURVE')
    cu.dimensions = '3D'
    for Q, closed in chains:
        sp = cu.splines.new('POLY')
        sp.points.add(len(Q) - 1)
        for pt, q in zip(sp.points, Q):
            pt.co = (q.x, q.y, q.z, 1.0)
        sp.use_cyclic_u = closed
    return _link_object(context, name, cu)


# ---- ajustement de courbes de Bézier (P. J. Schneider, « An Algorithm for Automatically Fitting Digitized Curves »,
#      Graphics Gems, 1990) : décalage d'une courbe lisse rendu en Bézier, au lieu d'une polyligne dense ----
def _bz_eval(b, t):
    s = 1.0 - t
    return (s * s * s) * b[0] + (3 * s * s * t) * b[1] + (3 * s * t * t) * b[2] + (t * t * t) * b[3]


def _bz_d1(b, t):
    s = 1.0 - t
    return 3 * s * s * (b[1] - b[0]) + 6 * s * t * (b[2] - b[1]) + 3 * t * t * (b[3] - b[2])


def _bz_d2(b, t):
    return 6 * (1.0 - t) * (b[2] - 2 * b[1] + b[0]) + 6 * t * (b[3] - 2 * b[2] + b[1])


def _bz_unit(v):
    n = np.linalg.norm(v)
    return v / n if n > 1e-15 else v


def _bz_generate(P, u, t1, t2):
    p0, p3 = P[0], P[-1]
    s = 1.0 - u
    A1 = (3 * s * s * u)[:, None] * t1
    A2 = (3 * s * u * u)[:, None] * t2
    C = np.array([[np.einsum('ij,ij', A1, A1), np.einsum('ij,ij', A1, A2)],
                  [np.einsum('ij,ij', A1, A2), np.einsum('ij,ij', A2, A2)]])
    base = ((s * s * s) + 3 * s * s * u)[:, None] * p0 + (3 * s * u * u + u * u * u)[:, None] * p3
    tmp = P - base
    X = np.array([np.einsum('ij,ij', A1, tmp), np.einsum('ij,ij', A2, tmp)])
    det = C[0, 0] * C[1, 1] - C[0, 1] * C[1, 0]
    seg = np.linalg.norm(p3 - p0)
    eps = 1e-6 * seg
    a1 = a2 = 0.0
    if abs(det) > 1e-18:
        a1 = (X[0] * C[1, 1] - X[1] * C[0, 1]) / det
        a2 = (C[0, 0] * X[1] - C[1, 0] * X[0]) / det
    if a1 < eps or a2 < eps:
        a1 = a2 = seg / 3.0
    return [p0, p0 + t1 * a1, p3 + t2 * a2, p3]


def _bz_pts(b, u):
    """Points, dérivées premières et secondes de la Bézier b aux paramètres u (vectorisé)."""
    u = u[:, None]
    s = 1.0 - u
    p = (s * s * s) * b[0] + (3 * s * s * u) * b[1] + (3 * s * u * u) * b[2] + (u * u * u) * b[3]
    d1 = 3 * s * s * (b[1] - b[0]) + 6 * s * u * (b[2] - b[1]) + 3 * u * u * (b[3] - b[2])
    d2 = 6 * s * (b[2] - 2 * b[1] + b[0]) + 6 * u * (b[3] - 2 * b[2] + b[1])
    return p, d1, d2


def _bz_max_error(P, b, u):
    d = np.linalg.norm(_bz_pts(b, u)[0] - P, axis=1)
    i = int(np.argmax(d))
    return float(d[i]), i


def _bz_reparam(P, b, u):
    p, q1, q2 = _bz_pts(b, u)
    q = p - P
    den = np.einsum('ij,ij->i', q1, q1) + np.einsum('ij,ij->i', q, q2)
    num = np.einsum('ij,ij->i', q, q1)
    ok_ = np.abs(den) > 1e-18
    return np.where(ok_, np.clip(u - num / np.where(ok_, den, 1.0), 0.0, 1.0), u)


def _bz_chord(P):
    d = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    return d / d[-1] if d[-1] > 0 else np.linspace(0.0, 1.0, len(P))


def _bz_fit(P, t1, t2, tol, depth=0):
    if len(P) == 2:
        d = np.linalg.norm(P[1] - P[0]) / 3.0
        return [[P[0], P[0] + t1 * d, P[1] + t2 * d, P[1]]]
    u = _bz_chord(P)
    b = _bz_generate(P, u, t1, t2)
    err, k = _bz_max_error(P, b, u)
    if err <= tol:
        return [b]
    if err <= tol * 4:
        for _ in range(6):
            u = _bz_reparam(P, b, u)
            b = _bz_generate(P, u, t1, t2)
            err, k = _bz_max_error(P, b, u)
            if err <= tol:
                return [b]
    if depth > 40:
        return [b]
    k = min(max(k, 1), len(P) - 2)
    tc = _bz_unit(P[k - 1] - P[k + 1])
    return _bz_fit(P[:k + 1], t1, tc, tol, depth + 1) + _bz_fit(P[k:], -tc, t2, tol, depth + 1)


def fit_bezier_path(P, closed, tol, corner_deg=35.0):
    """Points (n, 3) d'une courbe -> [(co, poignée gauche, poignée droite, angle vif)] d'une Bézier qui la suit à `tol` près.
    Les angles vifs (> corner_deg) restent des pointes."""
    P = np.asarray(P, dtype=np.float64)
    keep = [0] + [i for i in range(1, len(P)) if np.linalg.norm(P[i] - P[i - 1]) > 1e-12]
    P = P[keep]
    if closed and len(P) > 2 and np.linalg.norm(P[0] - P[-1]) < 1e-12:
        P = P[:-1]
    n = len(P)
    if n < 2 or (closed and n < 3):
        return None
    cos_c = math.cos(math.radians(corner_deg))

    def corner(i):
        a, b = P[i] - P[i - 1], P[(i + 1) % n] - P[i]
        return _bz_unit(a).dot(_bz_unit(b)) < cos_c
    if closed:
        corners = [i for i in range(n) if corner(i)]
        start = corners[0] if corners else 0
        Q = np.vstack([P[start:], P[:start], P[start:start + 1]])
        cq = sorted({(c - start) % n for c in corners} | {0, n})
    else:
        Q = P
        cq = [0] + [i for i in range(1, n - 1) if corner(i)] + [n - 1]
    smooth_seam = closed and not any(corner(i) for i in range(n))
    segs = []
    for a, b in zip(cq, cq[1:]):
        R = Q[a:b + 1]
        if len(R) < 2:
            continue
        if smooth_seam:
            t1 = _bz_unit(Q[1] - Q[-2])
            t2 = -t1
        else:
            t1 = _bz_unit(R[1] - R[0])
            t2 = _bz_unit(R[-2] - R[-1])
        segs += _bz_fit(R, t1, t2, tol * 0.5)        # (contrôlé aux échantillons : marge pour l'entre-deux)
    if not segs:
        return None
    pts = []
    for i, b in enumerate(segs):
        hl = pts[-1] if pts else None
        if hl is None:
            pts.append([b[0], 2 * b[0] - b[1], b[1]])         # extrémité ouverte : poignée gauche en miroir
        else:
            hl[2] = b[1]
        pts.append([b[3], b[2], 2 * b[3] - b[2]])
    if closed:                       # le dernier point est le premier : on les fusionne
        last = pts.pop()
        pts[0][1] = last[1]
    out = []
    for co, hl, hr in pts:
        a, b = co - hl, hr - co
        sharp = (np.linalg.norm(a) > 1e-12 and np.linalg.norm(b) > 1e-12 and _bz_unit(a).dot(_bz_unit(b)) < 0.999)
        out.append((co, hl, hr, sharp))
    return out


def _bezier_dense(obj, per_seg=512):
    """Échantillons denses (monde) des splines de Bézier de la courbe : [(points (n, 3), dérivées, fermée)] ; None si elle a
    d'autres splines (NURBS, polyligne : la courbe évaluée est alors tout ce qu'on a)."""
    try:
        if obj is None or obj.type != 'CURVE' or not obj.data.splines:
            return None
        mw = np.array(obj.matrix_world, dtype=np.float64)
        t = np.linspace(0.0, 1.0, per_seg, endpoint=False)[:, None]
        s = 1.0 - t
        out = []
        for sp in obj.data.splines:
            if sp.type != 'BEZIER' or len(sp.bezier_points) < 2:
                return None
            B = [(np.array(p.co), np.array(p.handle_left), np.array(p.handle_right)) for p in sp.bezier_points]
            pairs = list(zip(B, B[1:])) + ([(B[-1], B[0])] if sp.use_cyclic_u else [])
            pts = [a[0] * s ** 3 + a[2] * 3 * s * s * t + b[1] * 3 * s * t * t + b[0] * t ** 3 for a, b in pairs]
            der = [(a[2] - a[0]) * 3 * s * s + (b[1] - a[2]) * 6 * s * t + (b[0] - b[1]) * 3 * t * t for a, b in pairs]
            if not sp.use_cyclic_u:
                pts.append(B[-1][0][None, :])
                der.append((B[-1][0] - B[-1][1])[None, :] * 3)
            out.append((np.vstack(pts) @ mw[:3, :3].T + mw[:3, 3], np.vstack(der) @ mw[:3, :3].T, bool(sp.use_cyclic_u)))
        return out
    except (AttributeError, ReferenceError, ValueError):
        return None


def _foot_on(dense, pts):
    """Pour chaque point : (distance, pied, vraie tangente) du point le plus proche sur les splines échantillonnées
    (sommet le plus proche par un arbre, puis projection sur les cordes voisines)."""
    from mathutils.kdtree import KDTree
    S = np.asarray(pts, dtype=np.float64)
    bestd = np.full(len(S), np.inf)
    foot = np.zeros_like(S)
    tang = np.zeros_like(S)
    for P, D, pc in dense:
        k = len(P)
        kd = KDTree(k)
        for i, p in enumerate(P):
            kd.insert(p, i)
        kd.balance()
        near = np.array([kd.find(q)[1] for q in S], dtype=np.int64)
        for off in range(-3, 3):                  # cordes autour du sommet le plus proche
            j0 = near + off
            if pc:
                j0 %= k
                j1 = (j0 + 1) % k
            else:
                ok_ = (j0 >= 0) & (j0 + 1 < k)
                j0 = np.clip(j0, 0, k - 2)
                j1 = j0 + 1
            ab = P[j1] - P[j0]
            l2 = np.einsum('ij,ij->i', ab, ab)
            tt = np.clip(np.einsum('ij,ij->i', S - P[j0], ab) / np.where(l2 > 1e-30, l2, 1.0), 0.0, 1.0)
            proj = P[j0] + tt[:, None] * ab
            dist = np.linalg.norm(S - proj, axis=1)
            better = dist < bestd
            if not pc:
                better &= ok_
            idx = np.nonzero(better)[0]
            bestd[idx] = dist[idx]
            foot[idx] = proj[idx]
            tk = tt[idx][:, None]                 # (vraie tangente au pied, et non la direction de la corde)
            tang[idx] = D[j0[idx]] * (1 - tk) + D[j1[idx]] * tk
    return bestd, foot, tang


def _perp_to(v, tg, d):
    """v rendu perpendiculaire à la tangente tg, de longueur d (None si impossible)."""
    tn = float(np.dot(tg, tg))
    if tn > 1e-30:
        v = v - tg * (np.dot(v, tg) / tn)
    nv = float(np.linalg.norm(v))
    return v * (d / nv) if nv > 1e-12 else None


def refine_offset_on_curve(src, Q, closed, d, P_src=None, sub=None):
    """Décalage Q (polyligne à d de la courbe évaluée de src, une suite de cordes : il s'écarte du vrai décalage de
    ~2e-4 de la taille) recalé sur la vraie courbe de Bézier : chaque segment est redivisé en `sub` et chaque point remis
    exactement à d de la courbe, sur sa perpendiculaire (sub : par défaut selon la longueur des segments). Les coins (décalage découpé, angle vif prolongé) sont refaits à
    l'intersection des deux branches recalées ; les bouts d'une chaîne ouverte (P_src : la chaîne d'origine) sont sur la
    normale à la vraie tangente. Retourne les nouveaux points, ou Q tel quel si src n'est pas faite de Béziers."""
    dense = _bezier_dense(src)
    if not dense or len(Q) < 2 or d <= 0:
        return Q
    X = np.array([tuple(q) for q in Q], dtype=np.float64)
    m = len(X)
    nseg = m if closed else m - 1
    if sub is None:
        # échantillons tous les 1/250 de la taille au plus : l'ajustement n'est contrôlé qu'en ces points
        L = np.linalg.norm(np.roll(X, -1, axis=0) - X, axis=1)[:nseg]
        sub = int(min(16, max(4, math.ceil(float(L.max()) * 250.0 / (float(np.ptp(X, axis=0).max()) or 1.0)))))
    cos30 = math.cos(math.radians(30))

    def turn(i):
        u, w = X[i] - X[(i - 1) % m], X[(i + 1) % m] - X[i]
        nu, nw = np.linalg.norm(u), np.linalg.norm(w)
        return nu > 1e-12 and nw > 1e-12 and np.dot(u, w) / (nu * nw) < cos30
    pts = [X[0]]
    for i in range(nseg):
        a, b = X[i], X[(i + 1) % m]
        for k in range(1, sub + 1):
            pts.append(a + (b - a) * (k / sub))
    S = np.array(pts[:-1] if closed else pts)
    n = len(S)
    corner = np.zeros(n, dtype=bool)
    for i in range(m):
        if (closed or 0 < i < m - 1) and turn(i):
            corner[i * sub] = True
    bestd, foot, tang = _foot_on(dense, S)
    out = S.copy()
    drop = set()
    for g in range(n):
        if corner[g] or bestd[g] < 1e-12:
            continue
        w = S[g] - foot[g]
        tn = float(np.linalg.norm(tang[g]))
        if tn > 1e-30 and abs(float(np.dot(w, tang[g]))) > 0.05 * tn * bestd[g] and (closed or 0 < g < n - 1):
            drop.add(g)               # (pied sur un angle vif de la courbe : point de la pointe prolongée, refaite plus bas)
            continue
        v = _perp_to(w, tang[g], d)
        if v is not None:
            out[g] = foot[g] + v
    if not closed and P_src is not None and len(P_src) >= 2:
        ends = np.array([tuple(P_src[0]), tuple(P_src[-1])], dtype=np.float64)
        _bd, ft, tg = _foot_on(dense, ends)
        for g, k in ((0, 0), (n - 1, 1)):
            v = _perp_to(S[g] - ft[k], tg[k], d)
            if v is not None:
                out[g] = ft[k] + v
    # coins : à l'intersection des deux branches recalées (et non au coin de la polyligne) ; un point redivisé qui
    # dépasse ce coin est retiré
    def kept(g, step, count):
        res, k = [], g
        for _ in range(4 * sub + 4):
            k += step
            if not closed and not 0 <= k < n:
                break
            if (k % n) not in drop and not corner[k % n]:
                res.append(k % n)
                if len(res) == count:
                    break
        return res
    for g in np.nonzero(corner)[0]:
        g = int(g)
        hit = None
        before, after = kept(g, -1, 3), kept(g, 1, 3)
        for a_ in (0, 1):                 # branche avant le coin : par ses derniers points, ou un cran avant s'il dépasse
            for b_ in (0, 1):
                if len(before) < a_ + 2 or len(after) < b_ + 2:
                    continue
                # droites : par le dernier point de chaque branche, le long de la vraie tangente (pointe prolongée en
                # droite, comme les angles vifs du décalage de polyligne)
                p0, p1 = out[before[a_ + 1]], out[before[a_]]
                q0, q1 = out[after[b_ + 1]], out[after[b_]]
                tp, tq = tang[before[a_]], tang[after[b_]]
                if np.dot(tp, p1 - p0) < 0:
                    tp = -tp
                if np.dot(tq, q1 - q0) < 0:
                    tq = -tq
                if np.linalg.norm(tp) < 1e-12 or np.linalg.norm(tq) < 1e-12:
                    continue
                hm = _line_meet(Vector(tuple(p1)), Vector(tuple(tp)).normalized(), Vector(tuple(q1)), Vector(tuple(tq)).normalized())
                if hm is not None and hm[1] > -1e-9 and hm[2] > -1e-9:
                    hit = (a_, b_, np.array(tuple(hm[0])))
                    break
            if hit is not None:
                break
        reach = np.linalg.norm(S[(g + 1) % n] - S[(g - 1) % n])
        if hit is None or np.linalg.norm(hit[2] - S[g]) > 2 * reach + 0.5 * d:
            continue                      # (pas trouvé : le coin de la polyligne reste)
        out[g] = hit[2]
        if hit[0] == 1:
            drop.add(before[0])
        if hit[1] == 1:
            drop.add(after[0])
    span = float(np.ptp(X, axis=0).max()) or 1.0
    regular = ~corner
    regular[list(drop)] = False
    if not np.all(np.abs(bestd[regular] - d) < 0.25 * d + 5e-3 * span):
        return Q                    # (point loin de la courbe : ce n'est pas un simple décalage d'elle, on n'y touche pas)
    return [Vector(tuple(p)) for g, p in enumerate(out) if g not in drop]


def build_beziers(context, name, chains, tol):
    """Courbe de Bézier ajustée sur chaque chaîne (coordonnées monde) ; une chaîne qui ne s'ajuste pas reste une polyligne."""
    cu = bpy.data.curves.new(name, 'CURVE')
    cu.dimensions = '3D'
    for Q, closed in chains:
        fit = fit_bezier_path([tuple(q) for q in Q], closed, tol)
        if not fit:
            sp = cu.splines.new('POLY')
            sp.points.add(len(Q) - 1)
            for pt, q in zip(sp.points, Q):
                pt.co = (q.x, q.y, q.z, 1.0)
            sp.use_cyclic_u = closed
            continue
        sp = cu.splines.new('BEZIER')
        sp.bezier_points.add(len(fit) - 1)
        for bp, (co, hl, hr, sharp) in zip(sp.bezier_points, fit):
            bp.handle_left_type = bp.handle_right_type = 'FREE'
            bp.co = tuple(co)
            bp.handle_left = tuple(hl)
            bp.handle_right = tuple(hr)
            if not sharp:
                bp.handle_left_type = bp.handle_right_type = 'ALIGNED'
        sp.use_cyclic_u = closed
        sp.resolution_u = 12
    return _link_object(context, name, cu)


def build_edge_object(context, name, chains):
    verts, edges = [], []
    for Q, closed in chains:
        base = len(verts)
        verts += [tuple(q) for q in Q]
        edges += [(base + i, base + i + 1) for i in range(len(Q) - 1)]
        if closed and len(Q) > 2:
            edges.append((base + len(Q) - 1, base))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, edges, [])
    me.update()
    return _link_object(context, name, me)


def _late_imports():
    """Noms définis dans des modules chargés après celui-ci : ils ne servent qu'à l'exécution des outils."""
    global _line_meet, _segments_hit_rect, fit_circle_points, imprint_offset, objects_screen_bounds, ray_cast_opaque
    global feature_chain_edges
    from .rhino_commands import feature_chain_edges
    from .selection import _segments_hit_rect, objects_screen_bounds, ray_cast_opaque
    from .dimensions import fit_circle_points
    from .curve_edit import _line_meet
    from .pushpull import imprint_offset
