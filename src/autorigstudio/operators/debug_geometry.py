
import bpy
import bmesh
import math

from mathutils import Vector

from ..utils.geometry import calculate_character_geometry


DEBUG_COLLECTION_NAME = "AutoRig_Debug_Geometry"

COLORS = {
    "front": (0.10, 0.70, 1.00, 1.0),       # Bleu : avant
    "back": (1.00, 0.30, 0.10, 1.0),        # Rouge : arrière
    "center": (0.15, 1.00, 0.30, 1.0),      # Vert : centre
    "intermediate": (1.00, 0.75, 0.05, 1.0), # Jaune : autres surfaces
    "single": (0.80, 0.25, 1.00, 1.0),      # Violet : intersection unique
    "missing": (1.00, 0.05, 0.35, 1.0),     # Rose : aucune intersection
    "line": (0.85, 0.85, 0.85, 1.0),
}


def get_debug_collection():
    return bpy.data.collections.get(DEBUG_COLLECTION_NAME)


def clear_debug_collection():
    """Supprime entièrement la collection temporaire."""

    collection = get_debug_collection()

    if collection is None:
        return

    for obj in list(collection.objects):
        bpy.data.objects.remove(obj, do_unlink=True)

    bpy.data.collections.remove(
        collection,
        do_unlink=True
    )


def create_debug_collection(context):
    """Crée une collection dédiée aux objets de visualisation."""

    collection = bpy.data.collections.new(
        DEBUG_COLLECTION_NAME
    )

    context.scene.collection.children.link(collection)

    return collection


def create_material(name, color):
    """Crée ou récupère un matériau de visualisation."""

    material = bpy.data.materials.get(name)

    if material is None:
        material = bpy.data.materials.new(name)

    material.diffuse_color = color
    material.use_nodes = True

    if material.node_tree:
        shader = material.node_tree.nodes.get("Principled BSDF")

        if shader:
            if "Base Color" in shader.inputs:
                shader.inputs["Base Color"].default_value = color

            if "Emission Color" in shader.inputs:
                shader.inputs["Emission Color"].default_value = color

            if "Emission Strength" in shader.inputs:
                shader.inputs["Emission Strength"].default_value = 1.0

    return material


def create_sphere(
    collection,
    name,
    position,
    radius,
    material,
    color
):
    """Crée un marqueur sphérique à une position 3D."""

    bm = bmesh.new()

    try:
        bmesh.ops.create_icosphere(
            bm,
            subdivisions=2,
            radius=radius
        )

        mesh = bpy.data.meshes.new(name + "_Mesh")
        bm.to_mesh(mesh)
        mesh.update()

    finally:
        bm.free()

    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)

    obj.location = Vector(position)
    obj.color = color
    obj.show_in_front = True
    obj.hide_select = True

    obj.data.materials.append(material)

    return obj


def create_text(
    collection,
    name,
    text,
    position,
    size,
    material,
    color,
    align="LEFT"
):
    """Crée un texte visible depuis la vue de face."""

    font_curve = bpy.data.curves.new(
        name + "_Text",
        type="FONT"
    )

    font_curve.body = text
    font_curve.size = size
    font_curve.align_x = align

    obj = bpy.data.objects.new(name, font_curve)
    collection.objects.link(obj)

    obj.location = Vector(position)

    # Oriente le texte vers la vue de face du personnage.
    obj.rotation_euler = (
        math.radians(90),
        0,
        0
    )

    obj.color = color
    obj.show_in_front = True
    obj.hide_select = True

    font_curve.materials.append(material)

    return obj


def create_depth_line(
    collection,
    name,
    front,
    back,
    radius,
    material
):
    """Dessine une ligne entre les surfaces avant et arrière."""

    curve = bpy.data.curves.new(
        name + "_Depth",
        type="CURVE"
    )

    curve.dimensions = "3D"
    curve.resolution_u = 1
    curve.bevel_depth = radius * 0.18
    curve.bevel_resolution = 1

    spline = curve.splines.new("POLY")
    spline.points.add(1)

    spline.points[0].co = (
        front[0],
        front[1],
        front[2],
        1.0
    )

    spline.points[1].co = (
        back[0],
        back[1],
        back[2],
        1.0
    )

    obj = bpy.data.objects.new(name, curve)
    collection.objects.link(obj)

    obj.show_in_front = True
    obj.hide_select = True

    curve.materials.append(material)

    return obj


def get_character_height(root):
    """Calcule la hauteur du personnage en coordonnées monde."""

    heights = []

    for obj in root.children_recursive:

        if obj.type != "MESH":
            continue

        for corner in obj.bound_box:
            world_position = obj.matrix_world @ Vector(corner)
            heights.append(world_position.z)

    if not heights:
        return 1.0

    height = max(heights) - min(heights)

    return max(height, 0.1)


def print_result(name, side, result):
    """Affiche les coordonnées précises dans la console Blender."""

    prefix = name

    if side:
        prefix += " " + side

    print("\n" + prefix)

    print("État :", result.get("etat", "INCONNU"))

    for label, key in (
        ("Avant", "avant"),
        ("Arrière", "arriere"),
        ("Centre", "centre")
    ):
        position = result.get(key)

        if position is not None:
            print(
                label,
                "X={:.5f} Y={:.5f} Z={:.5f}".format(
                    position[0],
                    position[1],
                    position[2]
                )
            )

    print(
        "Nombre d'intersections :",
        len(result.get("intersections", []))
    )


def visualize_result(
    collection,
    name,
    side,
    result,
    radius,
    text_size,
    materials
):
    """Affiche les intersections et les positions calculées."""

    state = result.get("etat")

    prefix = name

    if side:
        prefix += "_" + side

    label = name

    if side:
        label += " " + side

    if state == "AUCUNE_INTERSECTION":

        x = result.get("x", 0.0)
        z = result.get("z", 0.0)

        position = (x, 0.0, z)

        create_text(
            collection,
            prefix + "_NO_HIT",
            label + " : AUCUNE INTERSECTION",
            (
                x + radius * 2,
                0.0,
                z
            ),
            text_size,
            materials["missing"],
            COLORS["missing"]
        )

        print_result(name, side, result)

        return 0, 1

    intersections = result.get("intersections", [])

    if state == "UNE_INTERSECTION" and intersections:

        position = intersections[0]["position"]

        create_sphere(
            collection,
            prefix + "_SINGLE",
            position,
            radius,
            materials["single"],
            COLORS["single"]
        )

        create_text(
            collection,
            prefix + "_SINGLE_LABEL",
            label + " : 1 intersection",
            (
                position[0] + radius * 2,
                position[1],
                position[2] + radius * 2
            ),
            text_size,
            materials["single"],
            COLORS["single"]
        )

        print_result(name, side, result)

        return 1, 0

    if state != "OK":
        print_result(name, side, result)
        return 0, 1

    front = result["avant"]
    back = result["arriere"]
    center = result["centre"]

    # Orientation des étiquettes vers l'extérieur du personnage.
    outward = 1.0

    if result.get("x", 0.0) < 0:
        outward = -1.0

    align = "LEFT" if outward > 0 else "RIGHT"

    # Première intersection : surface avant.
    create_sphere(
        collection,
        prefix + "_FRONT",
        front,
        radius,
        materials["front"],
        COLORS["front"]
    )

    # Dernière intersection : surface arrière.
    create_sphere(
        collection,
        prefix + "_BACK",
        back,
        radius,
        materials["back"],
        COLORS["back"]
    )

    # Position centrale calculée.
    create_sphere(
        collection,
        prefix + "_CENTER",
        center,
        radius * 0.85,
        materials["center"],
        COLORS["center"]
    )

    # Toutes les intersections intermédiaires restent visibles.
    for index, hit in enumerate(intersections[1:-1]):

        create_sphere(
            collection,
            prefix + "_INTERMEDIATE_" + str(index + 1),
            hit["position"],
            radius * 0.55,
            materials["intermediate"],
            COLORS["intermediate"]
        )

    # Ligne représentant l'épaisseur traversée.
    create_depth_line(
        collection,
        prefix + "_LINE",
        front,
        back,
        radius,
        materials["line"]
    )

    offset_x = radius * 3.0
    offset_z = radius * 2.5

    # Les étiquettes sont légèrement décalées pour éviter
    # de se superposer dans la vue orthographique de face.
    create_text(
        collection,
        prefix + "_FRONT_LABEL",
        "AV Y={:.4f}".format(front[1]),
        (
            front[0] + outward * offset_x,
            front[1],
            front[2] + offset_z
        ),
        text_size,
        materials["front"],
        COLORS["front"],
        align
    )

    create_text(
        collection,
        prefix + "_BACK_LABEL",
        "AR Y={:.4f}".format(back[1]),
        (
            back[0] + outward * offset_x,
            back[1],
            back[2] - offset_z
        ),
        text_size,
        materials["back"],
        COLORS["back"],
        align
    )

    create_text(
        collection,
        prefix + "_CENTER_LABEL",
        "C Y={:.4f}".format(center[1]),
        (
            center[0] - outward * offset_x,
            center[1],
            center[2]
        ),
        text_size,
        materials["center"],
        COLORS["center"],
        "RIGHT" if align == "LEFT" else "LEFT"
    )

    print_result(name, side, result)

    return 3 + max(0, len(intersections) - 2), 0


class AUTORIGSTUDIO_OT_DebugGeometry(bpy.types.Operator):
    bl_idname = "autorigstudio.debug_geometry"
    bl_label = "Tester les coordonnées"
    bl_description = (
        "Calcule et affiche les intersections géométriques "
        "sur le personnage"
    )

    @classmethod
    def poll(cls, context):
        obj = context.active_object

        return (
            obj is not None
            and obj.type == "EMPTY"
            and obj.select_get()
            and (
                obj.get("autorigstudio_character", False)
                or obj.name.startswith("AutoRig_Character")
            )
            and obj.get("autorigstudio_landmarks_saved", False)
            and bool(obj.get("autorigstudio_landmarks"))
        )

    def execute(self, context):

        root = context.active_object

        try:
            depsgraph = context.evaluated_depsgraph_get()

            results = calculate_character_geometry(
                root,
                depsgraph
            )

        except Exception as error:
            self.report(
                {"ERROR"},
                "Erreur du calcul géométrique : " + str(error)
            )
            return {"CANCELLED"}

        # Remplace les résultats d'un précédent test.
        clear_debug_collection()

        collection = create_debug_collection(context)

        height = get_character_height(root)

        radius = max(height * 0.009, 0.003)
        text_size = max(height * 0.018, 0.01)

        materials = {}

        for key, color in COLORS.items():
            materials[key] = create_material(
                "AutoRig_Debug_" + key,
                color
            )

        total_markers = 0
        total_missing = 0

        print("\n========================================")
        print("AUTORIG STUDIO : TEST GÉOMÉTRIQUE")
        print("Personnage :", root.name)
        print("========================================")

        for name, data in results.items():

            if name in {"Menton", "Pelvis"}:

                count, missing = visualize_result(
                    collection,
                    name,
                    "",
                    data.get("centre", {}),
                    radius,
                    text_size,
                    materials
                )

                total_markers += count
                total_missing += missing

            else:

                for side in ("gauche", "droite"):

                    count, missing = visualize_result(
                        collection,
                        name,
                        side,
                        data.get(side, {}),
                        radius,
                        text_size,
                        materials
                    )

                    total_markers += count
                    total_missing += missing

        print("\n========================================")
        print("BILAN")
        print("Marqueurs affichés :", total_markers)
        print("Positions sans intersection :", total_missing)
        print("========================================\n")

        self.report(
            {"INFO"},
            "{} marqueurs affichés, {} positions sans intersection.".format(
                total_markers,
                total_missing
            )
        )

        return {"FINISHED"}


class AUTORIGSTUDIO_OT_ClearDebugGeometry(bpy.types.Operator):
    bl_idname = "autorigstudio.clear_debug_geometry"
    bl_label = "Effacer les résultats"
    bl_description = "Supprime la visualisation géométrique temporaire"

    @classmethod
    def poll(cls, context):
        return get_debug_collection() is not None

    def execute(self, context):

        clear_debug_collection()

        self.report(
            {"INFO"},
            "Résultats de test supprimés."
        )

        return {"FINISHED"}


def register():
    bpy.utils.register_class(AUTORIGSTUDIO_OT_DebugGeometry)
    bpy.utils.register_class(AUTORIGSTUDIO_OT_ClearDebugGeometry)


def unregister():
    for cls in (
        AUTORIGSTUDIO_OT_ClearDebugGeometry,
        AUTORIGSTUDIO_OT_DebugGeometry
    ):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            pass
