
import bpy
from mathutils import Vector


def create_character(context, meshes):
    if not meshes:
        raise ValueError("Aucun mesh sélectionné.")

    world_corners = [
        obj.matrix_world @ Vector(corner)
        for obj in meshes
        for corner in obj.bound_box
    ]

    bottom_center = Vector((
        (min(v.x for v in world_corners) + max(v.x for v in world_corners)) / 2,
        (min(v.y for v in world_corners) + max(v.y for v in world_corners)) / 2,
        min(v.z for v in world_corners)
    ))

    root = bpy.data.objects.new("AutoRig_Character", None)
    context.collection.objects.link(root)

    root.empty_display_type = "PLAIN_AXES"
    root.empty_display_size = 0.25
    root.location = bottom_center
    root["autorigstudio_character"] = True

    for obj in meshes:
        world_matrix = obj.matrix_world.copy()
        obj.parent = root
        obj.matrix_world = world_matrix

    # Place l'origine du personnage au centre du monde.
    # Les meshes suivent la racine sans perdre leur disposition relative.
    root.location = (0, 0, 0)

    bpy.ops.object.select_all(action="DESELECT")
    root.select_set(True)
    context.view_layer.objects.active = root

    return root
