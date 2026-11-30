
import bpy

from mathutils import Vector
from mathutils.bvhtree import BVHTree


# Tolérance utilisée pour éviter de détecter deux fois
# exactement la même intersection.
RAY_EPSILON = 0.00001

# Nombre maximal d'intersections recherchées par mesh et par repère.
MAX_INTERSECTIONS = 100


def get_character_meshes(root):
    """Retourne tous les meshes descendants de la racine."""

    if root is None:
        raise ValueError("Aucun personnage sélectionné.")

    meshes = [
        obj for obj in root.children_recursive
        if obj.type == "MESH"
    ]

    if not meshes:
        raise ValueError("Le personnage ne contient aucun mesh.")

    return meshes


def build_mesh_bvh(obj, depsgraph):
    """
    Construit un BVH à partir du mesh évalué.

    Les sommets sont transformés en coordonnées monde.
    Les modificateurs Blender sont pris en compte.
    """

    evaluated_obj = obj.evaluated_get(depsgraph)
    mesh = evaluated_obj.to_mesh()

    if mesh is None:
        return None

    try:
        if not mesh.vertices or not mesh.polygons:
            return None

        matrix_world = evaluated_obj.matrix_world

        vertices = [
            matrix_world @ vertex.co
            for vertex in mesh.vertices
        ]

        polygons = [
            list(poly.vertices)
            for poly in mesh.polygons
        ]

        return BVHTree.FromPolygons(
            vertices,
            polygons,
            all_triangles=False
        )

    finally:
        evaluated_obj.to_mesh_clear()


def collect_mesh_intersections(
    bvh,
    obj_name,
    x,
    z,
    start_y,
    max_distance,
    ray_epsilon=RAY_EPSILON
):
    """Récupère toutes les intersections d'un rayon avec un mesh."""

    if bvh is None:
        return []

    direction = Vector((0.0, 1.0, 0.0))

    origin = Vector((
        x,
        start_y,
        z
    ))

    intersections = []

    for _ in range(MAX_INTERSECTIONS):

        location, normal, face_index, distance = bvh.ray_cast(
            origin,
            direction,
            max_distance
        )

        if location is None:
            break

        intersections.append({
            "position": (
                float(location.x),
                float(location.y),
                float(location.z)
            ),
            "normal": (
                float(normal.x),
                float(normal.y),
                float(normal.z)
            ),
            "objet": obj_name,
            "face_index": int(face_index)
        })

        # On avance légèrement pour rechercher la face suivante.
        origin = location + direction * ray_epsilon

        if origin.y > start_y + max_distance:
            break

    return intersections


def merge_intersections(intersections, tolerance=None):
    """
    Fusionne les intersections quasiment identiques provenant
    de meshes superposés.
    """

    if tolerance is None:
        tolerance = RAY_EPSILON * 5

    intersections.sort(
        key=lambda item: item["position"][1]
    )

    merged = []

    for hit in intersections:
        y = hit["position"][1]

        if (
            merged
            and abs(y - merged[-1]["position"][1]) <= tolerance
        ):
            if hit["objet"] not in merged[-1]["objets"]:
                merged[-1]["objets"].append(hit["objet"])

        else:
            merged.append({
                "position": hit["position"],
                "normale": hit["normal"],
                "objets": [hit["objet"]]
            })

    return merged


def analyze_one_position(
    x,
    z,
    mesh_data,
    min_y,
    max_y
):
    """
    Analyse une position X/Z.

    Le rayon traverse le personnage de l'avant vers l'arrière,
    suivant l'axe Y positif.
    """

    margin = max(
        (max_y - min_y) * 0.02,
        0.01
    )

    start_y = min_y - margin

    max_distance = (
        max_y - min_y + margin * 2
    )

    all_intersections = []

    for mesh_info in mesh_data:

        bvh = mesh_info["bvh"]

        hits = collect_mesh_intersections(
            bvh=bvh,
            obj_name=mesh_info["name"],
            x=x,
            z=z,
            start_y=start_y,
            max_distance=max_distance
        )

        all_intersections.extend(hits)

    intersections = merge_intersections(
        all_intersections
    )

    result = {
        "x": float(x),
        "z": float(z),
        "etat": "AUCUNE_INTERSECTION",
        "avant": None,
        "arriere": None,
        "centre": None,
        "intersections": intersections
    }

    if len(intersections) == 1:
        result["etat"] = "UNE_INTERSECTION"

        result["avant"] = intersections[0]["position"]

        return result

    if len(intersections) >= 2:

        front_position = intersections[0]["position"]
        back_position = intersections[-1]["position"]

        center_y = (
            front_position[1] + back_position[1]
        ) / 2

        result["etat"] = "OK"

        result["avant"] = front_position
        result["arriere"] = back_position

        result["centre"] = (
            float(x),
            float(center_y),
            float(z)
        )

    return result


def calculate_character_geometry(
    root,
    depsgraph=None
):
    """
    Analyse tous les repères enregistrés sur le personnage.

    Les positions sont récupérées depuis :
        root["autorigstudio_landmarks"]

    Les repères latéraux sont calculés séparément :

        +X = gauche anatomique
        -X = droite anatomique

    Les repères Menton et Pelvis restent centraux.

    Retourne un dictionnaire de coordonnées 3D.
    """

    if root is None:
        raise ValueError("Aucune racine de personnage.")

    landmarks = root.get("autorigstudio_landmarks")

    if not landmarks:
        raise ValueError(
            "Aucun repère enregistré sur ce personnage."
        )

    meshes = get_character_meshes(root)

    if depsgraph is None:
        depsgraph = bpy.context.evaluated_depsgraph_get()

    mesh_data = []
    min_y = float("inf")
    max_y = float("-inf")

    # Construction des BVH et récupération des limites globales.
    for obj in meshes:

        evaluated_obj = obj.evaluated_get(depsgraph)
        mesh = evaluated_obj.to_mesh()

        if mesh is None:
            continue

        try:
            if not mesh.vertices or not mesh.polygons:
                continue

            matrix_world = evaluated_obj.matrix_world

            world_vertices = [
                matrix_world @ vertex.co
                for vertex in mesh.vertices
            ]

            object_min_y = min(v.y for v in world_vertices)
            object_max_y = max(v.y for v in world_vertices)

            bvh = BVHTree.FromPolygons(
                world_vertices,
                [
                    list(poly.vertices)
                    for poly in mesh.polygons
                ],
                all_triangles=False
            )

            if bvh is None:
                continue

            mesh_data.append({
                "name": obj.name,
                "bvh": bvh
            })

            min_y = min(min_y, object_min_y)
            max_y = max(max_y, object_max_y)

        finally:
            evaluated_obj.to_mesh_clear()

    if not mesh_data:
        raise ValueError(
            "Impossible de construire les données géométriques."
        )

    results = {}

    # Les repères centraux et latéraux sont traités séparément.
    for name in landmarks.keys():

        coordinates = landmarks[name]

        try:
            x = float(coordinates[0])
            z = float(coordinates[1])

        except (TypeError, ValueError, IndexError):
            results[name] = {
                "etat": "COORDONNEES_INVALIDES"
            }
            continue

        if name in {"Menton", "Pelvis"}:

            results[name] = {
                "centre": analyze_one_position(
                    x,
                    z,
                    mesh_data,
                    min_y,
                    max_y
                )
            }

        else:

            results[name] = {
                "gauche": analyze_one_position(
                    abs(x),
                    z,
                    mesh_data,
                    min_y,
                    max_y
                ),

                "droite": analyze_one_position(
                    -abs(x),
                    z,
                    mesh_data,
                    min_y,
                    max_y
                )
            }

    return results
