import js from '@eslint/js'
import globals from 'globals'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
import { defineConfig, globalIgnores } from 'eslint/config'

export default defineConfig([
  globalIgnores(['dist', 'coverage']),
  {
    files: ['**/*.{js,jsx}'],
    extends: [
      js.configs.recommended,
      reactHooks.configs.flat.recommended,
      reactRefresh.configs.vite,
    ],
    languageOptions: {
      globals: globals.browser,
      parserOptions: { ecmaFeatures: { jsx: true } },
    },
    rules: {
      // Every view loads its data on mount and shows a loading state straight
      // away, which is exactly the pattern this React Compiler advisory flags.
      // The alternative (use() with a Suspense data source) needs the API client
      // rewritten around promises, which would break the verified fetch layer.
      'react-hooks/set-state-in-effect': 'off',
    },
  },
  {
    // Test and tooling files run in Node, not the browser.
    files: ['tests/**/*.{js,mjs}', 'qa/**/*.mjs'],
    languageOptions: { globals: { ...globals.node } },
  },
])
