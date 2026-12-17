import * as T from 'three'
import type { GLTF } from 'three/addons/loaders/GLTFLoader.js'
import { clone } from 'three/addons/utils/SkeletonUtils.js'
import type { Asset, Citizen, Instance } from '../../../packages/protocol'

export type TownMixer = {
  root: T.Group
  id: string
  x: number
  y: number
  z: number
  angle: number
  action: string
  mixer: T.AnimationMixer
  walkRadius?: number
  target?: Citizen
  bubble?: T.Sprite
}

export type TownDeps = {
  world: T.Group
  cast: T.Group
  assets: Record<string, Asset>
  files: Record<string, GLTF>
  mixers: TownMixer[]
  flat: T.BufferGeometry
  shadowMat: T.Material
  contact: (group: T.Group, x: number, y: number, z: number, w: number, d: number) => void
  play: (mixer: T.AnimationMixer, id: string, actionName: string) => void
}

export function block(
  world: T.Group,
  w: number,
  h: number,
  d: number,
  y: number,
  c: number,
) {
  const o = new T.Mesh(new T.BoxGeometry(w, h, d), new T.MeshStandardMaterial({ color: c }))
  o.position.y = y
  o.receiveShadow = true
  world.add(o)
}

export function batch(
  group: T.Group,
  geometry: T.BufferGeometry,
  material: T.Material | T.Material[],
  transforms: T.Matrix4[],
  cast = true,
) {
  const instance = new T.InstancedMesh(geometry, material, transforms.length)
  transforms.forEach((m, i) => instance.setMatrixAt(i, m))
  instance.castShadow = cast
  instance.receiveShadow = true
  group.add(instance)
}

/** 按场景清单装配海风镇：静态几何合批为 InstancedMesh，角色进 mixers。 */
export function buildTown(instances: Instance[], deps: TownDeps) {
  const { world, cast, assets, files, mixers, flat, shadowMat, contact, play } = deps
  const matrixObj = new T.Object3D()
  block(world, 60.44, 0.987, 50.44, -0.587, 0xd79b6b)
  block(world, 61, 0.324, 51, -1.036, 0xffdf9b)
  block(world, 600, 0.1, 600, -1.295, 0x53c6cd)
  const lines = []
  for (let j = 0; j < 530; j++) {
    const x = Math.sin(j * 42.172) * 54,
      z = Math.sin(j * 97.873) * 50
    if (Math.abs(x) < 31 && Math.abs(z) < 26) continue
    matrixObj.position.set(x, -1.22, z)
    matrixObj.scale.set(0.86 + 0.59 * Math.sin(j), 0.025, 0.096)
    matrixObj.updateMatrix()
    lines.push(matrixObj.matrix.clone())
  }
  batch(world, new T.BoxGeometry(), new T.MeshBasicMaterial({ color: 0xaff3e1 }), lines, false)
  const batches: Record<string, { m: T.Mesh; transforms: T.Matrix4[]; cast: boolean }> = {}
  for (const { id, position, yaw, scale, walkRadius } of instances) {
    const [x, y, z] = position,
      a = assets[id]
    const root = new T.Group()
    root.position.fromArray(position)
    root.rotation.y = T.MathUtils.degToRad(yaw)
    root.scale.setScalar(scale)
    root.updateMatrix()
    const src = files[id]?.scene
    if (!src) continue
    if (a.type === 'characters') {
      const character = clone(src)
      root.add(character)
      cast.add(root)
      contact(root, 0, 0, 0, 0.88, 0.69)
      const mixer = new T.AnimationMixer(character)
      play(mixer, id, walkRadius ? 'Walk' : 'Idle')
      mixers.push({
        root,
        id,
        x,
        y,
        z,
        angle: root.rotation.y,
        action: walkRadius ? 'Walk' : 'Idle',
        mixer,
        walkRadius,
      })
    } else {
      src.updateMatrixWorld(true)
      src.traverse((m) => {
        if (!(m instanceof T.Mesh)) return
        const rec = (batches[m.uuid] ??= { m, transforms: [], cast: a.type !== 'roads' })
        rec.transforms.push(root.matrix.clone().multiply(m.matrixWorld))
      })
      if (a.type !== 'roads') {
        const [w, , d] = a.size
        contact(
          world,
          x,
          y,
          z,
          Math.max(0.67, w * 1.46 * scale),
          Math.max(0.58, d * 1.35 * scale),
        )
      }
    }
  }
  for (const { m, transforms, cast } of Object.values(batches))
    batch(world, m.geometry, m.material, transforms, cast)
  const shadows = world.children.filter((x) => x instanceof T.Mesh && x.material === shadowMat)
  shadows.forEach((o) => {
    o.updateMatrix()
    world.remove(o)
  })
  batch(
    world,
    flat,
    shadowMat,
    shadows.map((o) => o.matrix),
    false,
  )
}
