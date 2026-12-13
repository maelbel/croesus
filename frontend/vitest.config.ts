import { defineConfig } from 'vitest/config'
import vue from '@vitejs/plugin-vue'
import ui from '@nuxt/ui/vite'
import appConfig from './app.config.ts'

// Two projects. The unit tests (tests/*.spec.ts) stay standalone: store- and lib-level, they don't
// compile .vue files or need the @nuxt/ui build plugin. The component tests (tests/components/)
// mount real components, so they get both, like vite.config.ts.
export default defineConfig({
  test: {
    projects: [
      {
        test: {
          name: 'unit',
          environment: 'jsdom',
          include: ['tests/*.spec.ts'],
        },
      },
      {
        plugins: [
          vue(),
          ui({
            ui: appConfig.ui,
            theme: { colors: ['moss', 'rust', 'warning'] },
          }),
        ],
        define: { __APP_VERSION__: JSON.stringify('test') },
        test: {
          name: 'components',
          environment: 'jsdom',
          include: ['tests/components/**/*.spec.ts'],
          setupFiles: ['tests/components/setup.ts'],
          server: { deps: { inline: ['@nuxt/ui'] } },
        },
      },
    ],
  },
})
