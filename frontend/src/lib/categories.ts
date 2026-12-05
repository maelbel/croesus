import type { Category } from '../api/types'

type Translate = (key: string) => string
type HasTranslation = (key: string) => boolean

/** A category's own name: the user's name when set, else its default's translation. */
export function categoryName(category: Category, t: Translate, te: HasTranslation): string {
  if (category.name) return category.name
  if (category.key) {
    // Locale keys use "-" for the hierarchy: vue-i18n would read a dot as nesting.
    const key = `categoryNames.${category.key.replace('.', '-')}`
    return te(key) ? t(key) : category.key
  }
  return '—'
}

/** "Food › Groceries" for a subcategory, "Food" for a top-level one. */
export function categoryPath(
  category: Category,
  byId: Map<number, Category>,
  t: Translate,
  te: HasTranslation,
): string {
  const parent = category.parent_id !== null ? byId.get(category.parent_id) : undefined
  const own = categoryName(category, t, te)
  return parent ? `${categoryName(parent, t, te)} › ${own}` : own
}

export interface CategoryOption {
  label: string
  value: number
  /** Indented under its parent in pickers. */
  depth: 0 | 1
}

/** Picker options in tree order: each parent followed by its children (the API's order). */
export function categoryOptions(categories: Category[], t: Translate, te: HasTranslation): CategoryOption[] {
  return categories.map((category) => ({
    label: categoryName(category, t, te),
    value: category.id,
    depth: category.parent_id === null ? 0 : 1,
  }))
}

/** The categories as parents, each with its children, keeping the API's order. */
export function categoryTree(categories: Category[]): { parent: Category; children: Category[] }[] {
  return categories
    .filter((category) => category.parent_id === null)
    .map((parent) => ({ parent, children: categories.filter((c) => c.parent_id === parent.id) }))
}
