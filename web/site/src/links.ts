export const REPOSITORY = "https://github.com/JGalego/Theophrastus";

/** The address of a page or file of this site. */
export const url = (path: string) => `${import.meta.env.BASE_URL.replace(/\/$/, "")}/${path}`;
