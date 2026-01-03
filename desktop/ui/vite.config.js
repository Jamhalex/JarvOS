import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "path";

export default defineConfig({
  plugins: [react()],
  server: {
    fs: {
      strict: true,
      allow: [
        __dirname,
        path.resolve(__dirname, ".."),
        path.resolve(__dirname, "../shared"),
      ],
    },
  },
});
