<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import type { Envelope } from '../api/types'
import { useCategories } from '../composables/useCategories'
import { usePageAction } from '../composables/usePageAction'
import { usePageTitle } from '../composables/usePageTitle'
import { useEnvelopesStore } from '../stores/envelopes'
import { usePayeesStore } from '../stores/payees'
import EnvelopeDetails from '../components/envelopes/EnvelopeDetails.vue'
import EnvelopeFormModal from '../components/envelopes/EnvelopeFormModal.vue'
import EnvelopesList from '../components/envelopes/EnvelopesList.vue'
import PageLoadingSkeleton from '../components/PageLoadingSkeleton.vue'

// Wealth › Envelopes, as the artboard draws it: the envelopes, and the selected one's details beside
// them (below them on narrow screens). /envelopes/:id selects an envelope, so links to it keep
// working; without one, the first envelope is shown.
const props = defineProps<{ id?: string }>()

const { t } = useI18n()
const router = useRouter()
const envelopesStore = useEnvelopesStore()
const payeesStore = usePayeesStore()
useCategories()
if (!payeesStore.loaded) payeesStore.fetchAll()

const envelopes = computed(() => envelopesStore.envelopes)
const initialLoading = computed(() => envelopesStore.loading && envelopes.value.length === 0)

usePageTitle(
  () => {
    const count = envelopes.value.length
    if (!count) return t('router.envelopes.kicker')
    const linked = envelopes.value.filter((envelope) => envelope.linked).length
    return t('envelopes.kicker', { count, linked }, count)
  },
  () => t('router.envelopes.title'),
)

const form = ref<InstanceType<typeof EnvelopeFormModal> | null>(null)
usePageAction(() => t('envelopes.newEnvelope'), () => form.value?.openCreate())

const sorted = computed(() => [...envelopes.value].sort((a, b) => a.name.localeCompare(b.name)))
const selected = computed<Envelope | null>(() => envelopes.value.find((e) => String(e.id) === props.id) ?? sorted.value[0] ?? null)
// A bad or deleted id in the URL falls back to the list.
watch(
  () => [props.id, envelopes.value.length, envelopesStore.loading] as const,
  ([id, , loading]) => {
    if (id && !loading && envelopes.value.length && !envelopes.value.some((e) => String(e.id) === id)) router.replace({ name: 'envelopes' })
  },
  { immediate: true },
)

const details = ref<HTMLElement | null>(null)
function select(envelope: Envelope) {
  router.replace({ name: 'envelope', params: { id: String(envelope.id) } })
  // On a narrow screen the details sit below the list: bring them into view.
  if (window.matchMedia('(max-width: 1000px)').matches) nextTick(() => details.value?.scrollIntoView({ block: 'start', behavior: 'smooth' }))
}
</script>

<template>
  <div class="flex flex-col gap-6">
    <EnvelopeFormModal ref="form" @created="select" />

    <PageLoadingSkeleton v-if="initialLoading" />

    <div v-else-if="envelopes.length" class="flex flex-wrap items-start gap-5">
      <EnvelopesList :envelopes="envelopes" :selected-id="selected?.id ?? null" @select="select" />
      <div ref="details" class="flex min-w-0 flex-[999_1_600px] scroll-mt-20">
        <EnvelopeDetails v-if="selected" :key="selected.id" :envelope="selected" @edit="form?.openEdit($event)" />
      </div>
    </div>

    <UEmpty v-else icon="i-lucide-mail" :title="t('envelopes.emptyTitle')" :description="t('envelopes.emptyDescription')" class="neu-inset" />
  </div>
</template>
