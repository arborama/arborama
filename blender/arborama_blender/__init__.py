# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Tim Welch
"""Arborama scene importer for Blender: File > Import > Arborama scene (manifest.json)."""

bl_info = {
    "name": "Arborama scene",
    "author": "Tim Welch",
    "version": (0, 1, 1),
    "blender": (4, 2, 0),
    "location": "File > Import > Arborama scene (manifest.json)",
    "description": "Terrain, buildings and every tree of an Arborama scene, with evidence labels",
    "category": "Import-Export",
}

try:
    import bpy
    from bpy.props import StringProperty
    from bpy_extras.io_utils import ImportHelper
except ImportError:  # imported outside Blender (tests)
    bpy = None

if bpy is not None:
    class ARBORAMA_OT_import(bpy.types.Operator, ImportHelper):
        bl_idname = "import_scene.arborama"
        bl_label = "Import Arborama scene"
        filename_ext = ".json"
        filter_glob: StringProperty(default="manifest.json", options={"HIDDEN"})

        def execute(self, context):
            from . import scene
            scene.build(self.filepath, {})
            return {"FINISHED"}

    def _menu(self, context):
        self.layout.operator(ARBORAMA_OT_import.bl_idname, text="Arborama scene (manifest.json)")

    def register():
        bpy.utils.register_class(ARBORAMA_OT_import)
        bpy.types.TOPBAR_MT_file_import.append(_menu)

    def unregister():
        bpy.types.TOPBAR_MT_file_import.remove(_menu)
        bpy.utils.unregister_class(ARBORAMA_OT_import)
