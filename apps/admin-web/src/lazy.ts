import {
  Component,
  createElement,
  lazy,
  useSyncExternalStore,
  type ComponentProps,
  type ComponentType,
  type LazyExoticComponent,
  type ReactNode,
} from 'react'
import Button from 'antd/es/button'

export type RetryableComponent<T extends ComponentType<any>> = ComponentType<
  ComponentProps<T>
> & { reset(): void }

/** 从动态 import 失败的错误信息里提取 chunk URL（生产构建的 Chrome 会带上它）。 */
export function chunkUrl(error: unknown): string | null {
  const text = error instanceof Error ? error.message : String(error)
  const match = text.match(/https?:\/\/[^\s'"`]+?\.js(?:\?[^\s'"`]*)?/)
  return match ? match[0] : null
}

/**
 * 页签级懒加载组件：自动重试 1 次（400 ms 后，给失败 chunk 的 URL 追加 ?retry=N，
 * 绕开浏览器对失败模块记录的缓存——真实浏览器实测：不带查询参数重新 import 同一
 * chunk 不会再次发请求，带查询参数才会）。失败后可在页签错误边界里调用 reset() 重建。
 */
export function lazyWithRetry<T extends ComponentType<any>>(
  loader: () => Promise<{ default: T }>,
  name = 'chunk',
): RetryableComponent<T> {
  let version = 0
  const listeners = new Set<() => void>()
  const retryImport = (attempt: number): Promise<{ default: T }> =>
    loader().catch(async (error) => {
      if (attempt > 1) throw error
      await new Promise((resolve) => setTimeout(resolve, 400))
      const url = chunkUrl(error)
      if (!url) return retryImport(attempt + 1)
      const separator = url.includes('?') ? '&' : '?'
      try {
        return (await import(
          /* @vite-ignore */ url + separator + 'retry=' + attempt
        )) as { default: T }
      } catch {
        return retryImport(attempt + 1)
      }
    })
  const build = (): LazyExoticComponent<T> => lazy(() => retryImport(1))
  let current = build()
  function Wrapped(props: ComponentProps<T>) {
    useSyncExternalStore(
      (listener) => {
        listeners.add(listener)
        return () => {
          listeners.delete(listener)
        }
      },
      () => version,
    )
    return createElement(current, props)
  }
  function reset() {
    version += 1
    current = build()
    for (const listener of listeners) listener()
  }
  Wrapped.reset = reset
  Wrapped.displayName = 'Lazy(' + name + ')'
  return Wrapped as RetryableComponent<T>
}

/** 页签级错误边界：单个 lazy chunk 加载失败时只在本页签内显示重试按钮，不刷新整页。 */
export class TabErrorBoundary extends Component<
  { onRetry?: () => void; children?: ReactNode },
  { failed: boolean }
> {
  state = { failed: false }
  static getDerivedStateFromError() {
    return { failed: true }
  }
  render() {
    if (!this.state.failed) return this.props.children ?? null
    return createElement(
      'article',
      { className: 'tab-error', role: 'alert' },
      createElement('h3', null, '此页签加载失败'),
      createElement(
        Button,
        {
          type: 'primary',
          onClick: () => {
            this.props.onRetry?.()
            this.setState({ failed: false })
          },
        },
        '重新加载本页签',
      ),
    )
  }
}
