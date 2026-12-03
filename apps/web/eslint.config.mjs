import next from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const config = [
  ...next,
  ...nextTs,
  {
    rules: {
      // Images are a static SVG logo and a locally generated QR data URL; the
      // standalone build does not use the Next image optimizer.
      "@next/next/no-img-element": "off",
    },
  },
  { ignores: [".next/**", ".next-e2e/**", "node_modules/**", "playwright-report/**", "test-results/**", "src/lib/api-types.ts", "next-env.d.ts", "public/sw.js"] },
];
export default config;
