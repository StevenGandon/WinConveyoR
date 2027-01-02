// the client prints its result as JSON on stdout, null when it printed something else
export function parseResult<T>(result: { stdout: string }): T | null {
  try {
    return JSON.parse(result.stdout) as T;
  } catch {
    return null;
  }
}
