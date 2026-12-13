import type { Engine } from './engine'
import type { Profile, Styles, Stats, Asset } from '../../../packages/protocol'
type Edit = { profile: Profile; edit: (p: Profile) => void }
type Options = [string | number, string][]
const icons: Record<string, string> = {
  town: 'M3 21V10l6-5 6 5v11H3m12 0h6V5h-8v3M8 21v-7h3v7',
  person: 'M5 21v-2a7 6 0 0 1 14 0v2M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
  cube: 'M12 2 2 7.5v10L12 23l10-5.5v-10zM2 7.5l10 5.6 10-5.6M12 13v10M7 5l10 5',
  mouse: 'M5 9a7 7 0 0 1 14 0v6a7 7 0 1 1-14 0zM12 6v4',
  plus: 'M4 12h16M12 4v16',
  minus: 'M4 12h16',
  home: 'M3 10 12 2l9 8v11h-7v-6h-4v6H3z',
  full: 'M3 9V3h6m6 0h6v6m0 6v6h-6M9 21H3v-6',
}
const config = {
  hair: ['发型', '短发 双马尾 卷发 丸子头 长发 高发髻'],
  eyes: ['眼睛', '圆眼 笑眼 睫毛'],
  mouth: ['嘴型', '微笑 开心 抿嘴'],
  top: ['上装', '连帽衫 背带裙上身 夹克 口袋卫衣 牛仔背带 花朵上衣'],
  bottom: ['下装', '牛仔裤 长裤 短裙 短裤'],
  shoe: ['鞋子', '帆布鞋 皮鞋 运动鞋'],
  extra: ['配饰', '挎包 棒球帽 蝴蝶结 眼镜 小花'],
}

export function Icon({ name }: { name: string }) {
  return (
    <i>
      <svg
        width="19"
        height="19"
        viewBox="0 0 24 24"
        stroke="currentColor"
        fill="none"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d={icons[name]} />
      </svg>
    </i>
  )
}
function Choices({
  options,
  value,
  onChange,
  tag,
}: {
  options: [string, string][]
  value: string
  onChange: (v: string) => void
  tag: string
}) {
  return (
    <div className="actions">
      {options.map(([key, label]) => (
        <button
          key={key}
          className={key === value ? 'active' : ''}
          onClick={() => onChange(key)}
          {...{ ['data-' + tag]: key }}
        >
          {label}
        </button>
      ))}
    </div>
  )
}
function Field({
  id,
  name,
  value,
  onChange,
  options,
}: {
  id: string
  name: string
  value: string | number
  onChange: (v: string) => void
  options?: Options
}) {
  return (
    <label className="row">
      {name}
      {options ? (
        <select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
          {options.map(([v, text]) => (
            <option value={v} key={v}>
              {text}
            </option>
          ))}
        </select>
      ) : (
        <input
          id={id}
          type="color"
          value={'#' + value}
          onChange={(e) => onChange(e.target.value.slice(1))}
        />
      )}
    </label>
  )
}

export function Nickname({ profile, edit }: Edit) {
  return (
    <label className="row">
      昵称
      <input
        id="nickname"
        autoComplete="off"
        maxLength={16}
        value={profile.name}
        onChange={(e) => edit({ ...profile, name: e.target.value })}
        placeholder="输入昵称"
      />
    </label>
  )
}

function download({ id, style }: Profile) {
  const el = document.createElement('a')
  el.href = URL.createObjectURL(
    new Blob([JSON.stringify({ id, style }, null, 2)], { type: 'application/json' }),
  )
  el.download = id + '.json'
  el.click()
  setTimeout(() => URL.revokeObjectURL(el.href), 1000)
}
export function Wardrobe({
  styles,
  profile,
  edit,
  clip,
  play,
  save,
  saving,
  saved,
}: Edit & {
  styles: Styles
  clip: string
  play: (v: string) => void
  save: () => void
  saving: boolean
  saved: boolean
}) {
  const { id, style } = profile
  const update = (key: string, v: string | number) =>
    edit({ ...profile, style: { ...style, [key]: v } })
  return (
    <aside className="glass">
      <h2>角色工坊</h2>
      <Nickname profile={profile} edit={edit} />
      <Choices
        tag="actor"
        options={Object.keys(styles.presets).map((k) => [k, k])}
        value={id}
        onChange={(id) => edit({ ...profile, id, style: styles.presets[id] })}
      />
      <hr />
      <Choices
        tag="clip"
        options={[
          ['Idle', '待机'],
          ['Walk', '走路'],
          ['Run', '跑步'],
          ['Wave', '挥手'],
        ]}
        value={clip}
        onChange={play}
      />
      <hr />
      {Object.entries(config).map(([key, [label, list]]) => {
        if (style.head && key === 'hair') return null
        const options: Options = list.split(' ').map((s, i) => [i, s])
        if (['extra', 'hair'].includes(key)) options.unshift([-1, '无'])
        return (
          <Field
            key={key}
            id={key}
            name={label}
            options={options}
            value={style[key as keyof typeof style]}
            onChange={(v) => update(key, +v)}
          />
        )
      })}
      {!style.head && (
        <Field
          id="skinTone"
          name="肤色预设"
          options={styles.skins.map((v, i) => [v, ['浅杏', '暖杏', '小麦', '深棕'][i]])}
          value={style.skin}
          onChange={(v) => update('skin', v)}
        />
      )}
      <Field
        id="skin"
        name={style.head ? '毛色' : '肤色'}
        value={style.skin}
        onChange={(v) => update('skin', v)}
      />
      {!style.head && (
        <Field
          id="hairColor"
          name="发色"
          value={style.hairColor}
          onChange={(v) => update('hairColor', v)}
        />
      )}
      <Field id="cloth" name="上装颜色" value={style.cloth} onChange={(v) => update('cloth', v)} />
      <div className="actions save">
        <button id="save-profile" className="active" onClick={save} disabled={saving}>
          {saving ? '保存中…' : saved ? '已保存 ✓' : '保存角色'}
        </button>
        <button data-export="save" onClick={() => download(profile)}>
          导出造型 JSON
        </button>
      </div>
    </aside>
  )
}
export function Library({
  assets,
  item,
  pick,
}: {
  assets: Record<string, Asset>
  item: string
  pick: (v: string) => void
}) {
  const a = assets[item]
  const list = Object.values(assets).filter((x) => x.type === a.type)
  return (
    <aside className="glass">
      <h2>素材库</h2>
      <Choices
        tag="category"
        options={[
          ['buildings', '建筑'],
          ['roads', '道路'],
          ['props', '街具'],
        ]}
        value={a.type}
        onChange={(type) => pick(Object.values(assets).find((x) => x.type === type)!.id)}
      />
      <Field
        name="模型"
        id="asset"
        options={list.map((x) => [x.id, x.label])}
        value={item}
        onChange={pick}
      />
      <p>
        {a.size.map((n) => n.toFixed(2)).join(' × ')} m<br />
        {a.triangles.toLocaleString()} 个三角面
      </p>
      <div className="actions">
        {[-1, 1].map((d) => (
          <button
            key={d}
            onClick={() => pick(list[(list.indexOf(a) + d + list.length) % list.length].id)}
          >
            {d < 0 ? '上一个' : '下一个'}
          </button>
        ))}
      </div>
    </aside>
  )
}
export function Header({
  mode,
  navigate,
  stats,
  expanded,
  toggle,
}: {
  mode: string
  navigate: (m: string) => void
  stats: Stats | null
  expanded: boolean
  toggle: () => void
}) {
  return (
    <header>
      <div className="brand glass">
        <svg width="40" height="40" viewBox="0 0 40 40">
          <rect width="40" height="40" rx="14" fill="#137f78" />
          <circle cx="26" cy="13" r="6" fill="#ffca66" />
          <path
            d="M7 21 Q13 14 20 20 T33 20 M7 28 Q13 21 20 27 T33 27"
            fill="none"
            stroke="white"
            strokeWidth="3.3"
            strokeLinecap="round"
          />
        </svg>
        <div>
          海风镇<small>BREEZE BAY</small>
        </div>
      </div>
      <nav className="glass">
        {[
          ['town', 'town', '街区'],
          ['avatar', 'person', '角色'],
          ['library', 'cube', '素材库'],
        ].map(([id, icon, name]) => (
          <button
            key={id}
            id={id}
            className={id === mode ? 'active' : ''}
            onClick={() => navigate(id)}
          >
            <Icon name={icon} />
            {name}
          </button>
        ))}
      </nav>
      <div className="performance">
        <button id="fps" className="glass" onClick={toggle}>
          <b />
          <span>{stats ? stats.fps + ' FPS' : '载入中'}</span>
        </button>
        {expanded && stats && (
          <div id="stats" className="glass">
            三角面　{stats.triangles.toLocaleString()}
            <br />
            绘制调用　{stats.calls}
            <br />
            已加载　{stats.loaded} GLB
          </div>
        )}
      </div>
    </header>
  )
}
export function Controls({
  engine,
  active,
  touch,
}: {
  engine: Engine
  active: boolean
  touch: (code: string, down: boolean) => void
}) {
  const actions: [string, string, () => void][] = [
    ['plus', '放大', () => engine.zoom(1.25)],
    ['minus', '缩小', () => engine.zoom(0.8)],
    ['home', '回到初始视角', () => engine.home()],
    [
      'full',
      '全屏',
      () =>
        document.fullscreenElement
          ? document.exitFullscreen()
          : document.documentElement.requestFullscreen(),
    ],
  ]
  return (
    <footer>
      <div className="hint glass">
        {active ? (
          <>
            WASD 移动 <em /> Shift 奔跑 <em /> 空格挥手
          </>
        ) : (
          <>
            <Icon name="mouse" />
            拖动旋转 <em /> 滚轮缩放 <em /> 右键平移
          </>
        )}
      </div>
      {active && (
        <div className="pad glass">
          {[
            ['KeyW', '↑'],
            ['KeyA', '←'],
            ['KeyS', '↓'],
            ['KeyD', '→'],
            ['Space', '挥手'],
          ].map(([code, label]) => (
            <button
              key={code}
              onPointerDown={(e) => {
                e.currentTarget.setPointerCapture(e.pointerId)
                touch(code, true)
              }}
              onLostPointerCapture={() => touch(code, false)}
            >
              {label}
            </button>
          ))}
        </div>
      )}
      <div className="tools glass">
        {actions.map(([id, title, callback]) => (
          <button key={id} id={id} title={title} onClick={callback}>
            <Icon name={id} />
          </button>
        ))}
      </div>
    </footer>
  )
}
