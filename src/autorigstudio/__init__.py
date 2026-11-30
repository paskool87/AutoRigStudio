bl_info = {
    "name": "AutoRig Studio",
    "author": "Paskool87",
    "version": (0, 1, 0),
    "blender": (4, 2, 0),
    "location": "Vue 3D > Barre latérale > AutoRig Studio",
    "description": "Préparation et rigging de personnages",
    "category": "Rigging",
}

from . import operators, panels


def register():
    operators.register()
    panels.register()


def unregister():
    panels.unregister()
    operators.unregister()