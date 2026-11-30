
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

    root.location = (0, 0, 0)

    bpy.ops.object.select_all(action="DESELECT")
    root.select_set(True)
    context.view_layer.objects.active = root

    return root


def get_character_root(obj):
    """Retrouve la racine AutoRig du personnage."""
    current = obj

    while current:
        if current.get("autorigstudio_character"):
            return current
        current = current.parent

    return None


def get_character_height(root, context):
    """Calcule la hauteur réelle du personnage en mètres."""
    if not root:
        return None

    depsgraph = context.evaluated_depsgraph_get()
    world_z = []

    for obj in root.children_recursive:
        if obj.type != "MESH":
            continue

        evaluated_obj = obj.evaluated_get(depsgraph)

        for corner in evaluated_obj.bound_box:
            world_corner = evaluated_obj.matrix_world @ Vector(corner)
            world_z.append(world_corner.z)

    if not world_z:
        return None

    height = max(world_z) - min(world_z)

    return height * context.scene.unit_settings.scale_length
