import {
  endpoints,
  type Catalog,
  type Profile,
  type Instance,
  type Style,
  type Stats,
  type Citizen,
  type HomeView,
} from '../../../packages/protocol'
import type { GLTF } from 'three/addons/loaders/GLTFLoader.js'
type Hooks = {
  sheet: string | null
  finished: () => void
  progress: (loaded: number, total: number) => void
  stats: (data: Stats) => void
}
export type Engine = ReturnType<typeof createEngine>
import * as T from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { clone } from 'three/addons/utils/SkeletonUtils.js'

import { createAvatar } from './avatar.js'
import { createResidents, nameplate } from './residents.js'

export function createEngine(canvas: HTMLCanvasElement, catalog: Catalog, hooks: Hooks) {
  const { manifest, styles, map } = catalog
  const assets = manifest.assets
  let disposed = false,
    frameId = 0,
    preview: ReturnType<typeof createAvatar>,
    live: ReturnType<typeof createResidents>
  const renderer = new T.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: false })
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type = T.PCFSoftShadowMap
  renderer.setPixelRatio(Math.min(1.6, devicePixelRatio))
  const camera = new T.OrthographicCamera(-1, 1, 1, -1, 0.05, 300)
  const controls = new OrbitControls(camera, renderer.domElement)
  controls.minPolarAngle = 0.09
  controls.maxPolarAngle = 1.515
  controls.enableDamping = true
  controls.dampingFactor = 0.13
  controls.zoomSpeed = 1.35
  controls.minZoom = 0.25
  controls.maxZoom = 16
  const scene = new T.Scene()
  const sky = new T.HemisphereLight(0xfff8ed, 0xc8e0ff, 1.91)
  const sun = new T.DirectionalLight(0xfff0d6, 2.03)
  sun.position.set(-22, 43, 23)
  sun.castShadow = true
  sun.shadow.mapSize.set(2048, 2048)
  sun.shadow.bias = -0.00016
  scene.add(sky, sun, sun.target)
  const world = new T.Group(),
    display = new T.Group(),
    cast = new T.Group()
  scene.add(world, display, cast)
  const apartment = new T.Group()
  scene.add(apartment)
  apartment.visible = false
  let owner: string | null = null
  let revision = -1
  const walls: Record<string, T.Object3D> = {}
  const furniture: Record<string, T.Mesh> = {}
  const eye = new T.Vector3(),
    forward = new T.Vector3(),
    sight = new T.Ray()
  const boxBounds = new T.Box3()
  function room(view?: HomeView) {
    const next = view?.owner ?? null
    const changed = owner !== next
    if (changed) {
      owner = next
      revision = -1
      cached = false
      controls.enablePan = !owner
      controls.maxPolarAngle = owner ? 1.18 : 1.515
      controls.minZoom = owner ? 0.72 : 0.25
      controls.maxZoom = owner ? 2.5 : 16
      renderer.shadowMap.autoUpdate = true
      apartment.visible = !!owner
      world.visible = mode === 'town' && !owner
      for (const m of mixers) m.root.visible = !owner
      scene.background = new T.Color(owner ? 0x8ac5be : 0xc4e4db)
      sunPhase = -1
    }
    if (owner && view?.layout && revision !== view.revision) {
      revision = view.revision
      for (const [key, m] of Object.entries(furniture)) {
        const spec = view.layout[key]
        m.visible = !!spec
        if (spec) {
          m.position.set(spec[0], 0.031, spec[1])
          m.rotation.y = (spec[2] * Math.PI) / 2
          m.updateMatrixWorld()
        }
      }
    }
    return changed
  }
  function cutaway() {
    if (!owner || !live.local) return
    camera.getWorldDirection(forward).negate()
    walls.Back.visible = forward.z > -0.03
    walls.East.visible = forward.x < 0.03
    walls.West.visible = forward.x > -0.03
    eye.copy(live.local.position)
    eye.y += 1.08
    sight.set(eye, forward)
    for (const mesh of Object.values(furniture)) {
      if (!mesh.visible) continue
      boxBounds.setFromObject(mesh)
      const mat = mesh.material as T.MeshStandardMaterial
      const fade = sight.intersectsBox(boxBounds)
      mat.opacity = fade ? 0.23 : 1
      mat.depthWrite = !fade
    }
  }

  const sheet = hooks.sheet
  let mode = 'town',
    height = 15,
    files: Record<string, GLTF> = {},
    ready = false,
    currentId = 'Leo',
    outfit = styles.presets.Leo,
    clip = 'Idle',
    item = 'cafe',
    category = 'buildings'
  const mixers: {
    root: T.Group
    id: string
    x: number
    z: number
    y: number
    angle: number
    action: string
    mixer: T.AnimationMixer
    walkRadius?: number
    target?: Citizen
    bubble?: T.Sprite
  }[] = []
  let sunPhase = -1
  function citizens(
    rows: Citizen[],
    clock = '12:00',
    messages: import('../../../packages/protocol').Message[] = [],
  ) {
    const [h, m] = (owner ? '12:00' : clock).split(':').map(Number)
    const daylight =
      Math.round(
        20 * T.MathUtils.clamp(Math.min((h + m / 60 - 5) / 3, (21 - h - m / 60) / 3), 0, 1),
      ) / 20
    if (daylight !== sunPhase) {
      sunPhase = daylight
      sky.intensity = 1.18 + 0.73 * daylight
      sun.intensity = 0.73 + 1.3 * daylight
      sun.color.setHex(0xa6bfee).lerp(new T.Color(0xfff0d6), daylight)
      sky.color.setHex(0xc4d4ff).lerp(new T.Color(0xfff8ed), daylight)
      cached = false
    }
    for (const m of mixers) {
      const next = rows.find((n) => n.id === m.id)
      m.root.visible = !owner && !next?.indoor
      if (next && !m.target) m.root.position.set(next.x, next.y, next.z)
      if (!next) {
        m.root.position.set(m.x, m.y, m.z)
        m.root.rotation.y = m.angle
      }
      const line = messages.filter((v) => v.uid === 'npc:' + m.id && v.bubble).at(-1)
      if (m.bubble?.userData.id !== line?.id) {
        if (m.bubble) {
          m.root.remove(m.bubble)
          m.bubble.material.map?.dispose()
          m.bubble.material.dispose()
          m.bubble = undefined
        }
        if (line && next) {
          m.bubble = nameplate(
            {
              name: next.name,
              kind: 'agent',
              control: 'autonomous',
              style: styles.presets[m.id as keyof typeof styles.presets],
            },
            false,
            line.text,
          )
          m.bubble.userData.id = line.id
          m.root.add(m.bubble)
        }
      }
      m.target = next
      const clip = next?.action ?? (m.walkRadius ? 'Walk' : 'Idle')
      if (clip !== m.action) {
        m.action = clip
        play(m.mixer, m.id, clip)
      }
    }
  }
  let loaded = 0
  const flat = new T.PlaneGeometry(1, 1)
  const shadowTexture = (() => {
    const canvas = document.createElement('canvas')
    canvas.width = canvas.height = 96
    const ctx = canvas.getContext('2d')!
    const gradient = ctx.createRadialGradient(48, 48, 0, 48, 48, 48)
    gradient.addColorStop(0, '#36223eb0')
    gradient.addColorStop(0.53, '#36223e6a')
    gradient.addColorStop(1, '#36223e00')
    ctx.fillStyle = gradient
    ctx.fillRect(0, 0, 96, 96)
    return new T.CanvasTexture(canvas)
  })()
  const shadowMat = new T.MeshBasicMaterial({
    map: shadowTexture,
    transparent: true,
    depthWrite: false,
    opacity: 0.49,
  })
  function contact(group: T.Group, x: number, y: number, z: number, w: number, d: number) {
    const m = new T.Mesh(flat, shadowMat)
    m.rotation.x = -Math.PI / 2
    m.position.set(x, y + 0.018, z)
    m.scale.set(w, d, 1)
    group.add(m)
  }
  function resize() {
    cached = false
    const ratio = innerWidth / innerHeight
    camera.left = (-height * ratio) / 2
    camera.right = -camera.left
    camera.top = height / 2
    camera.bottom = -height / 2
    camera.clearViewOffset()
    if (owner && innerWidth > 980)
      camera.setViewOffset(innerWidth, innerHeight, -140, 0, innerWidth, innerHeight)
    if (mode !== 'town' && !sheet) {
      if (innerWidth > 760)
        camera.setViewOffset(innerWidth, innerHeight, -147, 0, innerWidth, innerHeight)
      else
        camera.setViewOffset(
          innerWidth,
          innerHeight,
          0,
          innerHeight * 0.143,
          innerWidth,
          innerHeight,
        )
    }
    camera.updateProjectionMatrix()
    renderer.setSize(innerWidth, innerHeight)
  }
  function frame(target: number[], offset: number[], h: number, r: number) {
    height = h
    controls.reset()
    camera.zoom = 1
    controls.target.fromArray(target)
    camera.position
      .copy(controls.target)
      .add(new T.Vector3(...offset).normalize().multiplyScalar(85))
    controls.update()
    sun.position.set(-22, 43, 23).add(controls.target)
    sun.target.position.copy(controls.target)
    const sc = sun.shadow.camera
    Object.assign(sc, { left: -r, right: r, top: r, bottom: -r, near: 0.5, far: 135 })
    sun.shadow.normalBias = Math.min(0.033, r * 0.0027)
    sc.updateProjectionMatrix()
    resize()
  }
  function home() {
    if (mode === 'town' && owner) {
      frame([0, 0.85, 0], [0.45, 0.91, 1], Math.max(10.45, (13.4 * innerHeight) / innerWidth), 12)
    } else if (mode === 'town' && live?.local) {
      const { x, z } = live.local.position
      frame([x, 1.12, z], [0.41, 0.695, 1], innerWidth <= 760 ? 15.5 : 11.8, 41)
    } else if (mode === 'town')
      frame(
        [0, 1.52, -5.12],
        [0.41, 0.695, 1],
        innerWidth <= 760 ? 23 : Math.max(14.8, (22 * innerHeight) / innerWidth),
        41,
      )
    else if (mode === 'avatar')
      frame([0, 0.84, 0], [0.28, 0.16, 1], innerWidth > 760 ? 2.48 : 3.65, 2.2)
    else {
      const size = assets[item].size,
        R = Math.max(...size)
      frame(
        [0, size[1] * 0.44, 0],
        [0.53, category === 'roads' ? 1.6 : 0.65, 1],
        R * (innerWidth > 760 ? 1.86 : 2.95),
        R * 1.35,
      )
    }
  }
  window.addEventListener('resize', resize)
  function block(w: number, h: number, d: number, y: number, c: number) {
    const o = new T.Mesh(new T.BoxGeometry(w, h, d), new T.MeshStandardMaterial({ color: c }))
    o.position.y = y
    o.receiveShadow = true
    world.add(o)
  }
  const matrixObj = new T.Object3D()
  function batch(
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
  const active = new WeakMap<T.AnimationMixer, T.AnimationAction>()
  function play(mixer: T.AnimationMixer, id: string, actionName: string) {
    const animation = T.AnimationClip.findByName(files[id].animations, actionName)
    if (!animation) return
    const action = mixer.clipAction(animation)
    if (actionName === 'Wave') action.setLoop(T.LoopOnce, 1)
    const previous = active.get(mixer)
    if (previous && previous !== action && mixer !== preview?.mixer) {
      previous.fadeOut(0.15)
      action.reset().fadeIn(0.15).play()
    } else {
      mixer.stopAllAction()
      action.reset().play()
    }
    active.set(mixer, action)
  }
  function town(instances: Instance[]) {
    block(60.44, 0.987, 50.44, -0.587, 0xd79b6b)
    block(61, 0.324, 51, -1.036, 0xffdf9b)
    block(600, 0.1, 600, -1.295, 0x53c6cd)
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
      const src = files[id].scene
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
  const ground = new T.Mesh(
    new T.PlaneGeometry(260, 260),
    new T.MeshStandardMaterial({ color: 0xc6e6d6 }),
  )
  ground.rotation.x = -Math.PI / 2
  ground.position.y = -0.015
  ground.receiveShadow = true
  scene.add(ground)

  function selectClip(a: string) {
    clip = a
    play(preview.mixer, 'Leo', a)
  }
  function look(profile: Profile) {
    currentId = profile.id
    outfit = profile.style
    preview.apply(outfit)
  }
  function pick(k: string) {
    item = k
    category = assets[k].type
    display.clear()
    display.add(files[k].scene)
    const [w, , d] = assets[k].size
    if (category !== 'roads') contact(display, 0, 0, 0, w * 1.45, d * 1.45)
    ground.position.y = category === 'roads' ? -0.22 : -0.015
    home()
  }
  function change(v: string) {
    mode = v
    cached = false
    renderer.shadowMap.autoUpdate = true
    cast.visible = v === 'town'
    world.visible = mode === 'town'
    ground.visible = display.visible = !world.visible
    scene.background = new T.Color(0xc4e4db)
    display.clear()
    ground.position.y = -0.015
    if (v === 'avatar') {
      display.add(preview.root)
      selectClip(clip)
    }
    if (v === 'library') pick(item)
    home()
  }
  function gallery(which: string) {
    if (which === 'town') {
      frame([0, 1, 0], [0.34, 0.91, 1], 50, 42)
      return
    }
    mode = 'sheet'
    cast.visible = world.visible = false
    display.visible = ground.visible = true
    const ids = Object.keys(assets).filter((k) => assets[k].type === which)
    const isCast = which === 'characters',
      isRoad = which === 'roads'
    const cols = isCast ? 6 : isRoad ? 4 : which === 'buildings' ? 3 : 6
    const rows = Math.ceil(ids.length / cols)
    const spacing = isCast ? 1.25 : isRoad ? 11.5 : which === 'buildings' ? 14 : 5
    ids.forEach((id, i) => {
      const obj = clone(files[id].scene)
      const n = Math.min(cols, ids.length - Math.floor(i / cols) * cols)
      obj.position.x = ((i % cols) - (n - 1) / 2) * spacing
      obj.position.z = (Math.floor(i / cols) - (rows - 1) / 2) * spacing * (isRoad ? 1 : 1.25)
      obj.rotation.y = isRoad ? 0 : isCast ? 0.12 : 0.32
      display.add(obj)
      const [w, , d] = assets[id].size
      contact(display, obj.position.x, 0, obj.position.z, w * 1.37, d * 1.37)
    })
    ground.position.y = isRoad ? -0.27 : -0.016
    frame(
      [0, isCast ? 0.83 : isRoad ? 0 : 2, 0],
      [0, isCast ? 0.185 : isRoad ? 1.8 : 0.81, 1],
      isCast ? 3.2 : isRoad ? 32.8 : which === 'buildings' ? 26 : 22,
      cols * spacing * 0.79,
    )
  }
  // When the camera rests, preserve colour AND depth of the static island.
  // This keeps pedestrians behind trees, storefronts and lamp posts as they move.
  const size = new T.Vector2()
  const buffer = new T.WebGLRenderTarget(1, 1, {
    samples: Math.min(4, renderer.capabilities.maxSamples),
    colorSpace: T.SRGBColorSpace,
    depthTexture: new T.DepthTexture(1, 1, T.UnsignedIntType),
  })
  const backdrop = new T.Scene(),
    ortho = new T.OrthographicCamera(-1, 1, 1, -1, 0, 2)
  const copy = new T.ShaderMaterial({
    uniforms: { rgb: { value: buffer.texture }, depth: { value: buffer.depthTexture } },
    vertexShader: 'varying vec2 v; void main(){v=uv;gl_Position=vec4(position.xy,0.,1.);}',
    fragmentShader: `varying vec2 v;
 uniform sampler2D rgb;
 uniform sampler2D depth;
 void main(){
   gl_FragColor=texture2D(rgb,v);
   gl_FragDepth=texture2D(depth,v).x;
   #include <colorspace_fragment>
 }`,
  })
  backdrop.add(new T.Mesh(new T.PlaneGeometry(2, 2), copy))
  let cached = false,
    changed = 0
  controls.addEventListener('change', () => {
    cached = false
    changed = performance.now()
  })
  renderer.info.autoReset = false
  function draw() {
    renderer.info.reset()
    if (owner || mode !== 'town' || sheet || performance.now() - changed < 180) {
      renderer.render(scene, camera)
      return
    }
    renderer.getDrawingBufferSize(size)
    if (!cached || buffer.width !== size.x || buffer.height !== size.y) {
      buffer.setSize(size.x, size.y)
      renderer.setRenderTarget(buffer)
      renderer.shadowMap.autoUpdate = false
      renderer.shadowMap.needsUpdate = true
      cast.visible = false
      renderer.render(scene, camera)
      cast.visible = true
      renderer.setRenderTarget(null)
      cached = true
    }
    renderer.render(backdrop, ortho)
    renderer.autoClear = false
    world.visible = false
    const bg = scene.background
    scene.background = null
    renderer.render(scene, camera)
    scene.background = bg
    world.visible = true
    renderer.autoClear = true
  }
  let time = 0,
    last = 0,
    frames = 0,
    start = 0
  const results: number[] = []
  function loop(t: number) {
    const dt = Math.min((t - last) * 0.001, 0.12)
    last = t
    time += dt
    if (mode === 'town')
      for (const { root, x, mixer, walkRadius: r, target } of mixers) {
        mixer.update(dt)
        if (target) {
          const f = 1 - Math.exp(-15 * dt)
          root.position.x += (target.x - root.position.x) * f
          root.position.y += (target.y - root.position.y) * f
          root.position.z += (target.z - root.position.z) * f
          const angle = target.yaw - root.rotation.y
          root.rotation.y += Math.atan2(Math.sin(angle), Math.cos(angle)) * f
        } else if (r) {
          const f = ((time * 1.17) / r + 1) % 4
          root.position.x = x + r * (1 - Math.abs(f - 2))
          root.rotation.y =
            (Math.PI / 2) * Math.max(-1, Math.min(1, Math.sin((f * Math.PI) / 2) * 8))
        }
      }
    if (mode === 'avatar') preview.mixer.update(dt)
    if (mode === 'town') live.update(dt)
    controls.update()
    if (mode === 'town' && live.local) {
      camera.updateMatrixWorld()
      cutaway()
      live.labels()
    }
    draw()
    if (!start) start = t
    frames++
    if (t - start >= 1000) {
      const fps = Math.round((frames * 1000) / (t - start))
      results.push(fps)
      if (results.length > 20) results.shift()
      hooks.stats({
        fps,
        triangles: renderer.info.render.triangles,
        calls: renderer.info.render.calls,
        loaded,
      })
      frames = 0
      start = t
    }
    frameId = requestAnimationFrame(loop)
  }

  function point(move: (x: number, z: number) => void) {
    const ray = new T.Raycaster(),
      plane = new T.Plane(new T.Vector3(0, 1, 0), -0.112)
    let tap: PointerEvent | undefined
    const down = (event: PointerEvent) => {
      tap = event.isPrimary && event.button === 0 ? event : undefined
    }
    const drag = (event: PointerEvent) => {
      if (tap && Math.hypot(tap.clientX - event.clientX, tap.clientY - event.clientY) > 6)
        tap = undefined
    }
    const up = (event: PointerEvent) => {
      drag(event)
      if (tap?.pointerId !== event.pointerId) return
      tap = undefined
      const rect = canvas.getBoundingClientRect()
      ray.setFromCamera(
        new T.Vector2(
          (2 * (event.clientX - rect.left)) / rect.width - 1,
          1 - (2 * (event.clientY - rect.top)) / rect.height,
        ),
        camera,
      )
      plane.constant = owner ? -0.055 : -0.112
      const dest = ray.ray.intersectPlane(plane, new T.Vector3())
      if (dest) move(dest.x, dest.z)
    }
    canvas.addEventListener('pointerdown', down)
    canvas.addEventListener('pointermove', drag)
    canvas.addEventListener('pointerup', up)
    return () => {
      canvas.removeEventListener('pointerdown', down)
      canvas.removeEventListener('pointermove', drag)
      canvas.removeEventListener('pointerup', up)
    }
  }
  function zoom(factor: number) {
    cached = false
    camera.zoom = T.MathUtils.clamp(camera.zoom * factor, 0.25, 16)
    camera.updateProjectionMatrix()
  }

  function disposeObject(root: T.Object3D) {
    root.traverse((obj) => {
      if (obj instanceof T.Mesh) {
        obj.geometry.dispose()
        for (const material of [obj.material].flat()) material.dispose()
      }
      if (obj instanceof T.SkinnedMesh) obj.skeleton.dispose()
      if (obj instanceof T.InstancedMesh) obj.dispose()
    })
  }
  function dispose() {
    disposed = true
    cancelAnimationFrame(frameId)
    window.removeEventListener('resize', resize)
    controls.dispose()
    live?.clear()
    for (const { scene } of Object.values(files)) disposeObject(scene)
    if (preview) preview.dispose()
    disposeObject(scene)
    disposeObject(backdrop)
    sun.shadow.dispose()
    buffer.dispose()
    shadowTexture.dispose()
    renderer.dispose()
  }
  async function init() {
    const loader = new GLTFLoader()
    const entries = [
      ...Object.values(assets),
      { id: 'Wardrobe', file: manifest.wardrobe },
      { id: 'Harbor', file: 'assets/interior/harbor.glb' },
    ]
    await Promise.all(
      entries.map(async ({ id, file }) => {
        const glb = await loader.loadAsync(new URL('/' + file, endpoints.assets).href)
        if (disposed) {
          disposeObject(glb.scene)
          return
        }
        files[id] = glb
        glb.scene.traverse((o) => {
          if (o instanceof T.Mesh) {
            o.castShadow = true
            o.receiveShadow = true
          }
        })
        hooks.progress(++loaded, entries.length)
      }),
    )
    if (disposed) return
    town(map.instances)
    const make = (style: Style) => {
      const avatar = createAvatar(files, styles, style)
      contact(avatar.root, 0, 0, 0, 0.89, 0.65)
      return avatar
    }
    preview = make(outfit)
    preview.mixer.addEventListener('finished', () => {
      if (clip === 'Wave')
        queueMicrotask(() => {
          if (!disposed) hooks.finished()
        })
    })
    const kit = files.Harbor.scene
    for (const m of [...kit.children]) {
      if (m.name === 'board') continue
      apartment.add(m)
      if (['Back', 'West', 'East'].includes(m.name)) walls[m.name] = m
      else if (m.name !== 'Floor' && m instanceof T.Mesh) {
        m.material = m.material.clone()
        m.material.transparent = true
        furniture[m.name] = m
      }
    }
    live = createResidents(cast, make, play, controls, camera, kit.getObjectByName('board')!)
    change('town')
    if (sheet) gallery(sheet)
    ready = true
    frameId = requestAnimationFrame(loop)
  }
  return {
    init,
    dispose,
    change,
    pick,
    selectClip,
    look,
    home,
    zoom,
    point,
    frame,
    controls,
    results,
    renderer,
    files,
    scene,
    display,
    mixers,
    presets: styles.presets,
    citizens,
    room,
    get models() {
      return preview?.models
    },
    get previewMixer() {
      return preview?.mixer
    },
    get live() {
      return live
    },
    get state() {
      return { ready, mode, clip, currentId, outfit, item, loaded, indoor: !!owner, revision }
    },
  }
}
