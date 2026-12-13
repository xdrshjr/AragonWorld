import type { Resident } from '../../../packages/protocol'

export function soundscape() {
  const ctx = new AudioContext()
  void ctx.resume()
  const buffer = ctx.createBuffer(1, ctx.sampleRate * 4, ctx.sampleRate)
  const samples = buffer.getChannelData(0)
  for (let i = 0; i < samples.length; i++) samples[i] = Math.random() * 2 - 1
  function noise(frequency: number, volume: number, duration?: number) {
    const source = ctx.createBufferSource(),
      filter = ctx.createBiquadFilter(),
      gain = ctx.createGain()
    source.buffer = buffer
    source.loop = true
    filter.type = 'lowpass'
    filter.frequency.value = frequency
    gain.gain.value = volume
    source.connect(filter).connect(gain).connect(ctx.destination)
    source.start(0, Math.random() * 3)
    if (duration) {
      gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + duration)
      source.stop(ctx.currentTime + duration)
    }
    return gain
  }
  const wind = noise(680, 0.055)
  const swell = ctx.createOscillator(),
    depth = ctx.createGain()
  swell.frequency.value = 0.14
  depth.gain.value = 0.026
  swell.connect(depth).connect(wind.gain)
  swell.start()
  let step = 0,
    seen = -1
  return {
    update(me: Resident, seq: number, notice: string) {
      const now = ctx.currentTime
      if (now > step && ['Walk', 'Run'].includes(me.action)) {
        noise(me.y < 0.1 ? 400 : 1150, 0.35, 0.14)
        step = now + (me.action === 'Run' ? 0.23 : 0.37)
      }
      if (seen !== seq && /领取|歇了|明信片/.test(notice)) {
        for (const [i, hz] of [659, 988].entries()) {
          const bell = ctx.createOscillator(),
            gain = ctx.createGain()
          const start = now + i * 0.11
          bell.frequency.value = hz
          gain.gain.value = 0.055
          gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.48)
          bell.connect(gain).connect(ctx.destination)
          bell.start(start)
          bell.stop(start + 0.5)
        }
      }
      seen = seq
    },
    close: () => void ctx.close(),
  }
}
