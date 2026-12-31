export const REPOSITORY = "https://github.com/JGalego/Theophrastus";

/** The address of a page or file of this site. */
export const url = (path: string) => `${import.meta.env.BASE_URL.replace(/\/$/, "")}/${path}`;

export const SUMMARY =
  "Theophrastus works out what your code should always do. Then it sets out to prove it or break it.";
