import bpy


class AUTORIGSTUDIO_PT_Main(bpy.types.Panel):
    bl_label = "AutoRig Studio"
    bl_idname = "AUTORIGSTUDIO_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "AutoRig Studio"

    def draw(self, context):
        layout = self.layout

        layout.label(text="Préparation du personnage")
        layout.separator()

        layout.operator(
            "autorigstudio.create_character",
            text="Créer le personnage",
            icon="ARMATURE_DATA"
        )


def register():
    bpy.utils.register_class(AUTORIGSTUDIO_PT_Main)


def unregister():
    bpy.utils.unregister_class(AUTORIGSTUDIO_PT_Main)