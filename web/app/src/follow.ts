/** Keeps new output in view without taking the page away from a reader. */

import { useCallback, useEffect, useRef } from "react";

const NEAR = 48;

/** For a box that scrolls by itself. It stays at the end unless the reader has scrolled back. */
export function useFollowing<T extends HTMLElement>(news: unknown) {
  const ref = useRef<T>(null);
  const following = useRef(true);

  // biome-ignore lint/correctness/useExhaustiveDependencies: these say that there is more
  useEffect(() => {
    if (ref.current && following.current) ref.current.scrollTop = ref.current.scrollHeight;
  }, [news]);

  function onScroll() {
    if (!ref.current) return;
    const { scrollHeight, scrollTop, clientHeight } = ref.current;
    following.current = scrollHeight - scrollTop - clientHeight < NEAR;
  }

  return { ref, onScroll };
}

/**
 * Keeps the end of the page in view while something is being written there. A reader who scrolls
 * up, or opens something, is left in place until they return to the end. `toEnd` goes there.
 * `show` moves such a following reader on to an answer that has arrived.
 */
export function useStickingToEnd(writing: boolean) {
  const stuck = useRef(true);
  const live = useRef(writing);

  useEffect(() => {
    if (writing) {
      live.current = true;
      return;
    }
    // The results arrive together with the news that the writing is over.
    const timer = setTimeout(() => {
      live.current = false;
    }, 1000);
    return () => clearTimeout(timer);
  }, [writing]);

  useEffect(() => {
    const page = document.documentElement;
    let before = window.scrollY;
    function scrolled() {
      if (page.scrollHeight - window.scrollY - window.innerHeight < NEAR) stuck.current = true;
      else if (window.scrollY < before) stuck.current = false;
      before = window.scrollY;
    }
    function opened({ target }: Event) {
      if (target instanceof Element && target.closest("summary")) stuck.current = false;
    }
    const grown = new ResizeObserver(() => {
      if (live.current && stuck.current) window.scrollTo(0, page.scrollHeight);
    });
    grown.observe(document.body);
    window.addEventListener("scroll", scrolled);
    window.addEventListener("click", opened);
    return () => {
      grown.disconnect();
      window.removeEventListener("scroll", scrolled);
      window.removeEventListener("click", opened);
    };
  }, []);

  const toEnd = useCallback(() => {
    stuck.current = true;
    window.scrollTo(0, document.documentElement.scrollHeight);
  }, []);

  const show = useCallback((element: Element) => {
    if (!stuck.current) return;
    stuck.current = false;
    live.current = false;
    element.scrollIntoView({ block: "start" });
  }, []);

  return { toEnd, show };
}
