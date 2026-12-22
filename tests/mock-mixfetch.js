// Test stand-in for @nymproject/mix-fetch 3: same exports, counts calls, forwards with fetch.
const mixFetch = async (url, init) => { window.__mixCalls++; return (window.__seedstakeGuard?.nativeFetch || fetch)(url, init); };
export async function setupMixTunnel() { window.__mixCalls = window.__mixCalls || 0; }
export async function createMixFetch() { await setupMixTunnel(); return mixFetch; }
export async function disconnectMixTunnel() {}
export async function getTunnelState() { return { state: "ready" }; }
export { mixFetch };
