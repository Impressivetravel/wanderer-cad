"""Wanderer CAD : section « Collection » de l'onglet Properties : les collections et leurs objets, comme l'Outliner
(clic : sélectionner, œil : masquer, flèche : sélectionnable, écran : désactivé dans les vues, case : exclure)."""

import time

import bpy

from .layers import indent_lines

TREE_ROWS = 40                   # lignes dessinées à la fois (la liste défile au-delà)
_TREE = {"open": set(), "open_obj": set(), "offset": 0}

OBJ_ICONS = {
    'MESH': 'OUTLINER_OB_MESH', 'CURVE': 'OUTLINER_OB_CURVE', 'SURFACE': 'OUTLINER_OB_SURFACE',
    'FONT': 'OUTLINER_OB_FONT', 'EMPTY': 'OUTLINER_OB_EMPTY', 'LIGHT': 'OUTLINER_OB_LIGHT',
    'CAMERA': 'OUTLINER_OB_CAMERA', 'ARMATURE': 'OUTLINER_OB_ARMATURE', 'LATTICE': 'OUTLINER_OB_LATTICE',
    'META': 'OUTLINER_OB_META', 'POINTCLOUD': 'OUTLINER_OB_POINTCLOUD', 'VOLUME': 'OUTLINER_OB_VOLUME',
    'GPENCIL': 'OUTLINER_OB_GREASEPENCIL', 'GREASEPENCIL': 'OUTLINER_OB_GREASEPENCIL', 'SPEAKER': 'OUTLINER_OB_SPEAKER',
    'LIGHT_PROBE': 'OUTLINER_OB_LIGHTPROBE', 'CURVES': 'OUTLINER_OB_CURVES',
}


class DESSIN_PG_tree_filter(bpy.types.PropertyGroup):
    """Ce que montre la liste des collections (comme le filtre de l'Outliner)."""
    col_exclude: bpy.props.BoolProperty(name="Exclude Checkbox", default=True, description="Checkbox to exclude a collection from the view layer")
    col_select: bpy.props.BoolProperty(name="Selectable", default=True, description="Arrow: can be selected or not")
    col_hide: bpy.props.BoolProperty(name="Hide in Viewport", default=True, description="Eye: hidden in this view layer")
    col_disable: bpy.props.BoolProperty(name="Disable in Viewports", default=True, description="Screen: disabled in every view (frozen)")
    col_render: bpy.props.BoolProperty(name="Disable in Renders", default=False, description="Camera: left out of the render")
    children: bpy.props.BoolProperty(name="Object Children", default=True, description="Shows child objects under their parent")
    show_objects: bpy.props.BoolProperty(name="Objects", default=True, description="Shows the objects inside the collections")
    t_mesh: bpy.props.BoolProperty(name="Meshes", default=True)
    t_curve: bpy.props.BoolProperty(name="Curves and Text", default=True)
    t_empty: bpy.props.BoolProperty(name="Empties and Blocks", default=True)
    t_light: bpy.props.BoolProperty(name="Lights", default=True)
    t_camera: bpy.props.BoolProperty(name="Cameras", default=True)
    t_other: bpy.props.BoolProperty(name="Others", default=True)


TYPE_FILTER = {'MESH': "t_mesh", 'CURVE': "t_curve", 'SURFACE': "t_curve", 'FONT': "t_curve", 'CURVES': "t_curve",
               'EMPTY': "t_empty", 'LIGHT': "t_light", 'LIGHT_PROBE': "t_light", 'CAMERA': "t_camera"}


def tree_filter(context):
    return getattr(context.scene, "wd_tree", None)


def type_shown(flt, o):
    return flt is None or getattr(flt, TYPE_FILTER.get(o.type, "t_other"), True)


def col_icon(c):
    from .layers import collection_color_icon
    return collection_color_icon(c)


def obj_icon(o):
    if o.type == 'EMPTY' and o.instance_type == 'COLLECTION' and o.instance_collection is not None:
        return 'OUTLINER_OB_GROUP_INSTANCE'
    return OBJ_ICONS.get(o.type, 'OBJECT_DATA')


def _find_lc(root, name):
    if root.collection.name == name:
        return root
    for ch in root.children:
        r = _find_lc(ch, name)
        if r is not None:
            return r
    return None


def tree_rows(context):
    """Lignes visibles de l'arbre : (profondeur, 'COL', layer_collection) ou (profondeur, 'OBJ', objet, a_des_enfants)."""
    vl = context.view_layer
    q = getattr(context.window_manager, "wd_tree_search", "").strip().lower()
    out = []
    flt = tree_filter(context)
    show_obj = flt is None or flt.show_objects
    use_children = flt is None or flt.children
    if q:
        for o in vl.objects:
            if q in o.name.lower() and type_shown(flt, o):
                out.append((0, 'OBJ', o, False, []))
        return out

    def obj_rows(objs, col_objs, depth, chain):
        for o in sorted(objs, key=lambda x: x.name.lower()):
            if not type_shown(flt, o):
                continue
            kids = [ch for ch in o.children if ch.name in col_objs] if use_children else []
            out.append((depth, 'OBJ', o, bool(kids), chain))
            if kids and o.name in _TREE["open_obj"]:
                obj_rows(kids, col_objs, depth + 1, chain)

    def walk(lc, depth, chain):
        out.append((depth, 'COL', lc, chain))
        if lc.collection.name not in _TREE["open"] and depth > 0:
            return
        inner = chain + [lc.collection] if depth > 0 else chain
        for ch in lc.children:
            walk(ch, depth + 1, inner)
        if not show_obj:
            return
        col_objs = {o.name for o in lc.collection.objects}
        if use_children:
            tops = [o for o in lc.collection.objects if o.parent is None or o.parent.name not in col_objs]
        else:
            tops = list(lc.collection.objects)
        obj_rows(tops, col_objs, depth + 1, inner)

    walk(vl.layer_collection, 0, [])
    return out


class DESSIN_OT_tree_open(bpy.types.Operator):
    bl_idname = "dessin.tree_open"
    bl_label = "Expand / Collapse"
    bl_description = "Shows or hides the content (Shift: also everything inside)"
    bl_options = {'INTERNAL'}

    name: bpy.props.StringProperty(options={'SKIP_SAVE'})
    kind: bpy.props.StringProperty(default='COL', options={'SKIP_SAVE'})

    def invoke(self, context, event):
        key = "open" if self.kind == 'COL' else "open_obj"
        s = _TREE[key]
        opening = self.name not in s
        names = [self.name]
        if event.shift and self.kind == 'COL':
            c = bpy.data.collections.get(self.name)
            if c is not None:
                names += [ch.name for ch in c.children_recursive]
        for n in names:
            if opening:
                s.add(n)
            else:
                s.discard(n)
        _redraw(context)
        return {'FINISHED'}


class DESSIN_OT_tree_click(bpy.types.Operator):
    bl_idname = "dessin.tree_click"
    bl_label = "Select"
    bl_description = ("Object: selects it. Ctrl+click: add or remove. Shift+click: the whole range from the last one. "
                      "Collection: makes it the current one (Shift / Ctrl: also selects its objects). Double-click: rename")
    bl_options = {'INTERNAL', 'UNDO'}

    name: bpy.props.StringProperty(options={'SKIP_SAVE'})
    kind: bpy.props.StringProperty(default='OBJ', options={'SKIP_SAVE'})

    def invoke(self, context, event):
        vl = context.view_layer
        # double-clic sur le nom : renommer, comme dans l'Outliner
        now = time.monotonic()
        key = (self.kind, self.name)
        last, last_t = _TREE.get("last", (None, 0.0))
        _TREE["last"] = (key, now)
        if not (event.shift or event.ctrl or event.alt) and last == key and now - last_t < 0.4:
            _TREE["last"] = (None, 0.0)
            try:
                if self.kind == 'COL':
                    if self.name != context.scene.collection.name:
                        bpy.ops.dessin.layer_rename('INVOKE_DEFAULT', layer=self.name)
                else:
                    bpy.ops.dessin.tree_obj('INVOKE_DEFAULT', name=self.name, action='RENAME')
            except RuntimeError:
                pass
            return {'FINISHED'}
        if context.mode != 'OBJECT':
            try:
                bpy.ops.object.mode_set(mode='OBJECT')
            except RuntimeError:
                return {'CANCELLED'}
        if self.kind == 'COL':
            lc = _find_lc(vl.layer_collection, self.name)
            if lc is None:
                return {'CANCELLED'}
            vl.active_layer_collection = lc
            if event.shift or event.ctrl:
                for o in lc.collection.all_objects:
                    try:
                        if o.visible_get():
                            o.select_set(True)
                    except RuntimeError:
                        pass
            _redraw(context)
            return {'FINISHED'}
        o = bpy.data.objects.get(self.name)
        if o is None or o.name not in vl.objects:
            return {'CANCELLED'}
        anchor = _TREE.get("anchor")
        if event.shift and anchor and anchor != o.name:
            # Maj+clic : toute la plage depuis le dernier objet cliqué, comme dans l'Outliner
            names = [r[2].name for r in tree_rows(context) if r[1] == 'OBJ']
            if anchor in names and o.name in names:
                i, j = sorted((names.index(anchor), names.index(o.name)))
                if not event.ctrl:
                    for s_ in list(context.selected_objects):
                        s_.select_set(False)
                for n in names[i:j + 1]:
                    x = bpy.data.objects.get(n)
                    try:
                        if x is not None and x.visible_get(view_layer=vl):
                            x.select_set(True)
                    except RuntimeError:
                        pass
                try:
                    vl.objects.active = o
                except RuntimeError:
                    pass
                _redraw(context)
                return {'FINISHED'}
        extend = event.ctrl or event.shift
        if not extend:
            for s_ in list(context.selected_objects):
                s_.select_set(False)
        try:
            if extend and o.select_get():
                o.select_set(False)                  # Ctrl+clic : ajoute ou retire
            else:
                o.select_set(True)
                vl.objects.active = o
        except RuntimeError:
            self.report({'INFO'}, f"{o.name} is hidden or cannot be selected")
        _TREE["anchor"] = o.name
        _redraw(context)
        return {'FINISHED'}


class DESSIN_OT_tree_hide(bpy.types.Operator):
    bl_idname = "dessin.tree_hide"
    bl_label = "Hide in Viewport"
    bl_description = "Hides or shows this object in the viewport (like the eye of the Outliner)"
    bl_options = {'INTERNAL', 'UNDO'}

    name: bpy.props.StringProperty(options={'SKIP_SAVE'})

    def execute(self, context):
        o = bpy.data.objects.get(self.name)
        vl = context.view_layer
        if o is None or o.name not in vl.objects:
            return {'CANCELLED'}
        try:
            o.hide_set(not o.hide_get(view_layer=vl), view_layer=vl)
        except RuntimeError:
            return {'CANCELLED'}
        _redraw(context)
        return {'FINISHED'}


FLAG_ICONS = {  # (icône allumé, icône éteint) : allumé = visible / sélectionnable / inclus
    'EXCLUDE': ('CHECKBOX_HLT', 'CHECKBOX_DEHLT'), 'SELECT': ('RESTRICT_SELECT_OFF', 'RESTRICT_SELECT_ON'),
    'HIDE': ('HIDE_OFF', 'HIDE_ON'), 'DISABLE': ('RESTRICT_VIEW_OFF', 'RESTRICT_VIEW_ON'),
    'RENDER': ('RESTRICT_RENDER_OFF', 'RESTRICT_RENDER_ON'),
}


def flag_on(context, kind, item, what):
    """L'interrupteur est-il « allumé » (visible, sélectionnable, inclus) ?"""
    vl = context.view_layer
    try:
        if kind == 'COL':
            lc = item
            c = lc.collection
            return {'EXCLUDE': not lc.exclude, 'SELECT': not c.hide_select, 'HIDE': not lc.hide_viewport,
                    'DISABLE': not c.hide_viewport, 'RENDER': not c.hide_render}[what]
        o = item
        return {'SELECT': not o.hide_select, 'HIDE': not o.hide_get(view_layer=vl), 'DISABLE': not o.hide_viewport,
                'RENDER': not o.hide_render}.get(what, True)
    except (RuntimeError, ReferenceError, KeyError):
        return True


def flag_set(context, kind, item, what, on):
    vl = context.view_layer
    try:
        if kind == 'COL':
            lc = item
            c = lc.collection
            if what == 'EXCLUDE':
                lc.exclude = not on
            elif what == 'SELECT':
                c.hide_select = not on
            elif what == 'HIDE':
                lc.hide_viewport = not on
            elif what == 'DISABLE':
                c.hide_viewport = not on
            elif what == 'RENDER':
                c.hide_render = not on
            return
        o = item
        if what == 'SELECT':
            o.hide_select = not on
        elif what == 'HIDE':
            o.hide_set(not on, view_layer=vl)
        elif what == 'DISABLE':
            o.hide_viewport = not on
        elif what == 'RENDER':
            o.hide_render = not on
    except (RuntimeError, ReferenceError):
        pass


def _lc_subtree(lc):
    out = [lc]
    for ch in lc.children:
        out.extend(_lc_subtree(ch))
    return out


class DESSIN_OT_tree_flag(bpy.types.Operator):
    bl_idname = "dessin.tree_flag"
    bl_label = "Restriction Toggle"
    bl_description = ("Click: switch. Shift+click: also everything inside (sub-collections and objects). "
                      "Ctrl+click: isolate (only this one stays on), as in the Outliner")
    bl_options = {'INTERNAL', 'UNDO'}

    name: bpy.props.StringProperty(options={'SKIP_SAVE'})
    kind: bpy.props.StringProperty(default='COL', options={'SKIP_SAVE'})
    what: bpy.props.StringProperty(default='HIDE', options={'SKIP_SAVE'})

    def invoke(self, context, event):
        vl = context.view_layer
        if self.kind == 'COL':
            item = _find_lc(vl.layer_collection, self.name)
        else:
            item = bpy.data.objects.get(self.name)
            if item is not None and item.name not in vl.objects:
                item = None
        if item is None:
            return {'CANCELLED'}
        new = not flag_on(context, self.kind, item, self.what)
        if event.ctrl:
            self.isolate(context, item)
        elif event.shift:
            self.recursive(context, item, new)
        else:
            flag_set(context, self.kind, item, self.what, new)
        _redraw(context)
        return {'FINISHED'}

    def recursive(self, context, item, on):
        if self.kind == 'COL':
            lcs = _lc_subtree(item)
            for lc in lcs:
                flag_set(context, 'COL', lc, self.what, on)
            if self.what != 'EXCLUDE':
                seen = set()
                for lc in lcs:
                    for o in lc.collection.objects:
                        if o.name not in seen and o.name in context.view_layer.objects:
                            seen.add(o.name)
                            flag_set(context, 'OBJ', o, self.what, on)
        else:
            for o in [item] + list(item.children_recursive):
                if o.name in context.view_layer.objects:
                    flag_set(context, 'OBJ', o, self.what, on)

    def isolate(self, context, item):
        """Ctrl+clic : celui-ci (avec ses parents et son contenu) reste allumé, tous les autres s'éteignent."""
        vl = context.view_layer
        if self.kind == 'COL':
            keep = {lc.name for lc in _lc_subtree(item)}
            root = context.scene.collection
            from .layers import collection_parent
            up = item.collection
            while up is not None and up != root:
                keep.add(up.name)
                up = collection_parent(root, up)
            for lc in _lc_subtree(vl.layer_collection)[1:]:
                flag_set(context, 'COL', lc, self.what, lc.name in keep)
        else:
            for o in vl.objects:
                flag_set(context, 'OBJ', o, self.what, o == item)


class DESSIN_OT_tree_scroll(bpy.types.Operator):
    bl_idname = "dessin.tree_scroll"
    bl_label = "Scroll"
    bl_description = "Scrolls the list"
    bl_options = {'INTERNAL'}

    rows: bpy.props.IntProperty(default=0, options={'SKIP_SAVE'})
    to: bpy.props.StringProperty(default="", options={'SKIP_SAVE'})

    def execute(self, context):
        total = len(tree_rows(context))
        top = max(0, total - TREE_ROWS)
        if self.to == 'TOP':
            _TREE["offset"] = 0
        elif self.to == 'BOTTOM':
            _TREE["offset"] = top
        else:
            _TREE["offset"] = max(0, min(top, _TREE["offset"] + self.rows))
        _redraw(context)
        return {'FINISHED'}


class DESSIN_OT_tree_show_selected(bpy.types.Operator):
    bl_idname = "dessin.tree_show_selected"
    bl_label = "Show Active"
    bl_description = "Opens the collections of the active object and scrolls to it (like Show Active in the Outliner)"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        o = context.active_object
        if o is None:
            return {'CANCELLED'}
        from .layers import collection_parent
        root = context.scene.collection
        for c in o.users_collection:
            up = c
            while up is not None and up != root:
                _TREE["open"].add(up.name)
                up = collection_parent(root, up)
        par = o.parent
        while par is not None:
            _TREE["open_obj"].add(par.name)
            par = par.parent
        rows = tree_rows(context)
        idx = next((i for i, r in enumerate(rows) if r[1] == 'OBJ' and r[2] == o), 0)
        _TREE["offset"] = max(0, min(max(0, len(rows) - TREE_ROWS), idx - TREE_ROWS // 3))
        _redraw(context)
        return {'FINISHED'}


def _redraw(context):
    try:
        for a in context.screen.areas:
            if a.type in {'VIEW_3D', 'OUTLINER'}:
                a.tag_redraw()
    except AttributeError:
        pass


# ---- Clic droit sur un objet de la liste : le menu de l'Outliner (sélection, hiérarchie, masquer, renommer, déplacer...) ----
_MENU = {"obj": ""}


class DESSIN_OT_tree_obj(bpy.types.Operator):
    bl_idname = "dessin.tree_obj"
    bl_label = "Object"
    bl_description = "Acts on this object, as in the Outliner"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    name: bpy.props.StringProperty(options={'SKIP_SAVE', 'HIDDEN'})
    action: bpy.props.EnumProperty(items=(
        ('SELECT', "Select", ""), ('SELECT_HIER', "Select Hierarchy", ""), ('DESELECT', "Deselect", ""),
        ('HIDE', "Hide", ""), ('SHOW', "Show", ""), ('ISOLATE', "Isolate", ""), ('RENAME', "Rename", ""),
        ('DELETE', "Delete", ""), ('DELETE_HIER', "Delete Hierarchy", "")), options={'SKIP_SAVE'})
    new_name: bpy.props.StringProperty(name="Name", options={'SKIP_SAVE'})

    def invoke(self, context, event):
        if self.action == 'RENAME':
            o = bpy.data.objects.get(self.name)
            if o is None:
                return {'CANCELLED'}
            self.new_name = o.name
            return context.window_manager.invoke_props_dialog(self, width=300)
        return self.execute(context)

    def draw(self, context):
        self.layout.prop(self, "new_name", text="")

    def execute(self, context):
        o = bpy.data.objects.get(self.name)
        vl = context.view_layer
        if o is None or o.name not in vl.objects:
            return {'CANCELLED'}
        if context.mode != 'OBJECT':
            try:
                bpy.ops.object.mode_set(mode='OBJECT')
            except RuntimeError:
                return {'CANCELLED'}
        a = self.action
        fam = [o] + list(o.children_recursive)
        try:
            if a in {'SELECT', 'SELECT_HIER', 'ISOLATE'}:
                for s in list(context.selected_objects):
                    s.select_set(False)
                for x in (fam if a == 'SELECT_HIER' else [o]):
                    if x.visible_get(view_layer=vl):
                        x.select_set(True)
                vl.objects.active = o
                if a == 'ISOLATE':
                    bpy.ops.dessin.isolate()
            elif a == 'DESELECT':
                o.select_set(False)
            elif a in {'HIDE', 'SHOW'}:
                o.hide_set(a == 'HIDE', view_layer=vl)
            elif a == 'RENAME':
                if self.new_name.strip():
                    o.name = self.new_name.strip()
            elif a in {'DELETE', 'DELETE_HIER'}:
                for x in (reversed(fam) if a == 'DELETE_HIER' else [o]):
                    bpy.data.objects.remove(x, do_unlink=True)
        except (RuntimeError, ReferenceError) as e:
            self.report({'WARNING'}, str(e))
            return {'CANCELLED'}
        _redraw(context)
        return {'FINISHED'}


class DESSIN_OT_tree_move(bpy.types.Operator):
    bl_idname = "dessin.tree_move"
    bl_label = "Move to Collection"
    bl_description = "Moves this object to the collection (Link: also puts it there, keeping it where it is)"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    name: bpy.props.StringProperty(options={'SKIP_SAVE', 'HIDDEN'})
    target: bpy.props.StringProperty(options={'SKIP_SAVE', 'HIDDEN'})
    link: bpy.props.BoolProperty(default=False, options={'SKIP_SAVE', 'HIDDEN'})

    def execute(self, context):
        o = bpy.data.objects.get(self.name)
        sc = context.scene
        dest = sc.collection if self.target == sc.collection.name else bpy.data.collections.get(self.target)
        if o is None or dest is None:
            return {'CANCELLED'}
        if o.name not in dest.objects:
            dest.objects.link(o)
        if not self.link:
            for c in list(o.users_collection):
                if c != dest:
                    c.objects.unlink(o)
        try:
            from .linetypes import lt_apply
            lt_apply(o)                       # type de ligne du nouveau calque
        except (ImportError, AttributeError, RuntimeError):
            pass
        _redraw(context)
        return {'FINISHED'}


def _collection_items(menu, context, link):
    lay = menu.layout
    sc = context.scene
    name = _MENU["obj"]

    def walk(c, depth):
        o = lay.operator(DESSIN_OT_tree_move.bl_idname, text="    " * depth + ("Scene Collection" if c == sc.collection else c.name),
                         icon='SCENE_DATA' if c == sc.collection else 'OUTLINER_COLLECTION')
        o.name, o.target, o.link = name, c.name, link
        for ch in c.children:
            walk(ch, depth + 1)
    walk(sc.collection, 0)


class DESSIN_MT_tree_move(bpy.types.Menu):
    bl_idname = "DESSIN_MT_tree_move"
    bl_label = "Move to Collection"

    def draw(self, context):
        _collection_items(self, context, False)


class DESSIN_MT_tree_link(bpy.types.Menu):
    bl_idname = "DESSIN_MT_tree_link"
    bl_label = "Link to Collection"

    def draw(self, context):
        _collection_items(self, context, True)


def tree_button_menu(self, context):
    """Clic droit sur un objet de la liste Collections : le menu de l'Outliner, en tête du menu de Blender."""
    bop = getattr(context, "button_operator", None)
    try:
        if bop is None or bop.bl_rna.identifier != "DESSIN_OT_tree_click" or bop.kind != 'OBJ':
            return
        o = bpy.data.objects.get(bop.name)
    except (AttributeError, ReferenceError):
        return
    if o is None:
        return
    _MENU["obj"] = o.name
    lay = self.layout
    lay.label(text=o.name, icon=obj_icon(o))

    def item(text, action, icon):
        op = lay.operator(DESSIN_OT_tree_obj.bl_idname, text=text, icon=icon)
        op.name, op.action = o.name, action

    item("Select", 'SELECT', 'RESTRICT_SELECT_OFF')
    if o.children:
        item("Select Hierarchy", 'SELECT_HIER', 'OUTLINER')
    item("Deselect", 'DESELECT', 'REMOVE')
    lay.separator()
    try:
        hidden = o.hide_get(view_layer=context.view_layer)
    except RuntimeError:
        hidden = False
    item("Show" if hidden else "Hide", 'SHOW' if hidden else 'HIDE', 'HIDE_OFF' if hidden else 'HIDE_ON')
    item("Isolate", 'ISOLATE', 'HIDE_OFF')
    lay.separator()
    item("Rename...", 'RENAME', 'GREASEPENCIL')
    lay.menu(DESSIN_MT_tree_move.bl_idname, icon='FORWARD')
    lay.menu(DESSIN_MT_tree_link.bl_idname, icon='LINKED')
    lay.separator()
    item("Delete", 'DELETE', 'TRASH')
    if o.children:
        item("Delete Hierarchy", 'DELETE_HIER', 'X')
    lay.separator()


def over_tree(context):
    """La souris est sur la barre latérale, onglet Properties > Outliner : ailleurs, les touches gardent leur rôle."""
    reg = context.region
    try:
        if reg is None or reg.type != 'UI':
            return False
        if getattr(context.window_manager, "wd_side_props", "") != 'COLL':
            return False
        cat = getattr(reg, "active_panel_category", None)
        return cat in (None, "Properties")
    except (AttributeError, ReferenceError):
        return False


class DESSIN_OT_tree_key(bpy.types.Operator):
    bl_idname = "dessin.tree_key"
    bl_label = "Outliner Key"
    bl_description = "Outliner keys over the list: H hide, Alt+H show, A select all, Alt+A deselect, X / Delete delete, F2 rename, . show active"
    bl_options = {'INTERNAL', 'UNDO'}

    action: bpy.props.StringProperty(options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return over_tree(context)

    def invoke(self, context, event):
        vl = context.view_layer
        a = self.action
        if context.mode != 'OBJECT' and a not in {'SHOW_ACTIVE'}:
            return {'PASS_THROUGH'}
        sel = list(context.selected_objects)
        if a == 'HIDE':
            for o in sel:
                try:
                    o.hide_set(True, view_layer=vl)
                except RuntimeError:
                    pass
        elif a == 'UNHIDE':
            for o in vl.objects:
                try:
                    if o.hide_get(view_layer=vl):
                        o.hide_set(False, view_layer=vl)
                        o.select_set(True)
                except RuntimeError:
                    pass
        elif a == 'SELECT_ALL':
            for o in vl.objects:
                try:
                    if o.visible_get(view_layer=vl):
                        o.select_set(True)
                except RuntimeError:
                    pass
        elif a == 'DESELECT_ALL':
            for o in sel:
                o.select_set(False)
        elif a == 'DELETE':
            if not sel:
                return {'CANCELLED'}
            n = len(sel)
            for o in sel:
                try:
                    bpy.data.objects.remove(o, do_unlink=True)
                except (RuntimeError, ReferenceError):
                    pass
            self.report({'INFO'}, f"{n} object(s) deleted")
        elif a == 'RENAME':
            o = context.active_object
            if o is not None:
                bpy.ops.dessin.tree_obj('INVOKE_DEFAULT', name=o.name, action='RENAME')
        elif a == 'SHOW_ACTIVE':
            bpy.ops.dessin.tree_show_selected()
        _redraw(context)
        return {'FINISHED'}


class DESSIN_OT_tree_toggle_all(bpy.types.Operator):
    bl_idname = "dessin.tree_toggle_all"
    bl_label = "Expand / Collapse All"
    bl_description = "Opens or closes every collection of the list (Shift+A over the list, as in the Outliner)"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return over_tree(context)

    def execute(self, context):
        if _TREE["open"]:
            _TREE["open"].clear()
        else:
            _TREE["open"].update(c.name for c in context.scene.collection.children_recursive)
        _TREE["offset"] = 0
        _redraw(context)
        return {'FINISHED'}


class DESSIN_OT_area_hover(bpy.types.Operator):
    """Retient la vue 3D sous la souris, barre d'outils comprise (le W de la barre bascule CETTE vue)."""
    bl_description = "Remembers the 3D view under the mouse, toolbar included (the W of the bar switches this view)"
    bl_idname = "dessin.area_hover"
    bl_label = "Track the hovered view"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        try:
            from .core import HOVER_AREA
            if context.area is not None and context.area.type == 'VIEW_3D':
                HOVER_AREA["ptr"] = context.area.as_pointer()
        except (AttributeError, ReferenceError, ImportError):
            pass
        return False                     # ne fait rien d'autre : l'évènement continue son chemin


_TREE_KEYMAPS = []


def register_tree_keys():
    wm = bpy.context.window_manager
    kc = wm.keyconfigs.addon if wm is not None else None
    if kc is None:
        return
    km = kc.keymaps.new(name="3D View Generic", space_type='VIEW_3D')
    kmi = km.keymap_items.new(DESSIN_OT_tree_toggle_all.bl_idname, 'A', 'PRESS', shift=True)
    _TREE_KEYMAPS.append((km, kmi, km.name, kmi.idname))
    kmi = km.keymap_items.new(DESSIN_OT_area_hover.bl_idname, 'MOUSEMOVE', 'ANY', any=True)
    _TREE_KEYMAPS.append((km, kmi, km.name, kmi.idname))
    for key, mods, action in (('H', {}, 'HIDE'), ('H', {"alt": True}, 'UNHIDE'), ('A', {}, 'SELECT_ALL'),
                              ('A', {"alt": True}, 'DESELECT_ALL'), ('X', {}, 'DELETE'), ('DEL', {}, 'DELETE'),
                              ('F2', {}, 'RENAME'), ('NUMPAD_PERIOD', {}, 'SHOW_ACTIVE'), ('PERIOD', {}, 'SHOW_ACTIVE')):
        kmi = km.keymap_items.new(DESSIN_OT_tree_key.bl_idname, key, 'PRESS', **mods)
        kmi.properties.action = action
        _TREE_KEYMAPS.append((km, kmi, km.name, kmi.idname))


def unregister_tree_keys():
    from .keymap_safe import remove_keymap_items
    remove_keymap_items(_TREE_KEYMAPS)


def _flag_button(layout, context, kind, item, name, what):
    on = flag_on(context, kind, item, what)
    ic = FLAG_ICONS[what][0 if on else 1]
    op = layout.operator(DESSIN_OT_tree_flag.bl_idname, text="", icon=ic, emboss=False)
    op.name, op.kind, op.what = name, kind, what


class DESSIN_PT_tree_filter(bpy.types.Panel):
    """Filtre de la liste des collections (comme celui de l'Outliner) : colonnes, objets enfants, types d'objets."""
    bl_description = "Filter of the collection list: columns, child objects, object types"
    bl_label = "Filter"
    bl_idname = "DESSIN_PT_tree_filter"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'HEADER'
    bl_ui_units_x = 11

    def draw(self, context):
        flt = tree_filter(context)
        lay = self.layout
        if flt is None:
            return
        lay.label(text="Restriction Toggles")
        row = lay.row(align=True)
        row.prop(flt, "col_exclude", text="", icon='CHECKBOX_HLT')
        row.prop(flt, "col_select", text="", icon='RESTRICT_SELECT_OFF')
        row.prop(flt, "col_hide", text="", icon='HIDE_OFF')
        row.prop(flt, "col_disable", text="", icon='RESTRICT_VIEW_OFF')
        row.prop(flt, "col_render", text="", icon='RESTRICT_RENDER_OFF')
        lay.separator()
        lay.label(text="Filter")
        col = lay.column(align=True)
        col.prop(flt, "show_objects")
        sub = col.column(align=True)
        sub.enabled = flt.show_objects
        sub.prop(flt, "children")
        lay.separator()
        col = lay.column(align=True)
        col.enabled = flt.show_objects
        for key, icon in (("t_mesh", 'MESH_DATA'), ("t_curve", 'CURVE_DATA'), ("t_empty", 'EMPTY_DATA'),
                          ("t_light", 'LIGHT_DATA'), ("t_camera", 'CAMERA_DATA'), ("t_other", 'BLANK1')):
            col.prop(flt, key, icon=icon)


class DESSIN_PT_collection_tree(bpy.types.Panel):
    bl_label = "Outliner"
    bl_idname = "DESSIN_PT_collection_tree"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Collection"

    def draw_header_preset(self, context):
        self.layout.popover(panel="DESSIN_PT_tree_filter", text="", icon='FILTER')

    def draw(self, context):
        lay = self.layout
        wm = context.window_manager
        vl = context.view_layer
        r = lay.row(align=True)
        r.prop(wm, "wd_tree_search", text="", icon='VIEWZOOM', placeholder="Search objects")
        r.operator(DESSIN_OT_tree_show_selected.bl_idname, text="", icon='ZOOM_SELECTED')
        flt = tree_filter(context) or DESSIN_PG_tree_filter_defaults
        rows = tree_rows(context)
        total = len(rows)
        top = max(0, total - TREE_ROWS)
        off = max(0, min(_TREE["offset"], top))
        _TREE["offset"] = off
        sel = {o.name for o in context.selected_objects}
        act = context.active_object
        act_col = vl.active_layer_collection.collection.name if vl.active_layer_collection else ""
        col = lay.column(align=True)
        if not rows:
            col.label(text="No object found")
        for item in rows[off:off + TREE_ROWS]:
            depth, kind = item[0], item[1]
            row = col.row(align=True)
            indent_lines(row, item[-1], depth, start=0)        # traits de couleur des collections, comme l'Outliner
            if kind == 'COL':
                lc = item[2]
                c = lc.collection
                root = lc == vl.layer_collection
                has = bool(c.children) or bool(c.objects)
                if root:
                    row.label(text="", icon='BLANK1')
                elif has:
                    op = row.operator(DESSIN_OT_tree_open.bl_idname, text="", emboss=False,
                                      icon='DOWNARROW_HLT' if c.name in _TREE["open"] else 'RIGHTARROW')
                    op.name, op.kind = c.name, 'COL'
                else:
                    row.label(text="", icon='BLANK1')
                if not root and flt.col_exclude:
                    _flag_button(row, context, 'COL', lc, c.name, 'EXCLUDE')
                name = "Scene Collection" if root else c.name
                op = row.operator(DESSIN_OT_tree_click.bl_idname, text=name, emboss=c.name == act_col,
                                  icon=col_icon(c) if not root else 'SCENE_DATA', depress=c.name == act_col)
                op.name, op.kind = c.name, 'COL'
                if not root:
                    sub = row.row(align=True)
                    for flag_, show_ in (('SELECT', flt.col_select), ('HIDE', flt.col_hide),
                                         ('DISABLE', flt.col_disable), ('RENDER', flt.col_render)):
                        if show_:
                            _flag_button(sub, context, 'COL', lc, c.name, flag_)
            else:
                o, kids = item[2], item[3]
                if kids:
                    op = row.operator(DESSIN_OT_tree_open.bl_idname, text="", emboss=False,
                                      icon='DOWNARROW_HLT' if o.name in _TREE["open_obj"] else 'RIGHTARROW')
                    op.name, op.kind = o.name, 'OBJ'
                else:
                    row.label(text="", icon='BLANK1')
                is_sel = o.name in sel
                op = row.operator(DESSIN_OT_tree_click.bl_idname, text=o.name, icon=obj_icon(o),
                                  emboss=is_sel, depress=(o == act))
                op.name, op.kind = o.name, 'OBJ'
                sub = row.row(align=True)
                for flag_, show_ in (('SELECT', flt.col_select), ('HIDE', flt.col_hide),
                                     ('DISABLE', flt.col_disable), ('RENDER', flt.col_render)):
                    if show_:
                        _flag_button(sub, context, 'OBJ', o, o.name, flag_)
        if total > TREE_ROWS:
            r = lay.row(align=True)
            r.operator(DESSIN_OT_tree_scroll.bl_idname, text="", icon='TRIA_UP_BAR').to = 'TOP'
            r.operator(DESSIN_OT_tree_scroll.bl_idname, text="", icon='TRIA_UP').rows = -TREE_ROWS // 2
            r.label(text=f"{off + 1}–{min(total, off + TREE_ROWS)} / {total}")
            r.operator(DESSIN_OT_tree_scroll.bl_idname, text="", icon='TRIA_DOWN').rows = TREE_ROWS // 2
            r.operator(DESSIN_OT_tree_scroll.bl_idname, text="", icon='TRIA_DOWN_BAR').to = 'BOTTOM'


class _Defaults:
    col_exclude = col_select = col_hide = col_disable = True
    col_render = False


DESSIN_PG_tree_filter_defaults = _Defaults()

TREE_CLASSES = (DESSIN_PG_tree_filter, DESSIN_PT_tree_filter, DESSIN_OT_tree_obj, DESSIN_OT_tree_move, DESSIN_OT_tree_toggle_all,
                DESSIN_OT_tree_flag, DESSIN_OT_tree_key, DESSIN_OT_area_hover,
                DESSIN_MT_tree_move, DESSIN_MT_tree_link, DESSIN_OT_tree_open, DESSIN_OT_tree_click, DESSIN_OT_tree_hide, DESSIN_OT_tree_scroll,
                DESSIN_OT_tree_show_selected, DESSIN_PT_collection_tree)


def _search_update(self, context):
    _TREE["offset"] = 0


def register():
    bpy.types.Scene.wd_tree = bpy.props.PointerProperty(type=DESSIN_PG_tree_filter)
    bpy.types.UI_MT_button_context_menu.prepend(tree_button_menu)
    register_tree_keys()
    bpy.types.WindowManager.wd_tree_search = bpy.props.StringProperty(
        name="Search", default="", options={'TEXTEDIT_UPDATE'}, update=_search_update,
        description="Shows only the objects whose name contains this text")


def unregister():
    unregister_tree_keys()
    try:
        from .layers import line_icons_free
        line_icons_free()
    except ImportError:
        pass
    try:
        bpy.types.UI_MT_button_context_menu.remove(tree_button_menu)
    except (ValueError, AttributeError):
        pass
    try:
        del bpy.types.Scene.wd_tree
    except AttributeError:
        pass
    try:
        del bpy.types.WindowManager.wd_tree_search
    except AttributeError:
        pass

