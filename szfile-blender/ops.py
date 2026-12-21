from pathlib import Path
import shutil
import zipfile

import bpy
from bpy.props import CollectionProperty, StringProperty
from bpy_extras.io_utils import ImportHelper

from . import convert, prefs


SUPPORTED_EXTENSIONS = ".mcsb;.mcsa;.mcvd;.ol;.mic;.texarr"


class SZFILE_OT_clean_proxy(bpy.types.Operator):
    bl_idname = "szfile.clean_proxy"
    bl_label = "Clean Proxy Cache"
    bl_description = "Delete converted files from proxy directory"

    def invoke(self, context, _event):
        return context.window_manager.invoke_confirm(self, _event)

    def execute(self, context):
        addon_prefs = prefs.get_prefs(context)
        proxy_root = Path(bpy.path.abspath(addon_prefs.proxy_dir)).expanduser()

        if not proxy_root.exists():
            self.report({"INFO"}, "Proxy directory does not exist")
            return {"FINISHED"}

        removed = 0
        for child in proxy_root.iterdir():
            try:
                if child.is_dir():
                    shutil.rmtree(child)
                else:
                    child.unlink()
                removed += 1
            except Exception as err:
                self.report({"WARNING"}, f"Failed to delete '{child.name}': {err}")

        self.report({"INFO"}, f"Removed {removed} proxy entries")
        return {"FINISHED"}


def _collect_sources(filepath: str, directory: str, files) -> list[Path]:
    base_dir = Path(directory) if directory else Path(filepath).parent
    if files:
        return [base_dir / f.name for f in files]
    if filepath:
        return [Path(filepath)]
    return []


def _run_import(context, filepath: str, directory: str, files) -> tuple[int, int]:
    addon_prefs = prefs.get_prefs(context)
    proxy_root = Path(bpy.path.abspath(addon_prefs.proxy_dir)).expanduser()
    proxy_root.mkdir(parents=True, exist_ok=True)

    sources = _collect_sources(filepath, directory, files)
    imported = 0
    warnings = 0
    imported_meshes = []
    imported_textures = []

    for src in sources:
        src = src.resolve()
        try:
            outputs = convert.convert_to_proxy(
                source=src,
                proxy_root=proxy_root,
                parse_skeleton=addon_prefs.parse_skeleton,
                parse_animation=addon_prefs.parse_animation,
                overwrite=addon_prefs.overwrite_proxy,
                keep_cache=addon_prefs.keep_proxy,
            )
        except Exception as err:
            print(f"[SZFILE][ERROR] Failed to convert '{src.name}': {err}")
            continue

        for out_path in outputs:
            try:
                if out_path.suffix.lower() == ".glb":
                    before = set(bpy.data.objects)
                    bpy.ops.import_scene.gltf(filepath=str(out_path))
                    imported_meshes.extend(o for o in bpy.data.objects if o not in before and o.type == "MESH")
                    imported += 1
                elif out_path.suffix.lower() in {".png", ".dds"}:
                    image = bpy.data.images.load(str(out_path), check_existing=True)
                    if out_path.suffix.lower() == ".dds":
                        imported_textures.append(image)
                    imported += 1
                elif out_path.suffix.lower() == ".zip":
                    extracted = _extract_zip(out_path)
                    imported += _load_images(extracted)
                else:
                    warnings += 1
                    print(f"[SZFILE][WARN] Unsupported proxy output: {out_path.name}")
            except Exception as err:
                warnings += 1
                print(f"[SZFILE][WARN] Failed to import '{out_path.name}': {err}")

    if imported_meshes and imported_textures:
        _apply_textures(imported_meshes, imported_textures)

    print(f"[SZFILE][INFO] Imported={imported} warnings={warnings}")
    return imported, warnings


def _pick_texture(obj, material, textures):
    names = [material.name, obj.name]
    for name in names:
        low = name.lower()
        for image in textures:
            stem = Path(image.filepath).stem.lower()
            if stem and (stem in low or low in stem):
                return image
    return textures[0]


def _apply_textures(objects, textures):
    for obj in objects:
        for slot in obj.material_slots:
            material = slot.material
            if material is None:
                continue
            try:
                if not material.use_nodes or material.node_tree is None:
                    material.use_nodes = True
                nodes = material.node_tree.nodes
                if any(node.type == "TEX_IMAGE" for node in nodes):
                    continue
                bsdf = next((node for node in nodes if node.type == "BSDF_PRINCIPLED"), None)
                if bsdf is None:
                    continue
                tex_node = nodes.new("ShaderNodeTexImage")
                tex_node.image = _pick_texture(obj, material, textures)
                material.node_tree.links.new(tex_node.outputs["Color"], bsdf.inputs["Base Color"])
                if "Alpha" in tex_node.outputs and "Alpha" in bsdf.inputs:
                    material.node_tree.links.new(tex_node.outputs["Alpha"], bsdf.inputs["Alpha"])
            except Exception as err:
                print(f"[SZFILE][WARN] Failed to apply texture to '{material.name}': {err}")


def _extract_zip(zip_path: Path) -> list[Path]:
    extract_dir = zip_path.with_suffix("")
    extract_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(zip_path, mode="r") as zf:
        zf.extractall(extract_dir)

    return [p for p in extract_dir.rglob("*") if p.is_file()]


def _load_images(files: list[Path]) -> int:
    loaded = 0
    for path in files:
        if path.suffix.lower() not in {".png", ".dds"}:
            continue
        try:
            bpy.data.images.load(str(path), check_existing=True)
            loaded += 1
        except RuntimeError:
            continue
    return loaded


class SZFILE_OT_import_assets_dialog(bpy.types.Operator, ImportHelper):
    bl_idname = "szfile.import_assets_dialog"
    bl_label = "Import SC Assets"
    bl_options = {"UNDO"}

    filename_ext = ""
    filter_glob: StringProperty(default="*.mcsb;*.mcsa;*.mcvd;*.ol;*.mic;*.texarr", options={"HIDDEN"})
    files: CollectionProperty(type=bpy.types.OperatorFileListElement, options={"HIDDEN", "SKIP_SAVE"})
    directory: StringProperty(subtype="DIR_PATH", options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        _run_import(context, self.filepath, self.directory, self.files)
        return {"FINISHED"}


class SZFILE_OT_import_assets_drop(bpy.types.Operator):
    bl_idname = "szfile.import_assets_drop"
    bl_label = "Import SC Assets (Drop)"
    bl_options = {"UNDO"}

    filepath: StringProperty(subtype="FILE_PATH", options={"HIDDEN", "SKIP_SAVE"})
    files: CollectionProperty(type=bpy.types.OperatorFileListElement, options={"HIDDEN", "SKIP_SAVE"})
    directory: StringProperty(subtype="DIR_PATH", options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        _run_import(context, self.filepath, self.directory, self.files)
        return {"FINISHED"}


class SZFILE_FH_drag_drop(bpy.types.FileHandler):
    bl_idname = "SZFILE_FH_drag_drop_exec_v2"
    bl_label = "SC File Drag and Drop"
    bl_import_operator = SZFILE_OT_import_assets_drop.bl_idname
    bl_file_extensions = SUPPORTED_EXTENSIONS

    @classmethod
    def poll_drop(cls, context):
        return context.area and context.area.type in {"VIEW_3D", "OUTLINER", "IMAGE_EDITOR"}
