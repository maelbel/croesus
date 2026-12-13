<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import { hasExtension, IMPORT_EXTENSIONS } from '../../lib/imports'

// "Drop a bank export here", as the Imports artboard draws it: drop a file on the card, or choose
// one. Either way the file goes to the import (`file`), which previews it before anything is saved.
// `title` and `hint` (already translated) replace the bank file's words, for another kind of file;
// `extensions`, the files it takes (OFX, QFX and CSV by default).
const props = withDefaults(defineProps<{ title?: string; hint?: string; extensions?: readonly string[] }>(), {
  title: undefined,
  hint: undefined,
  extensions: () => IMPORT_EXTENSIONS,
})
const emit = defineEmits<{ file: [file: File] }>()

const { t } = useI18n()
const toast = useToast()
const input = ref<HTMLInputElement | null>(null)
const dragging = ref(false)

function take(file: File | undefined) {
  if (!file) return
  if (!hasExtension(file.name, props.extensions)) {
    toast.add({ title: t('imports.unsupportedFile', { file: file.name }), color: 'rust' })
    return
  }
  emit('file', file)
}

function onDrop(event: DragEvent) {
  dragging.value = false
  take(event.dataTransfer?.files[0])
}

function onPicked(event: Event) {
  const target = event.target as HTMLInputElement
  take(target.files?.[0])
  target.value = '' // the same file can be chosen again
}
</script>

<template>
  <section
    aria-labelledby="import-drop-title"
    class="flex flex-wrap items-center gap-5 rounded-2xl border-[1.5px] border-dashed bg-elevated p-7 transition-colors"
    :class="dragging ? 'border-primary' : 'border-accented'"
    @dragenter.prevent="dragging = true"
    @dragover.prevent="dragging = true"
    @dragleave.prevent="dragging = false"
    @drop.prevent="onDrop"
  >
    <span aria-hidden="true" class="flex size-14 flex-none items-center justify-center rounded-2xl bg-accented text-primary">
      <UIcon name="i-lucide-download" class="size-6.5" />
    </span>
    <div class="min-w-0 flex-[1_1_320px]">
      <h2 id="import-drop-title" class="text-lg font-extrabold">{{ props.title ?? t('imports.dropTitle') }}</h2>
      <p class="mt-0.5 text-sm text-muted">{{ props.hint ?? t('imports.dropHint') }}</p>
    </div>
    <UButton class="min-h-11 rounded-full px-4.5 font-extrabold" @click="input?.click()">{{ t('imports.chooseFile') }}</UButton>
    <input ref="input" type="file" :accept="props.extensions.join(',')" class="sr-only" tabindex="-1" aria-hidden="true" @change="onPicked">
  </section>
</template>
