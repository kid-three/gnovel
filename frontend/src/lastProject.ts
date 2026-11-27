const KEY = 'gnovel:lastProjectId';

export function rememberProject(id: number) {
  localStorage.setItem(KEY, String(id));
}

export function lastProjectId(): number | null {
  const value = Number(localStorage.getItem(KEY));
  return Number.isInteger(value) && value > 0 ? value : null;
}

export function forgetProject() {
  localStorage.removeItem(KEY);
}
