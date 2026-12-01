import { defineConfig } from "cf/config";

export default defineConfig({
	worker: {
		name: "vertex-degree",
		compatibilityDate: "2026-11-27",
		domains: ["vertex.neepoo.dev"],
		workersDev: false,
	},
});
