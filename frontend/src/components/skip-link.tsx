"use client";

/**
 * "Skip to content" for keyboard users. With Cache Components, Next.js keeps recently visited
 * routes mounted but hidden (React <Activity>), so several <main> elements can exist at once.
 * A fixed id would be duplicated and could point at a hidden page, so we focus the VISIBLE one.
 */
export function SkipLink() {
  return (
    <a
      href="#"
      onClick={(event) => {
        event.preventDefault();
        const main = Array.from(document.querySelectorAll("main")).find((el) => el.getClientRects().length > 0);
        if (!main) return;
        main.tabIndex = -1;
        main.focus();
        main.scrollIntoView();
      }}
      className="sr-only z-50 rounded-md bg-accent-solid px-3 py-2 text-sm font-medium text-white focus:not-sr-only focus:fixed focus:left-3 focus:top-3"
    >
      Skip to content
    </a>
  );
}
