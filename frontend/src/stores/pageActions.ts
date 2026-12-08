import { defineStore } from 'pinia'
import { ref } from 'vue'

export const usePageActionStore = defineStore('pageActions', () => {
  const label = ref<string | null>(null)
  const action = ref<(() => void) | null>(null)
  // An optional leading icon, e.g. Pulse's "Import statement" download arrow.
  const icon = ref<string | null>(null)
  // A secondary, less prominent button rendered just before the primary one — e.g. the
  // dashboard's "Edit layout"/"Done" toggle next to its "Add widget" primary action.
  const secondaryLabel = ref<string | null>(null)
  const secondaryAction = ref<(() => void) | null>(null)

  function setPrimaryAction(newLabel: string, newAction: () => void, newIcon: string | null = null) {
    label.value = newLabel
    action.value = newAction
    icon.value = newIcon
  }

  function clearPrimaryAction() {
    label.value = null
    action.value = null
    icon.value = null
  }

  function setSecondaryAction(newLabel: string, newAction: () => void) {
    secondaryLabel.value = newLabel
    secondaryAction.value = newAction
  }

  function clearSecondaryAction() {
    secondaryLabel.value = null
    secondaryAction.value = null
  }

  return {
    label,
    action,
    icon,
    setPrimaryAction,
    clearPrimaryAction,
    secondaryLabel,
    secondaryAction,
    setSecondaryAction,
    clearSecondaryAction,
  }
})
