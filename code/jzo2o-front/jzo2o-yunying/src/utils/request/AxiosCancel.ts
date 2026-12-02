import type { AxiosRequestConfig, CancelToken, Canceler } from 'axios'
import axios from 'axios'

// Sort object fields so equivalent JSON parameters produce the same key.
function serialize(value: any): string {
  if (value === undefined) return ''
  if (value === null || typeof value !== 'object') return JSON.stringify(value)
  if (Array.isArray(value)) return `[${value.map(serialize).join(',')}]`
  if (value instanceof Date) return JSON.stringify(value.toISOString())
  return `{${Object.keys(value).sort().map((key) =>
    `${JSON.stringify(key)}:${serialize(value[key])}`
  ).join(',')}}`
}

export const getPendingUrl = (config: AxiosRequestConfig) => {
  // _t is a cache-busting timestamp, not a business query condition.
  const params = { ...config.params }
  delete params._t
  return [
    config.method?.toLowerCase(),
    config.baseURL,
    config.url,
    serialize(params),
    serialize(config.data)
  ].join('&')
}

export class AxiosCanceler {
  private pendingMap = new Map<string, { cancel: Canceler; token: CancelToken }>()
  private requestKeys = new WeakMap<CancelToken, string>()

  addPending(config: AxiosRequestConfig) {
    // Leave a caller-provided cancellation token under the caller's control.
    if (config.cancelToken && !this.requestKeys.has(config.cancelToken)) return

    const key = getPendingUrl(config)
    const previous = this.pendingMap.get(key)
    if (previous) previous.cancel('Duplicate request canceled')

    const source = axios.CancelToken.source()
    config.cancelToken = source.token
    this.requestKeys.set(source.token, key)
    this.pendingMap.set(key, { cancel: source.cancel, token: source.token })
  }

  // Completion only unregisters this request; it must never cancel another one.
  removePending(config: AxiosRequestConfig) {
    const token = config.cancelToken
    if (!token) return
    const key = this.requestKeys.get(token)
    if (key !== undefined && this.pendingMap.get(key)?.token === token) {
      this.pendingMap.delete(key)
    }
  }

  removeAllPending() {
    this.pendingMap.forEach(({ cancel }) => cancel('Requests canceled'))
    this.pendingMap.clear()
  }

  reset() {
    this.removeAllPending()
  }
}
