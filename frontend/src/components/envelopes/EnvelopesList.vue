<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Envelope } from '../../api/types'
import { useEnvelopeText } from '../../composables/useEnvelopeText'
import { envelopeFigures } from '../../lib/envelopes'

// The envelopes, as the artboard lists them: name and how it stands, where it's filled from, and the
// bar (red when over). The selected one is outlined; choosing one shows its details.
const props = defineProps<{ envelopes: Envelope[]; selectedId: number | null }>()
const emit = defineEmits<{ select: [envelope: Envelope] }>()

const { t } = useI18n()
const { noteText, sourceText } = useEnvelopeText()

const rows = computed(() =>
  [...props.envelopes]
    .sort((a, b) => a.name.localeCompare(b.name))
    .map((envelope) => {
      const figures = envelopeFigures(envelope)
      return { envelope, figures, note: noteText(figures), source: sourceText(envelope) }
    }),
)
</script>

<template>
  <section :aria-label="t('envelopes.listLabel')" class="neu-surface min-w-0 flex-[1_1_340px] bg-default py-4">
    <button
      v-for="row in rows"
      :key="row.envelope.id"
      type="button"
      :aria-pressed="row.envelope.id === selectedId"
      class="block w-full cursor-pointer border-l-[3px] px-5 py-4 text-left"
      :class="row.envelope.id === selectedId ? 'border-primary bg-accented' : 'border-transparent hover:bg-accented/50'"
      @click="emit('select', row.envelope)"
    >
      <span class="flex justify-between gap-3">
        <span class="min-w-0 truncate text-[15px] font-bold">{{ row.envelope.name }}</span>
        <span class="flex-none text-[13px] font-bold whitespace-nowrap" :class="row.figures.over ? 'text-rust' : ''">{{ row.note }}</span>
      </span>
      <span class="block truncate text-[13px] text-muted">{{ row.source }}</span>
      <span class="mt-2.5 block h-1.5 overflow-hidden rounded-full bg-default">
        <span class="block h-1.5" :class="row.figures.over ? 'bg-rust' : 'bg-primary'" :style="{ width: `${row.figures.ratio * 100}%` }" />
      </span>
    </button>
  </section>
</template>
