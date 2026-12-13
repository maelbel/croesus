<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import { isTauri } from '@tauri-apps/api/core'
import { useAmountsStore } from '../../stores/amounts'
import { useScopeStore } from '../../stores/scope'
import { fileDate, saveFile } from '../../lib/download'
import { formatDate } from '../../lib/format'
import {
  canShareFile,
  shareCanvas,
  shareCaption,
  shareFile,
  shareName,
  type ShareFormat,
} from '../../lib/chartShare'

// The share icon of one Dashboard widget or Insights chart, and its dialog (#176): a preview of the
// picture, "Hide amounts", PNG or PDF, Download and (where the device has one) its share sheet.
const props = defineProps<{
  /** The card to picture. */
  target: HTMLElement | null
  /** The card's title, for the dialog and the PDF's properties. */
  name: string
  /** The file name's middle part, e.g. "trend-chart". */
  slug: string
}>()

const { t } = useI18n()
const toast = useToast()
const amounts = useAmountsStore()
const scope = useScopeStore()

const open = ref(false)
const hideAmounts = ref(false)
const format = ref<ShareFormat>('png')
const canvas = ref<HTMLCanvasElement | null>(null)
const preview = ref<string | null>(null)
const busy = ref(false)
const shareable = ref(false)

const formats = [
  { label: 'PNG', value: 'png' },
  { label: 'PDF', value: 'pdf' },
]

const fileName = computed(() => shareName(props.slug, scope.scope, scope.available, fileDate(), format.value))

function captionStyle() {
  const probe = document.createElement('span')
  probe.className = 'text-muted'
  document.body.appendChild(probe)
  const color = getComputedStyle(probe).color
  probe.remove()
  const body = getComputedStyle(document.body)
  return { background: body.backgroundColor, color, fontFamily: body.fontFamily }
}

/** Two frames, so the charts have redrawn with (or without) their amounts before the picture. */
function redrawn(): Promise<void> {
  return nextTick().then(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))))
}

let run = 0
async function render() {
  const card = props.target
  if (!open.value || !card) return
  const mine = ++run
  busy.value = true
  try {
    amounts.setHidden(hideAmounts.value)
    await redrawn()
    const caption = shareCaption(
      { household: t('shareChart.captionHousehold'), mine: t('shareChart.captionMine'), hidden: t('shareChart.captionHidden') },
      scope.scope,
      scope.available,
      formatDate(new Date().toISOString()),
      hideAmounts.value,
    )
    const drawn = await shareCanvas(card, caption, captionStyle())
    if (mine !== run) return
    canvas.value = drawn
    if (preview.value) URL.revokeObjectURL(preview.value)
    const png = await shareFile(drawn, 'png', props.name)
    preview.value = URL.createObjectURL(png)
    shareable.value = canShareFile(new File([png], fileName.value, { type: png.type }), isTauri())
  } catch {
    if (mine === run) toast.add({ title: t('shareChart.failed'), color: 'rust' })
  } finally {
    if (mine === run) busy.value = false
  }
}

watch(open, (value) => {
  if (value) {
    render()
    return
  }
  run++
  amounts.setHidden(false)
  hideAmounts.value = false
  canvas.value = null
  if (preview.value) URL.revokeObjectURL(preview.value)
  preview.value = null
})
watch(hideAmounts, render)
onBeforeUnmount(() => {
  if (open.value) amounts.setHidden(false)
  if (preview.value) URL.revokeObjectURL(preview.value)
})

async function file(): Promise<File | null> {
  if (!canvas.value) return null
  const blob = await shareFile(canvas.value, format.value, props.name)
  return new File([blob], fileName.value, { type: blob.type })
}

async function download() {
  try {
    const made = await file()
    if (made) await saveFile(made.name, made)
  } catch {
    toast.add({ title: t('shareChart.failed'), color: 'rust' })
  }
}

async function share() {
  try {
    const made = await file()
    if (made) await navigator.share({ files: [made], title: props.name })
  } catch (error) {
    // Closing the share sheet without picking anything isn't a failure.
    if (!(error instanceof DOMException && error.name === 'AbortError')) toast.add({ title: t('shareChart.failed'), color: 'rust' })
  }
}
</script>

<template>
  <UButton
    data-share-hide
    :aria-label="t('shareChart.open')"
    icon="i-lucide-share-2"
    color="neutral"
    variant="ghost"
    size="xs"
    @click="open = true"
  />
  <UModal v-model:open="open" :title="t('shareChart.title', { name })" :ui="{ content: 'sm:max-w-3xl' }">
    <template #body>
      <div class="flex flex-col gap-5">
        <div class="neu-inset flex min-h-48 items-center justify-center overflow-hidden p-3">
          <img v-if="preview" :src="preview" :alt="t('shareChart.previewAlt')" class="max-h-[60vh] max-w-full object-contain" :class="busy ? 'opacity-50' : ''">
          <span v-else class="text-sm text-muted">{{ t('shareChart.preparing') }}</span>
        </div>
        <div class="flex flex-wrap items-end gap-x-8 gap-y-4">
          <USwitch v-model="hideAmounts" :label="t('shareChart.hideAmounts')" :description="t('shareChart.hideAmountsHelp')" :disabled="busy" />
          <UFormField :label="t('shareChart.formatLabel')">
            <URadioGroup v-model="format" :items="formats" orientation="horizontal" />
          </UFormField>
        </div>
      </div>
    </template>
    <template #footer>
      <div class="flex flex-1 justify-end gap-2.5">
        <UButton v-if="shareable" icon="i-lucide-share" color="neutral" variant="outline" :disabled="busy || !canvas" @click="share">
          {{ t('shareChart.share') }}
        </UButton>
        <UButton icon="i-lucide-download" color="primary" :disabled="busy || !canvas" @click="download">
          {{ t('shareChart.download') }}
        </UButton>
      </div>
    </template>
  </UModal>
</template>
