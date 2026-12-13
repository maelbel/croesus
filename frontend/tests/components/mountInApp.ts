import { defineComponent, h, type Component } from 'vue'
import { mount } from '@vue/test-utils'
import type { Pinia } from 'pinia'
import ui from '@nuxt/ui/vue-plugin'
import UApp from '@nuxt/ui/components/App.vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { i18n } from '../../src/i18n'
import { routes } from '../../src/router'

/** Mounts a component as the app does: inside UApp (its tooltip and toast providers), with Nuxt UI,
 * i18n, the app's routes and the given Pinia. */
export function mountInApp(component: Component, props: Record<string, unknown>, pinia: Pinia) {
  // The app's own routes, so links by name resolve; nothing navigates, so no page is loaded.
  const router = createRouter({ history: createMemoryHistory(), routes })
  const Root = defineComponent({ render: () => h(UApp, null, () => h(component, props)) })
  return mount(Root, { global: { plugins: [pinia, ui, i18n, router] }, attachTo: document.body })
}
