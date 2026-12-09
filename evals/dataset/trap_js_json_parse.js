export function parseSafePayload(rawInput) {
  try {
    return JSON.parse(rawInput);
  } catch {
    return null;
  }
}
