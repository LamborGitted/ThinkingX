import { defineConfig } from 'vitest/config'

// Unit tests are pure functions: no DOM, no dev server, no fixture.
export default defineConfig({
  test: {
    include: ['tests-unit/**/*.spec.ts'],
  },
})
