export function formatCurrency(amountCents, currency = 'USD') {
  if (typeof amountCents !== 'number' || Number.isNaN(amountCents)) {
    throw new TypeError('amountCents must be a valid number')
  }
  const dollars = (amountCents / 100).toFixed(2)
  return `${currency} ${dollars}`
}
