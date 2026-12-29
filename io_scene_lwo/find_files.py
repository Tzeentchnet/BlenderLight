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

# Copyright (C) 2019-2026 Dave Keeshan
# Copyright (C) 2026 Kenneth Peters
#
# Adapted from find_files.py in nangtani/blender-import-lwo 1.6.0.

"""Find the images that an LWO file refers to.

LightWave stores either a path below its content folder or the whole path on the
computer that saved the file. Neither usually exists on this computer.
"""

import os
import re

# How many folders above the object can be the content folder.
LEVELS = 4


def split_path(path):
    """Return the parts of a path from any system, without the drive."""
    return [part for part in re.split(r"[/\\:]", path) if part not in ("", ".")]


def _network_server(path):
    """Return the server of a network path in lower case, or None."""
    share = os.path.splitdrive(os.path.normpath(path))[0]
    if not share.startswith(("\\\\", "//")):
        return None
    return split_path(share)[0].lower() if split_path(share) else ""


def _is_too_large(folder):
    """Return whether a folder is a whole drive or the home folder."""
    return folder == os.path.expanduser("~") or os.path.dirname(folder) == folder


def guess_project_folder(folder):
    """Return the folder to search for an object's images, or None.

    Never return a whole drive or home folder, searching those takes too long.
    """
    project = path = folder
    for _ in range(LEVELS):
        path, name = os.path.split(path)
        if not name or _is_too_large(path):
            break
        # LightWave projects keep objects in folders like "Objects".
        if re.search(r"(scene|object)s?$", name, re.IGNORECASE):
            project = path
    return None if _is_too_large(project) else project


class ImageFinder:
    def __init__(self, filename, search_paths=(), recursive=True):
        self.filename = os.path.abspath(filename)
        folder = os.path.dirname(self.filename)
        # Each folder to search by name, and whether to search below it. The other
        # folders can be from an earlier import, so the object's own one comes first
        # and then the last one that was chosen.
        project = guess_project_folder(folder)
        self.search_folders = [(project or folder, project is not None)]
        self.search_folders += [(path, recursive) for path in reversed(search_paths)]

        self.folders = []
        for _ in range(LEVELS + 1):
            if folder not in self.folders:
                self.folders.append(folder)
            folder = os.path.dirname(folder)
        self.names = {}  # {folder: {name in lower case: name}}
        self.files = {}  # {search folder: {name in lower case: [path]}}

    def find(self, stored_path):
        """Return the current path of an image, or None."""
        parts = split_path(stored_path)
        if not parts:
            return None
        # LightWave leaves out the slash after the drive.
        whole = re.sub(r"^([A-Za-z]:)(?![/\\])", r"\1/", stored_path)
        if (
            os.path.isabs(whole)
            and self._is_trusted_location(whole)
            and os.path.isfile(whole)
        ):
            return os.path.normpath(whole)
        # Below a content folder near the object. Without a folder in the path the
        # name alone has to match, so then only look next to the object.
        for start in range(len(parts)):
            folders = self.folders if start < len(parts) - 1 else self.folders[:1]
            for folder in folders:
                found = self._join(folder, parts[start:])
                if found:
                    return found
        return self._search(parts)

    def _is_trusted_location(self, path):
        """Only contact a network server that the LWO file itself is on.

        Windows signs in to any server that is asked for a file, so a path in a
        downloaded LWO file must not be able to choose one.
        """
        server = _network_server(path)
        return server is None or server == _network_server(self.filename)

    def _actual_name(self, folder, name):
        """Return the name as the folder spells it, LightWave ignores case."""
        if folder not in self.names:
            try:
                names = sorted(os.listdir(folder))
            except OSError:
                names = []
            self.names[folder] = {entry.lower(): entry for entry in names}
        return self.names[folder].get(name.lower())

    def _join(self, folder, parts):
        for part in parts:
            name = part if part == ".." else self._actual_name(folder, part)
            if name is None:
                return None
            folder = os.path.join(folder, name)
        return os.path.normpath(folder) if os.path.isfile(folder) else None

    def _list_files(self, search_folder, recursive):
        """Return the paths of the files in a folder, by name in lower case."""
        if search_folder not in self.files:
            files = self.files[search_folder] = {}
            for folder, folders, names in os.walk(search_folder):
                folders.sort()
                for name in sorted(names):
                    path = os.path.join(folder, name)
                    files.setdefault(name.lower(), []).append(path)
                if not recursive:
                    break
        return self.files[search_folder]

    def _search(self, parts):
        """Return the file with this name that shares most of the stored path."""
        wanted = [part.lower() for part in reversed(parts)]

        def shared_parts(path):
            count = 0
            for ours, theirs in zip(wanted, reversed(split_path(path.lower()))):
                if ours != theirs:
                    break
                count += 1
            return count

        for search_folder, recursive in self.search_folders:
            found = self._list_files(search_folder, recursive).get(wanted[0])
            if found:
                return max(found, key=shared_parts)
        return None
