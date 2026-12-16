"""Wanderer CAD : commandes de calques d'AutoCAD tapées dans la ligne de commande.

LAYOFF / LAYON, LAYLCK / LAYULK, LAYMCUR, LAYCUR, LAYMCH, COPYTOLAYER, LAYMRG, LAYDEL et la création d'un calque.
Comme dans AutoCAD, on désigne un calque en cliquant un de ses objets (ou avec les objets déjà sélectionnés).
Dans Wanderer : éteint = l'œil de la liste des calques, gelé = l'écran (LAYFRZ), verrouillé = la flèche de sélection."""

import bpy

from .cplane import cmd_log


def obj_layer(context, o):
    """Calque d'un objet : sa première collection qui n'est pas la scène (None : l'objet est à la racine)."""
    root = context.scene.collection
    try:
        for c in o.users_collection:
            if c != root:
                return c
    except ReferenceError:
        pass
    return None


def _lc(context, col):
    from .layers import find_layer_collection
    return find_layer_collection(context.view_layer.layer_collection, col.name) if col is not None else None


def _names(cols):
    return ", ".join(c.name for c in cols[:3]) + (" ..." if len(cols) > 3 else "")


def _all_layers(context):
    from .layers import layer_rows
    return [lc for _d, lc in layer_rows(context) if lc != context.view_layer.layer_collection]


def _redraw(context):
    try:
        for a in context.screen.areas:
            a.tag_redraw()
    except AttributeError:
        pass


def move_to_layer(context, objs, target):
    """Met les objets sur un calque (couleur et type de ligne du calque, comme Change Object Layer)."""
    from .linetypes import lt_apply
    pg = getattr(target, "dessin_layer", None)
    n = 0
    for o in objs:
        for c in list(o.users_collection):
            if c != target:
                c.objects.unlink(o)
        if o.name not in target.objects:
            target.objects.link(o)
        if pg is not None and pg.use_color:
            o.color = (pg.color[0], pg.color[1], pg.color[2], 1.0)
            o["wd_lc"] = 1
        elif o.get("wd_lc"):
            o.color = (1.0, 1.0, 1.0, 1.0)
            del o["wd_lc"]
        try:
            lt_apply(o)
        except (RuntimeError, ReferenceError, AttributeError):
            pass
        n += 1
    return n


# --------------------------------------------------------------------------------------------------------------------
# commandes « cliquer un objet du calque » : LAYOFF, LAYLCK, LAYULK, LAYMCUR, LAYCUR, LAYMCH
# --------------------------------------------------------------------------------------------------------------------

PICK_PROMPTS = {
    'OFF': "LAYOFF: click an object on the layer to turn off",
    'LOCK': "LAYLCK: click an object on the layer to lock",
    'UNLOCK': "LAYULK: click an object on the layer to unlock",
    'MCUR': "LAYMCUR: click an object whose layer becomes the current layer",
    'CUR': "LAYCUR: click the objects to put on the current layer",
    'MCH': "LAYMCH: click an object on the destination layer",
}
REPEAT = {'OFF', 'LOCK', 'UNLOCK', 'CUR'}         # comme AutoCAD : on continue jusqu'à Entrée ou Échap


class DESSIN_OT_layer_pick_cmd(bpy.types.Operator):
    bl_idname = "dessin.layer_pick_cmd"
    bl_label = "Layer Command"
    bl_description = "Acts on the layer of the object you click (or of the selected objects), as in AutoCAD"
    bl_options = {'REGISTER', 'UNDO'}

    mode: bpy.props.EnumProperty(items=[(k, k, "") for k in PICK_PROMPTS], options={'SKIP_SAVE', 'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and context.area is not None and context.area.type == 'VIEW_3D'

    # ---- action sur un calque (ou des objets) ----
    def act(self, context, objs):
        cols = []
        for o in objs:
            c = obj_layer(context, o)
            if c is not None and c not in cols:
                cols.append(c)
        m = self.mode
        if m == 'CUR':
            cur = context.view_layer.active_layer_collection.collection
            n = move_to_layer(context, objs, cur)
            return f"{n} object(s) moved to the current layer ({cur.name if cur != context.scene.collection else 'the scene'})"
        if m == 'MCH':
            if not cols:
                return "This object is not on a layer"
            target = cols[0]
            src = [o for o in self.sources if o.name in bpy.data.objects]
            n = move_to_layer(context, src, target)
            return f"{n} object(s) moved to {target.name}"
        if not cols:
            return "This object is not on a layer"
        if m == 'MCUR':
            lc = _lc(context, cols[0])
            if lc is not None:
                context.view_layer.active_layer_collection = lc
            return f"Current layer: {cols[0].name}"
        for c in cols:
            if m == 'OFF':
                lc = _lc(context, c)
                if lc is not None:
                    lc.hide_viewport = True
            elif m == 'LOCK':
                c.hide_select = True
            elif m == 'UNLOCK':
                c.hide_select = False
        verb = {'OFF': "Turned off", 'LOCK': "Locked", 'UNLOCK': "Unlocked"}[m]
        cur = context.view_layer.active_layer_collection.collection
        note = " (it is the current layer)" if m == 'OFF' and cur in cols else ""
        return f"{verb}: {_names(cols)}{note}"

    def invoke(self, context, event):
        sel = [o for o in context.selected_objects]
        if self.mode == 'MCH':
            if not sel:
                self.report({'WARNING'}, "LAYMCH: select the objects to change first, then run LAYMCH")
                return {'CANCELLED'}
            self.sources = sel
        elif sel:
            msg = self.act(context, sel)              # objets déjà sélectionnés : on agit tout de suite
            self.report({'INFO'}, msg)
            cmd_log(msg)
            _redraw(context)
            return {'FINISHED'}
        self.done = 0
        self.status(context)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def status(self, context, end=False):
        try:
            context.workspace.status_text_set(None if end else PICK_PROMPTS[self.mode] + "   ·   Enter, Esc or right-click: done")
            context.area.header_text_set(None if end else PICK_PROMPTS[self.mode])
        except (AttributeError, RuntimeError):
            pass

    def finish(self, context, ok=True):
        self.status(context, True)
        _redraw(context)
        return {'FINISHED'} if (ok and self.done) else {'CANCELLED'}

    def modal(self, context, event):
        if event.type in {'ESC', 'RIGHTMOUSE', 'RET', 'NUMPAD_ENTER', 'SPACE'} and event.value == 'PRESS':
            return self.finish(context)
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            from .drawing import find_window_region
            from .selection import pick_object_at
            area = context.area
            region = find_window_region(area, event.mouse_x, event.mouse_y) if area is not None else None
            if region is None:
                return {'PASS_THROUGH'}
            hit = pick_object_at(context, area, region, event.mouse_x - region.x, event.mouse_y - region.y)
            obj = hit[0] if hit else None
            if obj is None:
                return {'RUNNING_MODAL'}
            msg = self.act(context, [obj])
            self.done += 1
            self.report({'INFO'}, msg)
            cmd_log(msg)
            _redraw(context)
            if self.mode not in REPEAT:
                return self.finish(context)
            return {'RUNNING_MODAL'}
        if event.type in {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'TRACKPADPAN', 'TRACKPADZOOM', 'MOUSEMOVE'}:
            return {'PASS_THROUGH'}
        return {'RUNNING_MODAL'}

    def cancel(self, context):
        self.status(context, True)


class DESSIN_OT_layer_all_on(bpy.types.Operator):
    bl_idname = "dessin.layer_all_on"
    bl_label = "All Layers On"
    bl_description = "Like LAYON in AutoCAD: turns every layer back on (the frozen and locked layers stay as they are)"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        n = 0
        for lc in _all_layers(context):
            if lc.hide_viewport:
                lc.hide_viewport = False
                n += 1
        self.report({'INFO'}, f"{n} layer(s) turned on")
        return {'FINISHED'}


# --------------------------------------------------------------------------------------------------------------------
# COPYTOLAYER, LAYMRG, LAYDEL, nouveau calque : fenêtres de réglages
# --------------------------------------------------------------------------------------------------------------------

_ITEMS = []


def _layer_items(self, context):
    """Liste des calques pour les fenêtres (gardée en mémoire : Blender exige que les textes restent vivants)."""
    global _ITEMS
    try:
        _ITEMS = [(lc.name, lc.name, "") for lc in _all_layers(context)] or [("", "(no layer)", "")]
    except (AttributeError, ReferenceError):
        _ITEMS = [("", "(no layer)", "")]
    return _ITEMS


def _default_layer(context):
    a = context.view_layer.objects.active
    c = obj_layer(context, a) if a is not None else None
    if c is None:
        cur = context.view_layer.active_layer_collection.collection
        c = cur if cur != context.scene.collection else None
    return c.name if c is not None else ""


class DESSIN_OT_copy_to_layer(bpy.types.Operator):
    bl_idname = "dessin.copy_to_layer"
    bl_label = "Copy to Layer"
    bl_description = "Like COPYTOLAYER in AutoCAD: copies the selected objects onto another layer (the originals stay where they are)"
    bl_options = {'REGISTER', 'UNDO'}

    layer: bpy.props.EnumProperty(name="Copy to", items=_layer_items, description="Layer that receives the copies")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and bool(context.selected_objects)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=300)

    def execute(self, context):
        target = bpy.data.collections.get(self.layer)
        if target is None:
            self.report({'WARNING'}, "Copy to Layer: choose a layer")
            return {'CANCELLED'}
        from .subd import duplicate_hierarchy
        src = [o for o in context.selected_objects if o.parent is None or not o.parent.select_get()]
        copies = [duplicate_hierarchy(o) for o in src]
        allc = []
        for c in copies:
            allc.append(c)
            allc.extend(c.children_recursive)
        move_to_layer(context, allc, target)
        for o in context.selected_objects:
            o.select_set(False)
        for c in copies:
            c.select_set(True)
        if copies:
            context.view_layer.objects.active = copies[0]
        msg = f"{len(copies)} object(s) copied to {target.name}"
        self.report({'INFO'}, msg)
        cmd_log(msg)
        return {'FINISHED'}


class DESSIN_OT_layer_merge(bpy.types.Operator):
    bl_idname = "dessin.layer_merge"
    bl_label = "Merge Layers"
    bl_description = ("Like LAYMRG in AutoCAD: moves everything on the layers of the selected objects onto one layer, "
                      "then deletes the emptied layers")
    bl_options = {'REGISTER', 'UNDO'}

    layer: bpy.props.EnumProperty(name="Merge into", items=_layer_items, description="Layer that receives the objects")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and bool(context.selected_objects)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=320)

    def draw(self, context):
        col = self.layout.column()
        src = [c for c in self.sources(context)]
        col.label(text="Layers merged: " + (_names(src) if src else "none"))
        col.prop(self, "layer")

    def sources(self, context):
        out = []
        for o in context.selected_objects:
            c = obj_layer(context, o)
            if c is not None and c not in out and c.name != self.layer:
                out.append(c)
        return out

    def execute(self, context):
        from .layers import collection_parent
        target = bpy.data.collections.get(self.layer)
        if target is None:
            self.report({'WARNING'}, "Merge Layers: choose the layer that receives the objects")
            return {'CANCELLED'}
        src = self.sources(context)
        if not src:
            self.report({'WARNING'}, "Merge Layers: select objects on the layers to merge (not on the target layer)")
            return {'CANCELLED'}
        cur = context.view_layer.active_layer_collection.collection
        n = 0
        for c in src:
            n += move_to_layer(context, list(c.objects), target)
            for ch in list(c.children):              # sous-calques : ils passent sous le calque cible
                if ch == target:
                    continue
                c.children.unlink(ch)
                if ch.name not in target.children:
                    target.children.link(ch)
            if target.name in c.children:            # (le calque cible était un sous-calque d'un calque fusionné)
                parent = collection_parent(context.scene.collection, c) or context.scene.collection
                c.children.unlink(target)
                parent.children.link(target)
            bpy.data.collections.remove(c)
        if cur in src or not cur.name:
            lc = _lc(context, target)
            if lc is not None:
                context.view_layer.active_layer_collection = lc
        msg = f"Merged {len(src)} layer(s) into {target.name} ({n} object(s))"
        self.report({'INFO'}, msg)
        cmd_log(msg)
        return {'FINISHED'}


class DESSIN_OT_layer_delete_objects(bpy.types.Operator):
    bl_idname = "dessin.layer_delete_objects"
    bl_label = "Delete Layer and Its Objects"
    bl_description = ("Like LAYDEL in AutoCAD: deletes a layer with all the objects on it and its sublayers "
                      "(Ctrl+Z brings them back)")
    bl_options = {'REGISTER', 'UNDO'}

    layer: bpy.props.EnumProperty(name="Layer to delete", items=_layer_items,
                                  description="Layer deleted with its objects (the layer of the active object by default)")

    def invoke(self, context, event):
        d = _default_layer(context)
        if d:
            try:
                self.layer = d
            except TypeError:
                pass
        return context.window_manager.invoke_props_dialog(self, width=320, confirm_text="Delete")

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "layer")
        c = bpy.data.collections.get(self.layer)
        if c is not None:
            n = len(c.all_objects)
            col.label(text=f"{n} object(s) will be deleted", icon='ERROR')

    def execute(self, context):
        from .layers import collection_parent
        col = bpy.data.collections.get(self.layer)
        if col is None:
            self.report({'WARNING'}, "Delete Layer: choose a layer")
            return {'CANCELLED'}
        parent = collection_parent(context.scene.collection, col) or context.scene.collection
        cur = context.view_layer.active_layer_collection.collection
        subs = [col] + list(col.children_recursive)
        if cur in subs:                               # le calque courant disparaît : son parent devient courant
            lc = _lc(context, parent) if parent != context.scene.collection else context.view_layer.layer_collection
            if lc is not None:
                context.view_layer.active_layer_collection = lc
        gone = 0
        for o in list(col.all_objects):
            others = [c for c in o.users_collection if c not in subs]
            if others:                                # aussi sur un autre calque : il y reste
                for c in subs:
                    if o.name in c.objects:
                        c.objects.unlink(o)
            else:
                bpy.data.objects.remove(o)
                gone += 1
        for c in reversed(subs):
            bpy.data.collections.remove(c)
        msg = f"Deleted {self.layer} and {gone} object(s)"
        self.report({'INFO'}, msg)
        cmd_log(msg)
        return {'FINISHED'}


class DESSIN_OT_layer_new_cmd(bpy.types.Operator):
    bl_idname = "dessin.layer_new_cmd"
    bl_label = "New Layer"
    bl_description = "Creates a layer with the name you type and makes it the current layer"
    bl_options = {'REGISTER', 'UNDO'}

    name: bpy.props.StringProperty(name="Name", default="", description="Name of the new layer (empty: Layer 01, 02...)")
    sub: bpy.props.BoolProperty(name="Sublayer", default=False, description="Creates it inside the current layer")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=300)

    def execute(self, context):
        if self.name.strip() and self.name.strip() in bpy.data.collections:
            self.report({'WARNING'}, f"A layer named {self.name.strip()} already exists")
            return {'CANCELLED'}
        bpy.ops.dessin.layer_new(name=self.name.strip(), sub=self.sub)
        cur = context.view_layer.active_layer_collection.collection
        msg = f"New layer: {cur.name} (current)"
        self.report({'INFO'}, msg)
        cmd_log(msg)
        return {'FINISHED'}


CLASSES = (DESSIN_OT_layer_pick_cmd, DESSIN_OT_layer_all_on, DESSIN_OT_copy_to_layer, DESSIN_OT_layer_merge,
           DESSIN_OT_layer_delete_objects, DESSIN_OT_layer_new_cmd)


def _late_imports():
    pass
