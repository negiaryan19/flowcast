import { readFileSync } from "node:fs";
import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

const pkg = JSON.parse(
  readFileSync(new URL("./package.json", import.meta.url), "utf8"),
) as { version: string };

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  const gitSha =
    env.VITE_GIT_SHA ||
    process.env.VERCEL_GIT_COMMIT_SHA ||
    process.env.GITHUB_SHA ||
    "";
  return {
    define: {
      "import.meta.env.VITE_GIT_SHA": JSON.stringify(gitSha),
    },
    plugins: [
      react(),
      {
        name: "flowcast-release-meta",
        transformIndexHtml(html) {
          const escapedSha = gitSha.replace(/"/g, "&quot;");
          const meta =
            `<meta name="flowcast-app-version" content="${pkg.version}" />\n` +
            `    <meta name="flowcast-build-sha" content="${escapedSha}" />`;
          return html.replace("<title>", `${meta}\n    <title>`);
        },
      },
    ],
    server: {
      port: 5173,
      proxy: {
        "/api": "http://127.0.0.1:8000",
        "/health": "http://127.0.0.1:8000",
      },
    },
    preview: {
      port: 5173,
      proxy: {
        "/api": "http://127.0.0.1:8000",
        "/health": "http://127.0.0.1:8000",
      },
    },
  };
});
