/** Comma-separated query values, trimmed and free of empties. */
export function listParam(params: URLSearchParams, key: string): string[] {
  return (params.get(key) ?? '')
    .split(',')
    .map(item => item.trim())
    .filter(Boolean);
}

export function flagParam(params: URLSearchParams, key: string): boolean {
  return params.get(key) === '1';
}

/** Writes a value, deleting the key when it holds nothing or the default. */
export function writeParam(
  params: URLSearchParams,
  key: string,
  value: string | string[] | boolean | null,
): void {
  if (value === null || value === false || value === '' || (Array.isArray(value) && value.length === 0)) {
    params.delete(key);
    return;
  }
  params.set(key, value === true ? '1' : Array.isArray(value) ? value.join(',') : value);
}
