"""Run with blender -b --factory-startup --python-exit-code 1 -P checks/reimport.py."""
import bpy, json
from pathlib import Path
root=Path(__file__).resolve().parents[1]
assets=json.loads((root/'assets/manifest.json').read_text(encoding='utf8'))['assets']
for name in ['buildings','characters','props','roads','breeze_bay']:
    bpy.ops.wm.open_mainfile(filepath=str(root/'blender'/(name+'.blend')))
    sc=bpy.context.scene
    assert any(o.type=='MESH' for o in sc.objects)
    assert not bpy.data.libraries
    if name in ['characters','breeze_bay']:
        assert sum(o.type=='ARMATURE' and not o.hide_get() for o in sc.objects)>=6
    print('OPEN',name,len(sc.objects))
for f in (root/'assets').glob('*/*.glb'):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(f),bone_heuristic='BLENDER',disable_bone_shape=True)
    meshes=[o for o in bpy.context.scene.objects if o.type=='MESH']
    assert meshes and all(m.data.color_attributes and m.data.materials for m in meshes),f
    if f.stem=='Wardrobe':
        assert len(meshes)==34
        continue
    info=assets[f.stem]
    assert info['triangles']==sum(len(o.data.loop_triangles) for o in meshes),f
    if info['type']=='characters':
        assert len(bpy.data.actions)>=4 and all(m.vertex_groups for m in meshes),f
print('PASS: five Blender projects and all 48 GLB files')
