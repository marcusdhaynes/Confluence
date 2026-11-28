export const DEFAULT_ICE_SERVERS = Object.freeze([
  Object.freeze({ urls: 'stun:stun.cloudflare.com:3478' }),
  Object.freeze({ urls: 'stun:stun.l.google.com:19302' })
]);

export function parseIceServers(raw) {
  const value = typeof raw === 'string' ? JSON.parse(raw) : raw;
  if (!Array.isArray(value) || value.length < 1 || value.length > 8) {
    throw new TypeError('Enter an array containing 1–8 ICE server entries.');
  }
  return value.map((server, index) => {
    if (!server || typeof server !== 'object' || Array.isArray(server)) {
      throw new TypeError('ICE entry ' + (index + 1) + ' must be an object.');
    }
    const list = Array.isArray(server.urls) ? server.urls : [server.urls];
    if (!list.length || list.length > 8 || list.some(url =>
      typeof url !== 'string' || !/^(stun|stuns|turn|turns):/i.test(url.trim())
    )) {
      throw new TypeError('ICE entry ' + (index + 1) + ' has an invalid URL.');
    }
    const usesTurn = list.some(url => /^(turn|turns):/i.test(url.trim()));
    if (usesTurn && (
      typeof server.username !== 'string' || !server.username ||
      typeof server.credential !== 'string' || !server.credential
    )) {
      throw new TypeError('TURN entries require a username and credential.');
    }
    const clean = { urls: Array.isArray(server.urls) ? list : list[0] };
    if (usesTurn) {
      clean.username = server.username;
      clean.credential = server.credential;
      if (server.credentialType) clean.credentialType = server.credentialType;
    }
    return clean;
  });
}
