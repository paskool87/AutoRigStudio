bl_info = {
    "name": "AutoRig Studio",
    "author": "Paskool87",
    "version": (0, 1, 0),
    "blender": (4, 2, 0),
    "location": "View3D > Sidebar > AutoRig Studio",
    "description": "Character rigging and preparation tools",
    "category": "Rigging",
}


def register():
    print("AutoRig Studio : extension activée")


def unregister():
    print("AutoRig Studio : extension désactivée")