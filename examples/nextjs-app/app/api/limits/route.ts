import { isAllowed, parseAmount } from "../../../lib/limit.ts";

export function GET(request: Request): Response {
  const amount = parseAmount(new URL(request.url).searchParams.get("amountCents"));
  if (amount === null) {
    return Response.json({ error: "amountCents must be a whole number" }, { status: 400 });
  }
  return Response.json({ allowed: isAllowed(amount) });
}
