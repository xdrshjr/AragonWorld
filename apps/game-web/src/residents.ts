import type { Resident, Style } from '../../../packages/protocol'
import type { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import type { createAvatar } from './avatar'
type Avatar = ReturnType<typeof createAvatar>
import * as T from 'three'

function nameplate(person: Resident, self: boolean) {
  const canvas = document.createElement('canvas')
  canvas.width = 512
  canvas.height = 80
  const ctx = canvas.getContext('2d')!
  const name = (person.kind === 'agent' ? 'Agent · ' : '') + person.name + (self ? ' · 我' : '')
  ctx.font = 'bold 35px "Microsoft YaHei", sans-serif'
  const w = Math.min(508, ctx.measureText(name).width + 42)
  ctx.fillStyle = self ? '#127569' : '#234452'
  ctx.beginPath()
  ctx.roundRect(256 - w / 2, 4, w, 72, 35)
  ctx.fill()
  ctx.fillStyle = 'white'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(name, 256, 40, 460)
  const texture = new T.CanvasTexture(canvas)
  texture.colorSpace = T.SRGBColorSpace
  const sprite = new T.Sprite(
    new T.SpriteMaterial({ map: texture, transparent: true, depthWrite: false }),
  )
  sprite.scale.set(3.6, 0.56, 1)
  sprite.position.y = person.style.head === 3 ? 2.23 : 2.02
  sprite.userData.base = sprite.position.y
  sprite.userData.width = (w / 512) * 3.6
  return sprite
}

export function createResidents(
  cast: T.Group,
  make: (s: Style) => Avatar,
  play: (m: T.AnimationMixer, id: string, action: string) => void,
  controls: OrbitControls,
  camera: T.Camera,
) {
  const people = new Map<
    string,
    { actor: Avatar; tag: T.Sprite; target: T.Vector3; yaw: number; action?: string }
  >()
  let self = ''
  function remove(id: string) {
    const p = people.get(id)!
    cast.remove(p.actor.root)
    p.tag.material.map?.dispose()
    p.tag.material.dispose()
    p.actor.dispose()
    people.delete(id)
  }
  function sync(snapshot: Resident[], uid: string) {
    self = uid
    const ids = new Set(snapshot.map((p) => p.uid))
    for (const id of people.keys()) if (!ids.has(id)) remove(id)
    for (const person of snapshot) {
      const { uid: id, x, y, z, action } = person
      if (!people.has(id)) {
        const actor = make(person.style)
        const tag = nameplate(person, id === self)
        actor.root.add(tag)
        cast.add(actor.root)
        actor.root.position.set(x, y, z)
        people.set(id, { actor, tag, target: new T.Vector3(), yaw: person.yaw })
      }
      const p = people.get(id)!
      p.target.set(x, y, z)
      p.yaw = person.yaw
      if (p.action !== action) {
        p.action = action
        play(p.actor.mixer, 'Leo', action)
      }
    }
  }
  const delta = new T.Vector3()
  function update(dt: number) {
    const blend = 1 - Math.exp(-19 * dt)
    for (const [id, p] of people) {
      const { root, mixer } = p.actor
      delta.subVectors(p.target, root.position).multiplyScalar(blend)
      root.position.add(delta)
      const turn = p.yaw - root.rotation.y
      root.rotation.y += Math.atan2(Math.sin(turn), Math.cos(turn)) * blend
      mixer.update(dt)
      if (id === self && delta.lengthSq() > 0.000001) {
        delta.y = 0
        camera.position.add(delta)
        controls.target.add(delta)
      }
    }
  }
  // Orthographic projection allows label layout in camera-space metres.
  const point = new T.Vector3()
  function labels() {
    const boxes: { x: number; top: number; width: number }[] = []
    const lift = Math.max(0.12, Math.sin(controls.getPolarAngle()))
    for (const { actor, tag } of people.values()) {
      point.copy(actor.root.position)
      point.y += tag.userData.base
      point.applyMatrix4(camera.matrixWorldInverse)
      const { x, y } = point,
        width = tag.userData.width
      let top = y
      for (const box of boxes) {
        if (Math.abs(x - box.x) < (width + box.width) / 2 + 0.06 && Math.abs(top - box.top) < 0.54)
          top = box.top + 0.54
      }
      tag.position.y = tag.userData.base + (top - y) / lift
      boxes.push({ x, top, width })
      boxes.sort((a, b) => a.top - b.top)
    }
  }
  return {
    sync,
    update,
    labels,
    people,
    get local() {
      return people.get(self)?.actor.root
    },
    clear() {
      for (const id of people.keys()) remove(id)
    },
  }
}
