/**
 * Generates a human-readable order number such as `ORD-20260510-AB12CD`.
 * Not cryptographically unique, but combined with the DB unique constraint it is safe.
 */
export function generateOrderNumber(): string {
  const now = new Date();
  const yyyy = now.getUTCFullYear().toString();
  const mm = (now.getUTCMonth() + 1).toString().padStart(2, '0');
  const dd = now.getUTCDate().toString().padStart(2, '0');
  const rand = Math.random().toString(36).slice(2, 8).toUpperCase();
  return `ORD-${yyyy}${mm}${dd}-${rand}`;
}
