"use client";

/* ---------------------------------------------------------------------------
   The tab icon, in the tone the tab itself is wearing.

   The mark is ink on transparent. In a dark browser chrome that is a dark
   shape on a dark strip -- legible only as a smudge. `tokos-mark-light.png`
   is the same mark in the light tone the app already uses on dark surfaces
   (see BrandMarkSwap), so the fix is to point the icon link at whichever of
   the two matches.

   `<link rel="icon" media="(prefers-color-scheme: dark)">` is the declarative
   form, but Chrome does not honour `media` on icon links, so this swaps the
   href instead and works everywhere.

   Which theme to follow: `<html data-theme>` when it is set, because that is
   the app's own light/dark choice (the intake shell writes it pre-paint from
   localStorage, defaulting to the OS setting). Pages outside the shell never
   set it, so the OS setting is read directly as the fallback. Both are
   watched, so flipping the in-app toggle or the OS theme repaints the tab
   without a reload.
--------------------------------------------------------------------------- */

import { useEffect } from "react";

/** `tokos-mark.png` is the ink mark, for light chrome; `-light` is the pale
 *  one, for dark chrome. The names describe the artwork, not the background. */
const ICON = { light: "/tokos-mark.png", dark: "/tokos-mark-light.png" } as const;

export function Favicon() {
  useEffect(() => {
    const root = document.documentElement;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");

    const apply = () => {
      const attr = root.getAttribute("data-theme");
      const dark = attr ? attr === "dark" : mq.matches;
      const href = dark ? ICON.dark : ICON.light;
      // Every icon link, not the first one: `metadata.icons` emits its own and
      // in dev it can arrive after this effect. Which of several the browser
      // picks is its business, so they are all kept saying the same thing.
      const links = document.querySelectorAll<HTMLLinkElement>('link[rel~="icon"]');
      if (!links.length) {
        const link = document.createElement("link");
        link.rel = "icon";
        link.href = href;
        document.head.appendChild(link);
        return;
      }
      links.forEach((l) => { if (l.getAttribute("href") !== href) l.setAttribute("href", href); });
    };

    apply();
    const onTheme = new MutationObserver(apply);
    onTheme.observe(root, { attributes: true, attributeFilter: ["data-theme"] });
    // A link added later (dev metadata, a route change) would otherwise keep
    // the build-time default.
    const onHead = new MutationObserver(apply);
    onHead.observe(document.head, { childList: true });
    mq.addEventListener("change", apply);
    return () => {
      onTheme.disconnect();
      onHead.disconnect();
      mq.removeEventListener("change", apply);
    };
  }, []);

  return null;
}
