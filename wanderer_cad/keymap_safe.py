# SPDX-License-Identifier: GPL-3.0-or-later
"""Retrait sûr des raccourcis posés par l'add-on.

Un raccourci gardé en mémoire peut ne plus exister au moment de le retirer : un autre add-on qui retire son outil efface
aussi son keymap « 3D View Tool: ... », où Wanderer avait posé le clic sur la barre du bas. Appeler remove() sur cet
élément effacé fait planter Blender (EXCEPTION_ACCESS_VIOLATION à la fermeture, sous Windows surtout, #51). On ne retire
donc que les éléments encore présents dans un keymap encore présent, retrouvés par leur adresse."""

import bpy


def _live_keymaps():
    out = {}
    try:
        wm = bpy.context.window_manager
        kcs = (wm.keyconfigs.addon, wm.keyconfigs.user) if wm is not None else ()
    except (AttributeError, ReferenceError):
        return out
    for kc in kcs:
        if kc is None:
            continue
        try:
            for km in kc.keymaps:
                out[km.as_pointer()] = km
        except (AttributeError, ReferenceError, RuntimeError):
            pass
    return out


def remove_keymap_items(pairs):
    """Retire les éléments de *pairs* qui existent encore, puis vide la liste. Chaque entrée est (keymap, élément, nom
    du keymap, idname de l'élément) : l'adresse seule ne suffit pas, de la mémoire libérée peut avoir été réutilisée."""
    live = _live_keymaps()
    for entry in pairs:
        km, kmi = entry[0], entry[1]
        km_name = entry[2] if len(entry) > 2 else None
        idname = entry[3] if len(entry) > 3 else None
        try:
            kp = km.as_pointer()
            ip = kmi.as_pointer()
        except (AttributeError, ReferenceError, RuntimeError, TypeError):
            continue
        km_live = live.get(kp)
        if km_live is None:
            continue
        try:
            if km_name is not None and km_live.name != km_name:
                continue
            for item in km_live.keymap_items:
                if item.as_pointer() == ip and (idname is None or item.idname == idname):
                    km_live.keymap_items.remove(item)
                    break
        except (AttributeError, ReferenceError, RuntimeError, TypeError):
            pass
    pairs.clear()
