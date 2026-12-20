<template>
  <div class="sign-wrap" :class="{ 'is-signed': signed }">
    <div class="sign-stage">
      <canvas
        ref="canvas"
        class="sign-canvas"
        @pointerdown="startDraw"
        @pointermove="draw"
        @pointerup="endDraw"
        @pointercancel="endDraw"
      ></canvas>
      <div v-if="!hasInk" class="sign-placeholder">请在此处手写签名</div>
      <div class="sign-baseline"></div>
    </div>
    <div class="sign-bar">
      <span class="sign-status" :class="{ on: signed }">
        {{ statusText }}
      </span>
      <div class="sign-actions">
        <el-button size="small" link :disabled="!hasInk" @click="undo">撤销一笔</el-button>
        <el-button size="small" link type="primary" :disabled="!hasInk" @click="clear">清除重签</el-button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = defineProps({
  minLength: { type: Number, default: 80 },
})
const emit = defineEmits(['change'])

const INK = '#1f2937'
const BASE_WIDTH = 2.8
const MIN_WIDTH = 1.5
const MAX_WIDTH = 3.4
const PADDING = 12

const canvas = ref(null)
const strokes = ref([])
const inkLength = ref(0)
let ctx = null
let dpr = 1
let drawing = false
let current = null

const hasInk = computed(() => strokes.value.length > 0)
const signed = computed(() => inkLength.value >= props.minLength)
const statusText = computed(() => {
  if (signed.value) return '已签名，可以提交'
  if (hasInk.value) return '签名内容太短，请完整签名'
  return '请在框内手写签名'
})

watch(signed, (v) => emit('change', v))

function setup() {
  const el = canvas.value
  if (!el) return
  dpr = window.devicePixelRatio || 1
  const rect = el.getBoundingClientRect()
  el.width = Math.max(1, Math.floor(rect.width * dpr))
  el.height = Math.max(1, Math.floor(rect.height * dpr))
  ctx = el.getContext('2d')
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
}

function pos(e) {
  const rect = canvas.value.getBoundingClientRect()
  return { x: e.clientX - rect.left, y: e.clientY - rect.top }
}

function widthFor(prev, point) {
  const dist = Math.hypot(point.x - prev.x, point.y - prev.y)
  const dt = Math.max(1, point.t - prev.t)
  const speed = dist / dt
  const target = Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, BASE_WIDTH - speed * 0.45))
  return prev.w * 0.6 + target * 0.4
}

// 相邻点用中点 + 二次曲线连接，笔迹更顺滑；逐段单独描边以便按速度变化线宽
function drawSegment(g, points, i) {
  const a = points[i - 1]
  const b = points[i]
  g.beginPath()
  g.lineWidth = (a.w + b.w) / 2
  if (i === 1) {
    g.moveTo(a.x, a.y)
    g.lineTo((a.x + b.x) / 2, (a.y + b.y) / 2)
    return
  }
  const p = points[i - 2]
  g.moveTo((p.x + a.x) / 2, (p.y + a.y) / 2)
  if (i === points.length - 1) g.quadraticCurveTo(a.x, a.y, b.x, b.y)
  else g.quadraticCurveTo(a.x, a.y, (a.x + b.x) / 2, (a.y + b.y) / 2)
}

function drawStroke(g, points) {
  if (!points.length) return
  g.lineCap = 'round'
  g.lineJoin = 'round'
  g.strokeStyle = INK
  g.fillStyle = INK
  if (points.length === 1) {
    g.beginPath()
    g.arc(points[0].x, points[0].y, points[0].w / 2, 0, Math.PI * 2)
    g.fill()
    return
  }
  for (let i = 1; i < points.length; i++) {
    drawSegment(g, points, i)
    g.stroke()
  }
}

function render() {
  if (!ctx) return
  const el = canvas.value
  ctx.clearRect(0, 0, el.width / dpr, el.height / dpr)
  for (const stroke of strokes.value) drawStroke(ctx, stroke)
}

function measure() {
  let total = 0
  for (const stroke of strokes.value) {
    for (let i = 1; i < stroke.length; i++) {
      total += Math.hypot(stroke[i].x - stroke[i - 1].x, stroke[i].y - stroke[i - 1].y)
    }
  }
  inkLength.value = total
}

function startDraw(e) {
  if (!ctx || (e.pointerType === 'mouse' && e.button !== 0)) return
  e.preventDefault()
  canvas.value.setPointerCapture?.(e.pointerId)
  drawing = true
  const p = pos(e)
  current = [{ x: p.x, y: p.y, w: BASE_WIDTH, t: e.timeStamp }]
  strokes.value.push(current)
  drawStroke(ctx, current)
}

function draw(e) {
  if (!drawing || !ctx) return
  e.preventDefault()
  const p = pos(e)
  const last = current[current.length - 1]
  const dist = Math.hypot(p.x - last.x, p.y - last.y)
  if (dist < 1.2) return
  const point = { x: p.x, y: p.y, w: 0, t: e.timeStamp }
  point.w = widthFor(last, point)
  current.push(point)
  inkLength.value += dist
  drawSegment(ctx, current, current.length - 1)
  ctx.stroke()
}

function endDraw() {
  if (!drawing) return
  drawing = false
  current = null
  measure()
  render()
}

function undo() {
  strokes.value.pop()
  measure()
  render()
}

function clear() {
  strokes.value = []
  inkLength.value = 0
  render()
}

function inkBounds() {
  let minX = Infinity
  let minY = Infinity
  let maxX = -Infinity
  let maxY = -Infinity
  for (const stroke of strokes.value) {
    for (const p of stroke) {
      minX = Math.min(minX, p.x)
      minY = Math.min(minY, p.y)
      maxX = Math.max(maxX, p.x)
      maxY = Math.max(maxY, p.y)
    }
  }
  return { minX, minY, maxX, maxY }
}

// 只导出笔迹所在区域（透明底），签名图片更小、归档后显示更清晰
function toDataURL() {
  if (!signed.value) return ''
  const { minX, minY, maxX, maxY } = inkBounds()
  const w = maxX - minX + PADDING * 2
  const h = maxY - minY + PADDING * 2
  const scale = Math.min(dpr, 2, 1200 / w)
  const out = document.createElement('canvas')
  out.width = Math.round(w * scale)
  out.height = Math.round(h * scale)
  const g = out.getContext('2d')
  g.setTransform(scale, 0, 0, scale, (PADDING - minX) * scale, (PADDING - minY) * scale)
  for (const stroke of strokes.value) drawStroke(g, stroke)
  return out.toDataURL('image/png')
}

function resize() {
  const el = canvas.value
  if (!el) return
  const width = el.getBoundingClientRect().width
  if (width > 0 && Math.abs(width * dpr - el.width) > 2) {
    setup()
    render()
  }
}

let observer = null
onMounted(() => {
  setup()
  observer = new ResizeObserver(resize)
  if (canvas.value) observer.observe(canvas.value)
  window.addEventListener('resize', resize)
})

onBeforeUnmount(() => {
  if (observer) observer.disconnect()
  window.removeEventListener('resize', resize)
})

defineExpose({ clear, undo, toDataURL, signed })
</script>

<style scoped>
.sign-wrap {
  border: 1px dashed #c7d2e5;
  border-radius: 10px;
  background: #fbfdff;
  overflow: hidden;
  transition: border-color 0.15s, background 0.15s;
}
.sign-wrap.is-signed {
  border-color: #9fc2f5;
  background: #fff;
}
.sign-stage {
  position: relative;
}
.sign-canvas {
  display: block;
  width: 100%;
  height: 190px;
  touch-action: none;
  user-select: none;
  cursor: crosshair;
}
.sign-placeholder {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #b3bdd0;
  font-size: 15px;
  letter-spacing: 2px;
  pointer-events: none;
}
.sign-baseline {
  position: absolute;
  left: 8%;
  right: 8%;
  bottom: 24%;
  border-top: 1px dashed #e4eaf5;
  pointer-events: none;
}
.sign-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 4px 10px 6px;
  border-top: 1px dashed #e2e8f3;
}
.sign-status {
  font-size: 12px;
  color: #909399;
}
.sign-status.on {
  color: #2f6feb;
}
.sign-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}
@media (max-width: 480px) {
  .sign-canvas {
    height: 160px;
  }
}
</style>
