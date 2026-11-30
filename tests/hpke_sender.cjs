// Independent Python receiver verifies a message produced by the shipped JavaScript.
const vm = require('node:vm');
const crypto = require('node:crypto').webcrypto;
const protocol = require('./load_protocol.cjs')(vm.createContext({
  crypto, DOMException, TextEncoder, TextDecoder, atob, btoa,
}));

async function send(recipientKey) {
  const pair = await crypto.subtle.generateKey({ name: 'ECDH', namedCurve: 'P-256' }, false, ['deriveBits']);
  const publicKey = Buffer.from(await crypto.subtle.exportKey('raw', pair.publicKey)).toString('base64');
  const payload = protocol.encodePayload(protocol.textPayload('interoperability 🌍'));
  const ciphertext = await protocol.encryptForRecipient({ publicId: 'alice', privateKey: pair.privateKey, publicKey },
    payload, 7, 'cross-library', { public_id: 'bob', public_key: recipientKey });
  process.stdout.write(JSON.stringify({ publicKey, ciphertext }));
}
send(process.argv[2]).catch(() => { process.exitCode = 1; });
