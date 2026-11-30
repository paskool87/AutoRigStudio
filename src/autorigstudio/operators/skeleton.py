
import bpy

from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree

from ..utils.geometry import calculate_character_geometry


SPINE_RATIOS = (
    0.0,
    0.2274,
    0.4366,
    0.7030,
    1.0,
)


def get_section(results, name, side=None):
    """Récupère une position anatomique calculée."""

    if side is None:
        data = results[name]["centre"]
    else:
        data = results[name][side]

    if data.get("etat") != "OK":
        label = name if side is None else name + " " + side
        raise ValueError(
            "Intersection insuffisante pour : " + label
        )

    if data.get("centre") is None:
        raise ValueError("Centre anatomique absent.")

    return data


def get_point(results, name, side=None):
    data = get_section(results, name, side)
    return Vector(data["centre"])


def get_posterior_y(data):
    """
    Positionne la colonne légèrement à l'intérieur
    de la surface postérieure du corps.
    """

    front_y = data["avant"][1]
    back_y = data["arriere"][1]

    thickness = max(back_y - front_y, 0.0)

    return back_y - thickness * 0.12


def build_mesh_cache(root, depsgraph):
    """Construit les BVH des meshes évalués en coordonnées monde."""

    mesh_data = []
    vertices = []

    min_y = float("inf")
    max_y = float("-inf")
    min_z = float("inf")
    max_z = float("-inf")

    for obj in root.children_recursive:

        if obj.type != "MESH":
            continue

        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()

        if mesh is None:
            continue

        try:
            if not mesh.vertices or not mesh.polygons:
                continue

            matrix = evaluated.matrix_world

            world_vertices = [
                matrix @ vertex.co
                for vertex in mesh.vertices
            ]

            polygons = [
                list(poly.vertices)
                for poly in mesh.polygons
            ]

            bvh = BVHTree.FromPolygons(
                world_vertices,
                polygons,
                all_triangles=False
            )

            if bvh is None:
                continue

            mesh_data.append({
                "name": obj.name,
                "bvh": bvh
            })

            vertices.extend(world_vertices)

            min_y = min(min_y, *(v.y for v in world_vertices))
            max_y = max(max_y, *(v.y for v in world_vertices))
            min_z = min(min_z, *(v.z for v in world_vertices))
            max_z = max(max_z, *(v.z for v in world_vertices))

        finally:
            evaluated.to_mesh_clear()

    if not mesh_data or not vertices:
        raise ValueError("Aucune géométrie exploitable.")

    return {
        "meshes": mesh_data,
        "vertices": vertices,
        "min_y": min_y,
        "max_y": max_y,
        "min_z": min_z,
        "max_z": max_z,
    }


def sample_body_depth(cache, x, z, fallback_y):
    """
    Recherche la profondeur du corps à une position X/Z.

    Le rayon traverse tous les meshes suivant Y.
    """

    direction = Vector((0.0, 1.0, 0.0))

    margin = max(
        (cache["max_y"] - cache["min_y"]) * 0.02,
        0.01
    )

    origin = Vector((
        x,
        cache["min_y"] - margin,
        z
    ))

    max_distance = (
        cache["max_y"] - cache["min_y"] + margin * 2
    )

    intersections = []

    epsilon = max(
        (cache["max_y"] - cache["min_y"]) * 0.00001,
        0.00001
    )

    for mesh_info in cache["meshes"]:

        ray_origin = origin.copy()

        for _ in range(100):

            location, normal, face_index, distance = (
                mesh_info["bvh"].ray_cast(
                    ray_origin,
                    direction,
                    max_distance
                )
            )

            if location is None:
                break

            intersections.append(location.copy())
            ray_origin = location + direction * epsilon

    intersections.sort(key=lambda point: point.y)

    unique = []

    for point in intersections:
        if (
            not unique
            or abs(point.y - unique[-1].y) > epsilon * 5
        ):
            unique.append(point)

    if not unique:
        return fallback_y, fallback_y

    front_y = unique[0].y
    back_y = unique[-1].y

    thickness = max(back_y - front_y, 0.0)

    posterior_y = back_y - thickness * 0.12
    center_y = (front_y + back_y) / 2

    return posterior_y, center_y


def find_breast_endpoint(cache, start, side, height):
    """
    Recherche l'extrémité de l'os breast dans le mesh.

    Départ : début de spine.003.
    Direction : 45 degrés vers l'extérieur et l'avant.
    L'extrémité reste légèrement à l'intérieur de la surface.
    """

    direction = Vector((
        1.0 if side == "L" else -1.0,
        -1.0,
        0.0
    )).normalized()

    max_distance = height * 0.5

    epsilon = max(
        height * 0.003,
        0.0005
    )

    hits = []

    for mesh_info in cache["meshes"]:

        location, normal, face_index, distance = (
            mesh_info["bvh"].ray_cast(
                Vector(start),
                direction,
                max_distance
            )
        )

        if location is not None and distance is not None:

            if distance > height * 0.001:
                hits.append((
                    distance,
                    location.copy()
                ))

    if not hits:
        raise ValueError(
            "Impossible de trouver l'extrémité du mesh pour breast."
            + side
        )

    # Première surface rencontrée dans la direction du rayon.
    distance, endpoint = min(
        hits,
        key=lambda item: item[0]
    )

    # Légèrement à l'intérieur de la surface du mesh.
    endpoint -= direction * epsilon

    return endpoint


def find_head_top(vertices, height):
    """Estime le sommet du crâne."""

    max_z = max(vertex.z for vertex in vertices)

    tolerance = max(height * 0.012, 0.003)

    candidates = [
        vertex for vertex in vertices
        if vertex.z >= max_z - tolerance
        and abs(vertex.x) <= height * 0.12
    ]

    if not candidates:
        candidates = [
            vertex for vertex in vertices
            if vertex.z >= max_z - tolerance
        ]

    return Vector((
        0.0,
        sum(v.y for v in candidates) / len(candidates),
        max_z
    ))


def find_hand_base(vertices, shoulder, wrist, height):
    """
    Estime la base de la main à partir du mesh.

    Le poignet reste le point de départ.
    La main se termine approximativement au niveau
    de la base des doigts, et non à leur extrémité.
    """

    direction = wrist - shoulder

    if direction.length == 0:
        raise ValueError("Direction du bras invalide.")

    direction.normalize()

    candidates = []

    for vertex in vertices:

        delta = vertex - wrist
        distance = delta.dot(direction)

        if distance <= 0:
            continue

        lateral_distance = (
            delta - direction * distance
        ).length

        if (
            lateral_distance <= height * 0.11
            and distance <= height * 0.45
        ):
            candidates.append((vertex, distance))

    if not candidates:
        raise ValueError("Impossible de déterminer la main.")

    max_distance = max(item[1] for item in candidates)

    tip_candidates = [
        vertex for vertex, distance in candidates
        if distance >= max_distance - height * 0.015
    ]

    hand_tip = Vector((
        sum(v.x for v in tip_candidates) / len(tip_candidates),
        sum(v.y for v in tip_candidates) / len(tip_candidates),
        sum(v.z for v in tip_candidates) / len(tip_candidates)
    ))

    # Environ la moitié de la longueur poignet-extrémité.
    return wrist.lerp(hand_tip, 0.52)


def find_toe_tip(vertices, ankle, min_z, height):
    """Recherche l'extrémité avant du pied, suivant Y négatif."""

    candidates = [
        vertex for vertex in vertices
        if abs(vertex.x - ankle.x) <= height * 0.075
        and min_z - height * 0.01
        <= vertex.z
        <= ankle.z + height * 0.13
    ]

    if not candidates:
        raise ValueError("Impossible de déterminer le pied.")

    front_y = min(vertex.y for vertex in candidates)

    tip_candidates = [
        vertex for vertex in candidates
        if vertex.y <= front_y + height * 0.012
    ]

    return Vector((
        sum(v.x for v in tip_candidates) / len(tip_candidates),
        front_y,
        sum(v.z for v in tip_candidates) / len(tip_candidates)
    ))


def add_bone(
    specs,
    name,
    head,
    tail,
    parent=None,
    connected=False,
    rigify_type="",
    parameters=None
):
    """Ajoute une définition d'os."""

    head = Vector(head)
    tail = Vector(tail)

    if (tail - head).length < 0.0001:
        raise ValueError(
            "Longueur insuffisante pour l'os " + name
        )

    specs.append({
        "name": name,
        "head": head,
        "tail": tail,
        "parent": parent,
        "connected": connected,
        "rigify_type": rigify_type,
        "parameters": parameters or {}
    })


def build_bone_specs(root, results, cache):
    """Construit les os à partir des articulations existantes."""

    vertices = cache["vertices"]

    height = cache["max_z"] - cache["min_z"]

    if height <= 0:
        raise ValueError("Hauteur du personnage invalide.")

    specs = []

    # ---------------------------------------------------------
    # PELVIS
    # ---------------------------------------------------------

    pelvis_data = get_section(results, "Pelvis")
    pelvis_center = Vector(pelvis_data["centre"])

    # Le pelvis est le point commun des deux branches
    # et le départ de la colonne.
    pelvis_base = Vector((
        0.0,
        get_posterior_y(pelvis_data),
        pelvis_center.z
    ))

    hip_points = {
        "L": get_point(results, "Hanche", "gauche"),
        "R": get_point(results, "Hanche", "droite")
    }

    # ---------------------------------------------------------
    # ÉPAULES
    # ---------------------------------------------------------

    shoulder_points = {
        "L": get_point(results, "Épaule", "gauche"),
        "R": get_point(results, "Épaule", "droite")
    }

    shoulder_z = (
        shoulder_points["L"].z
        + shoulder_points["R"].z
    ) / 2

    shoulder_center_y = (
        shoulder_points["L"].y
        + shoulder_points["R"].y
    ) / 2

    # Le métarig place la fin de spine.003
    # légèrement au-dessus du niveau des épaules.
    spine_top_z = shoulder_z + height * 0.0374

    spine_top_back_y, unused_center_y = sample_body_depth(
        cache,
        0.0,
        spine_top_z,
        shoulder_center_y
    )

    # ---------------------------------------------------------
    # COLONNE VERTEBRALE
    # ---------------------------------------------------------

    spine_points = []

    for ratio in SPINE_RATIOS:

        z = (
            pelvis_base.z
            + (spine_top_z - pelvis_base.z) * ratio
        )

        if ratio == 0.0:
            point = pelvis_base.copy()

        elif ratio == 1.0:
            point = Vector((
                0.0,
                spine_top_back_y,
                spine_top_z
            ))

        else:
            fallback_y = (
                pelvis_base.y
                + (spine_top_back_y - pelvis_base.y) * ratio
            )

            posterior_y, unused_center = sample_body_depth(
                cache,
                0.0,
                z,
                fallback_y
            )

            point = Vector((
                0.0,
                posterior_y,
                z
            ))

        spine_points.append(point)

    spine_names = (
        "spine",
        "spine.001",
        "spine.002",
        "spine.003"
    )

    previous = None

    for index, name in enumerate(spine_names):

        add_bone(
            specs,
            name,
            spine_points[index],
            spine_points[index + 1],
            parent=previous,
            connected=(index > 0),
            rigify_type=(
                "spines.basic_spine"
                if index == 0
                else ""
            ),
            parameters=(
                {
                    "pivot_pos": 2,
                    "make_fk_controls": True,
                    "make_controls": True,
                    "make_deforms": True
                }
                if index == 0
                else {}
            )
        )

        previous = name

    # ---------------------------------------------------------
    # OS DE POITRINE : BREAST.L / BREAST.R
    # ---------------------------------------------------------

    # Les deux os partent de la tête de spine.003.
    # Ils sont orientés à 45 degrés vers l'avant
    # et vers l'extérieur du thorax.

    breast_start = spine_points[3]

    for suffix in ("L", "R"):

        breast_end = find_breast_endpoint(
            cache,
            breast_start,
            suffix,
            height
        )

        add_bone(
            specs,
            "breast." + suffix,
            breast_start,
            breast_end,
            parent="spine.003",
            connected=False,
            rigify_type="basic.super_copy"
        )

    # ---------------------------------------------------------
    # COU ET TÊTE
    # ---------------------------------------------------------

    chin = get_point(results, "Menton")

    neck_middle = spine_points[4].lerp(chin, 0.5)

    head_top = find_head_top(vertices, height)

    add_bone(
        specs,
        "spine.004",
        spine_points[4],
        neck_middle,
        parent="spine.003",
        connected=False,
        rigify_type="spines.super_head",
        parameters={
            "connect_chain": True,
            "use_head": True,
            "use_tail": False
        }
    )

    add_bone(
        specs,
        "spine.005",
        neck_middle,
        chin,
        parent="spine.004",
        connected=True
    )

    add_bone(
        specs,
        "spine.006",
        chin,
        head_top,
        parent="spine.005",
        connected=True
    )

    # ---------------------------------------------------------
    # BRANCHES DU PELVIS
    # ---------------------------------------------------------

    for suffix in ("L", "R"):

        add_bone(
            specs,
            "pelvis." + suffix,
            pelvis_base,
            hip_points[suffix],
            parent="spine",
            connected=False,
            rigify_type="basic.super_copy"
        )

    # ---------------------------------------------------------
    # BRAS ET JAMBES
    # ---------------------------------------------------------

    for side, suffix in (
        ("gauche", "L"),
        ("droite", "R")
    ):

        shoulder = shoulder_points[suffix]
        elbow = get_point(results, "Coude", side)
        wrist = get_point(results, "Poignet", side)

        hip = hip_points[suffix]
        knee = get_point(results, "Genou", side)
        ankle = get_point(results, "Cheville", side)

        # Départ de la clavicule sur le thorax.
        shoulder_anchor = Vector((
            shoulder.x * 0.09,
            shoulder_center_y,
            shoulder.z + height * 0.01
        ))

        # La main se termine à la base des doigts.
        hand_base = find_hand_base(
            vertices,
            shoulder,
            wrist,
            height
        )

        # Le pied est séparé en deux os : foot et toe.
        toe_tip = find_toe_tip(
            vertices,
            ankle,
            cache["min_z"],
            height
        )

        foot_middle = ankle.lerp(toe_tip, 0.55)

        # --------------------- BRAS ---------------------------

        add_bone(
            specs,
            "shoulder." + suffix,
            shoulder_anchor,
            shoulder,
            parent="spine.003",
            connected=False,
            rigify_type="basic.super_copy"
        )

        add_bone(
            specs,
            "upper_arm." + suffix,
            shoulder,
            elbow,
            parent="shoulder." + suffix,
            connected=False,
            rigify_type="limbs.arm",
            parameters={
                "segments": 2,
                "rotation_axis": "automatic",
                "ik_local_location": False,
                "limb_uniform_scale": False,
                "make_extra_ik_control": False,
                "make_extra_control": False,
                "make_extra_deform": False,
                "make_ik_wrist_pivot": False
            }
        )

        add_bone(
            specs,
            "forearm." + suffix,
            elbow,
            wrist,
            parent="upper_arm." + suffix,
            connected=True
        )

        add_bone(
            specs,
            "hand." + suffix,
            wrist,
            hand_base,
            parent="forearm." + suffix,
            connected=True
        )

        # --------------------- JAMBES ------------------------

        add_bone(
            specs,
            "thigh." + suffix,
            hip,
            knee,
            parent="spine",
            connected=False,
            rigify_type="limbs.leg",
            parameters={
                "segments": 2,
                "rotation_axis": "automatic",
                "ik_local_location": False,
                "limb_uniform_scale": False,
                "make_extra_ik_control": False,
                "make_extra_control": False,
                "make_extra_deform": False,
                "extra_ik_toe": True,
                "extra_toe_roll": False,
                "roll_alignment": "automatic",
                "foot_pivot_type": "ANKLE_TOE",
                "front_paw_heel_influence": 0.8
            }
        )

        add_bone(
            specs,
            "shin." + suffix,
            knee,
            ankle,
            parent="thigh." + suffix,
            connected=True
        )

        add_bone(
            specs,
            "foot." + suffix,
            ankle,
            foot_middle,
            parent="shin." + suffix,
            connected=True
        )

        add_bone(
            specs,
            "toe." + suffix,
            foot_middle,
            toe_tip,
            parent="foot." + suffix,
            connected=True
        )

    return specs


def remove_previous_skeleton(root):
    """Supprime uniquement l'armature créée par AutoRig Studio."""

    previous_name = root.get(
        "autorigstudio_generated_armature"
    )

    if not previous_name:
        return

    previous = bpy.data.objects.get(previous_name)

    if previous is None:
        return

    if not previous.get("autorigstudio_generated", False):
        return

    armature_data = previous.data

    bpy.data.objects.remove(
        previous,
        do_unlink=True
    )

    if armature_data and armature_data.users == 0:
        bpy.data.armatures.remove(armature_data)


def apply_rigify_types(armature_obj, specs):
    """Attribue les véritables types de sous-rigs Rigify."""

    for spec in specs:

        rigify_type = spec["rigify_type"]

        if not rigify_type:
            continue

        pose_bone = armature_obj.pose.bones[spec["name"]]

        if not hasattr(pose_bone, "rigify_type"):
            raise RuntimeError(
                "Rigify doit être activé pour attribuer les types."
            )

        pose_bone.rigify_type = rigify_type

    bpy.context.view_layer.update()

    # Paramètres relevés sur le métarig humain de référence.
    for spec in specs:

        parameters = spec["parameters"]

        if not parameters:
            continue

        pose_bone = armature_obj.pose.bones[spec["name"]]
        rigify_parameters = pose_bone.rigify_parameters

        for name, value in parameters.items():
            if hasattr(rigify_parameters, name):
                setattr(rigify_parameters, name, value)


def create_armature(context, root, specs):
    """Crée l'armature et sa hiérarchie."""

    if context.object and context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")

    remove_previous_skeleton(root)

    armature_data = bpy.data.armatures.new("AutoRig_Skeleton")

    armature_obj = bpy.data.objects.new(
        "AutoRig_Skeleton",
        armature_data
    )

    collection = (
        root.users_collection[0]
        if root.users_collection
        else context.collection
    )

    collection.objects.link(armature_obj)

    armature_obj.parent = root
    armature_obj.matrix_parent_inverse = Matrix.Identity(4)
    armature_obj.matrix_world = Matrix.Identity(4)

    armature_obj.show_in_front = True
    armature_data.display_type = "OCTAHEDRAL"

    armature_obj["autorigstudio_generated"] = True
    armature_obj["autorigstudio_root"] = root.name

    try:
        for obj in context.selected_objects:
            obj.select_set(False)

        armature_obj.select_set(True)
        context.view_layer.objects.active = armature_obj

        bpy.ops.object.mode_set(mode="EDIT")

        edit_bones = {}

        for spec in specs:

            bone = armature_data.edit_bones.new(spec["name"])

            bone.head = spec["head"]
            bone.tail = spec["tail"]
            bone.use_deform = True

            edit_bones[spec["name"]] = bone

        for spec in specs:

            bone = edit_bones[spec["name"]]
            parent_name = spec["parent"]

            if parent_name:
                bone.parent = edit_bones[parent_name]

                if spec["connected"]:
                    bone.use_connect = True

        bpy.ops.object.mode_set(mode="OBJECT")

        apply_rigify_types(armature_obj, specs)

    except Exception:
        if armature_obj.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")

        data = armature_obj.data

        bpy.data.objects.remove(
            armature_obj,
            do_unlink=True
        )

        if data.users == 0:
            bpy.data.armatures.remove(data)

        raise

    root["autorigstudio_generated_armature"] = armature_obj.name
    root["autorigstudio_skeleton_created"] = True

    return armature_obj


class AUTORIGSTUDIO_OT_GenerateSkeleton(bpy.types.Operator):
    bl_idname = "autorigstudio.generate_skeleton"
    bl_label = "Générer le squelette"
    bl_description = (
        "Construit les os Rigify à partir des repères anatomiques"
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

            # Récupération des coordonnées existantes.
            results = calculate_character_geometry(
                root,
                depsgraph
            )

            # Cache géométrique utilisé uniquement pour
            # les profondeurs de colonne et les extrémités.
            cache = build_mesh_cache(
                root,
                depsgraph
            )

            specs = build_bone_specs(
                root,
                results,
                cache
            )

            armature_obj = create_armature(
                context,
                root,
                specs
            )

        except Exception as error:
            self.report(
                {"ERROR"},
                "Génération impossible : " + str(error)
            )
            return {"CANCELLED"}

        self.report(
            {"INFO"},
            "{} os principaux créés dans {}".format(
                len(specs),
                armature_obj.name
            )
        )

        return {"FINISHED"}


def register():
    bpy.utils.register_class(AUTORIGSTUDIO_OT_GenerateSkeleton)


def unregister():
    try:
        bpy.utils.unregister_class(AUTORIGSTUDIO_OT_GenerateSkeleton)
    except RuntimeError:
        pass
