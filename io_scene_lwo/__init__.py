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

# The text in Blender's property annotations isn't Python code:
# flake8: noqa: F722,F821

import os
import traceback

import bpy
from bpy_extras.io_utils import ImportHelper, poll_file_object_drop
from bpy.types import Operator, OperatorFileListElement
from bpy.props import BoolProperty, CollectionProperty, StringProperty

from .lwoObject import lwoObject, lwoUnsupportedFileException
from .construct_mesh import build_objects

bl_info = {
    "name": "BlenderLight: LightWave Object Importer",
    "author": "Kenneth Peters, Dave Keeshan, Ken Nign (Ken9), Gert De Roost",
    "version": (2, 1, 0),
    "blender": (5, 2, 0),
    "location": "File > Import > LightWave Object (.lwo)",
    "description": "Imports LWOB, LWO2, and LWO3 geometry, materials, maps, and Skelegons",
    "warning": "",
    "category": "Import-Export",
}


def _prompt_for_images(message):
    bpy.ops.wm.messagebox("INVOKE_DEFAULT", message=message, ob=True)


def _list_names(paths):
    """Return the first names as text, a message has no room for all of them."""
    names = [path.replace("\\", "/").rsplit("/", 1)[-1] for path in paths]
    text = ", ".join(names[:3])
    if len(names) > 3:
        text += f" and {len(names) - 3} more"
    return text


def _build(lwo, ch):
    """Build the objects, and return how many of them are hidden."""
    lwo.validate_lwo()
    build_objects(lwo, ch)
    return sum(layer.hidden for layer in lwo.layers)


def _report(operator, warnings, hidden):
    """Tell the user what an import that finished left out or doesn't show."""
    messages = list(warnings)
    if hidden:
        layers = "layer is" if hidden == 1 else "layers are"
        messages.append(
            f"{hidden} background {layers} hidden, see the option Load Hidden Layers"
        )
    if messages:
        operator.report({"WARNING"} if warnings else {"INFO"}, ". ".join(messages))


def _show_error(message):
    def draw(menu, context):  # gui: no cover
        menu.layout.label(text=message)

    if not bpy.app.background:  # gui: no cover
        bpy.context.window_manager.popup_menu(draw, title="Import LWO", icon="ERROR")


def _finish_without_images():
    """Build the pending import, leaving out any images that were not found."""
    lwo = bpy.types.Scene.lwo
    if lwo is None:
        return

    bpy.types.Scene.lwo = None
    try:
        missing = lwo.resolve_clips()
        _build(lwo, bpy.types.Scene.ch)
    except Exception as err:
        # An operator that is cancelled can't report anything.
        traceback.print_exc()
        _show_error(f"Import failed: {err}")
        return
    print(f"WARNING: Images not found: {_list_names(missing)}")

    # Blender does not add an undo step when an operator is cancelled.
    bpy.ops.ed.undo_push(message="Import LWO")


class _choices:
    __slots__ = (
        "add_subd_mod",
        "load_hidden",
        "skel_to_arm",
        "use_existing_materials",
        "search_paths",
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

        if self.directory not in ch.search_paths:
            ch.search_paths.append(self.directory)
        ch.recursive = self.recursive
        bpy.types.Scene.lwo = None
        try:
            missing = lwo.resolve_clips()
            if missing and not self.cancel_search:
                # Keep the import pending so that another folder can be searched.
                bpy.types.Scene.lwo = lwo
                _prompt_for_images(f"Images not found: {_list_names(missing)}")
                return {"FINISHED"}
            hidden = _build(lwo, ch)
        except Exception as err:
            traceback.print_exc()
            self.report({"ERROR"}, f"Import failed: {err}")
            return {"CANCELLED"}

        warnings = [f"Images not found: {_list_names(missing)}"] if missing else []
        _report(self, warnings, hidden)
        return {"FINISHED"}


class IMPORT_OT_lwo(Operator, ImportHelper):
    """Import LWO Operator"""

    bl_idname = "import_scene.lwo"
    bl_label = "Import LWO"
    bl_description = "Import LightWave Object files"
    bl_options = {"REGISTER", "UNDO"}
    # Blender sets these to all of the files that are chosen or dropped.
    directory: StringProperty(subtype="DIR_PATH", options={"HIDDEN", "SKIP_SAVE"})
    files: CollectionProperty(
        type=OperatorFileListElement, options={"HIDDEN", "SKIP_SAVE"}
    )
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
        description="Load object layers that have been marked as hidden, and show "
        "the background layers of LightWave 5 objects",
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
        # Only asks for the options if the file was dropped into Blender.
        return self.invoke_popup(context)

    def execute(self, context):
        ch = bpy.types.Scene.ch
        ch.add_subd_mod = self.ADD_SUBD_MOD
        ch.load_hidden = self.LOAD_HIDDEN
        ch.skel_to_arm = self.SKEL_TO_ARM
        ch.use_existing_materials = self.USE_EXISTING_MATERIALS

        # LightWave stores the path that an image had on the author's computer. If
        # it can't be found, ask for a folder until every image is found or the
        # prompt is cancelled, which imports the object without those images. Don't
        # ask when a script runs this, or for each of a number of files.
        paths = self.get_paths()
        can_prompt = self.options.is_invoke and len(paths) == 1
        errors = {}
        all_missing = []
        hidden = 0
        for path in paths:
            ch.images = {}
            lwo = lwoObject(path)
            try:
                lwo.read(ch)
                missing = lwo.resolve_clips()
                if missing and can_prompt:
                    bpy.types.Scene.lwo = lwo
                    _prompt_for_images(f"Images not found: {_list_names(missing)}")
                    return {"FINISHED"}
                hidden += _build(lwo, ch)
                all_missing += missing
            except lwoUnsupportedFileException as err:
                errors[path] = str(err)
            except Exception as err:
                traceback.print_exc()
                errors[path] = f"Import failed: {err}"

        if len(errors) == len(paths):
            if len(paths) == 1:
                self.report({"ERROR"}, errors[paths[0]])
            else:
                self.report({"ERROR"}, f"Files not imported: {_list_names(errors)}")
            return {"CANCELLED"}

        warnings = []
        if errors:
            for path, message in errors.items():
                print(f"WARNING: {path}: {message}")
            warnings.append(f"Files not imported: {_list_names(errors)}")
        if all_missing:
            warnings.append(f"Images not found: {_list_names(all_missing)}")
        _report(self, warnings, hidden)
        return {"FINISHED"}

    def get_paths(self):
        """Return the paths of the files that are chosen."""
        names = [file.name for file in self.files if file.name]
        if not names:
            return [self.filepath]
        folder = self.directory or os.path.dirname(self.filepath)
        return [os.path.join(folder, name) for name in names]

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
