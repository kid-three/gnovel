/** Draft plus newly dictated words, with one space between. */
export function appendText(draft: string, words: string) {
  const text = words.trim();
  if (!text) return draft;
  if (!draft.trim()) return text;
  return /\s$/.test(draft) ? draft + text : `${draft} ${text}`;
}
