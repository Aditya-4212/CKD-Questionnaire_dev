/** Files chosen on one page and uploaded on another (Dashboard → Documents, where the upload and its steps show). */
let pending: File[] = [];
export const handOff = (files: Iterable<File> | ArrayLike<File>): void => { pending = Array.from(files); };
export const takeFiles = (): File[] => { const files = pending; pending = []; return files; };
