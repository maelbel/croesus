<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useToast } from '@nuxt/ui/composables'
import type { Category } from '../../api/types'
import { useCategoriesStore } from '../../stores/categories'
import { useCashflowStore } from '../../stores/cashflow'
import { useDeleteAction } from '../../composables/useDeleteAction'
import { categoryName, categoryTree } from '../../lib/categories'
import { errorMessage } from '../../lib/errors'
import EllipsisMenu from '../EllipsisMenu.vue'

const { t, te } = useI18n()
const toast = useToast()
const categoriesStore = useCategoriesStore()
const cashflowStore = useCashflowStore()
const remove = useDeleteAction('category')

const tree = computed(() => categoryTree(categoriesStore.categories))
const name = (category: Category) => categoryName(category, t, te)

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
  <section class="flex flex-col gap-3">
    <div class="flex items-center justify-between gap-3">
      <h2 class="text-lg font-bold">{{ t('categories.title') }}</h2>
      <UButton size="sm" variant="outline" color="neutral" icon="i-lucide-plus" @click="startAdding(null)">
        {{ t('categories.add') }}
      </UButton>
    </div>

    <form v-if="addingUnder === null" class="flex gap-2" @submit.prevent="saveNew">
      <UInput v-model="newName" autofocus size="sm" class="flex-1" :placeholder="t('categories.newPlaceholder')" />
      <UButton type="submit" size="sm">{{ t('common.add') }}</UButton>
    </form>

    <ul class="neu-surface flex flex-col divide-y divide-default bg-default">
      <li v-for="{ parent, children } in tree" :key="parent.id" class="flex flex-col px-4 py-2.5">
        <template v-for="category in [parent, ...children]" :key="category.id">
          <div class="flex items-center gap-2 py-1" :class="category.parent_id === null ? '' : 'pl-5'">
            <form v-if="editingId === category.id" class="flex flex-1 gap-2" @submit.prevent="saveRename">
              <UInput v-model="editingName" autofocus size="xs" class="flex-1" @keydown.esc="editingId = null" />
              <UButton type="submit" size="xs">{{ t('common.save') }}</UButton>
            </form>
            <span v-else class="flex-1 truncate" :class="category.parent_id === null ? 'text-[15px] font-semibold' : 'text-sm'">
              {{ name(category) }}
            </span>
            <EllipsisMenu :items="menu(category)" size="xs" />
          </div>
        </template>
        <form v-if="addingUnder === parent.id" class="flex gap-2 py-1 pl-5" @submit.prevent="saveNew">
          <UInput v-model="newName" autofocus size="xs" class="flex-1" :placeholder="t('categories.newSubPlaceholder')" @keydown.esc="addingUnder = undefined" />
          <UButton type="submit" size="xs">{{ t('common.add') }}</UButton>
        </form>
      </li>
    </ul>
  </section>
</template>
