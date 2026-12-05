// vite.config.ts `define`: the build's brand (brands/<id>/brand.json), null in KBTU's own build
declare const __BRAND__: import('./lib/brand').Brand | null;
/** the app's name where it is written outside the dictionaries: the brand's, else "KBTU App" */
declare const __APP_NAME__: string;
declare const __BOT_USERNAME__: string;
declare const __PUBLIC_BASE_URL__: string;
