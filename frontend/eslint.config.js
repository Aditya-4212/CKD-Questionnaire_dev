// Lint: React's rules of hooks (hooks only at the top of components, never after an early return) and
// TypeScript's recommended checks. Run with: npm run lint
import js from "@eslint/js";
import tseslint from "typescript-eslint";
import reactHooks from "eslint-plugin-react-hooks";

export default tseslint.config(
  { ignores: ["dist", "node_modules"] },
  {
    files: ["src/**/*.{ts,tsx}"],
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    plugins: { "react-hooks": reactHooks },
    rules: {
      "react-hooks/rules-of-hooks": "error",
      "react-hooks/exhaustive-deps": "off", // effects deliberately run on chosen values only (as in earlier versions)
      "@typescript-eslint/no-explicit-any": "off", // server JSON is typed as Json (see src/types.ts)
      "@typescript-eslint/no-unused-expressions": "off", // `cond && action()` handlers, used throughout
    },
  },
);
