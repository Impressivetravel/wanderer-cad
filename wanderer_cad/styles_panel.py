# Section « Styles » de l'onglet Properties de la barre N : les bibliothèques du dessin, une page chacune.
#   Dimensions : styles de cote (liste, puis réglages en panneaux repliables, comme la fenêtre de style de cote d'un
#                logiciel de DAO) ;
#   Hatch      : outils en haut, liste des motifs avec le nombre de hachures qui les utilisent, réglages, contour,
#                bibliothèque de motifs (.pat) repliés ;
#   Blocks     : outils en haut, blocs du dessin en vignettes (vue de dessus) ou en liste, le bloc choisi et ses
#                actions, réglages d'insertion.

import bpy
import numpy as np

PAGES = (('DIMS', "Dimensions", "Dimension styles", 'NONE', 0),
         ('HATCH', "Hatches", "Hatch patterns", 'NONE', 1),
         ('BLOCKS', "Blocks", "Blocks of the drawing", 'NONE', 2))
BLOCK_VIEWS = (('GRID', "Thumbnails", "Shows the blocks as thumbnails", 'IMGDISPLAY', 0),
               ('LIST', "List", "Shows the blocks as a list", 'LONGDISPLAY', 1))
HATCH_VIEWS = (('GRID', "Thumbnails", "Shows the hatch patterns as thumbnails", 'IMGDISPLAY', 0),
               ('LIST', "List", "Shows the hatch patterns as a list", 'LONGDISPLAY', 1))

_PAGES_EN, _VIEWS_EN, _HVIEWS_EN = PAGES, BLOCK_VIEWS, HATCH_VIEWS
_PREV = {"coll": None, "sig": {}}         # vignettes des blocs : collection d'aperçus, signature de chaque bloc
_COUNT = {"key": None, "hatch": {}, "block": {}}
_PENDING = {"thumbs": False, "hatch_sync": False}


# --------------------------------------------------------------------------
# Comptes (hachures par motif, insertions par bloc) : un passage sur les objets, gardé tant qu'ils ne changent pas
# --------------------------------------------------------------------------

def _counts():
    try:
        objs = bpy.data.objects
        key = (len(objs), bpy.context.scene.as_pointer(), getattr(bpy.context.view_layer, "as_pointer", lambda: 0)())
    except (AttributeError, ReferenceError):
        return _COUNT
    try:
        from .drawing import _HOVER
        key = key + (_HOVER.get("version"),)
    except (ImportError, AttributeError):
        pass
    if _COUNT["key"] == key:
        return _COUNT
    hatch, block = {}, {}
    for o in objs:
        try:
            if o.type == 'MESH' and "dessin_hatch" in o.keys():
                p = o.dessin_hatch.pattern
                hatch[p] = hatch.get(p, 0) + 1
            elif o.type == 'EMPTY' and o.instance_type == 'COLLECTION' and o.instance_collection is not None:
                n = o.instance_collection.name
                block[n] = block.get(n, 0) + 1
        except (AttributeError, ReferenceError, TypeError):
            continue
    _COUNT.update(key=key, hatch=hatch, block=block)
    return _COUNT


# --------------------------------------------------------------------------
# Motifs de hachure : une liste (UIList) tenue à jour avec les motifs (intégrés et importés)
# --------------------------------------------------------------------------

class DESSIN_PG_pattern_entry(bpy.types.PropertyGroup):
    key: bpy.props.StringProperty()


def _pattern_items():
    from .hatch_patterns import pattern_items
    return pattern_items()


def _hatch_sync():
    _PENDING["hatch_sync"] = False
    try:
        wm = bpy.context.window_manager
        items = _pattern_items()
        lst = wm.wd_hatch_list
        if [e.key for e in lst] == [it[0] for it in items]:
            return None
        lst.clear()
        for it in items:
            e = lst.add()
            e.key = it[0]
            e.name = it[1]
    except (AttributeError, ReferenceError, RuntimeError):
        pass
    return None


def _hatch_index_get(self):
    try:
        cur = bpy.context.scene.dessin.hatch_pattern
        for i, e in enumerate(self.wd_hatch_list):
            if e.key == cur:
                return i
    except (AttributeError, ReferenceError):
        pass
    return 0


def _hatch_index_set(self, value):
    try:
        bpy.context.scene.dessin.hatch_pattern = self.wd_hatch_list[value].key
    except (AttributeError, IndexError, TypeError, ReferenceError):
        pass


class DESSIN_UL_hatch_patterns(bpy.types.UIList):
    # motifs de hachure : aperçu, nom, nombre de hachures qui l'utilisent

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        icons = {it[0]: (it[3] if len(it) > 3 else 0) for it in _pattern_items()}
        n = _counts()["hatch"].get(item.key, 0)
        row = layout.row(align=True)
        row.label(text=item.name, icon_value=icons.get(item.key, 0) or 0)
        sub = row.row()
        sub.alignment = 'RIGHT'
        sub.enabled = n > 0
        sub.label(text=str(n))


# --------------------------------------------------------------------------
# Blocs : vignettes (vue de dessus du bloc, comme la palette de blocs) et liste
# --------------------------------------------------------------------------

THUMB = 96


def _block_defs():
    from .curve_tools import block_defs
    return block_defs()


def _block_signature(col):
    n, v = 0, 0
    for o in col.all_objects:
        n += 1
        try:
            d = o.data
            v += len(d.vertices) if hasattr(d, "vertices") else sum(len(s.points) + len(s.bezier_points) for s in d.splines) \
                if hasattr(d, "splines") else 0
            v += int(sum(abs(x) for x in o.matrix_world.translation) * 1000) % 100003
        except (AttributeError, ReferenceError, TypeError):
            pass
    return (n, v)


def _block_segments(col, limit=40000):
    """Segments du bloc vus de dessus (XY), dans le repère du bloc."""
    segs = []
    off = np.array(col.instance_offset[:2], dtype=np.float64)
    for o in col.all_objects:
        try:
            mw = np.array(o.matrix_world, dtype=np.float64)
            d = o.data
            if o.type == 'MESH':
                V = np.empty(len(d.vertices) * 3)
                d.vertices.foreach_get("co", V)
                V = V.reshape(-1, 3)
                E = np.empty(len(d.edges) * 2, dtype=np.int64)
                d.edges.foreach_get("vertices", E)
                E = E.reshape(-1, 2)
                if len(E) > limit:
                    E = E[np.linspace(0, len(E) - 1, limit).astype(np.int64)]
                W = V @ mw[:3, :3].T + mw[:3, 3]
                segs.append(np.stack([W[E[:, 0], :2], W[E[:, 1], :2]], axis=1))
            elif o.type == 'CURVE':
                for sp in d.splines:
                    P = [p.co.xyz for p in sp.bezier_points] if sp.type == 'BEZIER' else [p.co.xyz for p in sp.points]
                    if len(P) < 2:
                        continue
                    A = np.array([tuple(p) for p in P], dtype=np.float64) @ mw[:3, :3].T + mw[:3, 3]
                    if sp.use_cyclic_u:
                        A = np.vstack([A, A[:1]])
                    segs.append(np.stack([A[:-1, :2], A[1:, :2]], axis=1))
        except (AttributeError, ReferenceError, ValueError, TypeError):
            continue
    if not segs:
        return np.zeros((0, 2, 2))
    S = np.concatenate(segs)
    return S - off


def _raster(S, size=THUMB, fg=(0.9, 0.9, 0.9)):
    """Image RGBA (flottants, de bas en haut) des segments, centrés et mis à l'échelle."""
    img = np.zeros((size, size, 4), dtype=np.float32)
    if len(S) == 0:
        return img
    P = S.reshape(-1, 2)
    lo, hi = P.min(axis=0), P.max(axis=0)
    span = float(max(hi[0] - lo[0], hi[1] - lo[1], 1e-12))
    m = 6
    k = (size - 2 * m) / span
    c = (lo + hi) * 0.5
    Q = (S - c) * k + size * 0.5
    a, b = Q[:, 0, :], Q[:, 1, :]
    L = np.maximum(np.abs(b - a).max(axis=1), 1.0)
    for steps in np.unique(np.minimum(np.ceil(L).astype(np.int64) + 1, 2 * size)):
        sel = np.minimum(np.ceil(L).astype(np.int64) + 1, 2 * size) == steps
        t = np.linspace(0.0, 1.0, int(steps))[None, :, None]
        pts = a[sel][:, None, :] + (b[sel] - a[sel])[:, None, :] * t
        xy = np.rint(pts.reshape(-1, 2)).astype(np.int64)
        ok = (xy[:, 0] >= 0) & (xy[:, 0] < size) & (xy[:, 1] >= 0) & (xy[:, 1] < size)
        xy = xy[ok]
        img[xy[:, 1], xy[:, 0], :3] = fg
        img[xy[:, 1], xy[:, 0], 3] = 1.0
    return img


def _thumbs_update():
    """Vignettes des blocs qui manquent ou ont changé (hors de l'affichage du panneau)."""
    _PENDING["thumbs"] = False
    coll = _PREV["coll"]
    if coll is None:
        return None
    for d in _block_defs():
        try:
            sig = _block_signature(d)
            if _PREV["sig"].get(d.name) == sig and d.name in coll:
                continue
            img = _raster(_block_segments(d))
            pv = coll[d.name] if d.name in coll else coll.new(d.name)
            pv.image_size = (THUMB, THUMB)
            pv.image_pixels_float = img.ravel().tolist()
            pv.icon_size = (32, 32)
            pv.icon_pixels_float = _raster(_block_segments(d), 32).ravel().tolist()
            _PREV["sig"][d.name] = sig
        except (AttributeError, ReferenceError, RuntimeError, ValueError, KeyError):
            continue
    for area in getattr(bpy.context.screen, "areas", []) if bpy.context.screen else []:
        if area.type == 'VIEW_3D':
            area.tag_redraw()
    return None


def block_icon(d):
    """Icône (aperçu) d'un bloc ; demande sa création si elle manque ou si le bloc a changé."""
    coll = _PREV["coll"]
    if coll is None:
        return 0
    try:
        need = d.name not in coll or _PREV["sig"].get(d.name) != _block_signature(d)
    except (AttributeError, ReferenceError):
        need = False
    if need and not _PENDING["thumbs"]:
        _PENDING["thumbs"] = True
        bpy.app.timers.register(_thumbs_update, first_interval=0.05)
    return coll[d.name].icon_id if d.name in coll else 0


def _block_index_get(self):
    try:
        cur = bpy.context.scene.dessin.block_insert
        root = _blocks_root()
        if root is not None:
            for i, c in enumerate(root.children):
                if c.name == cur:
                    return i
    except (AttributeError, ReferenceError, TypeError):
        pass
    return 0


def _block_index_set(self, value):
    try:
        root = _blocks_root()
        bpy.context.scene.dessin.block_insert = root.children[value].name
    except (AttributeError, IndexError, TypeError, ReferenceError):
        pass


def _blocks_root():
    from .curve_tools import BLOCKS
    return bpy.data.collections.get(BLOCKS)


class DESSIN_UL_blocks(bpy.types.UIList):
    # blocs du dessin : aperçu, nom (renommable), nombre de copies, sélection des copies, suppression

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        n = _counts()["block"].get(item.name, 0)
        row = layout.row(align=True)
        row.prop(item, "name", text="", emboss=False, icon_value=block_icon(item) or 0)
        sub = row.row(align=True)
        sub.alignment = 'RIGHT'
        sub.label(text=str(n))
        op = sub.operator("dessin.block_select", text="", icon='RESTRICT_SELECT_OFF', emboss=False)
        op.name = item.name
        op = sub.operator("dessin.block_delete", text="", icon='TRASH', emboss=False)
        op.name = item.name


class DESSIN_OT_hatch_pick(bpy.types.Operator):
    bl_idname = "dessin.hatch_pick"
    bl_label = "Choose Hatch Pattern"
    bl_description = "Makes this pattern the one of the new hatches"
    bl_options = {'INTERNAL'}

    key: bpy.props.StringProperty()

    def execute(self, context):
        try:
            context.scene.dessin.hatch_pattern = self.key
        except (TypeError, AttributeError):
            return {'CANCELLED'}
        return {'FINISHED'}


class DESSIN_OT_block_pick(bpy.types.Operator):
    bl_idname = "dessin.block_pick"
    bl_label = "Choose Block"
    bl_description = "Makes this block the one placed by Insert"
    bl_options = {'INTERNAL'}

    name: bpy.props.StringProperty()

    def execute(self, context):
        try:
            context.scene.dessin.block_insert = self.name
        except (TypeError, AttributeError):
            return {'CANCELLED'}
        return {'FINISHED'}


# --------------------------------------------------------------------------
# Les pages
# --------------------------------------------------------------------------

_HAS_LINE_SEP = bpy.app.version >= (4, 2, 0)


def _wm(context):
    """Le gestionnaire de fenêtres (ses réglages de la section), même depuis un contexte partiel."""
    wm = getattr(context, "window_manager", None)
    return wm if hasattr(wm, "wd_styles_page") else bpy.context.window_manager


def _fold(layout, ident, title, closed=False):
    """Panneau repliable dans le corps d'un panneau (Blender 4.1+) ; sinon une colonne avec un titre."""
    fn = getattr(layout, "panel", None)
    if fn is not None:
        try:
            head, body = fn("WD_" + ident, default_closed=closed)
            head.label(text=title)
            return body
        except (TypeError, RuntimeError):
            pass
    col = layout.column()
    col.label(text=title)
    return col


def draw_dims_page(layout, context):
    from .dimensions import (DESSIN_OT_cotations_supprimer, DESSIN_OT_dimstyle_add, DESSIN_OT_dimstyle_assign,
                             DESSIN_OT_dimstyle_remove, draw_dim_style_groups)
    st = context.scene.dessin
    row = layout.row()
    row.template_list("DESSIN_UL_dimstyles", "", st, "dim_styles", st, "dim_style_index", rows=3)
    col = row.column(align=True)
    col.operator(DESSIN_OT_dimstyle_add.bl_idname, icon='ADD', text="")
    col.operator(DESSIN_OT_dimstyle_remove.bl_idname, icon='REMOVE', text="")
    layout.operator(DESSIN_OT_dimstyle_assign.bl_idname, icon='CHECKMARK')
    layout.label(text="The selected style is used by new dimensions", icon='INFO')
    draw_dim_style_groups(layout, st, _fold)
    layout.separator()
    layout.operator(DESSIN_OT_cotations_supprimer.bl_idname, icon='TRASH')


def draw_hatch_page(layout, context):
    from .hatch import DESSIN_OT_hatch, DESSIN_OT_hatch_region
    st = context.scene.dessin
    wm = _wm(context)
    row = layout.row(align=True)
    row.scale_y = 1.3
    row.operator(DESSIN_OT_hatch.bl_idname, text="Hatch", icon='TEXTURE')
    row.operator(DESSIN_OT_hatch_region.bl_idname, text="By Point", icon='PIVOT_CURSOR')
    if len(wm.wd_hatch_list) != len(_pattern_items()) and not _PENDING["hatch_sync"]:
        _PENDING["hatch_sync"] = True
        bpy.app.timers.register(_hatch_sync, first_interval=0.0)
    body = _fold(layout, "hatch_pattern", "Pattern")
    items = _pattern_items()
    hrow = body.row(align=True)
    hrow.label(text=f"{len(items)} patterns")
    hrow.prop(wm, "wd_hatch_view", expand=True, icon_only=True)
    if wm.wd_hatch_view == 'GRID':
        counts = _counts()["hatch"]
        grid = body.grid_flow(row_major=True, columns=0, even_columns=True, even_rows=True, align=False)
        for it in items:
            key, name = it[0], it[1]
            cur = key == st.hatch_pattern
            cell = grid.column(align=True)
            box = cell.box() if cur else cell
            box.template_icon(icon_value=(it[3] if len(it) > 3 else 0) or 0, scale=3.0)
            op = box.operator(DESSIN_OT_hatch_pick.bl_idname, text=f"{name} · {counts.get(key, 0)}", depress=cur)
            op.key = key
    else:
        body.template_list("DESSIN_UL_hatch_patterns", "", wm, "wd_hatch_list", wm, "wd_hatch_index", rows=5)
    col = body.column(align=True)
    col.prop(st, "hatch_scale")
    col.prop(st, "hatch_rotation")
    col.prop(st, "hatch_spacing")
    body = _fold(layout, "hatch_boundary", "Boundary", closed=True)
    body.prop(st, "hatch_boundary")
    body = _fold(layout, "hatch_library", "Pattern library (.pat)", closed=True)
    row = body.row(align=True)
    row.operator("dessin.hatch_import", text="Import .pat", icon='IMPORT')
    if st.hatch_pattern.startswith("PAT"):
        row.operator("dessin.hatch_pattern_remove", text="Remove", icon='X')


def draw_blocks_page(layout, context):
    from .blocks import (DESSIN_OT_block, DESSIN_OT_block_delete, DESSIN_OT_block_edit_close, DESSIN_OT_block_insert,
                         DESSIN_OT_block_select, block_edit_state)
    st = context.scene.dessin
    wm = _wm(context)
    be_state = block_edit_state()
    if be_state["inst"] is not None:
        box = layout.box()
        box.alert = True
        box.label(text=f"Editing block {be_state['def']}", icon='EDITMODE_HLT')
        box.operator(DESSIN_OT_block_edit_close.bl_idname, icon='CHECKMARK')
    row = layout.row(align=True)
    row.scale_y = 1.3
    ds = _block_defs()
    r = row.row(align=True)
    r.enabled = bool(ds)
    r.operator(DESSIN_OT_block_insert.bl_idname, text="Insert", icon='ADD')
    row.operator(DESSIN_OT_block.bl_idname, text="Create Block", icon='OUTLINER_OB_GROUP_INSTANCE')
    body = _fold(layout, "blocks_list", "Blocks in this drawing")
    if not ds:
        body.label(text="No block yet: select objects, then Create Block", icon='INFO')
        return
    hrow = body.row(align=True)
    hrow.label(text=f"{len(ds)} block(s)")
    hrow.prop(wm, "wd_block_view", expand=True, icon_only=True)
    counts = _counts()["block"]
    if wm.wd_block_view == 'GRID':
        grid = body.grid_flow(row_major=True, columns=0, even_columns=True, even_rows=True, align=False)
        for d in ds:
            cell = grid.column(align=True)
            cur = d.name == st.block_insert
            box = cell.box() if cur else cell
            box.template_icon(icon_value=block_icon(d) or 0, scale=4.0)
            op = box.operator(DESSIN_OT_block_pick.bl_idname, text=f"{d.name} · {counts.get(d.name, 0)}", depress=cur)
            op.name = d.name
    else:
        root = _blocks_root()
        body.template_list("DESSIN_UL_blocks", "", root, "children", wm, "wd_block_index", rows=4)
    cur = bpy.data.collections.get(st.block_insert)
    if cur is not None and cur in ds:
        body = _fold(layout, "blocks_current", cur.name)
        body.label(text=f"{counts.get(cur.name, 0)} copies in the drawing")
        row = body.row(align=True)
        op = row.operator(DESSIN_OT_block_select.bl_idname, text="Select Copies", icon='RESTRICT_SELECT_OFF')
        op.name = cur.name
        op = row.operator(DESSIN_OT_block_delete.bl_idname, text="Delete", icon='TRASH')
        op.name = cur.name
        body.prop(cur, "name", text="Name")
    body = _fold(layout, "blocks_insert", "Insertion", closed=True)
    col = body.column(align=True)
    col.prop(st, "block_scale")
    col.prop(st, "block_rotation")


class DESSIN_PT_styles(bpy.types.Panel):
    # styles du dessin (dessiné dans le panneau de la section Styles de l'onglet Properties)
    bl_label = "Styles"
    bl_idname = "DESSIN_PT_styles"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Styles"

    def draw(self, context):
        lay = self.layout
        wm = _wm(context)
        lay.separator(type='LINE') if _HAS_LINE_SEP else lay.separator()
        row = lay.row(align=True)                 # sous-parties de Styles : en retrait, plus petites
        row.separator(factor=1.5)
        row.label(text="↳")
        sub = row.row(align=True)
        sub.scale_y = 0.85
        sub.prop(wm, "wd_styles_page", expand=True)
        page = wm.wd_styles_page
        if page == 'DIMS':
            draw_dims_page(lay, context)
        elif page == 'HATCH':
            draw_hatch_page(lay, context)
        else:
            draw_blocks_page(lay, context)


CLASSES = (DESSIN_PG_pattern_entry, DESSIN_UL_hatch_patterns, DESSIN_UL_blocks, DESSIN_OT_hatch_pick, DESSIN_OT_block_pick,
           DESSIN_PT_styles)


def register_props():
    from .tips import tip
    global PAGES, BLOCK_VIEWS, HATCH_VIEWS
    PAGES = tuple((k, n, tip(d), i, x) for k, n, d, i, x in _PAGES_EN)        # (infobulles dans la langue choisie)
    BLOCK_VIEWS = tuple((k, n, tip(d), i, x) for k, n, d, i, x in _VIEWS_EN)
    HATCH_VIEWS = tuple((k, n, tip(d), i, x) for k, n, d, i, x in _HVIEWS_EN)
    WM = bpy.types.WindowManager
    WM.wd_styles_page = bpy.props.EnumProperty(name="Page", items=PAGES, default='DIMS',
                                               description=tip("Library shown in the Styles section"))
    WM.wd_block_view = bpy.props.EnumProperty(name="View", items=BLOCK_VIEWS, default='GRID',
                                              description=tip("Blocks as thumbnails or as a list"))
    WM.wd_hatch_view = bpy.props.EnumProperty(name="View", items=HATCH_VIEWS, default='GRID',
                                              description=tip("Hatch patterns as thumbnails or as a list"))
    WM.wd_hatch_list = bpy.props.CollectionProperty(type=DESSIN_PG_pattern_entry)
    WM.wd_hatch_index = bpy.props.IntProperty(name="Pattern", get=_hatch_index_get, set=_hatch_index_set,
                                              description=tip("Hatch pattern of the new hatches"))
    WM.wd_block_index = bpy.props.IntProperty(name="Block", get=_block_index_get, set=_block_index_set,
                                              description=tip("Block placed by Insert"))
    try:
        from bpy.utils import previews
        _PREV["coll"] = previews.new()
    except (ImportError, RuntimeError):
        _PREV["coll"] = None
    _PREV["sig"].clear()
    bpy.app.timers.register(_hatch_sync, first_interval=0.5)


def unregister_props():
    WM = bpy.types.WindowManager
    for k in ("wd_styles_page", "wd_block_view", "wd_hatch_view", "wd_hatch_list", "wd_hatch_index", "wd_block_index"):
        try:
            delattr(WM, k)
        except AttributeError:
            pass
    if _PREV["coll"] is not None:
        try:
            from bpy.utils import previews
            previews.remove(_PREV["coll"])
        except (ImportError, RuntimeError, KeyError):
            pass
    _PREV["coll"] = None
    _PREV["sig"].clear()


def _late_imports():
    pass
