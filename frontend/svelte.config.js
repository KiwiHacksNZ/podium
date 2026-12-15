// import adapter from '@sveltejs/adapter-static';
import vercel from "@sveltejs/adapter-vercel";
import node from "@sveltejs/adapter-node";

/** @type {import('@sveltejs/kit').Config} */
const config = {
  kit: {
    // See https://kit.svelte.dev/docs/adapters for more information about adapters.
    // adapter: adapter({
    // 	// https://khromov.se/the-missing-guide-to-understanding-adapter-static-in-sveltekit/
    // 	// npm run build && npx http-server ./build
    // 	pages: 'build',
    // 	assets: 'build',
    // 	fallback: "404.html",
    // 	precompress: false,
    // 	strict: true
    // }),
    // Vercel hosts production; the Dockerfile builds a plain Node server instead
    adapter: process.env.BUILD_TARGET === 'node' ? node() : vercel({ runtime: 'nodejs22.x' }),
    alias: {
      $lib: "src/lib",
    },
  },
};

export default config;
