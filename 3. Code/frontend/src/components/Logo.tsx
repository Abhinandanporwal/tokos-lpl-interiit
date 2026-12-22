"use client";

import { useEffect, useState } from "react";

const LOGO_SRC = "/logo.png";

/**
 * Brand mark.
 *
 * Drop a square image at `public/logo.png` and it is used automatically.
 * Until then the lettermark below renders.
 *
 * The image is preloaded and only swapped in once it resolves. Rendering an
 * <img> first and catching `onError` does not work here: this is a static
 * export, so the browser requests the image from the server HTML and the error
 * fires before React hydrates -- the handler never runs and the broken-image
 * icon sticks.
 */
export function Logo({ size = 22 }: { size?: number }) {
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    const img = new window.Image();
    img.onload = () => setLoaded(true);
    img.src = LOGO_SRC;
  }, []);

  if (loaded) {
    return (
      // eslint-disable-next-line @next/next/no-img-element
      <img
        src={LOGO_SRC}
        alt=""
        className="flex-none rounded-[5px] object-cover"
        style={{ width: size, height: size }}
      />
    );
  }

  return (
    <div
      className="flex flex-none items-center justify-center rounded-[5px] font-extrabold"
      style={{
        width: size,
        height: size,
        background: "var(--brand)",
        color: "var(--brand-ink)",
        fontSize: size * 0.5,
      }}
    >
      N
    </div>
  );
}
