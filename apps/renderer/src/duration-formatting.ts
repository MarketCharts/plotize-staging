/** Format ISO-8601 durations for visible chart details without raw protocol text. */
export const formatReadableDuration = (value: string | null | undefined): string => {
  if (value == null) return '';
  const match = /^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$/.exec(value);
  if (match == null) return value;
  const [, rawDays, rawHours, rawMinutes, rawSeconds] = match;
  const days = Number(rawDays ?? 0);
  const hours = Number(rawHours ?? 0);
  const minutes = Number(rawMinutes ?? 0);
  const seconds = Math.floor(Number(rawSeconds ?? 0));
  const parts = [
    days > 0 ? `${days} ${days === 1 ? 'day' : 'days'}` : null,
    hours > 0 ? `${hours} ${hours === 1 ? 'hour' : 'hours'}` : null,
    minutes > 0 ? `${minutes} ${minutes === 1 ? 'minute' : 'minutes'}` : null,
  ].filter((part): part is string => part != null);
  if (parts.length > 0) return parts.join(' ');
  return `${seconds} ${seconds === 1 ? 'second' : 'seconds'}`;
};
