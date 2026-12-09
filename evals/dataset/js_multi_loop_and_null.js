export function findCommon(left, right) {
  const out = [];
  for (let i = 0; i < left.length; i += 1) {
    if (right.includes(left[i])) {
      out.push(left[i]);
    }
  }
  return out;
}

export function getLabel(items, targetId) {
  const found = items.find((item) => item.id === targetId);
  return found.label;
}
