import { defineStore } from 'pinia'
import { ref } from 'vue'

/** "Hide amounts" (#176): while on, every currency amount the format helpers write is dots. The
 * share dialog turns it on for its preview and file, and off when it closes. Being a store, every
 * component that formats an amount redraws when it changes. */
export const useAmountsStore = defineStore('amounts', () => {
  const hidden = ref(false)

  function setHidden(value: boolean) {
    hidden.value = value
  }

  return { hidden, setHidden }
})
