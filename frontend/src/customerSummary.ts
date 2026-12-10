import type { Customer } from "./types";

export function formatPhone(phone: string): string {
  const digits = phone.replace(/\D/g, "");
  if (digits.length === 10) return `${digits.slice(0, 5)} ${digits.slice(5)}`;
  return phone;
}

export function customerFilled(customer: Customer): boolean {
  return Boolean(customer.name.trim() || customer.phone.trim() || customer.gstin.trim() || customer.state.trim());
}

/** One line for the collapsed row. GSTIN is shown as a badge, not in this string. */
export function customerSummary(customer: Customer): string {
  const parts = [customer.name.trim(), formatPhone(customer.phone.trim())].filter(Boolean);
  if (parts.length) return parts.join(" · ");
  return customer.state.trim();
}

export type CustomerPanelEvent = "toggle" | "pick" | "new-bill" | "voice" | "need-phone";

/** Whether the customer form stays open after an event. Voice never forces it open. */
export function customerPanelOpen(open: boolean, event: CustomerPanelEvent): boolean {
  if (event === "toggle") return !open;
  if (event === "pick" || event === "new-bill") return false;
  if (event === "need-phone") return true;
  return open;
}
