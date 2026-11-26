import { useEffect, useState } from "react";

// Tiny hash router: #/path → "/path".
export function go(path: string) {
  window.location.hash = path;
}

export function useRoute(): string {
  const get = () => window.location.hash.replace(/^#/, "") || "/";
  const [r, set] = useState(get());
  useEffect(() => {
    const h = () => {
      set(get());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", h);
    return () => window.removeEventListener("hashchange", h);
  }, []);
  return r;
}
