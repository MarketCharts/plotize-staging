/** Split a chart title on word boundaries for the shared export title box. */
export const wrapChartTitle = (title: string, maximumCharacters = 28): string[] => {
  const lines: string[] = [];
  for (const paragraph of title.replace(/\\n/g, '\n').split('\n')) {
    const words = paragraph.trim().split(/\s+/).filter(Boolean);
    let current = '';
    for (const word of words) {
      const candidate = current === '' ? word : `${current} ${word}`;
      if (current !== '' && candidate.length > maximumCharacters) {
        lines.push(current);
        current = word;
      } else {
        current = candidate;
      }
    }
    if (current !== '') lines.push(current);
  }
  return lines;
};
