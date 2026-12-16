/** A value as text by a format string: date, datetime, int, decimal:N, percent:N, currency:ISO[:compact],
 *  compact; booleans as Yes/No; anything else as is. (The same names the Python blocks take.) */
export function fmt(value: unknown, format?: string | null): string {
  if (value === null || value === undefined || value === "") return "—";
  const [kind, arg, style] = String(format || "").split(":");
  const compact: Intl.NumberFormatOptions | null = style === "compact" || kind === "compact"
    ? {notation: "compact", maximumFractionDigits: 1} : null;
  try {
    if (kind === "date" || kind === "datetime") {
      const d = new Date(value as string | number);
      if (isNaN(d.getTime())) return String(value);
      return kind === "date" ? d.toLocaleDateString(undefined, {year: "numeric", month: "short", day: "numeric"})
                             : d.toLocaleString(undefined, {dateStyle: "medium", timeStyle: "short"});
    }
    if (typeof value === "boolean") return value ? "Yes" : "No";
    if (typeof value !== "number") return String(value);
    if (kind === "int") return new Intl.NumberFormat(undefined, {maximumFractionDigits: 0}).format(value);
    if (kind === "decimal") return new Intl.NumberFormat(undefined, {minimumFractionDigits: +arg || 0,
      maximumFractionDigits: +arg || 0}).format(value);
    if (kind === "percent") return new Intl.NumberFormat(undefined, {style: "percent",
      maximumFractionDigits: +arg || 0}).format(value);
    // currency:<ISO code>; without a code there is no currency to assume: a plain whole number.
    if (kind === "currency") return new Intl.NumberFormat(undefined, arg ? {style: "currency", currency: arg,
      maximumFractionDigits: 0, ...compact} : {maximumFractionDigits: 0, ...compact}).format(value);
    if (kind === "compact") return new Intl.NumberFormat(undefined, compact ?? undefined).format(value);
    return new Intl.NumberFormat(undefined, {maximumFractionDigits: Math.abs(value) < 10 ? 2 : 1}).format(value);
  } catch {
    return String(value);
  }
}
