export const DAILY_LIMIT_CENTS = 100_000;

/** Parses an amount in cents. Returns null unless it is a safe whole number. */
export function parseAmount(value: string | null): number | null {
  if (value === null || !/^\d{1,15}$/.test(value)) return null;
  return Number(value);
}

export function isAllowed(amountCents: number): boolean {
  return amountCents > 0 && amountCents <= DAILY_LIMIT_CENTS;
}
