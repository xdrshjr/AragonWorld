import type { Resident, Style, Activity } from '../../../packages/protocol'
import type { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import type { createAvatar } from './avatar'
type Avatar = ReturnType<typeof createAvatar>
import * as T from 'three'

export function nameplate(
  person: Pick<Resident, 'name' | 'control' | 'kind' | 'style'>,
  self: boolean,
  message?: string,
) {
  const canvas = document.createElement('canvas')
  canvas.width = 512
  canvas.height = 80
  const ctx = canvas.getContext('2d')!
  const name = message
    ? Array.from(message).slice(0, 14).join('') + (Array.from(message).length > 14 ? '…' : '')
    : (person.kind === 'agent' ? 'Agent · ' : person.control !== 'manual' ? '托管 · ' : '') +
      person.name +
      (self ? ' · 我' : '')
  ctx.font = 'bold 35px "Microsoft YaHei", sans-serif'
  const w = Math.min(508, ctx.measureText(name).width + 42)
  ctx.fillStyle = message ? '#fffbdf' : self ? '#127569' : '#234452'
  ctx.beginPath()
  ctx.roundRect(256 - w / 2, 4, w, 72, 35)
  ctx.fill()
  ctx.fillStyle = message ? '#234452' : 'white'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(name, 256, 40, 460)
  const texture = new T.CanvasTexture(canvas)
  texture.colorSpace = T.SRGBColorSpace
  const sprite = new T.Sprite(
    new T.SpriteMaterial({ map: texture, transparent: true, depthWrite: false, depthTest: false }),
  )
  sprite.renderOrder = 10
  sprite.scale.set(3.6, 0.56, 1)
  sprite.position.y = person.style.head === 3 ? 2.23 : 2.02
  sprite.userData.base = sprite.position.y
  sprite.userData.control = person.control
  sprite.userData.width = (w / 512) * 3.6
  return sprite
}

export function createResidents(
  cast: T.Group,
  make: (s: Style) => Avatar,
  play: (m: T.AnimationMixer, id: string, action: string) => void,
  controls: OrbitControls,
  camera: T.Camera,
  board: T.Object3D | null,
) {
  let indoors = false
  let halo = board
  const haloReady = () => !!halo
  const people = new Map<
    string,
    {
      actor: Avatar
      board: T.Object3D
      tag: T.Sprite
      bubble?: T.Sprite
      target: T.Vector3
      yaw: number
      action?: string
    }
  >()
  const markers = new T.InstancedMesh(
    new T.CircleGeometry(0.087, 12).rotateX(-Math.PI / 2),
    new T.MeshBasicMaterial({ color: 0xfff2a9 }),
    256,
  )
  markers.frustumCulled = false
  const goal = new T.Mesh(
    new T.RingGeometry(0.33, 0.43, 32).rotateX(-Math.PI / 2),
    new T.MeshBasicMaterial({ color: 0x00b794 }),
  )
  markers.visible = goal.visible = false
  cast.add(markers, goal)
  function route(person: Resident, points: Activity['route']) {
    markers.visible = goal.visible = !!points.length
    if (!points.length) return
    markers.count = 0
    const matrix = new T.Matrix4()
    let x = person.x,
      z = person.z
    for (const [u, v] of points) {
      const length = Math.hypot(u - x, v - z)
      for (let i = 0.26; i < length && markers.count < 256; i += 0.36)
        markers.setMatrixAt(
          markers.count++,
          matrix.makeTranslation(x + ((u - x) * i) / length, 0.155, z + ((v - z) * i) / length),
        )
      x = u
      z = v
    }
    markers.instanceMatrix.needsUpdate = true
    goal.position.set(x, 0.16, z)
  }
  function release(sprite?: T.Sprite) {
    if (!sprite) return
    sprite.removeFromParent()
    sprite.material.map?.dispose()
    sprite.material.dispose()
  }
  let self = ''
  function remove(id: string) {
    const p = people.get(id)!
    cast.remove(p.actor.root)
    release(p.tag)
    release(p.bubble)
    p.actor.dispose()
    people.delete(id)
  }
  function sync(snapshot: Resident[], uid: string, activity: Activity) {
    self = uid
    const ids = new Set(snapshot.map((p) => p.uid))
    for (const id of people.keys()) if (!ids.has(id)) remove(id)
    for (const person of snapshot) {
      const { uid: id, x, y, z } = person
      const action = person.riding && person.action !== 'Wave' ? 'Idle' : person.action
      if (id === self) indoors = person.indoor
      if (!people.has(id)) {
        const actor = make(person.style)
        const tag = nameplate(person, id === self)
        actor.root.add(tag)
        cast.add(actor.root)
        actor.root.position.set(x, y, z)
        const ride = halo ? halo.clone() : new T.Group()
        ride.position.y = -0.206
        actor.root.add(ride)
        people.set(id, { actor, tag, board: ride, target: new T.Vector3(), yaw: person.yaw })
      }
      const p = people.get(id)!
      if (p.tag.userData.control !== person.control) {
        release(p.tag)
        p.tag = nameplate(person, id === self)
        p.actor.root.add(p.tag)
      }
      if (id === self) route(person, activity.route)
      const message = activity.messages.filter((m) => m.uid === id && m.bubble).at(-1)
      if (p.bubble?.userData.id !== message?.id) {
        release(p.bubble)
        p.bubble = undefined
        if (message) {
          p.bubble = nameplate(person, false, message.text)
          p.bubble.userData.id = message.id
          p.actor.root.add(p.bubble)
        }
      }
      p.board.visible = person.riding && haloReady()
      p.target.set(x, y + (person.riding ? 0.32 : 0), z)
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
      if (p.board.visible) root.position.y += 0.003 * Math.sin(performance.now() * 0.006)
      if (!indoors && id === self && delta.lengthSq() > 0.000001) {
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
    for (const { actor, tag, bubble } of people.values()) {
      point.copy(actor.root.position)
      point.y += tag.userData.base
      point.applyMatrix4(camera.matrixWorldInverse)
      const { x, y } = point,
        width = Math.max(tag.userData.width, bubble?.userData.width ?? 0)
      let top = y
      for (const box of boxes) {
        if (
          Math.abs(x - box.x) < (width + box.width) / 2 + 0.06 &&
          top - box.top < 0.56 &&
          box.top - top < (bubble ? 1.15 : 0.56)
        )
          top = box.top + 0.56
      }
      tag.position.y = tag.userData.base + (top - y) / lift
      boxes.push({ x, top, width })
      if (bubble) {
        bubble.position.y = tag.position.y + 0.59 / lift
        boxes.push({ x, top: top + 0.59, width })
      }
      boxes.sort((a, b) => a.top - b.top)
    }
  }
  function setBoard(next: T.Object3D | null | undefined) {
    if (!next) return
    halo = next
    for (const p of people.values()) {
      const wasVisible = p.board.visible
      const parent = p.board.parent
      const ride = halo.clone()
      ride.position.y = -0.206
      if (parent) {
        parent.remove(p.board)
        parent.add(ride)
      }
      p.board = ride
      p.board.visible = wasVisible
    }
  }
  return {
    sync,
    update,
    labels,
    setBoard,
    people,
    get local() {
      return people.get(self)?.actor.root
    },
    clear() {
      markers.visible = goal.visible = false
      for (const id of people.keys()) remove(id)
    },
  }
}
