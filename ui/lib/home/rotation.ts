/** Next position in a list that loops. */
export function nextIndex(current: number, length: number): number {
  if (length <= 1) {
    return 0;
  }
  return current + 1 >= length ? 0 : current + 1;
}

/**
 * Scroll offset of a strip made of two identical halves, each `span` wide:
 * keeping the offset inside one half makes the loop seamless both ways.
 */
export function wrapOffset(offset: number, span: number): number {
  if (span <= 0) {
    return 0;
  }
  return ((offset % span) + span) % span;
}
