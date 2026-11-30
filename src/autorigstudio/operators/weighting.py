
import bpy
from mathutils import Vector


def get_character_and_armature(context):
    obj = context.active_object

    while obj is not None:
        if obj.type == "EMPTY" and obj.get(
            "autorigstudio_generated_armature"
        ):
            root = obj
            armature = bpy.data.objects.get(
                root.get("autorigstudio_generated_armature")
            )

            if (
                armature
                and armature.type == "ARMATURE"
                and armature.get("autorigstudio_generated", False)
            ):
                return root, armature

            return root, None

        obj = obj.parent

    return None, None


def remove_armature_modifiers(mesh):
    for modifier in list(mesh.modifiers):
        if modifier.type == "ARMATURE":
            mesh.modifiers.remove(modifier)


def remove_bone_groups(mesh, bone_names):
    for group in list(mesh.vertex_groups):
        if group.name in bone_names:
            mesh.vertex_groups.remove(group)


def count_weighted_vertices(mesh, bone_names):
    indices = {
        group.index
        for group in mesh.vertex_groups
        if group.name in bone_names
    }

    return sum(
        1
        for vertex in mesh.data.vertices
        if any(
            assignment.group in indices
            and assignment.weight > 0
            for assignment in vertex.groups
        )
    )


def project_on_segment(point, start, end):
    segment = end - start
    length_squared = segment.length_squared

    if length_squared < 1e-12:
        return (point - start).length, 0.0

    factor = max(
        0.0,
        min(
            1.0,
            (point - start).dot(segment) / length_squared
        )
    )

    closest = start + factor * segment

    return (point - closest).length, factor


def smoothstep(value):
    value = max(0.0, min(1.0, value))
    return value * value * (3.0 - 2.0 * value)


def get_connected_parent(bone):
    parent = bone.parent

    if parent is None:
        return None

    if bone.use_connect:
        return parent

    return None


def get_connected_children(bone):
    return [
        child
        for child in bone.children
        if child.use_connect and child.use_deform
    ]


def find_best_child(point, children):
    if not children:
        return None

    return min(
        children,
        key=lambda child: project_on_segment(
            point,
            child.head_local,
            child.tail_local
        )[0]
    )


def get_anatomical_weights(point, bone_segments):
    """
    Affecte le sommet à l'os le plus proche.
    Ne mélange que les os directement connectés
    au niveau de leurs articulations.
    """

    nearest = None
    nearest_distance = float("inf")
    nearest_factor = 0.5

    for bone, head, tail in bone_segments:
        distance, factor = project_on_segment(
            point, head, tail
        )

        if distance < nearest_distance:
            nearest_distance = distance
            nearest = bone
            nearest_factor = factor

    if nearest is None:
        return {}

    weights = {nearest.name: 1.0}

    transition = 0.18
    factor = nearest_factor

    # Transition vers l'os parent à la naissance de l'os.
    if factor < transition:
        parent = get_connected_parent(nearest)

        if parent is not None:
            blend = 1.0 - smoothstep(
                factor / transition
            )

            weights = {
                nearest.name: 1.0 - blend,
                parent.name: blend
            }

    # Transition vers l'os enfant à l'extrémité de l'os.
    elif factor > 1.0 - transition:
        children = get_connected_children(nearest)
        child = find_best_child(point, children)

        if child is not None:
            blend = smoothstep(
                (factor - (1.0 - transition)) / transition
            )

            weights = {
                nearest.name: 1.0 - blend,
                child.name: blend
            }

    return {
        name: weight
        for name, weight in weights.items()
        if weight > 0.0001
    }


def fallback_weights(mesh, root, armature):
    """Pondération anatomique de secours."""

    bones = [
        bone
        for bone in armature.data.bones
        if bone.use_deform
    ]

    if not bones:
        raise RuntimeError(
            "Aucun os déformant disponible."
        )

    bone_names = {bone.name for bone in bones}

    # Conservation de la position du mesh dans la scène.
    world_matrix = mesh.matrix_world.copy()
    mesh.parent = root
    mesh.matrix_world = world_matrix

    remove_armature_modifiers(mesh)
    remove_bone_groups(mesh, bone_names)

    armature_inverse = armature.matrix_world.inverted()
    to_armature = armature_inverse @ mesh.matrix_world

    bone_segments = [
        (
            bone,
            bone.head_local.copy(),
            bone.tail_local.copy()
        )
        for bone in bones
    ]

    groups = {
        bone.name: mesh.vertex_groups.new(name=bone.name)
        for bone in bones
    }

    assignments = {
        bone.name: []
        for bone in bones
    }

    for vertex in mesh.data.vertices:
        point = to_armature @ vertex.co

        weights = get_anatomical_weights(
            point,
            bone_segments
        )

        for bone_name, weight in weights.items():
            assignments[bone_name].append(
                (vertex.index, weight)
            )

    # Création des poids par groupe.
    for bone_name, values in assignments.items():
        group = groups[bone_name]

        for vertex_index, weight in values:
            group.add(
                [vertex_index],
                weight,
                "REPLACE"
            )

    modifier = mesh.modifiers.new(
        name="AutoRig Armature",
        type="ARMATURE"
    )
    modifier.object = armature
    modifier.use_vertex_groups = True

    weighted = count_weighted_vertices(
        mesh,
        bone_names
    )

    if weighted != len(mesh.data.vertices):
        raise RuntimeError(
            f"Pondération incomplète : "
            f"{weighted}/{len(mesh.data.vertices)} sommets."
        )

    return weighted


class AUTORIGSTUDIO_OT_ApplyWeights(bpy.types.Operator):

    bl_idname = "autorigstudio.apply_weights"
    bl_label = "Appliquer les transformations et les poids"

    bl_description = (
        "Applique les transformations et crée les poids "
        "avec une pondération anatomique"
    )

    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        root, armature = get_character_and_armature(context)

        return (
            root is not None
            and armature is not None
            and root.get("autorigstudio_skeleton_created", False)
        )

    def execute(self, context):

        root, armature = get_character_and_armature(context)

        if root is None or armature is None:
            self.report(
                {"ERROR"},
                "Personnage ou armature introuvable."
            )
            return {"CANCELLED"}

        if context.object and context.object.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")

        meshes = [
            obj
            for obj in root.children_recursive
            if obj.type == "MESH"
        ]

        if not meshes:
            self.report(
                {"ERROR"},
                "Aucun mesh trouvé dans le personnage."
            )
            return {"CANCELLED"}

        bone_names = {
            bone.name
            for bone in armature.data.bones
        }

        view_layer = context.view_layer

        successful = []
        failed = []

        for mesh in meshes:

            original_world = mesh.matrix_world.copy()

            try:
                # Application des rotations et de l'échelle.
                bpy.ops.object.select_all(action="DESELECT")
                mesh.select_set(True)
                view_layer.objects.active = mesh

                bpy.ops.object.transform_apply(
                    location=False,
                    rotation=True,
                    scale=True
                )

                # Nettoyage des anciens liens.
                remove_armature_modifiers(mesh)
                remove_bone_groups(mesh, bone_names)

                # Tentative avec Bone Heat.
                bpy.ops.object.select_all(action="DESELECT")
                mesh.select_set(True)
                armature.select_set(True)
                view_layer.objects.active = armature

                bpy.ops.object.parent_set(
                    type="ARMATURE_AUTO"
                )

                # Suppression des modificateurs sans cible.
                for modifier in list(mesh.modifiers):
                    if (
                        modifier.type == "ARMATURE"
                        and modifier.object is None
                    ):
                        mesh.modifiers.remove(modifier)

                weighted = count_weighted_vertices(
                    mesh,
                    bone_names
                )

                method = "Bone Heat"

                # Reprise complète avec la méthode anatomique
                # si Bone Heat est incomplet.
                if weighted < len(mesh.data.vertices):

                    print(
                        f"AutoRig Studio : {mesh.name} : "
                        "Bone Heat incomplet, "
                        "pondération anatomique."
                    )

                    weighted = fallback_weights(
                        mesh,
                        root,
                        armature
                    )

                    method = "anatomique"

                valid_modifier = any(
                    modifier.type == "ARMATURE"
                    and modifier.object == armature
                    for modifier in mesh.modifiers
                )

                if not valid_modifier:
                    raise RuntimeError(
                        "Modificateur Armature introuvable."
                    )

                successful.append(
                    (
                        mesh.name,
                        weighted,
                        len(mesh.data.vertices),
                        method
                    )
                )

            except Exception as error:

                remove_armature_modifiers(mesh)
                remove_bone_groups(mesh, bone_names)

                mesh.parent = root
                mesh.matrix_world = original_world

                failed.append(
                    f"{mesh.name} : {error}"
                )

        root["autorigstudio_weighted_meshes"] = len(successful)
        root["autorigstudio_total_meshes"] = len(meshes)
        root["autorigstudio_weights_applied"] = (
            len(successful) == len(meshes)
        )

        bpy.ops.object.select_all(action="DESELECT")
        root.select_set(True)
        armature.select_set(True)
        view_layer.objects.active = armature

        for name, weighted, total, method in successful:
            print(
                f"AutoRig Studio : {name} : "
                f"{weighted}/{total} sommets pondérés "
                f"({method})."
            )

        for message in failed:
            print(
                f"AutoRig Studio ERREUR : {message}"
            )

        if failed:
            self.report(
                {"WARNING"},
                f"{len(successful)}/{len(meshes)} meshes traités. "
                "Voir la console."
            )
        else:
            self.report(
                {"INFO"},
                f"{len(successful)} meshes pondérés."
            )

        return {"FINISHED"}


def register():
    bpy.utils.register_class(
        AUTORIGSTUDIO_OT_ApplyWeights
    )


def unregister():
    bpy.utils.unregister_class(
        AUTORIGSTUDIO_OT_ApplyWeights
    )
