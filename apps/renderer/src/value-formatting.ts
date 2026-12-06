import type {VideoInput} from './video-input';

type FormattingOptions = {
  maximumFractionDigits: number;
  minimumFractionDigits: number;
  useGrouping: boolean;
};

/**
 * Resolve `auto` once from the complete verified range. Calling this during a
 * frame render would make the number of decimals depend on the animated value.
 */
export const resolveStableDecimalPlaces = (
  values: readonly number[],
  videoInput: VideoInput,
): number => {
  const requested = getDecimalPlaces(videoInput);
  if (requested !== 'auto') return requested;

  const finite = values.filter(Number.isFinite).map((value) => (
    videoInput.unit === 'probability' ? value * 100 : value
  ));
  if (videoInput.unit === 'count') return 0;
  if (finite.length === 0) return videoInput.unit === 'currency' ? 2 : 0;
  const maximum = Math.max(...finite.map(Math.abs));
  const minimum = Math.min(...finite);
  const range = Math.max(...finite) - minimum;
  const fits = (digits: number) => finite.every((value) => (
    Math.abs(value - Number(value.toFixed(digits))) < 1e-8
  ));

  if (videoInput.unit === 'currency') {
    if (maximum >= 1_000) return 0;
    if (maximum >= 100) return 1;
    return 2;
  }
  if (videoInput.unit === 'probability' || videoInput.unit === 'percent') {
    if (fits(0)) return 0;
    return fits(1) || range >= 1 ? 1 : 2;
  }
  if (fits(0)) return 0;
  if (maximum >= 100 || range >= 10) return 1;
  return fits(1) ? 1 : 2;
};

const getDecimalPlaces = (videoInput: VideoInput): number | 'auto' =>
  videoInput.design_profile.value_format?.decimal_places ?? 'auto';

const getFormattingOptions = (
  videoInput: VideoInput,
  resolvedDecimalPlaces?: number,
): FormattingOptions => {
  const decimalPlaces = resolvedDecimalPlaces ?? getDecimalPlaces(videoInput);
  return {
  maximumFractionDigits: decimalPlaces === 'auto'
    ? (videoInput.unit === 'currency' ? 2 : 3)
    : decimalPlaces,
  minimumFractionDigits: decimalPlaces === 'auto'
    ? (videoInput.unit === 'currency' ? 2 : 0)
    : decimalPlaces,
  useGrouping: videoInput.formatting.use_grouping,
  };
};

export const formatValue = (
  value: number,
  videoInput: VideoInput,
  resolvedDecimalPlaces?: number,
): string => {
  const options = getFormattingOptions(videoInput, resolvedDecimalPlaces);

  if (videoInput.unit === 'probability') {
    return withOverrides(new Intl.NumberFormat('en-US', {...options, style: 'percent'}).format(value), videoInput);
  }
  if (videoInput.unit === 'percent') {
    return withOverrides(`${new Intl.NumberFormat('en-US', options).format(value)}%`, videoInput);
  }
  if (videoInput.unit === 'currency') {
    return withOverrides(new Intl.NumberFormat('en-US', {
      ...options,
      currency: videoInput.unit_metadata.currency_code ?? 'USD',
      style: 'currency',
    }).format(value), videoInput);
  }
  const formatted = new Intl.NumberFormat('en-US', options).format(value);
  return withOverrides(videoInput.unit === 'custom'
    ? `${formatted} ${videoInput.unit_metadata.custom_label ?? ''}`
    : formatted, videoInput);
};

const withOverrides = (formatted: string, videoInput: VideoInput): string =>
  `${videoInput.design_profile.value_format?.custom_prefix ?? ''}${formatted}${videoInput.design_profile.value_format?.custom_suffix ?? ''}`;

export const formatSignedValue = (value: number, videoInput: VideoInput): string => {
  const prefix = value > 0 ? '+' : value < 0 ? '-' : '';
  const formatted = formatValue(Math.abs(value), videoInput);
  return videoInput.unit === 'probability' || videoInput.unit === 'percent'
    ? `${prefix}${formatted} percentage points`
    : `${prefix}${formatted}`;
};

export const formatSignedShareChange = (value: number): string => {
  const prefix = value > 0 ? '+' : value < 0 ? '-' : '';
  return `${prefix}${new Intl.NumberFormat('en-US', {
    maximumFractionDigits: 1,
    style: 'percent',
  }).format(Math.abs(value))}`;
};
