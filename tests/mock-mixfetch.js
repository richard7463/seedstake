// Test stand-in for @nymproject/mix-fetch: same exports, counts calls, forwards with fetch.
export async function createMixFetch() {
  window.__mixCalls = 0;
  return { mixFetch: async (url, init) => { window.__mixCalls++; return (window.__seedstakeGuard?.nativeFetch || fetch)(url, init); } };
}
export async function disconnectMixFetch() {}
