/** Server-side only. Never pass the approved account IDs to a component. */
export function stagingEnabled() {
  return process.env.PLOTIZE_API_ENVIRONMENT === "staging";
}

export function validateStagingUsers() {
  const ids = (process.env.PLOTIZE_STAGING_USER_IDS ?? "").split(",")
    .map(value => value.trim().toLowerCase()).filter(Boolean);
  if (!ids.length || ids.some(id => !/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(id))) {
    throw new Error("Staging requires approved user UUIDs");
  }
  return ids;
}

export function stagingAllowsUser(id: string) {
  return !stagingEnabled() || validateStagingUsers().includes(id.toLowerCase());
}
