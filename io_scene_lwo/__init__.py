# ##### BEGIN GPL LICENSE BLOCK #####
#
#  This program is free software; you can redistribute it and/or
#  modify it under the terms of the GNU General Public License
#  as published by the Free Software Foundation; either version 2
#  of the License, or (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with this program; if not, write to the Free Software Foundation,
#  Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301, USA.
#
# ##### END GPL LICENSE BLOCK #####

# Copyright (C) 2010 Ken Nign
# Copyright (C) 2026 Kenneth Peters

import bpy
from bpy_extras.io_utils import ImportHelper, poll_file_object_drop
from bpy.types import Operator
from bpy.props import StringProperty, BoolProperty

from .lwoObject import lwoObject, lwoNoImageFoundException, lwoUnsupportedFileException
from .construct_mesh import build_objects

bl_info = {
    "name": "BlenderLight: LightWave Object Importer",
    "author": "Kenneth Peters, Dave Keeshan, Ken Nign (Ken9), Gert De Roost",
    "version": (2, 0, 0),
    "blender": (5, 2, 0),
    "location": "File > Import > LightWave Object (.lwo)",
    "description": "Imports LWOB, LWO2, and LWO3 geometry, materials, maps, and Skelegons",
    "warning": "",
    "category": "Import-Export",
}


def _prompt_for_images(message):
    bpy.ops.wm.messagebox("INVOKE_DEFAULT", message=message, ob=True)


def _finish_without_images():
    """Build the pending import, leaving out any images that were not found."""
    lwo = bpy.types.Scene.lwo
    if lwo is None:
        return

    ch = bpy.types.Scene.ch
    ch.cancel_search = True
    try:
        lwo.resolve_clips()
        lwo.validate_lwo()
        build_objects(lwo, ch)
    finally:
        ch.cancel_search = False
        bpy.types.Scene.lwo = None

    # Blender does not add an undo step when an operator is cancelled.
    bpy.ops.ed.undo_push(message="Import LWO")


class _choices:
    __slots__ = (
        "add_subd_mod",
        "load_hidden",
        "skel_to_arm",
        "use_existing_materials",
        "search_paths",
        "cancel_search",
        "images",
        "recursive",
    )

    def __init__(
        self,
        ADD_SUBD_MOD=True,
        LOAD_HIDDEN=False,
        SKEL_TO_ARM=True,
        USE_EXISTING_MATERIALS=False,
    ):
        self.add_subd_mod = ADD_SUBD_MOD
        self.load_hidden = LOAD_HIDDEN
        self.skel_to_arm = SKEL_TO_ARM
        self.use_existing_materials = USE_EXISTING_MATERIALS
        self.search_paths = []
        self.cancel_search = False
        self.images = {}
        self.recursive = True


class WM_OT_messagebox(Operator):
    bl_idname = "wm.messagebox"
    bl_label = ""

    message: bpy.props.StringProperty(
        name="message",
        description="message",
        default="",
    )
    ob: bpy.props.BoolProperty(
        name="ob",
        description="ob",
        default=False,
    )

    def invoke(self, context, event):  # gui: no cover
        return context.window_manager.invoke_props_dialog(self, width=400)

    def execute(self, context):  # gui: no cover
        self.report({"INFO"}, self.message)
        if self.ob:
            bpy.ops.wm.lwo_open_browser("INVOKE_DEFAULT")
        return {"FINISHED"}

    def cancel(self, context):  # gui: no cover
        if self.ob:
            _finish_without_images()

    def draw(self, context):  # gui: no cover
        self.layout.label(text=self.message)
        self.layout.label(text="")


class WM_OT_lwo_file_browser(Operator):
    bl_idname = "wm.lwo_open_browser"
    bl_label = "Select Image Search Path"
    bl_options = {"REGISTER", "UNDO"}

    directory: StringProperty(subtype="DIR_PATH")
    recursive: BoolProperty(
        name="Recursive Search",
        description="Uncheck to disable recursive search",
        default=True,
    )
    cancel_search: BoolProperty(
        name="Cancel Search",
        description="If no further images are to be found",
        default=False,
        options={"SKIP_SAVE"},
    )

    def invoke(self, context, event):  # gui: no cover
        wm = context.window_manager
        wm.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def cancel(self, context):  # gui: no cover
        _finish_without_images()

    def execute(self, context):
        lwo = bpy.types.Scene.lwo
        ch = bpy.types.Scene.ch
        if lwo is None:
            self.report({"ERROR"}, "No pending LightWave import")
            return {"CANCELLED"}

        ch.search_paths.append(self.directory)
        ch.cancel_search = self.cancel_search
        ch.recursive = self.recursive
        try:
            lwo.resolve_clips()
            lwo.validate_lwo()
            build_objects(lwo, ch)
        except lwoNoImageFoundException as err:
            # Keep the import pending so that another folder can be searched.
            _prompt_for_images(str(err))
            return {"FINISHED"}
        except Exception as err:
            self.report({"ERROR"}, f"Browser operation failed: {err}")
            result = {"CANCELLED"}
        else:
            result = {"FINISHED"}

        bpy.types.Scene.lwo = None
        ch.cancel_search = False  # The choice applies to this import only.
        return result


class IMPORT_OT_lwo(Operator, ImportHelper):
    """Import LWO Operator"""

    bl_idname = "import_scene.lwo"
    bl_label = "Import LWO"
    bl_description = "Import a LightWave Object file"
    bl_options = {"REGISTER", "UNDO"}
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(
        default="*.lwo;*.lwo2;*.lwo3",
        options={"HIDDEN"},
    )

    ADD_SUBD_MOD: BoolProperty(
        name="Apply SubD Modifier",
        description="Apply the Subdivision Surface modifier to layers with Subpatches",
        default=True,
    )
    LOAD_HIDDEN: BoolProperty(
        name="Load Hidden Layers",
        description="Load object layers that have been marked as hidden",
        default=False,
    )
    SKEL_TO_ARM: BoolProperty(
        name="Create Armature",
        description="Create an armature from an embedded Skelegon rig",
        default=True,
    )
    USE_EXISTING_MATERIALS: BoolProperty(
        name="Use Existing Materials",
        description="Use existing materials if a material by that name already exists",
        default=False,
    )

    def invoke(self, context, event):  # gui: no cover
        wm = context.window_manager
        wm.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):

        ch = bpy.types.Scene.ch
        ch.add_subd_mod = self.ADD_SUBD_MOD
        ch.load_hidden = self.LOAD_HIDDEN
        ch.skel_to_arm = self.SKEL_TO_ARM
        ch.use_existing_materials = self.USE_EXISTING_MATERIALS
        ch.images = {}

        lwo = lwoObject(self.filepath)
        bpy.types.Scene.lwo = lwo

        try:
            lwo.read(ch)
        except lwoUnsupportedFileException as err:
            bpy.types.Scene.lwo = None
            if bpy.app.background:
                raise err
            self.report({"ERROR"}, str(err))
            return {"CANCELLED"}
        except Exception as err:
            bpy.types.Scene.lwo = None
            if bpy.app.background:
                raise
            self.report({"ERROR"}, f"Browser operation failed: {err}")
            return {"CANCELLED"}

        # Image handling in Lightwave files presents a portability challenge.
        # Lightwave images are typically stored with explicit filenames, making
        # it difficult to move projects between different systems or directories
        # without breaking image links.  This plugin addresses this issue by:
        #
        # - When an image file reference is encountered but the image is missing:
        #   A Blender file browser dialog will open, prompting the user to select
        #   a directory to search for missing images.
        #
        # - Directory Search and Multiple Prompts:
        #   If images are found in the selected directory, the import continues.
        #   If not all missing images are resolved after the first directory selection,
        #   the dialog will re-open, allowing the user to select another directory.
        #   This process repeats until either:
        #     a) All missing images are located across the selected directories.
        #     b) The user cancels the dialog.
        #
        # - Import Completion:
        #   The import process will complete even if not all images are found. In cases
        #   where images remain unresolved after directory searching or if the dialog
        #   is cancelled, the import will still finish, but without the missing image
        #   textures being loaded.
        try:
            lwo.resolve_clips()
            lwo.validate_lwo()
            build_objects(lwo, ch)
        except lwoNoImageFoundException as err:
            if bpy.app.background:
                raise err
            _prompt_for_images(str(err))  # gui: no cover
            return {"FINISHED"}
        except Exception as err:
            bpy.types.Scene.lwo = None
            if bpy.app.background:
                raise
            self.report({"ERROR"}, f"Browser operation failed: {err}")
            return {"CANCELLED"}

        bpy.types.Scene.lwo = None
        # With the data gathered, build the object(s).
        return {"FINISHED"}

    def menu_func(self, context):  # gui: no cover
        self.layout.operator(IMPORT_OT_lwo.bl_idname, text="LightWave Object (.lwo)")


class IO_FH_blenderlight_lwo(bpy.types.FileHandler):
    bl_idname = "IO_FH_blenderlight_lwo"
    bl_label = "LightWave Object"
    bl_import_operator = IMPORT_OT_lwo.bl_idname
    bl_file_extensions = ".lwo;.lwo2;.lwo3"

    @classmethod
    def poll_drop(cls, context):  # gui: no cover
        return poll_file_object_drop(context)


# Panel
class IMPORT_PT_Debug(bpy.types.Panel):
    bl_idname = "IMPORT_PT_Debug"

    # region = "UI"
    region = "WINDOW"
    # region = "TOOLS"
    space = "PROPERTIES"

    bl_label = "DEBUG"
    bl_space_type = space
    bl_region_type = region
    bl_category = "Tools"

    def draw(self, context):  # gui: no cover
        layout = self.layout

        col = layout.column(align=True)
        col.operator("import_scene.lwo", text="Import LWO")
        col.operator("wm.lwo_open_browser", text="File Browser")


classes = (
    IMPORT_OT_lwo,
    IO_FH_blenderlight_lwo,
    WM_OT_lwo_file_browser,
    WM_OT_messagebox,
)


def register():

    for cls in classes:
        bpy.utils.register_class(cls)

    bpy.types.TOPBAR_MT_file_import.append(IMPORT_OT_lwo.menu_func)

    ch = _choices()
    bpy.types.Scene.ch = ch
    bpy.types.Scene.lwo = None


def unregister():  # pragma: no cover

    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

    bpy.types.TOPBAR_MT_file_import.remove(IMPORT_OT_lwo.menu_func)

    del bpy.types.Scene.ch
    del bpy.types.Scene.lwo


if __name__ == "__main__":  # pragma: no cover
    register()
