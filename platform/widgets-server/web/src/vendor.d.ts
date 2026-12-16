// The browser libraries served from the image's vendored copies (/static/vendor/...): loaded at run time, not
// bundled. Typed as `any` until their own types are wired in (step 4 of docs/web-plan.md).
declare module "/static/vendor/*";
