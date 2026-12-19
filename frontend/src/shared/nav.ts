/** Go to another admin page, optionally with filters, e.g. go("questions", { qn: 3 }). */
export const go = (page: string, params: Record<string, string | number> = {}): void => {
  const query = new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)])).toString();
  location.hash = query ? `${page}?${query}` : page;
  scrollTo(0, 0);
};
