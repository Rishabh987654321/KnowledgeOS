export const THEMES = ["dark", "light", "system"] as const;
export type Theme = (typeof THEMES)[number];

/** Read by the server, so that a page arrives in the right colours instead of flashing. */
export const THEME_COOKIE = "theme";

export function themeFrom(value: string | undefined): Theme {
  return THEMES.find((theme) => theme === value) ?? "dark";
}
