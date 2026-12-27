// Both language versions load the same viewer and model.
const english = globalThis.document?.documentElement?.lang === 'en';
export const localize = (ru, en) => english ? en : ru;
