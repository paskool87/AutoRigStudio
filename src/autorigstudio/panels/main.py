
import bpy

from ..operators.placement import AUTORIGSTUDIO_OT_PreparePlacement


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


def register():
    bpy.utils.register_class(AUTORIGSTUDIO_PT_Main)


def unregister():
    try:
        bpy.utils.unregister_class(AUTORIGSTUDIO_PT_Main)
    except RuntimeError:
        pass
