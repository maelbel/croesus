<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Category } from '../../api/types'
import { useCategoriesStore } from '../../stores/categories'
import { useCashflowStore } from '../../stores/cashflow'
import { useEnvelopesStore } from '../../stores/envelopes'
import { useDeleteAction } from '../../composables/useDeleteAction'
import { categoryName, categoryTotal, categoryTree, envelopeFor } from '../../lib/categories'
import { errorMessage } from '../../lib/errors'
import { formatCurrency } from '../../lib/format'
import EllipsisMenu from '../EllipsisMenu.vue'

// Categories & rules' left column, as the artboard draws it: each category with its total this
// month (a parent's takes its subcategories'), and the envelope each subcategory fills. Adding,
// renaming and deleting stay in each row's menu.
const props = defineProps<{ totals: Map<number | null, number> }>()

const { t, te } = useI18n()
const toast = useToast()
const categoriesStore = useCategoriesStore()
const cashflowStore = useCashflowStore()
const envelopesStore = useEnvelopesStore()
const remove = useDeleteAction('category')

const name = (category: Category) => categoryName(category, t, te)
// The design writes amounts without a sign: spending and income alike.
const total = (category: Category) => formatCurrency(Math.abs(categoryTotal(category, categoriesStore.categories, props.totals)))
const groups = computed(() =>
  categoryTree(categoriesStore.categories).map(({ parent, children }) => ({
    parent,
    total: total(parent),
    children: children.map((category) => ({
      category,
      total: total(category),
      envelope: envelopeFor(category, envelopesStore.envelopes),
    })),
  })),
)

const editingId = ref<number | null>(null)
const editingName = ref('')
const addingUnder = ref<number | null | undefined>(undefined) // undefined: not adding, null: top level
const newName = ref('')

function startRename(category: Category) {
  editingId.value = category.id
  editingName.value = name(category)
}

async function run(action: () => Promise<unknown>) {
  try {
    await action()
  } catch (error) {
    toast.add({ title: t('entities.category.saveError'), description: errorMessage(error), color: 'rust' })
  }
}

async function saveRename() {
  const id = editingId.value
  const value = editingName.value.trim()
  editingId.value = null
  if (id !== null && value) await run(() => categoriesStore.renameCategory(id, value))
}

async function saveNew() {
  const parent = addingUnder.value
  const value = newName.value.trim()
  addingUnder.value = undefined
  newName.value = ''
  if (parent !== undefined && value) await run(() => categoriesStore.createCategory(value, parent))
}

function startAdding(parentId: number | null) {
  addingUnder.value = parentId
  newName.value = ''
}

function deleteCategory(category: Category) {
  return remove(t('categories.deleteConfirm', { name: name(category) }), async () => {
    await categoriesStore.deleteCategory(category.id)
    await cashflowStore.refreshAfterCategorizing()
  })
}

function menu(category: Category) {
  return [
    { label: t('categories.rename'), icon: 'i-lucide-pencil', onSelect: () => startRename(category) },
    ...(category.parent_id === null
      ? [{ label: t('categories.addSub'), icon: 'i-lucide-plus', onSelect: () => startAdding(category.id) }]
      : []),
    { label: t('common.delete'), icon: 'i-lucide-trash-2', color: 'rust' as const, onSelect: () => deleteCategory(category) },
  ]
}
</script>

<template>
  <section aria-labelledby="categories-title" class="neu-surface min-w-0 flex-[1_1_380px] bg-default pt-2 pb-3">
    <div class="flex items-baseline justify-between px-5 pt-4 pb-1.5">
      <h2 id="categories-title" class="text-lg font-extrabold">{{ t('categories.title') }}</h2>
      <UButton variant="link" size="sm" class="min-h-11 font-bold" @click="startAdding(null)">{{ t('common.add') }}</UButton>
    </div>

    <form v-if="addingUnder === null" class="flex gap-2 px-5 py-2" @submit.prevent="saveNew">
      <UInput v-model="newName" autofocus size="sm" class="flex-1" :placeholder="t('categories.newPlaceholder')" @keydown.esc="addingUnder = undefined" />
      <UButton type="submit" size="sm">{{ t('common.add') }}</UButton>
    </form>

    <div v-for="{ parent, total: parentTotal, children } in groups" :key="parent.id" class="px-5 py-2">
      <div class="flex items-center gap-3 py-1.5 text-[15px] font-extrabold">
        <form v-if="editingId === parent.id" class="flex flex-1 gap-2" @submit.prevent="saveRename">
          <UInput v-model="editingName" autofocus size="xs" class="flex-1" @keydown.esc="editingId = null" />
          <UButton type="submit" size="xs">{{ t('common.save') }}</UButton>
        </form>
        <span v-else class="min-w-0 flex-1 truncate">{{ name(parent) }}</span>
        <span class="flex-none">{{ parentTotal }}</span>
        <EllipsisMenu :items="menu(parent)" size="xs" />
      </div>

      <div
        v-for="child in children"
        :key="child.category.id"
        class="flex items-center gap-2.5 border-l border-accented py-1.5 pl-4 text-sm"
      >
        <form v-if="editingId === child.category.id" class="flex flex-1 gap-2" @submit.prevent="saveRename">
          <UInput v-model="editingName" autofocus size="xs" class="flex-1" @keydown.esc="editingId = null" />
          <UButton type="submit" size="xs">{{ t('common.save') }}</UButton>
        </form>
        <span v-else class="min-w-0 flex-1 truncate">{{ name(child.category) }}</span>
        <RouterLink
          v-if="child.envelope"
          :to="{ name: 'envelope', params: { id: child.envelope.id } }"
          :aria-label="t('categories.fillsEnvelope', { envelope: child.envelope.name })"
          class="flex-none rounded-full bg-primary/12 px-2 py-0.5 text-xs font-bold text-primary no-underline"
        >
          {{ child.envelope.name }}
        </RouterLink>
        <span class="min-w-21 flex-none text-right text-toned">{{ child.total }}</span>
        <EllipsisMenu :items="menu(child.category)" size="xs" />
      </div>

      <form v-if="addingUnder === parent.id" class="flex gap-2 border-l border-accented py-1.5 pl-4" @submit.prevent="saveNew">
        <UInput v-model="newName" autofocus size="xs" class="flex-1" :placeholder="t('categories.newSubPlaceholder')" @keydown.esc="addingUnder = undefined" />
        <UButton type="submit" size="xs">{{ t('common.add') }}</UButton>
      </form>
    </div>
  </section>
</template>
