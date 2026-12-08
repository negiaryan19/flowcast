export const APP_VERSION = "0.4.0";

const candidate = String(import.meta.env.VITE_GIT_SHA ?? "").trim();
export const BUILD_SHA = /^[0-9a-f]{7,64}$/i.test(candidate)
  ? candidate.toLowerCase()
  : null;
export const BUILD_LABEL = BUILD_SHA ? BUILD_SHA.slice(0, 7) : "local";
