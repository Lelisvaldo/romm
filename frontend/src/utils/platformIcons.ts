import shippedIcons from "virtual:platform-icons";

const PLATFORM_ICON_DIR = "/assets/platforms";
export const DEFAULT_PLATFORM_ICON = `${PLATFORM_ICON_DIR}/default.ico`;

export function platformSlugKey(slug: string): string {
  return slug.trim().toLowerCase();
}

/** Public URL of the icon shipped for `slug`, or null when none ships. */
export function shippedPlatformIconUrl(slug: string): string | null {
  const file = shippedIcons.get(platformSlugKey(slug));
  return file ? `${PLATFORM_ICON_DIR}/${file}` : null;
}

/** Icon URL for a platform: `slug` first, then `fsSlug`, then the default. */
export function platformIconUrl(
  slug?: string | null,
  fsSlug?: string | null,
): string {
  return (
    (slug && shippedPlatformIconUrl(slug)) ||
    (fsSlug && shippedPlatformIconUrl(fsSlug)) ||
    DEFAULT_PLATFORM_ICON
  );
}

// Platforms whose shipped icon loses its detail at the size cover badges use,
// with the MDI mark drawn there instead.
const SMALL_PLATFORM_MDI_ICONS: Record<string, string> = {
  win: "mdi-desktop-tower",
};

/** MDI icon for a platform's small cover badge, or null to use its icon. */
export function smallPlatformMdiIcon(slug?: string | null): string | null {
  return (slug && SMALL_PLATFORM_MDI_ICONS[platformSlugKey(slug)]) || null;
}
