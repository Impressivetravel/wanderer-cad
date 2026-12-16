"""Wanderer CAD : préréglages de façon de travailler personnels. À côté de Rhino, AutoCAD, 3ds Max et Blender, le bouton +
enregistre ses propres habitudes (un mélange des quatre, par exemple). Clic droit sur un préréglage : renommer, dupliquer,
mettre à jour, supprimer ; double-clic : renommer. Les préréglages fournis se dupliquent seulement.

Les préréglages sont gardés dans le dossier de configuration de Blender (comme les alias) : ils survivent à un
redémarrage, à un changement de fichier et à la réinstallation de l'add-on."""

import json
import os
import time

import bpy

_IO = {"cache": None}
_DBL = {"name": None, "t": 0.0}
DOUBLE_CLICK = 0.45                 # s : deux clics sur le même préréglage dans ce délai = renommer


# --------------------------------------------------------------------------
# Lecture / écriture
# --------------------------------------------------------------------------

def _file():
    return os.path.join(bpy.utils.user_resource('CONFIG', path="wanderer_cad", create=True), "workflow_presets.json")


def presets():
    """[{"name": str, "values": {réglage: valeur}}] dans l'ordre d'affichage."""
    if _IO["cache"] is None:
        try:
            with open(_file(), "r", encoding="utf-8") as f:
                data = json.load(f)
            _IO["cache"] = [p for p in data if isinstance(p, dict) and p.get("name") and isinstance(p.get("values"), dict)]
        except Exception:
            _IO["cache"] = []
    return _IO["cache"]


def _save():
    try:
        with open(_file(), "w", encoding="utf-8") as f:
            json.dump(presets(), f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def _find(name):
    return next((p for p in presets() if p["name"] == name), None)


def unique_name(base, skip=None):
    """Nom libre : « Custom 1 »… ou base, puis base.001 si elle est prise (comme les noms de Blender)."""
    taken = {p["name"] for p in presets() if p is not skip}
    from .preferences import PRESET_STYLES
    taken |= {n for _k, n in PRESET_STYLES}
    if base not in taken:
        return base
    stem = base.rsplit(".", 1)[0] if base.rsplit(".", 1)[-1].isdigit() else base
    i = 1
    while f"{stem}.{i:03d}" in taken:
        i += 1
    return f"{stem}.{i:03d}"


def _next_custom():
    taken = {p["name"] for p in presets()}
    i = 1
    while f"Custom {i}" in taken:
        i += 1
    return f"Custom {i}"


def current_values(prefs):
    from .preferences import _WORKFLOW_KEYS
    out = {}
    for k in _WORKFLOW_KEYS:
        v = getattr(prefs, k, None)
        if v is not None:
            out[k] = tuple(v) if hasattr(v, "__len__") and not isinstance(v, str) else v
    return out


def matching(prefs):
    """Le préréglage personnel que suivent les réglages actuels, ou None."""
    cur = current_values(prefs)
    for p in presets():
        if p["values"] and all(cur.get(k) == v for k, v in p["values"].items()):
            return p["name"]
    return None


def apply_values(prefs, values):
    from .preferences import _WORKFLOW_KEYS
    changed = []
    for k in sorted(values, key=lambda k: k != "nav_style"):   # (le style de navigation d'abord : il règle la souris)
        if k not in _WORKFLOW_KEYS:
            continue
        try:
            if getattr(prefs, k) != values[k]:
                setattr(prefs, k, values[k])
                changed.append(k)
        except (AttributeError, TypeError, ValueError):
            pass
    return changed


# --------------------------------------------------------------------------
# Combinaisons qui se gênent
# --------------------------------------------------------------------------

def conflicts(values):
    """[(niveau 'WARNING' / 'INFO', texte, conseil)] pour un jeu de réglages."""
    from .preferences import _alt_emulates_mouse
    out = []
    if values.get("copy_key") == 'ALT' and _alt_emulates_mouse():
        out.append(('WARNING', "Copy with Alt + drag won't work: Blender's \"Emulate 3 Button Mouse\" uses Alt, so Alt + drag orbits.",
                    "Choose Shift as the copy key, or turn off the emulation in Blender's Input preferences."))
    if values.get("copy_key") == 'ALT' and values.get("nav_style") in {'MAYA', 'MAX'}:
        out.append(('WARNING', "Alt is used by this navigation style to orbit: Alt + drag may orbit instead of copying.",
                    "Choose Shift as the copy key."))
    if values.get("rclick_enter") and values.get("nav_style") == 'RHINO':
        out.append(('INFO', "Right button: drag orbits, a quick click is Enter.", ""))
    if values.get("cmd_type"):
        out.append(('INFO', "Quick Type is on: typing a letter in the viewport starts a command.", ""))
    return out


# --------------------------------------------------------------------------
# Opérateurs
# --------------------------------------------------------------------------

def _prefs(context):
    from .preferences import _wanderer_prefs
    return _wanderer_prefs(context)


def _dirty(context):
    from .preferences import _prefs_dirty
    _prefs_dirty(context)
    for w in context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == 'PREFERENCES':
                a.tag_redraw()


def _open_rename(name):
    bpy.ops.dessin.wf_rename('INVOKE_DEFAULT', name=name)


class DESSIN_OT_wf_apply(bpy.types.Operator):
    bl_idname = "dessin.wf_apply"
    bl_label = "Apply my preset"
    bl_description = "Applies your own workflow preset. Double-click: rename. Right click: rename, duplicate, update, delete"
    bl_options = {'INTERNAL'}

    name: bpy.props.StringProperty(options={'SKIP_SAVE'})

    def invoke(self, context, event):
        now = time.monotonic()
        dbl = _DBL["name"] == self.name and now - _DBL["t"] < DOUBLE_CLICK
        _DBL["name"], _DBL["t"] = (None, 0.0) if dbl else (self.name, now)
        if dbl:
            _open_rename(self.name)
            return {'FINISHED'}
        return self.execute(context)

    def execute(self, context):
        p, prefs = _find(self.name), _prefs(context)
        if p is None or prefs is None:
            return {'CANCELLED'}
        n = len(apply_values(prefs, p["values"]))
        _dirty(context)
        self.report({'INFO'}, f"{self.name} preset  ·  " + (f"{n} option(s) changed" if n else "already set"))
        return {'FINISHED'}


class _ChoicesMixin:
    """Les trois choix clés d'un préréglage (navigation, clic droit, touche de copie) et leurs conflits."""
    nav_style: bpy.props.EnumProperty(name="Navigation", items=lambda s, c: _nav_items(), options={'SKIP_SAVE'})
    rclick_enter: bpy.props.BoolProperty(name="Quick right click = Enter", options={'SKIP_SAVE'})
    copy_key: bpy.props.EnumProperty(name="Copy key", options={'SKIP_SAVE'},
                                     items=(('ALT', "Alt", "Alt + drag copies"), ('SHIFT', "Shift", "Shift + drag copies")))

    def _load_choices(self, values):
        for k in ("nav_style", "rclick_enter", "copy_key"):
            if k in values:
                try:
                    setattr(self, k, values[k])
                except (TypeError, ValueError):
                    pass

    def _draw_choices(self, layout, base):
        col = layout.column()
        col.use_property_split = True
        col.use_property_decorate = False
        col.prop(self, "nav_style")
        col.prop(self, "rclick_enter")
        col.row().prop(self, "copy_key", expand=True)
        vals = dict(base, nav_style=self.nav_style, rclick_enter=self.rclick_enter, copy_key=self.copy_key)
        draw_conflicts(layout, vals)


_NAV_CACHE = []


def _nav_items():
    if not _NAV_CACHE:
        try:
            from .navigation import NAV_STYLES
            _NAV_CACHE.extend(t for t in NAV_STYLES if t[0] != 'CUSTOM')
        except ImportError:
            _NAV_CACHE.append(('BLENDER', "Blender", ""))
    return _NAV_CACHE


class DESSIN_OT_wf_add(_ChoicesMixin, bpy.types.Operator):
    bl_idname = "dessin.wf_add"
    bl_label = "New Workflow"
    bl_description = "Saves your current settings as a new workflow preset of your own, next to Rhino, AutoCAD, 3ds Max and Blender"
    bl_options = {'INTERNAL'}

    new_name: bpy.props.StringProperty(name="Name", options={'SKIP_SAVE'})

    def invoke(self, context, event):
        prefs = _prefs(context)
        if prefs is None:
            return {'CANCELLED'}
        self.new_name = _next_custom()
        self._load_choices(current_values(prefs))
        return context.window_manager.invoke_props_dialog(self, width=420)

    def draw(self, context):
        lay = self.layout
        col = lay.column()
        col.use_property_split = True
        col.use_property_decorate = False
        col.activate_init = True
        col.prop(self, "new_name")
        lay.label(text="Starts from your current settings", icon='INFO')
        self._draw_choices(lay, current_values(_prefs(context)))

    def execute(self, context):
        prefs = _prefs(context)
        if prefs is None:
            return {'CANCELLED'}
        apply_values(prefs, {"nav_style": self.nav_style, "rclick_enter": self.rclick_enter, "copy_key": self.copy_key})
        name = unique_name(self.new_name.strip() or _next_custom())
        presets().append({"name": name, "values": current_values(prefs)})
        _save()
        _dirty(context)
        self.report({'INFO'}, f"Workflow preset \"{name}\" saved")
        return {'FINISHED'}


class DESSIN_OT_wf_rename(bpy.types.Operator):
    bl_idname = "dessin.wf_rename"
    bl_label = "Rename Workflow"
    bl_description = "Renames this workflow preset (or double-click it)"
    bl_options = {'INTERNAL'}

    name: bpy.props.StringProperty(options={'SKIP_SAVE', 'HIDDEN'})
    new_name: bpy.props.StringProperty(name="Name", options={'SKIP_SAVE'})

    def invoke(self, context, event):
        if _find(self.name) is None:
            return {'CANCELLED'}
        self.new_name = self.name
        return context.window_manager.invoke_props_dialog(self, width=320)

    def draw(self, context):
        col = self.layout.column()
        col.activate_init = True
        col.prop(self, "new_name", text="")

    def execute(self, context):
        p = _find(self.name)
        new = self.new_name.strip()
        if p is None or not new or new == self.name:
            return {'CANCELLED'}
        p["name"] = unique_name(new, skip=p)
        _save()
        _dirty(context)
        return {'FINISHED'}


class DESSIN_OT_wf_duplicate(bpy.types.Operator):
    bl_idname = "dessin.wf_duplicate"
    bl_label = "Duplicate"
    bl_description = "Makes a copy of this workflow preset that you can rename and change"
    bl_options = {'INTERNAL'}

    name: bpy.props.StringProperty(options={'SKIP_SAVE'})       # préréglage personnel…
    style: bpy.props.StringProperty(options={'SKIP_SAVE'})      # … ou fourni ('RHINO', 'AUTOCAD'…)

    def execute(self, context):
        from .preferences import PRESET_STYLES, WORKFLOW_PRESETS
        if self.style in WORKFLOW_PRESETS:
            values, base = dict(WORKFLOW_PRESETS[self.style]), dict(PRESET_STYLES)[self.style]
        else:
            p = _find(self.name)
            if p is None:
                return {'CANCELLED'}
            values, base = dict(p["values"]), p["name"]
        name = unique_name(base)
        i = next((k + 1 for k, p in enumerate(presets()) if p["name"] == self.name), len(presets()))
        presets().insert(i, {"name": name, "values": values})
        _save()
        _dirty(context)
        self.report({'INFO'}, f"Workflow preset \"{name}\" added")
        return {'FINISHED'}


class DESSIN_OT_wf_update(bpy.types.Operator):
    bl_idname = "dessin.wf_update"
    bl_label = "Update from current settings"
    bl_description = "Saves the settings you have now into this workflow preset"
    bl_options = {'INTERNAL'}

    name: bpy.props.StringProperty(options={'SKIP_SAVE'})

    def execute(self, context):
        p, prefs = _find(self.name), _prefs(context)
        if p is None or prefs is None:
            return {'CANCELLED'}
        p["values"] = current_values(prefs)
        _save()
        _dirty(context)
        self.report({'INFO'}, f"Workflow preset \"{self.name}\" updated")
        return {'FINISHED'}


class DESSIN_OT_wf_delete(bpy.types.Operator):
    bl_idname = "dessin.wf_delete"
    bl_label = "Delete"
    bl_description = "Deletes this workflow preset (your current settings do not change)"
    bl_options = {'INTERNAL'}

    name: bpy.props.StringProperty(options={'SKIP_SAVE'})

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event, title=f"Delete \"{self.name}\"?", confirm_text="Delete")

    def execute(self, context):
        p = _find(self.name)
        if p is None:
            return {'CANCELLED'}
        presets().remove(p)
        _save()
        _dirty(context)
        return {'FINISHED'}


# --------------------------------------------------------------------------
# Affichage (préférences) et clic droit
# --------------------------------------------------------------------------

def draw_custom_buttons(row, prefs, now_builtin):
    """Dans la même rangée de boutons que les quatre préréglages fournis (même forme, même espacement) : les
    préréglages personnels, puis « Add custom »."""
    now = None if now_builtin else matching(prefs)
    for p in presets():
        op = row.operator(DESSIN_OT_wf_apply.bl_idname, text=p["name"], depress=(now == p["name"]))
        op.name = p["name"]
    row.operator(DESSIN_OT_wf_add.bl_idname, text="Add custom", icon='ADD')
    return now


def draw_conflicts(layout, values):
    for level, text, advice in conflicts(values):
        col = layout.column(align=True)
        col.label(text=text, icon='ERROR' if level == 'WARNING' else 'INFO')
        if advice:
            col.label(text=advice, icon='BLANK1')


def button_context_menu(self, context):
    """Clic droit sur un bouton de préréglage (UI_MT_button_context_menu)."""
    op = getattr(context, "button_operator", None)
    if op is None:
        return
    try:
        ident = op.bl_rna.identifier
    except AttributeError:
        return
    lay = self.layout
    if ident == "DESSIN_OT_wf_apply":
        lay.separator()
        lay.label(text=op.name)
        lay.operator(DESSIN_OT_wf_rename.bl_idname, text="Rename").name = op.name
        lay.operator(DESSIN_OT_wf_duplicate.bl_idname, text="Duplicate").name = op.name
        lay.operator(DESSIN_OT_wf_update.bl_idname, text="Update from current settings").name = op.name
        lay.separator()
        lay.operator(DESSIN_OT_wf_delete.bl_idname, text="Delete", icon='TRASH').name = op.name
    elif ident == "DESSIN_OT_apply_preset":
        from .preferences import PRESET_STYLES
        lay.separator()
        lay.label(text=dict(PRESET_STYLES).get(op.style, op.style))
        lay.operator(DESSIN_OT_wf_duplicate.bl_idname, text="Duplicate").style = op.style
        col = lay.column()
        col.enabled = False                          # (les préréglages fournis ne se renomment ni ne se suppriment)
        col.label(text="Rename")
        col.label(text="Delete")


CLASSES = (DESSIN_OT_wf_apply, DESSIN_OT_wf_add, DESSIN_OT_wf_rename, DESSIN_OT_wf_duplicate, DESSIN_OT_wf_update,
           DESSIN_OT_wf_delete)


def register():
    try:
        from .tips import apply_tooltips
        apply_tooltips(list(CLASSES) + [_ChoicesMixin])     # infobulles dans la langue de l'add-on
    except (ImportError, AttributeError, KeyError):
        pass
    for c in CLASSES:
        bpy.utils.register_class(c)
    try:
        bpy.types.UI_MT_button_context_menu.append(button_context_menu)
    except AttributeError:
        pass


def unregister():
    try:
        bpy.types.UI_MT_button_context_menu.remove(button_context_menu)
    except (AttributeError, ValueError):
        pass
    for c in reversed(CLASSES):
        try:
            bpy.utils.unregister_class(c)
        except RuntimeError:
            pass
    _IO["cache"] = None
