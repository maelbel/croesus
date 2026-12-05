import { onMounted } from 'vue'
import { useCategoriesStore } from '../stores/categories'

/** Loads the categories once (the first request also creates the default set), for any page that
 * shows or picks them. */
export function useCategories(options: { withRules?: boolean } = {}) {
  const store = useCategoriesStore()
  onMounted(() => {
    if (!store.loaded) store.fetchCategories()
    if (options.withRules) store.fetchRules()
  })
  return store
}
