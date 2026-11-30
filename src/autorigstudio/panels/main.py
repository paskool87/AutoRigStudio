
import bpy

from ..utils.character import (
    get_character_root,
    get_character_height,
)

from ..operators.placement import AUTORIGSTUDIO_OT_PreparePlacement
from ..operators.debug_geometry import (
    AUTORIGSTUDIO_OT_DebugGeometry,
    AUTORIGSTUDIO_OT_ClearDebugGeometry,
)
from ..operators.skeleton import AUTORIGSTUDIO_OT_GenerateSkeleton
from ..operators.weighting import AUTORIGSTUDIO_OT_ApplyWeights


class AUTORIGSTUDIO_PT_Main(bpy.types.Panel):
    bl_label = "AutoRig Studio"
    bl_idname = "AUTORIGSTUDIO_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "AutoRig Studio"

    def draw(self, context):
        layout = self.layout

        layout.label(text="Préparation du personnage")
        layout.operator(
            "autorigstudio.create_character",
            text="Créer le personnage",
            icon="ARMATURE_DATA"
        )

        root = get_character_root(context.active_object)

        dimensions = layout.box()
        dimensions.label(
            text="Dimensions du personnage",
            icon="DRIVER_DISTANCE"
        )

        if root:
            height = get_character_height(root, context)

            if height is not None:
                dimensions.label(
                    text=f"Hauteur : {height:.2f} m",
                    icon="FULLSCREEN_ENTER"
                )
                dimensions.label(
                    text="Redimensionnement : touche S",
                    icon="INFO"
                )
            else:
                dimensions.label(text="Aucun mesh détecté.")
        else:
            dimensions.label(
                text="Crée ou sélectionne un personnage.",
                icon="INFO"
            )

        layout.separator()
        layout.label(text="Placement anatomique")

        row = layout.row()
        row.enabled = AUTORIGSTUDIO_OT_PreparePlacement.poll(context)
        row.operator(
            "autorigstudio.prepare_placement",
            text="Placer les repères",
            icon="EMPTY_AXIS"
        )

        if not AUTORIGSTUDIO_OT_PreparePlacement.poll(context):
            layout.label(
                text="Sélectionne AutoRig_Character",
                icon="INFO"
            )

        layout.separator()
        layout.label(text="Contrôle géométrique (temporaire)")

        row = layout.row()
        row.enabled = AUTORIGSTUDIO_OT_DebugGeometry.poll(context)
        row.operator(
            "autorigstudio.debug_geometry",
            text="Tester les coordonnées",
            icon="MESH_DATA"
        )

        row = layout.row()
        row.enabled = AUTORIGSTUDIO_OT_ClearDebugGeometry.poll(context)
        row.operator(
            "autorigstudio.clear_debug_geometry",
            text="Effacer les résultats",
            icon="TRASH"
        )

        if not AUTORIGSTUDIO_OT_DebugGeometry.poll(context):
            layout.label(
                text="Enregistre d'abord les repères",
                icon="INFO"
            )

        layout.separator()
        layout.label(text="Construction du squelette")

        row = layout.row()
        row.enabled = AUTORIGSTUDIO_OT_GenerateSkeleton.poll(context)
        row.operator(
            "autorigstudio.generate_skeleton",
            text="Générer le squelette",
            icon="ARMATURE_DATA"
        )

        layout.separator()
        layout.label(text="Liaison du personnage")

        row = layout.row()
        row.enabled = AUTORIGSTUDIO_OT_ApplyWeights.poll(context)
        row.operator(
            "autorigstudio.apply_weights",
            text="Appliquer les transformations et les poids",
            icon="MOD_ARMATURE"
        )


def register():
    bpy.utils.register_class(AUTORIGSTUDIO_PT_Main)


def unregister():
    try:
        bpy.utils.unregister_class(AUTORIGSTUDIO_PT_Main)
    except RuntimeError:
        pass
