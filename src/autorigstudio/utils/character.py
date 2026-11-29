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

    for obj in meshes:
        world_matrix = obj.matrix_world.copy()
        obj.parent = root
        obj.matrix_world = world_matrix

    bpy.ops.object.select_all(action="DESELECT")
    root.select_set(True)
    context.view_layer.objects.active = root

    return root