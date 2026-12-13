import type { Style, Styles } from '../../../packages/protocol'
import type { GLTF } from 'three/addons/loaders/GLTFLoader.js'
import * as T from 'three'
import { clone } from 'three/addons/utils/SkeletonUtils.js'

export function createAvatar(files: Record<string, GLTF>, styles: Styles, initial: Style) {
  const models: Record<
    string,
    { mesh: T.SkinnedMesh; original: T.BufferAttribute | T.InterleavedBufferAttribute }
  > = {}
  const actor = clone(files.Leo.scene)
  actor.traverse((o) => {
    if (o instanceof T.SkinnedMesh) o.visible = false
  })
  const wearables = clone(files.Wardrobe.scene)
  const joints: Record<string, T.Bone> = {}
  actor.traverse((o) => {
    if (o instanceof T.Bone) joints[o.name] = o
  })
  const skeletons = new Map()
  wearables.traverse((o) => {
    if (!(o instanceof T.SkinnedMesh)) return
    if (!skeletons.has(o.skeleton))
      skeletons.set(
        o.skeleton,
        new T.Skeleton(
          o.skeleton.bones.map((b) => joints[b.name]),
          o.skeleton.boneInverses,
        ),
      )
    o.bind(skeletons.get(o.skeleton), o.bindMatrix)
    o.frustumCulled = false
    o.geometry = o.geometry.clone()
    const col = o.geometry.getAttribute('color')
    const key = o.userData.part
    models[key] = { mesh: o, original: col.clone() }
  })

  const root = new T.Group()
  root.add(actor, wearables)
  const mixer = new T.AnimationMixer(actor)
  function apply(outfit: Style) {
    for (const [key, { mesh, original }] of Object.entries(models)) {
      const [kind, id] = key.split('_')
      mesh.visible = Number(id) === outfit[kind as keyof Style]
      if (!mesh.visible || !styles.colors[kind]) continue
      const base = new T.Color('#' + styles.colors[kind][+id])
      const newColor = new T.Color(
        '#' + outfit[{ head: 'skin', hair: 'hairColor', top: 'cloth' }[kind] as keyof Style],
      )
      const colors = mesh.geometry.getAttribute('color')
      const c = new T.Color()
      for (let i = 0; i < original.count; i++) {
        c.fromBufferAttribute(original, i)
        if (Math.abs(c.r - base.r) + Math.abs(c.g - base.g) + Math.abs(c.b - base.b) < 0.018)
          c.copy(newColor)
        colors.setXYZ(i, c.r, c.g, c.b)
      }
      colors.needsUpdate = true
    }
  }
  apply(initial)
  return {
    root,
    mixer,
    models,
    apply,
    dispose() {
      mixer.stopAllAction()
      mixer.uncacheRoot(actor)
      for (const { mesh } of Object.values(models)) mesh.geometry.dispose()
      actor.traverse((o) => o instanceof T.SkinnedMesh && o.skeleton.dispose())
      for (const skeleton of skeletons.values()) skeleton.dispose()
    },
  }
}
